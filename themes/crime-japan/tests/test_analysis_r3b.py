import polars as pl
import pytest

from theme_crime_japan import standardize as st
from theme_crime_japan.analysis.a20261129_r3b_status_split import (
    Group,
    average_scale,
    check_split,
    group_result,
    overstay_steps,
    shift_share,
    status_rows,
)


def _rows(n_per_age: float, *, extra: list[tuple] | None = None) -> list[tuple]:
    rows = [(a, False, False, s, n_per_age) for a in range(80) for s in ("male", "female")]
    rows += [(80, True, False, s, n_per_age) for s in ("male", "female")]
    return rows + (extra or [])


def _rates(v: float) -> dict[st.Cell, float]:
    return dict.fromkeys(st.CELLS, v)


def test_group_result_counts_all_ages_in_the_crude_denominator_but_14_plus_in_expected() -> None:
    extra = [(None, False, True, "male", 3.0), (25, False, False, "other", 2.0)]
    g = group_result(10.0, _rows(1.0, extra=extra), _rates(0.1), jp_arrests=5.0, jp_pop=1000.0)
    assert g.res_total == 2 * 81 + 5  # 0..79 + 80+ の男女と、不詳・その他
    assert g.res14 == 2 * (80 - 14 + 1)
    assert g.under14 == 2 * 14
    assert g.excluded == {"unknown_age": 3.0, "other_sex": 2.0}
    assert g.e == pytest.approx(0.1 * g.res14)
    assert g.sir == pytest.approx(10.0 / g.e)
    assert g.u == pytest.approx((10.0 / g.res_total) / (5.0 / 1000.0))
    assert g.reduction == pytest.approx(1 - g.sir / g.u)


def test_group_result_uses_exact_age_14() -> None:
    rows = [(14, False, False, "male", 7.0), (13, False, False, "male", 100.0)]
    g = group_result(1.0, rows, _rates(1.0), jp_arrests=1.0, jp_pop=1.0)
    assert g.res[("14-19", "male")] == 7.0
    assert g.e == 7.0


def test_group_result_same_rate_everywhere_gives_sir_equal_to_crude_ratio_on_14_plus() -> None:
    # 基準率がどのセルでも同じなら、SIR = (分子 ÷ 14 歳以上) ÷ 基準率
    g = group_result(30.0, _rows(2.0), _rates(0.05), jp_arrests=1.0, jp_pop=1.0)
    assert g.sir == pytest.approx((30.0 / g.res14) / 0.05)


def _g(num: float, total: float, cell: float, e: float, ex: float = 0.0) -> Group:
    return Group(
        num=num,
        res_total=total,
        res=dict.fromkeys(st.CELLS, cell),
        excluded={"unknown_age": ex, "other_sex": 0.0},
        e=e,
        u=1.0,
        sir=1.0,
    )


def test_check_split_passes_when_the_two_groups_add_up() -> None:
    full = _g(10, 100, 3, 9, ex=1)
    check_split(full, (_g(6, 70, 2, 5, ex=1), _g(4, 30, 1, 4)), num_main=10, res_total=100)


@pytest.mark.parametrize(
    ("a", "b", "match"),
    [
        (_g(6, 70, 2, 5, 1), _g(5, 30, 1, 4), "分子"),
        (_g(6, 71, 2, 5, 1), _g(4, 30, 1, 4), "分母"),
        (_g(6, 70, 2, 5, 1), _g(4, 30, 2, 4), "在留外国人の和"),
        (_g(6, 70, 2, 5, 0), _g(4, 30, 1, 4), "unknown_age"),
        (_g(6, 70, 2, 5, 1), _g(4, 30, 1, 3), "期待検挙人員"),
    ],
)
def test_check_split_stops_when_any_sum_differs(a: Group, b: Group, match: str) -> None:
    full = _g(10, 100, 3, 9, ex=1)
    with pytest.raises(ValueError, match=match):
        check_split(full, (a, b), num_main=10, res_total=100)


