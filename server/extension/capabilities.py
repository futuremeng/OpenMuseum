"""扩展口：narrative-stack 能力注册适配器。

把扩展档能力（mdv.generative、persona.<馆>、voice.* 等）注册进 serve 端能力面，
协商响应据此变化，客户端零改动（INV-1 守门——注册只加不减、只增字段不改形）。

能力轴命名沿用 narrative-stack 注册表：`<轴>.<能力>.<变体>[@<馆>]`
（2 段 `mdv.*` 形态亦合法；设计 §3）。

两种拓扑（设计 §1 拍板 5）都支持、对客户端透明：

- **shared**：一个 narrative-stack 实例服务多馆，能力按 `@<馆>` 打标，
  gateway 侧把标签解析到对应馆的注册项；
- **dedicated**：每馆独实例，标签退化为该馆私有命名空间。

两端在这里收敛为同一件事：`register_museum()` 返回该馆的注册能力清单，
协商面只消费清单——拓扑差异收在 serve 端，不外泄（demo-museum 是
dedicated 的活例，其 `hosting` 声明只进运维面，不进协商语义）。
"""
from __future__ import annotations

import json
import re

_SEG = re.compile(r"[a-z0-9_]+")


def axis_ok(cap: str) -> bool:
    """Capability-axis syntax: <axis>.<capability>[.<variant>...][@<museum>],
    2-segment mdv.* allowed (design §3 / MDP gate 5 同款语法)."""
    if not isinstance(cap, str) or "@" in cap and cap.count("@") > 1:
        return False
    base = cap.split("@")[0]
    segs = base.split(".")
    return len(segs) >= 2 and all(_SEG.fullmatch(s) for s in segs)


def topology_for(manifest: dict) -> str:
    """manifest.hosting → 拓扑标签（对客户端透明，只进运维/自述面）。"""
    hosting = (manifest.get("capabilities") or {}).get("hosting")
    if hosting == "shared":
        return "shared"
    if hosting == "dedicated":
        return "dedicated"
    return "baseline-only"  # 基线纯包宿主：无托管形态声明


def persona_of(host, museum_id: str) -> dict | None:
    """Pack 的馆人设槽（narrative/persona.json），存在才读。"""
    p = host.pack_root(museum_id) / "narrative" / "persona.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text("utf-8"))


def persona_id(host, museum_id: str) -> str | None:
    doc = persona_of(host, museum_id)
    if doc is None:
        return None
    return (doc.get("persona") or {}).get("id") or museum_id


def register_museum(host, museum_id: str, manifest: dict) -> list[str]:
    """把该馆的扩展档能力注册进 serve 端能力面。

    来源（去重、按字典序，保证确定性）：
      1. manifest `capabilities.serves_ext`（包声明的扩展档能力）；
      2. persona 槽派生：`persona.<馆>`（persona.json 存在即可用）与
         `voice.tts.<变体>@<馆>`（persona.voice.tts_variant）——
         人设包引用的发声供给方进注册表（narrative-stack 语义：
         老师槽元数据可引用 voice.tts.<变体>）。

    注册结果只喂协商面；包声明与注册清单一致时零新增，
    不一致时（如包漏报 persona 派生能力）显式补齐。
    """
    caps = manifest.get("capabilities") or {}
    registered = list(dict.fromkeys(caps.get("serves_ext", [])))
    doc = persona_of(host, museum_id)
    if doc is not None:
        persona = doc.get("persona") or {}
        pid = persona.get("id") or museum_id
        for cap in (f"persona.{pid}",):
            if axis_ok(cap) and cap not in registered:
                registered.append(cap)
        variant = (persona.get("voice") or {}).get("tts_variant")
        if variant:
            cap = f"voice.tts.{variant}@{museum_id}"
            if axis_ok(cap) and cap not in registered:
                registered.append(cap)
    return sorted(registered)
