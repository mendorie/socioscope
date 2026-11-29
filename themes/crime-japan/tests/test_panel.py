import math

import numpy as np
import pytest

from theme_crime_japan.panel import (
    ci,
    cluster_vcov,
    cr1_factor,
    fe_ols,
    judge_h5,
    ols_hc1,
    ols_robust,
    sd_decomposition,
    t_cdf,
    t_ppf,
    twoway_residual,
    within,
)

# ---- t 分布 --------------------------------------------------------------------------------------


def test_t_cdf_center_and_symmetry() -> None:
    assert t_cdf(0.0, 5) == pytest.approx(0.5, abs=1e-15)
    for df in (1, 3, 46):
        assert t_cdf(1.7, df) + t_cdf(-1.7, df) == pytest.approx(1.0, abs=1e-13)


def test_t_cdf_closed_forms() -> None:
    # df = 1 は Cauchy: F(t) = 1/2 + atan(t)/π。df = 2: F(t) = 1/2 + t / (2 sqrt(2 + t^2))
    for t in (-3.0, -0.4, 0.9, 2.5, 12.0):
        assert t_cdf(t, 1) == pytest.approx(0.5 + math.atan(t) / math.pi, abs=1e-12)
        assert t_cdf(t, 2) == pytest.approx(0.5 + t / (2 * math.sqrt(2 + t * t)), abs=1e-12)


def test_t_ppf_closed_forms_and_table() -> None:
    assert t_ppf(0.975, 1) == pytest.approx(math.tan(math.pi * 0.475), rel=1e-10)
    assert t_ppf(0.975, 2) == pytest.approx(0.95 / math.sqrt(2 * 0.975 * 0.025), rel=1e-10)
    # 数表の値（小数 6 桁）
    assert t_ppf(0.975, 10) == pytest.approx(2.228139, abs=1e-6)
    assert t_ppf(0.975, 30) == pytest.approx(2.042272, abs=1e-6)
    assert t_ppf(0.975, 46) == pytest.approx(2.012896, abs=1e-6)
    assert t_ppf(0.975, 10**7) == pytest.approx(1.959964, abs=1e-6)  # 正規分布の 97.5% 点
    assert t_ppf(0.025, 46) == pytest.approx(-t_ppf(0.975, 46), abs=1e-12)
    assert t_ppf(0.5, 46) == 0.0
    assert t_cdf(t_ppf(0.9, 7), 7) == pytest.approx(0.9, abs=1e-12)


def test_t_ppf_rejects_bad_input() -> None:
    for p in (0.0, 1.0, -0.1, float("nan")):
        with pytest.raises(ValueError):
            t_ppf(p, 5)
    with pytest.raises(ValueError):
        t_ppf(0.9, 0)


# ---- 判定・区間 ----------------------------------------------------------------------------------


def test_judge_h5() -> None:
    assert judge_h5(0.1, 2.0) == "不支持"  # 下限 > 0
    assert judge_h5(-0.1, 2.0) == "整合"  # 0 を含む
    assert judge_h5(-3.0, -0.5) == "整合"  # 上限 < 0
    assert judge_h5(0.0, 1.0) == "整合"  # 下限 = 0 は「0 を含む」
    assert judge_h5(1e-12, 1.0) == "整合"  # 小数 9 桁で丸めると 0
    with pytest.raises(ValueError):
        judge_h5(1.0, 0.5)


def test_ci_uses_t_quantile() -> None:
    lo, hi = ci(1.0, 0.5, 46)
    q = t_ppf(0.975, 46)
    assert (lo, hi) == pytest.approx((1.0 - q * 0.5, 1.0 + q * 0.5))


# ---- within 変換 ---------------------------------------------------------------------------------


def test_within_subtracts_group_means() -> None:
    v = np.array([1.0, 3.0, 10.0, 20.0, 30.0])
    g = ["a", "a", "b", "b", "b"]
    assert within(v, g).tolist() == pytest.approx([-1.0, 1.0, -10.0, 0.0, 10.0])
    m = np.column_stack([v, 2 * v])
    assert within(m, g)[:, 1].tolist() == pytest.approx([-2.0, 2.0, -20.0, 0.0, 20.0])


def test_twoway_residual_balanced_equals_double_demeaning() -> None:
    rng = np.random.default_rng(1)
    units = [u for u in "abcd" for _ in range(3)]
    times = [t for _ in "abcd" for t in (1, 2, 3)]
    v = rng.normal(size=12)
    m = v.reshape(4, 3)
    dd = m - m.mean(axis=1, keepdims=True) - m.mean(axis=0, keepdims=True) + m.mean()
    assert twoway_residual(v, units, times) == pytest.approx(dd.ravel())


def test_sd_decomposition_xtsum() -> None:
    # 2 単位 × 2 期: 単位平均 2 と 6、全体平均 4
    v = np.array([1.0, 3.0, 5.0, 7.0])
    g = ["a", "a", "b", "b"]
    overall, between, within_sd = sd_decomposition(v, g)
    assert overall == pytest.approx(np.std(v, ddof=1))
    assert between == pytest.approx(np.std([2.0, 6.0], ddof=1))
    assert within_sd == pytest.approx(np.std([-1.0, 1.0, -1.0, 1.0], ddof=1))


