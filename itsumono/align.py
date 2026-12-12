"""Align two readings (or a text reading and its source) line by line."""
from __future__ import annotations

from difflib import SequenceMatcher

from itsumono.models import AlignedLine, ReadLine, Reading
from itsumono.normalize import alias_key, norm_text, parse_qty_unit
from itsumono.units import canon_unit

THRESHOLD = 0.5


def _ratio(x: str, y: str) -> float:
    return SequenceMatcher(None, norm_text(x), norm_text(y)).ratio()


def _unit_eq(u1: str | None, u2: str | None) -> bool:
    """Strict: a unit on one side only is a disagreement; unmapped units compare by folded string."""
    u1, u2 = (u1 or "").strip(), (u2 or "").strip()
    if not u1 and not u2:
        return True
    if not u1 or not u2:
        return False
    c1, c2 = canon_unit(u1), canon_unit(u2)
    if c1 is not None and c2 is not None:
        return c1 == c2
    return norm_text(u1) == norm_text(u2)


def _codes_conflict(x: ReadLine, y: ReadLine) -> bool:
    return x.code is not None and y.code is not None and x.code != y.code


def _pair(a: list[ReadLine], b: list[ReadLine]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for i, la in enumerate(a):
        if la.code is None:
            continue
        for j, lb in enumerate(b):
            if j not in used and lb.code == la.code:
                pairs[i] = j
                used.add(j)
                break
    cands = sorted(
        ((_ratio(la.raw, lb.raw), i, j) for i, la in enumerate(a) if i not in pairs
         for j, lb in enumerate(b) if j not in used and not _codes_conflict(la, lb)),
        key=lambda t: (-t[0], t[1], t[2]),
    )
    for r, i, j in cands:
        if r < THRESHOLD:
            break
        if i in pairs or j in used:
            continue
        pairs[i] = j
        used.add(j)
    return pairs


def _joined(la: ReadLine | None, lb: ReadLine | None) -> AlignedLine:
    ref = la or lb
    qa = la.qty if la else None
    qb = lb.qty if lb else None
    qty_agree = bool(la and lb and qa is not None and qb is not None and qa == qb
                     and _unit_eq(la.unit, lb.unit))
    word_agree = bool(la and lb and not _codes_conflict(la, lb)
                      and (norm_text(la.raw) == norm_text(lb.raw)
                           or (la.code is not None and la.code == lb.code)))
    return AlignedLine(
        raw=ref.raw, raw_b=lb.raw if (la and lb) else None,
        qty=qa, qty_b=qb if la else None,
        unit=la.unit if la else None, unit_b=lb.unit if (la and lb) else None,
        code=(la.code if la and la.code is not None else (lb.code if lb else None)),
        row_hint=ref.row_hint, qty_agree=qty_agree, word_agree=word_agree,
    )


def align(a: Reading | None, b: Reading | None) -> list[AlignedLine]:
    if a is None and b is None:
        return []
    if a is None or b is None:
        only = a or b
        return [AlignedLine(raw=l.raw, raw_b=None, qty=l.qty, qty_b=None, unit=l.unit, unit_b=None,
                            code=l.code, row_hint=l.row_hint, qty_agree=False, word_agree=False)
                for l in only.lines]
    pairs = _pair(a.lines, b.lines)
    out = [_joined(la, b.lines[pairs[i]] if i in pairs else None) for i, la in enumerate(a.lines)]
    paired_b = set(pairs.values())
    for j, lb in enumerate(b.lines):
        if j not in paired_b:
            out.append(AlignedLine(raw=lb.raw, raw_b=None, qty=lb.qty, qty_b=None, unit=lb.unit, unit_b=None,
                                   code=lb.code, row_hint=lb.row_hint, qty_agree=False, word_agree=False))
    return out


def align_text(r: Reading, original_text: str) -> list[AlignedLine]:
    """Check each model line against a regex parse of its matching source line.

    Matching is one-to-one, greedy by best ratio of norm_text(raw) against
    norm_text(alias_key(source line)) (the source line with its quantity/unit
    removed, so digits do not dilute the score). Floor 0.5: a model line below
    it, or with no source line left, is unverified (both agree flags False).
    """
    source = [s for s in original_text.splitlines() if s.strip()]
    cands = sorted(
        ((SequenceMatcher(None, norm_text(l.raw), norm_text(alias_key(s))).ratio(), i, j)
         for i, l in enumerate(r.lines) for j, s in enumerate(source)),
        key=lambda t: (-t[0], t[1], t[2]),
    )
    match: dict[int, int] = {}
    used: set[int] = set()
    for ratio, i, j in cands:
        if ratio < THRESHOLD:
            break
        if i in match or j in used:
            continue
        match[i] = j
        used.add(j)
    out = []
    for i, l in enumerate(r.lines):
        agree = word = False
        if i in match:
            word = True
            sq, su = parse_qty_unit(source[match[i]])
            agree = l.qty is not None and sq is not None and l.qty == sq and _unit_eq(l.unit, su)
        out.append(AlignedLine(raw=l.raw, raw_b=None, qty=l.qty, qty_b=None, unit=l.unit, unit_b=None,
                               code=l.code, row_hint=l.row_hint, qty_agree=agree, word_agree=word))
    return out
