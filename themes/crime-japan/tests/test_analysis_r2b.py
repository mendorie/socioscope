import pytest

from theme_crime_japan import nyukan
from theme_crime_japan.analysis.a20261129_r2_foreign import per_resident
from theme_crime_japan.analysis.a20261129_r2b_short_stay import (
    BIN_UPPER,
    VARIANTS,
    adjusted_rate,
    annual_mean,
    annual_means,
    bin_days,
    days_in_year,
    person_days,
)


def _rows(year: int, counts: dict[str, int]) -> list[dict[str, object]]:
    full = {b: counts.get(b, 0) for b in nyukan.BINS}
    total = sum(full.values())
    return [
        {"year": year, "bin": b, "departures": n, "total": total, "source": nyukan.SOURCE}
        for b, n in full.items()
    ]


def test_bin_days_follow_the_design_table() -> None:
    # 上限は設計書の表のとおり。下限 = 前の階級の上限 + 1（最初は 1 日）、中点 = (下限 + 上限) / 2
    assert bin_days("le_5d") == (1.0, 3.0, 5.0)
    assert bin_days("le_10d") == (6.0, 8.0, 10.0)
    assert bin_days("le_1m") == (21.0, 26.0, 31.0)
    assert bin_days("le_3m") == (63.0, 77.5, 92.0)
    assert bin_days("le_6m") == (93.0, 138.0, 183.0)
    assert bin_days("le_1y") == (184.0, 274.5, 365.0)
    assert bin_days("le_10y") == (1827.0, 2739.5, 3652.0)
    # 10 年を超える: 下限 3,653 日を 3 通りとも
    assert bin_days("gt_10y") == (3653.0, 3653.0, 3653.0)
    assert [BIN_UPPER[b] for b in nyukan.BINS[:13]] == [
        5,
        10,
        15,
        20,
        31,
        62,
        92,
        183,
        365,
        730,
        1095,
        1826,
        3652,
    ]
    with pytest.raises(ValueError, match="unknown"):
        bin_days("unknown")


def test_days_in_year_counts_leap_years() -> None:
    assert [days_in_year(y) for y in (2012, 2013, 2016, 2019, 2020, 2021)] == [
        366,
        365,
        366,
        365,
        366,
        365,
    ]


def test_annual_mean_divides_person_days_by_the_days_in_the_year() -> None:
    dep = {b: 0 for b in nyukan.BINS} | {"le_5d": 365, "le_10d": 73}
    # 下限: 365 × 1 + 73 × 6 = 803 → / 365
    assert annual_mean(dep, 2013, "lower") == pytest.approx(803 / 365)
    assert annual_mean(dep, 2013, "upper") == pytest.approx((365 * 5 + 73 * 10) / 365)
    assert annual_mean(dep, 2013, "mid") == pytest.approx((365 * 3 + 73 * 8) / 365)
    # うるう年は 366 日で割る
    assert annual_mean(dep, 2012, "lower") == pytest.approx(803 / 366)


def test_annual_mean_caps_a_stay_at_the_days_in_the_year() -> None:
    dep = {b: 0 for b in nyukan.BINS} | {"le_2y": 10, "gt_10y": 5}
    # 2 年以内（366〜730 日）と 10 年超（3,653 日）は、その年の日数で頭打ち = 1 人 1 年
    for v in VARIANTS:
        assert annual_mean(dep, 2013, v) == pytest.approx(15.0)
        assert annual_mean(dep, 2012, v) == pytest.approx(15.0)
    # 2 年以内の下限 366 日は、平年は 365 に頭打ち、うるう年は 366 のまま
    assert person_days(dep, 2013, "lower") == pytest.approx(15 * 365)
    assert person_days(dep, 2012, "lower") == pytest.approx(15 * 366)
    # 1 年以内の上限 365 日はうるう年でも頭打ちにならない
    one = {b: 0 for b in nyukan.BINS} | {"le_1y": 1}
    assert annual_mean(one, 2012, "upper") == pytest.approx(365 / 366)


def test_annual_mean_leaves_out_unknown_and_can_be_restricted_to_bins() -> None:
    dep = {b: 0 for b in nyukan.BINS} | {"le_5d": 365, "unknown": 1_000_000, "le_6m": 2}
    assert annual_mean(dep, 2013, "lower") == pytest.approx((365 + 2 * 93) / 365)
    short = nyukan.BINS[:7]  # le_5d … le_3m
    assert annual_mean(dep, 2013, "lower", bins=short) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="unknown"):
        annual_mean(dep, 2013, "lower", bins=("le_5d", "unknown"))


def test_annual_mean_stops_on_a_missing_bin_or_bad_variant() -> None:
    dep = {b: 0 for b in nyukan.BINS if b != "le_3m"}
    with pytest.raises(ValueError, match="le_3m"):
        annual_mean(dep, 2013, "lower")
    with pytest.raises(ValueError, match="variant"):
        annual_mean({b: 0 for b in nyukan.BINS}, 2013, "max")


def test_annual_means_checks_the_ten_years_first() -> None:
    rows = [r for y in nyukan.years() for r in _rows(y, {"le_5d": 365, "unknown": 7})]
    out = annual_means(rows)
    assert set(out) == set(VARIANTS)
    assert out["lower"][2013] == pytest.approx(1.0)
    assert out["lower"][2012] == pytest.approx(365 / 366)
    assert out["upper"][2013] == pytest.approx(5.0)
    assert list(out["mid"]) == list(nyukan.years())
    gap = [r for r in rows if r["year"] != 2016]
    with pytest.raises(ValueError, match="missing"):
        annual_means(gap)


def test_adjusted_rate_without_short_stay_equals_r2() -> None:
    years = (2012, 2013)
    num = {2012: 10_419.0, 2013: 10_552.0}
    res = {2012: 2_033_656.0, 2013: 2_066_445.0}
    zero = {2012: 0.0, 2013: 0.0}
    assert adjusted_rate(num, res, zero, years) == per_resident(num, res, years)
    v = {2012: 1_000_000.0, 2013: 0.0}
    out = adjusted_rate(num, res, v, years)
    assert out[2012] == pytest.approx(10_419 / 3_033_656 * 100_000)
    assert out[2013] == per_resident(num, res, years)[2013]
    with pytest.raises(ValueError, match="missing"):
        adjusted_rate(num, res, {2012: 0.0}, years)
    with pytest.raises(ValueError, match="negative"):
        adjusted_rate(num, res, {2012: -1.0, 2013: 0.0}, years)
