"""4B③ 策展人门：生成内容过审才进包（最小实现）。

语义读抄 one-api-plus 的审批管线两段（不引代码，4B 报告 §2）：
审核者不能自己批自己（其 SYSTEM_COLUMNS 屏蔽请求自带 audit_status 的同款
纪律）+ 状态终态化。差别在承载：这里不建 DB——最小件用进程内台账，
包仍是唯一真源（生成内容过审进的是「馆的生成语料」，不是包字节）。

状态机：`pending → approved | rejected`（终态，不再流转）。
"""
from __future__ import annotations

import itertools
import threading
from datetime import datetime, timezone

from .errors import ExtensionError

DECISIONS = ("approved", "rejected")
STATES = ("pending",) + DECISIONS


class CuratorGate:
    """馆方审核门：生成内容以 pending 入库，过审（approved）才算进包。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._counter = itertools.count(1)
        self._entries: dict[str, dict] = {}

    def submit(self, payload: dict, submitted_by: str) -> dict:
        with self._lock:
            review_id = f"r{next(self._counter):06d}"
            entry = {
                "review_id": review_id,
                "state": "pending",
                "submitted_by": submitted_by,
                "reviewer": None,
                "decided_at": None,
                **payload,
            }
            self._entries[review_id] = entry
            return dict(entry)

    def decide(self, review_id: str, decision: str, reviewer: str) -> dict:
        if decision not in DECISIONS:
            raise ExtensionError(400, "bad_decision",
                                   f"decision must be one of {list(DECISIONS)}",
                                   supported=list(DECISIONS))
        with self._lock:
            entry = self._entries.get(review_id)
            if entry is None:
                raise ExtensionError(404, "review_unknown",
                                       f"no review '{review_id}' in the gate",
                                       known=sorted(self._entries))
            if entry["state"] != "pending":
                raise ExtensionError(409, "already_decided",
                                       f"review '{review_id}' is already {entry['state']}",
                                       state=entry["state"])
            if reviewer == entry["submitted_by"]:
                raise ExtensionError(422, "self_approval",
                                       "curator gate: reviewer must differ from "
                                       "the submitter (no self-approval)")
            decided = dict(entry, state=decision, reviewer=reviewer,
                             decided_at=datetime.now(timezone.utc)
                             .isoformat(timespec="seconds"))
            self._entries[review_id] = decided
            return dict(decided)

    def list(self, museum_id: str | None = None,
             state: str | None = None) -> list[dict]:
        with self._lock:
            out = [dict(e) for e in self._entries.values()]
        if museum_id is not None:
            out = [e for e in out if e.get("museum_id") == museum_id]
        if state is not None:
            out = [e for e in out if e["state"] == state]
        return sorted(out, key=lambda e: e["review_id"])

    def get(self, review_id: str) -> dict | None:
        with self._lock:
            e = self._entries.get(review_id)
            return dict(e) if e else None
