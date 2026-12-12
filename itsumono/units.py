from __future__ import annotations

import unicodedata

from itsumono.models import SKU

_TOKENS: dict[str, list[str]] = {
    "case": ["c/s", "cs", "ケース", "けーす", "箱", "はこ", "case", "cases", "box", "ctn"],
    "bottle": ["本", "btl", "bottle", "bottles"],
    "keg": ["樽", "たる", "keg", "kegs"],
    "kg": ["kg", "キロ", "きろ", "kilo"],
    "piece": ["個", "こ", "玉", "たま", "pc", "pcs", "piece", "pieces"],
    "bunch": ["束", "たば", "bunch"],
    "bag": ["袋", "ふくろ", "bag", "bags", "pack", "p"],
}


def fold_unit(s: str) -> str:
    """NFKC, lowercase, katakana to hiragana (for matching unit tokens)."""
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


# folded token -> canonical unit
UNIT_MAP: dict[str, str] = {fold_unit(t): u for u, ts in _TOKENS.items() for t in ts}


def canon_unit(token: str | None) -> str | None:
    if token is None:
        return None
    t = fold_unit(token).strip()
    return UNIT_MAP.get(t)


def to_order_unit(qty: float, unit: str | None, sku: SKU) -> tuple[float | None, str | None]:
    """Return (qty in the SKU's order unit, issue)."""
    if unit is None:
        cu = sku.order_unit
    else:
        cu = canon_unit(unit) or (unit if unit == sku.order_unit else None)
    if cu is None:
        return None, "unit_unknown"
    if cu == sku.order_unit or {cu, sku.order_unit} <= {"piece", "bottle"}:
        q = float(qty)
    elif cu in ("bottle", "piece") and sku.pack_size > 0:
        q = qty / sku.pack_size
    else:
        return None, "unit_unknown"
    if q <= 0:
        return None, "qty_invalid"
    if not sku.allow_fraction and abs(q - round(q)) > 1e-9:
        return None, "qty_invalid"
    return (float(round(q)) if not sku.allow_fraction else q), None
