import math

import polars as pl
import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import Peak
from theme_gengoka_trend.analysis.a20261220_r9_clarity import (
    ALL_TERMS,
    GROUP_OF,
    TermRow,
    check_stage4,
    class_share,
    count_shift,
    digit_excluded,
    distinct_counted,
    examples,
    first_year_counts,
    first_year_with,
    heat_order,
    multi_year_bibs,
    near_peak_years,
    pred_appears,
    pred_rises,
    pred_settled,
    sample_key,
    term_rows,
    titles_with_any,
)


def pk(max_year: int, max_rate: float = 1.0) -> Peak:
    return Peak(ratio=0.5, max_year=max_year, max_rate=max_rate, recent_mean=0.5)


def test_all_terms_are_the_target_and_the_eighteen_stage4_terms() -> None:
    assert len(ALL_TERMS) == 19
    assert len(set(ALL_TERMS)) == 19
    assert ALL_TERMS[0] == "言語化"
    assert GROUP_OF["言語化"] == "target"
    assert GROUP_OF["図解"] == "tsutaeru"
    assert GROUP_OF["余白"] == "taikou"
    assert GROUP_OF["タイパ"] == "mitei"


# ---- term-level rows ---------------------------------------------------------------------------


def _v(
    variant: str,
    year: int,
    bib: str,
    *,
    term: str = "わかりやすい",
    counted: bool = True,
    in_title: bool | None = None,
    title: str = "t",
    ndc2: str | None = "33",
    corpus: str = "books",
) -> dict[str, object]:
    return {
        "corpus": corpus,
        "term": term,
        "variant": variant,
        "year": year,
        "bib_id": bib,
        "title": title,
        "ndc2": ndc2,
        "in_title": counted if in_title is None else in_title,
        "counted": counted,
    }


def test_term_rows_merges_variants_of_the_same_year_and_book() -> None:
    rows = [
        _v("分かりやすい", 2020, "a"),
        _v("わかりやすい", 2020, "a"),
        _v("解りやすい", 2020, "b", counted=False),
        _v("わかりやすい", 2021, "a"),  # 別の年は別の行
    ]
    out = term_rows(rows)
    assert [(r.year, r.bib_id) for r in out] == [(2020, "a"), (2020, "b"), (2021, "a")]
    a = out[0]
    assert a.counted
    # 表記は設計書の順に並ぶ
    assert a.variants == ("わかりやすい", "分かりやすい")
    assert a.counted_variants == ("わかりやすい", "分かりやすい")
    assert not out[1].counted
    assert out[1].counted_variants == ()


def test_term_rows_counts_a_book_when_any_variant_counts() -> None:
    rows = [
        _v("1分で", 2020, "a", term="1分で", counted=False, in_title=False),
        _v("一分で", 2020, "a", term="1分で", counted=True),
    ]
    (r,) = term_rows(rows)
    assert r.counted
    assert r.in_title


@pytest.mark.parametrize(
    "other",
    [
        {"title": "違う題名"},
        {"ndc2": "14"},
    ],
)
def test_term_rows_stops_when_variant_rows_disagree(other: dict[str, object]) -> None:
    rows = [_v("わかりやすい", 2020, "a"), {**_v("分かりやすい", 2020, "a"), **other}]
    with pytest.raises(ValueError, match="disagree"):
        term_rows(rows)


def test_term_rows_stops_on_the_same_variant_twice() -> None:
    with pytest.raises(ValueError, match="twice"):
        term_rows([_v("わかりやすい", 2020, "a"), _v("わかりやすい", 2020, "a")])


# ---- counting versions ---------------------------------------------------------------------------


ROWS = [
    {"bib_id": "a", "year": 2003, "counted": True},
    {"bib_id": "a", "year": 2001, "counted": True},  # 最初の年は 2001
    {"bib_id": "a", "year": 2002, "counted": True},
    {"bib_id": "b", "year": 2002, "counted": True},
    {"bib_id": "c", "year": 2000, "counted": False},  # 数えない
]


def test_first_year_counts_counts_each_book_once_at_its_earliest_search_year() -> None:
    assert first_year_counts(ROWS, range(2000, 2004)) == {2000: 0, 2001: 1, 2002: 1, 2003: 0}


