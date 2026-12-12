import pytest

from itsumono.checks import check_line
from itsumono.config import load_settings
from itsumono.llm import FakeLLM, LLMError
from itsumono.normalize import alias_key
from itsumono.resolver import resolve, usual_info
from itsumono.status import decide
from tests.conftest import CODE_DAIKON, CODE_HAKUSAI, CODE_KEG, NOW
from tests.helpers import agreed, disagreed_qty, first_word

S = load_settings(env_file=None)


def test_printed_code_row_is_green(g, llm):
    l = agreed("生ビール樽10L", 2, "樽", code=CODE_KEG)
    cands, _ = resolve(l, "sakura", g, llm, S, NOW)
    assert cands[0].step == "code"
    assert decide(l, cands, check_line(2, "keg", g.sku(CODE_KEG)), None)[0] == "green"


def test_code_regex_in_raw(g, llm):
    cands, _ = resolve(agreed(f"{CODE_KEG} 2樽", 2), "sakura", g, llm, S, NOW)
    assert [c.step for c in cands] == ["code"] and cands[0].sku == CODE_KEG


def test_unknown_code_falls_through(g, llm):
    cands, _ = resolve(agreed("白菜", 1, code="Z-999"), "sakura", g, llm, S, NOW)
    assert cands and cands[0].step != "code"


def test_unknown_nickname_for_sakura_is_amber_with_both_meanings(g, llm):
    l = agreed("白いの", 3)
    cands, _ = resolve(l, "sakura", g, llm, S, NOW)
    assert cands[0].step == "global_alias" and {"白菜", "大根"} <= {first_word(c.name_ja) for c in cands}
    assert len(cands) <= 3
    assert decide(l, cands, check_line(3, None, g.sku(cands[0].sku)), None)[0] == "amber"


def test_model_pick_is_never_green(g):
    llm = FakeLLM({S.text_model: [{"sku": CODE_HAKUSAI, "reason": "white leafy"}]})
    l = agreed("しろっぽい葉っぱ", 1)
    cands, _ = resolve(l, "sakura", g, llm, S, NOW)
    assert cands[0].step == "vector" and cands[0].sku == CODE_HAKUSAI and cands[0].reason == "white leafy"
    assert decide(l, cands, check_line(1, None, g.sku(cands[0].sku)), None)[0] == "amber"


def test_pick_outside_vector_candidates_ignored(g):
    llm = FakeLLM({S.text_model: [{"sku": "ZZZ-NOPE", "reason": "x"}]})
    cands, _ = resolve(agreed("しろっぽい葉っぱ", 1), "sakura", g, llm, S, NOW)
    assert cands and all(c.sku != "ZZZ-NOPE" and c.reason == "" for c in cands)


def test_empty_pick_ignored(g, llm):
    cands, _ = resolve(agreed("しろっぽい葉っぱ", 1), "sakura", g, llm, S, NOW)
    assert 1 <= len(cands) <= 3 and all(c.step == "vector" for c in cands)


def test_llm_prompt_has_only_five_candidates(g):
    llm = FakeLLM({S.text_model: [{"sku": None}]})
    seen = {}
    orig = llm.chat_json
    llm.chat_json = lambda m, s, u, sc, t: (seen.setdefault("u", u), orig(m, s, u, sc, t))[1]
    resolve(agreed("しろっぽい葉っぱ", 1), "sakura", g, llm, S, NOW)
    import json
    assert len(json.loads(seen["u"])["candidates"]) == 5


@pytest.mark.parametrize("exc", [NotImplementedError("no embed"), LLMError("down")])
def test_step4_skipped_when_embed_raises(g, exc):
    llm = FakeLLM()
    def boom(texts):
        raise exc
    llm.embed = boom
    cands, _ = resolve(agreed("白いの", 3), "sakura", g, llm, S, NOW)
    assert {first_word(c.name_ja) for c in cands} == {"白菜", "大根"}
    cands, _ = resolve(agreed("しろっぽい葉っぱ", 1), "sakura", g, llm, S, NOW)
    assert cands == []


def test_chat_error_keeps_vector_candidates(g):
    llm = FakeLLM({S.text_model: [LLMError("timeout")]})
    cands, _ = resolve(agreed("しろっぽい葉っぱ", 1), "sakura", g, llm, S, NOW)
    assert cands and all(c.step == "vector" for c in cands)


def test_torimasa_nickname_is_customer_alias(g, llm):
    cands, _ = resolve(agreed("白いの", 3), "torimasa", g, llm, S, NOW)
    assert cands[0].step == "customer_alias" and first_word(cands[0].name_ja) == "白菜"


def test_word_disagreement_unions_customer_aliases(g, llm):
    l = agreed("白いの", 3).model_copy(update={"raw_b": "白いの", "word_agree": False})
    cands, _ = resolve(l, "torimasa", g, llm, S, NOW)
    assert cands[0].step == "customer_alias"


def test_learned_alias_with_disagreeing_qty_is_amber(g, llm):
    g.learn("sakura", alias_key("白いの"), CODE_HAKUSAI, "x", "o", NOW)
    l = disagreed_qty("白いの", 3, 8)
    cands, _ = resolve(l, "sakura", g, llm, S, NOW)
    assert cands[0].step == "customer_alias" and decide(l, cands, check_line(3, None, g.sku(CODE_HAKUSAI)), None)[0] == "amber"


def test_usual_saturday_green(g, llm):
    _, basket = resolve(agreed("いつもの", None), "sakura", g, llm, S, NOW)
    assert basket
    items, n, stab = usual_info(g, "sakura", NOW)
    assert items == basket
    assert decide(agreed("いつもの", None), [], None, (5, 0.8))[0] == "green"
    cands, b = resolve(agreed("いつもの", None), "sakura", g, llm, S, NOW)
    assert cands == [] and b is not None


def test_one_reading_usual_is_not_a_basket(g, llm):
    l = agreed("いつもの", None).model_copy(update={"raw_b": "白いの", "word_agree": False})
    cands, basket = resolve(l, "sakura", g, llm, S, NOW)
    assert basket is None
    assert decide(l, cands, None, None)[0] != "green"
    l2 = l.model_copy(update={"raw": "白いの", "raw_b": "いつもの"})
    assert resolve(l2, "sakura", g, llm, S, NOW)[1] is None
