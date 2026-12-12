import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from itsumono.data import load_aliases, load_catalog, load_history
from itsumono.normalize import alias_key, parse_qty_unit
from itsumono.units import canon_unit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from make_forms import sheet_rows  # noqa: E402


def _truth(i):
    return json.loads((ROOT / f"testset/truth/form_{i:02d}.json").read_text())


def test_sheet_rows_are_sakura_top12():
    rows = sheet_rows("sakura")
    assert len(rows) == 12 and len({r.code for r in rows}) == 12


def test_sheet_rows_ordered_by_frequency_then_code():
    freq = Counter(l["sku"] for o in load_history() if o["customer_id"] == "sakura" for l in o["lines"])
    keys = [(-freq[r.code], r.code) for r in sheet_rows("sakura")]
    assert keys == sorted(keys)
    assert all(freq[r.code] >= 8 for r in sheet_rows("sakura"))


def test_truth_files_valid():
    cat = load_catalog()
    for i in range(1, 31):
        t = _truth(i)
        assert t["writer"] == ("helper" if i <= 10 else "builder" if i <= 20 else "rendered")
        assert 1 <= t["day"] <= 5 and all(l["sku"] in cat for l in t["lines"])
        assert any(l["row_type"] == "free" for l in t["lines"])


def test_truth_line_shape_stock_units_fraction():
    cat = load_catalog()
    for i in range(1, 31):
        t = _truth(i)
        assert t["form"] == i and t["customer_id"] == "sakura"
        for l in t["lines"]:
            assert set(l) == {"row_type", "text", "sku", "qty", "unit"}
            s = cat[l["sku"]]
            assert 0 < l["qty"] <= s.stock
            assert l["unit"] is None or canon_unit(l["unit"]) == l["unit"]
            if l["qty"] != int(l["qty"]):
                assert s.allow_fraction
            if l["row_type"] == "printed":
                assert l["text"] == s.name_ja and l["unit"] is None


def test_days_six_per_day():
    c = Counter(_truth(i)["day"] for i in range(1, 31))
    assert sorted(c) == [1, 2, 3, 4, 5] and set(c.values()) == {6}


def test_helper_script_sizes():
    for i in range(1, 11):
        lines = _truth(i)["lines"]
        printed = [l for l in lines if l["row_type"] == "printed"]
        free = [l for l in lines if l["row_type"] == "free"]
        assert 2 <= len(printed) <= 4 and 1 <= len(free) <= 3
        assert len({l["sku"] for l in lines}) == len(lines)


def test_some_helper_forms_use_shiroino_or_new_word():
    confirmed = {alias_key(a["alias"]) for a in load_aliases()
                 if a["customer_id"] == "sakura" and a["confirmed"]}
    n_shiro = 0
    for i in range(1, 11):
        keys = [alias_key(l["text"]) for l in _truth(i)["lines"] if l["row_type"] == "free"]
        assert any(k == alias_key("白いの") or k not in confirmed for k in keys), f"form {i}"
        n_shiro += any("白いの" in l["text"] for l in _truth(i)["lines"])
    assert n_shiro >= 3


def test_free_text_parses_to_truth_qty_unit():
    for i in range(1, 31):
        for l in _truth(i)["lines"]:
            if l["row_type"] == "free":
                assert parse_qty_unit(l["text"]) == (l["qty"], l["unit"]), (i, l["text"])


def test_shiroino_on_day1_and_later():
    days = {_truth(i)["day"] for i in range(1, 11) if any("白いの" in l["text"] for l in _truth(i)["lines"])}
    assert 1 in days and len(days) >= 2


def test_outputs_exist():
    for p in ("sakura_order_sheet", "tomorrow_slip", "blank_sheet", "helper_pack", "builder_pack"):
        assert (ROOT / f"out/forms/{p}.pdf").stat().st_size > 5000
    for i in range(21, 31):
        assert (ROOT / f"testset/photos/form_{i}.png").stat().st_size > 20000
    assert (ROOT / "testset/scripts/form_11-20.md").exists()
