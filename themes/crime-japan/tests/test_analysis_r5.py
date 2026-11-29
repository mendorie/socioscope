import math

import polars as pl
import pytest

from theme_crime_japan.analysis.a20261129_r5_perception import (
    Point,
    base_matches_worse,
    decade_change,
    judge_h6,
    pearson,
    perception_points,
    srs_halfwidth,
    steps,
    window,
)


def _rate(values: dict[int, float]) -> dict[int, float]:
    return dict(values)


# ---- (ii) の年の取り方 ----------


def test_window_main_is_y_minus_11_to_y_minus_1() -> None:
    assert window(2004) == (1993, 2003)
    assert window(2025) == (2014, 2024)


def test_window_sensitivity_is_y_minus_10_to_y() -> None:
    assert window(2004, lag=0) == (1994, 2004)
    assert window(2025, lag=0) == (2015, 2025)


def test_decade_change_uses_y_minus_1_over_y_minus_11() -> None:
    # Y = 2012: 2011 / 2001 - 1。Y 年・Y-10 年の値は使わない
    rate = _rate({2001: 200.0, 2002: 999.0, 2011: 150.0, 2012: 1.0})
    assert decade_change(rate, 2012) == pytest.approx(-0.25)
    assert decade_change(rate, 2012, lag=0) == pytest.approx(1.0 / 999.0 - 1.0)


def test_decade_change_stops_on_missing_year() -> None:
    with pytest.raises(ValueError, match="missing"):
        decade_change({2011: 1.0}, 2012)


def test_decade_change_stops_across_definition_break() -> None:
    # 1966 年の定義の断絶をまたぐ 10 年（Y = 1970: 1959 → 1969）は止まる（R1 の ratio）
    rate = {y: 100.0 for y in range(1950, 1980)}
    with pytest.raises(ValueError, match="definition break"):
        decade_change(rate, 1970)
    # 1966 年以降だけなら通る（Y = 1977: 1966 → 1976）
    assert decade_change(rate, 1977) == pytest.approx(0.0)


# ---- 判定 ----------


def _pts(series: str, rows: list[tuple[int, float, float]]) -> list[Point]:
    return [Point(series, y, w, c) for y, w, c in rows]


def test_judge_consistent_when_strict_majority_decreases() -> None:
    r = judge_h6(_pts("a", [(1, 60.0, -0.5), (2, 70.0, -0.2), (3, 80.0, 0.3)]))
    assert (r.n_above, r.n_decrease, r.n_increase) == (3, 2, 1)
    assert r.verdict == "整合"


def test_judge_unsupported_when_strict_majority_increases() -> None:
    r = judge_h6(_pts("a", [(1, 60.0, 0.01), (2, 70.0, 0.2), (3, 80.0, -0.3)]))
    assert r.verdict == "不支持"


def test_exactly_half_is_not_a_majority() -> None:
    # 過半 = 半数を超える。2 / 4 ずつなら「どちらとも言えない」
    r = judge_h6(_pts("a", [(1, 86.0, 0.5), (2, 84.0, 0.25), (3, 81.0, -0.45), (4, 61.0, -0.5)]))
    assert (r.n_above, r.n_decrease, r.n_increase) == (4, 2, 2)
    assert r.verdict == "どちらとも言えない"
    r = judge_h6(_pts("a", [(1, 86.0, -0.5), (2, 84.0, 0.0)]))
    assert r.verdict == "どちらとも言えない"


def test_small_changes_count_as_neither() -> None:
    # −10% < (ii) <= 0 は減少にも増加にも数えない
    r = judge_h6(_pts("a", [(1, 60.0, -0.05), (2, 60.0, 0.0), (3, 60.0, -0.5)]))
    assert (r.n_decrease, r.n_increase) == (1, 0)
    assert r.verdict == "どちらとも言えない"


def test_change_boundary_minus_10_percent_counts_as_decrease() -> None:
    # 0.9 − 1 = −0.09999999999999998 は丸めて −10% とみなす
    r = judge_h6(_pts("a", [(1, 60.0, 0.9 - 1.0)]))
    assert r.n_decrease == 1
    assert r.verdict == "整合"
    r = judge_h6(_pts("a", [(1, 60.0, -0.0999)]))
    assert r.n_decrease == 0


