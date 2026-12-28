"""R11: 「言語化」「分かりやすさ」が重視されるようになった社会的な要因の候補の整理（第 6 段）。

設計: design/themes/gengoka-trend.md「第 6 段」（2026-12-27 に追加、事後追加、判定しない）。
  語     図書の題名の 16 語（ndl.STAGE6_TERMS、25 の表記）と参考の語「1 on 1」。表記のゆれは
         1 つの語に合算する（同じ年の同じ書誌は 1 回）。「言語化」「タイパ」「自己肯定感」を並べる。
  見る量 比率（hits ÷ 同じ年の図書の総数 × 10 万）、年別の冊数、最大の年、頂点比、倍率、NDC の内訳、
         文学・72・NDC なしを除いた版、2024 年までの版、立ち上がりの年 (a)(b) と区分、「言語化」の
         題名との重なり、公的統計の年次の値。
  判定語（整合／不支持）は使わない。時期の順は原因を意味しない。LLM は使わない。

設計書に定めが無く、分析者が第 6 段の語の年別の値を見る前に決めたこと（2026-12-28。全文は report の
付録）。公的統計の値と文献メモは先に見ていた:
  1. 冊数・倍率・［少］などの注・初出の版・文学と漫画だけ除いた版は R9・R10 と同じ関数。
  2. (a) = R1 の takeoff をそのまま。
  3. (b) = y・y+1・y+2 年がどれも 5 冊以上の最初の y。3 年とも観測期間の中にあるものだけ。
  4. (b) が 2000 年なら［左側の打ち切り］。区分は「先行」だが「先に増えた」とは読まない。
  5. 片方だけ決まれば、もう一方は「なし」と書く。違う区分なら両方書く。
  6. 設計者の予想との照合の幅（SNS は 2010〜2014 年など）は分析者の決めで根拠は無い。
  7. 「言語化」の題名との重なりは、第 2 段の語の組に文字列が入る 5 語を「すでに見た」とする。
  8. 題名の混ざりは文字列の一致だけで数える。
  9. 「タイパ」「自己肯定感」にも同じ規則を当てる（参考）。
  10. 公的統計は値を並べるだけで、相関・倍率を計算しない。
  11. 図は 3 枚。 12. 比較の前に小数 9 桁で丸める。

値を見た後、方法論レビューを受けて足したこと（2026-12-28。数え方・規則・区分は変えない）:
  13. 16 語などの期間別の平均比率の表。
  14. 「推し」の版ごとの年別の冊数と比率。
  15. 第 2 段で見た語の組（職場の語・推しの語）の冊数の数え直し。すでに見た値で、裏づけに使わない。
  16. 公的統計の定義の変更の注記、図の注の 1 文。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet、data/staged/ndl/ の title_hits・
stage4_title_hits・stage6_title_hits・stage6_queries、data_manual/stage6_public_stats.csv のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261228_r11_why \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures] [--stats-csv ...]
"""

from __future__ import annotations

import argparse
import math
from collections import Counter, defaultdict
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
    Peak,
    Takeoff,
    _head,
    _plt,
    _series,
    _style,
    _y,
    book_series,
    check_against_titles,
    peak_ratio,
    per_100k,
    takeoff,
)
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
    TITLE_NOTE,
    _clean,
    _mult_cell,
    _p,
    _peak_cell,
    _sum,
    check_stage4,
    distinct_counted,
    examples,
    first_year_counts,
    multi_year_bibs,
    term_rows,
    titles_with_any,
)
from theme_gengoka_trend.analysis.a20261227_r10_doubt import (
    LIT_MANGA,
    LITERATURE,
    drop_classes,
    year_counts,
)
from theme_gengoka_trend.ndl import (
    STAGE6_REFERENCE_TERMS,
    STAGE6_TERMS,
    STAGE6_VARIANTS,
    in_title,
)
from theme_gengoka_trend.public_stats import SERIES_IDS, SeriesId, StatRow, load_rows, segments
from theme_gengoka_trend.terms import TARGET

CANDIDATES: dict[str, tuple[str, ...]] = {
    "D1": ("1on1", "フィードバック", "テレワーク", "心理的安全性"),
    "D2": ("推し", "SNS", "発信力", "感想"),
    "D3": (
        "コミュニケーション能力",
        "自己分析",
        "説明力",
        "伝わらない",
        "自己責任",
        "能力主義",
    ),
    "D4": ("生成AI", "プロンプト"),
}
CANDIDATE_OF: dict[str, str] = {t: d for d, ts in CANDIDATES.items() for t in ts}
REFERENCE: dict[str, str] = {"タイパ": "D5", "自己肯定感": "D6"}  # 既に見た値。参考
SHOWN: tuple[str, ...] = (TARGET, *STAGE6_TERMS, *REFERENCE)
COLOR: dict[str, str] = {
    "言語化": SERIES[7],
    "D1": SERIES[0],
    "D2": SERIES[1],
    "D3": SERIES[2],
    "D4": SERIES[3],
    "D5": SERIES[6],
    "D6": SERIES[4],
}
CAND_NAME: dict[str, str] = {
    "D1": "D1 職場",
    "D2": "D2 SNS・推し活・発信",
    "D3": "D3 能力主義・自己責任",
    "D4": "D4 生成 AI",
    "D5": "D5 タイパ（参考）",
    "D6": "D6 セルフケア（参考）",
}
ALREADY_SEEN: frozenset[str] = frozenset({"推し", "感想", "テレワーク", "生成AI", "プロンプト"})

