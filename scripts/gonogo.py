"""Go/no-go on the real pipeline: photos of handwritten order forms, nothing confirmed.

Run: .venv/bin/python -I scripts/gonogo.py [--forms 1-10] [--no-cache]
Exit: 0 = GO, 1 = NO-GO, 2 = cannot run (no NEBIUS_API_KEY), 3 = dry run (forms != 1-10, not a verdict).
Reports: testset/gonogo_report.{json,md} (dry runs: testset/gonogo_dryrun.{json,md})
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import itsumono.pipeline as _pipeline  # noqa: E402
from itsumono.data import JST  # noqa: E402
from itsumono.pipeline import CustomerNeeded, Deps, process_image  # noqa: E402
from itsumono.reader import ReaderError  # noqa: E402
from itsumono.scoring import GoNoGo, extra_lines, match_lines, score_form, score_gonogo  # noqa: E402

TESTSET = ROOT / "testset"
DEMO_NOW = datetime(2026, 12, 12, 9, 0, tzinfo=JST)
EXTS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".heic": "image/heic"}


@dataclasses.dataclass
class FormInput:
    form: int
    truth: dict
    photo: Path | None


def parse_forms(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def find_photo(n: int, photos_dir: Path = TESTSET / "photos") -> Path | None:
    for p in sorted(photos_dir.glob(f"form_{n:02d}.*")):
        if p.suffix.lower() in EXTS:
            return p
    return None


def run(forms: list[FormInput], deps: Deps, now: datetime = DEMO_NOW) -> GoNoGo:
    pairs_per_form, ms, per_form, failures = [], [], [], []
    cached = bool(deps.settings.read_cache_dir)
    seen: list = []
    real_read = _pipeline.read_image

    def recording(*a, **k):
        r = real_read(*a, **k)
        seen.extend(x for x in r if x is not None)
        return r

    _pipeline.read_image = recording
    try:
        return _run(forms, deps, now, pairs_per_form, ms, per_form, failures, cached, seen)
    finally:
        _pipeline.read_image = real_read


def _run(forms, deps, now, pairs_per_form, ms, per_form, failures, cached, seen) -> GoNoGo:
    unmeasured = False
    for f in forms:
        seen.clear()
        t_start = time.perf_counter()
        name = f"form_{f.form:02d}"
        rec = {"form": name, "failed": None, "total_ms": None, "silent": [], "lines": []}
        pairs = [(t, None) for t in f.truth["lines"]]
        if f.photo is None:
            rec["failed"] = "photo missing"
        else:
            try:
                res = process_image(f.photo.read_bytes(), EXTS[f.photo.suffix.lower()], None, now, deps)
            except CustomerNeeded:
                rec["failed"] = "CustomerNeeded: header not detected"
            except ReaderError as exc:
                rec["failed"] = f"ReaderError: {exc}"
                ms.append(int((time.perf_counter() - t_start) * 1000))
            else:
                pairs = match_lines(res, f.truth)
                pairs += [(None, l) for l in extra_lines(res, pairs)]
                # Cached readings return instantly: use the ms recorded when they were really made.
                real = max((r.ms for r in seen), default=0)
                if cached and real <= 0:
                    unmeasured = True
                    lat = res.timings_ms["total"]
                else:
                    # wall-clock read time is a lower bound: it includes any live wait (a failed/hung reader returns None)
                    read_part = max(real, res.timings_ms["read"]) if cached else res.timings_ms["read"]
                    lat = read_part + res.timings_ms["total"] - res.timings_ms["read"]
                ms.append(lat)
                rec["total_ms"] = lat
                rec["customer_id"] = res.customer_id
                rec["customer_expected"] = f.truth.get("customer_id")
                for t, l in pairs:
                    rec["lines"].append({
                        "truth": (t or {}).get("text"), "truth_sku": (t or {}).get("sku"),
                        "truth_qty": (t or {}).get("qty"), "raw": l.aligned.raw if l else None,
                        "got_sku": (l.candidates[0].sku if l and l.candidates else None),
                        "got_qty": l.aligned.qty if l else None, "qty_b": l.aligned.qty_b if l else None,
                        "status": l.status if l else "MISSING"})
        s = score_form(pairs)
        if rec["failed"]:
            failures.append((name, rec["failed"].split(":")[0]))
        rec["silent"] = s["silent_lines"]
        rec["counts"] = {k: s[k] for k in ("printed", "printed_green_ok", "free", "free_ok", "silent", "extra_non_green")}
        pairs_per_form.append(pairs)
        per_form.append(rec)
    g = score_gonogo(pairs_per_form, ms, failures, unmeasured, [f.form for f in forms])
    g.per_form = per_form
    return g


def render_md(g: GoNoGo) -> str:
    out = [f"# Itsumono go/no-go: {'DRY RUN' if g.dry_run else 'GO' if g.go else 'NO-GO'}", "",
           f"- forms: {g.forms}", f"- silent errors: {g.silent_errors} (must be 0)",
           f"- printed qty green rate: {g.printed_qty_green_rate:.2f} (>= 0.80)",
           f"- free qty ok rate: {g.free_qty_ok_rate:.2f} (= 1.00)",
           f"- median latency: {g.median_ms} ms (<= 20000)",
           f"- unmatched non-green result lines (not blocking): {g.unmatched_non_green}", ""]
    if g.reasons:
        out += ["## Reasons", *[f"- {r}" for r in g.reasons], ""]
    out += ["## Per form", "", "| form | status | ms | printed green ok | free qty ok | silent | extra non-green |",
            "|---|---|---|---|---|---|---|"]
    for r in g.per_form:
        c = r["counts"]
        out.append(f"| {r['form']} | {'FAILED: ' + r['failed'] if r['failed'] else 'ok'} | {r['total_ms'] or '-'} | "
                   f"{c['printed_green_ok']}/{c['printed']} | {c['free_ok']}/{c['free']} | {c['silent']} | "
                   f"{c['extra_non_green']} |")
    bad = [(r["form"], s) for r in g.per_form for s in r["silent"]]
    if bad:
        out += ["", "## Silent errors", *[f"- {f}: {s}" for f, s in bad]]
    return "\n".join(out) + "\n"


def write_reports(g: GoNoGo, out_dir: Path = TESTSET) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "gonogo_dryrun" if g.dry_run else "gonogo_report"
    (out_dir / f"{stem}.json").write_text(json.dumps(dataclasses.asdict(g), ensure_ascii=False, indent=2),
                                                encoding="utf-8")
    (out_dir / f"{stem}.md").write_text(render_md(g), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--forms", default="1-10", help="e.g. 1-10 or 21-30 (dry run on rendered forms)")
    ap.add_argument("--no-cache", action="store_true", help="do not use testset/cache for reader replies")
    args = ap.parse_args(argv)
    if not args.no_cache:
        os.environ["READ_CACHE_DIR"] = str(TESTSET / "cache")
    from itsumono.config import load_settings
    settings = load_settings()
    if not settings.nebius_api_key:
        print("need NEBIUS_API_KEY (put it in .env)", file=sys.stderr)
        return 2
    from itsumono.graph import load_graph
    from itsumono.llm import make_llm
    from itsumono.store import OrderStore
    llm = make_llm(settings)
    graph = load_graph(settings, llm)
    print(f"graph={type(graph).__name__} llm={type(llm).__name__} cache={settings.read_cache_dir or 'off'}")
    deps = Deps(graph=graph, llm=llm, settings=settings, store=OrderStore(log_path=TESTSET / "gonogo_orders.jsonl"))
    forms = []
    for n in parse_forms(args.forms):
        tp = TESTSET / "truth" / f"form_{n:02d}.json"
        if not tp.exists():
            print(f"truth file missing: {tp}", file=sys.stderr)
            return 2
        photo = find_photo(n)
        if photo is None:
            print(f"photo missing for form_{n:02d} (counts as failed)", file=sys.stderr)
        forms.append(FormInput(n, json.loads(tp.read_text(encoding="utf-8")), photo))
    g = run(forms, deps, DEMO_NOW)
    write_reports(g)
    print(render_md(g))
    return 3 if g.dry_run else 0 if g.go else 1


if __name__ == "__main__":
    sys.exit(main())
