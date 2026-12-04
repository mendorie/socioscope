"""note 記事用の図 3 枚（R3・R4・R5 の図と同じ数値で、表記だけ平易にしたもの）。

新しい推定はしない。数値は R3（a20261129_r3_standardized）・R4（a20261129_r4_prefecture）・
R5（a20261129_r5_perception）の読み込み・計算の関数を import して得る。
図の様式（色・フォント・余白）は R1 の _plt / _style と既存の図に合わせる。

  note_r5_perception.png  R5 の r5_perception.png と同じ点。判定・閾値・記号の表記を除く
  note_r3_ratios.png      R3 の r3_ratios.png のうち主仕様の 2 本（未調整の比・SIR）だけ
  note_r4_changes.png     R4 の長期差分（2012 → 2025）の散布図。件数の差と変化率の 2 パネル。
                          回帰線・係数・区間・県名なし

決定的スクリプト。入力は R3・R4・R5 と同じ（data/marts と data/staged）。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261129_note_figures \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（signed, prefecture_changes）は tests/test_analysis_note_figures.py で検証する。
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from theme_crime_japan.analysis import a20261129_r3_standardized as r3
from theme_crime_japan.analysis import a20261129_r4_prefecture as r4
from theme_crime_japan.analysis import a20261129_r5_perception as r5
from theme_crime_japan.analysis.a20261129_r1_trend import (
    INK,
    MUTED,
    SERIES,
    _plt,
    _style,
    national_recognized,
    per_100k,
    population_total,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

R5_LABEL = {
    "cao_interview": "内閣府 面接調査（4 回）",
    "cao_mail": "内閣府 令和 3 年 12 月調査（方法が異なる）",
    "npa_internet": "警察庁 インターネット調査（5 回）",
}
R3_CRUDE = "年齢と男女を揃えない比"
R3_ADJUSTED = "年齢と男女だけを揃えた比"


# ---- pure helpers -------------------------------------------------------------------------------


def signed(v: float, digits: int = 3) -> str:
    """負号を U+2212（−）で書いた小数。正は符号なし。"""
    s = f"{v:.{digits}f}"
    return s.replace("-", "−")


@dataclass(frozen=True)
class Changes:
    units: tuple[str, ...]
    dx: np.ndarray  # 外国人比率の変化（ポイント）
    dy: np.ndarray  # 人口 10 万人当たり刑法犯認知件数の変化（件）
    y0: np.ndarray  # 起点の年の認知件数率
    pct: np.ndarray  # dy ÷ y0 × 100（%）


def prefecture_changes(df: pl.DataFrame, base: int, end: int, units: Sequence[str]) -> Changes:
    """R4 の long_difference で起点 → 終点の変化を units の順に並べる。起点の率が 0 なら止まる。"""
    dx = r4.long_difference(df, "x", base, end)
    dy = r4.long_difference(df, "y_penal_code", base, end)
    y0m = dict(df.filter(pl.col("year") == base).select("unit", "y_penal_code").iter_rows())
    y0 = np.array([y0m[u] for u in units], dtype=float)
    if (y0 == 0).any():
        msg = "base-year rate is zero"
        raise ValueError(msg)
    dyv = np.array([dy[u] for u in units], dtype=float)
    return Changes(
        units=tuple(units),
        dx=np.array([dx[u] for u in units], dtype=float),
        dy=dyv,
        y0=y0,
        pct=dyv / y0 * 100,
    )


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1])


# ---- figures -------------------------------------------------------------------------------------


def fig_r5(
    pts: Mapping[str, Sequence[r5.Point]], xs: Mapping[tuple[str, int], float], path: Path
) -> None:
    """R5 の fig_perception と同じ点・同じ位置のラベル。判定の閾値の破線と記号は描かない。"""
    plt = _plt()
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 7.0), sharex=True)
    for series, ps in pts.items():
        color, marker = r5.SERIES_STYLE[series]
        x = [xs[(series, p.survey_year)] for p in ps]
        axes[0].scatter(
            x,
            [p.worse_total for p in ps],
            color=color,
            marker=marker,
            s=34,
            label=R5_LABEL[series],
            zorder=3,
        )
        axes[1].scatter(x, [p.change * 100 for p in ps], color=color, marker=marker, s=34, zorder=3)
        for xi, p in zip(x, ps, strict=True):
            top = (8, -3, "left") if series == "cao_mail" else (0, 6, "center")
            bottom = {
                "cao_mail": (0, -12, "center"),
                "npa_internet": (-7, -3, "right") if p.survey_year == 2021 else (0, 6, "center"),
            }.get(series, (0, 6, "center"))
            for ax, val, text, (dx, dy, ha) in (
                (axes[0], p.worse_total, f"{p.worse_total:.1f}", top),
                (axes[1], p.change * 100, f"{p.change:+.1%}".replace("-", "−"), bottom),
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
    ax.set_ylim(0, 100)
    ax.set_ylabel("割合（%）", fontsize=8, color=INK)
    ax.set_title(
        "「ここ 10 年で治安は悪くなった」と答えた割合（%）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax.legend(fontsize=7, frameon=False, loc="lower left")
    _style(ax)
    ax = axes[1]
    ax.axhline(0, color=MUTED, linewidth=0.7)
    ax.set_ylim(-80, 70)
    ax.set_ylabel("変化率（%）", fontsize=8, color=INK)
    ax.set_title(
        "調査の前年までの 10 年間の、人口 10 万人当たり刑法犯認知件数の変化率（%）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    ax.set_xlabel("調査の時期（開始月）", fontsize=8, color=INK)
    ax.set_xlim(2002.5, 2026.5)
    _style(ax)
    fig.text(
        0.01,
        0.045,
        "内閣府と警察庁の調査は方法・対象が違うので、水準を比べない。"
        "内閣府は 2012 年から「どちらともいえない」の選択肢が無い。"
        "警察庁の 2021 年は参考値。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {r5.SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_r3(lines: Mapping[str, Mapping[int, float]], path: Path) -> None:
    """R3 の主仕様の 2 本だけ。帯・上限値・縦棒は描かない。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    ax.axhline(1.0, color=MUTED, linewidth=0.6)
    ax.annotate(
        "1 = 同じ",
        (r3.YEARS[0] - 0.4, 1.0),
        xytext=(0, 3),
        textcoords="offset points",
        fontsize=6.5,
        color=MUTED,
        va="bottom",
    )
    colors = {R3_CRUDE: SERIES[1], R3_ADJUSTED: SERIES[0]}
    first, last = r3.YEARS[0], r3.END_YEAR
    for name, s in lines.items():
        color = colors[name]
        xs = sorted(s)
        ax.plot(xs, [s[x] for x in xs], color=color, linewidth=2.0, marker="o", markersize=3)
        ax.annotate(
            f"{s[first]:.2f}",
            (first, s[first]),
            xytext=(0, 7),
            textcoords="offset points",
            fontsize=7,
            color=color,
            ha="center",
        )
        ax.annotate(
            f"{name}\n{s[last]:.2f}",
            (last, s[last]),
            xytext=(6, 0),
            textcoords="offset points",
            fontsize=7,
            color=color,
            va="center",
        )
    ax.set_ylim(0, 2.8)
    ax.set_xlim(r3.YEARS[0] - 0.5, last + 0.5)
    ax.set_ylabel(
        "人口当たりの刑法犯検挙人員の比\n（揃えない比は日本人 = 1、揃えた比は日本全体 = 1）",
        fontsize=8,
        color=INK,
    )
    ax.set_xlabel("年", fontsize=8, color=INK)
    ax.set_title(
        f"年齢と男女を揃えると、比は小さくなる（全国、{first}–{last} 年）\n"
        "揃えたのは年齢と男女だけ。検挙人員は犯罪をした人の数ではない",
        fontsize=10,
        color=INK,
        loc="left",
    )
    _style(ax)
    fig.text(
        0.01,
        0.045,
        "外国人（在留外国人数当たり）の刑法犯検挙人員の率を、"
        "揃えない比は日本人の率と、揃えた比は外国人を含む日本全体の率と比べたもの。\n"
        "揃えたのは年齢と男女だけ（就業・所得・居住地などは揃えていない）。"
        "検挙人員は取締りでも動き、犯罪をした人の数ではない。\n"
        "分子は短期滞在者・不法滞在者の検挙人員を除いたもの。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
    )
    fig.text(0.01, 0.012, f"出典: {r3.SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.12, 0.84, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_r4(c: Changes, r_level: float, path: Path) -> None:
    """47 都道府県の変化の散布図 2 パネル。回帰線・係数・区間・県名は描かない。"""
    plt = _plt()
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.8))
    xlabel = "外国人比率の変化（ポイント）"
    for ax, y, ylabel, title in (
        (
            axes[0],
            c.dy,
            "人口 10 万人当たり刑法犯認知件数の変化（件）",
            "件数の差で測ると、右下がりに見える",
        ),
        (
            axes[1],
            c.pct,
            f"同、{r4.BASE_YEAR} 年比の変化率（%）",
            "変化率で測ると、はっきりした向きは見えない",
        ),
    ):
        ax.scatter(c.dx, y, s=22, color=SERIES[0], alpha=0.75, linewidths=0)
        ax.axhline(0, color=MUTED, linewidth=0.5)
        ax.set_xlim(0, float(c.dx.max()) * 1.08)
        ax.set_xlabel(xlabel, fontsize=8, color=INK)
        ax.set_ylabel(ylabel, fontsize=8, color=INK)
        ax.set_title(title, fontsize=9, color=INK, loc="left")
        ax.text(
            0.99,
            0.02,
            f"相関 {signed(_corr(c.dx, y))}",
            transform=ax.transAxes,
            fontsize=7,
            color=MUTED,
            ha="right",
            va="bottom",
        )
        _style(ax)
    fig.suptitle(
        f"都道府県ごとの {r4.BASE_YEAR} → {r4.END_YEAR} 年の変化（{len(c.units)} 都道府県）",
        fontsize=10,
        color=INK,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.05,
        f"1 点 = 1 都道府県。外国人比率 = 在留外国人数 ÷ 総人口 × 100。"
        f"{r4.BASE_YEAR} 年に認知件数率が高かった県ほど、"
        f"件数の下がり幅が大きい（相関 {signed(r_level)}）。\n"
        "県ごとの傾向の違いを取り除く計算では、関連は正になる。"
        "この図は、外国人比率の変化が認知件数率を動かすことを示すものではない。",
        fontsize=6.3,
        color=MUTED,
        ha="left",
        va="bottom",
    )
    fig.text(0.01, 0.012, f"出典: {r4.SOURCE_TEXT}", fontsize=5.6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.1, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


# ---- main ----------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)
    data_dir: Path = args.data_dir
    fig_dir: Path = args.fig_dir

    print("# note 記事用の図（R3・R4・R5 と同じ数値、2026-11-29）")

    # ---- R5（r5.main と同じ計算）
    panel, survey, _reasons = r5.load(data_dir)
    rec, _src = national_recognized(panel)
    rate = per_100k(rec["penal_code"], population_total(panel))
    pts = {s: r5.perception_points(survey, s, rate) for s in r5.SERIES_LABEL}
    xs = {
        (r["series"], int(r["survey_year"])): r5._month_x(str(r["survey_period"]))
        for r in survey.iter_rows(named=True)
    }
    print("\n## R5: 調査ごとの「悪くなった」の割合と、直前 10 年の変化率")
    for s, ps in pts.items():
        print(
            f"- {R5_LABEL[s]}: "
            + "、".join(f"{p.survey_year} {p.worse_total:.1f}% / {p.change:+.1%}" for p in ps)
        )
    fig_r5(pts, xs, fig_dir / "note_r5_perception.png")

    # ---- R3（r3.main と同じ計算。主仕様のみ）
    ys = r3.build_years(r3.load(data_dir))
    main_r = {y: r3.compute(v, v.num_main) for y, v in ys.items()}
    crude = {y: r.u for y, r in main_r.items()}
    adjusted = {y: r.sir for y, r in main_r.items()}
    print("\n## R3: 主仕様の比")
    print("| 年 | " + R3_CRUDE + " | " + R3_ADJUSTED + " |")
    print("|---|---|---|")
    for y in ys:
        print(f"| {y} | {crude[y]:.3f} | {adjusted[y]:.3f} |")
    fig_r3({R3_CRUDE: crude, R3_ADJUSTED: adjusted}, fig_dir / "note_r3_ratios.png")

    # ---- R4（r4.main と同じ計算。長期差分の記述のみ）
    d = r4.load(data_dir)
    df, _unknown = r4.build_frame(d["panel"], d["jinsui"], d["zairyu"])
    c = prefecture_changes(df, r4.BASE_YEAR, r4.END_YEAR, r4.UNITS)
    r_level = _corr(c.y0, c.dy)
    print(f"\n## R4: {r4.BASE_YEAR} → {r4.END_YEAR} 年の変化（{len(c.units)} 都道府県）")
    print(f"corr(Δx, Δy) = {_corr(c.dx, c.dy):.3f}")
    print(f"corr(Δx, Δy ÷ y {r4.BASE_YEAR}) = {_corr(c.dx, c.pct):.3f}")
    print(f"corr(y {r4.BASE_YEAR}, Δy) = {r_level:.3f}")
    fig_r4(c, r_level, fig_dir / "note_r4_changes.png")

    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("note_*.png"))))


if __name__ == "__main__":
    main()