def test_only_points_above_50_percent_are_counted() -> None:
    # 50% ちょうどは「超える」に入らない
    r = judge_h6(_pts("a", [(1, 50.0, 0.5), (2, 49.0, 0.5), (3, 50.1, -0.5)]))
    assert (r.n, r.n_above, r.n_decrease, r.n_increase) == (3, 1, 1, 0)
    assert r.verdict == "整合"


def test_no_point_above_50_cannot_be_judged() -> None:
    r = judge_h6(_pts("a", [(1, 40.0, -0.5)]))
    assert r.verdict == "判定不能"


def test_judge_stops_when_series_are_mixed() -> None:
    pts = [Point("cao_interview", 2017, 60.8, -0.5), Point("npa_internet", 2021, 64.1, -0.6)]
    with pytest.raises(ValueError, match="one series"):
        judge_h6(pts)


def test_judge_stops_on_empty_duplicate_or_nan() -> None:
    with pytest.raises(ValueError, match="no points"):
        judge_h6([])
    with pytest.raises(ValueError, match="duplicate"):
        judge_h6(_pts("a", [(1, 60.0, -0.5), (1, 61.0, -0.5)]))
    with pytest.raises(ValueError, match="nan"):
        judge_h6(_pts("a", [(1, 60.0, math.nan)]))


# ---- データの取り出し ----------


def _survey(rows: list[tuple[str, int, float]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=["series", "survey_year", "worse_total"], orient="row")


def test_perception_points_filters_one_series_and_uses_published_subtotal() -> None:
    df = _survey([("x", 2012, 81.1), ("y", 2012, 50.0), ("x", 2004, 86.6)])
    rate = {y: 100.0 + y - 1990 for y in range(1990, 2015)}
    pts = perception_points(df, "x", rate)
    assert [p.survey_year for p in pts] == [2004, 2012]
    assert [p.worse_total for p in pts] == [86.6, 81.1]
    assert pts[1].change == pytest.approx(decade_change(rate, 2012))
    assert {p.series for p in pts} == {"x"}


def test_perception_points_stops_on_unknown_series_or_null() -> None:
    rate = {y: 1.0 for y in range(1990, 2015)}
    with pytest.raises(ValueError, match="no rows"):
        perception_points(_survey([("x", 2012, 81.1)]), "z", rate)
    df = pl.DataFrame(
        {"series": ["x"], "survey_year": [2012], "worse_total": [None]},
        schema={"series": pl.String, "survey_year": pl.Int64, "worse_total": pl.Float64},
    )
    with pytest.raises(ValueError, match="NULL"):
        perception_points(df, "x", rate)


# ---- 別掲・参考の算術 ----------


def test_steps_report_direction_of_both_changes() -> None:
    pts = _pts("a", [(1, 60.0, -0.5), (2, 65.0, -0.4), (3, 64.0, -0.3), (4, 64.0, -0.35)])
    s = steps(pts)
    assert [(a, b) for a, b, *_ in s] == [(1, 2), (2, 3), (3, 4)]
    assert s[0][2] == pytest.approx(5.0)
    assert s[0][3] == pytest.approx(0.1)
    assert [x[4] for x in s] == [True, False, None]  # 変化 0 の組は向きなし


def test_pearson_known_values() -> None:
    assert pearson([1.0, 2.0, 3.0], [2.0, 4.0, 6.0]) == pytest.approx(1.0)
    assert pearson([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]) == pytest.approx(-1.0)
    assert math.isnan(pearson([1.0, 1.0], [1.0, 2.0]))
    with pytest.raises(ValueError, match="length"):
        pearson([1.0], [1.0, 2.0])


def test_srs_halfwidth_in_points() -> None:
    # 1.96 × √(0.5 × 0.5 / 100) = 0.098 → 9.8 ポイント
    assert srs_halfwidth(50.0, 100) == pytest.approx(9.8)
    with pytest.raises(ValueError):
        srs_halfwidth(50.0, 0)


def test_base_matches_worse() -> None:
    # 「悪くなった」と答えた人数 ÷ 有効回収数 が公表の小計と ±0.1 ポイントで合う
    assert base_matches_worse(1816, 2097, 86.6)
    assert not base_matches_worse(1700, 2097, 86.6)
