"""R9: 「速く・短く・分かりやすく」の語と、それに対抗する語の探索（第 4 段）。仮説なし・判定なし。

設計: design/themes/gengoka-trend.md「第 4 段: 『速く・短く・分かりやすく』の語と、それに対抗する
  語の探索」（2026-12-19 に追加、事後追加、判定しない）。
  語     図書の題名の 18 語（ndl.STAGE4_GROUPS: 伝える側 8 / 対抗する側 7 / 決めない 3）。
         表記のゆれは 1 つの語として合算する（同じ年の同じ書誌は 1 回）。「1分で」「3分で」は
         前に数字が付くものを除く。「言語化」と同じ表・同じ図に並べる（計 19 語）。
  見る量 第 3 段と同じ（比率 = hits ÷ 同じ年の図書の総数 × 10 万、比率が最大の年、頂点比、
         基準期 2005〜2014 年に対する 2023〜2025 年の倍率、年別の冊数、NDC 2 桁の内訳）。
         2025 年は暫定で 2024 年までの版を併記。のべの行数と異なる書誌の数の両方。
  雑誌記事 「ネガティブ・ケイパビリティ」「ファスト教養」「タイパ」だけ。
  判定語（整合／不支持／支持）は使わない。予測・原因は書かない。

設計書に定めが無く、分析者が第 4 段の値を見る前に決めたこと（2026-12-20。report に書く）:
  1. 主の冊数は mart の hits（語の単位。検索した年ごとに、どれかの表記で数えた異なる書誌。
     同じ書誌が 2 つの検索した年に出れば 2 回）。「伝え方」は第 2 段の mart の行
     （stage2_title_hits と同じ書誌）。「言語化」は第 1 段の mart の行。
  2. 異なる書誌を最初の年に 1 回だけ数えた版（以下「初出の版」）: 語ごとに、数えた
     (検索した年, 書誌) の組から書誌ごとに最も早い検索した年を取り、その年に 1 回数える。
     分母は同じ図書の総数（分母の側の重複は取り除けない）。
  3. 最大の年が並べば早い年（R1 の peak_ratio）。倍率 = 2023〜2025 年の比率の単純平均 ÷
     2005〜2014 年の比率の単純平均（R6 の period_ratio）。基準期の平均が 0 なら値なし（「–」）。
     2024 年までの版は直近 2023〜2024 年・最大を探す範囲 2000〜2024 年（R8 と同じ）。
  4. 「数え方で変わる語」: 主と初出の版で、(i) 最大の年が違う、(ii) 2024 年までの版の最大の年が
     違う、(iii) 倍率が 1 をまたぐ（片方が 1 以上で他方が 1 未満）、(iv) 倍率の比（初出 ÷ 主）が
     0.8 未満か 1.25 を超える、のどれかに当たる語。当たった理由を全部出す。
  5. 件数が少ないことの注: 最大の年の冊数が 5 未満なら最大の年に「少」、基準期の冊数が 10 未満
     （R1 の MIN_BASE_COUNT）なら倍率に「少」を付ける。最大の年が 2000 年の語には「左側の打ち切り」
     （2000 年より前を見ていない）を付ける。比率が最大の年の 0.9 倍以上の年も出す（R8 と同じ）。
  6. 表記の内訳: 表記ごとに API が返した行、本題名に表記がある行、数えた行（のべ）と数えた異なる
     書誌。同じ年の同じ書誌が 2 つ以上の表記で数えられた数。「1分で」「3分で」は、本題名に表記は
     あるが前が数字で数えなかった (検索した年, 書誌) の組と異なる書誌の数。
  7. NDC: 語の単位の数えた行（主と同じ単位、のべ）の ndc2。同じ書誌の表記の行で ndc2・本題名が
     食い違えば止まる。分類なしは別に数え、割合の分母から除く。全期間と 2023〜2025 年、上位 3 綱。
     「言語化」は title_hits、「伝え方」は stage2_title_hits の行を使う。
  8. 既知の混ざりの材料（除外しない）: 分類のある行に占める次の綱の割合。
     「問い」10〜19（哲学）と 37（教育）、「余白」70〜79（芸術）と 90〜99（文学）、
     「要約」32（法律）と 49（医学）、「モヤモヤ」49（医学）。「モヤモヤ」は本題名に
     「もやもや病」「モヤモヤ病」を含む書誌の数、「伝え方」は「9割」（半角・全角・漢数字）を含む
     書誌の数を年別に出す。「わからない」は綱で分けられないので NDC の内訳と題名の例だけ。
  9. 題名の例: 語の単位の数えた異なる書誌を sha256(語 + "|" + 書誌 ID) の昇順に並べ、上から取る
     （決定的な疑似無作為の抽出）。全語 5 件、「わからない」「問い」「余白」「要約」「モヤモヤ」は
     全期間 15 件と 2023〜2025 年 5 件。出すのは検索した年・NDC 2 桁・本題名だけ（著者・出版者の
     項目は読まない）。ただし本題名そのものに人名（書評の対象の著者、人物、登場人物、展覧会の作家
     など）を含む例がある。人名を機械的に見分ける規則は作れないので取り除かず、stdout に注記し、
     report・記事には人名を含む題名を引用しない（2026-12-20、方法論レビューを受けて追記）。
  10. 雑誌記事: mart の articles の hits と、雑誌記事の総数（mart の articles の total）に対する
     10 万件当たりの比率。年別、最初に 1 件以上の年。
  11. 設計者の予想との照合（判定ではない。「予想どおり／違った」と値で書く）:
     (a) 伝える側の 8 語「2010 年代までに増え終わっていて、2023 年以降の言語化の伸びと時期が
         重ならない」→ 最大の年が 2019 年以前なら予想どおり、2020 年以降なら違った。主・2024 年
         までの版・初出の版のそれぞれで出し、倍率も並べる。
     (b) 「ネガティブ・ケイパビリティ」「ファスト教養」「タイパ」「2020 年以降に現れる」→ 図書・
         雑誌記事のそれぞれで、数えた件数が 1 以上の最初の年が 2020 年以降なら予想どおり、2019 年
         以前なら違った（2019 年以前の件数を併記）。1 件も無ければ「現れない」。
     (c) 「問い」「余白」「2020 年前後から増える」→ R1 の離陸年（設計書の規則どおり）が
         2018〜2022 年なら予想どおり、それ以外（なしを含む）は違った。2020〜2025 年平均 ÷
         2015〜2019 年平均の比率も並べる。
  12. 語の重なり: 第 4 段の 18 語のうち 2 語以上で同じ年に数えた書誌、「言語化」と重なる書誌。
  13. 図: (a) 伝える側 8 語と言語化の比率（語ごとの縦軸）、(b) 対抗する側・決めない 10 語と言語化、
     (c) 語ごとに最大の年 = 1 とした濃淡（行は側ごと、側の中は最大の年の順）、(d) 語ごとの比率が
     最大の年（主・2024 年まで・初出）を並べた図。
  14. 比較の前に小数 9 桁で丸める（R1 と同じ）。

値を見た後に足したこと（探索的。除外はせず、主の数え方は変えない）:
  15. 「タイパ」「ネガティブ・ケイパビリティ」の 2022 年までの数えた題名を全部出す
      （図書・雑誌記事）。
      「タイパ」の 2019 年以前の行に、別の語の一部（「ケータイパワフル」など）が見えたため。
  16. 「問い」: 本題名に「問い直」「問いなお」「問い合わせ」「問いかけ」「問い掛け」を含む行の数を
      期間別に出す（どれも含まない行も）。
  17. 「要約」: 本題名に「報告書」「レポート」「要約版」「要約書」「評価書」のどれかを含む行、
      「要約力」「要約術」を含む行の数を期間別に出す。
  18. 「わからない」: 分類のある行に占める 72（絵画・書・書道。漫画を含む）と 90〜99（文学）の
      割合を期間別に出す。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と、data/staged/ndl/ の
title_hits・stage2_title_hits・stage2_queries・stage4_title_hits・stage4_queries のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261220_r9_clarity \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import hashlib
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
    _head,
    _plt,
    _series,
    _style,
    book_series,
    check_against_titles,
    peak_ratio,
    per_100k,
)
from theme_gengoka_trend.analysis.a20261215_r6_labels import (
    check_stage2,
    multi_term_bibs,
    period_ratio,
    stage2_series,
)
from theme_gengoka_trend.analysis.a20261215_r8_neighbors import (
    _f,
    _ndc_cell,
    _tk,
    by_peak,
    ndc_counts,
    period_mean,
    takeoff_versions,
)
from theme_gengoka_trend.ndl import (
    STAGE4_ARTICLE_TERMS,
    STAGE4_GROUP_OF,
    STAGE4_GROUPS,
    STAGE4_NO_DIGIT_BEFORE,
    STAGE4_TERMS,
    STAGE4_VARIANTS,
)
from theme_gengoka_trend.terms import TARGET

END_2024 = 2024
RECENT_2024 = (2023, END_2024)
SHARED_STAGE2 = "伝え方"  # 第 2 段の語でもある（mart に第 4 段としての行は無い）
DIGIT_TERMS: tuple[str, ...] = ("1分で", "3分で")
MIX_TERMS: tuple[str, ...] = ("わからない", "問い", "余白", "要約", "モヤモヤ")
# 既知の混ざりの材料: 語 → (名前, 綱の集合)
MIX_CLASSES: dict[str, tuple[tuple[str, frozenset[str]], ...]] = {
    "問い": (
        ("10〜19 哲学", frozenset(f"{i}" for i in range(10, 20))),
        ("37 教育", frozenset({"37"})),
    ),
    "余白": (
        ("70〜79 芸術", frozenset(f"{i}" for i in range(70, 80))),
        ("90〜99 文学", frozenset(f"{i}" for i in range(90, 100))),
    ),
    "要約": (("32 法律", frozenset({"32"})), ("49 医学", frozenset({"49"}))),
    "モヤモヤ": (("49 医学", frozenset({"49"})),),
}
TITLE_MARKERS: dict[str, tuple[str, ...]] = {
    "モヤモヤ": ("もやもや病", "モヤモヤ病"),
    "伝え方": ("9割", "９割", "九割"),
}
N_EXAMPLES = 5
N_EXAMPLES_MIX = 15
N_EXAMPLES_MIX_RECENT = 5
PRED_SETTLED_BY = 2019
PRED_APPEAR_SINCE = 2020
PRED_RISE_WINDOW = (2018, 2022)
RISE_AFTER = (2020, 2025)
RISE_BEFORE = (2015, 2019)
LOW_PEAK = 5
SHIFT_BAND = (0.8, 1.25)

GROUP_NAME: dict[str, str] = {
    "target": "言語化",
    "tsutaeru": "伝える側",
    "taikou": "対抗する側",
    "mitei": "決めない",
}
GROUP_COLOR: dict[str, str] = {
    "target": SERIES[7],
    "tsutaeru": SERIES[0],
    "taikou": SERIES[1],
    "mitei": SERIES[6],
}
ALL_TERMS: tuple[str, ...] = (TARGET, *STAGE4_TERMS)
GROUP_OF: dict[str, str] = {TARGET: "target", **STAGE4_GROUP_OF}
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13〜2026-12-20 取得）"
    "を加工して作成"
)

LABEL_NOTES: dict[str, str] = {
    "要約": "報告書の要約版が多い",
    "タイパ": "別の語の一部を含む",
}
TITLE_NOTE = (
    "（注: 本題名そのものに人名（書評の対象の著者・人物・登場人物・作家など）を含む例がある。"
    "人名を機械的に見分けられないので取り除いていない。report・記事には人名を含む題名を引用しない）"
)

_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


@dataclass(frozen=True)
class TermRow:
    """語の単位の書誌 1 件（corpus × 語 × 検索した年 × 書誌）。表記の行をまとめたもの。"""

    corpus: str
    term: str
    year: int
    bib_id: str
    title: str
    ndc2: str | None
    in_title: bool
    counted: bool
    variants: tuple[str, ...]  # API が返した表記（検索の順）
    counted_variants: tuple[str, ...]  # 数えた表記

    def as_dict(self) -> dict[str, object]:
        return {
            "corpus": self.corpus,
            "term": self.term,
            "year": self.year,
            "bib_id": self.bib_id,
            "title": self.title,
            "ndc2": self.ndc2,
            "in_title": self.in_title,
            "counted": self.counted,
        }


def _by_pos(xs: Iterable[str], pos: Mapping[str, int]) -> tuple[str, ...]:
    return tuple(sorted(xs, key=lambda x: (pos.get(x, len(pos)), x)))


def term_rows(rows: Iterable[Mapping[str, object]]) -> list[TermRow]:
    """表記ごとの行 → 語の単位の行。同じ年の同じ書誌は 1 回（どれかの表記で数えていれば数える）。

    同じ書誌の表記の行で本題名・ndc2 が食い違えば止まる。並びは (corpus, 語, 年, 書誌)。
    """
    acc: dict[tuple[str, str, int, str], dict[str, object]] = {}
    for r in rows:
        key = (str(r["corpus"]), str(r["term"]), int(str(r["year"])), str(r["bib_id"]))
        title, n2 = str(r["title"] or ""), (None if r["ndc2"] in (None, "") else str(r["ndc2"]))
        v = str(r["variant"])
        a = acc.get(key)
        if a is None:
            acc[key] = {"title": title, "ndc2": n2, "in": False, "cnt": False, "v": [], "cv": []}
            a = acc[key]
        if a["title"] != title or a["ndc2"] != n2:
            msg = f"{key}: variant rows disagree on title or ndc2"
            raise ValueError(msg)
        a["in"] = bool(a["in"]) or bool(r["in_title"])
        a["cnt"] = bool(a["cnt"]) or bool(r["counted"])
        vs: list[str] = a["v"]  # type: ignore[assignment]
        cvs: list[str] = a["cv"]  # type: ignore[assignment]
        if v in vs:
            msg = f"{key}: variant {v} twice"
            raise ValueError(msg)
        vs.append(v)
        if r["counted"]:
            cvs.append(v)
    out: list[TermRow] = []
    for key in sorted(acc):
        a = acc[key]
        pos = {x: i for i, x in enumerate(STAGE4_VARIANTS.get(key[1], ()))}

        out.append(
            TermRow(
                corpus=key[0],
                term=key[1],
                year=key[2],
                bib_id=key[3],
                title=str(a["title"]),
                ndc2=a["ndc2"],  # type: ignore[arg-type]
                in_title=bool(a["in"]),
                counted=bool(a["cnt"]),
                variants=_by_pos(a["v"], pos),  # type: ignore[arg-type]
                counted_variants=_by_pos(a["cv"], pos),  # type: ignore[arg-type]
            )
        )
    return out


def first_year_counts(rows: Iterable[Mapping[str, object]], years: Iterable[int]) -> dict[int, int]:
    """数えた書誌を、最も早い検索した年に 1 回だけ数える（初出の版）。"""
    first: dict[str, int] = {}
    for r in rows:
        if not r["counted"]:
            continue
        b, y = str(r["bib_id"]), int(str(r["year"]))
        if b not in first or y < first[b]:
            first[b] = y
    c = Counter(first.values())
    return {y: c.get(y, 0) for y in years}


def distinct_counted(rows: Iterable[Mapping[str, object]]) -> int:
    return len({str(r["bib_id"]) for r in rows if r["counted"]})


def multi_year_bibs(rows: Iterable[Mapping[str, object]]) -> int:
    """数えた書誌のうち、2 つ以上の検索した年に出る書誌の数。"""
    ys: dict[str, set[int]] = defaultdict(set)
    for r in rows:
        if r["counted"]:
            ys[str(r["bib_id"])].add(int(str(r["year"])))
    return sum(1 for s in ys.values() if len(s) > 1)


def count_shift(
    main: Peak,
    alt: Peak,
    main24: Peak,
    alt24: Peak,
    mult: float,
    alt_mult: float,
    band: tuple[float, float] = SHIFT_BAND,
) -> list[str]:
    """主と初出の版で変わった点（方法の 4）。空なら変わらない。"""
    why: list[str] = []
    if main.max_year != alt.max_year:
        why.append(f"最大の年 {main.max_year} → {alt.max_year}")
    if main24.max_year != alt24.max_year:
        why.append(f"2024 年までの最大の年 {main24.max_year} → {alt24.max_year}")
    if not (math.isnan(mult) or math.isnan(alt_mult)):
        a, b = round(mult, _DIGITS), round(alt_mult, _DIGITS)
        if (a >= 1) != (b >= 1):
            why.append(f"倍率が 1 をまたぐ {mult:.3f} → {alt_mult:.3f}")
        if a > 0:
            q = round(alt_mult / mult, _DIGITS)
            if q < band[0] or q > band[1]:
                why.append(f"倍率の比 {alt_mult / mult:.3f}")
    elif math.isnan(mult) != math.isnan(alt_mult):
        why.append("倍率の有無が変わる")
    return why


def near_peak_years(rate: Mapping[int, float], peak: Peak) -> list[int]:
    lim = round(0.9 * peak.max_rate, _DIGITS)
    return [y for y in sorted(rate) if round(rate[y], _DIGITS) >= lim]


def first_year_with(series: Mapping[int, int]) -> int | None:
    ys = [y for y in sorted(series) if series[y] > 0]
    return ys[0] if ys else None


def pred_settled(max_year: int, by: int = PRED_SETTLED_BY) -> str:
    return "予想どおり" if max_year <= by else "違った"


def pred_appears(first: int | None, since: int = PRED_APPEAR_SINCE) -> str:
    if first is None:
        return "現れない"
    return "予想どおり" if first >= since else "違った"


def pred_rises(year: int | None, window: tuple[int, int] = PRED_RISE_WINDOW) -> str:
    if year is None:
        return "違った（離陸年なし）"
    return "予想どおり" if window[0] <= year <= window[1] else "違った"


def titles_with_any(
    rows: Iterable[Mapping[str, object]], subs: Sequence[str], period: tuple[int, int] = SPAN
) -> int:
    """数えた行のうち、本題名に subs のどれかを含む行の数（期間は検索した年）。"""
    return sum(
        1
        for r in rows
        if r["counted"]
        and period[0] <= int(str(r["year"])) <= period[1]
        and any(s in str(r["title"] or "") for s in subs)
    )


def class_share(counts: Mapping[str, int], classes: frozenset[str]) -> tuple[int, int]:
    """分類のある行のうち classes の綱の行の数と、分類のある行の数。"""
    classed = {c: n for c, n in counts.items() if c != "none"}
    return sum(n for c, n in classed.items() if c in classes), sum(classed.values())


def sample_key(term: str, bib_id: str) -> str:
    return hashlib.sha256(f"{term}|{bib_id}".encode()).hexdigest()


def examples(
    rows: Iterable[TermRow], term: str, k: int, period: tuple[int, int] = SPAN
) -> list[TermRow]:
    """数えた異なる書誌を sha256 の順に k 件（同じ書誌は最も早い検索した年の行）。"""
    first: dict[str, TermRow] = {}
    for r in rows:
        if r.term != term or not r.counted or not (period[0] <= r.year <= period[1]):
            continue
        if r.bib_id not in first or r.year < first[r.bib_id].year:
            first[r.bib_id] = r
    order = sorted(first.values(), key=lambda r: sample_key(term, r.bib_id))
    return order[:k]


def digit_excluded(rows: Iterable[TermRow], term: str) -> tuple[int, int]:
    """本題名に表記はあるが、前が数字なので数えなかった (年, 書誌) の組の数と異なる書誌の数。"""
    sel = [r for r in rows if r.term == term and r.in_title and not r.counted]
    return len(sel), len({r.bib_id for r in sel})


def check_stage4(
    panel: pl.DataFrame,
    th: pl.DataFrame,
    q: pl.DataFrame,
    *,
    skip_terms: Sequence[str] = (SHARED_STAGE2,),
    years: tuple[int, int] = SPAN,
    variants: Mapping[str, Sequence[str]] = STAGE4_VARIANTS,
) -> None:
    """照合。合わなければ止まる（variants を渡せば第 5 段の表にも使える）。

    (1) stage4_title_hits の (corpus, 表記, 年, 書誌) は重複しない。
    (2) 表記 × 年: 行数 = stage4_queries の api_hits、本題名にある行 = in_title、
        数えた行 = counted。
        どの (corpus, 語) もすべての表記 × すべての年の queries がある。
    (3) 語 × 年（skip_terms 以外）: mart の api_hits = 異なる書誌の数、hits = 数えた異なる書誌の数、
        図書は NDC 綱別（ndc:NN・ndc:none）の和 = hits。
    """
    dup = th.group_by("corpus", "variant", "year", "bib_id").len().filter(pl.col("len") > 1)
    if dup.height:
        msg = f"stage4_title_hits has {dup.height} duplicated (corpus, variant, year, bib_id)"
        raise ValueError(msg)
    ys = list(range(years[0], years[1] + 1))
    agg = {
        (r["corpus"], r["term"], r["variant"], int(r["year"])): (
            int(r["n"]),
            int(r["i"]),
            int(r["c"]),
        )
        for r in th.group_by("corpus", "term", "variant", "year")
        .agg(
            pl.len().alias("n"),
            pl.col("in_title").sum().alias("i"),
            pl.col("counted").sum().alias("c"),
        )
        .iter_rows(named=True)
    }
    qd = {
        (r["corpus"], r["term"], r["variant"], int(r["year"])): (
            int(r["api_hits"]),
            int(r["in_title"]),
            int(r["counted"]),
        )
        for r in q.iter_rows(named=True)
    }
    for k, v in qd.items():
        if agg.get(k, (0, 0, 0)) != v:
            msg = f"{k}: title_hits {agg.get(k, (0, 0, 0))} != queries {v}"
            raise ValueError(msg)
    if set(agg) - set(qd):
        msg = f"title_hits rows without queries: {sorted(set(agg) - set(qd))[:3]}"
        raise ValueError(msg)
    pairs = sorted({(c, t) for c, t, _, _ in qd})
    for c, t in pairs:
        for var in variants[t]:
            miss = [y for y in ys if (c, t, var, y) not in qd]
            if miss:
                msg = f"{c} {t} {var}: queries lack years {miss}"
                raise ValueError(msg)
    tl = (
        th.group_by("corpus", "term", "year", "bib_id")
        .agg(pl.col("counted").any().alias("c"), pl.col("ndc2").first().alias("ndc2"))
        .group_by("corpus", "term", "year")
        .agg(pl.len().alias("api"), pl.col("c").sum().alias("hits"))
    )
    want = {(r["corpus"], r["term"], int(r["year"])): r for r in tl.iter_rows(named=True)}
    p = panel.filter(pl.col("month") == 0)

    def mart(c: str, t: str, metric: str, seg_all: bool) -> dict[int, int]:
        s = p.filter((pl.col("corpus") == c) & (pl.col("term") == t) & (pl.col("metric") == metric))
        s = (
            s.filter(pl.col("segment") == "all")
            if seg_all
            else s.filter(pl.col("segment").str.starts_with("ndc:"))
        )
        return {
            int(r["year"]): int(r["value"])
            for r in s.group_by("year").agg(pl.col("value").sum()).iter_rows(named=True)
        }

    for c, t in pairs:
        if t in skip_terms:
            continue
        hits, api, ndc = (
            mart(c, t, "hits", True),
            mart(c, t, "api_hits", True),
            mart(c, t, "hits", False),
        )
        for y in ys:
            w = want.get((c, t, y))
            wa, wh = (int(w["api"]), int(w["hits"])) if w else (0, 0)
            if api.get(y, -1) != wa:
                msg = f"{c} {t} {y}: mart api_hits {api.get(y)} != distinct bibs {wa}"
                raise ValueError(msg)
            if hits.get(y, -1) != wh:
                msg = f"{c} {t} {y}: mart hits {hits.get(y)} != counted bibs {wh}"
                raise ValueError(msg)
            if c == "books" and ndc.get(y, 0) != wh:
                msg = f"{c} {t} {y}: sum of ndc segments {ndc.get(y, 0)} != hits {wh}"
                raise ValueError(msg)


# ---- figures -------------------------------------------------------------------------------------


def _ys() -> list[int]:
    return list(range(SPAN[0], SPAN[1] + 1))


def fig_group(
    terms: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    title: str,
    path: Path,
    ncol: int = 4,
) -> None:
    """語ごとの比率の小さな図（縦軸は語ごと）。R8 の r8_rates_by_peak と同じ体裁。"""
    plt = _plt()
    nrow = math.ceil((len(terms) + 1) / ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.4 * ncol, 2.05 * nrow + 0.9), sharex=True)
    ys = _ys()
    flat = [ax for row in axes for ax in row]
    for ax, t in zip(flat, terms, strict=False):
        c = GROUP_COLOR[GROUP_OF[t]]
        r = rates[t]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
        ax.plot(ys[:-1], [r[y] for y in ys[:-1]], color=c, lw=1.5, marker="o", markersize=2)
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, lw=0.9, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", markersize=3.2, mfc="white", mec=c, ls="")
        pk = peaks[t]
        if pk.max_year == SPAN[1]:  # 最大が暫定の 2025 年: 白抜きの ■
            ax.plot(
                [pk.max_year],
                [pk.max_rate],
                marker="s",
                markersize=4.2,
                mfc="white",
                mec=INK,
                mew=1.1,
                ls="",
            )
        else:
            ax.plot([pk.max_year], [pk.max_rate], marker="s", markersize=3.5, color=INK, ls="")
        ax.set_title(
            f"{t}（最大 {pk.max_year}・計 {sum(hits[t].values()):,} 冊）",
            fontsize=7.4,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
        ax.tick_params(labelsize=6.5, labelbottom=True)
    for ax in flat[len(terms) :]:
        ax.axis("off")
    legend_ax = flat[len(terms)]
    for g in dict.fromkeys(GROUP_OF[t] for t in terms):
        legend_ax.plot([], [], color=GROUP_COLOR[g], lw=2, label=GROUP_NAME[g])
    legend_ax.legend(fontsize=7.5, frameon=False, loc="center left", title="語の側（設計書）")
    fig.suptitle(title, fontsize=9.5, x=0.01, ha="left")
    fig.text(
        0.01,
        0.026,
        "縦軸 = 図書 10 万冊当たりの冊数で、語ごとに違う。横軸は検索した年（n = 26 年）。"
        "灰色の帯 = 基準期 2005–2014、橙の帯 = 2023–2025、■ = 比率が最大の年"
        "（□ = 最大が暫定の 2025 年）、白抜きの ○・点線 = 2025 年は暫定。",
        fontsize=6.8,
        color=INK,
        ha="left",
    )
    fig.text(0.01, 0.008, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.04, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _label(t: str) -> str:
    """図の語のラベル: 語［側］、混ざりの注があれば ・注。"""
    note = f"・{LABEL_NOTES[t]}" if t in LABEL_NOTES else ""
    return f"{t}［{GROUP_NAME[GROUP_OF[t]]}{note}］"


def heat_order(peaks: Mapping[str, Peak]) -> list[str]:
    """行の並び: 言語化、伝える側、対抗する側、決めない。側の中は最大の年の順。"""
    out = [TARGET]
    for g in STAGE4_GROUPS:
        out += by_peak(peaks, STAGE4_GROUPS[g])
    return out


def fig_heatmap(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    plt = _plt()
    ys = _ys()
    mat = [[rates[t][y] / peaks[t].max_rate for y in ys] for t in order]
    fig, ax = plt.subplots(figsize=(9.4, 0.33 * len(order) + 1.7))
    im = ax.imshow(mat, aspect="auto", cmap="Greys", vmin=0, vmax=1, interpolation="nearest")
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels(
        [f"{_label(t)}（{peaks[t].max_year}・計 {sum(hits[t].values()):,}）" for t in order],
        fontsize=7.2,
    )
    for lab, t in zip(ax.get_yticklabels(), order, strict=True):
        lab.set_color(GROUP_COLOR[GROUP_OF[t]])
    ax.set_xticks(range(0, len(ys), 5))
    ax.set_xticklabels([str(ys[i]) for i in range(0, len(ys), 5)], fontsize=7.5)
    for i, t in enumerate(order):
        j = ys.index(peaks[t].max_year)
        ax.plot([j], [i], marker="s", markersize=4, mfc="none", mec=SERIES[1], ls="")
    prev = None
    for i, t in enumerate(order):
        g = GROUP_OF[t]
        if prev is not None and g != prev:
            ax.axhline(i - 0.5, color=INK, lw=0.6)
        prev = g
    ax.axvline(len(ys) - 1.5, color=SERIES[1], lw=0.8, linestyle=":")
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("比率の相対値（語ごとに最大の年 = 1）", fontsize=7.5)
    cb.ax.tick_params(labelsize=7)
    ax.set_title(
        "題名に語を含む図書の比率の相対値（19 語。側ごとに、比率が最大の年の順。"
        "括弧は最大の年・26 年計の冊数）",
        fontsize=8.6,
        loc="left",
    )
    ax.set_xlabel(
        "検索した年（n = 26 年。橙の枠 = 最大の年、点線の右 = 2025 年は暫定）", fontsize=7.5
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_peak_years(
    order: Sequence[str],
    peaks: Mapping[str, Peak],
    peaks24: Mapping[str, Peak],
    peaks_first: Mapping[str, Peak],
    hits: Mapping[str, Mapping[int, int]],
    path: Path,
) -> None:
    """語ごとの比率が最大の年（主 ●、2024 年までの版 ○、初出の版 ×）。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8.6, 0.34 * len(order) + 1.8))
    n = len(order)
    for i, t in enumerate(order):
        yy = n - 1 - i
        c = GROUP_COLOR[GROUP_OF[t]]
        ax.plot([peaks[t].max_year], [yy], marker="o", markersize=6, color=c, ls="")
        ax.plot(
            [peaks24[t].max_year], [yy], marker="o", markersize=10, mfc="none", mec=c, ls="", lw=1
        )
        ax.plot([peaks_first[t].max_year], [yy], marker="x", markersize=6, color=INK, ls="")
        ax.text(
            SPAN[1] + 0.9,
            yy,
            f"{hits[t][peaks[t].max_year]} 冊",
            fontsize=6.8,
            va="center",
            color=INK,
        )
    ax.set_yticks(range(n))
    ax.set_yticklabels([_label(t) for t in reversed(order)], fontsize=7.4)
    for lab, t in zip(ax.get_yticklabels(), list(reversed(order)), strict=True):
        lab.set_color(GROUP_COLOR[GROUP_OF[t]])
    ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
    ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
    ax.set_xlim(SPAN[0] - 0.8, SPAN[1] + 3.2)
    ax.set_xticks(list(range(SPAN[0], SPAN[1] + 1, 5)))
    ax.set_xlabel(
        "比率が最大の年（検索した年）。● = 主（2025 年まで、2025 年は暫定）、\n"
        "○ = 2024 年までの版、× = 異なる書誌を最初の年に 1 回の版。右の数 = 主の最大の年の冊数",
        fontsize=7,
    )
    ax.set_title(
        "題名に語を含む図書の比率が最大の年（19 語、側ごとに主の最大の年の順）",
        fontsize=9,
        loc="left",
    )
    _style(ax)
    ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
    fig.text(
        0.01,
        0.01,
        f"観測は 2000 年から（それより前は見ていない）。出典: {SOURCE_TEXT}",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- printing ------------------------------------------------------------------------------------


def _p(p: tuple[int, int]) -> str:
    return f"{p[0]}–{p[1]}"


def _sum(series: Mapping[int, int], p: tuple[int, int]) -> int:
    return sum(series[y] for y in range(p[0], p[1] + 1))


def _share(k: int, n: int) -> str:
    return _f(k / n if n else math.nan)


def _clean(s: str) -> str:
    return " ".join(s.split()).replace("|", "｜")


def _peak_cell(pk: Peak, series: Mapping[int, int]) -> str:
    n = series[pk.max_year]
    notes = []
    if n < LOW_PEAK:
        notes.append("少")
    if pk.max_year == SPAN[0]:
        notes.append("左側の打ち切り")
    return f"{pk.max_year}" + (f"［{'・'.join(notes)}］" if notes else "")


def _mult_cell(m: float, base_count: int) -> str:
    if math.isnan(m):
        return f"–（基準期 {base_count} 冊）"
    return f"{m:.3f}" + ("［少］" if base_count < MIN_BASE_COUNT else "")


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    nd = dd / "staged" / "ndl"
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(nd / "title_hits.parquet")
    th2 = pl.read_parquet(nd / "stage2_title_hits.parquet")
    q2 = pl.read_parquet(nd / "stage2_queries.parquet")
    th4 = pl.read_parquet(nd / "stage4_title_hits.parquet")
    q4 = pl.read_parquet(nd / "stage4_queries.parquet")

    # ---- 照合
    s1 = book_series(panel)
    check_against_titles(panel, titles, s1)
    h2, a2 = stage2_series(panel, "hits"), stage2_series(panel, "api_hits")
    check_stage2(h2, a2, th2, q2)
    check_stage4(panel, th4, q4)
    cols = ["year", "bib_id", "title", "ndc2", "in_title", "counted"]
    sh4 = th4.filter((pl.col("corpus") == "books") & (pl.col("term") == SHARED_STAGE2))
    sh2 = th2.filter(pl.col("term") == SHARED_STAGE2)
    if sh4.select(cols).sort(cols).rows() != sh2.select(cols).sort(cols).rows():
        msg = "stage4 rows of 伝え方 differ from stage2_title_hits"
        raise ValueError(msg)

    total = s1.total
    ys = _ys()
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    hits: dict[str, dict[int, int]] = {}
    api: dict[str, dict[int, int]] = {}
    for t in ALL_TERMS:
        hits[t] = _series(b.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), t)
        api[t] = _series(b.filter((pl.col("metric") == "api_hits") & (pl.col("term") == t)), t)
    assert hits[TARGET] == s1.hits[TARGET]
    assert hits[SHARED_STAGE2] == h2[SHARED_STAGE2]

    tr_all = term_rows(th4.iter_rows(named=True))
    tr_books = [r for r in tr_all if r.corpus == "books"]
    tr_arts = [r for r in tr_all if r.corpus == "articles"]
    # 語の単位の行（主と同じ単位）。言語化は title_hits の図書の行
    unit: dict[str, list[dict[str, object]]] = defaultdict(list)
    for r in tr_books:
        unit[r.term].append(r.as_dict())
    keep = ["term", "year", "bib_id", "title", "ndc2", "in_title", "counted"]
    unit[TARGET] = list(
        titles.filter((pl.col("corpus") == "books") & (pl.col("term") == TARGET))
        .select(keep)
        .iter_rows(named=True)
    )
    for t in STAGE4_TERMS:
        by_year = Counter(int(str(r["year"])) for r in unit[t] if r["counted"])
        assert {y: by_year.get(y, 0) for y in ys} == hits[t], t

    print(
        "# R9 「速く・短く・分かりやすく」の語と、それに対抗する語"
        "（第 4 段、2026-12-20。仮説なし・判定なし）"
    )
    print(
        f"gengoka_trend_panel {panel.height} rows、stage4_title_hits {th4.height} rows、"
        f"stage4_queries {q4.height} rows、stage2_title_hits {th2.height} rows、"
        f"title_hits {titles.height} rows"
    )
    print(
        "照合: stage4_title_hits の (資料群, 表記, 年, 書誌) に重複なし。表記 × 年で行数・本題名に"
        "ある行・数えた行 = stage4_queries。語 × 年で mart の api_hits = 異なる書誌、hits = 数えた"
        "異なる書誌、図書の NDC 綱別の和 = hits（伝え方以外の 17 語の図書と 3 語の雑誌記事）。"
        "伝え方の stage4 の行は stage2_title_hits と同じ（年・書誌・本題名・NDC・判定）。"
        "言語化と分母は R1 と同じ照合。（すべて一致）"
    )
    print(
        "語: "
        + "、".join(f"{t}［{GROUP_NAME[GROUP_OF[t]]}］" for t in ALL_TERMS)
        + f"（{len(ALL_TERMS)} 語）"
    )
    tf = {y: float(v) for y, v in total.items()}
    print(
        f"図書の総数（分母）: 2005–2014 の平均 {period_mean(tf, BASE):,.1f}、"
        f"2023–2025 の平均 {period_mean(tf, RECENT):,.1f}"
    )
    qa = q4.group_by("corpus").agg(pl.len(), pl.col("api_hits").sum())
    for qrow in qa.sort("corpus").iter_rows(named=True):
        print(
            f"stage4_queries {qrow['corpus']}: {qrow['len']} 回、api_hits の和 {qrow['api_hits']:,}"
        )

    # ---- 題名の判定・重複
    print(
        "\n## 題名の判定と重複"
        "（図書、2000–2025 年。語の単位 = 同じ年の同じ書誌は表記をまたいで 1 回）"
    )
    _head(
        "語",
        "側",
        "表記ごとの行（stage4_title_hits）",
        "語の単位の行（= api_hits の 26 年計）",
        "うち数えた行（= hits の 26 年計、のべ）",
        "数えた異なる書誌",
        "2 つ以上の検索した年に出る書誌",
        "NDC 分類なしの数えた行",
    )
    for t in ALL_TERMS:
        u = unit[t]
        n_var = (
            th4.filter((pl.col("corpus") == "books") & (pl.col("term") == t)).height
            if t != TARGET
            else len(u)
        )
        print(
            f"| {t} | {GROUP_NAME[GROUP_OF[t]]} | {n_var:,} | {len(u):,} "
            f"| {sum(1 for r in u if r['counted']):,} | {distinct_counted(u):,} "
            f"| {multi_year_bibs(u):,} "
            f"| {sum(1 for r in u if r['counted'] and r['ndc2'] in (None, '')):,} |"
        )

    # ---- 表記の内訳
    print("\n## 表記の内訳（図書。のべ = 検索した年ごとの行）")
    _head(
        "語",
        "表記",
        "API が返した行",
        "本題名に表記がある行",
        "数えた行（のべ）",
        "数えた異なる書誌",
        "この表記だけで数えた (年, 書誌)",
    )
    for t in STAGE4_TERMS:
        sub = [r for r in tr_books if r.term == t]
        for v in STAGE4_VARIANTS[t]:
            vr = th4.filter(
                (pl.col("corpus") == "books") & (pl.col("term") == t) & (pl.col("variant") == v)
            )
            cnt = vr.filter(pl.col("counted"))
            only = sum(1 for r in sub if r.counted_variants == (v,))
            print(
                f"| {t} | {v} | {vr.height:,} | {int(vr['in_title'].sum()):,} | {cnt.height:,} "
                f"| {cnt['bib_id'].n_unique():,} | {only:,} |"
            )
    print("\n同じ年の同じ書誌が 2 つ以上の表記で数えられた数（図書、表記が 2 つ以上ある語）")
    _head("語", "2 つ以上の表記で数えた (年, 書誌)", "その異なる書誌", "表記の組")
    for t in STAGE4_TERMS:
        if len(STAGE4_VARIANTS[t]) < 2:
            continue
        multi = [r for r in tr_books if r.term == t and len(r.counted_variants) > 1]
        combos = Counter("+".join(r.counted_variants) for r in multi)
        print(
            f"| {t} | {len(multi)} | {len({r.bib_id for r in multi})} | "
            + (
                "、".join(
                    f"{k} {n}" for k, n in sorted(combos.items(), key=lambda kv: (-kv[1], kv[0]))
                )
                or "–"
            )
            + " |"
        )
    print("\n「1分で」「3分で」: 本題名に表記はあるが、前が数字で数えなかったもの（図書）")
    _head(
        "語", "数えなかった (年, 書誌)", "その異なる書誌", "表記ごとの行（本題名にあり・数えない）"
    )
    for t in DIGIT_TERMS:
        n_pair, n_bib = digit_excluded(tr_books, t)
        per_v = []
        for v in STAGE4_VARIANTS[t]:
            vr = th4.filter(
                (pl.col("corpus") == "books")
                & (pl.col("variant") == v)
                & pl.col("in_title")
                & ~pl.col("counted")
            )
            per_v.append(f"{v} {vr.height}")
        print(f"| {t} | {n_pair} | {n_bib} | {'、'.join(per_v)} |")
    assert all(v in STAGE4_NO_DIGIT_BEFORE for t in DIGIT_TERMS for v in STAGE4_VARIANTS[t])

    # ---- 年別
    groups = (
        ("言語化と伝える側の 8 語", (TARGET, *STAGE4_GROUPS["tsutaeru"])),
        ("対抗する側の 7 語と決めない 3 語", (*STAGE4_GROUPS["taikou"], *STAGE4_GROUPS["mitei"])),
    )
    for gname, gterms in groups:
        print(f"\n## 年別の冊数（hits / api_hits、図書）: {gname}")
        print("| 年 | " + " | ".join(gterms) + " | 図書の総数 |")
        print("|---|" + "---|" * (len(gterms) + 1))
        for y in ys:
            print(
                f"| {y} | "
                + " | ".join(f"{hits[t][y]} / {api[t][y]}" for t in gterms)
                + f" | {total[y]:,} |"
            )
        print(
            "| 計 | "
            + " | ".join(f"{sum(hits[t].values()):,} / {sum(api[t].values()):,}" for t in gterms)
            + " | – |"
        )
    rates = {t: per_100k(hits[t], total) for t in ALL_TERMS}
    for gname, gterms in groups:
        print(f"\n## 年別の比率（図書 10 万冊当たり）: {gname}")
        print("| 年 | " + " | ".join(gterms) + " |")
        print("|---|" + "---|" * len(gterms))
        for y in ys:
            print(f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in gterms) + " |")

    # ---- 語ごとの量
    peaks = {t: peak_ratio(rates[t]) for t in ALL_TERMS}
    peaks24 = {
        t: peak_ratio(rates[t], recent=RECENT_2024, span=(SPAN[0], END_2024)) for t in ALL_TERMS
    }
    mult = {t: period_ratio(rates[t], RECENT, BASE) for t in ALL_TERMS}
    mult24 = {t: period_ratio(rates[t], RECENT_2024, BASE) for t in ALL_TERMS}
    base_n = {t: _sum(hits[t], BASE) for t in ALL_TERMS}

    print("\n## 語ごとの量（主: 2025 年まで。2025 年は暫定）")
    print(
        f"（［少］= 最大の年の冊数が {LOW_PEAK} 未満、"
        f"倍率の［少］= 基準期の冊数が {MIN_BASE_COUNT} 未満、"
        "［左側の打ち切り］= 最大の年が 2000 年）"
    )
    _head(
        "語",
        "側",
        "26 年計の冊数（のべ）",
        "数えた異なる書誌",
        "基準期の冊数",
        "2023–2025 の冊数",
        "最大の年",
        "最大の年の比率（冊数）",
        "基準期の平均比率",
        "2023–2025 の平均比率",
        "頂点比",
        "倍率（2023–2025 ÷ 基準期）",
    )
    for t in ALL_TERMS:
        pk = peaks[t]
        print(
            f"| {t} | {GROUP_NAME[GROUP_OF[t]]} | {sum(hits[t].values()):,} "
            f"| {distinct_counted(unit[t]):,} "
            f"| {base_n[t]:,} | {_sum(hits[t], RECENT):,} | {_peak_cell(pk, hits[t])} "
            f"| {pk.max_rate:.3f}（{hits[t][pk.max_year]}） | {period_mean(rates[t], BASE):.3f} "
            f"| {pk.recent_mean:.3f} | {_f(pk.ratio)} | {_mult_cell(mult[t], base_n[t])} |"
        )
    print("\n## 語ごとの量（2024 年までの版: 直近 2023–2024、最大は 2000–2024 から）")
    _head("語", "最大の年", "最大の年の比率（冊数）", "2023–2024 の平均比率", "頂点比", "倍率")
    for t in ALL_TERMS:
        pk = peaks24[t]
        print(
            f"| {t} | {_peak_cell(pk, hits[t])} | {pk.max_rate:.3f}（{hits[t][pk.max_year]}） "
            f"| {pk.recent_mean:.3f} | {_f(pk.ratio)} | {_mult_cell(mult24[t], base_n[t])} |"
        )
    print("\n参考: 比率が最大の年の比率に対して 0.9 以上の年（語ごと）")
    for t in ALL_TERMS:
        print(f"- {t}: " + "、".join(str(y) for y in near_peak_years(rates[t], peaks[t])))

    # ---- 初出の版
    print("\n## 異なる書誌を最初の検索した年に 1 回だけ数えた版（初出の版。分母は同じ図書の総数）")
    _head(
        "語",
        "主の 26 年計（のべ）",
        "初出の版の 26 年計（= 異なる書誌）",
        "最大の年（主 → 初出）",
        "最大の年の冊数（主 → 初出）",
        "2024 年までの最大の年（主 → 初出）",
        "頂点比（主 → 初出）",
        "倍率（主 → 初出）",
        "倍率、2024 年まで（主 → 初出）",
        "数え方で変わった点（方法の 4）",
    )
    firsts: dict[str, dict[int, int]] = {}
    peaks_first: dict[str, Peak] = {}
    shifted: dict[str, list[str]] = {}
    for t in ALL_TERMS:
        fc = first_year_counts(unit[t], ys)
        firsts[t] = fc
        fr = per_100k(fc, total)
        pf = peak_ratio(fr)
        pf24 = peak_ratio(fr, recent=RECENT_2024, span=(SPAN[0], END_2024))
        peaks_first[t] = pf
        mf, mf24 = period_ratio(fr, RECENT, BASE), period_ratio(fr, RECENT_2024, BASE)
        why = count_shift(peaks[t], pf, peaks24[t], pf24, mult[t], mf)
        shifted[t] = why
        print(
            f"| {t} | {sum(hits[t].values()):,} | {sum(fc.values()):,} "
            f"| {peaks[t].max_year} → {pf.max_year} "
            f"| {hits[t][peaks[t].max_year]} → {fc[pf.max_year]} "
            f"| {peaks24[t].max_year} → {pf24.max_year} "
            f"| {_f(peaks[t].ratio)} → {_f(pf.ratio)} | {_f(mult[t])} → {_f(mf)} "
            f"| {_f(mult24[t])} → {_f(mf24)} | {'、'.join(why) or '変わらない'} |"
        )
    moved = [t for t in ALL_TERMS if shifted[t]]
    print("\n数え方で変わった語: " + ("、".join(moved) or "なし"))
    if moved:
        print("\n変わった語の年別の冊数（主 / 初出）")
        print("| 年 | " + " | ".join(moved) + " |")
        print("|---|" + "---|" * len(moved))
        for y in ys:
            print(f"| {y} | " + " | ".join(f"{hits[t][y]} / {firsts[t][y]}" for t in moved) + " |")

    # ---- 離陸年
    print("\n## R1 の離陸年の定義を機械的に当てた年（値だけ）")
    _head(
        "語",
        "基準期の冊数",
        "設計書の規則どおり（使った定義）",
        "比率 3 倍を当てた版",
        "年 5 件を当てた版",
        "設計書の規則どおり、2024 年まで",
    )
    tvs = {}
    for t in ALL_TERMS:
        tv = takeoff_versions(hits[t], total)
        tvs[t] = tv
        tv24 = takeoff_versions(hits[t], total, end=END_2024)
        rule = "比率 3 倍" if tv.auto.rule == "ratio" else "年 5 件"
        print(
            f"| {t} | {tv.auto.base_count} | {_tk(tv.auto)}（{rule}） | {_tk(tv.ratio)} "
            f"| {_tk(tv.count)} | {_tk(tv24.auto)} |"
        )
    print("（「なし」= その定義で、以後のすべての年が閾値以上になる年が無い）")

    # ---- NDC
    print("\n## NDC 2 桁の内訳（数えた行、のべ。分類のある行の上位 3 綱と割合）")
    _head(
        "語",
        f"全期間 {_p(SPAN)}",
        "分類なし（全期間、割合）",
        f"{_p(RECENT)}",
        f"分類なし（{_p(RECENT)}、割合）",
    )
    for t in ALL_TERMS:
        ca = ndc_counts(unit[t], t, SPAN)
        cr = ndc_counts(unit[t], t, RECENT)
        na, nr = sum(ca.values()), sum(cr.values())
        print(
            f"| {t} | {_ndc_cell(ca, 3)} | {ca.get('none', 0)}（{_share(ca.get('none', 0), na)}） "
            f"| {_ndc_cell(cr, 3)} | {cr.get('none', 0)}（{_share(cr.get('none', 0), nr)}） |"
        )
    print("\n分類なしの数えた行の割合（期間別）")
    periods = ((2000, 2004), BASE, (2015, 2022), RECENT)
    _head("語", *[_p(p) for p in periods])
    for t in ALL_TERMS:
        cells = []
        for p in periods:
            c = ndc_counts(unit[t], t, p)
            n = sum(c.values())
            cells.append(f"{c.get('none', 0)} / {n}")
        print(f"| {t} | " + " | ".join(cells) + " |")

    # ---- 既知の混ざり
    print("\n## 既知の混ざりの材料（除外しない。方法の 8）")
    print(TITLE_NOTE)
    for t in MIX_TERMS:
        print(f"\n### {t}")
        for p in (SPAN, RECENT):
            c = ndc_counts(unit[t], t, p)
            print(f"- {_p(p)}: 上位 5 綱 {_ndc_cell(c, 5)}、分類なし {c.get('none', 0)}")
            for name, cls in MIX_CLASSES.get(t, ()):
                k, n = class_share(c, cls)
                print(f"  - {name}: {k} / {n}（{_f(k / n if n else math.nan)}）")
        for mk_term, markers in TITLE_MARKERS.items():
            if mk_term != t:
                continue
            sel = [
                r for r in unit[t] if r["counted"] and any(m in str(r["title"]) for m in markers)
            ]
            print(
                f"- 本題名に {'・'.join(markers)} を含む数えた行 {len(sel)}（異なる書誌 "
                f"{len({r['bib_id'] for r in sel})}）、年別 "
                + (
                    "、".join(
                        f"{y} {n}"
                        for y, n in sorted(Counter(int(str(r["year"])) for r in sel).items())
                    )
                    or "なし"
                )
            )
        tr_t = [r for r in tr_books if r.term == t]
        print(f"- 題名の例（全期間、sha256 の順に {N_EXAMPLES_MIX} 件。検索した年・NDC・本題名）")
        for r in examples(tr_t, t, N_EXAMPLES_MIX):
            print(f"  - {r.year}・{r.ndc2 or '分類なし'}・{_clean(r.title)}")
        print(f"- 題名の例（{_p(RECENT)}、{N_EXAMPLES_MIX_RECENT} 件）")
        for r in examples(tr_t, t, N_EXAMPLES_MIX_RECENT, RECENT):
            print(f"  - {r.year}・{r.ndc2 or '分類なし'}・{_clean(r.title)}")
    t = SHARED_STAGE2
    markers = TITLE_MARKERS[t]
    sel = [r for r in unit[t] if r["counted"] and any(m in str(r["title"]) for m in markers)]
    print(
        f"\n「{t}」の本題名に {'・'.join(markers)} を含む数えた行 {len(sel)}（異なる書誌 "
        f"{len({r['bib_id'] for r in sel})}）、年別 "
        + (
            "、".join(
                f"{y} {n}" for y, n in sorted(Counter(int(str(r["year"])) for r in sel).items())
            )
            or "なし"
        )
    )

    print(
        f"\n## 題名の例（ほかの語。全期間、sha256 の順に {N_EXAMPLES} 件。検索した年・NDC・本題名）"
    )
    print(TITLE_NOTE)
    for t in STAGE4_TERMS:
        if t in MIX_TERMS:
            continue
        print(f"\n### {t}")
        for r in examples([r for r in tr_books if r.term == t], t, N_EXAMPLES):
            print(f"- {r.year}・{r.ndc2 or '分類なし'}・{_clean(r.title)}")

    # ---- 雑誌記事
    print("\n## 雑誌記事（3 語）")
    a = panel.filter(
        (pl.col("corpus") == "articles") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    atot = _series(a.filter((pl.col("metric") == "total") & (pl.col("term") == "")), "a total")
    ah = {
        t: _series(a.filter((pl.col("metric") == "hits") & (pl.col("term") == t)), t)
        for t in STAGE4_ARTICLE_TERMS
    }
    aa = {
        t: _series(a.filter((pl.col("metric") == "api_hits") & (pl.col("term") == t)), t)
        for t in STAGE4_ARTICLE_TERMS
    }
    ar = {t: per_100k(ah[t], atot) for t in STAGE4_ARTICLE_TERMS}
    print(
        "| 年 | "
        + " | ".join(f"{t}（件数 / api_hits / 10 万件当たり）" for t in STAGE4_ARTICLE_TERMS)
        + " | 雑誌記事の総数 |"
    )
    print("|---|" + "---|" * (len(STAGE4_ARTICLE_TERMS) + 1))
    for y in ys:
        print(
            f"| {y} | "
            + " | ".join(f"{ah[t][y]} / {aa[t][y]} / {ar[t][y]:.3f}" for t in STAGE4_ARTICLE_TERMS)
            + f" | {atot[y]:,} |"
        )
    print(
        "| 計 | "
        + " | ".join(
            f"{sum(ah[t].values())} / {sum(aa[t].values())} / –" for t in STAGE4_ARTICLE_TERMS
        )
        + " | – |"
    )
    for t in STAGE4_ARTICLE_TERMS:
        u = [r.as_dict() for r in tr_arts if r.term == t]
        print(
            f"- {t}: 数えた異なる記事 {distinct_counted(u)}、最初に 1 件以上の年 "
            f"{first_year_with(ah[t]) or 'なし'}、2023–2025 の件数 {_sum(ah[t], RECENT)}"
        )
        if len(STAGE4_VARIANTS[t]) > 1:
            parts = []
            for v in STAGE4_VARIANTS[t]:
                vr = th4.filter((pl.col("corpus") == "articles") & (pl.col("variant") == v))
                parts.append(f"{v} 行 {vr.height}・数えた {int(vr['counted'].sum())}")
            print("  - 表記: " + "、".join(parts))
    print(f"- 雑誌記事の題名の例（各語、sha256 の順に {N_EXAMPLES} 件）")
    print(f"  {TITLE_NOTE}")
    for t in STAGE4_ARTICLE_TERMS:
        for r in examples([r for r in tr_arts if r.term == t], t, N_EXAMPLES):
            print(f"  - {t}・{r.year}・{_clean(r.title)}")

    # ---- 設計者の予想との照合
    print("\n## 設計者の予想との照合（判定ではない。方法の 11）")
    print(f"\n### (a) 伝える側の 8 語: 最大の年が {PRED_SETTLED_BY} 年以前か")
    _head(
        "語",
        "最大の年（主）",
        "照合（主）",
        "最大の年（2024 年まで）",
        "照合（2024 年まで）",
        "最大の年（初出）",
        "照合（初出）",
        "倍率（主）",
        "2023–2025 の冊数",
    )
    for t in STAGE4_GROUPS["tsutaeru"]:
        print(
            f"| {t} | {peaks[t].max_year} | {pred_settled(peaks[t].max_year)} "
            f"| {peaks24[t].max_year} | {pred_settled(peaks24[t].max_year)} "
            f"| {peaks_first[t].max_year} | {pred_settled(peaks_first[t].max_year)} "
            f"| {_mult_cell(mult[t], base_n[t])} | {_sum(hits[t], RECENT)} |"
        )
    print(f"\n### (b) 3 語: 最初に 1 件以上の年が {PRED_APPEAR_SINCE} 年以降か")
    _head("語", "資料群", "最初の年", "照合", f"{PRED_APPEAR_SINCE - 1} 年以前の件数", "26 年計")
    for t in STAGE4_ARTICLE_TERMS:
        for name, ser in (("図書", hits[t]), ("雑誌記事", ah[t])):
            fy = first_year_with(ser)
            before = sum(v for y, v in ser.items() if y < PRED_APPEAR_SINCE)
            print(
                f"| {t} | {name} | {fy or 'なし'} | {pred_appears(fy)} | {before} "
                f"| {sum(ser.values())} |"
            )
    print(f"\n### (c) 「問い」「余白」: 離陸年（設計書の規則どおり）が {_p(PRED_RISE_WINDOW)} 年か")
    _head(
        "語",
        "離陸年（使った定義）",
        "照合",
        "比率 3 倍の版",
        "年 5 件の版",
        f"{_p(RISE_AFTER)} 平均 ÷ {_p(RISE_BEFORE)} 平均",
        f"{_p(RISE_BEFORE)} の冊数",
        f"{_p(RISE_AFTER)} の冊数",
    )
    for t in ("問い", "余白"):
        tv = tvs[t]
        rule = "比率 3 倍" if tv.auto.rule == "ratio" else "年 5 件"
        print(
            f"| {t} | {_tk(tv.auto)}（{rule}） | {pred_rises(tv.auto.year)} | {_tk(tv.ratio)} "
            f"| {_tk(tv.count)} | {_f(period_ratio(rates[t], RISE_AFTER, RISE_BEFORE))} "
            f"| {_sum(hits[t], RISE_BEFORE)} | {_sum(hits[t], RISE_AFTER)} |"
        )

    # ---- 値を見た後に足した（探索的）
    print("\n## 値を見た後に足した（探索的。除外しない。方法の 15〜18）")
    print("\n### 「タイパ」「ネガティブ・ケイパビリティ」の 2022 年までの数えた題名（全部）")
    print(TITLE_NOTE)
    for t in ("タイパ", "ネガティブ・ケイパビリティ"):
        for name, src in (("図書", tr_books), ("雑誌記事", tr_arts)):
            early = sorted(
                (x for x in src if x.term == t and x.counted and x.year <= 2022),
                key=lambda x: (x.year, x.bib_id),
            )
            print(f"- {t}・{name}（{len(early)} 件）")
            for e in early:
                print(f"  - {e.year}・{'／'.join(e.counted_variants)}・{_clean(e.title)}")
    pdefs = ((2000, 2004), BASE, (2015, 2022), RECENT, SPAN)
    subsets: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        ("問い", "問い直・問いなお", ("問い直", "問いなお")),
        ("問い", "問い合わせ", ("問い合わせ",)),
        ("問い", "問いかけ・問い掛け", ("問いかけ", "問い掛け")),
        (
            "要約",
            "報告書・レポート・要約版・要約書・評価書",
            ("報告書", "レポート", "要約版", "要約書", "評価書"),
        ),
        ("要約", "要約力・要約術", ("要約力", "要約術")),
    )
    print("\n### 本題名に特定の文字列を含む数えた行（のべ、期間別）")
    _head("語", "文字列", *[_p(p) for p in pdefs])
    for t, name, subs in subsets:
        print(
            f"| {t} | {name} | "
            + " | ".join(str(titles_with_any(unit[t], subs, p)) for p in pdefs)
            + " |"
        )
    all_q = tuple(s for t, _, subs in subsets if t == "問い" for s in subs)
    print(
        "| 問い | 上の 3 つのどれも含まない | "
        + " | ".join(
            str(_sum(hits["問い"], p) - titles_with_any(unit["問い"], all_q, p)) for p in pdefs
        )
        + " |"
    )
    print(
        "| 問い | 数えた行の全体 | " + " | ".join(str(_sum(hits["問い"], p)) for p in pdefs) + " |"
    )
    print(
        "| 要約 | 数えた行の全体 | " + " | ".join(str(_sum(hits["要約"], p)) for p in pdefs) + " |"
    )
    print("\n### 「わからない」: 分類のある行に占める 72（絵画・書・書道）と 90〜99（文学）")
    _head("期間", "72", "90〜99", "分類のある行")
    lit = frozenset(f"{i}" for i in range(90, 100))
    for p in pdefs:
        c = ndc_counts(unit["わからない"], "わからない", p)
        k72, n = class_share(c, frozenset({"72"}))
        k9, _ = class_share(c, lit)
        print(
            f"| {_p(p)} | {k72}（{_f(k72 / n if n else math.nan)}） "
            f"| {k9}（{_f(k9 / n if n else math.nan)}） | {n} |"
        )

    # ---- 語の重なり
    print("\n## 語の重なり（図書、同じ検索した年）")
    d4 = [r.as_dict() for r in tr_books]
    _, distinct = multi_term_bibs(d4)
    print(f"第 4 段の 18 語のうち 2 語以上で数えた書誌: 異なる書誌 {distinct}")
    combo: dict[tuple[int, str], set[str]] = defaultdict(set)
    for r in tr_books:
        if r.counted:
            combo[(r.year, r.bib_id)].add(r.term)
    cc = Counter("+".join(sorted(s)) for s in combo.values() if len(s) > 1)
    print(
        "語の組（(年, 書誌) の数、上位 15）: "
        + "、".join(f"{k} {n}" for k, n in sorted(cc.items(), key=lambda kv: (-kv[1], kv[0]))[:15])
    )
    cg = {(int(str(r["year"])), str(r["bib_id"])) for r in unit[TARGET] if r["counted"]}
    with_g = Counter(r.term for r in tr_books if r.counted and (r.year, r.bib_id) in cg)
    print(
        "「言語化」と同じ年に数えた書誌（語ごと、(年, 書誌) の数）: "
        + ("、".join(f"{t} {with_g[t]}" for t in STAGE4_TERMS if with_g[t]) or "なし")
    )

    # ---- 図
    fig_dir: Path = args.fig_dir
    fig_group(
        (TARGET, *STAGE4_GROUPS["tsutaeru"]),
        rates,
        hits,
        peaks,
        "題名に語を含む図書の比率（図書 10 万冊当たり、2000–2025 年）: 言語化と伝える側の 8 語",
        fig_dir / "r9_rates_tsutaeru.png",
    )
    fig_group(
        (TARGET, *STAGE4_GROUPS["taikou"], *STAGE4_GROUPS["mitei"]),
        rates,
        hits,
        peaks,
        "題名に語を含む図書の比率（図書 10 万冊当たり、2000–2025 年）: "
        "言語化と対抗する側の 7 語・決めない 3 語",
        fig_dir / "r9_rates_taikou_mitei.png",
        ncol=4,
    )
    order = heat_order(peaks)
    fig_heatmap(order, rates, hits, peaks, fig_dir / "r9_relative_heatmap.png")
    fig_peak_years(order, peaks, peaks24, peaks_first, hits, fig_dir / "r9_peak_years.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r9_*.png"))))


if __name__ == "__main__":
    main()
