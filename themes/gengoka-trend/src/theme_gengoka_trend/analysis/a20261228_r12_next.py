"""R12: 直近で増えている語の形の記述（第 7 段。予想の材料で、予想でも裏づけでもない）。

設計: design/themes/gengoka-trend.md「第 7 段」（2026-12-28 に追加、事後追加、判定しない）。
  語     設計者が値を見てから選んだ 4 語（答えのない・問い・意思決定・解像度）と「言語化」。
         2025 年に増えていたのに選ばなかった 7 語。以前に増えた 5 語。
  見る量 2015〜2025 年の冊数と比率、基準期（2005〜2014 年）比の倍率、2024 年までの版、NDC 2 桁の
         内訳、文学（90〜99）・72・NDC なしを除いた版。
         以前に増えた語は、比率が最大の年とその 1〜4 年後。
  4 語は直近の値を見てから選んだので、増えて見えることは当然である。判定語も LLM も使わない。

設計書に定めが無く、分析者がこのスクリプトを初めて動かす前に決めたこと（2026-12-28）。設計書に
書かれた値と、R8・R9・R11 の report にある値（4 語の NDC の内訳や最大の年を含む）は先に読んでいた:
  1. 版は R11 と同じ 4 通り（主、除いた版、文学・漫画だけ除いた版、初出の版）で、それぞれ 2025 年
     まで・2024 年まで。
  2. 図は、4 語の昔の水準が見えるように 2000 年から描く。表は設計書どおり 2015 年から。
  3. 分野ごとの増え方 = 綱ごとの「2023〜2025 年の年平均の比率 − 基準期の年平均の比率」。綱の和は語の
     比率の差と一致する。NDC なしも 1 つの綱として並べる。
  4. 分野のまとまりは NDC の番号だけで決める（GROUPS）。
  5. 以前に増えた語の「最大の年に対する割合」は冊数と比率の両方で出す。観測期間を越える年は空欄。
  6. 題名の混ざりは文字列の一致だけ（「問い」は R9 の方法の 16 と同じ文字列、
     「意思決定」は「支援」）。
  7. 選び取りを見せるため、mart にある図書のすべての語の 2021〜2025 年の冊数を並べ、2025 年の比率が
     2023 年・2024 年のどちらよりも高い語に印を付ける。
  8. 同じ題名の書誌が複数ある数を数える（題名は出さない）。

値を見た後に足したこと: 8 版の倍率と最大の年を 1 つにまとめた表（値は同じ）、4 語の「直近より前の
最大」の表（2025 年の冊数を、2015〜2022 年の最大の冊数と並べる）、分野のまとまりの比率の差の列、図の
注の直し。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と data/staged/ndl/ の *title_hits。

    uv run python -m theme_gengoka_trend.analysis.a20261228_r12_next \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    BASE,
    INK,
    MIN_BASE_COUNT,
    MUTED,
    RECENT,
    ROOT_DIR,
    SERIES,
    SPAN,
    THEME_DIR,
    _head,
    _plt,
    _series,
    _style,
    peak_ratio,
    per_100k,
)
from theme_gengoka_trend.analysis.a20261214_r2_fields import NDC2_NAMES
from theme_gengoka_trend.analysis.a20261215_r6_labels import period_ratio
from theme_gengoka_trend.analysis.a20261215_r8_neighbors import (
    _f,
    _ndc_cell,
    ndc_counts,
    period_mean,
)
from theme_gengoka_trend.analysis.a20261220_r9_clarity import (
    END_2024,
    LOW_PEAK,
    RECENT_2024,
    _mult_cell,
    _peak_cell,
    _sum,
    distinct_counted,
    first_year_counts,
    multi_year_bibs,
    term_rows,
    titles_with_any,
)
from theme_gengoka_trend.analysis.a20261227_r10_doubt import (
    LIT_MANGA,
    LITERATURE,
    drop_classes,
    repeated_titles,
    year_counts,
)
from theme_gengoka_trend.terms import TARGET

CHOSEN: tuple[str, ...] = ("答えのない", "問い", "意思決定", "解像度")
NOT_CHOSEN: tuple[str, ...] = (
    "待つ",
    "伝え方",
    "メタ認知",
    "タイパ",
    "プロンプト",
    "生成AI",
    "推し",
)
EARLIER: tuple[str, ...] = (
    "自己肯定感",
    "語彙力",
    "レジリエンス",
    "マインドフルネス",
    "見える化",
)
FOCUS: tuple[str, ...] = (TARGET, *CHOSEN)
ALL_TERMS: tuple[str, ...] = (*FOCUS, *NOT_CHOSEN, *EARLIER)
KIND: dict[str, str] = {
    TARGET: "対象語",
    **dict.fromkeys(CHOSEN, "選んだ"),
    **dict.fromkeys(NOT_CHOSEN, "選ばなかった"),
    **dict.fromkeys(EARLIER, "以前に増えた"),
}
COLOR: dict[str, str] = {
    "対象語": SERIES[7],
    "選んだ": SERIES[1],
    "選ばなかった": SERIES[0],
    "以前に増えた": SERIES[2],
}
# 語 → 題名の表（表記ごとの行を持つ表は term_rows で語の単位にまとめる）
TABLE_OF: dict[str, tuple[str, ...]] = {
    "title_hits": (TARGET, "メタ認知", "自己肯定感", "見える化"),
    "stage2_title_hits": ("伝え方", "語彙力"),
    "stage3_title_hits": ("意思決定", "解像度", "レジリエンス", "マインドフルネス"),
    "stage4_title_hits": ("答えのない", "問い", "タイパ"),
    "stage5_title_hits": ("待つ",),
    "stage6_title_hits": ("プロンプト", "生成AI", "推し"),
}

Group = tuple[str, frozenset[str]]


def _tens(*ds: int) -> frozenset[str]:
    return frozenset(f"{d}{i}" for d in ds for i in range(10))


GROUPS: dict[str, tuple[Group, ...]] = {
    "答えのない": (
        ("10〜19 哲学", _tens(1)),
        ("37 教育", frozenset({"37"})),
        ("90〜99 文学", LITERATURE),
    ),
    "問い": (("10〜19 哲学", _tens(1)), ("37 教育", frozenset({"37"}))),
    "意思決定": (
        ("33 経済", frozenset({"33"})),
        ("36 社会", frozenset({"36"})),
        ("49 医学", frozenset({"49"})),
    ),
    "解像度": (
        ("40〜59・74 自然科学・技術・写真", _tens(4, 5) | {"74"}),
        ("00〜09 総記（情報科学を含む）", _tens(0)),
        ("33 経済", frozenset({"33"})),
        ("37 教育", frozenset({"37"})),
    ),
}
MARKERS: dict[str, tuple[tuple[str, ...], ...]] = {
    "問い": (
        ("問い直", "問いなお"),
        ("問いかけ", "問い掛け"),
        ("問い合わせ",),
        ("問い直", "問いなお", "問いかけ", "問い掛け", "問い合わせ"),
    ),
    "意思決定": (("支援",),),
}
PERIODS: tuple[tuple[int, int], ...] = ((2000, 2004), BASE, (2015, 2022), RECENT, (2025, 2025))
TABLE_YEARS = range(2015, SPAN[1] + 1)
LAGS = (1, 2, 3, 4)
EARLIER_YEARS = (2015, 2022)
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13〜2026-12-28 取得）"
    "を加工して作成"
)
_DIGITS = 9

Rows = Sequence[Mapping[str, object]]


# ---- pure helpers -------------------------------------------------------------------------------


def _p(p: tuple[int, int]) -> str:
    return str(p[0]) if p[0] == p[1] else f"{p[0]}–{p[1]}"


@dataclass(frozen=True)
class Step:
    year: int
    count: int
    count_share: float  # 最大の年の冊数に対する割合
    rate_share: float  # 最大の年の比率に対する割合


@dataclass(frozen=True)
class AfterPeak:
    year: int
    count: int
    steps: tuple[Step, ...]


def after_peak(series: Mapping[int, int], totals: Mapping[int, int], *, end: int) -> AfterPeak:
    """比率が最大の年（並べば早い年）と、その 1〜4 年後（end まで）。"""
    rate = per_100k(series, totals)
    inside = [y for y in sorted(rate) if y <= end]
    m = min(inside, key=lambda y: (-round(rate[y], _DIGITS), y))

    def share(a: float, b: float) -> float:
        return a / b if b > 0 else math.nan

    return AfterPeak(
        m,
        series[m],
        tuple(
            Step(y, series[y], share(series[y], series[m]), share(rate[y], rate[m]))
            for y in (m + k for k in LAGS)
            if y <= end
        ),
    )


@dataclass(frozen=True)
class ClassGain:
    ndc: str
    base_n: int
    recent_n: int
    base_rate: float
    recent_rate: float

    @property
    def gain(self) -> float:
        return self.recent_rate - self.base_rate


def class_gains(rows: Rows, term: str, totals: Mapping[int, int]) -> list[ClassGain]:
    """綱ごとの、2023〜2025 年と基準期の年平均の比率（分母は図書の総数）。差の大きい順。"""

    def side(p: tuple[int, int]) -> tuple[dict[str, int], dict[str, float]]:
        n: dict[str, int] = defaultdict(int)
        r: dict[str, float] = defaultdict(float)
        for y in range(p[0], p[1] + 1):
            for c, k in ndc_counts(rows, term, (y, y)).items():
                n[c] += k
                r[c] += k / totals[y] * 1e5 / (p[1] - p[0] + 1)
        return n, r

    (bn, br), (rn, rr) = side(BASE), side(RECENT)
    out = [
        ClassGain(c, bn.get(c, 0), rn.get(c, 0), br.get(c, 0.0), rr.get(c, 0.0))
        for c in sorted(set(bn) | set(rn))
    ]
    return sorted(out, key=lambda g: (-round(g.gain, _DIGITS), g.ndc))


def group_counts(counts: Mapping[str, int], groups: Sequence[Group]) -> list[tuple[str, int]]:
    """綱の件数を、まとまり・そのほか・分類なしに分ける（和は元の件数と同じ）。"""
    out = [(name, sum(counts.get(c, 0) for c in sorted(cs))) for name, cs in groups]
    none = counts.get("none", 0)
    rest = sum(counts.values()) - none - sum(n for _, n in out)
    return [*out, ("そのほか", rest), ("分類なし", none)]


def top_year(series: Mapping[int, int], period: tuple[int, int]) -> int:
    """期間の中で冊数が最大の年（並べば早い年）。"""
    return max(range(period[0], period[1] + 1), key=lambda y: (series[y], -y))


def group_gains(gains: Sequence[ClassGain], groups: Sequence[Group]) -> list[float]:
    """まとまり・そのほか・分類なしの順の、年平均の比率の差（和は語の差と同じ）。"""
    g = {x.ndc: x.gain for x in gains}
    out = [sum(g.get(c, 0.0) for c in sorted(cs)) for _, cs in groups]
    none = g.get("none", 0.0)
    return [*out, sum(g.values()) - none - sum(out), none]


def rising_in_last_year(series: Mapping[int, int], totals: Mapping[int, int]) -> bool:
    """2025 年の比率が 2023 年・2024 年のどちらよりも高い。"""
    r = {y: round(v, _DIGITS) for y, v in per_100k(series, totals).items()}
    return r[2025] > max(r[2023], r[2024])


def check_unit(panel: pl.DataFrame, rows: Rows, term: str) -> dict[int, int]:
    """題名の行と mart（hits・api_hits、あれば NDC の綱別の和）の照合。mart の hits を返す。"""
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("term") == term)
    )

    def mart(metric: str) -> dict[int, int]:
        s = b.filter((pl.col("segment") == "all") & (pl.col("metric") == metric))
        return _series(s, f"{term} {metric}")

    ys = range(SPAN[0], SPAN[1] + 1)
    hits, api = mart("hits"), mart("api_hits")
    if year_counts(rows, ys) != hits:
        msg = f"{term}: counted rows differ from mart hits"
        raise ValueError(msg)
    if year_counts([{**r, "counted": True} for r in rows], ys) != api:
        msg = f"{term}: rows differ from mart api_hits"
        raise ValueError(msg)
    nd = b.filter(pl.col("segment").str.starts_with("ndc:") & (pl.col("metric") == "hits"))
    if nd.height:
        for r in nd.iter_rows(named=True):
            y, c = int(r["year"]), str(r["segment"])[4:]
            if ndc_counts(rows, term, (y, y)).get(c, 0) != int(r["value"]):
                msg = f"{term} {y} ndc:{c}: rows differ from mart hits"
                raise ValueError(msg)
    return hits


# ---- figure --------------------------------------------------------------------------------------


def fig_rising(
    rates: Mapping[str, Mapping[int, float]],
    rates_ex: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    path: Path,
) -> None:
    plt = _plt()
    ys = list(range(SPAN[0], SPAN[1] + 1))
    fig, axes = plt.subplots(4, 5, figsize=(14.2, 9.6), sharex=True)
    slots = [*FOCUS, *NOT_CHOSEN, None, None, None, *EARLIER]
    for ax, t in zip([a for row in axes for a in row], slots, strict=True):
        if t is None:
            ax.set_visible(False)
            continue
        c, r, x = COLOR[KIND[t]], rates[t], rates_ex[t]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
        ax.plot(ys, [x[y] for y in ys], color=MUTED, lw=1.0, linestyle="--", label="除いた版")
        ax.plot(ys[:-1], [r[y] for y in ys[:-1]], color=c, lw=1.5, marker="o", ms=2.2, label="主")
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, lw=0.9, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", ms=3.6, mfc="white", mec=c, ls="")
        ax.set_title(
            f"［{KIND[t]}］{t}（計 {sum(hits[t].values()):,} 冊）\n"
            f"2023・2024・2025 年: {hits[t][2023]}・{hits[t][2024]}・{hits[t][2025]} 冊",
            fontsize=7.8,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
        ax.tick_params(labelsize=6.8, labelbottom=True)
    axes[0][0].legend(fontsize=7, frameon=False, loc="upper left")
    for row in axes:
        row[0].set_ylabel("冊 / 10 万冊", fontsize=7.2, color=INK)
    fig.suptitle(
        "題名に語を含む図書の比率（図書 10 万冊当たりの冊数、2000–2025 年）: "
        "値を見てから選んだ 4 語、選ばなかった 7 語、以前に増えた 5 語",
        fontsize=9.8,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.022,
        "縦軸は語ごとに違う。横軸は検索した年（n = 26 年）。破線 = 文学（NDC 90–99）・72・"
        "NDC 無しを除いた版（分母は同じ）。灰色の帯 = 2005–2014、橙の帯 = 2023–2025。\n"
        "白抜きの ○・点線 = 2025 年は暫定。4 語は直近の値を見てから選んだので、"
        "増えて見えることは先の動きの裏づけにならない。",
        fontsize=7,
        color=INK,
        ha="left",
    )
    fig.text(0.01, 0.007, f"出典: {SOURCE_TEXT}", fontsize=6.4, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.055, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def load_units(nd: Path) -> dict[str, Rows]:
    """語 → 図書の題名の行（語 × 年 × 書誌で 1 行）。"""
    out: dict[str, Rows] = {}
    for name, terms in TABLE_OF.items():
        df = pl.read_parquet(nd / f"{name}.parquet").filter(pl.col("corpus") == "books")
        for t in terms:
            sub = df.filter(pl.col("term") == t)
            if "variant" in df.columns:
                out[t] = [r.as_dict() for r in term_rows(sub.iter_rows(named=True))]
            else:
                out[t] = list(sub.iter_rows(named=True))
    return out


def _share_cell(s: Step) -> str:
    mark = "［暫定］" if s.year == SPAN[1] else ""
    return f"{s.year}{mark}: {s.count} 冊（{_f(s.count_share, 2)}／{_f(s.rate_share, 2)}）"


def _print_levels(
    versions: Iterable[tuple[str, Mapping[str, Mapping[int, int]]]], total: Mapping[int, int]
) -> None:
    for name, src in versions:
        for cut, recent, end in (
            ("2025 年まで", RECENT, SPAN[1]),
            ("2024 年まで", RECENT_2024, END_2024),
        ):
            print(f"\n## 語ごとの量: {name}、{cut}")
            _head(
                "区別",
                "語",
                "計",
                f"基準期 {_p(BASE)}",
                _p(recent),
                "基準期の平均比率",
                f"{_p(recent)} の平均比率",
                "倍率",
                "比率が最大の年（冊数）",
                "頂点比",
            )
            for t in ALL_TERMS:
                r = per_100k(src[t], total)
                pk = peak_ratio(r, recent=recent, span=(SPAN[0], end))
                bn = _sum(src[t], BASE)
                print(
                    f"| {KIND[t]} | {t} | {_sum(src[t], (SPAN[0], end)):,} | {bn} "
                    f"| {_sum(src[t], recent)} | {period_mean(r, BASE):.3f} "
                    f"| {period_mean(r, recent):.3f} "
                    f"| {_mult_cell(period_ratio(r, recent, BASE), bn)} "
                    f"| {_peak_cell(pk, src[t])}（{src[t][pk.max_year]}） | {_f(pk.ratio)} |"
                )


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    books = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    total = _series(books.filter((pl.col("metric") == "total") & (pl.col("term") == "")), "total")
    unit = load_units(dd / "staged" / "ndl")
    hits = {t: check_unit(panel, unit[t], t) for t in ALL_TERMS}
    ys = range(SPAN[0], SPAN[1] + 1)

    print("# R12 直近で増えている語の形（第 7 段、2026-12-28。仮説なし・判定なし・予想なし）")
    print(
        f"gengoka_trend_panel {panel.height} rows。題名の行（図書、語の単位）: "
        + "、".join(f"{t} {len(unit[t]):,}" for t in ALL_TERMS)
    )
    print(
        "照合: 語 × 年で、数えた行 = mart の hits、行数 = mart の api_hits、NDC の綱別の行があれば"
        "綱ごとに一致。（すべて一致）"
    )
    print("4 語は直近の値を見てから選んだ。増えて見えることは当然で、裏づけではない。")

    ex = {t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=True), ys) for t in ALL_TERMS}
    ex_l = {
        t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=False), ys) for t in ALL_TERMS
    }
    firsts = {t: first_year_counts(unit[t], ys) for t in ALL_TERMS}
    versions = (
        ("主", hits),
        ("除いた版（文学 90〜99・72・NDC 無しを除く）", ex),
        ("文学・漫画だけ除いた版", ex_l),
        ("初出の版（異なる書誌を最初の検索した年に 1 回）", firsts),
    )

    # ---- 年別
    for name, src in versions:
        print(f"\n## 年別の冊数（比率 = 図書 10 万冊当たり）: {name}")
        for block in (FOCUS, NOT_CHOSEN, EARLIER):
            _head("年", *block, "図書の総数")
            for y in TABLE_YEARS:
                line = " | ".join(f"{src[t][y]}（{src[t][y] / total[y] * 1e5:.3f}）" for t in block)
                print(f"| {y} | {line} | {total[y]:,} |")
            print()
    print("\n## 2000〜2014 年の冊数（主。昔の水準を見るため）")
    _head("年", *ALL_TERMS)
    for y in range(SPAN[0], TABLE_YEARS[0]):
        print(f"| {y} | " + " | ".join(str(hits[t][y]) for t in ALL_TERMS) + " |")

    print(
        f"\n（以下の表の注: 倍率の［少］= 基準期の冊数が {MIN_BASE_COUNT} 未満、最大の年の［少］= "
        f"{LOW_PEAK} 冊未満、［左側の打ち切り］= 2000 年。分母はどの版も図書の総数）"
    )
    _print_levels(versions, total)

    print("\n## 8 版の倍率と、比率が最大の年（まとめ。倍率・最大の年（冊数））")
    cuts = (("2025 年まで", RECENT, SPAN[1]), ("2024 年まで", RECENT_2024, END_2024))
    _head("語", *[f"{n.split('（')[0]}、{c}" for n, _ in versions for c, _, _ in cuts])
    for t in ALL_TERMS:
        cells = []
        for _, src in versions:
            r = per_100k(src[t], total)
            for _, recent, end in cuts:
                pk = peak_ratio(r, recent=recent, span=(SPAN[0], end))
                m = _mult_cell(period_ratio(r, recent, BASE), _sum(src[t], BASE))
                cells.append(f"{m}・{pk.max_year}（{src[t][pk.max_year]}）")
        print(f"| {t} | " + " | ".join(cells) + " |")
    print(
        "\n## 直近より前の最大（2015〜2022 年の最大の冊数と、2024・2025 年の冊数。主 / 除いた版）"
    )
    _head("語", "2015–2022 の最大（年）", "2024", "2025")
    for t in FOCUS:
        a, b = hits[t], ex[t]
        ya, yb = top_year(a, EARLIER_YEARS), top_year(b, EARLIER_YEARS)
        print(
            f"| {t} | {a[ya]}（{ya}） / {b[yb]}（{yb}） | {a[2024]} / {b[2024]} "
            f"| {a[2025]} / {b[2025]} |"
        )

    # ---- 重複
    print("\n## 重複（図書、数えた行）")
    _head(
        "語",
        "数えた行（のべ）",
        "異なる書誌",
        "2 つ以上の検索した年に出る書誌",
        "本題名が同じ書誌の組（2023〜2025 年。組の数 / 冊数）",
    )
    for t in ALL_TERMS:
        rec = [r for r in unit[t] if r["counted"] and int(str(r["year"])) >= RECENT[0]]
        rep = repeated_titles(rec)
        print(
            f"| {t} | {_sum(hits[t], SPAN):,} | {distinct_counted(unit[t]):,} "
            f"| {multi_year_bibs(unit[t])} | {len(rep)} / {sum(len(x) for x in rep)} |"
        )

    # ---- NDC
    print("\n## NDC 2 桁の内訳（主の数えた行。上位 5 綱と、分類のある行に占める割合）")
    _head("語", *[f"{_p(p)}（分類なし）" for p in PERIODS])
    for t in ALL_TERMS:
        cells = []
        for p in PERIODS:
            nc = ndc_counts(unit[t], t, p)
            cells.append(f"{_ndc_cell(nc, 5)}（{nc.get('none', 0)}）")
        print(f"| {t} | " + " | ".join(cells) + " |")
    print("\n## 分野のまとまり（NDC の番号だけで分けた。冊数）")
    for t in CHOSEN:
        print(f"\n### {t}")
        cols = [group_counts(ndc_counts(unit[t], t, p), GROUPS[t]) for p in PERIODS]
        gains = group_gains(class_gains(unit[t], t, total), GROUPS[t])
        _head("まとまり", *[_p(p) for p in PERIODS], "年平均の比率の差（2023–2025 − 基準期）")
        for i, (name, _) in enumerate(cols[0]):
            print(f"| {name} | " + " | ".join(str(c[i][1]) for c in cols) + f" | {gains[i]:+.3f} |")
        sums = " | ".join(str(sum(n for _, n in c)) for c in cols)
        print(f"| 計 | {sums} | {sum(gains):+.3f} |")
    print(
        "\n## 分野ごとの増え方（綱ごとの年平均の比率の差 = 2023〜2025 年 − 基準期。"
        "差が正・負の全部の綱）"
    )
    for t in FOCUS:
        gs = class_gains(unit[t], t, total)
        print(f"\n### {t}（差の合計 {sum(g.gain for g in gs):+.3f}）")
        _head("綱", _p(BASE), _p(RECENT), "基準期の平均比率", "2023–2025 の平均比率", "差")
        for g in gs:
            nm = "分類なし" if g.ndc == "none" else f"{g.ndc} {NDC2_NAMES.get(g.ndc, '?')}"
            print(
                f"| {nm} | {g.base_n} | {g.recent_n} | {g.base_rate:.3f} "
                f"| {g.recent_rate:.3f} | {g.gain:+.3f} |"
            )

    print("\n## 題名の混ざり（文字列の一致だけ。当たった冊数 / 数えた冊数）")
    _head("語", "文字列（どれか）", *[_p(p) for p in PERIODS])
    for t, sets in MARKERS.items():
        for subs in sets:
            cells = [f"{titles_with_any(unit[t], subs, p)} / {_sum(hits[t], p)}" for p in PERIODS]
            print(f"| {t} | {'・'.join(subs)} | " + " | ".join(cells) + " |")

    # ---- 最大の年の後
    print(
        "\n## 以前に増えた語: 比率が最大の年と 1〜4 年後"
        "（冊数（最大の年の冊数に対する割合／最大の年の比率に対する割合））"
    )
    for name, src in versions:
        print(f"\n### {name}")
        _head("語", "最大の年（冊数）", *[f"{k} 年後" for k in LAGS])
        for t in EARLIER:
            ap_ = after_peak(src[t], total, end=SPAN[1])
            cells = [_share_cell(s) for s in ap_.steps]
            cells += ["–"] * (len(LAGS) - len(cells))
            print(f"| {t} | {ap_.year}（{ap_.count}） | " + " | ".join(cells) + " |")

    # ---- 一覧
    print(
        "\n## 選び取りを見せる一覧: mart にある図書のすべての語（主の冊数。○ = 2025 年の比率が "
        "2023・2024 年のどちらよりも高い）"
    )
    terms = sorted(
        str(t)
        for t in books.filter(pl.col("metric") == "hits")["term"].unique().to_list()
        if t != ""
    )
    full: dict[str, dict[int, int]] = {}
    skipped: list[str] = []
    for t in terms:
        s = books.filter((pl.col("metric") == "hits") & (pl.col("term") == t))
        if s.height == len(ys):
            full[t] = _series(s, t)
        else:
            skipped.append(f"{t}（{s.height} 年分だけ）")
    _head("語", "区別", *[str(y) for y in range(2021, 2026)], "倍率", "最大の年", "2025 年に増")
    up = 0
    for t in sorted(full, key=lambda x: (not rising_in_last_year(full[x], total), x)):
        r = per_100k(full[t], total)
        rise = rising_in_last_year(full[t], total)
        up += rise
        print(
            f"| {t} | {KIND.get(t, '')} | "
            + " | ".join(str(full[t][y]) for y in range(2021, 2026))
            + f" | {_mult_cell(period_ratio(r, RECENT, BASE), _sum(full[t], BASE))} "
            f"| {peak_ratio(r).max_year} | {'○' if rise else ''} |"
        )
    print(
        f"\n○ の語 {up} / {len(full)}。年が欠けていて入れなかった語: {'、'.join(skipped) or 'なし'}"
    )

    fd: Path = args.fig_dir
    fig_rising(
        {t: per_100k(hits[t], total) for t in ALL_TERMS},
        {t: per_100k(ex[t], total) for t in ALL_TERMS},
        hits,
        fd / "r12_rising.png",
    )
    print("\n図: r12_rising.png")


if __name__ == "__main__":
    main()
