import pytest

from theme_gengoka_trend.analysis.a20261217_note_figures import (
    CLARITY_TERMS,
    EXPECTED_R9,
    check_expected,
    clarity_side,
    field_label,
    field_rows,
    spread_labels,
    tied_groups,
    year_tick_label,
)


def test_check_expected_passes_when_rounded_values_match() -> None:
    check_expected("x", {2023: 9.46714, 2024: 13.2}, {2023: 9.467}, 3)


def test_check_expected_rejects_a_different_value() -> None:
    with pytest.raises(ValueError, match="R stdout"):
        check_expected("x", {2023: 9.468}, {2023: 9.467}, 3)


def test_check_expected_rejects_a_missing_key() -> None:
    with pytest.raises(ValueError, match="missing"):
        check_expected("x", {2024: 1.0}, {2023: 1.0}, 0)


def test_field_rows_orders_kept_fields_and_lumps_the_rest_last() -> None:
    counts = {"33": 22, "81": 8, "15": 5, "36": 5, "49": 4, "00": 1}
    rows = field_rows(counts, 0, ["15", "33", "36", "81"])
    assert rows == [("33", 22), ("81", 8), ("15", 5), ("36", 5), ("other", 5)]


def test_field_rows_adds_unclassified_after_other() -> None:
    rows = field_rows({"33": 3, "49": 1}, 2, ["33"])
    assert rows == [("33", 3), ("other", 1), ("none", 2)]


def test_field_rows_without_other_or_unclassified() -> None:
    assert field_rows({"33": 3, "81": 1}, 0, ["33", "81"]) == [("33", 3), ("81", 1)]


def test_field_rows_rejects_a_kept_field_without_books() -> None:
    with pytest.raises(ValueError, match="without books"):
        field_rows({"33": 3}, 0, ["33", "81"])


def test_field_label_uses_r2_names_with_plain_notes() -> None:
    assert field_label("33") == "経済（経営を含む）"
    assert field_label("15") == "倫理学・道徳（人生訓を含む）"
    assert field_label("81") == "日本語"
    assert field_label("49") == "医学・薬学"


def test_spread_labels_keeps_separated_values() -> None:
    v = {"a": 1.0, "b": 5.0, "c": 10.0}
    assert spread_labels(v, 2.0) == v


def test_spread_labels_separates_ties_and_keeps_order() -> None:
    v = {"a": 20.0, "b": 20.0, "c": 28.0, "d": 28.0, "e": 4.0}
    pos = spread_labels(v, 2.0)
    ordered = sorted(pos, key=lambda k: pos[k])
    assert ordered == ["e", "a", "b", "c", "d"]  # 同じ値は入力の順
    gaps = [pos[y] - pos[x] for x, y in zip(ordered, ordered[1:], strict=False)]
    assert min(gaps) >= 2.0 - 1e-9
    assert sum(pos[k] - v[k] for k in v) == pytest.approx(0.0)  # ずれの平均は 0


def test_spread_labels_empty() -> None:
    assert spread_labels({}, 1.0) == {}


def test_tied_groups() -> None:
    v = {"言語化": 28.2081, "語彙力": 20.6862, "伝え方": 28.2081, "話し方": 20.6862, "文章術": 3.7}
    assert tied_groups(v) == [["言語化", "伝え方"], ["語彙力", "話し方"]]
    assert tied_groups({"a": 1.0, "b": 2.0}) == []


def test_year_tick_label_marks_only_the_provisional_year() -> None:
    assert year_tick_label(2025) == "2025\n（暫定）"
    assert year_tick_label(2024) == "2024"


# ---- 証拠 9 ------------------------------------------------------------------------------


def test_clarity_side_maps_terms_to_their_side_and_the_target() -> None:
    assert clarity_side("図解") == "tsutaeru"
    assert clarity_side("問い") == "taikou"
    assert clarity_side("言語化") == "target"


@pytest.mark.parametrize("term", ["タイパ", "わかりやすさ", "語彙力"])
def test_clarity_side_rejects_terms_outside_the_two_sides(term: str) -> None:
    with pytest.raises(ValueError, match="not a tsutaeru"):
        clarity_side(term)


def test_clarity_terms_are_sides_in_order_and_ordered_by_peak_within_tsutaeru() -> None:
    sides = [clarity_side(t) for t in CLARITY_TERMS]
    assert sides == ["tsutaeru"] * 6 + ["taikou"] * 2 + ["target"]
    assert set(EXPECTED_R9) == set(CLARITY_TERMS)
    peaks = [EXPECTED_R9[t][0] for t in CLARITY_TERMS[:6]]
    assert peaks == sorted(peaks)
    # 混ざりの大きい語は載せない
    assert not {"要約", "わからない", "タイパ"} & set(CLARITY_TERMS)
