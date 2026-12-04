"""パネル回帰の純粋関数（H5・R4）: 二方向固定効果、クラスタ頑健分散、HC1、t 分布、判定。

外部の統計パッケージを使わず numpy だけで書く（I/O なし、乱数なし）。

二方向固定効果 `fe_ols`:
  1. 年 FE は年ダミー（最初の年を落とす）として説明変数に足す。`unit_trends=True` なら単位別の
     線形トレンド（最初の単位を落とす。全単位のトレンドの和は年ダミーと共線になるため）も足す。
  2. 被説明変数と全列を単位ごとの平均からの偏差に変換する（within 変換 = 単位 FE を除く）。
     不均衡なパネルでも、単位ダミーを入れた OLS と係数・残差が一致する（Frisch–Waugh–Lovell）。
  3. OLS。within 変換後の行列の階数が列数より小さければ（完全な多重共線）ValueError。
  4. 単位（= クラスタ）ごとのスコアの外積を足すサンドイッチ分散。
     CR0 = (Z'Z)^-1 [Σ_g Z_g' e_g e_g' Z_g] (Z'Z)^-1、
     CR1 = CR0 × G/(G−1) × (N−1)/(N−K)。K = within 変換後の列数（説明変数 ＋ 年ダミー
     ＋ 単位別トレンド）。単位 FE は within 変換で除き、クラスタの中に入れ子なので K に数えない
     （Stata の xtreg, fe vce(cluster) と同じ考え方）。単位別トレンドもクラスタに入れ子だが、
     ここでは K に数える（保守的な側）。
  区間はクラスタ数 − 1 の自由度の t 分布で作る（`ci`）。

長期差分 `ols_hc1`: 定数項つきの単回帰、HC1 = HC0 × n/(n−2)、自由度 n − 2。

t 分布 `t_cdf` / `t_ppf`: 正則化不完全ベータ関数（連分数、Lentz 法）で累積分布を計算し、
  分位点は二分法で求める。scipy は crime-japan の依存に無いので使わない。
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

_DIGITS = 9  # 判定の前に丸める桁（R1〜R3 と同じ）


# ---- t 分布 --------------------------------------------------------------------------------------


def _betacf(a: float, b: float, x: float) -> float:
    """不完全ベータ関数の連分数（Numerical Recipes の betacf、修正 Lentz 法）。"""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = tiny if abs(d) < tiny else d
    d = 1.0 / d
    h = d
    for m in range(1, 100_000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            return h
    msg = f"betacf did not converge (a={a}, b={b}, x={x})"
    raise ArithmeticError(msg)


def _ibeta(a: float, b: float, x: float) -> float:
    """正則化不完全ベータ関数 I_x(a, b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_bt = (
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    )
    bt = math.exp(ln_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _check_df(df: float) -> None:
    if not df > 0 or math.isinf(df):
        msg = f"degrees of freedom must be positive and finite, got {df}"
        raise ValueError(msg)


def t_cdf(t: float, df: float) -> float:
    """自由度 df の t 分布の累積分布関数。"""
    _check_df(df)
    if t == 0.0:
        return 0.5
    x = df / (df + t * t)
    tail = 0.5 * _ibeta(df / 2.0, 0.5, x)
    return 1.0 - tail if t > 0 else tail


def t_ppf(p: float, df: float) -> float:
    """自由度 df の t 分布の p 分位点（二分法。相対誤差 1e-15 程度まで詰める）。"""
    _check_df(df)
    if not 0.0 < p < 1.0:
        msg = f"p must be in (0, 1), got {p}"
        raise ValueError(msg)
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    lo, hi = 0.0, 1.0
    while t_cdf(hi, df) < p:
        lo, hi = hi, hi * 2.0
    for _ in range(400):
        mid = (lo + hi) / 2.0
        if mid in (lo, hi):
            break
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def ci(coef: float, se: float, df: float, level: float = 0.95) -> tuple[float, float]:
    """coef ± t_{(1+level)/2, df} × se。"""
    q = t_ppf(1.0 - (1.0 - level) / 2.0, df)
    return coef - q * se, coef + q * se


def judge_h5(lo: float, hi: float) -> str:
    """H5: 95% CI の下限 > 0 なら「不支持」（正の関連）。0 を含むか上限 < 0 なら「整合」。

    下限がちょうど 0（小数 9 桁で丸めた後）は「0 を含む」とする。
    """
    if lo > hi:
        msg = f"CI lower bound {lo} > upper bound {hi}"
        raise ValueError(msg)
    return "不支持" if round(lo, _DIGITS) > 0 else "整合"


# ---- 変換 ----------------------------------------------------------------------------------------


def _codes(groups: Sequence[Hashable]) -> tuple[NDArray[np.int64], int]:
    levels = {g: i for i, g in enumerate(sorted(set(groups), key=str))}
    return np.array([levels[g] for g in groups], dtype=np.int64), len(levels)


def within(values: Array, groups: Sequence[Hashable]) -> Array:
    """各行から、その行の属する群の平均を引く（1 次元・2 次元とも）。"""
    v = np.asarray(values, dtype=np.float64)
    if v.shape[0] != len(groups):
        msg = f"{v.shape[0]} rows but {len(groups)} group labels"
        raise ValueError(msg)
    codes, n = _codes(groups)
    counts = np.bincount(codes, minlength=n).astype(np.float64)
    if v.ndim == 1:
        means = np.bincount(codes, weights=v, minlength=n) / counts
        return v - means[codes]
    out = np.empty_like(v)
    for j in range(v.shape[1]):
        means = np.bincount(codes, weights=v[:, j], minlength=n) / counts
        out[:, j] = v[:, j] - means[codes]
    return out


def sd_decomposition(values: Array, units: Sequence[Hashable]) -> tuple[float, float, float]:
    """(全体, 単位間 between, 単位内 within) の標準偏差（Stata の xtsum と同じ定義、ddof = 1）。

    between = 単位平均の標準偏差、within = (v − 単位平均 + 全体平均) の標準偏差。
    """
    v = np.asarray(values, dtype=np.float64)
    codes, n = _codes(units)
    means = np.bincount(codes, weights=v, minlength=n) / np.bincount(codes, minlength=n)
    w = v - means[codes] + v.mean()
    return float(np.std(v, ddof=1)), float(np.std(means, ddof=1)), float(np.std(w, ddof=1))


def _dummies(labels: Sequence[Hashable], drop_first: bool = True) -> Array:
    codes, n = _codes(labels)
    d = np.zeros((len(labels), n), dtype=np.float64)
    d[np.arange(len(labels)), codes] = 1.0
    return d[:, 1:] if drop_first else d


def _check_inputs(
    y: Array, x: Array, units: Sequence[Hashable], times: Sequence[Hashable]
) -> tuple[Array, Array]:
    yv = np.asarray(y, dtype=np.float64)
    xv = np.asarray(x, dtype=np.float64)
    if xv.ndim == 1:
        xv = xv[:, None]
    n = yv.shape[0]
    if yv.ndim != 1 or xv.shape[0] != n or len(units) != n or len(times) != n:
        msg = "y, x, units, times must have the same number of rows"
        raise ValueError(msg)
    if not (np.isfinite(yv).all() and np.isfinite(xv).all()):
        msg = "y and x must be finite (no NaN / inf)"
        raise ValueError(msg)
    if len(set(zip(units, times, strict=True))) != n:
        msg = "duplicate (unit, time) rows"
        raise ValueError(msg)
    return yv, xv


def _design(
    x: Array, units: Sequence[Hashable], times: Sequence[Hashable], unit_trends: bool
) -> Array:
    cols = [x, _dummies(times)]
    if unit_trends:
        t = np.array([float(str(v)) for v in times])
        cols.append(_dummies(units) * t[:, None])
    return within(np.column_stack(cols), units)


def _full_rank(z: Array) -> None:
    if z.shape[0] <= z.shape[1] or np.linalg.matrix_rank(z) < z.shape[1]:
        msg = f"design is collinear after the within transform ({z.shape[1]} columns)"
        raise ValueError(msg)


def twoway_residual(values: Array, units: Sequence[Hashable], times: Sequence[Hashable]) -> Array:
    """単位 FE と年 FE を除いた残差（二方向 within 変換。不均衡なパネルでも正しい）。"""
    v = within(np.asarray(values, dtype=np.float64), units)
    d = within(_dummies(times), units)
    beta = np.linalg.lstsq(d, v, rcond=None)[0]
    return np.asarray(v - d @ beta, dtype=np.float64)


# ---- 推定 ----------------------------------------------------------------------------------------


def cluster_vcov(
    z: Array, e: Array, groups: Sequence[Hashable], *, n_params: int, correction: bool
) -> Array:
    """クラスタ頑健のサンドイッチ分散。correction=True で CR1（G/(G−1) × (N−1)/(N−K)）。"""
    zv = np.asarray(z, dtype=np.float64)
    ev = np.asarray(e, dtype=np.float64)
    codes, g = _codes(groups)
    scores = np.zeros((g, zv.shape[1]))
    np.add.at(scores, codes, zv * ev[:, None])
    bread = np.linalg.inv(zv.T @ zv)
    v = bread @ (scores.T @ scores) @ bread
    if correction:
        v = v * cr1_factor(g, zv.shape[0], n_params)
    return np.asarray(v, dtype=np.float64)


def cr1_factor(g: int, n: int, k: int) -> float:
    """CR1 の分散の補正係数 G/(G−1) × (N−1)/(N−K)。"""
    if g < 2 or n <= k:
        msg = f"CR1 needs G >= 2 and N > K (G={g}, N={n}, K={k})"
        raise ValueError(msg)
    return (g / (g - 1)) * ((n - 1) / (n - k))


@dataclass(frozen=True)
class Fit:
    coef: Array  # 説明変数 x の係数（年ダミー・トレンドを除く）
    vcov: Array  # CR1（単位でクラスタ）
    vcov_cr0: Array
    n: int
    clusters: int
    k: int  # within 変換後の列数（CR1 の K）

    @property
    def se(self) -> Array:
        return np.sqrt(np.diag(self.vcov))

    @property
    def se_cr0(self) -> Array:
        return np.sqrt(np.diag(self.vcov_cr0))

    @property
    def df(self) -> int:
        return self.clusters - 1

    def ci(self, j: int = 0, level: float = 0.95) -> tuple[float, float]:
        return ci(float(self.coef[j]), float(self.se[j]), self.df, level)


def fe_ols(
    y: Array,
    x: Array,
    units: Sequence[Hashable],
    times: Sequence[Hashable],
    *,
    unit_trends: bool = False,
) -> Fit:
    """y ~ x + 単位 FE + 年 FE（＋単位別線形トレンド）、単位でクラスタした頑健分散。"""
    yv, xv = _check_inputs(y, x, units, times)
    z = _design(xv, units, times, unit_trends)
    _full_rank(z)
    yw = within(yv, units)
    beta = np.linalg.solve(z.T @ z, z.T @ yw)
    e = yw - z @ beta
    p = xv.shape[1]
    k = z.shape[1]
    v1 = cluster_vcov(z, e, units, n_params=k, correction=True)
    v0 = cluster_vcov(z, e, units, n_params=k, correction=False)
    return Fit(
        coef=np.asarray(beta[:p], dtype=np.float64),
        vcov=v1[:p, :p],
        vcov_cr0=v0[:p, :p],
        n=yv.shape[0],
        clusters=len(set(units)),
        k=k,
    )


@dataclass(frozen=True)
class SimpleFit:
    intercept: float
    slope: float
    se_slope: float  # HC1
    n: int

    @property
    def df(self) -> int:
        return self.n - 2

    def ci(self, level: float = 0.95) -> tuple[float, float]:
        return ci(self.slope, self.se_slope, self.df, level)


def ols_hc1(y: Array, x: Array) -> SimpleFit:
    """y = a + b x の OLS と、不均一分散に頑健な HC1 標準誤差。"""
    yv = np.asarray(y, dtype=np.float64)
    xv = np.asarray(x, dtype=np.float64)
    n = yv.shape[0]
    if xv.shape != (n,):
        msg = "x and y must be 1-d with the same length"
        raise ValueError(msg)
    w = np.column_stack([np.ones(n), xv])
    _full_rank(w)
    beta = np.linalg.solve(w.T @ w, w.T @ yv)
    e = yv - w @ beta
    bread = np.linalg.inv(w.T @ w)
    v = bread @ (w.T * e**2) @ w @ bread * n / (n - 2)
    return SimpleFit(
        intercept=float(beta[0]),
        slope=float(beta[1]),
        se_slope=float(math.sqrt(max(v[1, 1], 0.0))),
        n=n,
    )


def ols_robust(y: Array, x: Array) -> tuple[Array, Array]:
    """定数項つき OLS（説明変数は 1 列以上）の係数と HC1 標準誤差。返す配列の先頭が定数項。"""
    yv = np.asarray(y, dtype=np.float64)
    xv = np.asarray(x, dtype=np.float64)
    if xv.ndim == 1:
        xv = xv[:, None]
    n = yv.shape[0]
    if yv.ndim != 1 or xv.shape[0] != n:
        msg = "x and y must have the same number of rows"
        raise ValueError(msg)
    w = np.column_stack([np.ones(n), xv])
    _full_rank(w)
    beta = np.linalg.solve(w.T @ w, w.T @ yv)
    e = yv - w @ beta
    bread = np.linalg.inv(w.T @ w)
    v = bread @ (w.T * e**2) @ w @ bread * n / (n - w.shape[1])
    return np.asarray(beta, dtype=np.float64), np.sqrt(np.clip(np.diag(v), 0.0, None))
