from __future__ import annotations

from itsumono.models import AlignedLine, Candidate, CheckResult

RED_Q = "商品を検索 / Search the catalog"


def _fmt(q: float | None) -> str:
    return "?" if q is None else (str(int(q)) if float(q).is_integer() else str(q))


_GREEN_STEPS = {"code", "customer_alias"}


def decide(line: AlignedLine, candidates: list[Candidate], check: CheckResult | None,
           basket_info: tuple[int, float] | None) -> tuple[str, str | None]:
    """Return (status, question). Green is deliberately strict: anything doubtful is amber/red."""
    if basket_info is not None:
        n_orders, stability = basket_info
        if not line.word_agree:
            return "amber", f"どちら？ / Which reading? {line.raw} / {line.raw_b}"
        if n_orders >= 4 and stability >= 0.7:
            return "green", None
        return "amber", f"「{line.raw}」は？ / What is \"{line.raw}\"?"
    if not candidates or (check is not None and check.issues):
        return "red", RED_Q
    if not line.qty_agree:
        return "amber", f"数量は？ / Quantity? {_fmt(line.qty)} or {_fmt(line.qty_b)}"
    if not line.word_agree:
        return "amber", f"どちら？ / Which reading? {line.raw} / {line.raw_b}"
    ambiguous = len(candidates) > 1 and candidates[1].step == "customer_alias"
    if (candidates[0].step in _GREEN_STEPS and not ambiguous and check is not None and check.ok):
        return "green", None
    return "amber", f"「{line.raw}」は？ / What is \"{line.raw}\"?"
