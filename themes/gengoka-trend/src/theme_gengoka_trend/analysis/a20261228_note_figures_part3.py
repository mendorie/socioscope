"""note 記事 part3 用の図 3 枚（R11・R12 と同じ数値を、記事用の配色と平易な表記で描いたもの）。

新しい集計・推定はしない。冊数は R12 の load_units・check_unit（題名の行と mart の照合）、公的統計は
public_stats.load_rows・segments と R11 の STAT_BREAKS をそのまま使い、R11・R12 の stdout と
手入力表の値（EXPECTED_*）に一致しなければ止まる。配色・棒の描き方・2025 年の印・注記の置き方は
a20261217_note_figures（既存の 9 枚。変えない）と同じ関数を使う。

  note_why_books.png  R11: 「言語化」「テレワーク」「推し」「生成AI」の図書の冊数（2010〜2025 年）
  note_why_stats.png  R11 r11_public_stats のうち 3 系列（%。2010〜2025 年）
  note_next.png       R12: 「言語化」と 4 語の図書の冊数（2015〜2025 年）

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet、data/staged/ndl/ の *title_hits、
data_manual/stage6_public_stats.csv。乱数・現在時刻なし。

    uv run python -m theme_gengoka_trend.analysis.a20261228_note_figures_part3 \\
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures] [--stats-csv ...]

純粋ヘルパ（term_color, pick, stat_values）は tests/test_analysis_note_figures_part3.py で検証する。
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    INK,
    MUTED,
    ROOT_DIR,
    THEME_DIR,
    _plt,
    _style,
)
from theme_gengoka_trend.analysis.a20261217_note_figures import (
    BAND,
    NAVY,
    NDL_SOURCE,
    ORANGE,
    PROVISIONAL_BARS,
    _bars,
    _footer,
    _save,
    _year_ticks,
    check_expected,
)
from theme_gengoka_trend.analysis.a20261220_r9_clarity import term_rows
from theme_gengoka_trend.analysis.a20261228_r11_why import STAT_BREAKS
from theme_gengoka_trend.analysis.a20261228_r12_next import check_unit, load_units
from theme_gengoka_trend.public_stats import SeriesId, StatRow, load_rows, segments
from theme_gengoka_trend.terms import TARGET

WHY_YEARS = range(2010, 2026)
NEXT_YEARS = range(2015, 2026)
MARK_YEAR = 2023  # 「言語化」の本が目に見えて増えた年
MARK_TEXT = f"{MARK_YEAR} 年: 「言語化」の本が\n目に見えて増えた年"

TELEWORK = "テレワーク"
WHY_TERMS: tuple[str, ...] = (TARGET, TELEWORK, "推し", "生成AI")
NEXT_TERMS: tuple[str, ...] = (TARGET, "答えのない", "問い", "解像度", "意思決定")

STATS: tuple[tuple[SeriesId, str], ...] = (
    ("telework_adoption_enterprise", "テレワークを導入している企業（常用雇用者 100 人以上の企業）"),
    ("sns_use_internet_users", "SNS を利用する人（インターネットを利用する人に占める割合）"),
    (
        "keidanren_communication_ability",
        "採用の選考で「コミュニケーション能力」を特に重視した企業（経団連の会員企業、入社の年）",
    ),
)
STEEP = 15.0  # 次の年までの上がり幅（ポイント）。値のラベルが線に重なる
STAT_SOURCE = (
    "出典: 総務省「通信利用動向調査」、日本経済団体連合会「新卒採用に関するアンケート調査結果」"
    "の公表値から作成"
)

# ---- R11・R12 の stdout と手入力表の値（違えば止まる） ------------------------------------------


def _by_year(first: int, *values: float) -> dict[int, float]:
    return dict(enumerate(values, start=first))


# R11（2026-12-28-r11-social-factors.stdout.txt）年別の冊数（hits、図書）
EXPECTED_BOOKS: dict[str, dict[int, float]] = {
    TARGET: _by_year(2010, 0, 0, 0, 0, 0, 0, 2, 2, 5, 1, 3, 2, 2, 11, 15, 30),
    TELEWORK: _by_year(2010, 3, 3, 2, 2, 3, 4, 5, 5, 9, 4, 94, 59, 34, 10, 5, 3),
    "推し": _by_year(2010, 0, 2, 0, 4, 2, 5, 4, 13, 16, 29, 34, 86, 114, 199, 229, 223),
    "生成AI": _by_year(2010, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 152, 166, 216),
}
# R12（2026-12-28-r12-next-terms.stdout.txt）年別の冊数: 主
EXPECTED_NEXT: dict[str, dict[int, float]] = {
    TARGET: _by_year(2015, 0, 2, 2, 5, 1, 3, 2, 2, 11, 15, 30),
    "答えのない": _by_year(2015, 1, 1, 2, 3, 2, 2, 2, 2, 2, 2, 10),
    "問い": _by_year(2015, 36, 47, 55, 77, 59, 72, 68, 80, 71, 75, 81),
    "解像度": _by_year(2015, 2, 0, 1, 0, 1, 1, 1, 2, 2, 8, 7),
    "意思決定": _by_year(2015, 24, 19, 23, 23, 23, 31, 16, 22, 18, 21, 30),
}
# data_manual/stage6_public_stats.csv（R11 の stdout の公的統計の表と同じ）
EXPECTED_STATS: dict[SeriesId, dict[int, float]] = {
    "telework_adoption_enterprise": _by_year(
        2010, 12.1, 9.7, 11.5, 9.3, 11.5, 16.2, 13.3, 13.9, 19.1, 20.2,
        47.5, 51.9, 51.7, 49.9, 47.3, 50.1,
    ),
    "sns_use_internet_users": _by_year(
        2015, 48.9, 51.0, 54.7, 60.0, 69.0, 73.8, 78.7, 80.0, 80.8, 81.9, 82.3
    ),
    "keidanren_communication_ability": {
        **_by_year(2012, 82.6, 86.6, 82.8),
        **_by_year(2016, 87.0, 83.0, 82.0, 82.4),
    },
}  # fmt: skip


# ---- pure helpers -------------------------------------------------------------------------------


def term_color(term: str) -> str:
    """主役の「言語化」はオレンジ、ほかの語はネイビー。"""
    return ORANGE if term == TARGET else NAVY


def pick(series: Mapping[int, int], years: Iterable[int]) -> dict[int, float]:
    """図に出す年だけを年の順に取り出す。年が欠けていれば止まる。"""
    ys = list(years)
    missing = [y for y in ys if y not in series]
    if missing:
        msg = f"years without a value: {missing}"
        raise ValueError(msg)
    return {y: series[y] for y in ys}


def stat_values(rows: Iterable[StatRow], series: SeriesId) -> dict[int, float]:
    """公的統計の 1 系列の年 → 値。無い年は無いまま（補わない）。"""
    out = {r.year: r.value for r in rows if r.series == series}
    if not out:
        msg = f"{series}: no rows"
        raise ValueError(msg)
    return out


# ---- figures -------------------------------------------------------------------------------------


def fig_term_books(
    books: Mapping[str, Mapping[int, float]],
    terms: Sequence[str],
    notes: Sequence[str],
    path: Path,
    *,
    mark: int | None,
) -> None:
    """語ごとの冊数の棒を縦に並べる（縦軸は語ごと）。mark の年に縦の帯。棒の上に冊数。"""
    plt = _plt()
    fig, axes = plt.subplots(len(terms), 1, figsize=(7.6, 1.35 * len(terms) + 1.2), sharex=True)
    ys = list(books[terms[0]])
    for i, (ax, t) in enumerate(zip(axes, terms, strict=True)):
        c, v = term_color(t), books[t]
        top = max(v.values())
        if mark is not None:
            ax.axvspan(mark - 0.5, mark + 0.5, color=BAND, zorder=0)
            if i == 0:
                ax.annotate(
                    MARK_TEXT,
                    (mark - 0.6, 0.97),
                    xycoords=ax.get_xaxis_transform(),
                    fontsize=7.5,
                    color=INK,
                    ha="right",
                    va="top",
                )
        _bars(ax, ys, [v[y] for y in ys], c, width=0.7, zorder=2)
        for y in ys:
            ax.annotate(
                f"{v[y]:.0f}",
                (y, v[y]),
                xytext=(0, 2),
                textcoords="offset points",
                fontsize=7,
                color=INK,
                ha="center",
            )
        ax.set_title(t, fontsize=9, fontweight="bold", color=c, loc="left", pad=3)
        ax.set_ylim(0, top * 1.22)
        ax.locator_params(axis="y", nbins=4, integer=True)
        _style(ax)
        ax.tick_params(labelsize=7)
    axes[-1].set_xlim(ys[0] - 0.6, ys[-1] + 0.6)
    _year_ticks(axes[-1], [y for y in ys if y % 5 == 0])
    axes[-1].set_xlabel("出版年", fontsize=8, color=INK)
    fig.supylabel("題名に語を含む図書（冊）。縦軸は語ごとに違う", fontsize=8, color=INK)
    bottom = _footer(fig, notes, NDL_SOURCE)
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


def fig_why_stats(stats: Mapping[SeriesId, Mapping[int, float]], path: Path) -> None:
    """公的統計などの 3 系列。年の欠け・調査方法の変更で線を切る（R11 の fig_stats と同じ）。"""
    plt = _plt()
    fig, axes = plt.subplots(len(STATS), 1, figsize=(7.6, 6.4), sharex=True, sharey=True)
    for i, (ax, (s, name)) in enumerate(zip(axes, STATS, strict=True)):
        v = stats[s]
        ax.axvspan(MARK_YEAR - 0.5, MARK_YEAR + 0.5, color=BAND, zorder=0)
        if i == 0:
            ax.annotate(
                MARK_TEXT,
                (MARK_YEAR - 0.6, 0.97),
                xycoords=ax.get_xaxis_transform(),
                fontsize=7.5,
                color=INK,
                ha="right",
                va="top",
            )
        for seg in segments(v, STAT_BREAKS[s]):
            ax.plot(seg, [v[y] for y in seg], color=NAVY, lw=1.8, marker="o", markersize=3.5)
        for y, x in v.items():
            ax.annotate(
                f"{x:.1f}",
                (y, x),
                xytext=(0, -11 if v.get(y + 1, x) - x > STEEP else 5),  # 急な上りは線の下に置く
                textcoords="offset points",
                fontsize=7,
                color=INK,
                ha="center",
            )
        ax.set_title(name, fontsize=8.5, fontweight="bold", color=NAVY, loc="left", pad=4)
        ax.set_ylim(0, 100)
        ax.set_yticks([0, 25, 50, 75, 100])
        _style(ax)
        ax.tick_params(labelsize=7)
    last = max(stats["keidanren_communication_ability"])
    axes[-1].annotate(
        f"{last + 1} 年以降の入社の\n同じ調査は見つからない",
        (last + 0.6, 80),
        fontsize=7,
        color=MUTED,
        va="center",
    )
    axes[-1].set_xlim(WHY_YEARS[0] - 0.6, WHY_YEARS[-1] + 0.6)
    axes[-1].set_xticks([2010, 2015, 2020, 2025])
    axes[-1].set_xlabel("年", fontsize=8, color=INK)
    fig.supylabel("割合（%）。縦軸は 3 つの図で共通", fontsize=8, color=INK)
    bottom = _footer(
        fig,
        [
            "線が切れている所は、値が無い年か、調査の方法が変わった（変わったおそれがある）年。"
            "切れ目の前後の値は、そのままでは比べられない。",
            "SNS は 2016・2019・2020 年の前で切った。コミュニケーション能力は、"
            "選択肢から 5 つ選ぶ設問で、選択肢の数が 2013・2016 年に変わった。",
            "コミュニケーション能力の 2015 年は資料が見つからない。3 つの図は、"
            "たずねた相手も聞き方も違う。",
        ],
        STAT_SOURCE,
    )
    fig.tight_layout(rect=(0, bottom, 1, 1))
    _save(fig, path, plt)


# ---- main ----------------------------------------------------------------------------------------


def _print_books(books: Mapping[str, Mapping[int, float]], terms: Sequence[str]) -> None:
    print("年 | " + " | ".join(terms))
    for y in books[terms[0]]:
        print(f"{y} | " + " | ".join(f"{books[t][y]:.0f}" for t in terms))


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    ap.add_argument(
        "--stats-csv", type=Path, default=THEME_DIR / "data_manual" / "stage6_public_stats.csv"
    )
    args = ap.parse_args(argv)
    fig_dir: Path = args.fig_dir
    nd: Path = args.data_dir / "staged" / "ndl"
    panel = pl.read_parquet(args.data_dir / "marts" / "gengoka_trend_panel.parquet")
    units = load_units(nd)
    tele = pl.read_parquet(nd / "stage6_title_hits.parquet").filter(
        (pl.col("corpus") == "books") & (pl.col("term") == TELEWORK)
    )
    units[TELEWORK] = [r.as_dict() for r in term_rows(tele.iter_rows(named=True))]
    hits = {t: check_unit(panel, units[t], t) for t in dict.fromkeys((*WHY_TERMS, *NEXT_TERMS))}

    print("# note 記事 part3 用の図（R11・R12 と同じ数値、2026-12-28）")
    print("R11・R12 の stdout と公的統計の手入力表の値と照合済み（違えば止まる）。")

    why = {t: pick(hits[t], WHY_YEARS) for t in WHY_TERMS}
    for t in WHY_TERMS:
        check_expected(f"R11 {t}", why[t], EXPECTED_BOOKS[t], 0)
    print("\n## note_why_books.png（図書の冊数。2025 年は暫定）")
    _print_books(why, WHY_TERMS)
    fig_term_books(
        why,
        WHY_TERMS,
        [
            "棒の上の数字は冊数。縦軸は語ごとに違うので、語の間で棒の高さを比べることはできない。",
            "「テレワーク」は「リモートワーク」「在宅勤務」、「生成AI」は「ChatGPT」を題名に含む本も"
            "合わせた冊数。「推し」は漫画や小説の題名を多く含む。",
            PROVISIONAL_BARS,
        ],
        fig_dir / "note_why_books.png",
        mark=MARK_YEAR,
    )

    rows = load_rows(args.stats_csv.read_bytes())
    stats = {s: stat_values(rows, s) for s, _ in STATS}
    for s, _ in STATS:
        check_expected(f"stats {s}", stats[s], EXPECTED_STATS[s], 1)
        if set(stats[s]) != set(EXPECTED_STATS[s]):
            msg = f"stats {s}: years {sorted(stats[s])} differ from the expected years"
            raise ValueError(msg)
    print("\n## note_why_stats.png（%。空欄は値が無い年）")
    for s, name in STATS:
        parts = ["・".join(map(str, seg)) for seg in segments(stats[s], STAT_BREAKS[s])]
        print(f"- {name}: 最小 {min(stats[s].values()):.1f}、最大 {max(stats[s].values()):.1f}、")
        print(f"  線でつなぐ年 {' / '.join(parts)}")
    print("年 | テレワーク | SNS | コミュニケーション能力")
    for y in WHY_YEARS:
        print(
            f"{y} | " + " | ".join(f"{stats[s][y]:.1f}" if y in stats[s] else "" for s, _ in STATS)
        )
    fig_why_stats(stats, fig_dir / "note_why_stats.png")

    nxt = {t: pick(hits[t], NEXT_YEARS) for t in NEXT_TERMS}
    for t in NEXT_TERMS:
        check_expected(f"R12 {t}", nxt[t], EXPECTED_NEXT[t], 0)
    print("\n## note_next.png（図書の冊数。2025 年は暫定）")
    _print_books(nxt, NEXT_TERMS)
    fig_term_books(
        nxt,
        NEXT_TERMS,
        [
            "棒の上の数字は冊数。縦軸は語ごとに違うので、語の間で棒の高さを比べることはできない。",
            "「問い」は「問い直す」「問いかけ」など、「意思決定」は「意思決定支援」などを題名に含む本も"
            "数えている。",
            PROVISIONAL_BARS,
        ],
        fig_dir / "note_next.png",
        mark=None,
    )
    print("\n図: note_why_books.png, note_why_stats.png, note_next.png")


if __name__ == "__main__":
    main()
