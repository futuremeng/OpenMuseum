"""Extension-tier error — same shape as serve.py's ApiError, so the handler
can send either through one path without a cross-module import (serve.py
imports this package; this package must not import serve.py back)."""
from __future__ import annotations


class ExtensionError(Exception):
    """HTTP error with an explicit machine-readable code and detail.

    Attributes mirror serve.ApiError: status / code / detail / extra."""

    def __init__(self, status: int, code: str, detail: str, **extra):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra
