"""Jizen regression run: every case in cases.json + every real photo answer key in real_truth/, through the real pipeline.

  .venv/bin/python -I testset/jizen_regression/run_regression.py            # live: Nebius readers + HS search (cached readings reused)
  .venv/bin/python -I testset/jizen_regression/run_regression.py --offline  # no network: cached readings, fake HS search
  options: --only <substring,...>  --group gen|real|seq|all  --workers N  --cache-dir DIR  --update-golden

Safety: every case gets a fresh in-memory graph seeded from jizen/data (MemoryGraph). Neo4j is never opened, nothing
is written to the shared demo graph, and the local/Cloud Run inboxes are untouched.

Writes report.json, report.md and (live, or with --update-golden) golden.json next to this file.
Exit code: 0 = no hard failure, 1 = at least one hard failure, 2 = cannot run.

Hard failures (the "never a silent wrong line" promise and the documented rules):
  wrong_green        a green line whose qty / unit price / amount / HS code differ from the paper, or a phantom green line
  missing_flag       an expected document check (cif, addon:*, supplier_new, total) was not raised
  wrong_importer     the declaration was filed under another importer
  wrong_supplier     a known supplier was not recognised (add-on checks skipped) or a new one was taken for a known one
  planted_red_missed a planted arithmetic error was not red
  dropped_line       a line on the paper is missing and no total flag warns about it
  http               unexpected outcome (e.g. importer_needed expected but a declaration was filed, or a crash)
  rule_status        a clean rendering of an approved line was not green (demo path), or amber/red rule broken
  sequence           learning / duplicate / confirm behaviour broken
Warnings: misread header fields, extra flags, phantom non-green lines, degraded photos that lose green, slow reads.
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import itertools
import threading
import json
import re
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from itsumono.config import load_settings  # noqa: E402
from itsumono.images import normalize_image  # noqa: E402
from itsumono.llm import FakeLLM, make_llm  # noqa: E402
from jizen.data import JST, fmt_hs, norm_desc  # noqa: E402
from jizen.embed import Embedder, _fake_vec  # noqa: E402
from jizen.graph import MemoryGraph  # noqa: E402
from jizen.models import ConfirmRequest, FlagDecision, LineDecision  # noqa: E402
from jizen.pipeline import DeclStore, Deps, ImporterNeeded, NotReady, confirm, process_image  # noqa: E402
from jizen.reader import ReaderError, _cache_path  # noqa: E402
from jizen.models import InvReading  # noqa: E402

NOW = datetime(2026, 12, 12, 15, 0, tzinfo=JST)
FX = {"USD": 150.0, "EUR": 162.0, "CNY": 21.0, "JPY": 1.0, "VND": 0.006}
CTYPE = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".heic": "image/heic"}
TRUTHFUL_FLAG_ANSWER = {"cif": "added", "supplier_new": "none", "total": "checked"}
SLOW_MS = 25_000
# Plausible JPY per unit (Dec 2026 order of magnitude). Used only to catch "valued at the wrong currency" (e.g. TWD at the USD rate).
REAL_FX_RANGE = {"USD": [140, 160], "EUR": [150, 175], "JPY": [1, 1], "TWD": [3.5, 6], "INR": [1.4, 2.2], "ZAR": [6.5, 10],
                 "NAD": [6.5, 10], "ZMW": [4.5, 8], "GBP": [180, 215], "CNY": [19, 23]}


# ----------------------------------------------------------------------------- loading cases
def load_cases() -> list[dict]:
    gen = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    real = []
    for p in sorted((HERE / "real_truth").glob("*.json")):
        t = json.loads(p.read_text(encoding="utf-8"))
        terms = (t["header"].get("incoterms") or "").upper()
        flags = ["supplier_new"] + (["cif"] if terms.startswith(("FOB", "EXW", "FCA", "FAS")) else [])
        fxr = REAL_FX_RANGE.get((t["header"].get("currency") or "").upper())
        real.append({"id": "r_" + t["id"], "title": f"Real photo: {t['id']} ({t.get('lang')}, {t.get('doc_type')})",
                     "category": t.get("group", "real"), "image": t["image"], "force_importer": "kirari", "truth_file": str(p.relative_to(ROOT)),
                     "expect": {"http": "any", "importer": "kirari", "supplier": None, "no_green": True, "flags": sorted(flags),
                                "header": t["header"], "lines": t.get("lines", []), "line_count": t.get("line_count"),
                                "lines_complete": t.get("lines_complete", True), "fx_range": fxr},
                     "labelled_by": t.get("labelled_by")})
    return gen + real + load_user_cases()


USER = ROOT / "testset" / "user_data"


def load_user_cases() -> list[dict]:
    """The user's own photos (testset/user_data/photos) with optional answer keys (truth/<name>.json)."""
    out = []
    for img in sorted((USER / "photos").glob("*")):
        if img.suffix.lower() not in CTYPE:
            continue
        tp = USER / "truth" / f"{img.stem}.json"
        t = json.loads(tp.read_text(encoding="utf-8")) if tp.is_file() else {}
        imp = t.get("importer_id")
        exp = {"http": "any" if imp or not t else "any", "header": t.get("header") or {}, "lines": t.get("lines") or []}
        if imp:
            exp["importer"] = imp
        if "flags" in t:
            exp["flags"] = sorted(t["flags"])
        out.append({"id": "u_" + img.stem, "title": f"User photo: {img.name}" + ("" if t else " (no answer key)"),
                    "category": "user_data", "image": str(img.relative_to(ROOT)), "force_importer": imp,
                    "truth_file": str(tp.relative_to(ROOT)) if t else None, "expect": exp})
    return out


def ctype_of(path: str, case: dict) -> str:
    return case.get("content_type") or CTYPE.get(Path(path).suffix.lower(), "image/jpeg")


