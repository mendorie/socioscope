import math

import polars as pl
import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import Peak
from theme_gengoka_trend.analysis.a20261228_r11_why import (
    ALREADY_SEEN,
    CANDIDATE_OF,
    SHOWN,
    STAT_NOTES,
    WORK_WORDS,
    already_falling,
    check_reference,
    first_run,
    group_books,
    label,
    onset,
    overlap_rows,
    period_means,
    position,
    title_has,
    within,
)
from theme_gengoka_trend.ndl import STAGE6_TERMS
from theme_gengoka_trend.public_stats import SERIES_IDS

YEARS = range(2000, 2026)
TOTAL = dict.fromkeys(YEARS, 100_000)


def _s(**kw: int) -> dict[int, int]:
    return {y: kw.get(f"y{y}", 0) for y in YEARS}


def test_terms_follow_the_design() -> None:
    assert set(CANDIDATE_OF) == set(STAGE6_TERMS)
    assert SHOWN[0] == "言語化"
    assert len(set(SHOWN)) == 19  # 言語化 + 16 語 + タイパ・自己肯定感
    assert set(STAGE6_TERMS) > ALREADY_SEEN


# ---- (b) 年 5 冊以上が 3 年続いた最初の年 --------------------------------------------------------


def test_first_run_is_the_first_year_of_three_in_a_row() -> None:
    s = _s(y2010=5, y2011=5, y2013=5, y2014=9, y2015=5)
    assert first_run(s, end=2025) == 2013  # 2010〜2011 は 2 年だけ


def test_first_run_may_fall_later_and_needs_three_observed_years() -> None:
    assert first_run(_s(y2023=5, y2024=5, y2025=5), end=2025) == 2023
    assert first_run(_s(y2023=5, y2024=5, y2025=5), end=2024) is None
    assert first_run(_s(y2024=50, y2025=50), end=2025) is None
    assert first_run(_s(y2010=4, y2011=5, y2012=5), end=2025) is None


# ---- 区分 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("year", "want"),
    [
        (2000, "先行"),
        (2020, "先行"),
        (2021, "直前"),
        (2022, "直前"),
        (2023, "同時か後"),
        (2025, "同時か後"),
        (None, None),
    ],
)
def test_position(year: int | None, want: str | None) -> None:
    assert position(year) == want


def test_label_shows_both_rules_when_they_differ() -> None:
    assert label(2018, 2019) == "先行"
    assert label(2022, 2018) == "(a) 直前／(b) 先行"
    assert label(None, 2018) == "(b) 先行（(a) なし）"
    assert label(2021, None) == "(a) 直前（(b) なし）"
    assert label(None, None) == "立ち上がりなし"


def test_label_marks_left_censoring() -> None:
    assert label(None, 2000) == "(b) 先行［左側の打ち切り］（(a) なし）"
    assert label(2019, 2000) == "(a) 先行／(b) 先行［左側の打ち切り］"


def test_already_falling_needs_old_peak_and_low_ratio() -> None:
    assert already_falling(Peak(0.6, 2019, 1.0, 0.6))
    assert not already_falling(Peak(0.61, 2019, 1.0, 0.61))
    assert not already_falling(Peak(0.1, 2020, 1.0, 0.1))
    assert not already_falling(Peak(math.nan, 2000, 0.0, 0.0))


def test_onset_uses_r1_rule_for_a_and_run_for_b() -> None:
    # 基準期 10 冊以上 → 比率 3 倍。最後の年に下がると (a) は決まらないが (b) は残る
    s = {y: (2 if y < 2016 else 8) for y in YEARS}
    o = onset(s, TOTAL, end=2025)
    assert (o.a.year, o.a.rule, o.b) == (2016, "ratio", 2016)
    o2 = onset({**s, 2025: 2}, TOTAL, end=2025)
    assert (o2.a.year, o2.b) == (None, 2016)
    # 基準期 10 冊未満 → 年 5 冊
    o3 = onset(_s(y2023=6, y2024=6, y2025=6), TOTAL, end=2025)
    assert (o3.a.year, o3.a.rule, o3.b) == (2023, "count", 2023)


def test_within() -> None:
    assert within(2018, (2018, 2021)) == "予想どおり"
    assert within(2022, (2018, 2021)) == "違った"
    assert within(None, (2018, 2021)) == "違った（年が決まらない）"


# ---- 言語化の題名との重なり ----------------------------------------------------------------------


def test_title_has_folds_only_ascii_variants() -> None:
    assert title_has("ＳＮＳで伝える言語化", "SNS")
    assert title_has("chatgptと言語化", "生成AI")
    assert title_has("リモートワークの言語化", "テレワーク")
    assert not title_has("推薦の言語化", "推し")


def test_overlap_rows_counts_counted_titles_only() -> None:
    rows = [
        {"year": 2020, "bib_id": "a", "title": "推しの言語化", "counted": True},
        {"year": 2021, "bib_id": "a", "title": "推しの言語化", "counted": True},
        {"year": 2024, "bib_id": "b", "title": "推しの多言語化", "counted": False},
        {"year": 2024, "bib_id": "c", "title": "言語化", "counted": True},
    ]
    assert [(r["year"], r["bib_id"]) for r in overlap_rows(rows, "推し")] == [
        (2020, "a"),
        (2021, "a"),
    ]


# ---- 参考の語「1 on 1」 --------------------------------------------------------------------------


@pytest.mark.parametrize("value", [1, 2])
def test_check_reference_compares_available_years_only(value: int) -> None:
    key = {"corpus": "books", "term": "1 on 1", "variant": "1 on 1", "year": 2017}
    row = {**key, "bib_id": "a", "ndc2": "33"}
    th = pl.DataFrame(
        [
            {**row, "in_title": True, "counted": True},
            {**row, "bib_id": "b", "in_title": False, "counted": False},
        ]
    )
    q = pl.DataFrame([{**key, "api_hits": 2, "in_title": 1, "counted": 1}])
    base = {"year": 2017, "month": 0, "corpus": "books", "term": "1 on 1"}
    panel = pl.DataFrame(
        [
            {**base, "segment": "all", "metric": "hits", "value": value},
            {**base, "segment": "all", "metric": "api_hits", "value": 2},
            {**base, "segment": "ndc:33", "metric": "hits", "value": value},
        ]
    )
    if value == 1:
        assert check_reference(panel, th, q) == {2017: 1}
    else:
        with pytest.raises(ValueError, match="hits"):
            check_reference(panel, th, q)


# ---- 値を見た後に足した計算 ----------------------------------------------------------------------


def test_period_means_average_the_yearly_rates() -> None:
    rate = {y: (1.0 if y < 2005 else 3.0) for y in YEARS}
    assert period_means(rate, ((2000, 2004), (2004, 2005))) == [1.0, 2.0]


def test_group_books_counts_distinct_counted_books_in_the_period() -> None:
    rows = [
        {"year": 2004, "bib_id": "a", "title": "仕事の言語化", "counted": True},
        {"year": 2005, "bib_id": "a", "title": "仕事の言語化", "counted": True},
        {"year": 2023, "bib_id": "b", "title": "営業と経営の言語化", "counted": True},
        {"year": 2023, "bib_id": "c", "title": "仕事の多言語化", "counted": False},
        {"year": 2024, "bib_id": "d", "title": "言語化", "counted": True},
    ]
    assert group_books(rows, WORK_WORDS, (2000, 2022)) == (1, 1)
    assert group_books(rows, WORK_WORDS, (2023, 2025)) == (1, 2)


def test_every_series_has_a_note_on_its_breaks() -> None:
    assert set(STAT_NOTES) == set(SERIES_IDS)
