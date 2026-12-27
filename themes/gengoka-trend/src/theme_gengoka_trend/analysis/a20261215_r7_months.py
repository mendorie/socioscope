"""R7: ヒット作の前後の刊行月（第 2 段 B3）。記述のみ。

事前登録: design/themes/gengoka-trend.md「第 2 段: 背景の仮説」
  （2026-12-14。第 1 段の結果を見た後の事後追加）。
  仮定   一般向けの本は企画から刊行まで 6 か月以上かかる（確かめていない）。
  指標   2023-01〜2023-10 に刊行された、題名に「言語化」を含み数えた図書のうち、NDC が
         15・33・36・67・80・81 のいずれかで、ヒット作そのものを除いた冊数（刊行月は dcterms:date。
         月が無い書誌は除いて数を報告）。
  判定   4 冊以上 → 「ヒット作と同じ時期に、別々に企画された本が出ていた
         （追随だけでは説明できない）」。
         1 冊以下 → 「追随と矛盾しない」。2〜3 冊 → 判別できない。
  併記   2022-01〜2025-12 の月別の冊数。出版者ごとの冊数（1 冊だけの出版者の数、
         複数出した出版者の数。出版者名は載せない）。

設計書に定めが無く、分析者が値を見る前に決めたこと（2026-12-15 01:25 JST。report に書く）:
  - 書誌は bib_id で 1 回だけ数え、刊行年月は record_details の pub_year・pub_month
    （dcterms:date の「年.月」）を使う。同じ書誌の行で年月・NDC 綱が食い違えば止まる。
  - ヒット作は本題名を NFKC・空白除去したうえで「瞬時に」「言語化できる人」「うまくいく」を
    すべて含む書誌。
  - 月別の表は数えた全書誌（NDC を問わない）と 6 綱の書誌の 2 列。
  - 出版者は最初の名前を NFKC・空白除去したものを鍵にする。空は「出版者なし」として別に数える。
  - 窓を 2023-07・2023-12 までにした版は値だけ（探索的）。

決定的スクリプト。入力は data/staged/ndl/title_hits.parquet と record_details.parquet のみ。

    uv run python -m theme_gengoka_trend.analysis.a20261215_r7_months \
        [--data-dir data] [--fig-dir themes/gengoka-trend/reports/figures]
"""

from __future__ import annotations

import argparse
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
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
from theme_gengoka_trend.analysis.a20261215_r5_journals import join_details
from theme_gengoka_trend.terms import TARGET

NDC2_TARGET: tuple[str, ...] = ("15", "33", "36", "67", "80", "81")
WINDOW_START = (2023, 1)
WINDOW_END = (2023, 10)
HIT_PARTS: tuple[str, ...] = ("瞬時に", "言語化できる人", "うまくいく")
TEXT_HIGH = "ヒット作と同じ時期に、別々に企画された本が出ていた（追随だけでは説明できない）"
TEXT_MID = "判別できない"
TEXT_LOW = "追随と矛盾しない"