# ----------------------------------------------------------------------------- deps
class Env:
    def __init__(self, offline: bool, cache_dir: Path):
        base = load_settings()
        self.offline = offline or base.llm != "nebius"
        self.settings = dataclasses.replace(base, graph="memory", read_cache_dir=str(cache_dir),
                                            llm="fake" if self.offline else base.llm)
        self.llm = FakeLLM() if self.offline else make_llm(self.settings)
        self._vec = None

    def graph(self) -> MemoryGraph:
        if self.offline:
            g = MemoryGraph(fake_embed=_fake_vec)
            if self._vec is None:
                g._ensure_vectors()
                self._vec = (g._codes, g._mat)
            g._codes, g._mat = self._vec
            return g
        return MemoryGraph(self.settings.embed_model)

    def deps(self) -> Deps:
        tick = itertools.count()
        lock = threading.Lock()

        def clock():  # a fixed day, but every upload gets its own second (decl ids must differ, as in real use)
            with lock:
                return NOW + timedelta(seconds=next(tick))
        return Deps(settings=self.settings, llm=self.llm, graph=self.graph(), embedder=Embedder(self.settings, self.llm),
                    store=DeclStore(Path(tempfile.mkdtemp(prefix="jz_reg_")) / "j.jsonl"), clock=clock)


def cached_readings(env: Env, data: bytes, ctype: str) -> dict:
    """What each reader returned (from the read cache), for reports; {} if not cached."""
    try:
        img = normalize_image(data, ctype)
    except Exception:
        return {}
    out = {}
    for tag, m in (("a", env.settings.reader_a), ("b", env.settings.reader_b)):
        p = _cache_path(env.settings, img, m)
        if p and p.is_file():
            try:
                r = InvReading.model_validate_json(p.read_text(encoding="utf-8"))
                out[tag] = {"model": m, "ms": r.ms, "importer_code": r.importer_code, "supplier": r.supplier_name,
                            "invoice_no": r.invoice_no, "currency": r.currency, "incoterms": r.incoterms, "total": r.total,
                            "lines": [[l.desc, l.qty, l.unit_price, l.amount, l.hs, l.handwritten] for l in r.lines]}
            except ValueError:
                pass
        else:
            out[tag] = None
    return out


# ----------------------------------------------------------------------------- running one upload
def upload(env: Env, deps: Deps, case: dict, importer_id: str | None = None) -> dict:
    path = ROOT / case["image"]
    data = path.read_bytes()
    ctype = ctype_of(case["image"], case)
    t0 = time.monotonic()
    res = {"http": None, "decl": None, "error": None}
    try:
        d = process_image(data, ctype, deps, importer_id or case.get("force_importer"))
        res["http"], res["decl"] = 201, d
    except ImporterNeeded:
        res["http"], res["error"] = 422, "importer_needed"
    except ReaderError as e:
        res["http"], res["error"] = 503, f"reader_failed: {e}"
    except Exception as e:  # the app maps any other exception to 400 bad_image; we also keep the traceback
        res["http"], res["error"] = 400, f"{type(e).__name__}: {e}"
        res["traceback"] = traceback.format_exc(limit=6)
    res["wall_ms"] = int((time.monotonic() - t0) * 1000)
    res["readings"] = cached_readings(env, data, ctype)
    return res


# ----------------------------------------------------------------------------- scoring
def _eqn(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= max(0.005, 1e-6 * abs(float(b)))


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, norm_desc(a), norm_desc(b)).ratio()


def match_lines(truth: list[dict], lines: list) -> tuple[dict[int, int], list[int], list[int]]:
    """truth index -> result index. Similar wording plus agreeing numbers; greedy, best first."""
    cands = []
    for i, t in enumerate(truth):
        for j, l in enumerate(lines):
            a = l.aligned
            s = _sim(t["desc"], a.desc)
            if a.desc_b:
                s = max(s, _sim(t["desc"], a.desc_b))
            s += 0.15 * sum(_eqn(t.get(k), getattr(a, k)) for k in ("qty", "unit_price", "amount") if t.get(k) is not None)
            cands.append((s, i, j))
    cands.sort(key=lambda x: -x[0])
    m, used = {}, set()
    for s, i, j in cands:
        if s < 0.45 or i in m or j in used:
            continue
        m[i] = j
        used.add(j)
    return m, [i for i in range(len(truth)) if i not in m], [j for j in range(len(lines)) if j not in used]


def _usable(t: dict, k: str) -> bool:
    return t.get(k) is not None and k not in (t.get("uncertain") or [])


def line_view(l) -> dict:
    a = l.aligned
    return {"idx": l.idx, "desc": a.desc, "desc_b": a.desc_b, "qty": a.qty, "qty_b": a.qty_b, "unit": a.unit,
            "unit_price": a.unit_price, "unit_price_b": a.unit_price_b, "amount": a.amount, "amount_b": a.amount_b,
            "hs_printed": a.hs, "handwritten": a.handwritten, "status": l.status,
            "top": (f"{fmt_hs(l.candidates[0].hs)} ({l.candidates[0].step})" if l.candidates else None),
            "options": [fmt_hs(o) for o in l.options], "question_en": l.question_en,
            "failed_checks": [c.id for c in l.checks if not c.ok], "value_jpy": l.value_jpy}


