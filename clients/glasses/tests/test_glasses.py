"""S5 眼镜端骨架冒烟测试（stdlib unittest，零依赖）。

三条线：
1. 协商逻辑层（negotiate.js 的 Python 镜像判定同义）——纯函数级：
   对活服务两包协商响应做本地核对（响应状态 vs 本地判定一致），
   加合成 server_capabilities 的单元判定（granted/downgraded/missing、
   @后缀前缀匹配、mdv.* 精确 2 段）。
2. 契约级——眼镜申报清单（GLASSES_CLIENT_CAPS）对两包全链：
   发现 → 协商（voice 两轴显式）→ 按位置取讲解 → 媒体+署名。
   demo-museum 是协商样例：voice.tts.female@demo-museum granted、
   hosting=dedicated、persona/mdv.generative 轴可见。
3. 页面件静态检查——/glasses 挂 clients/glasses/ 字节、SPA 兜底、
   无构建产物；眼镜文件齐套；node 可用时直接 import 逻辑层冒烟。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # clients/glasses/tests → 仓根
GLASSES = REPO / "clients" / "glasses"
sys.path.insert(0, str(REPO / "server"))

from serve import create_server  # noqa: E402

# 眼镜申报清单（与 clients/glasses/negotiate.js GLASSES_CLIENT_CAPS 一致）
GLASSES_CLIENT_CAPS = [
    "client.render.glasses",
    "client.voice.capture",
    "client.voice.playback",
]

# server/README.md §3 翻译表的镜像（同 negotiate.js）
CAP_AXIS = {
    "client.render.glasses": "mdv.baseline",
    "client.voice.capture": "voice.asr",
    "client.voice.playback": "voice.tts",
}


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


# -- 协商判定：serve.py _satisfies 的测试侧镜像（同义，独立实现核对） ----------

def satisfies(server_caps: list[str], axis: str) -> list[str]:
    hits = []
    for cap in server_caps or []:
        segs = cap.split("@")[0].split(".")
        if len(segs) < 2:
            continue
        if ".".join(segs[:2]) == axis:
            hits.append(cap)
    return hits


def local_status(cap: str, server_caps: list[str]) -> str:
    """negotiate.js localStatus 的 Python 镜像。"""
    if cap.startswith("client."):
        axis = CAP_AXIS.get(cap)
        if axis is None:
            return "unknown"
        if satisfies(server_caps, axis):
            return "granted"
        return "downgraded" if satisfies(server_caps, "mdv.baseline") else "missing"
    return "granted" if satisfies(server_caps, cap) else "missing"


class LiveServerTest(unittest.TestCase):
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


class TestGlassesMount(LiveServerTest):
    """页面件：入口存在 + /glasses 静态挂载 + 无构建产物依赖."""

    ENTRY_FILES = ("index.html", "app.js", "api.js", "i18n.js", "negotiate.js",
                   "render.js", "rokid.js", "render-dom.js")

    def test_repo_entry_files_exist(self):
        for name in self.ENTRY_FILES:
            self.assertTrue((GLASSES / name).is_file(), f"clients/glasses/{name} missing")
        self.assertTrue((GLASSES / "README.md").is_file(), "clients/glasses/README.md missing")

    def test_glasses_entry_served(self):
        status, headers, _ = self.client._request("GET", "/glasses", follow_redirects=False)
        self.assertEqual(status, 301)  # 无尾斜杠 → 规范化重定向
        self.assertTrue(headers["Location"].endswith("/glasses/"))
        status, headers, raw = self.client.get("/glasses/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(raw, (GLASSES / "index.html").read_bytes())

    def test_glasses_spa_fallback_serves_index(self):
        for path in ("/glasses", "/glasses/", "/glasses/whatever/deep"):
            status, headers, raw = self.client.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith("text/html"), path)
            self.assertEqual(raw, (GLASSES / "index.html").read_bytes(), path)

    def test_static_assets_served_byte_for_byte(self):
        for name in ("app.js", "api.js", "i18n.js", "negotiate.js", "render.js",
                     "rokid.js", "render-dom.js"):
            status, headers, raw = self.client.get(f"/glasses/{name}")
            self.assertEqual(status, 200, name)
            self.assertEqual(raw, (GLASSES / name).read_bytes(), name)
            if name.endswith(".js"):
                self.assertIn("javascript", headers["Content-Type"])

    def test_no_build_artifacts(self):
        names = {p.name for p in GLASSES.iterdir()}
        self.assertFalse({"dist", "bundle.js", "node_modules", "package.json"} & names)
        html = (GLASSES / "index.html").read_text("utf-8")
        refs = re.findall(r'(?:src|href)="([^"]+)"', html)
        for ref in refs:
            if ref.startswith(("http", "#", "data:")):
                continue
            self.assertFalse(ref.startswith("/"), f"absolute dep in index.html: {ref}")
            self.assertTrue((GLASSES / ref.split("#")[0]).is_file(), f"missing dep {ref}")

    def test_post_to_glasses_not_allowed(self):
        status, headers, raw = self.client._request("POST", "/glasses", {})
        self.assertEqual(status, 405)


class TestNegotiateLogic(LiveServerTest):
    """协商逻辑层：本地判定对两包活响应逐能力核对（响应为权威，本地必须同义）."""

    def negotiate(self, museum_id):
        status, neg = self.client.post_json(
            f"/museums/{museum_id}/negotiate", {"capabilities": GLASSES_CLIENT_CAPS})
        self.assertEqual(status, 200)
        return neg

    def test_local_judge_agrees_with_server_cleveland(self):
        neg = self.negotiate("cleveland")
        server_caps = neg["server_capabilities"]
        for cap in GLASSES_CLIENT_CAPS:
            res = neg["negotiated"][cap]
            self.assertEqual(local_status(cap, server_caps), res["status"], cap)
        # cleveland 无语音轴：ASR/TTS 显式 downgraded，不静默
        self.assertEqual(neg["negotiated"]["client.voice.capture"]["status"], "downgraded")
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "downgraded")
        self.assertIn("voice.asr", neg["missing"])
        self.assertIn("voice.tts", neg["missing"])
        self.assertTrue(neg["degraded"])

    def test_local_judge_agrees_with_demo_museum(self):
        neg = self.negotiate("demo-museum")
        server_caps = neg["server_capabilities"]
        for cap in GLASSES_CLIENT_CAPS:
            res = neg["negotiated"][cap]
            self.assertEqual(local_status(cap, server_caps), res["status"], cap)
        # 协商样例：demo-museum 语音两轴全 granted，served_by 点名到具体件
        self.assertEqual(neg["negotiated"]["client.voice.capture"]["status"], "granted")
        self.assertIn("voice.asr.mandarin",
                      neg["negotiated"]["client.voice.capture"]["served_by"])
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "granted")
        self.assertIn("voice.tts.female@demo-museum",
                      neg["negotiated"]["client.voice.playback"]["served_by"])
        # dedicated 托管 + 生成能力声明可见
        self.assertEqual(neg["hosting"], "dedicated")
        self.assertIn("mdv.generative", server_caps)
        self.assertIn("persona.demo-museum", server_caps)

    def test_unit_judgment_synthetic(self):
        # 单元判定（合成 server_capabilities，不经网络）：
        # @后缀不参与前缀匹配；mdv.* 精确 2 段；表外能力 unknown；空轴 missing
        caps = ["mdv.baseline", "voice.tts.female@demo-museum", "persona.demo-museum"]
        self.assertEqual(local_status("client.render.glasses", caps), "granted")
        self.assertEqual(local_status("client.voice.playback", caps), "granted")
        self.assertEqual(local_status("client.voice.capture", caps), "downgraded")
        self.assertEqual(local_status("mdv.holography", caps), "missing")
        self.assertEqual(local_status("client.hologram.ar", caps), "unknown")
        self.assertEqual(local_status("client.voice.playback", []), "missing")


class TestGlassesChainCleveland(LiveServerTest):
    """Cleveland 全链（眼镜等价请求）：申报清单 → 协商显式 → 讲解 → 媒体."""

    def test_chain(self):
        c = self.client
        status, reg = c.get_json("/registry")
        self.assertEqual(status, 200)
        self.assertIn("cleveland", [m["museum_id"] for m in reg["museums"]])
        status, neg = c.post_json("/museums/cleveland/negotiate",
                                  {"capabilities": GLASSES_CLIENT_CAPS})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["client.render.glasses"]["status"], "granted")
        # 无语音轴 → 显式降级（TTS 能力位熄灭的依据在这里）
        self.assertEqual(neg["degraded"], True)
        status, pos = c.get_json(
            "/museums/cleveland/position?artwork=2020.108&lang=zh")
        self.assertEqual(status, 200)
        entry = pos["entries"][0]
        self.assertTrue(entry["narrative_available"])
        self.assertEqual(entry["media"][0]["license"]["license"], "CC0")
        status, headers, raw = c.get("/media/cleveland/2020.108.jpg")
        self.assertEqual(status, 200)
        self.assertIn("image/jpeg", headers["Content-Type"])


class TestGlassesChainDemoMuseum(LiveServerTest):
    """demo-museum 协商样例全链：voice/persona 能力轴 + 借图署名 + 讲解朗读依据."""

    def test_chain(self):
        c = self.client
        status, reg = c.get_json("/registry")
        self.assertEqual(status, 200)
        self.assertIn("demo-museum", [m["museum_id"] for m in reg["museums"]])
        # 协商样例：registry serve.capabilities 声明 voice/persona 轴——
        # 眼镜申报清单在其上全 granted（degraded 为假），TTS 能力位点亮
        status, neg = c.post_json("/museums/demo-museum/negotiate",
                                  {"capabilities": GLASSES_CLIENT_CAPS})
        self.assertEqual(status, 200)
        self.assertFalse(neg["degraded"])
        self.assertEqual(neg["missing"], [])
        for cap in GLASSES_CLIENT_CAPS:
            self.assertEqual(neg["negotiated"][cap]["status"], "granted", cap)
        # 展厅选择器（「位置」最小定位）+ 讲解（TTS 朗读文本源）+ 署名条
        status, pos = c.get_json(
            "/museums/demo-museum/position?room=demo-museum%20gallery%201&lang=zh")
        self.assertEqual(status, 200)
        entry = pos["entries"][0]
        self.assertEqual(entry["artwork"]["accession_number"], "1933.220")
        self.assertTrue(entry["narrative_available"])
        self.assertTrue(entry["narrative"]["text"].strip())
        lic = entry["media"][0]["license"]
        self.assertTrue(lic.get("license"))
        self.assertTrue(lic.get("attribution"))


class TestNodeLogicSmoke(unittest.TestCase):
    """无硬件跑绿的依据：node 可用时直接 import 逻辑层（纯函数）判定."""

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")

    def test_logic_layers_load_and_judge(self):
        if not self.node:
            self.skipTest("node not installed — logic judged from Python mirror above")
        script = """
