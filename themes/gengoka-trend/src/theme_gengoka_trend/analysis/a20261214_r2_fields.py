"""R2: 題名に「言語化」を含む図書の NDC 綱別の構成と広がり（H2）。記述のみ。

事前登録: design/themes/gengoka-trend.md（2026-12-13）。
  追記 2026-12-13・2026-12-14 は判定基準を変えていない。
  分野   = NDC の第 2 次区分（綱、2 桁）。NDC が無い書誌は「分類なし」として件数を報告し、
           分野の指標から除く。1 冊に ndc9 と ndc10 の両方があれば ndc10（stage で済み）。
  H2(a)  有効分野数 = exp(シャノン・エントロピー)。2020〜2025 年 ÷ 2005〜2014 年 が
         1.5 以上 整合、1.2 未満 不支持、間は部分的。基準期の件数が 30 件未満なら判定不能。
         補助: 両期間から同じ件数を全通りの期待値で揃える希薄化（rarefaction）後の分野数。
  H2(b)  基準期から 2020〜2025 年への年平均件数の増加分を綱ごとに分ける。
         15・33・80・81 の 4 綱の占める割合が 5 割以上 整合、3 割未満 不支持、間は部分的。
  記述   各期間の上位 5 綱。基準期に最大だった綱。
  期間   2025 年は暫定。判定は 2024 年までの版（2020〜2024 年）も併記する（設計書「期間」）。

設計書に定めが無く、このスクリプトで決めたこと（report に書く）:
  - H2(a) の「基準期の件数」は、分野の指標に入る NDC のある冊数（分類なしを除く）とする。
    分類なしを含む冊数も併記する。どちらで数えても 30 件未満かどうかは同じ（値を見た後に決めた）。
  - 希薄化で揃える件数は、2 期間のうち NDC のある冊数が少ない方の冊数。
  - H2(b) の増加分の合計は NDC のある綱だけで足す（分類なしは「分野の指標から除く」に従う）。
    合計が 0 以下なら割合は定義できないので判定不能とする。減った綱も合計に入れる
    （入れない版も点検として出す。share_of の positive_only）。
  - 年平均 = 期間の冊数 ÷ 期間の年数（基準期 10 年、2020〜2025 年 6 年）。
  - 上位 5 綱は冊数の多い順、同数は綱の番号順。5 位と同数で表から外れた綱は名前を書き添える。
  - 比較の前に小数 9 桁で丸める（R1 と同じ）。

探索的（判定に使わない）: 書誌を最初の出版年で 1 回だけ数える版（設計書の追記で併記を決めた）、
2023〜2025 年の版、分類なしを増加分の合計に含めた版、4 綱の本を何冊ほかの綱へ移すと H2(b) の
判定が変わるか（books_to_flip）、2023 年以降の綱の中の 3 桁の内訳。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と
data/staged/ndl/title_hits.parquet のみ。乱数・現在時刻なし
（希薄化は超幾何分布の期待値で計算する）。

    uv run python -m theme_gengoka_trend.analysis.a20261214_r2_fields \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]

純粋関数（effective_number, rarefied_richness, increase_by_class, share_of, judge_h2a, judge_h2b,
top_k, largest, class_counts, edition_counts）は tests/test_analysis_r2.py で検証する。
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    BASE,
    GRID,
    INK,
    MUTED,
    ROOT_DIR,
    SERIES,
    SOURCE_TEXT,
    SPAN,
    THEME_DIR,
    _head,
    _plt,
    _style,
    book_series,
    check_against_titles,
    load,
)
from theme_gengoka_trend.terms import TARGET

RECENT = (2020, 2025)
RECENT_2024 = (2020, 2024)
LATE = (2023, 2025)
FOCAL: tuple[str, ...] = ("15", "33", "80", "81")
MIN_BASE_N = 30
TOP = 5

_DIGITS = 9

# 綱名: NDC 新訂 10 版の綱表に基づき分析者が記入。Wikipedia の新訂 10 版の綱目表と 100 綱を照合済み
# （2026-12-14、区切りの記号以外は一致。日本図書館協会の原本とは未照合）。
# 綱名の表はここ 1 か所だけに置く（照合後はこのコメントと report の注記を書き換える）。
# report・stdout で触れる 3 桁の名前（336・816・159・809 など）も同じ扱い。
NDC2_NAMES: dict[str, str] = {
    "00": "総記",
    "01": "図書館．図書館情報学",
    "02": "図書．書誌学",
    "03": "百科事典．用語索引",
    "04": "一般論文集．一般講演集．雑著",
    "05": "逐次刊行物．一般年鑑",
    "06": "団体．博物館",
    "07": "ジャーナリズム．新聞",
    "08": "叢書．全集．選集",
    "09": "貴重書．郷土資料．その他の特別コレクション",
    "10": "哲学",
    "11": "哲学各論",
    "12": "東洋思想",
    "13": "西洋哲学",
    "14": "心理学",
    "15": "倫理学．道徳",
    "16": "宗教",
    "17": "神道",
    "18": "仏教",
    "19": "キリスト教．ユダヤ教",
    "20": "歴史．世界史．文化史",
    "21": "日本史",
    "22": "アジア史．東洋史",
    "23": "ヨーロッパ史．西洋史",
    "24": "アフリカ史",
    "25": "北アメリカ史",
    "26": "南アメリカ史",
    "27": "オセアニア史．両極地方史",
    "28": "伝記",
    "29": "地理．地誌．紀行",
    "30": "社会科学",
    "31": "政治",
    "32": "法律",
    "33": "経済",
    "34": "財政",
    "35": "統計",
    "36": "社会",
    "37": "教育",
    "38": "風俗習慣．民俗学．民族学",
    "39": "国防．軍事",
    "40": "自然科学",
    "41": "数学",
    "42": "物理学",
    "43": "化学",
    "44": "天文学．宇宙科学",
    "45": "地球科学．地学",
    "46": "生物科学．一般生物学",
    "47": "植物学",
    "48": "動物学",
    "49": "医学．薬学",
    "50": "技術．工学",
    "51": "建設工学．土木工学",
    "52": "建築学",
    "53": "機械工学．原子力工学",
    "54": "電気工学",
    "55": "海洋工学．船舶工学．兵器．軍事工学",
    "56": "金属工学．鉱山工学",
    "57": "化学工業",
    "58": "製造工業",
    "59": "家政学．生活科学",
    "60": "産業",
    "61": "農業",
    "62": "園芸．造園",
    "63": "蚕糸業",
    "64": "畜産業．獣医学",
    "65": "林業．狩猟",
    "66": "水産業",
    "67": "商業",
    "68": "運輸．交通．観光事業",
    "69": "通信事業",
    "70": "芸術．美術",
    "71": "彫刻．オブジェ",
    "72": "絵画．書．書道",
    "73": "版画．印章．篆刻．印譜",
    "74": "写真．印刷",
    "75": "工芸",
    "76": "音楽．舞踊．バレエ",
    "77": "演劇．映画．大衆芸能",
    "78": "スポーツ．体育",
    "79": "諸芸．娯楽",
    "80": "言語",
    "81": "日本語",
    "82": "中国語．その他の東洋の諸言語",
    "83": "英語",
    "84": "ドイツ語．その他のゲルマン諸語",
    "85": "フランス語．プロバンス語",
    "86": "スペイン語．ポルトガル語",
    "87": "イタリア語．その他のロマンス諸語",
    "88": "ロシア語．その他のスラブ諸語",
    "89": "その他の諸言語",
    "90": "文学",
    "91": "日本文学",
    "92": "中国文学．その他の東洋文学",
    "93": "英米文学",
    "94": "ドイツ文学．その他のゲルマン文学",
    "95": "フランス文学．プロバンス文学",
    "96": "スペイン文学．ポルトガル文学",
    "97": "イタリア文学．その他のロマンス文学",
    "98": "ロシア・ソビエト文学．その他のスラブ文学",
    "99": "その他の諸言語文学",
}


# ---- pure helpers -------------------------------------------------------------------------------


def _positive(counts: Mapping[str, int]) -> dict[str, int]:
    if any(v < 0 for v in counts.values()):
        msg = f"negative count in {dict(counts)}"
        raise ValueError(msg)
    return {k: v for k, v in counts.items() if v > 0}


def effective_number(counts: Mapping[str, int]) -> float:
    """有効分野数 = exp(H)、H = −Σ p ln p（自然対数）。冊数 0 の綱は数えない。冊数 0 なら nan。"""
    c = _positive(counts)
    n = sum(c.values())
    if n == 0:
        return math.nan
    h = -sum(v / n * math.log(v / n) for v in c.values())
    return math.exp(h)


def rarefied_richness(counts: Mapping[str, int], n: int) -> float:
    """n 冊を非復元で抜き出したときの綱の数の期待値（全通りの平均。超幾何分布の式、乱数なし）。

    E[S_n] = Σ_i (1 − C(N − N_i, n) / C(N, n))。1 <= n <= N でなければ止まる。
    """
    c = _positive(counts)
    total = sum(c.values())
    if not 1 <= n <= total:
        msg = f"n must be in 1..{total}, got {n}"
        raise ValueError(msg)
    denom = math.comb(total, n)
    e = sum(Fraction(denom - math.comb(total - v, n), denom) for v in c.values())
    return float(e)


def increase_by_class(
    base: Mapping[str, int], base_years: int, recent: Mapping[str, int], recent_years: int
) -> dict[str, float]:
    """綱ごとの年平均冊数の増加分 = recent の冊数 ÷ 年数 − base の冊数 ÷ 年数。"""
    if base_years <= 0 or recent_years <= 0:
        msg = f"years must be positive, got {base_years} and {recent_years}"
        raise ValueError(msg)
    keys = sorted(set(base) | set(recent))
    return {k: recent.get(k, 0) / recent_years - base.get(k, 0) / base_years for k in keys}


def share_of(
    increase: Mapping[str, float], classes: Iterable[str], *, positive_only: bool = False
) -> float:
    """classes の増加分の和 ÷ 全綱の増加分の和。合計が 0 以下なら nan。

    positive_only = True は、分母を増えた綱（増加分 > 0）だけの和にする（減った綱を入れない版）。
    """
    vals = [v for v in increase.values() if not positive_only or v > 0]
    total = sum(vals)
    if round(total, _DIGITS) <= 0:
        return math.nan
    part = sum(increase.get(k, 0.0) for k in classes)
    return part / total


def _band(r: float, good: float, bad: float) -> str:
    if math.isnan(r):
        return "判定不能"
    r = round(r, _DIGITS)
    if r >= good:
        return "整合"
    if r < bad:
        return "不支持"
    return "部分的"


def judge_h2a(ratio: float, *, base_n: int, min_base_n: int = MIN_BASE_N) -> str:
    """有効分野数の比: 基準期の件数が min_base_n 未満なら判定不能。>= 1.5 整合、< 1.2 不支持。"""
    if base_n < min_base_n:
        return "判定不能"
    return _band(ratio, 1.5, 1.2)


def judge_h2b(share: float) -> str:
    """4 綱の割合: >= 0.5 整合、< 0.3 不支持、間は部分的。"""
    return _band(share, 0.5, 0.3)


def top_k(counts: Mapping[str, int], k: int = TOP) -> tuple[list[tuple[str, int]], list[str]]:
    """冊数の多い順（同数は綱の番号順）に k 綱。k 位と同数で外れた綱の番号も返す。冊数 0 は除く。"""
    c = sorted(_positive(counts).items(), key=lambda kv: (-kv[1], kv[0]))
    top = c[:k]
    tied = [code for code, v in c[k:] if top and v == top[-1][1]]
    return top, tied


def largest(counts: Mapping[str, int]) -> list[str]:
    """冊数が最大の綱（同数ならすべて、番号順）。冊数 0 だけなら空。"""
    c = _positive(counts)
    if not c:
        return []
    m = max(c.values())
    return sorted(k for k, v in c.items() if v == m)


def _issued_year(r: Mapping[str, object]) -> int:
    return int(str(r["issued"])[:4])


def class_counts(
    rows: Iterable[Mapping[str, object]],
    period: tuple[int, int],
    *,
    by: Literal["searched", "issued"] = "searched",
) -> tuple[dict[str, int], int]:
    """数えた書誌の綱別の冊数と、分類なしの冊数。

    by = "searched": 検索した年（year）が期間内の行をすべて数える（主仕様。同じ書誌が 2 回出うる）。
    by = "issued": 書誌（bib_id）を最初の出版年（issued）で 1 回だけ数える（探索的）。
    同じ書誌に違う綱・出版年があれば止まる。
    """
    lo, hi = period
    out: Counter[str] = Counter()
    none = 0
    if by == "searched":
        for r in rows:
            if not r["counted"] or not lo <= int(str(r["year"])) <= hi:
                continue
            if r["ndc2"] is None:
                none += 1
            else:
                out[str(r["ndc2"])] += 1
        return dict(out), none
    seen: dict[str, tuple[int, object]] = {}
    for r in rows:
        if not r["counted"]:
            continue
        b, key = str(r["bib_id"]), (_issued_year(r), r["ndc2"])
        prev = seen.setdefault(b, key)
        if prev != key:
            msg = f"bib {b}: two issued years or class {prev} and {key}"
            raise ValueError(msg)
    for iy, c in seen.values():
        if not lo <= iy <= hi:
            continue
        if c is None:
            none += 1
        else:
            out[str(c)] += 1
    return dict(out), none


def edition_counts(rows: Iterable[Mapping[str, object]], period: tuple[int, int]) -> dict[str, int]:
    """検索した年が期間内の数えた行の NDC の版（ndc10 / ndc9 / なし）。"""
    lo, hi = period
    out = {"ndc10": 0, "ndc9": 0, "なし": 0}
    for r in rows:
        if not r["counted"] or not lo <= int(str(r["year"])) <= hi:
            continue
        e = r["ndc_edition"]
        if e is None:
            out["なし"] += 1
        elif int(str(e)) == 10:
            out["ndc10"] += 1
        elif int(str(e)) == 9:
            out["ndc9"] += 1
        else:
            msg = f"unexpected NDC edition {e}"
            raise ValueError(msg)
    return out


# ---- comparison of two periods -----------------------------------------------------------------


@dataclass(frozen=True)
class Spread:
    base_n: int  # 基準期の NDC のある冊数（H2(a) の 30 件の条件はこれで見る）
    base_none: int
    recent_n: int
    recent_none: int
    base_classes: int
    recent_classes: int
    base_eff: float
    recent_eff: float
    ratio: float
    rare_n: int
    base_rare: float
    recent_rare: float
    judge: str


def spread(
    base: Mapping[str, int], base_none: int, recent: Mapping[str, int], recent_none: int
) -> Spread:
    bn, rn = sum(_positive(base).values()), sum(_positive(recent).values())
    be, re_ = effective_number(base), effective_number(recent)
    ratio = re_ / be if bn and rn else math.nan
    m = min(bn, rn)
    return Spread(
        base_n=bn,
        base_none=base_none,
        recent_n=rn,
        recent_none=recent_none,
        base_classes=len(_positive(base)),
        recent_classes=len(_positive(recent)),
        base_eff=be,
        recent_eff=re_,
        ratio=ratio,
        rare_n=m,
        base_rare=rarefied_richness(base, m) if m else math.nan,
        recent_rare=rarefied_richness(recent, m) if m else math.nan,
        judge=judge_h2a(ratio, base_n=bn),
    )


@dataclass(frozen=True)
class Breakdown:
    increase: dict[str, float]
    total: float
    focal: float
    share: float
    judge: str


def breakdown(
    base: Mapping[str, int], base_years: int, recent: Mapping[str, int], recent_years: int
) -> Breakdown:
    inc = increase_by_class(base, base_years, recent, recent_years)
    sh = share_of(inc, FOCAL)
    return Breakdown(inc, sum(inc.values()), sum(inc.get(k, 0.0) for k in FOCAL), sh, judge_h2b(sh))


def books_to_flip(
    base: Mapping[str, int], base_years: int, recent: Mapping[str, int], recent_years: int
) -> int | None:
    """探索的: 比較期の 4 綱の本を何冊ほかの綱へ移すと H2(b) の判定が変わるか（最小の冊数）。

    1 冊移すごとに 4 綱の増加分が 1 ÷ 年数 減り、合計は変わらない。どの 4 綱から移しても同じ。
    移せる本が尽きても変わらなければ None。
    """
    start = breakdown(base, base_years, recent, recent_years).judge
    moved = dict(recent)
    for x in range(1, sum(recent.get(k, 0) for k in FOCAL) + 1):
        k = next(k for k in FOCAL if moved.get(k, 0) > 0)
        moved[k] -= 1
        moved["__moved__"] = moved.get("__moved__", 0) + 1
        if breakdown(base, base_years, moved, recent_years).judge != start:
            return x
    return None


def _nyears(p: tuple[int, int]) -> int:
    return p[1] - p[0] + 1


# ---- figures -------------------------------------------------------------------------------------


FOCAL_COLORS = {"15": SERIES[3], "33": SERIES[0], "80": SERIES[2], "81": SERIES[1]}
OTHER_COLOR = "#a9b8c9"
NONE_COLOR = "#e2e2e2"


def _label(code: str) -> str:
    return f"{code} {NDC2_NAMES[code]}"


def fig_periods(periods: Sequence[tuple[str, Mapping[str, int], int]], path: Path) -> None:
    """期間ごとの綱別の冊数（横棒、パネルは期間ごと）。綱は全期間の和の多い順。分類なしは最後。"""
    plt = _plt()
    union: Counter[str] = Counter()
    for _, c, _n in periods:
        union.update(c)
    codes = [k for k, _ in sorted(union.items(), key=lambda kv: (-kv[1], kv[0]))]
    labels = [_label(k) for k in codes] + ["分類なし（NDC が無い）"]
    fig, axes = plt.subplots(1, len(periods), figsize=(11.6, 5.6), sharey=True)
    for ax, (name, c, none) in zip(axes, periods, strict=True):
        vals = [c.get(k, 0) for k in codes] + [none]
        colors = [FOCAL_COLORS.get(k, OTHER_COLOR) for k in codes] + [NONE_COLOR]
        ys = list(range(len(labels)))
        ax.barh(ys, vals, color=colors, height=0.7)
        for y, v in zip(ys, vals, strict=True):
            if v:
                ax.annotate(
                    f"{v}",
                    (v, y),
                    xytext=(2, 0),
                    textcoords="offset points",
                    va="center",
                    fontsize=6.5,
                    color=INK,
                )
        n = sum(c.values())
        ax.set_title(f"{name}\nNDC あり {n} 冊、分類なし {none} 冊", fontsize=8, loc="left")
        ax.set_yticks(ys, labels, fontsize=7)
        ax.set_xlim(0, max(max(vals), 1) * 1.25)
        ax.set_xlabel("冊（検索した年で数えた行）", fontsize=7.5)
        _style(ax)
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.grid(axis="y", visible=False)
    axes[0].invert_yaxis()  # sharey なので 1 回だけ（面ごとに呼ぶと面の数で向きが変わる）
    fig.suptitle(
        "題名に「言語化」を含む図書の NDC 綱別の冊数（期間別）", fontsize=10, x=0.01, ha="left"
    )
    fig.text(
        0.01,
        0.035,
        "色: 青 = 33、橙 = 81、緑 = 80、黄 = 15（H2(b) の 4 綱）、灰青 = ほかの綱、"
        "薄灰 = 分類なし（分野の指標から除く）。2025 年は暫定。"
        "横軸の尺度は面ごとに違う（面の間で冊数を比べるときは棒の横の数字を見る）。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_yearly(
    by_year: Mapping[int, Mapping[str, int]], none_by_year: Mapping[int, int], path: Path
) -> None:
    """年別の冊数を、4 綱・ほかの綱・分類なしで積み上げ。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    ys = list(range(SPAN[0], SPAN[1] + 1))
    bottom = [0] * len(ys)
    layers: list[tuple[str, list[int], str]] = [
        (_label(k), [by_year[y].get(k, 0) for y in ys], FOCAL_COLORS[k]) for k in FOCAL
    ]
    layers.append(
        (
            "ほかの綱",
            [sum(v for k, v in by_year[y].items() if k not in FOCAL) for y in ys],
            OTHER_COLOR,
        )
    )
    layers.append(("分類なし（NDC が無い）", [none_by_year[y] for y in ys], NONE_COLOR))
    for name, vals, color in layers:
        ax.bar(ys, vals, bottom=bottom, color=color, width=0.72, label=name)
        bottom = [b + v for b, v in zip(bottom, vals, strict=True)]
    for y, tot in zip(ys, bottom, strict=True):
        if tot:
            ax.annotate(
                f"{tot}",
                (y, tot),
                xytext=(0, 2),
                textcoords="offset points",
                fontsize=6,
                ha="center",
                color=INK,
            )
    ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
    ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
    ax.set_ylim(0, max(max(bottom), 1) * 1.1)
    ax.set_ylabel("題名に「言語化」を含む図書（冊）", fontsize=8, color=INK)
    n = sum(bottom)
    ax.set_xlabel(
        f"検索した年（n = 26 年、のべ {n} 冊。灰色の帯 = 基準期 2005–2014、"
        "橙の帯 = 2020–2025。2025 年は暫定）",
        fontsize=7.5,
    )
    ax.set_title(
        "題名に「言語化」を含む図書の年別の冊数（NDC 綱別の積み上げ）", fontsize=10, loc="left"
    )
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    _style(ax)
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _f(x: float, d: int = 3) -> str:
    return "–" if math.isnan(x) else f"{x:.{d}f}"


