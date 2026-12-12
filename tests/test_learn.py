import pytest

from itsumono.learn import confirm
from itsumono.models import Decision
from itsumono.normalize import alias_key
from itsumono.pipeline import process_image
from tests.conftest import CODE_DAIKON, CODE_HAKUSAI, CODE_KEG, NOW
from tests.helpers import make_jpeg

JPEG = make_jpeg(400, 300)


def _order(deps, lines):
    deps.llm.queue_reading(customer_code="C001", lines=lines)
    return process_image(JPEG, "image/jpeg", None, NOW, deps)


def test_code_only_line_not_learned(deps):
    o = _order(deps, [(CODE_KEG, 2, "樽", CODE_KEG)])
    r = confirm(o, [Decision(idx=0, sku=CODE_KEG, qty=2)], "x", deps, NOW)
    assert r.learned == []
    assert deps.graph.customer_alias("sakura", alias_key(CODE_KEG)) == []


def test_invalid_decision_raises_and_writes_nothing(deps):
    o = _order(deps, [("白いの", 1, None, None)])
    with pytest.raises(ValueError):
        confirm(o, [Decision(idx=5, sku=CODE_HAKUSAI, qty=1)], "x", deps, NOW)
    with pytest.raises(ValueError):
        confirm(o, [Decision(idx=0, sku="Z-999", qty=1)], "x", deps, NOW)
    assert deps.graph.customer_alias("sakura", alias_key("白いの")) == []
    assert deps.store.confirmed(o.order_id) is None


def test_relearn_same_sku_not_reported_but_changed_sku_is(deps):
    o = _order(deps, [("白いの", 1, None, None)])
    confirm(o, [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)], "x", deps, NOW)
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)])
    o2 = process_image(make_jpeg(300, 300), "image/jpeg", None, NOW, deps)
    r = confirm(o2, [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)], "x", deps, NOW)
    assert r.learned == []  # n=2 and agrees with top candidate
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)])
    o3 = process_image(make_jpeg(300, 310), "image/jpeg", None, NOW, deps)
    r = confirm(o3, [Decision(idx=0, sku=CODE_DAIKON, qty=1)], "y", deps, NOW)
    assert r.learned and r.learned[0]["sku"] == CODE_DAIKON


def test_usual_basket_decisions_do_not_learn(deps):
    o = _o = _order(deps, [("いつもの", 1, None, None)])
    ln = o.lines[0]
    assert ln.basket
    ds = [Decision(idx=0, sku=c.sku, qty=1) for c in ln.basket]
    r = confirm(o, ds, "x", deps, NOW)
    assert r.learned == []
    assert r.csv.count("\n") == 1 + len(ds)


def test_unknown_printed_code_correction_teaches_nothing(deps):
    o = _order(deps, [("V-999", 1, None, None)])
    r = confirm(o, [Decision(idx=0, sku="F-001", qty=1)], "x", deps, NOW)
    assert r.learned == [] and deps.graph.customer_alias("sakura", "v-") == []
    deps.llm.queue_reading(customer_code="C001", lines=[("V-998", 1, None, None)])
    o2 = process_image(make_jpeg(300, 320), "image/jpeg", None, NOW, deps)
    assert o2.lines[0].status != "green"


def test_flagged_duplicate_confirm_does_not_relearn(deps):
    from datetime import timedelta
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)], times=2)
    a = process_image(JPEG, "image/jpeg", None, NOW, deps)
    b = process_image(JPEG, "image/jpeg", None, NOW + timedelta(seconds=1), deps)
    d = [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)]
    confirm(a, d, "x", deps, NOW)
    r = confirm(b, d, "x", deps, NOW + timedelta(seconds=2))
    assert r.already_confirmed and r.learned == [] and r.csv.count("\n") == 2
    assert deps.graph.customer_alias("sakura", alias_key("白いの"))[0].n == 1
    assert sum(1 for o in deps.graph.orders if o["source_hash"] == a.source_hash) == 1
    assert deps.store.confirmed(b.order_id) is not None


def test_repeated_idx_rejected_for_plain_line(deps):
    o = _order(deps, [("白いの", 1, None, None)])
    with pytest.raises(ValueError):
        confirm(o, [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)] * 2, "x", deps, NOW)
    assert deps.graph.customer_alias("sakura", alias_key("白いの")) == []