# ---- クラスタ頑健分散 ----------------------------------------------------------------------------


def test_cluster_vcov_matches_hand_calculation() -> None:
    z = np.array([[1.0], [2.0], [-1.0], [3.0]])
    e = np.array([0.5, -1.0, 2.0, 1.0])
    g = ["a", "a", "b", "b"]
    # Σ z^2 = 15。クラスタ a: 0.5 − 2 = −1.5、b: −2 + 3 = 1。meat = 2.25 + 1 = 3.25
    cr0 = 3.25 / 15**2
    assert cluster_vcov(z, e, g, n_params=1, correction=False)[0, 0] == pytest.approx(cr0)
    c = 2 / 1 * (4 - 1) / (4 - 1)
    assert cluster_vcov(z, e, g, n_params=1, correction=True)[0, 0] == pytest.approx(c * cr0)
    c2 = 2 / 1 * 3 / 2
    assert cluster_vcov(z, e, g, n_params=2, correction=True)[0, 0] == pytest.approx(c2 * cr0)


def test_cluster_vcov_singletons_equal_hc0() -> None:
    rng = np.random.default_rng(2)
    z = rng.normal(size=(20, 2))
    e = rng.normal(size=20)
    v = cluster_vcov(z, e, list(range(20)), n_params=2, correction=False)
    bread = np.linalg.inv(z.T @ z)
    hc0 = bread @ (z.T * e**2) @ z @ bread
    assert v == pytest.approx(hc0)


# ---- 二方向固定効果 ------------------------------------------------------------------------------


def _panel(n_units: int, n_times: int) -> tuple[list[str], list[int]]:
    units = [f"u{i:02d}" for i in range(n_units) for _ in range(n_times)]
    times = [2000 + t for _ in range(n_units) for t in range(n_times)]
    return units, times


def test_fe_ols_recovers_slope_exactly_without_noise() -> None:
    rng = np.random.default_rng(3)
    units, times = _panel(6, 5)
    x = rng.normal(size=30)
    a = {u: rng.normal() * 10 for u in set(units)}
    b = {t: rng.normal() * 10 for t in set(times)}
    y = 2.5 * x + np.array([a[u] for u in units]) + np.array([b[t] for t in times])
    fit = fe_ols(y, x[:, None], units, times)
    assert fit.coef[0] == pytest.approx(2.5, abs=1e-10)
    assert fit.n == 30
    assert fit.clusters == 6
    assert fit.k == 1 + 4  # x と年ダミー 4（最初の年を落とす）


def test_fe_ols_recovers_slope_with_noise() -> None:
    rng = np.random.default_rng(4)
    units, times = _panel(200, 6)
    x = rng.normal(size=1200) + np.repeat(rng.normal(size=200), 6)
    a = np.repeat(rng.normal(size=200) * 5 + 3 * rng.normal(size=200), 6)
    y = -1.2 * x + a + np.tile(np.arange(6.0), 200) + rng.normal(size=1200)
    fit = fe_ols(y, x[:, None], units, times)
    assert abs(fit.coef[0] + 1.2) < 4 * fit.se[0]
    assert fit.se[0] < 0.05


def test_fe_ols_matches_dummy_variable_regression_unbalanced() -> None:
    rng = np.random.default_rng(5)
    units, times = _panel(5, 4)
    keep = [i for i in range(20) if i not in (3, 9, 10)]  # 不均衡なパネル
    units = [units[i] for i in keep]
    times = [times[i] for i in keep]
    x = rng.normal(size=(len(keep), 2))
    y = x @ np.array([1.0, -0.5]) + rng.normal(size=len(keep))
    fit = fe_ols(y, x, units, times)
    ulev, tlev = sorted(set(units)), sorted(set(times))
    du = np.array([[u == lv for lv in ulev] for u in units], dtype=float)
    dt = np.array([[t == lv for lv in tlev[1:]] for t in times], dtype=float)
    w = np.column_stack([x, du, dt])
    beta = np.linalg.lstsq(w, y, rcond=None)[0]
    assert fit.coef == pytest.approx(beta[:2], abs=1e-10)
    e = y - w @ beta
    v_lsdv = cluster_vcov(w, e, units, n_params=w.shape[1], correction=False)
    assert fit.vcov_cr0 == pytest.approx(v_lsdv[:2, :2], abs=1e-12)
    # CR1 は K = within 変換後の列数（x 2 + 年ダミー 3）で補正する
    g, n, k = 5, len(keep), 2 + 3
    assert fit.k == k
    assert fit.vcov == pytest.approx(fit.vcov_cr0 * g / (g - 1) * (n - 1) / (n - k))


