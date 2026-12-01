"""note 記事（番外編「2019 年を上回った分は何だったのか」）用の図 2 枚。
R6（a20261201_r6_trend_change）の図・stdout と同じ数値で、表記だけ平易にしたもの。

新しい推定はしない。読み込みと照合は R6 の関数（pick_editions, offense_counts, modus_counts,
level_label）を import して R6 の main と同じ手順で行い、R6 の stdout の値と一致しなければ止まる。
R6 の main はデータの読み込みを関数に切っていないので、a20261129_note_figures には足さず
別ファイルにした。

  note_r6_contrib.png  2019 → 2025 年の刑法犯認知件数の差を、足すと総数の差になる 7 区分で
                       （R6 の結果 1）。コード・2021 → 2025 年・細目の段は描かない
  note_r6_theft.png    表 5 の内訳のうち 2019 年 1,000 件以上の 28 手口から、件数の差の大きい
                       上位 3・下位 3（機械的に選ぶ）。表 6（詐欺の手口）は描かない

決定的スクリプト。入力は R6 と同じ data/marts/crime_japan_panel.parquet と data/staged/npa/ の
hanzai_tokei_offenses・hanzai_tokei_theft_modus。乱数・現在時刻なし。

    uv run python -m theme_crime_japan.analysis.a20261201_note_figures_r6 \
        [--data-dir data] [--fig-dir themes/crime-japan/reports/figures]

純粋ヘルパ（contrib_bars, top_bottom, plain_modus_label）は
tests/test_analysis_note_figures_r6.py で検証する。
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from theme_crime_japan.analysis import a20261201_r6_trend_change as r6
from theme_crime_japan.analysis.a20261129_r1_trend import (
    INK,
    MUTED,
    SERIES,
    _plt,
    _style,
    per_100k,
    population_total,
)

THEME_DIR = Path(__file__).resolve().parents[3]
ROOT_DIR = THEME_DIR.parents[1]

BASE, END = r6.BASE, r6.END
TOP_K = 3
UP_COLOR, DOWN_COLOR = SERIES[1], SERIES[0]

# R6 の 7 区分 → 平易な名前（コードを付けない）
PART_LABEL: dict[str, str] = {
    "A": "凶悪犯",
    "B": "粗暴犯",
    "C": "窃盗犯",
    "D": "知能犯（詐欺など）",
    r6.E_EXCL: "風俗犯（新設を除く）",
    r6.NEW_KEY: "2023 年に新設された 2 罪種",
    "F": "その他の刑法犯（器物損壊など）",
}

SOURCE_COUNTS = "警察庁「犯罪統計書」を加工"
SOURCE_RATES = "警察庁「犯罪統計書」、総務省統計局「人口推計」を加工"

# R6 の stdout（reports/2026-12-01-r6-trend-change.stdout.txt）の値。違えば止まる
EXPECTED_CONTRIB: dict[str, int] = {
    "D": 41_442,
    r6.NEW_KEY: 10_123,
    "B": 5_097,
    "A": 2_581,
    r6.E_EXCL: 1_371,
    "F": -16_397,
    "C": -18_634,
}
EXPECTED_TOTAL = 25_583
EXPECTED_TOP = (("C-c-(27)", 16_324), ("C-c-(23)", 11_323), ("C-a-(16)", 8_734))
EXPECTED_BOTTOM = (("C-c-(17)", -14_786), ("C-c-(15)", -12_171), ("C-a-(1)", -7_900))
EXPECTED_SCOPE = 28
EXPECTED_LEVELS = {"上回る": 6, "下回る": 17}
EXPECTED_THEFT_RATIO = 0.993


# ---- pure helpers -------------------------------------------------------------------------------


def contrib_bars(diffs: Mapping[str, float], total: float) -> list[tuple[str, float]]:
    """7 区分の差 → (平易な名前, 差) を差の大きい順に。区分の過不足、和 ≠ total で ValueError。"""
    if set(diffs) != set(PART_LABEL):
        msg = f"parts differ: {sorted(set(diffs) ^ set(PART_LABEL))}"
        raise ValueError(msg)
    s = math.fsum(diffs.values())
    if not math.isclose(s, total, rel_tol=1e-12, abs_tol=1e-9):
        msg = f"parts ({s}) do not add up to the total ({total})"
        raise ValueError(msg)
    rows = [(PART_LABEL[k], float(v)) for k, v in diffs.items()]
    return sorted(rows, key=lambda r: (-r[1], r[0]))


def top_bottom(
    diffs: Mapping[str, float], k: int
) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """差の大きい順に上位 k（降順）と下位 k（昇順 = 減少の大きい順）。同値はキーの順。
    系列が 2k 未満（上位と下位が重なる）なら ValueError。"""
    if len(diffs) < 2 * k:
        msg = f"need at least {2 * k} series, got {len(diffs)}"
        raise ValueError(msg)
    desc = sorted(diffs.items(), key=lambda kv: (-kv[1], kv[0]))
    asc = sorted(diffs.items(), key=lambda kv: (kv[1], kv[0]))
    return [(c, float(v)) for c, v in desc[:k]], [(c, float(v)) for c, v in asc[:k]]


_CODE = re.compile(r"^[A-F](?:-[a-z])?(?:-\(\d+\))?\s+(.+)$")


def plain_modus_label(label: str) -> str:
    """表 5 の見出し（「C-c-(27) 非侵入盗その他」）→ コードなしの名前。
    「〜その他」は「その他の〜（区分に入らないもの）」に。コードが無ければ ValueError。"""
    m = _CODE.match(label.strip())
    if not m:
        msg = f"label has no code: {label!r}"
        raise ValueError(msg)
    name = m.group(1).strip()
    if name.endswith("その他") and len(name) > len("その他"):
        return f"その他の{name.removesuffix('その他')}（区分に入らないもの）"
    return name


def _signed_int(v: float) -> str:
    return f"{v:+,.0f}".replace("-", "−")


# ---- data ----------------------------------------------------------------------------------------


def load(data_dir: Path) -> dict[str, Any]:
    """R6 の main と同じ手順で、7 区分の 2019・2025 年の件数、窃盗の手口、人口を読む。"""
    panel = pl.read_parquet(data_dir / "marts" / "crime_japan_panel.parquet")
    offenses = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_offenses.parquet")
    theft_df = pl.read_parquet(data_dir / "staged" / "npa" / "hanzai_tokei_theft_modus.parquet")
    pop_all = population_total(panel)
    pop = {y: pop_all[y] for y in r6.YEARS}

    nat = offenses.filter(pl.col("unit") == "national")
    cov3 = {e: c for e, c in r6._coverage(nat).items() if c[1] >= r6.FIRST}
    picks3 = r6.pick_editions(cov3, r6.YEARS, r6.PRIMARY)
    t3 = {c: r6.offense_counts(nat, c, picks3)[0] for c in (r6.TOTAL, *r6.TOP_CODES)}
    new: dict[str, dict[int, float]] = {}
    for c, pat in r6.NEW_CODES.items():
        new[c], lab = r6.offense_counts(nat, c, picks3, allow_null_before=r6.NEW_YEAR)
        if not re.search(pat, lab):
            msg = f"{c}: label {lab!r} does not match {pat!r}"
            raise ValueError(msg)
    for y in (BASE, END):
        if sum(t3[c][y] for c in r6.TOP_CODES) != t3[r6.TOTAL][y]:
            msg = f"{y}: A〜F の和 ≠ 刑法犯総数"
            raise ValueError(msg)
    new_total = {y: sum(new[c].get(y, 0.0) for c in r6.NEW_CODES) for y in (BASE, END)}
    parts = {
        "A": t3["A"],
        "B": t3["B"],
        "C": t3["C"],
        "D": t3["D"],
        r6.E_EXCL: {y: t3["E"][y] - new_total[y] for y in (BASE, END)},
        r6.NEW_KEY: new_total,
        "F": t3["F"],
    }

    picks_m = r6.pick_editions(r6._coverage(theft_df), r6.YEARS, r6.PRIMARY)
    theft, meta = r6.modus_counts(theft_df, picks_m)
    details = [c for c, (_l, lv) in meta.items() if lv == "detail"]
    for y in (BASE, END):
        if sum(theft[c][y] for c in details) != t3["C"][y]:
            msg = f"{y}: 表 5 の内訳の和 ≠ 表 3 の C 窃盗犯"
            raise ValueError(msg)
    scope = [c for c in details if theft[c][BASE] >= r6.THRESHOLD]
    return {
        "pop": pop,
        "total": t3[r6.TOTAL],
        "parts": parts,
        "theft_c": t3["C"],
        "theft": {c: theft[c] for c in scope},
        "theft_label": {c: meta[c][0] for c in scope},
    }


# ---- figures -------------------------------------------------------------------------------------


def _bars(ax: Any, rows: Sequence[tuple[str, float]], positions: Sequence[float]) -> None:
    vals = [v for _n, v in rows]
    ax.barh(
        positions,
        vals,
        height=0.62,
        color=[UP_COLOR if v >= 0 else DOWN_COLOR for v in vals],
    )
    for y, v in zip(positions, vals, strict=True):
        ax.annotate(
            f"{_signed_int(v)} 件",
            (v, y),
            xytext=(4 if v >= 0 else -4, 0),
            textcoords="offset points",
            fontsize=8,
            color=INK,
            va="center",
            ha="left" if v >= 0 else "right",
        )
    ax.set_yticks(list(positions), [n for n, _v in rows], fontsize=8.5)
    ax.invert_yaxis()
    ax.axvline(0, color=MUTED, linewidth=0.8)
    _style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e5e5e5", linewidth=0.6)
    lo, hi = min(vals), max(vals)
    span = hi - min(lo, 0.0)
    ax.set_xlim(min(lo, 0.0) - span * 0.22, max(hi, 0.0) + span * 0.2)
    from matplotlib.ticker import FuncFormatter

    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:,.0f}".replace("-", "−")))


def fig_contrib(rows: Sequence[tuple[str, float]], total: float, path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    _bars(ax, rows, list(range(len(rows))))
    ax.set_xlabel("2019 → 2025 年の認知件数の差（件）", fontsize=8, color=INK)
    ax.set_title(
        f"刑法犯の認知件数の差の内訳（全国、2019 → 2025 年、合計 {_signed_int(total)} 件）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    fig.text(
        0.01,
        0.05,
        f"認知件数（件）、2019 → 2025 年の差。7 つの区分を足すと合計 {_signed_int(total)} 件。"
        "認知件数は警察が把握した件数で、発生件数ではない。\n"
        "凶悪犯・風俗犯は 2017・2023 年の改正で構成要件が広がった罪種（不同意性交等・"
        "不同意わいせつ）を含む。\n"
        "2023 年に新設された 2 罪種は、性的姿態撮影等処罰法違反と面会要求等"
        "（2019 年は統計に無い）。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
        va="bottom",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_COUNTS}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.14, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fig_theft(
    top: Sequence[tuple[str, float]],
    bottom: Sequence[tuple[str, float]],
    n_scope: int,
    levels: Mapping[str, int],
    theft_diff: float,
    theft_ratio: float,
    path: Path,
) -> None:
    """上位（降順）と下位（減少の小さい順 = 差の降順）を、間を少し空けて 1 列に並べる。"""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    rows = [*top, *reversed(bottom)]
    positions = [float(i) for i in range(len(top))] + [
        len(top) + 0.5 + i for i in range(len(bottom))
    ]
    _bars(ax, rows, positions)
    ax.set_xlabel("2019 → 2025 年の認知件数の差（件）", fontsize=8, color=INK)
    ax.set_title(
        "窃盗の手口別の認知件数の差（全国、2019 → 2025 年）",
        fontsize=10,
        color=INK,
        loc="left",
    )
    fig.text(
        0.01,
        0.05,
        f"2019 年に 1,000 件以上あった窃盗の {n_scope} 手口のうち、件数の差の大きい順に"
        f"上位 {len(top)} つと下位 {len(bottom)} つ。\n"
        f"{n_scope} 手口のうち 2019 年を 10% 以上上回るのは {levels['上回る']}、"
        f"下回るのは {levels['下回る']}（人口当たり）。"
        f"窃盗犯全体は {_signed_int(theft_diff)} 件、人口当たりでは 2019 年の"
        f" {theft_ratio:.3f} 倍。\n"
        "侵入盗は住宅や事務所などに入って盗むもの（空き巣など）、"
        "非侵入盗は入らずに盗むもの（万引き・車上ねらい・置引きなど）。",
        fontsize=6.5,
        color=MUTED,
        ha="left",
        va="bottom",
    )
    fig.text(0.01, 0.012, f"出典: {SOURCE_RATES}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.14, 1, 1))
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
    d = load(data_dir)

    print("# note 記事用の図（R6 と同じ数値、2026-12-01）")

    # ---- 1. 7 区分の寄与（R6 の結果 1）
    diffs = {k: v[END] - v[BASE] for k, v in d["parts"].items()}
    total = d["total"][END] - d["total"][BASE]
    if round(total) != EXPECTED_TOTAL or any(
        round(diffs[k]) != v for k, v in EXPECTED_CONTRIB.items()
    ):
        msg = f"R6 の結果 1 と一致しない: {diffs}, total {total}"
        raise ValueError(msg)
    bars = contrib_bars(diffs, total)
    print(f"\n## 刑法犯 認知件数の差 {BASE} → {END} 年（合計 {total:+,.0f} 件）")
    for name, v in bars:
        print(f"- {name}: {v:+,.0f}")
    fig_contrib(bars, total, fig_dir / "note_r6_contrib.png")

    # ---- 2. 窃盗の手口: 上位 3・下位 3
    theft: dict[str, dict[int, float]] = d["theft"]
    pop = d["pop"]
    tdiff = {c: v[END] - v[BASE] for c, v in theft.items()}
    top, bottom = top_bottom(tdiff, TOP_K)
    if (
        tuple((c, round(v)) for c, v in top) != EXPECTED_TOP
        or tuple((c, round(v)) for c, v in bottom) != EXPECTED_BOTTOM
    ):
        msg = f"R6 の値と一致しない: top {top}, bottom {bottom}"
        raise ValueError(msg)
    ratios = {c: per_100k(v, pop)[END] / per_100k(v, pop)[BASE] for c, v in theft.items()}
    levels = {k: sum(1 for r in ratios.values() if r6.level_label(r) == k) for k in EXPECTED_LEVELS}
    tc = d["theft_c"]
    theft_diff = tc[END] - tc[BASE]
    theft_ratio = per_100k(tc, pop)[END] / per_100k(tc, pop)[BASE]
    if (
        len(theft) != EXPECTED_SCOPE
        or levels != EXPECTED_LEVELS
        or round(theft_ratio, 3) != EXPECTED_THEFT_RATIO
        or round(theft_diff) != EXPECTED_CONTRIB["C"]
    ):
        msg = f"R6 の値と一致しない: {len(theft)}, {levels}, {theft_ratio}, {theft_diff}"
        raise ValueError(msg)
    watched = [c for c, _v in (*top, *bottom) if c in r6.MODUS_NOTES]
    if watched:
        # 期待値の照合で止まるので通らない。選び方が変わったときに注記を足すための見張り
        msg = f"分類の運用が変わった疑いのある手口が上位・下位に入った: {watched}"
        raise ValueError(msg)
    label = {c: plain_modus_label(d["theft_label"][c]) for c in theft}
    print(
        f"\n## 窃盗の手口（2019 年 {r6.THRESHOLD:,} 件以上の {len(theft)} 手口）の件数の差 "
        f"上位 {TOP_K}・下位 {TOP_K}"
    )
    for c, v in (*top, *bottom):
        print(f"- {d['theft_label'][c]} → {label[c]}: {v:+,.0f}（人口当たり {ratios[c]:.3f} 倍）")
    print(
        f"人口当たり 2019 年比: 上回る {levels['上回る']}、下回る {levels['下回る']}"
        f"（{len(theft)} 手口）。窃盗犯全体 {theft_diff:+,.0f} 件、{theft_ratio:.3f} 倍"
    )
    print(
        "分類の運用が変わった疑いのある手口（R6 の MODUS_NOTES: "
        + "、".join(r6.MODUS_NOTES)
        + "）の上位・下位への該当: なし"
    )
    fig_theft(
        [(label[c], v) for c, v in top],
        [(label[c], v) for c, v in bottom],
        len(theft),
        levels,
        theft_diff,
        theft_ratio,
        fig_dir / "note_r6_theft.png",
    )

    print("\n図: note_r6_contrib.png, note_r6_theft.png")


if __name__ == "__main__":
    main()
