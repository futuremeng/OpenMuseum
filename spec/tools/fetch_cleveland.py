#!/usr/bin/env python3
"""Fetch the Cleveland Open Access head-1000 CC0 subset (provenance for the pack).

API: https://openaccess-api.clevelandart.org/api/artworks/?cc0=1&has_image=1
No key required. Upstream quirk (2026-12): limit >= 100 504s, limit=50 works,
so we paginate 20 pages of 50 and dedupe by id. Images are the _web.jpg form
(never _full.tif, which is ~500MB per artwork).

Outputs:
  /tmp/cle1000.json    1000 artwork records
  /tmp/cle_images/     1000 _web.jpg files named <accession_number>.jpg

Usage: python3 spec/tools/fetch_cleveland.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

BASE = "https://openaccess-api.clevelandart.org/api/artworks/?cc0=1&has_image=1&limit=50&skip="
UA = {"User-Agent": "OpenMuseum-S1/0.1 (mdp-pack-builder)"}


def get(url: str, retries: int = 5, timeout: int = 90):
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            print(f"  retry {attempt + 1} for {url}: {e}", flush=True)
            time.sleep(3 * (attempt + 1))
    raise SystemExit(f"giving up on {url}")


def main():
    items = {}
    for page in range(20):
        raw = get(BASE + str(page * 50))
        for a in json.loads(raw)["data"]:
            items[a["id"]] = a
        print(f"page {page}: {len(items)} unique", flush=True)
        time.sleep(1)
    data = sorted(items.values(), key=lambda a: a["id"])
    if len(data) != 1000:
        print(f"WARNING: got {len(data)} items, expected 1000")
    json.dump(data, open("/tmp/cle1000.json", "w"), ensure_ascii=False)

    os.makedirs("/tmp/cle_images", exist_ok=True)
    fails = []
    for a in data:
        url = (a.get("images") or {}).get("web", {}).get("url")
        dst = "/tmp/cle_images/" + os.path.basename(url)
        if os.path.exists(dst):
            continue
        try:
            open(dst, "wb").write(get(url, retries=4, timeout=60))
        except SystemExit:
            fails.append(a["accession_number"])
        print(f"images: {sum(1 for _ in os.listdir('/tmp/cle_images'))}/1000", end="\r", flush=True)
    print(f"\ndone, failures={fails}")
    if fails:
        sys.exit(1)


if __name__ == "__main__":
    main()