"""R5: 「治安が悪くなった」という認識と、人口当たり刑法犯認知件数の 10 年の増減（H6、記述のみ）。

事前登録: design/themes/crime-japan.md の H6（2026-11-28）と「仕様の明確化（2026-11-29）」。
  H6 は設計者が概数を知った上で立てた。仕様の明確化は (i) の値と (ii) の系列（R1）を見た後。
  (i)  各調査が公表した「悪くなった」の小計（worse_total）。
  (ii) 調査年 Y に対し、人口 10 万人当たり刑法犯認知件数の (Y − 1) ÷ (Y − 11) − 1。
       感度: Y ÷ (Y − 10) − 1（判定に使わない）。
  系列 (A) 内閣府の面接調査 4 回、(B) 警察庁のインターネット調査 5 回。それぞれで:
       (i) > 50% の時点のうち、(ii) <= −10% の時点が過半なら整合、(ii) > 0 の時点が過半なら不支持、
       どちらでもなければ「どちらとも言えない」。
  事前登録外の選択（report に記載）: 「過半」は半数を超えること（ちょうど半数は過半でない）。
  別掲（判定なし）: 内閣府 令和 3 年 12 月調査（cao_mail）、「よくなった」の小計、時点間の向き、
       直前 1 年の変化率（探索的）、単純無作為抽出を仮定した区間の幅（参考）。
  H6b（記述のみ）: 内閣府 2004・2006・2012 年の外国人に関する理由の割合と、外国人の刑法犯検挙人員。
  H6c: 未実施。

決定的スクリプト。入力は data/marts/crime_japan_panel.parquet、
data/staged/survey/chian_perception.parquet、data/staged/survey/chian_reasons.parquet。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_r5_perception \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（window, decade_change, judge_h6, perception_points, steps, pearson, srs_halfwidth,
base_matches_worse）は tests/test_analysis_r5.py で検証する。人口当たり・比の計算と図の様式は R1、
外国人の検挙人員の取り出しは R2 の関数を使う。
"""

from __future__ import annotations

import argparse
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from theme_crime_japan.analysis.a20261129_r1_trend import (
    _DIGITS,
    INK,
    MUTED,
    SERIES,
    _plt,
    _style,
    _thousands,
    change,
    national_recognized,
    per_100k,
    population_total,
)
from theme_crime_japan.analysis.a20261129_r2_foreign import add, annual

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

SPAN = 10
MAIN_LAG = 1  # (ii) = (Y − 1) ÷ (Y − 11) − 1
SENS_LAG = 0  # 感度 = Y ÷ (Y − 10) − 1
ABOVE = 50.0  # (i) がこれを超える時点を数える（%）
DECREASE = -0.10  # (ii) がこれ以下なら「減少」
JUDGED = ("cao_interview", "npa_internet")
SERIES_LABEL = {
    "cao_interview": "(A) 内閣府 面接調査",
    "cao_mail": "内閣府 令和 3 年 12 月調査（方法が異なる、別掲）",
    "npa_internet": "(B) 警察庁 インターネット調査",
}
SERIES_STYLE = {  # 色・マーカーを系列で分ける。系列の間は線で繋がない
    "cao_interview": (SERIES[0], "o"),
    "cao_mail": ("#5d5d5d", "D"),
    "npa_internet": (SERIES[1], "s"),
}
H6B_YEARS = (2004, 2006, 2012)
NPA = "npa_hanzai_tokei"
SOURCE_TEXT = (
    "内閣府世論調査「治安に関する世論調査」各回、警察庁「令和 3〜7 年の犯罪情勢」、"
    "警察白書 平成 30 年版、警察庁「犯罪統計書」、法務省「犯罪白書」、"
    "総務省統計局「人口推計」（e-Stat）を加工して作成"
)


# ---- pure helpers -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    series: str
    survey_year: int
    worse_total: float  # (i)、%
    change: float  # (ii)、+0.1 = 10% 増


@dataclass(frozen=True)
class H6Result:
    series: str
    n: int  # 時点の数
    n_above: int  # (i) > 50% の時点
    n_decrease: int  # そのうち (ii) <= −10%
    n_increase: int  # そのうち (ii) > 0
    verdict: str


def window(survey_year: int, lag: int = MAIN_LAG, span: int = SPAN) -> tuple[int, int]:
    """(ii) の起点の年と終点の年。主仕様は (Y − 11, Y − 1)、lag = 0 で (Y − 10, Y)。"""
    end = survey_year - lag
    return end - span, end


