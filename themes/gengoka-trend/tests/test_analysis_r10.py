import math

import polars as pl
import pytest

from theme_gengoka_trend.analysis.a20261220_r9_clarity import check_stage4
from theme_gengoka_trend.analysis.a20261227_r10_doubt import (
    ALL_TERMS,
    DOUBT_STRINGS,
    LIT_MANGA,
    RULE_TERMS,
    drop_classes,
    few_mark,
    matched_strings,
    pred_few,
    pred_flat,
    pred_majority,
    pred_more,
    repeated_titles,
    rule_hits,
    said,
    string_counts,
    year_counts,
)
from theme_gengoka_trend.ndl import STAGE5_VARIANTS


def _r(
    year: int, bib: str, *, title: str = "t", ndc2: str | None = "33", counted: bool = True
) -> dict[str, object]:
    return {"year": year, "bib_id": bib, "title": title, "ndc2": ndc2, "counted": counted}


def test_terms_follow_the_design() -> None:
    assert ALL_TERMS[0] == "言語化"
    assert len(set(ALL_TERMS)) == 9
    assert len(set(RULE_TERMS)) == 8
    assert len(DOUBT_STRINGS) == 9


# ---- 除いた版 ------------------------------------------------------------------------------------


def test_drop_classes_removes_literature_manga_and_optionally_unclassified() -> None:
    rows = [
        _r(2020, "a", ndc2="90"),
        _r(2020, "b", ndc2="99"),
        _r(2020, "c", ndc2="72"),
        _r(2020, "d", ndc2=None),
        _r(2020, "e", ndc2=""),
        _r(2020, "f", ndc2="89"),
        _r(2020, "g", ndc2="71"),
    ]
    assert [r["bib_id"] for r in drop_classes(rows, LIT_MANGA, drop_none=True)] == ["f", "g"]
    kept = [r["bib_id"] for r in drop_classes(rows, LIT_MANGA, drop_none=False)]
    assert kept == ["d", "e", "f", "g"]


def test_year_counts_counts_a_book_once_a_year_and_fills_zero() -> None:
    rows = [_r(2020, "a"), _r(2020, "a"), _r(2021, "a"), _r(2021, "b", counted=False)]
    assert year_counts(rows, range(2019, 2022)) == {2019: 0, 2020: 1, 2021: 1}


# ---- 題名の規則 ----------------------------------------------------------------------------------


def test_matched_strings_is_plain_substring_match() -> None:
    assert matched_strings("わかりやすさの罪") == ("罪",)
    # 立場を判定しない: 「疑問」「罪悪感」も拾う
    assert matched_strings("疑問がわかりやすい罪悪感の本") == ("罪", "疑")
    assert matched_strings("やめられない") == ()
    assert matched_strings("わかりやすい入門") == ()


def test_rule_hits_uses_counted_rows_once_a_year_in_order() -> None:
    rows = [
        _r(2021, "b", title="時短の罠"),
        _r(2020, "a", title="要約の弊害"),
        _r(2020, "a", title="要約の弊害"),
        _r(2021, "a", title="要約の弊害"),
        _r(2020, "c", title="罪", counted=False),
        _r(2020, "d", title="入門"),
    ]
    got = [(r["year"], r["bib_id"]) for r in rule_hits(rows)]
    assert got == [(2020, "a"), (2021, "a"), (2021, "b")]


def test_string_counts_counts_a_title_under_each_string() -> None:
    c = string_counts([_r(2020, "a", title="罠と罪"), _r(2020, "b", title="罪")])
    assert (c["罠"], c["罪"], c["呪"]) == (1, 2, 0)
    assert tuple(c) == DOUBT_STRINGS


def test_repeated_titles_lists_years_of_same_title_with_different_ids() -> None:
    rows = [
        _r(2024, "b", title="罪"),
        _r(2020, "a", title="罪"),
        _r(2021, "c", title="罠"),
        _r(2022, "c", title="罠"),  # 同じ書誌は繰り返しに数えない
    ]
    assert repeated_titles(rows) == [[2020, 2024]]


def test_few_mark_uses_the_same_threshold_as_the_tables() -> None:
    assert few_mark(4) == "［少］"
    assert few_mark(5) == ""


# ---- 予想との照合 --------------------------------------------------------------------------------


def test_prediction_rules() -> None:
    assert said(True) == "予想どおり"
    assert said(False) == "違った"
    assert pred_few({2000: 0, 2001: 5})
    assert not pred_few({2000: 6})
    flat = dict.fromkeys(range(2000, 2026), 1.0)
    assert not pred_more(flat)
    assert pred_more({**flat, 2025: 2.0})
    assert not pred_more({**flat, 2025: 2.0}, (2020, 2024))
    assert pred_majority(6, 10)
    assert not pred_majority(5, 10)
    assert not pred_majority(0, 0)


def test_pred_flat_includes_the_band_edges_and_rejects_nan() -> None:
    assert pred_flat(1.5)
    assert pred_flat(2 / 3)
    assert not pred_flat(1.51)
    assert not pred_flat(0.66)
    assert not pred_flat(math.nan)


# ---- 第 5 段の表の照合 ---------------------------------------------------------------------------


@pytest.mark.parametrize("hits", [1, 2])
def test_check_works_with_stage5_variants(hits: int) -> None:
    term, year = "聞く力", 2012
    th = pl.DataFrame(
        [
            {
                "corpus": "books",
                "term": term,
                "variant": v,
                "in_title": True,
                **_r(year, "a"),
            }
            for v in STAGE5_VARIANTS[term]
        ]
    )
    q = pl.DataFrame(
        [
            {
                "corpus": "books",
                "term": term,
                "variant": v,
                "year": year,
                "api_hits": 1,
                "in_title": 1,
                "counted": 1,
            }
            for v in STAGE5_VARIANTS[term]
        ]
    )
    base = {"year": year, "month": 0, "corpus": "books", "term": term}
    panel = pl.DataFrame(
        [
            {**base, "segment": "all", "metric": "hits", "value": hits},
            {**base, "segment": "all", "metric": "api_hits", "value": 1},
            {**base, "segment": "ndc:33", "metric": "hits", "value": hits},
        ]
    )

    def run() -> None:
        check_stage4(panel, th, q, skip_terms=(), years=(year, year), variants=STAGE5_VARIANTS)

    if hits == 1:  # 2 つの表記に出る同じ書誌は 1 冊
        run()
    else:
        with pytest.raises(ValueError, match="hits"):
            run()
