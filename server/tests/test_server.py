"""End-to-end tests for the baseline-tier reference serve.

In-process server (port 0, real sockets, stdlib only). Full chain per pack:
discover → negotiate → narrative → media, plus the counterexamples:
unknown museum, unsupported language, negotiation capability miss, and a
license entry gap (synthetic pack, INV-3 hard fail).
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "server"))

from serve import create_server  # noqa: E402


class Client:
    """Tiny JSON-over-HTTP client for the reference serve."""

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
        return status, (json.loads(raw) if headers.get("Content-Type", "").startswith("application/json") else None)

    def post_json(self, path: str, body: dict):
        status, headers, raw = self._request("POST", path, body)
        return status, json.loads(raw)


class ServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = create_server(REPO, host="127.0.0.1", port=0)
        cls.thread_holder = []

        import threading
        t = threading.Thread(target=cls.httpd.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        cls.thread_holder.append(t)
        _, port = cls.httpd.server_address
        cls.client = Client(f"http://127.0.0.1:{port}")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()


class TestDiscovery(ServerTestCase):
    def test_root_self_describes(self):
        status, doc = self.client.get_json("/")
        self.assertEqual(status, 200)
        self.assertEqual(doc["service"], "openmuseum-reference-serve")
        self.assertIn("registry", doc["endpoints"])

    def test_registry_lists_both_packs(self):
        status, doc = self.client.get_json("/registry")
        self.assertEqual(status, 200)
        ids = {m["museum_id"] for m in doc["museums"]}
        self.assertLessEqual({"cleveland", "demo-museum"}, ids)
        for m in doc["museums"]:
            self.assertIn("mdv.baseline", m["serve"]["capabilities"])

    def test_registry_entry_and_pack_manifest(self):
        for mid in ("cleveland", "demo-museum"):
            status, entry = self.client.get_json(f"/registry/{mid}")
            self.assertEqual(status, 200)
            status, manifest = self.client.get_json(f"/museums/{mid}/manifest")
            self.assertEqual(status, 200)
            self.assertEqual(manifest["pack_id"], entry["pack"]["pack_id"])
            self.assertIn("mdv.baseline", manifest["capabilities"]["serves"])


class TestFullChainCleveland(ServerTestCase):
    """发现馆 → 协商 → 取讲解 → 取媒体，全链（public CC0 包）."""

    def test_chain(self):
        c = self.client
        # 1. discovery
        status, reg = c.get_json("/registry")
        self.assertEqual(status, 200)
        self.assertTrue(any(m["museum_id"] == "cleveland" for m in reg["museums"]))
        # 2. negotiation: phone renderer, baseline
        status, neg = c.post_json("/museums/cleveland/negotiate",
                                  {"capabilities": ["client.render.phone"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["client.render.phone"]["status"], "granted")
        self.assertFalse(neg["degraded"])
        self.assertIsNone(neg["hosting"])  # baseline pack: no hosting declared
        self.assertTrue(neg["inv2"]["read_only"])  # INV-2 visible in response
        # 3. narrative by artwork + language
        status, pos = c.get_json(
            "/museums/cleveland/position?artwork=2020.108&lang=en")
        self.assertEqual(status, 200)
        entry = pos["entries"][0]
        self.assertEqual(entry["artwork"]["accession_number"], "2020.108")
        self.assertTrue(entry["narrative"]["text"].strip())
        self.assertEqual(entry["narrative"]["lang"], "en")
        self.assertEqual(entry["narrative"]["license"]["license"], "CC0")
        self.assertEqual(entry["routes"][0]["route_id"], "highlights-10")
        # 4. media static file
        status, headers, raw = c.get(entry["media"][0]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.assertIn("immutable", headers["Cache-Control"])
        self.assertGreater(len(raw), 1000)
        # narrative text endpoint directly
        status, doc = c.get_json(
            "/museums/cleveland/narrative/2020.108?lang=zh")
        self.assertEqual(status, 200)
        self.assertEqual(doc["lang"], "zh")
        self.assertTrue(doc["text"].strip())

    def test_language_default_is_explicit(self):
        status, pos = self.client.get_json("/museums/cleveland/position?artwork=2020.108")
        self.assertEqual(status, 200)
        self.assertTrue(pos["lang_defaulted"])
        self.assertIn(pos["lang"], ["zh", "en"])  # default echoed in the body

    def test_license_ledger_served(self):
        status, doc = self.client.get_json("/museums/cleveland/licenses")
        self.assertEqual(status, 200)
        self.assertIn("media/2020.108.jpg", doc["entries"])

    def test_narrative_index(self):
        status, doc = self.client.get_json("/museums/cleveland/narrative")
        self.assertEqual(status, 200)
        self.assertEqual(doc["languages"], ["zh", "en"])
        self.assertTrue(doc["stops"])
        for stop in doc["stops"]:
            self.assertTrue(stop["narrative"]["zh"] or stop["narrative"]["en"])


class TestFullChainDemoMuseum(ServerTestCase):
    """Private pack: extended capabilities + room selector."""

    def test_chain(self):
        c = self.client
        status, neg = c.post_json("/museums/demo-museum/negotiate",
                                  {"capabilities": ["client.render.web",
                                                    "client.voice.playback",
                                                    "client.voice.capture"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["hosting"], "dedicated")
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "granted")
        self.assertIn("voice.tts.female@demo-museum",
                      neg["negotiated"]["client.voice.playback"]["served_by"])
        self.assertIn("voice.asr.mandarin",
                      neg["negotiated"]["client.voice.capture"]["served_by"])
        self.assertFalse(neg["degraded"])
        # room selector: the fictional on_display labels
        status, pos = c.get_json(
            "/museums/demo-museum/position?room=demo-museum%20gallery%202&lang=zh")
        self.assertEqual(status, 200)
        self.assertEqual(pos["entries"][0]["artwork"]["accession_number"], "1926.211")
        self.assertTrue(pos["entries"][0]["narrative"]["text"].strip())
        status, headers, raw = c.get(pos["entries"][0]["media"][0]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.assertGreater(len(raw), 1000)


class TestCounterexamples(ServerTestCase):
    def test_unknown_museum(self):
        for path in ("/registry/no-such-museum", "/museums/no-such-museum/manifest",
                     "/museums/no-such-museum/negotiate",
                     "/museums/no-such-museum/position?artwork=x"):
            if path.endswith("negotiate"):
                status, doc = self.client.post_json(path, {"capabilities": []})
            else:
                status, doc = self.client.get_json(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(doc["error"], "museum_unknown")

    def test_unknown_artwork(self):
        status, doc = self.client.get_json(
            "/museums/cleveland/position?artwork=9999.999")
        self.assertEqual(status, 404)
        self.assertEqual(doc["error"], "artwork_unknown")

    def test_unsupported_language(self):
        status, doc = self.client.get_json(
            "/museums/cleveland/position?artwork=2020.108&lang=fr")
        self.assertEqual(status, 400)
        self.assertEqual(doc["error"], "lang_unsupported")
        self.assertEqual(doc["supported"], ["zh", "en"])
        status, doc = self.client.get_json(
            "/museums/cleveland/narrative/2020.108?lang=fr")
        self.assertEqual(status, 400)
        self.assertEqual(doc["error"], "lang_unsupported")

    def test_negotiation_capability_miss_is_explicit(self):
        # cleveland has no voice axis: not a silent drop
        status, neg = self.client.post_json(
            "/museums/cleveland/negotiate",
            {"capabilities": ["client.render.phone", "client.voice.playback"]})
        self.assertEqual(status, 200)
        self.assertEqual(neg["negotiated"]["client.voice.playback"]["status"], "downgraded")
        self.assertIn("voice.tts", neg["missing"])
        self.assertTrue(neg["degraded"])  # explicit, client-visible fallback
        # unknown client capability, also explicit
        status, neg = self.client.post_json(
            "/museums/cleveland/negotiate",
            {"capabilities": ["client.hologram.ar"]})
        self.assertEqual(neg["negotiated"]["client.hologram.ar"]["status"], "unknown")
        # server-axis capability declared directly: pure intersection
        status, neg = self.client.post_json(
            "/museums/demo-museum/negotiate",
            {"capabilities": ["mdv.generative", "mdv.holography"]})
        self.assertEqual(neg["negotiated"]["mdv.generative"]["status"], "granted")
        self.assertEqual(neg["negotiated"]["mdv.holography"]["status"], "missing")

    def test_no_selector_is_explicit(self):
        status, doc = self.client.get_json("/museums/cleveland/position")
        self.assertEqual(status, 422)
        self.assertEqual(doc["error"], "no_selector")
        # reserved position slot: 501, never silent
        status, doc = self.client.get_json(
            "/museums/cleveland/position?position=41.5086,-81.6316")
        self.assertEqual(status, 501)
        self.assertEqual(doc["error"], "position_not_implemented")

    def test_media_not_found_and_traversal_guard(self):
        status, doc = self.client.get_json("/media/cleveland/9999.999.jpg")
        self.assertEqual(status, 404)
        status, doc = self.client.get_json("/media/cleveland/../../manifest.json")
        self.assertEqual(status, 404)

    def test_license_entry_missing_hard_fails(self):
        # Synthetic pack: demo-museum minus one license entry → INV-3 fail.
        tmp = Path(tempfile.mkdtemp(prefix="mdv-license-"))
        try:
            shutil.copytree(REPO / "packs/private/demo-museum",
                            tmp / "packs/private/test-pack")
            (tmp / "registry/museums").mkdir(parents=True)
            entry = {
                "museum_id": "test-pack", "name": "Test Pack", "tier": "private",
                "registry_entry": "0.1",
                "pack": {"pack_id": "dev.openmuseum.test-pack", "mdp": "0.1.0",
                         "location": "packs/private/test-pack"},
                "serve": {"capabilities": ["mdv.baseline"], "endpoint": None},
                "registered": "2026-12-16",
            }
            (tmp / "registry/museums/test-pack.json").write_text(json.dumps(entry))
            licenses = json.loads(
                (tmp / "packs/private/test-pack/licenses/index.json").read_text())
            removed = "media/1933.220.jpg"
            del licenses["entries"][removed]
            (tmp / "packs/private/test-pack/licenses/index.json").write_text(
                json.dumps(licenses))

            import threading
            from serve import create_server as cs
            httpd = cs(tmp, host="127.0.0.1", port=0)
            threading.Thread(target=httpd.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True).start()
            _, port = httpd.server_address
            try:
                c = Client(f"http://127.0.0.1:{port}")
                # position join hits the missing entry → explicit 422
                status, doc = c.get_json(
                    "/museums/test-pack/position?room=demo-museum%20gallery%201")
                self.assertEqual(status, 422)
                self.assertEqual(doc["error"], "license_missing")
                self.assertIn(removed, doc["missing_paths"])
                # the other two artworks still join cleanly
                status, doc = c.get_json(
                    "/museums/test-pack/position?room=demo-museum%20gallery%202")
                self.assertEqual(status, 200)
                # ledger endpoint still serves what remains
                status, doc = c.get_json("/museums/test-pack/licenses")
                self.assertEqual(status, 200)
                self.assertNotIn(removed, doc["entries"])
            finally:
                httpd.shutdown()
                httpd.server_close()
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()