def decade_change(rate: Mapping[int, float], survey_year: int, lag: int = MAIN_LAG) -> float:
    """終点 ÷ 起点 − 1。年が欠ければ ValueError、定義の断絶をまたげば ValueError（R1 の ratio）。"""
    base, end = window(survey_year, lag)
    missing = [y for y in (base, end) if y not in rate]
    if missing:
        msg = f"survey {survey_year}: rate missing years {missing}"
        raise ValueError(msg)
    return change(rate, base, end)


def judge_h6(points: Sequence[Point]) -> H6Result:
    """1 系列の判定。「過半」は半数を超えること。系列が混ざる・重複・nan は ValueError。"""
    if not points:
        msg = "no points"
        raise ValueError(msg)
    names = {p.series for p in points}
    if len(names) != 1:
        msg = f"judge_h6 takes one series, got {sorted(names)}"
        raise ValueError(msg)
    years = [p.survey_year for p in points]
    if len(set(years)) != len(years):
        msg = f"duplicate survey_year in {years}"
        raise ValueError(msg)
    if any(math.isnan(p.change) or math.isnan(p.worse_total) for p in points):
        msg = "nan in points"
        raise ValueError(msg)
    above = [p for p in points if round(p.worse_total, _DIGITS) > ABOVE]
    dec = sum(1 for p in above if round(p.change, _DIGITS) <= DECREASE)
    inc = sum(1 for p in above if round(p.change, _DIGITS) > 0)
    if not above:
        verdict = "判定不能"
    elif 2 * dec > len(above):
        verdict = "整合"
    elif 2 * inc > len(above):
        verdict = "不支持"
    else:
        verdict = "どちらとも言えない"
    return H6Result(names.pop(), len(points), len(above), dec, inc, verdict)


def perception_points(
    survey: pl.DataFrame, series: str, rate: Mapping[int, float], lag: int = MAIN_LAG
) -> list[Point]:
    """1 系列の (i)(ii)。survey_year 順。行が無い・worse_total が NULL なら ValueError。"""
    sub = survey.filter(pl.col("series") == series).sort("survey_year")
    if sub.height == 0:
        msg = f"{series}: no rows"
        raise ValueError(msg)
    out: list[Point] = []
    for r in sub.iter_rows(named=True):
        if r["worse_total"] is None:
            msg = f"{series} {r['survey_year']}: worse_total is NULL"
            raise ValueError(msg)
        y = int(r["survey_year"])
        out.append(Point(series, y, float(r["worse_total"]), decade_change(rate, y, lag)))
    return out


def steps(points: Sequence[Point]) -> list[tuple[int, int, float, float, bool | None]]:
    """隣り合う時点の (年0, 年1, Δ(i) ポイント, Δ(ii), 同じ向きか)。変化が 0 なら None。"""
    out: list[tuple[int, int, float, float, bool | None]] = []
    for a, b in itertools.pairwise(points):
        di = round(b.worse_total - a.worse_total, _DIGITS)
        dc = round(b.change - a.change, _DIGITS)
        same = None if di == 0 or dc == 0 else (di > 0) == (dc > 0)
        out.append((a.survey_year, b.survey_year, di, dc, same))
    return out


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    """ピアソンの相関係数（記述のみ）。分散が 0 なら nan。"""
    if len(xs) != len(ys):
        msg = "length mismatch"
        raise ValueError(msg)
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return math.nan
    return sxy / math.sqrt(sxx * syy)


def srs_halfwidth(p_pct: float, n: int) -> float:
    """単純無作為抽出を仮定した 95% 区間の半幅（ポイント）= 1.96 √(p(1 − p)/n) × 100。"""
    if n <= 0:
        msg = "n must be positive"
        raise ValueError(msg)
    p = p_pct / 100.0
    return 1.96 * math.sqrt(p * (1.0 - p) / n) * 100.0


def base_matches_worse(base_n: int, n: int, worse_total: float, tol: float = 0.1) -> bool:
    """理由の表の分母（「悪くなった」の人数）÷ 有効回収数 が公表の小計と ±tol ポイントで合うか。"""
    return abs(base_n / n * 100.0 - worse_total) <= tol + 1e-9


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    survey = pl.read_parquet(data_dir / "staged" / "survey" / "chian_perception.parquet")
    reasons = pl.read_parquet(data_dir / "staged" / "survey" / "chian_reasons.parquet")
    return panel, survey, reasons


