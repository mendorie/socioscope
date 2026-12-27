"""R5: 題名に「言語化」を含む雑誌記事の掲載誌の種類（第 2 段 B1）。記述のみ。

事前登録: design/themes/gengoka-trend.md「第 2 段: 背景の仮説」
  （2026-12-14。第 1 段の結果を見た後の事後追加）。
  対象   R3 と同じ行（title_hits の articles・言語化・counted）に record_details の雑誌名を結合。
  学術誌 = 誌名に ACADEMIC_KEYS のいずれかを含む（大文字小文字を区別しない）。他は「その他」。
         規則は誌名を見る前に固定し、誤りがあっても直さない。
  判定   基準期（2005〜2014 年）の学術誌の割合 >= 60% かつ 2023〜2025 年がそれより
         15 ポイント以上低い → 整合。差が 5 ポイント未満、または 2023〜2025 年の方が高い
         → 不支持。間は部分的。
         基準期の割合 < 60% → 不支持（前提が成り立たない）。
  併記   2024 年までの版。件数で見た年別の推移。NDLC の区分別の構成。
         第 1 段 H3 の「学術語としては前からあった」を基準期の値で記述（H3 の判定は変えない）。

設計書に定めが無く、分析者が値を見る前に決めたこと（2026-12-15 01:25 JST。report に書く）:
  - 誌名は NFKC で正規化してから casefold で照合する（全角英字も当たる）。NFKC を当てない版で
    分類が変わる行の数を併記する。
  - 誌名が複数（| 区切り）なら、どれか 1 つが当たれば学術誌。
    誌名が空の行は割合の分母から除き数を出す。
  - 割合 = 期間の学術誌の件数の合計 ÷ 期間の件数の合計 × 100（年の割合の平均ではない）。
  - 年は検索した年（R3 と同じ。雑誌記事では検索した年 = 出版年）。
  - 差 = 基準期の割合 − 2023〜2025 年の割合（ポイント）。差がちょうど 5 は部分的、15 は整合。
    比較の前に小数 9 桁で丸める。件数 0 の期間は判定不能。
  - NDLC の区分 = 最初の記号の先頭の英字部分（ZF21 → ZF）。先頭 1 文字の版も出す。
    区分の意味は確かめていない（raw に名称が無く、外部の表は参照していない）。
  - 連載の回を除いた版（探索的）は R3 の SERIES_PATTERNS をそのまま使う。

値を見た後に足したもの（探索的、判定に使わない）は main の出力に「探索的（事後）」と書く。

決定的スクリプト。入力は data/staged/ndl/title_hits.parquet と record_details.parquet のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261215_r5_journals \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import (
    INK,
    MUTED,
    ROOT_DIR,
    SERIES,
    THEME_DIR,
    _head,
    _plt,
    _style,
)
from theme_gengoka_trend.analysis.a20261214_r3_articles import SERIES_PATTERNS
from theme_gengoka_trend.terms import TARGET

ACADEMIC_KEYS: tuple[str, ...] = (
    "紀要",
    "研究",
    "学会",
    "論集",
    "論叢",
    "論究",
    "年報",
    "学報",
    "ジャーナル",
    "Journal",
    "Bulletin",
    "Review",
    "Annals",
    "Proceedings",
)
BASE = (2005, 2014)
RECENT = (2023, 2025)
RECENT_2024 = (2023, 2024)
BASE_MIN = 60.0
GOOD_DROP = 15.0
BAD_DROP = 5.0
KEY = ("corpus", "term", "year", "bib_id")

_DIGITS = 9


# ---- pure helpers -------------------------------------------------------------------------------


def _norm(s: str, *, nfkc: bool) -> str:
    return (unicodedata.normalize("NFKC", s) if nfkc else s).casefold()


def is_academic(name: str | None, *, nfkc: bool = True) -> bool | None:
    """誌名（| 区切りで複数可）が学術誌の規則に当たるか。誌名が空なら None。"""
    if name is None or not name.strip():
        return None
    keys = [_norm(k, nfkc=nfkc) for k in ACADEMIC_KEYS]
    names = [n for n in name.split("|") if n.strip()]
    return any(k in _norm(n, nfkc=nfkc) for n in names for k in keys)


@dataclass(frozen=True)
class Share:
    academic: int
    total: int  # 誌名がある行（割合の分母）
    missing: int  # 誌名が空の行
    share: float  # 学術誌の割合（%）。total = 0 なら nan


def period_share(rows: Iterable[tuple[int, bool | None]], period: tuple[int, int]) -> Share:
    """(年, 学術誌か) の列 → 期間の学術誌の割合（件数の合計で割る）。"""
    a = t = miss = 0
    for y, acad in rows:
        if not period[0] <= y <= period[1]:
            continue
        if acad is None:
            miss += 1
            continue
        t += 1
        a += int(acad)
    return Share(a, t, miss, a / t * 100.0 if t else math.nan)


def yearly_counts(
    rows: Iterable[tuple[int, bool | None]], years: Iterable[int]
) -> dict[int, tuple[int, int, int]]:
    """年 → (学術誌, その他, 誌名なし) の件数。"""
    c: Counter[tuple[int, bool | None]] = Counter(rows)
    return {y: (c[(y, True)], c[(y, False)], c[(y, None)]) for y in years}


def judge_b1(base: Share, recent: Share) -> str:
    """B1 の判定（設計書の閾値）。"""
    if math.isnan(base.share) or math.isnan(recent.share):
        return "判定不能"
    b = round(base.share, _DIGITS)
    drop = round(base.share - recent.share, _DIGITS)
    if b < BASE_MIN:
        return "不支持"
    if drop < BAD_DROP:
        return "不支持"
    if drop >= GOOD_DROP:
        return "整合"
    return "部分的"


def rows_to_flip(base: Share, recent: Share) -> int | None:
    """探索的: 主仕様が整合のとき、比較期の「その他」を何件「学術誌」に移すと整合でなくなるか。

    整合でなければ None。全部移しても整合のままなら None。
    """
    if judge_b1(base, recent) != "整合":
        return None
    for k in range(1, recent.total - recent.academic + 1):
        a = recent.academic + k
        moved = Share(a, recent.total, recent.missing, a / recent.total * 100.0)
        if judge_b1(base, moved) != "整合":
            return k
    return None


def ndlc_section(ndlc: str | None, level: int | None = None) -> str:
    """最初の NDLC 記号の先頭の英字部分（level = 1 なら先頭 1 文字）。"""
    if ndlc is None or not ndlc.strip():
        return "（なし）"
    first = ndlc.split("|")[0].strip()
    letters = ""
    for ch in first:
        if not ch.isalpha():
            break
        letters += ch
    if not letters:
        return "（英字なし）"
    return letters[:level] if level else letters


def join_details(
    hits: Iterable[Mapping[str, object]], details: Iterable[Mapping[str, object]]
) -> list[dict[str, object]]:
    """hits の各行に details の同じキーの行を足す（1 対 1。欠け・重複で止まる）。"""
    idx: dict[tuple[object, ...], Mapping[str, object]] = {}
    for d in details:
        k = tuple(d[c] for c in KEY)
        if k in idx:
            msg = f"duplicate detail key {k}"
            raise ValueError(msg)
        idx[k] = d
    out: list[dict[str, object]] = []
    for h in hits:
        k = tuple(h[c] for c in KEY)
        if k not in idx:
            msg = f"no detail for {k}"
            raise ValueError(msg)
        out.append({**idx[k], **h})
    return out


_SEP = re.compile(r"\s[=/:]\s")


def main_title(name: str) -> str:
    """探索的（事後追加）: 誌名の文字列のうち、最初の「 = 」「 / 」「 : 」より前（本誌名）。

    | 区切りの複数の誌名は、それぞれの本誌名を | でつなぐ。
    """
    return "|".join(_SEP.split(n, maxsplit=1)[0].strip() for n in name.split("|"))


def mean_of_yearly_shares(
    rows: Sequence[tuple[int, bool | None]], period: tuple[int, int]
) -> float:
    """参考: 件数のある年の学術誌の割合の単純平均（%）。件数 0 の年は飛ばす。"""
    vals = []
    for y in range(period[0], period[1] + 1):
        s = period_share(rows, (y, y))
        if s.total:
            vals.append(s.share)
    return sum(vals) / len(vals) if vals else math.nan


# ---- data / main --------------------------------------------------------------------------------

SPAN = (2000, 2025)
PERIODS: tuple[tuple[str, tuple[int, int]], ...] = (
    ("2000–2004", (2000, 2004)),
    ("2005–2014（基準期）", BASE),
    ("2015–2019", (2015, 2019)),
    ("2020–2022", (2020, 2022)),
    ("2023–2025（比較期）", RECENT),
    ("2023–2024（2024 年までの版）", RECENT_2024),
)
SOURCE_TEXT = "国立国会図書館サーチ API（雑誌記事索引、2026-12-13 取得）を加工して作成"

# 値を見た後に分析者が選んだ例（探索的。判定に使わない）: 規則では「その他」だが、誌名から学会・
# 大学・研究集会の刊行物と読める誌。誌名の先頭で照合する。
OTHER_BUT_ACADEMIC_LOOKING: tuple[str, ...] = (
    "ファジィシステムシンポジウム講演論文集",
    "日本精神科看護学術集会誌",
    "コミュニケーション障害学",
    "相関社会科学",
    "Sociologica",
    "Brain and nerve",
    "精神科治療学",
    "福祉と人間科学",
    "社会文学",
    "清泉女子大学フォーラム",
    "高等教育フォーラム",
)
# 値を見た後に分析者が選んだ例（探索的。判定に使わない）: 規則では学術誌だが、誌名から一般誌・
# 業界誌・実務誌と読める誌（語が誌名の「ジャーナル」「Review」、並列の英語誌名、
# 編者の表示にだけある）。
# 誌の性格は確かめていない。学会・大学の刊行物か実務誌か誌名から決めにくい誌（國文學、臨床心理学、
# N:ナラティヴとケア、教育、Sexuality、日本病院会雑誌など）は入れていない。
ACADEMIC_BUT_PRACTICE_LOOKING: tuple[str, ...] = (
    "商工ジャーナル",
    "The21",
    "労政時報",
    "Harvard business review",
    "TCG review",
    "Disclosure & IR",
    "Indust",
    "医薬経済",
    "厚生労働",
    "月刊学校教育相談",
    "看護部マネジメント",
    "Hoppo journal",
    "NTT技術ジャーナル",
    "Stage sound journal",
    "がん看護",
    "看護教育",
    "看護展望",
    "看護実践の科学",
    "臨牀看護",
    "助産雑誌",
    "OPE nursing",
    "産業保健と看護",
    "インターナショナルナーシングレビュー",
    "看護 = Journal of the Japanese Nursing Association",
)


def reclassify(
    name: str,
    academic: bool | None,
    *,
    to_other: Sequence[str] = ACADEMIC_BUT_PRACTICE_LOOKING,
    to_academic: Sequence[str] = OTHER_BUT_ACADEMIC_LOOKING,
) -> bool | None:
    """探索的: 誌名の先頭が to_other のどれかならその他、to_academic のどれかなら学術誌。

    どちらにも当たらなければ規則の分類のまま。
    """
    if any(name.startswith(p) for p in to_other):
        return False
    if any(name.startswith(p) for p in to_academic):
        return True
    return academic


def _load(data_dir: Path) -> list[dict[str, object]]:
    t = pl.read_parquet(data_dir / "staged" / "ndl" / "title_hits.parquet").filter(
        (pl.col("corpus") == "articles") & (pl.col("term") == TARGET) & pl.col("counted")
    )
    d = pl.read_parquet(data_dir / "staged" / "ndl" / "record_details.parquet").filter(
        (pl.col("corpus") == "articles") & (pl.col("term") == TARGET)
    )
    rows = join_details(t.sort(*KEY).iter_rows(named=True), d.iter_rows(named=True))
    print(
        f"title_hits（articles・言語化・counted）{t.height} 行、record_details（articles・言語化）"
        f"{d.height} 行、結合 {len(rows)} 行（1 対 1。欠け・重複なし）"
    )
    return rows


def _pct(x: float) -> str:
    return "–" if math.isnan(x) else f"{x:.1f}%"


def _share_cell(s: Share) -> str:
    return f"{s.academic} / {s.total}（{_pct(s.share)}）"


def _judge_rows(label: str, cls: Sequence[tuple[int, bool | None]], judged: bool) -> None:
    """judged = False の版（探索的・分析者の併記）には判定語を出さない（値だけ）。"""
    for name, rec in (("2023–2025", RECENT), ("2023–2024", RECENT_2024)):
        b, r = period_share(cls, BASE), period_share(cls, rec)
        drop = b.share - r.share
        cell = judge_b1(b, r) if judged else "–（判定しない）"
        d = f"{drop:.1f} ポイント低下" if drop >= 0 else f"{-drop:.1f} ポイント上昇"
        print(f"| {label}、比較期 {name} | {_share_cell(b)} | {_share_cell(r)} | {d} | {cell} |")


def fig_counts(cls: Sequence[tuple[int, bool | None]], path: Path) -> None:
    plt = _plt()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 6.4), sharex=True)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    yc = yearly_counts(cls, ys)
    acad = [yc[y][0] for y in ys]
    other = [yc[y][1] for y in ys]
    for ax in (ax1, ax2):
        ax.axvspan(BASE[0] - 0.5, BASE[1] + 0.5, color="#f1f1f1", zorder=0)
        ax.axvspan(RECENT[0] - 0.5, RECENT[1] + 0.5, color="#fbeee6", zorder=0)
    ax1.bar(ys, acad, color=SERIES[0], width=0.7, label="学術誌（設計書の規則）")
    ax1.bar(ys, other, bottom=acad, color=SERIES[1], width=0.7, label="その他")
    ax1.set_ylabel("題名に「言語化」を含む雑誌記事（件）", fontsize=8, color=INK)
    ax1.legend(fontsize=7.5, frameon=False, loc="upper left")
    ax1.set_title(
        "掲載誌の種類別の件数（雑誌記事索引、題名に「言語化」を含み数えた記事）",
        fontsize=9,
        color=INK,
        loc="left",
    )
    _style(ax1)
    share = [period_share(cls, (y, y)).share for y in ys]
    ax2.plot(ys[:-1], share[:-1], color=SERIES[0], linewidth=1.6, marker="o", markersize=3)
    ax2.plot(ys[-2:], share[-2:], color=SERIES[0], linewidth=1.0, linestyle=":")
    ax2.plot([ys[-1]], [share[-1]], marker="o", markersize=4, mfc="white", mec=SERIES[0], ls="")
    for p, c in ((BASE, MUTED), (RECENT, SERIES[1])):
        s = period_share(cls, p).share
        ax2.hlines(s, p[0] - 0.5, p[1] + 0.5, color=c, linewidth=1.4)
        ax2.annotate(
            f"{p[0]}–{p[1]} の割合 {s:.1f}%",
            (p[0] - 0.5, s),
            xytext=(0, 4),
            textcoords="offset points",
            fontsize=7,
            color=c,
        )
    ax2.axhline(BASE_MIN, color=MUTED, linewidth=0.7, linestyle="--")
    ax2.set_ylim(0, 100)
    ax2.set_ylabel("学術誌の割合（%、年別）", fontsize=8, color=INK)
    ax2.set_title(
        "学術誌の割合（破線 = 判定の前提の 60%。横線 = 期間の割合）", fontsize=9, loc="left"
    )
    _style(ax2)
    ax2.set_xlabel(
        f"出版年（n = 26 年、のべ {len(cls)} 件。灰色の帯 = 基準期 2005–2014、"
        "橙の帯 = 比較期 2023–2025、白抜き・点線 = 2025 年は暫定）",
        fontsize=7.5,
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)

    print("# R5 掲載誌の種類（B1、2026-12-15）")
    rows = _load(args.data_dir)
    ys = list(range(SPAN[0], SPAN[1] + 1))
    names = [str(r["publication_name"] or "") for r in rows]
    cls = [(int(str(r["year"])), is_academic(n)) for r, n in zip(rows, names, strict=True)]
    cls_raw = [
        (int(str(r["year"])), is_academic(n, nfkc=False)) for r, n in zip(rows, names, strict=True)
    ]

    print("\n## データの点検")
    print(f"- 誌名が空の行: {sum(1 for _, a in cls if a is None)}")
    print(f"- 誌名が複数（| 区切り）の行: {sum(1 for n in names if '|' in n)}")
    print(f"- 異なる誌名の数: {len(set(names))}")
    print(
        "- NFKC を当てない版（casefold だけ）で分類が変わる行: "
        f"{sum(1 for a, b in zip(cls, cls_raw, strict=True) if a != b)}"
    )
    multi_ndlc = sum(1 for r in rows if "|" in str(r["ndlc"] or ""))
    print(
        f"- NDLC が空の行: {sum(1 for r in rows if not r['ndlc'])}、"
        f"NDLC が複数の行: {multi_ndlc}（最初の記号を使う）"
    )
    print(
        "- 誌名の文字列には、並列の誌名（「 = 」の後）、副誌名（「 : 」の後）、編者の表示"
        f"（「 / 」の後）が入ることがある。「 = 」を含む行 {sum(1 for n in names if ' = ' in n)}、"
        f"「 / 」を含む行 {sum(1 for n in names if ' / ' in n)}、"
        f"「 : 」を含む行 {sum(1 for n in names if ' : ' in n)}"
    )

    print("\n## 年別の件数（学術誌・その他、設計書の規則）")
    _head("年", "数えた記事", "学術誌", "その他", "学術誌の割合")
    yc = yearly_counts(cls, ys)
    for y in ys:
        a, o, m = yc[y]
        print(f"| {y} | {a + o + m} | {a} | {o} | {_pct(period_share(cls, (y, y)).share)} |")
    tot = period_share(cls, SPAN)
    print(
        f"| 計 | {tot.total + tot.missing} | {tot.academic} | {tot.total - tot.academic} "
        f"| {_pct(tot.share)} |"
    )

    print("\n## 期間ごと")
    _head(
        "期間", "数えた記事", "学術誌", "その他", "学術誌の割合", "年平均 学術誌", "年平均 その他"
    )
    for name, p in PERIODS:
        s = period_share(cls, p)
        n = p[1] - p[0] + 1
        print(
            f"| {name} | {s.total} | {s.academic} | {s.total - s.academic} | {_pct(s.share)} "
            f"| {s.academic / n:.1f} | {(s.total - s.academic) / n:.1f} |"
        )

    print("\n## B1 の判定（主仕様と、設計書が併記を決めた 2024 年までの版）")
    print(
        "判定: 基準期の学術誌の割合 >= 60% かつ 比較期が 15 ポイント以上低い → 整合。"
        "差が 5 ポイント未満、または比較期の方が高い → 不支持。間は部分的。"
        "基準期 < 60% → 不支持。"
    )
    _head("版", "基準期 学術誌 / 記事（割合）", "比較期 学術誌 / 記事（割合）", "差", "判定")
    _judge_rows("主仕様", cls, judged=True)

    print("\n探索的（判定に使わない）: 主仕様の判定が閾値にどれだけ近いか")
    for name, rec in (("2023–2025", RECENT), ("2023–2024", RECENT_2024)):
        b, r = period_share(cls, BASE), period_share(cls, rec)
        k = rows_to_flip(b, r)
        print(
            f"- 比較期 {name}: 比較期の「その他」の記事を {k} 件「学術誌」に移すと、"
            f"差が {GOOD_DROP:.0f} ポイントを下回り判定が整合でなくなる"
            f"（比較期 {r.total} 件、学術誌 {r.academic} → {r.academic + k}）"
            if k is not None
            else f"- 比較期 {name}: 整合でないので該当しない"
        )

    print("\n## 参考（分析者の併記、判定に使わない）")
    _head("版", "基準期 学術誌 / 記事（割合）", "比較期 学術誌 / 記事（割合）", "差", "判定")
    _judge_rows("NFKC を当てない版", cls_raw, judged=False)
    print(
        f"年の割合の単純平均: 基準期 {_pct(mean_of_yearly_shares(cls, BASE))}、"
        f"2023–2025 {_pct(mean_of_yearly_shares(cls, RECENT))}、"
        f"2023–2024 {_pct(mean_of_yearly_shares(cls, RECENT_2024))}"
    )

    print("\n## 探索的（判定に使わない）: 連載の回を除いた版（R3 の SERIES_PATTERNS）")
    ser = [any(p in str(r["title"]) for p in SERIES_PATTERNS) for r in rows]
    print(
        "除いた行: "
        + "、".join(
            f"{y} {n}"
            for y, n in sorted(Counter(c[0] for c, s in zip(cls, ser, strict=True) if s).items())
        )
    )
    for pat in SERIES_PATTERNS:
        sub = [c for c, r in zip(cls, rows, strict=True) if pat in str(r["title"])]
        kinds = Counter("学術誌" if a else "その他" for _, a in sub)
        jn = Counter(
            main_title(nm) for r, nm in zip(rows, names, strict=True) if pat in str(r["title"])
        )
        print(
            f"- {pat}: {len(sub)} 行（{dict(sorted(kinds.items()))}、掲載誌の本誌名 "
            f"{dict(sorted(jn.items()))}）"
        )
    cls_ns = [c for c, s in zip(cls, ser, strict=True) if not s]
    _head("版", "基準期 学術誌 / 記事（割合）", "比較期 学術誌 / 記事（割合）", "差", "判定")
    _judge_rows("連載の回を除く", cls_ns, judged=False)

    print("\n## 上位の誌（件数の多い順に 5 誌。並びが同じなら誌名の順）")
    cnt = Counter(names)
    for scope, per_ in (("全期間", SPAN), ("基準期 2005–2014", BASE), ("比較期 2023–2025", RECENT)):
        c = Counter(nm for (y, _), nm in zip(cls, names, strict=True) if per_[0] <= y <= per_[1])
        top = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        print(f"\n### {scope}（記事 {sum(c.values())} 件、誌 {len(c)}）")
        _head("誌名", "件数", "規則の分類")
        for nm, kk in top:
            print(f"| {nm} | {kk} | {'学術誌' if is_academic(nm) else 'その他'} |")
    print(f"\n1 件だけの誌: {sum(1 for v in cnt.values() if v == 1)} / {len(cnt)} 誌")

    print("\n## NDLC の区分別の構成（最初の記号の先頭の英字。意味は確かめていない）")
    for level, label in ((None, "先頭の英字すべて"), (1, "先頭 1 文字")):
        secs = [ndlc_section(str(r["ndlc"] or ""), level) for r in rows]
        keys = sorted(set(secs))
        print(f"\n### {label}")
        _head(
            "区分",
            "全期間",
            "基準期 2005–2014",
            "比較期 2023–2025",
            "2023–2024",
            "うち学術誌（全期間）",
        )
        for sec in keys:
            yrs_sec = [y for (y, _), s_ in zip(cls, secs, strict=True) if s_ == sec]
            cells = [
                str(sum(1 for y in yrs_sec if q[0] <= y <= q[1]))
                for q in (SPAN, BASE, RECENT, RECENT_2024)
            ]
            ac = sum(1 for (_, a), s_ in zip(cls, secs, strict=True) if s_ == sec and a)
            print(f"| {sec} | " + " | ".join(cells) + f" | {ac} |")

    print(
        "\n## 規則が誤って分けた例（値を見た後に分析者が誌名を読んで選んだ。探索的、網羅ではない）"
    )
    print(
        "誌名の文字列には並列の誌名・副誌名・編者の表示が入り、規則はその全体に当たる。"
        "誌の性格は確かめておらず、誌名から読んだだけである。"
    )
    for title, pfxs, want in (
        (
            "(1) 規則では学術誌だが、誌名から一般誌・業界誌・実務誌と読める誌",
            ACADEMIC_BUT_PRACTICE_LOOKING,
            True,
        ),
        (
            "(2) 規則では「その他」だが、誌名から学会・大学・研究集会の刊行物と読める誌",
            OTHER_BUT_ACADEMIC_LOOKING,
            False,
        ),
    ):
        hits = [
            (y, n)
            for (y, a), n in zip(cls, names, strict=True)
            if a is want and any(n.startswith(p) for p in pfxs)
        ]
        per = Counter(n for _, n in hits)
        print(
            f"\n{title}: {len(hits)} 行、{len(per)} 誌。基準期 "
            f"{sum(1 for y, _ in hits if BASE[0] <= y <= BASE[1])} 行、2023–2025 "
            f"{sum(1 for y, _ in hits if RECENT[0] <= y <= RECENT[1])} 行、2023–2024 "
            f"{sum(1 for y, _ in hits if RECENT_2024[0] <= y <= RECENT_2024[1])} 行"
        )
        _head("誌名", "行", "年")
        for nm, kk in sorted(per.items(), key=lambda kv: (-kv[1], kv[0])):
            yrs = sorted(y for y, nn in hits if nn == nm)
            print(f"| {nm} | {kk} | {', '.join(str(y) for y in yrs)} |")
    fixed = [(y, reclassify(n, a)) for (y, a), n in zip(cls, names, strict=True)]
    print("\n探索的（事後追加、判定に使わない）: (1)(2) の誌の分類を入れ替えた版")
    _head("版", "基準期 学術誌 / 記事（割合）", "比較期 学術誌 / 記事（割合）", "差", "判定")
    _judge_rows("(1)(2) を入れ替え", fixed, judged=False)
    _judge_rows(
        "(1) だけ入れ替え",
        [(y, reclassify(n, a, to_academic=())) for (y, a), n in zip(cls, names, strict=True)],
        judged=False,
    )
    _judge_rows(
        "(1)(2) を入れ替え、連載の回を除く",
        [c for c, s in zip(fixed, ser, strict=True) if not s],
        judged=False,
    )

    print(
        "\n参考（事後追加、判定に使わない）: 機械的に本誌名（最初の「 = 」「 / 」「 : 」より前）"
        "だけに規則を当てた版。並列の英語誌名にだけ Journal などがある学会誌・大学の雑誌も"
        "「その他」に移るので、(1) より広く逆向きの誤りを含む"
    )
    mt = [
        (int(str(r["year"])), is_academic(main_title(n))) for r, n in zip(rows, names, strict=True)
    ]
    moved = Counter(n for (_, a), (_, b), n in zip(cls, mt, names, strict=True) if a != b)
    print(
        f"分類が変わる行: {sum(moved.values())}（{len(moved)} 誌、すべて学術誌 → その他: "
        f"{all(a and not b for (_, a), (_, b) in zip(cls, mt, strict=True) if a != b)}）"
    )
    others = Counter(
        nm
        for (_, a), (_, b), nm in zip(cls, mt, names, strict=True)
        if a != b and not any(nm.startswith(p) for p in ACADEMIC_BUT_PRACTICE_LOOKING)
    )
    print(
        f"うち (1) に入っていない誌: {sum(others.values())} 行、{len(others)} 誌。"
        "件数の多い順・誌名の順に 5 誌の本誌名: "
        + "、".join(
            f"{main_title(nm)}（{k}）"
            for nm, k in sorted(others.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        )
    )
    _head("版", "基準期 学術誌 / 記事（割合）", "比較期 学術誌 / 記事（割合）", "差", "判定")
    _judge_rows("本誌名だけ", mt, judged=False)

    print("\n## 第 1 段 H3 の未検証の部分の記述（H3 の判定は変えない）")
    b = period_share(cls, BASE)
    pre = period_share(cls, (2000, 2004))
    print(
        f"基準期 2005–2014 の題名に「言語化」を含む雑誌記事 {b.total} 件のうち、"
        f"設計書の規則で学術誌に分かれたのは {b.academic} 件（{_pct(b.share)}）。"
        f"2000–2004 年は {pre.total} 件中 {pre.academic} 件（{_pct(pre.share)}）。"
    )

    fig_dir: Path = args.fig_dir
    fig_counts(cls, fig_dir / "r5_journal_kinds.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r5_*.png"))))


if __name__ == "__main__":
    main()
