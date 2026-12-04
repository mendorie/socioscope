"""R3b: R3 の点検。14 歳の実数と、来日外国人／定着居住者に分けた間接標準化（事前登録外・探索的）。

仕様: design/themes/crime-japan.md H4「追加の分析 R3b の仕様（2026-11-29）」。R3 の report の後、
  以下の値を計算する前に記録した。R3 の値（2025 年の主仕様: 未調整の比 1.534、期待検挙人員 8,858.0、
  SIR 1.136）は既知。H4 の判定には使わず、R3 の判定も変えない。どの値にも判定語を当てない。
  (1) 14 歳の実数: 在留外国人統計テーブルデータ（staged/estat/zairyu_status_age）の各歳から 14 歳の
      実数を取り、R3 の主仕様の期待検挙人員・SIR を計算し直す。R3（2022 年末以降は 10–14 歳の 1/5）
      との差を全年で示す。2016–2021 年末は R3 も実数なので一致するはず（照合で止まる）。
  (2) 2 群に分けた標準化（2016–2025 年の各年）:
      来日外国人: 分子 = 組織犯罪の情勢の刑法犯・正規滞在（総ブロック）
                  − 短期滞在の刑法犯・正規滞在。
                  分母 = 在留資格が 35 永住者・37 永住者の配偶者等・39 特別永住者 以外の在留外国人。
      定着居住者: 分子 = 犯罪統計書のその他の外国人の刑法犯検挙人員。分母 = 3 資格の在留外国人。
      基準率・未調整の比の定義は R3 と同じ（基準率 = 全体の 7 階級 × 男女の率、未調整の比の分母側 =
      （全体 − 外国人の全数）÷ 日本人人口）。
仕様に無い選択（値を計算する前に決めた。report に記載）:
  - 各群の未調整の比の分母は、その群の在留外国人の全数（14 歳未満・性別その他・年齢不詳を含む）。
    R3 の未調整の比が在留外国人数の全数を使うのと同じで、2 群の和 = 在留外国人数になる。
  - 性別その他・年齢不詳は期待値に入れず、群ごとに人数を出す（R3 と同じ）。
  - テーブルデータで行の無い（人数 0 の）年齢 × 男女は 0 人として埋める。2019 年末の各歳 0〜118 は
    age >= 80 を「80 歳以上」に足す（7 階級では 60 歳以上に入るので結果は同じ）。
  - 基準率の偏りの幅（R3 の「基準率の偏りの幅」）は群ごとには再計算しない。
  - 構成の違いの説明に R3 と同じ分解（U_T、構成係数 C、SIR = U_T ÷ C）を群ごとに出す。

結果を見た後に追加した点検（設計書 H4「R3b への点検の追加（2026-11-29）」。R3b の最初の結果と
  方法論レビューの後に追加。探索的、判定語なし）:
  (a) 永住者のみ: 分子 = 警察白書 令和 8 年版 図表 4-10 の永住者の刑法犯検挙人員
      （staged/npa/hakusho_r08_eijusha）、分母 = 在留資格 35 永住者の在留外国人。
  (b) 定着居住者の範囲: 下限側 = 永住者の検挙人員 ÷ 3 資格の期待検挙人員、
      上限側 = その他の外国人の検挙人員 ÷ 同じ期待検挙人員（最初の計算の値）。
      点の値としては示さない。
  (c-i) 来日外国人の分子に不法残留を戻す 3 段階（組織犯罪の情勢、刑法犯）:
      α = 技能実習・留学・特定技能の不法残留（特定技能の NULL = 制度前の 2016–2019 年は 0）、
      β = 総ブロックの不法残留 − 短期滞在の不法残留、γ = 総ブロックの不法滞在。α ≤ β ≤ γ で止まる。
  (c-ii) 来日外国人の分母を前年末と当年末の平均に: 3 資格以外の全数の平均 ÷ 当年末の全数 = s とし、
      年齢 × 男女の構成は当年末のまま、期待検挙人員を s 倍、未調整の比を 1/s 倍にする。2015 年末の
      資格別の人数が無いので 2017–2025 年だけ（2016 年は計算しない）。
  (c-i) × (c-ii) の組み合わせ。全体の SIR の 2016 → 2025 年の変化の分解（群の中／期待値の割合、
  両方の順。定着居住者は上限側の値）。値を計算する前に、上の方法を決めた。

国籍別の値・個別の在留資格の率は出さない（3 資格とそれ以外への 2 分割と、永住者だけ）。
不法残留の資格別の人数は分子に戻すためだけに使い、資格別の率にはしない。

決定的スクリプト。入力は R3 と同じ mart と staged 4 表に、
staged/estat/zairyu_status_age を足したもの。
乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r3b_status_split \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

各歳の行の整形は theme_crime_japan.standardize.single_age_bins（tests/test_standardize.py）、
群ごとの計算と照合は tests/test_analysis_r3b.py。
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan import standardize as st
from theme_crime_japan.analysis.a20261129_r1_trend import INK, MUTED, SERIES, _plt, _style
from theme_crime_japan.analysis.a20261129_r3_standardized import (
    CLASS_LABEL,
    END_YEAR,
    SEX_LABEL,
    SHARE14,
    SOURCE_TEXT,
    YEARS,
    Year,
    _cell,
    _head,
    _row,
    build_years,
    expected_total,
)
from theme_crime_japan.analysis.a20261129_r3_standardized import load as load_r3

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

SETTLED_CODES = ("35", "37", "39")  # 永住者・永住者の配偶者等・特別永住者
PERMANENT_CODE = "35"  # 永住者
SPECIAL_PERMANENT_CODE = "39"  # 特別永住者
OVERSTAY_PARTIAL = ("技能実習", "留学", "特定技能")
NUM_STEPS = ("base", "alpha", "beta", "gamma")
NUM_LABEL = {
    "base": "最初の仕様",
    "alpha": "＋技能実習・留学・特定技能の不法残留",
    "beta": "＋短期滞在以外の不法残留の全部",
    "gamma": "＋不法滞在の全部",
}
GROUP_LABEL = {"rainichi": "来日外国人", "settled": "定着居住者"}
SOURCE_TEXT_B = (
    SOURCE_TEXT + "。\n在留資格 × 年齢は「在留外国人統計テーブルデータ」、"
    "永住者の検挙人員は警察白書 令和 8 年版 図表 4-10（出典：警察庁ウェブサイト）"
)
TOL = 1e-6

StatusRow = tuple[int | None, bool, bool, str, float]


# ---- pure ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Group:
    num: float  # 分子（刑法犯検挙人員）
    res_total: float  # 在留外国人の全数（14 歳未満・性別その他・年齢不詳を含む）
    res: dict[st.Cell, float]  # 14 歳以上の 7 階級 × 男女
    excluded: dict[str, float]
    e: float  # 期待検挙人員
    u: float  # 未調整の比（分母側は日本人の率）
    sir: float

    @property
    def reduction(self) -> float:
        return 1.0 - self.sir / self.u

    @property
    def res14(self) -> float:
        return sum(self.res.values())

    @property
    def under14(self) -> float:
        return (
            self.res_total - self.res14 - self.excluded["unknown_age"] - self.excluded["other_sex"]
        )


def group_result(
    num: float,
    rows: Iterable[StatusRow],
    rates: Mapping[st.Cell, float],
    jp_arrests: float,
    jp_pop: float,
) -> Group:
    """1 群の期待検挙人員・SIR・未調整の比。rows はテーブルデータの各歳の行（その群の資格だけ）。"""
    bins = st.single_age_bins(rows)
    # 各歳なので share14 は効かない（R3 の主仕様の値を渡しておく）
    res, excluded = st.aggregate_residents(bins, share14=SHARE14)
    total = sum(b[3] for b in bins)
    e = sum(st.expected(rates, res).values())
    return Group(
        num=num,
        res_total=total,
        res=res,
        excluded=excluded,
        e=e,
        u=st.crude_ratio(num, total, jp_arrests, jp_pop),
        sir=st.sir(num, e),
    )


def check_split(full: Group, parts: Sequence[Group], num_main: float, res_total: float) -> None:
    """2 群の分子・分母・セル・除外・期待値の和が全体と一致しなければ止まる。"""
    if abs(sum(g.num for g in parts) - num_main) > TOL:
        msg = f"2 群の分子の和 {sum(g.num for g in parts)} ≠ 主仕様の分子 {num_main}"
        raise ValueError(msg)
    if (
        abs(sum(g.res_total for g in parts) - res_total) > TOL
        or abs(full.res_total - res_total) > TOL
    ):
        msg = "2 群の分母の和（または全資格の和）≠ 在留外国人数"
        raise ValueError(msg)
    for c in st.CELLS:
        if abs(sum(g.res[c] for g in parts) - full.res[c]) > TOL:
            msg = f"{c}: 2 群の在留外国人の和 ≠ 全資格"
            raise ValueError(msg)
    for k in full.excluded:
        if abs(sum(g.excluded[k] for g in parts) - full.excluded[k]) > TOL:
            msg = f"{k}: 2 群の和 ≠ 全資格"
            raise ValueError(msg)
    if abs(sum(g.e for g in parts) - full.e) > TOL:
        msg = f"2 群の期待検挙人員の和 {sum(g.e for g in parts)} ≠ 全体 {full.e}"
        raise ValueError(msg)


def check_against_r3(y: Year, full: Group, n14: Mapping[str, float]) -> None:
    """全資格の 7 階級 × 男女が R3 の在留外国人と合うことを確かめる。

    14–19 歳以外のセル、性別その他・年齢不詳は R3 と完全一致。14–19 歳は R3 の「14 歳 = 0 人」の値
    ＋ 14 歳の実数（R3 が各歳の表を使った 2016–2021 年末は、R3 の値そのもの。このとき R3 の感度
    0 人・全数は主仕様と同じ値になるので、それで見分ける）。
    """
    for c in st.CELLS:
        five_year = y.res_sens[0.0][c] != y.res_sens[1.0][c]
        r3_14_19 = c[0] == "14-19" and five_year
        want = y.res_sens[0.0][c] + n14[c[1]] if r3_14_19 else y.res[c]
        if abs(full.res[c] - want) > TOL:
            msg = f"{y.year} {c}: テーブルデータ {full.res[c]} ≠ R3 の年齢別の表 {want}"
            raise ValueError(msg)
    if full.excluded != y.excluded:
        msg = f"{y.year}: 期待値に入れない人数が R3 と違う {full.excluded} / {y.excluded}"
        raise ValueError(msg)


def overstay_steps(
    partial: Mapping[str, int | None],
    total_overstay: int,
    short_overstay: int,
    total_illegal: int,
) -> dict[str, int]:
    """来日外国人の分子に戻す不法残留・不法滞在の 3 段階（刑法犯）。

    alpha = partial の和（NULL は 0。特定技能の制度前）、beta = 総ブロックの不法残留 − 短期滞在の
    不法残留、gamma = 総ブロックの不法滞在。0 <= alpha <= beta <= gamma でなければ止まる。
    """
    a = sum(0 if v is None else int(v) for v in partial.values())
    b = total_overstay - short_overstay
    g = total_illegal
    if not 0 <= a <= b <= g:
        msg = f"3 段階が入れ子になっていない: alpha {a}, beta {b}, gamma {g}"
        raise ValueError(msg)
    return {"alpha": a, "beta": b, "gamma": g}


def average_scale(prev_total: float, cur_total: float) -> float:
    """分母を前年末と当年末の平均にするときの倍率 s =（前年末 + 当年末）÷ 2 ÷ 当年末。"""
    if not (prev_total > 0 and cur_total > 0):
        msg = "year-end totals must be positive"
        raise ValueError(msg)
    return (prev_total + cur_total) / 2 / cur_total


def shift_share(
    sir0: Mapping[str, float],
    w0: Mapping[str, float],
    sir1: Mapping[str, float],
    w1: Mapping[str, float],
) -> dict[str, float]:
    """全体の SIR = Σ w_g × SIR_g（w = 期待検挙人員の割合）の変化を、群の中と割合に分ける。

    起点の重みで固定: 群の中 = Σ w0 (sir1 − sir0)、割合 = Σ (w1 − w0) sir1。
    終点の重みで固定: 群の中 = Σ w1 (sir1 − sir0)、割合 = Σ (w1 − w0) sir0。
    """
    keys = set(sir0)
    if not (keys == set(w0) == set(sir1) == set(w1)):
        msg = "groups must match"
        raise ValueError(msg)
    for w in (w0, w1):
        if abs(sum(w.values()) - 1.0) > 1e-9:
            msg = f"重みの和が 1 でない: {sum(w.values())}"
            raise ValueError(msg)
    tot0 = sum(w0[k] * sir0[k] for k in keys)
    tot1 = sum(w1[k] * sir1[k] for k in keys)
    cf = sum(w0[k] * sir1[k] for k in keys)
    return {
        "total": tot1 - tot0,
        "cf_base_weights": cf,
        "within_base_weights": cf - tot0,
        "weights_end_values": tot1 - cf,
        "within_end_weights": sum(w1[k] * (sir1[k] - sir0[k]) for k in keys),
        "weights_base_values": sum((w1[k] - w0[k]) * sir0[k] for k in keys),
    }


# ---- data ----------------------------------------------------------------------------------------


def status_rows(df: pl.DataFrame, year: int, *, settled: bool | None) -> list[StatusRow]:
    """テーブルデータの 1 年分。settled = True で 3 資格、False でそれ以外、None で全資格。"""
    d = df.filter(pl.col("year") == year)
    if settled is not None:
        is_settled = pl.col("status_code").is_in(list(SETTLED_CODES))
        d = d.filter(is_settled if settled else ~is_settled)
    return [
        (
            r["age"],
            bool(r["age_open"]),
            bool(r["age_unknown"]),
            r["sex"],
            float(r["foreign_residents"]),
        )
        for r in d.iter_rows(named=True)
    ]


@dataclass(frozen=True)
class YearB:
    y: Year
    full: Group
    rainichi: Group
    settled: Group
    n14: dict[str, float]  # 14 歳の実数（男女）
    n10_14: dict[str, float]  # 10–14 歳（男女）

    @property
    def jp_rate(self) -> float:
        return self.y.jp_arrests / self.y.jp_pop


def build(d: Mapping[str, pl.DataFrame], zs: pl.DataFrame) -> dict[int, YearB]:
    ys = build_years(d)
    codes = (
        zs.filter(pl.col("status_code").is_in(list(SETTLED_CODES)))
        .select("year", "status_code")
        .unique()
    )
    for y in YEARS:
        got = sorted(codes.filter(pl.col("year") == y)["status_code"].to_list())
        if got != list(SETTLED_CODES):
            msg = f"{y}: 定着居住者の 3 資格が揃わない {got}"
            raise ValueError(msg)
    out: dict[int, YearB] = {}
    for y, v in ys.items():
        rates = st.base_rates(v.arrests, v.pop)
        zy = zs.filter((pl.col("year") == y) & ~pl.col("age_unknown"))
        n14 = {
            s: float(
                zy.filter((pl.col("age") == 14) & (pl.col("sex") == s))["foreign_residents"].sum()
            )
            for s in st.SEXES
        }
        n10_14 = {
            s: float(
                zy.filter(pl.col("age").is_between(10, 14) & (pl.col("sex") == s))[
                    "foreign_residents"
                ].sum()
            )
            for s in st.SEXES
        }
        num_r = v.rainichi_regular - v.short_regular
        args = (rates, v.jp_arrests, v.jp_pop)
        full = group_result(v.num_main, status_rows(zs, y, settled=None), *args)
        rai = group_result(num_r, status_rows(zs, y, settled=False), *args)
        sett = group_result(v.other, status_rows(zs, y, settled=True), *args)
        check_against_r3(v, full, n14)
        check_split(full, (rai, sett), v.num_main, v.res_total)
        out[y] = YearB(y=v, full=full, rainichi=rai, settled=sett, n14=n14, n10_14=n10_14)
    return out


def code_rows(df: pl.DataFrame, year: int, code: str) -> list[StatusRow]:
    """テーブルデータの 1 年分のうち、1 つの在留資格コードの行。"""
    d = df.filter((pl.col("year") == year) & (pl.col("status_code") == code))
    if d.height == 0:
        msg = f"{year}: 在留資格 {code} の行が無い"
        raise ValueError(msg)
    return [
        (
            r["age"],
            bool(r["age_open"]),
            bool(r["age_unknown"]),
            r["sex"],
            float(r["foreign_residents"]),
        )
        for r in d.iter_rows(named=True)
    ]


@dataclass(frozen=True)
class Checks:
    """結果を見た後に追加した点検の 1 年分。"""

    eiju: Group  # 永住者のみ
    special_permanent: float  # 特別永住者（12 月末）
    settled_lo_sir: float  # 下限側 = 永住者の検挙人員 ÷ 3 資格の期待値
    settled_lo_u: float
    steps: dict[str, int]  # alpha / beta / gamma
    scale: float | None  # 来日外国人の分母の平均化の倍率（2016 年は None）

    def rainichi_num(self, base: float, step: str) -> float:
        return base if step == "base" else base + self.steps[step]


def build_checks(
    bs: Mapping[int, YearB],
    zs: pl.DataFrame,
    eiju: pl.DataFrame,
    sotai: pl.DataFrame,
) -> dict[int, Checks]:
    out: dict[int, Checks] = {}
    for y, b in bs.items():
        v = b.y
        e = eiju.filter(
            (pl.col("year") == y)
            & (pl.col("law_category") == "penal_code")
            & (pl.col("metric") == "arrested_persons")
        )
        if e.height != 1:
            msg = f"{y}: 永住者の刑法犯検挙人員が 1 行でない（{e.height}）"
            raise ValueError(msg)
        n_eiju = float(e["value"][0])
        if not 0 < n_eiju <= v.other:
            msg = f"{y}: 永住者の検挙人員 {n_eiju} がその他の外国人 {v.other} を超える"
            raise ValueError(msg)
        rates = st.base_rates(v.arrests, v.pop)
        g = group_result(n_eiju, code_rows(zs, y, PERMANENT_CODE), rates, v.jp_arrests, v.jp_pop)
        if g.res_total > b.settled.res_total:
            msg = f"{y}: 永住者の人数が定着居住者を超える"
            raise ValueError(msg)
        sp = sum(r[4] for r in code_rows(zs, y, SPECIAL_PERMANENT_CODE))
        so = sotai.filter((pl.col("year") == y) & (pl.col("law_category") == "penal_code"))

        def one(status: str, stay: str, so: pl.DataFrame = so, so_year: int = y) -> int | None:
            r = so.filter((pl.col("status") == status) & (pl.col("stay") == stay))
            if r.height != 1:
                msg = f"{so_year}: sotai {status} {stay} が 1 行でない"
                raise ValueError(msg)
            x = r["arrested_persons"][0]
            return None if x is None else int(x)

        def req(status: str, stay: str, so_year: int = y) -> int:
            x = one(status, stay)
            if x is None:
                msg = f"{so_year}: sotai {status} {stay} が NULL"
                raise ValueError(msg)
            return x

        partial = {k: one(k, "overstay") for k in OVERSTAY_PARTIAL}
        for k, x in partial.items():
            if x is None and not (k == "特定技能" and y <= 2019):
                msg = f"{y}: {k} の不法残留が NULL"
                raise ValueError(msg)
        steps = overstay_steps(
            partial,
            total_overstay=req("total", "overstay"),
            short_overstay=req("短期滞在", "overstay"),
            total_illegal=req("total", "illegal"),
        )
        if steps["gamma"] != v.rainichi_illegal:
            msg = f"{y}: 不法滞在の全部 ≠ R3 の不法滞在"
            raise ValueError(msg)
        prev = bs.get(y - 1)
        out[y] = Checks(
            eiju=g,
            special_permanent=sp,
            settled_lo_sir=st.sir(n_eiju, b.settled.e),
            settled_lo_u=st.crude_ratio(n_eiju, b.settled.res_total, v.jp_arrests, v.jp_pop),
            steps=steps,
            scale=None
            if prev is None
            else average_scale(prev.rainichi.res_total, b.rainichi.res_total),
        )
    return out


def rainichi_grid(b: YearB, c: Checks) -> dict[tuple[str, str], float]:
    """来日外国人の SIR: 分子 4 通り × 分母（年末 / 前年末と当年末の平均）。

    平均は scale がある年（2017 年以降）だけ。
    """
    out: dict[tuple[str, str], float] = {}
    for step in NUM_STEPS:
        num = c.rainichi_num(b.rainichi.num, step)
        out[(step, "end")] = st.sir(num, b.rainichi.e)
        if c.scale is not None:
            out[(step, "avg")] = st.sir(num, b.rainichi.e * c.scale)
    return out


# ---- figures -------------------------------------------------------------------------------------


def fig_ratios(bs: Mapping[int, YearB], cs: Mapping[int, Checks], path: Path) -> None:
    """左: 来日外国人の未調整の比・SIR と感度の範囲。右: 定着居住者の SIR の範囲と永住者のみの SIR。

    灰色の破線 = 全体（R3 の主仕様の分子、14 歳は実数）の SIR。
    """
    plt = _plt()
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 5.2), sharey=True)
    xs = list(bs)
    full_sir = [bs[x].full.sir for x in xs]
    top = max(max(bs[x].rainichi.u, bs[x].settled.sir) for x in xs) * 1.12

    def end(ax: Any, vals: Sequence[float], color: str, text: str, dy: float = 0) -> None:
        ax.annotate(
            f"{text} {vals[-1]:.2f}",
            (xs[-1], vals[-1]),
            xytext=(5, dy),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )

    # 左: 来日外国人
    ax = axes[0]
    rai_u = [bs[x].rainichi.u for x in xs]
    rai_s = [bs[x].rainichi.sir for x in xs]
    grids = [rainichi_grid(bs[x], cs[x]) for x in xs]
    lo = [min(g.values()) for g in grids]
    hi = [max(g.values()) for g in grids]
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    ax.fill_between(
        xs,
        lo,
        hi,
        color=SERIES[0],
        alpha=0.18,
        linewidth=0,
        label=(
            "SIR の感度の範囲（分子に不法残留・不法滞在を戻す 3 段階 ×\n"
            "分母を前年末と当年末の平均に。2016 年は分子だけ）"
        ),
    )
    ax.plot(xs, full_sir, color=MUTED, linewidth=1.2, linestyle=(0, (4, 3)), label="全体の SIR")
    ax.plot(xs, rai_u, color=SERIES[1], linewidth=2.0, marker="o", markersize=3, label="未調整の比")
    ax.plot(
        xs,
        rai_s,
        color=SERIES[0],
        linewidth=2.0,
        marker="o",
        markersize=3,
        label="SIR（最初の仕様: 分子 = 正規滞在 − 短期滞在、分母 = 年末）",
    )
    end(ax, rai_u, SERIES[1], "未調整の比", 6)
    end(ax, rai_s, SERIES[0], "SIR", -8)
    ax.annotate(
        f"範囲 {lo[-1]:.2f}〜{hi[-1]:.2f}",
        (xs[-1], hi[-1]),
        xytext=(5, 2),
        textcoords="offset points",
        fontsize=6.5,
        color=SERIES[0],
        va="bottom",
    )
    ax.set_title("来日外国人（3 資格以外）", fontsize=9.5, color=INK, loc="left")
    ax.legend(fontsize=6.2, frameon=False, loc="lower left")

    # 右: 定着居住者
    ax = axes[1]
    up = [bs[x].settled.sir for x in xs]
    low = [cs[x].settled_lo_sir for x in xs]
    eiju = [cs[x].eiju.sir for x in xs]
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    ax.fill_between(
        xs,
        low,
        up,
        color=SERIES[2],
        alpha=0.18,
        linewidth=0,
        label="定着居住者 3 資格の SIR の範囲（値はこの間のどこかで、位置は分からない）",
    )
    ax.plot(
        xs,
        up,
        color=SERIES[2],
        linewidth=1.2,
        label=(
            "上限側: 分子 = その他の外国人（在日米軍関係者・在留資格不明の者を\n"
            "含むので大きい側に偏る）"
        ),
    )
    ax.plot(
        xs,
        low,
        color=SERIES[2],
        linewidth=1.2,
        linestyle=(0, (2, 2)),
        label=(
            "下限側: 分子 = 永住者のみ（永住者の配偶者等・特別永住者を\n"
            "含まないので小さい側に偏る）"
        ),
    )
    ax.plot(
        xs,
        eiju,
        color=SERIES[4],
        linewidth=2.0,
        marker="o",
        markersize=3,
        label="永住者のみ（分子・分母とも在留資格「永住者」。別の集団の値で、帯の中の位置を示すものではない）",
    )
    ax.plot(xs, full_sir, color=MUTED, linewidth=1.2, linestyle=(0, (4, 3)))
    end(ax, up, SERIES[2], "上限側", 0)
    end(ax, eiju, SERIES[4], "永住者のみ", 0)
    end(ax, low, SERIES[2], "下限側", 3)
    end(ax, full_sir, MUTED, "全体", -5)
    ax.set_title(
        "定着居住者（永住者・永住者の配偶者等・特別永住者）", fontsize=9.5, color=INK, loc="left"
    )
    ax.legend(fontsize=6.2, frameon=False, loc="lower left")
    for ax in axes:
        ax.set_xlim(xs[0] - 0.5, xs[-1] + 2.4)
        ax.set_xticks(xs[::3])
        ax.set_ylim(0, top)
        ax.set_xlabel(f"年（n = {len(xs)} 年）", fontsize=8, color=INK)
        _style(ax)
    axes[0].set_ylabel("比（日本人・全体の率 = 1）", fontsize=8, color=INK)
    fig.suptitle(
        f"来日外国人と定着居住者に分けた刑法犯検挙人口比（全国、{xs[0]}–{xs[-1]}、探索的）: "
        "どちらも分子と分母の揃え方で動くので範囲で示す",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.085,
        "SIR = 刑法犯検挙人員 ÷ 期待検挙人員（基準率は外国人を含む全体の 7 階級 × 男女の率）。"
        "未調整の比の基準は日本人の率。調整は年齢と男女のみ。\n"
        "検挙人員は犯罪をした人の数ではない。"
        "灰色の破線 = 2 群を合わせた全体（R3 の主仕様の分子、14 歳は実数）の SIR。\n"
        "事前登録外の点検で、判定には使わない。範囲と永住者のみの線は、最初の結果とレビューを見た後に追加した。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT_B}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.16, 1, 0.95))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_composition(b: YearB, path: Path) -> None:
    """1 年の 14 セル: 2 群と総人口の構成、2 群の期待検挙人員。"""
    plt = _plt()
    y = b.y
    rai, sett = b.rainichi, b.settled
    cells = list(reversed(st.CELLS))
    pos = list(range(len(cells)))
    p_sum = sum(y.pop.values())
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 5.8), sharey=True)
    ax = axes[0]
    h = 0.27
    for k, (vals, tot, color, label) in enumerate(
        (
            (rai.res, rai.res14, SERIES[0], f"来日外国人（{rai.res14:,.0f} 人）"),
            (sett.res, sett.res14, SERIES[2], f"定着居住者（{sett.res14:,.0f} 人）"),
            (y.pop, p_sum, "#b9b9b9", f"総人口（14 歳以上、{p_sum:,.0f} 人）"),
        )
    ):
        ax.barh(
            [p + (1 - k) * h for p in pos],
            [vals[c] / tot * 100 for c in cells],
            height=h,
            color=color,
            label=label,
        )
    ax.set_yticks(pos, [_cell(c) for c in cells], fontsize=7.5)
    ax.set_xlabel("14 歳以上に占める割合（%）", fontsize=8, color=INK)
    top = max(
        max(v[c] / t * 100 for c in cells)
        for v, t in ((rai.res, rai.res14), (sett.res, sett.res14), (y.pop, p_sum))
    )
    ax.set_xlim(0, top * 1.45)
    ax.legend(fontsize=6.8, frameon=False, loc="upper right")
    ax.set_title("年齢 × 男女の構成", fontsize=9, color=INK, loc="left")
    _style(ax)
    ax = axes[1]
    h2 = 0.38
    rates = st.base_rates(y.arrests, y.pop)
    er, es = st.expected(rates, rai.res), st.expected(rates, sett.res)
    ax.barh(
        [p + h2 / 2 for p in pos],
        [er[c] for c in cells],
        height=h2,
        color=SERIES[0],
        label=f"来日外国人（計 {rai.e:,.0f} 人）",
    )
    ax.barh(
        [p - h2 / 2 for p in pos],
        [es[c] for c in cells],
        height=h2,
        color=SERIES[2],
        label=f"定着居住者（計 {sett.e:,.0f} 人）",
    )
    ax.set_xlabel("期待検挙人員（人）", fontsize=8, color=INK)
    ax.legend(fontsize=6.8, frameon=False, loc="lower right")
    ax.set_title("期待検挙人員（基準率 × 人数）", fontsize=9, color=INK, loc="left")
    _style(ax)
    for a in axes:
        a.grid(axis="x", color="#e5e5e5", linewidth=0.6)
        a.grid(axis="y", visible=False)
    fig.suptitle(
        f"来日外国人と定着居住者の年齢 × 男女構成と期待検挙人員（全国、{y.year} 年、探索的）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.07,
        f"在留外国人は {y.year} 年 12 月末、総人口は 10 月 1 日。14 歳は各歳の実数。"
        "定着居住者 = 永住者・永住者の配偶者等・特別永住者、来日外国人 = それ以外の在留資格。\n"
        "基準率は外国人を含む全体の刑法犯検挙人員 ÷ 総人口"
        "（7 階級 × 男女、検挙人員は犯行時の年齢）。"
        "性別その他は期待値に入れない。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.008, f"出典: {SOURCE_TEXT_B}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.11, 1, 0.95))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def _shares(g: Group, pop: Mapping[st.Cell, float] | None = None) -> dict[str, float]:
    res = g.res if pop is None else pop
    tot = sum(res.values())
    young = sum(res[(a, s)] for a in ("20-24", "25-29", "30-39") for s in st.SEXES)
    old = sum(res[("60+", s)] for s in st.SEXES)
    male = sum(res[(a, "male")] for a in st.AGE_CLASSES)
    return {"20-39": young / tot, "60+": old / tot, "male": male / tot}


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    d = load_r3(args.data_dir)
    zs = pl.read_parquet(args.data_dir / "staged" / "estat" / "zairyu_status_age.parquet")
    bs = build(d, zs)

    print(
        "# R3b R3 の点検: 14 歳の実数と、来日外国人／定着居住者に分けた間接標準化"
        "（2026-11-29、探索的）"
    )
    print(
        ", ".join(f"{k} {v.height} rows" for k, v in d.items())
        + f", zairyu_status_age {zs.height} rows"
    )
    print("事前登録外。H4 の判定には使わず、R3 の判定も変えない。どの値にも判定語を当てない。")
    print(
        "\n照合（全年で成立。不成立ならスクリプトが止まる）: R3 の照合一式、"
        "定着居住者の 3 資格のコードが全年にある、"
        "テーブルデータの全資格の 7 階級 × 男女 = R3 の年齢別の表"
        "（14–19 歳は R3 の「14 歳 = 0 人」＋ 14 歳の実数）、"
        "性別その他・年齢不詳の人数 = R3、2 群の分子の和 = R3 の主仕様の分子、"
        "2 群の在留外国人の和 = 在留外国人数、"
        "2 群のセル・除外人数の和 = 全資格、"
        "2 群の期待検挙人員の和 = 全体の期待検挙人員（許容 1e-6）"
    )

    # ---- (1) 14 歳の実数
    print("\n## (1) 14 歳の実数に置き換えた R3 の主仕様")
    _head(
        [
            "年",
            "14 歳 男（実数）",
            "14 歳 女（実数）",
            "R3 の 14 歳 男",
            "R3 の 14 歳 女",
            "期待検挙人員 R3",
            "期待検挙人員 実数",
            "差",
            "SIR R3",
            "SIR 実数",
            "差（SIR）",
            "縮小率 R3",
            "縮小率 実数",
        ]
    )
    for yr, b in bs.items():
        v = b.y
        # R3 の 14 歳: 各歳の年（2016–2021）は実数、5 歳階級の年は 10–14 歳の 1/5
        r3_14 = {
            s: b.n14[s] if yr <= 2021 else v.res[("14-19", s)] - v.res_sens[0.0][("14-19", s)]
            for s in st.SEXES
        }
        e3 = expected_total(v)
        s3 = st.sir(v.num_main, e3)
        u = st.crude_ratio(v.num_main, v.res_total, v.jp_arrests, v.jp_pop)
        _row(
            [
                yr,
                f"{b.n14['male']:,.0f}",
                f"{b.n14['female']:,.0f}",
                f"{r3_14['male']:,.1f}",
                f"{r3_14['female']:,.1f}",
                f"{e3:,.1f}",
                f"{b.full.e:,.1f}",
                f"{b.full.e - e3:+,.1f}",
                f"{s3:.4f}",
                f"{b.full.sir:.4f}",
                f"{b.full.sir - s3:+.4f}",
                f"{1 - s3 / u:.4f}",
                f"{b.full.reduction:.4f}",
            ]
        )
        if yr <= 2021 and (abs(b.full.e - e3) > TOL or abs(b.full.u - u) > TOL):
            msg = f"{yr}: 各歳の年なのに R3 と一致しない"
            raise ValueError(msg)
    print(
        "未調整の比は 14 歳の扱いに依らない（分母は在留外国人数の全数）。"
        "2016–2021 年は R3 と一致（照合済み）。"
    )
    print("\n2022–2025 年: R3 の感度（14 歳 = 0 人・10–14 歳の全数）の範囲と実数の位置")
    _head(
        [
            "年",
            "10–14 歳に占める 14 歳（男）",
            "同（女）",
            "期待検挙人員 0 人",
            "1/5（R3）",
            "実数",
            "全数",
            "SIR 0 人",
            "SIR 1/5（R3）",
            "SIR 実数",
            "SIR 全数",
            "範囲内の位置（0 人 = 0、全数 = 1）",
        ]
    )
    for yr in YEARS[YEARS.index(2022) :]:
        b = bs[yr]
        v = b.y
        e0, e1 = expected_total(v, v.res_sens[0.0]), expected_total(v, v.res_sens[1.0])
        e3 = expected_total(v)
        _row(
            [
                yr,
                f"{b.n14['male'] / b.n10_14['male']:.3f}",
                f"{b.n14['female'] / b.n10_14['female']:.3f}",
                f"{e0:,.1f}",
                f"{e3:,.1f}",
                f"{b.full.e:,.1f}",
                f"{e1:,.1f}",
                f"{st.sir(v.num_main, e0):.4f}",
                f"{st.sir(v.num_main, e3):.4f}",
                f"{b.full.sir:.4f}",
                f"{st.sir(v.num_main, e1):.4f}",
                f"{(b.full.e - e0) / (e1 - e0):.3f}",
            ]
        )
    print("\n2016–2021 年（各歳の年）の 10–14 歳に占める 14 歳")
    _head(["年", "男", "女"])
    for yr in YEARS[: YEARS.index(2022)]:
        b = bs[yr]
        _row([yr, *[f"{b.n14[s] / b.n10_14[s]:.3f}" for s in st.SEXES]])

    # ---- (2) 2 群
    print("\n## (2) 来日外国人と定着居住者に分けた標準化（14 歳は実数）")
    print("\n### 分母（在留外国人、12 月末、人）")
    _head(
        [
            "年",
            "来日: 全数",
            "来日: 14 歳以上",
            "来日: 14 歳未満",
            "来日: 性別その他",
            "来日: 年齢不詳",
            "定着: 全数",
            "定着: 14 歳以上",
            "定着: 14 歳未満",
            "定着: 性別その他",
            "定着: 年齢不詳",
            "定着 ÷ 在留外国人数",
        ]
    )
    for yr, b in bs.items():
        cells: list[str] = []
        for g in (b.rainichi, b.settled):
            cells += [
                f"{g.res_total:,.0f}",
                f"{g.res14:,.0f}",
                f"{g.under14:,.0f}",
                f"{g.excluded['other_sex']:,.0f}",
                f"{g.excluded['unknown_age']:,.0f}",
            ]
        _row([yr, *cells, f"{b.settled.res_total / b.y.res_total:.3f}"])

    print("\n### 分子（刑法犯検挙人員、人）")
    _head(
        [
            "年",
            "来日: 正規滞在",
            "来日: うち短期滞在",
            "来日の分子",
            "定着の分子（その他の外国人）",
            "和",
            "R3 の主仕様の分子",
            "定着 ÷ 和",
        ]
    )
    for yr, b in bs.items():
        v = b.y
        _row(
            [
                yr,
                f"{v.rainichi_regular:,.0f}",
                f"{v.short_regular:,.0f}",
                f"{b.rainichi.num:,.0f}",
                f"{b.settled.num:,.0f}",
                f"{b.rainichi.num + b.settled.num:,.0f}",
                f"{v.num_main:,.0f}",
                f"{b.settled.num / v.num_main:.3f}",
            ]
        )

    print(
        "\n### 未調整の比・期待検挙人員・SIR"
        "（定着居住者は上限側: 分子に在日米軍関係者・在留資格不明の者を含む）"
    )
    _head(
        [
            "年",
            "日本人 10 万人当たり",
            "来日: 10 万人当たり",
            "来日: 未調整の比",
            "来日: 期待検挙人員",
            "来日: SIR",
            "来日: 1 − SIR ÷ 未調整",
            "定着: 10 万人当たり（上限側）",
            "定着: 未調整の比（上限側）",
            "定着: 期待検挙人員",
            "定着: SIR（上限側）",
            "定着: 1 − SIR ÷ 未調整（上限側）",
            "全体: 期待検挙人員",
            "全体: SIR",
        ]
    )
    for yr, b in bs.items():
        cells = [f"{b.jp_rate * 100_000:.2f}"]
        for g in (b.rainichi, b.settled):
            cells += [
                f"{g.num / g.res_total * 100_000:.2f}",
                f"{g.u:.4f}",
                f"{g.e:,.1f}",
                f"{g.sir:.4f}",
                f"{g.reduction:.4f}",
            ]
        _row([yr, *cells, f"{b.full.e:,.1f}", f"{b.full.sir:.4f}"])

    print(
        "\n### 分解（R3 と同じ）: U_T =（分子 ÷ 群の全数）÷（全体の検挙人員 ÷ 総人口）、"
        "C = 期待検挙人員 ÷（群の全数 × 全体の検挙人員 ÷ 総人口）、SIR = U_T ÷ C"
    )
    _head(
        [
            "年",
            "来日: U_T",
            "来日: C",
            "来日: SIR",
            "定着: U_T（上限側）",
            "定着: C",
            "定着: SIR（上限側）",
            "基準の比（全体 ÷ 日本人）",
        ]
    )
    for yr, b in bs.items():
        v = b.y
        overall = v.total_arrests / v.pop_total
        cells = []
        for g in (b.rainichi, b.settled):
            ut = (g.num / g.res_total) / overall
            comp = g.e / (g.res_total * overall)
            if abs(ut / comp - g.sir) > 1e-9:
                msg = f"{yr}: 分解の恒等式が成り立たない"
                raise ValueError(msg)
            cells += [f"{ut:.4f}", f"{comp:.4f}", f"{g.sir:.4f}"]
        _row([yr, *cells, f"{overall / b.jp_rate:.4f}"])

    print("\n### 構成の推移（14 歳以上 = 100%）")
    _head(
        [
            "年",
            "来日: 20–39 歳",
            "来日: 60 歳以上",
            "来日: 男",
            "来日: 14 歳未満 ÷ 全数",
            "定着: 20–39 歳",
            "定着: 60 歳以上",
            "定着: 男",
            "定着: 14 歳未満 ÷ 全数",
            "総人口: 20–39 歳",
            "総人口: 60 歳以上",
            "総人口: 男",
        ]
    )
    for yr, b in bs.items():
        cells = []
        for g in (b.rainichi, b.settled):
            sh = _shares(g)
            cells += [
                f"{sh['20-39']:.1%}",
                f"{sh['60+']:.1%}",
                f"{sh['male']:.1%}",
                f"{g.under14 / g.res_total:.1%}",
            ]
        sp = _shares(b.full, b.y.pop)
        cells += [f"{sp['20-39']:.1%}", f"{sp['60+']:.1%}", f"{sp['male']:.1%}"]
        _row([yr, *cells])

    for yr in (YEARS[0], END_YEAR):
        b = bs[yr]
        v = b.y
        rates = st.base_rates(v.arrests, v.pop)
        p_sum = sum(v.pop.values())
        rate14 = sum(v.arrests.values()) / p_sum
        er, es = st.expected(rates, b.rainichi.res), st.expected(rates, b.settled.res)
        print(f"\n### 構成と期待検挙人員の内訳（{yr} 年）")
        _head(
            [
                "年齢階級 × 男女",
                "基準率（10 万人当たり）",
                "総人口の構成",
                "来日: 人",
                "来日: 構成",
                "来日: 期待検挙人員",
                "来日: 期待値に占める割合",
                "定着: 人",
                "定着: 構成",
                "定着: 期待検挙人員",
                "定着: 期待値に占める割合",
            ]
        )
        for c in st.CELLS:
            _row(
                [
                    _cell(c),
                    f"{rates[c] * 100_000:,.1f}",
                    f"{v.pop[c] / p_sum:.1%}",
                    f"{b.rainichi.res[c]:,.0f}",
                    f"{b.rainichi.res[c] / b.rainichi.res14:.1%}",
                    f"{er[c]:,.1f}",
                    f"{er[c] / b.rainichi.e:.1%}",
                    f"{b.settled.res[c]:,.0f}",
                    f"{b.settled.res[c] / b.settled.res14:.1%}",
                    f"{es[c]:,.1f}",
                    f"{es[c] / b.settled.e:.1%}",
                ]
            )
        _row(
            [
                "計（14 歳以上）",
                f"{rate14 * 100_000:,.1f}",
                "100%",
                f"{b.rainichi.res14:,.0f}",
                "100%",
                f"{b.rainichi.e:,.1f}",
                "100%",
                f"{b.settled.res14:,.0f}",
                "100%",
                f"{b.settled.e:,.1f}",
                "100%",
            ]
        )
        for name, g in (("来日", b.rainichi), ("定着", b.settled)):
            popmix = g.res14 * rate14
            print(
                f"- {name}: 14 歳以上が総人口の 14 歳以上と同じ構成なら期待値は {popmix:,.1f} 人"
                f"（実際の構成での期待値 {g.e:,.1f} 人の {popmix / g.e:.3f} 倍）。"
                f"14 歳以上 1 人当たりの期待値 ÷ 14 歳以上の全体の率 = {g.e / g.res14 / rate14:.3f}"
            )
        for name, e, g in (("来日", er, b.rainichi), ("定着", es, b.settled)):
            cls = {a: sum(e[(a, s)] for s in st.SEXES) / g.e for a in st.AGE_CLASSES}
            sex = {s: sum(e[(a, s)] for a in st.AGE_CLASSES) / g.e for s in st.SEXES}
            print(
                f"- {name} の期待値の階級別: "
                + "、".join(f"{CLASS_LABEL[a]} {x:.1%}" for a, x in cls.items())
                + "。男女別: "
                + "、".join(f"{SEX_LABEL[s]} {x:.1%}" for s, x in sex.items())
            )

    # ---- 結果を見た後に追加した点検
    eiju = pl.read_parquet(args.data_dir / "staged" / "npa" / "hakusho_r08_eijusha.parquet")
    cs = build_checks(bs, zs, eiju, d["sotai"])
    print(
        "\n## 結果を見た後に追加した点検（設計書 H4「R3b への点検の追加（2026-11-29）」。"
        "R3b の最初の結果と方法論レビューの後に追加。探索的、判定語なし）"
    )
    print(f"hakusho_r08_eijusha {eiju.height} rows")
    print(
        "照合（成立しなければ止まる）: 永住者の刑法犯検挙人員が各年 1 行・"
        "0 < 値 <= その他の外国人、"
        "永住者の在留外国人 <= 定着居住者、組織犯罪の情勢の不法残留の 3 段階が入れ子"
        "（特定技能の NULL は 2016–2019 年だけ許し 0 とする）、不法滞在の全部 = R3 の不法滞在"
    )

    print(
        "\n### (a) 永住者のみ（分子 = 警察白書の永住者の刑法犯検挙人員、分母 = 在留資格「永住者」）"
    )
    _head(
        [
            "年",
            "永住者（全数）",
            "永住者（14 歳以上）",
            "永住者 ÷ 定着居住者",
            "分子",
            "分子 ÷ その他の外国人",
            "10 万人当たり",
            "未調整の比",
            "期待検挙人員",
            "SIR",
            "1 − SIR ÷ 未調整",
        ]
    )
    for yr, b in bs.items():
        pg = cs[yr].eiju
        _row(
            [
                yr,
                f"{pg.res_total:,.0f}",
                f"{pg.res14:,.0f}",
                f"{pg.res_total / b.settled.res_total:.3f}",
                f"{pg.num:,.0f}",
                f"{pg.num / b.settled.num:.3f}",
                f"{pg.num / pg.res_total * 100_000:.2f}",
                f"{pg.u:.4f}",
                f"{pg.e:,.1f}",
                f"{pg.sir:.4f}",
                f"{pg.reduction:.4f}",
            ]
        )
    print(
        "期待値に入れない人数（永住者）: "
        + "、".join(
            f"{yr} 年 その他 {cs[yr].eiju.excluded['other_sex']:,.0f}・"
            f"不詳 {cs[yr].eiju.excluded['unknown_age']:,.0f}"
            for yr in YEARS
            if sum(cs[yr].eiju.excluded.values()) > 0
        )
    )

    print(
        "\n### (b) 定着居住者 3 資格の範囲（同じ期待検挙人員。"
        "下限側 = 永住者の検挙人員: 永住者の配偶者等・"
        "特別永住者を含まないので小さい側に偏る。上限側 = その他の外国人: 在日米軍関係者・"
        "在留資格不明の者を含むので大きい側に偏る）"
    )
    _head(
        [
            "年",
            "期待検挙人員（3 資格）",
            "下限側の分子（永住者）",
            "上限側の分子（その他の外国人）",
            "差（その他 − 永住者）",
            "SIR 下限側",
            "SIR 上限側",
            "未調整の比 下限側",
            "未調整の比 上限側",
            "特別永住者（12 月末）",
            "特別永住者 ÷ 定着居住者",
        ]
    )
    for yr, b in bs.items():
        ck = cs[yr]
        _row(
            [
                yr,
                f"{b.settled.e:,.1f}",
                f"{ck.eiju.num:,.0f}",
                f"{b.settled.num:,.0f}",
                f"{b.settled.num - ck.eiju.num:,.0f}",
                f"{ck.settled_lo_sir:.4f}",
                f"{b.settled.sir:.4f}",
                f"{ck.settled_lo_u:.4f}",
                f"{b.settled.u:.4f}",
                f"{ck.special_permanent:,.0f}",
                f"{ck.special_permanent / b.settled.res_total:.3f}",
            ]
        )

    print("\n### (c-i) 来日外国人の分子に不法残留・不法滞在を戻す（分母は年末）")
    _head(
        [
            "年",
            "α 技能実習・留学・特定技能の不法残留",
            "β 短期滞在以外の不法残留",
            "γ 不法滞在の全部",
            *[f"SIR {NUM_LABEL[k]}" for k in NUM_STEPS],
            *[f"未調整の比 {NUM_LABEL[k]}" for k in NUM_STEPS],
        ]
    )
    for yr, b in bs.items():
        ck = cs[yr]
        grid = rainichi_grid(b, ck)
        us = [
            st.crude_ratio(
                ck.rainichi_num(b.rainichi.num, k), b.rainichi.res_total, b.y.jp_arrests, b.y.jp_pop
            )
            for k in NUM_STEPS
        ]
        _row(
            [
                yr,
                f"{ck.steps['alpha']:,}",
                f"{ck.steps['beta']:,}",
                f"{ck.steps['gamma']:,}",
                *[f"{grid[(k, 'end')]:.4f}" for k in NUM_STEPS],
                *[f"{x:.4f}" for x in us],
            ]
        )
    print("特定技能の不法残留は 2016–2019 年が NULL（制度が 2019 年 4 月から）で、0 として扱った。")

    print(
        "\n### (c-ii) 来日外国人の分母を前年末と当年末の平均に（構成は当年末、総数を平均に縮尺。"
        "2016 年は前年末の資格別が無いので計算しない）"
    )
    _head(
        [
            "年",
            "前年末（3 資格以外）",
            "当年末（3 資格以外）",
            "倍率 s",
            "期待検挙人員（平均）",
            "未調整の比（平均）",
            "SIR（平均）",
        ]
    )
    for yr, b in bs.items():
        ck = cs[yr]
        if ck.scale is None:
            continue
        _row(
            [
                yr,
                f"{bs[yr - 1].rainichi.res_total:,.0f}",
                f"{b.rainichi.res_total:,.0f}",
                f"{ck.scale:.4f}",
                f"{b.rainichi.e * ck.scale:,.1f}",
                f"{b.rainichi.u / ck.scale:.4f}",
                f"{rainichi_grid(b, ck)[('base', 'avg')]:.4f}",
            ]
        )

    print("\n### (c-i) × (c-ii) 来日外国人の SIR（分子 4 通り × 分母 2 通り）と範囲")
    _head(
        [
            "年",
            *[f"年末: {NUM_LABEL[k]}" for k in NUM_STEPS],
            *[f"平均: {NUM_LABEL[k]}" for k in NUM_STEPS],
            "範囲（最小〜最大）",
        ]
    )
    for yr, b in bs.items():
        grid = rainichi_grid(b, cs[yr])
        avg = [f"{grid[(k, 'avg')]:.4f}" if (k, "avg") in grid else "—" for k in NUM_STEPS]
        _row(
            [
                yr,
                *[f"{grid[(k, 'end')]:.4f}" for k in NUM_STEPS],
                *avg,
                f"{min(grid.values()):.4f}〜{max(grid.values()):.4f}",
            ]
        )

    print(
        "\n### report 用の 3 桁の表（元の値から丸めた。定着居住者は下限側〜上限側、上限側は分子に"
        "在日米軍関係者・在留資格不明の者を含む）"
    )
    _head(
        [
            "年",
            "来日: 未調整の比",
            "来日: 期待検挙人員",
            "来日: SIR（最初の仕様）",
            "来日: SIR の感度の範囲",
            "定着: 期待検挙人員",
            "定着: SIR 下限側",
            "定着: SIR 上限側",
            "永住者のみ: 未調整の比",
            "永住者のみ: 期待検挙人員",
            "永住者のみ: SIR",
            "全体: SIR",
        ]
    )
    for yr, b in bs.items():
        ck = cs[yr]
        grid = rainichi_grid(b, ck)
        _row(
            [
                yr,
                f"{b.rainichi.u:.3f}",
                f"{b.rainichi.e:,.1f}",
                f"{b.rainichi.sir:.3f}",
                f"{min(grid.values()):.3f}〜{max(grid.values()):.3f}",
                f"{b.settled.e:,.1f}",
                f"{ck.settled_lo_sir:.3f}",
                f"{b.settled.sir:.3f}",
                f"{ck.eiju.u:.3f}",
                f"{ck.eiju.e:,.1f}",
                f"{ck.eiju.sir:.3f}",
                f"{b.full.sir:.3f}",
            ]
        )
    _head(
        [
            "年",
            "来日: 未調整の比（最初の仕様）",
            "定着: 未調整の比 下限側",
            "定着: 未調整の比 上限側",
        ]
    )
    for yr, b in bs.items():
        _row([yr, f"{b.rainichi.u:.3f}", f"{cs[yr].settled_lo_u:.3f}", f"{b.settled.u:.3f}"])

    a0, a1 = bs[YEARS[0]], bs[END_YEAR]
    keys = ("rainichi", "settled")

    def w(b: YearB) -> dict[str, float]:
        return {k: getattr(b, k).e / b.full.e for k in keys}

    def sv(b: YearB) -> dict[str, float]:
        return {k: getattr(b, k).sir for k in keys}

    ss = shift_share(sv(a0), w(a0), sv(a1), w(a1))
    if abs(sum(w(a1)[k] * sv(a1)[k] for k in keys) - a1.full.sir) > 1e-9:
        msg = "全体の SIR ≠ 2 群の重み付き平均"
        raise ValueError(msg)
    print(
        f"\n### 全体の SIR の {YEARS[0]} → {END_YEAR} 年の変化の分解"
        "（全体 = 2 群の SIR を期待検挙人員の割合で重み付けした平均。定着居住者は上限側の値）"
    )
    print(
        f"重み（期待検挙人員の割合）: {YEARS[0]} 年 "
        f"来日 {w(a0)['rainichi']:.4f}・定着 {w(a0)['settled']:.4f}、"
        f"{END_YEAR} 年 来日 {w(a1)['rainichi']:.4f}・定着 {w(a1)['settled']:.4f}"
    )
    print(
        f"全体の SIR {a0.full.sir:.4f} → {a1.full.sir:.4f}（変化 {ss['total']:+.4f}）。"
        f"{YEARS[0]} 年の重みで {END_YEAR} 年の 2 群の SIR を平均すると {ss['cf_base_weights']:.4f}"
    )
    print(
        f"- {YEARS[0]} 年の重みで固定: 群の中 {ss['within_base_weights']:+.4f}、"
        f"割合の変化 {ss['weights_end_values']:+.4f}"
    )
    print(
        f"- {END_YEAR} 年の重みで固定: 群の中 {ss['within_end_weights']:+.4f}、"
        f"割合の変化 {ss['weights_base_values']:+.4f}"
    )

    # ---- figures
    fig_dir: Path = args.fig_dir
    fig_ratios(bs, cs, fig_dir / "r3b_ratios.png")
    fig_composition(bs[END_YEAR], fig_dir / "r3b_composition.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r3b_*.png"))))


if __name__ == "__main__":
    main()
