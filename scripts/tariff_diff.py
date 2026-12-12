"""Compare two editions of Japan's 9-digit tariff table, and list the saved approvals that need a second look.

Usage:
  python3 -I scripts/tariff_diff.py data/hs/<old>/codes.csv data/hs/<new>/codes.csv [--approvals approvals.csv] [--out diff.json]

approvals.csv (optional) has at least the columns importer_id, description, code9 (9 digits, no dots); other columns
are carried through (approved_by, approved_at …). Export it from the graph before an edition change.

What counts as a change, per 6-digit subheading (old codes O, new codes N):
  split      a code disappeared and two or more new codes appeared under the same subheading: the old approval
             must become a question ("which of these?"), never a silent re-map
  renumbered one code disappeared and exactly one appeared under the same subheading (likely the same goods)
  removed    a code disappeared and nothing new appeared: its goods moved to a sibling code
  added      a new code appeared next to codes that still exist: the siblings' approvals may now be too broad
             (typically "Other" was narrowed), so they are re-checked too
  changed    the same code with a different description, duty or EPA rate, unit or other-law codes
  hs6_gone   the whole subheading disappeared (an HS revision such as HS2028)
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

WATCH = ["desc_ja", "desc_en", "path_en", "general", "temporary", "wto", "gsp", "ldc", "unit1", "unit2", "other_laws"]


def load(path: Path) -> dict[str, dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return {r["code9"]: r for r in csv.DictReader(f) if r.get("code9")}


def fmt(c: str) -> str:
    return f"{c[:4]}.{c[4:6]}-{c[6:]}" if len(c) == 9 else c


def diff(old: dict[str, dict], new: dict[str, dict]) -> dict:
    by6_old, by6_new = defaultdict(set), defaultdict(set)
    for c in old:
        by6_old[c[:6]].add(c)
    for c in new:
        by6_new[c[:6]].add(c)
    out = {"split": [], "renumbered": [], "removed": [], "added": [], "changed": [], "hs6_gone": [], "hs6_new": []}
    status: dict[str, dict] = {}  # old code9 -> what happened to it
    for h6 in sorted(set(by6_old) | set(by6_new)):
        o, n = by6_old.get(h6, set()), by6_new.get(h6, set())
        if o and not n:
            out["hs6_gone"].append({"hs6": h6, "codes": sorted(o)})
            for c in o:
                status[c] = {"kind": "hs6_gone", "candidates": []}
            continue
        if n and not o:
            out["hs6_new"].append({"hs6": h6, "codes": sorted(n)})
            continue
        gone, came = sorted(o - n), sorted(n - o)
        if gone and len(came) >= 2:
            for c in gone:
                out["split"].append({"code9": c, "into": came, "desc_en": old[c]["desc_en"]})
                status[c] = {"kind": "split", "candidates": came}
        elif gone and len(came) == 1:
            for c in gone:
                out["renumbered"].append({"code9": c, "to": came[0], "desc_en_old": old[c]["desc_en"], "desc_en_new": new[came[0]]["desc_en"]})
                status[c] = {"kind": "renumbered", "candidates": came}
        elif gone:
            for c in gone:
                out["removed"].append({"code9": c, "siblings": sorted(n), "desc_en": old[c]["desc_en"]})
                status[c] = {"kind": "removed", "candidates": sorted(n)}
        if came and not gone:
            out["added"].append({"hs6": h6, "codes": came, "next_to": sorted(o & n)})
            for c in o & n:
                status.setdefault(c, {"kind": "sibling_added", "candidates": sorted(n)})
        for c in sorted(o & n):
            ch = {k: [old[c].get(k, ""), new[c].get(k, "")] for k in WATCH if old[c].get(k, "") != new[c].get(k, "")}
            epa = {k: [old[c].get(k, ""), new[c].get(k, "")] for k in new[c] if k.startswith("epa_") and old[c].get(k, "") != new[c].get(k, "")}
            if ch or epa:
                out["changed"].append({"code9": c, "fields": {**ch, **epa}})
                if any(k in ch for k in ("desc_ja", "desc_en", "path_en")):
                    status.setdefault(c, {"kind": "description_changed", "candidates": [c]})
    out["summary"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
    out["summary"].update({"codes_old": len(old), "codes_new": len(new)})
    out["_status"] = status
    return out


def recheck(approvals: Path, status: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    rows = []
    with open(approvals, newline="", encoding="utf-8") as f:
        for a in csv.DictReader(f):
            c = (a.get("code9") or "").replace(".", "").replace("-", "")
            s = status.get(c)
            if not s:
                continue
            q_en = {"split": "The code you approved was split. Which of these is it?",
                    "renumbered": "The code you approved was renumbered. Is it this one?",
                    "removed": "The code you approved no longer exists. Which code now covers it?",
                    "hs6_gone": "The whole subheading changed. Classify this item again.",
                    "sibling_added": "A new code was added next to the one you approved. Does the new one fit better?",
                    "description_changed": "The wording of the code you approved changed. Does it still fit?"}[s["kind"]]
            rows.append({**a, "code9": c, "kind": s["kind"], "question_en": q_en,
                         "options": [{"code9": x, "shown": fmt(x), "desc_en": new.get(x, {}).get("desc_en", ""),
                                      "desc_ja": new.get(x, {}).get("desc_ja", "")} for x in s["candidates"]]})
    return rows


def main() -> None:
    args = sys.argv[1:]
    if len(args) < 2:
        raise SystemExit(__doc__)
    old_p, new_p = Path(args[0]), Path(args[1])
    appr = Path(args[args.index("--approvals") + 1]) if "--approvals" in args else None
    out_p = Path(args[args.index("--out") + 1]) if "--out" in args else None
    old, new = load(old_p), load(new_p)
    d = diff(old, new)
    status = d.pop("_status")
    if appr:
        d["recheck"] = recheck(appr, status, new)
        d["summary"]["approvals_to_recheck"] = len(d["recheck"])
    d["old"], d["new"] = str(old_p), str(new_p)
    text = json.dumps(d, ensure_ascii=False, indent=1)
    if out_p:
        out_p.write_text(text + "\n", encoding="utf-8")
    print(json.dumps(d["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
