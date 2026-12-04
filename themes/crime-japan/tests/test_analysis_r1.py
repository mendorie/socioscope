import math

import polars as pl
import pytest

from theme_crime_japan.analysis.a20261129_r1_trend import (
    change,
    judge_gap,
    judge_level,
    judge_recent,
    latest_edition,
    offense_series,
    per_100k,
    ratio,
    segments,
)


def test_per_100k_keeps_only_years_with_both_numerator_and_population() -> None:
    out = per_100k({2002: 2_000.0, 2025: 500.0, 2030: 1.0}, {2002: 1_000_000.0, 2025: 500_000.0})
    assert out == {2002: 200.0, 2025: 100.0}


def test_ratio_and_change_between_two_years() -> None:
    s = {2002: 200.0, 2021: 50.0, 2025: 60.0}
    assert ratio(s, 2002, 2025) == 0.3
    assert change(s, 2021, 2025) == pytest.approx(0.2)
    assert math.isnan(ratio(s, 2012, 2025))
    assert math.isnan(ratio({2002: 0.0, 2025: 1.0}, 2002, 2025))


def test_ratio_refuses_to_cross_a_definition_break() -> None:
    s = {1955: 100.0, 1956: 100.0, 1965: 80.0, 1966: 70.0}
    assert ratio(s, 1956, 1965, breaks=(1956, 1966)) == 0.8
    with pytest.raises(ValueError, match="break"):
        ratio(s, 1955, 1956, breaks=(1956, 1966))
    with pytest.raises(ValueError, match="break"):
        ratio(s, 1965, 1966, breaks=(1956, 1966))


def test_judge_level_h1a_thresholds() -> None:
    # H1(a): <= 0.5 整合, > 0.7 不支持, 間は部分的
    assert judge_level(0.5, 0.5, 0.7) == "整合"
    assert judge_level(0.30, 0.5, 0.7) == "整合"
    assert judge_level(0.5001, 0.5, 0.7) == "部分的"
    assert judge_level(0.7, 0.5, 0.7) == "部分的"
    assert judge_level(0.7001, 0.5, 0.7) == "不支持"
    assert judge_level(math.nan, 0.5, 0.7) == "判定不能"


def test_judge_level_h2a_thresholds_and_float_noise() -> None:
    # H2(a): <= 0.7 整合, > 0.9 不支持
    assert judge_level(0.7, 0.7, 0.9) == "整合"
    assert judge_level(0.21 / 0.3, 0.7, 0.9) == "整合"  # 0.7000000000000001
    assert judge_level(0.9, 0.7, 0.9) == "部分的"
    assert judge_level(0.95, 0.7, 0.9) == "不支持"


def test_judge_recent_h1b_thresholds() -> None:
    # H1(b): >= +10% 整合, ±10% 未満 横ばい, <= -10% 不支持
    assert judge_recent(0.10) == "整合"
    assert judge_recent(1.1 - 1.0) == "整合"  # 0.10000000000000009
    assert judge_recent(0.0999) == "横ばい"
    assert judge_recent(-0.0999) == "横ばい"
    assert judge_recent(-0.10) == "不支持"
    assert judge_recent(-0.5) == "不支持"
    assert judge_recent(math.nan) == "判定不能"


def test_judge_gap_h2b_in_percentage_points() -> None:
    # H2(b): 重要犯罪の増加率 − 刑法犯総数の増加率 >= +10pt 整合, <= -10pt 不支持, 間は差なし
    pts, verdict = judge_gap(0.25, 0.15)  # 0.25 - 0.15 = 0.0999999... in float
    assert pts == pytest.approx(10.0) and verdict == "整合"
    assert judge_gap(0.30, 0.15)[1] == "整合"
    assert judge_gap(0.2499, 0.15)[1] == "差なし"
    assert judge_gap(0.0501, 0.15)[1] == "差なし"
    assert judge_gap(0.05, 0.15)[1] == "不支持"
    assert judge_gap(math.nan, 0.15)[1] == "判定不能"


def _offenses(rows: list[tuple[int, str, str, int | None, str]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema=["year", "crime_code", "crime_label", "recognized_cases", "edition"],
        orient="row",
    ).with_columns(unit=pl.lit("national"))


def test_latest_edition_takes_the_newest_edition_for_each_year() -> None:
    df = _offenses(
        [
            (2015, "A-a", "A-a 殺人", 10, "H28"),
            (2015, "A-a", "A-a 殺人", 11, "R06"),
            (2016, "A-a", "A-a 殺人", 12, "R06"),
        ]
    )
    out = latest_edition(df, {"H28": 2016, "R06": 2024})
    assert sorted(out.select("year", "recognized_cases").rows()) == [(2015, 11), (2016, 12)]


def test_offense_series_checks_the_label_of_every_year() -> None:
    df = _offenses(
        [
            (2016, "A-d", "A-d 強姦（致死傷を含む）", 5, "X"),
            (2017, "A-d", "A-d 強制性交等（致死傷を含む）", 6, "X"),
            (2023, "A-d", "A-d 不同意性交等（致死傷を含む）", 9, "X"),
            (2023, "A-a", "A-a 殺人", 1, "X"),
        ]
    )
    assert offense_series(df, "A-d", r"(強姦|強制性交等|不同意性交等)") == {
        2016: 5,
        2017: 6,
        2023: 9,
    }
    with pytest.raises(ValueError, match="label"):
        offense_series(df, "A-d", r"強姦")


def test_offense_series_rejects_nulls_and_duplicate_years() -> None:
    nulls = _offenses([(2016, "A-a", "A-a 殺人", None, "X")])
    with pytest.raises(ValueError, match="NULL"):
        offense_series(nulls, "A-a", r"殺人")
    dup = _offenses([(2016, "A-a", "A-a 殺人", 1, "X"), (2016, "A-a", "A-a 殺人", 1, "Y")])
    with pytest.raises(ValueError, match="duplicate"):
        offense_series(dup, "A-a", r"殺人")


def test_segments_split_a_series_at_definition_breaks() -> None:
    years = [1946, 1950, 1955, 1956, 1965, 1966, 1995, 1996, 2025]
    assert segments(years, breaks=(1956, 1966)) == [
        [1946, 1950, 1955],
        [1956, 1965],
        [1966, 1995, 1996, 2025],
    ]
    assert segments([1996, 2025], breaks=(1956, 1966)) == [[1996, 2025]]
