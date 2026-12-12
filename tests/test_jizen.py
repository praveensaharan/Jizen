"""Jizen offline tests: green rule, flags, confirm/learn, idempotency. FakeLLM + MemoryGraph, no network."""
from __future__ import annotations

import io
from datetime import datetime

import pytest
from PIL import Image

from itsumono.config import load_settings
from itsumono.llm import FakeLLM
from jizen.data import JST
from jizen.embed import Embedder, _fake_vec
from jizen.graph import MemoryGraph
from jizen.models import ConfirmRequest, FlagDecision, LineDecision
from jizen.pipeline import DeclStore, Deps, ImporterNeeded, NotReady, confirm, process_image


def _png(color=(255, 255, 255)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(b, "PNG")
    return b.getvalue()


def _line(desc, qty, price, amount, hs=None, row=None, hw=False):
    return {"desc": desc, "qty": qty, "unit": "pcs", "unit_price": price, "amount": amount, "hs": hs, "row": row, "handwritten": hw}


def _reading(code, supplier, lines, terms="FOB Haiphong", total=None):
    return {"importer_code": code, "supplier_name": supplier, "invoice_no": "INV-T", "currency": "USD",
            "incoterms": terms, "total": total, "lines": lines}


@pytest.fixture
def deps(tmp_path):
    s = load_settings()
    llm = FakeLLM()
    return Deps(settings=s, llm=llm, graph=MemoryGraph(fake_embed=_fake_vec), embedder=Embedder(s, llm),
                store=DeclStore(tmp_path / "j.jsonl"), clock=lambda: datetime(2026, 12, 12, 14, 0, tzinfo=JST))


def _queue(deps, a, b=None):
    deps.llm.script.setdefault(deps.settings.reader_a, []).append(a)
    deps.llm.script.setdefault(deps.settings.reader_b, []).append(b if b is not None else a)


KIRARI = ("IM-101", "Hanoi Craft Ceramics JSC")


def test_precedent_with_agreement_is_green_and_cif_flag(deps):
    _queue(deps, _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)]))
    d = process_image(_png(), "image/png", deps)
    assert d.importer.id == "kirari" and d.supplier.id == "hanoi_craft"
    assert d.lines[0].status == "green" and d.lines[0].candidates[0].approved_by == "田中"
    assert [f.id for f in d.flags] == ["cif"]


def test_model_pick_is_never_green(deps):
    _queue(deps, _reading(*KIRARI, [_line("Ceramic mug", 200, 1.2, 240.0, None, 5, True)]))
    d = process_image(_png(), "image/png", deps)
    assert d.lines[0].status != "green"
    assert d.lines[0].options


def test_supplier_code_conflicting_with_precedent_is_amber(deps):
    _queue(deps, _reading("IM-202", "Shenzhen Brightway Electronics Co., Ltd.",
                          [_line("LED module 12V", 1500, 1.4, 2100.0, "9405.42", 4)], terms="FOB Shenzhen", total=2100.0))
    d = process_image(_png(), "image/png", deps)
    l = d.lines[0]
    assert l.status == "amber" and l.options == ["853951", "940542"]
    assert {f.id for f in d.flags} == {"addon:mould", "addon:free_parts", "cif"}


def test_reader_number_disagreement_and_bad_math_are_red(deps):
    a = _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1),
                           _line("Glass tumbler 300ml", 300, 0.85, 999.0, "7013.37", 2)])
    b = _reading(*KIRARI, [_line("Stoneware mug 350ml", 4000, 1.10, 440.0, "6912.00", 1),
                           _line("Glass tumbler 300ml", 300, 0.85, 999.0, "7013.37", 2)])
    _queue(deps, a, b)
    d = process_image(_png(), "image/png", deps)
    assert [l.status for l in d.lines] == ["red", "red"]


def test_one_reader_only_cannot_be_green(deps):
    deps.llm.script[deps.settings.reader_a] = [_reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)])]
    deps.llm.script[deps.settings.reader_b] = []
    d = process_image(_png(), "image/png", deps)
    assert d.readers_ok == 1 and d.lines[0].status == "amber"


