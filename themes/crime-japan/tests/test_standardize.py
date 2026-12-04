import math

import pytest

from theme_crime_japan.standardize import (
    AGE_CLASSES,
    CELLS,
    aggregate_arrests,
    aggregate_population,
    aggregate_residents,
    base_rates,
    crude_ratio,
    expected,
    expected_japanese,
    extreme_allocations,
    judge_a,
    judge_b,
    level_label,
    proportional_allocation,
    single_age_bins,
    sir,
)

NPA_CLASSES = ("14-15", "16-17", "18-19", "20-24", "25-29", "30-39", "40-49", "50-59", "60+")


def _npa_rows(value: float = 10.0) -> list[tuple[str, str, float]]:
    return [(c, s, value) for c in NPA_CLASSES for s in ("male", "female")]


def _pop_rows(value: float = 1.0) -> list[tuple[int, str, float]]:
    return [(a, s, value) for a in range(101) for s in ("male", "female")]


def _single_age_residents(value: int = 1) -> list[tuple[int | None, int | None, str, int]]:
    rows: list[tuple[int | None, int | None, str, int]] = []
    for s in ("male", "female"):
        rows += [(a, a, s, value) for a in range(80)]
        rows.append((80, None, s, value))
    return rows


def _five_year_residents(value: int = 5) -> list[tuple[int | None, int | None, str, int]]:
    rows: list[tuple[int | None, int | None, str, int]] = []
    for s in ("male", "female"):
        rows += [(lo, lo + 4, s, value) for lo in range(0, 80, 5)]
        rows.append((80, None, s, value))
    return rows


def _flat(value: float) -> dict[tuple[str, str], float]:
    return dict.fromkeys(CELLS, value)


# ---- aggregation --------------------------------------------------------------------------------


def test_cells_are_seven_classes_by_two_sexes() -> None:
    assert AGE_CLASSES == ("14-19", "20-24", "25-29", "30-39", "40-49", "50-59", "60+")
    assert len(CELLS) == 14


def test_aggregate_arrests_merges_the_three_juvenile_classes() -> None:
    out = aggregate_arrests(_npa_rows(10.0))
    assert out[("14-19", "male")] == 30.0
    assert out[("20-24", "female")] == 10.0
    assert out[("60+", "male")] == 10.0
    assert set(out) == set(CELLS)


def test_aggregate_arrests_stops_on_missing_or_duplicate_or_unknown_class() -> None:
    rows = _npa_rows()
    with pytest.raises(ValueError, match="missing"):
        aggregate_arrests(rows[:-1])
    with pytest.raises(ValueError, match="duplicate"):
        aggregate_arrests([*rows, rows[0]])
    with pytest.raises(ValueError, match="unknown"):
        aggregate_arrests([*rows, ("10-13", "male", 1.0)])


def test_aggregate_population_sums_ages_into_classes_and_drops_under_14() -> None:
    out = aggregate_population(_pop_rows(2.0))
    assert out[("14-19", "male")] == 12.0  # 14..19
    assert out[("30-39", "female")] == 20.0
    assert out[("60+", "male")] == 82.0  # 60..100（100 = 100 歳以上）


def test_aggregate_population_stops_on_a_missing_age() -> None:
    rows = [r for r in _pop_rows() if not (r[0] == 37 and r[1] == "female")]
    with pytest.raises(ValueError, match="missing"):
        aggregate_population(rows)
    with pytest.raises(ValueError, match="duplicate"):
        aggregate_population([*_pop_rows(), (37, "female", 1.0)])


def test_residents_single_ages_use_exact_age_14_regardless_of_share() -> None:
    out, excluded = aggregate_residents(_single_age_residents(1), share14=0.0)
    assert out[("14-19", "male")] == 6.0  # 14..19
    assert out[("60+", "female")] == 21.0  # 60..79 + 80+
    assert excluded == {"unknown_age": 0, "other_sex": 0}


def test_residents_five_year_bins_allocate_age_14_from_the_10_14_bin() -> None:
    rows = _five_year_residents(5)
    assert aggregate_residents(rows, share14=0.2)[0][("14-19", "male")] == pytest.approx(6.0)
    assert aggregate_residents(rows, share14=0.0)[0][("14-19", "male")] == 5.0
    assert aggregate_residents(rows, share14=1.0)[0][("14-19", "male")] == 10.0
    out = aggregate_residents(rows, share14=0.2)[0]
    assert out[("30-39", "female")] == 10.0
    assert out[("60+", "male")] == 25.0  # 60-64 … 75-79 + 80+


def test_residents_report_unknown_age_and_other_sex_without_counting_them() -> None:
    rows = [*_single_age_residents(1), (None, None, "male", 2), (None, None, "female", 0)]
    out, excluded = aggregate_residents(rows, share14=0.2)
    assert excluded == {"unknown_age": 2, "other_sex": 0}
    assert out[("14-19", "male")] == 6.0
    rows5 = [*_five_year_residents(5), (20, 24, "other", 3), (80, None, "other", 1)]
    out5, ex5 = aggregate_residents(rows5, share14=0.2)
    assert ex5 == {"unknown_age": 0, "other_sex": 4}
    assert out5[("20-24", "male")] == 5.0


