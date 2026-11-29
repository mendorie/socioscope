"""R2: 在留外国人数と外国人の刑法犯検挙人員の推移（H3 の判定、記述のみ）。

事前登録: design/themes/crime-japan.md（2026-11-28）。追記 2026-11-28（H3 は実装者がソース調査で
  数値に触れた後の状態）・2026-11-29 は判定基準を変えていない。
  H3  外国人の刑法犯検挙人員（来日外国人＋その他の外国人）÷ 在留外国人数（年末）の 2012 → 2025 の比:
      <= 0.9 整合、>= 1.1 不支持、間は横ばい。
  併記 (1) 刑法犯検挙人員の総数に占める外国人の割合（来日＋その他、来日のみ、その他のみ。
           1996–2025）。
       (2) 来日外国人のみの版（分母は同じ在留外国人数。母集団が一致しない）。
       (3) 分母に訪日外客数を加えた版 → 訪日外客数・平均滞在日数のソースが未採用のため計算しない。
  起点 2019・2021 の比は併記のみ（判定に使わない）。
  探索的（事前登録外）: 検挙件数で見た同じ比、特別法犯の別掲、2025 年の分母を 2024・2025 年末の
  平均にした比、短期滞在者を分母に加えた場合に判定が変わる条件（算術のみ）。

R3（H4）の範囲に入らないよう、日本人の人口当たり検挙人員は計算しない。全体の検挙人員は件数の推移のみ。
国籍別の値は扱わない。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と
data/staged/npa/hanzai_tokei_foreign.parquet（mart の値の照合のみ）。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r2_foreign \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（annual, add, per_resident, shares, ratio_between, judge_h3, last_year_above）は
tests/test_analysis_r2.py で検証する。比・変化率・人口当たりの計算と図の様式は R1 のものを使う。
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan import npa
from theme_crime_japan.analysis.a20261129_r1_trend import (
    _DIGITS,
    INK,
    MUTED,
    SERIES,
    _fmt_pct,
    _plt,
    _style,
    _thousands,
    change,
    per_100k,
    ratio,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

BASE_YEAR = 2012  # 在留管理制度（2012 年 7 月）以降の最初の年末。事前登録の起点
END_YEAR = 2025
# 併記のみ（判定に使わない）。テーマ規約の 4 起点（2002・2012・2019・2021）に倣う。H3 の事前登録外。
# 率は 2011 年以前の分母（在留外国人数）が無いので 2002 起点を出せない。
# 件数と割合だけ 2002 起点も出す
SIDE_STARTS = (2019, 2021)
COUNT_STARTS = (2002, BASE_YEAR, *SIDE_STARTS)
H3_YEARS = tuple(range(BASE_YEAR, END_YEAR + 1))
NPA_YEARS = tuple(range(1996, END_YEAR + 1))
COVID = (2020, 2022)  # 入国制限の年（図の帯と本文の記述）
# 平成 17・23 年版の外国人の表の注「特別法犯の検挙件数、検挙人員は、それぞれ送致件数、送致人員」
SOUSHI_EDITIONS = ("H17", "H23")

NPA = "npa_hanzai_tokei"
ZAIRYU = "estat_zairyu"
GROUP_LABEL = {
    "foreign": "外国人（来日＋その他）",
    "foreign_rainichi": "来日外国人",
    "foreign_other": "その他の外国人",
}
SOURCE_TEXT = (
    "警察庁「犯罪統計書」（出典：警察庁ウェブサイト）、出入国在留管理庁「在留外国人統計」"
    "（政府統計の総合窓口 e-Stat）を加工して作成"
)


# ---- pure helpers -------------------------------------------------------------------------------


def annual(
    panel: pl.DataFrame,
    *,
    category: str,
    group: str,
    metric: str,
    source: str,
    years: Sequence[int],
) -> dict[int, float]:
    """全国の 1 系列 {year: value}。years のどれかが欠けるか、同じ年が 2 行あれば ValueError。"""
    sub = panel.filter(
        (pl.col("unit") == "national")
        & (pl.col("category") == category)
        & (pl.col("group") == group)
        & (pl.col("metric") == metric)
        & (pl.col("source") == source)
    )
    out: dict[int, float] = {}
    for r in sub.sort("year").iter_rows(named=True):
        y = int(r["year"])
        if y in out:
            msg = f"{category}/{group}/{metric} {y}: duplicate year"
            raise ValueError(msg)
        out[y] = float(r["value"])
    missing = [y for y in years if y not in out]
    if missing:
        msg = f"{category}/{group}/{metric}: missing years {missing}"
        raise ValueError(msg)
    return {y: out[y] for y in years}


def _require(series: Mapping[int, float], years: Sequence[int], name: str) -> None:
    missing = [y for y in years if y not in series]
    if missing:
        msg = f"{name}: missing years {missing}"
        raise ValueError(msg)


def add(a: Mapping[int, float], b: Mapping[int, float], years: Sequence[int]) -> dict[int, float]:
    """a + b の年次系列。どちらかで年が欠ければ ValueError。"""
    _require(a, years, "add(a)")
    _require(b, years, "add(b)")
    return {y: a[y] + b[y] for y in years}


def per_resident(
    num: Mapping[int, float], den: Mapping[int, float], years: Sequence[int]
) -> dict[int, float]:
    """在留外国人 10 万人当たり。分子・分母のどちらかで年が欠けるか分母が 0 なら ValueError。"""
    _require(num, years, "numerator")
    _require(den, years, "denominator")
    if any(den[y] <= 0 for y in years):
        msg = "denominator must be positive"
        raise ValueError(msg)
    return per_100k({y: num[y] for y in years}, {y: den[y] for y in years})


def shares(
    part: Mapping[int, float], total: Mapping[int, float], years: Sequence[int]
) -> dict[int, float]:
    """part / total（0〜1）。年の欠け、total <= 0、part > total は ValueError。"""
    _require(part, years, "part")
    _require(total, years, "total")
    out: dict[int, float] = {}
    for y in years:
        if total[y] <= 0 or part[y] > total[y]:
            msg = f"{y}: share needs 0 < total and part <= total ({part[y]} / {total[y]})"
            raise ValueError(msg)
        out[y] = part[y] / total[y]
    return out


def ratio_between(series: Mapping[int, float], base: int, end: int) -> float:
    """series[end] / series[base]。どちらかの年が欠けていれば ValueError（nan で通さない）。"""
    _require(series, (base, end), "ratio_between")
    return ratio(series, base, end, breaks=())


def judge_h3(r: float) -> str:
    """H3: r <= 0.9 整合（人口当たりでは低下）、r >= 1.1 不支持、間は横ばい。"""
    if math.isnan(r):
        return "判定不能"
    r = round(r, _DIGITS)
    if r <= 0.9:
        return "整合"
    if r >= 1.1:
        return "不支持"
    return "横ばい"


def last_year_above(series: Mapping[int, float], year: int) -> int | None:
    """year より前で、series[year] より大きい値を持つ最も近い年（無ければ None）。"""
    v = series[year]
    earlier = [y for y in series if y < year and series[y] > v]
    return max(earlier) if earlier else None


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    staged = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_foreign.parquet")
    return panel, staged


def staged_latest(staged: pl.DataFrame) -> pl.DataFrame:
    """年次別 外国人の表を、各年について最新の年版だけに絞る。"""
    ey = {k: e.year for k, e in npa.EDITIONS.items()}
    df = staged.with_columns(
        pl.col("edition").replace_strict(ey, return_dtype=pl.Int64).alias("_ey")
    )
    best = df.group_by("year").agg(pl.col("_ey").max())
    return df.join(best, on=["year", "_ey"]).drop("_ey")


# ---- figures -------------------------------------------------------------------------------------


def _color(name: str) -> str:
    """系列名から色を決める（3 枚の図で同じ集団に同じ色）。"""
    if "来日＋その他" in name:
        return SERIES[6]
    if name.startswith("在留外国人数"):
        return SERIES[0]
    if "来日" in name:
        return SERIES[1]
    if "その他" in name:
        return SERIES[2]
    return MUTED


def _covid_band(ax: Any) -> None:
    ax.axvspan(COVID[0] - 0.5, COVID[1] + 0.5, color="#f1f1f1", zorder=0)


def fig_h3(
    index: Mapping[str, Mapping[int, float]],
    rates: Mapping[str, Mapping[int, float]],
    path: Path,
) -> None:
    """2012–2025。上段: 2012 = 1 の指数。下段: 在留外国人 10 万人当たり刑法犯検挙人員。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 7.0), sharex=True)
    ax = axes[0]
    for name, s in index.items():
        color = _color(name)
        xs = sorted(s)
        dashed = name.startswith("全体")
        ax.plot(
            xs,
            [s[x] for x in xs],
            color=MUTED if dashed else color,
            linewidth=1.4 if dashed else 1.8,
            linestyle=(0, (4, 3)) if dashed else "-",
            marker=None if dashed else "o",
            markersize=2.5,
            label=name,
        )
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    _covid_band(ax)
    ax.set_ylabel(f"指数（{BASE_YEAR} 年 = 1）", fontsize=8, color=INK)
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    ax.set_title(
        f"在留外国人数と外国人の刑法犯検挙人員（全国、{BASE_YEAR}–{END_YEAR}）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    _style(ax)

    ax = axes[1]
    for name, s in rates.items():
        color = _color(name)
        xs = sorted(s)
        ax.plot(xs, [s[x] for x in xs], color=color, linewidth=1.8, marker="o", markersize=2.5)
        r = ratio_between(s, BASE_YEAR, END_YEAR)
        ax.annotate(
            f"{name}\n{BASE_YEAR}→{END_YEAR} 比 {r:.3f}",
            (END_YEAR, s[END_YEAR]),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )
    _covid_band(ax)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(_thousands())
    ax.set_ylabel("在留外国人 10 万人当たり 刑法犯検挙人員（人）", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年（n = {len(H3_YEARS)} 年、{BASE_YEAR}–{END_YEAR}。"
        "灰色の帯 = 2020–2022 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    ax.set_xlim(BASE_YEAR - 0.5, END_YEAR + 0.5)
    _style(ax)
    fig.text(
        0.01,
        0.045,
        "分子は年間の検挙人員、分母は各年 12 月末の在留外国人数（中長期在留者＋特別永住者。"
        "短期滞在者・在留資格のない者を含まない）。\n"
        "来日外国人は短期滞在者を含み永住者等を除くため、分母と母集団が一致しない。"
        "全体の検挙人員（破線）は日本人を含む件数の指数で、人口では割っていない。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.08, 0.80, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_share(series: Mapping[str, Mapping[int, float]], path: Path) -> None:
    """1996–2025 の刑法犯検挙人員の総数に占める外国人の割合（%）。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    for name, s in series.items():
        color = _color(name)
        xs = sorted(s)
        ax.plot(
            xs, [s[x] * 100 for x in xs], color=color, linewidth=1.8, marker="o", markersize=2.5
        )
        ax.annotate(
            f"{name} {s[END_YEAR]:.1%}",
            (END_YEAR, s[END_YEAR] * 100),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )
    _covid_band(ax)
    ax.axvline(BASE_YEAR, color=MUTED, linewidth=0.6, linestyle=":")
    ax.set_ylim(bottom=0)
    ax.set_xlim(1995.5, END_YEAR + 0.5)
    ax.set_ylabel("刑法犯検挙人員の総数に占める割合（%）", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年（n = {len(NPA_YEARS)} 年、1996–{END_YEAR}。点線 = {BASE_YEAR} 年、\n"
        "灰色の帯 = 2020–2022 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    ax.set_title(
        f"刑法犯検挙人員に占める外国人の割合（全国、1996–{END_YEAR}）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    _style(ax)
    fig.text(
        0.01,
        0.01,
        "出典: 警察庁「犯罪統計書」（出典：警察庁ウェブサイト）を加工して作成",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.03, 0.80, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_counts(
    penal: Mapping[str, Mapping[int, float]],
    special: Mapping[str, Mapping[int, float]],
    path: Path,
) -> None:
    """1996–2025 の外国人の検挙人員（人）。上段: 刑法犯、下段: 特別法犯（別掲）。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 6.4), sharex=True)
    for ax, group, title in zip(
        axes,
        (penal, special),
        ("刑法犯", "特別法犯（交通法令違反を除く、別掲）"),
        strict=True,
    ):
        for name, s in group.items():
            color = _color(name)
            xs = sorted(s)
            ax.plot(xs, [s[x] for x in xs], color=color, linewidth=1.8, label=name)
        _covid_band(ax)
        ax.axvline(BASE_YEAR, color=MUTED, linewidth=0.6, linestyle=":")
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(_thousands())
        ax.set_ylabel(f"{title}\n検挙人員（人）", fontsize=8, color=INK)
        ax.legend(fontsize=7, frameon=False, loc="upper right")
        _style(ax)
    axes[1].axvspan(1995.5, 2008.5, color="#e8eef7", zorder=0)
    axes[1].annotate(
        "1996–2008 年は送致人員（平成 17・23 年版の注）",
        (2002, 0.04),
        xycoords=axes[1].get_xaxis_transform(),
        fontsize=6.5,
        color=MUTED,
        ha="center",
    )
    axes[0].set_title(
        f"外国人の検挙人員（全国、1996–{END_YEAR}、人口で割らない値）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    axes[1].set_xlabel(
        f"年（n = {len(NPA_YEARS)} 年。点線 = {BASE_YEAR} 年、"
        "灰色の帯 = 2020–2022 年、入国制限の時期）",
        fontsize=8,
        color=INK,
    )
    axes[1].set_xlim(1995.5, END_YEAR + 0.5)
    fig.text(
        0.01,
        0.01,
        "出典: 警察庁「犯罪統計書」（出典：警察庁ウェブサイト）を加工して作成",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _table(
    series: Mapping[str, Mapping[int, float]],
    years: Sequence[int],
    fmt: str | Sequence[str],
    head: str = "年",
) -> None:
    """行 = 年、列 = 系列（年数が多いので R1 と縦横を入れ替える）。fmt は列ごとに渡せる。"""
    fmts = [fmt] * len(series) if isinstance(fmt, str) else list(fmt)
    print(f"| {head} | " + " | ".join(series) + " |")
    print("|---|" + "---|" * len(series))
    for y in years:
        cells = [
            f.format(s[y]) if y in s else "–" for s, f in zip(series.values(), fmts, strict=True)
        ]
        print(f"| {y} | " + " | ".join(cells) + " |")


def _starts(
    series: Mapping[str, Mapping[int, float]], starts: Sequence[int] = (BASE_YEAR, *SIDE_STARTS)
) -> None:
    print("| 系列 | " + " | ".join(f"{y}→{END_YEAR}" for y in starts) + " |")
    print("|---|" + "---|" * len(starts))
    for name, s in series.items():
        cells = [
            f"{ratio_between(s, y, END_YEAR):.3f}（{_fmt_pct(change(s, y, END_YEAR, breaks=()))}）"
            for y in starts
        ]
        print(f"| {name} | " + " | ".join(cells) + " |")


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, staged = load(args.data_dir)
    fig_dir: Path = args.fig_dir

    def npa_series(category: str, group: str, metric: str) -> dict[int, float]:
        return annual(
            panel, category=category, group=group, metric=metric, source=NPA, years=NPA_YEARS
        )

    arr = {
        g: npa_series("penal_code", g, "arrested_persons") for g in GROUP_LABEL if g != "foreign"
    }
    arr["foreign"] = add(arr["foreign_rainichi"], arr["foreign_other"], NPA_YEARS)
    clr = {g: npa_series("penal_code", g, "cleared_cases") for g in GROUP_LABEL if g != "foreign"}
    clr["foreign"] = add(clr["foreign_rainichi"], clr["foreign_other"], NPA_YEARS)
    sp = {
        g: npa_series("special_law", g, "arrested_persons") for g in GROUP_LABEL if g != "foreign"
    }
    sp["foreign"] = add(sp["foreign_rainichi"], sp["foreign_other"], NPA_YEARS)
    total = npa_series("penal_code", "total", "arrested_persons")
    res = annual(
        panel,
        category="all",
        group="foreign_resident",
        metric="population",
        source=ZAIRYU,
        years=H3_YEARS,
    )

    # 照合: mart の外国人の値 = staged の最新年版、かつ staged の「総数」= 来日 ＋ その他
    lat = staged_latest(staged)
    soushi_years: list[int] = []
    for law, metric, mart_vals in (
        ("penal_code", "arrested_persons", arr),
        ("penal_code", "cleared_cases", clr),
        ("special_law", "arrested_persons", sp),
    ):
        for y in NPA_YEARS:
            rows = {
                str(r["group"]): r
                for r in lat.filter(
                    (pl.col("year") == y) & (pl.col("law_category") == law)
                ).iter_rows(named=True)
            }
            if set(rows) != {"total", "foreign_rainichi", "foreign_other"}:
                msg = f"{law} {y}: staged groups {sorted(rows)}"
                raise ValueError(msg)
            st = {g: float(rows[g][metric]) for g in rows}
            if st["total"] != st["foreign_rainichi"] + st["foreign_other"]:
                msg = f"{law} {metric} {y}: staged 総数 ≠ 来日 ＋ その他"
                raise ValueError(msg)
            for g in ("foreign_rainichi", "foreign_other"):
                if st[g] != mart_vals[g][y]:
                    msg = f"{law} {metric} {g} {y}: mart {mart_vals[g][y]} ≠ staged {st[g]}"
                    raise ValueError(msg)
            if law == "special_law" and rows["total"]["edition"] in SOUSHI_EDITIONS:
                soushi_years.append(y)
    # 重複年（年版をまたぐ同じ年）の値が一致すること。一致しなければ止まる
    keys = ["year", "law_category", "group"]
    spread = staged.group_by(keys).agg(
        pl.col("edition").n_unique().alias("n_ed"),
        pl.col("arrested_persons").n_unique().alias("n_arr"),
        pl.col("cleared_cases").n_unique().alias("n_clr"),
    )
    if spread.filter((pl.col("n_arr") > 1) | (pl.col("n_clr") > 1)).height:
        msg = "年次別 外国人の表: 年版の間で同じ年の値が違う"
        raise ValueError(msg)
    overlap_years = sorted(set(spread.filter(pl.col("n_ed") > 1)["year"].to_list()))
    for y in NPA_YEARS:
        if arr["foreign"][y] >= total[y]:
            msg = f"{y}: 外国人の検挙人員が総数以上"
            raise ValueError(msg)

    print("# R2 在留外国人数と外国人の刑法犯検挙人員（2026-11-29）")
    print(f"crime_japan_panel {panel.height} rows, hanzai_tokei_foreign {staged.height} rows")

    # ---- データの範囲
    print("\n## データの範囲（全国）")
    print("| 系列 | source | 年 | 年数 |")
    print("|---|---|---|---|")
    for name, s, src in (
        ("刑法犯 検挙人員 来日外国人・その他の外国人・総数", total, NPA),
        ("刑法犯 検挙件数 来日外国人・その他の外国人", clr["foreign"], NPA),
        ("特別法犯 検挙人員 来日外国人・その他の外国人", sp["foreign"], NPA),
        ("在留外国人数（12 月末）", res, ZAIRYU),
    ):
        ys = sorted(s)
        print(f"| {name} | {src} | {ys[0]}–{ys[-1]} | {len(ys)} |")
    print("欠けている年: なし（欠ければスクリプトが止まる）")
    eds = lat.group_by("edition").agg(pl.col("year").min().alias("y0"), pl.col("year").max())
    print(
        "採用した年版（各年の最新）: "
        + "、".join(
            f"{r['edition']} {r['y0']}–{r['year']}" for r in eds.sort("y0").iter_rows(named=True)
        )
    )
    print(
        "照合: mart の来日・その他 = staged の最新年版"
        "（刑法犯 人員・件数、特別法犯 人員の全 30 年）、"
        "staged の総数 = 来日 ＋ その他（全 30 年）"
    )
    print(
        f"重複年 {overlap_years}（{len(overlap_years)} 年、2 年版に載る年）"
        "は年版の間で検挙件数・検挙人員がすべて一致"
    )
    print(
        f"特別法犯で「送致人員」の注が付く年版（{'・'.join(SOUSHI_EDITIONS)}）から採った年: "
        f"{soushi_years[0]}–{soushi_years[-1]}（{len(soushi_years)} 年）"
    )

    # ---- H3 年次系列
    rate = {g: per_resident(arr[g], res, H3_YEARS) for g in GROUP_LABEL}
    print(f"\n## H3 年次系列（{BASE_YEAR}–{END_YEAR}）")
    print("検挙人員は年間、在留外国人数は各年 12 月末。率 = 検挙人員 ÷ 在留外国人数 × 100,000")
    print(
        "| 年 | 在留外国人数 | 外国人 刑法犯検挙人員 | うち来日 | うちその他 "
        "| 率（外国人） | 率（来日のみ） | 率（その他のみ） | 率（外国人）の 2012 比 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    for y in H3_YEARS:
        print(
            f"| {y} | {res[y]:,.0f} | {arr['foreign'][y]:,.0f} | {arr['foreign_rainichi'][y]:,.0f} "
            f"| {arr['foreign_other'][y]:,.0f} | {rate['foreign'][y]:,.1f} "
            f"| {rate['foreign_rainichi'][y]:,.1f} | {rate['foreign_other'][y]:,.1f} "
            f"| {ratio_between(rate['foreign'], BASE_YEAR, y):.3f} |"
        )

    # ---- H3 判定
    h3 = ratio_between(rate["foreign"], BASE_YEAR, END_YEAR)
    num_r = ratio_between(arr["foreign"], BASE_YEAR, END_YEAR)
    den_r = ratio_between(res, BASE_YEAR, END_YEAR)
    if not math.isclose(h3, num_r / den_r, rel_tol=1e-12):
        msg = "率の比 ≠ 分子の比 ÷ 分母の比"
        raise ValueError(msg)
    print(f"\n## H3 判定（{BASE_YEAR} → {END_YEAR}）")
    print(
        f"- 率 {rate['foreign'][BASE_YEAR]:.2f} → {rate['foreign'][END_YEAR]:.2f}、"
        f"比 {h3:.4f} → {judge_h3(h3)}（<= 0.9 整合、>= 1.1 不支持、間は横ばい）"
    )
    print(
        f"- 分解: 分子（外国人の刑法犯検挙人員）の比 {num_r:.4f} ÷ 分母（在留外国人数）の比 "
        f"{den_r:.4f} = {num_r / den_r:.4f}"
    )
    need = 0.9 / h3
    print(
        f"- 判定が「横ばい」になるには、比が {need:.3f} 倍になる必要がある（例: 分母を変えずに "
        f"2025 年の分子が {arr['foreign'][BASE_YEAR] * 0.9 * den_r:,.0f} 人を超える）"
    )
    print(
        "- 算術（探索的）: 分母に年平均の短期滞在者数 V を足した版の比は 主判定の比 × "
        "(1 + V2012/R2012) / (1 + V2025/R2025)（R = 在留外国人数）。"
        f"0.9 を超えるには (1 + V2012/R2012) / (1 + V2025/R2025) > {need:.3f} が必要"
    )
    # 探索的: 年末ストックと年間フローの時点のずれ。2025 年の分母だけ 2024・2025 年末の平均に
    # 置き換える（2012 年は前年末が別定義で無いので置き換えられない）
    mid25 = (res[END_YEAR - 1] + res[END_YEAR]) / 2
    mid_r = (arr["foreign"][END_YEAR] / mid25) / (arr["foreign"][BASE_YEAR] / res[BASE_YEAR])
    print(
        f"- 時点の感度（探索的）: 2025 年の分母を 2024・2025 年末の平均 {mid25:,.0f} 人にすると "
        f"比 {mid_r:.4f}（判定は付けない。2012 年側は前年末が別定義のため置き換えない）"
    )

    print("\n増減（件数・人数）")
    print(f"| 系列 | {BASE_YEAR} | {END_YEAR} | 増減 | 変化率 |")
    print("|---|---|---|---|---|")
    for name, s in (
        ("在留外国人数（人）", res),
        ("外国人 刑法犯検挙人員（人）", arr["foreign"]),
        ("来日外国人 刑法犯検挙人員（人）", arr["foreign_rainichi"]),
        ("その他の外国人 刑法犯検挙人員（人）", arr["foreign_other"]),
        ("参考: 刑法犯検挙人員の総数（日本人を含む全体、人）", total),
    ):
        d = s[END_YEAR] - s[BASE_YEAR]
        print(
            f"| {name} | {s[BASE_YEAR]:,.0f} | {s[END_YEAR]:,.0f} | {d:+,.0f} "
            f"| {_fmt_pct(change(s, BASE_YEAR, END_YEAR, breaks=()))} |"
        )

    print("\n起点別の比（括弧内は変化率）。判定は 2012 起点のみ。2019・2021 起点は併記")
    _starts(
        {
            "率（外国人）": rate["foreign"],
            "率（来日のみ、併記 2）": rate["foreign_rainichi"],
            "率（その他のみ、参考）": rate["foreign_other"],
            "在留外国人数": res,
            "外国人 刑法犯検挙人員": arr["foreign"],
            "来日外国人 刑法犯検挙人員": arr["foreign_rainichi"],
            "その他の外国人 刑法犯検挙人員": arr["foreign_other"],
            "参考: 刑法犯検挙人員の総数（全体）": total,
        }
    )

    # ---- 併記 2: 来日のみ
    rr = ratio_between(rate["foreign_rainichi"], BASE_YEAR, END_YEAR)
    print("\n## 併記 2: 来日外国人のみ（分母は同じ在留外国人数。母集団が一致しない）")
    print(
        f"- 率 {rate['foreign_rainichi'][BASE_YEAR]:.2f} → "
        f"{rate['foreign_rainichi'][END_YEAR]:.2f}、"
        f"比 {rr:.4f}（判定は付けない）"
    )
    ro = ratio_between(rate["foreign_other"], BASE_YEAR, END_YEAR)
    print(
        f"- 参考（その他の外国人のみ）: 率 {rate['foreign_other'][BASE_YEAR]:.2f} → "
        f"{rate['foreign_other'][END_YEAR]:.2f}、比 {ro:.4f}"
    )
    low = min(H3_YEARS, key=rate["foreign_rainichi"].__getitem__)
    print(
        f"- 来日のみの率の最小: {low} 年 {rate['foreign_rainichi'][low]:.2f}。"
        f"{low}→{END_YEAR} 比 {ratio_between(rate['foreign_rainichi'], low, END_YEAR):.4f}"
        "（記述。起点は事後に選んだ年なので判定に使わない）"
    )
    low_f = min(H3_YEARS, key=rate["foreign"].__getitem__)
    print(f"- 外国人（来日＋その他）の率の最小: {low_f} 年 {rate['foreign'][low_f]:.2f}")
    ly = last_year_above(arr["foreign_rainichi"], END_YEAR)
    print(
        f"- 来日外国人の刑法犯検挙人員 {END_YEAR} 年 "
        f"{arr['foreign_rainichi'][END_YEAR]:,.0f} 人は、"
        f"それより多い最も近い年が {ly} 年（{arr['foreign_rainichi'][ly]:,.0f} 人）"
        if ly
        else "- 来日外国人の刑法犯検挙人員は 1996 年以降で最多"
    )
    d22 = change(arr["foreign_rainichi"], 2022, END_YEAR, breaks=())
    print(f"- 来日外国人の刑法犯検挙人員 2022→{END_YEAR}: {_fmt_pct(d22)}")
    print(f"\n2022→{END_YEAR} の変化（記述。2022 年は結果を見て選んだ年で、判定に使わない）")
    for name, s in (
        ("在留外国人数", res),
        ("外国人 刑法犯検挙人員", arr["foreign"]),
        ("来日外国人 刑法犯検挙人員", arr["foreign_rainichi"]),
        ("その他の外国人 刑法犯検挙人員", arr["foreign_other"]),
        ("率（外国人）", rate["foreign"]),
        ("率（来日のみ）", rate["foreign_rainichi"]),
        ("率（その他のみ）", rate["foreign_other"]),
    ):
        nd = 1 if name.startswith("率") else 0
        print(
            f"- {name}: {s[2022]:,.{nd}f} → {s[END_YEAR]:,.{nd}f}"
            f"（{_fmt_pct(change(s, 2022, END_YEAR, breaks=()))}）"
        )

    # ---- 2020–2022
    print("\n## 2020–2022 年（入国制限の時期）の動き")
    yrs = tuple(range(2018, END_YEAR + 1))
    _table(
        {
            "在留外国人数": res,
            "来日 検挙人員": arr["foreign_rainichi"],
            "その他 検挙人員": arr["foreign_other"],
            "率（外国人）": rate["foreign"],
            "率（来日のみ）": rate["foreign_rainichi"],
        },
        yrs,
        ("{:,.0f}", "{:,.0f}", "{:,.0f}", "{:,.1f}", "{:,.1f}"),
    )
    for a, b in ((2019, 2021), (2021, 2022), (2019, 2022)):
        print(
            f"- {a}→{b}: 在留外国人数 {_fmt_pct(change(res, a, b, breaks=()))}、"
            f"来日 検挙人員 {_fmt_pct(change(arr['foreign_rainichi'], a, b, breaks=()))}、"
            f"その他 検挙人員 {_fmt_pct(change(arr['foreign_other'], a, b, breaks=()))}、"
            f"率（外国人） {_fmt_pct(change(rate['foreign'], a, b, breaks=()))}"
        )

    # ---- 併記 1: 割合
    sh = {g: shares(arr[g], total, NPA_YEARS) for g in GROUP_LABEL}
    print(f"\n## 併記 1: 刑法犯検挙人員の総数に占める外国人の割合（1996–{END_YEAR}）")
    _table(
        {
            "総数（人）": total,
            "外国人（人）": arr["foreign"],
            "来日（人）": arr["foreign_rainichi"],
            "その他（人）": arr["foreign_other"],
        },
        NPA_YEARS,
        "{:,.0f}",
    )
    print()
    _table(
        {
            "外国人（来日＋その他）": {y: v * 100 for y, v in sh["foreign"].items()},
            "来日のみ": {y: v * 100 for y, v in sh["foreign_rainichi"].items()},
            "その他のみ": {y: v * 100 for y, v in sh["foreign_other"].items()},
        },
        NPA_YEARS,
        "{:.2f}%",
    )
    for g in GROUP_LABEL:
        s = sh[g]
        hi, lo = max(s, key=s.__getitem__), min(s, key=s.__getitem__)
        print(
            f"- {GROUP_LABEL[g]}: 最大 {hi} 年 {s[hi]:.2%}、最小 {lo} 年 {s[lo]:.2%}、"
            f"{BASE_YEAR} 年 {s[BASE_YEAR]:.2%}、2019 年 {s[2019]:.2%}、2021 年 {s[2021]:.2%}、"
            f"{END_YEAR} 年 {s[END_YEAR]:.2%}"
        )
    print(
        "（割合は分子・分母とも警察統計で、在留外国人統計に依らない。"
        "総数には日本人と外国人の両方が入る）"
    )
    print(
        "\n4 起点の比（件数・割合。在留外国人統計に依らないので 2002 起点も出す。"
        "テーマ規約の 4 起点に倣った併記で、H3 の事前登録外。判定は付けない）"
    )
    _starts(
        {
            "外国人 刑法犯検挙人員": arr["foreign"],
            "来日外国人 刑法犯検挙人員": arr["foreign_rainichi"],
            "その他の外国人 刑法犯検挙人員": arr["foreign_other"],
            "参考: 刑法犯検挙人員の総数（全体）": total,
            "割合（外国人）": sh["foreign"],
            "割合（来日のみ）": sh["foreign_rainichi"],
            "割合（その他のみ）": sh["foreign_other"],
        },
        COUNT_STARTS,
    )
    print(
        "（在留外国人数当たりの率は、2011 年以前の分母が別定義（外国人登録者数）で無いため、"
        "2002 起点を出せない）"
    )
    print(
        "2002 年の値: "
        + "、".join(
            f"{GROUP_LABEL[g]} {arr[g][2002]:,.0f} 人（割合 {sh[g][2002]:.2%}）"
            for g in GROUP_LABEL
        )
        + f"、総数 {total[2002]:,.0f} 人"
    )

    # ---- 併記 3
    print("\n## 併記 3: 分母に訪日外客数を加えた版")
    print(
        "計算しない。訪日外客数（日本政府観光局）と平均滞在日数の出典が未採用・未決定"
        "（design/data-sources.md の候補表）。数値は推測で補わない。"
    )

    # ---- 探索的
    print("\n## 探索的（事前登録外）: 検挙件数で見た同じ比")
    crate = {g: per_resident(clr[g], res, H3_YEARS) for g in GROUP_LABEL}
    _table(
        {
            "外国人 検挙件数": clr["foreign"],
            "来日 検挙件数": clr["foreign_rainichi"],
            "件数率（外国人）": crate["foreign"],
            "件数率（来日のみ）": crate["foreign_rainichi"],
        },
        H3_YEARS,
        ("{:,.0f}", "{:,.0f}", "{:,.1f}", "{:,.1f}"),
    )
    _starts(
        {
            "件数率（外国人）": crate["foreign"],
            "件数率（来日のみ）": crate["foreign_rainichi"],
            "外国人 検挙件数": clr["foreign"],
        }
    )
    print("（判定は付けない。1 件の事件で複数人が検挙され、1 人が複数件で検挙されうる）")

    print("\n## 探索的（事前登録外）: 特別法犯（交通法令違反を除く）の検挙人員、別掲")
    print(
        f"{soushi_years[0]}–{soushi_years[-1]} 年の値は"
        "「送致人員」の注が付く年版（H17・H23）から採った。"
        "2009–2011 年は注のある H23 と注の無い H30 の両方に載り、値は一致"
    )
    _table(
        {
            "特別法犯 外国人": sp["foreign"],
            "来日": sp["foreign_rainichi"],
            "その他": sp["foreign_other"],
        },
        NPA_YEARS,
        "{:,.0f}",
    )
    srate = per_resident(sp["foreign"], res, H3_YEARS)
    _starts(
        {
            "特別法犯 外国人 検挙人員": sp["foreign"],
            "特別法犯 来日 検挙人員": sp["foreign_rainichi"],
            "特別法犯 外国人 ÷ 在留外国人数": srate,
        }
    )
    print(
        "（判定は付けない。特別法犯には入管法違反が入り、不法残留などその被疑者には"
        "在留外国人統計の分母に入らない者が含まれる）"
    )

    # ---- figures
    idx = {
        "在留外国人数（12 月末）": res,
        "外国人の刑法犯検挙人員（来日＋その他）": arr["foreign"],
        "うち来日外国人の刑法犯検挙人員": arr["foreign_rainichi"],
        "うちその他の外国人の刑法犯検挙人員": arr["foreign_other"],
        "全体の刑法犯検挙人員（日本人を含む、参考）": total,
    }
    fig_h3(
        {k: {y: s[y] / s[BASE_YEAR] for y in H3_YEARS} for k, s in idx.items()},
        {
            "外国人（来日＋その他）": rate["foreign"],
            "来日外国人のみ\n（母集団が不一致）": rate["foreign_rainichi"],
        },
        fig_dir / "r2_h3_rate.png",
    )
    fig_share(
        {
            "外国人（来日＋その他）": sh["foreign"],
            "来日外国人": sh["foreign_rainichi"],
            "その他の外国人": sh["foreign_other"],
        },
        fig_dir / "r2_share.png",
    )
    fig_counts(
        {"来日外国人": arr["foreign_rainichi"], "その他の外国人": arr["foreign_other"]},
        {"来日外国人": sp["foreign_rainichi"], "その他の外国人": sp["foreign_other"]},
        fig_dir / "r2_counts.png",
    )
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r2_*.png"))))


if __name__ == "__main__":
    main()
