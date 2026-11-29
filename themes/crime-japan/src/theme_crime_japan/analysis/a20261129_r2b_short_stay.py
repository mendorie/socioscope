"""R2b: 分母に短期滞在者の年平均人数を加えた版（H3 の併記 3 の部分的な計算、2012–2021、探索的）。

仕様: design/themes/crime-japan.md の「追加の分析 R2b の仕様（2026-11-29）」。R2 の report の後、
この値を計算する前に記録した。H3 の判定には使わず、どの値にも判定語・閾値を当てない。
R2 の結果（2012 → 2025 年の比 0.537 など）と、表の 2012 年の総数の行は既知だった。

  V(t) = Σ_階級 出国者数 × min(滞在日数, その年の日数) ÷ その年の日数
         滞在日数 = 階級の下限・中点・上限の 3 通り（10 年を超える = 3,653 日を 3 通りとも）。
         不詳は入れない。年をまたぐ滞在は出国した年に全部を計上する（近似）。
  調整後の分母 = 在留外国人数（12 月末）＋ V(t)
  率 = 外国人（来日＋その他）／来日外国人 の刑法犯検挙人員 ÷ 分母 × 100,000

仕様に無く、計算の前に決めた選択（report に記載）:
  - 中点 = (下限 + 上限) ÷ 2（端数の日を残す）。頭打ちは階級ごとの日数に掛ける前に当てる。
  - 「3 月以内まで」の版（le_5d … le_3m の 7 階級だけで V を出す）でも調整後の比を出す（探索的）。
  - 損益分岐の算術は R2 と同じ式（0.9 ÷ 2012 → 2025 年の比 − 1）を mart から計算し直す。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と
data/staged/estat/nyukan_short_stay.parquet。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r2b_short_stay \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（bin_days, days_in_year, person_days, annual_mean, annual_means, adjusted_rate）は
tests/test_analysis_r2b.py で検証する。系列の取り出し・比・図の様式は R1・R2 のものを使う。
"""

from __future__ import annotations

