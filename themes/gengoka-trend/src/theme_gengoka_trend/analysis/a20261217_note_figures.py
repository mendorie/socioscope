"""note 記事用の図 9 枚（R1〜R9 の図と同じ数値で、表記だけ一般読者向けに平易にしたもの）。

新しい推定はしない。数値は R1〜R9 の読み込み・照合・計算の関数を import して、各 R の main と
同じ手順で得る。各 R の stdout（reports/*.stdout.txt）の値と一致しなければ止まる
（EXPECTED_*）。
判定・閾値・基準期の帯・「主仕様」「探索的」などの表記は図に載せない。図の題も入れない
（note ではキャプションが題になる）。図の様式（色・フォント・余白・figsize・dpi）は R1 の
_plt / _style と色の定数に合わせる。

  note_books.png           R1 r1_gengoka_rate: 題名に「言語化」を含む図書の冊数（棒）。
                           比率は 2022〜2025 年の値を文字で添える
  note_fields.png          R2 r2_period_classes: 2020〜2025 年の 63 冊の分野別の冊数
  note_books_articles.png  R3 r3_books_articles_rate: 図書と雑誌記事の比率（それぞれ 10 万あたり）
  note_journals.png        R5 r5_journal_kinds: 雑誌記事の件数
                           （学術誌に分類された雑誌・その他の積み上げ）
  note_search.png          R4 r4_search_index: Google トレンドの月次の値と 12 か月移動平均
  note_months.png          R7 r7_months: 2022〜2025 年の月別の刊行冊数とヒット作
  note_labels.png          R6 r6_labels_rate: 「言語化」と 4 語の比率
  note_neighbors.png       R8 r8_rates_by_peak: 6 語の比率（縦に並べた小さな図、縦軸は共通）
  note_clarity.png         R9 r9_rates_*: 9 語の比率（縦に並べた小さな図、縦軸は語ごと。
                           2026-12-25 追加。「要約」「わからない」「タイパ」などは混ざりが
                           大きいので載せない）

2025 年の印（NDL の書誌の図すべてで同じ）: 棒は薄い色＋斜線、線は 2024→2025 を点線・2025 年を
白抜きの点、横軸の目盛りは「2025\\n（暫定）」。

決定的スクリプト。入力は R1〜R9 と同じ（data/marts と data/staged）。乱数・現在時刻なし。

    uv run python -m theme_gengoka_trend.analysis.a20261217_note_figures \\
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]

純粋ヘルパ（field_rows, field_label, spread_labels, tied_groups, check_expected, year_tick_label,
clarity_side）は
tests/test_analysis_note_figures.py で検証する。
"""

from __future__ import annotations

import argparse
import contextlib
import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_gengoka_trend.analysis import a20261214_r1_takeoff as r1
from theme_gengoka_trend.analysis import a20261214_r2_fields as r2
from theme_gengoka_trend.analysis import a20261214_r3_articles as r3
from theme_gengoka_trend.analysis import a20261214_r4_search as r4
from theme_gengoka_trend.analysis import a20261215_r5_journals as r5
from theme_gengoka_trend.analysis import a20261215_r6_labels as r6
from theme_gengoka_trend.analysis import a20261215_r7_months as r7
from theme_gengoka_trend.analysis import a20261215_r8_neighbors as r8
from theme_gengoka_trend.analysis import a20261220_r9_clarity as r9
from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    INK,
    MUTED,
    ROOT_DIR,
    SPAN,
    THEME_DIR,
    _plt,
    _style,
)
from theme_gengoka_trend.ndl import STAGE2_TERMS, STAGE4_GROUP_OF
from theme_gengoka_trend.terms import TARGET

# 記事用の配色（2026-12-27、著者の指定。見た目だけで、数値と図の形は変えない）:
# 背景 = 薄いグレー、主 = ネイビー、強調 = オレンジ。R1〜R10 の report の図は元の配色のまま。
BG = "#eceef1"
NAVY = "#1f3a68"
ORANGE = "#eb6834"
SERIES: tuple[str, str] = (NAVY, ORANGE)
GRID = "#d5d9df"
BAND = "#dde1e6"  # 期間を示す帯
REST = "#8791a0"  # 主でも強調でもない系列
NONE_COLOR = "#c3c8cf"  # 分類なし・その他

PROVISIONAL_YEAR = SPAN[1]
PROVISIONAL_ALPHA = 0.4
PROVISIONAL_HATCH = "////"
NDL_SOURCE = "出典: 国立国会図書館書誌データを加工して作成"
TRENDS_SOURCE = "Data source: Google Trends (https://www.google.com/trends)"
_PROVISIONAL = "2025 年は暫定の値（国立国会図書館への納本と整理が終わっていない分がある）。"
PROVISIONAL_BARS = _PROVISIONAL + "2025 年の棒は斜線で示す。"
PROVISIONAL_LINES = _PROVISIONAL + "2024→2025 年は点線、2025 年は白抜きの点で示す。"

# 証拠 2: 図に名前を出す分野（2020〜2025 年に 5 冊以上。記事のキャプションの 6 分野）と平易な補足
KEEP_FIELDS: tuple[str, ...] = ("33", "81", "80", "15", "36", "67")
FIELD_NOTE: dict[str, str] = {"33": "（経営を含む）", "15": "（人生訓を含む）"}
FIELDS_PERIOD = (2020, 2025)
LATE = (2023, 2025)

# 証拠 4
JOURNAL_BASE = r5.BASE
JOURNAL_RECENT = r5.RECENT

# 証拠 5: 年平均の点を打つ年（12 か月移動平均の 12 月の値 = その年の 12 か月の平均）
SEARCH_LABEL_YEARS: tuple[int, ...] = (2022, 2023, 2024, 2025)
SEARCH_FLAT = (2013, 2019)
SEARCH_END: r4.Month = (2025, 12)

# 証拠 7
LABEL_TERMS: tuple[str, ...] = (TARGET, *STAGE2_TERMS)
CALM: dict[str, tuple[str, str, str]] = {  # 色・線種・点の形
    "語彙力": ("#7f8c99", "-", "s"),
    "伝え方": ("#b0926a", "--", "^"),
    "話し方": ("#8aa58f", "-.", "D"),
    "文章術": ("#a08cae", ":", "v"),
}

# 証拠 8
NEIGHBOR_TERMS: tuple[str, ...] = (
    "レジリエンス",
    "マインドフルネス",
    "語彙力",
    "自己肯定感",
    "心理的安全性",
    TARGET,
)
NEIGHBOR_FROM = 2008

# 証拠 9: 伝える側 6 語（最大の年の順）、対抗する側 2 語、最後に言語化。縦軸は語ごと。
CLARITY_TERMS: tuple[str, ...] = (
    "図解",
    "3分で",
    "1分で",
    "時短",
    "わかりやすい",
    "超入門",
    "モヤモヤ",
    "問い",
    TARGET,
)
CLARITY_SIDE_NAME: dict[str, str] = {"tsutaeru": "伝える側", "taikou": "対抗する側"}
CLARITY_COLOR: dict[str, str] = {"tsutaeru": REST, "taikou": SERIES[1], "target": SERIES[0]}
CLARITY_HEADROOM = 1.45
CLARITY_EARLY = 2008

