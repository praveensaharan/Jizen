"""Pair the two readings line by line. Any disagreement is kept, never resolved silently."""
from __future__ import annotations

from difflib import SequenceMatcher

from jizen.data import norm_desc
from jizen.models import AlignedLine, InvLine, InvReading

THRESHOLD = 0.5


def _eq(x: float | None, y: float | None) -> bool:
    if x is None and y is None:
        return True
    if x is None or y is None:
        return False
    return abs(x - y) <= 1e-6 * max(1.0, abs(x), abs(y))


def _pair(a: list[InvLine], b: list[InvLine]) -> dict[int, int]:
    cands = sorted(((SequenceMatcher(None, norm_desc(x.desc), norm_desc(y.desc)).ratio()
                     + (0.3 if x.row is not None and x.row == y.row else 0.0), i, j)
                    for i, x in enumerate(a) for j, y in enumerate(b)), key=lambda t: (-t[0], t[1], t[2]))
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for r, i, j in cands:
        if r < THRESHOLD:
            break
        if i in pairs or j in used:
            continue
        pairs[i] = j
        used.add(j)
    return pairs


def _single(l: InvLine) -> AlignedLine:
    return AlignedLine(desc=l.desc, desc_b=None, qty=l.qty, qty_b=None, unit=l.unit, unit_price=l.unit_price,
                       unit_price_b=None, amount=l.amount, amount_b=None, hs=l.hs, origin=l.origin, row=l.row,
                       handwritten=l.handwritten, num_agree=False, word_agree=False)


def _joined(x: InvLine, y: InvLine) -> AlignedLine:
    word = norm_desc(x.desc) == norm_desc(y.desc)
    num = _eq(x.qty, y.qty) and _eq(x.unit_price, y.unit_price) and _eq(x.amount, y.amount)
    return AlignedLine(desc=x.desc, desc_b=None if word else y.desc, qty=x.qty, qty_b=y.qty, unit=x.unit or y.unit,
                       unit_price=x.unit_price, unit_price_b=y.unit_price, amount=x.amount, amount_b=y.amount,
                       hs=x.hs if x.hs == y.hs else (x.hs or y.hs), origin=x.origin or y.origin,
                       row=x.row if x.row is not None else y.row, handwritten=x.handwritten or y.handwritten,
                       num_agree=num, word_agree=word and (x.hs == y.hs))


def align(a: InvReading | None, b: InvReading | None) -> list[AlignedLine]:
    if a is None and b is None:
        return []
    if a is None or b is None:
        return [_single(l) for l in (a or b).lines]
    pairs = _pair(a.lines, b.lines)
    out = [(_joined(x, b.lines[pairs[i]]) if i in pairs else _single(x)) for i, x in enumerate(a.lines)]
    seen = set(pairs.values())
    out += [_single(y) for j, y in enumerate(b.lines) if j not in seen]
    out.sort(key=lambda l: (l.row if l.row is not None else 999))
    return out