def test_total_mismatch_flag_and_unknown_importer(deps):
    _queue(deps, _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)], total=500.0))
    d = process_image(_png(), "image/png", deps)
    assert any(f.id == "total" and f.status == "amber" and {a["id"] for a in f.answers} == {"explained", "checked"} for f in d.flags)
    _queue(deps, _reading(None, "Unknown Co", [_line("Thing", 1, 1.0, 1.0)]))
    with pytest.raises(ImporterNeeded):
        process_image(_png((0, 0, 0)), "image/png", deps)


def test_confirm_learns_then_same_words_are_green_and_confirm_is_idempotent(deps):
    _queue(deps, _reading(*KIRARI, [_line("Ceramic mug", 200, 1.2, 240.0, None, 5, True)]))
    d = process_image(_png(), "image/png", deps)
    with pytest.raises(NotReady):
        confirm(d.decl_id, ConfirmRequest(broker="田中"), deps)
    r = confirm(d.decl_id, ConfirmRequest(broker="田中", decisions=[LineDecision(idx=0, hs="6912.00")],
                                          flags=[FlagDecision(id="cif", answer="added")]), deps)
    assert r.learned == [{"desc": "Ceramic mug", "hs": "6912.00", "importer": "kirari", "importer_name": "株式会社きらり雑貨",
                          "approved_by": "田中", "n": 1}]
    again = confirm(d.decl_id, ConfirmRequest(broker="田中", decisions=[LineDecision(idx=0, hs="6912.00")],
                                              flags=[FlagDecision(id="cif", answer="added")]), deps)
    assert again.already_confirmed and again.learned == []
    _queue(deps, _reading(*KIRARI, [_line("ceramic  MUG", 150, 1.2, 180.0, None, 3, True)]))
    d2 = process_image(_png((10, 10, 10)), "image/png", deps)
    assert d2.lines[0].status == "green" and d2.lines[0].candidates[0].hs == "691200"


def test_addon_added_is_allocated_in_csv(deps):
    _queue(deps, _reading("IM-202", "Shenzhen Brightway Electronics Co., Ltd.",
                          [_line("USB-C cable 1m", 5000, 0.62, 3100.0, "8544.42", 1)], terms="CIF Tokyo"))
    d = process_image(_png(), "image/png", deps)
    assert d.lines[0].status == "green"
    r = confirm(d.decl_id, ConfirmRequest(flags=[FlagDecision(id="addon:mould", answer="add"),
                                                 FlagDecision(id="addon:free_parts", answer="unrelated")]), deps)
    row = r.csv.splitlines()[1].split(",")
    assert row[10] == "1800000" and "¥1,800,000" in r.report_ja


def test_history_draft_then_confirmed_with_period_totals_and_exports(deps):
    from jizen.history import History, export, summary
    h = History(deps.graph)  # MemoryGraph -> in-memory history
    _queue(deps, _reading("IM-202", "Shenzhen Brightway Electronics Co., Ltd.",
                          [_line("USB-C cable 1m", 5000, 0.62, 3100.0, "8544.42", 1)], terms="CIF Tokyo"))
    d = process_image(_png(), "image/png", deps)
    h.save(d, deps.store.image(d.decl_id))
    assert h.get(d.decl_id)[3] == "draft" and h.get(d.decl_id)[1]  # image thumbnail stored
    req = ConfirmRequest(broker="佐藤", flags=[FlagDecision(id="addon:mould", answer="add"),
                                                FlagDecision(id="addon:free_parts", answer="unrelated")])
    r = confirm(d.decl_id, req, deps)
    h.save(d, None, req, "佐藤", r)
    got = h.get(d.decl_id)
    assert got[3] == "confirmed" and got[1] and got[2].broker == "佐藤"
    s = summary(h, year=2026, quarter=4, importer_id="minami")
    k = s["kpis"]
    assert k["declarations"] == 1 and k["confirmed"] == 1 and k["addon_jpy"] == 1_800_000
    assert k["outside_invoice_flagged_jpy"] == 2_120_000 and k["taxable_jpy"] == k["goods_value_jpy"] + 1_800_000
    assert [m["month"] for m in s["by_month"]] == ["2026-10", "2026-11", "2026-12"] and s["by_month"][2]["declarations"] == 1
    assert s["by_chapter"][0]["chapter"] == "85" and s["by_broker"][0]["name"] == "佐藤"
    assert summary(h, year=2026, quarter=1)["kpis"]["declarations"] == 0
    body, media, name = export(h, "csv", year=2026, quarter=4)
    assert body.startswith("﻿") and name == "jizen_2026-Q4.csv" and "minami" in body
    body, _, name = export(h, "lines", year=2026, month=12)
    assert name == "jizen_2026-12_lines.csv" and "8544.42" in body
    assert h.items(year=2026, q="usb-c")[0]["decl_id"] == d.decl_id and h.items(year=2026, q="nothing-like-this") == []


