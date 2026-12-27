"""R4: 「言語化」の検索指数の折れ点と、コロナ禍・生成 AI の時期との照合（H4）。記述のみ。

事前登録: design/themes/gengoka-trend.md（2026-12-13）。
  H4(a)  H1 の離陸年が 2019 年以前なら「コロナ禍（2020 年）と生成 AI（2022 年 11 月以降）は
         増え始めのきっかけではない」と整合。2020〜2021 年なら「コロナ禍の時期と合う」、
         2022 年以降なら「生成 AI の時期と合う」と書く。
  H4(b)  検索指数の 12 か月移動平均の対数に、折れ点 1 つの連続な区分線形を当て、残差平方和が
         最小になる月を折れ点とする（2005-01〜2025-12、端の 24 か月は折れ点の候補にしない）。
         折れ点が 2020-03〜2021-03 なら「コロナ禍の時期と合う」、2022-11〜2023-12 なら
         「生成 AI の時期と合う」、どちらでもなければ「どちらの時期とも合わない」。
         折れ点 2 つの版を併記する。
  追記 2026-12-13  2022-01 に集計方法の変更があったとされ、折れ点がこの月の前後 3 か月に
         入った場合は「集計方法の変更と区別できない」と書く。
  追記 2026-12-14  設計者は取り込みの前に CSV の値を全部見た。定義と判定の窓は変えない。
  時期が合うことは原因であることを意味しない。

設計書に定めが無く、このスクリプトで決めたこと（report に書く）。
1〜6 は折れ点の当てはめを一度も計算する前に決めた。ただし分析者は、依頼の文面で系列の形
（2004〜2010 年が高く、2013〜2019 年が低く、その後に上がる）を知らされていた。
  1. 主仕様の 12 か月移動平均は後ろ向き（t−11 … t の単純平均を月 t の値とする）。
     2005-01 の値には 2004-02〜2004-12 の月を使う（データが 2004-01 から始まり、
     当てはめの期間が 2005-01 から始まるので、2004 年を窓の助走に使う読み方）。
  2. 併記 A: 後ろ向きの移動平均を 2005-01〜2025-12 の月だけで作る（2004 年を使わない）。
     最初の値は 2005-12 になるので、当てはめの期間は 2005-12〜2025-12、候補は端の 24 か月を
     除いた 2007-12〜2023-12。
  3. 併記 B: 中心化した 2×12 移動平均（t−6 と t+6 に 1/24、t−5 … t+5 に 1/12）。
     2026 年の月は使わないので、当てはめの期間は 2005-01〜2025-06、候補は 2007-01〜2023-06
     （生成 AI の窓 2022-11〜2023-12 の後半は候補に入らない）。後ろ向きの移動平均は元の系列の
     変化より約 5.5 か月遅れて動くので、時期のずれを見るために置く。
  4. 「端の 24 か月」は、当てはめに使う月の列の最初の 24 か月と最後の 24 か月とする。
     折れ点の月 = 傾きが変わる月（その月までが前の傾き、その月からが後の傾き）。
  5. 折れ点 2 つの版: 候補の月の組（k1 < k2、間隔の下限なし）を総当たりにする。
     2 つの折れ点それぞれに判定の窓と 2022-01 の規則を当てる（判定は折れ点 1 つの版で決まる）。
  6. 残差平方和が並んだら早い月（組）を採る。比較の前に小数 12 桁で丸める。
     傾きの年率 = 月の傾き × 12（対数の差）と、exp(月の傾き × 12) − 1（% / 年）。
  7. 値 0 の月: 実データに 0 の月は無い（stdout に出す）。移動平均が 0 以下なら対数は止まる。

探索的（事後追加、判定に使わない。依頼の時点で足すことを決めた。分析者は系列の形を知らされた後、
当てはめを計算する前。事前登録には無い）:
  - 2015-01〜2025-12 だけに当てた折れ点 1 つの版（候補 2017-01〜2023-12）と、
    同じ期間の折れ点 2 つの版（折れ点 2 つの版は、主仕様の当てはめの結果を見た後、
    スクリプトの最初の実行の前に足した）。
  - 候補の月ごとの残差平方和の曲線（図）と、各窓の中で最小の月と、最小値との差。
  - 年別の平均の表（2004〜2025 年、2026 年は 11 か月の参考）。

H4(a) は R1 の関数（book_series, takeoff）で離陸年を計算し直す。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と
data/staged/google_trends/monthly.parquet。乱数・現在時刻なし。最小二乗は numpy.linalg.lstsq。

    uv run python -m theme_gengoka_trend.analysis.a20261214_r4_search \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]

純粋関数（add_months, month_range, trailing_ma, centered_ma_2x12, log_series, candidates,
fit_one_break, fit_two_breaks, judge_window, near_2022_01, judge_h4a, annual_means）は
tests/test_analysis_r4.py で検証する。
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    INK,
    MUTED,
    ROOT_DIR,
    SERIES,
    THEME_DIR,
    _head,
    _plt,
    _style,
    _y,
    book_series,
    takeoff,
)
from theme_gengoka_trend.terms import TARGET

Month = tuple[int, int]

FIT_SPAN: tuple[Month, Month] = ((2005, 1), (2025, 12))
DATA_START: Month = (2004, 1)
EDGE = 24
COVID: tuple[Month, Month] = ((2020, 3), (2021, 3))
GENAI: tuple[Month, Month] = ((2022, 11), (2023, 12))
METHOD_CHANGE: Month = (2022, 1)
METHOD_CHANGE_RADIUS = 3
EXPLORE_SPAN: tuple[Month, Month] = ((2015, 1), (2025, 12))

NO_MATCH = "どちらの時期とも合わない"
COVID_MATCH = "コロナ禍の時期と合う"
GENAI_MATCH = "生成 AI の時期と合う"
METHOD_NOTE = "集計方法の変更と区別できない"

SOURCE_TEXT = (
    "Data source: Google Trends (https://www.google.com/trends)。地域 = 日本、ウェブ検索、"
    "語 = 「言語化」、2026-12-14 に著者が画面から保存した CSV 1 本を加工して作成"
)
GRID = "#e5e5e5"

_SSR_DIGITS = 12


# ---- months -------------------------------------------------------------------------------------


def add_months(m: Month, k: int) -> Month:
    i = m[0] * 12 + (m[1] - 1) + k
    return (i // 12, i % 12 + 1)


def month_range(a: Month, b: Month) -> list[Month]:
    n = (b[0] - a[0]) * 12 + (b[1] - a[1])
    return [add_months(a, i) for i in range(n + 1)]


def fmt(m: Month) -> str:
    return f"{m[0]}-{m[1]:02d}"


def _consecutive(series: Mapping[Month, float]) -> list[Month]:
    ms = sorted(series)
    if not ms or ms != month_range(ms[0], ms[-1]):
        msg = "months must be consecutive"
        raise ValueError(msg)
    return ms


# ---- moving averages / log ----------------------------------------------------------------------


def trailing_ma(series: Mapping[Month, float], window: int = 12) -> dict[Month, float]:
    """後ろ向きの移動平均（t−window+1 … t）。窓が全部そろう月だけ返す。"""
    ms = _consecutive(series)
    v = [float(series[m]) for m in ms]
    return {ms[i]: sum(v[i - window + 1 : i + 1]) / window for i in range(window - 1, len(ms))}


def centered_ma_2x12(series: Mapping[Month, float]) -> dict[Month, float]:
    """中心化した 2×12 移動平均。t±6 に 1/24、t−5 … t+5 に 1/12。窓が全部そろう月だけ。"""
    ms = _consecutive(series)
    v = [float(series[m]) for m in ms]
    out: dict[Month, float] = {}
    for i in range(6, len(ms) - 6):
        out[ms[i]] = (v[i - 6] / 2 + sum(v[i - 5 : i + 6]) + v[i + 6] / 2) / 12
    return out


def log_series(series: Mapping[Month, float]) -> dict[Month, float]:
    """自然対数。0 以下の値があれば止まる（補完しない）。"""
    bad = [fmt(m) for m, v in series.items() if not v > 0]
    if bad:
        msg = f"values not positive at {bad}"
        raise ValueError(msg)
    return {m: math.log(v) for m, v in series.items()}


def candidates(months: Sequence[Month], edge: int = EDGE) -> list[Month]:
    """折れ点の候補: 月の列の最初の edge か月と最後の edge か月を除いた月。"""
    return list(months[edge : len(months) - edge])


# ---- piecewise linear fits ----------------------------------------------------------------------


def _ssr(x: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray]:
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    r = y - x @ beta
    return float(r @ r), beta


@dataclass(frozen=True)
class OneBreak:
    months: list[Month]
    best: Month
    ssr: dict[Month, float]  # 候補の月 → 残差平方和
    ssr_best: float
    runner_up: Month
    ssr_runner_up: float
    intercept: float
    slope_before: float  # 対数 / 月
    slope_after: float  # 対数 / 月
    fitted: dict[Month, float]


def fit_one_break(y: Mapping[Month, float], edge: int = EDGE) -> OneBreak:
    """y = a + b·i + c·max(0, i − i_k) を候補の月 k ごとに最小二乗で当て、残差平方和が最小の k。"""
    ms = _consecutive(y)
    yv = np.array([float(y[m]) for m in ms])
    t = np.arange(len(ms), dtype=float)
    ssr: dict[Month, float] = {}
    for k in candidates(ms, edge):
        ik = ms.index(k)
        x = np.column_stack([np.ones_like(t), t, np.maximum(0.0, t - ik)])
        ssr[k] = _ssr(x, yv)[0]
    order = sorted(ssr, key=lambda k: (round(ssr[k], _SSR_DIGITS), k))
    best = order[0]
    ib = ms.index(best)
    x = np.column_stack([np.ones_like(t), t, np.maximum(0.0, t - ib)])
    _, beta = _ssr(x, yv)
    fitted = x @ beta
    return OneBreak(
        months=ms,
        best=best,
        ssr=ssr,
        ssr_best=ssr[best],
        runner_up=order[1],
        ssr_runner_up=ssr[order[1]],
        intercept=float(beta[0]),
        slope_before=float(beta[1]),
        slope_after=float(beta[1] + beta[2]),
        fitted={m: float(f) for m, f in zip(ms, fitted, strict=True)},
    )


@dataclass(frozen=True)
class TwoBreaks:
    months: list[Month]
    best: tuple[Month, Month]
    ssr: dict[tuple[Month, Month], float]
    ssr_best: float
    runner_up: tuple[Month, Month]
    ssr_runner_up: float
    slopes: tuple[float, float, float]  # 対数 / 月（前・間・後）
    fitted: dict[Month, float]


def fit_two_breaks(y: Mapping[Month, float], edge: int = EDGE) -> TwoBreaks:
    """折れ点 2 つ（k1 < k2、どちらも候補の月）の連続な区分線形を総当たりで当てる。"""
    ms = _consecutive(y)
    yv = np.array([float(y[m]) for m in ms])
    t = np.arange(len(ms), dtype=float)
    c = candidates(ms, edge)
    idx = {m: ms.index(m) for m in c}
    ssr: dict[tuple[Month, Month], float] = {}
    one = np.ones_like(t)
    for a_i, a in enumerate(c):
        ha = np.maximum(0.0, t - idx[a])
        for b in c[a_i + 1 :]:
            x = np.column_stack([one, t, ha, np.maximum(0.0, t - idx[b])])
            ssr[(a, b)] = _ssr(x, yv)[0]
    order = sorted(ssr, key=lambda k: (round(ssr[k], _SSR_DIGITS), k))
    a, b = order[0]
    x = np.column_stack([one, t, np.maximum(0.0, t - idx[a]), np.maximum(0.0, t - idx[b])])
    _, beta = _ssr(x, yv)
    fitted = x @ beta
    s0 = float(beta[1])
    return TwoBreaks(
        months=ms,
        best=(a, b),
        ssr=ssr,
        ssr_best=ssr[(a, b)],
        runner_up=order[1],
        ssr_runner_up=ssr[order[1]],
        slopes=(s0, s0 + float(beta[2]), s0 + float(beta[2]) + float(beta[3])),
        fitted={m: float(f) for m, f in zip(ms, fitted, strict=True)},
    )


# ---- judgements ---------------------------------------------------------------------------------


def _inside(m: Month, w: tuple[Month, Month]) -> bool:
    return w[0] <= m <= w[1]


def judge_window(m: Month) -> str:
    if _inside(m, COVID):
        return COVID_MATCH
    if _inside(m, GENAI):
        return GENAI_MATCH
    return NO_MATCH


def near_2022_01(m: Month) -> bool:
    """折れ点が 2022-01 の前後 3 か月（2021-10〜2022-04）に入るか。"""
    w = (
        add_months(METHOD_CHANGE, -METHOD_CHANGE_RADIUS),
        add_months(METHOD_CHANGE, METHOD_CHANGE_RADIUS),
    )
    return _inside(m, w)


def judge_h4a(year: int | None) -> str:
    if year is None:
        return "離陸年が無い（設計書に定めが無い）"
    if year <= 2019:
        return "コロナ禍と生成 AI は増え始めのきっかけではない、と整合"
    if year <= 2021:
        return COVID_MATCH
    return GENAI_MATCH


def annual_means(series: Mapping[Month, float]) -> dict[int, tuple[float, int]]:
    """年 → (月の値の単純平均, 月の数)。"""
    by: dict[int, list[float]] = {}
    for m in sorted(series):
        by.setdefault(m[0], []).append(float(series[m]))
    return {y: (sum(v) / len(v), len(v)) for y, v in by.items()}


def per_year(slope: float) -> tuple[float, float]:
    """月の対数の傾き → (対数 / 年, % / 年)。"""
    return slope * 12, (math.exp(slope * 12) - 1) * 100


# ---- data ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SearchData:
    monthly: dict[Month, float]  # mart（partial を除く）
    staged: pl.DataFrame


def load_search(data_dir: Path) -> tuple[pl.DataFrame, SearchData]:
    panel = pl.read_parquet(data_dir / "marts" / "gengoka_trend_panel.parquet")
    staged = pl.read_parquet(data_dir / "staged" / "google_trends" / "monthly.parquet")
    s = panel.filter(
        (pl.col("corpus") == "search")
        & (pl.col("metric") == "index")
        & (pl.col("term") == TARGET)
        & (pl.col("segment") == "all")
    )
    if s.filter(pl.col("month") == 0).height:
        msg = "search rows with month = 0"
        raise ValueError(msg)
    monthly: dict[Month, float] = {}
    for r in s.iter_rows(named=True):
        m = (int(r["year"]), int(r["month"]))
        if m in monthly:
            msg = f"{fmt(m)}: two rows in the mart"
            raise ValueError(msg)
        monthly[m] = float(r["value"])
    _consecutive(monthly)
    # mart = staged の partial でない行
    st = {
        (int(r["year"]), int(r["month"])): float(r["value"])
        for r in staged.filter(~pl.col("partial")).iter_rows(named=True)
    }
    if st != monthly:
        msg = "mart search rows != staged non-partial rows"
        raise ValueError(msg)
    return panel, SearchData(monthly, staged)


# ---- figures ------------------------------------------------------------------------------------


def _x(m: Month) -> float:
    return m[0] + (m[1] - 1) / 12


def _bands(ax: Any) -> None:
    ax.axvspan(_x(COVID[0]), _x(add_months(COVID[1], 1)), color="#fde3d3", zorder=0)
    ax.axvspan(_x(GENAI[0]), _x(add_months(GENAI[1], 1)), color="#d8ecf9", zorder=0)
    ax.axvline(_x(METHOD_CHANGE), color=MUTED, linewidth=0.9, linestyle=":")


def _band_legend() -> list[Any]:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    handles = [
        Patch(color="#fde3d3", label="コロナ禍の窓 2020-03〜2021-03"),
        Patch(color="#d8ecf9", label="生成 AI の窓 2022-11〜2023-12"),
        Line2D([], [], color=MUTED, linestyle=":", label="2022-01（集計方法の変更とされる月）"),
    ]
    return handles


def fig_index(
    raw: Mapping[Month, float],
    main_ma: Mapping[Month, float],
    centered: Mapping[Month, float],
    path: Path,
) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    _bands(ax)
    ms = sorted(raw)
    ax.plot(
        [_x(m) for m in ms],
        [raw[m] for m in ms],
        color="#b5b5b5",
        linewidth=0.8,
        label=f"月次の指数（{fmt(ms[0])}〜{fmt(ms[-1])}、n = {len(ms)} か月）",
    )
    mm = sorted(main_ma)
    ax.plot(
        [_x(m) for m in mm],
        [main_ma[m] for m in mm],
        color=SERIES[0],
        linewidth=1.8,
        label="12 か月移動平均（後ろ向き、主仕様）",
    )
    cm = sorted(centered)
    ax.plot(
        [_x(m) for m in cm],
        [centered[m] for m in cm],
        color=SERIES[1],
        linewidth=1.1,
        linestyle="--",
        label="2×12 中心化移動平均（併記 B）",
    )
    ax.axvspan(_x((2026, 1)), _x((2026, 12)), color="#f1f1f1", zorder=0)
    ax.set_xlim(_x((2004, 1)), _x((2026, 12)))
    ax.set_ylim(bottom=0)
    ax.set_ylabel("検索指数（期間内の最大の月 = 100、相対値）", fontsize=8, color=INK)
    ax.set_xlabel(
        "年月（灰色の右端 = 2026 年、判定の期間 2005-01〜2025-12 の外。"
        "2026-12 は月の途中なので除外）",
        fontsize=7.5,
    )
    _style(ax)
    h, _ = ax.get_legend_handles_labels()
    ax.legend(handles=h + _band_legend(), fontsize=7, frameon=False, loc="upper center", ncol=2)
    ax.set_title("「言語化」の検索指数（Google Trends、日本、月次）", fontsize=10, loc="left")
    fig.text(0.01, 0.01, SOURCE_TEXT, fontsize=5.8, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_fit(logy: Mapping[Month, float], one: OneBreak, two: TwoBreaks, path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    _bands(ax)
    ms = sorted(logy)
    ax.plot(
        [_x(m) for m in ms],
        [logy[m] for m in ms],
        color=INK,
        linewidth=1.4,
        label=f"12 か月移動平均（後ろ向き）の自然対数（n = {len(ms)} か月）",
    )
    ax.plot(
        [_x(m) for m in ms],
        [one.fitted[m] for m in ms],
        color=SERIES[0],
        linewidth=1.4,
        label=f"折れ点 1 つ（判定）: {fmt(one.best)}",
    )
    ax.plot(
        [_x(m) for m in ms],
        [two.fitted[m] for m in ms],
        color=SERIES[2],
        linewidth=1.2,
        linestyle="--",
        label=f"折れ点 2 つ（併記）: {fmt(two.best[0])}, {fmt(two.best[1])}",
    )
    ax.plot([_x(one.best)], [one.fitted[one.best]], "o", color=SERIES[0], markersize=6)
    for k in two.best:
        ax.plot([_x(k)], [two.fitted[k]], "s", color=SERIES[2], markersize=5)
    c = candidates(ms)
    ax.axvspan(_x(ms[0]), _x(c[0]), color="#f1f1f1", zorder=0)
    ax.axvspan(_x(add_months(c[-1], 1)), _x(add_months(ms[-1], 1)), color="#f1f1f1", zorder=0)
    ax.set_xlim(_x((2004, 7)), _x((2026, 6)))
    ax.set_xticks([2005, 2010, 2015, 2020, 2025])
    ax.set_ylabel("ln（12 か月移動平均の検索指数）", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年月（当てはめ {fmt(ms[0])}〜{fmt(ms[-1])}。灰色 = 端の 24 か月で折れ点の候補にしない）",
        fontsize=7.5,
    )
    _style(ax)
    h, _ = ax.get_legend_handles_labels()
    ax.legend(handles=h + _band_legend(), fontsize=7, frameon=False, loc="upper center", ncol=2)
    ax.set_title("検索指数の対数と連続な区分線形の当てはめ（主仕様）", fontsize=10, loc="left")
    fig.text(0.01, 0.01, SOURCE_TEXT, fontsize=5.8, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_ssr(fits: Sequence[tuple[str, OneBreak]], path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    _bands(ax)
    styles = [("-", 1.6), ("--", 1.0), (":", 1.2), ("-.", 1.0)]
    for i, (name, f) in enumerate(fits):
        ks = sorted(f.ssr)
        ls, lw = styles[i % len(styles)]
        ax.plot(
            [_x(k) for k in ks],
            [f.ssr[k] for k in ks],
            color=SERIES[i],
            linestyle=ls,
            linewidth=lw,
            label=f"{name}（最小 {fmt(f.best)}、候補 {len(ks)} か月）",
        )
        ax.plot([_x(f.best)], [f.ssr_best], "o", color=SERIES[i], markersize=4)
    ax.set_xlim(_x((2006, 7)), _x((2024, 6)))
    ax.set_ylim(bottom=0)
    ax.set_ylabel("残差平方和（対数の単位の 2 乗）", fontsize=8, color=INK)
    ax.set_xlabel(
        "折れ点の候補の月（折れ点 1 つの当てはめ。探索的 2015–2025 は当てはめの月数が違い、"
        "縦の大きさは他と比べられない）",
        fontsize=7.5,
    )
    _style(ax)
    h, _ = ax.get_legend_handles_labels()
    ax.legend(
        handles=h + _band_legend(),
        fontsize=6.8,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(0.36, 1.0),
    )
    ax.set_title(
        "候補の月ごとの残差平方和（探索的、判定は最小の月だけで決まる）", fontsize=10, loc="left"
    )
    fig.text(0.01, 0.01, SOURCE_TEXT, fontsize=5.8, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing -----------------------------------------------------------------------------------


def _slope(s: float) -> str:
    lp, pct = per_year(s)
    return f"{lp:+.4f} / 年（{pct:+.1f}% / 年）"


def _verdict(m: Month) -> str:
    v = judge_window(m)
    return f"{v}。{METHOD_NOTE}" if near_2022_01(m) else v


def _window_best(f: OneBreak, w: tuple[Month, Month]) -> str:
    inside = [k for k in f.ssr if _inside(k, w)]
    if not inside:
        return "候補なし"
    k = min(inside, key=lambda m: (round(f.ssr[m], _SSR_DIGITS), m))
    return f"{fmt(k)}（{f.ssr[k]:.6f}、最小との差 +{f.ssr[k] - f.ssr_best:.6f}）"


def _print_one(name: str, f: OneBreak) -> None:
    c = sorted(f.ssr)
    print(f"\n### {name}")
    print(f"- 当てはめの期間: {fmt(f.months[0])}〜{fmt(f.months[-1])}（{len(f.months)} か月）")
    print(f"- 候補: {fmt(c[0])}〜{fmt(c[-1])}（{len(c)} か月）")
    print(f"- 折れ点: **{fmt(f.best)}** → {_verdict(f.best)}")
    print(f"- 前の傾き: {_slope(f.slope_before)}")
    print(f"- 後の傾き: {_slope(f.slope_after)}")
    print(f"- 残差平方和: {f.ssr_best:.6f}")
    print(
        f"- 次点: {fmt(f.runner_up)}（{f.ssr_runner_up:.6f}、"
        f"差 +{f.ssr_runner_up - f.ssr_best:.6f}）"
    )
    print(f"- 2022-01 の前後 3 か月（2021-10〜2022-04）に入るか: {near_2022_01(f.best)}")
    print(f"- 参考: コロナ禍の窓の中で最小の月: {_window_best(f, COVID)}")
    print(f"- 参考: 生成 AI の窓の中で最小の月: {_window_best(f, GENAI)}")
    top = sorted(f.ssr, key=lambda m: (round(f.ssr[m], _SSR_DIGITS), m))[:5]
    print("- 残差平方和の小さい順に 5 か月: " + "、".join(f"{fmt(k)} {f.ssr[k]:.6f}" for k in top))


def _print_two(name: str, f: TwoBreaks, one: OneBreak) -> None:
    a, b = f.best
    print(f"\n### {name}")
    print(f"- 当てはめの期間: {fmt(f.months[0])}〜{fmt(f.months[-1])}（{len(f.months)} か月）")
    print(f"- 候補の組: {len(f.ssr)} 組（k1 < k2、どちらも候補の月）")
    print(f"- 折れ点: **{fmt(a)}** と **{fmt(b)}**")
    print(f"  - {fmt(a)} → {_verdict(a)}（2022-01 の前後 3 か月: {near_2022_01(a)}）")
    print(f"  - {fmt(b)} → {_verdict(b)}（2022-01 の前後 3 か月: {near_2022_01(b)}）")
    print(f"- 傾き: 前 {_slope(f.slopes[0])}")
    print(f"        間 {_slope(f.slopes[1])}")
    print(f"        後 {_slope(f.slopes[2])}")
    print(
        f"- 残差平方和: {f.ssr_best:.6f}（折れ点 1 つの {one.ssr_best:.6f} の "
        f"{f.ssr_best / one.ssr_best:.3f} 倍）"
    )
    ra, rb = f.runner_up
    print(
        f"- 次点の組: {fmt(ra)}・{fmt(rb)}（{f.ssr_runner_up:.6f}、"
        f"差 +{f.ssr_runner_up - f.ssr_best:.6f}）"
    )


# ---- main ---------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    fig_dir: Path = args.fig_dir
    panel, sd = load_search(args.data_dir)
    m_all = sd.monthly
    st = sd.staged

    print("# R4 「言語化」の検索指数の折れ点と、コロナ禍・生成 AI の時期との照合（2026-12-14）")
    print(
        f"gengoka_trend_panel {panel.height} rows（うち search {len(m_all)}、"
        f"books {panel.filter(pl.col('corpus') == 'books').height}、"
        f"articles {panel.filter(pl.col('corpus') == 'articles').height}）"
    )
    print(f"staged google_trends/monthly {st.height} rows")
    print(SOURCE_TEXT)

    # ---- データ
    print("\n## データの範囲")
    ms = sorted(m_all)
    print(f"- mart の検索の行: {fmt(ms[0])}〜{fmt(ms[-1])}（{len(ms)} か月、欠けなし）")
    print(f"- staged の raw_name: {sorted(st['raw_name'].unique().to_list())}")
    print(f"- staged の saved_at: {sorted(st['saved_at'].unique().to_list())}")
    part = st.filter(pl.col("partial"))
    print(
        "- partial（mart に入れない）: "
        + "、".join(
            f"{r['year']}-{r['month']:02d} 値 {r['value']}" for r in part.iter_rows(named=True)
        )
    )
    print("- 照合: mart の検索の行 = staged の partial でない行（一致）")
    vals = list(m_all.values())
    zeros = [fmt(m) for m in ms if m_all[m] == 0]
    print(
        f"- 値の範囲: 最小 {min(vals):.0f}、最大 {max(vals):.0f}。"
        f"値 0 の月: {len(zeros)}（{zeros if zeros else 'なし'}）"
    )
    mx = [fmt(m) for m in ms if m_all[m] == max(vals)]
    print(f"- 値 100 の月: {mx}")
    in_fit = {m: v for m, v in m_all.items() if FIT_SPAN[0] <= m <= FIT_SPAN[1]}
    print(f"- 判定の期間 {fmt(FIT_SPAN[0])}〜{fmt(FIT_SPAN[1])}: {len(in_fit)} か月")

    # ---- 年別の平均
    print("\n## 年別の平均（月次の指数の単純平均）")
    am = annual_means(m_all)
    _head("年", "月の数", "平均", "最小", "最大")
    for y in sorted(am):
        yv = [m_all[m] for m in ms if m[0] == y]
        note = "（参考、判定の期間外）" if y == 2026 else ""
        print(f"| {y}{note} | {am[y][1]} | {am[y][0]:.2f} | {min(yv):.0f} | {max(yv):.0f} |")

    print("\n## 2019〜2020 年の月次の値（記述、判定に使わない。方法論レビューの指摘で追加）")
    for y in (2019, 2020):
        yms = month_range((y, 1), (y, 12))
        print(f"- {y}: " + "、".join(f"{m[1]} 月 {m_all[m]:.0f}" for m in yms))

    print("\n## 2022-01 の前後 6 か月の月次の値（記述、判定に使わない）")
    print("| 年月 | " + " | ".join(fmt(m) for m in month_range((2021, 7), (2022, 6))) + " |")
    print("|---|" + "---|" * 12)
    print(
        "| 指数 | "
        + " | ".join(f"{m_all[m]:.0f}" for m in month_range((2021, 7), (2022, 6)))
        + " |"
    )
    pre = [m_all[m] for m in month_range((2021, 1), (2021, 12))]
    post = [m_all[m] for m in month_range((2022, 1), (2022, 12))]
    print(
        f"- 2021 年の 12 か月の平均 {sum(pre) / 12:.2f}、"
        f"2022 年の 12 か月の平均 {sum(post) / 12:.2f}"
    )

    # ---- 系列
    upto_2025 = {m: v for m, v in m_all.items() if m <= FIT_SPAN[1]}
    ma_main = {m: v for m, v in trailing_ma(upto_2025).items() if m >= FIT_SPAN[0]}
    ma_a = trailing_ma(in_fit)
    ma_b = {m: v for m, v in centered_ma_2x12(upto_2025).items() if m >= FIT_SPAN[0]}
    log_main, log_a, log_b = log_series(ma_main), log_series(ma_a), log_series(ma_b)
    print("\n## 12 か月移動平均（主仕様 = 後ろ向き）")
    print(f"- 期間: {fmt(min(ma_main))}〜{fmt(max(ma_main))}（{len(ma_main)} か月）")
    lo = min(ma_main, key=lambda m: (ma_main[m], m))
    hi = max(ma_main, key=lambda m: (ma_main[m], m))
    print(f"- 最小: {fmt(lo)} {ma_main[lo]:.3f}、最大: {fmt(hi)} {ma_main[hi]:.3f}")
    for m in [
        (2005, 1),
        (2010, 12),
        (2015, 12),
        (2019, 12),
        (2020, 12),
        (2021, 12),
        (2022, 12),
        (2023, 12),
        (2024, 12),
        (2025, 12),
    ]:
        print(f"  - {fmt(m)}: {ma_main[m]:.3f}")
    blo = min(ma_b, key=lambda m: (ma_b[m], m))
    print(f"- 併記 B（2×12 中心化）の最小: {fmt(blo)} {ma_b[blo]:.3f}")

    # ---- H4(b)
    one_main = fit_one_break(log_main)
    print("\n## H4(b) 判定: 折れ点 1 つ（主仕様）")
    _print_one("主仕様: 後ろ向き 12 か月移動平均（2004 年の月を窓に使う）", one_main)
    print(f"\n**H4(b) の判定: {_verdict(one_main.best)}**")

    print("\n## 併記: 移動平均の窓の取り方を変えた版（折れ点 1 つ）")
    one_a = fit_one_break(log_a)
    one_b = fit_one_break(log_b)
    _print_one("併記 A: 後ろ向き、2005-01〜2025-12 の月だけで作る", one_a)
    _print_one("併記 B: 2×12 中心化（2026 年の月は使わない）", one_b)

    print("\n## 併記（設計書）: 折れ点 2 つ")
    two_main = fit_two_breaks(log_main)
    _print_two("主仕様の系列", two_main, one_main)
    two_a = fit_two_breaks(log_a)
    _print_two("併記 A の系列", two_a, one_a)
    two_b = fit_two_breaks(log_b)
    _print_two("併記 B の系列", two_b, one_b)

    print("\n## 探索的（事後追加、判定に使わない）: 2015-01〜2025-12 だけに当てた折れ点 1 つ")
    log_e = {m: v for m, v in log_main.items() if EXPLORE_SPAN[0] <= m <= EXPLORE_SPAN[1]}
    one_e = fit_one_break(log_e)
    _print_one("主仕様の系列を 2015-01〜2025-12 に絞る", one_e)
    two_e = fit_two_breaks(log_e)
    _print_two("同じ期間で折れ点 2 つ", two_e, one_e)

    # ---- まとめ
    print("\n## まとめ（折れ点と時期の窓）")
    _head(
        "版", "折れ点", "窓の判定", "2022-01 ±3 か月", "前の傾き（対数/年）", "後の傾き（対数/年）"
    )
    rows: list[tuple[str, OneBreak]] = [
        ("**主仕様（判定）**", one_main),
        ("併記 A", one_a),
        ("併記 B", one_b),
        ("探索的 2015–2025", one_e),
    ]
    for name, f in rows:
        print(
            f"| {name} | {fmt(f.best)} | {judge_window(f.best)} | {near_2022_01(f.best)} "
            f"| {per_year(f.slope_before)[0]:+.4f} | {per_year(f.slope_after)[0]:+.4f} |"
        )
    _head("版（折れ点 2 つ）", "折れ点 1", "窓 1", "折れ点 2", "窓 2", "2022-01 ±3 か月")
    for name, t2 in [
        ("主仕様", two_main),
        ("併記 A", two_a),
        ("併記 B", two_b),
        ("探索的 2015–2025", two_e),
    ]:
        a, b = t2.best
        print(
            f"| {name} | {fmt(a)} | {judge_window(a)} | {fmt(b)} | {judge_window(b)} "
            f"| {near_2022_01(a)} / {near_2022_01(b)} |"
        )

    # ---- H4(a)
    print("\n## H4(a): H1 の離陸年（R1 の関数で計算し直した）")
    s = book_series(panel)
    h, tot = s.hits[TARGET], s.total
    versions = [
        ("主仕様（R1、代替定義 年 5 件）", takeoff(h, tot)),
        ("3 年移動平均（中心化、R1 の頑健性）", takeoff(h, tot, smooth="centered")),
        ("基準期 2000–2009 年（R1 の頑健性）", takeoff(h, tot, base=(2000, 2009))),
        ("2024 年まで（R1 の頑健性）", takeoff(h, tot, end=2024)),
        ("比率の定義を当てた場合（R1 の参考、探索的）", takeoff(h, tot, force="ratio")),
    ]
    _head("版", "定義", "離陸年", "H4(a) の文言")
    for name, t in versions:
        rule = "比率" if t.rule == "ratio" else "代替定義（年 5 件）"
        print(f"| {name} | {rule} | {_y(t.year)} | {judge_h4a(t.year)} |")
    print(f"\n**H4(a) の判定（主仕様）: {judge_h4a(versions[0][1].year)}**")
    print("「言語化」の図書の冊数: " + "、".join(f"{y} {h[y]}" for y in range(2016, 2026)))

    # ---- figures
    fig_index(
        {m: v for m, v in m_all.items()},
        ma_main,
        ma_b,
        fig_dir / "r4_search_index.png",
    )
    fig_fit(log_main, one_main, two_main, fig_dir / "r4_piecewise.png")
    fig_ssr(
        [("主仕様", one_main), ("併記 A", one_a), ("併記 B", one_b), ("探索的 2015–2025", one_e)],
        fig_dir / "r4_ssr_curve.png",
    )
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r4_*.png"))))


if __name__ == "__main__":
    main()