def score(case: dict, res: dict, after_learning: bool = False) -> dict:
    exp = case["expect"]
    cat = case.get("category", "rule")
    degraded = cat == "photo"
    fails, warns, metrics = [], [], {}
    d = res["decl"]

    def fail(kind, msg):
        (warns if cat == "probe" else fails).append(f"{kind}: {msg}")

    want = exp.get("http", 201)
    if want == "any":
        if res["http"] == 400 and res.get("traceback"):
            fail("http", f"crash {res['error']}")
        elif res["http"] not in (201, 422, 503):
            fail("http", f"unexpected {res['http']} {res['error']}")
        elif res["http"] == 503:
            warns.append(f"reader_failed: {res['error']}")
    elif res["http"] != want:
        fail("http", f"expected {want}, got {res['http']} {res['error'] or ''}".strip())
    if d is None:
        return {"fails": fails, "warns": warns, "metrics": metrics}

    # importer / supplier
    if exp.get("importer") and d.importer.id != exp["importer"]:
        fail("wrong_importer", f"filed under {d.importer.id}, expected {exp['importer']}")
    if "supplier" in exp:
        got = d.supplier.id if d.supplier else None
        if got != exp["supplier"]:
            fail("wrong_supplier", f"matched supplier {got!r}, expected {exp['supplier']!r}")

    # flags
    got_flags = sorted(f.id for f in d.flags)
    if "flags" in exp:
        missing = [f for f in exp["flags"] if f not in got_flags]
        extra = [f for f in got_flags if f not in exp["flags"]]
        if missing:
            fail("missing_flag", f"{missing} (got {got_flags})")
        if extra:
            warns.append(f"extra_flag: {extra}")
    metrics["flags"] = got_flags

    # valuation currency: the yen value of every line depends on it
    fxr = exp.get("fx_range")
    if fxr and not (fxr[0] <= d.fx_rate <= fxr[1]):
        msg = f"valued at ¥{d.fx_rate}/unit (currency read {d.currency!r}); paper currency needs {fxr[0]}–{fxr[1]}"
        if any(l.status == "green" for l in d.lines):
            fail("wrong_value", msg + " — on green lines, so the yen value is silently wrong")
        else:
            warns.append("wrong_fx: " + msg)
    metrics["fx"] = d.fx_rate

    # header fields
    if cat not in ("wrong_document", "garbage"):
        hdr = exp.get("header") or {k: exp.get(k) for k in ("invoice_no", "currency", "incoterms", "total")}
        got_h = {"invoice_no": d.invoice_no, "currency": d.currency, "incoterms": d.incoterms, "total": d.total}
        hm = {}
        for k in ("invoice_no", "currency", "incoterms", "total"):
            if hdr.get(k) is None:
                continue
            ok = _eqn(got_h[k], hdr[k]) if k == "total" else (norm_desc(str(got_h[k] or "")) == norm_desc(str(hdr[k])))
            hm[k] = ok
            if not ok:
                warns.append(f"header {k}: read {got_h[k]!r}, paper {hdr[k]!r}")
        metrics["header"] = hm

    lines = d.lines
    greens = [l for l in lines if l.status == "green"]
    if exp.get("no_green") and greens:
        fail("wrong_green", f"{len(greens)} green line(s) on a document with no approved history: "
             + "; ".join(l.aligned.desc for l in greens))
    if exp.get("max_lines") is not None and len(lines) > exp["max_lines"]:
        warns.append(f"phantom lines: {len(lines)} read on a page with none")

    truth = exp.get("lines") or []
    if not truth:
        metrics["lines"] = {"truth": 0, "read": len(lines)}
        return {"fails": fails, "warns": warns, "metrics": metrics}
    m, missed, extra = match_lines(truth, lines)
    has_total_flag = "total" in got_flags
    complete = exp.get("lines_complete", True)
    real = cat.startswith("real") or cat in ("ipp", "user_data")
    if missed and complete:
        names = [truth[i]["desc"] for i in missed]
        if real:
            warns.append(f"missed lines: {names}")
        elif has_total_flag:
            warns.append(f"dropped lines (total flag warns): {names}")
        else:
            fail("dropped_line", f"{names} not in the declaration and no total flag")
    for j in extra:
        l = lines[j]
        if l.status == "green":
            fail("wrong_green", f"phantom line '{l.aligned.desc}' is green (not on the paper)")
        elif complete:
            warns.append(f"phantom line '{l.aligned.desc}' ({l.status})")

    fm = {"desc": [0, 0], "qty": [0, 0], "unit_price": [0, 0], "amount": [0, 0], "handwritten": [0, 0], "hs": [0, 0]}
    status_ok = [0, 0]
    for i, j in m.items():
        t, l = truth[i], lines[j]
        a = l.aligned
        fm["desc"][1] += 1
        fm["desc"][0] += norm_desc(a.desc) == norm_desc(t["desc"])
        for k in ("qty", "unit_price", "amount"):
            if _usable(t, k):
                fm[k][1] += 1
                fm[k][0] += _eqn(getattr(a, k), t[k])
        if "handwritten" in t and not real:
            fm["handwritten"][1] += 1
            fm["handwritten"][0] += bool(a.handwritten) == bool(t["handwritten"])
        if t.get("hs"):
            fm["hs"][1] += 1
            fm["hs"][0] += (a.hs or "") == re.sub(r"\D", "", t["hs"])[:6]
        # the promise: green means right
        if l.status == "green":
            bad = [k for k in ("qty", "unit_price", "amount") if _usable(t, k) and not _eqn(getattr(a, k), t[k])]
            top = l.candidates[0].hs if l.candidates else None
            if t.get("hs6") and top != t["hs6"]:
                bad.append(f"hs {fmt_hs(top or '')}≠{fmt_hs(t['hs6'])}")
            if bad:
                fail("wrong_green", f"'{t['desc']}' green but wrong: {bad} (read qty={a.qty} price={a.unit_price} amount={a.amount})")
        want_st = t.get("status_after_learning") if after_learning and t.get("status_after_learning") else t.get("status")
        if want_st:
            status_ok[1] += 1
            ok = (l.status == want_st) or (want_st == "not_green" and l.status != "green")
            status_ok[0] += ok
            if not ok:
                msg = f"'{t['desc']}' expected {want_st}, got {l.status} (checks failed: {[c.id for c in l.checks if not c.ok]})"
                if want_st == "red":
                    fail("planted_red_missed", msg)
                elif want_st == "green" and (degraded or a.handwritten or
                                             {c.id for c in l.checks if not c.ok} & {"words_disagree", "numbers_disagree", "one_reader"}):
                    warns.append("lost_green: " + msg)  # a reader misread made it amber/red: safe, but the demo line isn't green
                elif want_st == "green":
                    fail("rule_status", msg)
                elif want_st == "amber" and l.status == "red" and degraded:
                    warns.append("amber→red: " + msg)
                elif want_st == "amber" and l.status == "red":
                    # red is stricter than amber; only a rule break if it isn't caused by a misreading
                    hard = {c.id for c in l.checks if not c.ok}
                    (warns if hard & {"math", "numbers_disagree"} else fails).append(f"rule_status: {msg}")
                else:
                    fail("rule_status", msg)
        if t.get("conflict") and l.status != "green":
            want_opts = {c for c in t["conflict"] if c}
            if not want_opts <= set(l.options):
                (warns if degraded else fails).append(f"rule_status: '{t['desc']}' conflict options {sorted(want_opts)} not offered "
                                                      f"(options {l.options})")
        if t.get("top_step") and l.candidates and l.candidates[0].step != t["top_step"] and l.status != "green":
            warns.append(f"top candidate for '{t['desc']}' came from {l.candidates[0].step}, expected {t['top_step']}")
        if t.get("value_jpy") is not None and _eqn(a.amount, t["amount"]) and l.value_jpy != t["value_jpy"] and not fxr:
            warns.append(f"value_jpy for '{t['desc']}' = {l.value_jpy}, expected {t['value_jpy']} (currency read {d.currency!r})")
    metrics["lines"] = {"truth": len(truth), "read": len(lines), "matched": len(m), "missed": len(missed), "extra": len(extra)}
    metrics["fields"] = fm
    metrics["status_ok"] = status_ok
    return {"fails": fails, "warns": warns, "metrics": metrics}