RUN_LEN = 3
RUN_MIN = 5
LEAD_BY, JUST_BY = 2020, 2022
FALL_YEAR, FALL_RATIO = 2019, 0.6
MARKERS: dict[str, tuple[str, ...]] = {
    "推し": ("推し進", "推し量", "推し測", "推し計", "推し当"),
    "感想": ("読書感想",),
    "フィードバック": ("制御",),
}
# 設計書の第 2 段「すでに見た値」の語の組（値を見た後に足した。方法の 15）
WORK_WORDS: tuple[str, ...] = (
    "部下",
    "リーダー",
    "マネジメント",
    "経営",
    "仕事",
    "営業",
    "組織",
)
OSHI_WORDS: tuple[str, ...] = ("推し", "好き", "感想", "モヤモヤ", "気持ち")
OSHI = "推し"
N_EXAMPLES = 5
PERIODS: tuple[tuple[int, int], ...] = ((2000, 2004), BASE, (2015, 2022), RECENT, SPAN)
OLD_PERIOD = (2000, 2022)

STAT_NAME: dict[SeriesId, str] = {
    "telework_adoption_enterprise": "テレワークを導入している企業（総務省、100 人以上の企業）",
    "telework_employee_ever_mlit": "テレワークをしたことがある雇用型就業者（国土交通省、年度）",
    "sns_use_internet_users": "SNS 利用者（総務省、インターネット利用者に占める割合）",
    "kokugo_interest_total": "国語に関心がある人（文化庁、年度）",
    "kotoba_care_total": "言葉の使い方に気を使っている人（文化庁、年度）",
    "keidanren_communication_ability": (
        "選考で「コミュニケーション能力」を重視した企業（経団連、入社対象年）"
    ),
}
# 定義・調査方法が変わった最初の年（出典の注記。SNS の 2019 年は例示の書き方が未確認）
STAT_BREAKS: dict[SeriesId, tuple[int, ...]] = {
    "telework_adoption_enterprise": (),
    "telework_employee_ever_mlit": (2021,),
    "sns_use_internet_users": (2016, 2019, 2020),
    "kokugo_interest_total": (2020,),
    "kotoba_care_total": (2020,),
    "keidanren_communication_ability": (2013, 2016),
}
STAT_NOTES: dict[SeriesId, str] = {
    "telework_adoption_enterprise": (
        "大きな変更の記載なし。調査時点は年末（2010〜2015 年）→ 9 月末（2016・2018 年）→ "
        "8 月末（2021 年以降）と動いた（2017・2019・2020 年は未確認）。"
        "2010 年は対象産業の書き方が違う"
    ),
    "telework_employee_ever_mlit": "2021 年度にテレワークの定義を変更",
    "sns_use_internet_users": (
        "2016 年に調査票が 2 種類になった。2020 年は調査設計の一部が違う。"
        "2019 年は SNS の例示の書き方が変わったか未確認"
    ),
    "kokugo_interest_total": "2020 年度に面接から郵送に変更",
    "kotoba_care_total": "2020 年度に面接から郵送に変更",
    "keidanren_communication_ability": (
        "5 つ選択。選択肢は 24 項目（2012 年）→ 25 項目（2013・2014 年）→ 20 項目（2016 年以降）"
    ),
}
STAT_PANELS: tuple[tuple[str, tuple[SeriesId, ...]], ...] = (
    ("D1 職場", ("telework_adoption_enterprise", "telework_employee_ever_mlit")),
    ("D2 SNS", ("sns_use_internet_users",)),
    ("D3 言葉への意識", ("kokugo_interest_total", "kotoba_care_total")),
    ("D3 採用", ("keidanren_communication_ability",)),
)
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13〜2026-12-28 取得）"
    "を加工して作成"
)
STAT_SOURCE_TEXT = (
    "総務省「通信利用動向調査」、国土交通省「テレワーク人口実態調査」、"
    "文化庁「国語に関する世論調査」、経団連「新卒採用に関するアンケート調査」"
)
_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def first_run(
    series: Mapping[int, int], *, end: int, minimum: int = RUN_MIN, length: int = RUN_LEN
) -> int | None:
    """(b): y から length 年続けて minimum 冊以上の最初の y。

    続きの年がすべて end までにあるものだけ。
    """
    for y in sorted(series):
        run = range(y, y + length)
        if run[-1] <= end and all(series.get(z, 0) >= minimum for z in run):
            return y
    return None


@dataclass(frozen=True)
class Onset:
    a: Takeoff
    b: int | None