def _p(p: tuple[int, int]) -> str:
    return f"{p[0]}–{p[1]}"


def _names(codes: Iterable[str]) -> str:
    return "、".join(f"{k}（{NDC2_NAMES[k]}）" for k in codes) or "–"


def _print_top(name: str, counts: Mapping[str, int]) -> None:
    top, tied = top_k(counts)
    cells = "、".join(f"{k} {NDC2_NAMES[k]} {v}" for k, v in top) or "–"
    extra = f"（5 位と同数で外れた綱: {_names(tied)}）" if tied else ""
    print(f"| {name} | {sum(counts.values())} | {cells}{extra} |")


def _print_spread(name: str, s: Spread) -> None:
    print(
        f"| {name} | {s.base_n}（分類なし {s.base_none}） "
        f"| {s.recent_n}（分類なし {s.recent_none}）"
        f" | {s.base_classes} → {s.recent_classes} | {_f(s.base_eff)} → {_f(s.recent_eff)}"
        f" | {_f(s.ratio)} | {s.rare_n} 冊: {_f(s.base_rare)} → {_f(s.recent_rare)} | {s.judge} |"
    )


def _print_breakdown_row(name: str, b: Breakdown, judged: bool) -> None:
    j = b.judge if judged else f"（参考: {b.judge}）"
    print(f"| {name} | {_f(b.total)} | {_f(b.focal)} | {_f(b.share)} | {j} |")


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, titles = load(args.data_dir)
    fig_dir: Path = args.fig_dir

    s = book_series(panel)
    check_against_titles(panel, titles, s)
    books = titles.filter(pl.col("corpus") == "books")
    tg = books.filter(pl.col("term") == TARGET).sort("year", "bib_id")
    rows = list(tg.iter_rows(named=True))
    ys = list(range(SPAN[0], SPAN[1] + 1))

    # 年別の綱別（検索した年）。mart の ndc:NN / ndc:none と照合する。
    by_year: dict[int, dict[str, int]] = {}
    none_by_year: dict[int, int] = {}
    for y in ys:
        by_year[y], none_by_year[y] = class_counts(rows, (y, y))
    seg = panel.filter(
        (pl.col("corpus") == "books")
        & (pl.col("term") == TARGET)
        & (pl.col("metric") == "hits")
        & pl.col("segment").str.starts_with("ndc:")
    )
    for r in seg.iter_rows(named=True):
        y, code, v = int(r["year"]), str(r["segment"])[4:], int(r["value"])
        mine = none_by_year[y] if code == "none" else by_year[y].get(code, 0)
        if mine != v:
            msg = f"{y} {code}: mart {v} != title_hits {mine}"
            raise ValueError(msg)
    n_seg = sum(int(v) for v in seg["value"].to_list())
    if n_seg != sum(s.hits[TARGET].values()):
        msg = "ndc segments do not add up to hits"
        raise ValueError(msg)
    unknown = {k for c in by_year.values() for k in c} - set(NDC2_NAMES)
    if unknown:
        msg = f"classes without a name: {sorted(unknown)}"
        raise ValueError(msg)

    print("# R2 題名に「言語化」を含む図書の NDC 綱別の構成と広がり（2026-12-14）")
    print(
        f"gengoka_trend_panel {panel.height} rows、title_hits {titles.height} rows"
        f"（うち books {books.height}、うち「言語化」{tg.height}、"
        f"数えた {int(tg['counted'].sum())}）"
    )
    print(
        "照合: R1 と同じ照合（5 語 × 26 年）に加え、「言語化」の年 × 綱（ndc:NN と ndc:none）の "
        f"{seg.height} 行で mart の hits = title_hits の数えた行の綱別の数（すべて一致）。"
        f"綱別の和 {n_seg} = hits の合計 {sum(s.hits[TARGET].values())}"
    )

    # ---- データ: 版と分類なし
    periods: list[tuple[str, tuple[int, int]]] = [
        ("基準期", BASE),
        ("比較期（主）", RECENT),
        ("2024 年まで", RECENT_2024),
        ("参考", LATE),
    ]
    print("\n## NDC の版と分類なし（数えた行、検索した年）")
    _head("期間", "数えた行", "ndc10", "ndc9", "NDC なし（分類なし）", "異なる書誌")
    for name, p in periods:
        e = edition_counts(rows, p)
        sub = tg.filter(pl.col("counted") & pl.col("year").is_between(p[0], p[1]))
        print(
            f"| {name} {_p(p)} | {sub.height} | {e['ndc10']} | {e['ndc9']} | {e['なし']} "
            f"| {sub['bib_id'].n_unique()} |"
        )
    e_all = edition_counts(rows, SPAN)
    print(
        f"| 全期間 {_p(SPAN)} | {sum(e_all.values())} | {e_all['ndc10']} | {e_all['ndc9']} "
        f"| {e_all['なし']} | {tg.filter(pl.col('counted'))['bib_id'].n_unique()} |"
    )
    print("\nndc9 の行（検索した年、NDC 記号、綱）:")
    for r in rows:
        if r["counted"] and r["ndc_edition"] == 9:
            print(f"- {r['year']}、{r['ndc']}、{r['ndc2']} {NDC2_NAMES[str(r['ndc2'])]}")
    print("\n分類なしの行（検索した年、出版年、検索した年 ≠ 出版年、マークアップ言語化）:")
    for r in rows:
        if r["counted"] and r["ndc2"] is None:
            print(
                f"- {r['year']}、{_issued_year(r)}、{_issued_year(r) != r['year']}、"
                f"{'マークアップ言語化' in str(r['title'])}"
            )

    # ---- 年別 × 綱
    codes_all = sorted({k for c in by_year.values() for k in c})
    print("\n## 年別 × 綱の冊数（検索した年、数えた行）")
    print("| 年 | " + " | ".join(codes_all) + " | 分類なし | 計 |")
    print("|---|" + "---|" * (len(codes_all) + 2))
    for y in ys:
        c = by_year[y]
        cells = [str(c.get(k, 0)) if c.get(k, 0) else "" for k in codes_all]
        print(
            f"| {y} | " + " | ".join(cells) + f" | {none_by_year[y] or ''} "
            f"| {sum(c.values()) + none_by_year[y]} |"
        )
    print("（綱名: " + "、".join(f"{k} {NDC2_NAMES[k]}" for k in codes_all) + "）")

    # ---- 期間 × 綱
    pc = {name: class_counts(rows, p) for name, p in periods}
    print("\n## 期間別の綱別の冊数（検索した年、数えた行）")
    _head("綱", "綱名", *(f"{n} {_p(p)}" for n, p in periods))
    union = sorted({k for c, _ in pc.values() for k in c})
    for k in union:
        mark = "（4 綱）" if k in FOCAL else ""
        print(
            f"| {k} | {NDC2_NAMES[k]}{mark} | "
            + " | ".join(str(pc[n][0].get(k, 0)) for n, _ in periods)
            + " |"
        )
    print(
        "| – | NDC あり 計 | " + " | ".join(str(sum(pc[n][0].values())) for n, _ in periods) + " |"
    )
    print("| – | 分類なし | " + " | ".join(str(pc[n][1]) for n, _ in periods) + " |")
    print(
        "| – | 数えた行 計 | "
        + " | ".join(str(sum(pc[n][0].values()) + pc[n][1]) for n, _ in periods)
        + " |"
    )
    print(
        "| – | 4 綱（15・33・80・81）の計 | "
        + " | ".join(str(sum(pc[n][0].get(k, 0) for k in FOCAL)) for n, _ in periods)
        + " |"
    )

    print("\n## 記述: 各期間の上位 5 綱（冊数の多い順、同数は番号順。NDC のある冊数だけ）")
    _head("期間", "NDC あり", "上位 5 綱（綱 綱名 冊数）")
    for name, p in periods:
        _print_top(f"{name} {_p(p)}", pc[name][0])
    big = largest(pc["基準期"][0])
    print(
        f"\n基準期 {_p(BASE)} に最大だった綱: {_names(big)}"
        f"（各 {pc['基準期'][0][big[0]] if big else 0} 冊。"
        f"{'同数で ' + str(len(big)) + ' 綱' if len(big) > 1 else '単独'}）"
    )

    # ---- H2(a)
    print("\n## H2(a) 分野の広がり（有効分野数 = exp(シャノン・エントロピー、自然対数)）")
    print(
        f"判定の条件: 基準期の件数（NDC のある冊数）が {MIN_BASE_N} 件未満なら判定不能。"
        "比 >= 1.5 整合、< 1.2 不支持、間は部分的。"
    )
    _head(
        "版",
        "基準期の NDC あり冊数",
        "比較期の NDC あり冊数",
        "綱の数（基準 → 比較）",
        "有効分野数（基準 → 比較）",
        "比",
        "希薄化後の綱の数（揃えた冊数: 基準 → 比較）",
        "判定",
    )
    sp_main = spread(*pc["基準期"], *pc["比較期（主）"])
    sp_24 = spread(*pc["基準期"], *pc["2024 年まで"])
    sp_late = spread(*pc["基準期"], *pc["参考"])
    _print_spread("主仕様 2005–2014 → 2020–2025", sp_main)
    _print_spread("2024 年まで 2005–2014 → 2020–2024", sp_24)
    _print_spread("参考（探索的）2005–2014 → 2023–2025", sp_late)
    base_all = sp_main.base_n + sp_main.base_none
    print(
        f"- 基準期の数えた行は分類なしを含めて {base_all} 件、"
        f"NDC のある冊数は {sp_main.base_n} 件。"
        f"どちらも {MIN_BASE_N} 件未満なので、H2(a) は事前登録の規則で判定不能。"
        "比の値は参考で、判定に使わない。"
    )
    if sp_main.rare_n:
        print(
            f"- 希薄化（補助）: 両期間を {sp_main.rare_n} 冊に揃えた綱の数の期待値は "
            f"基準期 {_f(sp_main.base_rare)}、2020–2025 年 {_f(sp_main.recent_rare)}"
            f"（{sp_main.rare_n} 冊では綱の数の上限は {sp_main.rare_n}）。"
        )

    # ---- H2(b)
    print("\n## H2(b) 増加分の内訳（年平均冊数の増加分、NDC のある綱だけ）")
    print("判定: 15・33・80・81 の 4 綱の割合 >= 0.5 整合、< 0.3 不支持、間は部分的。")
    bd = {
        n: breakdown(pc["基準期"][0], _nyears(BASE), pc[n][0], _nyears(p)) for n, p in periods[1:]
    }
    main_b = bd["比較期（主）"]
    print("\n主仕様: 綱ごとの年平均（冊/年）と増加分")
    _head("綱", "綱名", "基準期 年平均", "2020–2025 年平均", "増加分", "増加分の割合")
    for k in sorted(main_b.increase, key=lambda k: (-main_b.increase[k], k)):
        b0 = pc["基準期"][0].get(k, 0) / _nyears(BASE)
        r0 = pc["比較期（主）"][0].get(k, 0) / _nyears(RECENT)
        mark = "（4 綱）" if k in FOCAL else ""
        print(
            f"| {k} | {NDC2_NAMES[k]}{mark} | {b0:.3f} | {r0:.3f} | {main_b.increase[k]:+.3f} "
            f"| {main_b.increase[k] / main_b.total:.3f} |"
        )
    print(
        f"| – | 計 | {sum(pc['基準期'][0].values()) / _nyears(BASE):.3f} "
        f"| {sum(pc['比較期（主）'][0].values()) / _nyears(RECENT):.3f} "
        f"| {main_b.total:+.3f} | 1.000 |"
    )
    print()
    _head("版", "増加分の合計（冊/年）", "4 綱の増加分", "4 綱の割合", "判定")
    _print_breakdown_row("主仕様 2005–2014 → 2020–2025", main_b, judged=True)
    _print_breakdown_row("2024 年まで 2005–2014 → 2020–2024", bd["2024 年まで"], judged=True)
    _print_breakdown_row("参考（探索的）2005–2014 → 2023–2025", bd["参考"], judged=False)
    print(
        "4 綱の内訳（主仕様、増加分 冊/年）: "
        + "、".join(f"{k} {main_b.increase.get(k, 0.0):+.3f}" for k in FOCAL)
    )
    print(
        "分析者の決めた点の点検（判定に使わない）: "
        "減った綱を増加分の合計に入れない版の 4 綱の割合: "
        + "、".join(
            f"{n} {_p(p)} {_f(share_of(bd[n].increase, FOCAL, positive_only=True))}"
            f"（{judge_h2b(share_of(bd[n].increase, FOCAL, positive_only=True))}、"
            f"減った綱 {_names(sorted(k for k, v in bd[n].increase.items() if v < 0))}）"
            for n, p in periods[1:]
        )
    )
    print(
        "4 綱の 3 桁の内訳（2020–2025 年、検索した年）: "
        + "、".join(
            f"{k} = "
            + " ".join(
                f"{c} {m}"
                for c, m in sorted(
                    Counter(
                        str(r["ndc"])[:3]
                        for r in rows
                        if r["counted"]
                        and r["ndc2"] == k
                        and RECENT[0] <= int(r["year"]) <= RECENT[1]
                    ).items(),
                    key=lambda kv: (-kv[1], kv[0]),
                )
            )
            for k in FOCAL
        )
    )
    rc = pc["比較期（主）"][0]
    print(
        f"参考: 2020–2025 年の NDC のある {sum(rc.values())} 冊のうち 4 綱は "
        f"{sum(rc.get(k, 0) for k in FOCAL)} 冊（構成比 "
        f"{sum(rc.get(k, 0) for k in FOCAL) / sum(rc.values()):.3f}）。"
        f"基準期の年平均は {sum(pc['基準期'][0].values()) / _nyears(BASE):.3f} 冊で小さいので、"
        "増加分の割合は比較期の構成比に近い値になる。"
    )

    print(
        "\n## 探索的（事後追加、判定に使わない）: H2(b) は 4 綱の本を何冊ほかの綱へ移すと変わるか"
    )
    print("NDC の付け方の揺れ（ビジネス書・自己啓発書）に対する感度。合計の増加分は変えない。")
    _head("版", "判定", "判定が変わる最小の冊数", "比較期の 4 綱の冊数")
    for n, p in periods[1:]:
        fl = books_to_flip(pc["基準期"][0], _nyears(BASE), pc[n][0], _nyears(p))
        print(
            f"| {n} {_p(p)} | {bd[n].judge} | {fl if fl is not None else '変わらない'} 冊 "
            f"| {sum(pc[n][0].get(k, 0) for k in FOCAL)} |"
        )

    # ---- 探索的: 分類なしを合計に含める
    print("\n## 探索的（事後追加、判定に使わない）: H2(b) の増加分の合計に分類なしを含めた場合")
    _head("版", "分類なしの年平均（基準 → 比較）", "合計（分類なし込み）", "4 綱の割合")
    for n, p in periods[1:]:
        bn, rn = pc["基準期"][1] / _nyears(BASE), pc[n][1] / _nyears(p)
        tot = bd[n].total + (rn - bn)
        print(
            f"| {n} {_p(p)} | {bn:.3f} → {rn:.3f} | {tot:+.3f} "
            f"| {_f(bd[n].focal / tot if tot > 0 else math.nan)} |"
        )

    # ---- 探索的: 出版年で 1 回
    print(
        "\n## 探索的（設計書の追記で併記を決めた、判定に使わない）: "
        "書誌を最初の出版年で 1 回だけ数えた場合"
    )
    ic = {name: class_counts(rows, p, by="issued") for name, p in periods}
    _head("期間", "NDC あり（主 → 出版年）", "分類なし（主 → 出版年）", "上位 5 綱（出版年）")
    for name, p in periods:
        top, tied = top_k(ic[name][0])
        top_cell = "、".join(f"{k} {v}" for k, v in top) or "–"
        if tied:
            top_cell += f"（同数で外れた綱 {', '.join(tied)}）"
        print(
            f"| {name} {_p(p)} | {sum(pc[name][0].values())} → {sum(ic[name][0].values())} "
            f"| {pc[name][1]} → {ic[name][1]} | {top_cell} |"
        )
    changed = [name for name, _ in periods if ic[name][0] != pc[name][0]]
    print(f"綱別の冊数が主仕様と違う期間: {changed or 'なし'}")
    _head(
        "版（出版年）",
        "基準期 NDC あり",
        "有効分野数（基準 → 比較）",
        "比",
        "希薄化",
        "判定（参考）",
    )
    for n in ("比較期（主）", "2024 年まで", "参考"):
        sp = spread(*ic["基準期"], *ic[n])
        bi = breakdown(ic["基準期"][0], _nyears(BASE), ic[n][0], _nyears(dict(periods)[n]))
        print(
            f"| 2005–2014 → {n} | {sp.base_n}（分類なし {sp.base_none}） "
            f"| {_f(sp.base_eff)} → {_f(sp.recent_eff)} | {_f(sp.ratio)} "
            f"| {sp.rare_n} 冊: {_f(sp.base_rare)} → {_f(sp.recent_rare)} "
            f"| (a) {sp.judge}、(b) 4 綱の割合 {_f(bi.share)} {bi.judge} |"
        )
    print(f"基準期に最大だった綱（出版年）: {_names(largest(ic['基準期'][0]))}")

    # ---- 2023 年以降に増えた本
    print("\n## 記述: 2023–2025 年の綱別の冊数と、綱の中の 3 桁の内訳（探索的）")
    late, late_none = pc["参考"]
    pre = class_counts(rows, (SPAN[0], 2022))[0]
    _head("綱", "綱名", "2023", "2024", "2025", "2023–2025 計", "2000–2022 計", "3 桁の内訳")
    for k, v in sorted(late.items(), key=lambda kv: (-kv[1], kv[0])):
        three = Counter(
            str(r["ndc"])[:3]
            for r in rows
            if r["counted"] and r["ndc2"] == k and LATE[0] <= int(r["year"]) <= LATE[1]
        )
        tcell = "、".join(
            f"{c} {m}" for c, m in sorted(three.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        print(
            f"| {k} | {NDC2_NAMES[k]} | {by_year[2023].get(k, 0)} | {by_year[2024].get(k, 0)} "
            f"| {by_year[2025].get(k, 0)} | {v} | {pre.get(k, 0)} | {tcell} |"
        )
    print(
        f"| – | 分類なし | {none_by_year[2023]} | {none_by_year[2024]} | {none_by_year[2025]} "
        f"| {late_none} | {sum(none_by_year[y] for y in range(SPAN[0], 2023))} | – |"
    )
    print(
        f"2023–2025 年の NDC あり {sum(late.values())} 冊のうち 4 綱 "
        f"{sum(late.get(k, 0) for k in FOCAL)} 冊。"
        f"2000–2022 年に 1 冊も無かった綱: {_names(sorted(k for k in late if not pre.get(k)))}"
    )

    print(
        "\n代表の題名（2023–2025 年の上位 5 綱、各綱 2 点まで。検索した年・題名の順で先頭から。"
        "著者名は出さない）"
    )
    top_late, _ = top_k(late)
    for k, _v in top_late:
        picked = sorted(
            (int(r["year"]), str(r["title"]))
            for r in rows
            if r["counted"] and r["ndc2"] == k and LATE[0] <= int(r["year"]) <= LATE[1]
        )[:2]
        for y, t in picked:
            print(f"- {k} {NDC2_NAMES[k]}（{y}）: {t}")

    # ---- figures
    fig_periods(
        [
            (f"基準期 {_p(BASE)}", *pc["基準期"]),
            (f"{_p(RECENT)}（主）", *pc["比較期（主）"]),
            (f"{_p(RECENT_2024)}（2024 年まで）", *pc["2024 年まで"]),
            (f"{_p(LATE)}（参考）", *pc["参考"]),
        ],
        fig_dir / "r2_period_classes.png",
    )
    fig_yearly(by_year, none_by_year, fig_dir / "r2_yearly_classes.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r2_*.png"))))


if __name__ == "__main__":
    main()
