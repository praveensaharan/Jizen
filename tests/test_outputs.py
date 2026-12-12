from itsumono.data import load_catalog
from itsumono.models import Decision, OrderResult
from itsumono.outputs import confirmation, to_csv
from tests.conftest import CODE_HAKUSAI, CODE_KEG, NOW


def _order(next_day=False):
    return OrderResult(order_id="sakura-1", customer_id="sakura", channel="fax", received_at=NOW, lines=[],
                       source_hash="h", duplicate=False, next_day=next_day, timings_ms={}, readers_ok=2)


def test_csv_and_confirmation():
    cat = load_catalog()
    ds = [Decision(idx=0, sku=CODE_KEG, qty=2), Decision(idx=1, sku=CODE_HAKUSAI, qty=1.5)]
    rows = to_csv(_order(True), ds, cat).splitlines()
    assert rows[0] == "order_id,received_at,customer_code,sku,name_ja,qty,order_unit,next_day"
    assert len(rows) == 3
    assert rows[1].startswith("sakura-1,2026-12-12T09:00:00+09:00,C001," + CODE_KEG)
    assert rows[1].endswith(",2," + cat[CODE_KEG].order_unit + ",true")
    assert ",1.5," in rows[2]
    ja = confirmation(_order(), ds, cat, "ja")
    assert "「受注確認」" in ja
    assert all(cat[d.sku].name_ja in ja for d in ds)
    en = confirmation(_order(), ds, cat, "en")
    assert all(cat[d.sku].name_en in en for d in ds)
