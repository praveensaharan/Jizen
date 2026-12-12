"""Go/no-go scoring (spec §9). Strict on purpose: a green line that is wrong blocks GO."""
from __future__ import annotations

import difflib
import statistics
from dataclasses import dataclass, field

from itsumono.data import load_catalog
from itsumono.models import LineResult, OrderResult
from itsumono.normalize import alias_key
from itsumono.units import canon_unit

MATCH_FLOOR = 0.5
MIN_PRINTED_GREEN = 0.80
MAX_MEDIAN_MS = 20000

Pair = tuple["dict | None", "LineResult | None"]


@dataclass
class GoNoGo:
    forms: int
    silent_errors: int
    printed_qty_green_rate: float
    free_qty_ok_rate: float
    median_ms: int
    go: bool
    reasons: list[str] = field(default_factory=list)
    unmatched_non_green: int = 0
    per_form: list[dict] = field(default_factory=list)
    failed_forms: int = 0
    failures: list[tuple[str, str]] = field(default_factory=list)
    latency_unmeasured: bool = False
    dry_run: bool = False


def _top(line: LineResult) -> str | None:
    return line.candidates[0].sku if line.candidates else None


def _qty_ok(truth: dict, line: LineResult) -> bool:
    q = line.aligned.qty
    return q is not None and float(q) == float(truth["qty"])


def _unit_ok(truth: dict, line: LineResult) -> bool:
    got, want = line.aligned.unit, truth.get("unit")
    sku = load_catalog().get(truth["sku"])
    order_unit = canon_unit(sku.order_unit) if sku else None
    got_c = canon_unit(got) if got is not None else None
    if want is None:
        return got is None or got_c == order_unit or got == (sku.order_unit if sku else None)
    return got_c is not None and got_c == canon_unit(want)


def _qty_unit_ok(truth: dict, line: LineResult) -> bool:
    return _qty_ok(truth, line) and _unit_ok(truth, line)


def match_lines(result: OrderResult, truth: dict) -> list[tuple[dict, LineResult | None]]:
    """Printed rows by code; free rows one-to-one, greedily, by best alias_key similarity (floor 0.5)."""
    lines = list(result.lines)
    used: set[int] = set()
    out: dict[int, LineResult | None] = {}
    rows = truth["lines"]
    for ti, t in enumerate(rows):
        if t["row_type"] != "printed":
            continue
        hit = next((l for l in lines if l.idx not in used and l.aligned.code == t["sku"]), None)
        if hit is not None:
            used.add(hit.idx)
        out[ti] = hit
    cands = []
    for ti, t in enumerate(rows):
        if t["row_type"] == "printed":
            continue
        want = alias_key(t["text"])
        for l in lines:
            if l.idx in used:
                continue
            best = max(difflib.SequenceMatcher(None, alias_key(r), want).ratio()
                       for r in (l.aligned.raw, l.aligned.raw_b) if r is not None)
            if best >= MATCH_FLOOR:
                cands.append((best, ti, l))
    done: set[int] = set()
    for _, ti, l in sorted(cands, key=lambda c: (-c[0], c[1], c[2].idx)):
        if ti in done or l.idx in used:
            continue
        done.add(ti)
        used.add(l.idx)
        out[ti] = l
    return [(t, out.get(ti)) for ti, t in enumerate(rows)]


def extra_lines(result: OrderResult, pairs: list[tuple[dict, LineResult | None]]) -> list[LineResult]:
    """Result lines that matched no truth line."""
    taken = {id(l) for _, l in pairs if l is not None}
    return [l for l in result.lines if id(l) not in taken]


def score_form(pairs: list[Pair]) -> dict:
    s = dict(printed=0, printed_green_ok=0, free=0, free_ok=0, silent=0, extra_non_green=0, silent_lines=[])
    for t, l in pairs:
        if t is None:
            if l is not None and l.status == "green":
                s["silent"] += 1
                s["silent_lines"].append(f"hallucinated green line {l.aligned.raw!r}")
            elif l is not None:
                s["extra_non_green"] += 1
            continue
        printed = t["row_type"] == "printed"
        s["printed" if printed else "free"] += 1
        if l is None:
            continue
        correct = _top(l) == t["sku"] and _qty_unit_ok(t, l)
        if l.status == "green" and not correct:
            s["silent"] += 1
            s["silent_lines"].append(f"green but wrong: truth {t['sku']} x{t['qty']} {t.get('unit') or ''}, "
                                     f"got {_top(l)} x{l.aligned.qty} {l.aligned.unit or ''}")
        if printed:
            if l.status == "green" and correct:
                s["printed_green_ok"] += 1
        else:
            if _qty_unit_ok(t, l) or (l.status != "green" and float(t["qty"]) in
                                      {float(q) for q in (l.aligned.qty, l.aligned.qty_b) if q is not None}):
                s["free_ok"] += 1
    return s


def _rate(n: int, d: int) -> float:
    return 1.0 if d == 0 else n / d


GO_FORMS = list(range(1, 11))


def score_gonogo(pairs_per_form: list[list[Pair]], ms: list[int], failures: list[tuple[str, str]] | None = None,
                 latency_unmeasured: bool = False, form_numbers: list[int] | None = None) -> GoNoGo:
    stats = [score_form(p) for p in pairs_per_form]
    tot = {k: sum(s[k] for s in stats) for k in ("printed", "printed_green_ok", "free", "free_ok", "silent",
                                                  "extra_non_green")}
    pr = _rate(tot["printed_green_ok"], tot["printed"])
    fr = _rate(tot["free_ok"], tot["free"])
    med = int(statistics.median(ms)) if ms else 0
    reasons = []
    if tot["silent"]:
        reasons.append(f"silent errors: {tot['silent']} (must be 0)")
    if pr < MIN_PRINTED_GREEN:
        reasons.append(f"printed qty green rate {pr:.2f} < {MIN_PRINTED_GREEN:.2f}")
    if fr < 1.0:
        reasons.append(f"free qty ok rate {fr:.2f} < 1.00")
    if med > MAX_MEDIAN_MS:
        reasons.append(f"median {med} ms > {MAX_MEDIAN_MS} ms")
    failures = list(failures or [])
    if failures:
        reasons.append(f"{len(failures)} form(s) failed: " + ", ".join(f"{f} {r}" for f, r in failures))
    if latency_unmeasured:
        reasons.append("latency not measured (cache): re-run with --no-cache")
    dry = form_numbers is not None and sorted(form_numbers) != GO_FORMS
    if dry:
        reasons.append(f"DRY RUN, not a verdict (forms {','.join(str(n) for n in form_numbers)})")
    if not pairs_per_form:
        reasons.append("no forms scored")
    return GoNoGo(forms=len(pairs_per_form), silent_errors=tot["silent"], printed_qty_green_rate=pr,
                  free_qty_ok_rate=fr, median_ms=med, go=not reasons, reasons=reasons,
                  unmatched_non_green=tot["extra_non_green"], failed_forms=len(failures),
                  failures=failures, latency_unmeasured=latency_unmeasured, dry_run=dry)