import argparse
import calendar
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan import nyukan
from theme_crime_japan.analysis.a20261129_r1_trend import (
    INK,
    MUTED,
    SERIES,
    _plt,
    _style,
    _thousands,
)
from theme_crime_japan.analysis.a20261129_r2_foreign import (
    NPA,
    ZAIRYU,
    add,
    annual,
    per_resident,
    ratio_between,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

BASE_YEAR = 2012
LAST_YEAR = 2021  # 2022 年以降の年報に滞在期間別の表が無い
R2_END = 2025  # R2 の判定の最新年（損益分岐の算術の検算だけに使う）
YEARS = tuple(range(BASE_YEAR, LAST_YEAR + 1))
SIDE_ENDS = (2019, LAST_YEAR)
COVID = (2020, 2021)

# 階級の上限（日）。設計書 R2b の仕様の表のとおり。gt_10y は上限なし（下限 3,653 日を 3 通りとも）
BIN_UPPER: dict[str, int] = {
    "le_5d": 5,
    "le_10d": 10,
    "le_15d": 15,
    "le_20d": 20,
    "le_1m": 31,
    "le_2m": 62,
    "le_3m": 92,
    "le_6m": 183,
    "le_1y": 365,
    "le_2y": 730,
    "le_3y": 1095,
    "le_5y": 1826,
    "le_10y": 3652,
}
OPEN_BIN = "gt_10y"
UNKNOWN = "unknown"
STAY_BINS: tuple[str, ...] = (*BIN_UPPER, OPEN_BIN)  # 不詳を除く 14 階級（表の順）
WITHIN_3M: tuple[str, ...] = STAY_BINS[:7]  # le_5d … le_3m（短期滞在の在留期間の最長 90 日まで）
OVER_3M: tuple[str, ...] = STAY_BINS[7:]
VARIANTS: tuple[str, ...] = ("lower", "mid", "upper")
VARIANT_LABEL = {"lower": "下限", "mid": "中点", "upper": "上限"}

SOURCE_TEXT = (
    "警察庁「犯罪統計書」（出典：警察庁ウェブサイト）、出入国在留管理庁「在留外国人統計」"
    "「出入国管理統計」（政府統計の総合窓口 e-Stat）を加工して作成"
)


# ---- pure helpers -------------------------------------------------------------------------------


def bin_days(bin_: str) -> tuple[float, float, float]:
    """階級 → 滞在日数の (下限, 中点, 上限)。下限 = 前の階級の上限 + 1（最初は 1 日）。
    10 年を超える階級は 3 つとも 3,653 日。不詳・未知の階級は ValueError。"""
    if bin_ == OPEN_BIN:
        lo = float(BIN_UPPER["le_10y"] + 1)
        return lo, lo, lo
    if bin_ not in BIN_UPPER:
        msg = f"no stay length for bin {bin_!r} (unknown = 不詳 is left out)"
        raise ValueError(msg)
    keys = list(BIN_UPPER)
    i = keys.index(bin_)
    lo = 1.0 if i == 0 else float(BIN_UPPER[keys[i - 1]] + 1)
    hi = float(BIN_UPPER[bin_])
    return lo, (lo + hi) / 2, hi


def days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def _days(bin_: str, variant: str) -> float:
    if variant not in VARIANTS:
        msg = f"variant must be one of {VARIANTS}, got {variant!r}"
        raise ValueError(msg)
    return bin_days(bin_)[VARIANTS.index(variant)]


def person_days(
    departures: Mapping[str, float],
    year: int,
    variant: str,
    bins: Sequence[str] = STAY_BINS,
) -> float:
    """延べ滞在（人 × 日）。各階級の日数をその年の日数で頭打ちにしてから人数を掛ける。
    bins に不詳を入れる、departures に階級が欠ける、variant が違うと ValueError。"""
    missing = [b for b in bins if b not in departures]
    if missing:
        msg = f"{year}: missing bins {missing}"
        raise ValueError(msg)
    cap = days_in_year(year)
    return sum(departures[b] * min(_days(b, variant), cap) for b in bins)


def annual_mean(
    departures: Mapping[str, float],
    year: int,
    variant: str,
    bins: Sequence[str] = STAY_BINS,
) -> float:
    """短期滞在者の年平均人数 = 延べ滞在 ÷ その年の日数（不詳は入れない）。"""
    return person_days(departures, year, variant, bins) / days_in_year(year)


def by_year(rows: Sequence[Mapping[str, object]]) -> dict[int, dict[str, float]]:
    """Staged 行 → {year: {bin: departures}}。先に nyukan.check_years で 10 年の連続を確かめる。"""
    years = nyukan.check_years(rows)
    out: dict[int, dict[str, float]] = {y: {} for y in years}
    for r in rows:
        out[int(str(r["year"]))][str(r["bin"])] = float(str(r["departures"]))
    return out


def annual_means(
    rows: Sequence[Mapping[str, object]], bins: Sequence[str] = STAY_BINS
) -> dict[str, dict[int, float]]:
    """{variant: {year: V(year)}}（2012〜2021 年。年が欠ければ ValueError）。"""
    dep = by_year(rows)
    return {v: {y: annual_mean(d, y, v, bins) for y, d in dep.items()} for v in VARIANTS}


def adjusted_rate(
    num: Mapping[int, float],
    residents: Mapping[int, float],
    short_stay: Mapping[int, float],
    years: Sequence[int],
) -> dict[int, float]:
    """num ÷ (在留外国人数 + 短期滞在者の年平均人数) × 100,000。短期滞在者 = 0 なら R2 の
    per_resident と同じ値。年が欠ける・負の値で ValueError。"""
    missing = [y for y in years if y not in short_stay]
    if missing:
        msg = f"short stay: missing years {missing}"
        raise ValueError(msg)
    if any(short_stay[y] < 0 for y in years):
        msg = "short stay must not be negative"
        raise ValueError(msg)
    return per_resident(num, add(residents, short_stay, years), years)


# ---- figures -------------------------------------------------------------------------------------


def _no_table(ax: Any, label: bool = True) -> None:
    """x 軸を R2 の最新年（2025）まで延ばし、2022–2025 年に「滞在期間別の表なし」を示す。"""
    ax.axvspan(
        LAST_YEAR + 0.5,
        R2_END + 0.5,
        facecolor="none",
        edgecolor="#d0d0d0",
        hatch="///",
        linewidth=0,
        zorder=0,
    )
    if label:
        ax.text(
            (LAST_YEAR + 0.5 + R2_END + 0.5) / 2,
            0.5,
            f"{LAST_YEAR + 1}–{R2_END} 年\n滞在期間別の表なし\n"
            f"（{LAST_YEAR + 1} 年以降の\n年報に無い）",
            transform=ax.get_xaxis_transform(),
            fontsize=7,
            color=MUTED,
            ha="center",
            va="center",
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 2},
        )
    ax.set_xlim(BASE_YEAR - 0.5, R2_END + 0.5)


