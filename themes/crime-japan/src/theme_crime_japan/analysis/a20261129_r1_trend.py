"""R1: 刑法犯 認知件数の長期・短期推移と罪種別の推移（H1・H2 の判定、記述のみ）。

事前登録: design/themes/crime-japan.md（2026-11-28）。
  追記 2026-11-28・2026-11-29 は判定基準を変えていない。
  H1(a) 人口 10 万人当たり刑法犯認知件数 2025 / 2002: <= 0.5 整合、> 0.7 不支持、間は部分的。
  H1(b) 同じ指標の 2021 → 2025 変化率: >= +10% 整合、±10% 未満 横ばい、<= -10% 不支持。
  併記  起点 2002・2012・2019・2021 から 2025 年までの比。
  H2(a) 重要犯罪の人口当たり認知件数 2025 / 2002: <= 0.7 整合、> 0.9 不支持、間は部分的。
  H2(b) 2021 → 2025 の増加率: 重要犯罪 − 刑法犯総数 >= +10pt 整合、<= -10pt 不支持、間は差なし。
        窃盗犯・それ以外の刑法犯（= 刑法犯総数 − 重要犯罪）も並べる。
  頑健性（事前リスト）: 不同意性交等・不同意わいせつを除いた重要犯罪（4 罪種）、凶悪犯。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と
data/staged/npa/hanzai_tokei_offenses.parquet のみ。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r1_trend \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（per_100k, ratio, change, judge_*, latest_edition, offense_series, segments）は
tests/test_analysis_r1.py で検証する。
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan import npa

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

END_YEAR = 2025
STARTS = (2002, 2012, 2019, 2021)
# 定義の変わる最初の年（犯罪白書の注）。この年をまたぐ比は出さない。
DEF_BREAKS = (1956, 1966)
# 1995 → 1996 は出典の切り替え（犯罪白書 → 犯罪統計書）。重複年で全年一致し、定義の断絶ではない。
SOURCE_SWITCH = 1996
SOURCE_LABEL = {
    "moj_hakusho_def1955": "犯罪白書 1946–1955（触法少年を含む）",
    "moj_hakusho_def1965": "犯罪白書 1956–1965（業過を含まない）",
    "moj_hakusho": "犯罪白書 1966–1995",
    "npa_hanzai_tokei": "犯罪統計書 1996–2025",
}
CATEGORY_LABEL = {
    "penal_code": "刑法犯総数",
    "juyo": "重要犯罪",
    "theft": "窃盗犯",
    "other_penal": "それ以外の刑法犯（総数 − 重要犯罪）",
    "kyoaku": "凶悪犯",
    "juyo4": "重要犯罪（不同意性交等・不同意わいせつを除く 4 罪種）",
    "rest": "総数 − 重要犯罪 − 窃盗犯（探索的）",
    "kyoaku3": "凶悪犯から不同意性交等を除く 3 罪種（探索的）",
}
# 重要犯罪から除く 2 罪種と残す 4 罪種（npa.JUYO_CODES の順）。罪名はすべての年で照合する。
SEX_CODES: dict[str, str] = {
    "A-d": r"(強姦|強制性交等|不同意性交等)",
    "E-b-1": r"(強制|不同意)わいせつ",
}
JUYO4_CODES: dict[str, str] = {
    "A-a": r"殺人",
    "A-b": r"強盗",
    "A-c": r"放火",
    "F-28": r"略取誘拐",
}
SOURCE_TEXT = (
    "警察庁「犯罪統計書」（出典：警察庁ウェブサイト）、法務省「犯罪白書」令和 7 年版 資料 1-1・1-2"
    "（出典：法務省ウェブサイト）、総務省統計局「人口推計」（e-Stat）を加工して作成"
)

# validated default categorical palette (dataviz skill, fixed order, never cycled)
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#8e6cc0", "#5d5d5d"]
INK = "#333333"
MUTED = "#8a8a8a"
GRID = "#e5e5e5"

# 判定の比較は浮動小数の丸め誤差（0.25 - 0.15 = 0.0999…）で境界が動かないよう、この桁で丸める。
_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def per_100k(cases: Mapping[int, float], population: Mapping[int, float]) -> dict[int, float]:
    """人口 10 万人当たり。分子と人口の両方がある年だけ。"""
    return {y: v / population[y] * 100_000.0 for y, v in cases.items() if population.get(y)}


def _crosses(a: int, b: int, breaks: Sequence[int]) -> bool:
    lo, hi = min(a, b), max(a, b)
    return any(lo < br <= hi for br in breaks)


def ratio(
    series: Mapping[int, float], base: int, end: int, breaks: Sequence[int] = DEF_BREAKS
) -> float:
    """series[end] / series[base]。定義の断絶をまたげば ValueError、欠けていれば nan。"""
    if _crosses(base, end, breaks):
        msg = f"{base}→{end} crosses a definition break {tuple(breaks)}"
        raise ValueError(msg)
    a, b = series.get(base), series.get(end)
    if a is None or b is None or a == 0:
        return math.nan
    return b / a


def change(
    series: Mapping[int, float], base: int, end: int, breaks: Sequence[int] = DEF_BREAKS
) -> float:
    """base → end の変化率（+0.1 = 10% 増）。"""
    return ratio(series, base, end, breaks) - 1.0


def judge_level(r: float, consistent_max: float, unsupported_above: float) -> str:
    """H1(a)・H2(a) の形: r <= consistent_max 整合、r > unsupported_above 不支持、間は部分的。"""
    if math.isnan(r):
        return "判定不能"
    r = round(r, _DIGITS)
    if r <= consistent_max:
        return "整合"
    if r > unsupported_above:
        return "不支持"
    return "部分的"


def judge_recent(rate: float, band: float = 0.10) -> str:
    """H1(b): rate >= +band 整合、rate <= -band 不支持、間は横ばい。"""
    if math.isnan(rate):
        return "判定不能"
    rate = round(rate, _DIGITS)
    if rate >= band:
        return "整合"
    if rate <= -band:
        return "不支持"
    return "横ばい"


def judge_gap(rate: float, total_rate: float, band_pt: float = 10.0) -> tuple[float, str]:
    """H2(b): (rate − total_rate) をポイントで。>= +band 整合、<= −band 不支持、間は差なし。"""
    pts = (rate - total_rate) * 100.0
    if math.isnan(pts):
        return pts, "判定不能"
    r = round(pts, _DIGITS)
    if r >= band_pt:
        return pts, "整合"
    if r <= -band_pt:
        return pts, "不支持"
    return pts, "差なし"


def latest_edition(offenses: pl.DataFrame, edition_year: Mapping[str, int]) -> pl.DataFrame:
    """全国行のうち、各年について最新の年版（edition_year が最大）の行だけを残す。"""
    nat = offenses.filter(pl.col("unit") == "national").with_columns(
        pl.col("edition").replace_strict(dict(edition_year), return_dtype=pl.Int64).alias("_ey")
    )
    best = nat.group_by("year").agg(pl.col("_ey").max())
    return nat.join(best, on=["year", "_ey"]).drop("_ey")


def offense_series(offenses: pl.DataFrame, code: str, label_pattern: str) -> dict[int, int]:
    """1 罪種の認知件数 {year: 件数}。全行の罪名を照合し、NULL・年の重複は ValueError。"""
    sub = offenses.filter(pl.col("crime_code") == code)
    out: dict[int, int] = {}
    for r in sub.sort("year").iter_rows(named=True):
        label = str(r["crime_label"])
        if not re.search(label_pattern, label):
            msg = f"{code} {r['year']}: label {label!r} does not match {label_pattern!r}"
            raise ValueError(msg)
        if r["recognized_cases"] is None:
            msg = f"{code} {r['year']}: recognized_cases is NULL"
            raise ValueError(msg)
        y = int(r["year"])
        if y in out:
            msg = f"{code} {y}: duplicate year (pick one edition first)"
            raise ValueError(msg)
        out[y] = int(r["recognized_cases"])
    return out


def segments(years: Sequence[int], breaks: Sequence[int] = DEF_BREAKS) -> list[list[int]]:
    """年の列を、定義の断絶の年で切った区間に分ける（図で線を切るため）。"""
    out: list[list[int]] = []
    for y in sorted(years):
        if not out or _crosses(out[-1][-1], y, breaks):
            out.append([])
        out[-1].append(y)
    return out


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    offenses = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_offenses.parquet")
    return panel, offenses


def national_recognized(panel: pl.DataFrame) -> tuple[dict[str, dict[int, float]], dict[int, str]]:
    """全国・group=total の認知件数を category ごとに。年 → source の対応も返す。

    同じ category・年が 2 行あれば停止する。
    """
    sub = panel.filter(
        (pl.col("unit") == "national")
        & (pl.col("group") == "total")
        & (pl.col("metric") == "recognized_cases")
        & pl.col("source").is_in(list(SOURCE_LABEL))
    )
    out: dict[str, dict[int, float]] = {}
    src: dict[int, str] = {}
    for r in sub.sort("category", "year").iter_rows(named=True):
        s = out.setdefault(str(r["category"]), {})
        y = int(r["year"])
        if y in s:
            msg = f"{r['category']} {y}: two rows in the mart"
            raise ValueError(msg)
        s[y] = float(r["value"])
        if src.setdefault(y, str(r["source"])) != r["source"]:
            msg = f"{y}: categories come from different sources"
            raise ValueError(msg)
    return out, src


def population_total(panel: pl.DataFrame) -> dict[int, float]:
    sub = panel.filter(
        (pl.col("source") == "estat_jinsui")
        & (pl.col("category") == "all")
        & (pl.col("group") == "total")
        & (pl.col("metric") == "population")
    )
    return {int(r["year"]): float(r["value"]) for r in sub.iter_rows(named=True)}


# ---- figures -------------------------------------------------------------------------------------


def _style(ax: Any) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _plt() -> Any:
    import logging

    import matplotlib

    matplotlib.use("Agg")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    matplotlib.rcParams["font.family"] = ["Hiragino Sans", "Noto Sans CJK JP", "sans-serif"]
    import matplotlib.pyplot as plt

    return plt


def _thousands() -> Any:
    from matplotlib.ticker import FuncFormatter

    return FuncFormatter(lambda v, _pos: f"{v:,.0f}" if v >= 100 else f"{v:g}")


def _plot_segmented(ax: Any, s: Mapping[int, float], color: str, label: str, scale: float) -> None:
    for i, seg in enumerate(segments(list(s))):
        ax.plot(
            seg,
            [s[y] / scale for y in seg],
            color=color,
            linewidth=1.8,
            label=label if i == 0 else None,
        )


def _mark_breaks(ax: Any) -> None:
    for br in DEF_BREAKS:
        ax.axvline(br - 0.5, color=MUTED, linewidth=0.7, linestyle=":")
    ax.axvline(SOURCE_SWITCH - 0.5, color=MUTED, linewidth=0.7, linestyle="--")
    ax.axvspan(1945.5, 1971.5, color="#f4f4f4", zorder=0)


REFORMS = ((2017, "2017 改正"), (2023, "2023 改正"))
REFORM_COLOR = "#b04040"


def _mark_reforms(ax: Any, y_frac: float) -> None:
    """性犯罪の刑法改正の年（2017・2023）に縦の破線とラベルを入れる。"""
    for yr, text in REFORMS:
        ax.axvline(yr, color=REFORM_COLOR, linewidth=0.7, linestyle="--")
        ax.annotate(
            text,
            (yr, y_frac),
            xycoords=ax.get_xaxis_transform(),
            fontsize=6.5,
            color=REFORM_COLOR,
            ha="right",
            va="bottom",
            rotation=90,
        )


def fig_longterm(
    top: Mapping[str, Mapping[int, float]],
    bottom: Mapping[str, Mapping[int, float]],
    path: Path,
    title: str,
    ylabels: tuple[str, str],
    scales: tuple[float, float],
) -> None:
    """1946–2025 の 2 段の折れ線。定義の断絶（1955/56・1965/66）で線を切る。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 6.4), sharex=True)
    color_i = 0
    for ax, group, ylabel, scale in zip(axes, (top, bottom), ylabels, scales, strict=True):
        for name, s in group.items():
            _plot_segmented(ax, s, SERIES[color_i], name, scale)
            color_i += 1
        _mark_breaks(ax)
        ax.set_ylabel(ylabel, fontsize=8, color=INK)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(_thousands())
        ax.legend(fontsize=7, frameon=False, loc="lower left")
        _style(ax)
    _mark_reforms(axes[1], 0.05)
    axes[0].set_title(title, fontsize=10, color=INK, loc="left")
    ymax = axes[0].get_ylim()[1]
    for x, text in (
        (1950.5, "触法少年を含む"),
        (1961, "業過を含まない"),
        (1981, "犯罪白書"),
        (2010.5, "犯罪統計書"),
    ):
        axes[0].annotate(text, (x, ymax * 0.97), fontsize=6.5, color=MUTED, ha="center", va="top")
    axes[1].set_xlabel("年（n = 80 年、1946–2025）", fontsize=8, color=INK)
    fig.text(
        0.01,
        0.035,
        "点線 = 定義の断絶（線を切った）。破線 = 出典の切り替え（重複年で一致）。"
        "赤の破線 = 性犯罪の刑法改正（2017・2023 年）。\n"
        "灰色の帯 = 人口推計が沖縄県を含まない年（件数の系列が含むかは未確認）。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_categories_log(series: Mapping[str, Mapping[int, float]], path: Path) -> None:
    """1996–2025 の罪種別 人口 10 万人当たり認知件数（対数軸）。起点 4 年と刑法改正の年を示す。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    ends: list[tuple[float, str, str]] = []
    for (name, s), color in zip(series.items(), SERIES, strict=False):
        xs = sorted(y for y in s if y >= SOURCE_SWITCH)
        dashed = name.startswith("それ以外の刑法犯")
        ax.plot(
            xs,
            [s[x] for x in xs],
            color=color,
            linewidth=1.4 if dashed else 1.8,
            linestyle=(0, (4, 3)) if dashed else "-",
            marker=None if dashed else "o",
            markersize=2.5,
            zorder=3 if dashed else 2,
        )
        ends.append((s[xs[-1]], name, color))
    ax.set_yscale("log")
    for y0 in STARTS:
        ax.axvline(y0, color=MUTED, linewidth=0.6, linestyle=":")
    _mark_reforms(ax, 0.45)
    ends.sort()
    last = 0.0
    for y_end, name, color in ends:
        y_lab = max(y_end, last * 1.25) if last else y_end
        last = y_lab
        ax.annotate(
            name,
            (END_YEAR, y_lab),
            xytext=(4, 0),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )
    ax.set_xlim(1995, 2025.5)
    ax.set_ylabel("人口 10 万人当たり認知件数（件、対数軸）", fontsize=8, color=INK)
    ax.set_xlabel("年（n = 30 年、1996–2025。点線 = 起点 2002・2012・2019・2021）", fontsize=8)
    ax.set_title(
        "罪種別の人口 10 万人当たり認知件数（全国、1996–2025、対数軸）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    _style(ax)
    fig.text(
        0.01,
        0.01,
        f"出典: {SOURCE_TEXT.split('、法務省')[0]}、総務省統計局「人口推計」"
        "（e-Stat）を加工して作成",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.03, 0.80, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _fmt_pct(x: float) -> str:
    return "–" if math.isnan(x) else f"{x:+.1%}"


def _starts_table(series: Mapping[str, Mapping[int, float]], unit: str) -> None:
    print(f"| 区分（{unit}） | " + " | ".join(f"{y}→{END_YEAR}" for y in STARTS) + " |")
    print("|---|" + "---|" * len(STARTS))
    for name, s in series.items():
        cells = [
            f"{ratio(s, y, END_YEAR):.3f}（{_fmt_pct(change(s, y, END_YEAR))}）" for y in STARTS
        ]
        print(f"| {name} | " + " | ".join(cells) + " |")


def _year_table(series: Mapping[str, Mapping[int, float]], years: Sequence[int], fmt: str) -> None:
    print("| 区分 | " + " | ".join(str(y) for y in years) + " |")
    print("|---|" + "---|" * len(years))
    for name, s in series.items():
        print(
            f"| {name} | " + " | ".join(fmt.format(s[y]) if y in s else "–" for y in years) + " |"
        )


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, offenses = load(args.data_dir)
    fig_dir: Path = args.fig_dir

    rec, src_of_year = national_recognized(panel)
    pop = population_total(panel)

    # 重要犯罪の罪種別（犯罪統計書、1996–2025）。最新年版を採り、罪名を照合。
    edition_year = {k: e.year for k, e in npa.EDITIONS.items()}
    off = latest_edition(offenses, edition_year)
    by_code = {c: offense_series(off, c, p) for c, p in {**JUYO4_CODES, **SEX_CODES}.items()}
    npa_years = sorted(by_code["A-a"])
    juyo4 = {y: float(sum(by_code[c][y] for c in JUYO4_CODES)) for y in npa_years}
    # 検算: 4 罪種 ＋ 性犯罪 2 罪種 = mart の重要犯罪（全年）
    for y in npa_years:
        six = juyo4[y] + sum(by_code[c][y] for c in SEX_CODES)
        if six != rec["juyo"][y]:
            msg = f"{y}: 6 罪種の合計 {six} が mart の重要犯罪 {rec['juyo'][y]} と一致しない"
            raise ValueError(msg)
    rec["juyo4"] = juyo4
    # 探索的: 凶悪犯から不同意性交等を除いた 3 罪種（殺人＋強盗＋放火）。凶悪犯 = 4 罪種を検算。
    kyoaku3 = {y: float(sum(by_code[c][y] for c in ("A-a", "A-b", "A-c"))) for y in npa_years}
    for y in npa_years:
        if kyoaku3[y] + by_code["A-d"][y] != rec["kyoaku"][y]:
            msg = f"{y}: 殺人＋強盗＋放火＋不同意性交等 が mart の凶悪犯と一致しない"
            raise ValueError(msg)
    rec["kyoaku3"] = kyoaku3
    rec["rest"] = {
        y: rec["penal_code"][y] - rec["juyo"][y] - rec["theft"][y] for y in rec["penal_code"]
    }
    rate = {k: per_100k(v, pop) for k, v in rec.items()}

    print("# R1 刑法犯 認知件数の推移と罪種別の推移（2026-11-29）")
    print(f"crime_japan_panel {panel.height} rows, hanzai_tokei_offenses {offenses.height} rows")

    # ---- データの範囲
    print("\n## データの範囲（全国、group = total、認知件数）")
    print("| source | 年 | 年数 | category |")
    print("|---|---|---|---|")
    for s in SOURCE_LABEL:
        ys = sorted(y for y, v in src_of_year.items() if v == s)
        cats = sorted(
            k for k, v in rec.items() if k not in ("juyo4", "rest", "kyoaku3") and ys[0] in v
        )
        print(f"| {s} | {ys[0]}–{ys[-1]} | {len(ys)} | {', '.join(cats)} |")
    py = sorted(pop)
    print(f"| estat_jinsui（総人口） | {py[0]}–{py[-1]} | {len(py)} | all（population） |")
    missing = [
        (k, y)
        for k in ("penal_code", "juyo", "theft", "other_penal", "kyoaku")
        for y in range(1946, END_YEAR + 1)
        if y not in rec[k]
    ]
    print(f"欠けている (category, year): {missing or 'なし'}")
    print(
        f"重要犯罪の罪種別（犯罪統計書 表 3、各年の最新年版）: {npa_years[0]}–{npa_years[-1]}、"
        f"採用した年版 {sorted(set(off['edition'].to_list()))}"
    )
    print(
        "検算: 殺人＋強盗＋放火＋略取誘拐・人身売買＋不同意性交等＋不同意わいせつ"
        " = mart の重要犯罪（30 年すべて一致）"
    )
    labels = (
        off.filter(pl.col("crime_code").is_in(list(SEX_CODES)))
        .group_by("crime_code", "crime_label")
        .agg(pl.col("year").min().alias("y0"), pl.col("year").max().alias("y1"))
        .sort("crime_code", "y0")
    )
    for r in labels.iter_rows(named=True):
        print(
            f"- {r['crime_code']} 「{r['crime_label']}」: {r['y0']}–{r['y1']} 年"
            "（採用した年版の見出しの表記。その年の罪名ではない）"
        )

    key_years = [2002, 2012, 2019, 2020, 2021, 2022, 2023, 2024, 2025]
    main_cats = ["penal_code", "juyo", "theft", "other_penal", "kyoaku", "juyo4", "kyoaku3", "rest"]
    print("\n## 認知件数（件）")
    _year_table({CATEGORY_LABEL[k]: rec[k] for k in main_cats}, key_years, "{:,.0f}")
    print("\n## 人口 10 万人当たり認知件数（件）")
    _year_table({CATEGORY_LABEL[k]: rate[k] for k in main_cats}, key_years, "{:,.2f}")
    print("\n総人口（人）: " + ", ".join(f"{y} {pop[y]:,.0f}" for y in key_years))

    # ---- H1
    pc = rate["penal_code"]
    h1a = ratio(pc, 2002, END_YEAR)
    h1b = change(pc, 2021, END_YEAR)
    print("\n## H1 刑法犯総数（人口 10 万人当たり認知件数）")
    print(
        f"- H1(a) {END_YEAR}/2002 = {pc[END_YEAR]:.2f} / {pc[2002]:.2f} = {h1a:.4f} "
        f"→ {judge_level(h1a, 0.5, 0.7)}（<= 0.5 整合、> 0.7 不支持）"
    )
    print(
        f"- H1(b) 2021→{END_YEAR} = {pc[2021]:.2f} → {pc[END_YEAR]:.2f}、{h1b:+.2%} "
        f"→ {judge_recent(h1b)}（>= +10% 整合、±10% 未満 横ばい、<= −10% 不支持）"
    )
    print("\n4 起点から 2025 年までの比（括弧内は変化率）")
    _starts_table({"刑法犯総数 人口当たり": pc, "刑法犯総数 件数": rec["penal_code"]}, "比")

    # ---- H2
    print("\n## H2 重要犯罪（人口 10 万人当たり認知件数）")
    jy = rate["juyo"]
    h2a = ratio(jy, 2002, END_YEAR)
    print(
        f"- H2(a) {END_YEAR}/2002 = {jy[END_YEAR]:.3f} / {jy[2002]:.3f} = {h2a:.4f} "
        f"→ {judge_level(h2a, 0.7, 0.9)}（<= 0.7 整合、> 0.9 不支持）"
    )
    need = rec["juyo"][END_YEAR] / (0.7 * jy[2002]) * 100_000.0
    print(
        f"  参考: 件数の比 {ratio(rec['juyo'], 2002, END_YEAR):.4f}。"
        "人口当たりの比が 0.7 以下になるのは "
        f"2025 年の総人口が {need:,.0f} 人以上の場合（推計値 {pop[END_YEAR]:,.0f} 人、"
        f"差 {need / pop[END_YEAR] - 1:+.2%}）"
    )
    print(f"\n- H2(b) 2021→{END_YEAR} の増加率（人口当たり）")
    total_b = change(pc, 2021, END_YEAR)
    print("| 区分 | 2021 | 2025 | 増加率 | 刑法犯総数との差（pt） | 判定（重要犯罪の行のみ） |")
    print("|---|---|---|---|---|---|")
    for k in ("juyo", "theft", "other_penal", "penal_code", "rest"):
        g = change(rate[k], 2021, END_YEAR)
        pts, verdict = judge_gap(g, total_b)
        shown = verdict if k == "juyo" else ""
        print(
            f"| {CATEGORY_LABEL[k]} | {rate[k][2021]:.2f} | {rate[k][END_YEAR]:.2f} | {g:+.2%} "
            f"| {pts:+.1f} | {shown} |"
        )
    print("（判定: 重要犯罪 − 刑法犯総数 >= +10pt 整合、<= −10pt 不支持、間は差なし）")

    print("\n4 起点から 2025 年までの比（人口当たり、括弧内は変化率）")
    _starts_table({CATEGORY_LABEL[k]: rate[k] for k in main_cats}, "人口当たり")
    print("\n4 起点から 2025 年までの比（件数、括弧内は変化率）")
    _starts_table({CATEGORY_LABEL[k]: rec[k] for k in main_cats}, "件数")

    # ---- 頑健性
    print("\n## 頑健性（事前リスト）: H2(a)(b) を別の区分で再計算")
    print("| 区分 | (a) 2025/2002 | (a) 判定 | (b) 2021→2025 | (b) 総数との差（pt） | (b) 判定 |")
    print("|---|---|---|---|---|---|")
    for k in ("juyo", "juyo4", "kyoaku", "kyoaku3"):
        a = ratio(rate[k], 2002, END_YEAR)
        g = change(rate[k], 2021, END_YEAR)
        pts, verdict = judge_gap(g, total_b)
        print(
            f"| {CATEGORY_LABEL[k]} | {a:.4f} | {judge_level(a, 0.7, 0.9)} | {g:+.2%} "
            f"| {pts:+.1f} | {verdict} |"
        )

    print("\n重要犯罪の罪種別 認知件数（件）と 2021→2025・2002→2025 の変化率")
    names = {
        "A-a": "殺人",
        "A-b": "強盗",
        "A-c": "放火",
        "F-28": "略取誘拐・人身売買",
        "A-d": "不同意性交等（2016 以前 強姦、2017–2022 強制性交等）",
        "E-b-1": "不同意わいせつ（2022 以前 強制わいせつ）",
    }
    code_series = {names[c]: {y: float(v) for y, v in by_code[c].items()} for c in names}
    _year_table(code_series, key_years, "{:,.0f}")
    for n, cnt in code_series.items():
        per = per_100k(cnt, pop)
        print(
            f"- {n}: 2021→2025 件数 {_fmt_pct(change(cnt, 2021, END_YEAR))}"
            f"（人口当たり {_fmt_pct(change(per, 2021, END_YEAR))}）、"
            f"2002→2025 件数 {_fmt_pct(change(cnt, 2002, END_YEAR))}"
        )
    sex = {y: rec["juyo"][y] - juyo4[y] for y in npa_years}
    for y in (2002, 2021, 2022, 2023, 2024, 2025):
        print(f"- 重要犯罪に占める性犯罪 2 罪種の割合 {y}: {sex[y] / rec['juyo'][y]:.1%}")
    d_juyo = rec["juyo"][END_YEAR] - rec["juyo"][2021]
    d_sex = sex[END_YEAR] - sex[2021]
    print(
        f"- 2021→2025 の重要犯罪の増加 {d_juyo:,.0f} 件のうち 性犯罪 2 罪種 {d_sex:,.0f} 件"
        f"（{d_sex / d_juyo:.1%}）"
    )

    # ---- 感度（探索的、事前リストにない）: 2023 年の新設罪種を刑法犯総数から除く
    print("\n## 感度（探索的、事前リストにない）: 2023 年に新設され刑法犯総数に入った罪種を除く")
    new_codes = {"E-c": r"性的姿態撮影等処罰法", "E-b-4": r"面会要求等"}
    existing = off.filter(pl.col("recognized_cases").is_not_null())
    new_by_code = {c: offense_series(existing, c, p) for c, p in new_codes.items()}
    e_parts = {c: offense_series(off, c, p) for c, p in {"E": r"風俗犯", "E-a": r"賭博"}.items()}
    eb = offense_series(off, "E-b", r"わいせつ")
    for y in sorted(new_by_code["E-c"]):
        if e_parts["E"][y] != e_parts["E-a"][y] + eb[y] + new_by_code["E-c"][y]:
            msg = f"{y}: 風俗犯 ≠ 賭博＋わいせつ＋性的姿態撮影等処罰法"
            raise ValueError(msg)
    print(
        "検算: 風俗犯 = 賭博＋わいせつ＋性的姿態撮影等処罰法"
        "（新設以降の各年。わいせつは面会要求等を含む）"
    )
    new_total = {
        y: float(sum(s.get(y, 0) for s in new_by_code.values()))
        for y in sorted({y for s in new_by_code.values() for y in s})
    }
    for y, v in new_total.items():
        print(
            f"- {y}: 新設 2 罪種 {v:,.0f} 件（刑法犯総数の {v / rec['penal_code'][y]:.2%}）"
            f"、内訳 " + "、".join(f"{c} {new_by_code[c].get(y, 0):,}" for c in new_codes)
        )
    pc_adj = {y: v - new_total.get(y, 0.0) for y, v in rec["penal_code"].items()}
    pc_adj_rate = per_100k(pc_adj, pop)
    adj_b = change(pc_adj_rate, 2021, END_YEAR)
    print(
        f"- H1(b) 再計算: 2021→2025 {adj_b:+.2%} → {judge_recent(adj_b)}"
        f"（主仕様 {h1b:+.2%}）。H1(a) 再計算: {ratio(pc_adj_rate, 2002, END_YEAR):.4f} "
        f"→ {judge_level(ratio(pc_adj_rate, 2002, END_YEAR), 0.5, 0.7)}"
    )
    for k in ("juyo", "juyo4"):
        pts, verdict = judge_gap(change(rate[k], 2021, END_YEAR), adj_b)
        print(
            f"- H2(b) 再計算（総数側を置き換え）: {CATEGORY_LABEL[k]} 差 {pts:+.1f}pt → {verdict}"
        )

    # ---- 長期
    print("\n## 長期推移 1946–2025（人口 10 万人当たり認知件数、件数）")
    print("定義の断絶 1955/56・1965/66 をまたぐ増減率は出さない。区間ごとの最大・最小のみ。")
    long_cats = ("penal_code", "juyo", "theft")
    print("| 区間（source） | 区分 | 最大（年） | 最小（年） | 件数 最大（年） | 件数 最小（年） |")
    print("|---|---|---|---|---|---|")
    for src in SOURCE_LABEL:
        ys = [y for y, v in src_of_year.items() if v == src]
        for k in long_cats:
            rs = {y: rate[k][y] for y in ys}
            cs = {y: rec[k][y] for y in ys}
            rmax, rmin = max(rs, key=rs.__getitem__), min(rs, key=rs.__getitem__)
            cmax, cmin = max(cs, key=cs.__getitem__), min(cs, key=cs.__getitem__)
            print(
                f"| {SOURCE_LABEL[src]} | {CATEGORY_LABEL[k]} | {rs[rmax]:,.1f}（{rmax}） "
                f"| {rs[rmin]:,.1f}（{rmin}） | {cs[cmax]:,.0f}（{cmax}） "
                f"| {cs[cmin]:,.0f}（{cmin}） |"
            )
    cont = [y for y in rate["penal_code"] if y >= DEF_BREAKS[-1]]
    for k in long_cats:
        rs = {y: rate[k][y] for y in cont}
        cs = {y: rec[k][y] for y in cont}
        rmin, cmin = min(rs, key=rs.__getitem__), min(cs, key=cs.__getitem__)
        print(
            f"- 1966–2025（同じ定義）の {CATEGORY_LABEL[k]} の最小: 人口当たり {rmin} 年 "
            f"{rs[rmin]:,.1f}、件数 {cmin} 年 {cs[cmin]:,.0f}"
        )
    print("\n年次表（人口 10 万人当たり / 件数）")
    print(
        "| 年 | source | 刑法犯総数 率 | 重要犯罪 率 | 窃盗犯 率 "
        "| 刑法犯総数 件数 | 重要犯罪 件数 | 窃盗犯 件数 | 総人口 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for y in sorted(rate["penal_code"]):
        print(
            f"| {y} | {src_of_year[y]} | {rate['penal_code'][y]:,.1f} | {rate['juyo'][y]:,.2f} "
            f"| {rate['theft'][y]:,.1f} | {rec['penal_code'][y]:,.0f} | {rec['juyo'][y]:,.0f} "
            f"| {rec['theft'][y]:,.0f} | {pop[y]:,.0f} |"
        )

    # ---- figures
    fig_longterm(
        {"刑法犯総数": rate["penal_code"], "窃盗犯": rate["theft"]},
        {"重要犯罪": rate["juyo"]},
        fig_dir / "r1_longterm_rate.png",
        "人口 10 万人当たり刑法犯認知件数（全国、1946–2025）",
        ("件 / 人口 10 万人", "件 / 人口 10 万人"),
        (1.0, 1.0),
    )
    fig_longterm(
        {"刑法犯総数": rec["penal_code"], "窃盗犯": rec["theft"]},
        {"重要犯罪": rec["juyo"]},
        fig_dir / "r1_longterm_count.png",
        "刑法犯認知件数（全国、1946–2025、人口で割らない値）",
        ("万件", "件"),
        (10_000.0, 1.0),
    )
    fig_categories_log(
        {
            "刑法犯総数": rate["penal_code"],
            "窃盗犯": rate["theft"],
            "それ以外の刑法犯（破線）": rate["other_penal"],
            "重要犯罪": rate["juyo"],
            "重要犯罪（性犯罪 2 罪種を除く）": rate["juyo4"],
            "凶悪犯（不同意性交等を含む）": rate["kyoaku"],
        },
        fig_dir / "r1_categories_log.png",
    )
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r1_*.png"))))


if __name__ == "__main__":
    main()
