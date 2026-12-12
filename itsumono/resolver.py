from __future__ import annotations

import re
from datetime import datetime

from itsumono.llm import LLMError
from itsumono.models import AlignedLine, Candidate
from itsumono.normalize import alias_key, is_usual

_CODE_RE = re.compile(r"[A-Z]-\d{3}")
_PICK_SCHEMA = {"type": "object", "properties": {"sku": {"type": ["string", "null"]}, "reason": {"type": "string"}},
                "required": ["sku"]}
_PICK_SYSTEM = ("You match a handwritten wholesale order line to a product. Choose ONLY from the listed "
                "candidates. Reply JSON {\"sku\": <code or null>, \"reason\": <short reason>}. "
                "Use null if none fits.")


def usual_info(graph, customer_id: str, now: datetime) -> tuple[list[Candidate], int, float]:
    return graph.usual_basket(customer_id, now.weekday(), now)


def _by_code(graph, code: str | None) -> list[Candidate]:
    sku = graph.sku(code) if code else None
    if sku is None or not sku.active:
        return []
    return [Candidate(sku=sku.code, name_ja=sku.name_ja, name_en=sku.name_en, step="code", score=1.0,
                      reason="printed code")]


def _union(*lists: list[Candidate]) -> list[Candidate]:
    seen, out = set(), []
    for lst in lists:
        for c in lst:
            if c.sku not in seen:
                seen.add(c.sku)
                out.append(c)
    return out


def _vector_step(line: AlignedLine, graph, llm, settings) -> list[Candidate]:
    try:
        emb = llm.embed([alias_key(line.raw)])[0]
    except (LLMError, NotImplementedError):
        return []
    vec = graph.vector_candidates(emb, 5)
    if not vec:
        return []
    pick = None
    try:
        words = {"raw": line.raw, **({"raw_b": line.raw_b} if line.raw_b and line.raw_b != line.raw else {})}
        user = {"words": words, "candidates": [{"sku": c.sku, "name_ja": c.name_ja, "name_en": c.name_en} for c in vec]}
        import json
        out = llm.chat_json(settings.text_model, _PICK_SYSTEM, json.dumps(user, ensure_ascii=False),
                            _PICK_SCHEMA, settings.read_timeout_s)
        code = out.get("sku") if isinstance(out, dict) else None
        pick = next((c for c in vec if c.sku == code), None)
        if pick is not None:
            reason = out.get("reason") if isinstance(out.get("reason"), str) else ""
            pick = pick.model_copy(update={"reason": reason})
    except (LLMError, NotImplementedError):
        pick = None
    return _union([pick] if pick else [], vec)


def resolve(line: AlignedLine, customer_id: str, graph, llm, settings, now: datetime
            ) -> tuple[list[Candidate], list[Candidate] | None]:
    if is_usual(line.raw) and (line.raw_b is None or is_usual(line.raw_b)):
        items, _, _ = usual_info(graph, customer_id, now)
        return [], items
    # 1. printed code
    m = _CODE_RE.search(line.raw)
    for code in (line.code, m.group() if m else None):
        c = _by_code(graph, code)
        if c:
            return c, None
    # 2. this customer's alias
    keys = [alias_key(line.raw)]
    if not line.word_agree and line.raw_b:
        keys.append(alias_key(line.raw_b))
    keys = list(dict.fromkeys(k for k in keys if k))
    cands = _union(*[graph.customer_alias(customer_id, k) for k in keys])
    if cands:
        return cands[:3], None
    # 3. other customers' aliases
    cands = _union(*[graph.global_alias(k, customer_id) for k in keys])[:3]
    # 4. vector + LLM pick
    if len(cands) < 3:
        cands = _union(cands, _vector_step(line, graph, llm, settings))
    return cands[:3], None