const m1 = await import("__REPO__/clients/glasses/negotiate.js");
const m2 = await import("__REPO__/clients/glasses/api.js");
const m3 = await import("__REPO__/clients/glasses/i18n.js");
const m4 = await import("__REPO__/clients/glasses/render.js");
const R = m4;
const {negotiationView, localStatus, preflight, serverSatisfies, GLASSES_CLIENT_CAPS} = m1;
const {normalizeServerUrl} = m2;
const {t, supportedLangs} = m3;
// 1. 判定与 Python 镜像同义（demo-museum 实配能力）
const demoCaps = ["mdv.baseline", "mdv.generative", "voice.asr.mandarin",
                  "voice.tts.female@demo-museum", "persona.demo-museum"];
const clevelandCaps = ["mdv.baseline"];
if (localStatus("client.voice.playback", demoCaps).status !== "granted") throw "demo tts";
if (serverSatisfies(demoCaps, "voice.tts") !== true) throw "prefix @";
if (localStatus("client.voice.capture", clevelandCaps).status !== "downgraded") throw "cleveland asr";
if (localStatus("client.hologram.ar", demoCaps).status !== "unknown") throw "unknown";
if (!GLASSES_CLIENT_CAPS.includes("client.render.glasses")) throw "caps list";
// 2. 协商视图归一：四态排序 + ttsGranted 能力位
const nv = negotiationView({
  museum_id: "demo-museum", pack_id: "dev.openmuseum.demo-museum",
  hosting: "dedicated", server_capabilities: demoCaps, degraded: false, missing: [],
  inv2: {read_only: true},
  negotiated: {
    "client.render.glasses": {status: "granted", served_by: ["mdv.baseline"]},
    "client.voice.capture": {status: "granted", served_by: ["voice.asr.mandarin"]},
    "client.voice.playback": {status: "granted", served_by: ["voice.tts.female@demo-museum"]},
  },
});
if (!nv.ttsGranted || nv.rows[0].status !== "granted" || nv.hosting !== "dedicated") throw "view";
// 3. 预检：cleveland 语音轴显式降级
const pf = preflight(clevelandCaps);
if (pf.find(r => r.cap === "client.voice.playback").status !== "downgraded") throw "preflight";
// 4. 文案层：两语齐套 + 眼镜专属键（tts 能力位提示）
if (supportedLangs().join(",") !== "zh,en") throw "langs";
for (const l of supportedLangs()) {
  const s = t(l);
  if (!s.ttsOn || !s.ttsOff || !s.listenBtn || !s.errHints.default) throw "strings " + l;
}
// 5. 渲染指令树：纯 JSON，renderer 无关
const tree = R.narrativeCard(
  {artwork: {accession_number: "1933.220", title: "X"},
    narrative_available: true, lang: "zh",
    narrative: {text: "T", lang: "zh", license: {license: "CC", attribution: "A"}}},
  {ttsGranted: true}, t("zh"));
const j = JSON.stringify(tree);
if (!j.includes("Listen") && !j.includes("\u6717\u8bfb")) throw "listen button";
const treeOff = R.narrativeCard(
  {artwork: {accession_number: "x"}, narrative_available: true, lang: "zh",
    narrative: {text: "T", license: null}},
  {ttsGranted: false}, t("zh"));
if (!JSON.stringify(treeOff).includes("tts_off")) throw "tts off marker";
// 6. 地址归一：IP:端口 → origin；坏地址显式 fail
if (normalizeServerUrl("192.168.1.10:8000").url !== "http://192.168.1.10:8000") throw "norm";
if (normalizeServerUrl("http://1.2.3.4:8000/x").url !== "http://1.2.3.4:8000") throw "origin";
if (normalizeServerUrl("").ok !== false) throw "bad url";
console.log("OK");
""".replace("__REPO__", REPO.as_posix())
        proc = subprocess.run(
            [self.node, "--input-type=module", "-e", script],
            capture_output=True, text=True, timeout=30, cwd=REPO,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK", proc.stdout)