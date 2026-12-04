"""R4: 都道府県 × 年パネルで、外国人比率と刑法犯認知件数率の関連（H5 の判定、関連の有無のみ）。

事前登録: design/themes/crime-japan.md H5（2026-11-28）と、その「仕様の明確化（2026-11-29、
  R4 のソース調査の後・回帰を計算する前。事後追加。判定基準は変更しない）」。
  y = 刑法犯認知件数 ÷ 総人口（10 月 1 日）× 10 万、
  x = 在留外国人数（12 月末、住居地）÷ 総人口 × 100。
  47 都道府県 × 2012–2025 年 = 658 観測。y ~ x + 都道府県 FE + 年 FE、水準、重みなし、
  都道府県クラスタの頑健標準誤差、95% CI は自由度 46 の t 分布。
  判定: CI 下限 > 0 なら不支持（正の関連がある）、CI が 0 を含むか上限 < 0 なら整合。
  頑健性（事前リスト、判定には使わない）: 重要犯罪のみ、窃盗犯のみ、東京都・大阪府除外、
  2020–21 年除外、長期差分（2012 → 2025 年の変化同士。47 観測、不均一分散に頑健な標準誤差）。
事前登録外の選択（結果を見る前に決めた。report に記載）:
  - 小標本補正は CR1 = CR0 × G/(G−1) × (N−1)/(N−K)、K = within 変換後の列数（x ＋ 年ダミー）。
    判定はこの SE。CR0 は参考として出力する。
  - 長期差分の頑健標準誤差は HC1、区間は自由度 n − 2 = 45 の t 分布。
  - t 分布の分位点は panel.t_ppf（不完全ベータ関数＋二分法）。scipy は crime-japan の依存に無い。
  - 判定の前に CI 下限を小数 9 桁で丸める。下限 = 0 は「0 を含む」。
  - 「x の within の標準偏差 1 つ分」には二方向 within（都道府県 FE と年 FE を除いた残差）の
    標準偏差を使う（係数を識別している変動）。一方向（xtsum）の値も併記する。
探索的（判定に使わない）: プールした OLS・年 FE のみ・都道府県 FE のみ、相関（プール・
  都道府県平均・二方向 within）、leave-one-out（1 都道府県ずつ除く 47 通り）、各都道府県が x の
  二方向 within 変動に占める割合、都道府県別線形トレンドを足した版（事前登録外）、CR0 の SE。
結果を見た後に加えた探索的な点検（主仕様とトレンド版で符号が逆になったため。判定に使わない）:
  初期水準と変化の相関、対数（log y ~ log x）の FE 版とトレンド版、トレンド版の 2020–21 年除外、
  2012–2019 年だけの FE 版とトレンド版。レビュー（2026-11-29）で足したもの: 長期差分の変化率の版と
  初期水準を条件にした版、都道府県ダミーも K に数えた CR1、2023 年からの刑法犯の範囲拡大の
  都道府県差。

都道府県別の認知件数率の順位表は作らない。国籍別の値は出さない。x の変化の大きい・小さい都道府県は
外国人比率についての表で、認知件数率の順位ではない。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と staged の 2 表
（estat/jinsui_pref, estat/zairyu_pref）。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r4_prefecture \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

回帰・分散・t 分布・判定は theme_crime_japan.panel（tests/test_panel.py）。
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from theme_crime_japan import panel as pn
from theme_crime_japan.analysis.a20261129_r1_trend import INK, MUTED, SERIES, _plt, _style
from theme_crime_japan.npa import PREFECTURES

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

YEARS = tuple(range(2012, 2026))
BASE_YEAR, END_YEAR = YEARS[0], YEARS[-1]
UNITS = tuple(f"pref:{i:02d}" for i in range(1, 48))
NPA = "npa_hanzai_tokei"
CATEGORIES = {"penal_code": "刑法犯", "juyo": "重要犯罪", "theft": "窃盗犯"}
EXCL_UNITS = ("pref:13", "pref:27")  # 東京都・大阪府
EXCL_YEARS = (2020, 2021)
N_LISTED = 5  # x の変化の大きい・小さい都道府県の表の行数
SOURCE_TEXT = (
    "警察庁「犯罪統計書」（出典：警察庁ウェブサイト）、総務省統計局「人口推計」、"
    "出入国在留管理庁「在留外国人統計」（政府統計の総合窓口 e-Stat）を加工して作成"
)
_SUFFIX = {"北海道": "", "東京": "都", "京都": "府", "大阪": "府"}


def pref_name(unit: str) -> str:
    name = PREFECTURES[int(unit.removeprefix("pref:")) - 1]
    return name + _SUFFIX.get(name, "県")


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> dict[str, pl.DataFrame]:
    return {
        "panel": pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet"),
        "jinsui": pl.read_parquet(data_dir / "staged" / "estat" / "jinsui_pref.parquet"),
        "zairyu": pl.read_parquet(data_dir / "staged" / "estat" / "zairyu_pref.parquet"),
        "offenses": pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_offenses.parquet"),
    }


def _complete(df: pl.DataFrame, value: str, what: str) -> pl.DataFrame:
    """unit × year がちょうど 47 × 14 で、値に NULL が無いことを確かめる。"""
    df = df.filter(pl.col("unit").is_in(UNITS) & pl.col("year").is_in(YEARS))
    if df[value].null_count():
        msg = f"{what}: NULL values"
        raise ValueError(msg)
    keys = set(zip(df["unit"].to_list(), df["year"].to_list(), strict=True))
    want = {(u, y) for u in UNITS for y in YEARS}
    if df.height != len(want) or keys != want:
        msg = f"{what}: expected {len(want)} unit-year rows, got {df.height} ({len(keys)} unique)"
        raise ValueError(msg)
    return df.select("unit", "year", value)


def build_frame(
    panel: pl.DataFrame, jinsui: pl.DataFrame, zairyu: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """都道府県 × 年の 658 行（unit, year, pop, foreign, cases_<category>, x, y_<category>）と、
    年ごとの未定・不詳の在留外国人数（unknown は x に入れない）。欠け・重複・NULL で止まる。"""
    out = _complete(
        jinsui.with_columns(pop=pl.col("population_thousand") * 1000), "pop", "jinsui_pref"
    )
    out = out.join(
        _complete(zairyu.rename({"foreign_residents": "foreign"}), "foreign", "zairyu_pref"),
        on=["unit", "year"],
    )
    for cat in CATEGORIES:
        sub = panel.filter(
            (pl.col("category") == cat)
            & (pl.col("group") == "total")
            & (pl.col("metric") == "recognized_cases")
            & (pl.col("source") == NPA)
        ).rename({"value": f"cases_{cat}"})
        out = out.join(
            _complete(sub, f"cases_{cat}", f"{cat} recognized_cases"), on=["unit", "year"]
        )
    out = out.with_columns(
        x=pl.col("foreign") / pl.col("pop") * 100,
        **{f"y_{c}": pl.col(f"cases_{c}") / pl.col("pop") * 100_000 for c in CATEGORIES},
    ).sort("unit", "year")
    unknown = (
        zairyu.filter((pl.col("unit") == "unknown") & pl.col("year").is_in(YEARS))
        .select("year", unknown="foreign_residents")
        .sort("year")
    )
    if unknown.height != len(YEARS):
        msg = "zairyu_pref: unknown rows missing"
        raise ValueError(msg)
    return out, unknown


ADDED_YEARS = (2023, 2024, 2025)
# 2023 年から刑法犯総数に入った罪種（R1 の「刑法犯総数の範囲拡大」）。
# 細目コードは年版でずれうるので名称で選ぶ
ADDED_LABELS = ("性的姿態撮影", "面会要求")


def added_offense_share(offenses: pl.DataFrame, df: pl.DataFrame) -> pl.DataFrame:
    """2023–2025 年の都道府県ごとの「2023 年から刑法犯に入った罪種」の認知件数と、
    刑法犯に占める割合。

    offenses は staged/npa/hanzai_tokei_offenses。都道府県の行は各年の自年版にしかないので、
    その年版の全国の行と和を照合する。各 (年, 都道府県, 罪種) が 1 行でない、NULL、
    和が全国と違えば止まる。
    """
    pick = pl.any_horizontal(*[pl.col("crime_label").str.contains(lb) for lb in ADDED_LABELS])
    sub = offenses.filter(pl.col("year").is_in(ADDED_YEARS) & pick)
    pref = sub.filter(pl.col("unit").is_in(UNITS))
    if pref["recognized_cases"].null_count():
        msg = "added offenses: NULL recognized_cases"
        raise ValueError(msg)
    want = len(ADDED_YEARS) * len(UNITS) * len(ADDED_LABELS)
    keys = pref.select("year", "unit", "crime_label").unique()
    if pref.height != want or keys.height != want:
        msg = f"added offenses: expected {want} prefecture rows, got {pref.height}"
        raise ValueError(msg)
    for y in ADDED_YEARS:
        py = pref.filter(pl.col("year") == y)
        editions = py["edition"].unique().to_list()
        nat = sub.filter(
            (pl.col("year") == y)
            & (pl.col("unit") == "national")
            & pl.col("edition").is_in(editions)
        )
        if (
            len(editions) != 1
            or nat.height != len(ADDED_LABELS)
            or (int(py["recognized_cases"].sum()) != int(nat["recognized_cases"].sum()))
        ):
            msg = f"added offenses {y}: prefecture sum does not match national"
            raise ValueError(msg)
    out = (
        pref.group_by("unit", "year")
        .agg(added=pl.col("recognized_cases").sum())
        .join(df.select("unit", "year", "cases_penal_code"), on=["unit", "year"])
        .with_columns(share=pl.col("added") / pl.col("cases_penal_code"))
        .sort("unit", "year")
    )
    if out.height != len(ADDED_YEARS) * len(UNITS):
        msg = "added offenses: join with the panel lost rows"
        raise ValueError(msg)
    return out


def long_difference(df: pl.DataFrame, col: str, base: int, end: int) -> dict[str, float]:
    """{unit: col(end) − col(base)}。どちらかの年が欠ければ止まる。"""
    w = df.filter(pl.col("year").is_in((base, end))).pivot(
        on="year", index="unit", values=col, sort_columns=True
    )
    if w.null_count().sum_horizontal().item() or w.height != df["unit"].n_unique():
        msg = f"{col}: {base} or {end} missing for some unit"
        raise ValueError(msg)
    return dict(zip(w["unit"].to_list(), (w[str(end)] - w[str(base)]).to_list(), strict=True))


# ---- estimation ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Spec:
    name: str
    y: str
    units: tuple[str, ...] = UNITS
    years: tuple[int, ...] = YEARS
    unit_trends: bool = False
    x: str = "x"


def fit_spec(df: pl.DataFrame, s: Spec) -> pn.Fit:
    sub = df.filter(pl.col("unit").is_in(s.units) & pl.col("year").is_in(s.years))
    return pn.fe_ols(
        sub[s.y].to_numpy(),
        sub[s.x].to_numpy()[:, None],
        sub["unit"].to_list(),
        sub["year"].to_list(),
        unit_trends=s.unit_trends,
    )


def _ols_cluster(
    y: np.ndarray[Any, Any], cols: Sequence[np.ndarray[Any, Any]], units: Sequence[str]
) -> tuple[float, float]:
    """定数項つき OLS の第 1 列の係数と CR1（都道府県クラスタ）の SE。探索的な比較用。"""
    w = np.column_stack([*cols, np.ones(len(y))])
    beta = np.linalg.solve(w.T @ w, w.T @ y)
    e = y - w @ beta
    v = pn.cluster_vcov(w, e, units, n_params=w.shape[1], correction=True)
    return float(beta[0]), float(np.sqrt(v[0, 0]))


# ---- figures -------------------------------------------------------------------------------------


def _footer(fig: Any, note: str, y_note: float = 0.05) -> None:
    fig.text(0.01, y_note, note, fontsize=6.3, color=MUTED, ha="left", va="bottom")
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")


def fig_distribution(df: pl.DataFrame, path: Path) -> None:
    """年ごとの x と y（刑法犯）の都道府県の分布: 47 本の細線、単純平均、最小・最大。"""
    plt = _plt()
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.6))
    for ax, col, label in (
        (axes[0], "x", "外国人比率（在留外国人数 ÷ 総人口、%）"),
        (axes[1], "y_penal_code", "刑法犯認知件数率（人口 10 万人当たり、件）"),
    ):
        for u in UNITS:
            s = df.filter(pl.col("unit") == u)
            ax.plot(s["year"], s[col], color="#cfcfcf", linewidth=0.6)
        agg = (
            df.group_by("year")
            .agg(mean=pl.col(col).mean(), lo=pl.col(col).min(), hi=pl.col(col).max())
            .sort("year")
        )
        ax.plot(
            agg["year"], agg["mean"], color=SERIES[0], linewidth=2.2, label="47 都道府県の単純平均"
        )
        ax.plot(
            agg["year"],
            agg["lo"],
            color=SERIES[1],
            linewidth=1.0,
            linestyle=(0, (4, 2)),
            label="最小・最大",
        )
        ax.plot(agg["year"], agg["hi"], color=SERIES[1], linewidth=1.0, linestyle=(0, (4, 2)))
        ax.set_ylim(bottom=0)
        ax.set_xlim(BASE_YEAR - 0.3, END_YEAR + 0.3)
        ax.set_title(label, fontsize=9, color=INK, loc="left")
        ax.set_xlabel(
            f"年（n = 47 都道府県 × {len(YEARS)} 年 = {df.height}）", fontsize=8, color=INK
        )
        _style(ax)
    axes[0].legend(fontsize=7, frameon=False, loc="upper left")
    fig.suptitle(
        f"都道府県別の外国人比率と刑法犯認知件数率（{BASE_YEAR}–{END_YEAR}）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    _footer(
        fig,
        "灰色の細線 = 各都道府県。"
        "在留外国人数は各年 12 月末・住居地（中長期在留者＋特別永住者、短期滞在者を含まない。"
        "住居地が未定・不詳の人はどの都道府県にも入れない）。\n"
        "総人口は各年 10 月 1 日。認知件数は発生地の都道府県で集計され、"
        "分母の常住人口とは対応しない"
        "（昼間人口・観光客・通勤者）。認知件数は加害者の国籍を示さない。",
    )
    fig.tight_layout(rect=(0, 0.1, 1, 0.95))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_pooled_within(df: pl.DataFrame, fit: pn.Fit, trend_coef: float, path: Path) -> None:
    """左: 水準のまま（プール、FE なし）。右: 都道府県 FE・年 FE を除いた残差どうし。"""
    plt = _plt()
    units, years = df["unit"].to_list(), df["year"].to_list()
    x, y = df["x"].to_numpy(), df["y_penal_code"].to_numpy()
    xr, yr = pn.twoway_residual(x, units, years), pn.twoway_residual(y, units, years)
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.8))
    ax = axes[0]
    ax.scatter(x, y, s=7, color=SERIES[0], alpha=0.45, linewidths=0)
    b = np.polyfit(x, y, 1)
    xs = np.array([x.min(), x.max()])
    ax.plot(xs, b[1] + b[0] * xs, color=SERIES[1], linewidth=1.4)
    ax.set_xlabel("外国人比率（%）", fontsize=8, color=INK)
    ax.set_ylabel("刑法犯認知件数率（人口 10 万人当たり、件）", fontsize=8, color=INK)
    ax.set_title(
        f"水準のまま（FE なし、相関 {np.corrcoef(x, y)[0, 1]:.2f}、傾き {b[0]:.1f}）",
        fontsize=9,
        color=INK,
        loc="left",
    )
    _style(ax)
    ax = axes[1]
    ax.scatter(xr, yr, s=7, color=SERIES[2], alpha=0.5, linewidths=0)
    xs = np.array([xr.min(), xr.max()])
    ax.plot(xs, fit.coef[0] * xs, color=SERIES[1], linewidth=1.4)
    ax.axhline(0, color=MUTED, linewidth=0.5)
    ax.axvline(0, color=MUTED, linewidth=0.5)
    lo, hi = fit.ci()
    ax.set_xlabel("外国人比率の残差（ポイント）", fontsize=8, color=INK)
    ax.set_ylabel("認知件数率の残差（人口 10 万人当たり、件）", fontsize=8, color=INK)
    ax.set_title(
        f"都道府県 FE・年 FE を除いた残差（傾き {fit.coef[0]:.1f}、95% CI {lo:.1f}〜{hi:.1f}）",
        fontsize=9,
        color=INK,
        loc="left",
    )
    _style(ax)
    fig.suptitle(
        f"外国人比率と刑法犯認知件数率: 水準の関連と都道府県内の関連（n = {df.height}）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    _footer(
        fig,
        "1 点 = 1 都道府県・1 年（47 × 14）。"
        "右の傾きは主仕様の係数（Frisch–Waugh–Lovell により残差どうしの回帰と一致）。"
        "CI は都道府県クラスタの頑健 SE（CR1）、自由度 46 の t 分布。\n"
        "左は外国人比率の高い都道府県ほど認知件数率も高いという都道府県間の差を含み、"
        "右はそれを除いた都道府県内・年をまたぐ変動。"
        "どちらも都道府県という集計単位の関連で、個人の行動を表さない。\n"
        f"右の仕様に都道府県別の線形トレンドを加えると、係数の符号が逆になる（{trend_coef:+.1f}）。",
        y_note=0.045,
    )
    fig.tight_layout(rect=(0, 0.12, 1, 0.95))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_longdiff(
    dx: Mapping[str, float],
    dy: Mapping[str, float],
    ld: pn.SimpleFit,
    r_level: float,
    path: Path,
) -> None:
    plt = _plt()
    units = sorted(dx)
    x = np.array([dx[u] for u in units])
    y = np.array([dy[u] for u in units])
    fig, ax = plt.subplots(figsize=(7.8, 5.4))
    ax.scatter(x, y, s=22, color=SERIES[0], alpha=0.75, linewidths=0)
    xs = np.array([0.0, x.max() * 1.03])
    ax.plot(xs, ld.intercept + ld.slope * xs, color=SERIES[1], linewidth=1.4)
    ax.axhline(0, color=MUTED, linewidth=0.5)
    lo, hi = ld.ci()
    ax.set_xlim(0, x.max() * 1.08)
    ax.set_xlabel(f"外国人比率の変化（{BASE_YEAR} → {END_YEAR}、ポイント）", fontsize=8, color=INK)
    ax.set_ylabel(
        f"刑法犯認知件数率の変化（{BASE_YEAR} → {END_YEAR}、人口 10 万人当たり、件）",
        fontsize=8,
        color=INK,
    )
    ax.set_title(
        f"長期差分: 外国人比率の変化と刑法犯認知件数率の変化（47 都道府県）\n"
        f"単回帰の傾き {ld.slope:.1f}（HC1 SE {ld.se_slope:.1f}、95% CI {lo:.1f}〜{hi:.1f}）",
        fontsize=9.5,
        color=INK,
        loc="left",
    )
    _style(ax)
    _footer(
        fig,
        f"1 点 = 1 都道府県（n = {ld.n}）。"
        "直線は定数項つきの OLS、区間は自由度 45 の t 分布。"
        "事前登録の頑健性の 1 つで、判定には使わない。\n"
        "全都道府県で認知件数率は下がっており（縦軸はすべて負）、外国人比率は上がっている。"
        f"{BASE_YEAR} 年に認知件数率の高い県ほど低下幅（件）が大きい"
        f"（相関 {r_level:.3f}）。\n"
        "この図は外国人比率の変化が認知件数率を動かすことを示さない。",
        y_note=0.05,
    )
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_coefficients(rows: Sequence[tuple[str, str, float, float, float]], path: Path) -> None:
    """(panel, 名前, 係数, 下限, 上限) を罪種ごとの 3 パネルに描く。"""
    plt = _plt()
    groups = list(dict.fromkeys(r[0] for r in rows))
    counts = [sum(1 for r in rows if r[0] == g) for g in groups]
    fig, axes = plt.subplots(
        len(groups),
        1,
        figsize=(8.2, 1.0 + 0.42 * sum(counts) + 0.5 * len(groups)),
        gridspec_kw={"height_ratios": counts},
    )
    for ax, g in zip(axes, groups, strict=True):
        sub = [r for r in rows if r[0] == g]
        pos = list(range(len(sub)))[::-1]
        for p, (_g, name, c, lo, hi) in zip(pos, sub, strict=True):
            main = name.startswith("主仕様")
            explore = "探索的" in name
            color = SERIES[0] if main else (MUTED if explore else SERIES[2])
            ax.plot([lo, hi], [p, p], color=color, linewidth=2.2 if main else 1.5)
            ax.plot([c], [p], "o", color=color, markersize=5 if main else 4)
            ax.annotate(
                f"{c:.1f}（{lo:.1f}〜{hi:.1f}）",
                (1.02, p),
                xycoords=("axes fraction", "data"),
                fontsize=6.8,
                color=INK,
                va="center",
            )
        ax.axvline(0, color=INK, linewidth=0.7)
        ax.set_yticks(pos, [r[1] for r in sub], fontsize=7.5)
        lo_all = min(r[3] for r in sub)
        hi_all = max(r[4] for r in sub)
        span = hi_all - min(lo_all, 0)
        ax.set_xlim(min(lo_all, 0) - 0.05 * span, hi_all + 0.05 * span)
        ax.set_title(g, fontsize=8.5, color=INK, loc="left")
        ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
        _style(ax)
        ax.grid(axis="y", visible=False)
    axes[-1].set_xlabel(
        "外国人比率 1 ポイント当たりの認知件数率の差（人口 10 万人当たり、"
        "件）、点 = 係数、線 = 95% CI",
        fontsize=7.5,
        color=INK,
    )
    fig.suptitle(
        "外国人比率の係数: 主仕様・事前登録の頑健性・探索的な仕様",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    _footer(
        fig,
        "FE 回帰は都道府県 FE ＋年 FE、都道府県クラスタの頑健 SE（CR1）"
        "、区間は自由度 = 都道府県数 − 1 の t 分布。"
        "長期差分は HC1、自由度 45。\n"
        "判定（H5）は主仕様だけに当てる。"
        "灰色 = 探索的（事前登録外）。罪種ごとに横軸の目盛りが違う。"
        "結果を見た後に足した点検は表（report・stdout）のみに載せた。",
        y_note=0.035,
    )
    fig.tight_layout(rect=(0, 0.07, 0.8, 0.96))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _row(cells: Sequence[Any]) -> None:
    print("| " + " | ".join(str(c) for c in cells) + " |")


def _head(cols: Sequence[str]) -> None:
    _row(cols)
    print("|" + "---|" * len(cols))


def _f(v: Any, d: int = 3) -> str:
    return f"{float(v):,.{d}f}"


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    d = load(args.data_dir)
    df, unknown = build_frame(d["panel"], d["jinsui"], d["zairyu"])
    units, years = df["unit"].to_list(), df["year"].to_list()

    print("# R4 都道府県 × 年パネル: 外国人比率と刑法犯認知件数率（2026-11-29）")
    print(", ".join(f"{k} {v.height} rows" for k, v in d.items()))

    # ---- データの範囲
    print(f"\n## データの範囲（47 都道府県 × {BASE_YEAR}–{END_YEAR}）")
    print(
        f"観測 {df.height}（都道府県 {df['unit'].n_unique()}、年 {df['year'].n_unique()}）。"
        "照合（不成立ならスクリプトが止まる）"
        ": 人口・在留外国人数・3 罪種の認知件数がすべて 47 × 14 で"
        "揃い、NULL・重複が無い。各年の 47 都道府県の在留外国人数＋未定・不詳 = 全国、"
        "3 罪種の認知件数の和 = 全国"
    )
    nat = d["panel"].filter(
        (pl.col("unit") == "national")
        & (pl.col("category") == "all")
        & (pl.col("group") == "foreign_resident")
        & (pl.col("metric") == "population")
    )
    nat_f = dict(zip(nat["year"].to_list(), nat["value"].to_list(), strict=True))
    _head(
        [
            "年",
            "47 都道府県の在留外国人数の和",
            "未定・不詳",
            "全国（第 1 表）",
            "未定・不詳の割合",
            "47 都道府県の人口の和（人）",
        ]
    )
    for y in YEARS:
        s = df.filter(pl.col("year") == y)
        unk = int(unknown.filter(pl.col("year") == y)["unknown"].item())
        fsum = int(s["foreign"].sum())
        if fsum + unk != nat_f[y]:
            msg = f"{y}: 都道府県の和 + 未定・不詳 ≠ 全国の在留外国人数"
            raise ValueError(msg)
        for cat in CATEGORIES:
            nat_c = d["panel"].filter(
                (pl.col("unit") == "national")
                & (pl.col("year") == y)
                & (pl.col("category") == cat)
                & (pl.col("group") == "total")
                & (pl.col("metric") == "recognized_cases")
                & (pl.col("source") == NPA)
            )["value"]
            if nat_c.len() != 1 or int(s[f"cases_{cat}"].sum()) != nat_c.item():
                msg = f"{y} {cat}: 47 都道府県の認知件数の和 ≠ 全国"
                raise ValueError(msg)
        _row(
            [
                y,
                f"{fsum:,}",
                f"{unk:,}",
                f"{nat_f[y]:,}",
                f"{unk / nat_f[y]:.2%}",
                f"{int(s['pop'].sum()):,}",
            ]
        )

    # ---- 記述: 年ごとの分布
    added = added_offense_share(d["offenses"], df)
    print(
        "\n## 2023 年から刑法犯総数に入った罪種（性的姿態撮影等処罰法違反・面会要求等）の"
        "都道府県による差"
    )
    print("各年の 47 都道府県の和は、その年版の全国の行と一致（不一致なら止まる）")
    _head(
        ["年", "47 都道府県の和（件）", "刑法犯に占める割合 最小", "中央値", "最大", "最大 − 最小"]
    )
    for y in ADDED_YEARS:
        a_y = added.filter(pl.col("year") == y)
        sh = a_y["share"].to_numpy()
        _row(
            [
                y,
                f"{int(a_y['added'].sum()):,}",
                f"{sh.min():.2%}",
                f"{np.median(sh):.2%}",
                f"{sh.max():.2%}",
                f"{(sh.max() - sh.min()) * 100:.2f} ポイント",
            ]
        )

    print("\n## 記述: 年ごとの分布（47 都道府県、単純平均・最小・最大）")
    _head(
        [
            "年",
            "x 平均",
            "x 最小",
            "x 最大",
            "y 刑法犯 平均",
            "y 最小",
            "y 最大",
            "y 重要犯罪 平均",
            "y 窃盗犯 平均",
        ]
    )
    for y in YEARS:
        s = df.filter(pl.col("year") == y)
        _row(
            [
                y,
                _f(s["x"].mean()),
                _f(s["x"].min()),
                _f(s["x"].max()),
                _f(s["y_penal_code"].mean(), 1),
                _f(s["y_penal_code"].min(), 1),
                _f(s["y_penal_code"].max(), 1),
                _f(s["y_juyo"].mean(), 2),
                _f(s["y_theft"].mean(), 1),
            ]
        )

    print("\n## 記述: ばらつきの分解（標準偏差、ddof = 1）")
    print(
        "between = 都道府県平均の SD、within（一方向）"
        "= 都道府県平均からの偏差 + 全体平均の SD（xtsum）、"
        "二方向 within = 都道府県 FE と年 FE を除いた残差の SD"
    )
    _head(["変数", "平均", "全体", "between", "within（一方向）", "二方向 within"])
    sd2: dict[str, float] = {}
    for col, label in (
        ("x", "x 外国人比率（%）"),
        ("y_penal_code", "y 刑法犯"),
        ("y_juyo", "y 重要犯罪"),
        ("y_theft", "y 窃盗犯"),
    ):
        v = df[col].to_numpy()
        o, b, w = pn.sd_decomposition(v, units)
        sd2[col] = float(np.std(pn.twoway_residual(v, units, years), ddof=1))
        _row([label, _f(float(v.mean())), _f(o), _f(b), _f(w), _f(sd2[col])])
    sd1_x = pn.sd_decomposition(df["x"].to_numpy(), units)[2]

    # ---- x の変化
    dx = long_difference(df, "x", BASE_YEAR, END_YEAR)
    x0 = dict(df.filter(pl.col("year") == BASE_YEAR).select("unit", "x").iter_rows())
    x1 = dict(df.filter(pl.col("year") == END_YEAR).select("unit", "x").iter_rows())
    order = sorted(UNITS, key=lambda u: (-dx[u], u))
    print(
        f"\n## 記述: 外国人比率の変化（{BASE_YEAR} → {END_YEAR}、ポイント）。"
        "外国人比率の表で、認知件数率の順位ではない"
    )
    _head(["区分", "都道府県", f"x {BASE_YEAR}", f"x {END_YEAR}", "変化"])
    for tag, us in (
        (f"変化が大きい {N_LISTED}", order[:N_LISTED]),
        (f"変化が小さい {N_LISTED}", order[-N_LISTED:]),
    ):
        for u in us:
            _row([tag, pref_name(u), _f(x0[u]), _f(x1[u]), f"{dx[u]:+.3f}"])
    dxv = np.array([dx[u] for u in UNITS])
    print(
        f"47 都道府県の変化: 平均 {dxv.mean():+.3f}、中央値 {np.median(dxv):+.3f}、"
        f"最小 {dxv.min():+.3f}、最大 {dxv.max():+.3f}。下がった都道府県 {int((dxv < 0).sum())}"
    )
    dyp = long_difference(df, "y_penal_code", BASE_YEAR, END_YEAR)
    dyv = np.array([dyp[u] for u in UNITS])
    y0 = df.filter(pl.col("year") == BASE_YEAR)["y_penal_code"].to_numpy()
    print(
        f"参考: y 刑法犯の変化（{BASE_YEAR} → {END_YEAR}）は 47 都道府県で 平均 {dyv.mean():+.1f}、"
        f"最小 {dyv.min():+.1f}、最大 {dyv.max():+.1f}。上がった都道府県 {int((dyv > 0).sum())}。"
        f"{BASE_YEAR} 年比の平均 {float(np.mean(dyv / y0)):+.1%}"
    )

    # ---- 相関
    print("\n## 記述（探索的）: プールした関連と FE を入れた関連")
    x = df["x"].to_numpy()
    yv = df["y_penal_code"].to_numpy()
    means = df.group_by("unit").agg(pl.col("x").mean(), pl.col("y_penal_code").mean())
    r_pool = float(np.corrcoef(x, yv)[0, 1])
    r_btw = float(np.corrcoef(means["x"].to_numpy(), means["y_penal_code"].to_numpy())[0, 1])
    xr, yr = pn.twoway_residual(x, units, years), pn.twoway_residual(yv, units, years)
    r_w = float(np.corrcoef(xr, yr)[0, 1])
    print(
        f"相関: プール（658 観測、FE なし）{r_pool:.3f}、都道府県平均どうし（47）{r_btw:.3f}、"
        f"二方向 within の残差どうし {r_w:.3f}"
    )
    dummies_t = np.array([[t == lv for lv in YEARS[1:]] for t in years], dtype=float)
    b_pool, se_pool = _ols_cluster(yv, [x], units)
    b_year, se_year = _ols_cluster(yv, [x, dummies_t], units)
    xw, yw = pn.within(x, units), pn.within(yv, units)
    zw = xw[:, None]
    bw = float(np.linalg.solve(zw.T @ zw, zw.T @ yw)[0])
    ew = yw - zw[:, 0] * bw
    se_unit = float(np.sqrt(pn.cluster_vcov(zw, ew, units, n_params=1, correction=True)[0, 0]))
    main_fit = fit_spec(df, Spec("主仕様", "y_penal_code"))
    _head(["仕様（y = 刑法犯）", "係数", "SE（CR1、都道府県クラスタ）", "95% CI（t, 46）"])
    for name, b, se in (
        ("プール OLS（FE なし）", b_pool, se_pool),
        ("年 FE のみ", b_year, se_year),
        ("都道府県 FE のみ", bw, se_unit),
        ("都道府県 FE ＋年 FE（主仕様）", float(main_fit.coef[0]), float(main_fit.se[0])),
    ):
        lo, hi = pn.ci(b, se, 46)
        _row([name, _f(b, 2), _f(se, 2), f"{lo:.2f}〜{hi:.2f}"])

    # ---- H5 判定
    lo, hi = main_fit.ci()
    q = pn.t_ppf(0.975, main_fit.df)
    print("\n## H5 判定（主仕様）")
    print(
        f"y = 刑法犯認知件数率、x = 外国人比率、都道府県 FE ＋年 FE、n = {main_fit.n}、"
        f"クラスタ {main_fit.clusters}、K = {main_fit.k}（x ＋ 年ダミー {main_fit.k - 1}）"
    )
    print(
        f"係数 {main_fit.coef[0]:.4f}、SE（CR1）{main_fit.se[0]:.4f}、"
        f"t = {main_fit.coef[0] / main_fit.se[0]:.3f}、t_(0.975, {main_fit.df}) = {q:.6f}、"
        f"95% CI {lo:.4f}〜{hi:.4f} → H5 {pn.judge_h5(lo, hi)}"
    )
    c1 = (main_fit.clusters / (main_fit.clusters - 1)) * (
        (main_fit.n - 1) / (main_fit.n - main_fit.k)
    )
    lo0, hi0 = pn.ci(float(main_fit.coef[0]), float(main_fit.se_cr0[0]), main_fit.df)
    print(
        f"参考: SE（CR0、補正なし）{main_fit.se_cr0[0]:.4f}、95% CI {lo0:.4f}〜{hi0:.4f}"
        f"（CR1 の分散の補正係数 {c1:.5f}）"
    )
    k_lsdv = main_fit.k + main_fit.clusters  # 都道府県ダミー 47 を K に数える流儀（K = 61）
    se_l = float(
        np.sqrt(main_fit.vcov_cr0[0, 0] * pn.cr1_factor(main_fit.clusters, main_fit.n, k_lsdv))
    )
    lo_l, hi_l = pn.ci(float(main_fit.coef[0]), se_l, main_fit.df)
    print(
        f"参考: 都道府県ダミーも K に数えた CR1（K = {k_lsdv}）: SE {se_l:.4f}、"
        f"95% CI {lo_l:.4f}〜{hi_l:.4f}（CI 上限 < 0 は変わらない）"
    )
    ymean = float(yv.mean())
    print("\n### 区間の大きさ（x の標準偏差 1 つ分に対応する y の差）")
    _head(
        [
            "x の変動",
            "x の大きさ",
            "係数 × 大きさ",
            "下限 × 大きさ",
            "上限 × 大きさ",
            "上限 × 大きさ ÷ y の全体平均",
        ]
    )
    for label, mag in (
        ("二方向 within の SD（採用）", sd2["x"]),
        ("一方向 within の SD（xtsum）", sd1_x),
        (f"x の変化の 47 都道府県平均（{BASE_YEAR} → {END_YEAR}）", float(dxv.mean())),
    ):
        _row(
            [
                label,
                _f(mag),
                _f(float(main_fit.coef[0]) * mag, 2),
                _f(lo * mag, 2),
                _f(hi * mag, 2),
                f"{hi * mag / ymean:.2%}",
            ]
        )
    print(
        f"y 刑法犯の全体平均 {ymean:.1f}、二方向 within の SD {sd2['y_penal_code']:.2f}。"
        "下限 × 二方向 within の SD ÷ y の二方向 within の SD = "
        f"{lo * sd2['x'] / sd2['y_penal_code']:.3f}、"
        f"上限 × 同 ÷ 同 = {hi * sd2['x'] / sd2['y_penal_code']:.3f}"
    )

    # ---- 頑健性
    specs = [
        Spec("重要犯罪のみ", "y_juyo"),
        Spec("窃盗犯のみ", "y_theft"),
        Spec(
            "東京都・大阪府除外",
            "y_penal_code",
            units=tuple(u for u in UNITS if u not in EXCL_UNITS),
        ),
        Spec(
            "2020–21 年除外", "y_penal_code", years=tuple(y for y in YEARS if y not in EXCL_YEARS)
        ),
    ]
    print("\n## 頑健性（事前リスト。判定語は当てない）")
    _head(
        [
            "仕様",
            "y",
            "n",
            "クラスタ",
            "係数",
            "SE（CR1）",
            "95% CI",
            "係数 × x の二方向 within SD",
            "y の平均",
        ]
    )
    fits: dict[str, pn.Fit] = {"主仕様": main_fit}
    for spec in [Spec("主仕様", "y_penal_code"), *specs]:
        f = fit_spec(df, spec)
        fits[spec.name] = f
        sub = df.filter(pl.col("unit").is_in(spec.units) & pl.col("year").is_in(spec.years))
        sdx = float(
            np.std(
                pn.twoway_residual(
                    sub["x"].to_numpy(), sub["unit"].to_list(), sub["year"].to_list()
                ),
                ddof=1,
            )
        )
        a, b = f.ci()
        _row(
            [
                spec.name,
                CATEGORIES[spec.y.removeprefix("y_")],
                f.n,
                f.clusters,
                _f(float(f.coef[0]), 3),
                _f(float(f.se[0]), 3),
                f"{a:.3f}〜{b:.3f}",
                _f(float(f.coef[0]) * sdx, 2),
                _f(sub[spec.y].mean(), 2),
            ]
        )

    print(f"\n### 長期差分（{BASE_YEAR} → {END_YEAR}、47 観測、HC1、t 分布 自由度 45）")
    _head(["y", "傾き", "SE（HC1）", "95% CI", "定数項", "Δy の平均", "相関"])
    ld_fits: dict[str, pn.SimpleFit] = {}
    for cat, label in CATEGORIES.items():
        dy = long_difference(df, f"y_{cat}", BASE_YEAR, END_YEAR)
        yy = np.array([dy[u] for u in UNITS])
        ld = pn.ols_hc1(yy, dxv)
        ld_fits[cat] = ld
        a, b = ld.ci()
        _row(
            [
                label + ("（事前リスト）" if cat == "penal_code" else "（探索的）"),
                _f(ld.slope, 3),
                _f(ld.se_slope, 3),
                f"{a:.3f}〜{b:.3f}",
                _f(ld.intercept, 2),
                _f(float(yy.mean()), 2),
                f"{np.corrcoef(dxv, yy)[0, 1]:.3f}",
            ]
        )

    # ---- 推論上の注意（探索的）
    print("\n## 推論上の注意（探索的）")
    share = (
        pl.DataFrame({"unit": units, "r2": xr**2})
        .group_by("unit")
        .agg(pl.col("r2").sum())
        .with_columns(share=pl.col("r2") / pl.col("r2").sum())
        .sort(["share", "unit"], descending=[True, False])
    )
    print(
        "x の二方向 within 変動（残差の 2 乗和）"
        "に各都道府県が占める割合（上位 8。係数を識別している変動の"
        "偏り）"
    )
    _head(["都道府県", "割合", f"x {BASE_YEAR}", f"x {END_YEAR}"])
    for u, _r2, sh in share.head(8).iter_rows():
        _row([pref_name(u), f"{sh:.1%}", _f(x0[u]), _f(x1[u])])
    top8 = float(share.head(8)["share"].sum())
    print(f"上位 8 の合計 {top8:.1%}。均等なら 1 都道府県 {1 / 47:.1%}")

    print(
        "\nleave-one-out（1 都道府県ずつ除いた 47 回の主仕様。"
        "n = 644、クラスタ 46、t 分布 自由度 45）"
    )
    rank = {u: i + 1 for i, u in enumerate(share["unit"].to_list())}
    loo: list[tuple[str, float, float, float]] = []
    for u in UNITS:
        f = fit_spec(df, Spec(u, "y_penal_code", units=tuple(v for v in UNITS if v != u)))
        a, b = f.ci()
        loo.append((u, float(f.coef[0]), a, b))
    cs = np.array([r[1] for r in loo])
    imin, imax = int(cs.argmin()), int(cs.argmax())
    print(
        f"係数の範囲 {cs.min():.3f}（x の変動への寄与が {rank[loo[imin][0]]} 位の県を除く）"
        f"〜 {cs.max():.3f}（寄与 {rank[loo[imax][0]]} 位の県を除く）、"
        f"主仕様 {main_fit.coef[0]:.3f}。"
        f"CI 下限の範囲 {min(r[2] for r in loo):.3f}〜{max(r[2] for r in loo):.3f}、"
        f"上限の範囲 {min(r[3] for r in loo):.3f}〜{max(r[3] for r in loo):.3f}。"
        f"CI 下限 > 0 になる回 {sum(1 for r in loo if round(r[2], 9) > 0)}、"
        f"CI 上限 < 0 になる回 {sum(1 for r in loo if round(r[3], 9) < 0)}"
    )
    print("（県名は出さず、x の二方向 within 変動への寄与の順位で示す）")
    _head(["除いた県の寄与の順位", "寄与の割合", "係数", "係数 − 主仕様", "95% CI"])
    sh_of = dict(zip(share["unit"].to_list(), share["share"].to_list(), strict=True))
    for u, c, a, b in sorted(loo, key=lambda r: rank[r[0]]):
        _row(
            [
                rank[u],
                f"{sh_of[u]:.1%}",
                _f(c),
                f"{c - float(main_fit.coef[0]):+.3f}",
                f"{a:.3f}〜{b:.3f}",
            ]
        )

    print(
        "\n都道府県別線形トレンドを足した版（事前登録外、"
        "探索的。最初の都道府県のトレンドは年ダミーと"
        "共線なので落とす。K にトレンド 46 列を数える）"
    )
    _head(["y", "n", "K", "係数", "SE（CR1）", "95% CI"])
    trend_fits: dict[str, pn.Fit] = {}
    for cat, label in CATEGORIES.items():
        f = fit_spec(df, Spec("trend", f"y_{cat}", unit_trends=True))
        trend_fits[cat] = f
        a, b = f.ci()
        _row([label, f.n, f.k, _f(float(f.coef[0])), _f(float(f.se[0])), f"{a:.3f}〜{b:.3f}"])

    # ---- 結果を見た後に加えた探索的な点検（判定に使わない。report に「事後」と明記）
    print(
        "\n## 結果を見た後に加えた探索的な点検"
        "（主仕様と都道府県別トレンド版で符号が逆になったため。"
        "判定に使わない）"
    )
    y1 = df.filter(pl.col("year") == END_YEAR)["y_penal_code"].to_numpy()
    x0v = np.array([x0[u] for u in UNITS])
    print(
        f"初期水準と変化の相関（47 都道府県、y = 刑法犯）: corr(y {BASE_YEAR}, Δy) = "
        f"{np.corrcoef(y0, dyv)[0, 1]:.3f}、corr(y {BASE_YEAR}, Δy ÷ y {BASE_YEAR}) = "
        f"{np.corrcoef(y0, dyv / y0)[0, 1]:.3f}、corr(x {BASE_YEAR}, Δx) = "
        f"{np.corrcoef(x0v, dxv)[0, 1]:.3f}、corr(x {BASE_YEAR}, y {BASE_YEAR}) = "
        f"{np.corrcoef(x0v, y0)[0, 1]:.3f}、corr(x {END_YEAR}, y {END_YEAR}) = "
        f"{np.corrcoef(np.array([x1[u] for u in UNITS]), y1)[0, 1]:.3f}"
    )
    dfl = df.with_columns(
        log_x=pl.col("x").log(), **{f"log_y_{c}": pl.col(f"y_{c}").log() for c in CATEGORIES}
    )
    post = [
        Spec("対数: log y ~ log x、都道府県 FE ＋年 FE", "log_y_penal_code", x="log_x"),
        Spec(
            "対数: log y ~ log x、＋都道府県別トレンド",
            "log_y_penal_code",
            x="log_x",
            unit_trends=True,
        ),
        Spec(
            "都道府県別トレンド、2020–21 年除外",
            "y_penal_code",
            years=tuple(y for y in YEARS if y not in EXCL_YEARS),
            unit_trends=True,
        ),
        Spec(
            "都道府県別トレンド、2012–2019 年のみ",
            "y_penal_code",
            years=tuple(y for y in YEARS if y <= 2019),
            unit_trends=True,
        ),
        Spec(
            "都道府県 FE ＋年 FE、2012–2019 年のみ",
            "y_penal_code",
            years=tuple(y for y in YEARS if y <= 2019),
        ),
    ]
    _head(["仕様（y = 刑法犯）", "n", "K", "係数", "SE（CR1）", "95% CI"])
    for spec in post:
        f = fit_spec(dfl, spec)
        a, b = f.ci()
        _row([spec.name, f.n, f.k, _f(float(f.coef[0])), _f(float(f.se[0])), f"{a:.3f}〜{b:.3f}"])
    print("（対数の係数は弾力性: 外国人比率が 1% 高いときの認知件数率の % 差）")

    pct = dyv / y0 * 100
    ld_pct = pn.ols_hc1(pct, dxv)
    a, b = ld_pct.ci()
    coef_c, se_c = pn.ols_robust(dyv, np.column_stack([dxv, y0]))
    lo_c, hi_c = pn.ci(float(coef_c[1]), float(se_c[1]), len(dyv) - 3)
    print(f"\n長期差分の点検（{BASE_YEAR} → {END_YEAR}、47 都道府県、y = 刑法犯、HC1）")
    _head(["版", "Δx の係数", "SE（HC1）", "95% CI", "自由度", "その他"])
    _row(
        [
            "件数の差 Δy ~ Δx（事前リスト）",
            _f(ld_fits["penal_code"].slope),
            _f(ld_fits["penal_code"].se_slope),
            "",
            45,
            "",
        ]
    )
    _row(
        [
            f"変化率 Δy ÷ y {BASE_YEAR} × 100（% ポイント）~ Δx",
            _f(ld_pct.slope),
            _f(ld_pct.se_slope),
            f"{a:.3f}〜{b:.3f}",
            ld_pct.df,
            f"corr(Δx, Δy ÷ y {BASE_YEAR}) = {np.corrcoef(dxv, dyv / y0)[0, 1]:.3f}",
        ]
    )
    _row(
        [
            f"初期水準を条件に Δy ~ Δx + y {BASE_YEAR}",
            _f(float(coef_c[1])),
            _f(float(se_c[1])),
            f"{lo_c:.3f}〜{hi_c:.3f}",
            len(dyv) - 3,
            f"y {BASE_YEAR} の係数 {coef_c[2]:.4f}（SE {se_c[2]:.4f}）",
        ]
    )
    print(
        f"y の {BASE_YEAR} 年比の変化率（47 都道府県）: 平均 {pct.mean():+.1f}%、"
        f"中央値 {np.median(pct):+.1f}%、SD {np.std(pct, ddof=1):.1f}、"
        f"最小 {pct.min():+.1f}%、最大 {pct.max():+.1f}%。"
        f"−30〜−50% の県 {int(((pct <= -30) & (pct >= -50)).sum())}、"
        f"−50% 未満 {int((pct < -50).sum())}、−30% 超 {int((pct > -30).sum())}"
    )

    # ---- figures
    fig_distribution(df, args.fig_dir / "r4_distribution.png")
    fig_pooled_within(
        df, main_fit, float(trend_fits["penal_code"].coef[0]), args.fig_dir / "r4_pooled_within.png"
    )
    fig_longdiff(
        dx,
        dyp,
        ld_fits["penal_code"],
        float(np.corrcoef(y0, dyv)[0, 1]),
        args.fig_dir / "r4_longdiff.png",
    )
    rows: list[tuple[str, str, float, float, float]] = []

    def add(group: str, name: str, f: pn.Fit | pn.SimpleFit) -> None:
        if isinstance(f, pn.Fit):
            a, b = f.ci()
            rows.append((group, name, float(f.coef[0]), a, b))
        else:
            a, b = f.ci()
            rows.append((group, name, f.slope, a, b))

    g1 = "刑法犯認知件数率"
    add(g1, "主仕様（H5 の判定）", main_fit)
    add(g1, "東京都・大阪府除外", fits["東京都・大阪府除外"])
    add(g1, "2020–21 年除外", fits["2020–21 年除外"])
    add(g1, f"長期差分 {BASE_YEAR}→{END_YEAR}（n = 47）", ld_fits["penal_code"])
    rows.append(
        (
            g1,
            f"探索的: leave-one-out の係数の範囲（{len(loo)} 回）",
            float(main_fit.coef[0]),
            float(cs.min()),
            float(cs.max()),
        )
    )
    add(g1, "探索的: 都道府県別線形トレンド", trend_fits["penal_code"])
    g2 = "重要犯罪認知件数率"
    add(g2, "重要犯罪のみ", fits["重要犯罪のみ"])
    add(g2, "探索的: 都道府県別線形トレンド", trend_fits["juyo"])
    g3 = "窃盗犯認知件数率"
    add(g3, "窃盗犯のみ", fits["窃盗犯のみ"])
    add(g3, "探索的: 都道府県別線形トレンド", trend_fits["theft"])
    fig_coefficients(rows, args.fig_dir / "r4_coefficients.png")
    print(
        "\n図: r4_distribution.png, r4_pooled_within.png, r4_longdiff.png, r4_coefficients.png"
        "（leave-one-out の行の線は CI ではなく 47 回の係数の最小〜最大）"
    )


if __name__ == "__main__":
    main()
