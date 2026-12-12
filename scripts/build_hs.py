"""Parse Japan Customs' 実行関税率表 chapter pages (j_XX.htm + e_XX.htm) into CSVs.

Usage: python3 -I scripts/build_hs.py data/hs/raw data/hs 73 85

Writes, in the output folder:
  tariff_rows.csv  every row of the schedule (headings, subheadings, text-only levels, 9-digit codes)
  codes.csv        only the 9-digit statistical codes, each with its full path of descriptions
The two language pages are joined row by row; the script stops if their codes disagree.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

RATE_COLS = [
    "general", "temporary", "wto", "gsp", "ldc",
    "epa_singapore", "epa_mexico", "epa_malaysia", "epa_chile", "epa_thailand", "epa_indonesia",
    "epa_brunei", "epa_asean", "epa_philippines", "epa_switzerland", "epa_vietnam", "epa_india",
    "epa_peru", "epa_australia", "epa_mongolia", "epa_cptpp", "epa_eu", "epa_uk",
    "epa_rcep_asean_au_nz", "epa_rcep_china", "epa_rcep_korea", "us_trade_agreement",
]
MFN_COLS = RATE_COLS[:5]
TAIL_COLS = ["unit1", "unit2", "other_laws"]
N_CELLS = 3 + len(RATE_COLS) + len(TAIL_COLS)  # 33


class RowParser(HTMLParser):
    """Collect data rows (<tr name="odd|even">) as lists of (text, style) cells."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, str]]] = []
        self._row: list[tuple[str, str]] | None = None
        self._cell: list[str] | None = None
        self._style = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr" and a.get("name") in ("odd", "even"):
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell, self._style = [], a.get("style") or ""
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")
        elif tag == "img" and self._cell is not None and a.get("alt"):
            self._cell.append(a["alt"])

    def handle_endtag(self, tag):
        if tag == "td" and self._row is not None and self._cell is not None:
            self._row.append((clean("".join(self._cell)), self._style))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def clean(s: str) -> str:
    lines = [re.sub(r"[ \t　\xa0]+", " ", unescape(x)).strip() for x in s.split("\n")]
    return " / ".join(x for x in lines if x)


def indent(style: str) -> int:
    m = re.search(r"padding-left:\s*([\d.]+)em", style)
    return int(float(m.group(1))) if m else 0


def parse(path: Path) -> list[list[tuple[str, str]]]:
    p = RowParser()
    p.feed(path.read_bytes().decode("cp932"))
    for i, r in enumerate(p.rows):
        if len(r) != N_CELLS:
            raise SystemExit(f"{path.name} row {i}: {len(r)} cells, expected {N_CELLS}")
    return p.rows


