"""S4 扩展档测试：两档对照 + 生成路径 + 4B 最小件三件 + 反例。

覆盖面（对应 S4 验收）：
- **两档协商/内容对照**（同包）：扩展关的基线行为与 S2 逐字节一致；
  扩展开只 additive（INV-1 守门——响应形状不变、客户端零改动）；
- **扩展协商**：demo-museum（dedicated 活例）mdv.generative /
  persona.demo-museum granted；cleveland 无注册能力时显式 missing；
- **生成路径可走**：stub 档确定性生成 + x_references 逐条 license
  署名齐备 + 深链可达；
- **4B① 入库适配反例**：合成包无 license 条目 → 422 拒收；
- **4B③ 策展人门**：pending → approved 才进包；自批拒、重复裁决拒；
- **4B② gateway 档离线单测**：请求构造带 persona 与出处（CI 零网络）。

零 GPU：全部走 stub 档，无网络、无显卡。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "server"))

from serve import create_server  # noqa: E402


class Client:
    """Tiny JSON-over-HTTP client (same shape as the baseline suite's)."""

    def __init__(self, base_url: str):
        self.base_url = base_url

    def _request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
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


class _Server:
    """In-process server on a free port; shuts down with the test."""

    def __init__(self, root=REPO, extension: bool = False):
        self.httpd = create_server(root, host="127.0.0.1", port=0,
                                     extension=extension)
        self._t = threading.Thread(target=self.httpd.serve_forever,
                                     kwargs={"poll_interval": 0.05}, daemon=True)
        self._t.start()
        _, port = self.httpd.server_address
        self.client = Client(f"http://127.0.0.1:{port}")

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TwoTierTestCase(unittest.TestCase):
    """One baseline server + one extended server, same repo bytes."""

    @classmethod
    def setUpClass(cls):
        cls.base = _Server(extension=False)
        cls.ext = _Server(extension=True)

    @classmethod
    def tearDownClass(cls):
        cls.base.close()
        cls.ext.close()


class TestTwoTierByteParity(TwoTierTestCase):
    """扩展关：基线档行为与 S2 完全一致（内容字节级对照）。"""

    CONTENT_PATHS = [
        "/registry",
        "/registry/cleveland",
        "/registry/demo-museum",
        "/museums/cleveland/manifest",
        "/museums/demo-museum/manifest",
        "/museums/cleveland/licenses",
        "/museums/demo-museum/licenses",
        "/museums/cleveland/narrative",
        "/museums/demo-museum/narrative",
        "/museums/cleveland/narrative/2020.108?lang=en",
        "/museums/cleveland/narrative/2020.108?lang=zh",
        "/museums/demo-museum/narrative/1926.211?lang=zh",
        "/museums/cleveland/artworks/2020.108",
        "/museums/demo-museum/artworks/1926.211",
        "/museums/cleveland/position?artwork=2020.108&lang=en",
        "/museums/demo-museum/position?room=demo-museum%20gallery%202&lang=zh",
        "/media/cleveland/2020.108.jpg",
        "/media/demo-museum/1926.211.jpg",
    ]

    def test_content_endpoints_byte_identical(self):
        for path in self.CONTENT_PATHS:
            s1, _, raw1 = self.base.client.get(path)
            s2, _, raw2 = self.ext.client.get(path)
            self.assertEqual((s1, raw1), (s2, raw2),
                               f"tier parity broken at {path}")
            self.assertEqual(s1, 200)

    def test_negotiate_is_additive_only(self):
        """INV-1 守门：同请求下，扩展开的响应是扩展关的超集——
        基线字段逐字段原样，只多一个 extension 块。"""
        body = {"capabilities": ["client.render.phone", "client.voice.playback"]}
        for mid in ("cleveland", "demo-museum"):
            s1, neg1 = self.base.client.post_json(f"/museums/{mid}/negotiate", body)
            s2, neg2 = self.ext.client.post_json(f"/museums/{mid}/negotiate", body)
            self.assertEqual((s1, s2), (200, 200))
            self.assertNotIn("extension", neg1)  # 关：形状与 S2 一致
            self.assertIn("extension", neg2)     # 开：additive 扩展块
            for key in ("museum_id", "pack_id", "mdp", "hosting",
                          "server_capabilities", "negotiated", "missing",
                          "degraded", "inv2"):
                self.assertEqual(neg1[key], neg2[key], f"{mid}:{key}")


class TestExtensionNegotiation(TwoTierTestCase):
    """扩展开：注册能力进协商面，客户端零改动。"""

    def test_demo_museum_extended_capabilities_granted(self):
        status, neg = self.ext.client.post_json(
            "/museums/demo-museum/negotiate",
            {"capabilities": ["mdv.generative", "persona.demo-museum",
                                "client.render.phone", "client.voice.playback",
                                "client.voice.capture"]})
        self.assertEqual(status, 200)
        for cap in ("mdv.generative", "persona.demo-museum"):
            self.assertEqual(neg["negotiated"][cap]["status"], "granted", cap)
        # 人设包引用的发声供给方也走注册表进协商面
        self.assertIn("voice.tts.female@demo-museum",
                        neg["negotiated"]["client.voice.playback"]["served_by"])
        self.assertFalse(neg["degraded"])
        self.assertEqual(neg["extension"]["mounted"], True)
        self.assertEqual(neg["extension"]["provider"], "stub")
        self.assertEqual(neg["extension"]["topology"], "dedicated")
        self.assertIn("mdv.generative", neg["extension"]["registered"])

    def test_museum_without_registration_is_explicit(self):
        # cleveland：包未声明扩展能力 → 注册为空、显式 missing，不静默
        status, neg = self.ext.client.post_json(
            "/museums/cleveland/negotiate", {"capabilities": ["mdv.generative"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["mdv.generative"]["status"], "missing")
        self.assertEqual(neg["extension"]["registered"], [])
        self.assertEqual(neg["extension"]["topology"], "baseline-only")

    def test_extension_self_description(self):
        status, doc = self.ext.client.get_json("/museums/demo-museum/extension")
        self.assertEqual(status, 200)
        self.assertEqual(doc["tier"], "extended")
        self.assertTrue(doc["stub"])
        caps = doc["registered_capabilities"]
        for cap in ("mdv.generative", "persona.demo-museum",
                      "voice.asr.mandarin", "voice.tts.female@demo-museum"):
            self.assertIn(cap, caps)
        self.assertIn("generate", doc["endpoints"])

    def test_root_self_describes_extension_when_mounted(self):
        _, doc = self.ext.client.get_json("/")
        self.assertEqual(doc["tier"], "baseline+extension")
        self.assertTrue(doc["extension"]["mounted"])
        self.assertIn("generate", doc["endpoints"])
        # 基线端点原样保留（INV-1：只增不减）
        for ep in ("registry", "negotiate", "position"):
            self.assertIn(ep, doc["endpoints"])


class TestGenerationPath(TwoTierTestCase):
    """生成路径可走（stub 档，零 GPU）：确定性 + 溯源署名 + 深链。"""

    def test_generate_demo_museum_full_chain(self):
        c = self.ext.client
        status, gen = c.post_json("/museums/demo-museum/generate",
                                    {"artwork": "1926.211", "lang": "zh"})
        self.assertEqual(status, 200)
        self.assertTrue(gen["content"]["text"].strip())
        self.assertEqual(gen["content"]["persona"], "demo-museum")  # 人设槽生效
        self.assertEqual(gen["review"]["state"], "pending")
        self.assertEqual(gen["provider"], "stub")
        # 4B② 署名件齐备：每条引用有 license 归属 + 可达深链
        self.assertTrue(gen["x_references"])
        types = {r["source_type"] for r in gen["x_references"]}
        self.assertEqual(types, {"catalog", "narrative", "media"})
        for ref in gen["x_references"]:
            self.assertIsNotNone(ref["license"])
            self.assertIn("license", ref["license"])
            self.assertIn("attribution", ref["license"])
            s, _, _raw = c.get(ref["deep_link"] + "?lang=zh"
                                if ref["source_type"] == "narrative"
                                else ref["deep_link"])
            self.assertEqual(s, 200, ref["deep_link"])

    def test_generate_is_deterministic(self):
        c = self.ext.client
        body = {"artwork": "1926.211", "lang": "zh"}
        _, g1 = c.post_json("/museums/demo-museum/generate", body)
        _, g2 = c.post_json("/museums/demo-museum/generate", body)
        self.assertEqual(g1["content"]["text"], g2["content"]["text"])
        self.assertEqual(g1["fingerprint"], g2["fingerprint"])

    def test_generate_lang_rules_parity_with_position(self):
        c = self.ext.client
        status, doc = c.post_json("/museums/demo-museum/generate",
                                    {"artwork": "1926.211", "lang": "fr"})
        self.assertEqual(status, 400)
        self.assertEqual(doc["error"], "lang_unsupported")
        self.assertEqual(doc["supported"], ["zh", "en"])
        # 缺省语言可见（lang_defaulted 显式）
        status, doc = c.post_json("/museums/demo-museum/generate",
                                    {"artwork": "1926.211"})
        self.assertEqual(status, 200)
        self.assertTrue(doc["lang_defaulted"])
        self.assertEqual(doc["lang"], "zh")  # manifest.languages[0]

    def test_generate_counterexamples(self):
        c = self.ext.client
        status, doc = c.post_json("/museums/demo-museum/generate", {})
        self.assertEqual(status, 422)
        self.assertEqual(doc["error"], "no_artwork")
        status, doc = c.post_json("/museums/demo-museum/generate",
                                    {"artwork": "9999.999"})
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "artwork_unknown")
        status, _, _ = c.get("/museums/demo-museum/generate")
        self.assertEqual(status, 405)

    def test_generate_without_persona_pack(self):
        # cleveland：无注册能力无 persona，生成路径照走、署名照合流
        status, gen = self.ext.client.post_json(
            "/museums/cleveland/generate",
            {"artwork": "2020.108", "lang": "en"})
        self.assertEqual(status, 200)
        self.assertIsNone(gen["content"]["persona"])
        self.assertTrue(all(r["license"] for r in gen["x_references"]))


class TestCuratorGate(TwoTierTestCase):
    """4B③ 策展人门：生成内容过审才进包。"""

    def _generate(self, accession="1933.220", lang="zh"):
        status, gen = self.ext.client.post_json(
            "/museums/demo-museum/generate",
            {"artwork": accession, "lang": lang})
        self.assertEqual(status, 200)
        return gen

    def test_pending_not_in_pack_until_approved(self):
        gen = self._generate()
        rid = gen["review"]["review_id"]
        status, doc = self.ext.client.get_json(
            "/museums/demo-museum/generated?state=approved")
        self.assertEqual(status, 200)
        self.assertNotIn(rid, [e["review_id"] for e in doc["entries"]])
        # 过审才进包
        status, entry = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": rid, "decision": "approved", "reviewer": "curator-one"})
        self.assertEqual(status, 200)
        self.assertEqual(entry["state"], "approved")
        self.assertEqual(entry["reviewer"], "curator-one")
        status, doc = self.ext.client.get_json(
            "/museums/demo-museum/generated?state=approved")
        self.assertEqual(doc["count"], 1)
        self.assertEqual(doc["entries"][0]["review_id"], rid)
        self.assertTrue(doc["entries"][0]["x_references"])  # 署名随件走

    def test_self_approval_rejected(self):
        gen = self._generate()
        status, doc = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": gen["review"]["review_id"],
             "decision": "approved", "reviewer": "stub"})  # = submitted_by
        self.assertEqual(status, 422)
        self.assertEqual(doc["error"], "self_approval")

    def test_rejection_and_redécision(self):
        gen = self._generate("1960.197")
        rid = gen["review"]["review_id"]
        status, entry = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": rid, "decision": "rejected", "reviewer": "curator-two"})
        self.assertEqual(status, 200)
        self.assertEqual(entry["state"], "rejected")
        status, doc = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": rid, "decision": "approved", "reviewer": "curator-three"})
        self.assertEqual(status, 409)
        self.assertEqual(doc["error"], "already_decided")

    def test_gate_counterexamples(self):
        status, doc = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"decision": "approved", "reviewer": "x"})
        self.assertEqual(status, 422)
        self.assertEqual(doc["error"], "no_review_id")
        status, doc = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": "r999999", "decision": "approved", "reviewer": "x"})
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "review_unknown")
        # 坏决策值显式拒
        gen = self._generate()
        status, doc = self.ext.client.post_json(
            "/museums/demo-museum/review",
            {"review_id": gen["review"]["review_id"], "decision": "maybe",
             "reviewer": "curator-x"})
        self.assertEqual(status, 400)
        self.assertEqual(doc["error"], "bad_decision")


