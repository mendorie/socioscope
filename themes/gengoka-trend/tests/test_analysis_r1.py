import math

import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    first_sustained,
    issued_counts,
    judge_h1,
    judge_h5_mieruka,
    judge_h5_target,
    moving_average,
    peak_ratio,
    per_100k,
    scaled_count_takeoff,
    takeoff,
)

YEARS = range(2000, 2026)


def flat_totals(v: int = 100_000) -> dict[int, int]:
    return dict.fromkeys(YEARS, v)


def hits_with(base_each: int, later: dict[int, int]) -> dict[int, int]:
    """Every year = base_each, then overwrite some years."""
    h = dict.fromkeys(YEARS, base_each)
    h.update(later)
    return h


# ---- per_100k -----------------------------------------------------------------------------------


def test_per_100k_divides_by_the_same_years_total() -> None:
    out = per_100k({2000: 3, 2001: 0, 2002: 5}, {2000: 300_000, 2001: 100_000})
    assert out == {2000: 1.0, 2001: 0.0}


def test_per_100k_refuses_a_zero_total() -> None:
    with pytest.raises(ValueError, match="total"):
        per_100k({2000: 1}, {2000: 0})


# ---- first_sustained ----------------------------------------------------------------------------


def test_first_sustained_needs_every_later_year_above_the_threshold() -> None:
    s = {2015: 6.0, 2016: 4.0, 2017: 6.0, 2018: 5.0, 2019: 9.0}
    assert first_sustained(s, 5.0, end=2019) == 2017  # 2015 fails because 2016 < 5


def test_first_sustained_equal_to_threshold_counts_and_rounding_does_not_move_the_edge() -> None:
    assert first_sustained({2020: 0.1 + 0.2, 2021: 1.0}, 0.3, end=2021) == 2020


def test_first_sustained_none_when_the_last_year_is_below() -> None:
    assert first_sustained({2020: 9.0, 2021: 9.0, 2022: 1.0}, 5.0, end=2022) is None


def test_first_sustained_ignores_years_after_end() -> None:
    s = {2022: 9.0, 2023: 9.0, 2024: 1.0}
    assert first_sustained(s, 5.0, end=2023) == 2022
    assert first_sustained(s, 5.0, end=2024) is None


# ---- moving_average -----------------------------------------------------------------------------


def test_centered_moving_average_keeps_only_full_windows() -> None:
    out = moving_average({2000: 1.0, 2001: 2.0, 2002: 6.0, 2003: 1.0})
    assert out == {2001: 3.0, 2002: 3.0}


def test_trailing_moving_average_uses_the_year_and_the_two_before() -> None:
    out = moving_average({2000: 1.0, 2001: 2.0, 2002: 6.0, 2003: 1.0}, centered=False)
    assert out == {2002: 3.0, 2003: 3.0}


def test_smoothed_takeoff_with_a_trailing_window() -> None:
    h = hits_with(0, {2021: 2, 2022: 2, 2023: 11, 2024: 15, 2025: 30})
    # 後ろ向き 3 年平均: 2022 = (0+2+2)/3 < 5、2023 = (2+2+11)/3 = 5.0、2024・2025 も 5 以上
    assert takeoff(h, flat_totals(), smooth="trailing").year == 2023


def test_moving_average_refuses_gaps_and_even_windows() -> None:
    with pytest.raises(ValueError, match="consecutive"):
        moving_average({2000: 1.0, 2002: 1.0, 2003: 1.0})
    with pytest.raises(ValueError, match="odd"):
        moving_average({2000: 1.0, 2001: 1.0}, window=2)


# ---- takeoff ------------------------------------------------------------------------------------


def test_ratio_rule_when_the_base_period_has_ten_or_more_hits() -> None:
    # 2005–2014: 1 件 × 10 年 = 10 件 → 比率の定義。基準の平均 1.0（10 万冊当たり）、3 倍 = 3.0
    h = hits_with(1, {2018: 3, 2019: 2, 2020: 3, 2021: 4, 2022: 3, 2023: 5, 2024: 3, 2025: 3})
    t = takeoff(h, flat_totals())
    assert t.rule == "ratio"
    assert t.base_count == 10
    assert t.base_mean == pytest.approx(1.0)
    assert t.threshold == pytest.approx(3.0)
    assert t.year == 2020  # 2018 は 2019 が 3 倍未満なので落ちる


