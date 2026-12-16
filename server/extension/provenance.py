"""4B② 溯源署名：x_references 式出处 + 逐条目 license join。

4B 报告 §3 的路径②：MDP 包一字不改，合流发生在 serve 端出口——生成内容
的每条引用带 `source_type + source_id + pack_path`，出口按此反查包的
`licenses/index.json` 做 license join（溯源同时就是署名，S4 验收点）。

INV-3 同款硬门延伸：任何一条引用查不到 license 条目 → 422
`license_missing`——生成内容不裸奔。
"""
from __future__ import annotations

from .errors import ExtensionError


def _deep_link(museum_id: str, source_type: str, accession: str | None,
               pack_path: str) -> str:
    if source_type == "narrative" and accession:
        return f"/museums/{museum_id}/narrative/{accession}"
    if source_type == "media" and pack_path:
        from pathlib import Path
        return f"/media/{museum_id}/{Path(pack_path).name}"
    return f"/museums/{museum_id}/artworks/{accession}"


def references_for(host, museum_id: str, accession: str, lang: str,
                   title: str | None = None) -> list[dict]:
    """生成内容的出处清单：目录 → 讲解（按 lang）→ 媒体，逐条 license join。"""
    refs: list[dict] = []

    def ref(source_type: str, pack_path: str | None, label: str) -> None:
        if not pack_path:
            return
        lic = host.license_entry(museum_id, pack_path)
        if lic is None:
            raise ExtensionError(
                422, "license_missing",
                "attribution required: generated reference has no "
                "licenses/index.json entry (INV-3 parity)",
                missing_paths=[pack_path])
        refs.append({
            "source_type": source_type,
            "source_id": accession if source_type != "catalog" else "catalog",
            "label": label,
            "pack_path": pack_path,
            "deep_link": _deep_link(museum_id, source_type, accession, pack_path),
            "license": lic,
        })

    art = host.artwork_by_accession(museum_id, accession) or {}
    label = title or art.get("title") or accession
    ref("catalog", "narrative/catalog.json"
        if (host.pack_root(museum_id) / "narrative" / "catalog.json").is_file()
        else None, label)
    ref("narrative", host.narrative_source(museum_id, accession, lang), label)
    ref("media", host.media_for(museum_id, accession), label)
    return refs
