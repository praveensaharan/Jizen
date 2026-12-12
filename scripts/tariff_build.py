"""Build one edition's clean tariff table from the downloaded chapter pages, with a manifest of counts and checks.

Usage:  python3 -I scripts/tariff_build.py 2026_12_03
Reads   data/hs/raw/<edition>/{j,e}_NN.htm, chapters.txt, fetch_log.json   (from scripts/tariff_fetch.py)
Writes  data/hs/<edition>/tariff_rows.csv   every printed row (headings, subheadings, text levels, 9-digit codes)
        data/hs/<edition>/codes.csv         one row per 9-digit code (seasonal rate rows merged, see build_hs.py)
        data/hs/<edition>/manifest.json     edition, sources (url + sha256), per-chapter counts, checks, failures
The parser is scripts/build_hs.py; a chapter that fails is listed in the manifest instead of stopping the run.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_hs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    edition = sys.argv[1]
    raw = ROOT / "data/hs/raw" / edition
    dest = ROOT / "data/hs" / edition
    dest.mkdir(parents=True, exist_ok=True)
    chapters = (raw / "chapters.txt").read_text().split() if (raw / "chapters.txt").exists() else \
        sorted({p.stem[2:] for p in raw.glob("j_*.htm") if (raw / f"e_{p.stem[2:]}.htm").exists()})
    rows, per, failed = [], {}, {}
    for ch in chapters:
        try:
            r = build_hs.build(raw, ch)
        except SystemExit as e:  # the parser stops on anything it doesn't understand; keep going, report it
            failed[ch] = str(e)
            continue
        rows += r
        codes_ch = build_hs.merge_variants([x for x in r if x["code9"]])
        per[ch] = {"rows": len(r), "headings": len({x["hs4"] for x in r if x["hs4"]}),
                   "subheadings": len({x["hs6"] for x in r if x["hs6"]}), "codes9": len(codes_ch),
                   "seasonal_codes": sum(1 for x in codes_ch if x["variants"] > 1)}
    cols = list(rows[0].keys())
    with open(dest / "tariff_rows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    codes = build_hs.merge_variants([r for r in rows if r["code9"]])
    for r in codes:  # the page prints quantity units in two columns (I and II); many codes use only II, e.g. KG
        r["units"] = " / ".join(u for u in (r["unit1"].strip(), r["unit2"].strip()) if u)
    with open(dest / "codes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["variants", "rate_variants", "units"])
        w.writeheader()
        w.writerows(codes)
    # checks: shape of every code, and how complete the columns are
    dup = [c for c, n in Counter(r["code9"] for r in codes).items() if n > 1]
    bad = [r["code9"] for r in codes if not re.fullmatch(r"\d{9}", r["code9"]) or not r["code9"].startswith(r["hs6"])]
    share = lambda k: round(sum(1 for r in codes if r[k].strip()) / max(1, len(codes)), 3)
    hs6_all = {r["hs6"] for r in rows if r["hs6"]}
    hs6_with_codes = {r["hs6"] for r in codes}
    log = json.loads((raw / "fetch_log.json").read_text()) if (raw / "fetch_log.json").exists() else {}
    manifest = {
        "edition": edition, "edition_date": edition.replace("_", "-"),
        "source": f"https://www.customs.go.jp/tariff/{edition}/index.htm (Japanese) and /english/tariff/{edition}/ (English)",
        "licence": "Japan Customs, Public Data License 1.0 (PDL1.0)",
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chapters_listed": len(chapters), "chapters_built": len(per), "chapters_failed": failed,
        "totals": {"rows": len(rows), "headings": len({r["hs4"] for r in rows if r["hs4"]}), "subheadings": len(hs6_all),
                   "codes9": len(codes), "seasonal_codes": sum(1 for r in codes if r["variants"] > 1),
                   "subheadings_without_9digit": len(hs6_all - hs6_with_codes)},
        "checks": {"duplicate_code9": dup[:20], "malformed_code9": bad[:20],
                   "filled_share": {k: share(k) for k in ("desc_ja", "desc_en", "general", "wto", "units", "other_laws")}},
        "per_chapter": per,
        "files": {name: {"url": v.get("url"), "sha256": v.get("sha256"), "bytes": v.get("bytes")} for name, v in sorted(log.items())},
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("edition", "chapters_listed", "chapters_built", "chapters_failed", "totals", "checks")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