def _month_x(period: str) -> float:
    """survey_period（'2006-12-14/…' や '2012-07'）の開始月を、図の横軸用の小数の年にする。"""
    y, m = period.split("/")[0].split("-")[:2]
    return int(y) + (int(m) - 0.5) / 12.0


# ---- figures -------------------------------------------------------------------------------------


def fig_perception(
    pts: Mapping[str, Sequence[Point]],
    xs: Mapping[tuple[str, int], float],
    verdicts: Mapping[str, str],
    path: Path,
) -> None:
    """上段 (i)、下段 (ii)。系列ごとに色・マーカーを分け、線で繋がない。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 7.0), sharex=True)
    for series, ps in pts.items():
        color, marker = SERIES_STYLE[series]
        label = SERIES_LABEL[series]
        if series in verdicts:
            label += (
                f"（n = {len(ps)} 回、判定: {verdicts[series]}"
                "。10 年の比 × 水準、既知の値への当てはめ）"
            )
        else:
            label += f"（n = {len(ps)} 回、判定なし）"
        x = [xs[(series, p.survey_year)] for p in ps]
        axes[0].scatter(
            x, [p.worse_total for p in ps], color=color, marker=marker, s=34, label=label, zorder=3
        )
        axes[1].scatter(x, [p.change * 100 for p in ps], color=color, marker=marker, s=34, zorder=3)
        for xi, p in zip(x, ps, strict=True):
            # 既定は点の上。cao_mail は右、警察庁 2021 年は (ii) が隣と重なるので左に置く
            top = (8, -3, "left") if series == "cao_mail" else (0, 6, "center")
            bottom = {
                "cao_mail": (0, -12, "center"),
                "npa_internet": (-7, -3, "right") if p.survey_year == 2021 else (0, 6, "center"),
            }.get(series, (0, 6, "center"))
            for ax, val, text, (dx, dy, ha) in (
                (axes[0], p.worse_total, f"{p.worse_total:.1f}", top),
                (axes[1], p.change * 100, f"{p.change:+.1%}", bottom),
            ):
                ax.annotate(
                    text,
                    (xi, val),
                    xytext=(dx, dy),
                    textcoords="offset points",
                    fontsize=6.5,
                    color=color,
                    ha=ha,
                )
    ax = axes[0]
    ax.axhline(ABOVE, color=MUTED, linewidth=0.7, linestyle="--")
    ax.set_ylim(0, 100)
    ax.set_ylabel("(i)「悪くなった」の小計（%）", fontsize=8, color=INK)
    ax.set_title(
        "「ここ 10 年で日本の治安は悪くなった」の割合と、件数の直前 10 年の変化率",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax.legend(fontsize=7, frameon=False, loc="lower left")
    _style(ax)
    ax = axes[1]
    ax.axhline(0, color=MUTED, linewidth=0.7)
    ax.axhline(DECREASE * 100, color=MUTED, linewidth=0.7, linestyle="--")
    ax.set_ylim(-80, 70)
    ax.set_ylabel(
        "(ii) 人口 10 万人当たり刑法犯認知件数の\n(Y−1) ÷ (Y−11) − 1（%）", fontsize=8, color=INK
    )
    ax.set_xlabel("調査の開始月（Y = 開始月の暦年）", fontsize=8, color=INK)
    ax.set_xlim(2002.5, 2026.5)
    _style(ax)
    fig.text(
        0.01,
        0.045,
        "破線: 上段 50%、下段 −10%（判定の閾値）。"
        "系列ごとに調査方法・母集団が違い、水準を比べない。"
        "内閣府は 2012 年から「どちらともいえない」が無く、\n2017 年から 18 歳以上。"
        "警察庁はインターネット調査（15 歳以上、割付標本）で 2021 年は参考値。"
        "(i) は手入力表（内閣府 4 回の選択肢別のみ警察白書と機械照合）。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_scatter(pts: Mapping[str, Sequence[Point]], path: Path) -> None:
    """横軸 (ii)、縦軸 (i)。点に調査年を付ける。回帰線は引かない。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.0, 5.0))
    for series, ps in pts.items():
        color, marker = SERIES_STYLE[series]
        ax.scatter(
            [p.change * 100 for p in ps],
            [p.worse_total for p in ps],
            color=color,
            marker=marker,
            s=38,
            label=f"{SERIES_LABEL[series]}（n = {len(ps)}）",
            zorder=3,
        )
        for p in ps:
            off = {
                ("npa_internet", 2021): (6, -8),
                ("npa_internet", 2022): (-30, 2),
                ("cao_mail", 2021): (6, -9),
            }.get((series, p.survey_year), (6, 2))
            ax.annotate(
                str(p.survey_year),
                (p.change * 100, p.worse_total),
                xytext=off,
                textcoords="offset points",
                fontsize=7,
                color=color,
            )
    ax.axhline(ABOVE, color=MUTED, linewidth=0.7, linestyle="--")
    ax.axvline(0, color=MUTED, linewidth=0.7)
    ax.axvline(DECREASE * 100, color=MUTED, linewidth=0.7, linestyle="--")
    ax.set_xlim(-75, 65)
    ax.set_ylim(40, 95)
    ax.set_xlabel(
        "(ii) 人口 10 万人当たり刑法犯認知件数の (Y−1) ÷ (Y−11) − 1（%）", fontsize=8, color=INK
    )
    ax.set_ylabel("(i)「悪くなった」の小計（%）", fontsize=8, color=INK)
    ax.set_title(
        "調査ごとの (i) と (ii)（系列は線で繋がない。回帰線は引いていない）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax.legend(fontsize=7, frameon=False, loc="lower left")
    _style(ax)
    fig.text(
        0.01,
        0.065,
        "破線: 縦 −10%、横 50%（判定の閾値）。実線: 縦 0%。系列の間で (i) の水準は比べられない。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
    )
    src = SOURCE_TEXT.split("、警察白書")
    fig.text(
        0.01,
        0.012,
        f"出典: {src[0]}、\n警察白書{src[1]}",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_h6b(
    reasons: Sequence[tuple[int, str, float, float]],
    arrests: Mapping[str, Mapping[int, float]],
    path: Path,
) -> None:
    """左: 外国人に関する理由の割合（3 回、文言が違うので繋がない）。右: 外国人の刑法犯検挙人員。"""
    plt = _plt()
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 4.6), gridspec_kw={"width_ratios": [1, 1.5]})
    ax = axes[0]
    xs = list(range(len(reasons)))
    colors = [SERIES[2] if "不法滞在" in lab else SERIES[3] for _, lab, _, _ in reasons]
    ax.bar(xs, [s for _, _, s, _ in reasons], color=colors, width=0.6)
    for x, (_, _, s, all_) in zip(xs, reasons, strict=True):
        ax.annotate(
            f"{s:.1f}",
            (x, s),
            xytext=(0, 3),
            textcoords="offset points",
            fontsize=7,
            ha="center",
            color=INK,
        )
        ax.annotate(
            f"全回答者比\n約 {all_:.1f}",
            (x, s / 2),
            fontsize=6.3,
            ha="center",
            va="center",
            color="white",
        )
    ax.set_xticks(xs)
    ax.set_xticklabels(
        [
            f"{y}\n{'不法滞在者' if '不法滞在' in lab else '来日外国人\nによる犯罪'}"
            for y, lab, _, _ in reasons
        ],
        fontsize=7,
    )
    ax.set_ylim(0, 70)
    ax.set_ylabel("「悪くなった」と答えた人のうち選んだ割合（%、複数回答）", fontsize=7.5)
    ax.set_title("内閣府 面接調査: 外国人に関する理由", fontsize=9, color=INK, loc="left")
    _style(ax)
    ax = axes[1]
    for (name, ser), color in zip(arrests.items(), (SERIES[6], SERIES[1]), strict=True):
        ys = sorted(ser)
        ax.plot(ys, [ser[y] for y in ys], color=color, linewidth=1.6, label=name)
        for y in H6B_YEARS:
            ax.scatter([y], [ser[y]], color=color, s=18, zorder=3)
    for y in H6B_YEARS:
        ax.axvline(y, color=MUTED, linewidth=0.6, linestyle=":")
    ax.set_ylim(bottom=0)
    ax.set_xlim(1995.5, 2025.5)
    ax.yaxis.set_major_formatter(_thousands())
    ax.set_ylabel("刑法犯検挙人員（人）", fontsize=8)
    ax.set_xlabel("年（n = 30 年、1996–2025。点線 = 調査年）", fontsize=8)
    ax.set_title("外国人の刑法犯検挙人員（全国）", fontsize=9, color=INK, loc="left")
    ax.legend(fontsize=7, frameon=False, loc="lower left")
    _style(ax)
    fig.text(
        0.01,
        0.055,
        "左: 選択肢の文言が回で違う（2004 年「外国人の不法滞在者が増えたから」、2006・2012 年"
        "「来日外国人による犯罪が増えたから」）ので繋がない。\n"
        "全回答者比 = 割合 ×「悪くなった」の小計（導出値、丸めを含む）。手入力表で機械照合なし。"
        "右: 検挙人員は犯罪をした人の数ではない。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(
        0.01,
        0.015,
        "出典: 内閣府世論調査「治安に関する世論調査」平成 16・18 年、「治安に関する特別世論調査」"
        "平成 24 年、警察庁「犯罪統計書」を加工して作成",
        fontsize=6,
        color=MUTED,
        ha="left",
    )
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _srs_cell(series: str, worse_total: float, n: int) -> str:
    """参考の半幅。警察庁のインターネット調査は確率標本でないので数値を出さない。"""
    if series == "npa_internet":
        return f"—（確率標本でないため示さない。n = {n:,}）"
    return f"±{srs_halfwidth(worse_total, n):.1f}pt（n = {n:,}）"


