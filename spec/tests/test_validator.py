"""Red/green tests for the five MDP intake gates (design §2.3).

Green: both sample packs pass all five gates.
Red: each gate has at least one corrupted-pack counterexample that it must catch.

Run: python3 -m unittest discover -s spec/tests -v
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VALIDATOR = REPO / "spec" / "validate_pack.py"
CLEVELAND = REPO / "packs" / "public" / "cleveland"
DEMO = REPO / "packs" / "private" / "demo-museum"


def run_validator(*packs: Path):
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), *[str(p) for p in packs]],
        capture_output=True, text=True,
    )
    return proc.returncode, proc.stdout


class TestGreen(unittest.TestCase):
    def test_both_sample_packs_pass_all_gates(self):
        code, out = run_validator(CLEVELAND, DEMO)
        self.assertEqual(code, 0, out)
        self.assertIn("ALL GREEN", out)
        # all five gates reported ok for both packs
        self.assertEqual(out.count("ok  "), 10, out)

    def test_public_pack_has_no_hosting_and_passes(self):
        """serves_ext empty => hosting may be absent (gate 5 conditional)."""
        manifest = json.loads((CLEVELAND / "manifest.json").read_text())
        self.assertNotIn("serves_ext", manifest["capabilities"])
        self.assertNotIn("hosting", manifest["capabilities"])
        code, _ = run_validator(CLEVELAND)
        self.assertEqual(code, 0)


class GateRedMixin(unittest.TestCase):
    """Copy the demo pack to a tmp dir, mutate it, run the validator."""

    gate_id = 0
    expect_red_substrings: tuple[str, ...] = ()
    mutate = None  # subclasses implement the corruption

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mdp-red-")
        self.pack = Path(self.tmp) / "pack"
        shutil.copytree(DEMO, self.pack)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def mutate_manifest(self, fn):
        mpath = self.pack / "manifest.json"
        manifest = json.loads(mpath.read_text())
        fn(manifest)
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))

    def mutate_licenses(self, fn):
        lpath = self.pack / "licenses" / "index.json"
        idx = json.loads(lpath.read_text())
        fn(idx)
        lpath.write_text(json.dumps(idx, ensure_ascii=False, indent=1))

    def test_gate_goes_red(self):
        if self.mutate is None:
            self.skipTest("mixin base; subclasses implement mutate()")
        self.mutate()
        code, out = run_validator(self.pack)
        self.assertEqual(code, 1, "validator should be RED:\n" + out)
        self.assertIn(f"gate {self.gate_id}", out)
        for frag in self.expect_red_substrings:
            self.assertIn(frag, out, "expected failure text missing:\n" + out)


class TestGate1Red(GateRedMixin):
    gate_id = 1

    def mutate(self):
        # wrong major version: outside supported range 0.1.x
        self.mutate_manifest(lambda m: m.update({"mdp": "9.9.0"}))

    def test_gate_goes_red(self):
        super().test_gate_goes_red()

    def test_missing_required_field(self):
        self.mutate_manifest(lambda m: m.pop("languages"))
        code, out = run_validator(self.pack)
        self.assertEqual(code, 1)
        self.assertIn("languages", out)


class TestGate2Red(GateRedMixin):
    gate_id = 2

    def mutate(self):
        # a media leaf loses its license entry
        self.mutate_licenses(lambda idx: idx["entries"].pop("media/1933.220.jpg"))


class TestGate3Red(GateRedMixin):
    gate_id = 3

    def mutate(self):
        # flip one byte in a media file => recomputed sha256 diverges
        f = self.pack / "media" / "1926.211.jpg"
        data = bytearray(f.read_bytes())
        data[len(data) // 2] ^= 0xFF
        f.write_bytes(bytes(data))


class TestGate4Red(GateRedMixin):
    gate_id = 4

    def mutate(self):
        # an English docent file vanishes; for that artwork no declared-language
        # narration remains on disk
        (self.pack / "narrative" / "en" / "1960.197.md").unlink()
        (self.pack / "narrative" / "zh" / "1960.197.md").unlink()


class TestGate5Red(GateRedMixin):
    gate_id = 5

    def mutate(self):
        # serves_ext stays non-empty, hosting is removed
        self.mutate_manifest(
            lambda m: m["capabilities"].pop("hosting")
        )

    def test_bad_capability_grammar(self):
        self.mutate_manifest(
            lambda m: m["capabilities"]["serves_ext"].append("voice tts!!")
        )
        code, out = run_validator(self.pack)
        self.assertEqual(code, 1)
        self.assertIn("voice tts!!", out)

    def test_museum_tag_mismatch(self):
        self.mutate_manifest(
            lambda m: m["capabilities"]["serves_ext"].append("persona.other-museum")
        )
        code, out = run_validator(self.pack)
        self.assertEqual(code, 1)
        self.assertIn("other-museum", out)


if __name__ == "__main__":
    unittest.main()