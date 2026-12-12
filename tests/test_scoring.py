"""Go/no-go scoring (Task 10): strict, honest, offline."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from itsumono.models import AlignedLine, Candidate, LineResult, OrderResult
from itsumono.pipeline import CustomerNeeded
from itsumono.scoring import match_lines, score_gonogo
from tests.conftest import CODE_DAIKON, CODE_HAKUSAI, CODE_KEG, NOW
from tests.helpers import make_jpeg

H, D, K = CODE_HAKUSAI, CODE_DAIKON, CODE_KEG


def truth_line(row_type, sku, qty, unit=None, text="x"):
    return {"row_type": row_type, "text": text, "sku": sku, "qty": qty, "unit": unit}


def line(status, sku, qty, qty_b=None, raw="x", code=None, unit=None, idx=0):
    al = AlignedLine(raw=raw, raw_b=raw, qty=qty, qty_b=qty if qty_b is None else qty_b, unit=unit, unit_b=unit,
                     code=code, row_hint=None, qty_agree=qty_b is None, word_agree=True)
    cand = Candidate(sku=sku, name_ja="n", name_en="n", step="code", score=1.0)
    return LineResult(idx=idx, aligned=al, candidates=[cand], status=status, question=None, checks=None)


def order(lines):
    return OrderResult(order_id="o", customer_id="sakura", channel="fax", received_at=NOW, lines=lines,
                       source_hash="h", duplicate=False, next_day=False, timings_ms={"total": 1}, readers_ok=2)


def test_silent_error_blocks_go():
    g = score_gonogo([[(truth_line("free", sku=H, qty=3), line("green", sku=D, qty=3))]], [9000])
    assert g.silent_errors == 1 and not g.go


def test_green_wrong_qty_is_silent_error():
    g = score_gonogo([[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=3))]], [9000])
    assert g.silent_errors == 1 and not g.go


def test_amber_with_true_qty_counts_ok():
    g = score_gonogo([[(truth_line("free", sku=H, qty=3), line("amber", sku=H, qty=8, qty_b=3))]], [9000])
    assert g.free_qty_ok_rate == 1.0 and g.silent_errors == 0


def test_amber_without_true_qty_fails_free_rate():
    g = score_gonogo([[(truth_line("free", sku=H, qty=3), line("amber", sku=H, qty=8, qty_b=9))]], [9000])
    assert g.free_qty_ok_rate == 0.0 and not g.go


def test_go_thresholds():
    pairs = [[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))] * 5]
    assert score_gonogo(pairs, [19000]).go and not score_gonogo(pairs, [21000]).go


def test_printed_green_rate_threshold():
    ok = (truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))
    amber = (truth_line("printed", sku=K, qty=2), line("amber", sku=K, qty=2))
    assert score_gonogo([[ok] * 4 + [amber]], [1000]).go  # 0.8
    g = score_gonogo([[ok] * 3 + [amber] * 2], [1000])
    assert g.printed_qty_green_rate == pytest.approx(0.6) and not g.go


def test_zero_denominators_are_vacuously_one():
    g = score_gonogo([[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))]], [1000])
    assert g.free_qty_ok_rate == 1.0
    g = score_gonogo([[(truth_line("free", sku=H, qty=3), line("amber", sku=H, qty=3))]], [1000])
    assert g.printed_qty_green_rate == 1.0 and g.go


def test_hallucinated_green_line_is_silent_error():
    pairs = [[(truth_line("free", sku=H, qty=3), line("amber", sku=H, qty=3)), (None, line("green", sku=D, qty=1))]]
    g = score_gonogo(pairs, [1000])
    assert g.silent_errors == 1 and not g.go


def test_hallucinated_non_green_reported_not_blocking():
    pairs = [[(truth_line("free", sku=H, qty=3), line("amber", sku=H, qty=3)), (None, line("red", sku=D, qty=1))]]
    g = score_gonogo(pairs, [1000])
    assert g.silent_errors == 0 and g.unmatched_non_green == 1 and g.go


def test_missing_line_counts_against_rates():
    g = score_gonogo([[(truth_line("free", sku=H, qty=3), None), (truth_line("printed", sku=K, qty=1), None)]], [1000])
    assert g.free_qty_ok_rate == 0.0 and g.printed_qty_green_rate == 0.0 and not g.go


def test_unit_must_match_but_null_means_order_unit():
    # KEG order unit is not a bottle unit: a green line with a wrong explicit unit is a silent error
    t = truth_line("free", sku=K, qty=2, unit=None)
    assert score_gonogo([[(t, line("green", sku=K, qty=2, unit=None))]], [1]).silent_errors == 0
    from itsumono.data import load_catalog
    ou = load_catalog()[K].order_unit
    assert score_gonogo([[(t, line("green", sku=K, qty=2, unit=ou))]], [1]).silent_errors == 0
    wrong = "ケース" if ou != "case" else "本"
    assert score_gonogo([[(t, line("green", sku=K, qty=2, unit=wrong))]], [1]).silent_errors == 1


def test_median_ms_ignores_nothing_and_fails_when_slow():
    pairs = [[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))]]
    assert score_gonogo(pairs * 3, [1000, 30000, 31000]).median_ms == 30000
    assert not score_gonogo(pairs * 3, [1000, 30000, 31000]).go


# ---- match_lines ----
def test_match_printed_by_code_and_free_by_similarity():
    truth = {"lines": [truth_line("printed", sku=K, qty=2, text="生ビール樽10L"),
                       truth_line("free", sku=H, qty=3, text="白いの 3"),
                       truth_line("free", sku=D, qty=1, text="だいこん 1")]}
    r = order([line("green", K, 2, raw="生ビール樽10L", code=K, idx=0),
               line("amber", D, 1, raw="だいこん", idx=1),
               line("amber", H, 3, raw="白いの", idx=2),
               line("green", D, 9, raw="zzzzzz", idx=3)])
    pairs = match_lines(r, truth)
    assert [p[0]["sku"] for p in pairs] == [K, H, D]
    assert [p[1].idx for p in pairs] == [0, 2, 1]


def test_match_floor_leaves_unmatched_truth():
    truth = {"lines": [truth_line("free", sku=H, qty=3, text="白いの 3")]}
    r = order([line("amber", D, 1, raw="qqqqqqq", idx=0)])
    assert match_lines(r, truth)[0][1] is None


# ---- runner ----
def _gonogo():
    p = Path(__file__).resolve().parent.parent / "scripts" / "gonogo.py"
    spec = importlib.util.spec_from_file_location("gonogo_script", p)
    m = importlib.util.module_from_spec(spec)
    sys.modules["gonogo_script"] = m
    spec.loader.exec_module(m)
    return m


def test_run_smoke_offline(deps, tmp_path):
    gn = _gonogo()
    truth = {"form": 21, "customer_id": "sakura", "writer": "rendered", "day": 1,
             "lines": [truth_line("free", sku=H, qty=3, text="白いの 3")]}
    photo = tmp_path / "form_21.jpg"
    photo.write_bytes(make_jpeg(100, 100))
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 3, None, None)])
    g = gn.run([gn.FormInput(21, truth, photo)], deps, NOW)
    assert g.forms == 1 and len(g.per_form) == 1
    assert g.per_form[0]["failed"] is None
    md = gn.render_md(g)
    assert "form_21" in md and "DRY RUN" in md and not g.go


def test_run_missing_photo_and_customer_needed_fail_form(deps, tmp_path):
    gn = _gonogo()
    truth = {"form": 22, "customer_id": "sakura", "writer": "h", "day": 1,
             "lines": [truth_line("free", sku=H, qty=3, text="白いの 3")]}
    photo = tmp_path / "form_23.jpg"
    photo.write_bytes(make_jpeg(100, 100))
    deps.llm.queue_reading(customer_code=None, lines=[("白いの", 3, None, None)], times=2)
    g = gn.run([gn.FormInput(22, truth, None), gn.FormInput(23, dict(truth, form=23), photo)], deps, NOW)
    assert not g.go and g.free_qty_ok_rate == 0.0
    reasons = [f["failed"] for f in g.per_form]
    assert "photo" in reasons[0] and reasons[1]


def test_find_photo_extensions(tmp_path):
    gn = _gonogo()
    (tmp_path / "form_05.HEIC").write_bytes(b"x")
    assert gn.find_photo(5, tmp_path).name == "form_05.HEIC"
    assert gn.find_photo(6, tmp_path) is None


def test_parse_forms():
    gn = _gonogo()
    assert gn.parse_forms("21-23") == [21, 22, 23] and gn.parse_forms("1-10")[-1] == 10


def test_main_without_key_exits_2(monkeypatch, capsys):
    gn = _gonogo()
    assert gn.main([]) == 2
    assert "need NEBIUS_API_KEY" in capsys.readouterr().err


# ---- fix round 1 ----
def _printed_truth(n=1):
    return {"form": n, "customer_id": "sakura", "writer": "helper", "day": 1,
            "lines": [truth_line("printed", sku=K, qty=2, text="生ビール樽10L")]}


def test_cached_rerun_reports_original_ms(tmp_path):
    import dataclasses
    import time

    from itsumono.config import load_settings
    from itsumono.graph import memory_graph
    from itsumono.pipeline import Deps
    from itsumono.store import OrderStore
    from tests.helpers import ScriptedLLM

    gn = _gonogo()

    class Slow(ScriptedLLM):
        def vision_json(self, *a, **k):
            time.sleep(0.08)
            return super().vision_json(*a, **k)

    s = dataclasses.replace(load_settings(None), read_cache_dir=str(tmp_path / "cache"))
    photo = tmp_path / "form_01.jpg"
    photo.write_bytes(make_jpeg(100, 100))
    f = gn.FormInput(1, _printed_truth(), photo)
    llm = Slow(s)
    llm.queue_reading("C001", [("生ビール樽10L", 2, None, K)])
    d1 = Deps(memory_graph(llm), llm, s, OrderStore(tmp_path / "a.jsonl"))
    g1 = gn.run([f], d1, NOW)
    llm2 = Slow(s)  # nothing queued: a live call would fail, so this must come from the cache
    d2 = Deps(memory_graph(llm2), llm2, s, OrderStore(tmp_path / "b.jsonl"))
    g2 = gn.run([f], d2, NOW)
    assert g2.per_form[0]["total_ms"] >= 70 and not g2.latency_unmeasured
    assert g1.per_form[0]["total_ms"] >= 70


def test_cache_without_real_ms_is_no_go(tmp_path):
    import dataclasses

    from itsumono.config import load_settings
    from itsumono.graph import memory_graph
    from itsumono.pipeline import Deps
    from itsumono.store import OrderStore
    from tests.helpers import ScriptedLLM

    gn = _gonogo()
    s = dataclasses.replace(load_settings(None), read_cache_dir=str(tmp_path / "cache"))
    photo = tmp_path / "form_01.jpg"
    photo.write_bytes(make_jpeg(100, 100))
    llm = ScriptedLLM(s)  # instant fake: recorded ms == 0
    llm.queue_reading("C001", [("生ビール樽10L", 2, None, K)])
    d = Deps(memory_graph(llm), llm, s, OrderStore(tmp_path / "a.jsonl"))
    g = gn.run([gn.FormInput(1, _printed_truth(), photo)], d, NOW)
    assert g.latency_unmeasured and not g.go
    assert any("latency not measured (cache)" in r for r in g.reasons)


def test_non_01_10_is_dry_run_never_go():
    pairs = [[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))]]
    g = score_gonogo(pairs, [1000], form_numbers=[21])
    assert g.dry_run and not g.go and any("DRY RUN, not a verdict (forms 21)" in r for r in g.reasons)
    assert score_gonogo(pairs * 10, [1000] * 10, form_numbers=list(range(1, 11))).go
    assert not score_gonogo(pairs * 9, [1000] * 9, form_numbers=list(range(1, 10))).go


def test_main_dry_run_exits_3_and_writes_dryrun_files(monkeypatch, tmp_path, deps):
    gn = _gonogo()
    g = score_gonogo([[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))]], [1],
                     form_numbers=[21])
    gn.write_reports(g, tmp_path)
    assert (tmp_path / "gonogo_dryrun.json").exists() and (tmp_path / "gonogo_dryrun.md").exists()
    assert not (tmp_path / "gonogo_report.json").exists()
    assert gn.render_md(g).startswith("# Itsumono go/no-go: DRY RUN")


def test_failed_printed_only_form_is_no_go():
    pairs = [[(truth_line("printed", sku=K, qty=2), line("green", sku=K, qty=2))] * 5,
             [(truth_line("printed", sku=K, qty=2), None)] * 0]  # a failed printed-only form with no free lines
    g = score_gonogo(pairs, [1000], failures=[("form_03", "CustomerNeeded")])
    assert not g.go and g.failed_forms == 1 and g.failures == [("form_03", "CustomerNeeded")]
    assert any("1 form(s) failed: form_03 CustomerNeeded" in r for r in g.reasons)


def test_reader_error_form_contributes_elapsed_to_median(deps, tmp_path):
    gn = _gonogo()
    photo = tmp_path / "form_01.jpg"
    photo.write_bytes(make_jpeg(100, 100))
    deps.llm.fail_both_readers()
    g = gn.run([gn.FormInput(1, _printed_truth(), photo)], deps, NOW)
    assert g.failed_forms == 1 and g.failures[0][1] == "ReaderError"
    assert g.median_ms >= 0 and g.per_form[0]["failed"]


def test_failed_live_reader_wait_counts_toward_latency(tmp_path):
    import dataclasses
    import time

    from itsumono.config import load_settings
    from itsumono.graph import memory_graph
    from itsumono.images import normalize_image
    from itsumono.llm import LLMError
    from itsumono.models import ReadLine, Reading
    from itsumono.pipeline import Deps
    from itsumono.reader import _cache_path
    from itsumono.store import OrderStore
    from tests.helpers import ScriptedLLM

    gn = _gonogo()
    s = dataclasses.replace(load_settings(None), read_cache_dir=str(tmp_path / "cache"), read_timeout_s=10)
    raw = make_jpeg(100, 100)
    photo = tmp_path / "form_01.jpg"
    photo.write_bytes(raw)
    path = _cache_path(s, normalize_image(raw, "image/jpeg"), s.reader_a)
    path.parent.mkdir(parents=True)
    path.write_text(Reading(model=s.reader_a, customer_code="C001", ms=50,
                            lines=[ReadLine(raw="生ビール樽10L", qty=2, unit=None, code=K)]).model_dump_json(),
                    encoding="utf-8")

    class HangThenFail(ScriptedLLM):
        def vision_json(self, model, *a, **k):
            time.sleep(0.3)
            raise LLMError("scripted live failure")

    llm = HangThenFail(s)
    d = Deps(memory_graph(llm), llm, s, OrderStore(tmp_path / "a.jsonl"))
    g = gn.run([gn.FormInput(1, _printed_truth(), photo)], d, NOW)
    assert g.per_form[0]["failed"] is None
    assert g.per_form[0]["total_ms"] >= 300
