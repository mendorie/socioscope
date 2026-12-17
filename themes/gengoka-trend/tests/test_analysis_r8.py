import math

import polars as pl
import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import Peak
from theme_gengoka_trend.analysis.a20261215_r8_neighbors import (
    ALL_TERMS,
    STAGE_OF,
    TakeoffVersions,
    by_peak,
    check_stage3,
    count_ratio,
    issued_outside,
    ndc_counts,
    period_mean,
    takeoff_versions,
    titles_containing,
    top_ndc,
)


def pk(max_year: int) -> Peak:
    return Peak(ratio=0.5, max_year=max_year, max_rate=1.0, recent_mean=0.5)


def test_all_terms_are_stage1_stage2_and_the_twelve_design_terms() -> None:
    assert len(ALL_TERMS) == 19
    assert len(set(ALL_TERMS)) == 19
    assert ALL_TERMS[0] == "言語化"
    assert STAGE_OF["自己肯定感"] == STAGE_OF["メタ認知"] == "第 1 段・第 3 段"
    assert STAGE_OF["語彙力"] == "第 2 段"
    assert STAGE_OF["解像度"] == "第 3 段"
    assert STAGE_OF["見える化"] == "第 1 段"


# ---- ordering -----------------------------------------------------------------------------------


def test_by_peak_orders_by_max_year_then_by_the_given_order() -> None:
    peaks = {"a": pk(2020), "b": pk(2010), "c": pk(2020), "d": pk(2015)}
    assert by_peak(peaks, ("a", "b", "c", "d")) == ["b", "d", "a", "c"]
    assert by_peak(peaks, ("c", "b", "a", "d")) == ["b", "d", "c", "a"]


# ---- period means and the base multiple ---------------------------------------------------------


def test_period_mean_is_the_simple_mean_and_stops_on_missing_years() -> None:
    assert period_mean({2023: 1.0, 2024: 2.0, 2025: 6.0}, (2023, 2025)) == 3.0
    with pytest.raises(ValueError, match="lacks"):
        period_mean({2023: 1.0}, (2023, 2024))


# ---- takeoff (R1 definitions applied mechanically) ----------------------------------------------


def _years(v: int) -> dict[int, int]:
    return dict.fromkeys(range(2000, 2026), v)


def test_takeoff_versions_auto_uses_count_rule_when_base_is_small() -> None:
    hits = _years(0)
    for y in range(2020, 2026):
        hits[y] = 6
    tv = takeoff_versions(hits, _years(100_000))
    assert tv.auto.rule == "count"
    assert tv.auto.year == 2020
    assert tv.count.year == 2020
    # 基準期の比率が 0 なので比率の定義は当てられない
    assert tv.ratio is None


def test_takeoff_versions_ratio_rule_when_base_has_ten_or_more() -> None:
    hits = _years(2)  # 基準期 20 件
    for y in range(2018, 2026):
        hits[y] = 6  # 3 倍
    hits[2019] = 5  # 3 倍未満の年があれば次の年から
    tv = takeoff_versions(hits, _years(100_000))
    assert tv.auto.rule == "ratio"
    assert tv.auto.year == 2020
    assert tv.ratio is not None
    assert tv.ratio.year == 2020
    assert takeoff_versions(hits, _years(100_000), end=2024).auto.year == 2020


def test_takeoff_versions_count_rule_starts_at_first_sustained_year() -> None:
    hits = _years(2)
    for y in range(2018, 2026):
        hits[y] = 6
    hits[2019] = 5
    tv = takeoff_versions(hits, _years(100_000))
    assert tv.count.year == 2018


def test_takeoff_versions_is_a_frozen_record() -> None:
    tv = takeoff_versions(_years(0), _years(100_000))
    assert isinstance(tv, TakeoffVersions)
    assert tv.auto.year is None
    assert tv.count.year is None


# ---- NDC ----------------------------------------------------------------------------------------


ROWS = [
    {"term": "x", "year": 2005, "bib_id": "1", "ndc2": "33", "counted": True},
    {"term": "x", "year": 2006, "bib_id": "2", "ndc2": "33", "counted": True},
    {"term": "x", "year": 2021, "bib_id": "3", "ndc2": "14", "counted": True},
    {"term": "x", "year": 2021, "bib_id": "4", "ndc2": None, "counted": True},
    {"term": "x", "year": 2022, "bib_id": "5", "ndc2": "14", "counted": False},  # 数えない
    {"term": "y", "year": 2021, "bib_id": "6", "ndc2": "49", "counted": True},  # 別の語
]