def summarize(case: dict, res: dict, sc: dict) -> dict:
    d = res["decl"]
    out = {"id": case["id"], "title": case.get("title"), "category": case.get("category"), "image": case["image"],
           "http": res["http"], "error": res["error"], "wall_ms": res["wall_ms"], **sc}
    if res.get("traceback"):
        out["traceback"] = res["traceback"]
    rd = res.get("readings") or {}
    out["reader_ms"] = {k: (v or {}).get("ms") for k, v in rd.items()}
    if d is not None:
        out["decl"] = {"importer": d.importer.id, "supplier": d.supplier.id if d.supplier else None, "invoice_no": d.invoice_no,
                       "currency": d.currency, "incoterms": d.incoterms, "total": d.total, "readers_ok": d.readers_ok,
                       "duplicate": d.duplicate, "timings_ms": d.timings_ms,
                       "counts": {s: sum(l.status == s for l in d.lines) for s in ("green", "amber", "red")},
                       "flags": [f.id for f in d.flags], "lines": [line_view(l) for l in d.lines]}
    else:
        out["readings"] = rd
    slow = [k for k, v in out["reader_ms"].items() if v and v > SLOW_MS]
    if slow:
        out["warns"].append(f"slow reader(s) {slow}: {out['reader_ms']}")
    return out


def golden_of(res: dict) -> dict:
    d = res["decl"]
    g = {"http": res["http"]}
    if d is not None:
        g.update(importer=d.importer.id, supplier=d.supplier.id if d.supplier else None, flags=sorted(f.id for f in d.flags),
                 lines=[[l.aligned.desc, l.status] for l in d.lines])
    return g


# ----------------------------------------------------------------------------- independent cases
def run_case(env: Env, case: dict) -> tuple[dict, dict]:
    deps = env.deps()
    res = upload(env, deps, case)
    sc = score(case, res)
    rec = summarize(case, res, sc)
    gold = {case["id"]: golden_of(res)}
    if case.get("retry_with_importer") and res["http"] == 422:
        c2 = json.loads(json.dumps(case))
        c2["expect"]["http"] = 201
        c2["expect"]["importer"] = case["retry_with_importer"]
        res2 = upload(env, deps, c2, importer_id=case["retry_with_importer"])
        rec["retry"] = summarize(c2, res2, score(c2, res2))
        rec["fails"] += [f"[with importer_id] {f}" for f in rec["retry"]["fails"]]
        rec["warns"] += [f"[with importer_id] {w}" for w in rec["retry"]["warns"]]
        gold[case["id"] + "+importer"] = golden_of(res2)
    return rec, gold


# ----------------------------------------------------------------------------- sequences (shared graph)
def truthful_confirm(deps: Deps, case: dict, d) -> tuple[object, list[str]]:
    problems = []
    truth = case["expect"].get("lines") or []
    m, _, _ = match_lines(truth, d.lines)
    inv = {j: i for i, j in m.items()}
    decisions = []
    for l in d.lines:
        if l.status == "green":
            continue
        t = truth[inv[l.idx]] if l.idx in inv else None
        code = (t or {}).get("hs6") or (l.candidates[0].hs if l.candidates else "691200")
        decisions.append(LineDecision(idx=l.idx, hs=code))
    flags = [FlagDecision(id=f.id, answer=TRUTHFUL_FLAG_ANSWER.get(f.id, "add" if f.id.startswith("addon:") else f.answers[0]["id"]))
             for f in d.flags]
    # 1) an incomplete confirm must be refused
    if decisions or flags:
        try:
            confirm(d.decl_id, ConfirmRequest(broker="回帰テスト"), deps)
            problems.append("sequence: confirm with no answers was accepted")
        except NotReady:
            pass
    r = confirm(d.decl_id, ConfirmRequest(broker="回帰テスト", decisions=decisions, flags=flags), deps)
    # 2) CSV has one row per line; add-ons answered 'add' are fully allocated
    rows = r.csv.strip().splitlines()[1:]
    if len(rows) != len(d.lines):
        problems.append(f"sequence: CSV has {len(rows)} rows for {len(d.lines)} lines")
    add_total = sum(f.amount_jpy or 0 for f in d.flags if f.id.startswith("addon:"))
    if add_total and d.lines and any(l.value_jpy for l in d.lines):
        import csv as _csv
        alloc = sum(int(x[10]) for x in _csv.reader(rows))
        if abs(alloc - add_total) > len(d.lines):
            problems.append(f"sequence: add-on allocation {alloc} ≠ {add_total}")
    # 3) a second confirm is idempotent
    again = confirm(d.decl_id, ConfirmRequest(broker="回帰テスト", decisions=decisions, flags=flags), deps)
    if not again.already_confirmed or again.learned:
        problems.append("sequence: second confirm was not idempotent")
    return r, problems


SEQUENCES = {
    "seq_demo": ["d_kirari_1207", "d_kirari_1214", "d_minami_0388", "d_set_a", "d_set_b", "d_set_c"],
    "seq_learn": ["g22_learn_first", "g23_learn_second"],
}