class TestIngestAdapter(TwoTierTestCase):
    """4B① 入库适配器：MDP 包 → 中枢；无 license 条目拒收。"""

    def test_ingest_both_sample_packs(self):
        for mid, expect_acc in (("demo-museum", "1926.211"),
                                  ("cleveland", "2020.108")):
            status, doc = self.ext.client.post_json(
                f"/museums/{mid}/ingest", {})
            self.assertEqual(status, 200, mid)
            self.assertIn(expect_acc, doc["artworks"])
            self.assertGreater(doc["license_entries"], 0)
            # 幂等：再入库一次，摘要一致
            status, doc2 = self.ext.client.post_json(f"/museums/{mid}/ingest", {})
            self.assertEqual(status, 200)
            self.assertEqual(doc["artworks"], doc2["artworks"])

    def test_ingest_unknown_museum(self):
        status, doc = self.ext.client.post_json("/museums/nope/ingest", {})
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "museum_unknown")

    def test_ingest_rejects_pack_without_license_entry(self):
        """反例：合成包删一个 license 条目 → 触达叶子无署名即拒收。"""
        tmp = Path(tempfile.mkdtemp(prefix="mdv-ingest-"))
        try:
            shutil.copytree(REPO / "packs/private/demo-museum",
                              tmp / "packs/private/test-pack")
            (tmp / "registry/museums").mkdir(parents=True)
            (tmp / "registry/museums/test-pack.json").write_text(json.dumps({
                "museum_id": "test-pack", "name": "Test Pack", "tier": "private",
                "registry_entry": "0.1",
                "pack": {"pack_id": "dev.openmuseum.test-pack", "mdp": "0.1.0",
                           "location": "packs/private/test-pack"},
                "serve": {"capabilities": ["mdv.baseline"], "endpoint": None},
                "registered": "2026-12-16",
            }))
            licenses = json.loads(
                (tmp / "packs/private/test-pack/licenses/index.json").read_text())
            removed = "narrative/en/1960.197.md"
            del licenses["entries"][removed]
            (tmp / "packs/private/test-pack/licenses/index.json").write_text(
                json.dumps(licenses))

            srv = _Server(root=tmp, extension=True)
            try:
                status, doc = srv.client.post_json("/museums/test-pack/ingest", {})
                self.assertEqual(status, 422)
                self.assertEqual(doc["error"], "ingest_license_missing")
                self.assertIn(removed, doc["missing_paths"])
                # 同一包在基线档照常只读服务（入库拒 ≠ 包坏了）
                status, _ = srv.client.get_json("/museums/test-pack/manifest")
                self.assertEqual(status, 200)
            finally:
                srv.close()
        finally:
            shutil.rmtree(tmp)


