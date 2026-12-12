import pytest

from itsumono.normalize import alias_key, is_usual, norm_text, parse_qty_unit


def test_norm_text_folds_width_kana_case():
    assert norm_text("ハクサイ　ＡＢＣ") == norm_text("はくさい abc")


@pytest.mark.parametrize("s,exp", [
    ("生中樽×2", (2.0, "keg")), ("レモン 1c/s", (1.0, "case")), ("白いの 3", (3.0, None)),
    ("ビール中瓶 二ケース", (2.0, "case")), ("玉ねぎ 1.5kg", (1.5, "kg")),
    ("pyaaz 10 kilo", (10.0, "kg")), ("beer keg x2", (2.0, "keg")), ("いつもの", (None, None)),
    ("白菜 十二玉", (12.0, "piece")), ("卵 3 pack", (3.0, "bag")), ("apple 2 pizza", (2.0, None))])
def test_parse_qty_unit(s, exp):
    assert parse_qty_unit(s) == exp


def test_alias_key_strips_qty_and_unit():
    assert alias_key("白いの 3") == alias_key("白いの×3本") == norm_text("白いの")


def test_is_usual():
    assert is_usual("いつもの") and is_usual("Same as usual please") and not is_usual("白いの")


def test_kanji_in_names_is_not_quantity():
    assert parse_qty_unit("一番搾り") == (None, None)
    assert parse_qty_unit("三ツ矢サイダー") == (None, None)
    assert parse_qty_unit("八海山 一升") == (None, None)
    assert parse_qty_unit("十二国記") == (None, None)
    assert parse_qty_unit("一番搾り 2ケース") == (2.0, "case")
    assert parse_qty_unit("三ツ矢サイダー 二ケース") == (2.0, "case")
    assert parse_qty_unit("ビール中瓶 二ケース") == (2.0, "case")


def test_alias_key_keeps_name_untouched():
    assert alias_key("一番搾り 2ケース") == alias_key("一番搾り") == norm_text("一番搾り")
    assert alias_key("三ツ矢サイダー 二ケース") == norm_text("三ツ矢サイダー")
    assert alias_key("八海山 一升") == norm_text("八海山一升")


def test_leading_list_markers_ignored():
    assert alias_key("- gin x 1 case") == alias_key("gin")
    assert alias_key("・白いの 3") == alias_key("白いの")
    assert alias_key("1. gin x 1 case") == alias_key("gin")
    assert parse_qty_unit("1. gin x 1 case") == (1.0, "case")
    assert parse_qty_unit("2) 白いの 3") == (3.0, None)
    assert alias_key("ハイボール") == norm_text("ハイボール")
    assert alias_key("T-bone") == norm_text("T-bone")
