"""Registry shape v0: single-file catalog, one JSON per museum, registration = PR.

Design: decisions-draft §4 — start with a repo directory, upgrade to a service
with the same schema when museums >= 10 or request-time filtering is needed.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class TestRegistry(unittest.TestCase):
    def test_entries_present_and_shape_ok(self):
        entries = sorted((REPO / "registry" / "museums").glob("*.json"))
        self.assertGreaterEqual(len(entries), 2, "need at least two registry entries")
        ids = set()
        for f in entries:
            doc = json.loads(f.read_text())
            for key in ("museum_id", "pack", "tier"):
                self.assertIn(key, doc, f"{f.name}: missing {key}")
            self.assertIn(doc["pack"]["location"].split("/")[1], ("public", "private"))
            self.assertEqual(doc["pack"]["location"], f"packs/{doc['tier']}/{doc['museum_id']}")
            ids.add(doc["museum_id"])
        self.assertGreaterEqual(len(ids), 2)

    def test_each_entry_points_at_an_existing_pack(self):
        for f in (REPO / "registry" / "museums").glob("*.json"):
            doc = json.loads(f.read_text())
            pack = REPO / doc["pack"]["location"]
            self.assertTrue((pack / "manifest.json").is_file(), f"{f.name}: pack missing at {doc['pack']['location']}")
            manifest = json.loads((pack / "manifest.json").read_text())
            self.assertEqual(manifest["pack_id"], doc["pack"]["pack_id"])


if __name__ == "__main__":
    unittest.main()