def test_count_rule_when_the_base_period_has_fewer_than_ten_hits() -> None:
    # 2005–2014 の合計 9 件 → 「年 5 件以上、以後すべて 5 件以上」
    h = hits_with(0, {2005: 9, 2018: 5, 2019: 4, 2020: 5, 2021: 6, 2022: 5, 2023: 7, 2024: 5})
    h[2025] = 5
    t = takeoff(h, flat_totals())
    assert t.rule == "count"
    assert t.base_count == 9
    assert t.threshold == 5.0
    assert t.year == 2020


def test_multiplier_does_not_change_the_count_rule() -> None:
    h = hits_with(0, {2005: 9, 2020: 5, 2021: 5, 2022: 5, 2023: 5, 2024: 5, 2025: 5})
    assert takeoff(h, flat_totals(), mult=2.0) == takeoff(h, flat_totals(), mult=5.0)


def test_takeoff_none_when_the_last_year_falls_below() -> None:
    h = hits_with(1, {2023: 9, 2024: 9, 2025: 1})
    assert takeoff(h, flat_totals()).year is None
    assert takeoff(h, flat_totals(), end=2024).year == 2023


def test_ratio_rule_uses_the_rate_not_the_count() -> None:
    # 件数は同じでも分母が半分になれば比率は 2 倍
    h = hits_with(1, {y: 2 for y in range(2015, 2026)})
    tot = flat_totals()
    for y in range(2020, 2026):
        tot[y] = 50_000  # 2 件 / 5 万冊 = 4.0 >= 3.0
    assert takeoff(h, tot).year == 2020


def test_base_period_can_be_moved() -> None:
    h = hits_with(0, {y: 1 for y in range(2000, 2010)} | {2024: 3, 2025: 3})
    t = takeoff(h, flat_totals(), base=(2000, 2009))
    assert (t.rule, t.base_count, t.year) == ("ratio", 10, 2024)
    # 主仕様の基準期（2005–2014）では 5 件しかないので代替定義、年 5 件に届かない
    t2 = takeoff(h, flat_totals())
    assert (t2.rule, t2.base_count, t2.year) == ("count", 5, None)


def test_smoothed_count_rule_uses_the_three_year_average() -> None:
    h = hits_with(0, {2021: 2, 2022: 2, 2023: 11, 2024: 15, 2025: 30})
    t = takeoff(h, flat_totals(), smooth="centered")
    # 中心化 3 年平均: 2022 = (2+2+11)/3 = 5.0、2023 = 9.33、2024 = 18.67。2025 は窓が欠けるので無い
    assert t.rule == "count"
    assert t.year == 2022
    assert takeoff(h, flat_totals()).year == 2023


def test_smoothing_with_an_earlier_end_does_not_use_later_years() -> None:
    h = hits_with(0, {2023: 5, 2024: 5, 2025: 100})
    # end=2024 → 2025 を使わない。2023 の平均 = (0+5+5)/3 < 5 → 該当なし
    assert takeoff(h, flat_totals(), smooth="centered", end=2024).year is None
    assert takeoff(h, flat_totals(), smooth="centered").year == 2024  # (5+5+100)/3


def test_takeoff_can_be_forced_to_one_rule_for_reference() -> None:
    h = hits_with(0, {2005: 2, 2006: 2, 2024: 9, 2025: 9})
    t = takeoff(h, flat_totals(), force="ratio")
    assert t.rule == "ratio"
    assert t.base_mean == pytest.approx(0.4)
    assert t.year == 2024


def test_takeoff_refuses_a_base_period_with_missing_years() -> None:
    h = hits_with(1, {})
    del h[2010]
    with pytest.raises(ValueError, match="base"):
        takeoff(h, flat_totals())


# ---- judges -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("year", "label"),
    [
        (None, "存在しない（不支持）"),
        (2016, "予測より早い（不支持）"),
        (2017, "整合"),
        (2021, "整合"),
        (2022, "予測より遅い（不支持）"),
    ],
)
def test_judge_h1(year: int | None, label: str) -> None:
    assert judge_h1(year) == label