def build(raw: Path, chapter: str) -> list[dict]:
    ja, en = parse(raw / f"j_{chapter}.htm"), parse(raw / f"e_{chapter}.htm")
    if len(ja) != len(en):
        raise SystemExit(f"chapter {chapter}: {len(ja)} JA rows vs {len(en)} EN rows")
    out: list[dict] = []
    hs4 = hs6 = ""
    stack: list[tuple[int, str, str, dict, dict]] = []  # (level, ja, en, mfn values, mfn source rows) ancestors
    for i, (rj, re_) in enumerate(zip(ja, en)):
        cst, suf = rj[0][0], rj[1][0]
        if (cst, suf) != (re_[0][0], re_[1][0]):
            raise SystemExit(f"chapter {chapter} row {i}: JA {cst}/{suf} vs EN {re_[0][0]}/{re_[1][0]}")
        digits = cst.replace(".", "")
        if re.fullmatch(r"\d{4}", digits):
            hs4, hs6 = digits, ""
        elif re.fullmatch(r"\d{6}", digits):
            hs4, hs6 = digits[:4], digits
        elif cst:
            raise SystemExit(f"chapter {chapter} row {i}: unexpected code {cst!r}")
        # Depth = the page's indent plus the leading dashes inside a subheading ("- Bolts", "-- Other").
        lvl = indent(rj[2][1]) + len(re.match(r"^[-－ ]*", re_[2][0]).group().replace(" ", ""))
        while stack and stack[-1][0] >= lvl:
            stack.pop()
        code9 = ""
        if suf:
            if not re.fullmatch(r"\d{3}", suf) or not hs6:
                raise SystemExit(f"chapter {chapter} row {i}: suffix {suf!r} under {hs6!r}")
            code9 = hs6 + suf
        row = {
            "chapter": chapter, "row": i, "level": lvl, "hs4": hs4, "hs6": hs6,
            "shown_code": cst, "stat_suffix": suf, "code9": code9,
            "desc_ja": rj[2][0], "desc_en": re_[2][0],
            "path_ja": " > ".join([s[1] for s in stack] + [rj[2][0]]),
            "path_en": " > ".join([s[2] for s in stack] + [re_[2][0]]),
        }
        own = {name: cell[0] for name, cell in zip(RATE_COLS, rj[3:])}
        # The schedule prints general/temporary/WTO/GSP/LDC once at the level they apply from (often the
        # 6-digit row, sometimes a "- Other" text row) and EPA rates on every 9-digit row. So each MFN column
        # takes the nearest value at or above this row; EPA columns are the row's own.
        up_val, up_src = (stack[-1][3], stack[-1][4]) if stack else ({}, {})
        mfn = {c: own[c] or up_val.get(c, "") for c in MFN_COLS}
        src = {c: (i if own[c] else up_src.get(c, "")) for c in MFN_COLS}
        row.update(own)
        row.update(mfn)
        row["mfn_from_rows"] = " ".join(str(x) for x in sorted({v for c, v in src.items() if mfn[c]}))
        for name, cell in zip(TAIL_COLS, rj[3 + len(RATE_COLS):]):
            row[name] = cell[0]
        out.append(row)
        stack.append((lvl, rj[2][0], re_[2][0], mfn, src))
    return out


def merge_variants(codes: list[dict]) -> list[dict]:
    """Some codes are printed on two or more rows that differ only in their rate (seasonal duties such as bananas or
    oranges: "if imported from 1 April to 30 September"). Keep one row per 9-digit code: the description becomes the
    goods (the parent level), each rate that differs is shown with its condition, and rate_variants keeps every row."""
    groups: dict[str, list[dict]] = {}
    for r in codes:
        groups.setdefault(r["code9"], []).append(r)
    out = []
    for c, rs in groups.items():
        if len(rs) == 1:
            out.append({**rs[0], "variants": 1, "rate_variants": ""})
            continue
        base = dict(rs[0])
        for lang in ("ja", "en"):
            parts = base[f"path_{lang}"].split(" > ")
            if len(parts) > 1:
                base[f"path_{lang}"] = " > ".join(parts[:-1])
                base[f"desc_{lang}"] = parts[-2]
        cond = lambda r, lang: re.sub(r"^If imported during the period (from )?", "", re.sub(r"^[（(]?\d+[）)]?\s*", "", r[f"desc_{lang}"]).strip())
        for col in RATE_COLS:
            vals = [r[col] for r in rs]
            if len(set(vals)) > 1:
                base[col] = " | ".join(f"{v or '-'} [{cond(r, 'en')}]" for v, r in zip(vals, rs))
        base["variants"] = len(rs)
        base["rate_variants"] = json.dumps([{"cond_ja": cond(r, "ja"), "cond_en": cond(r, "en"), **{k: r[k] for k in RATE_COLS}}
                                            for r in rs], ensure_ascii=False)
        out.append(base)
    return out


def main() -> None:
    raw, dest, chapters = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    rows = [r for ch in chapters for r in build(raw, ch)]
    cols = list(rows[0].keys())
    with open(dest / "tariff_rows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    codes = merge_variants([r for r in rows if r["code9"]])
    dup = [c for c, n in __import__("collections").Counter(r["code9"] for r in codes).items() if n > 1]
    if dup:
        raise SystemExit(f"duplicate 9-digit codes: {sorted(dup)[:10]}")
    with open(dest / "codes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["variants", "rate_variants"])
        w.writeheader()
        w.writerows(codes)
    for ch in chapters:
        n = [r for r in rows if r["chapter"] == ch]
        print(f"chapter {ch}: {len(n)} rows, {len({r['hs4'] for r in n})} headings, "
              f"{len({r['hs6'] for r in n if r['hs6']})} subheadings, {sum(1 for r in n if r['code9'])} 9-digit codes")


if __name__ == "__main__":
    main()
