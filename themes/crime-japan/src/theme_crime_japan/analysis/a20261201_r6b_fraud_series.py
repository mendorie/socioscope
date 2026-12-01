"""R6b: 詐欺の認知件数の増加は、特殊詐欺・SNS 型投資・ロマンス詐欺の統計とどう並ぶか
（事前登録外・探索的・事後追加、記述のみ）。

仕様: design/themes/crime-japan.md の「追加の問い R6b」と、その「追記（2026-12-01）」。
R6 の全部の値と、特殊詐欺・SNS 型の概数（設計者の記憶）は仕様を書く前に知っていた。
取り込みの過程で各表の値は実装者の出力に表示された。判定語は当てない。

  入力: 表 3 の D-a 詐欺・表 6 の 14 手口（2012–2025 年、R6 と同じ年版の選び方と照合）、
        特殊詐欺（令和 7 年までの整理 r07、総数と 10 手口、2004–2025 年）、
        SNS 型投資詐欺・SNS 型ロマンス詐欺（2023–2025 年）、
        表 52 の詐欺の被害額（2016–2025 年、千円）。
  1. 全年の認知件数と被害額を並べる（割り算はしない）。
  2. 2019 → 2025 年の件数の差を系列ごとに並べる。SNS 型は 2023 → 2025 年。
  3. 前年差の全表と、前年差の絶対値が最大の年（2012–2025 年の窓と 2004 年からの全期間）。
     表 6 の職権が跳ねた 2020 年・募集が跳ねた 2024 年と同じ年かどうか（事実の記録だけ）。
  4. 被害額: 表 52 の詐欺と、特殊詐欺・SNS 型を並べる（割り算はしない）。

仕様に無く、ここで決めた読み方（report の方法に記載）:
  - 前年差 Δy = y 年 − (y−1) 年。両方の年がある年だけ（無い年を 0 で補わない）。
    窓 2012–2025 年の前年差は Δ2013〜Δ2025（両方の年が窓の中）。全期間は Δ2005〜Δ2025。
  - オレオレ詐欺の Δ2020 は、預貯金詐欺が分かれた年なので出さない（括りが違う）。
    括りが同じになる足し方として「オレオレ詐欺＋預貯金詐欺」（2019 年以前はオレオレ詐欺）を足す。
  - 特殊詐欺の総数の前年差は、手口が加わった年（2006・2010・2018 年）は値を出すが印を付け、
    最大の年の判定からは除く（含めた場合も併記）。2020 年は預貯金詐欺がオレオレ詐欺から
    分かれただけ（注）なので総数の括りは変わらないと読む。
  - 窃盗を除いた特殊詐欺 = 総数 − キャッシュカード詐欺盗（2018 年から）。恐喝は手口として
    分かれていないので除けない。
  - 被害総額は damage_basis を effective → gross → completed_only の順で最初にある行を使い、
    使った基準を年ごとに表示する。

決定的スクリプト。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261201_r6b_fraud_series \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（yoy, max_abs_years, combine_split, type_added_years, difference, align,
unique_by_year, pick_basis）は tests/test_analysis_r6b.py で検証する。
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan.analysis.a20261129_r1_trend import INK, MUTED, SERIES, _plt, _style
from theme_crime_japan.analysis.a20261201_r6_trend_change import (
    PRIMARY,
    _coverage,
    modus_counts,
    offense_counts,
    pick_editions,
)
from theme_crime_japan.analysis.a20261201_r6_trend_change import (
    YEARS as R6_YEARS,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

BASE, END = 2019, 2025
SNS_FIRST = 2023
WIN_FIRST = 2012  # 窓（D-a 詐欺・表 6 と重なる期間）
TOKU_FIRST = 2004
JUMP_YEARS = {2020: "表 6 の職権が跳ねた年", 2024: "表 6 の募集が跳ねた年"}
TOKU_YEARS = tuple(range(TOKU_FIRST, END + 1))
DAMAGE_YEARS = tuple(range(2016, END + 1))
BASIS_PRIORITY = ("effective", "gross", "completed_only")
BASIS_LABEL = {
    "effective": "実質的な被害総額",
    "gross": "被害総額（実質的な被害総額の集計前）",
    "completed_only": "被害総額（既遂のみ）",
}

# R6 の値（検算）
R6_DA = {2019: 32_207.0, 2025: 72_532.0}

TOKU_ORDER = (
    "total",
    "oreore",
    "yochokin",
    "kakuu_ryokin",
    "kanpukin",
    "yushi_hoshokin",
    "kinyu_shohin",
    "gamble",
    "kosai_assen",
    "other",
    "cash_card_theft",
)
TYPES = TOKU_ORDER[1:]
# 注から分かる「既存の手口から分かれた」手口（預貯金詐欺 = 従来オレオレ詐欺に包含されていた形態）
MOVED = ("yochokin",)
SPLIT_YEAR = 2020
# 注から分かる手口の最初の年（parse の検算と同じ）。データと違えば止まる
FIRST_YEARS = {
    "oreore": 2004,
    "kakuu_ryokin": 2004,
    "yushi_hoshokin": 2004,
    "kanpukin": 2006,
    "kinyu_shohin": 2010,
    "gamble": 2010,
    "kosai_assen": 2010,
    "other": 2010,
    "cash_card_theft": 2018,
    "yochokin": 2020,
}
OY = "oreore_plus_yochokin"
EXCL = "total_excl_theft"
SNS = ("sns_investment", "sns_romance")

SOURCE_TEXT = (
    "警察庁「犯罪統計書」表 3・6・52、警察庁「特殊詐欺の認知・検挙状況等について」統計データ"
    "（令和 7 年・確定値、令和 8 年上半期）（出典：警察庁ウェブサイト）を加工して作成"
)
SCOPE_NOTE = (
    "特殊詐欺は手口による括りで、罪名は詐欺のほか窃盗（キャッシュカード詐欺盗）・恐喝を含みうる。"
    "D-a 詐欺の内訳ではない。\n"
    "SNS 型投資・ロマンス詐欺は令和 7 年までの整理で特殊詐欺とは別の括り。"
    "表 6 の手口の区分とも対応づけない（同じ事案が両方に数えられる範囲は公表値から分からない）。"
)


# ---- pure helpers -------------------------------------------------------------------------------


def yoy(series: Mapping[int, float], breaks: Iterable[int] = ()) -> dict[int, float]:
    """前年差 {y: s[y] − s[y−1]}。両方の年があり、y が breaks（括りが変わる年）に無い年だけ。"""
    br = set(breaks)
    return {
        y: series[y] - series[y - 1] for y in sorted(series) if (y - 1) in series and y not in br
    }


def max_abs_years(
    diffs: Mapping[int, float],
    years: Iterable[int] | None = None,
    exclude: Iterable[int] = (),
) -> tuple[int, ...]:
    """前年差の絶対値が最大の年（同点は全部、昇順）。years で窓を、exclude で除く年を指定。
    対象が無ければ空のタプル。"""
    ex = set(exclude)
    win = set(years) if years is not None else None
    cand = {y: abs(v) for y, v in diffs.items() if y not in ex and (win is None or y in win)}
    if not cand:
        return ()
    top = max(cand.values())
    return tuple(sorted(y for y, v in cand.items() if v == top))


def combine_split(
    parent: Mapping[int, float], child: Mapping[int, float], split_year: int
) -> dict[int, float]:
    """split_year に parent から分かれた child を足し戻した系列（括りが split_year 前と同じ）。
    split_year 前は parent だけ（child があれば止まる）、以降は両方が要る。"""
    early = [y for y in child if y < split_year]
    if early:
        msg = f"child has values before the split year {split_year}: {sorted(early)}"
        raise ValueError(msg)
    out: dict[int, float] = {}
    for y in sorted(set(parent) | set(child)):
        if y < split_year:
            out[y] = parent[y]
            continue
        if y not in parent or y not in child:
            msg = f"{y}: parent and child must both exist from the split year"
            raise ValueError(msg)
        out[y] = parent[y] + child[y]
    return out


def type_added_years(first_year: Mapping[str, int], moved: Iterable[str] = ()) -> tuple[int, ...]:
    """手口が加わって総数の括りが広がった年（最初の年より後に現れた手口の最初の年）。
    既存の手口から分かれた手口（moved）は総数の括りを変えないので数えない。"""
    start = min(first_year.values())
    mv = set(moved)
    return tuple(sorted({y for k, y in first_year.items() if y > start and k not in mv}))


def difference(series: Mapping[int, float], a: int, b: int) -> float | None:
    """series[b] − series[a]。どちらかの年が無ければ None（補わない）。"""
    if a not in series or b not in series:
        return None
    return series[b] - series[a]


def align(
    series: Mapping[str, Mapping[int, float]], years: Iterable[int]
) -> dict[str, list[float | None]]:
    """系列を同じ年の並びに揃える。無い年は None。"""
    ys = list(years)
    return {k: [s.get(y) for y in ys] for k, s in series.items()}


def unique_by_year(
    rows: Iterable[tuple[int, str, float | None]], years: Iterable[int]
) -> dict[int, float]:
    """(year, edition, value) の行 → {year: value}。重複年は全年版で値が一致することを確かめる。
    years の年が欠ける、値が None、年版で値が違うと ValueError。"""
    vals: dict[int, set[float]] = {}
    for y, ed, v in rows:
        if v is None:
            msg = f"{y} {ed}: value is None"
            raise ValueError(msg)
        vals.setdefault(int(y), set()).add(float(v))
    out: dict[int, float] = {}
    for y in years:
        if y not in vals:
            msg = f"{y}: missing"
            raise ValueError(msg)
        if len(vals[y]) > 1:
            msg = f"{y}: editions disagree {sorted(vals[y])}"
            raise ValueError(msg)
        out[y] = next(iter(vals[y]))
    return out


def pick_basis(
    values: Mapping[tuple[int, str], float], priority: Sequence[str]
) -> dict[int, tuple[str, float]]:
    """{(year, basis): value} → {year: (basis, value)}。priority の順で最初にある基準を使う。
    priority に無い基準があれば ValueError。"""
    unknown = sorted({b for _y, b in values if b not in priority})
    if unknown:
        msg = f"unknown damage basis: {unknown}"
        raise ValueError(msg)
    out: dict[int, tuple[str, float]] = {}
    for y in sorted({y for y, _b in values}):
        for b in priority:
            if (y, b) in values:
                out[y] = (b, values[(y, b)])
                break
    return out


# ---- data ----------------------------------------------------------------------------------------


def _series_values(df: pl.DataFrame, series: str, metric: str) -> dict[int, float]:
    sub = df.filter((pl.col("series") == series) & (pl.col("metric") == metric))
    out: dict[int, float] = {}
    for r in sub.iter_rows(named=True):
        y = int(r["year"])
        if y in out:
            msg = f"{series} {metric} {y}: duplicate rows"
            raise ValueError(msg)
        if r["value"] is None:
            msg = f"{series} {metric} {y}: NULL"
            raise ValueError(msg)
        out[y] = float(r["value"])
    return out


def _damage_values(df: pl.DataFrame, series: str) -> dict[tuple[int, str], float]:
    sub = df.filter((pl.col("series") == series) & (pl.col("metric") == "damage_yen"))
    out: dict[tuple[int, str], float] = {}
    for r in sub.iter_rows(named=True):
        key = (int(r["year"]), str(r["damage_basis"]))
        if key in out or r["value"] is None:
            msg = f"{series} damage {key}: duplicate or NULL"
            raise ValueError(msg)
        out[key] = float(r["value"])
    return out


# ---- figures -------------------------------------------------------------------------------------


def _comma() -> Any:
    from matplotlib.ticker import FuncFormatter

    return FuncFormatter(lambda v, _pos: f"{v:,.0f}")


def _line(ax: Any, s: Mapping[int, float], color: str, label: str, **kw: Any) -> None:
    xs = sorted(s)
    ax.plot(
        xs,
        [s[x] for x in xs],
        color=color,
        linewidth=kw.pop("linewidth", 1.6),
        marker=kw.pop("marker", "o"),
        markersize=kw.pop("markersize", 2.6),
        label=label,
        **kw,
    )


def _year_ticks(ax: Any, years: Iterable[int]) -> None:
    ys = list(years)
    ax.set_xticks(ys)
    ax.set_xticklabels([str(y) for y in ys])


def _foot(fig: Any, text: str, bottom: float) -> None:
    fig.text(0.01, bottom, text, fontsize=6.2, color=MUTED, ha="left", va="bottom")
    fig.text(0.01, 0.008, f"出典: {SOURCE_TEXT}", fontsize=5.8, color=MUTED, ha="left")


def fig_counts(
    da: Mapping[int, float],
    total: Mapping[int, float],
    excl: Mapping[int, float],
    sns: Mapping[str, Mapping[int, float]],
    added: Sequence[int],
    path: Path,
) -> None:
    plt = _plt()
    fig, axes = plt.subplots(3, 1, figsize=(7.6, 8.6), sharex=True)
    ax = axes[0]
    _line(ax, da, SERIES[0], "D-a 詐欺（表 3）")
    ax.set_title(
        f"(a) 犯罪統計書 表 3「D-a 詐欺」の認知件数（{min(da)}–{max(da)} 年、n = {len(da)} 年）",
        fontsize=8.5,
        color=INK,
        loc="left",
    )
    ax = axes[1]
    _line(ax, total, SERIES[1], "特殊詐欺（総数）")
    _line(
        ax, excl, SERIES[3], "特殊詐欺からキャッシュカード詐欺盗（窃盗）を除いた値", linestyle=":"
    )
    for y in added:
        ax.axvline(y, color=MUTED, linewidth=0.6, linestyle=":", zorder=0)
    ax.set_title(
        f"(b) 特殊詐欺の認知件数（令和 7 年までの整理、{min(total)}–{max(total)} 年）。"
        "点線の縦線 = 手口が加わった年 " + "・".join(str(y) for y in added),
        fontsize=8.5,
        color=INK,
        loc="left",
    )
    ax = axes[2]
    names = {"sns_investment": "SNS 型投資詐欺", "sns_romance": "SNS 型ロマンス詐欺"}
    for i, k in enumerate(SNS):
        _line(ax, sns[k], SERIES[i * 2 + 2], names[k], markersize=4)
    ax.annotate(
        "2023 年のロマンス詐欺は相手方が外国人\n又は海外居住者を名乗ったものだけが対象",
        (SNS_FIRST, sns["sns_romance"][SNS_FIRST]),
        xytext=(-6, 10),
        textcoords="offset points",
        fontsize=6.3,
        color=INK,
        ha="right",
    )
    ax.set_title(
        f"(c) SNS 型投資・ロマンス詐欺の認知件数（{SNS_FIRST}–{END} 年、統計は 2023 年から）",
        fontsize=8.5,
        color=INK,
        loc="left",
    )
    for i, ax in enumerate(axes):
        ax.set_ylabel("認知件数（件）", fontsize=7.5, color=INK)
        ax.yaxis.set_major_formatter(_comma())
        ax.set_ylim(bottom=0)
        ax.legend(fontsize=6.8, frameon=False, loc="lower left" if i == 1 else "upper left")
        _style(ax)
    axes[2].set_xlim(TOKU_FIRST - 0.5, END + 0.5)
    _year_ticks(axes[2], range(2005, END + 1, 5))
    axes[2].set_xlabel("年", fontsize=7.5, color=INK)
    _foot(
        fig,
        "3 つのパネルは別々の統計で、縦軸もそれぞれ。積み上げず、足したり割ったりしない。\n"
        + SCOPE_NOTE
        + "\n認知件数は発生件数ではなく、届出・受理・広報で動く。",
        0.03,
    )
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_types(
    panels: Sequence[tuple[str, Mapping[int, float], str, int | None]],
    path: Path,
) -> None:
    """特殊詐欺の手口ごとの小さな図（縦軸はそれぞれ）。4 つ目の要素の年で線を切る。"""
    plt = _plt()
    ncol = 3
    nrow = -(-len(panels) // ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(8.4, 2.1 * nrow + 1.2), sharex=True)
    flat = list(axes.flat)
    for ax, (name, s, note, brk) in zip(flat, panels, strict=False):
        if brk is None:
            _line(ax, s, SERIES[0], name, markersize=2.0, linewidth=1.3)
        else:
            for part in (
                {y: v for y, v in s.items() if y < brk},
                {y: v for y, v in s.items() if y >= brk},
            ):
                _line(ax, part, SERIES[0], name, markersize=2.0, linewidth=1.3)
            ax.axvline(brk - 0.5, color="#b04040", linewidth=0.7, linestyle="--", zorder=0)
        ax.set_title(name + (f"\n{note}" if note else ""), fontsize=7.2, color=INK, loc="left")
        ax.yaxis.set_major_formatter(_comma())
        ax.set_ylim(bottom=0)
        ax.set_xlim(TOKU_FIRST - 0.5, END + 0.5)
        _year_ticks(ax, range(2005, END + 1, 5))
        _style(ax)
        ax.tick_params(labelsize=6.5, labelbottom=True)
    for ax in flat[len(panels) :]:
        ax.axis("off")
    fig.suptitle(
        "特殊詐欺の手口別 認知件数（件、令和 7 年までの整理、2004–2025 年。縦軸は図ごとに違う）",
        fontsize=9,
        color=INK,
        x=0.01,
        ha="left",
    )
    _foot(
        fig,
        "手口は年で加わる（2006 年 還付金詐欺、2010 年 金融商品・ギャンブル・交際あっせん・その他、"
        "2018 年 キャッシュカード詐欺盗、2020 年 預貯金詐欺）。\n"
        "預貯金詐欺は「従来オレオレ詐欺に包含されていた犯行形態」で、"
        "オレオレ詐欺の 2019 → 2020 年は括りが違う（線を切り、赤の破線を引いた）。"
        "「オレオレ＋預貯金」は 2019 年以前はオレオレ詐欺。\n"
        "金融商品など 4 手口の 2010 年は 2 月からの値。キャッシュカード詐欺盗は窃盗。"
        "手口の線を積み上げても D-a 詐欺の内訳にはならない。",
        0.03,
    )
    fig.tight_layout(rect=(0, 0.09, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_yoy(
    panels: Sequence[tuple[str, Mapping[int, float], tuple[int, ...], tuple[int, ...], str]],
    title: str,
    xfirst: int,
    foot: str,
    path: Path,
) -> None:
    """前年差の小さな図（系列ごとに別の縦軸、表の順に左上から）。
    panels = (名前, 前年差, 窓の中で絶対値が最大の年, 印を付ける年, 印の記号)。
    最大の年の棒を濃い色、印の年の棒を斜線にする。縦の点線 = 点検の年 2020・2024。"""
    plt = _plt()
    ncol = 3
    nrow = -(-len(panels) // ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(8.4, 1.75 * nrow + 1.5), sharex=True)
    flat = list(axes.flat)
    for ax, (name, d, top, marked, mark) in zip(flat, panels, strict=False):
        ys = sorted(d)
        colors = [SERIES[1] if y in top else "#9fb8d8" for y in ys]
        bars = ax.bar(ys, [d[y] for y in ys], width=0.75, color=colors)
        for y, bar in zip(ys, bars, strict=True):
            if y in marked:
                bar.set_hatch("///")
                bar.set_facecolor(SERIES[1] if y in top else "#dddddd")
                bar.set_edgecolor(MUTED)
        ax.axhline(0, color=MUTED, linewidth=0.6)
        for y in JUMP_YEARS:
            ax.axvline(y, color=MUTED, linewidth=0.6, linestyle=":", zorder=0)
        ax.axvspan(WIN_FIRST + 0.5, END + 0.5, color="#f4f4f4", zorder=-1)
        label = name + (f"（斜線 = {mark}）" if marked else "")
        ax.set_title(label, fontsize=6.9, color=INK, loc="left")
        ax.yaxis.set_major_formatter(_comma())
        ax.set_xlim(xfirst - 0.6, END + 0.6)
        step = 5 if END - xfirst > 14 else 2
        _year_ticks(ax, range(END - step * ((END - xfirst) // step), END + 1, step))
        _style(ax)
        ax.tick_params(labelsize=6.2, labelbottom=True)
    for ax in flat[len(panels) :]:
        ax.axis("off")
    fig.suptitle(title, fontsize=8.8, color=INK, x=0.01, ha="left")
    _foot(fig, foot, 0.03)
    fig.tight_layout(rect=(0, 0.045 + 0.013 * (foot.count("\n") + 1), 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_damage(
    da_dmg: Mapping[int, float],
    toku: Mapping[int, tuple[str, float]],
    sns_dmg: Mapping[str, Mapping[int, float]],
    path: Path,
) -> None:
    """被害額（億円）。パネルも縦軸も別。"""
    plt = _plt()
    fig, axes = plt.subplots(3, 1, figsize=(7.6, 8.2), sharex=True)
    ax = axes[0]
    _line(ax, {y: v / 1e5 for y, v in da_dmg.items()}, SERIES[0], "詐欺の被害額（表 52）")
    ax.set_title(
        f"(a) 犯罪統計書 表 52「詐欺」の被害額（{min(da_dmg)}–{max(da_dmg)} 年。"
        "被害発生時の時価。1 件当たりの分母は表 3 の D-a 詐欺）",
        fontsize=8.2,
        color=INK,
        loc="left",
    )
    ax = axes[1]
    eff = {y: v / 1e8 for y, (b, v) in toku.items() if b == "effective"}
    grs = {y: v / 1e8 for y, (b, v) in toku.items() if b == "gross"}
    _line(
        ax,
        eff,
        SERIES[1],
        "実質的な被害総額（2010 年から。2010–2012 年はオレオレ詐欺の分だけ実質的）",
    )
    _line(
        ax,
        grs,
        SERIES[1],
        "被害総額（2009 年まで。基準が違う）",
        markerfacecolor="white",
        linestyle=":",
    )
    ax.set_title(
        f"(b) 特殊詐欺の被害総額（令和 7 年までの整理、{min(toku)}–{max(toku)} 年）",
        fontsize=8.2,
        color=INK,
        loc="left",
    )
    ax = axes[2]
    names = {"sns_investment": "SNS 型投資詐欺", "sns_romance": "SNS 型ロマンス詐欺"}
    for i, k in enumerate(SNS):
        _line(
            ax,
            {y: v / 1e8 for y, v in sns_dmg[k].items()},
            SERIES[i * 2 + 2],
            names[k],
            markersize=4,
        )
    ax.set_title(
        f"(c) SNS 型投資・ロマンス詐欺の被害額（{SNS_FIRST}–{END} 年。2023 年のロマンス詐欺は"
        "対象が狭い）",
        fontsize=8.2,
        color=INK,
        loc="left",
    )
    for ax in axes:
        ax.set_ylabel("億円（名目）", fontsize=7.5, color=INK)
        ax.yaxis.set_major_formatter(_comma())
        ax.set_ylim(bottom=0)
        ax.legend(fontsize=6.8, frameon=False, loc="upper left")
        _style(ax)
    axes[2].set_xlim(TOKU_FIRST - 0.5, END + 0.5)
    _year_ticks(axes[2], range(2005, END + 1, 5))
    axes[2].set_xlabel("年", fontsize=7.5, color=INK)
    _foot(
        fig,
        "3 つのパネルは別々の統計で、計上の基準が違う。積み上げず、割り算もしない"
        "（特殊詐欺の被害額は詐欺の被害額の内数とは限らない）。\n"
        "特殊詐欺の「実質的な被害総額」は、だまし取ったキャッシュカード等で "
        "ATM から引き出された額を"
        "加えた額（2010–2012 年はオレオレ詐欺の分だけ）。\n"
        "還付金詐欺は既遂のみの被害総額。名目値で物価の調整はしていない。",
        0.03,
    )
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def _c(v: float | None, spec: str = ",.0f", signed: bool = False) -> str:
    if v is None:
        return "–"
    return format(v, ("+" if signed else "") + spec)


def _oku_yen(v: float | None) -> str:
    return "–" if v is None else f"{v / 1e8:,.1f}"


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    data_dir: Path = args.data_dir
    fig_dir: Path = args.fig_dir
    npa = data_dir / "staged" / "npa"
    offenses = pl.read_parquet(npa / "hanzai_tokei_offenses.parquet")
    fraud_df = pl.read_parquet(npa / "hanzai_tokei_fraud_modus.parquet")
    toku_df = pl.read_parquet(npa / "tokushu_sagi.parquet")
    sns_df = pl.read_parquet(npa / "sns_sagi.parquet")
    dmg_df = pl.read_parquet(npa / "hanzai_tokei_property_damage.parquet")

    # ---- 表 3 の D-a 詐欺と表 6（R6 と同じ年版の選び方・照合）
    nat = offenses.filter(pl.col("unit") == "national")
    cov3 = {e: c for e, c in _coverage(nat).items() if c[1] >= WIN_FIRST}
    picks3 = pick_editions(cov3, R6_YEARS, PRIMARY)
    da, da_label = offense_counts(nat, "D-a", picks3)
    if "詐欺" not in da_label:
        msg = f"D-a label {da_label!r}"
        raise ValueError(msg)
    for y, want in R6_DA.items():
        if da[y] != want:
            msg = f"D-a {y} = {da[y]}（R6 は {want}）"
            raise ValueError(msg)
    picks_m = pick_editions(_coverage(fraud_df), R6_YEARS, PRIMARY)
    fraud, fraud_meta = modus_counts(fraud_df, picks_m)
    for y in R6_YEARS:
        if sum(fraud[c][y] for c in fraud) != da[y]:
            msg = f"{y}: 表 6 の 14 手口の和 ≠ 表 3 の D-a"
            raise ValueError(msg)
    order_f = sorted(fraud_meta, key=lambda c: int(c.split("(")[1].rstrip(")")))
    if len(order_f) != 14:
        msg = f"表 6 の手口の数 {len(order_f)}"
        raise ValueError(msg)

    # ---- 特殊詐欺（r07）
    if set(toku_df["scheme"].unique()) != {"r07"} or set(toku_df["edition"].unique()) != {"2025"}:
        msg = "tokushu_sagi: scheme / edition が r07 / 2025 だけでない"
        raise ValueError(msg)
    labels = dict(toku_df.select("series", "series_label").unique().iter_rows())
    if set(labels) != set(TOKU_ORDER):
        msg = f"tokushu_sagi: series {sorted(labels)}"
        raise ValueError(msg)
    toku = {k: _series_values(toku_df, k, "recognized_cases") for k in TOKU_ORDER}
    if set(toku["total"]) != set(TOKU_YEARS):
        msg = "特殊詐欺の総数の年が 2004–2025 年でない"
        raise ValueError(msg)
    for k in TYPES:
        want_years = set(range(FIRST_YEARS[k], END + 1))
        if set(toku[k]) != want_years:
            msg = f"{k}: 年 {sorted(toku[k])} が注の範囲 {FIRST_YEARS[k]}–{END} と違う"
            raise ValueError(msg)
    for y in TOKU_YEARS:
        tot = sum(toku[k][y] for k in TYPES if y in toku[k])
        if tot != toku["total"][y]:
            msg = f"{y}: 特殊詐欺の総数 {toku['total'][y]} ≠ 手口の和 {tot}"
            raise ValueError(msg)
    added = type_added_years(FIRST_YEARS, moved=MOVED)
    toku[OY] = combine_split(toku["oreore"], toku["yochokin"], SPLIT_YEAR)
    toku[EXCL] = {y: toku["total"][y] - toku["cash_card_theft"][y] for y in toku["cash_card_theft"]}
    dmg_raw = {k: _damage_values(toku_df, k) for k in TOKU_ORDER}
    dmg = {k: pick_basis(v, BASIS_PRIORITY) for k, v in dmg_raw.items()}
    for y in TOKU_YEARS:
        tot = sum(dmg[k][y][1] for k in TYPES if y in dmg[k])
        if tot != dmg["total"][y][1]:
            msg = f"{y}: 特殊詐欺の被害総額 ≠ 手口の和"
            raise ValueError(msg)

    # ---- SNS 型
    if set(sns_df["series"].unique()) != set(SNS):
        msg = "sns_sagi: series"
        raise ValueError(msg)
    sns = {k: _series_values(sns_df, k, "recognized_cases") for k in SNS}
    sns_dmg_raw = {k: _damage_values(sns_df, k) for k in SNS}
    sns_dmg: dict[str, dict[int, float]] = {}
    for k in SNS:
        if set(sns[k]) != set(range(SNS_FIRST, END + 1)):
            msg = f"{k}: years {sorted(sns[k])}"
            raise ValueError(msg)
        if {b for _y, b in sns_dmg_raw[k]} != {"effective"}:
            msg = f"{k}: damage basis"
            raise ValueError(msg)
        sns_dmg[k] = {y: v for (y, _b), v in sns_dmg_raw[k].items()}

    # ---- 表 52 の詐欺の被害額（千円）
    d52 = dmg_df.filter(
        (pl.col("crime_label") == "詐欺") & (pl.col("metric") == "damage_thousand_yen")
    )
    da_dmg = unique_by_year(
        ((int(r["year"]), str(r["edition"]), r["value"]) for r in d52.iter_rows(named=True)),
        DAMAGE_YEARS,
    )
    n_dup52 = d52.height - len(da_dmg)
    ed52 = sorted(d52["edition"].unique().to_list())

    # ---- 出力
    names: dict[str, str] = {k: str(labels[k]) for k in TOKU_ORDER}
    names[OY] = "オレオレ詐欺＋預貯金詐欺（2019 年以前はオレオレ詐欺）"
    names[EXCL] = "特殊詐欺 − キャッシュカード詐欺盗（窃盗を除く）"
    names["total"] = "特殊詐欺（総数）"
    names["sns_investment"] = "SNS 型投資詐欺"
    names["sns_romance"] = "SNS 型ロマンス詐欺"

    print(
        "# R6b 詐欺の認知件数の増加は、特殊詐欺・SNS 型投資・ロマンス詐欺の統計とどう並ぶか"
        "（2026-12-01、事前登録外・探索的・事後追加）"
    )
    print(
        f"hanzai_tokei_offenses {offenses.height} rows, fraud_modus {fraud_df.height} rows, "
        f"tokushu_sagi {toku_df.height} rows, sns_sagi {sns_df.height} rows, "
        f"property_damage {dmg_df.height} rows"
    )
    print("判定語は当てない。割り算（詐欺の増加に占める割合など）はしない。因果は主張しない。")

    print("\n## データの範囲と検算")
    print(
        f"- D-a 詐欺（表 3）: {min(da)}–{max(da)} 年。見出し {da_label!r}。年版 = "
        + "、".join(f"{y}:{e}" for y, e in sorted(picks3.items()))
    )
    print(
        f"- 表 6（14 手口）: {min(R6_YEARS)}–{max(R6_YEARS)} 年。年版 = "
        + "、".join(f"{y}:{e}" for y, e in sorted(picks_m.items()))
    )
    print(f"- 特殊詐欺（r07、2025 年・確定値）: {TOKU_FIRST}–{END} 年、総数と 10 手口")
    print(f"- SNS 型（r08 の資料の 2023–2025 年・確定値）: {SNS_FIRST}–{END} 年")
    print(
        f"- 表 52 の詐欺の被害額: {DAMAGE_YEARS[0]}–{END} 年、年版 {', '.join(ed52)}"
        f"（重複年の行 {n_dup52} 行が一致）"
    )
    print(
        f"- 検算: D-a 詐欺 2019 = {da[BASE]:,.0f}、2025 = {da[END]:,.0f}、差 "
        f"{da[END] - da[BASE]:+,.0f}（R6 と一致）。表 6 の 14 手口の和 = D-a 詐欺（{min(R6_YEARS)}–"
        f"{max(R6_YEARS)} 年の全年）。特殊詐欺の総数 = その年にある手口の和（認知件数・被害総額、"
        f"{TOKU_FIRST}–{END} 年の全年）。表 52 の重複年は全年版で一致"
    )
    print(
        "- 手口が加わって総数の括りが広がった年"
        "（注から、預貯金詐欺は既存の手口から分かれたので除く）: "
        + "・".join(str(y) for y in added)
    )

    # ---- 1. 年次表
    print("\n## 1. 年次の認知件数（件。– = その年の値が無い）")
    yrs = list(TOKU_YEARS)
    print("| 系列 | " + " | ".join(str(y) for y in yrs) + " |")
    print("|---|" + "---|" * len(yrs))
    rows_count: list[tuple[str, Mapping[int, float]]] = [("D-a 詐欺（表 3）", da)]
    rows_count += [(f"表 6 {fraud_meta[c][0]}", fraud[c]) for c in order_f]
    rows_count += [(names[k], toku[k]) for k in (*TOKU_ORDER, OY, EXCL)]
    rows_count += [(names[k], sns[k]) for k in SNS]
    for name, s in rows_count:
        al = align({name: s}, yrs)[name]
        print(f"| {name} | " + " | ".join(_c(v) for v in al) + " |")

    # ---- 2. 2019 → 2025 年の差
    print(f"\n## 2. {BASE} → {END} 年の件数の差（並べるだけで割り算はしない）")
    print(f"| 系列 | {BASE} | {END} | 差 | 注 |")
    print("|---|---|---|---|---|")
    notes2 = {
        "oreore": "2020 年に預貯金詐欺が分かれたので、単独の差は括りが違う（出さない）",
        "yochokin": "2020 年から。2019 年の値は無い（オレオレ詐欺に含まれていた）",
        OY: "括りが 2019 年と同じになる足し方",
        EXCL: "窃盗に当たる手口を除く。恐喝は手口として分かれていないので除けない",
        "total": "罪名は詐欺・窃盗・恐喝にまたがる。D-a 詐欺の内訳ではない",
        "cash_card_theft": "窃盗",
    }
    no_diff = {"oreore", "yochokin"}
    diff2: dict[str, float | None] = {}
    print(
        f"| D-a 詐欺（表 3） | {da[BASE]:,.0f} | {da[END]:,.0f} | "
        f"{da[END] - da[BASE]:+,.0f} | R6 と同じ値 |"
    )
    diff2["D-a"] = da[END] - da[BASE]
    for k in ("total", EXCL, *TYPES, OY):
        s = toku[k]
        d2 = None if k in no_diff else difference(s, BASE, END)
        diff2[k] = d2
        print(
            f"| {names[k]} | {_c(s.get(BASE))} | {_c(s.get(END))} | {_c(d2, signed=True)} | "
            f"{notes2.get(k, '')} |"
        )
    for c in order_f:
        dc = fraud[c][END] - fraud[c][BASE]
        print(
            f"| 表 6 {fraud_meta[c][0]} | {fraud[c][BASE]:,.0f} | {fraud[c][END]:,.0f} | "
            f"{dc:+,.0f} | D-a 詐欺の内訳（表 6 の 14 手口の差の和 = D-a 詐欺の差） |"
        )
    print(f"\n### SNS 型（{SNS_FIRST} → {END} 年。2019 年の値は無い）")
    print(
        f"| 系列 | {SNS_FIRST} | 2024 | {END} | 差 {SNS_FIRST}→2024 | 差 2024→{END} | "
        f"差 {SNS_FIRST}→{END} |"
    )
    print("|---|---|---|---|---|---|---|")
    for k in SNS:
        s = sns[k]
        print(
            f"| {names[k]} | {s[SNS_FIRST]:,.0f} | {s[2024]:,.0f} | {s[END]:,.0f} | "
            f"{s[2024] - s[SNS_FIRST]:+,.0f} | {s[END] - s[2024]:+,.0f} | "
            f"{s[END] - s[SNS_FIRST]:+,.0f} |"
        )
    print(
        "（SNS 型ロマンス詐欺の 2023 年は相手方が外国人又は海外居住者を名乗ったものだけが対象で、"
        "2023 → 2024・2025 年の差はこの範囲の違いを含む）"
    )
    print(
        f"- 2 系列の和: {SNS_FIRST} {sum(sns[k][SNS_FIRST] for k in SNS):,.0f}、2024 "
        f"{sum(sns[k][2024] for k in SNS):,.0f}、{END} {sum(sns[k][END] for k in SNS):,.0f}"
    )
    print(
        f"- 同じ期間の D-a 詐欺: {SNS_FIRST} {da[SNS_FIRST]:,.0f}、2024 {da[2024]:,.0f}、"
        f"{END} {da[END]:,.0f}（差 {SNS_FIRST}→{END} {da[END] - da[SNS_FIRST]:+,.0f}）、"
        f"特殊詐欺: {toku['total'][SNS_FIRST]:,.0f}、{toku['total'][2024]:,.0f}、"
        f"{toku['total'][END]:,.0f}（差 {toku['total'][END] - toku['total'][SNS_FIRST]:+,.0f}）"
    )

    # ---- 3. 前年差
    print("\n## 3. 前年差（件）。全系列・全年")
    print(
        "† = 特殊詐欺の総数で手口が加わった年（値は出すが、最大の年の判定からは除く）。"
        "× = 括りが変わる年（オレオレ詐欺の 2020 年。値を出さない）。"
        "‡ = SNS 型ロマンス詐欺の 2024 年（2023 年は対象が狭い。値は出し、判定にも含める）"
    )
    dyrs = list(range(TOKU_FIRST + 1, END + 1))
    print("| 系列 | " + " | ".join(str(y) for y in dyrs) + " |")
    print("|---|" + "---|" * len(dyrs))

    spec: list[tuple[str, str, Mapping[int, float], tuple[int, ...], tuple[int, ...], str]] = []
    # (key, 表示名, 系列, 値を出さない年, 印を付けて判定から除く年, 群)
    spec.append(("D-a", "D-a 詐欺（表 3）", da, (), (), "D-a"))
    for c in order_f:
        spec.append((c, f"表 6 {fraud_meta[c][0]}", fraud[c], (), (), "表 6"))
    spec.append(("total", names["total"], toku["total"], (), added, "特殊詐欺"))
    spec.append((EXCL, names[EXCL], toku[EXCL], (), (), "特殊詐欺"))
    for k in TYPES:
        spec.append((k, names[k], toku[k], (SPLIT_YEAR,) if k == "oreore" else (), (), "特殊詐欺"))
    spec.append((OY, names[OY], toku[OY], (), (), "特殊詐欺"))
    for k in SNS:
        spec.append((k, names[k], sns[k], (), (), "SNS 型"))
    diffs: dict[str, dict[int, float]] = {}
    for key, name, s, hide, flag, _g in spec:
        d_all = yoy(s)
        diffs[key] = yoy(s, breaks=hide)
        cells = []
        for y in dyrs:
            if y in hide and y in d_all:
                cells.append("×")
            elif y in diffs[key]:
                mark = "†" if y in flag else ("‡" if key == "sns_romance" and y == 2024 else "")
                cells.append(f"{diffs[key][y]:+,.0f}{mark}")
            else:
                cells.append("–")
        print(f"| {name} | " + " | ".join(cells) + " |")

    print("\n### 前年差の絶対値が最大の年（同点は全部）")
    print(
        f"窓 = 2012–2025 年（前年差 Δ2013〜Δ2025）、全期間 = 系列のある全年（特殊詐欺は Δ2005〜）。"
        f"{'・'.join(f'{y} 年 = {t}' for y, t in JUMP_YEARS.items())}"
    )
    print(
        "| 群 | 系列 | 前年差のある年 | 最大の年（窓） | その前年差 | 最大の年（全期間） "
        "| その前年差 | 2020 年か | 2024 年か | 印の年を含めた場合（窓 / 全期間） |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    win = range(WIN_FIRST + 1, END + 1)
    hits: dict[str, tuple[tuple[int, ...], tuple[int, ...]]] = {}
    for key, name, _s, _hide, flag, grp in spec:
        dk = diffs[key]
        mw = max_abs_years(dk, years=win, exclude=flag)
        mf = max_abs_years(dk, exclude=flag)
        hits[key] = (mw, mf)
        incl = ""
        if flag:
            iw, ifl = max_abs_years(dk, years=win), max_abs_years(dk)
            incl = f"{'・'.join(map(str, iw))} / {'・'.join(map(str, ifl))}"
        yrs_d = sorted(y for y in dk if y not in flag)
        rng = f"{yrs_d[0]}–{yrs_d[-1]}（{len(yrs_d)}）" if yrs_d else "–"
        print(
            f"| {grp} | {name} | {rng} | {'・'.join(map(str, mw)) or '–'} | "
            f"{'・'.join(f'{dk[y]:+,.0f}' for y in mw) or '–'} | "
            f"{'・'.join(map(str, mf)) or '–'} | "
            f"{'・'.join(f'{dk[y]:+,.0f}' for y in mf) or '–'} | "
            f"{'一致' if 2020 in mw else 'しない'} | {'一致' if 2024 in mw else 'しない'} | "
            f"{incl} |"
        )
    print("（「一致」= その年が窓の中で前年差の絶対値が最大の年。判定ではなく事実の記録）")
    print("\n点検の対象（設計書の 3 (i): 特殊詐欺の手口・SNS 型）の要約")
    for y in JUMP_YEARS:
        hit = [n for k, n, _s, _h, _f, g in spec if g in ("特殊詐欺", "SNS 型") and y in hits[k][0]]
        miss = [
            n for k, n, _s, _h, _f, g in spec if g in ("特殊詐欺", "SNS 型") and y not in hits[k][0]
        ]
        print(f"- {y} 年が最大（窓）: {len(hit)} 系列: {'、'.join(hit) or 'なし'}")
        print(f"  当たらない: {len(miss)} 系列: {'、'.join(miss)}")
    for y in JUMP_YEARS:
        hitf = [
            n for k, n, _s, _h, _f, g in spec if g in ("特殊詐欺", "SNS 型") and y in hits[k][1]
        ]
        print(f"- {y} 年が最大（全期間）: {len(hitf)} 系列: {'、'.join(hitf) or 'なし'}")
    print(
        f"- 預貯金詐欺は {SPLIT_YEAR} 年が最初の年で、{SPLIT_YEAR} 年の前年差は無い"
        "（2019 年の値は無く、0 で補わない）。"
        "オレオレ詐欺の 2020 年の前年差は括りが違うので出さない"
    )
    for k in SNS:
        dk = diffs[k]
        print(
            f"- {names[k]} の前年差は {len(dk)} 個だけ（"
            + "、".join(f"{y} {v:+,.0f}" for y, v in sorted(dk.items()))
            + "）。「全期間で最大」は 2 つの値の比較"
        )
    print(
        "- SNS 型ロマンス詐欺の 2024 年の前年差は 2023 年の対象範囲の違いを含む。"
        f"これを除くと前年差は {END} 年の 1 つだけで、最大の年は決まらない"
    )
    hit24_alt = [
        n
        for k, n, _s, _h, _f, g in spec
        if g in ("特殊詐欺", "SNS 型") and k != "sns_romance" and 2024 in hits[k][0]
    ]
    print(
        "- 2024 年が最大（窓、SNS 型ロマンス詐欺の 2024 年の前年差を除いた場合）: "
        f"{len(hit24_alt)} 系列: {'、'.join(hit24_alt) or 'なし'}"
    )
    print(
        "- 点検の 15 系列は重なる系列を含む（総数と総数 − キャッシュカード詐欺盗、"
        "オレオレ詐欺とオレオレ詐欺＋預貯金詐欺）。系列の数は独立した系列の数ではない"
    )

    # ---- 4. 被害額
    print("\n## 4. 被害額（億円、名目。割り算はしない）")
    print(
        "基準: 表 52 = 被害発生時の時価（千円 → 億円）。特殊詐欺・SNS 型 = 年ごとに使った基準を"
        "括弧で示す（eff = 実質的な被害総額、gross = 実質的な被害総額の集計前の被害総額、"
        "done = 既遂のみ）"
    )
    print(
        "特殊詐欺の総数の eff は 2010–2012 年はオレオレ詐欺の分だけが実質的（注 2）で、"
        "架空料金請求詐欺など 6 手口の eff は 2013 年から。還付金詐欺は全年が既遂のみ。"
        "総数は年ごとに手口の基準の混ざり方が違う"
    )
    abbr = {"effective": "eff", "gross": "gross", "completed_only": "done"}
    print("| 系列 | " + " | ".join(str(y) for y in yrs) + " |")
    print("|---|" + "---|" * len(yrs))
    print(
        "| 詐欺の被害額（表 52） | "
        + " | ".join(f"{da_dmg[y] / 1e5:,.1f}" if y in da_dmg else "–" for y in yrs)
        + " |"
    )
    excl_dmg = {
        y: dmg["total"][y][1] - dmg["cash_card_theft"][y][1]
        for y in dmg["cash_card_theft"]
        if dmg["total"][y][0] == "effective" and dmg["cash_card_theft"][y][0] == "effective"
    }
    for k in TOKU_ORDER:
        cells = []
        for y in yrs:
            if y in dmg[k]:
                b, v = dmg[k][y]
                cells.append(f"{v / 1e8:,.1f}（{abbr[b]}）")
            else:
                cells.append("–")
        print(f"| {names[k]} | " + " | ".join(cells) + " |")
    print(f"| {names[EXCL]}（eff） | " + " | ".join(_oku_yen(excl_dmg.get(y)) for y in yrs) + " |")
    for k in SNS:
        print(
            f"| {names[k]}（eff） | " + " | ".join(_oku_yen(sns_dmg[k].get(y)) for y in yrs) + " |"
        )
    print(f"\n### 被害額の {BASE} → {END} 年の差（億円。SNS 型は {SNS_FIRST} → {END} 年）")
    print(
        f"| 系列 | {BASE} | {SNS_FIRST} | 2024 | {END} | 差 {BASE}→{END} | 差 {SNS_FIRST}→{END} "
        "| 基準 |"
    )
    print("|---|---|---|---|---|---|---|---|")
    print(
        f"| 詐欺の被害額（表 52） | {da_dmg[BASE] / 1e5:,.1f} | {da_dmg[SNS_FIRST] / 1e5:,.1f} | "
        f"{da_dmg[2024] / 1e5:,.1f} | {da_dmg[END] / 1e5:,.1f} | "
        f"{(da_dmg[END] - da_dmg[BASE]) / 1e5:+,.1f} | "
        f"{(da_dmg[END] - da_dmg[SNS_FIRST]) / 1e5:+,.1f} | 被害発生時の時価 |"
    )
    for k in ("total", "cash_card_theft"):
        b0, v0 = dmg[k][BASE]
        b1, v1 = dmg[k][END]
        if b0 != b1:
            msg = f"{k}: damage basis differs between {BASE} and {END}"
            raise ValueError(msg)
        print(
            f"| {names[k]} | {v0 / 1e8:,.1f} | {dmg[k][SNS_FIRST][1] / 1e8:,.1f} | "
            f"{dmg[k][2024][1] / 1e8:,.1f} | {v1 / 1e8:,.1f} | {(v1 - v0) / 1e8:+,.1f} | "
            f"{(v1 - dmg[k][SNS_FIRST][1]) / 1e8:+,.1f} | {BASIS_LABEL[b0]} |"
        )
    print(
        f"| {names[EXCL]} | {excl_dmg[BASE] / 1e8:,.1f} | {excl_dmg[SNS_FIRST] / 1e8:,.1f} | "
        f"{excl_dmg[2024] / 1e8:,.1f} | {excl_dmg[END] / 1e8:,.1f} | "
        f"{(excl_dmg[END] - excl_dmg[BASE]) / 1e8:+,.1f} | "
        f"{(excl_dmg[END] - excl_dmg[SNS_FIRST]) / 1e8:+,.1f} | 実質的な被害総額 |"
    )
    for k in SNS:
        s = sns_dmg[k]
        print(
            f"| {names[k]} | – | {s[SNS_FIRST] / 1e8:,.1f} | {s[2024] / 1e8:,.1f} | "
            f"{s[END] / 1e8:,.1f} | – | {(s[END] - s[SNS_FIRST]) / 1e8:+,.1f} | 実質的な被害総額 |"
        )
    print("- 被害額の前年差（億円）")
    print("| 系列 | " + " | ".join(str(y) for y in dyrs) + " |")
    print("|---|" + "---|" * len(dyrs))
    da_dmg_d = yoy(da_dmg)
    print(
        "| 詐欺の被害額（表 52） | "
        + " | ".join(f"{da_dmg_d[y] / 1e5:+,.1f}" if y in da_dmg_d else "–" for y in dyrs)
        + " |"
    )
    tot_eff = {y: v for y, (b, v) in dmg["total"].items()}
    tot_basis = {y: b for y, (b, _v) in dmg["total"].items()}
    td = yoy(tot_eff)
    print(
        "| 特殊詐欺（総数） | "
        + " | ".join(
            (
                f"{td[y] / 1e8:+,.1f}"
                + ("（基準が変わる）" if tot_basis[y] != tot_basis[y - 1] else "")
            )
            if y in td
            else "–"
            for y in dyrs
        )
        + " |"
    )
    for k in SNS:
        sd = yoy(sns_dmg[k])
        print(
            f"| {names[k]} | "
            + " | ".join(f"{sd[y] / 1e8:+,.1f}" if y in sd else "–" for y in dyrs)
            + " |"
        )

    # ---- 図
    fig_counts(da, toku["total"], toku[EXCL], sns, added, fig_dir / "r6b_counts.png")
    type_notes = {
        "oreore": "2020 年から預貯金詐欺が分かれた（線を切った）",
        "yochokin": "2020 年から（それまでオレオレ詐欺に含まれていた）",
        "kanpukin": "2006 年から",
        "kinyu_shohin": "2010 年から（2010 年は 2 月からの値）",
        "gamble": "2010 年から（2010 年は 2 月からの値）",
        "kosai_assen": "2010 年から（2010 年は 2 月からの値）",
        "other": "2010 年から（2010 年は 2 月からの値）",
        "cash_card_theft": "2018 年から。罪名は窃盗",
    }
    type_panels: list[tuple[str, Mapping[int, float], str, int | None]] = [
        (
            str(labels[k]),
            toku[k],
            type_notes.get(k, ""),
            SPLIT_YEAR if k == "oreore" else None,
        )
        for k in TYPES
    ]
    type_panels.append(("オレオレ詐欺＋預貯金詐欺", toku[OY], "2019 年以前はオレオレ詐欺", None))
    fig_types(type_panels, fig_dir / "r6b_tokushu_types.png")
    marks = {"total": "手口が加わった年。判定から除く", "sns_romance": "2023 年は対象が狭い"}
    t6_panels = [
        (name, diffs[key], hits[key][0], (), "") for key, name, _s, _h, _f, g in spec if g == "表 6"
    ]
    fig_yoy(
        t6_panels,
        "犯罪統計書 表 6 の詐欺の 14 手口の前年差（件、全国、Δ2013〜Δ2025。縦軸は図ごとに違う）",
        WIN_FIRST + 1,
        "全 14 手口を表の番号順に描いた（選んでいない）。濃い棒 = 前年差の絶対値が最大の年。"
        "点線 = 点検の年 2020・2024。\n"
        "表 6 の手口は D-a 詐欺の内訳で、特殊詐欺・SNS 型の手口の区分とは別の定義（対応づけない）。"
        "特殊詐欺・SNS 型は別の図（r6b_yoy_tokushu_sns.png）。\n"
        "認知件数は発生件数ではなく、届出・受理・広報で動く。",
        fig_dir / "r6b_yoy_table6.png",
    )
    ts_panels = [
        (
            name.replace("（2019", "\n（2019"),
            diffs[key],
            hits[key][0],
            tuple(added) if key == "total" else ((2024,) if key == "sns_romance" else ()),
            marks.get(key, ""),
        )
        for key, name, _s, _h, _f, g in spec
        if g in ("特殊詐欺", "SNS 型") and key != "oreore"
    ]
    fig_yoy(
        ts_panels,
        "特殊詐欺（令和 7 年までの整理）と SNS 型の前年差"
        "（件、全国、Δ2005〜Δ2025。縦軸は図ごとに違う）",
        TOKU_FIRST + 1,
        "点検した 15 系列のうち、括りが 2020 年に変わるオレオレ詐欺単独を除く 14 系列を全部、"
        "表の順に描いた（前年差は report の表にある）。\n"
        "濃い棒 = 窓（灰色の地、Δ2013〜Δ2025）で絶対値が最大の年。"
        "点線 = 2020・2024 年。\n"
        "特殊詐欺は罪名が詐欺・窃盗・恐喝にまたがり D-a 詐欺の内訳ではない。"
        "\nSNS 型は特殊詐欺とは別の括りで、"
        "前年差は 2 つだけ。総数と総数 − キャッシュカード詐欺盗、"
        "オレオレ詐欺＋預貯金詐欺と預貯金詐欺は重なる系列。\n表 6 の手口とは対応づけない"
        "（表 6 は別の図 r6b_yoy_table6.png）。",
        fig_dir / "r6b_yoy_tokushu_sns.png",
    )
    fig_damage(da_dmg, dmg["total"], sns_dmg, fig_dir / "r6b_damage.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r6b_*.png"))))


if __name__ == "__main__":
    main()