def _band_axis(
    ax: Any,
    pre: Mapping[int, float],
    adj: Mapping[str, Mapping[int, float]],
    color: str,
    label: str,
) -> None:
    xs = list(YEARS)
    ax.plot(
        xs,
        [pre[x] for x in xs],
        color=MUTED,
        linewidth=1.6,
        marker="o",
        markersize=2.5,
        label="調整前（R2 の値。分母 = 在留外国人数）",
    )
    ax.fill_between(
        xs,
        [adj["upper"][x] for x in xs],
        [adj["lower"][x] for x in xs],
        color=color,
        alpha=0.22,
        linewidth=0,
        label="調整後の幅（滞在日数 = 上限〜下限）",
    )
    ax.plot(
        xs,
        [adj["mid"][x] for x in xs],
        color=color,
        linewidth=1.8,
        marker="o",
        markersize=2.5,
        label="調整後（中点）",
    )
    ax.axvspan(COVID[0] - 0.5, COVID[1] + 0.5, color="#f1f1f1", zorder=0)
    ax.set_ylim(bottom=0)
    _no_table(ax)
    ax.yaxis.set_major_formatter(_thousands())
    ax.set_title(label, fontsize=9, color=INK, loc="left")
    _style(ax)


def fig_rates(
    pre: Mapping[str, Mapping[int, float]],
    adj: Mapping[str, Mapping[str, Mapping[int, float]]],
    path: Path,
) -> None:
    """2012–2021。上段: 外国人（来日＋その他）、下段: 来日外国人のみ。10 万人当たり。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 7.2), sharex=True)
    for ax, g, color, title in zip(
        axes,
        ("foreign", "foreign_rainichi"),
        (SERIES[6], SERIES[1]),
        ("外国人（来日＋その他）の刑法犯検挙人員", "来日外国人の刑法犯検挙人員（母集団が不一致）"),
        strict=True,
    ):
        _band_axis(ax, pre[g], adj[g], color, title)
        ax.set_ylabel("分母 10 万人当たり 検挙人員（人）", fontsize=8, color=INK)
    axes[0].legend(fontsize=7, frameon=False, loc="lower left")
    fig.suptitle(
        f"分母に短期滞在者の年平均人数を加えた版（全国、{BASE_YEAR}–{LAST_YEAR}、探索的）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    axes[1].set_xlabel(
        f"年（n = {len(YEARS)} 年、{BASE_YEAR}–{LAST_YEAR}。"
        "灰色の帯 = 2020–2021 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    fig.text(
        0.01,
        0.045,
        "調整後の分母 = 在留外国人数（12 月末）＋ 短期滞在者の年平均人数"
        "（その年に出国した短期滞在者の"
        "滞在期間の階級別人数 × 滞在日数 ÷ その年の日数）。\n"
        "幅の上端 = 滞在日数を階級の下限にした値、下端 = 上限にした値。不詳は入れない。"
        "再入国許可による出国者を含まない。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.08, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_ratios(
    pre: Mapping[str, Mapping[int, float]],
    adj: Mapping[str, Mapping[str, Mapping[int, float]]],
    path: Path,
) -> None:
    """各年の値 ÷ 2012 年の値（調整前と調整後の幅）。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    xs = list(YEARS)
    for g, color, name in (
        ("foreign", SERIES[6], "外国人（来日＋その他）"),
        ("foreign_rainichi", SERIES[1], "来日外国人のみ"),
    ):
        r = {v: {x: ratio_between(adj[g][v], BASE_YEAR, x) for x in xs} for v in VARIANTS}
        p = {x: ratio_between(pre[g], BASE_YEAR, x) for x in xs}
        ax.plot(
            xs,
            [p[x] for x in xs],
            color=color,
            linewidth=1.2,
            linestyle=(0, (4, 3)),
            label=f"{name}: 調整前",
        )
        lo = [min(r[v][x] for v in VARIANTS) for x in xs]
        hi = [max(r[v][x] for v in VARIANTS) for x in xs]
        ax.fill_between(xs, lo, hi, color=color, alpha=0.22, linewidth=0)
        ax.plot(
            xs,
            [r["mid"][x] for x in xs],
            color=color,
            linewidth=1.8,
            marker="o",
            markersize=2.5,
            label=f"{name}: 調整後（中点、帯 = 下限〜上限）",
        )
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    ax.axvspan(COVID[0] - 0.5, COVID[1] + 0.5, color="#f1f1f1", zorder=0)
    _no_table(ax)
    ax.set_ylabel(f"{BASE_YEAR} 年の値に対する比", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年（n = {len(YEARS)} 年。灰色の帯 = 2020–2021 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    ax.set_title(
        f"{BASE_YEAR} 年起点の比: 調整前と、分母に短期滞在者を加えた版（探索的）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax.legend(fontsize=7, frameon=False, loc="lower left")
    _style(ax)
    fig.text(
        0.01,
        0.05,
        "帯は信頼区間ではなく、滞在日数の置き方（階級の下限〜上限）による幅。"
        "調整後の分母 = 在留外国人数 ＋ 短期滞在者の年平均人数。\n"
        "2020–2021 年に調整後の比が調整前より上がるのは、短期滞在者が少ない終点側より"
        "2012 年側の分母が大きく増えるため（2021 年は終点側の値がほぼ変わらない）。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_short_stay(
    v: Mapping[str, Mapping[int, float]],
    residents: Mapping[int, float],
    path: Path,
) -> None:
    """上段: 短期滞在者の年平均人数（下限〜上限）と在留外国人数（人）。下段: 前者 ÷ 後者（%）。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 6.4), sharex=True)
    xs = list(YEARS)
    ax = axes[0]
    ax.plot(
        xs,
        [residents[x] for x in xs],
        color=SERIES[0],
        linewidth=1.8,
        marker="o",
        markersize=2.5,
        label="在留外国人数（12 月末）",
    )
    ax.fill_between(
        xs,
        [v["lower"][x] for x in xs],
        [v["upper"][x] for x in xs],
        color=SERIES[3],
        alpha=0.3,
        linewidth=0,
    )
    ax.plot(
        xs,
        [v["mid"][x] for x in xs],
        color=SERIES[3],
        linewidth=1.8,
        marker="o",
        markersize=2.5,
        label="短期滞在者の年平均人数（中点、帯 = 下限〜上限）",
    )
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(_thousands())
    ax.set_ylabel("人", fontsize=8, color=INK)
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    ax.set_title(
        f"短期滞在者の年平均人数と在留外国人数（全国、{BASE_YEAR}–{LAST_YEAR}）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax = axes[1]
    sh = {k: {x: v[k][x] / residents[x] * 100 for x in xs} for k in VARIANTS}
    ax.fill_between(
        xs,
        [sh["lower"][x] for x in xs],
        [sh["upper"][x] for x in xs],
        color=SERIES[3],
        alpha=0.3,
        linewidth=0,
    )
    ax.plot(
        xs, [sh["mid"][x] for x in xs], color=SERIES[3], linewidth=1.8, marker="o", markersize=2.5
    )
    ax.set_ylim(bottom=0)
    ax.set_ylabel("短期滞在者の年平均人数 ÷ 在留外国人数（%）", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年（n = {len(YEARS)} 年。灰色の帯 = 2020–2021 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    for a in axes:
        a.axvspan(COVID[0] - 0.5, COVID[1] + 0.5, color="#f1f1f1", zorder=0)
        _no_table(a)
        _style(a)
    fig.text(
        0.01,
        0.045,
        "年平均人数 = その年に出国した短期滞在者の階級別人数 × 滞在日数（下限・中点・上限、"
        "その年の日数で頭打ち）÷ その年の日数。不詳は入れない。\n"
        "年をまたぐ滞在は出国した年に全部を計上。再入国許可による出国者を含まない。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    data_dir: Path = args.data_dir
    fig_dir: Path = args.fig_dir
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    staged = pl.read_parquet(data_dir / "staged" / "estat" / "nyukan_short_stay.parquet")
    rows = staged.to_dicts()
    if set(staged["source"].unique().to_list()) != {nyukan.SOURCE}:
        msg = "nyukan_short_stay: unexpected source"
        raise ValueError(msg)
    dep = by_year(rows)  # 2012〜2021 年の連続・15 階級・和 = 総数を確かめる
    tot = {int(r["year"]): float(r["total"]) for r in rows}

    r2_years = (*YEARS, R2_END)
    arr = {
        g: annual(
            panel,
            category="penal_code",
            group=g,
            metric="arrested_persons",
            source=NPA,
            years=r2_years,
        )
        for g in ("foreign_rainichi", "foreign_other")
    }
    arr["foreign"] = add(arr["foreign_rainichi"], arr["foreign_other"], r2_years)
    res = annual(
        panel,
        category="all",
        group="foreign_resident",
        metric="population",
        source=ZAIRYU,
        years=r2_years,
    )

    v = annual_means(rows)
    v3 = annual_means(rows, WITHIN_3M)
    groups = ("foreign", "foreign_rainichi")
    pre = {g: per_resident(arr[g], res, YEARS) for g in groups}
    zero = {y: 0.0 for y in YEARS}
    for g in groups:
        if adjusted_rate(arr[g], res, zero, YEARS) != pre[g]:
            msg = f"{g}: 短期滞在者 = 0 の調整後の値が R2 の値と一致しない"
            raise ValueError(msg)
    adj = {g: {k: adjusted_rate(arr[g], res, v[k], YEARS) for k in VARIANTS} for g in groups}
    adj3 = {g: {k: adjusted_rate(arr[g], res, v3[k], YEARS) for k in VARIANTS} for g in groups}
    # 検算: 調整後の比 = 調整前の比 × (1 + V2012/R2012) ÷ (1 + Vt/Rt)
    for g in groups:
        for k in VARIANTS:
            for y in YEARS:
                f = (1 + v[k][BASE_YEAR] / res[BASE_YEAR]) / (1 + v[k][y] / res[y])
                lhs = ratio_between(adj[g][k], BASE_YEAR, y)
                if not math.isclose(lhs, ratio_between(pre[g], BASE_YEAR, y) * f, rel_tol=1e-12):
                    msg = f"{g} {k} {y}: 比の分解が合わない"
                    raise ValueError(msg)

    print("# R2b 分母に短期滞在者の年平均人数を加えた版（2026-11-29、探索的）")
    print(f"crime_japan_panel {panel.height} rows, nyukan_short_stay {staged.height} rows")
    print("判定語・閾値は当てない（設計書 R2b の仕様）。H3 の判定（2012 → 2025）は計算できない")

    # ---- データの範囲
    print("\n## データの範囲（全国）")
    print("| 系列 | source | 年 | 年数 |")
    print("|---|---|---|---|")
    print(
        f"| 刑法犯 検挙人員 来日外国人・その他の外国人 | {NPA} | {BASE_YEAR}–{LAST_YEAR}"
        f"（損益分岐の検算に {R2_END}） | {len(YEARS)} |"
    )
    print(f"| 在留外国人数（12 月末） | {ZAIRYU} | {BASE_YEAR}–{LAST_YEAR}（同） | {len(YEARS)} |")
    print(
        f"| 出国した短期滞在者の滞在期間別人数（総数の行） | {nyukan.SOURCE} "
        f"| {BASE_YEAR}–{LAST_YEAR} | {len(dep)} |"
    )
    print("欠けている年: なし（nyukan.check_years と annual で欠ければ止まる）")
    print(
        "照合: 各年の階級の和（不詳を含む）= 総数。"
        "短期滞在者 = 0 の調整後の値 = R2 の値（全年・2 系列）"
    )

    # ---- 滞在期間の分布
    print("\n## 出国した短期滞在者の滞在期間の分布（人、構成比は不詳を含む総数に対する %）")
    print(
        "| 年 | 総数 | 5 日以内 | 10 日以内（累積） | 15 日以内（累積） | 3 月以内（累積） "
        "| 3 月超（人） | 3 月超（%） | 不詳（人） |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for y in YEARS:
        d, t = dep[y], tot[y]
        cum = 0.0
        cums: dict[str, float] = {}
        for b in STAY_BINS:
            cum += d[b]
            cums[b] = cum
        over = sum(d[b] for b in OVER_3M)
        print(
            f"| {y} | {t:,.0f} | {d['le_5d'] / t:.1%} | {cums['le_10d'] / t:.1%} "
            f"| {cums['le_15d'] / t:.1%} | {cums['le_3m'] / t:.1%} | {over:,.0f} "
            f"| {over / t:.2%} | {d[UNKNOWN]:,.0f} |"
        )
    print("\n階級別の構成比（%、不詳を含む総数に対する）")
    print("| 階級 | " + " | ".join(str(y) for y in YEARS) + " |")
    print("|---|" + "---|" * len(YEARS))
    labels = {str(r["bin"]): str(r["bin_label"]) for r in rows if int(r["year"]) == BASE_YEAR}
    for b in nyukan.BINS:
        print(f"| {labels[b]} | " + " | ".join(f"{dep[y][b] / tot[y]:.2%}" for y in YEARS) + " |")
    print("\n階級別の人数")
    print("| 階級 | " + " | ".join(str(y) for y in YEARS) + " |")
    print("|---|" + "---|" * len(YEARS))
    for b in nyukan.BINS:
        print(f"| {labels[b]} | " + " | ".join(f"{dep[y][b]:,.0f}" for y in YEARS) + " |")

    # ---- V(t)
    print("\n## 短期滞在者の年平均人数 V(t)（人）と在留外国人数に対する割合")
    print(
        "| 年 | 日数 | 在留外国人数 | V 下限 | V 中点 | V 上限 | V/R 下限 | V/R 中点 | V/R 上限 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for y in YEARS:
        print(
            f"| {y} | {days_in_year(y)} | {res[y]:,.0f} | "
            + " | ".join(f"{v[k][y]:,.0f}" for k in VARIANTS)
            + " | "
            + " | ".join(f"{v[k][y] / res[y]:.2%}" for k in VARIANTS)
            + " |"
        )
    print("\n延べ滞在のうち 3 月を超える階級の寄与（V に占める割合）と、3 月以内までに限った V")
    print(
        "| 年 | 3 月超の寄与 下限 | 中点 | 上限 | V（3 月以内）下限 | 中点 | 上限 "
        "| 差 V − V（3 月以内）下限 | 中点 | 上限 |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    for y in YEARS:
        cells = [f"{(v[k][y] - v3[k][y]) / v[k][y]:.1%}" for k in VARIANTS]
        cells += [f"{v3[k][y]:,.0f}" for k in VARIANTS]
        cells += [f"{v[k][y] - v3[k][y]:,.0f}" for k in VARIANTS]
        print(f"| {y} | " + " | ".join(cells) + " |")
    print("\n平均滞在日数（V × その年の日数 ÷ 不詳を除く出国者数、日）")
    print("| 年 | 下限 | 中点 | 上限 | 3 月以内まで 下限 | 中点 | 上限 |")
    print("|---|---|---|---|---|---|---|")
    for y in YEARS:
        n_all = sum(dep[y][b] for b in STAY_BINS)
        n_3m = sum(dep[y][b] for b in WITHIN_3M)
        cells = [f"{v[k][y] * days_in_year(y) / n_all:.2f}" for k in VARIANTS]
        cells += [f"{v3[k][y] * days_in_year(y) / n_3m:.2f}" for k in VARIANTS]
        print(f"| {y} | " + " | ".join(cells) + " |")

    # ---- 率
    names = {"foreign": "外国人（来日＋その他）", "foreign_rainichi": "来日外国人のみ"}
    for g in groups:
        print(f"\n## 率: {names[g]} の刑法犯検挙人員 ÷ 分母 × 100,000")
        print(
            "| 年 | 検挙人員 | 調整前（R2） | 調整後 下限 | 中点 | 上限 "
            "| 3 月以内まで 下限 | 中点 | 上限 |"
        )
        print("|---|---|---|---|---|---|---|---|---|")
        for y in YEARS:
            cells = [f"{arr[g][y]:,.0f}", f"{pre[g][y]:.1f}"]
            cells += [f"{adj[g][k][y]:.1f}" for k in VARIANTS]
            cells += [f"{adj3[g][k][y]:.1f}" for k in VARIANTS]
            print(f"| {y} | " + " | ".join(cells) + " |")

    # ---- 2012 起点の比
    for g in groups:
        print(f"\n## {BASE_YEAR} 年起点の比: {names[g]}")
        print("| 年 | 調整前 | 調整後 下限 | 中点 | 上限 | 3 月以内まで 下限 | 中点 | 上限 |")
        print("|---|---|---|---|---|---|---|---|")
        for y in YEARS[1:]:
            cells = [f"{ratio_between(pre[g], BASE_YEAR, y):.3f}"]
            cells += [f"{ratio_between(adj[g][k], BASE_YEAR, y):.3f}" for k in VARIANTS]
            cells += [f"{ratio_between(adj3[g][k], BASE_YEAR, y):.3f}" for k in VARIANTS]
            print(f"| {y} | " + " | ".join(cells) + " |")
        for y in SIDE_ENDS:
            p = ratio_between(pre[g], BASE_YEAR, y)
            vals = "、".join(
                f"{VARIANT_LABEL[k]} {ratio_between(adj[g][k], BASE_YEAR, y):.4f}"
                f"（調整前との差 {ratio_between(adj[g][k], BASE_YEAR, y) - p:+.4f}）"
                for k in VARIANTS
            )
            print(f"- {BASE_YEAR}→{y}: 調整前 {p:.4f}、調整後 {vals}")

    # ---- 比の動き方: 係数 (1 + V2012/R2012) / (1 + Vt/Rt)
    print(f"\n## 比の分解: 調整後の比 = 調整前の比 × (1 + V{BASE_YEAR}/R{BASE_YEAR}) ÷ (1 + Vt/Rt)")
    print("| 年 | 係数 下限 | 中点 | 上限 |")
    print("|---|---|---|---|")
    for y in YEARS[1:]:
        print(
            f"| {y} | "
            + " | ".join(
                f"{(1 + v[k][BASE_YEAR] / res[BASE_YEAR]) / (1 + v[k][y] / res[y]):.4f}"
                for k in VARIANTS
            )
            + " |"
        )
    print(
        "- 2012 年の分母の増加（1 + V2012/R2012）: "
        + "、".join(
            f"{VARIANT_LABEL[k]} {1 + v[k][BASE_YEAR] / res[BASE_YEAR]:.4f}" for k in VARIANTS
        )
    )
    for y in COVID:
        print(
            f"- {y} 年の分母の増加（1 + V/R）: "
            + "、".join(f"{VARIANT_LABEL[k]} {1 + v[k][y] / res[y]:.4f}" for k in VARIANTS)
            + f"（出国者 {tot[y]:,.0f} 人）"
        )

    # ---- R2 の損益分岐の算術の検算
    h3 = ratio_between(per_resident(arr["foreign"], res, (BASE_YEAR, R2_END)), BASE_YEAR, R2_END)
    need = 0.9 / h3
    print(f"\n## R2 の損益分岐の算術の検算（{BASE_YEAR} → {R2_END}、閾値は当てない）")
    print(
        f"- R2 の比 {h3:.4f}。(1 + V2012/R2012) / (1 + V2025/R2025) > {need:.4f} が要り、"
        f"V2025 ≥ 0 なので V2012/R2012 > {need - 1:.4f}（V2012 > "
        f"{(need - 1) * res[BASE_YEAR]:,.0f} 人）が必要条件"
    )
    print(
        "- 実際の V2012: "
        + "、".join(
            f"{VARIANT_LABEL[k]} {v[k][BASE_YEAR]:,.0f} 人"
            f"（R2012 の {v[k][BASE_YEAR] / res[BASE_YEAR]:.2%}）"
            for k in VARIANTS
        )
    )
    print(
        "- 必要条件に対する実際の V2012 の大きさ: "
        + "、".join(
            f"{VARIANT_LABEL[k]} {v[k][BASE_YEAR] / ((need - 1) * res[BASE_YEAR]):.3f} 倍"
            for k in VARIANTS
        )
    )
    # V2025 >= 0 だけを仮定した、2012 → 2025 年の調整後の比の上側の境界（点の値は出せない）
    print(
        f"- 上側の境界: V{R2_END} ≥ 0 だけを仮定すると、{BASE_YEAR} → {R2_END} 年の調整後の比は "
        f"{h3:.4f} × (1 + V{BASE_YEAR}/R{BASE_YEAR}) 以下: "
        + "、".join(
            f"{VARIANT_LABEL[k]} {h3 * (1 + v[k][BASE_YEAR] / res[BASE_YEAR]):.4f}"
            for k in VARIANTS
        )
        + f"（V{R2_END} が分からないので点の値は出せない。判定語は当てない）"
    )

    # ---- figures
    fig_rates(pre, adj, fig_dir / "r2b_rates.png")
    fig_ratios(pre, adj, fig_dir / "r2b_ratios.png")
    fig_short_stay(v, res, fig_dir / "r2b_short_stay.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r2b_*.png"))))


if __name__ == "__main__":
    main()
