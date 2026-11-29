"""間接標準化（年齢階級 × 男女）の純粋関数（crime-japan H4、R3）。

設計書 `design/themes/crime-japan.md` H4 の「仕様の明確化（2026-11-29）」に合わせる。
- 年齢階級は 14–19 / 20–24 / 25–29 / 30–39 / 40–49 / 50–59 / 60 歳以上の 7 つ × 男女（`CELLS`）。
  14 歳未満は検挙人員が無いので期待値に入れない。
- 基準率 r(a,s) = 検挙人員(a,s) ÷ 人口(a,s)。期待検挙人員 E = Σ r(a,s) × 在留外国人(a,s)。
  標準化検挙比 SIR = 実際の検挙人員 ÷ E。
- 在留外国人の 5 歳階級（2022 年末以降）では、14 歳 = 10–14 歳階級 × `share14`（主仕様 1/5）。
  各歳の年は 14 歳の実数を使い、`share14` は効かない。性別「その他」と年齢不詳は数えずに人数を返す。
- R3b: 在留外国人統計テーブルデータの各歳の行は `single_age_bins` で
  `aggregate_residents` の入力にする。
- 判定: (a) 未調整の比 > 1 で整合。(b) 1 − SIR / 未調整の比 >= 0.20 で整合、それ未満は不支持。
  SIR の水準は 0.8 以上 1.25 以下で「同程度」、> 1.25「調整後も高い」、< 0.8「調整後は低い」。
  比較の前に小数 9 桁で丸める（R1 と同じ）。

基準率の分子・分母が外国人を含むことの偏り（設計書「変更（2026-11-29）」）は、
`expected_japanese`（外国人の検挙人員 x(a,s) と在留外国人を基準率から除いた期待値）と、
`extreme_allocations`（x の配分を動かしたときの期待値の最大・最小を与える配分）で算術として示す。

I/O は持たない。入力は (区分, 性別, 値) のタプル列か {(年齢階級, 性別): 値}。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

AGE_CLASSES = ("14-19", "20-24", "25-29", "30-39", "40-49", "50-59", "60+")
SEXES = ("male", "female")
CELLS: tuple[tuple[str, str], ...] = tuple((a, s) for a in AGE_CLASSES for s in SEXES)
Cell = tuple[str, str]

# 犯罪統計書 表 45 の階級 → 7 階級
NPA_CLASS_MAP = {
    "14-15": "14-19",
    "16-17": "14-19",
    "18-19": "14-19",
    "20-24": "20-24",
    "25-29": "25-29",
    "30-39": "30-39",
    "40-49": "40-49",
    "50-59": "50-59",
    "60+": "60+",
}
MAX_AGE = 100  # 人口推計の最高齢の行（100 歳以上）
_DIGITS = 9


def class_of_age(age: int) -> str | None:
    """各歳 → 7 階級（14 歳未満は None）。"""
    if age < 14:
        return None
    for lo, name in ((60, "60+"), (50, "50-59"), (40, "40-49"), (30, "30-39")):
        if age >= lo:
            return name
    if age >= 25:
        return "25-29"
    if age >= 20:
        return "20-24"
    return "14-19"


def _empty() -> dict[Cell, float]:
    return dict.fromkeys(CELLS, 0.0)


# ---- aggregation --------------------------------------------------------------------------------


def aggregate_arrests(rows: Iterable[tuple[str, str, float]]) -> dict[Cell, float]:
    """表 45 の (age_class, sex, 検挙人員) → 7 階級 × 男女。

    9 階級 × 2 性別が 1 行ずつ揃わなければ止まる。
    """
    seen: set[tuple[str, str]] = set()
    out = _empty()
    for cls, sex, n in rows:
        if cls not in NPA_CLASS_MAP or sex not in SEXES:
            msg = f"unknown age class / sex: {cls} {sex}"
            raise ValueError(msg)
        if (cls, sex) in seen:
            msg = f"duplicate row: {cls} {sex}"
            raise ValueError(msg)
        seen.add((cls, sex))
        out[(NPA_CLASS_MAP[cls], sex)] += float(n)
    missing = sorted({(c, s) for c in NPA_CLASS_MAP for s in SEXES} - seen)
    if missing:
        msg = f"missing rows: {missing}"
        raise ValueError(msg)
    return out


def aggregate_population(rows: Iterable[tuple[int, str, float]]) -> dict[Cell, float]:
    """人口推計の各歳 (age 0..100, sex, 人口) → 7 階級 × 男女（14 歳未満は落とす）。

    年齢 0..100 × 男女が 1 行ずつ揃わなければ止まる（単位は入力のまま）。
    """
    seen: set[tuple[int, str]] = set()
    out = _empty()
    for age, sex, v in rows:
        if sex not in SEXES or not 0 <= age <= MAX_AGE:
            msg = f"unknown age / sex: {age} {sex}"
            raise ValueError(msg)
        if (age, sex) in seen:
            msg = f"duplicate row: {age} {sex}"
            raise ValueError(msg)
        seen.add((age, sex))
        cls = class_of_age(age)
        if cls is not None:
            out[(cls, sex)] += float(v)
    missing = sorted({(a, s) for a in range(MAX_AGE + 1) for s in SEXES} - seen)
    if missing:
        msg = f"missing ages: {missing[:5]}"
        raise ValueError(msg)
    return out


def aggregate_residents(
    rows: Iterable[tuple[int | None, int | None, str, float]], *, share14: float
) -> tuple[dict[Cell, float], dict[str, float]]:
    """在留外国人 (age_lo, age_hi, sex, 人数) → (7 階級 × 男女, 期待値に入れなかった人数)。

    - age_hi = None は「age_lo 歳以上」。age_lo = None は年齢不詳（数えずに `unknown_age` へ）。
    - sex = other は数えずに `other_sex` へ。
    - 男女それぞれで、年齢区分が 0 歳から切れ目も重なりもなく並び、最後が「◯歳以上」で
      なければ止まる。
    - 14 歳を下端以外に含む区分（10–14 歳など、上端 = 14）は 人数 × share14 を 14–19 歳に入れる。
      それ以外で 2 つの階級にまたがる区分は止まる。
    """
    if not 0.0 <= share14 <= 1.0:
        msg = f"share14 must be in [0, 1]: {share14}"
        raise ValueError(msg)
    excluded = {"unknown_age": 0.0, "other_sex": 0.0}
    bins: dict[str, list[tuple[int, int | None, float]]] = {s: [] for s in SEXES}
    for lo, hi, sex, n in rows:
        if sex == "other":
            excluded["other_sex"] += n
            continue
        if sex not in SEXES:
            msg = f"unknown sex: {sex}"
            raise ValueError(msg)
        if lo is None:
            excluded["unknown_age"] += n
            continue
        bins[sex].append((lo, hi, float(n)))
    out = _empty()
    for sex in SEXES:
        bs = sorted(bins[sex], key=lambda b: (b[0], -1 if b[1] is None else b[1]))
        nxt = 0
        for i, (lo, hi, _n) in enumerate(bs):
            last = i == len(bs) - 1
            if lo != nxt or (hi is None) != last or (hi is not None and hi < lo):
                msg = f"{sex}: age bins do not cover 0.. contiguously (at {lo}-{hi})"
                raise ValueError(msg)
            nxt = hi + 1 if hi is not None else nxt
        if not bs:
            msg = f"{sex}: age bins do not cover 0.. (no rows)"
            raise ValueError(msg)
        for lo, hi, n in bs:
            if hi is None:
                if class_of_age(lo) != "60+":
                    msg = f"{sex}: open bin {lo}+ runs across classes"
                    raise ValueError(msg)
                out[("60+", sex)] += n
            elif hi < 14:
                continue
            elif lo < 14:
                if hi != 14:
                    msg = f"{sex}: bin {lo}-{hi} runs across 14"
                    raise ValueError(msg)
                out[("14-19", sex)] += n * share14
            else:
                c_lo, c_hi = class_of_age(lo), class_of_age(hi)
                if c_lo != c_hi or c_lo is None:
                    msg = f"{sex}: bin {lo}-{hi} runs across classes"
                    raise ValueError(msg)
                out[(c_lo, sex)] += n
    return out, excluded


# ---- rates, expected, SIR -----------------------------------------------------------------------


def _check_cells(d: Mapping[Cell, float], name: str) -> None:
    if set(d) != set(CELLS):
        msg = f"{name}: cells must be the 7 classes × 2 sexes"
        raise ValueError(msg)


def base_rates(
    arrests: Mapping[Cell, float], population: Mapping[Cell, float]
) -> dict[Cell, float]:
    """r(a,s) = 検挙人員 ÷ 人口（人口と同じ単位当たり）。"""
    _check_cells(arrests, "arrests")
    _check_cells(population, "population")
    if any(population[c] <= 0 for c in CELLS):
        msg = "population must be positive in every cell"
        raise ValueError(msg)
    return {c: arrests[c] / population[c] for c in CELLS}


def expected(rates: Mapping[Cell, float], residents: Mapping[Cell, float]) -> dict[Cell, float]:
    """期待検挙人員の内訳 r(a,s) × F(a,s)。"""
    _check_cells(rates, "rates")
    _check_cells(residents, "residents")
    return {c: rates[c] * residents[c] for c in CELLS}


def sir(observed: float, expected_total: float) -> float:
    """標準化検挙比 = 実際 ÷ 期待。"""
    if not expected_total > 0:
        msg = f"expected must be positive: {expected_total}"
        raise ValueError(msg)
    return observed / expected_total


def crude_ratio(num: float, pop: float, ref_num: float, ref_pop: float) -> float:
    """未調整の比 (num / pop) ÷ (ref_num / ref_pop)。"""
    if not (pop > 0 and ref_pop > 0 and ref_num > 0):
        msg = "crude ratio needs positive denominators"
        raise ValueError(msg)
    return (num / pop) / (ref_num / ref_pop)


# ---- judgement ----------------------------------------------------------------------------------


def judge_a(u: float) -> str:
    """H4(a): 未調整の比 > 1 で整合、<= 1 で不支持。"""
    if math.isnan(u):
        return "判定不能"
    return "整合" if round(u, _DIGITS) > 1.0 else "不支持"


def judge_b(s: float, u: float) -> tuple[float, str]:
    """H4(b): 縮小率 = 1 − SIR / 未調整の比。

    >= 0.20 で整合（「構成で一部説明される」）、未満は不支持。
    """
    if math.isnan(s) or math.isnan(u) or u <= 0:
        return math.nan, "判定不能"
    red = 1.0 - s / u
    return red, "整合" if round(red, _DIGITS) >= 0.2 else "不支持"


def level_label(s: float) -> str:
    """SIR の水準: 0.8〜1.25（両端を含む）同程度、> 1.25 調整後も高い、< 0.8 調整後は低い。"""
    if math.isnan(s):
        return "判定不能"
    s = round(s, _DIGITS)
    if s > 1.25:
        return "調整後も高い"
    if s < 0.8:
        return "調整後は低い"
    return "同程度"


# ---- base rate excluding foreigners (bounds arithmetic) -----------------------------------------


def expected_japanese(
    arrests: Mapping[Cell, float],
    population: Mapping[Cell, float],
    residents: Mapping[Cell, float],
    removed: Mapping[Cell, float],
) -> dict[Cell, float]:
    """基準率から外国人を除いた期待値の内訳: F(a,s) × (A − x) / (P − F)。

    x(a,s) = 基準率の分子から除く外国人の検挙人員（配分は呼び手が決める）。
    人口から在留外国人を引く。
    x > A、x < 0、F >= P のセルがあれば止まる。
    """
    for d, name in ((arrests, "arrests"), (population, "population"), (residents, "residents")):
        _check_cells(d, name)
    _check_cells(removed, "removed")
    out: dict[Cell, float] = {}
    for c in CELLS:
        if removed[c] < 0 or removed[c] > arrests[c] + 1e-9:
            msg = f"{c}: removed {removed[c]} exceeds arrests {arrests[c]} (or is negative)"
            raise ValueError(msg)
        rest = population[c] - residents[c]
        if rest <= 0:
            msg = f"{c}: residents {residents[c]} >= population {population[c]}"
            raise ValueError(msg)
        out[c] = residents[c] * (arrests[c] - removed[c]) / rest
    return out


def proportional_allocation(weights: Mapping[Cell, float], total: float) -> dict[Cell, float]:
    """total を weights に比例して 14 セルに配る。"""
    _check_cells(weights, "weights")
    w = sum(weights.values())
    if w <= 0:
        msg = "weights must have a positive sum"
        raise ValueError(msg)
    return {c: total * weights[c] / w for c in CELLS}


def extreme_allocations(
    arrests: Mapping[Cell, float],
    population: Mapping[Cell, float],
    residents: Mapping[Cell, float],
    total: float,
) -> tuple[dict[Cell, float], dict[Cell, float]]:
    """0 <= x(a,s) <= A(a,s)、Σx = total の下で、`expected_japanese` の合計を最大・最小にする配分。

    期待値の合計 = Σ F·A/(P−F) − Σ w·x（w = F/(P−F)）は x について線形なので、
    w の小さいセルから詰めると最大、大きいセルから詰めると最小になる（同じ w は CELLS の順）。
    戻り値は (最大にする配分, 最小にする配分)。total が Σ A を超えれば止まる。
    """
    for d, name in ((arrests, "arrests"), (population, "population"), (residents, "residents")):
        _check_cells(d, name)
    if total < 0 or total > sum(arrests.values()) + 1e-9:
        msg = f"total {total} exceeds all arrests (or is negative)"
        raise ValueError(msg)
    w = {c: residents[c] / (population[c] - residents[c]) for c in CELLS}
    order = sorted(CELLS, key=lambda c: (w[c], CELLS.index(c)))

    def fill(seq: list[Cell]) -> dict[Cell, float]:
        x = dict.fromkeys(CELLS, 0.0)
        left = total
        for c in seq:
            take = min(arrests[c], left)
            x[c] = take
            left -= take
            if left <= 0:
                break
        return x

    return fill(order), fill(list(reversed(order)))


# ---- single-age rows of the status × sex × age table (R3b) --------------------------------------

OPEN_AGE = 80  # 在留外国人統計テーブルデータの上端「80歳以上」


def single_age_bins(
    rows: Iterable[tuple[int | None, bool, bool, str, float]],
) -> list[tuple[int | None, int | None, str, float]]:
    """テーブルデータの (age, age_open, age_unknown, sex, 人数) → `aggregate_residents` の入力。

    - 男女それぞれ 0〜79 歳の各歳と「80 歳以上」(80, None) を 1 行ずつ返す（行の無い年齢は 0 人）。
      同じ年齢の行（別の在留資格など）は足す。
    - age >= 80 の各歳（2019 年末は 0〜118 歳）は「80 歳以上」に足す。age_open は age = 80 の
      ときだけ許し、同じ入力に age_open と 81 歳以上の各歳が混ざれば止まる
      （上端の扱いが 2 通りになるため）。
    - 年齢不詳（age_unknown）は (None, None, sex, n)、性別 other はそのまま渡す
      （`aggregate_residents` が数えずに人数を返す）。
    """
    by: dict[tuple[str, int], float] = {}
    passthrough: list[tuple[int | None, int | None, str, float]] = []
    has_open = has_above = False
    for age, age_open, age_unknown, sex, n in rows:
        if sex not in (*SEXES, "other"):
            msg = f"unknown sex: {sex}"
            raise ValueError(msg)
        if age_unknown:
            passthrough.append((None, None, sex, float(n)))
            continue
        if age is None or age < 0:
            msg = f"bad age: {age}"
            raise ValueError(msg)
        if age_open:
            if age != OPEN_AGE:
                msg = f"open bin must start at {OPEN_AGE}: {age}"
                raise ValueError(msg)
            has_open = True
        elif age > OPEN_AGE:
            has_above = True
        if has_open and has_above:
            msg = f"open bin {OPEN_AGE}+ and single ages above {OPEN_AGE} are mixed"
            raise ValueError(msg)
        if sex == "other":
            passthrough.append((age, age, sex, float(n)))
            continue
        key = (sex, min(age, OPEN_AGE))
        by[key] = by.get(key, 0.0) + float(n)
    out: list[tuple[int | None, int | None, str, float]] = []
    for sex in SEXES:
        out += [(a, a, sex, by.get((sex, a), 0.0)) for a in range(OPEN_AGE)]
        out.append((OPEN_AGE, None, sex, by.get((sex, OPEN_AGE), 0.0)))
    return out + passthrough
