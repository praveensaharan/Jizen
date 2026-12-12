from itsumono.models import SKU
from itsumono.units import canon_unit, to_order_unit


def _sku(**kw):
    base = dict(code="B-002", name_ja="瓶ビール中瓶", name_en="Bottled beer medium", category="beer",
                order_unit="case", pack_size=20, allow_fraction=False, price_yen=4800, stock=50, active=True)
    base.update(kw)
    return SKU(**base)


def test_to_order_unit_bottles_to_cases():
    sku = _sku()
    assert to_order_unit(40, "bottle", sku) == (2.0, None)
    assert to_order_unit(30, "bottle", sku) == (None, "qty_invalid")
    assert to_order_unit(2, None, sku) == (2.0, None)
    assert to_order_unit(2, "kg", sku) == (None, "unit_unknown")


def test_fraction_rules():
    assert to_order_unit(1.5, "case", _sku()) == (None, "qty_invalid")
    assert to_order_unit(1.5, "kg", _sku(order_unit="kg", allow_fraction=True)) == (1.5, None)


def test_canon_unit():
    assert canon_unit("ケース") == "case" and canon_unit("C/S") == "case"
    assert canon_unit("Bottles") == "bottle" and canon_unit(None) is None and canon_unit("zzz") is None