def onset(series: Mapping[int, int], totals: Mapping[int, int], *, end: int) -> Onset:
    return Onset(takeoff(series, totals, end=end), first_run(series, end=end))


def position(year: int | None) -> str | None:
    """立ち上がりの年の区分。年が決まらなければ None。"""
    if year is None:
        return None
    if year <= LEAD_BY:
        return "先行"
    return "直前" if year <= JUST_BY else "同時か後"


def label(a: int | None, b: int | None) -> str:
    """(a)(b) の区分を 1 つの文字列にする。違えば両方、片方だけなら「なし」も書く。"""

    def one(y: int) -> str:
        return f"{position(y)}" + ("［左側の打ち切り］" if y == SPAN[0] else "")

    if a is None and b is None:
        return "立ち上がりなし"
    if a is None and b is not None:
        return f"(b) {one(b)}（(a) なし）"
    if b is None and a is not None:
        return f"(a) {one(a)}（(b) なし）"
    assert a is not None and b is not None
    return one(a) if one(a) == one(b) else f"(a) {one(a)}／(b) {one(b)}"


def already_falling(p: Peak) -> bool:
    """最大の年が 2019 年以前で頂点比が 0.6 以下。"""
    return (
        not math.isnan(p.ratio)
        and p.max_year <= FALL_YEAR
        and round(p.ratio, _DIGITS) <= FALL_RATIO
    )


def within(year: int | None, window: tuple[int, int]) -> str:
    if year is None:
        return "違った（年が決まらない）"
    return "予想どおり" if window[0] <= year <= window[1] else "違った"


def title_has(title: str, term: str) -> bool:
    """本題名に語の表記のどれかがあるか（第 6 段と同じ照合。英数字の表記は fold）。"""
    return any(in_title(title, v) for v in STAGE6_VARIANTS[term])


def overlap_rows(rows: Iterable[Mapping[str, object]], term: str) -> list[Mapping[str, object]]:
    """数えた「言語化」の行のうち、本題名に語があるもの。"""
    return [r for r in rows if r["counted"] and title_has(str(r["title"] or ""), term)]


def period_means(rate: Mapping[int, float], periods: Sequence[tuple[int, int]]) -> list[float]:
    """期間ごとの、年の比率の単純平均。"""
    return [period_mean(rate, p) for p in periods]


def group_books(
    rows: Iterable[Mapping[str, object]], words: Sequence[str], period: tuple[int, int]
) -> tuple[int, int]:
    """期間に数えた異なる書誌のうち、本題名に words のどれかを含む数と、全体の数。"""
    title = {
        str(r["bib_id"]): str(r["title"] or "")
        for r in rows
        if r["counted"] and period[0] <= int(str(r["year"])) <= period[1]
    }
    return sum(any(w in t for w in words) for t in title.values()), len(title)


def check_reference(panel: pl.DataFrame, th: pl.DataFrame, q: pl.DataFrame) -> dict[int, int]:
    """参考の語（取れた年だけ）の照合。年ごとに check_stage4 を当て、mart の hits を返す。"""
    out: dict[int, int] = {}
    for y in sorted(int(v) for v in q["year"].unique().to_list()):
        at = pl.col("year") == y
        check_stage4(
            panel,
            th.filter(at),
            q.filter(at),
            skip_terms=(),
            years=(y, y),
            variants=STAGE6_VARIANTS,
        )
        out[y] = int(q.filter(at)["counted"].sum())
    return out


# ---- figures -------------------------------------------------------------------------------------


def _ys() -> list[int]:
    return list(range(SPAN[0], SPAN[1] + 1))


def _cand(t: str) -> str:
    return TARGET if t == TARGET else CANDIDATE_OF.get(t) or REFERENCE[t]