@pytest.mark.parametrize("country,terms,flag,answers", [
    ("JP", "FOB Haiphong", "cif", {"added", "na"}),
    ("US", "FOB Haiphong", None, None),
    ("US", "CIF Los Angeles", "fob", {"deducted", "na"}),
    ("EU", "EXW Hanoi", "cif", {"added", "na"}),
    ("JP", "CIF Tokyo", None, None),
])
def test_country_switch_changes_the_freight_rule(deps, country, terms, flag, answers):
    _queue(deps, _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)], terms=terms))
    d = process_image(_png(), "image/png", deps, country=country)
    assert d.country == country and d.valuation_basis == ("FOB" if country == "US" else "CIF")
    got = [f for f in d.flags if f.id in ("cif", "fob")]
    if flag is None:
        assert got == []
    else:
        assert got[0].id == flag and {a["id"] for a in got[0].answers} == answers and got[0].evidence["country"] == country
    assert d.lines[0].status == "green"  # classification memory is the same in every country


def test_us_addon_cites_us_law(deps):
    _queue(deps, _reading("IM-202", "Shenzhen Brightway Electronics Co., Ltd.",
                          [_line("USB-C cable 1m", 5000, 0.62, 3100.0, "8544.42", 1)], terms="FOB Shenzhen"))
    d = process_image(_png(), "image/png", deps, country="US")
    mould = next(f for f in d.flags if f.id == "addon:mould")
    assert "1401a" in mould.evidence["law_en"] and not any(f.id in ("cif", "fob") for f in d.flags)


def test_similar_but_different_supplier_is_treated_as_new(deps):
    _queue(deps, _reading("IM-202", "Shenzhen Brightstar Electronics Co., Ltd.",
                          [_line("USB-C cable 1m", 5000, 0.62, 3100.0, "8544.42", 1)], terms="CIF Tokyo"))
    d = process_image(_png(), "image/png", deps)
    assert d.supplier is None and [f.id for f in d.flags] == ["supplier_new"]  # never Brightway's mould flags


def test_reader_disagreement_learns_both_spellings(deps):
    a = _reading(*KIRARI, [_line("Stainless vacuuum bottle 500ml", 100, 4.8, 480.0, None, 1)])
    b = _reading(*KIRARI, [_line("Stainless vacuum bottle 500ml", 100, 4.8, 480.0, None, 1)])
    _queue(deps, a, b)
    d = process_image(_png(), "image/png", deps)
    assert d.lines[0].status != "green"
    confirm(d.decl_id, ConfirmRequest(decisions=[LineDecision(idx=0, hs="961700")], flags=[FlagDecision(id="cif", answer="added")]), deps)
    assert deps.graph.precedent("kirari", "stainlessvacuumbottle500ml")["hs"] == "961700"


@pytest.mark.parametrize("raw,iso,sure", [("USD", "USD", "ok"), ("US$", "USD", "ok"), ("EURO", "EUR", "ok"), ("€", "EUR", "ok"),
                                          ("NT$", "TWD", "ok"), ("新臺幣", "TWD", "ok"), ("RMB", "CNY", "ok"), ("$", "USD", "ambiguous"),
                                          ("N$", None, "unknown"), (None, None, "missing")])
