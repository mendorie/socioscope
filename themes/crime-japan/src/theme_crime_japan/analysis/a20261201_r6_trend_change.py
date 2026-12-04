"""R6: 2019 年の水準に戻った・上回ったのは、どの罪種・手口か
（事前登録外・探索的・事後追加、記述のみ）。

仕様: design/themes/crime-japan.md の「追加の問い R6」（2026-12-01）。
表 3 の罪種の 2019・2021・2025 年の値は仕様を書く前に見ている（設計書に記録）。
表 5・6 の値は仕様の後に初めて見た。判定語は当てない。

  対象の系列: 表 3 の包括罪種 A〜F と、2019 年の認知件数が 1,000 件以上の細目。
             表 5 の小計 3 と、2019 年に 1,000 件以上の内訳。
             表 6 の 2019 年に 1,000 件以上の内訳。新設 2 罪種は別掲。
  指標: 認知件数 ÷ 総人口（人口推計、10 月 1 日）× 100,000。
  1. 寄与: 2019 → 2025 年（と 2021 → 2025 年）の件数の差、人口当たりの差、
     刑法犯総数の人口当たりの差に占める割合。足すと刑法犯総数の差になる分け方は
     A〜D・E（新設 2 罪種を除く）・新設 2 罪種・F の 7 つ。細目は別の表。
  2. 2019 年比 = 人口当たり 2025 ÷ 2019。上回る（≥ 1.10）／
     同じ水準（0.90 以上 1.10 未満）／下回る（< 0.90）。
  3. 延長値との比 = 2025 年の実績 ÷ 2016〜2019 年の log(人口当たり) を
     年に回帰した直線の 2025 年の値。感度として窓 2012〜2019 年。
  4. 2021 ÷ 2019 と 2025 ÷ 2021。落ち込み（< 0.90）× 2025 年の区分の 2 × 2。

仕様に無く、ここで決めた読み方（report に記載）:
  - 「細目」= 表 3 のシート名にハイフンのある罪種（A〜F の下位）。
    重要犯罪・重要窃盗犯は A〜F の下位ではないので入れない。
  - 2012〜2015 年は、その年を含む年版のうち最も新しいもの
    （表 3: 令和 3〜6 年版、表 5・6: 平成 30 年版）。
  - (a) = 落ち込み（2021/2019 < 0.90）かつ 2025/2019 ≥ 0.90、
    (b) = 落ち込まず（≥ 0.90）かつ 2025/2019 ≥ 1.10、
    (d) = 延長値との比 > 1 かつ 2025/2019 < 1.10。(c) は罪種の定義で決まる。
  - 年は 2012〜2025 年（窓 2012〜2019 年と指数の図に要る範囲）。
    表 5・6 の 2009〜2011 年は使わない。
  - 閾値未満で除いた系列は、件数と差だけを参考に出す（比・区分・型は出さない）。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と data/staged/npa/ の
hanzai_tokei_offenses・hanzai_tokei_theft_modus・hanzai_tokei_fraud_modus。
乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261201_r6_trend_change \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（pick_editions, same_offense, contributions, level_label,
loglinear_extension, drop_return_group, pattern_types, parent_code,
excluded_below_threshold）は tests/test_analysis_r6.py で検証する。
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from theme_crime_japan.analysis.a20261129_r1_trend import (
    INK,
    MUTED,
    SERIES,
    _plt,
    _style,
    national_recognized,
    per_100k,
    population_total,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

FIRST, BASE, LOW, END = 2012, 2019, 2021, 2025
YEARS = tuple(range(FIRST, END + 1))
WINDOW = tuple(range(2016, BASE + 1))
WINDOW_ALT = tuple(range(FIRST, BASE + 1))
THRESHOLD = 1000
UPPER, LOWER = 1.10, 0.90
PRIMARY = "R07"
NEW_YEAR = 2023

TOTAL = "刑法犯総数"
TOP_CODES = ("A", "B", "C", "D", "E", "F")
# 2023 年に新設され、刑法犯総数に入った罪種（2019 年の値が無い）。E-c は E の、E-b-4 は E-b の下位。
NEW_CODES: dict[str, str] = {"E-c": r"性的姿態撮影等処罰法", "E-b-4": r"面会要求等"}
NEW_KEY = "新設 2 罪種"
E_EXCL = "E（新設 2 罪種を除く）"
# 性犯罪 2 罪種（2017・2023 年の改正で構成要件が広がった）と、それを含む上位の罪種
SEX_CODES = ("A-d", "E-b-1")
CONTAINS_SEX = {"A": "A-d", "E": "E-b-1", "E-b": "E-b-1"}
CONTAINS_NEW = {"E": "E-c・E-b-4", "E-b": "E-b-4"}

# 年版の見出しの罪名の変更（同じコードで同じ罪種とみなす表記の違い）。これ以外の違いは止める。
RENAMES: tuple[tuple[str, str], ...] = (
    ("強姦", "不同意性交等"),
    ("強制性交等", "不同意性交等"),
    ("強制わいせつ", "不同意わいせつ"),
    ("ニ関スル", "に関する"),
)

SOURCE_TEXT = (
    "警察庁「犯罪統計書」表 3・5・6（出典：警察庁ウェブサイト）、総務省統計局「人口推計」（e-Stat"
    "）を加工して作成"
)

# 判定ではなく区分のラベルだが、境界が浮動小数の丸めで動かないようにこの桁で丸める（R1 と同じ）
_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def pick_editions(
    coverage: Mapping[str, tuple[int, int]], years: Iterable[int], primary: str
) -> dict[int, str]:
    """年 → 使う年版。主の年版が含む年は主の年版、それ以外はその年を含む年版のうち
    最も新しい（終わりの年が最大の）もの。どの年版にも無い年、主の年版が無いときは ValueError。"""
    if primary not in coverage:
        msg = f"primary edition {primary!r} not in coverage"
        raise ValueError(msg)
    out: dict[int, str] = {}
    for y in years:
        lo, hi = coverage[primary]
        if lo <= y <= hi:
            out[y] = primary
            continue
        cands = [e for e, (a, b) in coverage.items() if a <= y <= b]
        if not cands:
            msg = f"{y}: no edition covers this year"
            raise ValueError(msg)
        out[y] = max(cands, key=lambda e: (coverage[e][1], e))
    return out


def _normalize_label(label: str) -> tuple[str, str]:
    code, _, name = label.strip().partition(" ")
    for old, new in RENAMES:
        name = name.replace(old, new)
    return code, name.strip()


def same_offense(label: str, reference: str) -> bool:
    """2 つの年版の見出し（「コード 罪名」）が同じ罪種か。違いは RENAMES の表記の変更だけを許す。"""
    return _normalize_label(label) == _normalize_label(reference)


def contributions(
    start: Mapping[str, float],
    end: Mapping[str, float],
    total_start: float,
    total_end: float,
) -> dict[str, tuple[float, float]]:
    """分け方の各系列の (差, 総数の差に占める割合)。系列の和が総数と合わない（どちらの年でも）、
    系列が欠けると ValueError。総数の差が 0 なら割合は nan。"""
    missing = sorted(set(start) ^ set(end))
    if missing:
        msg = f"series missing in one of the years: {missing}"
        raise ValueError(msg)
    for name, parts, total in (("start", start, total_start), ("end", end, total_end)):
        s = math.fsum(parts.values())
        if not math.isclose(s, total, rel_tol=1e-12, abs_tol=1e-9):
            msg = f"{name}: parts ({s}) do not add up to the total ({total})"
            raise ValueError(msg)
    d_total = total_end - total_start
    return {
        k: (end[k] - start[k], (end[k] - start[k]) / d_total if d_total else math.nan)
        for k in start
    }


def level_label(r: float) -> str:
    """2019 年比の区分（設計書 R6 の 2.）。記述のラベルで、仮説の判定ではない。"""
    if math.isnan(r):
        return "–"
    r = round(r, _DIGITS)
    if r >= UPPER:
        return "上回る"
    if r >= LOWER:
        return "同じ水準"
    return "下回る"


def loglinear_extension(series: Mapping[int, float], window: Iterable[int], target: int) -> float:
    """窓の年の log(値) を年に最小二乗で当てた直線を target 年まで延ばした値（exp に戻す）。
    窓が 2 年未満、窓の年の欠け、0 以下の値で ValueError。"""
    ys = list(window)
    if len(ys) < 2:
        msg = f"window needs at least 2 years, got {ys}"
        raise ValueError(msg)
    missing = [y for y in ys if y not in series]
    if missing:
        msg = f"window years missing: {missing}"
        raise ValueError(msg)
    vals = [series[y] for y in ys]
    if any(v <= 0 for v in vals):
        msg = "values in the window must be positive"
        raise ValueError(msg)
    x = np.asarray(ys, dtype=float)
    c = float(x.mean())
    slope, intercept = np.polyfit(x - c, np.log(np.asarray(vals, dtype=float)), 1)
    return float(math.exp(intercept + slope * (target - c)))


def drop_return_group(drop: float, level: float) -> str:
    """設計書 R6 の 4.: drop = 2021/2019、level = 2025/2019（人口当たり）。2 × 2 の区分。"""
    dropped = round(drop, _DIGITS) < LOWER
    above = round(level, _DIGITS) >= UPPER
    if dropped:
        return "落ち込み・上回る" if above else "落ち込み・2019 年の水準以下"
    return "落ち込まず・上回る" if above else "落ち込まず・2019 年の水準以下"


def pattern_types(drop: float, level: float, vs_extension: float) -> tuple[str, ...]:
    """仮説の候補 (a)(b)(d) のどの型に当たるか（(c) は罪種の定義で決まるので値では決めない）。
    (a) drop < 0.90 かつ level ≥ 0.90、(b) drop ≥ 0.90 かつ level ≥ 1.10、
    (d) vs_extension > 1 かつ level < 1.10。型に当たることは説明が正しいことを意味しない。"""
    d, lv, ex = (round(v, _DIGITS) for v in (drop, level, vs_extension))
    out: list[str] = []
    if d < LOWER and lv >= LOWER:
        out.append("a")
    if d >= LOWER and lv >= UPPER:
        out.append("b")
    if ex > 1.0 and lv < UPPER:
        out.append("d")
    return tuple(out)


def parent_code(code: str) -> str | None:
    """表 3・5 のコードの親（`A-b-1` → `A-b`、`C-a-(1)` → `C-a`、`F-4` → `F`、`A` → None）。"""
    if "-" not in code:
        return None
    return code.rsplit("-", 1)[0]


def excluded_below_threshold(values: Mapping[str, int | None], threshold: int) -> tuple[int, int]:
    """閾値未満で除いた系列の (数, 件数の和)。
    和は、親も除かれた系列を足さない（親子の二重計上を避ける）。
    値が None（その年に無い罪種）は数えない。"""
    excluded = {c for c, v in values.items() if v is not None and v < threshold}
    total = 0
    for c in excluded:
        p = parent_code(c)
        if p is None or p not in excluded:
            total += int(values[c] or 0)
    return len(excluded), total


# ---- data ----------------------------------------------------------------------------------------


@dataclass
class Series:
    key: str
    label: str
    table: str  # 表 3 包括 / 表 3 細目 / 表 5 小計 / 表 5 内訳 / 表 6 内訳 / 参考
    counts: dict[int, float]
    note: str = ""
    rate: dict[int, float] = field(default_factory=dict)


def _coverage(df: pl.DataFrame) -> dict[str, tuple[int, int]]:
    g = df.group_by("edition").agg(
        pl.col("year").min().alias("lo"), pl.col("year").max().alias("hi")
    )
    return {str(r["edition"]): (int(r["lo"]), int(r["hi"])) for r in g.iter_rows(named=True)}


def offense_counts(
    nat: pl.DataFrame, code: str, picks: Mapping[int, str], allow_null_before: int | None = None
) -> tuple[dict[int, float], str]:
    """表 3 の 1 罪種の認知件数 {year: 件数} と主の年版の見出し。
    全年版の重複年の値と見出しを照合して止まる。
    allow_null_before: この年より前は値が無くてよい（新設罪種。その年は系列に入れない）。"""
    sub = nat.filter(pl.col("crime_code") == code)
    ref_rows = sub.filter(pl.col("edition") == PRIMARY)
    if ref_rows.height == 0:
        msg = f"{code}: not in {PRIMARY}"
        raise ValueError(msg)
    ref = str(ref_rows["crime_label"][0])
    out: dict[int, float] = {}
    for y in YEARS:
        rows = sub.filter(pl.col("year") == y)
        vals = set()
        for r in rows.iter_rows(named=True):
            if not same_offense(str(r["crime_label"]), ref):
                msg = f"{code} {y} {r['edition']}: label {r['crime_label']!r} ≠ {ref!r}"
                raise ValueError(msg)
            vals.add(r["recognized_cases"])
        chosen = rows.filter(pl.col("edition") == picks[y])
        if len(vals) > 1:
            msg = f"{code} {y}: editions disagree {sorted(map(str, vals))}"
            raise ValueError(msg)
        v = chosen["recognized_cases"][0] if chosen.height else None
        if v is None:
            if allow_null_before is not None and y < allow_null_before:
                continue
            msg = f"{code} {y}: no value in edition {picks[y]}"
            raise ValueError(msg)
        if allow_null_before is not None and y < allow_null_before:
            msg = f"{code} {y}: new offense has a value before {allow_null_before}"
            raise ValueError(msg)
        out[y] = float(v)
    return out, ref


def modus_counts(
    df: pl.DataFrame, picks: Mapping[int, str]
) -> tuple[dict[str, dict[int, float]], dict[str, tuple[str, str]]]:
    """表 5・6 の手口ごとの {year: 件数} と {code: (label, level)}。
    2 年版で手口のコード・名称・階層が同じこと、重複年の 3 指標が一致することを確かめて止まる。"""
    sets = {
        e: set(
            df.filter(pl.col("edition") == e)
            .select("modus_code", "modus_label", "level")
            .unique()
            .iter_rows()
        )
        for e in df["edition"].unique().sort().to_list()
    }
    first = next(iter(sets.values()))
    if any(s != first for s in sets.values()):
        msg = "modus: codes / labels / levels differ between editions"
        raise ValueError(msg)
    dup = df.group_by("modus_code", "year").agg(
        pl.col("recognized_cases").n_unique().alias("a"),
        pl.col("cleared_cases").n_unique().alias("b"),
        pl.col("arrested_persons").n_unique().alias("c"),
    )
    bad = dup.filter((pl.col("a") > 1) | (pl.col("b") > 1) | (pl.col("c") > 1))
    if bad.height:
        msg = f"modus: overlapping years disagree between editions: {bad.head(5).to_dicts()}"
        raise ValueError(msg)
    meta = {str(c): (str(lab), str(lv)) for c, lab, lv in sorted(first)}
    out: dict[str, dict[int, float]] = {c: {} for c in meta}
    for y in YEARS:
        rows = df.filter((pl.col("year") == y) & (pl.col("edition") == picks[y]))
        got = {str(r["modus_code"]): r["recognized_cases"] for r in rows.iter_rows(named=True)}
        if set(got) != set(meta) or any(v is None for v in got.values()):
            msg = f"modus {y}: codes missing or NULL in edition {picks[y]}"
            raise ValueError(msg)
        for c, v in got.items():
            out[c][y] = float(v)
    return out, meta


# ---- figures -------------------------------------------------------------------------------------


def _short(label: str) -> str:
    """表の見出し → 図の短い名前（コードを残す）。"""
    s = re.sub(r"（[^）]*）", "", label)
    return s.replace("罪", "") if s.endswith("罪") else s


def fig_contrib(
    part_rows: Sequence[tuple[str, float, float]],
    detail_rows: Sequence[tuple[str, float]],
    total: tuple[float, float],
    path: Path,
) -> None:
    """上段: 分け方 7 つの 2019 → 2025・2021 → 2025 年の件数の差。
    下段: 細目・手口（件数の差の絶対値の上位）。"""
    plt = _plt()
    fig, axes = plt.subplots(
        2,
        1,
        figsize=(7.6, 9.0),
        gridspec_kw={"height_ratios": [len(part_rows) + 1.5, len(detail_rows)]},
    )
    ax = axes[0]
    names = [r[0] for r in part_rows]
    ypos = np.arange(len(names))
    ax.barh(
        ypos - 0.2, [r[1] for r in part_rows], height=0.38, color=SERIES[0], label="2019 → 2025 年"
    )
    ax.barh(
        ypos + 0.2, [r[2] for r in part_rows], height=0.38, color=SERIES[3], label="2021 → 2025 年"
    )
    for i, r in enumerate(part_rows):
        ax.annotate(
            f"{r[1]:+,.0f}",
            (r[1], i - 0.2),
            xytext=(3 if r[1] >= 0 else -3, 0),
            textcoords="offset points",
            fontsize=6.5,
            color=INK,
            va="center",
            ha="left" if r[1] >= 0 else "right",
        )
    ax.set_yticks(ypos, names, fontsize=7.5)
    ax.invert_yaxis()
    ax.axvline(0, color=MUTED, linewidth=0.8)
    ax.set_title(
        "刑法犯 認知件数の差の内訳（全国。足すと刑法犯総数の差）\n"
        f"2019 → 2025 年 {total[0]:+,.0f} 件、2021 → 2025 年 {total[1]:+,.0f} 件",
        fontsize=8.5,
        color=INK,
        loc="left",
    )
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    ax.set_xlabel("件数の差（件）", fontsize=8, color=INK)
    _style(ax)
    ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
    lo, hi = ax.get_xlim()
    ax.set_xlim(lo * 1.6, hi)
    ax.xaxis.set_major_formatter(_comma())
    ax = axes[1]
    names = [r[0] for r in detail_rows]
    vals = [r[1] for r in detail_rows]
    ypos = np.arange(len(names))
    ax.barh(ypos, vals, height=0.6, color=[SERIES[1] if v >= 0 else SERIES[2] for v in vals])
    for i, v in enumerate(vals):
        ax.annotate(
            f"{v:+,.0f}",
            (v, i),
            xytext=(3 if v >= 0 else -3, 0),
            textcoords="offset points",
            fontsize=6.5,
            color=INK,
            va="center",
            ha="left" if v >= 0 else "right",
        )
    ax.set_yticks(ypos, names, fontsize=7)
    ax.invert_yaxis()
    ax.axvline(0, color=MUTED, linewidth=0.8)
    ax.set_title(
        f"細目・手口ごとの 2019 → 2025 年の件数の差（絶対値の大きい {len(detail_rows)} 系列）\n"
        "親子が重なるので足さない。「閾値未満」は 2019 年 1,000 件未満で区分の対象外の系列（参考）",
        fontsize=8.5,
        color=INK,
        loc="left",
    )
    ax.set_xlabel("件数の差（件）", fontsize=8, color=INK)
    _style(ax)
    ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
    lo, hi = ax.get_xlim()
    ax.set_xlim(lo * 1.3, hi * 1.15)
    ax.xaxis.set_major_formatter(_comma())
    fig.text(
        0.01,
        0.035,
        "上段: E は新設 2 罪種（性的姿態撮影等処罰法・面会要求等、2023 年から計上）を除き、新設 2"
        " 罪種を別の行にした。\n"
        "A・E は性犯罪 2 罪種を含む（2017・2023 年の改正で構成要件が広がった）。"
        "下段: 表 3 の細目・表 5・6 の手口（2019 年 1,000 件以上）、新設 2 罪種、\n"
        "閾値未満の系列から。認知件数は届出・受理で動き、発生件数ではない。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _index_axis(ax: Any, series: Sequence[tuple[str, Mapping[int, float]]], title: str) -> None:
    for i, (name, s) in enumerate(series):
        xs = [y for y in YEARS if y in s]
        ax.plot(
            xs,
            [s[x] / s[BASE] * 100 for x in xs],
            color=SERIES[i % len(SERIES)],
            linewidth=1.6,
            marker="o",
            markersize=2.2,
            label=name,
        )
    ax.set_yscale("log")
    ax.axhline(100, color=MUTED, linewidth=0.7)
    for v in (UPPER * 100, LOWER * 100):
        ax.axhline(v, color=MUTED, linewidth=0.5, linestyle=":")
    ax.axvspan(2019.5, 2021.5, color="#f1f1f1", zorder=0)
    for yr in (2017, 2023):
        ax.axvline(yr, color="#b04040", linewidth=0.6, linestyle="--")
    from matplotlib.ticker import FixedLocator, NullLocator

    ax.yaxis.set_major_locator(FixedLocator([25, 50, 75, 100, 150, 200, 300, 400]))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(_plain())
    ax.set_xlim(FIRST - 0.5, END + 0.5)
    ax.set_title(title, fontsize=9, color=INK, loc="left")
    ax.set_ylabel("2019 年 = 100（人口 10 万人当たり、対数軸）", fontsize=7.5, color=INK)
    ax.legend(fontsize=6.5, frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    _style(ax)


def _plain() -> Any:
    from matplotlib.ticker import FuncFormatter

    return FuncFormatter(lambda v, _pos: f"{v:g}")


def _comma() -> Any:
    from matplotlib.ticker import FuncFormatter

    return FuncFormatter(lambda v, _pos: f"{v:,.0f}")


def fig_index(
    top: Sequence[tuple[str, Mapping[int, float]]],
    bottom: Sequence[tuple[str, Mapping[int, float]]],
    bottom_rule: str,
    path: Path,
) -> None:
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(8.4, 8.0), sharex=True)
    _index_axis(axes[0], top, f"刑法犯総数と包括罪種（全国、{FIRST}–{END}）")
    _index_axis(axes[1], bottom, f"細目・手口: {bottom_rule}")
    axes[1].set_xlabel(
        f"年（n = {len(YEARS)} 年。灰色の帯 = 2020–2021 年。赤の破線 = 性犯罪の改正 2017・2023 年。"
        "点線 = 2019 年の 0.9 倍・1.1 倍）",
        fontsize=7.5,
        color=INK,
    )
    fig.text(
        0.01,
        0.035,
        "E 風俗犯・E-b わいせつは 2023 年から新設の罪種を含む。A 凶悪犯・E 風俗犯は性犯罪 2 罪種"
        "を含み、"
        "2017・2023 年の改正で構成要件が広がった。\n認知件数は届出・受理で動き、発生件数ではない。"
        "詐欺の手口区分は特殊詐欺・SNS 型投資詐欺の統計の区分とは別。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


TABLE_STYLE = {
    "表 3 包括": (SERIES[0], "s"),
    "表 3 細目": (SERIES[6], "o"),
    "表 5 小計": (SERIES[1], "D"),
    "表 5 内訳": (SERIES[3], "o"),
    "表 6 内訳": (SERIES[2], "^"),
}


# 分類の運用が変わった疑いのある手口（R6 の方法論レビュー 2026-12-01 の指摘）。
# この表からは確かめられない。
MODUS_NOTES: dict[str, str] = {
    "D-a-(10)": (
        "2020 年（職権が急増した年）に −4,209 件。"
        "分類の運用が変わった疑いがあり、この表からは確かめられない"
    ),
    "C-c-(1)": (
        "2017–2019 年に急増、2020 年（職権が急増した年）に減少。"
        "分類の運用が変わった疑いがあり、この表からは確かめられない"
    ),
}
LABEL_RULE_EXT = (
    "包括罪種と、2025 ÷ 2019 が 0.5 未満か 1.5 以上、または実績 ÷ 延長値が 0.9 未満か 3 以上の系"
    "列だけ"
)
LABEL_RULE_DROP = (
    "包括罪種と、2025 ÷ 2019 が 0.5 未満か 1.5 以上、または 2021 ÷ 2019 が 0.5 未満か 1.1 以上の"
    "系列だけ"
)
LOG_TICKS = (0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 6.0)


def _scatter(
    ax: Any,
    pts: Sequence[tuple[str, str, float, float, bool]],
    xlab: str,
    ylab: str,
    vlines: Sequence[float],
    hlines: Sequence[float],
    ylim: tuple[float, float] | None = None,
) -> list[tuple[str, float, float]]:
    """対数軸の散布。ylim の外の点は軸の端に ▽ / △ で置き、名前と実際の値を書く。
    名前は描かずに (文字列, x, y) の列で返す（tight_layout の後に _place_labels で置く）。"""
    from matplotlib.ticker import FixedLocator, NullLocator

    lo, hi = ylim if ylim else (0.0, math.inf)
    labels: list[tuple[str, float, float]] = []
    for table, (color, marker) in TABLE_STYLE.items():
        sub = [p for p in pts if p[1] == table]
        inside = [p for p in sub if lo <= p[3] <= hi]
        ax.scatter(
            [p[2] for p in inside],
            [p[3] for p in inside],
            s=18,
            color=color,
            marker=marker,
            alpha=0.85,
            label=f"{table}（{len(sub)}）",
            zorder=3,
        )
        for p in sub:
            if p[3] < lo or p[3] > hi:
                y = lo * 1.04 if p[3] < lo else hi / 1.04
                ax.scatter(
                    [p[2]], [y], s=26, color=color, marker="v" if p[3] < lo else "^", zorder=3
                )
                labels.append((f"{p[0]}（{p[3]:.3f}、軸の外）", p[2], y))
    for name, _t, x, y, lab in pts:
        if lab and lo <= y <= hi:
            labels.append((name, x, y))
    ax.set_xscale("log")
    ax.set_yscale("log")
    if ylim:
        ax.set_ylim(*ylim)
    for v in vlines:
        ax.axvline(v, color=MUTED, linewidth=0.6, linestyle=":")
    for h in hlines:
        ax.axhline(h, color=MUTED, linewidth=0.6, linestyle=":")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_locator(FixedLocator(list(LOG_TICKS)))
        axis.set_minor_locator(NullLocator())
        axis.set_major_formatter(_plain())
    ax.set_xlabel(xlab, fontsize=7.5, color=INK)
    ax.set_ylabel(ylab, fontsize=7.5, color=INK)
    ax.legend(fontsize=6.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=5)
    _style(ax)
    ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
    return labels


# 名前の置き場所の候補（点からのずれ、ポイント）。
# 上から順に試し、他の名前・軸の外と重ならない最初のものを使う
_OFFSETS: tuple[tuple[float, float], ...] = (
    (4, 2),
    (4, -9),
    (-4, 2),
    (-4, -9),
    (4, 10),
    (-4, 10),
    (4, -17),
    (-4, -17),
    (4, 18),
    (-4, 18),
    (4, -25),
    (-4, -25),
    (12, 26),
    (-12, 26),
    (12, -33),
    (-12, -33),
)


def _place_labels(
    fig: Any,
    ax: Any,
    labels: Sequence[tuple[str, float, float]],
    points: Sequence[tuple[float, float]] = (),
) -> None:
    """名前を、互いに重ならない位置に置く（決定的: y の大きい順、候補の順）。どの候補も重なるときは
    重なりの面積が最小の候補を使う。点から離れた名前には細い線を引く。"""
    from matplotlib.transforms import Bbox

    renderer = fig.canvas.get_renderer()
    axbox = ax.get_window_extent(renderer)
    r = 3.5 * fig.dpi / 72  # 点の印の半径（ピクセル）。名前が他の点の印に重ならないよう障害物にする
    placed: list[Any] = []
    for px, py in points:
        cx, cy = ax.transData.transform((px, py))
        placed.append(Bbox.from_extents(cx - r, cy - r, cx + r, cy + r))
    order = sorted(labels, key=lambda t: (-t[2], t[1], t[0]))
    for text, x, y in order:
        best: tuple[float, Any] | None = None
        for dx, dy in _OFFSETS:
            ann = ax.annotate(
                text,
                (x, y),
                xytext=(dx, dy),
                textcoords="offset points",
                fontsize=5.8,
                color=INK,
                ha="left" if dx > 0 else "right",
                va="bottom",
                zorder=4,
            )
            bb = ann.get_window_extent(renderer)
            over = sum(
                max(0.0, min(bb.x1, o.x1) - max(bb.x0, o.x0))
                * max(0.0, min(bb.y1, o.y1) - max(bb.y0, o.y0))
                for o in placed
            )
            outside = bb.x0 < axbox.x0 or bb.x1 > axbox.x1 or bb.y0 < axbox.y0 or bb.y1 > axbox.y1
            score = over + (1e6 if outside else 0.0)
            if best is None or score < best[0]:
                if best is not None:
                    best[1].remove()
                best = (score, ann)
            else:
                ann.remove()
            if score == 0.0:
                break
        assert best is not None
        ann = best[1]
        dx, dy = ann.xyann
        if abs(dy) > 10 or abs(dx) > 8:
            ann.remove()
            ann = ax.annotate(
                text,
                (x, y),
                xytext=(dx, dy),
                textcoords="offset points",
                fontsize=5.8,
                color=INK,
                ha="left" if dx > 0 else "right",
                va="bottom",
                zorder=4,
                arrowprops={
                    "arrowstyle": "-",
                    "color": MUTED,
                    "linewidth": 0.4,
                    "shrinkA": 0,
                    "shrinkB": 2,
                },
            )
        placed.append(ann.get_window_extent(renderer))


def fig_scatter(pts: Sequence[tuple[str, str, float, float, bool]], n: int, path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 6.2))
    labels = _scatter(
        ax,
        pts,
        "2025 ÷ 2019（人口 10 万人当たり、対数軸。点線 = 0.90・1.10）",
        "2025 年の実績 ÷ 延長値（窓 2016–2019 年、対数軸。点線 = 1）",
        (LOWER, UPPER),
        (1.0,),
        ylim=(0.3, 8.0),
    )
    ax.set_title(
        f"2019 年比と、コロナ前の傾きを延ばした値との比（全国、{n} 系列、探索的）",
        fontsize=9.5,
        color=INK,
        loc="left",
    )
    fig.text(
        0.01,
        0.035,
        "延長値 = 2016〜2019 年の 4 点で log(人口当たり) を年に回帰した直線の 2025 年の値。\n"
        "予測でも反実仮想でもなく物差し（4 点の直線なので幅は付けない。窓で値が変わる）。右上ほど"
        " 2019 年も延長値も上回る。\n"
        f"名前は{LABEL_RULE_EXT}。\n"
        "軸の外（0.3 未満）の点は下端に ▽ で置いた。新設 2 罪種は入れない。",
        fontsize=6.2,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    _place_labels(fig, ax, labels, [(p[2], min(max(p[3], 0.3 * 1.04), 8.0 / 1.04)) for p in pts])
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_drop_return(pts: Sequence[tuple[str, str, float, float, bool]], n: int, path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 6.2))
    labels = _scatter(
        ax,
        pts,
        "2021 ÷ 2019（落ち込み。人口 10 万人当たり、対数軸。点線 = 0.90）",
        "2025 ÷ 2019（人口 10 万人当たり、対数軸。点線 = 0.90・1.10）",
        (LOWER,),
        (LOWER, UPPER),
    )
    ax.set_title(
        f"2020–2021 年の落ち込みと 2025 年の水準（全国、{n} 系列、探索的）",
        fontsize=9.5,
        color=INK,
        loc="left",
    )
    ylo, yhi = ax.get_ylim()
    xlo, xhi = ax.get_xlim()
    for x, y, text in (
        (xlo * 1.02, yhi * 0.97, "落ち込み・上回る"),
        (xhi * 0.98, yhi * 0.97, "落ち込まず・上回る"),
        (xlo * 1.02, ylo * 1.05, "落ち込み・2019 年の水準以下"),
        (xhi * 0.98, ylo * 1.05, "落ち込まず・2019 年の水準以下"),
    ):
        ax.annotate(
            text,
            (x, y),
            fontsize=7,
            color=MUTED,
            ha="left" if x < 1 else "right",
            va="top" if y > 1 else "bottom",
        )
    fig.text(
        0.01,
        0.035,
        "落ち込み: 2021 ÷ 2019 が 0.90 未満。2019 年の水準以下: 2025 ÷ 2019 が 1.10 未満。"
        "上回る: 2025 ÷ 2019 が 1.10 以上（設計書 R6 の 4.）。\n"
        "2020 年の値は使っていない。"
        f"名前は{LABEL_RULE_DROP}。新設 2 罪種は入れない。\n"
        "型に当たることは、その説明が正しいことを意味しない。",
        fontsize=6.2,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    _place_labels(fig, ax, labels, [(p[2], p[3]) for p in pts])
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def _fmt(x: float, spec: str = ".3f") -> str:
    return "–" if math.isnan(x) else format(x, spec)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    data_dir: Path = args.data_dir
    fig_dir: Path = args.fig_dir
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    offenses = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_offenses.parquet")
    theft_df = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_theft_modus.parquet")
    fraud_df = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_fraud_modus.parquet")

    pop_all = population_total(panel)
    pop = {y: pop_all[y] for y in YEARS}

    # ---- 表 3
    nat = offenses.filter(pl.col("unit") == "national")
    cov3 = {e: c for e, c in _coverage(nat).items() if c[1] >= FIRST}
    picks3 = pick_editions(cov3, YEARS, PRIMARY)
    r07_2019 = nat.filter((pl.col("edition") == PRIMARY) & (pl.col("year") == BASE))
    codes_2019 = {
        str(r["crime_code"]): r["recognized_cases"] for r in r07_2019.iter_rows(named=True)
    }
    sub_codes_all = {c: v for c, v in codes_2019.items() if parent_code(c) is not None}
    sub_scope = {c: v for c, v in sub_codes_all.items() if c not in NEW_CODES}
    detail_codes = sorted(
        (c for c, v in sub_scope.items() if v is not None and v >= THRESHOLD),
        key=lambda c: list(codes_2019).index(c),
    )
    t3: dict[str, dict[int, float]] = {}
    lab3: dict[str, str] = {}
    for c in (TOTAL, *TOP_CODES, *detail_codes):
        t3[c], lab3[c] = offense_counts(nat, c, picks3)
    new_counts: dict[str, dict[int, float]] = {}
    for c, pat in NEW_CODES.items():
        new_counts[c], lab3[c] = offense_counts(nat, c, picks3, allow_null_before=NEW_YEAR)
        if not re.search(pat, lab3[c]):
            msg = f"{c}: label {lab3[c]!r} does not match {pat!r}"
            raise ValueError(msg)
    new_total = {y: sum(new_counts[c].get(y, 0.0) for c in NEW_CODES) for y in YEARS}
    e_excl = {
        y: t3["E"][y] - new_counts["E-c"].get(y, 0.0) - new_counts["E-b-4"].get(y, 0.0)
        for y in YEARS
    }

    # 検算: A〜F = 刑法犯総数、mart（R1 と同じ系列）との一致
    for y in YEARS:
        if sum(t3[c][y] for c in TOP_CODES) != t3[TOTAL][y]:
            msg = f"{y}: A〜F の和 ≠ 刑法犯総数"
            raise ValueError(msg)
    rec, _src = national_recognized(panel)
    for y in YEARS:
        if rec["penal_code"][y] != t3[TOTAL][y] or rec["theft"][y] != t3["C"][y]:
            msg = f"{y}: 表 3 の刑法犯総数・窃盗犯が mart と一致しない"
            raise ValueError(msg)

    # ---- 表 5・6
    cov_m = _coverage(theft_df)
    if _coverage(fraud_df) != cov_m:
        msg = "表 5 と表 6 の年版の範囲が違う"
        raise ValueError(msg)
    picks_m = pick_editions(cov_m, YEARS, PRIMARY)
    theft, theft_meta = modus_counts(theft_df, picks_m)
    fraud, fraud_meta = modus_counts(fraud_df, picks_m)
    subtotals = [c for c, (_l, lv) in theft_meta.items() if lv == "subtotal"]
    t_details = [c for c, (_l, lv) in theft_meta.items() if lv == "detail"]
    f_details = [c for c, (_l, lv) in fraud_meta.items() if lv == "detail"]
    if set(f_details) != set(fraud_meta):
        msg = "表 6 に detail 以外の行がある"
        raise ValueError(msg)
    order_t = sorted(theft_meta, key=lambda c: theft_df["modus_code"].to_list().index(c))
    order_f = sorted(fraud_meta, key=lambda c: fraud_df["modus_code"].to_list().index(c))
    for y in YEARS:
        for sc in subtotals:
            kids = [c for c in t_details if parent_code(c) == sc]
            if sum(theft[c][y] for c in kids) != theft[sc][y]:
                msg = f"{y} {sc}: 小計 ≠ 内訳の和"
                raise ValueError(msg)
        if sum(theft[sc][y] for sc in subtotals) != t3["C"][y]:
            msg = f"{y}: 表 5 の小計の和 ≠ 表 3 の C 窃盗犯（年版 {picks_m[y]} / {picks3[y]}）"
            raise ValueError(msg)
        if sum(fraud[c][y] for c in f_details) != t3["D-a"][y]:
            msg = f"{y}: 表 6 の内訳の和 ≠ 表 3 の D-a 詐欺"
            raise ValueError(msg)

    t_scope = [c for c in order_t if c in t_details and theft[c][BASE] >= THRESHOLD]
    f_scope = [c for c in order_f if fraud[c][BASE] >= THRESHOLD]

    # ---- 系列の登録
    series: list[Series] = []

    def note_for(code: str) -> str:
        parts = []
        if code in SEX_CODES:
            parts.append("性犯罪。2017・2023 年の改正で構成要件が広がった")
        elif code in CONTAINS_SEX:
            parts.append(
                f"性犯罪 {CONTAINS_SEX[code]} を含む（2017・2023 年の改正で構成要件が広がった）"
            )
        if code in CONTAINS_NEW:
            parts.append(f"2023 年から新設の {CONTAINS_NEW[code]} を含む")
        if code == "D-a":
            parts.append("表 6 の内訳の和")
        return "。".join(parts)

    for c in TOP_CODES:
        series.append(Series(c, lab3[c], "表 3 包括", t3[c], note_for(c)))
    for c in detail_codes:
        series.append(Series(c, lab3[c], "表 3 細目", t3[c], note_for(c)))
    for c in subtotals:
        series.append(Series(c, theft_meta[c][0], "表 5 小計", theft[c], "表 3 の C 窃盗犯の内訳"))
    for c in t_scope:
        series.append(Series(c, theft_meta[c][0], "表 5 内訳", theft[c], MODUS_NOTES.get(c, "")))
    for c in f_scope:
        series.append(
            Series(
                c,
                fraud_meta[c][0],
                "表 6 内訳",
                fraud[c],
                "。".join(x for x in ("表 3 の D-a 詐欺の内訳", MODUS_NOTES.get(c, "")) if x),
            )
        )
    refs = [
        Series(TOTAL, lab3[TOTAL], "参考", t3[TOTAL], "2023 年から新設 2 罪種を含む"),
        Series(
            "総数（新設除く）",
            "刑法犯総数（新設 2 罪種を除く）",
            "参考",
            {y: t3[TOTAL][y] - new_total[y] for y in YEARS},
        ),
        Series(E_EXCL, "E 風俗犯（新設 2 罪種を除く）", "参考", e_excl, "性犯罪 E-b-1 を含む"),
    ]
    for s in (*series, *refs):
        s.rate = per_100k(s.counts, pop)
        if set(s.rate) != set(YEARS):
            msg = f"{s.key}: rate years {sorted(s.rate)}"
            raise ValueError(msg)

    total_rate = refs[0].rate
    theft_rate = next(s.rate for s in series if s.key == "C")
    # 検算: R1 の値
    checks = {
        "人口当たり 2019": (round(total_rate[BASE], 1), 591.5),
        "人口当たり 2025": (round(total_rate[END], 1), 629.5),
        "比 2025/2019": (round(total_rate[END] / total_rate[BASE], 3), 1.064),
        "窃盗犯の比": (round(theft_rate[END] / theft_rate[BASE], 3), 0.993),
    }
    for k, (got, want) in checks.items():
        if got != want:
            msg = f"R1 との照合: {k} = {got}（R1 は {want}）"
            raise ValueError(msg)

    # ---- 各系列の量
    @dataclass
    class Row:
        s: Series
        r23: float
        r24: float
        r25: float
        drop: float
        back: float
        ext: float
        ext_alt: float
        r20: float

    rows: list[Row] = []
    for s in series:
        r = s.rate
        rows.append(
            Row(
                s,
                r[2023] / r[BASE],
                r[2024] / r[BASE],
                r[END] / r[BASE],
                r[LOW] / r[BASE],
                r[END] / r[LOW],
                r[END] / loglinear_extension(r, WINDOW, END),
                r[END] / loglinear_extension(r, WINDOW_ALT, END),
                r[2020] / r[BASE],
            )
        )

    print(
        "# R6 2019 年の水準に戻った・上回ったのは、どの罪種・手口か（2026-12-01、事前登録外・探索"
        "的）"
    )
    print(
        f"crime_japan_panel {panel.height} rows, hanzai_tokei_offenses {offenses.height} rows, "
        f"theft_modus {theft_df.height} rows, fraud_modus {fraud_df.height} rows"
    )
    print(
        "判定語（整合・不支持など）は当てない。区分の語（上回る／同じ水準／下回る）は記述のラベル"
    )

    # ---- データの範囲
    print("\n## データの範囲（全国、認知件数）")
    print("| 表 | 年 | 年版（年 → 年版） |")
    print("|---|---|---|")
    for name, pk in (("表 3", picks3), ("表 5・6", picks_m)):
        groups: dict[str, list[int]] = {}
        for y, e in pk.items():
            groups.setdefault(e, []).append(y)
        desc = "、".join(
            f"{e}: {min(v)}–{max(v)}" for e, v in sorted(groups.items(), key=lambda kv: min(kv[1]))
        )
        print(f"| {name} | {FIRST}–{END} | {desc} |")
    print(f"| 人口（estat_jinsui 総人口） | {FIRST}–{END} | mart |")
    print(
        "照合: 表 3 は対象の罪種について、2012–2025 年を含むすべての年版（"
        + ", ".join(sorted(cov3))
        + "）の重複年の値が一致し、見出しが同じ罪種（表記の変更 強姦／強制性交等 → 不同意性交等、"
        "強制わいせつ → 不同意わいせつ、ニ関スル → に関する のみ許す）"
    )
    print(
        "照合: 表 5・6 は平成 30 年版と令和 7 年版で手口のコード・名称・階層が同じで、"
        "重複年 2016–2018 の 3 指標がすべて一致"
    )
    print(
        "検算: A〜F の和 = 刑法犯総数（全年）、表 3 の刑法犯総数・窃盗犯 = mart（全年）、"
        "表 5 の小計 = 内訳の和、表 5 の小計の和 = 表 3 の C、表 6 の内訳の和 = 表 3 の D-a（全年"
        "、年版をまたいで）"
    )
    print(
        "R1 との照合: "
        + "、".join(f"{k} {got}" for k, (got, _w) in checks.items())
        + "（R1 と一致）"
    )
    print("総人口（人）: " + ", ".join(f"{y} {pop[y]:,.0f}" for y in (BASE, LOW, 2023, 2024, END)))

    # ---- 対象の系列と閾値
    print(
        f"\n## 対象の系列（2019 年の認知件数 {THRESHOLD:,} 件以上、閾値は表 3 については値を見た後"
        "）"
    )
    n3, s3 = excluded_below_threshold(sub_scope, THRESHOLD)
    nt, st = excluded_below_threshold({c: int(theft[c][BASE]) for c in t_details}, THRESHOLD)
    nf, sf = excluded_below_threshold({c: int(fraud[c][BASE]) for c in f_details}, THRESHOLD)
    print("| 表 | 対象 | 除いた系列の数 | 除いた系列の 2019 年の件数の和（親子を二重に数えない） |")
    print("|---|---|---|---|")
    print(f"| 表 3 包括罪種 | {len(TOP_CODES)} | 0 | – |")
    print(f"| 表 3 細目 | {len(detail_codes)} | {n3} | {s3:,} |")
    print(f"| 表 5 小計 | {len(subtotals)} | 0 | – |")
    print(f"| 表 5 内訳 | {len(t_scope)} | {nt} | {st:,} |")
    print(f"| 表 6 内訳 | {len(f_scope)} | {nf} | {sf:,} |")
    print(
        f"表 3 の細目には、2019 年の値が無い新設 2 罪種（{', '.join(NEW_CODES)}）を入れず、別掲す"
        "る。"
        "重要犯罪・重要窃盗犯（A〜F の下位でない集計）は入れない"
    )
    print(
        "除いた表 3 の細目: "
        + ", ".join(
            f"{c} {sub_scope[c]}"
            for c in sub_scope
            if sub_scope[c] is not None and sub_scope[c] < THRESHOLD
        )
    )

    # ---- 1. 寄与
    d_total_c = t3[TOTAL][END] - t3[TOTAL][BASE]
    print("\n## 1. 寄与: 足すと刑法犯総数の差になる分け方（A〜D・E（新設除く）・新設 2 罪種・F）")
    part = {
        "A": t3["A"],
        "B": t3["B"],
        "C": t3["C"],
        "D": t3["D"],
        E_EXCL: e_excl,
        NEW_KEY: new_total,
        "F": t3["F"],
    }
    part_label = {
        "A": lab3["A"],
        "B": lab3["B"],
        "C": lab3["C"],
        "D": lab3["D"],
        E_EXCL: "E 風俗犯（新設 2 罪種を除く）",
        NEW_KEY: "新設 2 罪種（E-c 性的姿態撮影等処罰法・E-b-4 面会要求等）",
        "F": lab3["F"],
    }
    part_rate = {k: per_100k(v, pop) for k, v in part.items()}
    contrib: dict[tuple[int, int], dict[str, Any]] = {}
    for a, b in ((BASE, END), (LOW, END)):
        cc = contributions(
            {k: v[a] for k, v in part.items()},
            {k: v[b] for k, v in part.items()},
            t3[TOTAL][a],
            t3[TOTAL][b],
        )
        cr = contributions(
            {k: v[a] for k, v in part_rate.items()},
            {k: v[b] for k, v in part_rate.items()},
            total_rate[a],
            total_rate[b],
        )
        contrib[(a, b)] = {"c": cc, "r": cr}
        print(f"\n### {a} → {b} 年")
        print(
            "| 系列 | 件数 " + str(a) + " | 件数 " + str(b) + " | 件数の差 | 件数の差に占める割合 "
            "| 人口当たり "
            + str(a)
            + " | "
            + str(b)
            + " | 人口当たりの差 | 人口当たりの差に占める割合 |"
        )
        print("|---|---|---|---|---|---|---|---|---|")
        for k in part:
            print(
                f"| {part_label[k]} | {part[k][a]:,.0f} | {part[k][b]:,.0f} | {cc[k][0]:+,.0f} "
                f"| {cc[k][1]:+.1%} | {part_rate[k][a]:.2f} | {part_rate[k][b]:.2f} "
                f"| {cr[k][0]:+.2f} | {cr[k][1]:+.1%} |"
            )
        print(
            f"| 刑法犯総数（和） | {t3[TOTAL][a]:,.0f} | {t3[TOTAL][b]:,.0f} | "
            f"{t3[TOTAL][b] - t3[TOTAL][a]:+,.0f} | 100.0% | {total_rate[a]:.2f} |"
            f" {total_rate[b]:.2f} "
            f"| {total_rate[b] - total_rate[a]:+.2f} | 100.0% |"
        )
        e_pub = cc[E_EXCL][0] + cc[NEW_KEY][0]
        print(f"- E 風俗犯（公表値、新設 2 罪種を含む）の件数の差 = {e_pub:+,.0f}")
        pop_effect = t3[TOTAL][b] / pop[b] * 1e5 - t3[TOTAL][b] / pop[a] * 1e5
        print(
            f"- 人口の変化 {pop[a]:,.0f} → {pop[b]:,.0f} 人（{pop[b] / pop[a] - 1:+.2%}）。"
            f"{b} 年の件数を {a} 年の人口で割った値との差（人口の分）: {pop_effect:+.2f}"
        )
    print(
        "\n検算: 寄与の和 = 刑法犯総数の差（件数・人口当たり、2 期間とも。contributions が止まら"
        "なかった）"
    )

    # 細目・手口の寄与（別の表）
    print("\n## 1'. 細目・手口の寄与（親子が重なるので足さない。割合は刑法犯総数の差に対する）")
    d_total_r = total_rate[END] - total_rate[BASE]
    d_total_r21 = total_rate[END] - total_rate[LOW]
    d_total_c21 = t3[TOTAL][END] - t3[TOTAL][LOW]
    print(
        "| 表 | 系列 | 件数の差 2019→2025 | 総数の件数の差に占める割合 | 人口当たりの差 2019→2025 "
        "| 総数の人口当たりの差に占める割合 | 件数の差 2021→2025 | 人口当たりの差 2021→2025 | 注 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for s in series:
        if s.table == "表 3 包括":
            continue
        dc = s.counts[END] - s.counts[BASE]
        dr = s.rate[END] - s.rate[BASE]
        print(
            f"| {s.table} | {s.label} | {dc:+,.0f} | {dc / d_total_c:+.1%} | {dr:+.2f} |"
            f" {dr / d_total_r:+.1%} "
            f"| {s.counts[END] - s.counts[LOW]:+,.0f} | {s.rate[END] - s.rate[LOW]:+.2f} |"
            f" {s.note} |"
        )
    for c in NEW_CODES:
        v = new_counts[c]
        r = per_100k(v, pop)
        print(
            f"| 新設 | {lab3[c]} | {v[END]:+,.0f} | {v[END] / d_total_c:+.1%} | {r[END]:+.2f} "
            f"| {r[END] / d_total_r:+.1%} | {v[END]:+,.0f} | {r[END]:+.2f} | 2019・2021 年は無い（"
            "0 として差を出した） |"
        )
    print(
        f"（総数の差: 件数 2019→2025 {d_total_c:+,.0f}、2021→2025 {d_total_c21:+,.0f}；"
        f"人口当たり 2019→2025 {d_total_r:+.2f}、2021→2025 {d_total_r21:+.2f}）"
    )

    # 表 5・6 の分け方の検算（親の差になる）
    print("\n表 5・6 の分け方の検算（足すと親の差になる）")
    for parent_name, parent, parts_keys, src in (
        ("C 窃盗犯 = 表 5 小計 3", t3["C"], subtotals, theft),
        ("C 窃盗犯 = 表 5 内訳 46", t3["C"], t_details, theft),
        ("D-a 詐欺 = 表 6 内訳 14", t3["D-a"], f_details, fraud),
    ):
        for a in (BASE, LOW):
            cc = contributions(
                {k: src[k][a] for k in parts_keys},
                {k: src[k][END] for k in parts_keys},
                parent[a],
                parent[END],
            )
            tot_d = sum(d for d, _ in cc.values())
            print(
                f"- {parent_name}: {a}→{END} 年の差の和 {tot_d:+,.0f} = 親の差"
                f" {parent[END] - parent[a]:+,.0f}"
            )
    for name, src, all_keys, scope in (
        ("表 5 内訳", theft, t_details, t_scope),
        ("表 6 内訳", fraud, f_details, f_scope),
    ):
        rest = [k for k in all_keys if k not in scope]
        d_rest = sum(src[k][END] - src[k][BASE] for k in rest)
        d_rest21 = sum(src[k][END] - src[k][LOW] for k in rest)
        print(
            f"- {name} の閾値未満 {len(rest)} 系列の計: 2019 年"
            f" {sum(src[k][BASE] for k in rest):,.0f} 件、"
            f"2025 年 {sum(src[k][END] for k in rest):,.0f} 件、差 2019→2025 {d_rest:+,.0f}、2021→"
            f"2025 {d_rest21:+,.0f}"
        )

    # 閾値未満で除いた系列（参考。件数だけで、比・区分・型は出さない）
    print(
        "\n## 参考: 閾値未満（2019 年 1,000 件未満）で除いた系列の件数（比・区分・型は出さない。"
        "表 3 は親も除かれた細目に * を付けた: 親と重なる）"
    )
    print("| 表 | 系列 | 2019 | 2021 | 2025 | 差 2019→2025 | 差 2021→2025 |")
    print("|---|---|---|---|---|---|---|")
    excl_rows: list[tuple[str, str, float]] = []
    excluded3 = [c for c, v in sub_scope.items() if v is not None and v < THRESHOLD]
    r07 = nat.filter(pl.col("edition") == PRIMARY)
    for c in excluded3:
        # 2019・2021・2025 年だけなので令和 7 年版だけから読む（年版をまたがない）
        sub = r07.filter(pl.col("crime_code") == c)
        cnt3 = {int(r["year"]): float(r["recognized_cases"]) for r in sub.iter_rows(named=True)}
        lab = str(sub["crime_label"][0])
        star = "*" if parent_code(c) in excluded3 else ""
        print(
            f"| 表 3 細目 | {lab}{star} | {cnt3[BASE]:,.0f} | {cnt3[LOW]:,.0f} | {cnt3[END]:,.0f} "
            f"| {cnt3[END] - cnt3[BASE]:+,.0f} | {cnt3[END] - cnt3[LOW]:+,.0f} |"
        )
        if not star:
            excl_rows.append((f"{_short(lab)}（表 3、閾値未満）", "表 3", cnt3[END] - cnt3[BASE]))
    for name, src, meta, all_keys, scope in (
        ("表 5 内訳", theft, theft_meta, [c for c in order_t if c in t_details], t_scope),
        ("表 6 内訳", fraud, fraud_meta, order_f, f_scope),
    ):
        for k in all_keys:
            if k in scope:
                continue
            v = src[k]
            print(
                f"| {name} | {meta[k][0]} | {v[BASE]:,.0f} | {v[LOW]:,.0f} | {v[END]:,.0f} "
                f"| {v[END] - v[BASE]:+,.0f} | {v[END] - v[LOW]:+,.0f} |"
            )
            excl_rows.append((f"{_short(meta[k][0])}（{name}、閾値未満）", name, v[END] - v[BASE]))

    # ---- 2〜4. 全系列の表
    print("\n## 2〜4. 全系列（人口 10 万人当たり。比はすべて人口当たり）")
    print(
        "| 表 | 系列 | 2019 | 2021 | 2025 | 2023/2019 | 2024/2019 | 2025/2019 | 区分 "
        "| 2021/2019 | 2025/2021 | 実績/延長値（2016–19） | 実績/延長値（2012–19） | 落ち込みと戻"
        "り | 型（窓 2016–19） | 型（窓 2012–19） | 注 |"
    )
    print("|---|" + "---|" * 16)
    types_main: dict[str, tuple[str, ...]] = {}
    types_alt: dict[str, tuple[str, ...]] = {}
    for rw in rows:
        s = rw.s
        tm = pattern_types(rw.drop, rw.r25, rw.ext)
        ta = pattern_types(rw.drop, rw.r25, rw.ext_alt)
        types_main[s.key] = tm
        types_alt[s.key] = ta
        print(
            f"| {s.table} | {s.label} | {s.rate[BASE]:.2f} | {s.rate[LOW]:.2f} | {s.rate[END]:.2f} "
            f"| {rw.r23:.3f} | {rw.r24:.3f} | {rw.r25:.3f} | {level_label(rw.r25)} "
            f"| {rw.drop:.3f} | {rw.back:.3f} | {rw.ext:.3f} | {rw.ext_alt:.3f} "
            f"| {drop_return_group(rw.drop, rw.r25)} | {'・'.join(tm) or '–'} |"
            f" {'・'.join(ta) or '–'} | {s.note} |"
        )
    print("\n参考（数に入れない）")
    for s in refs:
        r = s.rate
        print(
            f"- {s.label}: 2019 {r[BASE]:.2f}、2021 {r[LOW]:.2f}、2025 {r[END]:.2f}、"
            f"2025/2019 {r[END] / r[BASE]:.3f}（{level_label(r[END] / r[BASE])}）、2021/2019"
            f" {r[LOW] / r[BASE]:.3f}、"
            f"実績/延長値 2016–19 {r[END] / loglinear_extension(r, WINDOW, END):.3f}、"
            f"2012–19 {r[END] / loglinear_extension(r, WINDOW_ALT, END):.3f}"
            + (f"（{s.note}）" if s.note else "")
        )
    print(
        "\n2020/2019（参考。区分には使わない）: "
        + "、".join(f"{rw.s.key} {rw.r20:.3f}" for rw in rows)
    )

    # 延長値の傾き（参考）
    print("\n延長に使った直線の年率（exp(傾き) − 1、人口当たり）")
    print("| 系列 | 窓 2016–19 | 窓 2012–19 | 延長値 2025（2016–19） | 延長値 2025（2012–19） |")
    print("|---|---|---|---|---|")
    for s in (*refs[:2], *series):
        fit: dict[str, tuple[float, float]] = {}
        for name, w in (("m", WINDOW), ("a", WINDOW_ALT)):
            e1 = loglinear_extension(s.rate, w, END)
            e0 = loglinear_extension(s.rate, w, END - 1)
            fit[name] = (e1 / e0 - 1, e1)
        print(
            f"| {s.label} | {fit['m'][0]:+.1%} | {fit['a'][0]:+.1%} | {fit['m'][1]:.2f} |"
            f" {fit['a'][1]:.2f} |"
        )

    # ---- 区分ごとの数
    tables = ("表 3 包括", "表 3 細目", "表 5 小計", "表 5 内訳", "表 6 内訳")
    print("\n## 区分ごとの系列の数（2025 ÷ 2019、人口当たり）")
    print("| 表 | 上回る | 同じ水準 | 下回る | 計 |")
    print("|---|---|---|---|---|")
    for t in (*tables, "計"):
        grp = [rw for rw in rows if t == "計" or rw.s.table == t]
        nlab = {
            k: sum(1 for rw in grp if level_label(rw.r25) == k)
            for k in ("上回る", "同じ水準", "下回る")
        }
        print(f"| {t} | {nlab['上回る']} | {nlab['同じ水準']} | {nlab['下回る']} | {len(grp)} |")
    for lab in ("上回る", "同じ水準", "下回る"):
        print(
            f"- {lab}: "
            + "、".join(
                f"{rw.s.label}（{rw.r25:.3f}）" for rw in rows if level_label(rw.r25) == lab
            )
        )
    for yr, attr in ((2023, "r23"), (2024, "r24")):
        moved = [rw for rw in rows if level_label(getattr(rw, attr)) != level_label(rw.r25)]
        print(
            f"- 終わりの年を {yr} 年にすると区分が変わる系列（参考）: {len(moved)}: "
            + "、".join(
                f"{rw.s.label}（{level_label(getattr(rw, attr))} → {level_label(rw.r25)}）"
                for rw in moved
            )
        )

    print("\n## 落ち込みと戻り（2021 ÷ 2019 < 0.90 = 落ち込み、2025 ÷ 2019 ≥ 1.10 = 上回る）")
    grp_names = (
        "落ち込み・2019 年の水準以下",
        "落ち込まず・上回る",
        "落ち込み・上回る",
        "落ち込まず・2019 年の水準以下",
    )
    print("| 表 | " + " | ".join(grp_names) + " |")
    print("|---|" + "---|" * len(grp_names))
    for t in (*tables, "計"):
        grp = [rw for rw in rows if t == "計" or rw.s.table == t]
        print(
            f"| {t} | "
            + " | ".join(
                str(sum(1 for rw in grp if drop_return_group(rw.drop, rw.r25) == gn))
                for gn in grp_names
            )
            + " |"
        )
    for g in grp_names:
        print(
            f"- {g}: "
            + "、".join(
                f"{rw.s.label}（{rw.drop:.3f} → {rw.r25:.3f}）"
                for rw in rows
                if drop_return_group(rw.drop, rw.r25) == g
            )
        )

    print("\n## 仮説の候補の型に当たる系列（型に当たることは、その説明が正しいことを意味しない）")
    for t_name, desc in (
        ("a", "(a) 落ち込んで戻った（2021/2019 < 0.90 かつ 2025/2019 ≥ 0.90）"),
        ("b", "(b) 落ち込まずに増えた（2021/2019 ≥ 0.90 かつ 2025/2019 ≥ 1.10）"),
        ("d", "(d) 延長値より多いが 2019 年は上回らない（実績/延長値 > 1 かつ 2025/2019 < 1.10）"),
    ):
        for wname, tmap, attr in (
            ("窓 2016–19", types_main, "ext"),
            ("窓 2012–19", types_alt, "ext_alt"),
        ):
            if t_name != "d" and wname == "窓 2012–19":
                continue
            hit = [rw for rw in rows if t_name in tmap[rw.s.key]]
            print(
                f"- {desc}{'、' + wname if t_name == 'd' else ''}: {len(hit)} 系列: "
                + "、".join(
                    f"{rw.s.label}（{rw.drop:.3f}, {rw.r25:.3f}, {getattr(rw, attr):.3f}）"
                    for rw in hit
                )
            )
    print("（括弧内 = 2021/2019, 2025/2019, 実績/延長値）")
    print(
        "- (c) 法改正・新設で数える範囲が広がった分（定義で決まる）: 性犯罪 2 罪種 "
        + "、".join(
            f"{lab3[c]}（2025/2019 {next(rw.r25 for rw in rows if rw.s.key == c):.3f}）"
            for c in SEX_CODES
        )
        + "、新設 2 罪種（別掲）。これらを含む上位: "
        + "、".join(f"{lab3[c]}" for c in ("A", "E", "E-b"))
    )
    near = [rw for rw in rows if "d" in types_main[rw.s.key] and round(rw.ext, _DIGITS) < UPPER]
    print(
        f"- (d)（窓 2016–19）のうち実績/延長値が 1.10 未満の系列: {len(near)}: "
        + "、".join(f"{rw.s.label}（{rw.ext:.3f}）" for rw in near)
    )

    print("\n## 窓で変わる系列（窓 2016–19 と 2012–19）")
    flip_side = [
        rw for rw in rows if (round(rw.ext, _DIGITS) > 1) != (round(rw.ext_alt, _DIGITS) > 1)
    ]
    flip_d = [rw for rw in rows if ("d" in types_main[rw.s.key]) != ("d" in types_alt[rw.s.key])]
    print(
        f"- 実績が延長値の上か下かが変わる: {len(flip_side)} 系列: "
        + "、".join(f"{rw.s.label}（{rw.ext:.3f} / {rw.ext_alt:.3f}）" for rw in flip_side)
    )
    print(
        f"- 型 (d) に当たるかが変わる: {len(flip_d)} 系列: "
        + "、".join(f"{rw.s.label}（{rw.ext:.3f} / {rw.ext_alt:.3f}）" for rw in flip_d)
    )
    big = sorted(rows, key=lambda rw: -abs(math.log(rw.ext / rw.ext_alt)))[:10]
    print(
        "- 2 つの窓の比の差が大きい 10 系列（実績/延長値 2016–19 / 2012–19）: "
        + "、".join(f"{rw.s.label}（{rw.ext:.3f} / {rw.ext_alt:.3f}）" for rw in big)
    )

    # ---- 新設罪種
    # 分類の運用が変わった疑いのある手口（年版の区分は同じだが、1 年で大きく動く）
    print(
        "\n## 別掲: 分類の運用が変わった疑いのある手口の年次の認知件数（件。前年との差）"
        "（この表からは確かめられない）"
    )
    watch = [
        ("表 6", "D-a-(8)", fraud, fraud_meta),
        ("表 6", "D-a-(10)", fraud, fraud_meta),
        ("表 5", "C-c-(1)", theft, theft_meta),
        ("表 6", "D-a-(7)", fraud, fraud_meta),
    ]
    print("| 表 | 手口 | " + " | ".join(str(y) for y in YEARS) + " |")
    print("|---|---|" + "---|" * len(YEARS))
    for tab, c, src, meta in watch:
        v = src[c]
        cells = [f"{v[YEARS[0]]:,.0f}"] + [
            f"{v[y]:,.0f}（{v[y] - v[y - 1]:+,.0f}）" for y in YEARS[1:]
        ]
        print(f"| {tab} | {meta[c][0]} | " + " | ".join(cells) + " |")
    y20 = 2020
    moves = {c: src[c][y20] - src[c][y20 - 1] for _t, c, src, _m in watch[:3]}
    print(
        f"- {y20 - 1} → {y20} 年: 職権 {moves['D-a-(8)']:+,.0f}（"
        f"{fraud['D-a-(8)'][y20] / fraud['D-a-(8)'][y20 - 1]:.1f} 倍）、"
        f"留守宅 {moves['D-a-(10)']:+,.0f}、職権盗 {moves['C-c-(1)']:+,.0f}。"
        f"留守宅と職権盗の減少の和 {moves['D-a-(10)'] + moves['C-c-(1)']:+,.0f}"
    )
    print(
        f"- 募集: 2023 → 2024 年 {fraud['D-a-(7)'][2024] - fraud['D-a-(7)'][2023]:+,.0f}（"
        f"{fraud['D-a-(7)'][2024] / fraud['D-a-(7)'][2023]:.1f} 倍）。同じ年の表 6 の他の手口の差: "
        + "、".join(
            f"{fraud_meta[c][0]} {fraud[c][2024] - fraud[c][2023]:+,.0f}"
            for c in order_f
            if c != "D-a-(7)"
        )
    )
    print(
        f"- 職権盗の 2016 → 2019 年: {theft['C-c-(1)'][2016]:,.0f} → {theft['C-c-(1)'][2019]:,.0f}"
        "（延長の窓 2016–2019 年の中）"
    )

    print("\n## 別掲: 2023 年に新設された罪種（2019 年の値が無い）")
    print("| 罪種 | 2023 件数 | 2024 | 2025 | 2025 人口当たり | 刑法犯総数に占める割合 2025 |")
    print("|---|---|---|---|---|---|")
    for c in NEW_CODES:
        v = new_counts[c]
        print(
            f"| {lab3[c]} | {v[2023]:,.0f} | {v[2024]:,.0f} | {v[END]:,.0f} |"
            f" {v[END] / pop[END] * 1e5:.2f} "
            f"| {v[END] / t3[TOTAL][END]:.2%} |"
        )
    print(
        f"| 計 | {new_total[2023]:,.0f} | {new_total[2024]:,.0f} | {new_total[END]:,.0f} "
        f"| {new_total[END] / pop[END] * 1e5:.2f} | {new_total[END] / t3[TOTAL][END]:.2%} |"
    )

    # ---- 年次表
    print("\n## 年次表: 認知件数（件）")
    print("| 系列 | " + " | ".join(str(y) for y in YEARS) + " |")
    print("|---|" + "---|" * len(YEARS))
    for s in (*refs, *series):
        print(f"| {s.label} | " + " | ".join(f"{s.counts[y]:,.0f}" for y in YEARS) + " |")
    for c in NEW_CODES:
        print(
            f"| {lab3[c]} | "
            + " | ".join(f"{new_counts[c][y]:,.0f}" if y in new_counts[c] else "–" for y in YEARS)
            + " |"
        )
    print("\n## 年次表: 人口 10 万人当たり（件）")
    print("| 系列 | " + " | ".join(str(y) for y in YEARS) + " |")
    print("|---|" + "---|" * len(YEARS))
    for s in (*refs, *series):
        print(f"| {s.label} | " + " | ".join(f"{s.rate[y]:.2f}" for y in YEARS) + " |")

    # ---- figures
    cb, cl = contrib[(BASE, END)]["c"], contrib[(LOW, END)]["c"]
    part_short = {E_EXCL: "E 風俗犯（新設 2 罪種を除く）", NEW_KEY: "新設 2 罪種"}
    part_rows = [(part_short.get(k, _short(part_label[k])), cb[k][0], cl[k][0]) for k in part]
    cand = [s for s in series if s.table in ("表 3 細目", "表 5 内訳", "表 6 内訳")]
    cand_rows = [(f"{_short(s.label)}（{s.table}）", s.counts[END] - s.counts[BASE]) for s in cand]
    cand_rows += [(f"{_short(lab3[c])}（新設）", new_counts[c][END]) for c in NEW_CODES]
    cand_rows += [(name, d) for name, _t, d in excl_rows]
    detail_rows = sorted(cand_rows, key=lambda r: -abs(r[1]))[:16]
    fig_contrib(part_rows, detail_rows, (d_total_c, d_total_c21), fig_dir / "r6_contrib.png")

    top = (
        [("刑法犯総数", total_rate)]
        + [(_short(s.label), s.rate) for s in series if s.table == "表 3 包括"]
        + [("E 風俗犯（新設 2 罪種を除く）", refs[2].rate)]
    )
    leaf = [
        s
        for s in series
        if s.table in ("表 5 内訳", "表 6 内訳") or (s.table == "表 3 細目" and s.key != "D-a")
    ]
    leaf_top = sorted(leaf, key=lambda s: -abs(s.counts[END] - s.counts[BASE]))[:7]
    fig_index(
        top,
        [(_short(s.label), s.rate) for s in leaf_top],
        "2019 → 2025 年の件数の差の絶対値が大きい 7 系列（表 3 細目・表 5・6 内訳。D-a 詐欺は表 6"
        " と重なるので除く）",
        fig_dir / "r6_index.png",
    )

    def lab_ext(rw: Row) -> bool:
        return rw.s.table == "表 3 包括" or not 0.5 <= rw.r25 < 1.5 or not 0.9 <= rw.ext < 3.0

    def lab_drop(rw: Row) -> bool:
        return rw.s.table == "表 3 包括" or not 0.5 <= rw.r25 < 1.5 or not 0.5 <= rw.drop < 1.1

    pts1 = [(_short(rw.s.label), rw.s.table, rw.r25, rw.ext, lab_ext(rw)) for rw in rows]
    fig_scatter(pts1, len(rows), fig_dir / "r6_vs_extension.png")
    pts2 = [(_short(rw.s.label), rw.s.table, rw.drop, rw.r25, lab_drop(rw)) for rw in rows]
    fig_drop_return(pts2, len(rows), fig_dir / "r6_drop_return.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r6_*.png"))))
    print(
        f"\n延長値の窓: {WINDOW[0]}–{WINDOW[-1]}（主）、{WINDOW_ALT[0]}–{WINDOW_ALT[-1]}（感度）。"
        f"2012 年の人口当たり総数 {total_rate[FIRST]:.2f}"
    )


if __name__ == "__main__":
    main()