def test_fe_ols_unit_trends_match_dummy_regression() -> None:
    rng = np.random.default_rng(6)
    units, times = _panel(5, 6)
    x = rng.normal(size=30)
    t = np.array(times, dtype=float)
    slopes = {u: rng.normal() for u in set(units)}
    y = 0.7 * x + np.array([slopes[u] for u in units]) * t + rng.normal(size=30)
    fit = fe_ols(y, x[:, None], units, times, unit_trends=True)
    ulev, tlev = sorted(set(units)), sorted(set(times))
    du = np.array([[u == lv for lv in ulev] for u in units], dtype=float)
    dt = np.array([[tt == lv for lv in tlev[1:]] for tt in times], dtype=float)
    tr = du[:, 1:] * t[:, None]  # 最初の単位のトレンドは年ダミーと共線なので落とす
    w = np.column_stack([x, du, dt, tr])
    beta = np.linalg.lstsq(w, y, rcond=None)[0]
    assert fit.coef[0] == pytest.approx(beta[0], abs=1e-9)
    assert fit.k == 1 + 5 + 4


def test_fe_ols_stops_on_perfect_collinearity() -> None:
    units, times = _panel(4, 3)
    # 単位内で一定の x は within 変換で 0 になる
    x_const = np.repeat([1.0, 2.0, 3.0, 4.0], 3)
    with pytest.raises(ValueError, match="collinear"):
        fe_ols(np.arange(12.0), x_const[:, None], units, times)
    # 年だけで決まる x は年 FE と共線
    x_year = np.array([float(t) ** 2 for t in times])
    with pytest.raises(ValueError, match="collinear"):
        fe_ols(np.arange(12.0), x_year[:, None], units, times)
    # 2 列が比例
    rng = np.random.default_rng(7)
    x = rng.normal(size=12)
    with pytest.raises(ValueError, match="collinear"):
        fe_ols(np.arange(12.0), np.column_stack([x, 3 * x]), units, times)


def test_fe_ols_rejects_bad_shapes_and_nan() -> None:
    units, times = _panel(3, 3)
    with pytest.raises(ValueError):
        fe_ols(np.arange(8.0), np.ones((9, 1)), units, times)
    y = np.arange(9.0)
    y[4] = np.nan
    with pytest.raises(ValueError, match="finite"):
        fe_ols(y, np.arange(9.0)[:, None] ** 2, units, times)
    with pytest.raises(ValueError, match="duplicate"):
        fe_ols(np.arange(9.0), np.arange(9.0)[:, None] ** 2, units, [2000] * 9)


# ---- 長期差分（HC1） -----------------------------------------------------------------------------


def test_ols_hc1_matches_hand_formula() -> None:
    rng = np.random.default_rng(8)
    x = rng.normal(size=15)
    y = 1.0 + 0.3 * x + rng.normal(size=15) * (1 + np.abs(x))
    fit = ols_hc1(y, x)
    w = np.column_stack([np.ones(15), x])
    beta = np.linalg.lstsq(w, y, rcond=None)[0]
    e = y - w @ beta
    bread = np.linalg.inv(w.T @ w)
    hc1 = bread @ (w.T * e**2) @ w @ bread * 15 / (15 - 2)
    assert (fit.intercept, fit.slope) == pytest.approx(tuple(beta))
    assert fit.se_slope == pytest.approx(math.sqrt(hc1[1, 1]))
    assert fit.df == 13
    assert fit.n == 15


def test_ols_hc1_exact_line() -> None:
    x = np.array([0.0, 1.0, 2.0, 3.0])
    fit = ols_hc1(2.0 - 0.5 * x, x)
    assert fit.slope == pytest.approx(-0.5)
    assert fit.se_slope == pytest.approx(0.0, abs=1e-12)
    with pytest.raises(ValueError, match="collinear"):
        ols_hc1(x, np.ones(4))


def test_ols_robust_matches_hand_formula_and_simple_case() -> None:
    rng = np.random.default_rng(9)
    x = rng.normal(size=(20, 2))
    y = 0.5 + x @ np.array([1.0, -2.0]) + rng.normal(size=20) * (1 + np.abs(x[:, 0]))
    coef, se = ols_robust(y, x)
    w = np.column_stack([np.ones(20), x])
    beta = np.linalg.lstsq(w, y, rcond=None)[0]
    e = y - w @ beta
    bread = np.linalg.inv(w.T @ w)
    hc1 = bread @ (w.T * e**2) @ w @ bread * 20 / (20 - 3)
    assert coef == pytest.approx(beta)  # [定数項, x1, x2]
    assert se == pytest.approx(np.sqrt(np.diag(hc1)))
    # 説明変数 1 つなら ols_hc1 と一致
    one = ols_hc1(y, x[:, 0])
    c1, s1 = ols_robust(y, x[:, 0])
    assert (c1[1], s1[1]) == pytest.approx((one.slope, one.se_slope))
    with pytest.raises(ValueError, match="collinear"):
        ols_robust(y, np.column_stack([x[:, 0], 2 * x[:, 0]]))


def test_cr1_factor() -> None:
    assert cr1_factor(47, 658, 14) == pytest.approx(47 / 46 * 657 / 644)
    with pytest.raises(ValueError):
        cr1_factor(1, 10, 2)
    with pytest.raises(ValueError):
        cr1_factor(5, 10, 10)