def fig_rates(
    rates: Mapping[str, Mapping[int, float]],
    rates_ex: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    onsets: Mapping[str, Onset],
    path: Path,
) -> None:
    plt = _plt()
    ys = _ys()
    fig, axes = plt.subplots(5, 4, figsize=(13.2, 11.4), sharex=True)
    flat = [ax for row in axes for ax in row]
    for ax in flat[len(SHOWN) :]:
        ax.set_visible(False)
    for ax, t in zip(flat, SHOWN, strict=False):
        c, r, x = COLOR[_cand(t)], rates[t], rates_ex[t]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
        ax.plot(ys, [x[y] for y in ys], color=MUTED, lw=1.0, linestyle="--", label="除いた版")
        ax.plot(ys[:-1], [r[y] for y in ys[:-1]], color=c, lw=1.5, marker="o", ms=2.2, label="主")
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, lw=0.9, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", markersize=3.4, mfc="white", mec=c, ls="")
        pk = peaks[t]
        ax.plot(
            [pk.max_year],
            [pk.max_rate],
            marker="s",
            ms=4,
            mfc="white" if pk.max_year == SPAN[1] else INK,
            mec=INK,
            ls="",
        )
        o = onsets[t]
        few = "［少］" if hits[t][pk.max_year] < LOW_PEAK else ""
        d = "" if t == TARGET else f"{_cand(t)} "
        ax.set_title(
            f"{d}{t}{few}（計 {sum(hits[t].values()):,} 冊）\n"
            f"最大 {pk.max_year}・{hits[t][pk.max_year]} 冊、(a) {_y(o.a.year)}、(b) {_y(o.b)}",
            fontsize=7.6,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
        ax.tick_params(labelsize=6.8, labelbottom=True)
    flat[0].legend(fontsize=7, frameon=False, loc="upper left")
    fig.suptitle(
        "題名に語を含む図書の比率（図書 10 万冊当たりの冊数、2000–2025 "
        "年）: 言語化、第 6 段の 16 語、"
        "参考の 2 語",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    note = (
        "縦軸は語ごとに違う。横軸は検索した年（n = 26 年）。破線 = "
        "文学（NDC 90–99）・72・NDC 無しを除いた版"
        "（分母は同じ）。灰色の帯 = 2005–2014、橙の帯 = 2023–2025。\n"
        "■ = 比率が最大の年（□ = 暫定の 2025 年）、白抜きの ○・点線 "
        "= 2025 年は暫定。(a) = R1 の離陸年、"
        "(b) = 年 5 冊以上が 3 年続いた最初の年（2000 年は左側の打ち切り）。"
    )
    fig.text(0.01, 0.021, note, fontsize=6.8, color=INK, ha="left")
    fig.text(0.01, 0.007, f"出典: {SOURCE_TEXT}", fontsize=6.2, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def fig_onset(
    onsets: Mapping[str, Onset],
    peaks: Mapping[str, Peak],
    hits: Mapping[str, Mapping[int, int]],
    path: Path,
) -> None:
    """語ごとに (a)・(b)・最大の年を 1 本の横軸に置く。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(10.2, 0.34 * len(SHOWN) + 1.9))
    ax.axvspan(SPAN[0] - 0.5, LEAD_BY + 0.5, color="#f5f5f5", zorder=0)
    ax.axvspan(LEAD_BY + 0.5, JUST_BY + 0.5, color="#e9e9e9", zorder=0)
    ax.axvspan(JUST_BY + 0.5, SPAN[1] + 0.5, color="#fbeee6", zorder=0)
    for i, t in enumerate(SHOWN):
        c, o, pk = COLOR[_cand(t)], onsets[t], peaks[t]
        ax.axhline(i, color="#e0e0e0", lw=0.6, zorder=1)
        if o.b is not None:
            cut = o.b == SPAN[0]
            ax.plot(
                [o.b], [i + 0.13], marker="<" if cut else "^", ms=6.5, mfc="white", mec=c, ls=""
            )
        if o.a.year is not None:
            ax.plot([o.a.year], [i - 0.13], marker="o", ms=6, color=c, ls="")
        ax.plot([pk.max_year], [i], marker="s", ms=4, mfc="none", mec=INK, ls="")
    ax.set_yticks(range(len(SHOWN)))
    ax.set_yticklabels(
        [
            ("" if t == TARGET else f"{_cand(t)} ") + f"{t}（計 {sum(hits[t].values()):,} 冊）"
            for t in SHOWN
        ],
        fontsize=7.8,
    )
    ax.invert_yaxis()
    ax.set_xlim(SPAN[0] - 0.7, SPAN[1] + 0.7)
    ax.set_xticks(range(2000, 2026, 5))
    ax.set_xlabel("検索した年", fontsize=8, color=INK)
    _style(ax)
    ax.grid(False)
    ax.tick_params(axis="y", labelsize=7.8)
    ax.set_title(
        "立ち上がりの年と比率が最大の年（図書の題名、2000–2025 年、主の版）",
        fontsize=9.2,
        loc="left",
        color=INK,
    )
    h = float(fig.get_size_inches()[1])
    fig.text(
        0.01,
        0.22 / h,
        "● = (a) R1 の離陸年、△ = (b) 年 5 冊以上が 3 "
        "年続いた最初の年（◁ = 2000 年で、左側の打ち切り）、"
        "□ = 比率が最大の年。印が無ければ年が決まらない。"
        "テレワークの 2005 年は古い小さな波。\n"
        "背景は区分: 2020 年以前 = 先行、2021–2022 年 = 直前、2023 年以降 = 同時か後。"
        "先であることは原因であることを意味しない。2025 年は暫定。n = 26 年。",
        fontsize=6.8,
        color=INK,
        ha="left",
    )
    fig.text(0.01, 0.06 / h, f"出典: {SOURCE_TEXT}", fontsize=6.2, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.55 / h, 1, 1))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_stats(
    rate: Mapping[int, float], stats: Mapping[SeriesId, Mapping[int, float]], path: Path
) -> None:
    """「言語化」の比率と公的統計を、横軸だけ揃えて縦に並べる。"""
    plt = _plt()
    ys = _ys()
    fig, axes = plt.subplots(
        len(STAT_PANELS) + 1, 1, figsize=(9.6, 11.2), sharex=True, height_ratios=[1.2, 1, 1, 1, 1]
    )
    ax = axes[0]
    ax.plot(ys[:-1], [rate[y] for y in ys[:-1]], color=COLOR[TARGET], lw=1.6, marker="o", ms=3)
    ax.plot(ys[-2:], [rate[y] for y in ys[-2:]], color=COLOR[TARGET], lw=1, linestyle=":")
    ax.plot([ys[-1]], [rate[ys[-1]]], marker="o", ms=4, mfc="white", mec=COLOR[TARGET], ls="")
    ax.set_title(
        "題名に「言語化」を含む図書（10 万冊当たりの冊数、n = 26 年）", fontsize=8.6, loc="left"
    )
    ax.set_ylim(bottom=0)
    ax.set_ylabel("冊 / 10 万冊", fontsize=7.5)
    _style(ax)
    pal = (SERIES[0], SERIES[1])
    for ax, (name, ids) in zip(axes[1:], STAT_PANELS, strict=True):
        for c, s in zip(pal, ids, strict=False):
            v = stats[s]
            for i, seg in enumerate(segments(v, STAT_BREAKS[s])):
                ax.plot(
                    seg,
                    [v[y] for y in seg],
                    color=c,
                    lw=1.4,
                    marker="o",
                    ms=3.4,
                    label=f"{STAT_NAME[s]}、n = {len(v)} 年" if i == 0 else None,
                )
        ax.set_title(name, fontsize=8.6, loc="left")
        ax.set_ylim(0, 100)
        ax.set_ylabel("%", fontsize=7.5)
        ax.legend(fontsize=6.8, frameon=False, loc="lower left")
        _style(ax)
    for ax in axes:
        ax.axvline(2023, color=MUTED, lw=0.8, linestyle="--")
        ax.tick_params(labelbottom=True, labelsize=7.2)
    fig.suptitle(
        "「言語化」の図書の比率と公的統計の年次の値（時期だけを照らす。関係の強さは言えない）",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.034,
        "縦軸の単位は段ごとに違う。破線 = 「言語化」の離陸年（2023 "
        "年）。統計は別々の調査で、標本も定義も違う。"
        "線を切った所 = 年が欠けているか、定義・調査方法が変わった年\n（SNS "
        "2016・2019・2020 年、国交省 2021 年度、"
        "文化庁 2020 年度に面接から郵送、経団連 2013・2016 年に選択肢の数）。"
        "SNS の 2019 年は変わったか未確認。"
        "図書の 2025 年は暫定。",
        fontsize=6.6,
        color=INK,
        ha="left",
    )
    fig.text(
        0.01,
        0.006,
        f"出典: {SOURCE_TEXT}。\n{STAT_SOURCE_TEXT}（URL は report）。",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.066, 1, 0.995))
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def _print_stats(rows: Sequence[StatRow]) -> dict[SeriesId, dict[int, float]]:
    stats: dict[SeriesId, dict[int, float]] = {s: {} for s in SERIES_IDS}
    for r in rows:
        stats[r.series][r.year] = r.value
    print("\n## 公的統計などの年次の値（%。手入力表のまま。補完・加工なし。空欄は値が無い年）")
    ys = sorted({r.year for r in rows})
    _head("年", *[STAT_NAME[s] for s in SERIES_IDS])
    for y in ys:
        print(
            f"| {y} | "
            + " | ".join(f"{stats[s][y]:.1f}" if y in stats[s] else "" for s in SERIES_IDS)
            + " |"
        )
    for s in SERIES_IDS:
        b = "、".join(str(y) for y in STAT_BREAKS[s]) or "なし"
        print(f"- {STAT_NAME[s]}: n = {len(stats[s])} 年、線を切る年 {b}。{STAT_NOTES[s]}")
    return stats


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    ap.add_argument(
        "--stats-csv", type=Path, default=THEME_DIR / "data_manual" / "stage6_public_stats.csv"
    )
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    nd = dd / "staged" / "ndl"
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(nd / "title_hits.parquet")
    th4 = pl.read_parquet(nd / "stage4_title_hits.parquet")
    th6 = pl.read_parquet(nd / "stage6_title_hits.parquet")
    q6 = pl.read_parquet(nd / "stage6_queries.parquet")
    stat_rows = load_rows(args.stats_csv.read_bytes())
    ys = _ys()

    # ---- 照合
    s1 = book_series(panel)
    check_against_titles(panel, titles, s1)
    is_ref = pl.col("term").is_in(list(STAGE6_REFERENCE_TERMS))
    check_stage4(
        panel, th6.filter(~is_ref), q6.filter(~is_ref), skip_terms=(), variants=STAGE6_VARIANTS
    )
    ref_hits = check_reference(panel, th6.filter(is_ref), q6.filter(is_ref))
    total = s1.total
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )

    def mart(t: str, metric: str) -> dict[int, int]:
        return _series(b.filter((pl.col("metric") == metric) & (pl.col("term") == t)), t)

    hits = {t: mart(t, "hits") for t in SHOWN}
    api = {t: mart(t, "api_hits") for t in SHOWN}
    tr6 = term_rows(th6.filter(~is_ref).iter_rows(named=True))
    unit: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for tr in tr6:
        unit[tr.term].append(tr.as_dict())
    for tr in term_rows(
        th4.filter((pl.col("corpus") == "books") & (pl.col("term") == "タイパ")).iter_rows(
            named=True
        )
    ):
        unit[tr.term].append(tr.as_dict())
    for t in (TARGET, "自己肯定感"):
        sub = titles.filter((pl.col("corpus") == "books") & (pl.col("term") == t))
        unit[t] = list(sub.iter_rows(named=True))
    for t in SHOWN:
        if year_counts(unit[t], ys) != hits[t]:
            msg = f"{t}: counted rows differ from mart hits"
            raise ValueError(msg)

    print("# R11 社会的な要因の候補の整理（第 6 段、2026-12-28。仮説なし・判定なし）")
    print(
        f"gengoka_trend_panel {panel.height} rows、stage6_title_hits {th6.height} rows、"
        f"stage6_queries {q6.height} rows、stage4_title_hits {th4.height} rows、"
        f"title_hits {titles.height} rows、stage6_public_stats.csv {len(stat_rows)} rows"
    )
    print(
        "照合: stage6_title_hits の (表記, 年, 書誌) に重複なし。表記 × 年で行数・本題名にある行・"
        "数えた行 = stage6_queries。語 × 年で mart の api_hits "
        "= 異なる書誌、hits = 数えた異なる書誌、"
        "NDC 綱別の和 = hits。参考の語「1 on 1」は取れた年だけ同じ照合。（すべて一致）"
    )
    tf = {y: float(v) for y, v in total.items()}
    print(
        f"図書の総数（分母）: 2005–2014 の平均 {period_mean(tf, BASE):,.1f}、"
        f"2023–2025 の平均 {period_mean(tf, RECENT):,.1f}"
    )

    print("\n## 題名の判定と重複（図書、2000–2025 年）")
    _head(
        "候補",
        "語",
        "API が返した書誌（語の単位）",
        "数えた行（hits の計、のべ）",
        "数えた異なる書誌",
        "2 つ以上の検索した年に出る書誌",
        "NDC 無しの数えた行",
    )
    for t in SHOWN:
        u = unit[t]
        print(
            f"| {'–' if t == TARGET else _cand(t)} | {t} | {len(u):,} | {sum(hits[t].values()):,} "
            f"| {distinct_counted(u):,} | {multi_year_bibs(u)} "
            f"| {ndc_counts(u, t, SPAN).get('none', 0)} |"
        )

    print("\n## 表記の内訳（図書、のべ）")
    _head("語", "表記", "API が返した行", "数えた行", *[_p(p) for p in PERIODS[:-1]])
    for t in STAGE6_TERMS:
        for v in STAGE6_VARIANTS[t]:
            vr = th6.filter((pl.col("term") == t) & (pl.col("variant") == v))
            cnt = vr.filter(pl.col("counted"))
            cells = " | ".join(
                str(cnt.filter(pl.col("year").is_between(*p)).height) for p in PERIODS[:-1]
            )
            print(f"| {t} | {v} | {vr.height:,} | {cnt.height:,} | {cells} |")
    print(
        "参考の語「1 on 1」（空白あり。取れた年だけの冊数）: "
        + "、".join(f"{y} 年 {n}" for y, n in ref_hits.items())
    )

    # ---- 年別
    rates = {t: per_100k(hits[t], total) for t in SHOWN}
    print("\n## 年別の冊数（hits、図書）")
    _head("年", *SHOWN, "図書の総数")
    for y in ys:
        print(f"| {y} | " + " | ".join(str(hits[t][y]) for t in SHOWN) + f" | {total[y]:,} |")
    print("\n## 年別の API の件数（api_hits、図書）")
    _head("年", *SHOWN)
    for y in ys:
        print(f"| {y} | " + " | ".join(str(api[t][y]) for t in SHOWN) + " |")
    print("\n## 年別の比率（図書 10 万冊当たり）")
    _head("年", *SHOWN)
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in SHOWN) + " |")

    # ---- 語ごとの量と立ち上がり（4 版 × 2025 年まで・2024 年まで）
    ex = {t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=True), ys) for t in SHOWN}
    ex_l = {t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=False), ys) for t in SHOWN}
    firsts = {t: first_year_counts(unit[t], ys) for t in SHOWN}
    versions: tuple[tuple[str, dict[str, dict[int, int]]], ...] = (
        ("主", hits),
        ("除いた版", ex),
        ("文学・漫画だけ除いた版", ex_l),
        ("初出の版", firsts),
    )
    print(
        f"\n（以下の表の注: ［少］= 最大の年の冊数が {LOW_PEAK} 未満、倍率の［少］= 基準期の冊数が "
        f"{MIN_BASE_COUNT} 未満、［左側の打ち切り］= 2000 年。"
        f"除いた版 = 文学 90〜99・72・NDC 無しを除く。"
        "分母はどの版も図書の総数。(a) の定義: 比率 = 基準期の 3 倍、件数 = 年 5 冊以上）"
    )
    labels: dict[str, dict[str, str]] = {t: {} for t in SHOWN}
    onsets_main: dict[str, Onset] = {}
    for name, src in versions:
        for cut, recent, end in (
            ("2025 年まで", RECENT, SPAN[1]),
            ("2024 年まで", RECENT_2024, END_2024),
        ):
            vn = f"{name}、{cut}"
            print(f"\n## 語ごとの量と立ち上がりの年: {vn}")
            _head(
                "候補",
                "語",
                "計",
                "基準期",
                _p(recent),
                "最大の年（冊数）",
                "頂点比",
                "倍率",
                "(a)（定義）",
                "(b)",
                "区分",
                "すでに下がっている",
            )
            for t in SHOWN:
                r = per_100k(src[t], total)
                pk = peak_ratio(r, recent=recent, span=(SPAN[0], end))
                o = onset(src[t], total, end=end)
                if vn == "主、2025 年まで":
                    onsets_main[t] = o
                fall = already_falling(pk)
                lb = label(o.a.year, o.b)
                labels[t][vn] = lb + ("・すでに下がっている" if fall else "")
                bn = _sum(src[t], BASE)
                rule = "比率" if o.a.rule == "ratio" else "件数"
                print(
                    f"| {'–' if t == TARGET else _cand(t)} | {t} | {_sum(src[t], (SPAN[0], end))} "
                    f"| {bn} | {_sum(src[t], recent)} | "
                    f"{_peak_cell(pk, src[t])}（{src[t][pk.max_year]}） "
                    f"| {_f(pk.ratio)} | {_mult_cell(period_ratio(r, recent, BASE), bn)} "
                    f"| {_y(o.a.year)}（{rule}） | {_y(o.b)} | {lb} | {'はい' if fall else ''} |"
                )
    peaks = {t: peak_ratio(rates[t]) for t in SHOWN}

    print("\n## 区分が版で変わるか（主・2025 年までと違う版だけを書く）")
    _head("候補", "語", "主、2025 年まで", "違う版")
    for t in SHOWN:
        m = labels[t]["主、2025 年まで"]
        diff = [f"{k}: {v}" for k, v in labels[t].items() if v != m]
        print(f"| {'–' if t == TARGET else _cand(t)} | {t} | {m} | {'<br>'.join(diff) or 'なし'} |")

    # ---- NDC
    print("\n## NDC 2 桁の内訳（主の数えた行、のべ。上位 3 綱と、分類のある行に占める割合）")
    _head("語", f"全期間 {_p(SPAN)}", "分類なし", _p(RECENT), f"分類なし（{_p(RECENT)}）")
    for t in SHOWN:
        ca, cr = ndc_counts(unit[t], t, SPAN), ndc_counts(unit[t], t, RECENT)
        print(
            f"| {t} | {_ndc_cell(ca, 3)} | {ca.get('none', 0)} "
            f"| {_ndc_cell(cr, 3)} | {cr.get('none', 0)} |"
        )
    print("\n除いた行の内訳（文学 90〜99 / 72 / NDC 無し / 数えた行）")
    _head("語", *[_p(p) for p in PERIODS])
    for t in SHOWN:
        row = []
        for p in PERIODS:
            c = ndc_counts(unit[t], t, p)
            lit = sum(n for k, n in c.items() if k in LITERATURE)
            row.append(f"{lit} / {c.get('72', 0)} / {c.get('none', 0)} / {sum(c.values())}")
        print(f"| {t} | " + " | ".join(row) + " |")

    print("\n## 題名の混ざり（文字列の一致だけ。当たった冊数 / 数えた冊数、のべ）")
    _head("語", "文字列（どれか）", *[_p(p) for p in PERIODS])
    for t, subs in MARKERS.items():
        print(
            f"| {t} | {'・'.join(subs)} | "
            + " | ".join(
                f"{titles_with_any(unit[t], subs, p)} / {_sum(hits[t], p)}" for p in PERIODS
            )
            + " |"
        )
    print(f"\n## 題名の例（16 語。sha256 の順に {N_EXAMPLES} 件。検索した年・NDC・本題名）")
    print(TITLE_NOTE)
    for t in STAGE6_TERMS:
        print(f"\n### {t}")
        for e in examples(tr6, t, N_EXAMPLES):
            print(f"- {e.year}・{e.ndc2 or '分類なし'}・{_clean(e.title)}")

    # ---- 値を見た後に足した計算（方法の 13〜15）
    print(
        "\n## 期間別の平均比率（値を見た後に足した計算。主の版、図書 10 万冊当たり、年の単純平均）"
    )
    _head("候補", "語", *[_p(p) for p in PERIODS[:-1]])
    for t in SHOWN:
        cells = " | ".join(f"{m:.3f}" for m in period_means(rates[t], PERIODS[:-1]))
        print(f"| {'–' if t == TARGET else _cand(t)} | {t} | {cells} |")
    print(f"\n## 「{OSHI}」の版ごとの年別の値（値を見た後に足した表。冊数（比率））")
    trio = (("主", hits), ("文学・漫画だけ除いた版", ex_l), ("除いた版", ex))
    _head("年", *[n for n, _ in trio])
    for y in range(2015, SPAN[1] + 1):
        cells = " | ".join(f"{s[OSHI][y]}（{s[OSHI][y] / total[y] * 1e5:.3f}）" for _, s in trio)
        print(f"| {y} | {cells} |")
    print(
        "\n## 第 2 段で見た語の組の数え直し（すでに見た値。裏づけに使わない。題名に「言語化」を"
        "含む異なる書誌）"
    )
    _head("語の組（どれか）", _p(OLD_PERIOD), _p(RECENT))
    for ws in (WORK_WORDS, OSHI_WORDS):
        cells = " | ".join(
            "{} / {}".format(*group_books(unit[TARGET], ws, p)) for p in (OLD_PERIOD, RECENT)
        )
        print(f"| {'・'.join(ws)} | {cells} |")

    # ---- 言語化の題名との重なり
    tg = unit[TARGET]
    n_all, n_new = _sum(hits[TARGET], SPAN), _sum(hits[TARGET], RECENT)
    print(
        f"\n## 題名に「言語化」を含む図書のうち、各語を題名に含む冊数（のべ {n_all} 冊、異なる書誌 "
        f"{distinct_counted(tg)}）"
    )
    _head(
        "候補",
        "語",
        f"{_p(OLD_PERIOD)}（{n_all - n_new} 冊のうち）",
        f"{_p(RECENT)}（{n_new} 冊のうち）",
        "計（のべ）",
        "異なる書誌",
        "すでに見たか",
    )
    any_new: set[tuple[int, str]] = set()
    for t in STAGE6_TERMS:
        o_rows = overlap_rows(tg, t)
        cy = Counter(int(str(r["year"])) for r in o_rows)
        new = sum(n for y, n in cy.items() if y >= RECENT[0])
        if t not in ALREADY_SEEN:
            any_new |= {(int(str(r["year"])), str(r["bib_id"])) for r in o_rows}
        seen = "すでに見た（第 2 段。組の合計）" if t in ALREADY_SEEN else "まだ見ていない"
        print(
            f"| {CANDIDATE_OF[t]} | {t} | {len(o_rows) - new} | {new} | {len(o_rows)} "
            f"| {distinct_counted(o_rows)} | {seen} |"
        )
    print(f"まだ見ていない 11 語のどれかを含む冊数（のべ、重なりは 1 回）: {len(any_new)}")

    # ---- 予想
    print("\n## 設計者の予想との照合（判定ではない。付録の 6。主、2025 年まで）")
    _head("語", "予想", "値", "照合")

    def ab(t: str, window: tuple[int, int], text: str) -> None:
        o = onsets_main[t]
        print(
            f"| {t} | {text} | (a) {_y(o.a.year)}、(b) {_y(o.b)} "
            f"| (a) {within(o.a.year, window)}／(b) {within(o.b, window)} |"
        )

    def ok(v: bool) -> str:
        return "予想どおり" if v else "違った"

    ab("1on1", (2018, 2021), "2018〜2021 年に立ち上がる")
    ab("心理的安全性", (2018, 2021), "2018〜2021 年に立ち上がる")
    pk = peaks["テレワーク"]
    print(
        f"| テレワーク | 最大の年が 2020〜2021 年 | {pk.max_year} | "
        f"{within(pk.max_year, (2020, 2021))} |"
    )
    print(
        f"| テレワーク | もう下がっている（頂点比 0.6 以下） | {pk.ratio:.3f} "
        f"| {ok(round(pk.ratio, _DIGITS) <= FALL_RATIO)} |"
    )
    ab("推し", (LEAD_BY + 1, JUST_BY), "区分「直前」（2021〜2022 年）")
    ab("推し", (2018, 2022), "2020 年前後（2018〜2022 年）")
    ab("SNS", (2010, 2014), "2010 年代前半に立ち上がる")
    pk = peaks["コミュニケーション能力"]
    print(
        f"| コミュニケーション能力 | 最大の年が 2010 年前後（2008〜2012 年） | {pk.max_year} "
        f"| {within(pk.max_year, (2008, 2012))} |"
    )
    print(
        f"| コミュニケーション能力 | すでに下がっている | 頂点比 {pk.ratio:.3f} "
        f"| {ok(already_falling(pk))} |"
    )
    ab("生成AI", (2023, 2023), "2023 年に立ち上がる")
    ab("プロンプト", (2023, 2023), "2023 年に立ち上がる")

    stats = _print_stats(stat_rows)

    # ---- 図
    fd: Path = args.fig_dir
    rates_ex = {t: per_100k(ex[t], total) for t in SHOWN}
    fig_rates(rates, rates_ex, hits, peaks, onsets_main, fd / "r11_rates.png")
    fig_onset(onsets_main, peaks, hits, fd / "r11_onset.png")
    fig_stats(rates[TARGET], stats, fd / "r11_public_stats.png")
    print("\n図:", ", ".join(p.name for p in sorted(fd.glob("r11_*.png"))))


if __name__ == "__main__":
    main()
