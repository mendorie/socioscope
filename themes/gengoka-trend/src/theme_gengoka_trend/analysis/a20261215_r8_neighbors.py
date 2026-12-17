"""R8: 前後の語の探索（第 3 段）。仮説なし・判定なしの記述のみ。

設計: design/themes/gengoka-trend.md「第 3 段: 前後の語の探索」
  （2026-12-15 に追加、事後追加、判定しない）。
  語     図書の題名の 12 語（自己肯定感・自己効力感・マインドフルネス・レジリエンス・
         心理的安全性・傾聴・意思決定・解像度・メタ認知・構造化・抽象化・自己理解）。
         除外の規則なし（本題名に文字列があれば 1 件）。
         第 1 段の「言語化」「見える化」「可視化」と第 2 段の 4 語を同じ表に並べる（計 19 語）。
  見る量 比率（hits ÷ 同じ年の図書の総数 × 10 万。R1・R6 と同じ）、比率が最大の年、頂点比
         （2023〜2025 年平均 ÷ 最大。R1 の peak_ratio）、基準期（2005〜2014 年）平均に対する
         2023〜2025 年平均の倍率、年別の冊数。2025 年は暫定で、2024 年までの版を併記。
         NDC 2 桁の内訳（除外の規則は作らない）。
  判定語（整合／不支持）は使わない。予測・原因は書かない。

設計書に定めが無く、分析者が 10 語の値を見る前に決めたこと（2026-12-15。report に書く）:
  1. 冊数は mart の hits（検索した年ごとに API が返した書誌のうち本題名に語があるもの。同じ書誌が
     2 つの検索した年に出れば 2 回）。26 年計はその和。比較のために API の件数の和、数えた行の
     異なる書誌の数も出す。
  2. 最大の年が並べば早い年（R1 の peak_ratio のまま）。最大の年の順の表は
     (最大の年, 語の並び) で並べる。
  3. 倍率 = 2023〜2025 年の比率の単純平均 ÷ 2005〜2014 年の比率の単純平均（R6 の period_ratio）。
     基準期の平均が 0 なら値なし（「–」）。
  4. 2024 年までの版: 頂点比は直近 2023〜2024 年・最大を探す範囲 2000〜2024 年（R1 の H5 と同じ）。
     倍率は 2023〜2024 年の平均 ÷ 基準期の平均。
  5. 離陸年（R1 の定義を機械的に当てた値だけ。判定語なし）: (i) 設計書の規則どおり（基準期の件数が
     10 件以上なら比率 3 倍、未満なら年 5 件）、(ii) 比率 3 倍の定義を件数によらず当てた版、
     (iii) 年 5 件の定義を件数によらず当てた版。基準期の比率の平均が 0 のときは
     (ii) を当てられない。
     2025 年まで。2024 年までの (i) も併記する。
  6. NDC の内訳は数えた行（hits と同じ単位、のべ）の ndc2。分類なし（ndc2 が空）は別に数え、
     割合の分母から除く。期間は全期間 2000〜2025 年と 2020〜2025 年。上位 3 綱。
     第 1 段の 3 語は title_hits、第 2 段の 4 語は stage2_title_hits（mart に NDC の行が無い）、
     第 3 段の 12 語は stage3_title_hits から数える。綱名は R2 の NDC2_NAMES。
  7. 「解像度」「構造化」「意思決定」の時期ごとの内訳: 2000〜2004 / 2005〜2014（基準期）/
     2015〜2022 / 2023〜2025 年の 4 期間、上位 5 綱。「構造化」は本題名に「非構造化」を含む行の数を
     期間ごとに併記（除外しない）。
  8. 「自己肯定感」と「自己効力感」: 年別の冊数、期間ごとの冊数の比（自己肯定感 ÷ 自己効力感。
     分母 0 は値なし）、NDC の内訳、両方で数えた書誌の数。
  9. 図: 19 語の比率を最大の年の順に小さな図で並べる（縦軸は語ごと）。
     同じ値を語ごとに最大 = 1 とした
     濃淡の表。3 語の時期ごとの NDC の構成。
  10. 小数 9 桁で丸めて比較する（R1 と同じ）。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と、data/staged/ndl/ の
title_hits・stage2_title_hits・stage2_queries・stage3_title_hits・stage3_queries のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261215_r8_neighbors \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    BASE,
    INK,
    MUTED,
    RECENT,
    ROOT_DIR,
    SERIES,
    SPAN,
    THEME_DIR,
    Peak,
    Takeoff,
    _head,
    _plt,
    _series,
    _style,
    book_series,
    check_against_titles,
    peak_ratio,
    per_100k,
    takeoff,
)
from theme_gengoka_trend.analysis.a20261214_r2_fields import NDC2_NAMES
from theme_gengoka_trend.analysis.a20261215_r6_labels import (
    check_stage2,
    issued_counts_known,
    multi_term_bibs,
    period_ratio,
    stage2_series,
)
from theme_gengoka_trend.ndl import STAGE2_TERMS, STAGE3_TERMS
from theme_gengoka_trend.terms import COMPARISON_TERMS, TARGET

END_2024 = 2024
RECENT_2024 = (2023, END_2024)
SINCE_2020 = (2020, 2025)
MIX_TERMS: tuple[str, ...] = ("解像度", "構造化", "意思決定")
MIX_PERIODS: tuple[tuple[int, int], ...] = ((2000, 2004), (2005, 2014), (2015, 2022), (2023, 2025))
PAIR = ("自己肯定感", "自己効力感")
TOP_ALL = 3
TOP_MIX = 5

_STAGE1_ONLY: tuple[str, ...] = tuple(
    t for t in (TARGET, *COMPARISON_TERMS) if t not in STAGE3_TERMS
)
ALL_TERMS: tuple[str, ...] = (*_STAGE1_ONLY, *STAGE2_TERMS, *STAGE3_TERMS)
STAGE_OF: dict[str, str] = {
    **dict.fromkeys(_STAGE1_ONLY, "第 1 段"),
    **dict.fromkeys(STAGE2_TERMS, "第 2 段"),
    **{t: ("第 1 段・第 3 段" if t in COMPARISON_TERMS else "第 3 段") for t in STAGE3_TERMS},
}
STAGE_COLOR: dict[str, str] = {
    "第 1 段": SERIES[0],
    "第 2 段": SERIES[2],
    "第 1 段・第 3 段": SERIES[6],
    "第 3 段": SERIES[1],
}
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13〜2026-12-15 取得）"
    "を加工して作成"
)

_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def by_peak(peaks: Mapping[str, Peak], order: Sequence[str]) -> list[str]:
    """最大の年の順。並べば order の順。"""
    pos = {t: i for i, t in enumerate(order)}
    return sorted(order, key=lambda t: (peaks[t].max_year, pos[t]))


def period_mean(series: Mapping[int, float], period: tuple[int, int]) -> float:
    ys = range(period[0], period[1] + 1)
    miss = [y for y in ys if y not in series]
    if miss:
        msg = f"series lacks years {miss}"
        raise ValueError(msg)
    return sum(series[y] for y in ys) / len(ys)


@dataclass(frozen=True)
class TakeoffVersions:
    auto: Takeoff  # 設計書の規則どおり（基準期の件数で定義を選ぶ）
    ratio: Takeoff | None  # 比率 3 倍を当てた版。基準期の比率の平均が 0 なら None
    count: Takeoff  # 年 5 件を当てた版


def takeoff_versions(
    hits: Mapping[int, int], totals: Mapping[int, int], *, end: int = SPAN[1]
) -> TakeoffVersions:
    """R1 の離陸年の定義を機械的に当てる（値だけ。判定しない）。"""
    auto = takeoff(hits, totals, end=end)
    r = takeoff(hits, totals, end=end, force="ratio")
    ratio = r if round(r.base_mean, _DIGITS) > 0 else None
    count = takeoff(hits, totals, end=end, force="count")
    return TakeoffVersions(auto, ratio, count)


def ndc_counts(
    rows: Iterable[Mapping[str, object]], term: str, period: tuple[int, int]
) -> dict[str, int]:
    """語の数えた行の ndc2 の件数（期間は検索した年）。分類なしは "none"。"""
    c: Counter[str] = Counter()
    for r in rows:
        if r["term"] != term or not r["counted"]:
            continue
        y = int(str(r["year"]))
        if period[0] <= y <= period[1]:
            n = r["ndc2"]
            c["none" if n is None or n == "" else str(n)] += 1
    return dict(c)


def top_ndc(counts: Mapping[str, int], k: int) -> tuple[list[tuple[str, int, float]], int]:
    """分類のある行の上位 k 綱 (綱, 件数, 分類のある行に占める割合) と、分類のある行の数。"""
    classed = {c: n for c, n in counts.items() if c != "none" and n > 0}
    n = sum(classed.values())
    order = sorted(classed.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
    return [(c, v, v / n) for c, v in order], n


def count_ratio(a: int, b: int) -> float:
    return a / b if b > 0 else math.nan


def titles_containing(rows: Iterable[Mapping[str, object]], term: str, sub: str) -> int:
    return sum(
        1 for r in rows if r["term"] == term and r["counted"] and sub in str(r["title"] or "")
    )


def issued_outside(rows: Iterable[Mapping[str, object]], years: Iterable[int]) -> int:
    """数えた書誌のうち、出版年（issued の先頭 4 文字）が years の外にある異なる書誌の数。

    出版年で 1 回の版（R1 の issued_counts）が数えない書誌。出版年が空の行は数えない。
    """
    ys = set(years)
    out: set[str] = set()
    for r in rows:
        if not r["counted"]:
            continue
        iy = str(r["issued"] or "")[:4]
        if iy.isdigit() and int(iy) not in ys:
            out.add(str(r["bib_id"]))
    return len(out)


def check_stage3(
    panel: pl.DataFrame,
    th: pl.DataFrame,
    q: pl.DataFrame,
    *,
    terms: Sequence[str] = STAGE3_TERMS,
    years: tuple[int, int] = SPAN,
) -> None:
    """照合: mart の hits = stage3_title_hits の数えた行の数 = NDC 綱別（ndc:NN・ndc:none）の和。

    mart の api_hits = stage3_title_hits の行数 = stage3_queries の api_hits。合わなければ止まる。
    """
    b = panel.filter((pl.col("corpus") == "books") & (pl.col("month") == 0))

    def mart(term: str, metric: str, seg_all: bool) -> dict[int, int]:
        s = b.filter((pl.col("term") == term) & (pl.col("metric") == metric))
        s = (
            s.filter(pl.col("segment") == "all")
            if seg_all
            else s.filter(pl.col("segment").str.starts_with("ndc:"))
        )
        return {
            int(r["year"]): int(r["value"])
            for r in s.group_by("year").agg(pl.col("value").sum()).iter_rows(named=True)
        }

    for t in terms:
        hits, api, ndc = mart(t, "hits", True), mart(t, "api_hits", True), mart(t, "hits", False)
        sub = th.filter(pl.col("term") == t)
        rows = Counter(int(y) for y in sub["year"].to_list())
        cnt = Counter(int(y) for y in sub.filter(pl.col("counted"))["year"].to_list())
        qq = {
            int(r["year"]): int(r["api_hits"])
            for r in q.filter(pl.col("term") == t).iter_rows(named=True)
        }
        for y in range(years[0], years[1] + 1):
            if not (api.get(y, -1) == rows.get(y, 0) == qq.get(y, -2)):
                msg = (
                    f"{t} {y}: api_hits {api.get(y)} / rows {rows.get(y, 0)} / queries {qq.get(y)}"
                )
                raise ValueError(msg)
            if hits.get(y, -1) != cnt.get(y, 0):
                msg = f"{t} {y}: hits {hits.get(y)} != counted rows {cnt.get(y, 0)}"
                raise ValueError(msg)
            if ndc.get(y, 0) != hits[y]:
                msg = f"{t} {y}: sum of ndc segments {ndc.get(y, 0)} != hits {hits[y]}"
                raise ValueError(msg)


# ---- figures -------------------------------------------------------------------------------------


def _ys() -> list[int]:
    return list(range(SPAN[0], SPAN[1] + 1))


def fig_small_multiples(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    """19 語の比率。最大の年の順に 5 行 × 4 列。縦軸は語ごとに違う。"""
    plt = _plt()
    ncol = 4
    nrow = math.ceil(len(order) / ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(11.0, 2.0 * nrow + 0.8), sharex=True)
    ys = _ys()
    flat = [ax for row in axes for ax in row]
    for ax, t in zip(flat, order, strict=False):
        c = STAGE_COLOR[STAGE_OF[t]]
        r = rates[t]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
        ax.plot(ys[:-1], [r[y] for y in ys[:-1]], color=c, lw=1.5, marker="o", markersize=2)
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, lw=0.9, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", markersize=3.2, mfc="white", mec=c, ls="")
        p = peaks[t]
        ax.plot([p.max_year], [p.max_rate], marker="s", markersize=3.5, color=INK, ls="")
        ax.set_title(
            f"{t}（最大 {p.max_year}・計 {sum(hits[t].values())} 冊）",
            fontsize=7.2,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
        ax.tick_params(labelsize=6.5)
    for ax in flat[len(order) :]:
        ax.axis("off")
    if len(flat) > len(order):
        legend_ax = flat[len(order)]
        for stage, color in STAGE_COLOR.items():
            legend_ax.plot([], [], color=color, lw=2, label=stage)
        legend_ax.legend(fontsize=7, frameon=False, loc="center left", title="語を取った段")
    fig.suptitle(
        "題名に語を含む図書の比率（図書 10 万冊当たりの冊数、19 語、2000–2025 年）。"
        "比率が最大の年の順（左上から右へ）",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.022,
        "縦軸は語ごとに違う。横軸は検索した年（API の出版年の検索条件、n = 26 年）。"
        "灰色の帯 = 基準期 2005–2014、"
        "橙の帯 = 2023–2025、■ = 比率が最大の年、白抜き・点線 = 2025 年は暫定。",
        fontsize=6.8,
        color=INK,
        ha="left",
    )
    fig.text(0.01, 0.006, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.035, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_heatmap(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    """語ごとに最大の年 = 1 とした比率の濃淡。行は最大の年の順。"""
    plt = _plt()
    ys = _ys()
    mat = [[rates[t][y] / peaks[t].max_rate for y in ys] for t in order]
    fig, ax = plt.subplots(figsize=(9.0, 0.32 * len(order) + 1.6))
    im = ax.imshow(mat, aspect="auto", cmap="Greys", vmin=0, vmax=1, interpolation="nearest")
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([f"{t}（{peaks[t].max_year}）" for t in order], fontsize=7.5)
    ax.set_xticks(range(0, len(ys), 5))
    ax.set_xticklabels([str(ys[i]) for i in range(0, len(ys), 5)], fontsize=7.5)
    for i, t in enumerate(order):
        j = ys.index(peaks[t].max_year)
        ax.plot([j], [i], marker="s", markersize=4, mfc="none", mec=SERIES[1], ls="")
    ax.axvline(len(ys) - 1.5, color=SERIES[1], lw=0.8, linestyle=":")
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("比率の相対値（語ごとに最大の年 = 1）", fontsize=7.5)
    cb.ax.tick_params(labelsize=7)
    ax.set_title(
        "題名に語を含む図書の比率の相対値（19 語、行は比率が最大の年の順。括弧は最大の年）",
        fontsize=9,
        loc="left",
    )
    ax.set_xlabel(
        "検索した年（API の出版年の検索条件、n = 26 年。"
        "橙の枠 = 最大の年、点線の右 = 2025 年は暫定）",
        fontsize=7.5,
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_mix(mix: Mapping[str, Sequence[Mapping[str, int]]], path: Path) -> None:
    """3 語の時期ごとの NDC 綱の構成（数えた行。分類なしを含む 100% 積み上げ）。"""
    plt = _plt()
    fig, axes = plt.subplots(1, len(MIX_TERMS), figsize=(10.5, 5.6), sharey=True)
    palette = [SERIES[0], SERIES[1], SERIES[2], SERIES[3], SERIES[4]]
    for ax, t in zip(axes, MIX_TERMS, strict=True):
        per = mix[t]
        overall: Counter[str] = Counter()
        for c in per:
            overall.update({k: v for k, v in c.items() if k != "none"})
        top = [k for k, _ in sorted(overall.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
        cats = [*top, "other", "none"]
        colors = {**dict(zip(top, palette, strict=False)), "other": "#a9b8c9", "none": "#e2e2e2"}
        labels = {
            **{k: f"{k} {NDC2_NAMES.get(k, '?')}" for k in top},
            "other": "ほかの綱",
            "none": "分類なし",
        }
        xs = list(range(len(MIX_PERIODS)))
        bottom = [0.0] * len(MIX_PERIODS)
        for cat in cats:
            vals = []
            for c in per:
                n = sum(c.values())
                if cat == "other":
                    v = sum(x for k, x in c.items() if k not in top and k != "none")
                else:
                    v = c.get(cat, 0)
                vals.append(v / n if n else 0.0)
            ax.bar(xs, vals, bottom=bottom, color=colors[cat], label=labels[cat], width=0.7)
            bottom = [b + v for b, v in zip(bottom, vals, strict=True)]
        ax.set_xticks(xs)
        ax.set_xticklabels(
            [
                f"{a}–{b}\n(n = {sum(c.values())})"
                for (a, b), c in zip(MIX_PERIODS, per, strict=True)
            ],
            fontsize=6.8,
        )
        ax.set_title(f"{t}", fontsize=9, loc="left")
        ax.set_ylim(0, 1)
        _style(ax)
        ax.legend(fontsize=6.3, frameon=False, loc="upper left", bbox_to_anchor=(0, -0.24), ncol=2)
    axes[0].set_ylabel("数えた行に占める割合（のべ、検索した年）", fontsize=8)
    fig.suptitle(
        "「解像度」「構造化」「意思決定」を題名に含む図書の NDC 綱（2 桁）の構成、時期別",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.01,
        f"綱は語ごとの全期間の上位 5 綱。2025 年は暫定。出典: {SOURCE_TEXT}",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _f(x: float, d: int = 3) -> str:
    return "–" if math.isnan(x) else f"{x:.{d}f}"


def _tk(t: Takeoff | None) -> str:
    if t is None:
        return "当てられない（基準期の比率 0）"
    return "なし" if t.year is None else str(t.year)


def _ndc_cell(counts: Mapping[str, int], k: int) -> str:
    top, n = top_ndc(counts, k)
    if not top:
        return "–"
    return "、".join(f"{c} {NDC2_NAMES.get(c, '?')} {v}（{s:.0%}）" for c, v, s in top) + (
        f"［分類あり {n}］"
    )


def _in_period(
    rows: Iterable[Mapping[str, object]], p: tuple[int, int]
) -> list[Mapping[str, object]]:
    return [r for r in rows if p[0] <= int(str(r["year"])) <= p[1]]


def _p(p: tuple[int, int]) -> str:
    return f"{p[0]}–{p[1]}"


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    nd = dd / "staged" / "ndl"
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(nd / "title_hits.parquet")
    th2 = pl.read_parquet(nd / "stage2_title_hits.parquet")
    q2 = pl.read_parquet(nd / "stage2_queries.parquet")
    th3 = pl.read_parquet(nd / "stage3_title_hits.parquet")
    q3 = pl.read_parquet(nd / "stage3_queries.parquet")

    s1 = book_series(panel)
    check_against_titles(panel, titles, s1)
    h2, a2 = stage2_series(panel, "hits"), stage2_series(panel, "api_hits")
    check_stage2(h2, a2, th2, q2)
    check_stage3(panel, th3, q3)
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    hits: dict[str, dict[int, int]] = {}
    api: dict[str, dict[int, int]] = {}
    for t in ALL_TERMS:
        hits[t] = _series(b.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), t)
        api[t] = _series(b.filter((pl.col("metric") == "api_hits") & (pl.col("term") == t)), t)
    for t in _STAGE1_ONLY:
        assert hits[t] == s1.hits[t]
    for t in STAGE2_TERMS:
        assert hits[t] == h2[t]
    # 「自己肯定感」「メタ認知」: stage3 の行は第 1 段の title_hits（books）と同じ書誌・同じ判定
    cols = ["term", "year", "bib_id", "counted", "ndc2"]
    shared = [t for t in STAGE3_TERMS if t in COMPARISON_TERMS]
    a = titles.filter((pl.col("corpus") == "books") & pl.col("term").is_in(shared)).select(cols)
    c = th3.filter(pl.col("term").is_in(shared)).select(cols)
    if a.sort(cols).rows() != c.sort(cols).rows():
        msg = "stage3 rows of the shared terms differ from title_hits"
        raise ValueError(msg)

    total = s1.total
    ys = _ys()
    rates = {t: per_100k(hits[t], total) for t in ALL_TERMS}
    keep = ["term", "year", "bib_id", "title", "issued", "ndc2", "language", "in_title", "counted"]
    rows = pl.concat(
        [
            titles.filter(
                (pl.col("corpus") == "books") & pl.col("term").is_in(list(_STAGE1_ONLY))
            ).select(keep),
            th2.select(keep),
            th3.select(keep),
        ]
    )
    row_dicts = list(rows.iter_rows(named=True))

    print("# R8 前後の語の探索（第 3 段、2026-12-15。仮説なし・判定なし）")
    print(
        f"gengoka_trend_panel {panel.height} rows、stage3_title_hits {th3.height} rows、"
        f"stage3_queries {q3.height} rows、stage2_title_hits {th2.height} rows、"
        f"title_hits {titles.height} rows"
    )
    print(
        "照合: 第 3 段の 12 語 × 26 年で mart の hits = stage3_title_hits の数えた行の数 = "
        "NDC 綱別（ndc:NN・ndc:none）の和、api_hits = stage3_title_hits の行数 = "
        "stage3_queries の api_hits（すべて一致）。"
        "第 1 段の 5 語と分母は R1、第 2 段の 4 語は R6 と同じ照合。"
        "「自己肯定感」「メタ認知」の stage3 の行は title_hits（books）の行と同じ"
        "（語・年・書誌・数えたか・NDC が一致）"
    )
    print(f"語: {len(ALL_TERMS)}（" + "、".join(f"{t}［{STAGE_OF[t]}］" for t in ALL_TERMS) + "）")
    lo, hi = min(total, key=total.__getitem__), max(total, key=total.__getitem__)
    print(
        f"図書の総数（分母）: 最小 {total[lo]:,}（{lo} 年）、最大 {total[hi]:,}（{hi} 年）、"
        f"2005–2014 の平均 {period_mean({y: float(v) for y, v in total.items()}, BASE):,.1f}、"
        f"2023–2025 の平均 {period_mean({y: float(v) for y, v in total.items()}, RECENT):,.1f}"
    )

    # ---- 題名の判定
    print("\n## 題名の判定（第 3 段の 12 語、図書、2000–2025 年ののべ行数）")
    _head(
        "語",
        "API が返した行",
        "本題名に文字列なし",
        "数えた行（= hits の 26 年計）",
        "数えた行の異なる書誌",
        "2 つ以上の検索した年に出る書誌",
        "検索した年 ≠ 出版年の数えた行",
        "出版年が空の数えた行",
        "数えた行の言語（jpn 以外）",
        "NDC 分類なしの数えた行",
    )
    for t in STAGE3_TERMS:
        sub = th3.filter(pl.col("term") == t)
        cnt3 = sub.filter(pl.col("counted")).with_columns(
            pl.col("issued").str.slice(0, 4).cast(pl.Int64, strict=False).alias("iy")
        )
        n_multi = cnt3.group_by("bib_id").len().filter(pl.col("len") > 1).height
        neq = cnt3.filter(pl.col("iy").is_not_null() & (pl.col("iy") != pl.col("year"))).height
        blank = cnt3.filter(pl.col("iy").is_null()).height
        lang = Counter(cnt3["language"].to_list())
        other = {
            k or "（空欄）": v
            for k, v in sorted(lang.items(), key=lambda kv: kv[0] or "")
            if k != "jpn"
        }
        print(
            f"| {t} | {sub.height} | {sub.height - cnt3.height} | {cnt3.height} "
            f"| {cnt3['bib_id'].n_unique()} | {n_multi} | {neq} | {blank} | {other or 'なし'} "
            f"| {cnt3['ndc2'].null_count()} |"
        )

    # ---- 年別
    groups = (
        ("第 1 段・第 2 段の 7 語", (*_STAGE1_ONLY, *STAGE2_TERMS)),
        ("第 3 段の 12 語", STAGE3_TERMS),
    )
    for gname, gterms in groups:
        print(f"\n## 年別の冊数（hits / api_hits）: {gname}")
        print("| 年 | " + " | ".join(gterms) + " | 図書の総数 |")
        print("|---|" + "---|" * (len(gterms) + 1))
        for y in ys:
            print(
                f"| {y} | "
                + " | ".join(f"{hits[t][y]} / {api[t][y]}" for t in gterms)
                + f" | {total[y]:,} |"
            )
        print(
            "| 計 | "
            + " | ".join(f"{sum(hits[t].values())} / {sum(api[t].values())}" for t in gterms)
            + " | – |"
        )
    for gname, gterms in groups:
        print(f"\n## 年別の比率（図書 10 万冊当たり）: {gname}")
        print("| 年 | " + " | ".join(gterms) + " |")
        print("|---|" + "---|" * len(gterms))
        for y in ys:
            print(f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in gterms) + " |")

    # ---- 語ごとの量
    peaks = {t: peak_ratio(rates[t]) for t in ALL_TERMS}
    peaks24 = {
        t: peak_ratio(rates[t], recent=RECENT_2024, span=(SPAN[0], END_2024)) for t in ALL_TERMS
    }
    mult = {t: period_ratio(rates[t], RECENT, BASE) for t in ALL_TERMS}
    mult24 = {t: period_ratio(rates[t], RECENT_2024, BASE) for t in ALL_TERMS}
    order = by_peak(peaks, ALL_TERMS)

    print("\n## 語ごとの量（主: 2025 年まで。2025 年は暫定）")
    _head(
        "語",
        "段",
        "26 年計の冊数（hits）",
        "基準期の冊数",
        "2023–2025 の冊数",
        "最大の年",
        "最大の年の比率（冊数）",
        "基準期の平均比率",
        "2023–2025 の平均比率",
        "頂点比",
        "倍率（2023–2025 ÷ 基準期）",
    )
    for t in ALL_TERMS:
        pk = peaks[t]
        print(
            f"| {t} | {STAGE_OF[t]} | {sum(hits[t].values())} "
            f"| {sum(hits[t][y] for y in range(BASE[0], BASE[1] + 1))} "
            f"| {sum(hits[t][y] for y in range(RECENT[0], RECENT[1] + 1))} "
            f"| {pk.max_year} | {pk.max_rate:.3f}（{hits[t][pk.max_year]}） "
            f"| {period_mean(rates[t], BASE):.3f} | {pk.recent_mean:.3f} | {_f(pk.ratio)} "
            f"| {_f(mult[t])} |"
        )
    print("\n## 語ごとの量（2024 年までの版: 直近 2023–2024、最大は 2000–2024 から）")
    _head("語", "最大の年", "最大の年の比率（冊数）", "2023–2024 の平均比率", "頂点比", "倍率")
    for t in ALL_TERMS:
        pk = peaks24[t]
        print(
            f"| {t} | {pk.max_year} | {pk.max_rate:.3f}（{hits[t][pk.max_year]}） "
            f"| {pk.recent_mean:.3f} | {_f(pk.ratio)} | {_f(mult24[t])} |"
        )

    print("\n## 最大の年の順（主。並べば語の並びの順）")
    _head(
        "順", "語", "段", "最大の年", "2024 年までの版の最大の年", "頂点比", "倍率", "26 年計の冊数"
    )
    for i, t in enumerate(order, 1):
        print(
            f"| {i} | {t} | {STAGE_OF[t]} | {peaks[t].max_year} | {peaks24[t].max_year} "
            f"| {_f(peaks[t].ratio)} | {_f(mult[t])} | {sum(hits[t].values())} |"
        )
    print(
        "最大の年ごとの語の数: "
        + "、".join(
            f"{y} {n}" for y, n in sorted(Counter(peaks[t].max_year for t in ALL_TERMS).items())
        )
    )
    print(
        "\n参考: 比率が最大の年の比率に対して 0.9 以上の年"
        "（語ごと。最大の年が 1 年だけ突出しているかを見る）"
    )
    for t in order:
        near = [
            y for y in ys if round(rates[t][y], _DIGITS) >= round(0.9 * peaks[t].max_rate, _DIGITS)
        ]
        print(f"- {t}: " + "、".join(str(y) for y in near))

    # ---- 離陸年
    print("\n## R1 の離陸年の定義を機械的に当てた年（値だけ。判定しない）")
    _head(
        "語",
        "基準期の冊数",
        "基準期の平均比率",
        "設計書の規則どおり（使った定義）",
        "比率 3 倍を当てた版",
        "年 5 件を当てた版",
        "設計書の規則どおり、2024 年まで",
    )
    for t in ALL_TERMS:
        tv = takeoff_versions(hits[t], total)
        tv24 = takeoff_versions(hits[t], total, end=END_2024)
        rule = "比率 3 倍" if tv.auto.rule == "ratio" else "年 5 件"
        print(
            f"| {t} | {tv.auto.base_count} | {tv.auto.base_mean:.3f} | {_tk(tv.auto)}（{rule}） "
            f"| {_tk(tv.ratio)} | {_tk(tv.count)} | {_tk(tv24.auto)} |"
        )
    print("（「なし」= その定義で、以後のすべての年が閾値以上になる年が無い）")

    # ---- 後から足した: 出版年で 1 回
    print(
        "\n## 後から足した（値を見た後、探索的）: "
        "書誌を出版年（issued の最初の年）で 1 回だけ数えた版"
    )
    print(
        "（R6 の issued_counts_known。同じ書誌が 2 つ以上の検索した年に出る語があったため。"
        "分母は同じ図書の総数で、分母の側の重複は取り除けない）"
    )
    _head(
        "語",
        "主の 26 年計",
        "出版年で 1 回の 26 年計",
        "出版年が空で除いた行",
        "出版年が 2000–2025 年の外で数えない書誌",
        "最大の年（主 → 出版年）",
        "最大の年（出版年、2024 年まで）",
        "頂点比（主 → 出版年）",
        "倍率（主 → 出版年）",
    )
    ics: dict[str, dict[int, int]] = {}
    for t in ALL_TERMS:
        trows = [r for r in row_dicts if r["term"] == t]
        ic, skipped = issued_counts_known(trows, ys)
        ics[t] = ic
        ir = per_100k(ic, total)
        pi = peak_ratio(ir)
        pi24 = peak_ratio(ir, recent=RECENT_2024, span=(SPAN[0], END_2024))
        print(
            f"| {t} | {sum(hits[t].values())} | {sum(ic.values())} | {skipped} "
            f"| {issued_outside(trows, ys)} "
            f"| {peaks[t].max_year} → {pi.max_year} | {pi24.max_year} "
            f"| {_f(peaks[t].ratio)} → {_f(pi.ratio)} "
            f"| {_f(mult[t])} → {_f(period_ratio(ir, RECENT, BASE))} |"
        )
    print("\n出版年で 1 回の版の年別の冊数（最大の年が主と変わった語）")
    moved = [
        t for t in ALL_TERMS if peak_ratio(per_100k(ics[t], total)).max_year != peaks[t].max_year
    ]
    print("| 年 | " + " | ".join(f"{t}（主 / 出版年）" for t in moved) + " |")
    print("|---|" + "---|" * len(moved))
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{hits[t][y]} / {ics[t][y]}" for t in moved) + " |")

    # ---- NDC
    print("\n## NDC 2 桁の内訳（数えた行、のべ。上位 3 綱と、分類のある行に占める割合）")
    _head(
        "語",
        f"全期間 {_p(SPAN)}",
        "分類なし（全期間）",
        f"{_p(SINCE_2020)}",
        f"分類なし（{_p(SINCE_2020)}）",
    )
    for t in ALL_TERMS:
        ca = ndc_counts(row_dicts, t, SPAN)
        cs = ndc_counts(row_dicts, t, SINCE_2020)
        print(
            f"| {t} | {_ndc_cell(ca, TOP_ALL)} | {ca.get('none', 0)} "
            f"| {_ndc_cell(cs, TOP_ALL)} | {cs.get('none', 0)} |"
        )

    print("\n## 「解像度」「構造化」「意思決定」の時期ごとの NDC（上位 5 綱、数えた行、のべ）")
    mix: dict[str, list[dict[str, int]]] = {}
    for t in MIX_TERMS:
        mix[t] = [ndc_counts(row_dicts, t, p) for p in MIX_PERIODS]
        print(f"\n### {t}")
        _head("期間", "数えた行", "分類なし", "上位 5 綱")
        for per, cc in zip(MIX_PERIODS, mix[t], strict=True):
            print(
                f"| {_p(per)} | {sum(cc.values())} | {cc.get('none', 0)} "
                f"| {_ndc_cell(cc, TOP_MIX)} |"
            )
    print(
        "\n「構造化」の数えた行のうち本題名に「非構造化」を含む行（除外しない）: "
        + "、".join(
            f"{_p(p)} {titles_containing(_in_period(row_dicts, p), '構造化', '非構造化')}"
            for p in MIX_PERIODS
        )
        + f"（全期間 {titles_containing(row_dicts, '構造化', '非構造化')}）"
    )

    # ---- 自己肯定感 / 自己効力感
    ka, kb = PAIR
    print(f"\n## 「{ka}」と「{kb}」")
    _head("年", f"{ka} の冊数", f"{kb} の冊数", "比（冊数）", f"{ka} の比率", f"{kb} の比率")
    for y in ys:
        print(
            f"| {y} | {hits[ka][y]} | {hits[kb][y]} "
            f"| {_f(count_ratio(hits[ka][y], hits[kb][y]), 2)} "
            f"| {rates[ka][y]:.3f} | {rates[kb][y]:.3f} |"
        )
    print("\n期間ごと")
    _head("期間", f"{ka}", f"{kb}", "比（冊数）")
    for per in ((2000, 2004), BASE, (2015, 2019), (2020, 2022), RECENT, SPAN):
        na = sum(hits[ka][y] for y in range(per[0], per[1] + 1))
        nb = sum(hits[kb][y] for y in range(per[0], per[1] + 1))
        print(f"| {_p(per)} | {na} | {nb} | {_f(count_ratio(na, nb), 2)} |")
    for t in PAIR:
        nc = ndc_counts(row_dicts, t, SPAN)
        print(f"- {t} の NDC（全期間）: {_ndc_cell(nc, 5)}、分類なし {nc.get('none', 0)}")
    ba = set(th3.filter((pl.col("term") == ka) & pl.col("counted"))["bib_id"].to_list())
    bb = set(th3.filter((pl.col("term") == kb) & pl.col("counted"))["bib_id"].to_list())
    print(f"- 両方で数えた書誌（異なる書誌）: {len(ba & bb)}")

    # ---- 重なり
    print("\n## 第 3 段の 12 語のうち 2 語以上で数えた書誌（同じ検索した年）")
    by_year, distinct = multi_term_bibs(th3.iter_rows(named=True))
    print(
        f"異なる書誌 {distinct}、年別 "
        + ("、".join(f"{y} {n}" for y, n in by_year.items()) or "なし")
    )
    pairs3 = (
        th3.filter(pl.col("counted"))
        .group_by("year", "bib_id")
        .agg(pl.col("term").sort().str.join("+").alias("terms"))
        .filter(pl.col("terms").str.contains(r"\+"))
    )
    print(
        "語の組: "
        + "、".join(
            f"{r['terms']} {r['len']}"
            for r in pairs3.group_by("terms")
            .len()
            .sort(["len", "terms"], descending=[True, False])
            .iter_rows(named=True)
        )
    )
    cg = set(
        titles.filter(
            (pl.col("corpus") == "books") & (pl.col("term") == TARGET) & pl.col("counted")
        )["bib_id"].to_list()
    )
    c3 = set(th3.filter(pl.col("counted"))["bib_id"].to_list())
    print(f"「言語化」と第 3 段の語のどれかの両方で数えた書誌: {len(cg & c3)}")

    # ---- 数え方の違いの確認
    print("\n## 数え方の比較（26 年計）")
    _head(
        "語",
        "hits（主。数えた行）",
        "API が返した行",
        "数えた行の (検索した年, 書誌) の組",
        "数えた行の異なる書誌",
    )
    for t in ALL_TERMS:
        sub = rows.filter((pl.col("term") == t) & pl.col("counted"))
        pairs = sub.select("year", "bib_id").unique().height
        print(
            f"| {t} | {sum(hits[t].values())} | {sum(api[t].values())} | {pairs} "
            f"| {sub['bib_id'].n_unique()} |"
        )

    fig_dir: Path = args.fig_dir
    fig_small_multiples(order, rates, hits, peaks, fig_dir / "r8_rates_by_peak.png")
    fig_heatmap(order, rates, peaks, fig_dir / "r8_relative_heatmap.png")
    fig_mix(mix, fig_dir / "r8_ndc_mixed.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r8_*.png"))))


if __name__ == "__main__":
    main()