# ---- R の stdout の値（違えば止まる） ---------------------------------------------------------

# R1（2026-12-14-r1-takeoff.stdout.txt）「言語化」の年別の hits と 10 万冊当たり
EXPECTED_R1_HITS: dict[int, int] = {
    2000: 0, 2001: 0, 2002: 0, 2003: 1, 2004: 1, 2005: 3, 2006: 2, 2007: 2, 2008: 0,
    2009: 1, 2010: 0, 2011: 0, 2012: 0, 2013: 0, 2014: 0, 2015: 0, 2016: 2, 2017: 2,
    2018: 5, 2019: 1, 2020: 3, 2021: 2, 2022: 2, 2023: 11, 2024: 15, 2025: 30,
}  # fmt: skip
EXPECTED_R1_RATE: dict[int, float] = {2022: 1.600, 2023: 9.467, 2024: 13.244, 2025: 28.208}
# R2: 2020–2025 の綱別の冊数（NDC あり 63、分類なし 0）と 2023–2025 の経済
EXPECTED_R2: dict[str, int] = {
    "00": 1, "14": 1, "15": 5, "33": 22, "36": 5, "37": 1, "49": 4,
    "67": 5, "70": 1, "80": 6, "81": 8, "90": 1, "91": 3,
}  # fmt: skip
EXPECTED_R2_NONE = 0
EXPECTED_R2_LATE_33 = 22
# R3: 雑誌記事の 10 万件当たり（抜粋）と 2005–2014 の件数
EXPECTED_R3_RATE: dict[int, float] = {2000: 2.334, 2014: 3.524, 2023: 11.286, 2025: 17.205}
EXPECTED_R3_BASE = (8, 153)  # 図書の冊数、雑誌記事の件数（2005–2014）
# R4: 年平均（月次の単純平均）
EXPECTED_R4_MEANS: dict[int, float] = {
    2013: 27.83, 2014: 28.67, 2015: 26.83, 2016: 26.25, 2017: 25.83, 2018: 25.92,
    2019: 25.67, 2020: 31.00, 2022: 37.42, 2023: 47.00, 2024: 62.33, 2025: 65.50,
}  # fmt: skip
# R5: 期間ごとの (学術誌, 誌名のある記事)
EXPECTED_R5: dict[tuple[int, int], tuple[int, int]] = {
    JOURNAL_BASE: (121, 153),
    JOURNAL_RECENT: (72, 115),
}
# R6: 4 語の比率の合計（2017–2019、2023–2025 の平均）と「言語化」の同じ平均
EXPECTED_R6 = (70.341, 72.340, 1.028)
EXPECTED_R6_TARGET = (1.889, 16.973)
# R7: 窓の冊数と刊行月
EXPECTED_R7_WINDOW: tuple[tuple[int, int], ...] = (
    (2023, 2), (2023, 5), (2023, 6), (2023, 6), (2023, 6), (2023, 8), (2023, 10),
)  # fmt: skip
EXPECTED_R7_HIT: tuple[int, int] = (2023, 4)
EXPECTED_R7_YEARS: dict[int, int] = {2022: 2, 2023: 11, 2024: 15, 2025: 30}
# R8: 最大の年と、その年の冊数
EXPECTED_R8: dict[str, tuple[int, int]] = {
    "レジリエンス": (2015, 36),
    "マインドフルネス": (2017, 45),
    "語彙力": (2018, 33),
    "自己肯定感": (2021, 41),
    "心理的安全性": (2023, 16),
    TARGET: (2025, 30),
}
# R9（2026-12-20-r9-neighbors-clarity.stdout.txt）: 最大の年と、その年の冊数（主の数え方）
EXPECTED_R9: dict[str, tuple[int, int]] = {
    "図解": (2006, 710),
    "3分で": (2013, 20),
    "1分で": (2019, 28),
    "時短": (2020, 49),
    "わかりやすい": (2023, 186),
    "超入門": (2023, 138),
    "モヤモヤ": (2024, 34),
    "問い": (2025, 81),
    TARGET: (2025, 30),
}


# ---- pure helpers -------------------------------------------------------------------------------


def check_expected(
    what: str, got: Mapping[Any, float], want: Mapping[Any, float], digits: int
) -> None:
    """got を小数 digits 桁で丸めて want と比べる。キーが欠けるか値が違えば止まる。"""
    for k, v in want.items():
        if k not in got:
            msg = f"{what}: {k} is missing"
            raise ValueError(msg)
        if round(float(got[k]), digits) != round(float(v), digits):
            msg = f"{what}: {k} = {got[k]} != {v} (R stdout)"
            raise ValueError(msg)


def clarity_side(term: str) -> str:
    """証拠 9 の語の側: tsutaeru / taikou / target（言語化）。決めない側などの語は止まる。"""
    if term == TARGET:
        return "target"
    side = STAGE4_GROUP_OF.get(term)
    if side not in CLARITY_SIDE_NAME:
        msg = f"{term}: not a tsutaeru / taikou term"
        raise ValueError(msg)
    return str(side)


def field_rows(counts: Mapping[str, int], none: int, keep: Sequence[str]) -> list[tuple[str, int]]:
    """keep の綱を冊数の多い順（同数は綱の番号順）に、残りの綱は "other" にまとめて最後に。

    分類なし（none > 0）は "none" として最後に足す。keep の綱が counts に無ければ止まる。
    """
    missing = [k for k in keep if counts.get(k, 0) <= 0]
    if missing:
        msg = f"fields without books: {missing}"
        raise ValueError(msg)
    rows = sorted(((k, counts[k]) for k in keep), key=lambda kv: (-kv[1], kv[0]))
    rest = sum(v for k, v in counts.items() if k not in keep)
    if rest:
        rows.append(("other", rest))
    if none:
        rows.append(("none", none))
    return rows


def field_label(code: str) -> str:
    """NDC の綱名（R2 の NDC2_NAMES）の区切り「．」を「・」にし、平易な補足を足す。"""
    return r2.NDC2_NAMES[code].replace("．", "・") + FIELD_NOTE.get(code, "")


def spread_labels(values: Mapping[str, float], min_gap: float) -> dict[str, float]:
    """線の端のラベルの縦位置。値の順（同じ値は values の順）を保ち、隣との間を min_gap 以上にする。

    下から順に押し上げた後、全体を平行移動して元の値からのずれの平均を 0 にする。
    重ならないときは元の値のまま。
    """
    order = sorted(values, key=lambda k: values[k])  # 安定ソート: 同じ値は入力の順
    pos: dict[str, float] = {}
    prev: float | None = None
    for k in order:
        y = values[k] if prev is None else max(values[k], prev + min_gap)
        pos[k] = y
        prev = y
    shift = sum(pos[k] - values[k] for k in order) / len(order) if order else 0.0
    return {k: pos[k] - shift for k in values}