class TestGatewayProviderOffline(unittest.TestCase):
    """4B 真 GPU 接入位的离线单测：请求构造（CI 零网络、零 GPU）。"""

    def setUp(self):
        from extension import ExtensionHost
        from serve import PackHost
        self.host = PackHost(REPO)
        self.ext = ExtensionHost(self.host,
                                   gateway_endpoint="http://127.0.0.1:8100/v1")

    def test_provider_selection(self):
        self.assertEqual(self.ext.provider_name, "gateway:http://127.0.0.1:8100/v1")
        self.assertEqual(self.ext.provider_id, "gateway")

    def test_build_payload_carries_persona_and_provenance(self):
        from extension import capabilities
        from extension.generation import fingerprint_of
        persona = capabilities.persona_of(self.host, "demo-museum")
        refs = [{"source_type": "narrative", "label": "Melencolia I",
                   "pack_path": "narrative/zh/1926.211.md"}]
        ctx = {"accession": "1926.211", "lang": "zh", "question": "为何是铜版画？",
                 "title": "Melencolia I", "description": "Dürer 1514",
                 "narrative_text": "二号展厅的核心…", "persona": persona,
                 "persona_name": "演示馆馆长", "references": refs}
        payload = self.ext.provider.build_payload(self.host, "demo-museum", ctx)
        system = payload["messages"][0]["content"]
        user = payload["messages"][1]["content"]
        self.assertIn("fictional curator", system.lower() + system)  # persona 槽进系统提示
        self.assertIn("1926.211", user)
        self.assertIn("narrative/zh/1926.211.md", user)  # 出处逐条注入
        self.assertIn("为何是铜版画？", user)
        self.assertEqual(payload["model"], "base-qwen3-8b")  # profile 100 基线形态

    def test_fingerprint_is_stable(self):
        from extension.generation import fingerprint_of
        a = fingerprint_of("m", "acc", "zh", None, "text")
        self.assertEqual(a, fingerprint_of("m", "acc", "zh", None, "text"))
        self.assertNotEqual(a, fingerprint_of("m", "acc", "en", None, "text"))


if __name__ == "__main__":
    unittest.main()