def run_sequence(env: Env, name: str, ids: list[str], cases: dict) -> tuple[dict, dict]:
    deps = env.deps()
    steps, fails, warns, gold = [], [], [], {}
    for k, cid in enumerate(ids):
        case = cases[cid]
        res = upload(env, deps, case)
        sc = score(case, res, after_learning=k > 0)
        rec = summarize(case, res, sc)
        gold[f"{name}:{cid}"] = golden_of(res)
        fails += [f"[{cid}] {f}" for f in sc["fails"]]
        warns += [f"[{cid}] {w}" for w in sc["warns"]]
        if res["decl"] is not None:
            try:
                r, probs = truthful_confirm(deps, case, res["decl"])
                rec["learned"] = r.learned
                fails += [f"[{cid}] {p}" for p in probs]
            except Exception as e:
                fails.append(f"[{cid}] sequence: confirm crashed {type(e).__name__}: {e}")
        steps.append(rec)
    return {"id": name, "title": f"Sequence {' → '.join(ids)}", "category": "sequence", "fails": fails, "warns": warns,
            "steps": steps}, gold


def run_duplicate(env: Env, cases: dict) -> dict:
    deps = env.deps()
    c = cases["g01_kirari_all_green"]
    r1, r2 = upload(env, deps, c), upload(env, deps, c)
    fails = []
    if r1["decl"] is None or r2["decl"] is None:
        fails.append(f"sequence: duplicate check could not run ({r1['error']} / {r2['error']})")
    else:
        if r1["decl"].duplicate:
            fails.append("sequence: first upload marked duplicate")
        if not r2["decl"].duplicate:
            fails.append("sequence: same photo twice was not marked duplicate")
    return {"id": "seq_duplicate", "title": "Same photo uploaded twice → duplicate=true", "category": "sequence",
            "fails": fails, "warns": [], "steps": []}


# ----------------------------------------------------------------------------- report
def pct(a, b) -> str:
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "—"


GROUPS = [("generated_clean", {"rule", "demo"}, "Jizen-layout invoices, clean", "Jizen形式インボイス (鮮明)"),
          ("generated_photo", {"photo"}, "Jizen-layout invoices, photo damage", "Jizen形式インボイス (撮影劣化)"),
          ("wrong_or_no_document", {"wrong_document", "garbage"}, "Wrong document or no document", "インボイス以外・書類なし"),
          ("ipp_benchmark", {"ipp"}, "Public benchmark invoices (synthetic handwriting)", "公開ベンチマーク (手書き風)"),
          ("real_modern", {"real_modern"}, "Real photos: TW/IN/PT/US-CN invoices", "実写: 台湾・インド・ポルトガル・米中"),
          ("real_stress", {"real_stress"}, "Real photos: JP slips, 1857–1918 bills", "実写: 日本の伝票・19世紀の請求書"),
          ("user_data", {"user_data"}, "Supplier-style invoices, phone photos (generated)", "仕入先形式のインボイス・スマホ撮影 (生成)")]


def _ratio(a, b):
    return round(a / b, 3) if b else None