def tied_groups(values: Mapping[str, float], digits: int = 9) -> list[list[str]]:
    """小数 digits 桁で同じ値になる語の組（2 語以上）。組の中と組の並びは values の順。"""
    groups: dict[float, list[str]] = {}
    for k, v in values.items():
        groups.setdefault(round(v, digits), []).append(k)
    return [g for g in groups.values() if len(g) > 1]


def year_tick_label(year: int) -> str:
    """横軸の年の目盛り。暫定の年には「（暫定）」を添える。"""
    return f"{year}\n（暫定）" if year == PROVISIONAL_YEAR else str(year)


# ---- figure helpers ------------------------------------------------------------------------------


def _year_ticks(ax: Any, years: Sequence[int]) -> None:
    ax.set_xticks(list(years), [year_tick_label(y) for y in years])


def _bars(
    ax: Any,
    xs: Sequence[int],
    vals: Sequence[float],
    color: str,
    bottoms: Sequence[float] | None = None,
    **kw: Any,
) -> None:
    """2025 年の棒だけ薄い色＋斜線にする（xs は年）。"""
    bs = list(bottoms) if bottoms is not None else [0.0] * len(xs)
    for x, v, b in zip(xs, vals, bs, strict=True):
        prov = x == PROVISIONAL_YEAR
        ax.bar(
            x,
            v,
            bottom=b,
            color=color,
            alpha=PROVISIONAL_ALPHA if prov else 1.0,
            hatch=PROVISIONAL_HATCH if prov else None,
            edgecolor=color if prov else "none",
            linewidth=0.0,
            **kw,
        )


def _line(
    ax: Any,
    ys: Sequence[int],
    vals: Sequence[float],
    color: str,
    *,
    lw: float = 1.8,
    ls: str = "-",
    marker: str = "o",
    ms: float = 3.0,
    label: str | None = None,
) -> None:
    """2024 年までは実線（または ls）、2024→2025 は点線、2025 年は白抜き（R1・R3 と同じ表し方）。"""
    ax.plot(
        ys[:-1], vals[:-1], color=color, lw=lw, ls=ls, marker=marker, markersize=ms, label=label
    )
    ax.plot(ys[-2:], vals[-2:], color=color, lw=lw * 0.6, ls=":")
    ax.plot([ys[-1]], [vals[-1]], marker=marker, markersize=ms + 1, mfc="white", mec=color, ls="")


def _footer(fig: Any, notes: Sequence[str], source: str) -> float:
    """図の下に注記（灰色）と出典。下端の余白（tight_layout の rect の下端）を返す。"""
    k = 4.4 / float(fig.get_figheight())  # 行の間隔を高さ 4.4 インチの図と同じ長さにする
    y = 0.012 * k
    fig.text(0.01, y, source, fontsize=6, color=MUTED, ha="left")
    for n in reversed(notes):
        y += 0.032 * k
        fig.text(0.01, y, n, fontsize=6.5, color=MUTED, ha="left")
    return y + 0.035 * k


