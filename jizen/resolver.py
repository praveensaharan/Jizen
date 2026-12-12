"""Per line: HS candidates (cheapest, most trusted first), line checks, status and the one question to ask."""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import lru_cache

from itsumono.llm import LLMError
from jizen.data import fmt_hs, hs_path, hs_tree, norm_desc
from jizen.models import AlignedLine, Candidate, Check, LineResult
from jizen.prompts import PICK_SCHEMA, PICK_SYSTEM

SIMILAR = 0.8
VECTOR_K = 10


def _cand(code: str, step: str, **kw) -> Candidate | None:
    node = hs_tree().get(code)
    if node is None or node.level != 6:
        return None
    return Candidate(hs=code, desc=node.desc, path=hs_path(code), step=step, **kw)


def _from_prec(p: dict, step: str, score: float = 1.0, reason: str = "") -> Candidate | None:
    return _cand(p["hs"], step, score=score, reason=reason, approved_by=p.get("approved_by"),
                 approved_at=p.get("approved_at"), n=int(p.get("n") or 0), importer_id=p.get("importer_id"))


HEAD_SCHEMA = {"type": "object", "properties": {"headings": {"type": "array", "items": {"type": "string"}}},
               "required": ["headings"]}
HEAD_SYSTEM = ("You help a customs broker. For one commercial-invoice line, list up to 3 Harmonized System (HS2022) "
               "4-digit headings that could apply, most likely first. Reply JSON {\"headings\": [\"6912\", ...]}. "
               "Headings only.")
SEARCH_BUDGET_S = 9.0


@lru_cache(maxsize=1)
def _children() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for code, n in hs_tree().items():
        if n.level == 6:
            out.setdefault(code[:4], []).append(code)
    return out


def heading_hits(desc: str, llm, timeout: float) -> list[tuple[str, float]]:
    """The model names likely headings; the HS tree expands each heading to its subheadings."""
    out = llm.chat_json(_pick_model(), HEAD_SYSTEM, json.dumps({"description": desc}, ensure_ascii=False), HEAD_SCHEMA, timeout)
    heads = [h for h in (re.sub(r"\D", "", str(x))[:4] for x in (out or {}).get("headings", [])) if len(h) == 4][:3]
    hits = []
    for i, h in enumerate(heads):
        hits += [(c, round(0.5 - 0.05 * i, 3)) for c in sorted(_children().get(h, []))]
    return hits[:15]


def _pick_model() -> str:
    return os.getenv("JIZEN_PICK_MODEL", "openai/gpt-oss-120b")


def search_hs(desc: str, graph, embedder, llm, k: int = VECTOR_K, headings_first: bool = False) -> list[tuple[str, float]]:
    """Two searches in parallel, merged: embedding + Neo4j vector index, and model-named headings expanded via the
    HS tree. Waits at most SEARCH_BUDGET_S; a slow embedding keeps running in the background and is cached."""
    pool = ThreadPoolExecutor(2)
    try:
        fv = pool.submit(lambda: graph.vector(embedder.embed_query(desc), k))
        fh = pool.submit(heading_hits, desc, llm, SEARCH_BUDGET_S - 1)
        deadline = time.monotonic() + SEARCH_BUDGET_S
        res = []
        for f in (fv, fh):
            try:
                res.append(f.result(timeout=max(0.0, deadline - time.monotonic())) or [])
            except Exception:
                res.append([])
    finally:
        pool.shutdown(wait=False)
    vhits, hhits = res
    if headings_first:
        # Search box ranking: codes BOTH searches found first, then the named headings interleaved (so one wrong heading
        # guess can't fill the list), then the remaining vector hits.
        vset = {c for c, _ in vhits}
        both = [(c, sc) for c, sc in hhits if c in vset]
        by_head: dict[str, list] = {}
        for c, sc in hhits:
            if c not in vset:
                by_head.setdefault(c[:4], []).append((c, sc))
        inter = []
        while any(by_head.values()):
            for h in list(by_head):
                if by_head[h]:
                    inter.append(by_head[h].pop(0))
        taken = {c for c, _ in both} | {c for c, _ in inter}
        hits = both + inter + [(c, sc) for c, sc in vhits if c not in taken]
    else:
        seen = {c for c, _ in vhits}
        hits = list(vhits) + [(c, sc) for c, sc in hhits if c not in seen]
    return hits or lexical_hits(desc, k)


