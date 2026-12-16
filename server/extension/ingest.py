"""4B① 入库适配器：MDP 包 → 中枢。

4B 收口（不采用 one-api-plus、自建最小件）后的「内容入库」件：
MDP 包是唯一内容真源（INV-2 包内容一字不改），serve 端把包索引进
内存中枢即「入库」。入库门两道：

1. **触达叶子 license 覆盖**（S4 反例所在）：目录触达的讲解文本
   （按声明语言）与媒体叶子必须在 licenses/index.json 有条目——
   无条目即拒收（`ingest_license_missing`，带 missing_paths），
   不做无署名的入库；
2. **MDP 五门校验**（spec/validate_pack.py，S1 校验器复用）：
   schema / license-coverage / media-integrity / language-closure /
   capabilities 全绿才收（`ingest_gate_failed`，带逐门错误）。

入库产物 = 中枢索引（HubEntry）：馆/展品/讲解段三级 + 逐条目 license
台账的内存映射（4B 自建最小件表第一行「内容入库」的本仓落地）。
"""
from __future__ import annotations

import sys
from pathlib import Path

from .errors import ExtensionError

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_DIR = REPO_ROOT / "spec"
GATE_NAMES = {1: "schema", 2: "license-coverage", 3: "media-integrity",
              4: "language-closure", 5: "capabilities"}


def _validator():
    """S1 校验器复用：spec/validate_pack.py 的 validate_pack(pack) -> {gate: errs}."""
    spec_dir = str(SPEC_DIR)
    if spec_dir not in sys.path:
        sys.path.insert(0, spec_dir)
    from validate_pack import validate_pack  # spec/ 目录
    return validate_pack


def ingest_pack(host, museum_id: str) -> dict:
    """MDP 包 → 中枢。host 为 serve 端 PackHost（提供包定位与 join 助手）。

    反例：合成包删掉一个 license 条目 → 422 ingest_license_missing。
    """
    host.registry_entry(museum_id)  # 未知馆 → 404 museum_unknown（ApiError 透出）
    manifest = host.manifest(museum_id)
    languages = manifest.get("languages", [])
    catalog = host.catalog(museum_id).get("artworks", [])

    touched: dict[str, str] = {}  # pack 相对路径 → accession
    narratives: dict[str, dict[str, str]] = {lang: {} for lang in languages}
    media: dict[str, str] = {}
    for art in catalog:
        acc = art.get("accession_number")
        if not acc:
            continue
        for lang in languages:
            src = host.narrative_source(museum_id, acc, lang)
            if src:
                narratives[lang][acc] = src
                touched[src] = acc
        rel = host.media_for(museum_id, acc)
        if rel:
            media[acc] = rel
            touched[rel] = acc

    # 入库门 1：触达叶子的 license 覆盖（逐条目台账，缺条目即拒收）
    entries = host.licenses(museum_id).get("entries", {})
    missing = sorted(p for p in touched if p not in entries)
    if missing:
        raise ExtensionError(
            422, "ingest_license_missing",
            "intake gate: touched leaves without licenses/index.json entries "
            "(no license, no ingest)",
            missing_paths=missing)

    # 入库门 2：MDP 五门（spec 校验器复用，S1 件不重写）
    failed = {}
    for gate_no, errors in _validator()(host.pack_root(museum_id)).items():
        if errors:
            failed[GATE_NAMES.get(gate_no, str(gate_no))] = errors
    if failed:
        raise ExtensionError(422, "ingest_gate_failed",
                               "intake gate: MDP five-gate validation failed",
                               gates=failed)

    return {
        "museum_id": museum_id,
        "pack_id": manifest.get("pack_id"),
        "mdp": manifest.get("mdp"),
        "languages": languages,
        "artworks": [a.get("accession_number") for a in catalog],
        "narratives": {lang: sorted(v) for lang, v in narratives.items()},
        "media": sorted(media.values()),
        "license_entries": len(entries),
        "topology": None,  # 由 ExtensionHost 自述面补，不混进入库产物
        "hub_note": ("MDP pack stays the single source of truth (INV-2); "
                     "ingest = index it into the in-memory hub, pack bytes "
                     "never rewritten"),
    }