# ---- main ----------------------------------------------------------------------------------------


def _pct(x: float) -> str:
    return f"{x:+.1%}"


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    panel, survey, reasons = load(args.data_dir)
    fig_dir: Path = args.fig_dir

    rec, src_of_year = national_recognized(panel)
    pop = population_total(panel)
    rate = per_100k(rec["penal_code"], pop)

    print("# R5 治安の認識と刑法犯認知件数の 10 年の増減（2026-11-29）")
    print(
        f"crime_japan_panel {panel.height} rows, chian_perception {survey.height} rows, "
        f"chian_reasons {reasons.height} rows"
    )
    keys = survey.select("series", "survey_year")
    if keys.unique().height != survey.height:
        msg = "chian_perception: (series, survey_year) is not unique"
        raise ValueError(msg)
    unknown = set(survey["series"].to_list()) - set(SERIES_LABEL)
    if unknown:
        msg = f"unknown series {sorted(unknown)}"
        raise ValueError(msg)

    # ---- データ
    print("\n## 調査（手入力表 staged/survey/chian_perception）")
    print(
        "| series | 調査年 Y | 期間 | 方法 | 母集団 | n "
        "| 悪くなった 小計 | よくなった 小計 | verified |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    xs: dict[tuple[str, int], float] = {}
    for r in survey.sort("series", "survey_year").iter_rows(named=True):
        xs[(r["series"], int(r["survey_year"]))] = _month_x(str(r["survey_period"]))
        print(
            f"| {r['series']} | {r['survey_year']} | {r['survey_period']} | {r['mode']} "
            f"| {r['population']} | {r['n']:,} | {r['worse_total']} | {r['better_total']} "
            f"| {r['verified']} |"
        )
    print("\n選択肢別（公表値、%）と、選択肢の和と公表の小計の差（ポイント）")
    print(
        "| series | Y | よくなった | どちらかといえばよくなった | どちらかといえば悪くなった "
        "| 悪くなった | どちらともいえない | わからない | 無回答 | 悪 和−小計 | 良 和−小計 |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in (
        survey.filter(pl.col("worse").is_not_null())
        .sort("series", "survey_year")
        .iter_rows(named=True)
    ):

        def c(v: object) -> str:
            return "–" if v is None else f"{v}"

        dw = r["somewhat_worse"] + r["worse"] - r["worse_total"]
        db = r["better"] + r["somewhat_better"] - r["better_total"]
        print(
            f"| {r['series']} | {r['survey_year']} | {c(r['better'])} | {c(r['somewhat_better'])} "
            f"| {c(r['somewhat_worse'])} | {c(r['worse'])} | {c(r['neither'])} "
            f"| {c(r['dont_know'])} | {c(r['no_answer'])} | {dw:+.1f} | {db:+.1f} |"
        )

    used = sorted(
        {
            y
            for r in survey.iter_rows(named=True)
            for lag in (MAIN_LAG, SENS_LAG)
            for y in window(int(r["survey_year"]), lag)
        }
    )
    print(
        f"\n(ii) に使う年: {used[0]}–{used[-1]} のうち {used}。source: "
        + ", ".join(f"{y} {src_of_year[y]}" for y in used if src_of_year[y] != NPA)
        + f"、それ以外は {NPA}"
    )

    # ---- 年次の率（(ii) の入力）
    print("\n## 人口 10 万人当たり刑法犯認知件数（(ii) の入力、R1 と同じ系列）")
    print("| 年 | source | 認知件数 | 総人口 | 人口 10 万人当たり |")
    print("|---|---|---|---|---|")
    for y in range(used[0], used[-1] + 1):
        print(
            f"| {y} | {src_of_year[y]} | {rec['penal_code'][y]:,.0f} | {pop[y]:,.0f} "
            f"| {rate[y]:,.2f} |"
        )

    # ---- (i)(ii) と判定
    pts = {s: perception_points(survey, s, rate) for s in SERIES_LABEL}
    sens = {s: perception_points(survey, s, rate, lag=SENS_LAG) for s in SERIES_LABEL}
    results = {s: judge_h6(pts[s]) for s in JUDGED}
    print("\n## H6 系列ごとの (i)(ii)")
    for s in SERIES_LABEL:
        print(f"\n### {SERIES_LABEL[s]}（series = {s}）")
        print(
            "| Y | (i) 悪くなった | (ii) 期間 | (ii) 値 | (ii) 区分 | 感度 期間 | 感度 値 "
            "| 参考 SRS 95% 半幅（内閣府のみ。単純無作為抽出を仮定。"
            "層化 2 段抽出には厳密には当てはまらない） |"
        )
        print("|---|---|---|---|---|---|---|---|")
        n_of = {
            int(r["survey_year"]): int(r["n"])
            for r in survey.filter(pl.col("series") == s).iter_rows(named=True)
        }
        for p, q in zip(pts[s], sens[s], strict=True):
            b, e = window(p.survey_year)
            bs, es = window(p.survey_year, SENS_LAG)
            cr = round(p.change, _DIGITS)
            cls = "減少（≤ −10%）" if cr <= DECREASE else ("増加（> 0）" if cr > 0 else "その間")
            print(
                f"| {p.survey_year} | {p.worse_total:.1f} | {e} ÷ {b} "
                f"| {rate[e]:,.1f} ÷ {rate[b]:,.1f} − 1 = {_pct(p.change)} | {cls} "
                f"| {es} ÷ {bs} | {_pct(q.change)} "
                f"| {_srs_cell(s, p.worse_total, n_of[p.survey_year])} |"
            )
        if s in results:
            res = results[s]
            print(
                f"\n判定: 時点 {res.n}、(i) > 50% の時点 {res.n_above}、"
                f"うち (ii) ≤ −10% {res.n_decrease}、"
                f"(ii) > 0 {res.n_increase} → **{res.verdict}**"
                "（過半 = 半数を超える。ちょうど半数は過半でない）"
            )
            sr = judge_h6(sens[s])
            print(
                f"感度（Y ÷ (Y−10) − 1、判定に使わない）: (i) > 50% {sr.n_above}、"
                f"≤ −10% {sr.n_decrease}、> 0 {sr.n_increase}"
            )
        else:
            print("\n判定なし（別掲）")

    # ---- 別掲: よくなった、時点間の向き、1 年の変化（探索的）
    print("\n## 別掲（判定なし）")
    print("\n### 「よくなった」の小計（%）")
    for s in SERIES_LABEL:
        sub = survey.filter(pl.col("series") == s).sort("survey_year")
        print(
            f"- {SERIES_LABEL[s]}: "
            + "、".join(
                f"{r['survey_year']} {r['better_total']}" for r in sub.iter_rows(named=True)
            )
        )

    print("\n### 時点間の向き: Δ(i)（ポイント）と Δ(ii)（ポイント）")
    for s in JUDGED:
        print(f"\n{SERIES_LABEL[s]}")
        print("| 時点 | Δ(i) | Δ(ii) | 同じ向きか |")
        print("|---|---|---|---|")
        for a, b, di, dc, same in steps(pts[s]):
            tag = "–" if same is None else ("同じ" if same else "逆")
            print(f"| {a}→{b} | {di:+.1f} | {dc * 100:+.1f} | {tag} |")
        xs_ = [p.change for p in pts[s]]
        ys_ = [p.worse_total for p in pts[s]]
        print(
            "相関係数（(i) と (ii)、記述のみ、検定なし）: "
            f"r = {pearson(xs_, ys_):+.3f}（n = {len(xs_)}）"
        )

    print("\n### 探索的（事前登録外）: 直前 1 年の変化率 (Y−1) ÷ (Y−2) − 1 と、Y 年 ÷ (Y−1) 年 − 1")
    print("| series | Y | (Y−1)÷(Y−2)−1 | Y÷(Y−1)−1 |")
    print("|---|---|---|---|")
    for s in SERIES_LABEL:
        for p in pts[s]:
            y = p.survey_year
            print(
                f"| {s} | {y} | {_pct(change(rate, y - 2, y - 1))} "
                f"| {_pct(change(rate, y - 1, y))} |"
            )

    # ---- H6b
    print("\n## H6b（記述のみ、判定なし）")
    years = tuple(range(1996, 2026))
    rai = annual(
        panel,
        category="penal_code",
        group="foreign_rainichi",
        metric="arrested_persons",
        source=NPA,
        years=years,
    )
    oth = annual(
        panel,
        category="penal_code",
        group="foreign_other",
        metric="arrested_persons",
        source=NPA,
        years=years,
    )
    tot = add(rai, oth, years)
    worse_of = {
        int(r["survey_year"]): (float(r["worse_total"]), int(r["n"]))
        for r in survey.filter(pl.col("series") == "cao_interview").iter_rows(named=True)
    }
    print(
        "| Y | 選択肢（文言のまま） | 分母 base_n | base_n ÷ n | 悪くなった 小計 | 割合 | "
        "全回答者比（導出） | 外国人 刑法犯検挙人員（来日＋その他） | うち来日 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    bars: list[tuple[int, str, float, float]] = []
    rs = reasons.sort("survey_year")
    if tuple(rs["survey_year"].to_list()) != H6B_YEARS:
        msg = f"chian_reasons years {rs['survey_year'].to_list()} != {H6B_YEARS}"
        raise ValueError(msg)
    for r in rs.iter_rows(named=True):
        y = int(r["survey_year"])
        w, n = worse_of[y]
        if not base_matches_worse(int(r["base_n"]), n, w):
            msg = f"{y}: base_n / n does not match worse_total"
            raise ValueError(msg)
        share = float(r["share_pct"])
        all_ = share * w / 100.0
        bars.append((y, str(r["reason_label"]), share, all_))
        print(
            f"| {y} | {r['reason_label']}（{r['rank_note']}） | {r['base_n']:,} "
            f"| {r['base_n'] / n * 100:.2f}% | {w} | {share} | 約 {all_:.1f} "
            f"| {tot[y]:,.0f} | {rai[y]:,.0f} |"
        )
    print(
        "検算: base_n ÷ n は 3 回とも公表の「悪くなった」小計と ±0.1 ポイントで一致"
        "（手入力表どうし）"
    )
    print("\n外国人の刑法犯検挙人員（人）の推移（R2 と同じ系列）")
    print("| 年 | 来日＋その他 | 来日 |")
    print("|---|---|---|")
    for y in (1996, 2000, 2002, 2003, 2004, 2005, 2006, 2010, 2011, 2012, 2017, 2021, 2025):
        print(f"| {y} | {tot[y]:,.0f} | {rai[y]:,.0f} |")
    print(
        "参考: 2004→2006 来日＋その他 "
        f"{_pct(tot[2006] / tot[2004] - 1)}、2006→2012 {_pct(tot[2012] / tot[2006] - 1)}；"
        f"来日 {_pct(rai[2006] / rai[2004] - 1)}、{_pct(rai[2012] / rai[2006] - 1)}"
    )
    print("\nH6c: 未実施（法務総合研究所 犯罪被害実態調査は機械可読の表を確認できていない）")

    # ---- figures
    fig_perception(pts, xs, {s: results[s].verdict for s in JUDGED}, fig_dir / "r5_perception.png")
    fig_scatter(pts, fig_dir / "r5_scatter.png")
    fig_h6b(
        bars,
        {"外国人（来日＋その他）": tot, "うち来日外国人": rai},
        fig_dir / "r5_h6b.png",
    )
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r5_*.png"))))


if __name__ == "__main__":
    main()