def test_status_rows_split_the_three_settled_statuses_from_the_rest() -> None:
    df = pl.DataFrame(
        {
            "year": [2025, 2025, 2025, 2025, 2024],
            "status_code": ["35", "39", "16", "37", "35"],
            "age": [30, None, 20, 80, 30],
            "age_open": [False, False, False, True, False],
            "age_unknown": [False, True, False, False, False],
            "sex": ["male", "female", "female", "other", "male"],
            "foreign_residents": [1, 2, 4, 8, 16],
        }
    )
    settled = status_rows(df, 2025, settled=True)
    rest = status_rows(df, 2025, settled=False)
    both = status_rows(df, 2025, settled=None)
    assert sum(r[4] for r in settled) == 11
    assert sum(r[4] for r in rest) == 4
    assert sum(r[4] for r in both) == 15
    assert (None, False, True, "female", 2.0) in settled


# ---- 結果を見た後に追加した点検 ----------------------------------------------------------------


def test_overstay_steps_add_up_in_three_stages_and_treat_null_as_zero() -> None:
    steps = overstay_steps(
        partial={"技能実習": 281, "留学": 56, "特定技能": None},
        total_overstay=579,
        short_overstay=109,
        total_illegal=588,
    )
    assert steps == {"alpha": 337, "beta": 470, "gamma": 588}


def test_overstay_steps_stop_when_the_stages_are_not_nested() -> None:
    with pytest.raises(ValueError, match="入れ子"):
        overstay_steps(
            partial={"技能実習": 400, "留学": 100, "特定技能": 0},
            total_overstay=450,
            short_overstay=10,
            total_illegal=600,
        )
    with pytest.raises(ValueError, match="入れ子"):
        overstay_steps(
            partial={"技能実習": 1, "留学": 1, "特定技能": 1},
            total_overstay=700,
            short_overstay=10,
            total_illegal=600,
        )


def test_average_scale_is_the_mean_of_two_year_ends_over_the_current_one() -> None:
    assert average_scale(prev_total=80.0, cur_total=120.0) == pytest.approx(100 / 120)
    with pytest.raises(ValueError):
        average_scale(prev_total=0.0, cur_total=10.0)


def test_shift_share_splits_the_change_into_within_and_weight_parts_both_ways() -> None:
    sir0 = {"a": 2.0, "b": 3.0}
    sir1 = {"a": 1.0, "b": 2.0}
    w0 = {"a": 0.5, "b": 0.5}
    w1 = {"a": 0.8, "b": 0.2}
    d = shift_share(sir0, w0, sir1, w1)
    assert d["total"] == pytest.approx((0.8 * 1 + 0.2 * 2) - 2.5)
    # 起点の重みで固定: 群の中 = Σ w0 (sir1 − sir0)、割合 = Σ (w1 − w0) sir1
    assert d["cf_base_weights"] == pytest.approx(0.5 * 1 + 0.5 * 2)
    assert d["within_base_weights"] == pytest.approx(-1.0)
    assert d["weights_end_values"] == pytest.approx(0.3 * 1 - 0.3 * 2)
    # 逆の順: 群の中 = Σ w1 (sir1 − sir0)、割合 = Σ (w1 − w0) sir0
    assert d["within_end_weights"] == pytest.approx(-1.0)
    assert d["weights_base_values"] == pytest.approx(0.3 * 2 - 0.3 * 3)
    for a, b in (
        ("within_base_weights", "weights_end_values"),
        ("within_end_weights", "weights_base_values"),
    ):
        assert d[a] + d[b] == pytest.approx(d["total"])


def test_shift_share_needs_weights_that_sum_to_one() -> None:
    with pytest.raises(ValueError, match="重み"):
        shift_share({"a": 1.0}, {"a": 0.9}, {"a": 1.0}, {"a": 1.0})