def _vector_step(line: AlignedLine, graph, embedder, llm, settings) -> tuple[list[Candidate], str | None, str | None, list[str]]:
    hits = search_hs(line.desc, graph, embedder, llm)
    if not hits:
        return [], None, None, []
    vec = {c: s for c, s in hits}
    user = {"line": {"description": line.desc, **({"description_reader_b": line.desc_b} if line.desc_b else {}),
                     "unit": line.unit, "unit_price": line.unit_price},
            "candidates": [{"hs": c, "path": " > ".join(n.desc for n in hs_path(c))} for c, _ in hits]}
    pick, alts, qja, qen, reason = None, [], None, None, ""
    try:
        out = llm.chat_json(_pick_model(), PICK_SYSTEM, json.dumps(user, ensure_ascii=False), PICK_SCHEMA,
                            min(settings.read_timeout_s, 15))
        if isinstance(out, dict):
            pick = out.get("hs") if out.get("hs") in vec else None
            alts = [a for a in (out.get("alternatives") or []) if isinstance(a, str) and a in vec and a != pick][:2]
            qja = out.get("question_ja") if isinstance(out.get("question_ja"), str) else None
            qen = out.get("question_en") if isinstance(out.get("question_en"), str) else None
            reason = out.get("reason") if isinstance(out.get("reason"), str) else ""
    except (LLMError, NotImplementedError):
        pass
    order = ([pick] if pick else []) + alts + [c for c, _ in hits if c != pick and c not in alts]
    cands = []
    for c in order:
        cd = _cand(c, "vector", score=round(vec[c], 3),
                   reason=(reason if (c == pick or (pick is None and c in alts)) else
                           ("alternative" if c in alts else "similar wording in the HS text")))
        if cd:
            cands.append(cd)
    options = [c for c in ([pick] if pick else []) + alts]
    return cands, qja, qen, options


def lexical_hits(desc: str, k: int) -> list[tuple[str, float]]:
    import re as _re
    words = {w.rstrip("s") for w in _re.findall(r"[a-z]{3,}", (desc or "").lower())}
    if not words:
        return []
    scored = []
    for code, node in hs_tree().items():
        if node.level != 6:
            continue
        text = " ".join(n.desc for n in hs_path(code)).lower()
        hit = sum(1 for w in words if w in text)
        if hit:
            scored.append((hit / len(words), code))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [(c, round(sc * 0.5, 3)) for sc, c in scored[:k]]


def _math(line: AlignedLine) -> Check:
    q, p, a = line.qty, line.unit_price, line.amount
    if q is None or p is None or a is None:
        return Check(id="math", ok=False, msg_ja="数量・単価・金額のいずれかが読めません", msg_en="qty, unit price or amount unreadable")
    ok = abs(q * p - a) <= max(0.01, 0.005 * abs(a))
    if ok:
        return Check(id="math", ok=True, msg_ja="数量×単価=金額 ✓", msg_en="qty × price = amount ✓")
    return Check(id="math", ok=False, msg_ja=f"数量×単価={q * p:,.2f} ≠ 金額 {a:,.2f}",
                 msg_en=f"qty × price = {q * p:,.2f} ≠ amount {a:,.2f}")


