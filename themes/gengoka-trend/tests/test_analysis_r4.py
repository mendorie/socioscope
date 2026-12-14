import math

import numpy as np
import pytest

from theme_gengoka_trend.analysis.a20261214_r4_search import (
    Month,
    add_months,
    annual_means,
    candidates,
    centered_ma_2x12,
    fit_one_break,
    fit_two_breaks,
    judge_h4a,
    judge_window,
    log_series,
    month_range,
    near_2022_01,
    trailing_ma,
)

# ---- months --------------------------------------------------------------------------------------


def test_add_months_crosses_year_boundaries() -> None:
    assert add_months((2005, 1), -1) == (2004, 12)
    assert add_months((2004, 12), 13) == (2006, 1)


def test_month_range_is_inclusive() -> None:
    r = month_range((2005, 11), (2006, 2))
    assert r == [(2005, 11), (2005, 12), (2006, 1), (2006, 2)]


# ---- moving averages -----------------------------------------------------------------------------


def _series(start: Month, values: list[float]) -> dict[Month, float]:
    return {add_months(start, i): v for i, v in enumerate(values)}


def test_trailing_ma_uses_the_month_and_the_eleven_before() -> None:
    s = _series((2004, 1), [float(i) for i in range(24)])
    ma = trailing_ma(s)
    assert min(ma) == (2004, 12)  # first full window
    assert ma[(2004, 12)] == pytest.approx(sum(range(12)) / 12)
    assert ma[(2005, 1)] == pytest.approx(sum(range(1, 13)) / 12)
    assert max(ma) == (2005, 12)


def test_trailing_ma_refuses_a_gap() -> None:
    s = _series((2004, 1), [1.0] * 24)
    del s[(2004, 6)]
    with pytest.raises(ValueError, match="consecutive"):
        trailing_ma(s)


def test_centered_2x12_has_half_weights_at_both_ends() -> None:
    vals = [0.0] * 30
    vals[0] = 24.0  # month t-6 for t = index 6
    s = _series((2004, 1), vals)
    ma = centered_ma_2x12(s)
    assert min(ma) == (2004, 7)
    assert ma[(2004, 7)] == pytest.approx(1.0)  # 24 × 1/24
    vals2 = [0.0] * 30
    vals2[7] = 12.0  # an inner month for t = index 6
    assert centered_ma_2x12(_series((2004, 1), vals2))[(2004, 7)] == pytest.approx(1.0)
    assert max(ma) == add_months((2004, 1), 29 - 6)


def test_centered_2x12_of_a_line_is_the_line() -> None:
    s = _series((2004, 1), [2.0 + 0.5 * i for i in range(40)])
    ma = centered_ma_2x12(s)
    for m, v in ma.items():
        assert v == pytest.approx(s[m])


# ---- log -----------------------------------------------------------------------------------------


def test_log_series_takes_natural_log() -> None:
    assert log_series({(2005, 1): math.e})[(2005, 1)] == pytest.approx(1.0)


def test_a_zero_month_inside_a_window_is_fine_but_a_zero_average_is_an_error() -> None:
    s = _series((2004, 1), [0.0] + [12.0] * 11 + [0.0] * 12)
    ma = trailing_ma(s)
    assert ma[(2004, 12)] == pytest.approx(11.0)
    log_series({(2004, 12): ma[(2004, 12)]})  # no error
    with pytest.raises(ValueError, match="not positive"):
        log_series(ma)  # 2005-12 averages twelve zeros


# ---- candidates ----------------------------------------------------------------------------------


def test_candidates_drop_24_months_at_each_end() -> None:
    months = month_range((2005, 1), (2025, 12))
    c = candidates(months)
    assert c[0] == (2007, 1)
    assert c[-1] == (2023, 12)
    assert (2006, 12) not in c and (2024, 1) not in c
    assert len(c) == len(months) - 48


# ---- one break -----------------------------------------------------------------------------------


def _hinge(months: list[Month], k: Month, a: float, b: float, c: float) -> dict[Month, float]:
    ik = months.index(k)
    return {m: a + b * i + c * max(0, i - ik) for i, m in enumerate(months)}


def test_one_break_recovers_a_known_kink_exactly() -> None:
    months = month_range((2005, 1), (2025, 12))
    y = _hinge(months, (2016, 7), 1.0, -0.004, 0.012)
    f = fit_one_break(y)
    assert f.best == (2016, 7)
    assert f.ssr_best == pytest.approx(0.0, abs=1e-18)
    assert f.slope_before * 12 == pytest.approx(-0.048)
    assert f.slope_after * 12 == pytest.approx(0.096)
    # runner-up is a neighbour and strictly worse
    assert f.runner_up in {(2016, 6), (2016, 8)}
    assert f.ssr_runner_up > f.ssr_best