def test_residents_stop_on_a_gap_overlap_or_bin_across_classes() -> None:
    gap = [r for r in _single_age_residents() if not (r[0] == 45 and r[2] == "male")]
    with pytest.raises(ValueError, match="cover"):
        aggregate_residents(gap, share14=0.2)
    with pytest.raises(ValueError, match="cover"):
        aggregate_residents([*_single_age_residents(), (45, 45, "male", 1)], share14=0.2)
    across = [
        *[r for r in _five_year_residents() if r[0] not in (25, 30)],
        (25, 34, "male", 1),
        (25, 34, "female", 1),
    ]
    with pytest.raises(ValueError, match="across"):
        aggregate_residents(across, share14=0.2)
    with pytest.raises(ValueError, match="share14"):
        aggregate_residents(_five_year_residents(), share14=1.5)


# ---- rates, expected, SIR -----------------------------------------------------------------------


def test_same_composition_gives_sir_equal_to_crude_ratio_on_the_same_base() -> None:
    arrests = {c: float(10 * (i + 1)) for i, c in enumerate(CELLS)}
    pop = {c: float(1_000 * (i % 3 + 1)) for i, c in enumerate(CELLS)}
    k = 0.01
    res = {c: k * p for c, p in pop.items()}
    r = base_rates(arrests, pop)
    e = expected(r, res)
    observed = 7.0
    crude = crude_ratio(observed, sum(res.values()), sum(arrests.values()), sum(pop.values()))
    assert sir(observed, sum(e.values())) == pytest.approx(crude)


def test_older_composition_gives_sir_above_crude_when_rates_fall_with_age() -> None:
    pop = _flat(1_000.0)
    arrests = {c: (50.0 if c[0] in ("14-19", "20-24") else 5.0) for c in CELLS}
    young = {c: (100.0 if c[0] in ("14-19", "20-24") else 10.0) for c in CELLS}
    r = base_rates(arrests, pop)
    e = sum(expected(r, young).values())
    crude = crude_ratio(10.0, sum(young.values()), sum(arrests.values()), sum(pop.values()))
    assert sir(10.0, e) < crude  # 若い構成なら期待値が大きく、SIR は未調整より小さい


def test_base_rates_stop_on_mismatched_cells_or_zero_population() -> None:
    with pytest.raises(ValueError, match="cells"):
        base_rates({CELLS[0]: 1.0}, _flat(1.0))
    pop = _flat(1.0)
    pop[CELLS[3]] = 0.0
    with pytest.raises(ValueError, match="positive"):
        base_rates(_flat(1.0), pop)
    with pytest.raises(ValueError, match="cells"):
        expected(_flat(0.1), {CELLS[0]: 1.0})


def test_sir_and_crude_ratio_reject_nonpositive_denominators() -> None:
    assert sir(5.0, 4.0) == 1.25
    with pytest.raises(ValueError):
        sir(5.0, 0.0)
    with pytest.raises(ValueError):
        crude_ratio(1.0, 0.0, 1.0, 1.0)
    assert crude_ratio(2.0, 100.0, 10.0, 1_000.0) == pytest.approx(2.0)


# ---- judgement ----------------------------------------------------------------------------------


def test_judge_a_is_strictly_above_one() -> None:
    assert judge_a(1.0001) == "整合"
    assert judge_a(1.0) == "不支持"
    assert judge_a(0.7) == "不支持"
    assert judge_a(math.nan) == "判定不能"


def test_judge_b_reduction_of_twenty_percent_or_more_is_consistent() -> None:
    red, label = judge_b(0.8, 1.0)
    assert red == pytest.approx(0.2)
    assert label == "整合"
    assert judge_b(0.8 * 1.7, 1.7)[1] == "整合"  # 浮動小数の 20% ちょうど
    assert judge_b(0.8001, 1.0)[1] == "不支持"
    assert judge_b(1.2, 1.0)[1] == "不支持"  # 調整で大きくなった場合も不支持
    assert judge_b(0.5, 2.0) == (0.75, "整合")
    assert judge_b(math.nan, 1.0)[1] == "判定不能"


def test_level_label_boundaries_are_inclusive_for_the_middle_band() -> None:
    assert level_label(0.8) == "同程度"
    assert level_label(0.4 * 2) == "同程度"
    assert level_label(1.25) == "同程度"
    assert level_label(0.7999) == "調整後は低い"
    assert level_label(1.2501) == "調整後も高い"
    assert level_label(math.nan) == "判定不能"


# ---- base rate excluding foreigners (bounds) ----------------------------------------------------