def resolve_line(idx: int, line: AlignedLine, importer_id: str, graph, embedder, llm, settings, fx: float) -> LineResult:
    checks: list[Check] = [_math(line)]
    paired = line.qty_b is not None or line.amount_b is not None or line.unit_price_b is not None or line.desc_b is not None \
        or line.num_agree or line.word_agree
    if not paired:
        checks.append(Check(id="one_reader", ok=False, msg_ja="1つのAIしか読めていない行です", msg_en="only one reader saw this line"))
    if paired and not line.num_agree:
        def both(x, y):
            return f"{x if x is not None else '?'} / {y if y is not None else '?'}"
        checks.append(Check(id="numbers_disagree", ok=False,
                            msg_ja=f"2つのAIの数字が不一致: 数量 {both(line.qty, line.qty_b)}, 単価 {both(line.unit_price, line.unit_price_b)}, 金額 {both(line.amount, line.amount_b)}。原本を確認してください",
                            msg_en=f"readers disagree: qty {both(line.qty, line.qty_b)}, price {both(line.unit_price, line.unit_price_b)}, amount {both(line.amount, line.amount_b)}. Check the paper"))
    if paired and not line.word_agree:
        checks.append(Check(id="words_disagree", ok=False, msg_ja=f"品名の読み取りが不一致: 「{line.desc}」/「{line.desc_b or line.desc}」",
                            msg_en=f"readers read the description differently: '{line.desc}' / '{line.desc_b or line.desc}'"))

    keys = list(dict.fromkeys(k for k in [norm_desc(line.desc), norm_desc(line.desc_b or "")] if k))
    cands: list[Candidate] = []
    question_ja = question_en = None
    options: list[str] = []

    exact = [p for k in keys if (p := graph.precedent(importer_id, k))]
    printed = _cand(line.hs, "printed", reason="supplier's code on the invoice (not verified)") if line.hs else None
    if exact:
        for p in exact:
            c = _from_prec(p, "precedent", reason=f"approved for '{p['desc']}'")
            if c and all(x.hs != c.hs for x in cands):
                cands.append(c)
        top = cands[0]
        if len({c.hs for c in cands}) > 1:
            question_ja = "2つの読み取りが別々の承認済み品目に一致しました。どちらですか？"
            question_en = "The two readings match two different approved items. Which one?"
            options = [c.hs for c in cands]
        if printed and printed.hs != top.hs:
            cands.append(printed)
            checks.append(Check(id="hs_conflict", ok=False,
                                msg_ja=f"仕入先の記載 {fmt_hs(printed.hs)} と過去の承認 {fmt_hs(top.hs)} ({top.approved_by} {(top.approved_at or '')[5:]}) が異なります",
                                msg_en=f"supplier wrote {fmt_hs(printed.hs)}, but you approved {fmt_hs(top.hs)} ({top.approved_by}, {top.approved_at})"))
            question_ja = f"仕入先の記載 {fmt_hs(printed.hs)} と過去の承認 {fmt_hs(top.hs)} が異なります。どちらで申告しますか？"
            question_en = f"Supplier wrote {fmt_hs(printed.hs)}; your approved code is {fmt_hs(top.hs)}. Which do you declare?"
            options = [top.hs, printed.hs]
    else:
        # similar wording this importer already approved
        sims = sorted(((max(SequenceMatcher(None, k, p["key"]).ratio() for k in keys), p) for p in graph.precedents(importer_id)),
                      key=lambda t: -t[0])
        similar = [_from_prec(p, "precedent", score=round(r, 2), reason=f"similar to approved '{p['desc']}'")
                   for r, p in sims[:2] if r >= SIMILAR]
        others = [_from_prec(p, "other_importer", reason="approved for another client with the same words") for k in keys
                  for p in graph.others(k, importer_id)]
        vec, vqja, vqen, vopts = _vector_step(line, graph, embedder, llm, settings)
        for c in [*(x for x in others if x), *(x for x in similar if x), *([printed] if printed else []), *vec]:
            if c and all(x.hs != c.hs for x in cands):
                cands.append(c)
        question_ja = vqja or "この品目の分類を選んでください"
        question_en = vqen or "Choose the classification for this item"
        options = list(dict.fromkeys([*(c.hs for c in cands if c.step in ("other_importer", "printed", "precedent")), *vopts]))[:3]
        if not options:
            options = [c.hs for c in cands[:3]]
    keep = cands[:5]
    keep += [c for c in cands[5:] if c.hs in options]
    cands = keep

    hard = {c.id for c in checks if not c.ok}
    if not cands or "math" in hard or "numbers_disagree" in hard:
        status = "red"
        if not cands:
            question_ja, question_en = "候補がありません。HSコードを検索してください", "No candidate. Search the HS code"
    elif cands[0].step == "precedent" and cands[0].score >= 1.0 and not hard and len(options) == 0:
        status = "green"
        question_ja = question_en = None
    else:
        status = "amber"
        if not options:
            options = [c.hs for c in cands[:3]]
            question_ja = question_ja or "読み取りに不確かな点があります。分類を確認してください"
            question_en = question_en or "The reading is uncertain. Confirm the classification"
    value = round(line.amount * fx) if line.amount is not None else None
    return LineResult(idx=idx, aligned=line, candidates=cands, status=status, question_ja=question_ja,
                      question_en=question_en, options=options if status != "green" else [], checks=checks, value_jpy=value)
