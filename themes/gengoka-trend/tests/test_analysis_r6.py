import math

import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import Peak
from theme_gengoka_trend.analysis.a20261215_r6_labels import (
    STAGE2_TERMS_ORDER,
    issued_counts_known,
    judge_b2,
    judge_b2a,
    judge_b2b,
    multi_term_bibs,
    period_ratio,
    sum_rates,
    summed_ratio,
)


def pk(ratio: float, max_year: int) -> Peak:
    return Peak(ratio=ratio, max_year=max_year, max_rate=1.0, recent_mean=ratio)


def test_the_four_terms_are_the_design_terms() -> None:
    assert STAGE2_TERMS_ORDER == ("語彙力", "伝え方", "話し方", "文章術")


# ---- (a) ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ratio", "year", "want"),
    [
        (0.6, 2016, "整合"),  # 境界: 0.6 以下・2016 年
        (0.3, 2020, "整合"),
        (0.600001, 2018, "部分的"),
        (0.799999, 2018, "部分的"),
        (0.8, 2018, "不支持"),  # 境界: 0.8 以上
        (0.95, 2010, "不支持"),  # 範囲の外でも 0.8 以上は不支持
        (0.3, 2015, "部分的"),  # 最大の年が範囲の外
        (0.3, 2021, "部分的"),
    ],
)
def test_judge_b2a(ratio: float, year: int, want: str) -> None:
    assert judge_b2a(pk(ratio, year)) == want


def test_judge_b2a_nan_cannot_judge() -> None:
    assert judge_b2a(pk(math.nan, 2000)) == "判定不能"


# ---- (b) ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("r", "want"),
    [(1.199999, "整合"), (1.2, "部分的"), (1.499999, "部分的"), (1.5, "不支持"), (0.5, "整合")],
)
def test_judge_b2b(r: float, want: str) -> None:
    assert judge_b2b(r) == want


def test_judge_b2b_nan_cannot_judge() -> None:
    assert judge_b2b(math.nan) == "判定不能"


def test_sum_rates_adds_the_terms_year_by_year() -> None:
    rates = {"a": {2017: 1.0, 2018: 2.0}, "b": {2017: 0.5, 2018: 0.0}}
    assert sum_rates(rates) == {2017: 1.5, 2018: 2.0}


def test_sum_rates_refuses_different_years() -> None:
    with pytest.raises(ValueError, match="years"):
        sum_rates({"a": {2017: 1.0}, "b": {2018: 1.0}})


def test_period_ratio_is_mean_over_mean() -> None:
    s = {2017: 1.0, 2018: 2.0, 2019: 3.0, 2023: 3.0, 2024: 3.0, 2025: 6.0}
    # (3 + 3 + 6) / 3 = 4、(1 + 2 + 3) / 3 = 2
    assert period_ratio(s, (2023, 2025), (2017, 2019)) == 2.0


def test_period_ratio_nan_when_reference_is_zero_and_stops_on_missing_years() -> None:
    assert math.isnan(period_ratio({2017: 0.0, 2018: 0.0, 2023: 1.0}, (2023, 2023), (2017, 2018)))
    with pytest.raises(ValueError, match="lacks"):
        period_ratio({2017: 1.0}, (2023, 2023), (2017, 2017))


# ---- overall ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "want"),
    [
        ("整合", "整合", "整合"),
        ("整合", "部分的", "部分的"),
        ("部分的", "部分的", "部分的"),
        ("不支持", "整合", "不支持"),
        ("整合", "不支持", "不支持"),
        ("不支持", "判定不能", "不支持"),
        ("整合", "判定不能", "判定不能"),
    ],
)
def test_judge_b2(a: str, b: str, want: str) -> None:
    assert judge_b2(a, b) == want


# ---- duplicates ---------------------------------------------------------------------------------


def test_multi_term_bibs_counts_distinct_books_counted_under_two_or_more_terms() -> None:
    rows = [
        {"term": "伝え方", "year": 2018, "bib_id": "x", "counted": True},
        {"term": "話し方", "year": 2018, "bib_id": "x", "counted": True},
        {"term": "話し方", "year": 2019, "bib_id": "x", "counted": True},  # 別の年にも出る
        {"term": "語彙力", "year": 2018, "bib_id": "y", "counted": True},
        {"term": "文章術", "year": 2018, "bib_id": "y", "counted": False},  # 数えていない
        {"term": "語彙力", "year": 2020, "bib_id": "z", "counted": True},
    ]
    by_year, distinct = multi_term_bibs(rows)
    assert by_year == {2018: 1}
    assert distinct == 1


def test_issued_counts_known_skips_blank_issued_and_reports_them() -> None:
    rows = [
        {"bib_id": "a", "issued": "2018", "counted": True},
        {"bib_id": "a", "issued": "2018", "counted": True},  # 同じ書誌は 1 回
        {"bib_id": "b", "issued": "", "counted": True},  # 出版年が空
        {"bib_id": "c", "issued": "2019-05", "counted": False},  # 数えていない
    ]
    counts, skipped = issued_counts_known(rows, range(2018, 2020))
    assert counts == {2018: 1, 2019: 0}
    assert skipped == 1


def test_summed_ratio_adds_terms_then_compares_period_means() -> None:
    rates = {
        "a": {2017: 1.0, 2018: 1.0, 2019: 1.0, 2023: 1.0},
        "b": {2017: 0.0, 2018: 0.0, 2019: 0.0, 2023: 2.0},
    }
    ref_mean, recent_mean, ratio = summed_ratio(rates, (2023, 2023), (2017, 2019))
    assert ref_mean == 1.0
    assert recent_mean == 3.0
    assert ratio == 3.0
