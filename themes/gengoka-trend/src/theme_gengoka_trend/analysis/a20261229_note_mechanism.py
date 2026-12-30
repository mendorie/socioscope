"""note 記事 part2 用: 「私の見立て」の流れを 1 枚にまとめた図（note_mechanism.png）。

新しい集計はしない。箱の中の数値は、part2 の図（note_why_books.png・note_why_stats.png）と同じ
EXPECTED_BOOKS・EXPECTED_STATS から作る。箱は 2 種類に分ける。

- data: データで時期を確かめたこと（実線の枠）
- view: 著者の解釈で、裏づけるデータが無いこと（点線の枠）

箱と箱をつなぐ矢印は、すべて著者の解釈（時期の前後関係をつないだもの）。原因は示さない。

実行: uv run python -m theme_gengoka_trend.analysis.a20261229_note_mechanism
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import INK, MUTED, THEME_DIR, _plt
from theme_gengoka_trend.analysis.a20261217_note_figures import (
    BG,
    NAVY,
    ORANGE,
    TRENDS_SOURCE,
    _save,
)
from theme_gengoka_trend.analysis.a20261228_note_figures_part3 import (
    EXPECTED_BOOKS,
    EXPECTED_STATS,
    STAT_SOURCE,
)
from theme_gengoka_trend.terms import TARGET

Basis = Literal["data", "view"]


@dataclass(frozen=True)
class Node:
    key: str
    title: str
    lines: tuple[str, ...]
    basis: Basis
    box: tuple[float, float, float, float]  # x, y, 幅, 高さ（図の座標 0〜100 × 0〜64）
    accent: bool = False


# つながり（始点, 終点, 矢印に添える言葉）。すべて著者の解釈
LINKS: tuple[tuple[str, str, str], ...] = (
    ("skills", "worry", ""),
    ("sns", "worry", "書く・説明する場面が増えた"),
    ("telework", "worry", ""),
    ("worry", "name", "ひとことで呼べる言葉ができた"),
    ("name", "publish", "本の題名になった"),
    ("ai", "publish", "後から理由が加わった"),
)


def _pct(v: float) -> str:
    return f"{v:.1f}%"


def nodes() -> tuple[Node, ...]:
    tele = EXPECTED_STATS["telework_adoption_enterprise"]
    sns = EXPECTED_STATS["sns_use_internet_users"]
    comm = EXPECTED_STATS["keidanren_communication_ability"]
    gen = EXPECTED_BOOKS[TARGET]
    ai = EXPECTED_BOOKS["生成AI"]
    return (
        Node(
            "skills",
            "採用で伝える力が重視されてきた",
            (
                "「コミュニケーション能力」を",
                f"特に重視した企業は {_pct(min(comm.values()))[:-1]}〜{_pct(max(comm.values()))}",
                f"（{min(comm)}〜{max(comm)} 年入社対象）",
            ),
            "data",
            (2, 47, 30, 13),
        ),
        Node(
            "sns",
            "SNS の利用が広がった",
            (
                f"利用する人の割合 {_pct(sns[2015])} → {_pct(sns[2021])}",
                "（2015 年 → 2021 年）",
            ),
            "data",
            (35, 47, 30, 13),
        ),
        Node(
            "telework",
            "テレワークが広がった",
            (
                f"導入している企業 {_pct(tele[2019])} → {_pct(tele[2020])}",
                "（2019 年 → 2020 年）",
            ),
            "data",
            (68, 47, 30, 13),
        ),
        Node(
            "worry",
            "① 以前からあった悩み",
            ("考えや気持ちを、うまく言葉にできない",),
            "view",
            (2, 29, 56, 10),
        ),
        Node(
            "name",
            "② 悩みが「言語化」と呼ばれるようになった",
            (
                "主に学術誌で使われていた言葉が、",
                "悩みをひとことで呼ぶ言葉として使われ始めた",
                "（検索は 2022 年から上がっている）",
            ),
            "view",
            (2, 9, 40, 14),
        ),
        Node(
            "publish",
            "③ 本が相次いで出版され、言葉が広まった",
            (
                f"2023 年: 複数の出版社から本が出た（{int(gen[2023])} 冊）",
                f"2025 年: {int(gen[2025])} 冊（暫定）",
            ),
            "data",
            (58, 9, 40, 14),
            accent=True,
        ),
        Node(
            "ai",
            "生成 AI が登場した",
            (f"「生成 AI」の本は 2023 年に {int(ai[2023])} 冊",),
            "data",
            (66, 29, 32, 10),
        ),
    )


def _anchor(n: Node, side: str, at: float = 0.5) -> tuple[float, float]:
    x, y, w, h = n.box
    return {
        "top": (x + w * at, y + h),
        "bottom": (x + w * at, y),
        "left": (x, y + h * at),
        "right": (x + w, y + h * at),
    }[side]


# 矢印の始点・終点（箱のどの辺の、どの位置か）と、添える言葉の位置
_ROUTES: dict[tuple[str, str], tuple[tuple[str, float], tuple[str, float], tuple[float, float]]] = {
    ("skills", "worry"): (("bottom", 0.5), ("top", 0.27), (0, 0)),
    ("sns", "worry"): (("bottom", 0.3), ("top", 0.75), (30, 43.2)),
    ("telework", "worry"): (("bottom", 0.1), ("top", 0.95), (0, 0)),
    ("worry", "name"): (("bottom", 0.38), ("top", 0.5), (25, 26)),
    ("name", "publish"): (("right", 0.5), ("left", 0.5), (50, 18.6)),
    ("ai", "publish"): (("bottom", 0.5), ("top", 0.6), (82, 26)),
}


def _draw_node(ax: Any, n: Node, patches: Any) -> None:
    x, y, w, h = n.box
    edge = ORANGE if n.accent else NAVY
    ax.add_patch(
        patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0,rounding_size=1.2",
            linewidth=1.6 if n.basis == "data" else 1.2,
            linestyle="-" if n.basis == "data" else (0, (4, 3)),
            edgecolor=edge,
            facecolor="white" if n.basis == "data" else BG,
        )
    )
    top = y + h - 2.6
    ax.text(x + 1.6, top, n.title, fontsize=9, fontweight="bold", color=edge, va="center")
    for k, line in enumerate(n.lines):
        ax.text(x + 1.6, top - 3.1 * (k + 1), line, fontsize=7.6, color=INK, va="center")


def fig_mechanism(path: Path) -> None:
    plt = _plt()
    import matplotlib.patches as patches

    fig = plt.figure(figsize=(7.6, 5.4))
    ax = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 71)
    ax.axis("off")

    ax.text(
        2,
        67.6,
        "私の見立て: 以前からの悩みが「言語化」と呼ばれるようになり、本の出版で広まった",
        fontsize=10,
        fontweight="bold",
        color=NAVY,
        va="center",
    )
    ax.text(2, 62.6, "下地になったと私が考える出来事", fontsize=8, color=MUTED, va="center")

    by_key = {n.key: n for n in nodes()}
    for a, b, label in LINKS:
        (s_side, s_at), (e_side, e_at), (lx, ly) = _ROUTES[(a, b)]
        ax.annotate(
            "",
            xy=_anchor(by_key[b], e_side, e_at),
            xytext=_anchor(by_key[a], s_side, s_at),
            arrowprops={
                "arrowstyle": "-|>",
                "linestyle": (0, (4, 3)),
                "linewidth": 1.2,
                "color": NAVY,
                "shrinkA": 2,
                "shrinkB": 2,
                "mutation_scale": 11,
            },
        )
        if label:
            ax.text(
                lx,
                ly,
                label,
                fontsize=7.4,
                color=NAVY,
                ha="center",
                va="center",
                bbox={"facecolor": BG, "edgecolor": "none", "pad": 1.5},
            )
    for n in by_key.values():
        _draw_node(ax, n, patches)

    # 凡例
    ax.add_patch(
        patches.FancyBboxPatch(
            (2, 3.7),
            4,
            2.2,
            boxstyle="round,pad=0,rounding_size=0.5",
            linewidth=1.4,
            edgecolor=NAVY,
            facecolor="white",
        )
    )
    ax.text(7, 4.8, "実線の枠: データで時期を確かめたこと", fontsize=7.2, color=INK, va="center")
    ax.add_patch(
        patches.FancyBboxPatch(
            (44, 3.7),
            4,
            2.2,
            boxstyle="round,pad=0,rounding_size=0.5",
            linewidth=1.1,
            linestyle=(0, (4, 3)),
            edgecolor=NAVY,
            facecolor=BG,
        )
    )
    ax.text(
        49,
        4.8,
        "点線の枠と矢印: 私の解釈（裏づけるデータはない）",
        fontsize=7.2,
        color=INK,
        va="center",
    )
    source = "出典: 国立国会図書館書誌データを加工して作成。" + STAT_SOURCE.removeprefix("出典: ")
    ax.text(2, 1.6, source, fontsize=5.6, color=MUTED, va="center")
    ax.text(2, 0.5, TRENDS_SOURCE, fontsize=5.6, color=MUTED, va="center")
    _save(fig, path, plt)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=THEME_DIR / "reports" / "figures" / "note_mechanism.png"
    )
    args = parser.parse_args(argv)
    for n in nodes():
        print(n.key, n.basis, n.title, " / ".join(n.lines))
    for a, b, label in LINKS:
        print(f"{a} -> {b}: {label or '（言葉なし）'}")
    fig_mechanism(args.out)
    print(args.out.name)


if __name__ == "__main__":
    main()
