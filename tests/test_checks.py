from datetime import datetime, time

import pytest

from itsumono.checks import after_cutoff, check_line
from itsumono.data import JST
from tests.conftest import CODE_KEG, CODE_HAKUSAI


def jst(*a):
    return datetime(*a, tzinfo=JST)


def test_stock_short(g):
    sku = g.sku(CODE_KEG)
    assert check_line(sku.stock + 1, "keg", sku).issues == ["stock_short"]


def test_ok_with_raw_unit_token(g):
    sku = g.sku(CODE_KEG)
    r = check_line(1, "樽", sku)
    assert r.ok and r.issues == [] and r.qty_in_order_unit == 1


def test_qty_missing(g):
    assert check_line(None, None, g.sku(CODE_KEG)).issues == ["qty_missing"]


def test_inactive(g):
    sku = g.sku(CODE_KEG).model_copy(update={"active": False})
    assert check_line(1, "keg", sku).issues == ["inactive"]


def test_unit_unknown_and_qty_invalid(g):
    sku = g.sku(CODE_KEG)
    assert check_line(1, "zzz", sku).issues == ["unit_unknown"]
    assert check_line(0, "keg", sku).issues == ["qty_invalid"]
    assert check_line(1.5, "keg", sku).issues == ["qty_invalid"]


def test_after_cutoff():
    assert after_cutoff(jst(2026, 12, 12, 10, 1), time(10, 0))
    assert not after_cutoff(jst(2026, 12, 12, 9, 59), time(10, 0))
    assert not after_cutoff(jst(2026, 12, 12, 10, 0), time(10, 0))


def test_after_cutoff_converts_to_jst():
    from datetime import timezone
    assert after_cutoff(datetime(2026, 12, 12, 1, 30, tzinfo=timezone.utc), time(10, 0))  # 10:30 JST
    assert not after_cutoff(datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc), time(10, 0))  # 09:30 JST