def test_distinct_and_multi_year_books() -> None:
    assert distinct_counted(ROWS) == 2
    assert multi_year_bibs(ROWS) == 1


def test_count_shift_lists_every_reason() -> None:
    same = count_shift(pk(2010), pk(2010), pk(2010), pk(2010), 2.0, 2.2)
    assert same == []
    why = count_shift(pk(2010), pk(2020), pk(2010), pk(2024), 1.1, 0.7)
    assert why[0] == "最大の年 2010 → 2020"
    assert why[1] == "2024 年までの最大の年 2010 → 2024"
    assert why[2].startswith("倍率が 1 をまたぐ")
    assert why[3].startswith("倍率の比 0.636")
    assert count_shift(pk(1), pk(1), pk(1), pk(1), 2.0, 2.6) == ["倍率の比 1.300"]
    assert count_shift(pk(1), pk(1), pk(1), pk(1), 2.0, 1.6) == []  # 0.8 ちょうどは変わらない
    assert count_shift(pk(1), pk(1), pk(1), pk(1), math.nan, math.nan) == []
    assert count_shift(pk(1), pk(1), pk(1), pk(1), math.nan, 1.0) == ["倍率の有無が変わる"]


def test_near_peak_years_uses_ninety_percent_of_the_peak() -> None:
    rate = {2000: 10.0, 2001: 9.0, 2002: 8.999}
    assert near_peak_years(rate, pk(2000, 10.0)) == [2000, 2001]


def test_first_year_with_returns_none_when_all_zero() -> None:
    assert first_year_with({2000: 0, 2001: 2, 2002: 1}) == 2001
    assert first_year_with({2000: 0}) is None


# ---- designer's expectations ---------------------------------------------------------------------


def test_prediction_wordings() -> None:
    assert pred_settled(2019) == "予想どおり"
    assert pred_settled(2020) == "違った"
    assert pred_appears(None) == "現れない"
    assert pred_appears(2020) == "予想どおり"
    assert pred_appears(2015) == "違った"
    assert pred_rises(None) == "違った（離陸年なし）"
    assert pred_rises(2018) == "予想どおり"
    assert pred_rises(2022) == "予想どおり"
    assert pred_rises(2023) == "違った"


# ---- mix and examples ----------------------------------------------------------------------------


def test_class_share_ignores_unclassified_rows() -> None:
    counts = {"14": 2, "37": 1, "91": 3, "none": 10}
    assert class_share(counts, frozenset({"14", "37"})) == (3, 6)
    assert class_share({"none": 1}, frozenset({"14"})) == (0, 0)


def _tr(term: str, year: int, bib: str, counted: bool = True, in_title: bool = True) -> TermRow:
    return TermRow("books", term, year, bib, f"title {bib}", None, in_title, counted, (), ())


def test_examples_are_distinct_counted_books_in_hash_order_and_in_period() -> None:
    rows = [_tr("x", 2005, b) for b in "abcdef"] + [
        _tr("x", 2024, "a"),  # 同じ書誌は 1 回（早い年）
        _tr("x", 2024, "z", counted=False),
        _tr("y", 2024, "q"),
    ]
    ex = examples(rows, "x", 3)
    want = sorted("abcdef", key=lambda b: sample_key("x", b))[:3]
    assert [r.bib_id for r in ex] == want
    assert all(r.year == 2005 for r in ex)
    assert [r.bib_id for r in examples(rows, "x", 5, (2023, 2025))] == ["a"]
    assert examples(rows, "x", 3) == examples(list(reversed(rows)), "x", 3)


def test_digit_excluded_counts_rows_with_the_variant_in_title_but_not_counted() -> None:
    rows = [
        _tr("1分で", 2020, "a", counted=False),  # 「11分で」
        _tr("1分で", 2021, "a", counted=False),
        _tr("1分で", 2021, "b", counted=False, in_title=False),  # 題名に無い
        _tr("1分で", 2021, "c"),
    ]
    assert digit_excluded(rows, "1分で") == (2, 1)