@pytest.mark.parametrize(
    ("r", "label"), [(0.9, "整合"), (0.95, "整合"), (0.7, "部分的"), (0.6999, "不支持")]
)
def test_judge_h5_target(r: float, label: str) -> None:
    assert judge_h5_target(r) == label


@pytest.mark.parametrize(
    ("r", "label"), [(0.6, "整合"), (0.3, "整合"), (0.7, "部分的"), (0.8, "不支持")]
)
def test_judge_h5_mieruka(r: float, label: str) -> None:
    assert judge_h5_mieruka(r) == label


def test_judges_return_unknown_for_nan() -> None:
    assert judge_h5_target(math.nan) == "判定不能"
    assert judge_h5_mieruka(math.nan) == "判定不能"


# ---- peak_ratio ---------------------------------------------------------------------------------


def test_peak_ratio_divides_the_recent_mean_by_the_maximum() -> None:
    rate = {2000: 1.0, 2010: 10.0, 2023: 4.0, 2024: 5.0, 2025: 6.0}
    p = peak_ratio(rate, recent=(2023, 2025), span=(2000, 2025))
    assert (p.max_year, p.max_rate, p.recent_mean, p.ratio) == (2010, 10.0, 5.0, 0.5)


def test_peak_ratio_picks_the_earliest_year_on_ties_and_respects_the_span() -> None:
    rate = {2010: 8.0, 2020: 8.0, 2023: 4.0, 2024: 4.0, 2025: 99.0}
    p = peak_ratio(rate, recent=(2023, 2024), span=(2000, 2024))
    assert p.max_year == 2010
    assert p.ratio == 0.5


def test_peak_ratio_refuses_missing_recent_years() -> None:
    with pytest.raises(ValueError, match="recent"):
        peak_ratio({2023: 1.0, 2025: 1.0}, recent=(2023, 2025), span=(2000, 2025))


# ---- issued_counts ------------------------------------------------------------------------------


def test_issued_counts_counts_each_bib_once_in_its_issued_year() -> None:
    rows = [
        {"bib_id": "a", "year": 2003, "issued": "2003", "counted": True},
        {"bib_id": "a", "year": 2004, "issued": "2003", "counted": True},
        {"bib_id": "a", "year": 2005, "issued": "2003", "counted": True},
        {"bib_id": "b", "year": 2005, "issued": "2005", "counted": True},
        {"bib_id": "c", "year": 2005, "issued": "2005", "counted": False},
        {"bib_id": "d", "year": 2000, "issued": "1999", "counted": True},
    ]
    assert issued_counts(rows, years=range(2000, 2006)) == {
        2000: 0,
        2001: 0,
        2002: 0,
        2003: 1,
        2004: 0,
        2005: 1,
    }


def test_issued_counts_refuses_one_bib_with_two_issued_years() -> None:
    rows = [
        {"bib_id": "a", "year": 2003, "issued": "2003", "counted": True},
        {"bib_id": "a", "year": 2004, "issued": "2004", "counted": True},
    ]
    with pytest.raises(ValueError, match="issued"):
        issued_counts(rows, years=range(2000, 2006))


# ---- scaled_count_takeoff -----------------------------------------------------------------------


def test_scaled_count_threshold_follows_the_years_total() -> None:
    tot = flat_totals(100_000)
    for y in range(2020, 2026):
        tot[y] = 60_000  # 5 件 × 60,000 / 100,000 = 3 件
    h = hits_with(0, {2019: 4, 2020: 3, 2021: 3, 2022: 2, 2023: 3, 2024: 3, 2025: 3})
    sc = scaled_count_takeoff(h, tot)
    assert sc.base_mean_total == 100_000.0
    assert sc.thresholds[2019] == 5.0
    assert sc.thresholds[2020] == pytest.approx(3.0)
    assert sc.year == 2023  # 2022 は 2 件 < 3 件


def test_scaled_count_respects_end_and_none() -> None:
    h = hits_with(0, {2024: 9, 2025: 1})
    assert scaled_count_takeoff(h, flat_totals()).year is None
    assert scaled_count_takeoff(h, flat_totals(), end=2024).year == 2024