def _squash(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", s).split())


def is_hit_title(title: str) -> bool:
    t = _squash(title)
    return all(p in t for p in HIT_PARTS)


@dataclass(frozen=True)
class Book:
    bib_id: str
    title: str
    ndc2: str | None
    pub_year: int | None
    pub_month: int | None
    publisher: str | None


def _opt_int(v: object) -> int | None:
    return None if v is None else int(str(v))


def _opt_str(v: object) -> str | None:
    return None if v is None else str(v)


def dedupe_books(rows: Iterable[Mapping[str, object]]) -> list[Book]:
    """書誌 1 件 1 冊。同じ書誌の行で刊行年月・NDC 綱・出版者・題名が違えば止まる。"""
    seen: dict[str, Book] = {}
    for r in rows:
        b = Book(
            bib_id=str(r["bib_id"]),
            title=str(r["title"]),
            ndc2=_opt_str(r["ndc2"]),
            pub_year=_opt_int(r["pub_year"]),
            pub_month=_opt_int(r["pub_month"]),
            publisher=_opt_str(r["publisher"]),
        )
        old = seen.setdefault(b.bib_id, b)
        if old != b:
            msg = f"bib {b.bib_id}: rows differ ({old} vs {b})"
            raise ValueError(msg)
    return [seen[k] for k in sorted(seen)]


def _ym(b: Book) -> tuple[int, int] | None:
    if b.pub_year is None or b.pub_month is None:
        return None
    return (b.pub_year, b.pub_month)


@dataclass(frozen=True)
class Window:
    counted: list[str]  # 数えた書誌の bib_id
    no_month: int  # 刊行年は窓の年だが月が無い書誌
    other_ndc: int  # 窓に入るが NDC 綱が対象外
    no_ndc: int  # 窓に入るが NDC が無い
    excluded: list[str] = field(default_factory=list)  # 窓に入るヒット作


def window_count(
    books: Iterable[Book],
    *,
    start: tuple[int, int] = WINDOW_START,
    end: tuple[int, int] = WINDOW_END,
    ndc2s: Collection[str] = NDC2_TARGET,
    exclude: Collection[str] = (),
) -> Window:
    counted: list[str] = []
    excluded: list[str] = []
    no_month = other = no_ndc = 0
    for b in books:
        ym = _ym(b)
        if ym is None:
            if b.pub_year is not None and start[0] <= b.pub_year <= end[0]:
                no_month += 1
            continue
        if not start <= ym <= end:
            continue
        if b.bib_id in exclude:
            excluded.append(b.bib_id)
        elif b.ndc2 is None:
            no_ndc += 1
        elif b.ndc2 not in ndc2s:
            other += 1
        else:
            counted.append(b.bib_id)
    return Window(sorted(counted), no_month, other, no_ndc, sorted(excluded))


def judge_b3(n: int) -> str:
    if n >= 4:
        return TEXT_HIGH
    if n <= 1:
        return TEXT_LOW
    return TEXT_MID


def monthly_counts(
    books: Iterable[Book], start: tuple[int, int], end: tuple[int, int]
) -> dict[tuple[int, int], int]:
    c = Counter(ym for b in books if (ym := _ym(b)) is not None)
    out: dict[tuple[int, int], int] = {}
    y, m = start
    while (y, m) <= end:
        out[(y, m)] = c.get((y, m), 0)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def publisher_key(p: str | None) -> str | None:
    if p is None:
        return None
    first = p.split("|")[0]
    k = _squash(first)
    return k or None


@dataclass(frozen=True)
class Spread:
    publishers: int
    single: int
    multi: int
    max_books: int
    books_by_multi: int
    no_publisher: int


def publisher_spread(books: Iterable[Book]) -> Spread:
    c: Counter[str] = Counter()
    none = 0
    for b in books:
        k = publisher_key(b.publisher)
        if k is None:
            none += 1
        else:
            c[k] += 1
    multi = [n for n in c.values() if n > 1]
    return Spread(
        publishers=len(c),
        single=sum(1 for n in c.values() if n == 1),
        multi=len(multi),
        max_books=max(c.values(), default=0),
        books_by_multi=sum(multi),
        no_publisher=none,
    )


# ---- data / main --------------------------------------------------------------------------------

TABLE_START = (2022, 1)
TABLE_END = (2025, 12)
SOURCE_TEXT = "国立国会図書館サーチ API（国立国会図書館書誌データ、2026-12-13 取得）を加工して作成"


def _load(data_dir: Path) -> tuple[list[dict[str, object]], pl.DataFrame]:
    t = pl.read_parquet(data_dir / "staged" / "ndl" / "title_hits.parquet").filter(
        (pl.col("corpus") == "books") & (pl.col("term") == TARGET)
    )
    d = pl.read_parquet(data_dir / "staged" / "ndl" / "record_details.parquet").filter(
        (pl.col("corpus") == "books") & (pl.col("term") == TARGET)
    )
    counted = t.filter(pl.col("counted")).sort("year", "bib_id")
    rows = join_details(counted.iter_rows(named=True), d.iter_rows(named=True))
    print(
        f"title_hits（books・言語化）{t.height} 行（うち counted {counted.height}）、"
        f"record_details（books・言語化）{d.height} 行、"
        f"結合 {len(rows)} 行（1 対 1。欠け・重複なし）"
    )
    return rows, t


def _fmt_ym(y: int, m: int) -> str:
    return f"{y}-{m:02d}"


def fig_months(books: Sequence[Book], hit: Sequence[str], path: Path) -> None:
    plt = _plt()
    allm = monthly_counts(books, TABLE_START, TABLE_END)
    six = monthly_counts([b for b in books if b.ndc2 in NDC2_TARGET], TABLE_START, TABLE_END)
    hit_ym = {(b.pub_year, b.pub_month) for b in books if b.bib_id in hit}
    keys = list(allm)
    xs = list(range(len(keys)))
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    lo = keys.index(WINDOW_START)
    hi = keys.index(WINDOW_END)
    ax.axvspan(lo - 0.5, hi + 0.5, color="#fbeee6", zorder=0)
    ax.bar(
        xs,
        [allm[k] for k in keys],
        color="#d9d9d9",
        width=0.8,
        label="数えた図書（NDC を問わない）",
    )
    hitm = monthly_counts([b for b in books if b.bib_id in hit], TABLE_START, TABLE_END)
    six_wo = [six[k] - hitm[k] for k in keys]
    ax.bar(
        xs,
        six_wo,
        color=SERIES[0],
        width=0.5,
        label="うち NDC 15・33・36・67・80・81（ヒット作を除く。指標が数える本）",
    )
    ax.bar(
        xs,
        [hitm[k] for k in keys],
        bottom=six_wo,
        color=SERIES[1],
        width=0.5,
        label="ヒット作（指標の冊数から除く）",
    )
    for k in hit_ym:
        if k in allm:
            x = keys.index(k)
            ax.annotate(
                "ヒット作の刊行月",
                (x, allm[k]),
                xytext=(0, 12),
                textcoords="offset points",
                fontsize=7,
                color=SERIES[1],
                ha="center",
                arrowprops={"arrowstyle": "->", "color": SERIES[1], "lw": 0.8},
            )
    ax.set_xticks([i for i, k in enumerate(keys) if k[1] in (1, 4, 7, 10)])
    ax.set_xticklabels(
        [_fmt_ym(*k) for k in keys if k[1] in (1, 4, 7, 10)], rotation=60, fontsize=7
    )
    ax.set_ylabel("題名に「言語化」を含む図書（冊、書誌 1 件 1 冊）", fontsize=8, color=INK)
    ax.set_title(
        "題名に「言語化」を含む図書の刊行月（2022-01〜2025-12）", fontsize=10, color=INK, loc="left"
    )
    ax.legend(fontsize=7.5, frameon=False, loc="upper left")
    _style(ax)
    n = sum(allm.values())
    ax.set_xlabel(
        f"刊行年月（dcterms:date の「年.月」。n = 48 か月、{n} 冊。"
        "橙の帯 = 指標の窓 2023-01〜2023-10。"
        "2025 年は暫定）",
        fontsize=7.5,
    )
    fig.text(0.01, 0.01, f"出典: {SOURCE_TEXT}", fontsize=6, color=MUTED, ha="left")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT_DIR / "data")
    ap.add_argument("--fig-dir", type=Path, default=THEME_DIR / "reports" / "figures")
    args = ap.parse_args(argv)

    print("# R7 ヒット作の前後の刊行月（B3、2026-12-15）")
    rows, t = _load(args.data_dir)
    books = dedupe_books(rows)
    print(
        f"数えた行 {len(rows)} → 書誌 1 件 1 冊で {len(books)} 冊"
        "（同じ書誌の行で年月・NDC・出版者・題名は一致）"
    )

    print("\n## データの点検")
    multi = Counter(str(r["bib_id"]) for r in rows)
    dup = [b for b in books if multi[b.bib_id] > 1]
    print(
        f"- 2 つ以上の検索した年に出る書誌: {len(dup)}"
        f"（その行 {sum(multi[b.bib_id] for b in dup)} 行）"
    )
    for b in dup:
        yrs = sorted(int(str(r["year"])) for r in rows if r["bib_id"] == b.bib_id)
        print(f"  - 検索した年 {yrs}、刊行 {b.pub_year}.{b.pub_month}、NDC 綱 {b.ndc2}")
    by_y = Counter(b.pub_year for b in books)
    print(
        "- 刊行年（dcterms:date）別の冊数: "
        + "、".join(
            f"{y} {n}" for y, n in sorted(by_y.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))
        )
    )
    print(f"- 月が無い書誌: {sum(1 for b in books if b.pub_month is None)}")
    print(f"- NDC が無い書誌: {sum(1 for b in books if b.ndc2 is None)}")
    print(f"- 出版者が無い書誌: {sum(1 for b in books if publisher_key(b.publisher) is None)}")
    print(
        "- 出版者が複数（| 区切り）の書誌: "
        f"{sum(1 for b in books if b.publisher and '|' in b.publisher)}"
    )
    ddiff = [
        r
        for r in rows
        if r["pub_year"] is not None
        and str(r["issued"])[:4].isdigit()
        and int(str(r["issued"])[:4]) != int(str(r["pub_year"]))
    ]
    print(f"- 刊行年（dcterms:date）と title_hits の出版年（issued）が違う行: {len(ddiff)}")
    for r in ddiff:
        print(f"  - 検索した年 {r['year']}、issued {r['issued']}、date {r['date_raw']}")
    print(
        f"- 「言語化」の図書の検索で返った行のうち数えなかった行: {t.height - len(rows)}"
        "（本題名に語が無い・除外。月の集計には入れない）"
    )

    print(
        "\n## ヒット作の特定（本題名を NFKC・空白除去し、"
        "「瞬時に」「言語化できる人」「うまくいく」をすべて含む）"
    )
    hit = [b for b in books if is_hit_title(b.title)]
    print(f"- 当たった書誌: {len(hit)}")
    for b in hit:
        print(f"  - 本題名「{b.title}」、刊行 {b.pub_year}.{b.pub_month}、NDC 綱 {b.ndc2}")
    hit_ids = [b.bib_id for b in hit]
    near = [b for b in books if "言語化できる人" in b.title and b.bib_id not in hit_ids]
    print(f"- 本題名に「言語化できる人」を含むがヒット作でない書誌: {len(near)}")

    print("\n## B3 の指標（2023-01〜2023-10、NDC 15・33・36・67・80・81、ヒット作を除く）")
    w = window_count(books, exclude=hit_ids)
    print(f"- 冊数: {len(w.counted)}")
    print(f"- 判定: {judge_b3(len(w.counted))}")
    print(
        f"- 窓の中で除いた書誌: ヒット作 {len(w.excluded)}、NDC 綱が対象外 {w.other_ndc}、"
        f"NDC なし {w.no_ndc}。2023 年刊で月が無い書誌 {w.no_month}"
    )
    print("- 数えた書誌の刊行月と NDC 綱（題名は書かない）:")
    for bid in w.counted:
        b = next(x for x in books if x.bib_id == bid)
        print(f"  - {b.pub_year}-{b.pub_month:02d}、NDC 綱 {b.ndc2}")
    print(
        "判定: 4 冊以上 → 「"
        + TEXT_HIGH
        + "」。1 冊以下 → 「"
        + TEXT_LOW
        + "」。2〜3 冊 → 判別できない。"
    )

    ndc_full = {str(r["bib_id"]): str(r["ndc"] or "") for r in rows}
    known = [
        bid
        for bid in w.counted
        if ndc_full[bid] == "336.49" and next(x for x in books if x.bib_id == bid).pub_month == 6
    ]
    print(
        "- 設計者の事前知識との照合: 数えた書誌のうち 2023-06 刊・NDC 336.49 の書誌 "
        f"{len(known)} 冊（設計者が検索で見た「該当しうる 1 冊」に当たりうる）。"
        f"これを除いた冊数 {len(w.counted) - len(known)}"
    )
    n336 = sorted(
        (b.pub_month or 0, ndc_full[b.bib_id])
        for b in books
        if b.pub_year == 2023 and ndc_full[b.bib_id].startswith("336")
    )
    print(
        f"- 2023 年刊で NDC が 336 で始まる書誌: {len(n336)} 冊（刊行月と NDC: "
        + "、".join(f"{m:02d} 月 {c}" for m, c in n336)
        + "。設計者は 6 冊と知っていた）"
    )
    w336 = window_count(
        books,
        exclude=[*hit_ids, *(b.bib_id for b in books if ndc_full[b.bib_id].startswith("336"))],
    )
    print(
        "- 探索的（事後追加、判定に使わない）: NDC が 336 で始まる書誌をすべて除いた冊数 "
        f"{len(w336.counted)}（設計者は 2023 年の NDC 336 が 6 冊と知っていた。"
        f"窓の 7 冊のうち NDC 336 は {len(w.counted) - len(w336.counted)} 冊）"
    )
    print("\n探索的（判定に使わない）: 窓の終わりを変えた版（値だけ）")
    _head("窓", "冊数")
    for end in ((2023, 7), (2023, 10), (2023, 12)):
        ww = window_count(books, end=end, exclude=hit_ids)
        print(f"| 2023-01〜{_fmt_ym(*end)} | {len(ww.counted)} |")
    print(
        "\n探索的（判定に使わない）: NDC の条件を外した版"
        "（窓 2023-01〜2023-10、ヒット作を除く、値だけ）"
    )
    wn = [
        b
        for b in books
        if b.bib_id not in hit_ids
        and b.pub_year == 2023
        and b.pub_month is not None
        and 1 <= b.pub_month <= 10
    ]
    print(
        f"- 冊数: {len(wn)}（NDC 綱 "
        + "、".join(f"{k} {v}" for k, v in sorted(Counter(b.ndc2 or "なし" for b in wn).items()))
        + "）"
    )

    print("\n## 月別の冊数（2022-01〜2025-12、書誌 1 件 1 冊）")
    allm = monthly_counts(books, TABLE_START, TABLE_END)
    six = monthly_counts([b for b in books if b.ndc2 in NDC2_TARGET], TABLE_START, TABLE_END)
    _head("年月", "数えた図書", "うち NDC 15・33・36・67・80・81", "うちヒット作")
    hit_ym = Counter((b.pub_year, b.pub_month) for b in hit)
    for k in allm:
        print(f"| {_fmt_ym(*k)} | {allm[k]} | {six[k]} | {hit_ym.get(k, 0)} |")
    for y in range(TABLE_START[0], TABLE_END[0] + 1):
        ya = sum(v for k, v in allm.items() if k[0] == y)
        ys_ = sum(v for k, v in six.items() if k[0] == y)
        nm = sum(1 for b in books if b.pub_year == y and b.pub_month is None)
        print(f"- {y} 年: {ya} 冊（うち 6 綱 {ys_}）、月が無く表に入らない書誌 {nm}")

    print("\n## 出版者ごとの冊数（出版者名は出さない）")
    in_window = [b for b in books if b.bib_id in w.counted]
    scope = [b for b in books if b.pub_year is not None and 2022 <= b.pub_year <= 2025]
    _head(
        "範囲",
        "冊数",
        "出版者の数",
        "1 冊だけの出版者",
        "複数出した出版者",
        "複数出した出版者の冊数",
        "最多の出版者の冊数",
        "出版者なし",
    )
    for name, bs in (
        ("指標の窓の書誌（2023-01〜10、6 綱、ヒット作を除く）", in_window),
        ("2022–2025 年刊の数えた図書（NDC を問わない）", scope),
        ("2023–2025 年刊の数えた図書", [b for b in scope if b.pub_year and b.pub_year >= 2023]),
    ):
        sp = publisher_spread(bs)
        print(
            f"| {name} | {len(bs)} | {sp.publishers} | {sp.single} | {sp.multi} "
            f"| {sp.books_by_multi} | {sp.max_books} | {sp.no_publisher} |"
        )
    if hit:
        hk = publisher_key(hit[0].publisher)
        same = [b for b in scope if publisher_key(b.publisher) == hk and b.bib_id not in hit_ids]
        print(
            "\n探索的（判定に使わない）: ヒット作と同じ出版者の、2022–2025 年刊の数えた図書"
            f"（ヒット作を除く）: {len(same)} 冊（刊行年月 "
            + "、".join(
                sorted(
                    f"{b.pub_year}-{b.pub_month:02d}" if b.pub_month else f"{b.pub_year}"
                    for b in same
                )
            )
            + "）"
        )

    fig_dir: Path = args.fig_dir
    fig_months(books, hit_ids, fig_dir / "r7_months.png")
    print("\n図:", ", ".join(p.name for p in sorted(fig_dir.glob("r7_*.png"))))


if __name__ == "__main__":
    main()