def test_heat_order_starts_with_the_target_and_sorts_each_side_by_peak() -> None:
    peaks = {t: pk(2010) for t in ALL_TERMS}
    peaks["余白"] = pk(2001)
    order = heat_order(peaks)
    assert order[0] == "言語化"
    assert len(order) == 19
    taikou = [t for t in order if GROUP_OF[t] == "taikou"]
    assert taikou[0] == "余白"
    groups = [GROUP_OF[t] for t in order]
    assert groups == sorted(groups, key=["target", "tsutaeru", "taikou", "mitei"].index)


# ---- reconciliation ------------------------------------------------------------------------------


def _q(term: str, variant: str, year: int, api: int, it: int, c: int) -> dict[str, object]:
    return {
        "corpus": "books",
        "term": term,
        "variant": variant,
        "year": year,
        "api_hits": api,
        "in_title": it,
        "counted": c,
    }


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


T = "モヤモヤ"


def _th() -> pl.DataFrame:
    return pl.DataFrame(
        [
            _v("モヤモヤ", 2000, "a", term=T),
            _v("もやもや", 2000, "a", term=T),  # 同じ書誌は語の単位で 1 回
            _v("もやもや", 2000, "b", term=T, ndc2=None),
            _v("もやもや", 2000, "c", term=T, counted=False, in_title=False),
        ]
    )


def _qs(api_kata: int = 1, api_hira: int = 3) -> pl.DataFrame:
    return pl.DataFrame(
        [_q(T, "モヤモヤ", 2000, api_kata, 1, 1), _q(T, "もやもや", 2000, api_hira, 2, 2)]
    )


def test_check_stage4_passes_when_mart_and_staged_agree() -> None:
    panel = pl.DataFrame(_mart(T, 2000, 2, 3, {"33": 1, "none": 1}))
    check_stage4(panel, _th(), _qs(), years=(2000, 2000))


@pytest.mark.parametrize(
    ("hits", "api", "ndc", "q_hira", "match"),
    [
        (3, 3, {"33": 1, "none": 1}, 3, "hits"),
        (2, 4, {"33": 1, "none": 1}, 3, "api_hits"),
        (2, 3, {"33": 2, "none": 1}, 3, "ndc"),
        (2, 3, {"33": 1, "none": 1}, 4, "queries"),
    ],
)
def test_check_stage4_stops_on_any_mismatch(
    hits: int, api: int, ndc: dict[str, int], q_hira: int, match: str
) -> None:
    panel = pl.DataFrame(_mart(T, 2000, hits, api, ndc))
    with pytest.raises(ValueError, match=match):
        check_stage4(panel, _th(), _qs(api_hira=q_hira), years=(2000, 2000))


def test_check_stage4_stops_on_duplicated_rows_and_missing_variant_years() -> None:
    panel = pl.DataFrame(_mart(T, 2000, 2, 3, {"33": 1, "none": 1}))
    th = pl.concat([_th(), _th().head(1)])
    with pytest.raises(ValueError, match="duplicated"):
        check_stage4(panel, th, _qs(), years=(2000, 2000))
    q = _qs().filter(pl.col("variant") == "もやもや")
    th1 = _th().filter(pl.col("variant") == "もやもや")
    with pytest.raises(ValueError, match="lack years"):
        check_stage4(panel, th1, q, years=(2000, 2000))


def test_check_stage4_skips_the_shared_stage2_term_in_the_mart() -> None:
    th = pl.DataFrame([_v("伝え方", 2000, "a", term="伝え方")])
    q = pl.DataFrame([_q("伝え方", "伝え方", 2000, 1, 1, 1)])
    check_stage4(pl.DataFrame(_mart("x", 2000, 0, 0, {})), th, q, years=(2000, 2000))


def test_titles_with_any_counts_counted_rows_with_any_substring_in_the_period() -> None:
    rows = [
        {"year": 2005, "title": "歴史を問い直す", "counted": True},
        {"year": 2005, "title": "問いかけて問い直す", "counted": True},  # 1 行は 1 回
        {"year": 2024, "title": "問い直す", "counted": True},
        {"year": 2005, "title": "問い直す", "counted": False},
        {"year": 2005, "title": "問いの本", "counted": True},
    ]
    assert titles_with_any(rows, ("問い直", "問いかけ")) == 3
    assert titles_with_any(rows, ("問い直", "問いかけ"), (2005, 2014)) == 2
