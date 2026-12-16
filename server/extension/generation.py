"""生成层：stub 档（零 GPU 判绿）+ gateway 档（真 GPU 接入位）。

零 GPU 判绿（S4 拍板 4）：显卡不在本仓预算——**stub 档**是扩展档的默认
供给方，能力面注册照跑、生成以离线模板/回放实现，CI 无 GPU 可全绿。

- **StubGenerator**：确定性离线模板，从包内真材实料（目录元数据 + 讲解
  文本 + 人设槽）组装导览式生成文；包内若有 `extension/replay.json`
  （键 `"<accession>|<lang>|<question>"`）则按请求回放定稿文本——
  回放件是包内容，两档同一份（INV-2）。
- **GatewayGenerator**：narrative-stack gateway 的 OpenAI 兼容调用
  （persona 系统提示 + 包内上下文注入）。**README 留位**：真 GPU 挂
  narrative-stack profile 120/100（vLLM-only）经 `--gateway-endpoint`
  接入，MVP 后观察项；CI 不碰网络，只验请求构造。
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

from . import capabilities, provenance
from .errors import ExtensionError


def replay_key(accession: str, lang: str, question: str | None) -> str:
    return f"{accession}|{lang}|{question or ''}"


def fingerprint_of(museum_id: str, accession: str, lang: str,
                   question: str | None, text: str) -> str:
    blob = "\x00".join([museum_id, accession, lang, question or "", text])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _lang(host, museum_id: str, body: dict) -> tuple[str, bool]:
    """与 position 端点同一套语言三规则（缺省可见 / 不支持显式 400）。"""
    langs = host.languages(museum_id)
    lang = body.get("lang")
    defaulted = lang is None
    if lang is None:
        if not langs:
            raise ExtensionError(400, "no_languages", "pack declares no languages")
        lang = langs[0]
    if lang not in langs:
        raise ExtensionError(400, "lang_unsupported",
                               f"language '{lang}' not declared by pack",
                               supported=langs)
    return lang, defaulted


class StubGenerator:
    """零 GPU stub 档：离线模板/回放，确定性（同请求同字节）。"""

    id = "stub"
    name = "stub"
    engine = "stub-template"

    def generate(self, host, museum_id: str, ctx: dict) -> dict:
        key = replay_key(ctx["accession"], ctx["lang"], ctx["question"])
        replay_path = host.pack_root(museum_id) / "extension" / "replay.json"
        if replay_path.is_file():
            doc = json.loads(replay_path.read_text("utf-8"))
            if key in doc:
                return {"text": doc[key]["text"], "engine": "stub-replay"}
        persona_line = ""
        if ctx["persona_name"]:
            persona_line = f"【{ctx['persona_name']}】\n"
        question_line = ""
        if ctx["question"]:
            question_line = (f"\n\n问：{ctx['question']}\n"
                               "答：以上导览材料即为本展品的权威出处；"
                               "延伸解读待策展人审校后发布。")
        body = ctx["narrative_text"].strip() if ctx["narrative_text"] else \
            ctx["description"].strip()
        return {
            "text": (f"{persona_line}《{ctx['title']}》（{ctx['accession']}）\n\n"
                       f"{body}{question_line}\n"),
            "engine": self.engine,
        }


class GatewayGenerator:
    """真 GPU 档：narrative-stack gateway（OpenAI 兼容）。

    接入位：`--gateway-endpoint` 指向 gateway 的 /v1 端点；模型供给按
    narrative-stack profile 120（4×R9700，ROCm）/ 100（2×RTX 3090，CUDA）
    挂 vLLM（vLLM-only，ADR 0001）。MVP 后观察项——CI 只验 build_payload。
    """

    id = "gateway"
    name = "gateway"

    def __init__(self, endpoint: str, model: str = "base-qwen3-8b"):
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.name = f"gateway:{self.endpoint}"

    def build_payload(self, host, museum_id: str, ctx: dict) -> dict:
        persona = ctx["persona"] or {}
        bio = (persona.get("persona") or {}).get("biography")
        system = bio or f"{host.manifest(museum_id).get('museum', {}).get('name', museum_id)} 馆内导览讲解员。"
        parts = [f"展品：《{ctx['title']}》（{ctx['accession']}）",
                   f"目录描述：{ctx['description'] or '（无）'}"]
        if ctx["narrative_text"]:
            parts.append(f"馆方讲解（{ctx['lang']}，唯一真源节选）：\n{ctx['narrative_text']}")
        refs = "\n".join(
            f"- [{r['source_type']}] {r['label']} ({r['pack_path']})"
            for r in ctx["references"])
        parts.append(f"引用出处（回答须逐条署名）：\n{refs}")
        if ctx["question"]:
            parts.append(f"观众提问：{ctx['question']}")
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "\n\n".join(parts)},
            ],
            "temperature": 0.2,
        }

    def generate(self, host, museum_id: str, ctx: dict) -> dict:
        payload = self.build_payload(host, museum_id, ctx)
        req = urllib.request.Request(
            self.endpoint + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.loads(r.read())
        text = doc["choices"][0]["message"]["content"]
        return {"text": text, "engine": f"gateway:{self.model}"}


def generate(host, extension, museum_id: str, body: dict) -> dict:
    """生成路径：校验 → 溯源/license join → 供给方生成 → 策展人门挂起。"""
    if not isinstance(body, dict):
        raise ExtensionError(400, "bad_json", "request body must be a JSON object")
    accession = body.get("artwork")
    if not accession or not isinstance(accession, str):
        raise ExtensionError(422, "no_artwork",
                               "supply \"artwork\": \"<accession>\" in the body")
    question = body.get("question")
    if question is not None and not isinstance(question, str):
        raise ExtensionError(400, "bad_question",
                               "\"question\" must be a string when present")
    lang, defaulted = _lang(host, museum_id, body)

    art = host.artwork_by_accession(museum_id, accession)
    if art is None:
        raise ExtensionError(404, "artwork_unknown",
                               f"no artwork '{accession}' in pack catalog")

    references = provenance.references_for(
        host, museum_id, accession, lang, title=art.get("title"))

    persona = capabilities.persona_of(host, museum_id) or {}
    src = host.narrative_source(museum_id, accession, lang)
    narrative_text = ""
    if src:
        narrative_text = (host.pack_root(museum_id) / src).read_text("utf-8")
    persona_name = None
    pname = (persona.get("persona") or {}).get("name")
    if isinstance(pname, dict):
        persona_name = pname.get(lang) or next(iter(pname.values()), None)
    elif isinstance(pname, str):
        persona_name = pname

    ctx = {
        "accession": accession,
        "lang": lang,
        "question": question,
        "title": art.get("title") or accession,
        "description": art.get("description") or art.get("origin") or "",
        "narrative_text": narrative_text,
        "persona": persona,
        "persona_name": persona_name,
        "references": references,
    }
    provider = extension.provider
    result = provider.generate(host, museum_id, ctx)
    text = result["text"]
    fp = fingerprint_of(museum_id, accession, lang, question, text)
    review = extension.gate.submit(
        {"museum_id": museum_id, "artwork": accession, "lang": lang,
         "question": question, "provider": provider.name,
         "engine": result["engine"], "fingerprint": fp, "text": text,
         "x_references": references},
        submitted_by=provider.id)

    return {
        "museum_id": museum_id,
        "artwork": accession,
        "title": ctx["title"],
        "lang": lang,
        "lang_defaulted": defaulted,
        "question": question,
        "provider": provider.name,
        "engine": result["engine"],
        "content": {"text": text, "persona": capabilities.persona_id(host, museum_id)},
        "x_references": references,
        "review": {"review_id": review["review_id"], "state": "pending",
                     "submitted_by": review["submitted_by"]},
        "fingerprint": fp,
        "inv2": {"pack_bytes_unchanged": True,
                   "note": "generated content lives in the hub behind the "
                           "curator gate; the MDP pack is never rewritten"},
    }
