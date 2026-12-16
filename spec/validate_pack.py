#!/usr/bin/env python3
"""MDP pack validator — five intake gates (design §2.3). Python 3 stdlib only.

Usage:
    python3 spec/validate_pack.py <pack-dir> [<pack-dir> ...]

Gates (per pack):
    1  schema            manifest.json valid against spec/manifest.schema.json,
                         licenses/index.json against spec/licenses-index.schema.json,
                         mdp version in the supported range.
    2  license coverage  every leaf under media/ and narrative/ has an entry in
                         licenses/index.json (four license states).
    3  media integrity   content-addressed hashes recomputable for every local
                         media leaf; url-form entries must carry a valid https url;
                         manifest versions.media digest recomputable.
    4  language closure  narrative/routes.json exists; each stop has narration in
                         at least one declared language that exists on disk; every
                         declared language is actually used by some stop.
    5  capabilities      serves_ext non-empty => hosting required and valid;
                         capability names follow <axis>.<capability>.<variant>[@<museum>]
                         (2-segment mdv.* allowed); @museum tag must equal museum.id.

Exit code: 0 only if every pack passes every gate. One red anywhere => exit 1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SPEC_DIR = Path(__file__).resolve().parent
SUPPORTED_MDP = ("0.1",)  # client-supported minor line; patch-agnostic

GATE_NAMES = {
    1: "schema",
    2: "license-coverage",
    3: "media-integrity",
    4: "language-closure",
    5: "capabilities",
}


# ---------------------------------------------------------------------------
# Minimal JSON Schema checker (draft-07 subset: no external dependencies).
# Supports: type (string/array of), required, properties, patternProperties,
# additionalProperties(bool), items, enum, const, pattern, minLength,
# minItems, anyOf(list of schemas). Unknown keywords are ignored.
# ---------------------------------------------------------------------------

def _type_ok(value, spec) -> bool:
    types = spec if isinstance(spec, list) else [spec]
    for t in types:
        if t == "object" and isinstance(value, dict):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "string" and isinstance(value, str):
            return True
        if t == "boolean" and isinstance(value, bool):
            return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if t == "null" and value is None:
            return True
    return False


def check_schema(instance, schema, path="$") -> list[str]:
    errors: list[str] = []
    if "type" in schema and not _type_ok(instance, schema["type"]):
        return [f"{path}: expected type {schema['type']}, got {type(instance).__name__}"]
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum {schema['enum']}")
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if isinstance(instance, str):
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: {instance!r} does not match pattern {schema['pattern']}")
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "items" in schema:
            for i, el in enumerate(instance):
                errors += check_schema(el, schema["items"], f"{path}[{i}]")
    if isinstance(instance, dict):
        for req in schema.get("required", []):
            if req not in instance:
                errors.append(f"{path}: missing required field '{req}'")
        props = schema.get("properties", {})
        pprops = schema.get("patternProperties", {})
        for key, sub in instance.items():
            matched = False
            if key in props:
                errors += check_schema(sub, props[key], f"{path}.{key}")
                matched = True
            for pat, pschema in pprops.items():
                if re.search(pat, key):
                    errors += check_schema(sub, pschema, f"{path}.{key}")
                    matched = True
            if not matched and schema.get("additionalProperties") is False:
                errors.append(f"{path}: additional property '{key}' not allowed")
        if "anyOf" in schema and not any(
            not check_schema(instance, alt, path) for alt in schema["anyOf"]
        ):
            errors.append(f"{path}: matches none of the anyOf branches")
    return errors


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def media_digest(entries: dict) -> str:
    """Digest over media entries: sha256 of sorted '<path>:<hash>' lines."""
    lines = sorted(
        f"{p}:{e['sha256'].split(':')[-1]}"
        for p, e in entries.items()
        if p.startswith("media/") and e.get("sha256")
    )
    return "sha256:" + hashlib.sha256("\n".join(lines).encode()).hexdigest()


def leaves(root: Path, sub: str) -> list[str]:
    base = root / sub
    if not base.is_dir():
        return []
    return sorted(
        str(p.relative_to(root)) for p in base.rglob("*") if p.is_file()
    )


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------

def gate1_schema(pack: Path, manifest, licenses_doc, spec_errors: dict) -> list[str]:
    errors: list[str] = []
    schema = json.loads((SPEC_DIR / "manifest.schema.json").read_text())
    errors += [f"manifest {e}" for e in check_schema(manifest, schema)]
    lschema = json.loads((SPEC_DIR / "licenses-index.schema.json").read_text())
    errors += [f"licenses/index {e}" for e in check_schema(licenses_doc, lschema)]
    mdp = manifest.get("mdp", "")
    minor = ".".join(mdp.split(".")[:2])
    if minor not in SUPPORTED_MDP:
        errors.append(f"manifest.mdp: version {mdp!r} outside supported range {SUPPORTED_MDP}")
    return errors


def gate2_license_coverage(pack: Path, manifest, licenses_doc) -> list[str]:
    errors: list[str] = []
    entries = licenses_doc.get("entries", {})
    for sub in ("media", "narrative"):
        for leaf in leaves(pack, sub):
            if leaf not in entries:
                errors.append(f"{leaf}: no entry in licenses/index.json")
    for path, entry in entries.items():
        lic = entry.get("license")
        if lic not in ("CC0", "CC-BY", "restricted", "custom"):
            errors.append(f"licenses/index.json {path}: license {lic!r} not one of four states")
    return errors


def gate3_media_integrity(pack: Path, manifest, licenses_doc) -> list[str]:
    errors: list[str] = []
    entries = licenses_doc.get("entries", {})
    for path, entry in entries.items():
        declared = entry.get("sha256")
        on_disk = pack / path
        if declared and on_disk.is_file():
            actual = sha256_file(on_disk)
            if declared.split(":")[-1] != actual:
                errors.append(f"{path}: declared sha256 {declared} != recomputed sha256:{actual}")
        if path.startswith("media/") and on_disk.is_file() and not declared:
            errors.append(f"{path}: local media leaf without sha256")
        if declared and not on_disk.exists() and not entry.get("url"):
            errors.append(f"{path}: sha256 declared but no local file and no url descriptor")
        if entry.get("url") and not str(entry.get("url", "")).startswith("https://"):
            errors.append(f"{path}: url-form entry url must be https")
    # manifest versions.media digest
    declared_digest = manifest.get("versions", {}).get("media")
    if declared_digest:
        actual = media_digest(entries)
        if actual != declared_digest:
            errors.append(f"manifest.versions.media: {declared_digest} != recomputed {actual}")
    return errors


def gate4_language_closure(pack: Path, manifest) -> list[str]:
    errors: list[str] = []
    languages = manifest.get("languages", [])
    routes_path = pack / "narrative" / "routes.json"
    if not routes_path.is_file():
        return ["narrative/routes.json: missing (v0 packs must declare at least one route)"]
    try:
        routes = json.loads(routes_path.read_text())
    except json.JSONDecodeError as e:
        return [f"narrative/routes.json: unparsable ({e})"]
    if not isinstance(routes, dict) or not isinstance(routes.get("routes"), list):
        return ["narrative/routes.json: expected {routes: [{id, stops: [...]}]}"]
    stops = [
        s
        for r in routes["routes"]
        if isinstance(r, dict)
        for s in (r.get("stops") or [])
        if isinstance(s, dict)
    ]
    if not stops:
        errors.append("narrative/routes.json: no stops in any route")
    used = set()
    for i, stop in enumerate(stops):
        narr = stop.get("narrative", {})
        available = {
            lang: path for lang, path in narr.items() if (pack / "narrative" / path).is_file()
        }
        declared_avail = available.keys() & set(languages)
        if not declared_avail:
            errors.append(
                f"route stop #{i} ({stop.get('artwork', '?')}): no on-disk narration in declared languages {sorted(languages)}"
            )
        used |= set(narr.keys()) & set(languages)
    unused = set(languages) - used
    if unused:
        errors.append(f"declared languages {sorted(unused)} used by no route stop")
    return errors


def gate5_capabilities(pack: Path, manifest) -> list[str]:
    errors: list[str] = []
    caps = manifest.get("capabilities", {})
    serves_ext = caps.get("serves_ext", [])
    hosting = caps.get("hosting")
    if serves_ext and not hosting:
        errors.append("capabilities.serves_ext non-empty but capabilities.hosting missing")
    if hosting and hosting not in ("shared", "dedicated"):
        errors.append(f"capabilities.hosting: {hosting!r} not shared|dedicated")
    museum_id = manifest.get("museum", {}).get("id")
    cap_re = re.compile(r"^[a-z][a-z0-9_-]*(\.[a-z0-9_-]+){1,2}(@[a-z][a-z0-9-]*)?$")
    for key in ("serves", "serves_ext"):
        for cap in caps.get(key, []):
            if not cap_re.match(cap):
                errors.append(f"capabilities.{key}: {cap!r} violates grammar <axis>.<capability>.<variant>[@<museum>]")
                continue
            if "@" in cap:
                tag = cap.split("@", 1)[1]
                if tag != museum_id:
                    errors.append(
                        f"capabilities.{key}: {cap!r} museum tag @{tag} does not match museum.id {museum_id!r}"
                    )
            elif cap.startswith("persona."):
                # 2-segment persona.<museum> form: capability slot is the museum id
                tag = cap.split(".", 1)[1]
                if tag != museum_id:
                    errors.append(
                        f"capabilities.{key}: {cap!r} persona slot {tag!r} does not match museum.id {museum_id!r}"
                    )
    return errors


GATES = [gate1_schema, gate2_license_coverage, gate3_media_integrity, gate4_language_closure, gate5_capabilities]


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def validate_pack(pack: Path) -> dict[int, list[str]]:
    results: dict[int, list[str]] = {}
    manifest, licenses_doc = {}, {}
    loaded = {"manifest": False, "licenses": False}
    load_errors: list[str] = []
    manifest_path = pack / "manifest.json"
    licenses_path = pack / "licenses" / "index.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text())
            loaded["manifest"] = True
        except json.JSONDecodeError as e:
            load_errors.append(f"manifest.json: unparsable ({e})")
    else:
        load_errors.append("manifest.json: missing")
    if licenses_path.is_file():
        try:
            licenses_doc = json.loads(licenses_path.read_text())
            loaded["licenses"] = True
        except json.JSONDecodeError as e:
            load_errors.append(f"licenses/index.json: unparsable ({e})")
    else:
        load_errors.append("licenses/index.json: missing")

    if load_errors:
        results[1] = load_errors
    if loaded["manifest"]:
        results[1] = results.get(1, []) + gate1_schema(pack, manifest, licenses_doc, {})
    if loaded["manifest"] and loaded["licenses"]:
        results[2] = gate2_license_coverage(pack, manifest, licenses_doc)
        results[3] = gate3_media_integrity(pack, manifest, licenses_doc)
    else:
        why = "manifest or licenses/index.json could not be loaded"
        results[2] = [f"gate skipped: {why}"]
        results[3] = [f"gate skipped: {why}"]
    if loaded["manifest"]:
        results[4] = gate4_language_closure(pack, manifest)
        results[5] = gate5_capabilities(pack, manifest)
    else:
        results[4] = ["gate skipped: manifest could not be loaded"]
        results[5] = ["gate skipped: manifest could not be loaded"]
    return results


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("packs", nargs="+", type=Path, help="pack directories to validate")
    ap.add_argument("--quiet", action="store_true", help="only print failures")
    args = ap.parse_args(argv)

    all_green = True
    for pack in args.packs:
        pack = pack.resolve()
        if not pack.is_dir():
            print(f"[RED] {pack}: not a directory")
            all_green = False
            continue
        results = validate_pack(pack)
        pack_green = all(not errs for errs in results.values())
        all_green &= pack_green
        head = "GREEN" if pack_green else "RED  "
        print(f"[{head}] {pack}")
        for gate_id, errors in results.items():
            status = "ok  " if not errors else "FAIL"
            print(f"  gate {gate_id} {GATE_NAMES[gate_id]:<18} {status}")
            if errors and not args.quiet:
                for e in errors[:20]:
                    print(f"        - {e}")
                if len(errors) > 20:
                    print(f"        ... and {len(errors) - 20} more")
    print("RESULT:", "ALL GREEN" if all_green else "RED — see failures above")
    return 0 if all_green else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))