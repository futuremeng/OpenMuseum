"""OpenMuseum 扩展档（S4）：narrative-stack 挂载 + 4B 自建最小件。

4B 收口（不采用 one-api-plus、自建最小件）后的扩展档目录。三件 + 一个
适配口 + 生成层两档：

| 件 | 模块 | 4B 对位 |
|---|---|---|
| 扩展口（能力注册适配） | `capabilities.py` | narrative-stack 能力注册表 → serve 端能力面 |
| 入库适配器 | `ingest.py` | 4B 表①「内容入库」：MDP 包 → 中枢 |
| 溯源署名 | `provenance.py` | 4B 表③「对话与溯源」的 license join（路径②） |
| 策展人门 | `approval.py` | 4B 表②「审核发布」：生成内容过审才进包 |
| 生成层 | `generation.py` | stub 档（零 GPU 判绿）+ gateway 档（真 GPU 接入位） |

`ExtensionHost` 是挂载点：serve.py 只持有一个 ExtensionHost 实例，
协商/生成/审核/入库路由都经它走。包（MDP pack）仍是唯一真源——
扩展档在包之上挂能力与生成，包字节一字不改（INV-2）。
"""
from __future__ import annotations

import threading

from .approval import CuratorGate
from .capabilities import register_museum, topology_for
from .errors import ExtensionError
from .generation import GatewayGenerator, StubGenerator, generate
from .ingest import ingest_pack

__all__ = [
    "CuratorGate", "ExtensionError", "ExtensionHost",
    "GatewayGenerator", "StubGenerator", "generate",
    "ingest_pack", "register_museum", "topology_for",
]


class ExtensionHost:
    """扩展档挂载点：能力注册缓存 + 中枢索引缓存 + 策展人门 + 生成供给方。"""

    def __init__(self, host, gateway_endpoint: str | None = None):
        self.host = host  # serve 端 PackHost（包定位与 join 助手）
        self.gate = CuratorGate()
        self.gateway_endpoint = gateway_endpoint
        self._caps: dict[str, list[str]] = {}
        self._hub: dict[str, dict] = {}
        self._lock = threading.RLock()

    # -- 供给方 ----------------------------------------------------------

    @property
    def provider(self):
        if self.gateway_endpoint:
            return GatewayGenerator(self.gateway_endpoint)
        return StubGenerator()

    @property
    def provider_name(self) -> str:
        return f"gateway:{self.gateway_endpoint}" if self.gateway_endpoint else "stub"

    @property
    def provider_id(self) -> str:
        return self.provider.id

    # -- 能力注册（扩展口） ------------------------------------------------

    def registered(self, museum_id: str) -> list[str]:
        with self._lock:
            if museum_id not in self._caps:
                manifest = self.host.manifest(museum_id)
                self._caps[museum_id] = register_museum(self.host, museum_id, manifest)
            return list(self._caps[museum_id])

    def topology(self, museum_id: str) -> str:
        return topology_for(self.host.manifest(museum_id))

    # -- 中枢（4B① 入库适配器的承载） --------------------------------------

    def hub(self, museum_id: str, refresh: bool = False) -> dict:
        with self._lock:
            if refresh or museum_id not in self._hub:
                self._hub[museum_id] = ingest_pack(self.host, museum_id)
            return dict(self._hub[museum_id])

    def hub_state(self, museum_id: str) -> str:
        with self._lock:
            return "ingested" if museum_id in self._hub else "not-ingested"

    # -- 自述 ---------------------------------------------------------------

    def self_description(self, museum_id: str) -> dict:
        registered = self.registered(museum_id)  # 未知馆在此 404
        return {
            "museum_id": museum_id,
            "mounted": True,
            "tier": "extended",
            "topology": self.topology(museum_id),
            "provider": self.provider_name,
            "stub": self.gateway_endpoint is None,
            "registered_capabilities": registered,
            "hub": self.hub_state(museum_id),
            "curator_gate": {"states": ["pending", "approved", "rejected"],
                               "pending": sum(1 for e in self.gate.list(museum_id)
                                                 if e["state"] == "pending")},
            "endpoints": {
                "extension": f"GET /museums/{museum_id}/extension",
                "generate": f"POST /museums/{museum_id}/generate",
                "generated": f"GET /museums/{museum_id}/generated?state=",
                "review": f"POST /museums/{museum_id}/review",
                "ingest": f"POST /museums/{museum_id}/ingest",
            },
            "inv2": {"pack_bytes_unchanged": True,
                       "note": "extended tier mounts generation on top of the "
                               "same pack bytes (INV-2)"},
        }
