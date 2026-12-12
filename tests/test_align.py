from itsumono.align import align, align_text
from itsumono.models import ReadLine, Reading
from tests.helpers import reading


def test_both_readers_agree():
    out = align(reading([("生ビール樽10L", 2, "樽", "B-001")]), reading([("生ビール 樽10L", 2, "樽", "B-001")]))
    assert out[0].qty_agree and out[0].word_agree and out[0].code == "B-001"


def test_qty_disagreement():
    out = align(reading([("白いの", 3, None, None)]), reading([("白いの", 8, None, None)]))
    assert not out[0].qty_agree and out[0].word_agree


def test_word_disagreement():
    out = align(reading([("白いの", 3, None, None)]), reading([("白い", 3, None, None)]))
    assert out[0].qty_agree and not out[0].word_agree


def test_unit_disagreement():
    out = align(reading([("白菜", 3, "玉", None)]), reading([("白菜", 3, "箱", None)]))
    assert not out[0].qty_agree


def test_unpaired_and_order():
    a = reading([("りんご", 1, None, None), ("みかん", 2, None, None)])
    b = reading([("バナナ", 5, None, None), ("みかん", 2, None, None)])
    out = align(a, b)
    assert [l.raw for l in out[:2]] == ["りんご", "みかん"]
    assert out[0].raw_b is None and out[0].qty_b is None and not out[0].qty_agree and not out[0].word_agree
    assert out[1].qty_agree and out[1].word_agree
    assert out[2].raw == "バナナ" and out[2].raw_b is None and not out[2].qty_agree and not out[2].word_agree
    assert len(out) == 3


def test_pair_by_code_first():
    out = align(reading([("abc", 1, None, "X1")]), reading([("zzz", 1, None, "X1")]))
    assert len(out) == 1 and out[0].word_agree and out[0].raw_b == "zzz"


def test_single_reading_never_agrees():
    out = align(None, reading([("白いの", 3, None, "X1")]))
    assert len(out) == 1 and not out[0].qty_agree and not out[0].word_agree
    out = align(reading([("白いの", 3, None, None)]), None)
    assert len(out) == 1 and not out[0].qty_agree and not out[0].word_agree and out[0].raw_b is None


def test_text_agreement_uses_regex():
    r = Reading(model="t", customer_code=None, lines=[ReadLine(raw="pyaaz", qty=10, unit="kg", code=None)], ms=1)
    assert align_text(r, "pyaaz 10 kilo\ndahi 2 bags")[0].qty_agree


def test_text_disagreement():
    r = Reading(model="t", customer_code=None, lines=[ReadLine(raw="pyaaz", qty=12, unit="kg", code=None)], ms=1)
    out = align_text(r, "pyaaz 10 kilo\ndahi 2 bags")
    assert not out[0].qty_agree and out[0].word_agree and out[0].raw_b is None and out[0].qty_b is None


def test_unknown_units_differ_not_agree():
    assert not align(reading([("酒", 3, "升", None)]), reading([("酒", 3, "合", None)]))[0].qty_agree
    assert align(reading([("酒", 3, "本", None)]), reading([("酒", 3, "本", None)]))[0].qty_agree
    assert not align(reading([("酒", 3, "本", None)]), reading([("酒", 3, None, None)]))[0].qty_agree


def test_conflicting_codes_no_word_agree():
    out = align(reading([("白菜", 3, None, "C-001")]), reading([("白菜", 3, None, "C-002")]))
    assert len(out) == 2 and not any(l.word_agree for l in out)


def test_text_hallucinated_line_unverified():
    r = reading([("mango", 2, None, None)], model="t")
    l = align_text(r, "pyaaz 10 kilo\ndahi 2 bags")[0]
    assert not l.qty_agree and not l.word_agree


def test_text_one_to_one():
    r = reading([("pyaaz", 10, "kg", None), ("pyaaz", 10, "kg", None)], model="t")
    out = align_text(r, "pyaaz 10 kilo")
    assert [l.word_agree for l in out] == [True, False]