def _save(fig: Any, path: Path, plt: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.patch.set_facecolor(BG)
    for ax in fig.axes:
        ax.set_facecolor(BG)
    fig.savefig(path, dpi=160, facecolor=BG)
    plt.close(fig)


# ---- figures -------------------------------------------------------------------------------------


def fig_books(hits: Mapping[int, int], rate: Mapping[int, float], path: Path) -> None:
    """証拠 1: 冊数の棒。比率（図書 10 万冊あたり）は線にせず、2022〜2025 年の値を文字で添える。

    比率の線を副軸で重ねた版は、棒と線がほぼ重なって読みにくかった（2026-12-17 に目で確認）。
    """
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    ys = list(range(SPAN[0], SPAN[1] + 1))
    cb = SERIES[0]
    _bars(ax, ys, [hits[y] for y in ys], cb, width=0.7, zorder=2)
    for y in (2023, 2024, 2025):
        ax.annotate(
            f"{hits[y]} 冊",
            (y, hits[y]),
            xytext=(0, 3),
            textcoords="offset points",
            fontsize=8,
            ha="center",
            color=INK,
        )
    ax.annotate(
        "2000〜2022 年は年 0〜5 冊",
        (2011, 7.0),
        fontsize=8,
        color=INK,
        ha="center",
    )
    shown = (2022, 2023, 2024, 2025)
    ax.annotate(
        "その年の図書 10 万冊あたりの冊数\n"
        + "\n".join(
            f"{y} 年  {rate[y]:.1f}{'（暫定）' if y == PROVISIONAL_YEAR else ''}" for y in shown
        ),
        (0.03, 0.95),
        xycoords="axes fraction",
        fontsize=7.5,
        color=INK,
        va="top",
        linespacing=1.5,
    )
    ax.set_ylim(0, max(hits.values()) * 1.12)
    ax.set_xlim(SPAN[0] - 0.7, SPAN[1] + 0.7)
    ax.set_ylabel("題名に「言語化」を含む図書（冊）", fontsize=8, color=INK)
    ax.set_xlabel("出版年", fontsize=8, color=INK)
    _style(ax)
    _year_ticks(ax, [2000, 2005, 2010, 2015, 2020, 2025])
    bottom = _footer(
        fig,
        [
            f"国立国会図書館が所蔵する図書。2000〜2025 年の計 {sum(hits.values())} 冊。",
            PROVISIONAL_BARS,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_fields(
    rows: Sequence[tuple[str, int]],
    counts: Mapping[str, int],
    late_33: int,
    path: Path,
) -> None:
    """証拠 2: 2020〜2025 年の分野別の冊数（横棒、多い順。その他は最後）。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    n_other = sum(1 for k in counts if k not in KEEP_FIELDS)
    labels = [
        field_label(k)
        if k not in ("other", "none")
        else f"その他（{n_other} 分野）"
        if k == "other"
        else "分類なし"
        for k, _ in rows
    ]
    vals = [v for _, v in rows]
    colors = [
        SERIES[0] if k == "33" else NONE_COLOR if k in ("other", "none") else r2.OTHER_COLOR
        for k, _ in rows
    ]
    pos = list(range(len(rows)))
    ax.barh(pos, vals, color=colors, height=0.66)
    for p, (k, v) in zip(pos, rows, strict=True):
        text = f"{v} 冊"
        if k == "33" and late_33 == v:
            text += "（すべて 2023 年以降の本）"
        ax.annotate(
            text,
            (v, p),
            xytext=(4, 0),
            textcoords="offset points",
            va="center",
            fontsize=8,
            color=INK,
        )
    ax.set_yticks(pos, labels, fontsize=8.5)
    ax.invert_yaxis()
    ax.set_xlim(0, max(vals) * 1.75)
    ax.set_xlabel("冊", fontsize=8, color=INK)
    _style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    others = sorted(
        ((k, v) for k, v in counts.items() if k not in KEEP_FIELDS), key=lambda kv: (-kv[1], kv[0])
    )
    other_text = "、".join(f"{field_label(k)} {v}" for k, v in others)
    bottom = _footer(
        fig,
        [
            f"題名に「言語化」を含む {FIELDS_PERIOD[0]}〜{FIELDS_PERIOD[1]} 年の図書 "
            f"{sum(vals)} 冊。分野は日本十進分類法（NDC）の上 2 桁。すべての本に分類が付いている。",
            f"その他: {other_text}。2025 年は暫定の値。",
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_books_articles(
    rb: Mapping[int, float],
    ra: Mapping[int, float],
    base_counts: tuple[int, int],
    path: Path,
) -> None:
    """証拠 3: 図書と雑誌記事の比率（それぞれ 10 万あたり）の 2 本線。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    ys = list(range(SPAN[0], SPAN[1] + 1))
    cb, ca = SERIES[0], SERIES[1]
    lo, hi = r1.BASE
    ax.axvspan(lo - 0.5, hi + 0.5, color=BAND, zorder=0)
    ax.annotate(
        f"{lo}〜{hi} 年\n図書 {base_counts[0]} 冊、雑誌記事 {base_counts[1]} 件",
        ((lo + hi) / 2, 0.97),
        xycoords=ax.get_xaxis_transform(),
        fontsize=7.5,
        color=INK,
        ha="center",
        va="top",
    )
    _line(ax, ys, [ra[y] for y in ys], ca, lw=1.8, marker="s", ms=3.0)
    _line(ax, ys, [rb[y] for y in ys], cb, lw=2.2, marker="o", ms=3.0)
    last = ys[-1]
    ax.annotate(
        "雑誌記事\n（10 万件あたり）",
        (last, ra[last]),
        xytext=(8, -14),
        textcoords="offset points",
        fontsize=8,
        color=ca,
        va="center",
    )
    ax.annotate(
        "図書\n（10 万冊あたり）",
        (last, rb[last]),
        xytext=(8, 0),
        textcoords="offset points",
        fontsize=8,
        color=cb,
        va="center",
    )
    ax.set_ylim(0, max(max(rb.values()), max(ra.values())) * 1.12)
    ax.set_xlim(SPAN[0] - 0.5, SPAN[1] + 0.5)
    ax.set_ylabel(
        "題名に「言語化」を含むものの数\n（その年の図書 10 万冊・雑誌記事 10 万件あたり）",
        fontsize=8,
        color=INK,
    )
    ax.set_xlabel("出版年", fontsize=8, color=INK)
    _style(ax)
    _year_ticks(ax, [2000, 2005, 2010, 2015, 2020, 2025])
    bottom = _footer(
        fig,
        [
            "雑誌記事は国立国会図書館の雑誌記事索引に採録された記事。■ = 雑誌記事、● = 図書。",
            PROVISIONAL_LINES,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 0.86, 1))
    _save(fig, path, plt)


def fig_journals(
    yc: Mapping[int, tuple[int, int, int]],
    shares: Mapping[tuple[int, int], r5.Share],
    path: Path,
) -> None:
    """証拠 4: 雑誌記事の件数を「学術誌に分類された雑誌」「その他」で積み上げ。期間の割合を注記。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    ys = list(range(SPAN[0], SPAN[1] + 1))
    ca, co = SERIES[0], SERIES[1]
    acad = [yc[y][0] for y in ys]
    other = [yc[y][1] for y in ys]
    _bars(ax, ys, acad, ca, width=0.72, zorder=2)
    _bars(ax, ys, other, co, bottoms=acad, width=0.72, zorder=2)
    tops = [a + o + yc[y][2] for a, o, y in zip(acad, other, ys, strict=True)]
    ymax = max(tops) * 1.45
    for period in (JOURNAL_BASE, JOURNAL_RECENT):
        s = shares[period]
        h = max(tops[ys.index(y)] for y in range(period[0], period[1] + 1)) + ymax * 0.06
        ax.plot([period[0] - 0.35, period[1] + 0.35], [h, h], color=INK, lw=0.8)
        for x in (period[0] - 0.35, period[1] + 0.35):
            ax.plot([x, x], [h, h - ymax * 0.02], color=INK, lw=0.8)
        ax.annotate(
            f"{period[0]}〜{period[1]} 年\n学術誌の割合 {s.share:.1f}%\n"
            f"（{s.total} 件中 {s.academic} 件）",
            ((period[0] + period[1]) / 2, h),
            xytext=(0, 3),
            textcoords="offset points",
            fontsize=7.5,
            color=INK,
            ha="center",
            va="bottom",
        )
    from matplotlib.patches import Patch

    ax.legend(
        handles=[
            Patch(color=co, label="その他の雑誌"),
            Patch(color=ca, label="学術誌に分類された雑誌"),
        ],
        fontsize=7.5,
        frameon=False,
        loc="upper left",
    )
    ax.set_ylim(0, ymax)
    ax.set_xlim(SPAN[0] - 0.7, SPAN[1] + 0.7)
    ax.set_ylabel("題名に「言語化」を含む雑誌記事（件）", fontsize=8, color=INK)
    ax.set_xlabel("出版年", fontsize=8, color=INK)
    _style(ax)
    _year_ticks(ax, [2000, 2005, 2010, 2015, 2020, 2025])
    bottom = _footer(
        fig,
        [
            "掲載誌の名前に「紀要」「研究」「学会」「ジャーナル」などの語を含むものを学術誌、"
            "それ以外を「その他」と機械的に分けた。",
            "「その他」には一般誌のほか、看護などの実務誌や業界誌も入る。",
            PROVISIONAL_BARS,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_search(
    raw: Mapping[r4.Month, float],
    ma: Mapping[r4.Month, float],
    flat: tuple[float, float],
    path: Path,
) -> None:
    """証拠 5: 月次の値（薄い線）と 12 か月移動平均（濃い線）。2022 年 1 月に縦の点線。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    x = r4._x
    ms = sorted(raw)
    ax.plot([x(m) for m in ms], [raw[m] for m in ms], color="#b5b5b5", lw=0.8, label="月ごとの値")
    mm = sorted(ma)
    ax.plot(
        [x(m) for m in mm],
        [ma[m] for m in mm],
        color=SERIES[0],
        lw=2.0,
        label="12 か月移動平均（その月までの 12 か月の平均）",
    )
    for y in SEARCH_LABEL_YEARS:
        m = (y, 12)
        ax.plot([x(m)], [ma[m]], marker="o", markersize=4, color=SERIES[0], ls="", zorder=3)
    lo, hi = SEARCH_FLAT
    ax.annotate(
        "年平均（● = 12 月の移動平均の値）\n"
        f"{lo}〜{hi} 年  {flat[0]:.1f}〜{flat[1]:.1f}\n"
        + "\n".join(f"{y} 年  {ma[(y, 12)]:.1f}" for y in SEARCH_LABEL_YEARS),
        (0.40, 0.95),
        xycoords="axes fraction",
        fontsize=7.5,
        color=INK,
        va="top",
        linespacing=1.5,
    )
    mc = r4.METHOD_CHANGE
    ax.axvline(x(mc), color=MUTED, lw=0.9, ls=":")
    ax.annotate(
        "集計方法の変更\n（2022 年 1 月）",
        (x(mc), 0.03),
        xycoords=ax.get_xaxis_transform(),
        xytext=(-4, 0),
        textcoords="offset points",
        fontsize=7,
        color=MUTED,
        ha="right",
        va="bottom",
    )
    ax.set_xlim(x(ms[0]) - 0.3, x(SEARCH_END) + 0.4)
    ax.set_ylim(0, 105)
    ax.set_ylabel("検索の多さ（期間内で最も多い月 = 100 の相対値）", fontsize=8, color=INK)
    ax.set_xlabel("年", fontsize=8, color=INK)
    _style(ax)
    ax.legend(fontsize=7.5, frameon=False, loc="lower left")
    bottom = _footer(
        fig,
        [
            "Google トレンドの「言語化」（地域 = 日本、ウェブ検索、月次、"
            f"{r4.fmt(ms[0])}〜{r4.fmt(ms[-1])}）。2026 年 12 月 14 日に画面から保存。",
        ],
        TRENDS_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_months(
    allm: Mapping[tuple[int, int], int],
    six_wo_hit: Mapping[tuple[int, int], int],
    hitm: Mapping[tuple[int, int], int],
    window_n: int,
    path: Path,
) -> None:
    """証拠 6: 月別の刊行冊数。灰 = すべての分野、紺 = 6 分野（ヒット作を除く）、橙 = ヒット作。"""
    plt = _plt()
    from matplotlib.patches import Patch

    keys = list(allm)
    xs = list(range(len(keys)))
    fig, ax = plt.subplots(figsize=(7.8, 4.4))
    lo, hi = keys.index(r7.WINDOW_START), keys.index(r7.WINDOW_END)
    ax.axvspan(lo - 0.5, hi + 0.5, color=BAND, zorder=0)
    gray, blue, orange = "#c9c9c9", SERIES[0], SERIES[1]
    for x, k in zip(xs, keys, strict=True):
        prov = k[0] == PROVISIONAL_YEAR
        kw: dict[str, Any] = {
            "alpha": PROVISIONAL_ALPHA if prov else 1.0,
            "hatch": PROVISIONAL_HATCH if prov else None,
            "linewidth": 0.0,
            "zorder": 2,
        }
        if allm[k]:
            ax.bar(x, allm[k], color=gray, width=0.82, edgecolor=gray if prov else "none", **kw)
        if six_wo_hit[k]:
            ax.bar(
                x, six_wo_hit[k], color=blue, width=0.5, edgecolor=blue if prov else "none", **kw
            )
        if hitm[k]:
            ax.bar(
                x,
                hitm[k],
                bottom=six_wo_hit[k],
                color=orange,
                width=0.5,
                edgecolor=orange if prov else "none",
                **kw,
            )
    top = max(allm.values()) * 1.55
    ax.annotate(
        f"2023 年 1〜10 月\nヒット作以外に、6 つの分野の本が\n別々の出版社から {window_n} 冊（紺）",
        ((lo + hi) / 2, 0.97),
        xycoords=ax.get_xaxis_transform(),
        fontsize=7.5,
        color=INK,
        ha="center",
        va="top",
    )
    ax.legend(
        handles=[
            Patch(color=gray, label="題名に「言語化」を含む図書（すべての分野）"),
            Patch(color=blue, label="うち 6 つの分野の本（下の注）"),
            Patch(color=orange, label="2023 年 4 月のヒット作"),
        ],
        fontsize=7.2,
        frameon=False,
        loc="upper right",
    )
    jan = [i for i, k in enumerate(keys) if k[1] == 1]
    ax.set_xticks(jan, [year_tick_label(keys[i][0]) for i in jan], fontsize=8)
    ax.set_xticks([i for i, k in enumerate(keys) if k[1] in (4, 7, 10)], minor=True)
    ax.set_xlim(-0.7, len(keys) - 0.3)
    ax.set_ylim(0, top)
    ax.set_ylabel("刊行された図書（冊）", fontsize=8, color=INK)
    ax.set_xlabel("刊行年月（目盛りは各年の 1 月）", fontsize=8, color=INK)
    _style(ax)
    ax.tick_params(axis="x", which="minor", length=2, color=MUTED)
    bottom = _footer(
        fig,
        [
            "1 冊は国立国会図書館の書誌 1 件。刊行月は書誌の日付による。"
            "紺の棒はヒット作を除いた冊数で、ヒット作はその上に重ねた。",
            "6 つの分野は日本十進分類法の倫理学・道徳、経済、社会、商業、言語、日本語。",
            PROVISIONAL_BARS,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_labels(
    rates: Mapping[str, Mapping[int, float]],
    sums: tuple[float, float, float],
    target_means: tuple[float, float],
    path: Path,
) -> None:
    """証拠 7: 「言語化」（強調色）と 4 語（落ち着いた色）の比率。線の端に語の名前。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    ys = list(range(SPAN[0], SPAN[1] + 1))
    for t in STAGE2_TERMS:
        c, ls, mk = CALM[t]
        _line(ax, ys, [rates[t][y] for y in ys], c, lw=1.4, ls=ls, marker=mk, ms=2.6)
    _line(ax, ys, [rates[TARGET][y] for y in ys], SERIES[0], lw=2.6, ms=3.2)
    ymax = max(max(r.values()) for r in rates.values()) * 1.08
    last = ys[-1]
    ends = {t: rates[t][last] for t in (TARGET, *STAGE2_TERMS)}
    pos = spread_labels(ends, ymax * 0.06)
    for t in (TARGET, *STAGE2_TERMS):
        c = SERIES[0] if t == TARGET else CALM[t][0]
        ax.annotate(
            t,
            (last, ends[t]),
            xytext=(last + 0.8, pos[t]),
            textcoords="data",
            fontsize=8.5 if t == TARGET else 8,
            fontweight="bold" if t == TARGET else "normal",
            color=c,
            va="center",
            arrowprops={"arrowstyle": "-", "color": c, "lw": 0.5, "shrinkA": 0, "shrinkB": 3},
        )
    ax.set_ylim(0, ymax)
    ax.set_xlim(SPAN[0] - 0.5, SPAN[1] + 0.5)
    ax.set_ylabel("題名に語を含む図書（その年の図書 10 万冊あたり）", fontsize=8, color=INK)
    ax.set_xlabel("出版年", fontsize=8, color=INK)
    _style(ax)
    _year_ticks(ax, [2000, 2005, 2010, 2015, 2020, 2025])
    ref, rec, ratio = sums
    ties = tied_groups(ends)
    bottom = _footer(
        fig,
        [
            f"4 語（語彙力・伝え方・話し方・文章術）の合計: 2017〜2019 年の平均 {ref:.1f} → "
            f"2023〜2025 年の平均 {rec:.1f}（{ratio:.2f} 倍）。"
            f"「言語化」: {target_means[0]:.1f} → {target_means[1]:.1f}。",
            "同じ本が複数の語で数えられることがある（取り除いていない）。"
            + (
                "2025 年は"
                + "、".join("と".join(f"「{t}」" for t in g) for g in ties)
                + f"が{'それぞれ' if len(ties) > 1 else ''}同じ値で、点が重なる。"
                if ties
                else ""
            ),
            PROVISIONAL_LINES,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 0.88, 1))
    _save(fig, path, plt)


def fig_neighbors(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, r1.Peak],
    path: Path,
) -> None:
    """証拠 8: 6 語を最大の年の順に縦に並べる（縦軸は共通）。最大の年に印と年のラベル。"""
    plt = _plt()
    fig, axes = plt.subplots(len(order), 1, figsize=(7.6, 8.2), sharex=True, sharey=True)
    ys = list(range(NEIGHBOR_FROM, SPAN[1] + 1))
    ymax = max(p.max_rate for p in peaks.values()) * 1.35
    for ax, t in zip(axes, order, strict=True):
        c = SERIES[0] if t == TARGET else REST
        p = peaks[t]
        _line(ax, ys, [rates[t][y] for y in ys], c, lw=2.2 if t == TARGET else 1.6, ms=2.4)
        prov = p.max_year == PROVISIONAL_YEAR
        ax.plot(
            [p.max_year],
            [p.max_rate],
            marker="o",
            markersize=6,
            mfc="white" if prov else c,
            mec=c,
            mew=1.4,
            ls="",
            zorder=3,
        )
        ax.annotate(
            f"最大 {p.max_year} 年（{hits[t][p.max_year]} 冊{'、暫定' if prov else ''}）",
            (p.max_year, p.max_rate),
            xytext=(-8, 2) if prov else (0, 7),
            textcoords="offset points",
            fontsize=7.5,
            color=c,
            ha="right" if prov else "center",
            va="bottom",
        )
        ax.annotate(
            t,
            (0.005, 0.92),
            xycoords="axes fraction",
            fontsize=9,
            fontweight="bold",
            color=c,
            va="top",
        )
        ax.set_ylim(0, ymax)
        _style(ax)
        ax.tick_params(labelsize=7)
    axes[-1].set_xlim(NEIGHBOR_FROM - 0.5, SPAN[1] + 0.5)
    _year_ticks(axes[-1], [2010, 2015, 2020, 2025])
    axes[-1].set_xlabel("出版年", fontsize=8, color=INK)
    fig.supylabel(
        "題名に語を含む図書（その年の図書 10 万冊あたり）。縦軸は 6 つの図で共通",
        fontsize=8,
        color=INK,
    )
    bottom = _footer(
        fig,
        [
            "比率が最大の年の順に上から並べた。● = 2000〜2025 年で比率が最大の年"
            "（括弧内はその年の冊数）。",
            PROVISIONAL_LINES,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_clarity(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, r1.Peak],
    path: Path,
) -> None:
    """証拠 9: 9 語を縦に並べる。件数の桁が語で違うので、縦軸は語ごと（0〜その語の最大）。"""
    plt = _plt()
    fig, axes = plt.subplots(len(order), 1, figsize=(7.6, 11.2), sharex=True)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    for ax, t in zip(axes, order, strict=True):
        side = clarity_side(t)
        c = CLARITY_COLOR[side]
        p = peaks[t]
        _line(ax, ys, [rates[t][y] for y in ys], c, lw=2.2 if t == TARGET else 1.6, ms=2.4)
        prov = p.max_year == PROVISIONAL_YEAR
        early = p.max_year <= CLARITY_EARLY  # 語のラベルと重ならないよう右に置く
        ax.plot(
            [p.max_year],
            [p.max_rate],
            marker="o",
            markersize=6,
            mfc="white" if prov else c,
            mec=c,
            mew=1.4,
            ls="",
            zorder=3,
        )
        ax.annotate(
            f"最大 {p.max_year} 年（{hits[t][p.max_year]} 冊{'、暫定' if prov else ''}）",
            (p.max_year, p.max_rate),
            xytext=(-8, 2) if prov else ((7, 3) if early else (0, 7)),
            textcoords="offset points",
            fontsize=7.5,
            color=c,
            ha="right" if prov else ("left" if early else "center"),
            va="bottom",
        )
        label = t if side == "target" else f"{t}（{CLARITY_SIDE_NAME[side]}）"
        ax.annotate(
            label,
            (0.005, 0.92),
            xycoords="axes fraction",
            fontsize=9,
            fontweight="bold",
            color=c,
            va="top",
        )
        ax.set_ylim(0, p.max_rate * CLARITY_HEADROOM)
        _style(ax)
        ax.tick_params(labelsize=7)
    axes[-1].set_xlim(SPAN[0] - 0.5, SPAN[1] + 0.5)
    _year_ticks(axes[-1], [2000, 2005, 2010, 2015, 2020, 2025])
    axes[-1].set_xlabel("出版年", fontsize=8, color=INK)
    fig.supylabel(
        "題名に語を含む図書（その年の図書 10 万冊あたり）。縦軸は語ごとに違う",
        fontsize=8,
        color=INK,
    )
    bottom = _footer(
        fig,
        [
            "縦軸は 9 つの図で共通ではない（それぞれ 0 から、その語の最大より少し上まで）。"
            "語の間で線の高さを比べることはできない。",
            "伝える側の 6 語は比率が最大の年の順に上から並べた。"
            "● = 2000〜2025 年で比率が最大の年（括弧内はその年の冊数）。",
            "「わかりやすい」は表記のゆれ（わかりやすい／分かりやすい／分りやすい／解りやすい）を"
            "合わせた値。「問い」は「問い直す」「問いかけ」などを含む。",
            PROVISIONAL_LINES,
        ],
        NDL_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


# ---- main ----------------------------------------------------------------------------------------


def _quiet(f: Any, *args: Any) -> Any:
    """R の _load が出す行（読み込んだ行数）を、この stdout に混ぜない。"""
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*args)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    fig_dir: Path = args.fig_dir
    ys = list(range(SPAN[0], SPAN[1] + 1))

    print("# note 記事用の図（R1〜R9 と同じ数値、2026-12-17。証拠 9 は 2026-12-25 に追加）")
    print("各 R の stdout（reports/*.stdout.txt）の値と照合済み（違えば止まる）。")

    # ---- R1（r1.main と同じ読み込み・照合）
    panel, titles = r1.load(dd)
    s = r1.book_series(panel)
    r1.check_against_titles(panel, titles, s)
    hits = s.hits[TARGET]
    rate = r1.per_100k(hits, s.total)
    check_expected("R1 hits", hits, EXPECTED_R1_HITS, 0)
    check_expected("R1 rate", rate, EXPECTED_R1_RATE, 3)
    print("\n## 証拠 1 note_books.png（R1）")
    print("年 | 冊数 | 図書 10 万冊あたり")
    for y in ys:
        print(f"{y} | {hits[y]} | {rate[y]:.3f}")
    print(f"計 {sum(hits.values())} 冊、2023–2025 年 {sum(hits[y] for y in (2023, 2024, 2025))} 冊")
    fig_books(hits, rate, fig_dir / "note_books.png")

    # ---- R2（r2.main と同じ class_counts）
    books = titles.filter(pl.col("corpus") == "books")
    rows2 = list(
        books.filter(pl.col("term") == TARGET).sort("year", "bib_id").iter_rows(named=True)
    )
    counts, none = r2.class_counts(rows2, FIELDS_PERIOD)
    late, _ = r2.class_counts(rows2, LATE)
    check_expected("R2 classes", counts, EXPECTED_R2, 0)
    if (
        none != EXPECTED_R2_NONE
        or late.get("33", 0) != EXPECTED_R2_LATE_33
        or set(counts) != set(EXPECTED_R2)
    ):
        msg = "R2: classes differ from the R2 stdout"
        raise ValueError(msg)
    frows = field_rows(counts, none, KEEP_FIELDS)
    print(f"\n## 証拠 2 note_fields.png（R2、{FIELDS_PERIOD[0]}–{FIELDS_PERIOD[1]} 年）")
    for k, v in frows:
        name = field_label(k) if k not in ("other", "none") else k
        print(f"- {name}: {v}")
    print(
        f"計 {sum(v for _, v in frows)} 冊、分類なし {none}。"
        f"経済の 2023–2025 年 {late.get('33', 0)} 冊"
    )
    fig_fields(frows, counts, late.get("33", 0), fig_dir / "note_fields.png")

    # ---- R3（r3.main と同じ）
    a = r3.article_series(panel)
    r3.check_articles(titles, a)
    ra = r1.per_100k(a.hits[TARGET], a.total)
    lo, hi = r1.BASE
    base_counts = (
        sum(hits[y] for y in range(lo, hi + 1)),
        sum(a.hits[TARGET][y] for y in range(lo, hi + 1)),
    )
    check_expected("R3 article rate", ra, EXPECTED_R3_RATE, 3)
    if base_counts != EXPECTED_R3_BASE:
        msg = f"R3: base counts {base_counts} != {EXPECTED_R3_BASE}"
        raise ValueError(msg)
    print("\n## 証拠 3 note_books_articles.png（R3）")
    print("年 | 図書 10 万冊あたり | 雑誌記事 10 万件あたり")
    for y in ys:
        print(f"{y} | {rate[y]:.3f} | {ra[y]:.3f}")
    print(f"{lo}–{hi} 年: 図書 {base_counts[0]} 冊、雑誌記事 {base_counts[1]} 件")
    fig_books_articles(rate, ra, base_counts, fig_dir / "note_books_articles.png")

    # ---- R5（r5.main と同じ分類）
    rows5 = _quiet(r5._load, dd)
    cls = [(int(str(r["year"])), r5.is_academic(str(r["publication_name"] or ""))) for r in rows5]
    yc = r5.yearly_counts(cls, ys)
    shares = {p: r5.period_share(cls, p) for p in (JOURNAL_BASE, JOURNAL_RECENT)}
    for p, (ac, tot) in EXPECTED_R5.items():
        if (shares[p].academic, shares[p].total) != (ac, tot):
            msg = f"R5 {p}: {shares[p]} != {(ac, tot)}"
            raise ValueError(msg)
    if any(sum(yc[y]) != a.hits[TARGET][y] for y in ys):
        msg = "R5 yearly counts != R3 hits"
        raise ValueError(msg)
    print("\n## 証拠 4 note_journals.png（R5）")
    print("年 | 学術誌 | その他 | 誌名なし")
    for y in ys:
        print(f"{y} | {yc[y][0]} | {yc[y][1]} | {yc[y][2]}")
    for p, sh in shares.items():
        print(f"{p[0]}–{p[1]} 年: 学術誌 {sh.academic} / {sh.total} 件（{sh.share:.1f}%）")
    fig_journals(yc, shares, fig_dir / "note_journals.png")

    # ---- R4（r4.main と同じ系列）
    _panel4, sd = r4.load_search(dd)
    m_all = sd.monthly
    upto = {m: v for m, v in m_all.items() if m <= SEARCH_END}
    ma = {m: v for m, v in r4.trailing_ma(upto).items() if m >= r4.FIT_SPAN[0]}
    am = r4.annual_means(m_all)
    check_expected("R4 annual means", {y: v[0] for y, v in am.items()}, EXPECTED_R4_MEANS, 2)
    for y in SEARCH_LABEL_YEARS:
        if round(ma[(y, 12)], 9) != round(am[y][0], 9):
            msg = f"R4: MA at {y}-12 != annual mean"
            raise ValueError(msg)
    flat_vals = [am[y][0] for y in range(SEARCH_FLAT[0], SEARCH_FLAT[1] + 1)]
    flat = (min(flat_vals), max(flat_vals))
    print("\n## 証拠 5 note_search.png（R4）")
    print(
        f"月次 {r4.fmt(min(upto))}〜{r4.fmt(max(upto))}（{len(upto)} か月）。"
        f"移動平均 {len(ma)} か月"
    )
    print("年 | 年平均（= 12 月の 12 か月移動平均）")
    for y in range(SEARCH_FLAT[0], SEARCH_END[0] + 1):
        print(f"{y} | {am[y][0]:.2f}")
    print(f"{SEARCH_FLAT[0]}–{SEARCH_FLAT[1]} 年の年平均の範囲: {flat[0]:.2f}〜{flat[1]:.2f}")
    fig_search(upto, ma, flat, fig_dir / "note_search.png")

    # ---- R7（r7.main と同じ）
    rows7, _t7 = _quiet(r7._load, dd)
    books7 = r7.dedupe_books(rows7)
    hit_ids = [b.bib_id for b in books7 if r7.is_hit_title(b.title)]
    w = r7.window_count(books7, exclude=hit_ids)
    by_id = {b.bib_id: b for b in books7}
    win = tuple(sorted((by_id[i].pub_year or 0, by_id[i].pub_month or 0) for i in w.counted))
    hit_ym = [(by_id[i].pub_year, by_id[i].pub_month) for i in hit_ids]
    if win != EXPECTED_R7_WINDOW or hit_ym != [EXPECTED_R7_HIT]:
        msg = f"R7: window {win} / hit {hit_ym} differ from the R7 stdout"
        raise ValueError(msg)
    allm = r7.monthly_counts(books7, r7.TABLE_START, r7.TABLE_END)
    six = r7.monthly_counts(
        [b for b in books7 if b.ndc2 in r7.NDC2_TARGET], r7.TABLE_START, r7.TABLE_END
    )
    hitm = r7.monthly_counts([by_id[i] for i in hit_ids], r7.TABLE_START, r7.TABLE_END)
    six_wo = {k: six[k] - hitm[k] for k in six}
    for y, n in EXPECTED_R7_YEARS.items():
        if sum(v for k, v in allm.items() if k[0] == y) != n:
            msg = f"R7: {y} monthly total != {n}"
            raise ValueError(msg)
    sp = r7.publisher_spread([by_id[i] for i in w.counted])
    if sp.single != len(w.counted):  # 図の注記「別々の出版社から」の前提
        msg = f"R7: window books are not from distinct publishers ({sp})"
        raise ValueError(msg)
    print("\n## 証拠 6 note_months.png（R7）")
    print("年月 | すべての分野 | 6 分野（ヒット作を除く） | ヒット作")
    for ym in allm:
        print(f"{ym[0]}-{ym[1]:02d} | {allm[ym]} | {six_wo[ym]} | {hitm[ym]}")
    print(
        f"窓 2023-01〜2023-10 の 6 分野（ヒット作を除く）: {len(w.counted)} 冊、"
        f"出版者 {sp.publishers}（1 冊だけの出版者 {sp.single}）。"
        f"刊行月 {', '.join(f'{y}-{m:02d}' for y, m in win)}"
    )
    print(f"ヒット作の刊行月: {hit_ym[0][0]}-{hit_ym[0][1]:02d}")
    fig_months(allm, six_wo, hitm, len(w.counted), fig_dir / "note_months.png")

    # ---- R6（r6.main と同じ）
    th2 = pl.read_parquet(dd / "staged" / "ndl" / "stage2_title_hits.parquet")
    q2 = pl.read_parquet(dd / "staged" / "ndl" / "stage2_queries.parquet")
    h2 = r6.stage2_series(panel, "hits")
    r6.check_stage2(h2, r6.stage2_series(panel, "api_hits"), th2, q2)
    rates6 = {t: r1.per_100k(h2[t], s.total) for t in STAGE2_TERMS}
    rates6[TARGET] = rate
    sums = r6.summed_ratio({t: rates6[t] for t in STAGE2_TERMS}, r6.RECENT, r6.REF)
    tmeans = (
        r8.period_mean(rate, r6.REF),
        r8.period_mean(rate, r6.RECENT),
    )
    if (
        tuple(round(v, 3) for v in sums) != EXPECTED_R6
        or tuple(round(v, 3) for v in tmeans) != EXPECTED_R6_TARGET
    ):
        msg = f"R6: {sums} / {tmeans} differ from the R6 stdout"
        raise ValueError(msg)
    print("\n## 証拠 7 note_labels.png（R6）")
    print("年 | " + " | ".join(LABEL_TERMS))
    for y in ys:
        print(f"{y} | " + " | ".join(f"{rates6[t][y]:.3f}" for t in LABEL_TERMS))
    print(
        f"4 語の合計: 2017–2019 平均 {sums[0]:.3f}、2023–2025 平均 {sums[1]:.3f}、"
        f"比 {sums[2]:.3f}。"
        f"言語化: {tmeans[0]:.3f} → {tmeans[1]:.3f}"
    )
    fig_labels(rates6, sums, tmeans, fig_dir / "note_labels.png")

    # ---- R8（r8.main と同じ）
    th3 = pl.read_parquet(dd / "staged" / "ndl" / "stage3_title_hits.parquet")
    q3 = pl.read_parquet(dd / "staged" / "ndl" / "stage3_queries.parquet")
    r8.check_stage3(panel, th3, q3)
    b8 = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    hits8 = {
        t: r1._series(b8.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), t)
        for t in NEIGHBOR_TERMS
    }
    rates8 = {t: r1.per_100k(hits8[t], s.total) for t in NEIGHBOR_TERMS}
    peaks8 = {t: r1.peak_ratio(rates8[t]) for t in NEIGHBOR_TERMS}
    got8 = {t: (peaks8[t].max_year, hits8[t][peaks8[t].max_year]) for t in NEIGHBOR_TERMS}
    if got8 != EXPECTED_R8:
        msg = f"R8: {got8} != {EXPECTED_R8}"
        raise ValueError(msg)
    order = r8.by_peak(peaks8, list(NEIGHBOR_TERMS))
    print("\n## 証拠 8 note_neighbors.png（R8）")
    print("語 | 最大の年 | その年の比率（冊数）")
    for t in order:
        pk = peaks8[t]
        print(f"{t} | {pk.max_year} | {pk.max_rate:.3f}（{hits8[t][pk.max_year]}）")
    print("年 | " + " | ".join(order))
    for y in range(NEIGHBOR_FROM, SPAN[1] + 1):
        print(f"{y} | " + " | ".join(f"{rates8[t][y]:.3f}" for t in order))
    fig_neighbors(order, rates8, hits8, peaks8, fig_dir / "note_neighbors.png")

    # ---- R9（r9.main と同じ照合・主の数え方）
    th4 = pl.read_parquet(dd / "staged" / "ndl" / "stage4_title_hits.parquet")
    q4 = pl.read_parquet(dd / "staged" / "ndl" / "stage4_queries.parquet")
    r9.check_stage4(panel, th4, q4)
    hits9 = {
        t: r1._series(b8.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), t)
        for t in CLARITY_TERMS
    }
    if hits9[TARGET] != hits:
        msg = "R9: 言語化 hits differ from R1"
        raise ValueError(msg)
    rates9 = {t: r1.per_100k(hits9[t], s.total) for t in CLARITY_TERMS}
    peaks9 = {t: r1.peak_ratio(rates9[t]) for t in CLARITY_TERMS}
    got9 = {t: (peaks9[t].max_year, hits9[t][peaks9[t].max_year]) for t in CLARITY_TERMS}
    if got9 != EXPECTED_R9:
        msg = f"R9: {got9} != {EXPECTED_R9}"
        raise ValueError(msg)
    print("\n## 証拠 9 note_clarity.png（R9）")
    print("語 | 側 | 最大の年 | その年の比率（冊数）")
    for t in CLARITY_TERMS:
        pk = peaks9[t]
        side = clarity_side(t)
        print(
            f"{t} | {CLARITY_SIDE_NAME.get(side, '言語化')} | {pk.max_year} "
            f"| {pk.max_rate:.3f}（{hits9[t][pk.max_year]}）"
        )
    print("年 | " + " | ".join(CLARITY_TERMS))
    for y in ys:
        print(f"{y} | " + " | ".join(f"{rates9[t][y]:.3f}" for t in CLARITY_TERMS))
    fig_clarity(CLARITY_TERMS, rates9, hits9, peaks9, fig_dir / "note_clarity.png")

    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("note_*.png"))))


if __name__ == "__main__":
    main()
