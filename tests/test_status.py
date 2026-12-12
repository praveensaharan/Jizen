from itsumono.checks import check_line
from itsumono.models import Candidate, CheckResult
from itsumono.status import decide
from tests.conftest import CODE_HAKUSAI
from tests.helpers import agreed, disagreed_qty
from itsumono.models import AlignedLine


def cand(step, sku="X"):
    return Candidate(sku=sku, name_ja="n", name_en="n", step=step, score=1.0)


OK = CheckResult(ok=True, issues=[], qty_in_order_unit=1)
BAD = CheckResult(ok=False, issues=["stock_short"], qty_in_order_unit=9)
L = agreed("白菜", 1)


def test_green_for_code_and_customer_alias():
    assert decide(L, [cand("code")], OK, None) == ("green", None)
    assert decide(L, [cand("customer_alias")], OK, None) == ("green", None)


def test_model_and_global_never_green():
    for step in ("global_alias", "vector", "usual"):
        assert decide(L, [cand(step)], OK, None)[0] == "amber"


def test_amber_question_text():
    assert decide(L, [cand("vector")], OK, None) == ("amber", "「白菜」は？ / What is \"白菜\"?")


def test_red_no_candidates_or_hard_issue():
    assert decide(L, [], None, None) == ("red", "商品を検索 / Search the catalog")
    assert decide(L, [cand("code")], BAD, None)[0] == "red"
    assert decide(L, [cand("code")], CheckResult(ok=False, issues=["qty_missing"], qty_in_order_unit=None), None)[0] == "red"


def test_qty_disagreement_amber():
    l = disagreed_qty("白菜", 3, 8)
    assert decide(l, [cand("customer_alias")], OK, None) == ("amber", "数量は？ / Quantity? 3 or 8")


def test_word_disagreement_amber():
    l = L.model_copy(update={"raw_b": "大根", "word_agree": False})
    assert decide(l, [cand("customer_alias")], OK, None) == ("amber", "どちら？ / Which reading? 白菜 / 大根")


def test_precedence_red_over_qty_over_word():
    both = L.model_copy(update={"raw_b": "大根", "word_agree": False, "qty_agree": False, "qty_b": 2})
    assert decide(both, [cand("code")], BAD, None)[0] == "red"
    assert decide(both, [], None, None)[0] == "red"
    assert decide(both, [cand("code")], OK, None)[1].startswith("数量は？")


def test_missing_check_is_not_green():
    assert decide(L, [cand("code")], None, None)[0] == "amber"


def test_two_customer_alias_candidates_not_green():
    assert decide(L, [cand("customer_alias", "A"), cand("customer_alias", "B")], OK, None)[0] == "amber"


def test_usual_basket_rules():
    u = agreed("いつもの", None)
    assert decide(u, [], None, (5, 0.8))[0] == "green"
    assert decide(u, [], None, (4, 0.7))[0] == "green"
    assert decide(u, [], None, (3, 0.9))[0] == "amber"
    assert decide(u, [], None, (5, 0.69))[0] == "amber"


def test_basket_with_word_disagreement_is_amber():
    l = agreed("いつもの", None).model_copy(update={"raw_b": "白いの", "word_agree": False})
    assert decide(l, [], None, (5, 0.8)) == ("amber", "どちら？ / Which reading? いつもの / 白いの")


def test_basket_both_readings_usual_green():
    l = agreed("いつもの", None).model_copy(update={"raw_b": "いつもの"})
    assert decide(l, [], None, (5, 0.8)) == ("green", None)
