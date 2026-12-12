from datetime import timedelta

import pytest

from itsumono.learn import confirm
from itsumono.models import Decision
from itsumono.normalize import alias_key
from itsumono.pipeline import CustomerNeeded, process_image, process_text
from tests.conftest import CODE_DAIKON, CODE_HAKUSAI, CODE_KEG, NOW
from tests.helpers import make_jpeg

JPEG = make_jpeg(400, 300)
JPEG2 = make_jpeg(410, 300)


def test_core_loop_photo_question_tap_learned_green_next_time(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("生ビール樽10L", 2, "樽", CODE_KEG), ("白いの", 3, None, None)])
    o1 = process_image(JPEG, "image/jpeg", None, NOW, deps)
    assert [l.status for l in o1.lines] == ["green", "amber"]
    r = confirm(o1, [Decision(idx=0, sku=CODE_KEG, qty=2), Decision(idx=1, sku=CODE_HAKUSAI, qty=3)], "審査員", deps, NOW)
    assert len(r.learned) == 1
    assert r.learned[0]["raw"] == "白いの" and r.learned[0]["sku"] == CODE_HAKUSAI and r.learned[0]["taught_by"] == "審査員"
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 2, None, None)])
    o2 = process_image(JPEG2, "image/jpeg", None, NOW + timedelta(days=1), deps)
    assert o2.lines[0].status == "green" and o2.lines[0].candidates[0].sku == CODE_HAKUSAI


def test_unknown_customer_raises_customer_needed(deps):
    deps.llm.queue_reading(customer_code=None, lines=[("白いの", 1, None, None)])
    with pytest.raises(CustomerNeeded) as e:
        process_image(JPEG, "image/jpeg", None, NOW, deps)
    assert e.value.customers


def test_duplicate_submission_flagged(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)], times=2)
    a = process_image(JPEG, "image/jpeg", None, NOW, deps)
    confirm(a, [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)], "x", deps, NOW)
    assert process_image(JPEG, "image/jpeg", None, NOW + timedelta(minutes=5), deps).duplicate


def test_double_tap_before_confirm_flagged_but_not_after_2h(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)], times=3)
    a = process_image(JPEG, "image/jpeg", None, NOW, deps)
    assert not a.duplicate
    assert process_image(JPEG, "image/jpeg", None, NOW + timedelta(minutes=1), deps).duplicate
    assert not process_image(JPEG, "image/jpeg", None, NOW + timedelta(hours=3), deps).duplicate


def test_confirm_is_idempotent(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)])
    o = process_image(JPEG, "image/jpeg", None, NOW, deps)
    d = [Decision(idx=0, sku=CODE_HAKUSAI, qty=1)]
    confirm(o, d, "x", deps, NOW)
    r2 = confirm(o, d, "x", deps, NOW)
    assert r2.already_confirmed and deps.graph.customer_alias("sakura", alias_key("白いの"))[0].n == 1


def test_whatsapp_text_resolves_seeded_aliases(deps):
    deps.llm.queue_text(lines=[("pyaaz", 10, "kg"), ("dahi", 2, "bag")])
    o = process_text("pyaaz 10 kilo\ndahi 2 bags", "spiceroute", "whatsapp", NOW, deps)
    assert all(l.candidates[0].step == "customer_alias" for l in o.lines)
    assert o.channel == "whatsapp" and o.readers_ok == 1


def test_text_model_correction_is_never_green(deps):
    deps.llm.queue_text(lines=[("dahl", 2, "bag")])
    o = process_text("dahi 2 bags", "spiceroute", "whatsapp", NOW, deps)
    assert o.lines[0].status != "green" and not o.lines[0].aligned.word_agree


def test_order_shape_and_keys(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("生ビール樽10L", 2, "樽", CODE_KEG)])
    o = process_image(JPEG, "image/jpeg", None, NOW, deps)
    assert o.order_id == f"sakura-{NOW:%Y%m%d%H%M%S}-{o.source_hash[:6]}"
    assert o.channel == "fax" and o.readers_ok == 2
    assert {"read", "resolve", "total"} <= set(o.timings_ms)
    assert deps.store.get(o.order_id) is o and deps.store.list()[0] is o
    assert deps.store.log_path.read_text().count("\n") == 1


def test_differing_reader_header_codes_need_customer(deps):
    from tests.helpers import reader_json
    s = deps.settings
    deps.llm.script.setdefault(s.reader_a, []).append(reader_json([("白いの", 1, None, None)], "C001"))
    deps.llm.script.setdefault(s.reader_b, []).append(reader_json([("白いの", 1, None, None)], "C002"))
    with pytest.raises(CustomerNeeded):
        process_image(JPEG, "image/jpeg", None, NOW, deps)


def test_same_second_double_tap_returns_stored_order(deps):
    deps.llm.queue_reading(customer_code="C001", lines=[("白いの", 1, None, None)], times=2)
    a = process_image(JPEG, "image/jpeg", None, NOW, deps)
    b = process_image(JPEG, "image/jpeg", None, NOW, deps)
    assert a.order_id == b.order_id and not b.duplicate and len(deps.store.list()) == 1