def test_one_break_recovers_a_kink_under_small_deterministic_noise() -> None:
    months = month_range((2005, 1), (2025, 12))
    y = _hinge(months, (2020, 4), 0.5, 0.001, 0.02)
    noise = [0.002 * math.sin(1.7 * i) for i in range(len(months))]
    f = fit_one_break({m: y[m] + e for m, e in zip(months, noise, strict=True)})
    assert f.best == (2020, 4)


def test_one_break_never_picks_an_edge_month() -> None:
    months = month_range((2005, 1), (2025, 12))
    y = _hinge(months, (2005, 6), 1.0, 0.0, 0.05)  # true kink is inside the excluded edge
    f = fit_one_break(y)
    assert f.best == (2007, 1)
    assert set(f.ssr) == set(candidates(months))


def test_one_break_ties_go_to_the_earlier_month() -> None:
    months = month_range((2005, 1), (2025, 12))
    f = fit_one_break(dict.fromkeys(months, 1.0))  # every candidate fits perfectly
    assert f.best == (2007, 1)


def test_one_break_refuses_a_gap() -> None:
    months = month_range((2005, 1), (2025, 12))
    y = dict.fromkeys(months, 1.0)
    del y[(2010, 1)]
    with pytest.raises(ValueError, match="consecutive"):
        fit_one_break(y)


def test_fitted_values_are_continuous_at_the_break() -> None:
    months = month_range((2005, 1), (2025, 12))
    rng = np.random.default_rng(0)  # seeded; only to make a rough series
    y = {m: float(v) for m, v in zip(months, rng.normal(size=len(months)).cumsum(), strict=True)}
    f = fit_one_break(y)
    i = months.index(f.best)
    left = f.fitted[months[i - 1]] + f.slope_before
    assert left == pytest.approx(f.fitted[f.best])
    assert f.fitted[months[i + 1]] - f.fitted[f.best] == pytest.approx(f.slope_after)


# ---- two breaks ----------------------------------------------------------------------------------


def test_two_breaks_recover_two_known_kinks() -> None:
    months = month_range((2005, 1), (2025, 12))
    i1, i2 = months.index((2012, 3)), months.index((2021, 9))
    y = {
        m: 3.0 - 0.01 * i + 0.012 * max(0, i - i1) + 0.02 * max(0, i - i2)
        for i, m in enumerate(months)
    }
    f = fit_two_breaks(y)
    assert f.best == ((2012, 3), (2021, 9))
    assert f.ssr_best == pytest.approx(0.0, abs=1e-16)
    assert [s * 12 for s in f.slopes] == pytest.approx([-0.12, 0.024, 0.264])


def test_two_breaks_only_use_candidate_months_in_order() -> None:
    months = month_range((2005, 1), (2010, 12))  # short: 72 months, 24 candidates
    f = fit_two_breaks(dict.fromkeys(months, 1.0))
    c = candidates(months)
    assert len(f.ssr) == len(c) * (len(c) - 1) // 2
    assert all(a < b and a in c and b in c for a, b in f.ssr)
    assert f.best == (c[0], c[1])


# ---- judgements ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("m", "want"),
    [
        ((2020, 2), "どちらの時期とも合わない"),
        ((2020, 3), "コロナ禍の時期と合う"),
        ((2021, 3), "コロナ禍の時期と合う"),
        ((2021, 4), "どちらの時期とも合わない"),
        ((2022, 10), "どちらの時期とも合わない"),
        ((2022, 11), "生成 AI の時期と合う"),
        ((2023, 12), "生成 AI の時期と合う"),
        ((2024, 1), "どちらの時期とも合わない"),
        ((2013, 6), "どちらの時期とも合わない"),
    ],
)
def test_window_edges(m: Month, want: str) -> None:
    assert judge_window(m) == want


@pytest.mark.parametrize(
    ("m", "want"),
    [
        ((2021, 9), False),
        ((2021, 10), True),
        ((2022, 1), True),
        ((2022, 4), True),
        ((2022, 5), False),
    ],
)
def test_near_2022_01_is_three_months_either_side(m: Month, want: bool) -> None:
    assert near_2022_01(m) is want


@pytest.mark.parametrize(
    ("year", "want"),
    [
        (None, "離陸年が無い（設計書に定めが無い）"),
        (2019, "コロナ禍と生成 AI は増え始めのきっかけではない、と整合"),
        (2020, "コロナ禍の時期と合う"),
        (2021, "コロナ禍の時期と合う"),
        (2022, "生成 AI の時期と合う"),
        (2023, "生成 AI の時期と合う"),
    ],
)
def test_judge_h4a_follows_the_design_text(year: int | None, want: str) -> None:
    assert judge_h4a(year) == want


# ---- annual means --------------------------------------------------------------------------------


def test_annual_means_report_month_counts() -> None:
    s = {(2004, 1): 10.0, (2004, 2): 20.0, (2005, 1): 6.0}
    assert annual_means(s) == {2004: (15.0, 2), 2005: (6.0, 1)}
