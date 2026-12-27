"""R3: 題名に「言語化」を含む雑誌記事と図書の比較（H3）。記述のみ。

事前登録: design/themes/gengoka-trend.md（2026-12-13）。
  追記 2026-12-13（値を見る前）: 指標 A は CiNii でなく国立国会図書館の雑誌記事索引
  （dpid="zassaku"）。H3 の「論文」は「雑誌記事索引に採録された記事・論文」に読み替える。
  追記 2026-12-14 は判定基準を変えていない。
  倍率   = 2020〜2025 年の平均比率 ÷ 2005〜2014 年の平均比率。B（図書）と A（雑誌記事）で出す。
  H3     図書の倍率が 3 以上で、かつ A の倍率が図書の倍率の半分以下なら整合。
         A の倍率が図書の倍率以上なら不支持。間は部分的。
  併記   D（国会会議録）の倍率と離陸年 → D は未取得なので併記できない（代わりのデータで埋めない）。
  記述   A の離陸年（H1 と同じ定義。R1 の takeoff をそのまま使う）。
  期間   2025 年は暫定。判定は 2024 年までの版（2020〜2024 年）も併記する（設計書「期間」）。

設計書に定めが無く、このスクリプトで決めたこと（report に書く）:
  - 「平均比率」は各年の比率の単純平均（R1 で決めた定義と同じ。値を見る前）。
    件数の合計 ÷ 総数の合計の版を併記する（判定には使わない）。
  - 倍率の基準期の平均比率が 0 なら倍率は定義できないので判定不能とする。
  - 比較の前に小数 9 桁で丸める（R1 と同じ）。
  - 図書の基準期の件数が少ないことへの感度（探索的、判定に使わない）:
    基準期の 1 年だけ件数を ±1 した倍率の範囲（base_perturbations）と、
    基準期に図書を何冊足すと判定が変わるか（base_hits_to_flip。2005 年から順に 1 冊ずつ足す）。
  - 総数（分母）の前年比は全年を表に出す（段差の閾値は決めない）。

探索的（判定に使わない）: 図書の書誌を最初の出版年で 1 回だけ数える版
（設計書の追記で併記を決めた）。
比較語 4 語の倍率（参考の表）。
値を見た後に追加（探索的）: 図書と雑誌記事で比率が基準期の平均の 1.5・2・3 倍を初めて超えた年
（first_crossing）、雑誌記事から連載の回（SERIES_PATTERNS）を除いた版（counts_without）。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet、
data/staged/ndl/title_hits.parquet、data/staged/ndl/queries.parquet のみ。乱数・現在時刻なし。

    uv run python -m theme_gengoka_trend.analysis.a20261214_r3_articles \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]

純粋関数（period_mean_rate, pooled_rate, multiplier, judge_h3, base_perturbations,
base_hits_to_flip, year_over_year, same_title_extra, first_crossing, counts_without）は
tests/test_analysis_r3.py で検証する。
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    BASE,
    END_2024,
    INK,
    MULT,
    MUTED,
    ROOT_DIR,
    SERIES,
    SPAN,
    TERMS,
    THEME_DIR,
    BookSeries,
    Takeoff,
    _head,
    _plt,
    _series,
    _style,
    _y,
    book_series,
    check_against_titles,
    issued_counts,
    load,
    per_100k,
    takeoff,
)
from theme_gengoka_trend.terms import EXCLUDED_PREFIXES, TARGET

RECENT = (2020, 2025)
RECENT_2024 = (2020, END_2024)
BOOK_MIN = 3.0
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ・雑誌記事索引、2026-12-13 取得）"
    "を加工して作成"
)

_DIGITS = 9

# 連載の回（値を見た後に分析者が選んだ文字列。探索的な版だけで使う）
SERIES_PATTERNS: tuple[str, ...] = (
    "組織を動かす「言語化」",
    "保険法研究方法論の現在地の言語化",
    "保育を言語化する",
)


# ---- pure helpers -------------------------------------------------------------------------------


def _years_of(period: tuple[int, int]) -> range:
    return range(period[0], period[1] + 1)


def period_mean_rate(rate: Mapping[int, float], period: tuple[int, int]) -> float:
    """期間の各年の比率の単純平均。期間の年が欠けていれば止まる。"""
    ys = _years_of(period)
    missing = [y for y in ys if y not in rate]
    if missing:
        msg = f"rate lacks years {missing}"
        raise ValueError(msg)
    return sum(rate[y] for y in ys) / len(ys)


def pooled_rate(
    hits: Mapping[int, int], totals: Mapping[int, int], period: tuple[int, int]
) -> float:
    """期間の件数の合計 ÷ 総数の合計 × 10 万。年の欠け・総数 0 で止まる。"""
    ys = _years_of(period)
    missing = [y for y in ys if y not in hits or y not in totals]
    if missing:
        msg = f"series lacks years {missing}"
        raise ValueError(msg)
    t = sum(totals[y] for y in ys)
    if t <= 0:
        msg = f"total over {period} is {t}"
        raise ValueError(msg)
    return sum(hits[y] for y in ys) / t * 100_000.0


@dataclass(frozen=True)
class Mult:
    base_count: int
    recent_count: int
    base_rate: float  # 10 万件当たり
    recent_rate: float
    ratio: float  # recent_rate ÷ base_rate。base_rate = 0 なら nan


def multiplier(
    hits: Mapping[int, int],
    totals: Mapping[int, int],
    *,
    base: tuple[int, int] = BASE,
    recent: tuple[int, int] = RECENT,
    pooled: bool = False,
) -> Mult:
    """H3 の倍率 = recent の平均比率 ÷ base の平均比率。

    pooled = False（主）: 各年の比率の単純平均。True: 件数の合計 ÷ 総数の合計。
    """
    if pooled:
        b, r = pooled_rate(hits, totals, base), pooled_rate(hits, totals, recent)
    else:
        rate = per_100k(hits, totals)
        b, r = period_mean_rate(rate, base), period_mean_rate(rate, recent)
    ratio = r / b if round(b, _DIGITS) > 0 else math.nan
    return Mult(
        sum(hits[y] for y in _years_of(base)),
        sum(hits[y] for y in _years_of(recent)),
        b,
        r,
        ratio,
    )


def judge_h3(book: float, article: float) -> str:
    """図書の倍率 >= 3 かつ 記事の倍率 <= 図書の倍率 ÷ 2 なら整合。

    記事の倍率 >= 図書の倍率なら不支持。間は部分的。
    """
    if math.isnan(book) or math.isnan(article):
        return "判定不能"
    b, a = round(book, _DIGITS), round(article, _DIGITS)
    if b >= BOOK_MIN and a <= round(book / 2, _DIGITS):
        return "整合"
    if a >= b:
        return "不支持"
    return "部分的"


def base_perturbations(
    hits: Mapping[int, int],
    totals: Mapping[int, int],
    *,
    base: tuple[int, int] = BASE,
    recent: tuple[int, int] = RECENT,
    delta: int,
) -> dict[int, Mult]:
    """探索的: 基準期の 1 年だけ件数を delta 動かした倍率。件数が負になる年は飛ばす。"""
    out: dict[int, Mult] = {}
    for y in _years_of(base):
        if hits[y] + delta < 0:
            continue
        h = dict(hits)
        h[y] += delta
        out[y] = multiplier(h, totals, base=base, recent=recent)
    return out


def base_hits_to_flip(
    hits: Mapping[int, int],
    totals: Mapping[int, int],
    other_ratio: float,
    *,
    base: tuple[int, int] = BASE,
    recent: tuple[int, int] = RECENT,
    limit: int = 1000,
) -> int | None:
    """探索的: 基準期に 1 件ずつ（base[0] の年から順に巡回して）足すと、
    何件目で H3 の判定が変わるか。

    hits は図書、other_ratio は記事の倍率（固定）。limit 件までに変わらなければ None。
    """
    start = judge_h3(multiplier(hits, totals, base=base, recent=recent).ratio, other_ratio)
    h = dict(hits)
    ys = list(_years_of(base))
    for k in range(1, limit + 1):
        h[ys[(k - 1) % len(ys)]] += 1
        if judge_h3(multiplier(h, totals, base=base, recent=recent).ratio, other_ratio) != start:
            return k
    return None


def year_over_year(series: Mapping[int, int]) -> dict[int, float]:
    """前年比の変化率（2 年目以降）。年が連続していなければ止まる。"""
    ys = sorted(series)
    if ys != list(range(ys[0], ys[-1] + 1)):
        msg = "years must be consecutive"
        raise ValueError(msg)
    return {y: series[y] / series[y - 1] - 1.0 for y in ys[1:]}


def same_title_extra(rows: Iterable[Mapping[str, object]]) -> dict[int, int]:
    """数えた行のうち、同じ検索した年に同じ題名の行がすでにある行の数（年ごと。0 の年は省く）。"""
    seen: Counter[tuple[int, str]] = Counter()
    for r in rows:
        if r["counted"]:
            seen[(int(str(r["year"])), str(r["title"]))] += 1
    out: Counter[int] = Counter()
    for (y, _t), n in seen.items():
        if n > 1:
            out[y] += n - 1
    return dict(sorted(out.items()))


def first_crossing(
    rate: Mapping[int, float],
    base_mean: float,
    mult: float,
    *,
    after: int = BASE[1],
    end: int = SPAN[1],
) -> int | None:
    """探索的: after より後で、比率が base_mean × mult 以上になった最初の年。

    以後の持続は問わない。end より後の年は見ない。
    """
    th = round(mult * base_mean, _DIGITS)
    for y in sorted(rate):
        if after < y <= end and round(rate[y], _DIGITS) >= th:
            return y
    return None


def counts_without(
    rows: Iterable[Mapping[str, object]], patterns: Sequence[str], years: Iterable[int]
) -> dict[int, int]:
    """探索的: 数えた行のうち、題名に patterns のどれかを含む行を除いた年別の件数（検索した年）。"""
    c: Counter[int] = Counter()
    for r in rows:
        if not r["counted"] or any(p in str(r["title"]) for p in patterns):
            continue
        c[int(str(r["year"]))] += 1
    return {y: c.get(y, 0) for y in years}


# ---- data ----------------------------------------------------------------------------------------


def article_series(panel: pl.DataFrame) -> BookSeries:
    """雑誌記事の年次（month = 0）・segment = all の行。年の欠け・重複で止まる。"""
    a = panel.filter(
        (pl.col("corpus") == "articles") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    total = _series(a.filter((pl.col("metric") == "total") & (pl.col("term") == "")), "a total")
    hits = {
        t: _series(a.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), f"a hits {t}")
        for t in TERMS
    }
    api = {
        t: _series(a.filter((pl.col("metric") == "api_hits") & (pl.col("term") == t)), f"a api {t}")
        for t in TERMS
    }
    return BookSeries(total, hits, api)


def check_articles(titles: pl.DataFrame, s: BookSeries) -> None:
    """mart と title_hits の照合（雑誌記事）: hits = counted の行数、api_hits = 行数。"""
    arts = titles.filter(pl.col("corpus") == "articles")
    for t in TERMS:
        sub = arts.filter(pl.col("term") == t)
        rows = {
            int(r["year"]): int(r["len"]) for r in sub.group_by("year").len().iter_rows(named=True)
        }
        cnt = {
            int(r["year"]): int(r["len"])
            for r in sub.filter(pl.col("counted")).group_by("year").len().iter_rows(named=True)
        }
        for y in range(SPAN[0], SPAN[1] + 1):
            if s.api_hits[t][y] != rows.get(y, 0):
                msg = f"articles {t} {y}: api_hits {s.api_hits[t][y]} != rows {rows.get(y, 0)}"
                raise ValueError(msg)
            if s.hits[t][y] != cnt.get(y, 0):
                msg = f"articles {t} {y}: hits {s.hits[t][y]} != counted {cnt.get(y, 0)}"
                raise ValueError(msg)


# ---- figures -------------------------------------------------------------------------------------


def _line(ax: Any, ys: list[int], vals: list[float], color: str, label: str | None = None) -> None:
    """2024 年までを実線、2024→2025 を点線、2025 年を白抜き（R1 と同じ表し方）。"""
    ax.plot(ys[:-1], vals[:-1], color=color, linewidth=1.8, marker="o", markersize=3, label=label)
    ax.plot(ys[-2:], vals[-2:], color=color, linewidth=1.2, linestyle=":")
    ax.plot([ys[-1]], [vals[-1]], marker="o", markersize=4, mfc="white", mec=color, linestyle="")


def _bands(ax: Any) -> None:
    ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
    ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)


def fig_rates(
    b: BookSeries,
    a: BookSeries,
    rb: Mapping[int, float],
    ra: Mapping[int, float],
    mb: Mult,
    ma: Mult,
    path: Path,
) -> None:
    """図書と雑誌記事の「言語化」の比率（上 2 段）と、基準期の平均 = 1 とした相対値（下段）。"""
    plt = _plt()
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(7.6, 8.6), sharex=True)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    cb, ca = SERIES[0], SERIES[1]
    for ax, rate, m, c, unit, name, s in (
        (ax1, rb, mb, cb, "図書 10 万冊当たり（冊）", "図書", b),
        (ax2, ra, ma, ca, "雑誌記事 10 万件当たり（件）", "雑誌記事", a),
    ):
        _bands(ax)
        _line(ax, ys, [rate[y] for y in ys], c)
        ax.axhline(m.base_rate, color=MUTED, linewidth=0.8, xmax=1.0)
        note = (
            f"灰色の線 = 基準期の平均比率 {m.base_rate:.3f}。"
            f"2020–2025 年の平均比率 {m.recent_rate:.3f}、倍率 {m.ratio:.2f}"
        )
        if name == "雑誌記事":
            ax.axhline(MULT * m.base_rate, color=MUTED, linewidth=0.8, linestyle="--")
            note += f"\n破線 = 基準期の平均の 3 倍 {MULT * m.base_rate:.3f}（H1 と同じ定義の閾値）"
        ax.annotate(
            note,
            (0.01, 0.95),
            xycoords="axes fraction",
            va="top",
            fontsize=7,
            color=MUTED,
        )
        ax.set_ylabel(unit, fontsize=8, color=INK)
        ax.set_ylim(bottom=0)
        n = sum(s.hits[TARGET].values())
        ax.set_title(
            f"{name}: 題名に「言語化」を含む{name}の比率"
            f"（のべ {n} {'冊' if name == '図書' else '件'}、"
            f"基準期 {m.base_count}、2020–2025 年 {m.recent_count}）",
            fontsize=8.5,
            color=INK,
            loc="left",
        )
        _style(ax)
    _bands(ax3)
    _line(ax3, ys, [rb[y] / mb.base_rate for y in ys], cb, "図書")
    _line(ax3, ys, [ra[y] / ma.base_rate for y in ys], ca, "雑誌記事")
    ax3.axhline(1.0, color=MUTED, linewidth=0.8)
    ax3.axhline(MULT, color=MUTED, linewidth=0.8, linestyle="--")
    ax3.annotate(
        "灰色の実線 = 1（基準期の平均）、破線 = 3（H1 の離陸の閾値）。\n"
        "雑誌記事は基準期の件数が 10 件以上なので破線で離陸年が決まる。\n"
        "図書は基準期が 8 件なので代替定義（年 5 件）で決まる（R1）。",
        (0.01, 0.5),
        xycoords="axes fraction",
        fontsize=6.5,
        color=MUTED,
    )
    ax3.set_ylabel("基準期の平均比率 = 1 とした相対値（線形軸）", fontsize=8, color=INK)
    ax3.set_ylim(bottom=0)
    ax3.legend(fontsize=7.5, frameon=False, loc="upper left", bbox_to_anchor=(0.0, 0.85))
    ax3.set_title("相対値（図書と雑誌記事を同じ軸で）", fontsize=8.5, color=INK, loc="left")
    _style(ax3)
    ax3.set_xlabel(
        "出版年（n = 26 年。灰色の帯 = 基準期 2005–2014、橙の帯 = 比較期 2020–2025、"
        "白抜き・点線 = 2025 年は暫定）",
        fontsize=7.5,
    )
    fig.suptitle(
        "題名に「言語化」を含む図書と雑誌記事の比率（国立国会図書館、2000–2025 年）",
        fontsize=10,
        x=0.01,
        ha="left",
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.02, 1, 0.98))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_article_counts(
    a: BookSeries,
    excluded: Mapping[int, int],
    not_in_title: Mapping[int, int],
    path: Path,
) -> None:
    """雑誌記事: 上段 = 「言語化」の API の件数の内訳（数えた・除外・本題名に無い）。

    下段 = 総数（分母）。
    """
    plt = _plt()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 6.4), sharex=True)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    c = SERIES[1]
    counted = [a.hits[TARGET][y] for y in ys]
    exc = [excluded.get(y, 0) for y in ys]
    nit = [not_in_title.get(y, 0) for y in ys]
    ax1.bar(
        ys,
        counted,
        color=[c if y < SPAN[1] else "white" for y in ys],
        edgecolor=c,
        width=0.7,
        label="数えた（本題名に「言語化」あり、除外なし）",
    )
    ax1.bar(
        ys,
        exc,
        bottom=counted,
        color="#c9c9c9",
        width=0.7,
        label="除外（直前が「多」など。本題名にあり）",
    )
    bot2 = [x + e for x, e in zip(counted, exc, strict=True)]
    ax1.bar(
        ys,
        nit,
        bottom=bot2,
        color="#ececec",
        edgecolor="#c9c9c9",
        width=0.7,
        label="本題名に文字列なし（雑誌名・特集名などで当たった）",
    )
    for y, v in zip(ys, counted, strict=True):
        ax1.annotate(
            f"{v}",
            (y, v),
            xytext=(0, -9),
            textcoords="offset points",
            fontsize=6,
            ha="center",
            color="white" if y < SPAN[1] else INK,
        )
    ax1.set_ylabel("題名検索で API が返した記事（件）", fontsize=8, color=INK)
    ax1.legend(fontsize=7, frameon=False, loc="upper left")
    ax1.set_title(
        "雑誌記事索引: 「言語化」の題名検索の結果の内訳（数字 = 数えた件数）",
        fontsize=9,
        color=INK,
        loc="left",
    )
    _style(ax1)
    tot = [a.total[y] / 1000 for y in ys]
    _line(ax2, ys, tot, MUTED)
    ax2.set_ylim(0, max(tot) * 1.12)
    ax2.set_ylabel("雑誌記事の総数（千件、分母）", fontsize=8, color=INK)
    ax2.set_title(
        "雑誌記事索引に採録された記事の総数（題名の条件なし）", fontsize=9, color=INK, loc="left"
    )
    _style(ax2)
    ax2.set_xlabel("出版年（n = 26 年。白抜き・点線 = 2025 年は暫定）", fontsize=7.5)
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _f(x: float, d: int = 3) -> str:
    return "–" if math.isnan(x) else f"{x:.{d}f}"


def _tot_ratio(total: Mapping[int, int]) -> float:
    """総数の 2020–2025 年の平均 ÷ 基準期の平均。"""
    r = sum(total[y] for y in _years_of(RECENT)) / len(_years_of(RECENT))
    return r / (sum(total[y] for y in _years_of(BASE)) / len(_years_of(BASE)))


def _p(p: tuple[int, int]) -> str:
    return f"{p[0]}–{p[1]}"


def _tk(name: str, t: Takeoff) -> str:
    rule = (
        f"比率（閾値 {t.threshold:.3f}）"
        if t.rule == "ratio"
        else f"代替定義（年 {t.threshold:.0f} 件）"
    )
    cells = [name, str(t.base_count), f"{t.base_mean:.3f}", rule, _y(t.year)]
    return "| " + " | ".join(cells) + " |"


def _h3_row(name: str, mb: Mult, ma: Mult, judged: bool) -> str:
    j = judge_h3(mb.ratio, ma.ratio)
    return (
        f"| {name} | {mb.base_count} → {mb.recent_count} "
        f"| {_f(mb.base_rate)} → {_f(mb.recent_rate)} "
        f"| {_f(mb.ratio)} | {ma.base_count} → {ma.recent_count} "
        f"| {_f(ma.base_rate)} → {_f(ma.recent_rate)} | {_f(ma.ratio)} | {_f(mb.ratio / 2)} "
        f"| {j if judged else f'（参考: {j}）'} |"
    )


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, titles = load(args.data_dir)
    queries = pl.read_parquet(args.data_dir / "staged" / "ndl" / "queries.parquet")
    fig_dir: Path = args.fig_dir

    b = book_series(panel)
    check_against_titles(panel, titles, b)
    a = article_series(panel)
    check_articles(titles, a)
    books = titles.filter(pl.col("corpus") == "books")
    arts = titles.filter(pl.col("corpus") == "articles")
    ag = arts.filter(pl.col("term") == TARGET)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    rb = {t: per_100k(b.hits[t], b.total) for t in TERMS}
    ra = {t: per_100k(a.hits[t], a.total) for t in TERMS}

    print("# R3 題名に「言語化」を含む雑誌記事と図書の比較（H3、2026-12-14）")
    print(
        f"gengoka_trend_panel {panel.height} rows（うち articles "
        f"{panel.filter(pl.col('corpus') == 'articles').height}、books "
        f"{panel.filter(pl.col('corpus') == 'books').height}）、"
        f"title_hits {titles.height} rows（うち articles {arts.height}、books {books.height}）、"
        f"queries {queries.height} rows"
    )
    print(
        "照合: 図書は R1 と同じ照合。雑誌記事は 5 語 × 26 年で "
        "mart の hits = title_hits の counted の"
        "行数、api_hits = title_hits の行数（すべて一致）"
    )
    print(
        "雑誌記事の mart の行: month = 0 の年次だけ（月次の行なし）、segment = all だけ"
        f"（{sorted(panel.filter(pl.col('corpus') == 'articles')['segment'].unique().to_list())}）"
    )

    # ---- データの点検
    print("\n## 雑誌記事のデータの点検")
    print("\n### 総数（分母）の推移と前年比")
    yoy = year_over_year(a.total)
    yoy_b = year_over_year(b.total)
    _head("年", "雑誌記事の総数", "前年比", "図書の総数（参考）", "図書の前年比")
    for y in ys:
        c1 = f"{yoy[y] * 100:+.1f}%" if y in yoy else "–"
        c2 = f"{yoy_b[y] * 100:+.1f}%" if y in yoy_b else "–"
        print(f"| {y} | {a.total[y]:,} | {c1} | {b.total[y]:,} | {c2} |")
    big = sorted(yoy, key=lambda y: -abs(yoy[y]))[:5]
    print(
        "前年比の絶対値が大きい 5 年（雑誌記事）: "
        + "、".join(f"{y} {yoy[y] * 100:+.1f}%" for y in big)
    )
    lo, hi = min(a.total, key=a.total.__getitem__), max(a.total, key=a.total.__getitem__)
    print(
        f"最小 {a.total[lo]:,}（{lo} 年）、最大 {a.total[hi]:,}（{hi} 年）。"
        f"基準期 2005–2014 の平均 {sum(a.total[y] for y in _years_of(BASE)) / 10:,.1f}、"
        f"2020–2025 の平均 {sum(a.total[y] for y in _years_of(RECENT)) / 6:,.1f}、"
        f"2020–2024 の平均 {sum(a.total[y] for y in _years_of(RECENT_2024)) / 5:,.1f}"
    )
    print(
        f"基準期の平均に対する比（総数）: 2020–2025 "
        f"{_tot_ratio(a.total):.3f}（図書 {_tot_ratio(b.total):.3f}）"
    )

    print("\n### 取得の分け方（queries の api_hits > 500 は月ごとに分割取得した語 × 年）")
    split = queries.filter(pl.col("api_hits") > 500).sort("corpus", "term", "year")
    for (corp, term), g in split.group_by(["corpus", "term"], maintain_order=True):
        print(f"- {corp} {term}: {g.height} 年（{', '.join(str(y) for y in g['year'].to_list())}）")
    if split.height == 0:
        print("- なし")
    print("分割した語 × 年の月の和 = 年の件数、行数 = API の件数は取得時に確認済み（設計書）。")

    print("\n### 日付の精度（雑誌記事、title_hits ののべ行数）")
    prec = arts.group_by("date_precision").len().sort("date_precision")
    print(
        "- 全語: "
        + "、".join(f"{r['date_precision']} {r['len']:,} 行" for r in prec.iter_rows(named=True))
    )
    agc = ag.filter(pl.col("counted"))
    pc = Counter(agc["date_precision"].to_list())
    print(
        f"- 「言語化」の数えた {agc.height} 行: 年だけ {pc.get('year', 0)}、"
        f"年月以上 {pc.get('month_or_finer', 0)}"
    )
    _head("年", "数えた行", "うち日付が年だけ")
    for y in ys:
        sub = agc.filter(pl.col("year") == y)
        print(f"| {y} | {sub.height} | {int((sub['date_precision'] == 'year').sum())} |")

    print("\n### 同じ記事が複数の行にある件（雑誌記事）")
    ai = arts.with_columns(pl.col("issued").str.slice(0, 4).cast(pl.Int64).alias("iy"))
    _head("語", "行", "異なる bib_id", "2 つ以上の年に出る bib_id", "検索した年 ≠ 出版年の行")
    for t in TERMS:
        sub = ai.filter(pl.col("term") == t)
        multi = sub.group_by("bib_id").len().filter(pl.col("len") > 1).height
        neq = sub.filter(pl.col("iy") != pl.col("year")).height
        print(f"| {t} | {sub.height} | {sub['bib_id'].n_unique()} | {multi} | {neq} |")
    cross = arts.group_by("bib_id").agg(pl.col("term").n_unique().alias("k"))
    print(
        f"2 語以上の検索に出た bib_id: {cross.filter(pl.col('k') > 1).height}"
        "（語ごとに数えるので各語の件数には影響しない）"
    )
    print(
        "issued の文字数: "
        + "、".join(
            f"{r['n']} 文字 {r['len']:,} 行"
            for r in ai.with_columns(pl.col("issued").str.len_chars().alias("n"))
            .group_by("n")
            .len()
            .sort("n")
            .iter_rows(named=True)
        )
    )

    print("\n### 題名の判定（雑誌記事、2000–2025 年ののべ行数）")
    _head("語", "API が返した行", "本題名に文字列なし", "本題名にあり", "うち除外", "数えた")
    for t in TERMS:
        sub = arts.filter(pl.col("term") == t)
        n_in = int(sub["in_title"].sum())
        n_c = int(sub["counted"].sum())
        print(f"| {t} | {sub.height} | {sub.height - n_in} | {n_in} | {n_in - n_c} | {n_c} |")

    print("\n「言語化」の年別の内訳（雑誌記事）")
    exc_y: dict[int, int] = {}
    nit_y: dict[int, int] = {}
    _head("年", "API の件数", "本題名に文字列なし", "除外", "数えた")
    for y in ys:
        sub = ag.filter(pl.col("year") == y)
        n_in = int(sub["in_title"].sum())
        n_c = int(sub["counted"].sum())
        nit_y[y], exc_y[y] = sub.height - n_in, n_in - n_c
        print(f"| {y} | {sub.height} | {nit_y[y]} | {exc_y[y]} | {n_c} |")
    nit = ag.filter(~pl.col("in_title"))
    groups = (
        nit.filter(pl.col("date_precision") == "month_or_finer")
        .with_columns(pl.col("issued").str.slice(0, 7).alias("ym"))
        .group_by("ym")
        .len()
        .filter(pl.col("len") >= 5)
        .sort("ym")
    )
    print(
        f"本題名に文字列が無い {nit.height} 行のうち、同じ発行年月に 5 行以上まとまるもの: "
        + "、".join(f"{r['ym']} {r['len']} 行" for r in groups.iter_rows(named=True))
        + f"（計 {int(groups['len'].sum())} 行。特集・連載の名前で当たった可能性。"
        "掲載誌名は staged に無い）"
    )

    print("\n「言語化」の直前の文字（雑誌記事、本題名にある出現ごと。題名の先頭は「（先頭）」）")
    occ: Counter[str] = Counter()
    for r in ag.filter(pl.col("in_title")).iter_rows(named=True):
        for ch in str(r["preceding_chars"]).split("|"):
            occ[ch] += 1
    _head("直前の文字", "出現数", "扱い")
    for ch, n in sorted(occ.items(), key=lambda kv: (-kv[1], kv[0])):
        mark = "除外" if ch in EXCLUDED_PREFIXES else "数える"
        shown = "（先頭）" if ch == "" else "（空白）" if ch.isspace() else ch
        print(f"| {shown} | {n} | {mark} |")
    excl = ag.filter(pl.col("in_title") & ~pl.col("counted"))
    ex_chars = Counter(
        ch for r in excl.iter_rows(named=True) for ch in str(r["preceding_chars"]).split("|")
    )
    print(
        f"除外した行: {excl.height}（直前の文字の出現: "
        + "、".join(f"{k} {v}" for k, v in sorted(ex_chars.items()))
        + "）"
    )
    both = ag.filter(pl.col("in_title") & pl.col("preceding_chars").str.contains(r"\|"))
    print(
        f"1 つの題名に 2 回以上出る行: {both.height}（うち数えた "
        f"{int(both['counted'].sum())}。除外の文字と除外しない文字の両方を含む行は数える）"
    )
    print(
        "\n規則どおり数えたが、別の意味の可能性がある語形（値を見た後に分析者が選んだ文字列。"
        "判定には使わず、件数だけ記録する）:"
    )
    for s_ in ("共通言語化", "書記言語化", "非言語化", "脱言語化", "マルチ言語化", "失感情言語化"):
        sub = agc.filter(pl.col("title").str.contains(s_, literal=True))
        yrs = sorted(sub["year"].to_list())
        print(f"- {s_}: {sub.height} 行（検索した年 {yrs}）")
    print(
        "数えた記事の言語: "
        + "、".join(f"{k} {v}" for k, v in sorted(Counter(agc["language"].to_list()).items()))
    )
    dup = same_title_extra(ag.iter_rows(named=True))
    print(
        f"同じ年に同じ題名の数えた行（2 行目以降）: 計 {sum(dup.values())} 行"
        f"（{'、'.join(f'{y} {n}' for y, n in dup.items()) or 'なし'}）。"
        "bib_id は別で、別の誌に載った同じ記事か、同じ題名の別の記事かは staged では区別できない"
    )
    print(
        "連載で同じ語が題名に繰り返し出る例（値を見た後に分析者が選んだ文字列。件数だけ記録する）:"
    )
    for s_ in SERIES_PATTERNS:
        sub = agc.filter(pl.col("title").str.contains(s_, literal=True))
        print(f"- {s_}: {sub.height} 行（検索した年 {sorted(sub['year'].to_list())}）")
    print(
        "掲載誌の名前・種類（学術誌・一般誌・業界誌）: title_hits に列が無い"
        "（stage が雑誌名を読んでいない）。R3 では作らない。"
    )

    # ---- 年別の表
    print("\n## 「言語化」の年別（雑誌記事）")
    _head("年", "hits（数えた件数）", "api_hits（API の件数）", "雑誌記事の総数", "10 万件当たり")
    for y in ys:
        print(
            f"| {y} | {a.hits[TARGET][y]} | {a.api_hits[TARGET][y]} | {a.total[y]:,} "
            f"| {ra[TARGET][y]:.3f} |"
        )
    print(
        f"| 計 | {sum(a.hits[TARGET].values())} | {sum(a.api_hits[TARGET].values())} "
        f"| {sum(a.total.values()):,} | – |"
    )

    ma = multiplier(a.hits[TARGET], a.total)
    mb = multiplier(b.hits[TARGET], b.total)
    print("\n## 「言語化」の比率の並び（基準期の平均比率 = 1 とした相対値）")
    _head(
        "年",
        "図書 件数",
        "図書 10 万冊当たり",
        "図書 相対値",
        "記事 件数",
        "記事 10 万件当たり",
        "記事 相対値",
    )
    for y in ys:
        print(
            f"| {y} | {b.hits[TARGET][y]} | {rb[TARGET][y]:.3f} "
            f"| {rb[TARGET][y] / mb.base_rate:.2f} "
            f"| {a.hits[TARGET][y]} | {ra[TARGET][y]:.3f} | {ra[TARGET][y] / ma.base_rate:.2f} |"
        )
    pre = (2000, 2004)
    print(
        f"記事の {_p(pre)} の件数: {[a.hits[TARGET][y] for y in _years_of(pre)]}"
        f"（計 {sum(a.hits[TARGET][y] for y in _years_of(pre))}、平均比率 "
        f"{period_mean_rate(ra[TARGET], pre):.3f}）。図書の同期間: "
        f"{[b.hits[TARGET][y] for y in _years_of(pre)]}"
    )
    for p in ((2005, 2014), (2015, 2019), (2020, 2022), (2023, 2025), (2023, 2024)):
        print(
            f"- {_p(p)}: 記事 計 {sum(a.hits[TARGET][y] for y in _years_of(p))} 件、"
            f"年平均 {sum(a.hits[TARGET][y] for y in _years_of(p)) / len(_years_of(p)):.1f} 件、"
            f"平均比率 {period_mean_rate(ra[TARGET], p):.3f}。"
            f"図書 計 {sum(b.hits[TARGET][y] for y in _years_of(p))} 冊、"
            f"平均比率 {period_mean_rate(rb[TARGET], p):.3f}"
        )

    # ---- H3
    print("\n## H3 倍率（2020–2025 年の平均比率 ÷ 2005–2014 年の平均比率）")
    print(
        "判定: 図書の倍率 >= 3 かつ 記事の倍率 <= 図書の倍率 ÷ 2 なら整合。"
        "記事の倍率 >= 図書の倍率なら不支持。間は部分的。"
    )
    _head(
        "版",
        "図書 件数（基準 → 比較）",
        "図書 平均比率（基準 → 比較）",
        "図書の倍率",
        "記事 件数（基準 → 比較）",
        "記事 平均比率（基準 → 比較）",
        "記事の倍率",
        "図書の倍率 ÷ 2",
        "判定",
    )
    mb24 = multiplier(b.hits[TARGET], b.total, recent=RECENT_2024)
    ma24 = multiplier(a.hits[TARGET], a.total, recent=RECENT_2024)
    mbp = multiplier(b.hits[TARGET], b.total, pooled=True)
    map_ = multiplier(a.hits[TARGET], a.total, pooled=True)
    mbp24 = multiplier(b.hits[TARGET], b.total, recent=RECENT_2024, pooled=True)
    map24 = multiplier(a.hits[TARGET], a.total, recent=RECENT_2024, pooled=True)
    print(_h3_row("主仕様（単純平均、2020–2025）", mb, ma, judged=True))
    print(_h3_row("2024 年まで（2020–2024、設計書の併記）", mb24, ma24, judged=True))
    print(_h3_row("件数の合計 ÷ 総数の合計（分析者の併記）", mbp, map_, judged=False))
    print(_h3_row("件数の合計 ÷ 総数の合計、2024 年まで", mbp24, map24, judged=False))
    print("D（国会会議録）: 未取得のため併記できない（倍率・離陸年とも）。")

    # ---- 探索的: 図書を出版年で 1 回
    print(
        "\n## 探索的（設計書の追記で併記を決めた、判定に使わない）: 図書の書誌を最初の出版年で 1 回"
    )
    ic = issued_counts(books.filter(pl.col("term") == TARGET).iter_rows(named=True), ys)
    ic_a = issued_counts(ag.iter_rows(named=True), ys)
    print(
        "記事は同じ bib_id が 2 つの年に出る行も 検索した年 ≠ 出版年 の行も無いので、"
        "出版年で数えても"
        f"件数は同じ（{'一致' if ic_a == a.hits[TARGET] else '不一致'}）。図書だけ数え直す。"
    )
    print(
        "図書の出版年で 1 回の件数（基準期）: "
        + str([ic[y] for y in _years_of(BASE)])
        + f"（計 {sum(ic[y] for y in _years_of(BASE))}）、2020–2025: "
        + str([ic[y] for y in _years_of(RECENT)])
    )
    _head(
        "版",
        "図書 件数（基準 → 比較）",
        "図書 平均比率（基準 → 比較）",
        "図書の倍率",
        "記事 件数（基準 → 比較）",
        "記事 平均比率（基準 → 比較）",
        "記事の倍率",
        "図書の倍率 ÷ 2",
        "判定",
    )
    mbi = multiplier(ic, b.total)
    mbi24 = multiplier(ic, b.total, recent=RECENT_2024)
    print(_h3_row("出版年で 1 回、2020–2025", mbi, ma, judged=False))
    print(_h3_row("出版年で 1 回、2024 年まで", mbi24, ma24, judged=False))

    # ---- 探索的: 連載の回を除く
    print("\n## 探索的（値を見た後の規則、判定に使わない）: 雑誌記事から連載の回を除いた場合")
    print(
        "除く行: 題名に次の文字列を含む数えた行（データの点検で値を見た後に分析者が選んだ）: "
        + "、".join(SERIES_PATTERNS)
    )
    aw = counts_without(ag.iter_rows(named=True), SERIES_PATTERNS, ys)
    rw = per_100k(aw, a.total)
    maw = multiplier(aw, a.total)
    maw24 = multiplier(aw, a.total, recent=RECENT_2024)
    print(
        "除いた件数（年別、0 でない年）: "
        + "、".join(f"{y} {a.hits[TARGET][y] - aw[y]}" for y in ys if a.hits[TARGET][y] != aw[y])
    )
    print(
        f"2025 年: {a.hits[TARGET][2025]} → {aw[2025]} 件、比率 {ra[TARGET][2025]:.3f} → "
        f"{rw[2025]:.3f}（3 倍の閾値 {MULT * ma.base_rate:.3f}）。"
        f"2024 年: {a.hits[TARGET][2024]} → {aw[2024]} 件、比率 {ra[TARGET][2024]:.3f} → "
        f"{rw[2024]:.3f}"
    )
    _head("版", "記事の倍率（主 → 連載を除く）", "図書の倍率", "図書の倍率 ÷ 2", "判定（参考）")
    for name, mx, mw, mbx in (("2020–2025", ma, maw, mb), ("2020–2024", ma24, maw24, mb24)):
        print(
            f"| {name} | {mx.ratio:.3f} → {mw.ratio:.3f} | {mbx.ratio:.3f} | {mbx.ratio / 2:.3f} "
            f"| {judge_h3(mbx.ratio, mw.ratio)} |"
        )
    print(f"離陸年（連載を除く）: {_y(takeoff(aw, a.total).year)}")

    # ---- 図書の基準期の小ささ
    print("\n## 探索的（判定に使わない）: 図書の基準期の件数が少ないことへの感度")
    print(
        f"図書の基準期の件数 {mb.base_count}"
        f"（年別 {[b.hits[TARGET][y] for y in _years_of(BASE)]}）、"
        f"基準期の平均比率 {mb.base_rate:.4f}。1 冊は基準期の平均比率を "
        + "、".join(f"{y} 年 {1 / b.total[y] * 100_000 / 10:.4f}" for y in (BASE[0], 2011, BASE[1]))
        + " だけ動かす（その年の総数による）。"
    )
    for name, recent, mbx, max_ in (
        ("2020–2025", RECENT, mb, ma),
        ("2020–2024", RECENT_2024, mb24, ma24),
    ):
        plus = base_perturbations(b.hits[TARGET], b.total, recent=recent, delta=1)
        minus = base_perturbations(b.hits[TARGET], b.total, recent=recent, delta=-1)
        pr = [m.ratio for m in plus.values()]
        mr = [m.ratio for m in minus.values()]
        jp = sorted({judge_h3(m.ratio, max_.ratio) for m in (*plus.values(), *minus.values())})
        print(
            f"- {name}: 主 {mbx.ratio:.3f}。基準期の 1 年に +1 冊 → {min(pr):.3f}〜{max(pr):.3f}、"
            f"−1 冊（件数のある年 {sorted(minus)}）→ {min(mr):.3f}〜{max(mr):.3f}。"
            f"どれでも判定は {jp}"
        )
        fl = base_hits_to_flip(b.hits[TARGET], b.total, max_.ratio, recent=recent)
        if fl is not None:
            h = dict(b.hits[TARGET])
            for k in range(fl):
                h[list(_years_of(BASE))[k % 10]] += 1
            mm = multiplier(h, b.total, recent=recent)
            print(
                f"  判定が変わるのは、基準期に {fl} 冊足して"
                f"基準期が {mb.base_count + fl} 冊になったとき"
                f"（倍率 {mm.ratio:.3f}、判定 {judge_h3(mm.ratio, max_.ratio)}。"
                f"記事の倍率 {max_.ratio:.3f} を固定）"
            )
        else:
            print("  基準期に 1000 冊まで足しても判定は変わらない")
    for name, recent, max_ in (("2020–2025", RECENT, ma), ("2020–2024", RECENT_2024, ma24)):
        plus = base_perturbations(a.hits[TARGET], a.total, recent=recent, delta=1)
        minus = base_perturbations(a.hits[TARGET], a.total, recent=recent, delta=-1)
        rr = [m.ratio for m in (*plus.values(), *minus.values())]
        print(
            f"- 参考 記事 {name}: 主 {max_.ratio:.3f}、基準期の 1 年を ±1 件 → "
            f"{min(rr):.3f}〜{max(rr):.3f}"
        )

    # ---- 離陸年
    print("\n## 記述: 雑誌記事の「言語化」の離陸年（H1 と同じ定義。判定しない）")
    ta = takeoff(a.hits[TARGET], a.total)
    print(
        f"- 基準期 2005–2014 の件数の合計 {ta.base_count} 件（10 件以上 → 比率の定義）、"
        f"基準期の平均比率 {ta.base_mean:.4f}、3 倍 = {ta.threshold:.4f}"
    )
    print(
        "- 3 倍以上の年: "
        + (
            "、".join(
                f"{y}（{ra[TARGET][y]:.3f}、{a.hits[TARGET][y]} 件）"
                for y in ys
                if round(ra[TARGET][y], 9) >= round(ta.threshold, 9)
            )
            or "なし"
        )
    )
    print(f"- 離陸年: {_y(ta.year)}（H1 は図書の仮説なので、雑誌記事の離陸年は判定しない）")
    tb = takeoff(b.hits[TARGET], b.total)
    print(f"- 図書の離陸年（R1 主仕様）: {_y(tb.year)}（{tb.rule}）")
    print("\nH1 の頑健性の版を雑誌記事に当てた場合（記述）")
    _head(
        "版",
        "基準期の件数",
        "基準期の平均比率",
        "使った定義",
        "離陸年",
    )
    versions: list[tuple[str, dict[str, Any]]] = [
        ("主仕様（3 倍、基準期 2005–2014、移動平均なし、2025 年まで）", {}),
        ("倍率 2 倍", {"mult": 2.0}),
        ("倍率 5 倍", {"mult": 5.0}),
        ("基準期 2000–2009 年", {"base": (2000, 2009)}),
        ("3 年移動平均（中心化）", {"smooth": "centered"}),
        ("2024 年まで", {"end": END_2024}),
    ]
    for name, kw in versions:
        print(_tk(name, takeoff(a.hits[TARGET], a.total, **kw)))
    print(
        "\n## 探索的（値を見た後に追加、判定に使わない）: 2015 年以降で比率が基準期の平均の"
        " 1.5・2・3 倍を初めて超えた年（以後の持続は問わない。図書と雑誌記事に同じ物差し）"
    )
    _head(
        "倍",
        "図書の閾値",
        "図書 最初の年（冊数、相対値）",
        "記事の閾値",
        "記事 最初の年（件数、相対値）",
    )
    for m_ in (1.5, 2.0, 3.0):
        cells = []
        for rate, hits, bm in (
            (rb[TARGET], b.hits[TARGET], mb.base_rate),
            (ra[TARGET], a.hits[TARGET], ma.base_rate),
        ):
            fy = first_crossing(rate, bm, m_)
            cell = "なし" if fy is None else f"{fy}（{hits[fy]}、{rate[fy] / bm:.2f} 倍）"
            cells += [f"{m_ * bm:.3f}", cell]
        print(f"| {m_} | " + " | ".join(cells) + " |")
    print(
        "図書の 2015–2022 年の冊数: "
        + "、".join(f"{y} {b.hits[TARGET][y]}" for y in range(2015, 2023))
    )

    # ---- 比較語
    print("\n## 参考（判定しない）: 比較語 4 語の雑誌記事の件数と比率")
    print("| 年 | " + " | ".join(f"{t} 件数" for t in TERMS) + " |")
    print("|---|" + "---|" * len(TERMS))
    for y in ys:
        print(f"| {y} | " + " | ".join(str(a.hits[t][y]) for t in TERMS) + " |")
    print("| 計 | " + " | ".join(str(sum(a.hits[t].values())) for t in TERMS) + " |")
    print("\n| 年 | " + " | ".join(f"{t} 10 万件当たり" for t in TERMS) + " |")
    print("|---|" + "---|" * len(TERMS))
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{ra[t][y]:.3f}" for t in TERMS) + " |")
    print("\n倍率（主仕様の定義、参考）")
    _head(
        "語", "図書の倍率", "記事の倍率", "記事 ÷ 図書", "記事の倍率（2024 年まで）", "記事の離陸年"
    )
    for t in TERMS:
        x, y_ = multiplier(b.hits[t], b.total), multiplier(a.hits[t], a.total)
        y24 = multiplier(a.hits[t], a.total, recent=RECENT_2024)
        print(
            f"| {t} | {_f(x.ratio)} | {_f(y_.ratio)} | {_f(y_.ratio / x.ratio)} | {_f(y24.ratio)} "
            f"| {_y(takeoff(a.hits[t], a.total).year)} |"
        )

    # ---- 題名の例
    print(
        "\n題名の例（数えた記事。各期間 2 点まで、検索した年・題名の順で先頭から。"
        "著者名は出さない）"
    )
    for p in ((2000, 2004), BASE, (2023, 2025)):
        picked = sorted(
            (int(r["year"]), str(r["title"]))
            for r in agc.filter(pl.col("year").is_between(p[0], p[1])).iter_rows(named=True)
        )[:2]
        for y, t in picked:
            print(f"- {_p(p)}（{y}）: {t}")

    # ---- figures
    fig_rates(b, a, rb[TARGET], ra[TARGET], mb, ma, fig_dir / "r3_books_articles_rate.png")
    fig_article_counts(a, exc_y, nit_y, fig_dir / "r3_articles_counts.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r3_*.png"))))


if __name__ == "__main__":
    main()
