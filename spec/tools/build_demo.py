#!/usr/bin/env python3
"""Build packs/private/demo-museum — the fictional demo museum pack.

Three objects loaned from the Cleveland public pack (images reused, provenance
noted per item), a fictional curator narrative in zh/en, and a persona
placeholder. Same five gates as the public pack.

Usage: python3 spec/tools/build_demo.py [--repo-root .]
Requires packs/public/cleveland to be built first (borrows 3 images from it).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

CONTENT_DATE = "2026-12-16"
BORROWED = ["1933.220", "1926.211", "1960.197"]  # accession numbers from Cleveland pack

NARRATIVE = {
    "1933.220": {
        "zh": "演示馆一号展厅的开场展品:南宋米友仁《云山图》手卷(本馆为巡展借展,原件属克利"
              "夫兰艺术博物馆开放馆藏)。在演示馆的叙事里,我们把这件作品当作“看不见的建筑”——"
              "雾气就是墙体,留白就是房间。中国山水画从来不是风景的复制,而是居住方式的图纸。"
              "请找一个你觉得能“住进去”的云头站一会儿,那就是宋代人给你的座位。",
        "en": "Our opening loan in Gallery 1: Mi Youren's handscroll Cloudy Mountains (the original belongs "
              "to the Cleveland Museum of Art Open Access collection; the demo museum shows it on tour). In "
              "our telling, this scroll is architecture you cannot see — fog is the wall, negative space is "
              "the room. Chinese landscape painting was never a copy of scenery; it was a drawing of how to "
              "live. Find a cloud bank you would move into. That is your seat, offered by the Song dynasty.",
    },
    "1926.211": {
        "zh": "二号展厅的核心:丢勒 1514 年铜版画《忧郁 I》。演示馆把它挂在“工具的葬礼”这一主题"
              "下——圆规、天平、锯子被天使丢弃在角落,因为这位带翼的创作者困在了想而不动的时刻。"
              "我们在展厅入口放了一面真实的四阶幻方墙,你可以自己去找出 1514 藏在哪一行——找得到,"
              "你就通过了文藝复兴留给解谜者的暗号。",
        "en": "The centrepiece of Gallery 2: Dürer's 1514 engraving Melencolia I, hung in the demo museum "
              "under the theme 'the funeral of tools' — compass, balance and saw abandoned by a winged "
              "creator stuck between thinking and doing. At the gallery entrance we built a real four-row "
              "magic square. Find the row that hides 1514. Find it, and you have passed the code the "
              "Renaissance left for solvers.",
    },
    "1960.197": {
        "zh": "三号展厅的终点:1269 年的阿弥陀佛立像,日本奈良佛雕。演示馆的策展逻辑是“一次完整的"
              "相遇”——从生到死再到接引。这尊像中空、由两木拼合、体内藏经,它不是被观看的对象,"
              "而是一台面向临终者的机器。请站到佛像伸手的正前方:在江户时代的参观传统里,那个位置"
              "属于将要往生的念佛人。今天,那个位置留给你。",
        "en": "The final stop in Gallery 3: the 1269 Amida Nyorai, carved in Nara-era Japan. The demo "
              "museum's curatorial thread is 'one complete encounter' — birth, death, and the greeting "
              "between. Hollow, twin-block, with sutras sealed inside: this statue is not an object to view "
              "but a machine addressed to the dying. Stand directly before the outstretched hand. In Edo "
              "period viewing custom that spot belonged to the dying devotee. Today, that spot is yours.",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 10), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", default=".")
    args = ap.parse_args()
    repo = Path(args.repo_root).resolve()
    cle = repo / "packs" / "public" / "cleveland"
    pack = repo / "packs" / "private" / "demo-museum"
    for sub in ("media", "narrative/zh", "narrative/en", "licenses"):
        (pack / sub).mkdir(parents=True, exist_ok=True)

    cle_idx = json.loads((cle / "licenses" / "index.json").read_text())
    entries = {}
    for acc in BORROWED:
        src_name = f"media/{acc}.jpg"
        src = cle / src_name
        if not src.is_file():
            raise SystemExit(f"missing borrowed image {src}; build cleveland first")
        dst = pack / src_name
        shutil.copyfile(src, dst)
        cle_entry = cle_idx["entries"].get(src_name, {})
        entries[src_name] = {
            "license": "CC0",
            "attribution": cle_entry.get("attribution", "Cleveland Museum of Art, Open Access (CC0)"),
            "sha256": sha256_file(dst),
            "source": cle_entry.get("source"),
            "note": "Image borrowed from packs/public/cleveland (same CC0 image, byte-identical).",
        }

    # fictional catalogue + docent texts + persona placeholder
    cle_catalog = json.loads((cle / "narrative" / "catalog.json").read_text())
    title_of = {a["accession_number"]: a.get("title") for a in cle_catalog["artworks"]}
    catalog = [
        {
            "accession_number": acc,
            "title": title_of.get(acc),
            "origin": "loaned by Cleveland Museum of Art Open Access collection",
            "on_display": f"demo-museum gallery {i + 1}",
        }
        for i, acc in enumerate(BORROWED)
    ]
    cat_path = pack / "narrative" / "catalog.json"
    cat_path.write_text(json.dumps(
        {"museum": "OpenMuseum Demo Museum (fictional)", "artworks": catalog},
        ensure_ascii=False, indent=1) + "\n")
    entries["narrative/catalog.json"] = {
        "license": "custom",
        "attribution": "Catalog framing: OpenMuseum Demo Museum, fictional.",
    }

    stops = []
    for acc, texts in NARRATIVE.items():
        for lang, body in texts.items():
            fp = pack / "narrative" / lang / f"{acc}.md"
            fp.write_text(body.strip() + "\n")
            entries[f"narrative/{lang}/{acc}.md"] = {
                "license": "custom",
                "attribution": "Docent text: OpenMuseum Demo Museum, fictional curator narrative.",
            }
        stops.append({"artwork": acc, "narrative": {"zh": f"zh/{acc}.md", "en": f"en/{acc}.md"}})
    routes = {"routes": [{
        "id": "three-encounters",
        "title": {"zh": "三次完整的相遇", "en": "Three Complete Encounters"},
        "stops": stops,
    }]}
    routes_path = pack / "narrative" / "routes.json"
    routes_path.write_text(json.dumps(routes, ensure_ascii=False, indent=1) + "\n")
    entries["narrative/routes.json"] = {
        "license": "custom",
        "attribution": "Route curation: OpenMuseum Demo Museum, fictional.",
    }

    persona_path = pack / "narrative" / "persona.json"
    persona_path.write_text(json.dumps({
        "persona": {
            "id": "demo-museum",
            "status": "placeholder",
            "name": {"zh": "演示馆馆长", "en": "The Demo Museum Curator"},
            "voice": {"tts_variant": "female"},
            "biography": "Fictional curator persona slot; replace with real curator material when a real museum signs on.",
            "adapter": None,
            "note": "persona.<museum> declaration slot — filled by the serving museum, invisible in pack topology.",
        }
    }, ensure_ascii=False, indent=1) + "\n")
    entries["narrative/persona.json"] = {
        "license": "custom",
        "attribution": "Persona placeholder: OpenMuseum Demo Museum.",
    }

    lidx = pack / "licenses" / "index.json"
    lidx.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=1) + "\n")

    lines = sorted(f"{p}:{e['sha256'].split(':')[-1]}"
                   for p, e in entries.items() if p.startswith("media/") and e.get("sha256"))
    digest = "sha256:" + hashlib.sha256("\n".join(lines).encode()).hexdigest()
    manifest = {
        "mdp": "0.1.0",
        "pack_id": "dev.openmuseum.demo-museum",
        "museum": {
            "id": "demo-museum",
            "name": "OpenMuseum Demo Museum",
            "name_zh": "OpenMuseum 演示馆",
            "location": {"geo": {"type": "Point", "coordinates": [121.5, 25.05]}},
            "contact": "https://github.com/futuremeng/OpenMuseum",
            "tier": "private",
        },
        "versions": {"content": CONTENT_DATE, "media": digest},
        "capabilities": {
            "hosting": "dedicated",
            "serves": ["mdv.baseline"],
            "serves_ext": [
                "mdv.generative",
                "voice.asr.mandarin",
                "voice.tts.female@demo-museum",
                "persona.demo-museum",
            ],
        },
        "media_profile": {"iiif": True, "storage": "file"},
        "languages": ["zh", "en"],
        "license_policy": {
            "default": "custom",
            "per_item_map": "licenses/index.json",
            "attribution": "Museum-custom licensing; borrowed images CC0 (Cleveland Museum of Art).",
            "redistribution": "restricted",
        },
    }
    (pack / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"built {pack}: {len(BORROWED)} objects, digest {digest}")


if __name__ == "__main__":
    main()