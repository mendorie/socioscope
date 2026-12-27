"""R1: 図書の題名に「言語化」を含む図書の比率と離陸年（H1）、比較語 4 語との比較（H5）。記述のみ。

事前登録: design/themes/gengoka-trend.md（2026-12-13）。
  追記 2026-12-13・2026-12-14 は判定基準を変えていない。
  比率   = 指標 B の hits ÷ 同じ年の図書の総数 × 10 万。
  H1     離陸年 = 比率が基準期（2005〜2014 年）の平均の 3 倍以上になり、
         以後のすべての年も 3 倍以上である最初の年。基準期の件数の合計が 10 件未満なら
         「年 5 件以上になり、以後のすべての年も 5 件以上である最初の年」。
         2017〜2021 年 整合、2016 年以前 予測より早い、2022 年以降 予測より遅い
         （どちらも不支持）、無ければ不支持。
         頑健性（事前リスト）: 倍率 2 倍・5 倍、基準期 2000〜2009 年、3 年移動平均、2024 年まで。
  H5     各語の 2023〜2025 年の平均比率 ÷ 2000〜2025 年で比率が最大の年の比率。
         言語化 >= 0.9 整合、< 0.7 不支持。見える化 <= 0.6 整合、>= 0.8 不支持。
         間は部分的。比較語の残り 3 語は表のみ。
  H4(a)  扱わない（R4）。定義ごとの離陸年だけを R4 への申し送りとして出す。

設計書に定めが無く、このスクリプトで決めたこと（report に書く）:
  - 「基準期の平均」は各年の比率の単純平均（件数の合計 ÷ 総数の合計ではない）。
  - 3 年移動平均は中心化（t−1, t, t+1）。窓が欠ける端の年（2000 年と最終年）は落とす。
    比率の定義なら比率に、代替定義なら件数に移動平均を当てる。基準期の 10 件の条件は生の件数で見る。
  - 代替定義（年 5 件）は倍率を使わないので、倍率の頑健性は代替定義のもとでは主仕様と同じ値になる。
  - H5 の 2024 年までの版は、直近を 2023〜2024 年、最大を探す範囲を 2000〜2024 年にする。
  - 比較の前に小数 9 桁で丸める（浮動小数の誤差で境界が動かないように）。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と
data/staged/ndl/title_hits.parquet のみ。乱数・現在時刻なし。

    uv run python -m theme_gengoka_trend.analysis.a20261214_r1_takeoff \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]

純粋関数（per_100k, moving_average, first_sustained, takeoff, scaled_count_takeoff, peak_ratio,
judge_*, issued_counts）は tests/test_analysis_r1.py で検証する。
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import polars as pl

from theme_gengoka_trend.terms import COMPARISON_TERMS, EXCLUDED_PREFIXES, TARGET

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

TERMS: tuple[str, ...] = (TARGET, *COMPARISON_TERMS)
SPAN = (2000, 2025)
END_2024 = 2024
BASE = (2005, 2014)
MULT = 3.0
MIN_BASE_COUNT = 10
ALT_COUNT = 5
RECENT = (2023, 2025)
PREDICTED = (2017, 2021)
SOURCE_TEXT = "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13 取得）を加工して作成"

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#8e6cc0", "#5d5d5d"]
INK = "#333333"
MUTED = "#8a8a8a"
GRID = "#e5e5e5"

_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def per_100k(hits: Mapping[int, int], totals: Mapping[int, int]) -> dict[int, float]:
    """10 万冊当たり。件数と総数の両方がある年だけ。総数 0 は止まる。"""
    out: dict[int, float] = {}
    for y, h in hits.items():
        if y not in totals:
            continue
        if totals[y] <= 0:
            msg = f"{y}: total is {totals[y]}"
            raise ValueError(msg)
        out[y] = h / totals[y] * 100_000.0
    return out


def moving_average(
    series: Mapping[int, float], window: int = 3, *, centered: bool = True
) -> dict[int, float]:
    """移動平均。centered = True は (t−k … t+k)、False は後ろ向き (t−window+1 … t)。

    窓が全部そろう年だけ返す。年が連続していなければ止まる。中心化は奇数の窓だけ。
    """
    if centered and window % 2 == 0:
        msg = f"window must be odd, got {window}"
        raise ValueError(msg)
    ys = sorted(series)
    if ys != list(range(ys[0], ys[-1] + 1)):
        msg = "years must be consecutive"
        raise ValueError(msg)
    lo_off, hi_off = (window // 2, window // 2) if centered else (window - 1, 0)
    return {
        y: sum(series[z] for z in range(y - lo_off, y + hi_off + 1)) / window
        for y in ys
        if y - lo_off >= ys[0] and y + hi_off <= ys[-1]
    }


def first_sustained(series: Mapping[int, float], threshold: float, end: int) -> int | None:
    """threshold 以上になり、end までの以後のすべての年も threshold 以上である最初の年。"""
    th = round(threshold, _DIGITS)
    found: int | None = None
    for y in sorted((y for y in series if y <= end), reverse=True):
        if round(series[y], _DIGITS) >= th:
            found = y
        else:
            break
    return found


@dataclass(frozen=True)
class Takeoff:
    year: int | None
    rule: Literal["ratio", "count"]
    base_count: int
    base_mean: float  # 基準期の比率の平均（移動平均の版では移動平均後の比率の平均）
    threshold: float  # 比率の定義なら 10 万冊当たり、代替定義なら件数


def takeoff(
    hits: Mapping[int, int],
    totals: Mapping[int, int],
    *,
    base: tuple[int, int] = BASE,
    mult: float = MULT,
    end: int = SPAN[1],
    smooth: Literal["none", "centered", "trailing"] = "none",
    min_base_count: int = MIN_BASE_COUNT,
    alt_count: int = ALT_COUNT,
    force: Literal["ratio", "count"] | None = None,
) -> Takeoff:
    """H1 の離陸年。基準期の件数の合計が min_base_count 未満なら代替定義（年 alt_count 件）。

    force は参考表示のために定義を固定する（判定には使わない）。
    """
    base_years = range(base[0], base[1] + 1)
    missing = [y for y in base_years if y not in hits or y not in totals]
    if missing:
        msg = f"base period {base} lacks years {missing}"
        raise ValueError(msg)
    h = {y: v for y, v in hits.items() if y <= end}
    base_count = sum(h[y] for y in base_years)
    rate = per_100k(h, totals)
    rate_used = rate if smooth == "none" else moving_average(rate, centered=smooth == "centered")
    base_mean = sum(rate_used[y] for y in base_years) / len(base_years)
    auto: Literal["ratio", "count"] = "ratio" if base_count >= min_base_count else "count"
    rule = force if force is not None else auto
    if rule == "ratio":
        series = rate_used
        threshold = mult * base_mean
    else:
        counts = {y: float(v) for y, v in h.items()}
        series = (
            counts if smooth == "none" else moving_average(counts, centered=smooth == "centered")
        )
        threshold = float(alt_count)
    return Takeoff(first_sustained(series, threshold, end), rule, base_count, base_mean, threshold)


def judge_h1(year: int | None) -> str:
    if year is None:
        return "存在しない（不支持）"
    if year < PREDICTED[0]:
        return "予測より早い（不支持）"
    if year > PREDICTED[1]:
        return "予測より遅い（不支持）"
    return "整合"


@dataclass(frozen=True)
class ScaledCount:
    year: int | None
    base_mean_total: float
    thresholds: dict[int, float]


def scaled_count_takeoff(
    hits: Mapping[int, int],
    totals: Mapping[int, int],
    *,
    base: tuple[int, int] = BASE,
    alt_count: int = ALT_COUNT,
    end: int = SPAN[1],
) -> ScaledCount:
    """探索的: 代替定義の年 alt_count 件を、各年の総数 ÷ 基準期の平均の総数で縮めた閾値で。

    閾値_y = alt_count × total_y ÷ mean(total_base)。以後のすべての年も閾値以上である最初の年。
    """
    base_years = range(base[0], base[1] + 1)
    mean_total = sum(totals[y] for y in base_years) / len(base_years)
    th = {y: alt_count * totals[y] / mean_total for y in hits if y in totals and y <= end}
    rel = {y: hits[y] / th[y] for y in th}
    return ScaledCount(first_sustained(rel, 1.0, end), mean_total, th)


def _judge_band(r: float, *, high_good: bool, good: float, bad: float) -> str:
    if math.isnan(r):
        return "判定不能"
    r = round(r, _DIGITS)
    if high_good:
        if r >= good:
            return "整合"
        if r < bad:
            return "不支持"
        return "部分的"
    if r <= good:
        return "整合"
    if r >= bad:
        return "不支持"
    return "部分的"


def judge_h5_target(r: float) -> str:
    """言語化: >= 0.9 整合（まだ頂点付近）、< 0.7 不支持、間は部分的。"""
    return _judge_band(r, high_good=True, good=0.9, bad=0.7)


def judge_h5_mieruka(r: float) -> str:
    """見える化: <= 0.6 整合（頂点を過ぎた）、>= 0.8 不支持、間は部分的。"""
    return _judge_band(r, high_good=False, good=0.6, bad=0.8)


@dataclass(frozen=True)
class Peak:
    ratio: float
    max_year: int
    max_rate: float
    recent_mean: float


def peak_ratio(
    rate: Mapping[int, float], recent: tuple[int, int] = RECENT, span: tuple[int, int] = SPAN
) -> Peak:
    """直近の平均比率 ÷ span の中で比率が最大の年の比率。最大が並べば早い年。"""
    rec = range(recent[0], recent[1] + 1)
    if any(y not in rate for y in rec):
        msg = f"recent years {recent} are not all in the series"
        raise ValueError(msg)
    inside = {y: v for y, v in rate.items() if span[0] <= y <= span[1]}
    max_year = min(inside, key=lambda y: (-inside[y], y))
    recent_mean = sum(rate[y] for y in rec) / len(rec)
    m = inside[max_year]
    return Peak(recent_mean / m if m > 0 else math.nan, max_year, m, recent_mean)


def issued_counts(rows: Iterable[Mapping[str, object]], years: Iterable[int]) -> dict[int, int]:
    """数えた書誌を、検索した年でなく出版年（issued）で、書誌 1 件 1 回だけ数える（探索的）。

    同じ書誌に違う出版年があれば止まる。years の外の出版年は数えない。
    """
    issued: dict[str, int] = {}
    for r in rows:
        if not r["counted"]:
            continue
        b, iy = str(r["bib_id"]), int(str(r["issued"])[:4])
        if issued.setdefault(b, iy) != iy:
            msg = f"bib {b}: two issued years {issued[b]} and {iy}"
            raise ValueError(msg)
    c = Counter(issued.values())
    return {y: c.get(y, 0) for y in years}


# ---- data ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BookSeries:
    total: dict[int, int]
    hits: dict[str, dict[int, int]]
    api_hits: dict[str, dict[int, int]]


def load(data_dir: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    panel = pl.read_parquet(data_dir / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(data_dir / "staged" / "ndl" / "title_hits.parquet")
    return panel, titles


def _series(sub: pl.DataFrame, what: str) -> dict[int, int]:
    out: dict[int, int] = {}
    for r in sub.sort("year").iter_rows(named=True):
        y = int(r["year"])
        if y in out:
            msg = f"{what} {y}: two rows in the mart"
            raise ValueError(msg)
        out[y] = int(r["value"])
    want = list(range(SPAN[0], SPAN[1] + 1))
    if sorted(out) != want:
        msg = f"{what}: years {sorted(out)} != {SPAN}"
        raise ValueError(msg)
    return out


def book_series(panel: pl.DataFrame) -> BookSeries:
    """図書の年次（month = 0）・segment = all の行。年の欠け・重複で止まる。"""
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    total = _series(b.filter((pl.col("metric") == "total") & (pl.col("term") == "")), "total")
    hits = {
        t: _series(b.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), f"hits {t}")
        for t in TERMS
    }
    api = {
        t: _series(b.filter((pl.col("metric") == "api_hits") & (pl.col("term") == t)), f"api {t}")
        for t in TERMS
    }
    return BookSeries(total, hits, api)


def check_against_titles(panel: pl.DataFrame, titles: pl.DataFrame, s: BookSeries) -> None:
    """mart と title_hits の照合。合わなければ止まる。

    hits = counted の行数、api_hits = 行数、NDC 綱別の和 = hits。
    """
    books = titles.filter(pl.col("corpus") == "books")
    nd = panel.filter(
        (pl.col("corpus") == "books")
        & (pl.col("metric") == "hits")
        & pl.col("segment").str.starts_with("ndc:")
    )
    for t in TERMS:
        sub = books.filter(pl.col("term") == t)
        rows = {
            int(r["year"]): int(r["len"]) for r in sub.group_by("year").len().iter_rows(named=True)
        }
        cnt = {
            int(r["year"]): int(r["len"])
            for r in sub.filter(pl.col("counted")).group_by("year").len().iter_rows(named=True)
        }
        ndc = {
            int(r["year"]): int(r["value"])
            for r in nd.filter(pl.col("term") == t)
            .group_by("year")
            .agg(pl.col("value").sum())
            .iter_rows(named=True)
        }
        for y in range(SPAN[0], SPAN[1] + 1):
            if s.api_hits[t][y] != rows.get(y, 0):
                msg = f"{t} {y}: api_hits {s.api_hits[t][y]} != title_hits rows {rows.get(y, 0)}"
                raise ValueError(msg)
            if s.hits[t][y] != cnt.get(y, 0):
                msg = f"{t} {y}: hits {s.hits[t][y]} != counted rows {cnt.get(y, 0)}"
                raise ValueError(msg)
            if s.hits[t][y] != ndc.get(y, 0):
                msg = f"{t} {y}: hits {s.hits[t][y]} != sum of ndc segments {ndc.get(y, 0)}"
                raise ValueError(msg)


# ---- figures -------------------------------------------------------------------------------------


def _plt() -> Any:
    import logging

    import matplotlib

    matplotlib.use("Agg")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    matplotlib.rcParams["font.family"] = ["Hiragino Sans", "Noto Sans CJK JP", "sans-serif"]
    import matplotlib.pyplot as plt

    return plt


def _style(ax: Any) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _years() -> list[int]:
    return list(range(SPAN[0], SPAN[1] + 1))


def fig_target(s: BookSeries, rate: Mapping[int, float], t: Takeoff, path: Path) -> None:
    """言語化: 上段 = 比率と基準期の平均・3 倍の線、下段 = 件数と年 5 件の線。離陸年の縦線。"""
    plt = _plt()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 6.2), sharex=True)
    ys = _years()
    c = SERIES[0]
    for ax in (ax1, ax2):
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        if t.year is not None:
            ax.axvline(t.year, color=SERIES[1], linewidth=1.0, linestyle="--")
    ax1.plot(ys[:-1], [rate[y] for y in ys[:-1]], color=c, linewidth=1.8, marker="o", markersize=3)
    ax1.plot(ys[-2:], [rate[y] for y in ys[-2:]], color=c, linewidth=1.2, linestyle=":")
    ax1.plot([ys[-1]], [rate[ys[-1]]], marker="o", markersize=4, mfc="white", mec=c, linestyle="")
    ax1.axhline(t.base_mean, color=MUTED, linewidth=0.8)
    ax1.axhline(MULT * t.base_mean, color=MUTED, linewidth=0.8, linestyle="--")
    note = (
        f"灰色の実線 = 基準期の比率の平均 {t.base_mean:.2f}、"
        f"破線 = その 3 倍 {MULT * t.base_mean:.2f}"
    )
    if t.rule == "count":
        note += "（参考。基準期の件数が少ないので判定には使わない）"
    ax1.annotate(
        note,
        (SPAN[0], MULT * t.base_mean),
        xytext=(0, 4),
        textcoords="offset points",
        fontsize=7,
        color=MUTED,
    )
    ax1.set_ylabel("図書 10 万冊当たりの件数（冊）", fontsize=8, color=INK)
    ax1.set_ylim(bottom=0)
    _style(ax1)
    ax2.bar(
        ys,
        [s.hits[TARGET][y] for y in ys],
        color=[c if y < SPAN[1] else "white" for y in ys],
        edgecolor=c,
        width=0.7,
    )
    for y in ys:
        v = s.hits[TARGET][y]
        ax2.annotate(
            f"{v}",
            (y, v),
            xytext=(0, 2),
            textcoords="offset points",
            fontsize=6,
            ha="center",
            color=INK,
        )
    ax2.axhline(ALT_COUNT, color=MUTED, linewidth=0.8, linestyle="--")
    ax2.annotate(
        "年 5 件（代替定義の線）",
        (SPAN[0], ALT_COUNT),
        xytext=(0, 3),
        textcoords="offset points",
        fontsize=7,
        color=MUTED,
    )
    ax2.set_ylabel("題名に「言語化」を含む図書（冊）", fontsize=8, color=INK)
    _style(ax2)
    label = f"離陸年 {t.year}" if t.year is not None else "離陸年なし"
    if t.year is not None:
        ax2.annotate(
            label,
            (t.year, 0.92),
            xycoords=ax2.get_xaxis_transform(),
            xytext=(-4, 0),
            textcoords="offset points",
            fontsize=7.5,
            color=SERIES[1],
            ha="right",
        )
    ax1.set_title(
        "題名に「言語化」を含む図書（国立国会図書館の蔵書、2000–2025 年）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    n = sum(s.hits[TARGET].values())
    ax2.set_xlabel(
        f"出版年（n = 26 年、のべ {n} 冊。灰色の帯 = 基準期 2005–2014、白抜き = 2025 年は暫定）",
        fontsize=8,
    )
    fig.text(
        0.01,
        0.035,
        f"基準期の件数の合計は {t.base_count} 件で 10 件未満のため、離陸年は代替定義"
        "（年 5 件以上、以後すべての年も 5 件以上）で決めた。"
        if t.rule == "count"
        else f"基準期の件数の合計は {t.base_count} 件。"
        "離陸年は比率が基準期の平均の 3 倍以上で決めた。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_terms(
    s: BookSeries,
    rates: Mapping[str, Mapping[int, float]],
    tk: Mapping[str, Takeoff],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    """5 語の比率を語ごとのパネルで（縦軸は語ごとに違う）。"""
    plt = _plt()
    fig, axes = plt.subplots(len(TERMS), 1, figsize=(7.6, 9.4), sharex=True)
    ys = _years()
    for i, (ax, term) in enumerate(zip(axes, TERMS, strict=True)):
        c = SERIES[i]
        r = rates[term]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.plot(
            ys[:-1], [r[y] for y in ys[:-1]], color=c, linewidth=1.6, marker="o", markersize=2.5
        )
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, linewidth=1.0, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", markersize=3.5, mfc="white", mec=c, linestyle="")
        t, p = tk[term], peaks[term]
        if t.rule == "ratio":
            ax.axhline(t.threshold, color=MUTED, linewidth=0.7, linestyle="--")
        if t.year is not None:
            ax.axvline(t.year, color=SERIES[1], linewidth=0.9, linestyle="--")
        ax.plot([p.max_year], [p.max_rate], marker="s", markersize=4, color=INK, linestyle="")
        rule = "比率 3 倍（破線）" if t.rule == "ratio" else "代替定義 年 5 件"
        ax.set_title(
            f"{term}（のべ {sum(s.hits[term].values())} 冊、基準期 {t.base_count} 件 → {rule}、"
            f"離陸年 {t.year if t.year is not None else 'なし'}、最大 {p.max_year} 年、"
            f"頂点比 {p.ratio:.2f}）",
            fontsize=8,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
    axes[len(TERMS) // 2].set_ylabel(
        "図書 10 万冊当たりの件数（冊）。縦軸は語ごとに違う", fontsize=8
    )
    axes[-1].set_xlabel(
        "出版年（n = 26 年。灰色の帯 = 基準期 2005–2014、■ = 比率が最大の年、"
        "白抜き = 2025 年は暫定、橙の破線 = 離陸年）",
        fontsize=7.5,
    )
    fig.suptitle("題名に語を含む図書の比率（5 語、2000–2025 年）", fontsize=10, x=0.01, ha="left")
    fig.text(0.01, 0.005, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.015, 1, 0.98))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_relative(
    rates: Mapping[str, Mapping[int, float]], peaks: Mapping[str, Peak], path: Path
) -> None:
    """5 語の比率を、語ごとに最大の年を 1 とした相対値で 1 枚に。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    ys = _years()
    for i, term in enumerate(TERMS):
        m = peaks[term].max_rate
        rel = [rates[term][y] / m for y in ys]
        lw = 1.6 if i else 2.4
        ax.plot(
            ys[:-1],
            rel[:-1],
            color=SERIES[i],
            linewidth=lw,
            marker="o",
            markersize=2.5,
            label=term,
        )
        ax.plot(ys[-2:], rel[-2:], color=SERIES[i], linewidth=lw * 0.6, linestyle=":")
        ax.plot([ys[-1]], [rel[-1]], marker="o", markersize=3.5, mfc="white", mec=SERIES[i], ls="")
    ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
    ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("比率の相対値（語ごとに最大の年 = 1）", fontsize=8, color=INK)
    ax.set_xlabel(
        "出版年（n = 26 年。灰色の帯 = 基準期 2005–2014、"
        "橙の帯 = H5 の直近 2023–2025、白抜き・点線 = 2025 年は暫定）",
        fontsize=7.5,
    )
    ax.set_title("題名に語を含む図書の比率の相対値（5 語、2000–2025 年）", fontsize=10, loc="left")
    ax.legend(fontsize=7.5, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0))
    _style(ax)
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 0.88, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _y(y: int | None) -> str:
    return "なし" if y is None else str(y)


