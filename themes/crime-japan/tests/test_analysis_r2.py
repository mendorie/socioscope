import math

import polars as pl
import pytest

from theme_crime_japan.analysis.a20261129_r2_foreign import (
    add,
    annual,
    judge_h3,
    last_year_above,
    per_resident,
    ratio_between,
    shares,
    staged_latest,
)


def _panel(rows: list[tuple[int, str, str, str, float, str]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema=["year", "category", "group", "metric", "value", "source"],
        orient="row",
    ).with_columns(unit=pl.lit("national"))


def test_judge_h3_thresholds() -> None:
    # H3: <= 0.9 整合, >= 1.1 不支持, 間は横ばい（両端とも境界値を含む）
    assert judge_h3(0.9) == "整合"
    assert judge_h3(0.3 * 3) == "整合"  # 0.8999999999999999
    assert judge_h3(0.54) == "整合"
    assert judge_h3(0.9001) == "横ばい"
    assert judge_h3(1.0) == "横ばい"
    assert judge_h3(1.0999) == "横ばい"
    assert judge_h3(1.1) == "不支持"
    assert judge_h3(0.55 * 2) == "不支持"  # 1.1000000000000001
    assert judge_h3(1.1 * 1.0) == "不支持"
    assert judge_h3(math.nan) == "判定不能"


def test_rate_ratio_is_numerator_ratio_over_denominator_ratio() -> None:
    years = (2012, 2025)
    num = {2012: 1_000.0, 2025: 1_100.0}
    den = {2012: 2_000_000.0, 2025: 4_000_000.0}
    rate = per_resident(num, den, years)
    assert rate == {2012: 50.0, 2025: 27.5}
    r = ratio_between(rate, 2012, 2025)
    assert r == pytest.approx(1.1 / 2.0)
    assert judge_h3(r) == "整合"


def test_per_resident_stops_on_a_missing_year_or_zero_denominator() -> None:
    years = (2012, 2013, 2014)
    num = {2012: 1.0, 2013: 1.0, 2014: 1.0}
    with pytest.raises(ValueError, match=r"denominator: missing years \[2013\]"):
        per_resident(num, {2012: 10.0, 2014: 10.0}, years)
    with pytest.raises(ValueError, match=r"numerator: missing years \[2014\]"):
        per_resident({2012: 1.0, 2013: 1.0}, {y: 10.0 for y in years}, years)
    with pytest.raises(ValueError, match="positive"):
        per_resident(num, {2012: 10.0, 2013: 0.0, 2014: 10.0}, years)


def test_ratio_between_stops_instead_of_returning_nan() -> None:
    with pytest.raises(ValueError, match="missing"):
        ratio_between({2012: 1.0}, 2012, 2025)
    assert ratio_between({2012: 2.0, 2025: 3.0}, 2012, 2025) == 1.5


def test_annual_selects_one_series_and_stops_on_gaps_and_duplicates() -> None:
    rows = [
        (2012, "penal_code", "foreign_rainichi", "arrested_persons", 5.0, "npa"),
        (2013, "penal_code", "foreign_rainichi", "arrested_persons", 6.0, "npa"),
        (2012, "penal_code", "foreign_other", "arrested_persons", 7.0, "npa"),
        (2012, "all", "foreign_resident", "population", 100.0, "zairyu"),
    ]
    kw = {"category": "penal_code", "group": "foreign_rainichi", "metric": "arrested_persons"}
    p = _panel(rows)
    assert annual(p, source="npa", years=(2012, 2013), **kw) == {2012: 5.0, 2013: 6.0}
    # 範囲外の年は返さない
    assert annual(p, source="npa", years=(2013,), **kw) == {2013: 6.0}
    with pytest.raises(ValueError, match=r"missing years \[2014\]"):
        annual(p, source="npa", years=(2012, 2013, 2014), **kw)
    with pytest.raises(ValueError, match="missing"):
        annual(p, source="other", years=(2012,), **kw)
    dup = _panel([*rows, (2013, "penal_code", "foreign_rainichi", "arrested_persons", 6.0, "npa")])
    with pytest.raises(ValueError, match="duplicate"):
        annual(dup, source="npa", years=(2012, 2013), **kw)


def test_add_requires_every_year_in_both_series() -> None:
    assert add({1: 1.0, 2: 2.0}, {1: 10.0, 2: 20.0}, (1, 2)) == {1: 11.0, 2: 22.0}
    with pytest.raises(ValueError, match="missing"):
        add({1: 1.0}, {1: 10.0, 2: 20.0}, (1, 2))


def test_shares_checks_the_part_is_within_the_total() -> None:
    assert shares({1: 5.0}, {1: 200.0}, (1,)) == {1: 0.025}
    with pytest.raises(ValueError, match="part <= total"):
        shares({1: 300.0}, {1: 200.0}, (1,))
    with pytest.raises(ValueError, match="missing"):
        shares({1: 5.0}, {2: 200.0}, (1,))


def test_last_year_above_finds_the_nearest_earlier_higher_year() -> None:
    s = {2004: 9.0, 2007: 7.5, 2008: 7.1, 2012: 5.4, 2025: 7.3}
    assert last_year_above(s, 2025) == 2007
    assert last_year_above({2012: 5.0, 2025: 7.0}, 2025) is None


def test_staged_latest_keeps_the_newest_edition_for_each_year() -> None:
    df = pl.DataFrame(
        [(2010, "H23", 1), (2010, "H30", 2), (2016, "H30", 3), (2016, "R07", 4)],
        schema=["year", "edition", "arrested_persons"],
        orient="row",
    )
    out = staged_latest(df)
    assert sorted(out.select("year", "edition").rows()) == [(2010, "H30"), (2016, "R07")]
