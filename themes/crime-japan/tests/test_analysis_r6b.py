import pytest

from theme_crime_japan.analysis.a20261201_r6b_fraud_series import (
    align,
    combine_split,
    difference,
    max_abs_years,
    pick_basis,
    type_added_years,
    unique_by_year,
    yoy,
)

# ---- 前年差


def test_yoy_uses_only_years_whose_previous_year_exists() -> None:
    s = {2019: 10.0, 2020: 15.0, 2021: 12.0, 2023: 20.0}
    # 2019 は前年が無い、2023 は 2022 が無い（0 で補わない）
    assert yoy(s) == {2020: 5.0, 2021: -3.0}


def test_yoy_drops_the_years_whose_change_crosses_a_scope_break() -> None:
    s = {2018: 9.0, 2019: 10.0, 2020: 4.0, 2021: 6.0}
    assert yoy(s, breaks=(2020,)) == {2019: 1.0, 2021: 2.0}


# ---- 最大の前年差の年


def test_max_abs_years_takes_the_absolute_value() -> None:
    assert max_abs_years({2019: 3.0, 2020: -7.0, 2021: 6.0}) == (2020,)


def test_max_abs_years_returns_all_tied_years_and_honours_the_window() -> None:
    d = {2005: -100.0, 2019: 5.0, 2020: -5.0, 2021: 1.0}
    assert max_abs_years(d) == (2005,)
    assert max_abs_years(d, years=range(2013, 2026)) == (2019, 2020)
    assert max_abs_years(d, years=range(2030, 2031)) == ()
    assert max_abs_years({}) == ()


def test_max_abs_years_can_exclude_break_years() -> None:
    d = {2018: -50.0, 2019: 10.0}
    assert max_abs_years(d, exclude=(2018,)) == (2019,)


# ---- 括りが同じになる足し方（分かれた手口を親に戻す）


def test_combine_split_adds_the_child_back_from_the_split_year() -> None:
    parent = {2018: 9.0, 2019: 7.0, 2020: 2.0, 2021: 3.0}
    child = {2020: 4.0, 2021: 2.0}
    assert combine_split(parent, child, 2020) == {2018: 9.0, 2019: 7.0, 2020: 6.0, 2021: 5.0}


def test_combine_split_stops_on_inconsistent_years() -> None:
    with pytest.raises(ValueError, match="before"):
        combine_split({2019: 1.0, 2020: 1.0}, {2019: 1.0, 2020: 1.0}, 2020)
    with pytest.raises(ValueError, match="2021"):
        combine_split({2020: 1.0, 2021: 1.0}, {2020: 1.0}, 2020)
    with pytest.raises(ValueError, match="2021"):
        combine_split({2020: 1.0}, {2020: 1.0, 2021: 1.0}, 2020)


# ---- 手口が加わった年


def test_type_added_years_skips_the_first_year_and_types_moved_from_an_existing_one() -> None:
    first = {"a": 2004, "b": 2004, "c": 2006, "d": 2010, "e": 2010, "f": 2018, "g": 2020}
    assert type_added_years(first, moved=("g",)) == (2006, 2010, 2018)
    assert type_added_years(first) == (2006, 2010, 2018, 2020)


# ---- 差（補わない）


def test_difference_returns_none_when_a_year_is_missing() -> None:
    s = {2019: 10.0, 2025: 25.0}
    assert difference(s, 2019, 2025) == 15.0
    assert difference(s, 2018, 2025) is None
    assert difference(s, 2019, 2024) is None


# ---- 系列の整列


def test_align_keeps_missing_years_as_none() -> None:
    out = align({"a": {2019: 1.0, 2021: 3.0}, "b": {2020: 2.0}}, range(2019, 2022))
    assert out == {"a": [1.0, None, 3.0], "b": [None, 2.0, None]}


# ---- 年版の選択（重複年は全年版で一致することを確かめる）


def test_unique_by_year_takes_one_value_per_year_when_editions_agree() -> None:
    rows = [(2019, "R02", 5.0), (2019, "R05", 5.0), (2020, "R05", 6.0), (2021, "R07", 7.0)]
    assert unique_by_year(rows, range(2019, 2022)) == {2019: 5.0, 2020: 6.0, 2021: 7.0}


def test_unique_by_year_stops_when_editions_disagree_or_a_year_is_missing() -> None:
    with pytest.raises(ValueError, match="2019"):
        unique_by_year([(2019, "R02", 5.0), (2019, "R05", 5000.0)], [2019])
    with pytest.raises(ValueError, match="2020"):
        unique_by_year([(2019, "R02", 5.0)], [2019, 2020])
    with pytest.raises(ValueError, match="None"):
        unique_by_year([(2019, "R02", None)], [2019])


# ---- 被害総額の基準の選択


def test_pick_basis_takes_the_first_basis_in_priority_order() -> None:
    vals = {
        (2009, "gross"): 1.0,
        (2010, "effective"): 2.0,
        (2024, "effective"): 3.0,
        (2024, "completed_only"): 2.5,
    }
    out = pick_basis(vals, ("effective", "gross", "completed_only"))
    assert out == {2009: ("gross", 1.0), 2010: ("effective", 2.0), 2024: ("effective", 3.0)}


def test_pick_basis_stops_on_an_unknown_basis() -> None:
    with pytest.raises(ValueError, match="other"):
        pick_basis({(2010, "other"): 1.0}, ("effective",))
