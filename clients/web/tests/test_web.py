"""S3 手机 Web 客户端冒烟测试（stdlib unittest，零依赖）。

两条线：
1. 契约级——对活服务（进程内 port 0 真 socket）打全链 curl 等价请求，
   两包都过：发现 → 协商（四态显式）→ 按位置取讲解 → 媒体（含署名 join）。
   反例：馆 id 错、语言不支持、position 参数位 501、无选择器 422。
2. 页面件静态检查——/app 入口存在、/app 挂的是 clients/web/ 的字节、
   SPA 兜底路由返回入口页、无构建产物依赖（无 bundle/dist 痕迹、
   index.html 只引用相对源码件）。
"""
from __future__ import annotations

import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # clients/web/tests → 仓根
WEB = REPO / "clients" / "web"
sys.path.insert(0, str(REPO / "server"))

from serve import create_server  # noqa: E402


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base_url: str):
        self.base_url = base_url

    def _request(self, method: str, path: str, body: dict | None = None,
                 follow_redirects: bool = True):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        opener = None if follow_redirects else urllib.request.build_opener(_NoRedirect())
        try:
            ctx = opener.open(req, timeout=5) if opener else urllib.request.urlopen(req, timeout=5)
            with ctx as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def get(self, path: str):
        return self._request("GET", path)

    def get_json(self, path: str):
        status, headers, raw = self.get(path)
        return status, json.loads(raw)

    def post_json(self, path: str, body: dict):
        status, headers, raw = self._request("POST", path, body)
        return status, json.loads(raw)


class LiveServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = create_server(REPO, host="127.0.0.1", port=0)
        t = threading.Thread(target=cls.httpd.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        _, port = cls.httpd.server_address
        cls.client = Client(f"http://127.0.0.1:{port}")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()


class TestAppMount(LiveServerTestCase):
    """页面件：入口存在 + 静态挂载 + 无构建产物依赖."""

    ENTRY_FILES = ("index.html", "app.js", "api.js", "render.js", "i18n.js", "style.css")

    def test_repo_entry_files_exist(self):
        for name in self.ENTRY_FILES:
            self.assertTrue((WEB / name).is_file(), f"clients/web/{name} missing")

    def test_app_entry_served(self):
        status, headers, _ = self.client._request("GET", "/app", follow_redirects=False)
        self.assertEqual(status, 301)  # 无尾斜杠 → 规范化重定向（相对模块路径按目录解析）
        self.assertTrue(headers["Location"].endswith("/app/"))
        status, headers, raw = self.client.get("/app/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(raw, (WEB / "index.html").read_bytes())

    def test_app_root_and_spa_fallback_serve_index(self):
        # 无尾斜杠、深链、未知子路径都兜底到 SPA 入口（hash 路由在客户端）
        for path in ("/app", "/app/", "/app/whatever/deep"):
            status, headers, raw = self.client.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith("text/html"), path)
            self.assertEqual(raw, (WEB / "index.html").read_bytes(), path)

    def test_static_assets_served_byte_for_byte(self):
        for name in ("app.js", "api.js", "render.js", "i18n.js", "style.css"):
            status, headers, raw = self.client.get(f"/app/{name}")
            self.assertEqual(status, 200, name)
            self.assertEqual(raw, (WEB / name).read_bytes(), name)
            if name.endswith(".js"):
                self.assertIn("javascript", headers["Content-Type"])

    def test_no_build_artifacts(self):
        # 零构建承诺：目录里只有源码件，无 dist/bundle/node_modules 痕迹
        names = {p.name for p in WEB.iterdir()}
        self.assertFalse({"dist", "bundle.js", "node_modules", "package.json"} & names)
        html = (WEB / "index.html").read_text("utf-8")
        refs = re.findall(r'(?:src|href)="([^"]+)"', html)
        for ref in refs:
            if ref.startswith(("http", "#", "data:")):
                continue
            self.assertFalse(ref.startswith("/"), f"absolute dep in index.html: {ref}")
            self.assertTrue((WEB / ref.split("#")[0]).is_file(), f"missing dep {ref}")

    def test_post_to_app_not_allowed(self):
        status, headers, raw = self.client._request("POST", "/app", {})
        self.assertEqual(status, 405)


class TestFullChainCleveland(LiveServerTestCase):
    """Cleveland 包全链（客户端等价请求）：发现→协商→按位置讲解→媒体+署名."""

    def test_chain(self):
        c = self.client
        # 1. 馆选择面：registry 清单
        status, reg = c.get_json("/registry")
        self.assertEqual(status, 200)
        self.assertIn("cleveland", [m["museum_id"] for m in reg["museums"]])
        # 2. 进馆协商：手机渲染 + 眼镜兜底 + 语音播放，四态显式
        status, neg = c.post_json("/museums/cleveland/negotiate", {
            "capabilities": ["client.render.phone", "client.render.glasses",
                             "client.voice.playback"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["client.render.phone"]["status"], "granted")
        self.assertEqual(neg["negotiated"]["client.render.glasses"]["status"], "granted")
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "downgraded")
        self.assertIn("voice.tts", "".join(neg["missing"]))
        # 3. 按位置（展品选择器）取讲解——中英两版都在
        for lang in ("zh", "en"):
            status, pos = c.get_json(f"/museums/cleveland/position?artwork=2020.108&lang={lang}")
            self.assertEqual(status, 200)
            entry = pos["entries"][0]
            self.assertTrue(entry["narrative_available"])
            self.assertEqual(entry["narrative"]["lang"], lang)
            self.assertTrue(entry["narrative"]["text"].strip())
            # 4. 署名 join（INV-3 出口）
            self.assertEqual(entry["media"][0]["license"]["license"], "CC0")
            self.assertTrue(entry["media"][0]["license"]["attribution"])
        # 5. 媒体（_web 图本地化直取）
        status, headers, raw = c.get("/media/cleveland/2020.108.jpg")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.assertIn("immutable", headers["Cache-Control"])

    def test_room_selector_and_lang_default(self):
        c = self.client
        # 路线选择器（客户端「路线」卡）
        status, pos = c.get_json("/museums/cleveland/position?artwork=1916.1043")
        self.assertEqual(status, 200)
        self.assertTrue(pos["lang_defaulted"])  # 默认值可见
        # 语言默认落在包声明第一语言（zh）
        self.assertEqual(pos["lang"], "zh")

    def test_counterexamples(self):
        c = self.client
        # 馆 id 错 → 404 museum_unknown 带 known
        status, doc = c.get_json("/registry/nope-museum")
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "museum_unknown")
        self.assertIn("cleveland", doc["known"])
        # 语言不支持 → 400 lang_unsupported 带 supported
        status, doc = c.get_json("/museums/cleveland/position?artwork=2020.108&lang=fr")
        self.assertEqual(status, 400)
        self.assertEqual(doc["error"], "lang_unsupported")
        self.assertEqual(sorted(doc["supported"]), ["en", "zh"])
        # position 参数位 → 501 显式
        status, doc = c.get_json("/museums/cleveland/position?position=41.5,-81.6")
        self.assertEqual(status, 501)
        self.assertEqual(doc["error"], "position_not_implemented")
        # 无选择器 → 422 no_selector
        status, doc = c.get_json("/museums/cleveland/position")
        self.assertEqual(status, 422)
        self.assertEqual(doc["error"], "no_selector")


class TestFullChainDemoMuseum(LiveServerTestCase):
    """demo-museum 包全链：协商降级显式 + 展厅选择器 + 借图署名条."""

    def test_chain(self):
        c = self.client
        status, reg = c.get_json("/registry")
        self.assertEqual(status, 200)
        self.assertIn("demo-museum", [m["museum_id"] for m in reg["museums"]])
        # 协商：该馆有扩展能力 → 语音播放 granted，且降级/未满足显式
        status, neg = c.post_json("/museums/cleveland/negotiate".replace("cleveland", "demo-museum"), {
            "capabilities": ["client.render.phone", "client.voice.playback"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["client.render.phone"]["status"], "granted")
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "granted")
        self.assertEqual(neg["hosting"], "dedicated")
        # 展厅选择器（「位置」最小定位）——gallery 1 有展品且有借图署名
        status, pos = c.get_json(
            "/museums/demo-museum/position?room=demo-museum%20gallery%201&lang=en")
        self.assertEqual(status, 200)
        entry = pos["entries"][0]
        self.assertEqual(entry["artwork"]["accession_number"], "1933.220")
        self.assertTrue(entry["narrative_available"])
        # 借图出处署名条（license join 带 note/source）
        lic = entry["media"][0]["license"]
        self.assertEqual(lic["license"], "CC0")
        self.assertTrue(lic.get("note") or lic.get("source"))
        # 媒体可达
        status, headers, _ = c.get(entry["media"][0]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/jpeg")

    def test_rooms_from_counterexample_channel(self):
        # 客户端展厅清单经 room 选择器 404 反例通道获取（契约内显式）
        c = self.client
        status, doc = c.get_json("/museums/demo-museum/position?room=nonexistent-room")
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "room_unknown")
        self.assertIn("demo-museum gallery 1", doc["rooms"])

    def test_cleveland_has_no_rooms(self):
        # Cleveland 包无 on_display 字段 → 显式空 rooms 清单（不装死）
        c = self.client
        status, doc = c.get_json("/museums/cleveland/position?room=anything")
        self.assertEqual(status, 404)
        self.assertEqual(doc["rooms"], [])


if __name__ == "__main__":
    unittest.main()