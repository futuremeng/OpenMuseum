#!/usr/bin/env python3
"""OpenMuseum reference serve — baseline-tier MDP pack host.

Zero-GPU, zero-dependency (Python 3.10+ stdlib) reference server:
  - museum discovery: serves registry/museums/ single-file catalog
  - pack hosting: manifest, narrative text (per language), license ledger,
    media static files (all read from packs/ on disk — INV-4, no runtime
    upstream proxying)
  - capability negotiation: client declares client.* / server.* capabilities,
    server answers serves ∩ needs per museum, explicit about what is missing
    or downgraded (design §3; never a silent fallback)
  - position lookup: minimal — by artwork accession or room label; a reserved
    `position` parameter slot stays for the S3 location infrastructure

Invariants honored here:
  - INV-2: baseline serves a pack read-only; the negotiation response carries
    the hosting declaration + read-only note (pack bytes never change by tier)
  - INV-3: license join is explicit — a position lookup whose media leaf has
    no licenses/index.json entry answers 422 instead of serving a bare file
  - INV-4: every byte served comes from packs/; no upstream HTTP at runtime
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from extension import ExtensionError, ExtensionHost, generate as generate_response

REPO_ROOT_DEFAULT = Path(__file__).resolve().parents[1]

# 手机 Web 客户端（零构建单页）的静态挂载点：/app → clients/web/。
# 与 API 同 host 部署，客户端零配置可达（设计 §5 仓布局 clients/web/）。
WEB_ROOT_DEFAULT = REPO_ROOT_DEFAULT / "clients" / "web"

# Client capability → what the server must serve to satisfy it.
# Requirement entries use 2-segment axes ("<axis>.<capability>"); a server
# capability satisfies a requirement when its 2-segment prefix matches
# (mdv.* is exact-match, 2-segment form only).
CLIENT_CAPABILITY_REQUIREMENTS = {
    "client.render.glasses": ["mdv.baseline"],
    "client.render.phone": ["mdv.baseline"],
    "client.render.web": ["mdv.baseline"],
    "client.voice.capture": ["voice.asr"],
    "client.voice.playback": ["voice.tts"],
}

CONTENT_TYPES = {
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}

JSON_DOC = "application/json; charset=utf-8"

WEB_INDEX_NAME = "index.html"
WEB_MIME_FALLBACK = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}


class ApiError(Exception):
    """HTTP error with an explicit machine-readable code and detail."""

    def __init__(self, status: int, code: str, detail: str, **extra):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra


# 眼镜端客户端（S5）的静态挂载点：/glasses → clients/glasses/。
# 与 /app 同一套零构建静态挂载机制，客户端分层气质一致（api/i18n/render）。
GLASSES_ROOT_DEFAULT = REPO_ROOT_DEFAULT / "clients" / "glasses"


class PackHost:
    """Reads the registry and MDP packs from a repo layout. All cached."""

    def __init__(self, repo_root: Path):
        self.repo_root = Path(repo_root)
        self.registry_dir = self.repo_root / "registry" / "museums"
        self.packs_root = self.repo_root / "packs"
        self._cache: dict[tuple, object] = {}
        self._lock = threading.RLock()  # loaders may recurse (pack_root → registry)

    # -- cached file loading -------------------------------------------------

    def _cached(self, key: tuple, loader):
        with self._lock:
            if key not in self._cache:
                self._cache[key] = loader()
            return self._cache[key]

    def registry_entries(self) -> list[dict]:
        def load():
            entries = []
            for f in sorted(self.registry_dir.glob("*.json")):
                entries.append(json.loads(f.read_text("utf-8")))
            return entries
        return self._cached(("registry",), load)

    def registry_entry(self, museum_id: str) -> dict:
        for entry in self.registry_entries():
            if entry.get("museum_id") == museum_id:
                return entry
        raise ApiError(404, "museum_unknown",
                       f"no registry entry for museum '{museum_id}'",
                       known=[e["museum_id"] for e in self.registry_entries()])

    def pack_root(self, museum_id: str) -> Path:
        entry = self.registry_entry(museum_id)
        return self.repo_root / entry["pack"]["location"]

    def manifest(self, museum_id: str) -> dict:
        def load():
            p = self.pack_root(museum_id) / "manifest.json"
            return json.loads(p.read_text("utf-8"))
        return self._cached(("manifest", museum_id), load)

    def catalog(self, museum_id: str) -> dict:
        def load():
            p = self.pack_root(museum_id) / "narrative" / "catalog.json"
            if not p.is_file():
                return {"artworks": []}
            return json.loads(p.read_text("utf-8"))
        return self._cached(("catalog", museum_id), load)

    def routes(self, museum_id: str) -> dict:
        def load():
            p = self.pack_root(museum_id) / "narrative" / "routes.json"
            if not p.is_file():
                return {"routes": []}
            return json.loads(p.read_text("utf-8"))
        return self._cached(("routes", museum_id), load)

    def licenses(self, museum_id: str) -> dict:
        def load():
            p = self.pack_root(museum_id) / "licenses" / "index.json"
            return json.loads(p.read_text("utf-8"))
        return self._cached(("licenses", museum_id), load)

    # -- domain helpers ------------------------------------------------------

    def languages(self, museum_id: str) -> list[str]:
        return self.manifest(museum_id).get("languages", [])

    def artwork_by_accession(self, museum_id: str, accession: str) -> dict | None:
        for a in self.catalog(museum_id).get("artworks", []):
            if a.get("accession_number") == accession:
                return a
        return None

    def narrative_source(self, museum_id: str, accession: str, lang: str) -> str | None:
        """Relative pack path of the narrative text, via routes.json first,
        then a direct narrative/<lang>/<accession>.md check. None if absent."""
        for route in self.routes(museum_id).get("routes", []):
            for stop in route.get("stops", []):
                if stop.get("artwork") == accession:
                    rel = (stop.get("narrative") or {}).get(lang)
                    if rel and (self.pack_root(museum_id) / "narrative" / rel).is_file():
                        return f"narrative/{rel}"
        direct = f"narrative/{lang}/{accession}.md"
        if (self.pack_root(museum_id) / direct).is_file():
            return direct
        return None

    def routes_for(self, museum_id: str, accession: str) -> list[dict]:
        out = []
        for route in self.routes(museum_id).get("routes", []):
            stops = route.get("stops", [])
            for i, stop in enumerate(stops):
                if stop.get("artwork") == accession:
                    out.append({
                        "route_id": route.get("id"),
                        "title": route.get("title"),
                        "stop_index": i,
                        "stop_total": len(stops),
                    })
        return out

    def license_entry(self, museum_id: str, relpath: str) -> dict | None:
        return self.licenses(museum_id).get("entries", {}).get(relpath)

    def media_for(self, museum_id: str, accession: str) -> str | None:
        """Pack-relative media path for an artwork. Catalog `media` field wins;
        otherwise fall back to an accession-named file in media/ (some packs
        key media by accession without a catalog field)."""
        art = self.artwork_by_accession(museum_id, accession)
        rel = (art or {}).get("media")
        if rel:
            return rel
        media_dir = self.pack_root(museum_id) / "media"
        for f in sorted(media_dir.glob(accession + ".*")):
            if f.is_file():
                return f"media/{f.name}"
        return None


# -- capability negotiation (design §3) --------------------------------------


def _satisfies(server_caps: list[str], requirement: str) -> list[str]:
    """Server capabilities whose 2-segment axis matches `requirement`."""
    hits = []
    for cap in server_caps:
        segs = cap.split("@")[0].split(".")
        if len(segs) < 2:
            continue
        prefix = ".".join(segs[:2])
        if prefix == requirement:
            hits.append(cap)
    return hits


def negotiate(host: PackHost, museum_id: str, body: dict,
              extension: "ExtensionHost | None" = None) -> dict:
    manifest = host.manifest(museum_id)
    caps = manifest.get("capabilities", {})
    server_caps = list(caps.get("serves", [])) + list(caps.get("serves_ext", []))
    hosting = caps.get("hosting")  # null on shared/baseline-only packs

    if extension is not None:
        # 扩展口：能力注册适配（narrative-stack 注册表 → serve 端能力面）。
        # 只增不改：注册能力并入能力面（已声明的不重复），响应形状不变、
        # 只多一个 extension 块——客户端零改动（INV-1 守门）。
        for cap in extension.registered(museum_id):
            if cap not in server_caps:
                server_caps.append(cap)

    client_caps = body.get("capabilities")
    if not isinstance(client_caps, list) or not all(isinstance(c, str) for c in client_caps):
        raise ApiError(400, "bad_capabilities",
                       "body must be {\"capabilities\": [\"<cap>\", ...]} with string entries")

    negotiated: dict[str, dict] = {}
    missing: list[str] = []
    degraded = False
    for cap in client_caps:
        if cap.startswith("client."):
            requirements = CLIENT_CAPABILITY_REQUIREMENTS.get(cap)
            if requirements is None:
                negotiated[cap] = {
                    "status": "unknown",
                    "detail": "not in the server requirement table; treated as unsatisfied",
                }
                missing.append(cap)
                continue
            satisfied = [r for r in requirements if _satisfies(server_caps, r)]
            if satisfied:
                served_by = sorted({c for r in satisfied for c in _satisfies(server_caps, r)})
                negotiated[cap] = {"status": "granted", "served_by": served_by}
            else:
                # Design §3: 缺能力即拒或降级到基线档——降级必须显式。
                negotiated[cap] = {
                    "status": "downgraded",
                    "requires": [f"{r}.*" for r in requirements],
                    "served_by": _satisfies(server_caps, "mdv.baseline") or [],
                    "detail": "extended capability not served here; baseline offered instead",
                }
                missing.extend(requirements)
                degraded = True
        else:
            # A server-axis capability declared directly: pure intersection.
            if _satisfies(server_caps, cap):
                negotiated[cap] = {"status": "granted", "served_by": _satisfies(server_caps, cap)}
            else:
                negotiated[cap] = {"status": "missing", "requires": [cap], "served_by": []}
                missing.append(cap)

    result = {
        "museum_id": museum_id,
        "pack_id": manifest.get("pack_id"),
        "mdp": manifest.get("mdp"),
        "hosting": hosting,
        "server_capabilities": server_caps,
        "negotiated": negotiated,
        "missing": sorted(set(missing)),
        "degraded": degraded,
        "inv2": {
            "read_only": True,
            "note": ("baseline and extended tiers host the same pack bytes; "
                     "extended mounts generation on top, pack content unchanged"),
        },
    }
    if extension is not None:
        result["extension"] = {
            "mounted": True,
            "topology": extension.topology(museum_id),
            "provider": extension.provider_name,
            "registered": extension.registered(museum_id),
            "generation": f"POST /museums/{museum_id}/generate",
        }
    return result


# -- position lookup (minimal; S3 keeps the location infrastructure) ----------


def position_lookup(host: PackHost, museum_id: str, query: dict) -> dict:
    langs = host.languages(museum_id)
    lang = (query.get("lang") or [None])[0]
    lang_defaulted = False
    if lang is None:
        if not langs:
            raise ApiError(400, "no_languages", "pack declares no languages")
        lang = langs[0]
        lang_defaulted = True
    if lang not in langs:
        raise ApiError(400, "lang_unsupported",
                       f"language '{lang}' not declared by pack", supported=langs)

    accession = (query.get("artwork") or [None])[0]
    room = (query.get("room") or [None])[0]
    position = (query.get("position") or [None])[0]

    if accession:
        art = host.artwork_by_accession(museum_id, accession)
        if art is None:
            raise ApiError(404, "artwork_unknown",
                           f"no artwork '{accession}' in pack catalog")
        artworks = [art]
        selector = {"artwork": accession}
    elif room:
        artworks = [a for a in host.catalog(museum_id).get("artworks", [])
                    if a.get("on_display") == room]
        if not artworks:
            known = sorted({a.get("on_display") for a in
                            host.catalog(museum_id).get("artworks", [])
                            if a.get("on_display")})
            raise ApiError(404, "room_unknown",
                           f"no artworks on display at '{room}'", rooms=known)
        selector = {"room": room}
    elif position:
        # Reserved slot: S3 wires real geolocation; explicit 501, not silent.
        raise ApiError(501, "position_not_implemented",
                       "position parameter reserved for S3 location infrastructure; "
                       "use artwork= or room= for now", position=position)
    else:
        raise ApiError(422, "no_selector",
                       "supply one of: artwork=<accession>, room=<label>, position=<lat,lon>")

    entries = []
    license_missing: list[str] = []
    for art in artworks:
        acc = art["accession_number"]
        media = []
        rel = host.media_for(museum_id, acc)
        if rel:
            entry = host.license_entry(museum_id, rel)
            if entry is None:
                license_missing.append(rel)
            media.append({
                "pack_path": rel,
                "url": f"/media/{museum_id}/{Path(rel).name}",
                "license": entry,
            })
        src = host.narrative_source(museum_id, acc, lang)
        narrative = None
        if src:
            text = (host.pack_root(museum_id) / src).read_text("utf-8")
            narrative = {
                "lang": lang,
                "pack_path": src,
                "text": text,
                "license": host.license_entry(museum_id, src),
            }
        entries.append({
            "artwork": art,
            "media": media,
            "narrative": narrative,
            "narrative_available": src is not None,
            "routes": host.routes_for(museum_id, acc),
        })

    # INV-3: a touched leaf without a license entry is a hard fail, not a
    # silently bare file.
    if license_missing:
        raise ApiError(422, "license_missing",
                       "INV-3: no licenses/index.json entry for requested media",
                       missing_paths=license_missing)

    return {
        "museum_id": museum_id,
        "selector": selector,
        "lang": lang,
        "lang_defaulted": lang_defaulted,
        "entries": entries,
    }


# -- HTTP plumbing -----------------------------------------------------------


def _send_json(handler: "Handler", status: int, obj: dict) -> None:
    body = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", JSON_DOC)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _send_error(handler: "Handler", err: ApiError) -> None:
    obj = {"error": err.code, "detail": err.detail, **err.extra}
    _send_json(handler, err.status, obj)


class Handler(BaseHTTPRequestHandler):
    host: PackHost  # injected by make_handler
    web_root: Path  # injected by make_handler (None disables /app)
    extension: "ExtensionHost | None"  # injected by make_handler (None = 基线档)

    server_version = "openmuseum-reference-serve/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep test output quiet; real runs opt in
        if getattr(self.server, "verbose", False):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # -- routing ----------------------------------------------------------

    def do_GET(self):  # noqa: N802
        try:
            self._route("GET")
        except (ApiError, ExtensionError) as e:
            _send_error(self, e)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):  # noqa: N802
        try:
            self._route("POST")
        except (ApiError, ExtensionError) as e:
            _send_error(self, e)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            raise ApiError(400, "bad_json", "request body must be a JSON object")
        return body

    def _route(self, method: str) -> None:
        parsed = urlparse(self.path)
        parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
        query = parse_qs(parsed.query)
        host = self.host

        if not parts:
            doc = {
                "service": "openmuseum-reference-serve",
                "tier": "baseline",
                "inv4": "all bytes served from local packs/; no runtime upstream proxy",
                "endpoints": {
                    "registry": "GET /registry",
                    "registry_entry": "GET /registry/<museum_id>",
                    "manifest": "GET /museums/<museum_id>/manifest",
                    "narrative_index": "GET /museums/<museum_id>/narrative",
                    "narrative_text": "GET /museums/<museum_id>/narrative/<accession>?lang=<lang>",
                    "artwork": "GET /museums/<museum_id>/artworks/<accession>",
                    "licenses": "GET /museums/<museum_id>/licenses",
                    "position": "GET /museums/<museum_id>/position?artwork=|room=|position=&lang=",
                    "negotiate": "POST /museums/<museum_id>/negotiate",
                    "media": "GET /media/<museum_id>/<relpath>",
                    "web_client": "GET /app (zero-build SPA mount of clients/web/)",
                    "glasses_client": "GET /glasses (zero-build SPA mount of clients/glasses/)",
                },
            }
            if self.extension is not None:
                # 扩展档自述：端点面 additive（基线条目原样保留，INV-1）。
                doc["tier"] = "baseline+extension"
                doc["extension"] = {"mounted": True,
                                      "provider": self.extension.provider_name}
                doc["endpoints"].update({
                    "extension_self": "GET /museums/<museum_id>/extension",
                    "generate": "POST /museums/<museum_id>/generate",
                    "generated": "GET /museums/<museum_id>/generated?state=",
                    "review": "POST /museums/<museum_id>/review",
                    "ingest": "POST /museums/<museum_id>/ingest",
                })
            _send_json(self, 200, doc)
            return

        # GET /registry and GET /registry/<id> — museum discovery
        if parts[0] == "registry":
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "registry is read-only")
            if len(parts) == 1:
                _send_json(self, 200, {
                    "count": len(host.registry_entries()),
                    "museums": host.registry_entries(),
                })
                return
            if len(parts) == 2:
                _send_json(self, 200, host.registry_entry(parts[1]))
                return
            raise ApiError(404, "not_found", f"no route for /{parts[0]}/...")

        # GET /media/<museum_id>/<relpath> — pack media, static
        if parts[0] == "media" and len(parts) >= 3:
            self._serve_media(parts[1], "/".join(parts[2:]))
            return

        # GET /glasses[/<file>] — 零构建眼镜端客户端静态挂载（clients/glasses/）。
        # 与 /app 同机制：无尾斜杠 301 规范化，未知子路径兜底回入口页。
        if parts[0] == "glasses":
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "/glasses is a GET")
            if len(parts) == 1 and parsed.path == "/glasses":
                self.send_response(301)
                self.send_header("Location", "/glasses/" + (("?" + parsed.query) if parsed.query else ""))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._serve_client("glasses", parts[1:], "glasses_root")
            return

        # GET /app[/<file>] — 零构建手机 Web 客户端静态挂载（clients/web/）。
        # 无尾斜杠的 /app 重定向到 /app/，让相对模块/样式路径按目录解析
        # （否则 index.html 里的 app.js 会解成 /app.js 而非 /app/app.js）。
        if parts[0] == "app":
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "/app is a GET")
            parsed = urlparse(self.path)
            if len(parts) == 1 and parsed.path == "/app":
                self.send_response(301)
                self.send_header("Location", "/app/" + (("?" + parsed.query) if parsed.query else ""))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._serve_client("app", parts[1:], "web_root")
            return

        if parts[0] != "museums" or len(parts) < 2:
            raise ApiError(404, "not_found", f"no route for {self.path}")
        museum_id, rest = parts[1], parts[2:]

        # GET /museums/<id>/manifest
        if not rest:
            raise ApiError(404, "not_found", f"no route for /museums/{museum_id}")
        if rest == ["manifest"]:
            host.registry_entry(museum_id)  # 404 on unknown museum
            _send_json(self, 200, host.manifest(museum_id))
            return
        if rest == ["licenses"]:
            host.registry_entry(museum_id)
            _send_json(self, 200, host.licenses(museum_id))
            return
        if rest == ["narrative"]:
            host.registry_entry(museum_id)
            _send_json(self, 200, self._narrative_index(museum_id))
            return
        if rest == ["position"]:
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "position lookup is a GET")
            host.registry_entry(museum_id)
            _send_json(self, 200, position_lookup(host, museum_id, query))
            return
        if rest == ["negotiate"]:
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "negotiate is a POST")
            host.registry_entry(museum_id)
            body = self._read_json_body()
            _send_json(self, 200, negotiate(host, museum_id, body, self.extension))
            return

        # -- 扩展档路由（仅挂载时存在；关掉即基线档，S2 行为逐字节一致）----
        if self.extension is not None:
            ext = self.extension
            if rest == ["extension"]:
                if method != "GET":
                    raise ApiError(405, "method_not_allowed",
                                     "/extension is a GET")
                _send_json(self, 200, ext.self_description(museum_id))
                return
            if rest == ["generate"]:
                if method != "POST":
                    raise ApiError(405, "method_not_allowed",
                                     "generate is a POST")
                host.registry_entry(museum_id)
                _send_json(self, 200,
                             generate_response(host, ext, museum_id,
                                                  self._read_json_body()))
                return
            if rest == ["generated"]:
                if method != "GET":
                    raise ApiError(405, "method_not_allowed",
                                     "/generated is a GET")
                host.registry_entry(museum_id)
                state_q = (query.get("state") or [None])[0]
                if state_q is not None and state_q not in (
                        "pending", "approved", "rejected"):
                    raise ExtensionError(400, "bad_state",
                                           f"state must be one of "
                                           "pending|approved|rejected",
                                           supported=["pending", "approved",
                                                        "rejected"])
                entries = ext.gate.list(museum_id, state_q)
                _send_json(self, 200, {
                    "museum_id": museum_id,
                    "state": state_q,
                    "count": len(entries),
                    "entries": entries,
                })
                return
            if rest == ["review"]:
                if method != "POST":
                    raise ApiError(405, "method_not_allowed",
                                     "review is a POST")
                host.registry_entry(museum_id)
                body = self._read_json_body()
                review_id = body.get("review_id")
                if not review_id or not isinstance(review_id, str):
                    raise ExtensionError(422, "no_review_id",
                                           "supply \"review_id\": \"<id>\" "
                                           "in the body")
                reviewer = body.get("reviewer")
                if not reviewer or not isinstance(reviewer, str):
                    raise ExtensionError(422, "no_reviewer",
                                           "supply \"reviewer\": \"<name>\" "
                                           "in the body (curator identity)")
                _send_json(self, 200,
                             ext.gate.decide(review_id,
                                                body.get("decision"), reviewer))
                return
            if rest == ["ingest"]:
                if method != "POST":
                    raise ApiError(405, "method_not_allowed",
                                     "ingest is a POST")
                host.registry_entry(museum_id)  # 404 museum_unknown
                _send_json(self, 200, ext.hub(museum_id, refresh=True))
                return
        if rest[0] == "artworks" and len(rest) == 2:
            host.registry_entry(museum_id)
            art = host.artwork_by_accession(museum_id, rest[1])
            if art is None:
                raise ApiError(404, "artwork_unknown",
                               f"no artwork '{rest[1]}' in pack catalog")
            rel = host.media_for(museum_id, rest[1])
            entry = host.license_entry(museum_id, rel) if rel else None
            _send_json(self, 200, {
                "museum_id": museum_id,
                "artwork": art,
                "media": {
                    "pack_path": rel,
                    "url": f"/media/{museum_id}/{Path(rel).name}" if rel else None,
                    "license": entry,
                },
                "narrative_languages": {
                    lang: host.narrative_source(museum_id, rest[1], lang)
                    for lang in host.languages(museum_id)
                },
            })
            return
        if rest[0] == "narrative" and len(rest) == 2:
            host.registry_entry(museum_id)
            lang_q = (query.get("lang") or [None])[0]
            langs = host.languages(museum_id)
            lang = lang_q or (langs[0] if langs else None)
            lang_defaulted = lang_q is None
            if lang not in langs:
                raise ApiError(400, "lang_unsupported",
                               f"language '{lang_q}' not declared by pack", supported=langs)
            src = host.narrative_source(museum_id, rest[1], lang)
            if src is None:
                raise ApiError(404, "narrative_unavailable",
                               f"no '{lang}' narrative for artwork '{rest[1]}'",
                               lang_available_hint=host.narrative_source(museum_id, rest[1], langs[0] if langs else lang))
            _send_json(self, 200, {
                "museum_id": museum_id,
                "accession": rest[1],
                "lang": lang,
                "lang_defaulted": lang_defaulted,
                "pack_path": src,
                "text": (host.pack_root(museum_id) / src).read_text("utf-8"),
                "license": host.license_entry(museum_id, src),
            })
            return
        raise ApiError(404, "not_found", f"no route for /museums/{museum_id}/{'+'.join(rest)}")

    # -- handlers ----------------------------------------------------------

    def _narrative_index(self, museum_id: str) -> dict:
        routes_doc = self.host.routes(museum_id)
        langs = self.host.languages(museum_id)
        stops = []
        for route in routes_doc.get("routes", []):
            for stop in route.get("stops", []):
                acc = stop.get("artwork")
                stops.append({
                    "route_id": route.get("id"),
                    "title": route.get("title"),
                    "artwork": acc,
                    "narrative": {
                        lang: self.host.narrative_source(museum_id, acc, lang)
                        for lang in langs
                    },
                })
        return {
            "museum_id": museum_id,
            "languages": langs,
            "routes": routes_doc.get("routes", []),
            "stops": stops,
        }

    def _serve_client(self, mount: str, rest: list[str], root_attr: str) -> None:
        """Static mount of a zero-build client (/app → clients/web/, /glasses →
        clients/glasses/). Files are served byte-for-byte; unknown subpaths fall
        back to the SPA index (single-page app routes client-side via #/hash),
        a classic zero-build SPA trick."""
        web_root = getattr(self, root_attr, None)
        if web_root is None:
            raise ApiError(404, "not_found", f"/{mount} not mounted (no clients/{mount}/)")
        base = web_root.resolve()
        if rest:
            target = (base / "/".join(rest)).resolve()
            if target.is_relative_to(base) and target.is_file():
                self._send_static(target)
                return
        index = base / WEB_INDEX_NAME
        if not index.is_file():
            raise ApiError(404, "not_found", f"no index.html in {web_root}")
        self._send_static(index, spa=True)

    def _send_static(self, path: Path, spa: bool = False) -> None:
        ctype = WEB_MIME_FALLBACK.get(path.suffix.lower()) or \
            mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith(("application/json", "text/")) and "charset" not in ctype:
            ctype += "; charset=utf-8"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # 入口页不缓存死（客户端要能即时更新）；构建产物不存在，无指纹件。
        if not spa:
            self.send_header("Cache-Control", "public, max-age=300")
        self.end_headers()
        self.wfile.write(data)

    def _serve_media(self, museum_id: str, relpath: str) -> None:
        pack = self.host.pack_root(museum_id)  # 404 unknown museum
        media_root = (pack / "media").resolve()
        target = (media_root / relpath).resolve()
        if not target.is_relative_to(media_root) or not target.is_file():
            raise ApiError(404, "media_not_found",
                           f"no media file '{relpath}' in pack '{museum_id}'")
        ctype = CONTENT_TYPES.get(target.suffix.lower()) or \
            mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("application/json") or ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # Pack media is version-pinned (manifest.versions.media sha256): the
        # same path always means the same bytes, so clients may cache hard.
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.send_header("X-Pack-Media", "1")
        self.end_headers()
        self.wfile.write(data)


def make_handler(host: PackHost, web_root: Path | None = None,
                 glasses_root: Path | None = None,
                 extension: "ExtensionHost | None" = None) -> type[Handler]:
    return type("BoundHandler", (Handler,),
                {"host": host, "web_root": web_root,
                 "glasses_root": glasses_root, "extension": extension})


# -- entrypoints -------------------------------------------------------------


def create_server(repo_root: Path | str, host: str = "127.0.0.1", port: int = 0,
                  verbose: bool = False, web_root: Path | str | None = None,
                  glasses_root: Path | str | None = None,
                  extension: bool = False,
                  gateway_endpoint: str | None = None) -> ThreadingHTTPServer:
    """Build the server (does not serve yet). port=0 picks a free port —
    tests use this to run in-process. web_root/glasses_root default to
    <repo>/clients/web and <repo>/clients/glasses when present (zero-build SPA
    mounts at /app and /glasses). extension=True mounts the extended tier
    (S4): narrative-stack capability registration + hub ingest + curator
    gate + generation; gateway_endpoint points the generation layer at a
    narrative-stack gateway (OpenAI-compatible) instead of the zero-GPU
    stub provider."""
    root = Path(repo_root)
    if web_root is None:
        default = root / "clients" / "web"
        web_root = default if default.is_dir() else None
    if glasses_root is None:
        gdefault = root / "clients" / "glasses"
        glasses_root = gdefault if gdefault.is_dir() else None
    pack_host = PackHost(root)
    ext = ExtensionHost(pack_host, gateway_endpoint) if extension else None
    httpd = ThreadingHTTPServer((host, port), make_handler(
        pack_host,
        Path(web_root) if web_root else None,
        Path(glasses_root) if glasses_root else None,
        ext,
    ))
    httpd.daemon_threads = True
    httpd.verbose = verbose
    return httpd


def serve_in_background(repo_root: Path | str, host: str = "127.0.0.1", port: int = 0,
                        verbose: bool = False, web_root: Path | str | None = None,
                        glasses_root: Path | str | None = None,
                        extension: bool = False,
                        gateway_endpoint: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    httpd = create_server(repo_root, host, port, verbose, web_root, glasses_root,
                          extension, gateway_endpoint)
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.1},
                         daemon=True)
    t.start()
    addr, real_port = httpd.server_address[0], httpd.server_address[1]
    return httpd, f"http://{addr}:{real_port}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(REPO_ROOT_DEFAULT),
                    help="repo root containing registry/ and packs/ (default: this repo)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--web-root", default=None,
                    help="zero-build SPA mount for /app (default: <root>/clients/web if present)")
    ap.add_argument("--glasses-root", default=None,
                    help="zero-build SPA mount for /glasses (default: <root>/clients/glasses if present)")
    ap.add_argument("--extension", action="store_true",
                    help="mount the extended tier (S4): capability registration "
                           "+ hub ingest + curator gate + generation (stub, zero GPU)")
    ap.add_argument("--gateway-endpoint", default=None,
                    help="narrative-stack gateway OpenAI-compatible endpoint "
                           "(real-GPU path; default: zero-GPU stub provider)")
    ap.add_argument("--verbose", action="store_true", help="log each request")
    args = ap.parse_args(argv)
    httpd = create_server(args.root, args.host, args.port, args.verbose,
                          args.web_root, args.glasses_root,
                          args.extension, args.gateway_endpoint)
    addr, port = httpd.server_address[0], httpd.server_address[1]
    mounted = Path(args.web_root) if args.web_root else Path(args.root) / "clients" / "web"
    gmounted = Path(args.glasses_root) if args.glasses_root else Path(args.root) / "clients" / "glasses"
    tier = "baseline + extended" if args.extension else "baseline"
    print(f"openmuseum reference serve ({tier} tiers) on http://{addr}:{port}")
    print(f"  repo root: {args.root}")
    if args.extension:
        print(f"  extension: mounted (provider: "
              f"{args.gateway_endpoint or 'stub, zero GPU'})")
    print(f"  web client: {'/app -> ' + str(mounted) if mounted.is_dir() else '/app not mounted (no clients/web/ found)'}")
    print(f"  glasses client: {'/glasses -> ' + str(gmounted) if gmounted.is_dir() else '/glasses not mounted (no clients/glasses/ found)'}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())