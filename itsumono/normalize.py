from __future__ import annotations

import re
import unicodedata

from itsumono.units import UNIT_MAP, fold_unit

USUAL_TOKENS = ["いつもの", "いつも通り", "前回と同じ", "the usual", "usual",
                "same as usual", "same as last time", "hamesha wala"]

_STRIP = re.compile(r"[\s・、。,.!?]+")


def _kata_to_hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = _kata_to_hira(s)
    return _STRIP.sub("", s)


_KD = {c: i for i, c in enumerate("〇一二三四五六七八九")}
_KANJI_NUM = re.compile(r"[〇一二三四五六七八九十]+")


def _kanji_value(k: str) -> int:
    if "十" in k:
        head, _, tail = k.partition("十")
        tens = _KD[head[-1]] if head else 1
        ones = _KD[tail[0]] if tail else 0
        return tens * 10 + ones
    return int("".join(str(_KD[c]) for c in k))


_NUM = re.compile(r"\d+(?:\.\d+)?|[〇一二三四五六七八九十]+")
_TOKENS_DESC = sorted(UNIT_MAP, key=len, reverse=True)
_KANA_ONLY = re.compile(r"[぀-ゟ]")


def _is_ascii_word(tok: str) -> bool:
    return tok.isascii() and tok[0].isalpha()


def _unit_prefix(rest: str) -> tuple[str, int] | None:
    f = fold_unit(rest)
    for tok in _TOKENS_DESC:
        if f.startswith(tok):
            nxt = f[len(tok):len(tok) + 1]
            if _is_ascii_word(tok) and nxt.isascii() and nxt.isalpha():
                continue
            if len(tok) == 1 and _KANA_ONLY.match(tok) and nxt and _KANA_ONLY.match(nxt):
                continue
            return UNIT_MAP[tok], len(tok)
    return None


def _unit_suffix(before: str) -> str | None:
    f = fold_unit(before)
    for tok in _TOKENS_DESC:
        if f.endswith(tok):
            pre = f[: len(f) - len(tok)][-1:]
            if _is_ascii_word(tok) and pre.isascii() and pre.isalpha():
                continue
            return UNIT_MAP[tok]
    return None


_LEAD = re.compile(r"^\s*(?:[-*•・‐–]+|\(\d+\)|\d+[.)](?=\s|\D))\s*")


def _strip_lead(t: str) -> str:
    """Drop a leading list marker (bullet or enumerator); never touches ー or inner hyphens."""
    return _LEAD.sub("", t, count=1)


def _parse(s: str):
    """Return (qty, unit, cut_start, cut_end, text) or None. Works on the NFKC original text.

    A kanji numeral only counts as a quantity if it is the last numeral and is followed by a
    unit token / end of string, or preceded by a x marker; otherwise it is part of the name.
    """
    t = _strip_lead(unicodedata.normalize("NFKC", s))
    ms = list(_NUM.finditer(t))
    if not ms:
        return None
    m = ms[-1]
    is_kanji = not m.group()[0].isdigit()
    before = t[: m.start()]
    stripped = before.rstrip()
    marker = stripped[-1:] in ("×", "x", "X")
    start = len(stripped) - 1 if marker else m.start()
    after = t[m.end():]
    lead = len(after) - len(after.lstrip())
    hit = _unit_prefix(after.lstrip())
    if is_kanji and not (marker or hit or not after.strip()):
        return None
    qty = float(_kanji_value(m.group())) if is_kanji else float(m.group())
    if hit:
        return qty, hit[0], start, m.end() + lead + hit[1], t
    unit = _unit_suffix(stripped[:-1].rstrip()) if marker else None
    return qty, unit, start, m.end(), t


def parse_qty_unit(s: str) -> tuple[float | None, str | None]:
    p = _parse(s)
    if p is None:
        return None, None
    return p[0], p[1]


def alias_key(raw: str) -> str:
    p = _parse(raw)
    if p is None:
        return norm_text(_strip_lead(unicodedata.normalize("NFKC", raw)))
    _, _, a, b, t = p
    return norm_text(t[:a] + t[b:])


_USUAL_NORM = [norm_text(x) for x in USUAL_TOKENS]


def is_usual(raw: str) -> bool:
    n = norm_text(raw)
    return any(u in n for u in _USUAL_NORM)