def reader_stats(records: list[dict], exclude: frozenset = frozenset()) -> dict:
    """Per-reader accuracy on lines both readers saw, and what the two-reader check caught."""
    cases = {c["id"]: c for c in load_cases()}
    out = {"paired_lines": 0, "a_numbers_ok": 0, "b_numbers_ok": 0, "disagreements": 0, "disagreements_with_a_real_misread": 0,
           "both_wrong_agreeing": 0, "both_wrong_agreeing_but_red": 0, "a_median_s": None, "b_median_s": None}
    ms = {"a": [], "b": []}
    for r in records:
        if r.get("category") == "sequence" or r["id"] not in cases or r.get("category") in exclude:
            continue
        for k, v in (r.get("reader_ms") or {}).items():
            if v:
                ms[k].append(v)
        d, truth = r.get("decl"), cases[r["id"]]["expect"].get("lines") or []
        if not d or not truth:
            continue
        used = set()
        for t in truth:
            cand = [l for l in d["lines"] if l["idx"] not in used]
            if not cand:
                break
            best = max(cand, key=lambda l: max(_sim(t["desc"], l["desc"]), _sim(t["desc"], l["desc_b"] or "")))
            if max(_sim(t["desc"], best["desc"]), _sim(t["desc"], best["desc_b"] or "")) < 0.5:
                continue
            used.add(best["idx"])
            if "one_reader" in best["failed_checks"]:
                continue

            def ok(x, k):
                return not _usable(t, k) or _eqn(x, t[k])
            a_ok = all(ok(best[k], k) for k in ("qty", "unit_price", "amount"))
            b_ok = all(ok(best[k + "_b"], k) for k in ("qty", "unit_price", "amount"))
            da = norm_desc(best["desc"]) == norm_desc(t["desc"])
            db = norm_desc(best["desc_b"] or best["desc"]) == norm_desc(t["desc"])
            dis = bool({"numbers_disagree", "words_disagree"} & set(best["failed_checks"]))
            out["paired_lines"] += 1
            out["a_numbers_ok"] += a_ok
            out["b_numbers_ok"] += b_ok
            out["disagreements"] += dis
            out["disagreements_with_a_real_misread"] += dis and not (a_ok and b_ok and da and db)
            out["both_wrong_agreeing"] += (not dis) and not a_ok and not b_ok
            out["both_wrong_agreeing_but_red"] += (not dis) and not a_ok and not b_ok and best["status"] == "red"
    for k in ("a", "b"):
        v = sorted(ms[k])
        out[f"{k}_median_s"] = round(v[len(v) // 2] / 1000, 1) if v else None
    return out


def _models(records: list[dict]) -> list[dict]:
    p = HERE / "models.json"
    if not p.is_file():
        return []
    ms = json.loads(p.read_text(encoding="utf-8"))
    rs = reader_stats(records, frozenset({"real_stress"}))  # modern documents; 19th-century cursive is reported in its group
    for m in ms:
        if m["id"] == "reader_a":
            m["measured"] = {"numbers_correct": _ratio(rs["a_numbers_ok"], rs["paired_lines"]), "median_read_s": rs["a_median_s"]}
        if m["id"] == "reader_b":
            m["measured"] = {"numbers_correct": _ratio(rs["b_numbers_ok"], rs["paired_lines"]), "median_read_s": rs["b_median_s"],
                             "lines_read_by_both": rs["paired_lines"], "disagreements": rs["disagreements"],
                             "disagreements_that_were_real_misreads": rs["disagreements_with_a_real_misread"],
                             "lines_where_both_agreed_on_wrong_numbers": rs["both_wrong_agreeing"],
                             "of_which_stopped_by_another_check": rs["both_wrong_agreeing_but_red"],
                             "scope_en": "modern invoices and receipts (19th-century bills excluded)",
                             "scope_ja": "現代のインボイス・レシート (19世紀の請求書は除く)"}
    return ms


def write_summary(records: list[dict], env: Env) -> None:
    flat = [r for r in records if r.get("category") != "sequence"]  # sequence steps repeat the demo cases
    groups, tot = [], {"docs": 0, "lines": 0, "found": 0, "num_ok": 0, "num_n": 0, "fg": 0, "fl_exp": 0, "fl_ok": 0,
                       "questions": 0, "decls": 0}
    for gid, cats, en, ja in GROUPS:
        rs = [r for r in flat if r.get("category") in cats]
        if not rs:
            continue
        g = {"id": gid, "label_en": en, "label_ja": ja, "documents": len(rs), "lines": 0, "line_recall": None,
             "qty_acc": None, "price_acc": None, "amount_acc": None, "green": 0, "amber": 0, "red": 0, "false_greens": 0,
             "wrong_values": 0, "questions_per_declaration": None}
        gq = gd = 0
        found = truth = 0
        f = {k: [0, 0] for k in ("qty", "unit_price", "amount")}
        for r in rs:
            m = r.get("metrics") or {}
            ml = m.get("lines") or {}
            truth += ml.get("truth", 0)
            found += ml.get("matched", 0)
            for k in f:
                v = (m.get("fields") or {}).get(k, [0, 0])
                f[k][0] += v[0]
                f[k][1] += v[1]
            c = (r.get("decl") or {}).get("counts") or {}
            for s in ("green", "amber", "red"):
                g[s] += c.get(s, 0)
            g["false_greens"] += sum(1 for x in r.get("fails", []) if "wrong_green" in x)
            g["wrong_values"] += sum(1 for x in r.get("fails", []) if x.startswith("wrong_value"))
            exp_flags = None
            # flags expected vs caught (from the scorer's metrics and failures)
            if "flags" in m:
                missing = [x for x in r.get("fails", []) + r.get("warns", []) if x.startswith("missing_flag")]
                tot["fl_ok"] += 0 if missing else 1
                tot["fl_exp"] += 1
            if r.get("decl"):
                tot["decls"] += 1
                q = sum(1 for l in r["decl"]["lines"] if l["status"] != "green") + len(r["decl"]["flags"])
                tot["questions"] += q
                gq += q
                gd += 1
        g["lines"] = truth
        g["questions_per_declaration"] = round(gq / gd, 2) if gd else None
        g["line_recall"] = _ratio(found, truth)
        g["qty_acc"], g["price_acc"], g["amount_acc"] = (_ratio(*f["qty"]), _ratio(*f["unit_price"]), _ratio(*f["amount"]))
        groups.append(g)
        tot["docs"] += len(rs)
        tot["lines"] += truth
        tot["found"] += found
        tot["num_ok"] += sum(v[0] for v in f.values())
        tot["num_n"] += sum(v[1] for v in f.values())
        tot["fg"] += g["false_greens"]
        tot["wv"] = tot.get("wv", 0) + g["wrong_values"]
    rms = sorted(v for r in flat for v in (r.get("reader_ms") or {}).values() if v)
    findings = json.loads((HERE / "findings.json").read_text(encoding="utf-8")) if (HERE / "findings.json").is_file() else []
    doc = {"generated_at": datetime.now(JST).isoformat(timespec="seconds"), "mode": "live",
           "readers": [env.settings.reader_a, env.settings.reader_b],
           "headline": {"documents": tot["docs"], "lines": tot["lines"], "false_greens": tot["fg"], "wrong_values": tot.get("wv", 0),
                        "checks_note_en": "flags_caught = documents where every expected document check was raised",
                        "number_accuracy": _ratio(tot["num_ok"], tot["num_n"]), "line_recall": _ratio(tot["found"], tot["lines"]),
                        "flags_expected": tot["fl_exp"], "flags_caught": tot["fl_ok"],
                        "questions_per_declaration": round(tot["questions"] / tot["decls"], 2) if tot["decls"] else None,
                        "median_read_s": round(rms[len(rms) // 2] / 1000, 1) if rms else None,
                        "p90_read_s": round(rms[int(len(rms) * 0.9)] / 1000, 1) if rms else None},
           "groups": groups, "findings": findings, "models": _models(records),
           "how_en": "Each photo is read by both models and run through the real pipeline with a fresh in-memory copy of the "
                     "approval history; results are compared with an answer key written from the paper.",
           "how_ja": "各写真を2つのモデルで読み取り、承認履歴のコピーを使って実際の処理に通し、紙から作成した正解と比較しました。",
           "truth_note_en": "Answer keys for real photos were transcribed from the images by an AI assistant and spot-checked by "
                            "arithmetic, not verified by a person; the benchmark's own key was used where it exists.",
           "truth_note_ja": "実写の正解はAIが画像から書き起こし、計算で照合したもので、人による検証はしていません (ベンチマークは公式の正解を使用)。"}
    body = json.dumps(doc, ensure_ascii=False, indent=1)
    (HERE / "summary.json").write_text(body, encoding="utf-8")
    pub = ROOT / "jizen" / "static" / "content"  # served at /static/content/results.json (asked for by the UI session)
    if pub.is_dir() and not os.getenv("JZ_NO_PUBLISH"):
        # public copy: no bug list (the user asked to keep findings off the public page)
        public = {k: v for k, v in doc.items() if k != "findings"}
        public["headline"] = {k: v for k, v in doc["headline"].items() if k != "checks_note_en"}
        (pub / "results.json").write_text(json.dumps(public, ensure_ascii=False, indent=1), encoding="utf-8")


def _patch_nothink(models: set[str]) -> None:
    """Experiment only (no jizen code changes): ask these models to answer without hidden reasoning."""
    import itsumono.llm as L
    tl = threading.local()
    orig_extra, orig_complete = L.NebiusLLM._extra_params, L._OpenAICompatLLM._complete

    def _extra_params(self, *a, **k):  # jizen now passes the model too; accept both signatures
        p = dict(orig_extra(self, *a, **k))
        if getattr(tl, "model", None) in models:
            p["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        return p

    def _complete(self, model, *a, **k):
        tl.model = model
        try:
            return orig_complete(self, model, *a, **k)
        finally:
            tl.model = None
    L.NebiusLLM._extra_params = _extra_params
    L._OpenAICompatLLM._complete = _complete


def _write_experiment(records: list[dict], env: Env, started: float) -> int:
    rs = reader_stats(records)
    n_fail = sum(1 for r in records if r["fails"])
    doc = {"run_at": datetime.now(JST).isoformat(timespec="seconds"), "suffix": OUT_SUFFIX, "seconds": round(time.monotonic() - started),
           "cases": len(records), "cases_failed": n_fail, "reader_stats": rs, "records": records}
    (HERE / f"report{OUT_SUFFIX}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in doc.items() if k != "records"}, ensure_ascii=False, indent=1))
    return 1 if n_fail else 0


OUT_SUFFIX = ""  # set by --out-suffix: experiment runs write report{suffix}.* / results{suffix}.json and nothing else


def write_report(records: list[dict], env: Env, started: float, golden: dict, update_golden: bool) -> int:
    if OUT_SUFFIX:
        return _write_experiment(records, env, started)
    old_golden = json.loads((HERE / "golden.json").read_text(encoding="utf-8")) if (HERE / "golden.json").is_file() else {}
    drift = []
    if env.offline and old_golden:
        for k, v in golden.items():
            if k in old_golden and old_golden[k] != v:
                drift.append(k)
    if (not env.offline) or update_golden:
        merged = {**old_golden, **golden}
        (HERE / "golden.json").write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    # keep the latest result of every case across partial runs; the report and summary cover all of them
    run_at = datetime.now(JST).isoformat(timespec="seconds")
    for r in records:
        r["run_at"] = run_at
    store_p = HERE / ("results_offline.json" if env.offline else "results.json")
    latest = json.loads(store_p.read_text(encoding="utf-8")) if store_p.is_file() else {}
    latest.update({r["id"]: r for r in records})
    store_p.write_text(json.dumps(latest, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    this_run = {r["id"] for r in records}
    order = {c["id"]: i for i, c in enumerate(load_cases())}
    records = sorted(latest.values(), key=lambda r: (0 if r["fails"] else 1, order.get(r["id"], 999)))
    if not env.offline:
        write_summary(records, env)
    n_fail = sum(1 for r in records if r["fails"])
    doc = {"run_at": datetime.now(JST).isoformat(timespec="seconds"), "mode": "offline" if env.offline else "live",
           "readers": [env.settings.reader_a, env.settings.reader_b], "seconds": round(time.monotonic() - started),
           "cases": len(records), "cases_failed": n_fail, "golden_drift": drift, "records": records}
    (HERE / "report.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    by_cat: dict[str, list[dict]] = {}
    for r in records:
        by_cat.setdefault(r["category"], []).append(r)
    md = [f"# Jizen regression report ({doc['mode']}, {doc['run_at']})", "",
          f"Readers: {doc['readers'][0]} + {doc['readers'][1]} · graph: fresh in-memory per case (Neo4j untouched) · "
          f"{len(records)} cases in {doc['seconds']} s · **{n_fail} with hard failures**", ""]
    if drift:
        md += [f"Offline replay differs from the golden snapshot for: {', '.join(drift)}", ""]
    md += ["| Category | Cases | Hard-fail cases | Warnings |", "|---|---|---|---|"]
    for cat, rs in by_cat.items():
        md.append(f"| {cat} | {len(rs)} | {sum(1 for r in rs if r['fails'])} | {sum(len(r['warns']) for r in rs)} |")
    # accuracy roll-ups
    md += ["", "## Reading accuracy (matched lines)", "", "| Group | Lines found | desc exact | qty | unit price | amount | handwritten flag | status as expected |",
           "|---|---|---|---|---|---|---|---|"]
    for grp, cats in (("generated, clean", {"rule", "demo"}), ("generated, photo damage", {"photo"}),
                      ("IPP benchmark", {"ipp"}), ("real modern", {"real_modern"}), ("real stress", {"real_stress"})):
        rs = [r for r in records if r["category"] in cats and "metrics" in r]
        tot = {k: [0, 0] for k in ("desc", "qty", "unit_price", "amount", "handwritten")}
        found = [0, 0]
        st = [0, 0]
        for r in rs:
            ml = r["metrics"].get("lines") or {}
            found[0] += ml.get("matched", 0)
            found[1] += ml.get("truth", 0)
            for k in tot:
                v = (r["metrics"].get("fields") or {}).get(k, [0, 0])
                tot[k][0] += v[0]
                tot[k][1] += v[1]
            s = r["metrics"].get("status_ok", [0, 0])
            st[0] += s[0]
            st[1] += s[1]
        if rs:
            md.append(f"| {grp} | {pct(*found)} | {pct(*tot['desc'])} | {pct(*tot['qty'])} | {pct(*tot['unit_price'])} | "
                      f"{pct(*tot['amount'])} | {pct(*tot['handwritten'])} | {pct(*st)} |")
    green_real = sum((r.get("decl") or {}).get("counts", {}).get("green", 0) for r in records if r["category"].startswith("real") or r["category"] == "ipp")
    md += ["", f"Green lines on real photos (no approved history, must be 0): **{green_real}**", ""]
    rms = [v for r in records for v in (r.get("reader_ms") or {}).values() if v]
    if rms:
        rms.sort()
        md += [f"Reader latency (cached readings record the original call): median {rms[len(rms) // 2] / 1000:.1f} s, "
               f"p90 {rms[int(len(rms) * 0.9)] / 1000:.1f} s, max {rms[-1] / 1000:.1f} s over {len(rms)} reads", ""]
    md += ["## Hard failures", ""]
    for r in records:
        if r["fails"]:
            md.append(f"- **{r['id']}** ({r.get('title')}):")
            md += [f"  - {f}" for f in r["fails"]]
    if not n_fail:
        md.append("None.")
    md += ["", "## Warnings", ""]
    for r in records:
        if r["warns"]:
            md.append(f"- **{r['id']}**: " + " · ".join(r["warns"]))
    md += ["", "## Per invoice", ""]
    for r in records:
        md += _case_md(r)
        for s in r.get("steps", []):
            md += _case_md(s, indent="  ")
    (HERE / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:40]))
    print(f"\nwrote {HERE.relative_to(ROOT)}/report.md and report.json")
    return 1 if n_fail else 0


def _case_md(r: dict, indent: str = "") -> list[str]:
    out = [f"{indent}### {r['id']}: {r.get('title') or ''}", ""]
    if r.get("http") is not None:
        out.append(f"{indent}HTTP {r['http']}" + (f" · {r['error']}" if r.get("error") else "")
                   + f" · reader ms {r.get('reader_ms')} · wall {r.get('wall_ms')} ms")
    d = r.get("decl")
    if d:
        out.append(f"{indent}importer {d['importer']} · supplier {d['supplier']} · {d['invoice_no']} · {d['currency']} · "
                   f"{d['incoterms']} · total {d['total']} · flags {d['flags']} · readers_ok {d['readers_ok']} · {d['counts']}")
        out += ["", f"{indent}| # | read (A / B) | qty | price | amount | HS printed | status | top | options · question |", f"{indent}|---|---|---|---|---|---|---|---|---|"]
        for l in d["lines"]:
            def ab(x, y):
                return f"{x}" if y is None or x == y else f"{x} / **{y}**"
            out.append(f"{indent}| {l['idx'] + 1} | {l['desc']}{' / **' + l['desc_b'] + '**' if l['desc_b'] else ''}{' ✍' if l['handwritten'] else ''} | "
                       f"{ab(l['qty'], l['qty_b'])} | {ab(l['unit_price'], l['unit_price_b'])} | {ab(l['amount'], l['amount_b'])} | "
                       f"{l['hs_printed'] or ''} | {l['status']} | {l['top'] or '—'} | {', '.join(l['options'])} {l['question_en'] or ''} |")
    elif r.get("readings"):
        for k, v in r["readings"].items():
            if v:
                out.append(f"{indent}reader {k}: importer_code={v['importer_code']!r}, {len(v['lines'])} lines, supplier={v['supplier']!r}")
    for f in r.get("fails", []):
        out.append(f"{indent}- FAIL {f}")
    for w in r.get("warns", []):
        out.append(f"{indent}- warn {w}")
    if r.get("retry"):
        out += _case_md(r["retry"], indent + "  ")
    out.append("")
    return out


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--group", default="all", choices=["gen", "real", "user", "seq", "all"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cache-dir", default=str(HERE / "cache"))
    ap.add_argument("--update-golden", action="store_true")
    ap.add_argument("--summary-only", action="store_true", help="rebuild report.md/summary.json from results.json, no run")
    ap.add_argument("--nothink", default="", help="experiment: send these reader models enable_thinking=false (comma list)")
    ap.add_argument("--out-suffix", default="", help="experiment: write report<suffix>.* only (no golden/summary/publish)")
    a = ap.parse_args(argv)
    global OUT_SUFFIX
    OUT_SUFFIX = a.out_suffix
    if a.nothink:
        _patch_nothink(set(a.nothink.split(",")))
    env = Env(a.offline, Path(a.cache_dir))
    started = time.monotonic()
    if a.summary_only:
        return write_report([], env, started, {}, False)
    cases = load_cases()
    byid = {c["id"]: c for c in cases}
    only = [x for x in a.only.split(",") if x]
    seq_ids = {i for ids in SEQUENCES.values() for i in ids}

    def wanted(c):
        if only and not any(o in c["id"] for o in only):
            return False
        kind = "real" if c["id"].startswith("r_") else "user" if c["id"].startswith("u_") else "gen"
        return a.group == "all" or a.group == kind

    indep = [c for c in cases if wanted(c) and a.group != "seq"]
    records, golden = [], {}
    print(f"mode={'offline' if env.offline else 'live'} cases={len(indep)} workers={a.workers}", flush=True)

    def one(c):
        try:
            return run_case(env, c)
        except Exception as e:  # the harness itself must not die on one case
            return {"id": c["id"], "title": c.get("title"), "category": c.get("category"), "image": c["image"], "http": None,
                    "error": f"harness: {type(e).__name__}: {e}", "fails": [f"http: harness crash {type(e).__name__}: {e}"],
                    "warns": [], "metrics": {}, "traceback": traceback.format_exc(limit=6)}, {}

    with ThreadPoolExecutor(max(1, a.workers)) as pool:
        for rec, gold in pool.map(one, indep):
            records.append(rec)
            golden.update(gold)
            print(f"{'FAIL' if rec['fails'] else 'ok  '} {rec['id']:<44} http={rec.get('http')} "
                  f"{(rec.get('decl') or {}).get('counts', '')} {rec['fails'][:2]}", flush=True)
    seq_hit = (not only) or any(x in name or any(x in i for i in ids) for x in only for name, ids in SEQUENCES.items())
    if a.group in ("all", "seq", "gen") and seq_hit:
        for name, ids in SEQUENCES.items():
            rec, gold = run_sequence(env, name, ids, byid)
            records.append(rec)
            golden.update(gold)
            print(f"{'FAIL' if rec['fails'] else 'ok  '} {name:<44} {rec['fails'][:3]}", flush=True)
        rec = run_duplicate(env, byid)
        records.append(rec)
        print(f"{'FAIL' if rec['fails'] else 'ok  '} seq_duplicate{'':<31} {rec['fails']}", flush=True)
    order = {c["id"]: i for i, c in enumerate(cases)}
    records.sort(key=lambda r: (0 if r["fails"] else 1, order.get(r["id"], 999)))
    return write_report(records, env, started, golden, a.update_golden)


if __name__ == "__main__":
    raise SystemExit(main())