def _rule(t: Takeoff) -> str:
    if t.rule == "ratio":
        return f"比率（閾値 {t.threshold:.3f}）"
    return f"代替定義（年 {t.threshold:.0f} 件）"


def _takeoff_row(name: str, t: Takeoff) -> str:
    cells = [name, str(t.base_count), f"{t.base_mean:.3f}", _rule(t), _y(t.year), judge_h1(t.year)]
    return "| " + " | ".join(cells) + " |"


def _head(*cols: str) -> None:
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, titles = load(args.data_dir)
    fig_dir: Path = args.fig_dir

    s = book_series(panel)
    check_against_titles(panel, titles, s)
    books = titles.filter(pl.col("corpus") == "books")
    ys = _years()
    rates = {t: per_100k(s.hits[t], s.total) for t in TERMS}

    print("# R1 図書の題名に「言語化」を含む図書の比率と離陸年（2026-12-14）")
    print(
        f"gengoka_trend_panel {panel.height} rows（うち books"
        f" {panel.filter(pl.col('corpus') == 'books').height}）、"
        f"title_hits {titles.height} rows（うち books {books.height}）"
    )
    print(
        "照合: 5 語 × 26 年で mart の hits = title_hits の counted の行数、"
        "api_hits = title_hits の行数、NDC 綱別（ndc:NN と ndc:none）の和 = hits（すべて一致）"
    )

    # ---- データの範囲
    print("\n## データの範囲（corpus = books、month = 0、segment = all）")
    print(
        f"- 年: {ys[0]}–{ys[-1]}（{len(ys)} 年、欠けなし）。国: JPN のみ。source: "
        f"{sorted(panel['source'].unique().to_list())}"
    )
    lo, hi = min(s.total, key=s.total.__getitem__), max(s.total, key=s.total.__getitem__)
    print(f"- 図書の総数（分母）: 最小 {s.total[lo]:,}（{lo} 年）、最大 {s.total[hi]:,}（{hi} 年）")
    prec = books.group_by("date_precision").len().sort("date_precision")
    print(
        "- 取得した図書の書誌の日付の精度: "
        + "、".join(f"{r['date_precision']} {r['len']:,} 行" for r in prec.iter_rows(named=True))
    )

    # ---- 年別の表
    print("\n## 「言語化」の年別（図書）")
    _head(
        "年",
        "hits（数えた件数）",
        "api_hits（API の件数）",
        "本題名に文字列あり",
        "図書の総数",
        "10 万冊当たり",
    )
    tg = books.filter(pl.col("term") == TARGET)
    it = {
        int(r["year"]): int(r["len"])
        for r in tg.filter(pl.col("in_title")).group_by("year").len().iter_rows(named=True)
    }
    for y in ys:
        print(
            f"| {y} | {s.hits[TARGET][y]} | {s.api_hits[TARGET][y]} | {it.get(y, 0)} "
            f"| {s.total[y]:,} | {rates[TARGET][y]:.3f} |"
        )
    print(
        f"| 計 | {sum(s.hits[TARGET].values())} | {sum(s.api_hits[TARGET].values())} "
        f"| {sum(it.values())} | {sum(s.total.values()):,} | – |"
    )

    print("\n## 5 語の年別の件数（hits / api_hits）")
    print("| 年 | " + " | ".join(TERMS) + " |")
    print("|---|" + "---|" * len(TERMS))
    for y in ys:
        print(
            f"| {y} | " + " | ".join(f"{s.hits[t][y]} / {s.api_hits[t][y]}" for t in TERMS) + " |"
        )
    print(
        "| 計 | "
        + " | ".join(f"{sum(s.hits[t].values())} / {sum(s.api_hits[t].values())}" for t in TERMS)
        + " |"
    )

    print("\n## 5 語の年別の比率（図書 10 万冊当たり）")
    print("| 年 | " + " | ".join(TERMS) + " |")
    print("|---|" + "---|" * len(TERMS))
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in TERMS) + " |")

    # ---- 題名の判定
    print("\n## 題名の判定（図書、2000–2025 年ののべ行数）")
    _head(
        "語",
        "API が返した行",
        "本題名に文字列なし（内容細目・叢書名などで当たった）",
        "本題名にあり",
        "うち除外",
        "数えた",
    )
    for t in TERMS:
        sub = books.filter(pl.col("term") == t)
        n_in = int(sub["in_title"].sum())
        n_c = int(sub["counted"].sum())
        print(f"| {t} | {sub.height} | {sub.height - n_in} | {n_in} | {n_in - n_c} | {n_c} |")

    print("\n「言語化」の直前の文字（本題名にある出現ごと。題名の先頭は「（先頭）」）")
    occ: Counter[str] = Counter()
    for r in tg.filter(pl.col("in_title")).iter_rows(named=True):
        for ch in str(r["preceding_chars"]).split("|"):
            occ[ch] += 1
    print("| 直前の文字 | 出現数 | 扱い |")
    print("|---|---|---|")
    for ch, n in sorted(occ.items(), key=lambda kv: (-kv[1], kv[0])):
        mark = "除外" if ch in EXCLUDED_PREFIXES else "数える"
        shown = "（先頭）" if ch == "" else "（空白）" if ch.isspace() else ch
        print(f"| {shown} | {n} | {mark} |")
    excl_titles = tg.filter(pl.col("in_title") & ~pl.col("counted"))
    excl_chars = sorted(set(excl_titles["preceding_chars"].to_list()))
    print(
        "除外した題名（本題名にあるが、出現がすべて除外の文字の後）: "
        f"のべ {excl_titles.height} 行、直前の文字 {excl_chars}"
    )
    both = tg.filter(pl.col("counted") & pl.col("preceding_chars").str.contains(r"\|"))
    print(f"1 つの題名に 2 回以上出る行: {both.height}")

    print("\n数えた図書の言語（のべ行数）")
    print("| 語 | " + " | ".join(["jpn", "eng", "chi", "（空欄）"]) + " |")
    print("|---|---|---|---|---|")
    for t in TERMS:
        sub = books.filter((pl.col("term") == t) & pl.col("counted"))
        lc = Counter(sub["language"].to_list())
        print(f"| {t} | " + " | ".join(str(lc.get(k, 0)) for k in ("jpn", "eng", "chi", "")) + " |")

    # ---- 重複
    print("\n## 同じ書誌が複数の行にある件（図書）")
    bi = books.with_columns(pl.col("issued").str.slice(0, 4).cast(pl.Int64).alias("iy"))
    _head(
        "語",
        "数えた行",
        "異なる書誌",
        "2 つ以上の年に出る書誌",
        "検索した年 ≠ 出版年の数えた行",
        "その行の検索した年",
    )
    for t in TERMS:
        sub = bi.filter((pl.col("term") == t) & pl.col("counted"))
        multi = sub.group_by("bib_id").len().filter(pl.col("len") > 1).height
        neq = sub.filter(pl.col("iy") != pl.col("year"))
        yrs = sorted(set(neq["year"].to_list()))
        span = f"{yrs[0]}–{yrs[-1]}" if yrs else "–"
        print(
            f"| {t} | {sub.height} | {sub['bib_id'].n_unique()} | {multi} | {neq.height} | {span} |"
        )
    d = bi.filter(pl.col("iy") != pl.col("year")).with_columns(
        (pl.col("year") - pl.col("iy")).alias("lag")
    )
    print(
        "全語（数えない行を含む）の 検索した年 − 出版年: "
        + "、".join(
            f"{r['lag']} 年 {r['len']} 行"
            for r in d.group_by("lag").len().sort("lag").iter_rows(named=True)
        )
    )
    print(
        "検索した年ごと: "
        + "、".join(
            f"{r['year']} {r['len']}"
            for r in d.group_by("year").len().sort("year").iter_rows(named=True)
        )
    )
    cross = (
        books.filter(pl.col("counted")).group_by("bib_id").agg(pl.col("term").n_unique().alias("k"))
    )
    print(
        f"2 語以上で数えた書誌: {cross.filter(pl.col('k') > 1).height}"
        "（語ごとに数えるので各語の件数には影響しない）"
    )
    print("「言語化」で 検索した年 ≠ 出版年 の行:")
    for r in (
        bi.filter((pl.col("term") == TARGET) & (pl.col("iy") != pl.col("year")))
        .sort("year")
        .iter_rows(named=True)
    ):
        print(
            f"- 検索した年 {r['year']}、出版年 {r['iy']}、NDC {r['ndc2']}、counted {r['counted']}"
        )

    # ---- H1
    print("\n## H1 「言語化」の離陸年（主仕様）")
    main_t = takeoff(s.hits[TARGET], s.total)
    print(
        f"- 基準期 {BASE[0]}–{BASE[1]} の件数の合計: {main_t.base_count} 件"
        f"（年別 {[s.hits[TARGET][y] for y in range(BASE[0], BASE[1] + 1)]}）"
    )
    print(
        f"- 基準期の比率の平均: {main_t.base_mean:.4f}（10 万冊当たり）、"
        f"3 倍 = {MULT * main_t.base_mean:.4f}"
    )
    print(
        f"- 定義: {_rule(main_t)}（基準期の合計 {'<' if main_t.rule == 'count' else '>='} 10 件）"
    )
    print(f"- 離陸年: {_y(main_t.year)} → H1 {judge_h1(main_t.year)}（2017〜2021 年なら整合）")
    print(
        "- 年 5 件以上の年: "
        + "、".join(f"{y}（{s.hits[TARGET][y]}）" for y in ys if s.hits[TARGET][y] >= ALT_COUNT)
    )
    bp = bi.filter(
        (pl.col("term") == TARGET) & pl.col("counted") & pl.col("year").is_between(BASE[0], BASE[1])
    )
    bp_dup = bp.filter(pl.col("iy") != pl.col("year"))
    bp_mark = bp.filter(pl.col("title").str.contains("マークアップ言語化"))
    bp_other = bp.filter(
        (pl.col("iy") == pl.col("year")) & ~pl.col("title").str.contains("マークアップ言語化")
    )
    print(
        f"- 基準期の数えた行の内訳: {bp.height} 行、異なる書誌 {bp['bib_id'].n_unique()}。"
        f"うち 検索した年 ≠ 出版年（別の年にも数えた書誌の重複）{bp_dup.height} 行、"
        f"題名に「マークアップ言語化」（情報分野の用法）{bp_mark.height} 行"
        f"（書誌 {bp_mark['bib_id'].n_unique()}、"
        f"検索した年 {sorted(bp_mark['year'].to_list())}、"
        f"うち重複と重なる {bp_mark.filter(pl.col('iy') != pl.col('year')).height} 行）。"
        f"重複でもマークアップ言語化でもない行 "
        f"{bp_other.height}"
    )
    for r in bp.sort("year", "iy").iter_rows(named=True):
        print(
            f"  - 検索した年 {r['year']}、出版年 {r['iy']}、NDC {r['ndc2']}、"
            f"直前の文字 {r['preceding_chars'] or '（先頭）'}、"
            f"マークアップ言語化 {'マークアップ言語化' in str(r['title'])}"
        )

    sc = scaled_count_takeoff(s.hits[TARGET], s.total)
    print(
        "\n探索的（事後追加、判定に使わない）: 代替定義の年 5 件を、"
        "各年の総数 ÷ 基準期の平均の総数 で縮めた閾値で"
    )
    print(f"- 基準期 {BASE[0]}–{BASE[1]} の図書の総数の平均: {sc.base_mean_total:,.1f}")
    _head("年", "件数", "図書の総数", "閾値（件）", "閾値以上")
    for y in range(2015, SPAN[1] + 1):
        th = sc.thresholds[y]
        ok = "はい" if round(s.hits[TARGET][y], 9) >= round(th, 9) else "いいえ"
        print(f"| {y} | {s.hits[TARGET][y]} | {s.total[y]:,} | {th:.3f} | {ok} |")
    print(f"- 離陸年（縮めた閾値）: {_y(sc.year)}（主仕様 {_y(main_t.year)}）")

    print("\n## H1 頑健性（事前リスト 5 版。各版は 1 点だけ主仕様から変える）")
    print("| 版 | 基準期の件数 | 基準期の比率の平均 | 使った定義 | 離陸年 | 判定 |")
    print("|---|---|---|---|---|---|")
    versions: list[tuple[str, dict[str, Any]]] = [
        ("主仕様（3 倍、基準期 2005–2014、移動平均なし、2025 年まで）", {}),
        ("倍率 2 倍", {"mult": 2.0}),
        ("倍率 5 倍", {"mult": 5.0}),
        ("基準期 2000–2009 年", {"base": (2000, 2009)}),
        ("3 年移動平均（中心化）", {"smooth": "centered"}),
        ("2024 年まで", {"end": END_2024}),
    ]
    for name, kw in versions:
        print(_takeoff_row(name, takeoff(s.hits[TARGET], s.total, **kw)))
    print(
        "（代替定義は倍率を使わないので、代替定義が適用される版では"
        "倍率 2 倍・5 倍は主仕様と同じ値になる）"
    )

    print("\n参考（判定に使わない）: 件数の条件を無視して比率の定義を当てた場合")
    print("| 版 | 基準期の件数 | 基準期の比率の平均 | 使った定義 | 離陸年 | 判定（参考） |")
    print("|---|---|---|---|---|---|")
    for name, kw in versions:
        print(_takeoff_row(name, takeoff(s.hits[TARGET], s.total, force="ratio", **kw)))
    print(
        "\n参考（探索的、判定に使わない）: 移動平均の向き。中心化は年別の件数を見た後に決めたので、"
        "後ろ向きの版も並べる"
    )
    _head("版", "基準期の件数", "基準期の比率の平均", "使った定義", "離陸年", "判定（参考）")
    for name, sm in (("中心化（主の頑健性）", "centered"), ("後ろ向き（t−2〜t）", "trailing")):
        kw2: dict[str, Any] = {"smooth": sm}
        print(_takeoff_row(f"3 年移動平均 {name}", takeoff(s.hits[TARGET], s.total, **kw2)))
    print("\n参考（判定に使わない）: 3 年移動平均の値")
    cnt_f = {y: float(v) for y, v in s.hits[TARGET].items()}
    ma_c = moving_average(cnt_f)
    ma_r = moving_average(rates[TARGET])
    ma_ct = moving_average(cnt_f, centered=False)
    _head("年", "件数 中心化", "比率 中心化", "件数 後ろ向き")
    for y in range(2015, SPAN[1] + 1):
        c1 = f"{ma_c[y]:.3f}" if y in ma_c else "–"
        r1 = f"{ma_r[y]:.3f}" if y in ma_r else "–"
        print(f"| {y} | {c1} | {r1} | {ma_ct[y]:.3f} |")

    print("\n## R4 への申し送り（H4(a) は R1 では判定しない）: 定義ごとの離陸年")
    handoff = [
        ("主仕様（代替定義）", takeoff(s.hits[TARGET], s.total).year),
        ("3 年移動平均（中心化）", takeoff(s.hits[TARGET], s.total, smooth="centered").year),
        ("比率の定義を当てた場合（参考）", takeoff(s.hits[TARGET], s.total, force="ratio").year),
    ]
    for name, yr in handoff:
        print(f"- {name}: {_y(yr)}")

    # ---- H5
    print("\n## H5 頂点比（各語の 2023–2025 年の平均比率 ÷ 2000–2025 年で比率が最大の年の比率）")
    tk = {t: takeoff(s.hits[t], s.total) for t in TERMS}
    tk24 = {t: takeoff(s.hits[t], s.total, end=END_2024) for t in TERMS}
    peaks = {t: peak_ratio(rates[t]) for t in TERMS}
    peaks24 = {
        t: peak_ratio(rates[t], recent=(RECENT[0], END_2024), span=(SPAN[0], END_2024))
        for t in TERMS
    }

    def judge5(term: str, r: float) -> str:
        if term == TARGET:
            return judge_h5_target(r)
        if term == "見える化":
            return judge_h5_mieruka(r)
        return "（判定しない）"

    for label, pk, tks in (
        ("2025 年まで（主）", peaks, tk),
        ("2024 年まで（直近 2023–2024）", peaks24, tk24),
    ):
        print(f"\n### {label}")
        _head(
            "語",
            "直近の平均比率",
            "最大の年",
            "最大の年の比率（件数）",
            "頂点比",
            "判定",
            "基準期の件数",
            "定義",
            "離陸年",
            "離陸年→最大の年",
        )
        for t in TERMS:
            p, k = pk[t], tks[t]
            gap = "–" if k.year is None else f"{p.max_year - k.year} 年"
            print(
                f"| {t} | {p.recent_mean:.3f} | {p.max_year} "
                f"| {p.max_rate:.3f}（{s.hits[t][p.max_year]}） "
                f"| {p.ratio:.3f} | {judge5(t, p.ratio)} |"
                f" {k.base_count} | {_rule(k)} | {_y(k.year)} | {gap} |"
            )
    print(
        "（判定: 言語化 >= 0.9 整合、< 0.7 不支持。"
        "見える化 <= 0.6 整合、>= 0.8 不支持。間は部分的）"
    )

    # ---- 探索的: 出版年で 1 回だけ数える
    print("\n## 探索的（事後追加、判定に使わない）: 書誌を出版年で 1 回だけ数えた場合")
    print(
        "書誌は staged の issued（研究成果報告書のように出版年を 2 つ持つ書誌では最初の年）に"
        "1 回だけ入れる（分析者が決めた）。"
    )
    print("分母（図書の総数）は検索した年のままで、同じ重複があるかは確かめられない。")
    ic = {
        t: issued_counts(books.filter(pl.col("term") == t).iter_rows(named=True), ys) for t in TERMS
    }
    _head(
        "語",
        "主仕様の件数の合計",
        "出版年で 1 回の合計",
        "基準期の件数（主 → 出版年）",
        "離陸年（主 → 出版年）",
        "頂点比（主 → 出版年）",
    )
    for t in TERMS:
        k2 = takeoff(ic[t], s.total)
        p2 = peak_ratio(per_100k(ic[t], s.total))
        print(
            f"| {t} | {sum(s.hits[t].values())} | {sum(ic[t].values())}"
            f" | {tk[t].base_count} → {k2.base_count} "
            f"| {_y(tk[t].year)} → {_y(k2.year)}（{k2.rule}） |"
            f" {peaks[t].ratio:.3f} → {p2.ratio:.3f}（最大 {p2.max_year}） |"
        )
    print(
        "「言語化」の出版年で 1 回の件数: "
        + "、".join(f"{y} {ic[TARGET][y]}" for y in ys if ic[TARGET][y])
    )

    # ---- figures
    fig_target(s, rates[TARGET], main_t, fig_dir / "r1_gengoka_rate.png")
    fig_terms(s, rates, tk, peaks, fig_dir / "r1_terms_rate.png")
    fig_relative(rates, peaks, fig_dir / "r1_terms_relative.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r1_*.png"))))


if __name__ == "__main__":
    main()