def test_ndc_counts_uses_counted_rows_of_the_term_in_the_period() -> None:
    assert ndc_counts(ROWS, "x", (2000, 2025)) == {"33": 2, "14": 1, "none": 1}
    assert ndc_counts(ROWS, "x", (2020, 2025)) == {"14": 1, "none": 1}
    assert ndc_counts(ROWS, "x", (2010, 2019)) == {}


def test_top_ndc_excludes_none_sorts_by_count_then_code_and_gives_shares() -> None:
    counts = {"33": 2, "14": 2, "49": 1, "none": 5}
    top, n_classed = top_ndc(counts, 2)
    assert n_classed == 5
    assert top == [("14", 2, 0.4), ("33", 2, 0.4)]
    assert top_ndc({"none": 3}, 3) == ([], 0)


# ---- 自己肯定感 / 自己効力感 ---------------------------------------------------------------------


def test_count_ratio_is_nan_when_the_denominator_is_zero() -> None:
    assert count_ratio(6, 3) == 2.0
    assert math.isnan(count_ratio(4, 0))


def test_titles_containing_counts_counted_rows_with_the_substring() -> None:
    rows = [
        {"term": "構造化", "title": "非構造化データ入門", "counted": True},
        {"term": "構造化", "title": "構造化思考", "counted": True},
        {"term": "構造化", "title": "非構造化の話", "counted": False},
        {"term": "抽象化", "title": "非構造化", "counted": True},
    ]
    assert titles_containing(rows, "構造化", "非構造化") == 1


# ---- reconciliation -----------------------------------------------------------------------------


def _mart(
    term: str, year: int, hits: int, api: int, ndc: dict[str, int]
) -> list[dict[str, object]]:
    base = {"iso3": "JPN", "year": year, "month": 0, "corpus": "books", "term": term}
    out: list[dict[str, object]] = [
        {**base, "segment": "all", "metric": "hits", "value": hits},
        {**base, "segment": "all", "metric": "api_hits", "value": api},
    ]
    out += [{**base, "segment": f"ndc:{k}", "metric": "hits", "value": v} for k, v in ndc.items()]
    return out


def _th(term: str, year: int, rows: list[tuple[str, str | None, bool]]) -> list[dict[str, object]]:
    return [{"term": term, "year": year, "bib_id": b, "ndc2": n, "counted": c} for b, n, c in rows]


def test_check_stage3_passes_when_mart_and_staged_agree() -> None:
    panel = pl.DataFrame(_mart("t", 2000, 2, 3, {"33": 1, "none": 1}))
    th = pl.DataFrame(_th("t", 2000, [("a", "33", True), ("b", None, True), ("c", "14", False)]))
    q = pl.DataFrame({"term": ["t"], "year": [2000], "api_hits": [3]})
    check_stage3(panel, th, q, terms=("t",), years=(2000, 2000))


@pytest.mark.parametrize(
    ("mart_hits", "mart_api", "ndc", "q_api", "match"),
    [
        (3, 3, {"33": 1, "none": 1}, 3, "hits"),
        (2, 4, {"33": 1, "none": 1}, 3, "api_hits"),
        (2, 3, {"33": 1, "none": 1}, 4, "api_hits"),
        (2, 3, {"33": 2, "none": 1}, 3, "ndc"),
    ],
)
def test_check_stage3_stops_on_any_mismatch(
    mart_hits: int, mart_api: int, ndc: dict[str, int], q_api: int, match: str
) -> None:
    panel = pl.DataFrame(_mart("t", 2000, mart_hits, mart_api, ndc))
    th = pl.DataFrame(_th("t", 2000, [("a", "33", True), ("b", None, True), ("c", "14", False)]))
    q = pl.DataFrame({"term": ["t"], "year": [2000], "api_hits": [q_api]})
    with pytest.raises(ValueError, match=match):
        check_stage3(panel, th, q, terms=("t",), years=(2000, 2000))


def test_issued_outside_counts_distinct_counted_books_issued_outside_the_years() -> None:
    rows = [
        {"bib_id": "a", "issued": "1998", "counted": True},
        {"bib_id": "a", "issued": "1998", "counted": True},  # 同じ書誌は 1 回
        {"bib_id": "b", "issued": "2026-01", "counted": True},
        {"bib_id": "c", "issued": "2010", "counted": True},  # 範囲の中
        {"bib_id": "d", "issued": "1990", "counted": False},  # 数えていない
        {"bib_id": "e", "issued": "", "counted": True},  # 出版年が空は別に数える
    ]
    assert issued_outside(rows, range(2000, 2026)) == 2
