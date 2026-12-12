from __future__ import annotations

from datetime import datetime, time

from itsumono.data import JST
from itsumono.models import SKU, CheckResult
from itsumono.units import canon_unit, to_order_unit


def check_line(qty: float | None, unit: str | None, sku: SKU) -> CheckResult:
    """Deterministic line checks. Every issue is hard (the line cannot be green)."""
    if qty is None:
        return CheckResult(ok=False, issues=["qty_missing"], qty_in_order_unit=None)
    if not sku.active:
        return CheckResult(ok=False, issues=["inactive"], qty_in_order_unit=None)
    # canon_unit knows the tokens; to_order_unit also accepts an already-canonical unit.
    qoo, issue = to_order_unit(qty, canon_unit(unit) or unit, sku)
    if issue:
        return CheckResult(ok=False, issues=[issue], qty_in_order_unit=None)
    if qoo > sku.stock:
        return CheckResult(ok=False, issues=["stock_short"], qty_in_order_unit=qoo)
    return CheckResult(ok=True, issues=[], qty_in_order_unit=qoo)


def after_cutoff(now: datetime, cutoff: time) -> bool:
    """True iff now's JST wall-clock time is strictly later than the cut-off."""
    n = now.replace(tzinfo=JST) if now.tzinfo is None else now.astimezone(JST)
    return n.time() > cutoff