def test_expected_japanese_removes_allocated_arrests_and_residents() -> None:
    arrests = _flat(100.0)
    pop = _flat(1_000.0)
    res = _flat(100.0)
    x = _flat(0.0)
    x[CELLS[0]] = 50.0
    e = expected_japanese(arrests, pop, res, x)
    # (100 − 50) / (1000 − 100) × 100 for the first cell, 100 / 900 × 100 elsewhere
    assert e[CELLS[0]] == pytest.approx(50 / 900 * 100)
    assert e[CELLS[1]] == pytest.approx(100 / 900 * 100)


def test_expected_japanese_stops_when_removal_exceeds_a_cell() -> None:
    x = _flat(0.0)
    x[CELLS[0]] = 101.0
    with pytest.raises(ValueError, match="exceeds"):
        expected_japanese(_flat(100.0), _flat(1_000.0), _flat(1.0), x)
    with pytest.raises(ValueError, match="residents"):
        expected_japanese(_flat(100.0), _flat(1_000.0), _flat(1_000.0), _flat(0.0))


def test_proportional_allocation_sums_to_total() -> None:
    w = {c: float(i + 1) for i, c in enumerate(CELLS)}
    x = proportional_allocation(w, 210.0)
    assert sum(x.values()) == pytest.approx(210.0)
    assert x[CELLS[13]] / x[CELLS[0]] == pytest.approx(14.0)


def test_extreme_allocations_bound_every_feasible_allocation() -> None:
    arrests = {c: float(20 + 3 * i) for i, c in enumerate(CELLS)}
    pop = {c: float(1_000 + 50 * (i % 4)) for i, c in enumerate(CELLS)}
    res = {c: float(5 + 7 * (i % 5)) for i, c in enumerate(CELLS)}
    total = 60.0
    x_hi, x_lo = extreme_allocations(arrests, pop, res, total)
    for x in (x_hi, x_lo):
        assert sum(x.values()) == pytest.approx(total)
        assert all(0.0 <= x[c] <= arrests[c] for c in CELLS)
    hi = sum(expected_japanese(arrests, pop, res, x_hi).values())
    lo = sum(expected_japanese(arrests, pop, res, x_lo).values())
    assert lo < hi
    for w in (arrests, res, pop, {c: 1.0 for c in CELLS}):
        mid = sum(expected_japanese(arrests, pop, res, proportional_allocation(w, total)).values())
        assert lo - 1e-9 <= mid <= hi + 1e-9


def test_extreme_allocations_stop_when_total_exceeds_all_arrests() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        extreme_allocations(_flat(1.0), _flat(10.0), _flat(1.0), 15.0)


# ---- single-age rows from the status table (R3b) -------------------------------------------------


def test_single_age_bins_fill_missing_ages_with_zero_and_keep_80_plus_open() -> None:
    rows = [(14, False, False, "male", 3), (80, True, False, "female", 2)]
    bins = single_age_bins(rows)
    assert len(bins) == 2 * 81  # 0..79 + 80+ for each sex
    assert (14, 14, "male", 3.0) in bins
    assert (15, 15, "male", 0.0) in bins
    assert (80, None, "female", 2.0) in bins
    assert (80, None, "male", 0.0) in bins
    out, excluded = aggregate_residents(bins, share14=0.0)
    assert out[("14-19", "male")] == 3.0
    assert out[("60+", "female")] == 2.0
    assert excluded == {"unknown_age": 0, "other_sex": 0}


def test_single_age_bins_fold_ages_80_and_over_into_the_open_bin() -> None:
    rows = [
        (80, False, False, "male", 1),
        (99, False, False, "male", 2),
        (118, False, False, "male", 4),
    ]
    bins = single_age_bins(rows)
    assert (80, None, "male", 7.0) in bins
    assert not [b for b in bins if b[0] > 80]


def test_single_age_bins_sum_duplicates_and_pass_other_sex_and_unknown_age_through() -> None:
    rows = [
        (20, False, False, "male", 1),
        (20, False, False, "male", 2),  # 別の在留資格の同じ年齢
        (None, False, True, "male", 5),
        (30, False, False, "other", 4),
        (None, False, True, "other", 1),
    ]
    bins = single_age_bins(rows)
    assert (20, 20, "male", 3.0) in bins
    out, excluded = aggregate_residents(bins, share14=0.2)
    assert out[("20-24", "male")] == 3.0
    assert excluded == {"unknown_age": 5.0, "other_sex": 5.0}
    assert sum(b[3] for b in bins) == 13.0


def test_single_age_bins_stop_on_an_open_bin_other_than_80_or_mixed_upper_ends() -> None:
    with pytest.raises(ValueError, match="open"):
        single_age_bins([(75, True, False, "male", 1)])
    with pytest.raises(ValueError, match="open"):
        single_age_bins([(80, True, False, "male", 1), (81, False, False, "female", 1)])
    with pytest.raises(ValueError, match="age"):
        single_age_bins([(-1, False, False, "male", 1)])
    with pytest.raises(ValueError, match="age"):
        single_age_bins([(None, False, False, "male", 1)])
    with pytest.raises(ValueError, match="sex"):
        single_age_bins([(20, False, False, "x", 1)])
