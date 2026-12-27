"""R10: 「言語化」「分かりやすさ」を疑う側の語の追加探索（第 5 段）。仮説なし・判定なし。

設計: design/themes/gengoka-trend.md「第 5 段」（2026-12-27 に追加、事後追加、判定しない）。
  語     図書の題名の 8 語（ndl.STAGE5_TERMS、12 の表記）。表記のゆれは 1 つの語として合算する
         （同じ年の同じ書誌は 1 回）。「言語化」を同じ表・同じ図に並べる（計 9 語）。
  見る量 第 4 段と同じ（比率 = hits ÷ 同じ年の図書の総数 × 10 万、比率が最大の年、頂点比、
         基準期 2005〜2014 年に対する 2023〜2025 年の倍率、年別の冊数、NDC 2 桁の内訳、
         のべの行数と異なる書誌の数）。2025 年は暫定で 2024 年までの版を併記。
  除いた版 NDC の綱 90〜99（文学）・72（絵画・漫画）・NDC の無い書誌を除く。全部を入れた版が主。
  題名の規則 第 1 段の「言語化」と第 4 段の 7 語の題名のうち、9 つの文字列のどれかを含む書誌を
         数える。値を見た後に作った規則で、立場を判定しない。兆しの裏づけにはならない。
  判定語（整合／不支持／支持）は使わない。予測・原因は書かない。LLM は使わない。

設計書に定めが無く、分析者が第 5 段の年別の値を見る前に決めたこと（2026-12-27。report に書く。
この時点で、次の 10 の表記の 26 年計の行数・数えた行数・NDC 無しの行数を見ていた:
わかったつもり・分かったつもり・わからなさ・分からなさ・言葉にならない・ことばにならない・聞く力・
聴く力・待つ・考え続ける。「沈黙」「急がない」の計は見ていなかった。「わからなさ」「考え続ける」は
26 年計が 5 冊なので、下の 5 の (a1)「どの年も 5 冊以下」は、規則を決めた時点で結果が決まっていた）:
  1. 主の冊数・初出の版・倍率・2024 年までの版・「数え方で変わる語」・［少］などの注は R9 の
     方法の 1〜5 と同じ（関数も同じ）。
  2. 除いた版の分母は、主と同じ図書の総数（文学・漫画・NDC 無しを除いた総数は取っていない）。
     NDC の無い書誌は古い年に多いと見込まれ、除くと古い年の冊数が余計に減る。そのため、
     文学・漫画だけを除き NDC の無い書誌を残した版（「文学・漫画だけ除いた版」）も出す。
     「言語化」にも同じ除き方を当てる。
  3. 題名の規則: 本題名の部分文字列の一致だけ。同じ年の同じ書誌は、語の中では表記をまたいで
     1 回、8 語の合計では語をまたいで 1 回。文字列ごとの内訳は 1 つの題名が 2 つ以上に当たれば
     それぞれに数える。分母は同じ語・同じ年の数えた書誌の数（hits）。
  4. 題名の例: R9 と同じ sha256 の順（規則に当たった題名・8 語とも各 5 件）。
  5. 設計者の予想との照合（判定ではない。「予想どおり／違った」と値で書く）:
     (a) 「わかったつもり」「わからなさ」「急がない」「考え続ける」「年 0〜数件で、2020 年以降に
         少し多い」→ (a1) どの年も 5 冊以下、(a2) 2020〜2025 年の平均比率 > 2000〜2019 年の
         平均比率。別々に照らす（「少し」の上限は決めない）。冊数の年平均と 2020〜2024 年の版を
         併記する。
     (b) 「聞く力」「2012 年に最大」→ 比率が最大の年が 2012 年。
     (c) 「沈黙」「待つ」「文学が大半で、文学を除いた版でも増減ははっきりしない」→ (c1) 分類の
         ある数えた行に占める 90〜99 の割合が 0.5 を超える、(c2) 除いた版の倍率が 2/3 以上 1.5
         以下（この幅は分析者の決めで、根拠は無い）。文学・漫画だけ除いた版でも出す。
  6. 語の重なり: 8 語どうしと「言語化」。
  7. 図: (a) 8 語と言語化の比率（主と除いた版、縦軸は語ごと）、(b) 語ごとに最大の年 = 1 とした
     濃淡、(c) 題名の規則に当たった冊数（語ごと・年ごと）。
  8. 比較の前に小数 9 桁で丸める（R1 と同じ）。

値を見た後に足したこと（探索的。主の数え方・規則・照合は変えない）:
  9. 題名の規則に当たった題名のうち、「疑問」「犯罪」「断罪」「罪と罰」を含む冊数（期間別。文字列の
     一致だけで、立場は分けない）。例に「疑問」「犯罪」が多く見えたため。
  10. 「沈黙」「待つ」の、文学（90〜99）と 72 を合わせた割合。「沈黙」は文学だけでは 0.5 に
     届かず、設計書が 72 も一緒に除いているため。(c1) の照合には使わない。
  11. 方法論レビューを受けて（2026-12-27）: 比率が最大の年を版ごとに並べた表、方法の 9 の残りの
     割合と語・年・文字列の一覧、規則に当たった異なる本題名の数を足した。図の見出しに［少］を付けた。

決定的スクリプト。入力は data/marts/gengoka_trend_panel.parquet と、data/staged/ndl/ の
title_hits・stage4_title_hits・stage5_title_hits・stage5_queries のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261227_r10_doubt \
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
from theme_gengoka_trend.analysis.a20261215_r6_labels import period_ratio
from theme_gengoka_trend.analysis.a20261215_r8_neighbors import (
    _f,
    _ndc_cell,
    by_peak,
    ndc_counts,
    period_mean,
)
from theme_gengoka_trend.analysis.a20261220_r9_clarity import (
    END_2024,
    LOW_PEAK,
    RECENT_2024,
    TITLE_NOTE,
    TermRow,
    _clean,
    _mult_cell,
    _p,
    _peak_cell,
    _share,
    _sum,
    check_stage4,
    class_share,
    count_shift,
    distinct_counted,
    examples,
    first_year_counts,
    multi_year_bibs,
    near_peak_years,
    term_rows,
    titles_with_any,
)
from theme_gengoka_trend.ndl import STAGE5_TERMS, STAGE5_VARIANTS
from theme_gengoka_trend.terms import TARGET

ALL_TERMS: tuple[str, ...] = (TARGET, *STAGE5_TERMS)
LITERATURE: frozenset[str] = frozenset(str(i) for i in range(90, 100))
LIT_MANGA: frozenset[str] = LITERATURE | {"72"}

# 題名の規則（設計書「第 5 段」。値を見た後に作られた）
DOUBT_STRINGS: tuple[str, ...] = (
    "罠",
    "罪",
    "疑",
    "弊害",
    "危う",
    "呪",
    "やめる",
    "よりも大切",
    "割に合わない",
)
INCIDENTAL: tuple[str, ...] = ("疑問", "犯罪", "断罪", "罪と罰")  # 値を見た後に足した（方法の 9）
RULE_STAGE4_TERMS: tuple[str, ...] = (
    "わかりやすさ",
    "わかりやすい",
    "要約",
    "時短",
    "タイパ",
    "1分で",
    "3分で",
)
RULE_TERMS: tuple[str, ...] = (TARGET, *RULE_STAGE4_TERMS)

FEW_TERMS: tuple[str, ...] = ("わかったつもり", "わからなさ", "急がない", "考え続ける")
FEW_MAX = 5
AFTER = (2020, 2025)
AFTER_2024 = (2020, END_2024)
BEFORE = (2000, 2019)
LISTEN_TERM, LISTEN_YEAR = "聞く力", 2012
LIT_TERMS: tuple[str, ...] = ("沈黙", "待つ")
LIT_MAJORITY = 0.5
FLAT_BAND = (2 / 3, 1.5)
N_EXAMPLES = 5
PERIODS: tuple[tuple[int, int], ...] = ((2000, 2004), BASE, (2015, 2022), RECENT, SPAN)

SOURCE_TEXT = (
    "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13〜2026-12-27 取得）"
    "を加工して作成"
)
_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def _ndc(r: Mapping[str, object]) -> str | None:
    return None if r["ndc2"] in (None, "") else str(r["ndc2"])


def drop_classes(
    rows: Iterable[Mapping[str, object]], classes: frozenset[str], *, drop_none: bool
) -> list[Mapping[str, object]]:
    """NDC の綱が classes の行を除く。drop_none なら NDC の無い行も除く。"""
    out: list[Mapping[str, object]] = []
    for r in rows:
        n = _ndc(r)
        if (n is None and drop_none) or n in classes:
            continue
        out.append(r)
    return out


def year_counts(rows: Iterable[Mapping[str, object]], years: Iterable[int]) -> dict[int, int]:
    """数えた (年, 書誌) の数。同じ年の同じ書誌は 1 回。"""
    seen = {(int(str(r["year"])), str(r["bib_id"])) for r in rows if r["counted"]}
    c = Counter(y for y, _ in seen)
    return {y: c.get(y, 0) for y in years}


def matched_strings(title: str, strings: Sequence[str] = DOUBT_STRINGS) -> tuple[str, ...]:
    """題名に含まれる規則の文字列（規則の順）。意味は見ない。"""
    return tuple(s for s in strings if s in title)


def rule_hits(rows: Iterable[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """数えた行のうち規則に当たる行。同じ年の同じ書誌は 1 回。並びは (年, 書誌)。"""
    acc: dict[tuple[int, str], Mapping[str, object]] = {}
    for r in rows:
        if r["counted"] and matched_strings(str(r["title"] or "")):
            acc.setdefault((int(str(r["year"])), str(r["bib_id"])), r)
    return [acc[k] for k in sorted(acc)]


def string_counts(rows: Iterable[Mapping[str, object]]) -> dict[str, int]:
    """文字列ごとの行の数。2 つ以上に当たる題名はそれぞれに数える。"""
    c = Counter(s for r in rows for s in matched_strings(str(r["title"] or "")))
    return {s: c.get(s, 0) for s in DOUBT_STRINGS}


def repeated_titles(rows: Iterable[Mapping[str, object]]) -> list[list[int]]:
    """本題名が完全に同じで書誌 ID が違うもの: 題名ごとの検索した年の並び（題名は返さない）。"""
    by: dict[str, dict[str, int]] = defaultdict(dict)
    for r in rows:
        by[str(r["title"])].setdefault(str(r["bib_id"]), int(str(r["year"])))
    return sorted(sorted(v.values()) for v in by.values() if len(v) > 1)


def few_mark(peak_count: int) -> str:
    """最大の年の冊数が少ない語の印（表の［少］と同じ基準）。"""
    return "［少］" if peak_count < LOW_PEAK else ""


def said(ok: bool) -> str:
    return "予想どおり" if ok else "違った"


def pred_few(series: Mapping[int, int], limit: int = FEW_MAX) -> bool:
    return max(series.values()) <= limit


def pred_more(rate: Mapping[int, float], after: tuple[int, int] = AFTER) -> bool:
    return round(period_mean(rate, after), _DIGITS) > round(period_mean(rate, BEFORE), _DIGITS)


def pred_majority(k: int, n: int) -> bool:
    return n > 0 and k / n > LIT_MAJORITY


def pred_flat(mult: float, band: tuple[float, float] = FLAT_BAND) -> bool:
    """倍率が幅の中か。倍率が無ければ中とは言わない。"""
    if math.isnan(mult):
        return False
    return round(band[0], _DIGITS) <= round(mult, _DIGITS) <= round(band[1], _DIGITS)


# ---- figures -------------------------------------------------------------------------------------


def _ys() -> list[int]:
    return list(range(SPAN[0], SPAN[1] + 1))


def _color(t: str) -> str:
    return SERIES[7] if t == TARGET else SERIES[1]


def _finish(fig: Any, path: Path, note: str) -> None:
    """注と出典を下端からの一定の高さ（インチ）に置いて保存する。"""
    plt = _plt()
    h = float(fig.get_size_inches()[1])
    lines = note.count("\n") + 1
    fig.text(0.01, 0.22 / h, note, fontsize=6.6, color=INK, ha="left")
    fig.text(0.01, 0.06 / h, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, (0.22 + 0.15 * lines) / h, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_rates(
    rates: Mapping[str, Mapping[int, float]],
    rates_ex: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    plt = _plt()
    ys = _ys()
    fig, axes = plt.subplots(3, 3, figsize=(11.4, 7.4), sharex=True)
    flat = [ax for row in axes for ax in row]
    for ax, t in zip(flat, ALL_TERMS, strict=True):
        c, r, x = _color(t), rates[t], rates_ex[t]
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
        ax.plot(ys, [x[y] for y in ys], color=SERIES[0], lw=1.0, linestyle="--", label="除いた版")
        ax.plot(ys[:-1], [r[y] for y in ys[:-1]], color=c, lw=1.5, marker="o", ms=2.2, label="主")
        ax.plot(ys[-2:], [r[y] for y in ys[-2:]], color=c, lw=0.9, linestyle=":")
        ax.plot([ys[-1]], [r[ys[-1]]], marker="o", markersize=3.4, mfc="white", mec=c, ls="")
        pk = peaks[t]
        mfc = "white" if pk.max_year == SPAN[1] else INK
        ax.plot([pk.max_year], [pk.max_rate], marker="s", ms=4, mfc=mfc, mec=INK, ls="")
        ax.set_title(
            f"{t}{few_mark(hits[t][pk.max_year])}"
            f"（最大 {pk.max_year}・{hits[t][pk.max_year]} 冊、計 {sum(hits[t].values())} 冊）",
            fontsize=8,
            color=INK,
            loc="left",
        )
        ax.set_ylim(bottom=0)
        _style(ax)
        ax.tick_params(labelsize=6.8, labelbottom=True)
    flat[0].legend(fontsize=7, frameon=False, loc="upper left")
    fig.suptitle(
        "題名に語を含む図書の比率（図書 10 万冊当たりの冊数、2000–2025 年）: "
        "言語化と第 5 段の 8 語",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    _finish(
        fig,
        path,
        "縦軸は語ごとに違う。横軸は検索した年（n = 26 年）。破線 = 文学（NDC 90–99）・72・"
        "NDC 無しを除いた版（分母は同じ）。灰色の帯 = 2005–2014、橙の帯 = 2023–2025、"
        "\n■ = 比率が最大の年（□ = 暫定の 2025 年）、"
        "白抜きの ○・点線 = 2025 年は暫定。"
        f"［少］= 最大の年の冊数が {LOW_PEAK} 未満。1〜2 冊で形が変わる。",
    )


def fig_heatmap(
    order: Sequence[str],
    rates: Mapping[str, Mapping[int, float]],
    hits: Mapping[str, Mapping[int, int]],
    peaks: Mapping[str, Peak],
    path: Path,
) -> None:
    """濃淡 = 最大の年を 1 とした比率、マスの数字 = 冊数。"""
    plt = _plt()
    ys = _ys()
    mat = [[rates[t][y] / peaks[t].max_rate for y in ys] for t in order]
    fig, ax = plt.subplots(figsize=(10.4, 0.36 * len(order) + 1.7))
    im = ax.imshow(mat, aspect="auto", cmap="Greys", vmin=0, vmax=1, interpolation="nearest")
    for i, t in enumerate(order):
        for j, y in enumerate(ys):
            dark = mat[i][j] > 0.55
            ax.text(
                j,
                i,
                str(hits[t][y]),
                ha="center",
                va="center",
                fontsize=6.2,
                color="white" if dark else INK,
            )
        ax.add_patch(
            plt.Rectangle(
                (ys.index(peaks[t].max_year) - 0.5, i - 0.5), 1, 1, fill=False, ec=SERIES[1], lw=1.3
            )
        )
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels(
        [
            f"{t}{few_mark(hits[t][peaks[t].max_year])}"
            f"（{peaks[t].max_year}・計 {sum(hits[t].values())}）"
            for t in order
        ],
        fontsize=7.6,
    )
    ax.set_xticks(range(0, len(ys), 5))
    ax.set_xticklabels([str(ys[i]) for i in range(0, len(ys), 5)], fontsize=7.5)
    ax.axvline(len(ys) - 1.5, color=SERIES[1], lw=0.8, linestyle=":")
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("比率の相対値（最大の年 = 1）", fontsize=7)
    cb.ax.tick_params(labelsize=6.5)
    ax.set_title(
        "題名に語を含む図書の比率の相対値（9 語、8 語は最大の年の順。マスの数字は冊数）",
        fontsize=8.8,
        loc="left",
    )
    _finish(
        fig,
        path,
        "横軸は検索した年（n = 26 年）。橙の枠 = 比率が最大の年、点線の右 = 2025 年は暫定。"
        "括弧は最大の年・26 年計の冊数。"
        f"［少］= 最大の年の冊数が {LOW_PEAK} 未満で、1〜2 冊で濃淡が変わる。",
    )


def fig_rule(
    matched: Mapping[str, Mapping[int, int]],
    denom: Mapping[str, Mapping[int, int]],
    path: Path,
) -> None:
    plt = _plt()
    ys = _ys()
    fig, axes = plt.subplots(2, 4, figsize=(12.0, 5.0), sharex=True, sharey=True)
    flat = [ax for row in axes for ax in row]
    top = max(v for s in matched.values() for v in s.values())
    for ax, t in zip(flat, RULE_TERMS, strict=True):
        c = _color(t)
        ax.bar(ys[:-1], [matched[t][y] for y in ys[:-1]], color=c, width=0.8)
        ax.bar([ys[-1]], [matched[t][ys[-1]]], color="white", edgecolor=c, width=0.8, hatch="///")
        ax.set_title(
            f"{t}（{sum(matched[t].values())} / {sum(denom[t].values()):,} 冊）",
            fontsize=8,
            color=INK,
            loc="left",
        )
        ax.set_ylim(0, top + 1)
        ax.yaxis.get_major_locator().set_params(integer=True)
        _style(ax)
        ax.tick_params(labelsize=6.8, labelbottom=True, labelleft=True)
    fig.suptitle(
        "「題名の規則」の文字列を含む図書の冊数（語ごと・年ごと。値を見た後に作った規則で、"
        "立場は判定していない）",
        fontsize=9.5,
        x=0.01,
        ha="left",
    )
    _finish(
        fig,
        path,
        "縦軸 = 冊数。横軸は検索した年（n = 26 年）。括弧 = 規則に当たった冊数 / 題名に語を含む冊数"
        "（26 年計、のべ）。斜線 = 2025 年は暫定。「疑問」「罪悪感」なども拾う。",
    )


# ---- main ----------------------------------------------------------------------------------------


def _pair_table(a: Mapping[int, int], n: Mapping[int, int], p: tuple[int, int]) -> str:
    k, m = _sum(a, p), _sum(n, p)
    return f"{k} / {m:,}（{_share(k, m)}）"


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    dd: Path = args.data_dir
    nd = dd / "staged" / "ndl"
    panel = pl.read_parquet(dd / "marts" / "gengoka_trend_panel.parquet")
    titles = pl.read_parquet(nd / "title_hits.parquet")
    th4 = pl.read_parquet(nd / "stage4_title_hits.parquet")
    th5 = pl.read_parquet(nd / "stage5_title_hits.parquet")
    q5 = pl.read_parquet(nd / "stage5_queries.parquet")
    ys = _ys()

    # ---- 照合
    s1 = book_series(panel)
    check_against_titles(panel, titles, s1)
    check_stage4(panel, th5, q5, skip_terms=(), variants=STAGE5_VARIANTS)
    total = s1.total
    b = panel.filter(
        (pl.col("corpus") == "books") & (pl.col("month") == 0) & (pl.col("segment") == "all")
    )

    def mart(t: str, metric: str) -> dict[int, int]:
        return _series(b.filter((pl.col("metric") == metric) & (pl.col("term") == t)), t)

    hits = {t: mart(t, "hits") for t in ALL_TERMS}
    api = {t: mart(t, "api_hits") for t in ALL_TERMS}
    tr5 = term_rows(th5.iter_rows(named=True))
    unit: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for tr in tr5:
        unit[tr.term].append(tr.as_dict())
    tg = titles.filter((pl.col("corpus") == "books") & (pl.col("term") == TARGET))
    unit[TARGET] = list(tg.iter_rows(named=True))
    for t in ALL_TERMS:
        if year_counts(unit[t], ys) != hits[t]:
            msg = f"{t}: counted rows differ from mart hits"
            raise ValueError(msg)

    print(
        "# R10 「言語化」「分かりやすさ」を疑う側の語の追加探索"
        "（第 5 段、2026-12-27。仮説なし・判定なし）"
    )
    print(
        f"gengoka_trend_panel {panel.height} rows、stage5_title_hits {th5.height} rows、"
        f"stage5_queries {q5.height} rows、stage4_title_hits {th4.height} rows、"
        f"title_hits {titles.height} rows"
    )
    print(
        "照合: stage5_title_hits の (資料群, 表記, 年, 書誌) に重複なし。表記 × 年で行数・本題名に"
        "ある行・数えた行 = stage5_queries。語 × 年で mart の api_hits = 異なる書誌、hits = 数えた"
        "異なる書誌、NDC 綱別の和 = hits。言語化と分母は R1 と同じ照合。（すべて一致）"
    )
    tf = {y: float(v) for y, v in total.items()}
    print(
        f"図書の総数（分母）: 2005–2014 の平均 {period_mean(tf, BASE):,.1f}、"
        f"2023–2025 の平均 {period_mean(tf, RECENT):,.1f}"
    )

    print("\n## 題名の判定と重複（図書、2000–2025 年）")
    _head(
        "語",
        "表記ごとの行",
        "語の単位の行（api_hits の計）",
        "数えた行（hits の計、のべ）",
        "数えた異なる書誌",
        "2 つ以上の検索した年に出る書誌",
        "NDC 無しの数えた行",
    )
    for t in ALL_TERMS:
        u = unit[t]
        nv = len(u) if t == TARGET else th5.filter(pl.col("term") == t).height
        print(
            f"| {t} | {nv:,} | {len(u):,} | {sum(hits[t].values()):,} | {distinct_counted(u):,} "
            f"| {multi_year_bibs(u)} | {ndc_counts(u, t, SPAN).get('none', 0)} |"
        )

    print("\n## 表記の内訳（図書、のべ）")
    _head(
        "語",
        "表記",
        "API が返した行",
        "本題名に表記がある行",
        "数えた行",
        "異なる書誌",
        "2023–2025",
    )
    for t in STAGE5_TERMS:
        for v in STAGE5_VARIANTS[t]:
            vr = th5.filter((pl.col("term") == t) & (pl.col("variant") == v))
            cnt = vr.filter(pl.col("counted"))
            print(
                f"| {t} | {v} | {vr.height:,} | {int(vr['in_title'].sum()):,} | {cnt.height:,} "
                f"| {cnt['bib_id'].n_unique():,} "
                f"| {cnt.filter(pl.col('year').is_between(*RECENT)).height} |"
            )
    multi = Counter(r.term for r in tr5 if len(r.counted_variants) > 1)
    print(
        "同じ年の同じ書誌が 2 つ以上の表記で数えられた数: "
        + ("、".join(f"{t} {multi[t]}" for t in STAGE5_TERMS if multi[t]) or "なし")
    )

    # ---- 年別
    rates = {t: per_100k(hits[t], total) for t in ALL_TERMS}
    print("\n## 年別の冊数（hits / api_hits、図書）")
    print("| 年 | " + " | ".join(ALL_TERMS) + " | 図書の総数 |")
    print("|---|" + "---|" * (len(ALL_TERMS) + 1))
    for y in ys:
        cells = " | ".join(f"{hits[t][y]} / {api[t][y]}" for t in ALL_TERMS)
        print(f"| {y} | {cells} | {total[y]:,} |")
    print("\n## 年別の比率（図書 10 万冊当たり）")
    print("| 年 | " + " | ".join(ALL_TERMS) + " |")
    print("|---|" + "---|" * len(ALL_TERMS))
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{rates[t][y]:.3f}" for t in ALL_TERMS) + " |")

    # ---- 語ごとの量（主・除いた版・文学と漫画だけ除いた版）
    ex = {t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=True), ys) for t in ALL_TERMS}
    ex_l = {
        t: year_counts(drop_classes(unit[t], LIT_MANGA, drop_none=False), ys) for t in ALL_TERMS
    }
    versions: tuple[tuple[str, dict[str, dict[int, int]]], ...] = (
        ("主（全部を入れた版）", hits),
        ("除いた版（文学 90〜99・72・NDC 無しを除く。分母は主と同じ）", ex),
        ("文学・漫画だけ除いた版（NDC 無しは残す。分母は主と同じ）", ex_l),
    )
    print(
        f"\n（以下の表の注: ［少］= 最大の年の冊数が {LOW_PEAK} 未満、倍率の［少］= 基準期の冊数が "
        f"{MIN_BASE_COUNT} 未満、［左側の打ち切り］= 最大の年が 2000 年）"
    )
    for name, src in versions:
        for vname, recent, end in (
            ("2025 年まで、2025 年は暫定", RECENT, SPAN[1]),
            ("2024 年まで", RECENT_2024, END_2024),
        ):
            print(f"\n## 語ごとの量: {name}、{vname}")
            _head(
                "語",
                f"計の冊数（2000–{end}）",
                "基準期の冊数",
                f"{_p(recent)} の冊数",
                "最大の年",
                "最大の年の比率（冊数）",
                "基準期の平均比率",
                f"{_p(recent)} の平均比率",
                "頂点比",
                "倍率",
            )
            for t in ALL_TERMS:
                r = per_100k(src[t], total)
                pk = peak_ratio(r, recent=recent, span=(SPAN[0], end))
                bn = _sum(src[t], BASE)
                print(
                    f"| {t} | {_sum(src[t], (SPAN[0], end))} | {bn} | {_sum(src[t], recent)} "
                    f"| {_peak_cell(pk, src[t])} | {pk.max_rate:.3f}（{src[t][pk.max_year]}） "
                    f"| {period_mean(r, BASE):.3f} | {pk.recent_mean:.3f} | {_f(pk.ratio)} "
                    f"| {_mult_cell(period_ratio(r, recent, BASE), bn)} |"
                )
    peaks = {t: peak_ratio(rates[t]) for t in ALL_TERMS}
    print("\n参考: 主で、比率が最大の年の 0.9 倍以上の年")
    for t in ALL_TERMS:
        print(f"- {t}: " + "、".join(str(y) for y in near_peak_years(rates[t], peaks[t])))
    print("\n## 年別の冊数: 除いた版 / 文学・漫画だけ除いた版")
    print("| 年 | " + " | ".join(ALL_TERMS) + " |")
    print("|---|" + "---|" * len(ALL_TERMS))
    for y in ys:
        print(f"| {y} | " + " | ".join(f"{ex[t][y]} / {ex_l[t][y]}" for t in ALL_TERMS) + " |")

    # ---- 初出の版
    print("\n## 初出の版（異なる書誌を最初の検索した年に 1 回。分母は同じ）")
    _head(
        "語", "計（主 → 初出）", "最大の年（主 → 初出）", "倍率（主 → 初出）", "数え方で変わった点"
    )
    peaks_first: dict[str, Peak] = {}
    for t in ALL_TERMS:
        fc = first_year_counts(unit[t], ys)
        fr = per_100k(fc, total)
        pf = peak_ratio(fr)
        peaks_first[t] = pf
        cut = (SPAN[0], END_2024)
        m, mf = period_ratio(rates[t], RECENT, BASE), period_ratio(fr, RECENT, BASE)
        why = count_shift(
            peaks[t],
            pf,
            peak_ratio(rates[t], recent=RECENT_2024, span=cut),
            peak_ratio(fr, recent=RECENT_2024, span=cut),
            m,
            mf,
        )
        print(
            f"| {t} | {sum(hits[t].values())} → {sum(fc.values())} "
            f"| {peaks[t].max_year} → {pf.max_year} | {_f(m)} → {_f(mf)} "
            f"| {'、'.join(why) or '変わらない'} |"
        )

    print("\n## 比率が最大の年（版ごと。括弧は冊数）")
    names = ("主", "初出", "除いた版", "文学・漫画だけ除いた版")
    firsts = {t: first_year_counts(unit[t], ys) for t in ALL_TERMS}
    _head("語", *[f"{n}{e}" for n in names for e in ("", "、2024 年まで")], "主と違う版")
    for t in ALL_TERMS:
        cols: list[str] = []
        diff: list[str] = []
        for vn, ser in zip(names, (hits[t], firsts[t], ex[t], ex_l[t]), strict=True):
            for cut_name, end in (("", SPAN[1]), ("、2024 年まで", END_2024)):
                my = peak_ratio(
                    per_100k(ser, total), span=(SPAN[0], end), recent=(RECENT[0], end)
                ).max_year
                cols.append(f"{my}（{ser[my]}）")
                if my != peaks[t].max_year:
                    diff.append(f"{vn}{cut_name} {my}")
        print(f"| {t} | " + " | ".join(cols) + f" | {'／'.join(diff) or 'なし'} |")

    # ---- NDC
    print("\n## NDC 2 桁の内訳（主の数えた行、のべ。上位 3 綱と、分類のある行に占める割合）")
    _head("語", f"全期間 {_p(SPAN)}", "分類なし", f"{_p(RECENT)}", f"分類なし（{_p(RECENT)}）")
    for t in ALL_TERMS:
        ca, cr = ndc_counts(unit[t], t, SPAN), ndc_counts(unit[t], t, RECENT)
        print(
            f"| {t} | {_ndc_cell(ca, 3)} | {ca.get('none', 0)} "
            f"| {_ndc_cell(cr, 3)} | {cr.get('none', 0)} |"
        )
    print("\n除いた行の内訳（文学 90〜99 / 72 / NDC 無し / 数えた行）")
    _head("語", *[_p(p) for p in PERIODS])
    for t in ALL_TERMS:
        row_cells = []
        for p in PERIODS:
            c = ndc_counts(unit[t], t, p)
            lit = sum(n for k, n in c.items() if k in LITERATURE)
            row_cells.append(f"{lit} / {c.get('72', 0)} / {c.get('none', 0)} / {sum(c.values())}")
        print(f"| {t} | " + " | ".join(row_cells) + " |")

    print(f"\n## 題名の例（8 語。sha256 の順に {N_EXAMPLES} 件。検索した年・NDC・本題名）")
    print(TITLE_NOTE)
    for t in STAGE5_TERMS:
        print(f"\n### {t}")
        for e in examples(tr5, t, N_EXAMPLES):
            print(f"- {e.year}・{e.ndc2 or '分類なし'}・{_clean(e.title)}")

    # ---- 題名の規則
    print("\n## 題名の規則（値を見た後に作った規則。立場を判定しない。兆しの裏づけにはならない）")
    print(
        "文字列: " + "、".join(DOUBT_STRINGS) + "（本題名の部分一致。「疑問」「罪悪感」なども拾う）"
    )
    tr4 = term_rows(
        th4.filter(
            (pl.col("corpus") == "books") & pl.col("term").is_in(list(RULE_STAGE4_TERMS))
        ).iter_rows(named=True)
    )
    rule_unit: dict[str, list[Mapping[str, object]]] = {TARGET: unit[TARGET]}
    for t in RULE_STAGE4_TERMS:
        rule_unit[t] = [r.as_dict() for r in tr4 if r.term == t]
    rule_n = {t: mart(t, "hits") for t in RULE_TERMS}
    for t in RULE_TERMS:
        if year_counts(rule_unit[t], ys) != rule_n[t]:
            msg = f"{t}: counted rows differ from mart hits"
            raise ValueError(msg)
    mr = {t: rule_hits(rule_unit[t]) for t in RULE_TERMS}
    matched = {t: year_counts(mr[t], ys) for t in RULE_TERMS}
    all_rows = rule_hits(r for t in RULE_TERMS for r in rule_unit[t])
    all_m = year_counts(all_rows, ys)
    all_n = year_counts((r for t in RULE_TERMS for r in rule_unit[t]), ys)
    print("\n### 語ごと・年ごと（当たった冊数 / 題名に語を含む冊数。合計は語をまたいで 1 回）")
    print("| 年 | " + " | ".join(RULE_TERMS) + " | 8 語の合計 |")
    print("|---|" + "---|" * (len(RULE_TERMS) + 1))
    for y in ys:
        cells = " | ".join(f"{matched[t][y]} / {rule_n[t][y]}" for t in RULE_TERMS)
        print(f"| {y} | {cells} | {all_m[y]} / {all_n[y]} |")
    print("\n### 期間別（当たった冊数 / 題名に語を含む冊数（割合））")
    _head("語", *[_p(p) for p in PERIODS], "当たった異なる書誌")
    for t in RULE_TERMS:
        print(
            f"| {t} | "
            + " | ".join(_pair_table(matched[t], rule_n[t], p) for p in PERIODS)
            + f" | {distinct_counted(mr[t])} |"
        )
    print(
        "| 8 語の合計 | "
        + " | ".join(_pair_table(all_m, all_n, p) for p in PERIODS)
        + f" | {distinct_counted(all_rows)} |"
    )
    print(
        "\n### どの文字列で当たったか（2000–2025 年、のべ。2 つ以上に当たる題名はそれぞれに数える）"
    )
    _head("語", *DOUBT_STRINGS, "当たった冊数", "2 つ以上に当たった冊数")
    for name, rs in (*((t, mr[t]) for t in RULE_TERMS), ("8 語の合計", all_rows)):
        sc = string_counts(rs)
        two = sum(1 for r in rs if len(matched_strings(str(r["title"]))) > 1)
        print(
            f"| {name} | "
            + " | ".join(str(sc[s]) for s in DOUBT_STRINGS)
            + f" | {len(rs)} | {two} |"
        )
    print(
        f"\n### 当たった題名の例（語ごとに sha256 の順に {N_EXAMPLES} 件。年・NDC・文字列・本題名）"
    )
    print(TITLE_NOTE)
    for t in RULE_TERMS:
        cand = [
            TermRow(
                "books",
                t,
                int(str(r["year"])),
                str(r["bib_id"]),
                str(r["title"]),
                _ndc(r),
                True,
                True,
                (),
                (),
            )
            for r in mr[t]
        ]
        print(f"- {t}（{len(cand)} 冊）")
        for e in examples(cand, t, N_EXAMPLES):
            print(
                f"  - {e.year}・{e.ndc2 or '分類なし'}・{'／'.join(matched_strings(e.title))}・"
                f"{_clean(e.title)}"
            )

    print("\n### 値を見た後に足した: 当たった題名のうち、次の語を含む冊数（文字列の一致だけ）")
    _head("8 語の合計のうち", *[_p(p) for p in PERIODS])
    for w in INCIDENTAL:
        print(
            f"| {w} | "
            + " | ".join(str(titles_with_any(all_rows, (w,), p)) for p in PERIODS)
            + " |"
        )
    inc = [titles_with_any(all_rows, INCIDENTAL, p) for p in PERIODS]
    print("| 上のどれか | " + " | ".join(str(n) for n in inc) + " |")
    print(
        "| どれも含まない | "
        + " | ".join(str(_sum(all_m, p) - n) for p, n in zip(PERIODS, inc, strict=True))
        + " |"
    )
    print(
        "| どれも含まない / 題名に語を含む冊数（割合） | "
        + " | ".join(
            f"{k} / {m:,}（{_share(k, m)}）"
            for k, m in (
                (_sum(all_m, p) - i, _sum(all_n, p)) for p, i in zip(PERIODS, inc, strict=True)
            )
        )
        + " |"
    )
    rest = [
        f"{r['year']} {t}（{'／'.join(matched_strings(str(r['title'])))}）"
        for t in RULE_TERMS
        for r in mr[t]
        if not any(w in str(r["title"]) for w in INCIDENTAL)
    ]
    print("どれも含まないもの（年・語・当たった文字列）: " + "、".join(sorted(rest)))
    rep_t = repeated_titles(all_rows)
    print(
        f"当たった異なる書誌 {distinct_counted(all_rows)}、異なる本題名（完全一致） "
        f"{len({str(r['title']) for r in all_rows})}。同じ本題名で書誌が違うものの検索した年: "
        + ("、".join("・".join(str(y) for y in g) for g in rep_t) or "なし")
    )

    # ---- 予想
    print("\n## 設計者の予想との照合（判定ではない。方法の 5）")
    print(
        f"\n### (a) 年 0〜数件（どの年も {FEW_MAX} 冊以下）で、2020 年以降に少し多い"
        f"（{_p(AFTER)} の平均比率 > {_p(BEFORE)} の平均比率）"
    )
    _head(
        "語",
        "年の最大の冊数",
        "(a1) 年 5 冊以下",
        f"平均比率 {_p(BEFORE)}",
        f"平均比率 {_p(AFTER)}",
        "(a2) 2020 年以降が多い",
        f"冊数 {_p(BEFORE)}（年平均）",
        f"冊数 {_p(AFTER)}（年平均）",
        f"平均比率 {_p(AFTER_2024)}",
        "(a2) 2024 年まで",
    )
    for t in FEW_TERMS:
        r = rates[t]
        nb, na = _sum(hits[t], BEFORE), _sum(hits[t], AFTER)
        print(
            f"| {t} | {max(hits[t].values())} | {said(pred_few(hits[t]))} "
            f"| {period_mean(r, BEFORE):.3f} | {period_mean(r, AFTER):.3f} | {said(pred_more(r))} "
            f"| {nb}（{nb / 20:.2f}） | {na}（{na / 6:.2f}） | {period_mean(r, AFTER_2024):.3f} "
            f"| {said(pred_more(r, AFTER_2024))} |"
        )
    print(f"\n### (b) 「{LISTEN_TERM}」は {LISTEN_YEAR} 年に最大")
    _head("版", "最大の年", "冊数", f"{LISTEN_YEAR} 年の比率（冊数）", "照合")
    t = LISTEN_TERM
    fc = first_year_counts(unit[t], ys)
    for name, ser, end in (
        ("主", hits[t], SPAN[1]),
        ("主、2024 年まで", hits[t], END_2024),
        ("初出の版", fc, SPAN[1]),
        ("除いた版", ex[t], SPAN[1]),
        ("文学・漫画だけ除いた版", ex_l[t], SPAN[1]),
    ):
        r = per_100k(ser, total)
        my = peak_ratio(r, span=(SPAN[0], end), recent=(2023, end)).max_year
        print(
            f"| {name} | {my} | {ser[my]} | {r[LISTEN_YEAR]:.3f}（{ser[LISTEN_YEAR]}） "
            f"| {said(my == LISTEN_YEAR)} |"
        )
    print(
        "\n### (c) 「沈黙」「待つ」: 文学が大半（分類のある行の 0.5 超）、除いた版の倍率が "
        "2/3 以上 1.5 以下"
    )
    _head(
        "語",
        "文学 90〜99 / 分類のある行",
        "(c1) 大半",
        "倍率（除いた版）",
        "(c2) 除いた版",
        "倍率（除いた版、2024 年まで）",
        "照合",
        "倍率（文学・漫画だけ除いた版）",
        "照合",
        "倍率（主）",
    )
    for t in LIT_TERMS:
        k, n = class_share(ndc_counts(unit[t], t, SPAN), LITERATURE)
        rx, rl = per_100k(ex[t], total), per_100k(ex_l[t], total)
        m1, m2 = period_ratio(rx, RECENT, BASE), period_ratio(rx, RECENT_2024, BASE)
        m3 = period_ratio(rl, RECENT, BASE)
        print(
            f"| {t} | {k} / {n}（{_share(k, n)}） | {said(pred_majority(k, n))} "
            f"| {_f(m1)} | {said(pred_flat(m1))} | {_f(m2)} | {said(pred_flat(m2))} "
            f"| {_f(m3)} | {said(pred_flat(m3))} | {_f(period_ratio(rates[t], RECENT, BASE))} |"
        )

    print("\n値を見た後に足した（方法の 10）: 文学 90〜99 と 72 を合わせた割合（分類のある行）")
    for t in LIT_TERMS:
        for p in (SPAN, BASE, RECENT):
            k, n = class_share(ndc_counts(unit[t], t, p), LIT_MANGA)
            print(f"- {t} {_p(p)}: {k} / {n}（{_share(k, n)}）")

    # ---- 重なり
    print("\n## 語の重なり（図書、同じ検索した年の同じ書誌）")
    combo: dict[tuple[int, str], set[str]] = defaultdict(set)
    for t in ALL_TERMS:
        for u_row in unit[t]:
            if u_row["counted"]:
                combo[(int(str(u_row["year"])), str(u_row["bib_id"]))].add(t)
    cc = Counter("+".join(x for x in ALL_TERMS if x in s) for s in combo.values() if len(s) > 1)
    print(
        "2 語以上で数えた (年, 書誌): "
        + (
            "、".join(f"{k} {n}" for k, n in sorted(cc.items(), key=lambda kv: (-kv[1], kv[0])))
            or "なし"
        )
    )

    # ---- 図
    fd: Path = args.fig_dir
    rates_ex = {t: per_100k(ex[t], total) for t in ALL_TERMS}
    fig_rates(rates, rates_ex, hits, peaks, fd / "r10_rates.png")
    order = [TARGET, *by_peak(peaks, STAGE5_TERMS)]
    fig_heatmap(order, rates, hits, peaks, fd / "r10_relative_heatmap.png")
    fig_rule(matched, rule_n, fd / "r10_title_rule.png")
    print("\n図:", ", ".join(p.name for p in sorted(fd.glob("r10_*.png"))))


if __name__ == "__main__":
    main()