def test_currency_normalisation(raw, iso, sure):
    from jizen.pipeline import normalize_currency
    assert normalize_currency(raw) == (iso, sure)


def test_unknown_currency_is_flagged_never_silently_usd(deps):
    r = _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)])
    r["currency"] = "N$"
    _queue(deps, r)
    d = process_image(_png(), "image/png", deps)
    f = next(f for f in d.flags if f.id == "currency")
    assert f.status == "red" and f.evidence["read_as"] == "N$"
    r2 = _reading(*KIRARI, [_line("Stoneware mug 350ml", 400, 1.10, 440.0, "6912.00", 1)])
    r2["currency"] = "NT$"
    _queue(deps, r2)
    d2 = process_image(_png((5, 5, 5)), "image/png", deps)
    assert d2.currency == "TWD" and d2.fx_rate == 4.7 and not any(f.id == "currency" for f in d2.flags)


def test_search_box_ranking_prefers_codes_both_searches_found(monkeypatch):
    import jizen.resolver as R

    class G:
        def vector(self, q, k):
            return [("741533", 0.71), ("761610", 0.70), ("731815", 0.66)]

    class E:
        def embed_query(self, t):
            return [0.0]

    monkeypatch.setattr(R, "heading_hits", lambda desc, llm, t: [(c, 0.5) for c in ("731511", "731512", "731519")]
                        + [(c, 0.45) for c in ("731814", "731815", "731816")])
    hits = [c for c, _ in R.search_hs("stainless steel hex bolt", G(), E(), None, headings_first=True)]
    assert hits[0] == "731815" and hits[1:3] == ["731511", "731814"]  # agreement first, then headings interleaved


def test_national_layer_lookup_memory_question_and_recheck(tmp_path, monkeypatch):
    import csv as _csv
    from jizen import national as N
    if not N.children("731815"):
        pytest.skip("no Japanese tariff data")
    assert N.decide("850760", None)["step"] == "only"                       # one child: a lookup, not a guess
    ask = N.decide("731815", None)
    assert ask["step"] == "ask" and ask["code9"] is None and len(ask["options"]) >= 2
    assert N.decide("731815", "731815011") == {**N.decide("731815", "731815011"), "code9": "731815011", "step": "memory"}
    assert N.decide("731815", "999999999")["step"] == "ask"                 # an approval the edition doesn't have is asked again
    # a new edition splits 7318.15-011 into -012/-013: the saved approval must be re-checked
    old, new = tmp_path / "e1", tmp_path / "e2"
    for d in (old, new):
        d.mkdir()
    rows = [r for rows in N.load().values() for r in rows if r["hs6"] == "731815"]
    head = ["hs6", "code9", "desc_ja", "desc_en", "path_en", "general", "unit1", "unit2", "other_laws"]

    def write(path, codes):
        with open(path / "codes.csv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f)
            w.writerow(head)
            for c, en in codes:
                w.writerow(["731815", c, "", en, "", "", "NO", "KG", ""])
    write(old, [(r["code9"], r["desc_en"]) for r in rows])
    write(new, [("731815012", "Of stainless steel, small"), ("731815013", "Of stainless steel, large")]
          + [(r["code9"], r["desc_en"]) for r in rows if r["code9"] != "731815011"])
    monkeypatch.setattr(N, "ROOT", tmp_path)
    N.load.cache_clear()
    d = N.diff("e1", "e2")
    assert d["removed"] == ["731815011"] and d["split"] == ["731815011"] and {"731815012", "731815013"} <= set(d["added"])
    rc = N.recheck([{"importer_id": "minami", "desc": "Stainless hex bolt M6x20", "hs": "7318.15", "code9": "7318.15-011"}], "e1", "e2")
    assert rc[0]["reason"] == "split" and {"731815012", "731815013"} <= set(rc[0]["new_options"])
    N.load.cache_clear()
