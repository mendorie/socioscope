import math

import pytest

from theme_gengoka_trend.analysis.a20261214_r3_articles import (
    base_hits_to_flip,
    base_perturbations,
    counts_without,
    first_crossing,
    judge_h3,
    multiplier,
    period_mean_rate,
    pooled_rate,
    same_title_extra,
    year_over_year,
)

YEARS = range(2000, 2026)
BASE = (2005, 2014)
RECENT = (2020, 2025)


def flat(v: int) -> dict[int, int]:
    return dict.fromkeys(YEARS, v)


# ---- period_mean_rate / pooled_rate -------------------------------------------------------------


def test_period_mean_rate_is_the_simple_mean_of_yearly_rates() -> None:
    rate = {2005: 1.0, 2006: 3.0, 2007: 8.0}
    assert period_mean_rate(rate, (2005, 2006)) == 2.0


def test_period_mean_rate_refuses_missing_years() -> None:
    with pytest.raises(ValueError, match="lacks"):
        period_mean_rate({2005: 1.0, 2007: 1.0}, (2005, 2007))


def test_pooled_rate_divides_summed_hits_by_summed_totals() -> None:
    hits = {2005: 1, 2006: 3}
    totals = {2005: 100_000, 2006: 300_000}
    # 4 / 400,000 × 10 万 = 1.0（単純平均なら (1.0 + 1.0) / 2 = 1.0。分母が違う例は下）
    assert pooled_rate(hits, totals, (2005, 2006)) == 1.0
    hits2 = {2005: 2, 2006: 0}
    # 単純平均 = (2.0 + 0.0) / 2 = 1.0、合計 ÷ 合計 = 2 / 400,000 × 10 万 = 0.5
    assert pooled_rate(hits2, totals, (2005, 2006)) == 0.5


def test_pooled_rate_refuses_missing_years_and_zero_totals() -> None:
    with pytest.raises(ValueError, match="lacks"):
        pooled_rate({2005: 1}, {2005: 10, 2006: 10}, (2005, 2006))
    with pytest.raises(ValueError, match="total"):
        pooled_rate({2005: 1, 2006: 1}, {2005: 0, 2006: 0}, (2005, 2006))


# ---- multiplier ---------------------------------------------------------------------------------


def test_multiplier_is_recent_mean_rate_over_base_mean_rate() -> None:
    hits = flat(1)
    for y in range(RECENT[0], RECENT[1] + 1):
        hits[y] = 4
    m = multiplier(hits, flat(100_000), base=BASE, recent=RECENT)
    assert m.base_count == 10
    assert m.recent_count == 24
    assert m.base_rate == pytest.approx(1.0)
    assert m.recent_rate == pytest.approx(4.0)
    assert m.ratio == pytest.approx(4.0)


def test_multiplier_uses_rates_so_a_shrinking_denominator_raises_it() -> None:
    tot = flat(100_000)
    for y in range(RECENT[0], RECENT[1] + 1):
        tot[y] = 50_000
    m = multiplier(flat(1), tot, base=BASE, recent=RECENT)
    assert m.ratio == pytest.approx(2.0)


def test_multiplier_pooled_differs_from_the_mean_of_rates() -> None:
    hits = flat(0)
    hits[2005] = 10  # 基準期の 1 年だけ、分母の大きい年
    tot = flat(100_000)
    tot[2005] = 1_000_000
    for y in range(RECENT[0], RECENT[1] + 1):
        hits[y] = 1
    mean = multiplier(hits, tot, base=BASE, recent=RECENT)
    pooled = multiplier(hits, tot, base=BASE, recent=RECENT, pooled=True)
    # 単純平均: 基準期 (1.0 + 0 × 9) / 10 = 0.1、比較期 1.0 → 10 倍
    assert mean.ratio == pytest.approx(10.0)
    # 合計 ÷ 合計: 基準期 10 / 1,900,000 × 10 万 = 0.526…、比較期 1.0 → 1.9 倍
    assert pooled.base_rate == pytest.approx(10 / 1_900_000 * 100_000)
    assert pooled.ratio == pytest.approx(1.9)


def test_multiplier_is_nan_when_the_base_period_is_empty() -> None:
    hits = flat(0)
    hits[2020] = 3
    assert math.isnan(multiplier(hits, flat(100_000), base=BASE, recent=RECENT).ratio)


def test_multiplier_respects_a_shorter_recent_period() -> None:
    hits = flat(1)
    hits[2025] = 100
    m = multiplier(hits, flat(100_000), base=BASE, recent=(2020, 2024))
    assert m.ratio == pytest.approx(1.0)
    assert m.recent_count == 5


# ---- judge_h3 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("book", "art", "label"),
    [
        (3.0, 1.5, "整合"),  # 図書ちょうど 3、記事ちょうど半分 → 整合
        (10.0, 5.0, "整合"),
        (10.0, 0.0, "整合"),
        (10.0, 5.0001, "部分的"),  # 半分をわずかに超える
        (10.0, 9.9999, "部分的"),
        (10.0, 10.0, "不支持"),  # 記事 = 図書 → 不支持
        (10.0, 12.0, "不支持"),
        (2.9999, 0.1, "部分的"),  # 図書が 3 未満なら記事が小さくても整合にならない
        (2.0, 2.0, "不支持"),  # 図書が 3 未満でも、記事 >= 図書なら不支持
        (2.0, 1.0, "部分的"),
    ],
)
def test_judge_h3_boundaries(book: float, art: float, label: str) -> None:
    assert judge_h3(book, art) == label


