"""R3: 外国人と日本人の刑法犯検挙人口比の比較、年齢 × 男女の間接標準化（H4 の判定、記述のみ）。

事前登録: design/themes/crime-japan.md H4（2026-11-28）と、その「変更（2026-11-29）」
  「仕様の明確化（2026-11-29）」「主仕様の分子の固定（2026-11-29）」（いずれも比を計算する前の事後追加。
  判定基準 (a)(b) の閾値は当初のまま）。
  (a) 未調整の比 =（分子 ÷ 在留外国人数）÷（（刑法犯検挙人員の総数 − 外国人の刑法犯検挙人員の全数）
      ÷ 日本人人口）> 1 で整合。
  (b) SIR = 分子 ÷ 期待検挙人員。SIR が (a) の比より 20% 以上小さければ
      「構成で一部説明される」が整合。
      SIR 0.8〜1.25 同程度、> 1.25 調整後も高い、< 0.8 調整後は低い。
  主仕様の分子 = その他の外国人（犯罪統計書）＋ 来日外国人・刑法犯・正規滞在（組織犯罪の情勢）
      − 短期滞在・刑法犯・正規滞在。上限値 = 来日＋その他の全数。判定は 2025 年の主仕様の値。
  基準率 = 表 45 の刑法犯総数（外国人を含む全体）÷ 総人口（10 月 1 日）、7 階級 × 男女。
  在留外国人（12 月末）の 14 歳は 2022 年末以降 10–14 歳の 1/5（感度 0 人・全数）。
事前登録外の選択（結果を見る前に決めた。report に記載）:
  - (a) は「超える」なので > 1（= 1 は不支持）。(b) は 縮小率 = 1 − SIR / (a) >= 0.20 で整合
    （20% ちょうどを含む）、それ未満（SIR が (a) より大きい場合を含む）は不支持。
    SIR の水準は 0.8 と 1.25 を「同程度」に含める。丸めは小数 9 桁（R1 と同じ）。
  - 2016–2021 年末は各歳なので 14 歳の実数を使う。1/5 と感度は 2022–2025 年末だけに効く。
  - 基準率の偏りの幅: 日本人のみの率を r_J(a,s) = (A − x) / (P − F) で置き換える。x = 外国人
    （来日＋その他）の刑法犯検挙人員の全数を 14 セルに配ったもの（0 <= x <= A）、P − F = 総人口 −
    在留外国人。配分は比例 2 通り（A に比例、期待値 E に比例）と、
    期待値を最大・最小にする極端な配分。
  探索的: 総人口の率を基準にした未調整の比と構成係数（SIR = その比 ÷ 構成係数の恒等式）、
  2016–2021 年末の各歳から見た「10–14 歳に占める 14 歳」の実際の割合。

国籍別の値・在留資格ごとの率は出さない。組織犯罪の情勢の資格別は主仕様の分子の内訳にだけ使う。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet と staged の 4 表
（npa/hanzai_tokei_age, estat/jinsui_age, estat/zairyu_age, npa/sotai_status）。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r3_standardized \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

集約・期待値・SIR・判定・偏りの算術は theme_crime_japan.standardize（tests/test_standardize.py）。
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan import standardize as st
from theme_crime_japan.analysis.a20261129_r1_trend import INK, MUTED, SERIES, _plt, _style
from theme_crime_japan.analysis.a20261129_r2_foreign import annual

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

YEARS = tuple(range(2016, 2026))
END_YEAR = 2025
SHARE14 = 0.2  # 主仕様: 14 歳 = 10–14 歳の 1/5
SHARE14_SENS = (0.0, 1.0)
CRIME_LABEL = "刑法犯総数"
NPA = "npa_hanzai_tokei"
SHORT_STAY = "短期滞在"
POP_TOLERANCE = (
    12_000  # jinsui_age の各歳の和と総数の差の許容幅（jinsui.AGE_SUM_TOLERANCE と同じ、人）
)
CLASS_LABEL = {
    "14-19": "14–19 歳",
    "20-24": "20–24 歳",
    "25-29": "25–29 歳",
    "30-39": "30–39 歳",
    "40-49": "40–49 歳",
    "50-59": "50–59 歳",
    "60+": "60 歳以上",
}
SEX_LABEL = {"male": "男", "female": "女"}
SOURCE_TEXT = (
    "警察庁「犯罪統計書」「組織犯罪の情勢」（出典：警察庁ウェブサイト）、総務省統計局「人口推計」、"
    "出入国在留管理庁「在留外国人統計」（政府統計の総合窓口 e-Stat）を加工して作成"
)


def _cell(c: st.Cell) -> str:
    return f"{CLASS_LABEL[c[0]]} {SEX_LABEL[c[1]]}"


@dataclass(frozen=True)
class Year:
    year: int
    arrests: dict[st.Cell, float]  # 表 45 全体の刑法犯検挙人員
    pop: dict[st.Cell, float]  # 総人口（人）
    res: dict[st.Cell, float]  # 在留外国人（主仕様の 14 歳）
    res_sens: dict[float, dict[st.Cell, float]]
    excluded: dict[str, float]
    res_total: float  # 在留外国人数（panel、全年齢・不詳・その他を含む）
    res_under14: float
    pop_total: float
    pop_under14: float
    jp_pop: float
    total_arrests: float
    rainichi: float
    other: float
    rainichi_regular: float
    rainichi_illegal: float
    short_regular: float

    @property
    def foreign_all(self) -> float:
        return self.rainichi + self.other

    @property
    def num_main(self) -> float:
        return self.other + self.rainichi_regular - self.short_regular

    @property
    def num_upper(self) -> float:
        return self.foreign_all

    @property
    def jp_arrests(self) -> float:
        return self.total_arrests - self.foreign_all


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> dict[str, pl.DataFrame]:
    return {
        "panel": pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet"),
        "age": pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_age.parquet"),
        "jinsui": pl.read_parquet(data_dir / "staged" / "estat" / "jinsui_age.parquet"),
        "zairyu": pl.read_parquet(data_dir / "staged" / "estat" / "zairyu_age.parquet"),
        "sotai": pl.read_parquet(data_dir / "staged" / "npa" / "sotai_status.parquet"),
    }


def _one(df: pl.DataFrame, what: str) -> int:
    if df.height != 1:
        msg = f"{what}: expected 1 row, got {df.height}"
        raise ValueError(msg)
    v = df["arrested_persons"][0]
    if v is None:
        msg = f"{what}: NULL"
        raise ValueError(msg)
    return int(v)


def build_years(d: Mapping[str, pl.DataFrame]) -> dict[int, Year]:
    panel = d["panel"]

    def series(category: str, group: str, metric: str, source: str) -> dict[int, float]:
        return annual(
            panel, category=category, group=group, metric=metric, source=source, years=YEARS
        )

    rainichi = series("penal_code", "foreign_rainichi", "arrested_persons", NPA)
    other = series("penal_code", "foreign_other", "arrested_persons", NPA)
    total = series("penal_code", "total", "arrested_persons", NPA)
    res_total = series("all", "foreign_resident", "population", "estat_zairyu")
    pop_total = series("all", "total", "population", "estat_jinsui")
    jp_pop = series("all", "japanese", "population", "estat_jinsui")

    out: dict[int, Year] = {}
    for y in YEARS:
        age = d["age"].filter((pl.col("year") == y) & (pl.col("crime_label") == CRIME_LABEL))
        arrests = st.aggregate_arrests(
            [(r["age_class"], r["sex"], r["arrested_persons"]) for r in age.iter_rows(named=True)]
        )
        if sum(arrests.values()) != total[y]:
            msg = f"{y}: 表 45 の刑法犯総数の和 ≠ mart の刑法犯検挙人員"
            raise ValueError(msg)

        jz = d["jinsui"].filter(pl.col("year") == y)
        prow = [
            (int(r["age"]), r["sex"], float(r["population_thousand"]) * 1000)
            for r in jz.iter_rows(named=True)
        ]
        pop = st.aggregate_population(prow)
        pop_sum = sum(v for _a, _s, v in prow)
        if abs(pop_sum - pop_total[y]) > POP_TOLERANCE:
            msg = f"{y}: 人口の各歳の和 {pop_sum} と総人口 {pop_total[y]} の差が許容幅を超える"
            raise ValueError(msg)
        pop_u14 = sum(v for a, _s, v in prow if a < 14)

        zr = d["zairyu"].filter(pl.col("year") == y)
        zrows = [
            (r["age_lo"], r["age_hi"], r["sex"], float(r["foreign_residents"]))
            for r in zr.iter_rows(named=True)
        ]
        if sum(v for *_x, v in zrows) != res_total[y]:
            msg = f"{y}: 在留外国人の年齢別の和 ≠ mart の在留外国人数"
            raise ValueError(msg)
        res, excluded = st.aggregate_residents(zrows, share14=SHARE14)
        sens = {s: st.aggregate_residents(zrows, share14=s)[0] for s in SHARE14_SENS}
        res_u14 = res_total[y] - excluded["unknown_age"] - excluded["other_sex"] - sum(res.values())

        so = d["sotai"].filter(pl.col("year") == y)

        def pick(status: str, law: str, stay: str, so: pl.DataFrame = so, y: int = y) -> int:
            return _one(
                so.filter(
                    (pl.col("status") == status)
                    & (pl.col("law_category") == law)
                    & (pl.col("stay") == stay)
                ),
                f"sotai {y} {status} {law} {stay}",
            )

        sub = pick("total", "penal_code", "total")
        reg = pick("total", "penal_code", "regular")
        ill = pick("total", "penal_code", "illegal")
        short_reg = pick(SHORT_STAY, "penal_code", "regular")
        if sub != rainichi[y]:
            msg = f"{y}: 組織犯罪の情勢の来日外国人・刑法犯 {sub} ≠ 犯罪統計書 {rainichi[y]}"
            raise ValueError(msg)
        if reg + ill != sub or not 0 <= short_reg <= reg:
            msg = f"{y}: 組織犯罪の情勢の内訳が合わない"
            raise ValueError(msg)

        out[y] = Year(
            year=y,
            arrests=arrests,
            pop=pop,
            res=res,
            res_sens=sens,
            excluded=excluded,
            res_total=res_total[y],
            res_under14=res_u14,
            pop_total=pop_total[y],
            pop_under14=pop_u14,
            jp_pop=jp_pop[y],
            total_arrests=total[y],
            rainichi=rainichi[y],
            other=other[y],
            rainichi_regular=float(reg),
            rainichi_illegal=float(ill),
            short_regular=float(short_reg),
        )
    return out


# ---- computations --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Result:
    u: float
    sir: float
    reduction: float
    judge_b: str


def compute(y: Year, num: float, res: Mapping[st.Cell, float] | None = None) -> Result:
    res = y.res if res is None else res
    e = sum(st.expected(st.base_rates(y.arrests, y.pop), res).values())
    u = st.crude_ratio(num, y.res_total, y.jp_arrests, y.jp_pop)
    s = st.sir(num, e)
    red, jb = st.judge_b(s, u)
    return Result(u=u, sir=s, reduction=red, judge_b=jb)


def expected_total(y: Year, res: Mapping[st.Cell, float] | None = None) -> float:
    res = y.res if res is None else res
    return sum(st.expected(st.base_rates(y.arrests, y.pop), res).values())


def japanese_base(y: Year) -> dict[str, float]:
    """基準率を日本人のみの率に置き換えた期待値（配分の仮定ごと）。"""
    e = st.expected(st.base_rates(y.arrests, y.pop), y.res)
    x_hi, x_lo = st.extreme_allocations(y.arrests, y.pop, y.res, y.foreign_all)
    allocs = {
        "比例: 全体の検挙人員 A(a,s) に比例": st.proportional_allocation(y.arrests, y.foreign_all),
        "比例: 期待検挙人員 E(a,s) に比例": st.proportional_allocation(e, y.foreign_all),
        "極端: 期待値が最大になる配分（SIR の下限）": x_hi,
        "極端: 期待値が最小になる配分（SIR の上限）": x_lo,
    }
    return {
        k: sum(st.expected_japanese(y.arrests, y.pop, y.res, x).values()) for k, x in allocs.items()
    }


# ---- figures -------------------------------------------------------------------------------------


def fig_ratios(
    lines: Mapping[str, Mapping[int, float]],
    bounds: Mapping[int, tuple[float, float]],
    path: Path,
) -> None:
    """2016–2025 の未調整の比と SIR（主仕様・上限値）。灰色の帯 = 0.8〜1.25。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    ax.axhspan(0.8, 1.25, color="#f1f1f1", zorder=0)
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    colors = {"未調整": SERIES[1], "SIR": SERIES[0]}
    for name, s in lines.items():
        color = colors["SIR" if name.startswith("SIR") else "未調整"]
        upper = "上限値" in name
        xs = sorted(s)
        ax.plot(
            xs,
            [s[x] for x in xs],
            color=color,
            linewidth=1.4 if upper else 2.0,
            linestyle=(0, (4, 3)) if upper else "-",
            marker=None if upper else "o",
            markersize=3,
        )
        ax.annotate(
            f"{name} {s[END_YEAR]:.2f}",
            (END_YEAR, s[END_YEAR]),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )
    for x, (lo, hi) in bounds.items():
        ax.plot([x, x], [lo, hi], color=SERIES[0], alpha=0.35, linewidth=3, solid_capstyle="butt")
    ax.set_ylim(bottom=0)
    ax.set_xlim(YEARS[0] - 0.5, END_YEAR + 0.5)
    ax.set_ylabel("比（日本人・全体の率 = 1）", fontsize=8, color=INK)
    ax.set_xlabel(
        f"年（n = {len(YEARS)} 年。灰色の帯 = 事前登録の SIR の閾値 0.8〜1.25"
        "（2025 年の主仕様の判定にのみ使用）、\n"
        "薄い縦棒 = 基準率を日本人のみに置き換えた SIR（主仕様）の算術上の幅）",
        fontsize=7.5,
        color=INK,
    )
    ax.set_title(
        f"外国人の刑法犯検挙人口比: 未調整の比と標準化検挙比（全国、{YEARS[0]}–{END_YEAR}）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    _style(ax)
    fig.text(
        0.01,
        0.045,
        "未調整の比 =（分子 ÷ 在留外国人数）÷（日本人の刑法犯検挙人員 ÷ 日本人人口）。"
        "SIR = 分子 ÷ 期待検挙人員（基準率は外国人を含む全体の 7 階級 × 男女の率）。\n"
        "主仕様の分子 = その他の外国人 ＋ 来日外国人の正規滞在 − 短期滞在の正規滞在。"
        "上限値（破線）= 来日＋その他の全数（短期滞在・不法滞在を含む）。\n"
        "未調整の比は日本人の率、SIR は全体の率が基準。在留外国人の 14 歳は 2016–2021 年末が実数、"
        "2022 年末以降は 10–14 歳の 1/5。\n"
        "調整は年齢と男女のみ。検挙人員は取締りの関数で、犯罪をした人の数ではない。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.15, 0.80, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_composition(y: Year, path: Path) -> None:
    """2025 年の 14 セル: 構成（在留外国人 vs 総人口）、基準率、期待検挙人員の内訳。"""
    plt = _plt()
    rates = st.base_rates(y.arrests, y.pop)
    e = st.expected(rates, y.res)
    f_sum, p_sum, e_sum = sum(y.res.values()), sum(y.pop.values()), sum(e.values())
    cells = list(reversed(st.CELLS))
    labels = [_cell(c) for c in cells]
    pos = list(range(len(cells)))
    fig, axes = plt.subplots(1, 3, figsize=(10.0, 5.6), sharey=True)
    ax = axes[0]
    h = 0.38
    ax.barh(
        [p + h / 2 for p in pos],
        [y.res[c] / f_sum * 100 for c in cells],
        height=h,
        color=SERIES[0],
        label="在留外国人（12 月末）",
    )
    ax.barh(
        [p - h / 2 for p in pos],
        [y.pop[c] / p_sum * 100 for c in cells],
        height=h,
        color="#b9b9b9",
        label="総人口（10 月 1 日）",
    )
    ax.set_yticks(pos, labels, fontsize=7.5)
    ax.set_xlabel("14 歳以上に占める割合（%）", fontsize=8, color=INK)
    ax.legend(fontsize=7, frameon=False, loc="upper right")
    ax.set_title("構成", fontsize=9, color=INK, loc="left")
    _style(ax)
    ax = axes[1]
    ax.barh(pos, [rates[c] * 100_000 for c in cells], color=SERIES[3], height=0.6)
    ax.set_xlabel("基準率（人口 10 万人当たり、人）", fontsize=8, color=INK)
    ax.set_title("基準率（外国人を含む全体）", fontsize=9, color=INK, loc="left")
    _style(ax)
    ax = axes[2]
    ax.barh(pos, [e[c] / e_sum * 100 for c in cells], color=SERIES[2], height=0.6)
    for p, c in zip(pos, cells, strict=True):
        ax.annotate(
            f"{e[c]:,.0f}",
            (e[c] / e_sum * 100, p),
            xytext=(3, 0),
            textcoords="offset points",
            fontsize=6.5,
            color=INK,
            va="center",
        )
    ax.set_xlabel("期待検挙人員に占める割合（%、棒のラベルは人数）", fontsize=8, color=INK)
    ax.set_title(f"期待検挙人員の内訳（計 {e_sum:,.0f} 人）", fontsize=9, color=INK, loc="left")
    ax.set_xlim(0, max(e[c] / e_sum * 100 for c in cells) * 1.25)
    _style(ax)
    for a in axes:
        a.grid(axis="x", color="#e5e5e5", linewidth=0.6)
        a.grid(axis="y", visible=False)
    fig.suptitle(
        f"在留外国人の年齢 × 男女構成と期待検挙人員（全国、{y.year} 年）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.05,
        f"n: 在留外国人 14 歳以上 {f_sum:,.0f} 人（14 歳 = 10–14 歳の 1/5）、"
        f"総人口 14 歳以上 {p_sum:,.0f} 人、"
        f"全体の刑法犯検挙人員 {sum(y.arrests.values()):,.0f} 人。"
        "検挙人員は犯行時の年齢。\n"
        "期待検挙人員 = 基準率 × 在留外国人の人数。基準率の分子・分母は外国人を含む。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.09, 1, 0.96))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _row(cells: Sequence[Any]) -> None:
    print("| " + " | ".join(str(c) for c in cells) + " |")


def _head(cols: Sequence[str]) -> None:
    _row(cols)
    print("|" + "---|" * len(cols))


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    d = load(args.data_dir)
    ys = build_years(d)
    z = ys[END_YEAR]

    print("# R3 外国人と日本人の刑法犯検挙人口比、年齢 × 男女の間接標準化（2026-11-29）")
    print(", ".join(f"{k} {v.height} rows" for k, v in d.items()))

    # ---- データの範囲
    print("\n## データの範囲・照合（全国、2016–2025）")
    print(
        "照合（全年で成立。不成立ならスクリプトが止まる）: 表 45 の刑法犯総数の和 = mart の"
        "刑法犯検挙人員、在留外国人の年齢別の和 = mart の在留外国人数、人口の各歳の和と総人口の差 "
        f"<= {POP_TOLERANCE:,} 人、組織犯罪の情勢の来日外国人・刑法犯の小計 = mart の来日外国人、"
        "小計 = 正規滞在 + 不法滞在、0 <= 短期滞在の正規滞在 <= 正規滞在"
    )
    _head(
        ["年", "在留外国人の様式", "年齢不詳（人）", "性別その他（人）", "人口の各歳の和 − 総人口"]
    )
    for y, v in ys.items():
        form = "各歳" if y <= 2021 else "5 歳階級"
        jz = d["jinsui"].filter(pl.col("year") == y)
        diff = float(jz["population_thousand"].sum()) * 1000 - v.pop_total
        _row(
            [
                y,
                form,
                f"{v.excluded['unknown_age']:,.0f}",
                f"{v.excluded['other_sex']:,.0f}",
                f"{diff:+,.0f}",
            ]
        )

    # ---- 分子の内訳
    print("\n## 分子の内訳（刑法犯検挙人員、人）")
    _head(
        [
            "年",
            "来日外国人 計",
            "うち不法滞在",
            "うち正規滞在",
            "正規滞在のうち短期滞在",
            "その他の外国人",
            "主仕様の分子",
            "上限値の分子（来日＋その他）",
            "主仕様 ÷ 上限値",
        ]
    )
    for y, v in ys.items():
        _row(
            [
                y,
                f"{v.rainichi:,.0f}",
                f"{v.rainichi_illegal:,.0f}",
                f"{v.rainichi_regular:,.0f}",
                f"{v.short_regular:,.0f}",
                f"{v.other:,.0f}",
                f"{v.num_main:,.0f}",
                f"{v.num_upper:,.0f}",
                f"{v.num_main / v.num_upper:.3f}",
            ]
        )

    # ---- 基準率
    print("\n## 基準率（外国人を含む全体の刑法犯検挙人員 ÷ 総人口、人口 10 万人当たり）")
    _head(["年齢階級 × 男女", *[str(y) for y in YEARS]])
    rates = {y: st.base_rates(v.arrests, v.pop) for y, v in ys.items()}
    for c in st.CELLS:
        _row([_cell(c), *[f"{rates[y][c] * 100_000:,.1f}" for y in YEARS]])
    _row(
        [
            "14 歳以上 計",
            *[
                f"{sum(ys[y].arrests.values()) / sum(ys[y].pop.values()) * 100_000:,.1f}"
                for y in YEARS
            ],
        ]
    )

    # ---- 構成と期待値の内訳（2025）
    f_sum, p_sum = sum(z.res.values()), sum(z.pop.values())
    e25 = st.expected(rates[END_YEAR], z.res)
    e_sum = sum(e25.values())
    rate14 = sum(z.arrests.values()) / p_sum
    print(f"\n## 構成と期待検挙人員の内訳（{END_YEAR} 年、主仕様の 14 歳）")
    _head(
        [
            "年齢階級 × 男女",
            "在留外国人（人）",
            "構成（14 歳以上 = 100%）",
            "総人口の構成",
            "構成の比（外国人 ÷ 総人口）",
            "基準率（10 万人当たり）",
            "基準率 ÷ 14 歳以上の率",
            "期待検挙人員（人）",
            "期待値に占める割合",
        ]
    )
    for c in st.CELLS:
        fs, ps = z.res[c] / f_sum, z.pop[c] / p_sum
        _row(
            [
                _cell(c),
                f"{z.res[c]:,.0f}",
                f"{fs:.1%}",
                f"{ps:.1%}",
                f"{fs / ps:.2f}",
                f"{rates[END_YEAR][c] * 100_000:,.1f}",
                f"{rates[END_YEAR][c] / rate14:.2f}",
                f"{e25[c]:,.1f}",
                f"{e25[c] / e_sum:.1%}",
            ]
        )
    _row(
        [
            "計（14 歳以上）",
            f"{f_sum:,.0f}",
            "100%",
            "100%",
            "",
            f"{rate14 * 100_000:,.1f}",
            "1.00",
            f"{e_sum:,.1f}",
            "100%",
        ]
    )
    print(
        f"14 歳未満: 在留外国人 {z.res_under14:,.0f} 人（在留外国人数の "
        f"{z.res_under14 / z.res_total:.1%}、14 歳 = 10–14 歳の 1/5 を除いた残り）、"
        f"総人口 {z.pop_under14:,.0f} 人（{z.pop_under14 / z.pop_total:.1%}）"
    )
    print(
        f"期待値に入れない在留外国人: 年齢不詳 {z.excluded['unknown_age']:,.0f} 人、"
        f"性別その他 {z.excluded['other_sex']:,.0f} 人"
    )
    by_class: dict[str, float] = {}
    for c in st.CELLS:
        by_class[c[0]] = by_class.get(c[0], 0.0) + e25[c]
    by_sex = {s: sum(e25[(a, s)] for a in st.AGE_CLASSES) for s in st.SEXES}
    print(
        "期待値の階級別: "
        + "、".join(f"{CLASS_LABEL[a]} {v / e_sum:.1%}" for a, v in by_class.items())
        + "。男女別: "
        + "、".join(f"{SEX_LABEL[s]} {v / e_sum:.1%}" for s, v in by_sex.items())
    )
    e_popmix = f_sum * rate14
    print(
        f"参考: 在留外国人 14 歳以上が総人口 14 歳以上と同じ構成なら期待値は {e_popmix:,.1f} 人"
        f"（実際の構成での期待値 {e_sum:,.1f} 人の {e_popmix / e_sum:.3f} 倍）"
    )

    # ---- H4 判定
    main_r = {y: compute(v, v.num_main) for y, v in ys.items()}
    up_r = {y: compute(v, v.num_upper) for y, v in ys.items()}
    m, u = main_r[END_YEAR], up_r[END_YEAR]
    print(f"\n## H4 判定（{END_YEAR} 年）")
    jr = z.jp_arrests / z.jp_pop * 100_000
    for name, num, r in (("主仕様", z.num_main, m), ("上限値", z.num_upper, u)):
        fr = num / z.res_total * 100_000
        print(
            f"- {name}: 分子 {num:,.0f} 人。(a) 未調整の比 = {fr:.2f} ÷ {jr:.2f}"
            f"（在留外国人 10 万人当たり ÷ 日本人 10 万人当たり）= {r.u:.4f}"
            + (f" → (a) {st.judge_a(r.u)}" if name == "主仕様" else "（判定に使わない）")
        )
        print(
            f"  (b) 期待検挙人員 {expected_total(z):,.1f} 人、SIR = {r.sir:.4f}、"
            f"縮小率 1 − SIR / 未調整の比 = {r.reduction:.4f}"
            + (
                f" → (b) {r.judge_b}、SIR の水準: {st.level_label(r.sir)}"
                if name == "主仕様"
                else "（判定語は当てない）"
            )
        )
    print(
        f"日本人の刑法犯検挙人員（全体 {z.total_arrests:,.0f} − 外国人 {z.foreign_all:,.0f}）"
        f"= {z.jp_arrests:,.0f} 人、日本人人口 {z.jp_pop:,.0f} 人、"
        f"在留外国人数 {z.res_total:,.0f} 人"
    )
    # 探索的: 年末ストックと年間フローの時点のずれ（R2 と同じ置き換え）。2025 年の在留外国人を
    # 2024・2025 年末の平均に縮める。年齢 × 男女の構成は 2025 年末と同じと仮定するので、
    # 未調整の比と SIR はどちらも同じ倍率で大きくなり、縮小率は変わらない
    avg = (ys[END_YEAR - 1].res_total + z.res_total) / 2
    scale = z.res_total / avg
    print(
        f"時点の感度（探索的）: 在留外国人を 2024・2025 年末の平均 {avg:,.0f} 人にすると"
        f"（構成は 2025 年末と同じと仮定、倍率 {scale:.4f}）、主仕様 未調整の比 {m.u * scale:.4f}・"
        f"SIR {m.sir * scale:.4f}、上限値 未調整の比 {u.u * scale:.4f}・SIR {u.sir * scale:.4f}"
        "（判定は付けない）"
    )
    # 事前登録外の選択の点検: (a) の分母側の日本人の検挙人員は「全体 − 外国人の全数」に固定した。
    # 主仕様の分子だけを引いた場合（不法滞在・短期滞在の検挙人員が日本人側に残る）との違い
    print("\n(a) の分母側の日本人の検挙人員の定義による違い（主仕様の分子、判定は固定どおり）")
    _head(["年", "全体 − 外国人の全数（採用）", "全体 − 主仕様の分子", "違い（比の比）"])
    for y, v in ys.items():
        alt = st.crude_ratio(v.num_main, v.res_total, v.total_arrests - v.num_main, v.jp_pop)
        _row([y, f"{main_r[y].u:.4f}", f"{alt:.4f}", f"{alt / main_r[y].u:.5f}"])

    # ---- 年次系列
    print(f"\n## 年次系列（{YEARS[0]}–{END_YEAR}。判定は {END_YEAR} 年のみ）")
    print(
        "在留外国人の 14 歳: 2016–2021 年末は各歳の実数、2022–2025 年末は 10–14 歳階級の 1/5"
        "（5 歳階級のため。この間で扱いが切り替わる）"
    )
    _head(
        [
            "年",
            "期待検挙人員",
            "主: 分子",
            "主: 未調整の比",
            "主: SIR",
            "主: 縮小率",
            "上限: 分子",
            "上限: 未調整の比",
            "上限: SIR",
            "上限: 縮小率",
        ]
    )
    for y, v in ys.items():
        a, b = main_r[y], up_r[y]
        _row(
            [
                y,
                f"{expected_total(v):,.1f}",
                f"{v.num_main:,.0f}",
                f"{a.u:.3f}",
                f"{a.sir:.3f}",
                f"{a.reduction:.3f}",
                f"{v.num_upper:,.0f}",
                f"{b.u:.3f}",
                f"{b.sir:.3f}",
                f"{b.reduction:.3f}",
            ]
        )

    # ---- 14 歳の感度
    print("\n## 感度: 2022 年末以降の 14 歳の扱い（2016–2021 年末は各歳なので同じ値）")
    _head(
        [
            "年",
            "14 歳の扱い",
            "在留外国人 14–19 歳",
            "期待検挙人員",
            "主: SIR",
            "主: 縮小率",
            "上限: SIR",
        ]
    )
    for y in YEARS[YEARS.index(2022) :]:
        v = ys[y]
        for s, res in ((SHARE14, v.res), *((k, v.res_sens[k]) for k in SHARE14_SENS)):
            a = compute(v, v.num_main, res)
            b = compute(v, v.num_upper, res)
            lab = {SHARE14: "1/5（主）", 0.0: "0 人", 1.0: "10–14 歳の全数"}[s]
            f1419 = res[("14-19", "male")] + res[("14-19", "female")]
            _row(
                [
                    y,
                    lab,
                    f"{f1419:,.0f}",
                    f"{expected_total(v, res):,.1f}",
                    f"{a.sir:.3f}",
                    f"{a.reduction:.3f}",
                    f"{b.sir:.3f}",
                ]
            )
    print("\n探索的: 各歳の年（2016–2021 年末）の、10–14 歳に占める 14 歳の割合（実数）")
    _head(["年", "男", "女"])
    for y in YEARS[: YEARS.index(2022)]:
        zr = d["zairyu"].filter(pl.col("year") == y)
        cells = []
        for sex in st.SEXES:
            kids = zr.filter(
                (pl.col("sex") == sex)
                & pl.col("age_lo").is_between(10, 14)
                & pl.col("age_hi").eq(pl.col("age_lo"))
            )
            n14 = float(kids.filter(pl.col("age_lo") == 14)["foreign_residents"].sum())
            cells.append(f"{n14 / float(kids['foreign_residents'].sum()):.3f}")
        _row([y, *cells])

    # ---- 基準率の偏り
    print("\n## 基準率が外国人を含むことによる偏りの幅（算術。推定ではない）")
    print(
        "r_J(a,s) = (A(a,s) − x(a,s)) / (P(a,s) − F(a,s))。"
        "x = 外国人（来日＋その他）の刑法犯検挙人員の"
        "全数を 14 セルに配ったもの（0 <= x <= A）、P = 総人口（10 月 1 日）、"
        "F = 在留外国人（12 月末）"
    )
    jb = {y: japanese_base(v) for y, v in ys.items()}
    keys = list(jb[END_YEAR])
    print(f"\n{END_YEAR} 年")
    _head(["基準率", "期待検挙人員", "主: SIR", "主: 縮小率", "上限: SIR"])
    _row(
        [
            "全体の率（主仕様、判定に使う）",
            f"{expected_total(z):,.1f}",
            f"{m.sir:.4f}",
            f"{m.reduction:.4f}",
            f"{u.sir:.4f}",
        ]
    )
    for k in keys:
        e = jb[END_YEAR][k]
        sm = st.sir(z.num_main, e)
        _row(
            [
                f"日本人のみ（{k}）",
                f"{e:,.1f}",
                f"{sm:.4f}",
                f"{1 - sm / m.u:.4f}",
                f"{st.sir(z.num_upper, e):.4f}",
            ]
        )
    x_hi, x_lo = st.extreme_allocations(z.arrests, z.pop, z.res, z.foreign_all)
    for name, x in (("期待値が最大", x_hi), ("期待値が最小", x_lo)):
        print(
            f"- 極端な配分（{name}）: "
            + "、".join(f"{_cell(c)} {x[c]:,.0f}" for c in st.CELLS if x[c] > 0)
        )
    print(
        f"- 主仕様の SIR の幅: {st.sir(z.num_main, jb[END_YEAR][keys[2]]):.4f}〜"
        f"{st.sir(z.num_main, jb[END_YEAR][keys[3]]):.4f}（判定には使わない）"
    )
    print("\n各年の主仕様の SIR（全体の率 / 日本人のみ: 比例 A / 比例 E / 下限 / 上限）")
    _head(["年", "全体の率", "比例 A", "比例 E", "下限", "上限"])
    bounds: dict[int, tuple[float, float]] = {}
    for y, v in ys.items():
        sj = [st.sir(v.num_main, jb[y][k]) for k in keys]
        bounds[y] = (sj[2], sj[3])
        _row([y, f"{main_r[y].sir:.3f}", *[f"{x:.3f}" for x in sj]])
    print(
        "\n各年の主仕様の縮小率 1 − SIR ÷ 未調整の比（全体の率 / 日本人のみ: 比例 A / 比例 E / "
        "SIR の下限に対応 / SIR の上限に対応）"
    )
    _head(["年", "全体の率", "比例 A", "比例 E", "SIR の下限に対応", "SIR の上限に対応"])
    for y, v in ys.items():
        reds = [1 - st.sir(v.num_main, jb[y][k]) / main_r[y].u for k in keys]
        _row([y, f"{main_r[y].reduction:.3f}", *[f"{x:.3f}" for x in reds]])
    print(
        "\n点検: 総人口 − 在留外国人数（全年齢）と日本人人口の差（人口推計の外国人人口と"
        "在留外国人数の時点・定義の違い）"
    )
    _head(["年", "総人口 − 在留外国人数", "日本人人口", "差"])
    for y, v in ys.items():
        _row(
            [
                y,
                f"{v.pop_total - v.res_total:,.0f}",
                f"{v.jp_pop:,.0f}",
                f"{v.pop_total - v.res_total - v.jp_pop:+,.0f}",
            ]
        )

    # ---- 探索的: 分解
    print("\n## 探索的: SIR と未調整の比の分解（主仕様）")
    print(
        "U_T = 総人口の率を基準にした未調整の比 ="
        "（分子 ÷ 在留外国人数）÷（全体の検挙人員 ÷ 総人口）。"
        "構成係数 C = 期待検挙人員 ÷（在留外国人数 × 全体の検挙人員 ÷ 総人口）。"
        "SIR = U_T ÷ C（恒等式）、未調整の比 (a) = U_T × 基準の比（全体の率 ÷ 日本人の率）"
    )
    _head(["年", "U_T", "構成係数 C", "SIR", "基準の比（全体 ÷ 日本人）", "未調整の比 (a)"])
    for y, v in ys.items():
        ut = st.crude_ratio(v.num_main, v.res_total, v.total_arrests, v.pop_total)
        comp = expected_total(v) / (v.res_total * v.total_arrests / v.pop_total)
        base = (v.total_arrests / v.pop_total) / (v.jp_arrests / v.jp_pop)
        if abs(ut / comp - main_r[y].sir) > 1e-9 or abs(ut * base - main_r[y].u) > 1e-9:
            msg = f"{y}: 分解の恒等式が成り立たない"
            raise ValueError(msg)
        _row(
            [
                y,
                f"{ut:.4f}",
                f"{comp:.4f}",
                f"{main_r[y].sir:.4f}",
                f"{base:.4f}",
                f"{main_r[y].u:.4f}",
            ]
        )

    # ---- figures
    fig_dir: Path = args.fig_dir
    fig_ratios(
        {
            "未調整の比（主仕様）": {y: r.u for y, r in main_r.items()},
            "SIR（主仕様）": {y: r.sir for y, r in main_r.items()},
            "未調整の比（上限値）": {y: r.u for y, r in up_r.items()},
            "SIR（上限値）": {y: r.sir for y, r in up_r.items()},
        },
        bounds,
        fig_dir / "r3_ratios.png",
    )
    fig_composition(z, fig_dir / "r3_composition.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r3_*.png"))))


if __name__ == "__main__":
    main()
