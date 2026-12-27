"""R6: 看板の語の入れ替わり（第 2 段 B2）。記述のみ。

事前登録: design/themes/gengoka-trend.md「第 2 段: 背景の仮説」
  （2026-12-14。第 1 段の結果を見た後の事後追加）。
  語     図書の題名の「語彙力」「伝え方」「話し方」「文章術」（R1 と同じ数え方・同じ分母）。
         語は増やさない。
  比率   hits ÷ 図書の年別総数 × 10 万（R1 と同じ）。
  (a)    「語彙力」の頂点比（H5 と同じ: 2023〜2025 年の平均比率 ÷ 2000〜2025 年で最大の年の
         比率）と最大の年。
         最大の年が 2016〜2020 年で頂点比 <= 0.6 → 整合。頂点比 >= 0.8 → 不支持。
         間、または最大の年が範囲の外 → 部分的。
  (b)    4 語の比率の合計の 2023〜2025 年の平均 ÷ 2017〜2019 年の平均。
         < 1.2 整合、>= 1.5 不支持、間は部分的。同じ図書が複数の語で数えられても取り除かない。
  全体   (a)(b) がともに整合 → 整合。どちらかが不支持 → 不支持。ほかは部分的。
  併記   「言語化」を加えた 5 語の年別の比率の表。2024 年までの版。
         出版年で 1 回だけ数える版（探索的）。

設計書に定めが無く、分析者が値を見る前に決めたこと（2026-12-15 01:25 JST。report に書く）:
  - 頂点比 >= 0.8 は最大の年によらず不支持。最大の年が範囲の外で頂点比 <= 0.6 は部分的。
  - 最大の年が並べば早い年（R1 の peak_ratio のまま）。
  - (b) の期間平均は年の値の単純平均（R1・R3 と同じ）。
  - 全体: (a)(b) のどちらかが判定不能で不支持が無ければ判定不能。
  - 2024 年までの版: (a) は直近 2023〜2024、最大を探す範囲 2000〜2024（R1 の H5 と同じ）。
    (b) は 2023〜2024 の平均 ÷ 2017〜2019 の平均。
  - 出版年で 1 回の版は R1 の issued_counts を語ごとに当てる（分母は同じ総数）。
  - 比較の前に小数 9 桁で丸める。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と、data/staged/ndl/ の
title_hits.parquet、stage2_title_hits.parquet、stage2_queries.parquet のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261215_r6_labels \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    INK,
    MUTED,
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
    issued_counts,
    peak_ratio,
    per_100k,
)
from theme_gengoka_trend.ndl import STAGE2_TERMS
from theme_gengoka_trend.terms import TARGET

STAGE2_TERMS_ORDER: tuple[str, ...] = STAGE2_TERMS
PEAK_WINDOW = (2016, 2020)
REF = (2017, 2019)
RECENT = (2023, 2025)
RECENT_2024 = (2023, 2024)

_DIGITS = 9


def judge_b2a(p: Peak, window: tuple[int, int] = PEAK_WINDOW) -> str:
    if math.isnan(p.ratio):
        return "判定不能"
    r = round(p.ratio, _DIGITS)
    if r >= 0.8:
        return "不支持"
    if r <= 0.6 and window[0] <= p.max_year <= window[1]:
        return "整合"
    return "部分的"


def judge_b2b(r: float) -> str:
    if math.isnan(r):
        return "判定不能"
    x = round(r, _DIGITS)
    if x < 1.2:
        return "整合"
    if x >= 1.5:
        return "不支持"
    return "部分的"


def judge_b2(a: str, b: str) -> str:
    if "不支持" in (a, b):
        return "不支持"
    if "判定不能" in (a, b):
        return "判定不能"
    if a == b == "整合":
        return "整合"
    return "部分的"


def sum_rates(rates: Mapping[str, Mapping[int, float]]) -> dict[int, float]:
    """語ごとの比率を年ごとに足す。語によって年が違えば止まる。"""
    years = {tuple(sorted(r)) for r in rates.values()}
    if len(years) != 1:
        msg = "terms cover different years"
        raise ValueError(msg)
    return {y: sum(r[y] for r in rates.values()) for y in next(iter(years))}


def period_ratio(
    series: Mapping[int, float], recent: tuple[int, int], ref: tuple[int, int]
) -> float:
    """recent の単純平均 ÷ ref の単純平均。ref の平均が 0 なら nan。年の欠けで止まる。"""

    def mean(p: tuple[int, int]) -> float:
        ys = range(p[0], p[1] + 1)
        miss = [y for y in ys if y not in series]
        if miss:
            msg = f"series lacks years {miss}"
            raise ValueError(msg)
        return sum(series[y] for y in ys) / len(ys)

    r, b = mean(recent), mean(ref)
    return r / b if round(b, _DIGITS) > 0 else math.nan


def summed_ratio(
    rates: Mapping[str, Mapping[int, float]], recent: tuple[int, int], ref: tuple[int, int]
) -> tuple[float, float, float]:
    """語の比率の年別の合計について (ref の平均, recent の平均, recent ÷ ref)。"""
    total = sum_rates(rates)

    def mean(per: tuple[int, int]) -> float:
        return sum(total[y] for y in range(per[0], per[1] + 1)) / (per[1] - per[0] + 1)

    return mean(ref), mean(recent), period_ratio(total, recent, ref)


def multi_term_bibs(rows: Iterable[Mapping[str, object]]) -> tuple[dict[int, int], int]:
    """数えた行のうち、同じ検索した年に 2 語以上で数えた書誌の数（年別）と、異なる書誌の数。"""
    terms: dict[tuple[int, str], set[str]] = defaultdict(set)
    for r in rows:
        if r["counted"]:
            terms[(int(str(r["year"])), str(r["bib_id"]))].add(str(r["term"]))
    by_year: dict[int, int] = defaultdict(int)
    bibs: set[str] = set()
    for (y, b), ts in terms.items():
        if len(ts) > 1:
            by_year[y] += 1
            bibs.add(b)
    return dict(sorted(by_year.items())), len(bibs)


# ---- data ----------------------------------------------------------------------------------------

END_2024 = 2024
SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13・2026-12-15 取得）"
    "を加工して作成"
)
ALL5: tuple[str, ...] = (TARGET, *STAGE2_TERMS_ORDER)


def stage2_series(panel: pl.DataFrame, metric: str) -> dict[str, dict[int, int]]:
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )
    return {
        t: _series(b.filter((pl.col("metric") == metric) & (pl.col("term") == t)), f"{metric} {t}")
        for t in STAGE2_TERMS_ORDER
    }


def check_stage2(
    hits: Mapping[str, Mapping[int, int]],
    api: Mapping[str, Mapping[int, int]],
    th: pl.DataFrame,
    q: pl.DataFrame,
) -> None:
    """照合: mart の hits = stage2_title_hits の counted の行数。

    api_hits = stage2_title_hits の行数 = stage2_queries の api_hits。
    """
    for t in STAGE2_TERMS_ORDER:
        sub = th.filter(pl.col("term") == t)
        rows = Counter(int(y) for y in sub["year"].to_list())
        cnt = Counter(int(y) for y in sub.filter(pl.col("counted"))["year"].to_list())
        qq = {
            int(r["year"]): int(r["api_hits"])
            for r in q.filter(pl.col("term") == t).iter_rows(named=True)
        }
        for y in range(SPAN[0], SPAN[1] + 1):
            if not (api[t][y] == rows.get(y, 0) == qq.get(y, -1)):
                msg = f"{t} {y}: api_hits {api[t][y]} / rows {rows.get(y, 0)} / queries {qq.get(y)}"
                raise ValueError(msg)
            if hits[t][y] != cnt.get(y, 0):
                msg = f"{t} {y}: hits {hits[t][y]} != counted rows {cnt.get(y, 0)}"
                raise ValueError(msg)


def fig_rates(
    rates: Mapping[str, Mapping[int, float]], total4: Mapping[int, float], path: Path
) -> None:
    plt = _plt()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 7.0), sharex=True)
    ys = list(range(SPAN[0], SPAN[1] + 1))

    def line(ax: Any, vals: list[float], color: str, label: str, lw: float = 1.6) -> None:
        ax.plot(
            ys[:-1], vals[:-1], color=color, linewidth=lw, marker="o", markersize=2.5, label=label
        )
        ax.plot(ys[-2:], vals[-2:], color=color, linewidth=lw * 0.6, linestyle=":")
        ax.plot([ys[-1]], [vals[-1]], marker="o", markersize=3.5, mfc="white", mec=color, ls="")

    for ax in (ax1, ax2):
        ax.axvspan(REF[0] - 0.5, REF[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
    for i, t in enumerate(ALL5):
        line(ax1, [rates[t][y] for y in ys], SERIES[i], t, 2.4 if t == TARGET else 1.5)
    ax1.set_ylabel("図書 10 万冊当たりの冊数", fontsize=8, color=INK)
    ax1.set_ylim(bottom=0)
    ax1.legend(fontsize=7.5, frameon=False, loc="upper left")
    ax1.set_title("題名に語を含む図書の比率（5 語、語ごと）", fontsize=9, color=INK, loc="left")
    _style(ax1)
    line(ax2, [total4[y] for y in ys], INK, "4 語の比率の合計（同じ図書を語ごとに数える）")
    line(ax2, [rates[TARGET][y] for y in ys], SERIES[0], TARGET, 2.0)
    ax2.set_ylabel("図書 10 万冊当たりの冊数", fontsize=8, color=INK)
    ax2.set_ylim(bottom=0)
    ax2.legend(fontsize=7.5, frameon=False, loc="upper left")
    ax2.set_title(
        "4 語（語彙力・伝え方・話し方・文章術）の比率の合計と「言語化」", fontsize=9, loc="left"
    )
    _style(ax2)
    ax2.set_xlabel(
        "出版年（n = 26 年。灰色の帯 = 2017–2019、橙の帯 = 2023–2025、"
        "白抜き・点線 = 2025 年は暫定）",
        fontsize=7.5,
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _f(x: float, d: int = 3) -> str:
    return "–" if math.isnan(x) else f"{x:.{d}f}"


def issued_counts_known(
    rows: Iterable[Mapping[str, object]], years: Iterable[int]
) -> tuple[dict[int, int], int]:
    """探索的: R1 の issued_counts を、出版年（issued の先頭 4 文字）が数字の数えた行だけに当てる。

    返り値の 2 つ目は、数えた行のうち出版年が読めず除いた行の数。
    """
    kept: list[Mapping[str, object]] = []
    skipped = 0
    for r in rows:
        if not r["counted"]:
            continue
        if str(r["issued"] or "")[:4].isdigit():
            kept.append(r)
        else:
            skipped += 1
    return issued_counts(kept, years), skipped


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(dd / "staged" / "ndl" / "title_hits.parquet")
    th = pl.read_parquet(dd / "staged" / "ndl" / "stage2_title_hits.parquet")
    q = pl.read_parquet(dd / "staged" / "ndl" / "stage2_queries.parquet")
    s1 = book_series(panel)
    check_against_titles(panel, titles, s1)
    hits = stage2_series(panel, "hits")
    api = stage2_series(panel, "api_hits")
    check_stage2(hits, api, th, q)
    hits[TARGET] = s1.hits[TARGET]
    api[TARGET] = s1.api_hits[TARGET]
    total = s1.total
    ys = list(range(SPAN[0], SPAN[1] + 1))
    rates = {t: per_100k(hits[t], total) for t in ALL5}
    four = {t: rates[t] for t in STAGE2_TERMS_ORDER}
    total4 = sum_rates(four)

    print("# R6 看板の語の入れ替わり（B2、2026-12-15）")
    print(
        f"gengoka_trend_panel {panel.height} rows、stage2_title_hits {th.height} rows、"
        f"stage2_queries {q.height} rows、title_hits {titles.height} rows"
    )
    print(
        "照合: 4 語 × 26 年で mart の hits = stage2_title_hits の counted の行数、"
        "api_hits = stage2_title_hits の行数 = stage2_queries の api_hits（すべて一致）。"
        "「言語化」と分母は R1 と同じ照合"
    )
    print(
        "4 語の segment: "
        f"{sorted(panel.filter(pl.col('term').is_in(list(STAGE2_TERMS_ORDER)))['segment'].unique().to_list())}"
    )

    print("\n## 題名の判定（図書、2000–2025 年ののべ行数）")
    _head(
        "語",
        "API が返した行",
        "本題名に文字列なし",
        "数えた（本題名にあり）",
        "数えた図書の言語（jpn 以外）",
    )
    for t in STAGE2_TERMS_ORDER:
        sub = th.filter(pl.col("term") == t)
        n_c = int(sub["counted"].sum())
        lang = Counter(sub.filter(pl.col("counted"))["language"].to_list())
        other = {k or "（空欄）": v for k, v in sorted(lang.items()) if k != "jpn"}
        print(f"| {t} | {sub.height} | {sub.height - n_c} | {n_c} | {other or 'なし'} |")

    print("\n## 4 語の年別の件数（hits / api_hits）")
    print("| 年 | " + " | ".join(STAGE2_TERMS_ORDER) + " | 4 語の hits の和 | 図書の総数 |")
    print("|---|" + "---|" * (len(STAGE2_TERMS_ORDER) + 2))
    for y in ys:
        print(
            f"| {y} | "
            + " | ".join(f"{hits[t][y]} / {api[t][y]}" for t in STAGE2_TERMS_ORDER)
            + f" | {sum(hits[t][y] for t in STAGE2_TERMS_ORDER)} | {total[y]:,} |"
        )
    print(
        "| 計 | "
        + " | ".join(
            f"{sum(hits[t].values())} / {sum(api[t].values())}" for t in STAGE2_TERMS_ORDER
        )
        + f" | {sum(sum(hits[t].values()) for t in STAGE2_TERMS_ORDER)} | – |"
    )

    print("\n## 5 語の年別の比率（図書 10 万冊当たり）と 4 語の合計")
    print("| 年 | " + " | ".join(ALL5) + " | 4 語の合計 |")
    print("|---|" + "---|" * (len(ALL5) + 1))
    for y in ys:
        print(
            f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in ALL5) + f" | {total4[y]:.3f} |"
        )

    print("\n## 同じ図書が複数の行にある件（数えた行）")
    by_year, distinct = multi_term_bibs(th.iter_rows(named=True))
    print(
        f"4 語のうち 2 語以上で数えた図書（同じ検索した年）: 異なる書誌 {distinct}、"
        "年別 " + ("、".join(f"{y} {n}" for y, n in by_year.items()) or "なし")
    )
    print("期間別（その年の 4 語の hits の和のうち、2 語目以降として重ねて数えた分）:")
    for name, p in (("2017–2019", REF), ("2023–2025", RECENT), ("2023–2024", RECENT_2024)):
        extra = 0
        for y in range(p[0], p[1] + 1):
            sub = th.filter((pl.col("year") == y) & pl.col("counted"))
            extra += sub.height - sub["bib_id"].n_unique()
        hsum = sum(hits[t][y] for t in STAGE2_TERMS_ORDER for y in range(p[0], p[1] + 1))
        print(f"- {name}: 4 語の hits の和 {hsum}、うち重ねて数えた分 {extra}")
    c4 = set(th.filter(pl.col("counted"))["bib_id"].to_list())
    cg = set(
        titles.filter(
            (pl.col("corpus") == "books") & (pl.col("term") == TARGET) & pl.col("counted")
        )["bib_id"].to_list()
    )
    print(f"「言語化」と 4 語のどれかの両方で数えた図書（異なる書誌）: {len(c4 & cg)}")
    for t in STAGE2_TERMS_ORDER:
        sub = th.filter((pl.col("term") == t) & pl.col("counted")).with_columns(
            pl.col("issued").str.slice(0, 4).cast(pl.Int64, strict=False).alias("iy")
        )
        multi = sub.group_by("bib_id").len().filter(pl.col("len") > 1).height
        neq = sub.filter(pl.col("iy") != pl.col("year")).height
        blank = sub.filter(pl.col("iy").is_null()).height
        print(
            f"- {t}: 数えた行 {sub.height}、異なる書誌 {sub['bib_id'].n_unique()}、"
            f"2 つ以上の年に出る書誌 {multi}、検索した年 ≠ 出版年の行 {neq}、"
            f"出版年（issued）が空の行 {blank}"
        )

    print("\n## B2 (a)「語彙力」の頂点比と最大の年")
    pa = peak_ratio(rates["語彙力"])
    pa24 = peak_ratio(rates["語彙力"], recent=RECENT_2024, span=(SPAN[0], END_2024))
    _head("版", "直近の平均比率", "最大の年", "最大の年の比率（件数）", "頂点比", "判定")
    for name, pk in (
        ("主仕様（2023–2025、最大は 2000–2025）", pa),
        ("2024 年まで（2023–2024、最大は 2000–2024）", pa24),
    ):
        print(
            f"| {name} | {pk.recent_mean:.3f} | {pk.max_year} "
            f"| {pk.max_rate:.3f}（{hits['語彙力'][pk.max_year]}） "
            f"| {pk.ratio:.3f} | {judge_b2a(pk)} |"
        )
    print(
        "判定: 最大の年が 2016–2020 年で頂点比 <= 0.6 → 整合。頂点比 >= 0.8 → 不支持。"
        "ほかは部分的。"
    )
    print("\n探索的（判定に使わない）: 1 冊が頂点比をどれだけ動かすか（語彙力、主仕様）")
    for y in range(RECENT[0], RECENT[1] + 1):
        d = 1 / total[y] * 100_000 / (RECENT[1] - RECENT[0] + 1) / pa.max_rate
        print(f"- {y} 年の 1 冊: 頂点比を {d:.4f} 動かす（その年の図書の総数 {total[y]:,}）")
    print(
        f"- 頂点比 {pa.ratio:.3f} と不支持の境界 0.8 の差は {pa.ratio - 0.8:.4f}。"
        "最大の年（2018 年）の 1 冊は分母の側なので、2018 年が 1 冊多ければ頂点比は "
        f"{pa.recent_mean / ((hits['語彙力'][pa.max_year] + 1) / total[pa.max_year] * 100_000):.3f}"
        "、1 冊少なければ "
        f"{pa.recent_mean / ((hits['語彙力'][pa.max_year] - 1) / total[pa.max_year] * 100_000):.3f}"
        "（最大の年は変わらない場合）"
    )
    print("\n参考（判定しない）: ほかの語の頂点比")
    _head(
        "語",
        "直近の平均比率",
        "最大の年",
        "最大の年の比率（件数）",
        "頂点比",
        "頂点比（2024 年まで）",
    )
    for t in ALL5:
        pt = peak_ratio(rates[t])
        p24 = peak_ratio(rates[t], recent=RECENT_2024, span=(SPAN[0], END_2024))
        print(
            f"| {t} | {pt.recent_mean:.3f} | {pt.max_year} "
            f"| {pt.max_rate:.3f}（{hits[t][pt.max_year]}） "
            f"| {pt.ratio:.3f} | {p24.ratio:.3f}（最大 {p24.max_year}） |"
        )

    print("\n## B2 (b) 4 語の比率の合計: 2023–2025 年の平均 ÷ 2017–2019 年の平均")
    rb = period_ratio(total4, RECENT, REF)
    rb24 = period_ratio(total4, RECENT_2024, REF)

    def pm(per: tuple[int, int]) -> float:
        return sum(total4[y] for y in range(per[0], per[1] + 1)) / (per[1] - per[0] + 1)

    _head("版", "2017–2019 の平均", "比較期の平均", "比", "判定")
    print(
        f"| 主仕様（2023–2025） | {pm(REF):.3f} | {pm(RECENT):.3f} | {rb:.3f} | {judge_b2b(rb)} |"
    )
    print(
        f"| 2024 年まで（2023–2024） | {pm(REF):.3f} | {pm(RECENT_2024):.3f} | {rb24:.3f} "
        f"| {judge_b2b(rb24)} |"
    )
    print("判定: < 1.2 整合、>= 1.5 不支持、間は部分的。")
    print("\n参考（判定しない）: 語ごとの同じ比")
    _head("語", "2017–2019 の平均比率", "2023–2025 の平均比率", "比", "比（2023–2024）")
    for t in ALL5:
        print(
            f"| {t} | {sum(rates[t][y] for y in range(REF[0], REF[1] + 1)) / 3:.3f} "
            f"| {sum(rates[t][y] for y in range(RECENT[0], RECENT[1] + 1)) / 3:.3f} "
            f"| {_f(period_ratio(rates[t], RECENT, REF))} "
            f"| {_f(period_ratio(rates[t], RECENT_2024, REF))} |"
        )

    print(
        "\n探索的（事後追加、判定に使わない）: 「言語化」を加えた 5 語の比率の合計"
        "（「言語化」をジャンルの中に置いた場合。値だけ）"
    )
    _head("版", "2017–2019 の平均", "比較期の平均", "比")
    for name, rec in (("2023–2025", RECENT), ("2023–2024", RECENT_2024)):
        r5, c5, x5 = summed_ratio({t: rates[t] for t in ALL5}, rec, REF)
        print(f"| 5 語、比較期 {name} | {r5:.3f} | {c5:.3f} | {x5:.3f} |")

    print("\n## B2 全体")
    ja, jb = judge_b2a(pa), judge_b2b(rb)
    ja24, jb24 = judge_b2a(pa24), judge_b2b(rb24)
    print(f"- 主仕様: (a) {ja}、(b) {jb} → B2 {judge_b2(ja, jb)}")
    print(f"- 2024 年まで: (a) {ja24}、(b) {jb24} → B2 {judge_b2(ja24, jb24)}")

    print("\n## 探索的（判定に使わない）: 書誌を出版年で 1 回だけ数えた版（R1 の issued_counts）")
    ic: dict[str, dict[int, int]] = {}
    for t in STAGE2_TERMS_ORDER:
        ic[t], skipped = issued_counts_known(
            th.filter(pl.col("term") == t).iter_rows(named=True), ys
        )
        if skipped:
            print(
                f"- {t}: 出版年（issued）が空で数えなかった行 {skipped}（値を見た後に決めた扱い）"
            )
    ir = {t: per_100k(ic[t], total) for t in STAGE2_TERMS_ORDER}
    it4 = sum_rates(ir)
    pi = peak_ratio(ir["語彙力"])
    pi24 = peak_ratio(ir["語彙力"], recent=RECENT_2024, span=(SPAN[0], END_2024))
    _head("語", "主仕様の件数の合計", "出版年で 1 回の合計")
    for t in STAGE2_TERMS_ORDER:
        print(f"| {t} | {sum(hits[t].values())} | {sum(ic[t].values())} |")
    print(
        f"- (a) 語彙力: 頂点比 {pi.ratio:.3f}（最大 {pi.max_year}）、2024 年まで {pi24.ratio:.3f}"
        f"（最大 {pi24.max_year}）"
    )
    print(
        f"- (b) 4 語の合計の比: {period_ratio(it4, RECENT, REF):.3f}、"
        f"2024 年まで {period_ratio(it4, RECENT_2024, REF):.3f}"
    )
    print("（値だけ。判定語を当てない）")

    print("\n## 探索的（判定に使わない）: 4 語のどれかで数えた図書を 1 冊 1 回として数えた版")
    uniq = {
        y: th.filter((pl.col("year") == y) & pl.col("counted"))["bib_id"].n_unique() for y in ys
    }
    ur = per_100k(uniq, total)
    print(
        "（検索した年ごとに、4 語のどれかで数えた異なる書誌の数。重複を取り除いた版。"
        "設計書は重複を取り除かないと定めている）"
    )
    print(
        f"- 2023–2025 の平均 ÷ 2017–2019 の平均: {period_ratio(ur, RECENT, REF):.3f}、"
        f"2024 年まで {period_ratio(ur, RECENT_2024, REF):.3f}"
    )
    print("年別: " + "、".join(f"{y} {uniq[y]}" for y in ys))

    fig_dir: Path = args.fig_dir
    fig_rates(rates, total4, fig_dir / "r6_labels_rate.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r6_*.png"))))


if __name__ == "__main__":
    main()