def test_judge_h3_rounding_does_not_move_the_edges() -> None:
    assert judge_h3(0.1 + 0.2 + 2.7, 1.5) == "整合"  # 3.0000000000000004
    assert judge_h3(3.0, (0.1 + 0.2) * 5) == "整合"  # 1.5000000000000002


def test_judge_h3_is_unknown_for_nan() -> None:
    assert judge_h3(math.nan, 1.0) == "判定不能"
    assert judge_h3(5.0, math.nan) == "判定不能"


# ---- sensitivity of the book multiplier ---------------------------------------------------------


def test_base_perturbations_move_one_base_year_by_delta() -> None:
    hits = flat(0)
    hits[2005] = 1
    for y in range(RECENT[0], RECENT[1] + 1):
        hits[y] = 1
    out = base_perturbations(hits, flat(100_000), base=BASE, recent=RECENT, delta=1)
    assert sorted(out) == list(range(BASE[0], BASE[1] + 1))
    # 基準期 1 件 → 2 件: 基準の平均 0.1 → 0.2、倍率 10 → 5
    assert out[2005].ratio == pytest.approx(5.0)
    assert out[2010].ratio == pytest.approx(5.0)


def test_base_perturbations_skip_years_that_would_go_negative() -> None:
    hits = flat(0)
    hits[2005] = 2
    hits[2020] = 1
    out = base_perturbations(hits, flat(100_000), base=BASE, recent=RECENT, delta=-1)
    assert sorted(out) == [2005]
    assert out[2005].base_count == 1


def test_base_hits_to_flip_counts_added_base_books_until_the_judgement_changes() -> None:
    # 図書: 基準期 1 件（平均 0.1）、比較期 毎年 1 件（1.0）→ 倍率 10。記事の倍率 2 → 整合。
    hits = flat(0)
    hits[2005] = 1
    for y in range(RECENT[0], RECENT[1] + 1):
        hits[y] = 1
    # 基準期に k 件足すと倍率 = 10 / (1 + k)。半分 = 5 / (1 + k) <= 2 が崩れるのは
    # 5 / (1 + k) < 2 → k >= 2（k = 2 で倍率 3.33、半分 1.67 < 2 → 部分的）
    assert base_hits_to_flip(hits, flat(100_000), 2.0, base=BASE, recent=RECENT) == 2


def test_base_hits_to_flip_is_none_when_nothing_changes_within_the_limit() -> None:
    hits = flat(1)
    for y in range(RECENT[0], RECENT[1] + 1):
        hits[y] = 1
    # 倍率 1、記事 5 → 不支持。基準期を足すほど図書の倍率は下がり、不支持のまま
    assert base_hits_to_flip(hits, flat(100_000), 5.0, base=BASE, recent=RECENT, limit=50) is None


# ---- year_over_year -----------------------------------------------------------------------------


def test_year_over_year_is_the_relative_change_from_the_previous_year() -> None:
    out = year_over_year({2000: 100, 2001: 110, 2002: 99})
    assert list(out) == [2001, 2002]
    assert out[2001] == pytest.approx(0.10)
    assert out[2002] == pytest.approx(-0.10)


def test_year_over_year_refuses_gaps() -> None:
    with pytest.raises(ValueError, match="consecutive"):
        year_over_year({2000: 1, 2002: 1})


# ---- same_title_extra ---------------------------------------------------------------------------


def test_same_title_extra_counts_rows_beyond_the_first_with_the_same_title_in_a_year() -> None:
    rows = [
        {"year": 2002, "title": "A", "counted": True},
        {"year": 2002, "title": "A", "counted": True},
        {"year": 2002, "title": "A", "counted": True},
        {"year": 2002, "title": "B", "counted": True},
        {"year": 2003, "title": "A", "counted": True},  # 別の年なので数えない
        {"year": 2003, "title": "C", "counted": True},
        {"year": 2003, "title": "C", "counted": False},  # 数えない行は対象外
    ]
    assert same_title_extra(rows) == {2002: 2}


# ---- first_crossing -----------------------------------------------------------------------------


def test_first_crossing_is_the_first_year_after_the_cutoff_at_or_above_the_multiple() -> None:
    rate = {2014: 9.0, 2015: 1.0, 2016: 2.0, 2017: 1.0, 2018: 3.0}
    # 基準の平均 1.0。2014 は after=2014 なので見ない。以後の持続は問わない
    assert first_crossing(rate, 1.0, 2.0, after=2014) == 2016
    assert first_crossing(rate, 1.0, 3.0, after=2014) == 2018
    assert first_crossing(rate, 1.0, 4.0, after=2014) is None


def test_first_crossing_rounding_does_not_move_the_edge() -> None:
    assert first_crossing({2015: 0.1 + 0.2}, 0.1, 3.0, after=2014) == 2015


def test_first_crossing_respects_end() -> None:
    assert first_crossing({2024: 1.0, 2025: 9.0}, 1.0, 3.0, after=2014, end=2024) is None


# ---- counts_without -----------------------------------------------------------------------------


def test_counts_without_drops_counted_rows_whose_title_contains_a_pattern() -> None:
    rows = [
        {"year": 2025, "title": "連載X(1)", "counted": True},
        {"year": 2025, "title": "連載X(2)", "counted": True},
        {"year": 2025, "title": "ほか", "counted": True},
        {"year": 2025, "title": "連載X(3)", "counted": False},
        {"year": 2024, "title": "連載Y", "counted": True},
    ]
    assert counts_without(rows, ("連載X", "連載Y"), years=range(2023, 2026)) == {
        2023: 0,
        2024: 0,
        2025: 1,
    }
    assert counts_without(rows, (), years=range(2024, 2026)) == {2024: 1, 2025: 3}
