"""警察白書 令和 8 年版 図表 4-10 永住者の検挙状況の推移（平成 28 年〜令和 7 年）. Pure.

Licence, URL and what was checked in the real file: design/data-sources.md（警察白書 令和 8 年版
図表 4-10、crime-japan R3b）。R3b の点検「永住者のみの版」の分子（永住者の刑法犯検挙人員）。

対象は在留資格「永住者」の者の検挙件数・検挙人員、2016–2025 年（永住者の配偶者等・特別永住者は
含まない）。図表ごとの xlsx で、シート ``4-10`` は 表題／空行／年の見出し（``平成28``, 29, 30,
``令和元``, 2, …, 7）／総検挙・刑法犯・特別法犯 × 件数（件）・人員（人）の 6 行。数値は整数で、
欠損記号は無い。表題・見出し・行ラベルが違うか、整数でないセルがあれば ``ValueError`` で止まる。
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence

from theme_crime_japan import npa

SOURCE = "npa_hakusho_r08"
LICENSE = "PDL1.0（出典：警察庁ウェブサイト）"
URL = "https://www.npa.go.jp/hakusyo/r08/honbun/excel/cc4z00100.xlsx"
PAGE_URL = "https://www.npa.go.jp/hakusyo/r08/honbun/menu.html"
RAW_NAME = "R08_hakusho_cc4z00100.xlsx"
SHEET = "4-10"
EDITION = "R08"
TABLE_NO = "図表4-10"
YEARS: tuple[int, ...] = tuple(range(2016, 2026))

COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "law_category",  # all（総検挙）/ penal_code / special_law
    "metric",  # cleared_cases / arrested_persons
    "value",
    "edition",
    "table_no",
    "source",
)

_TITLE = "永住者の検挙状況の推移"
# 年の見出し（NFKC・空白除去後）。平成 28 年 = 2016 … 令和元年 = 2019 … 令和 7 年 = 2025。
_YEAR_HEAD = ["平成28", "29", "30", "令和元", "2", "3", "4", "5", "6", "7"]
_FIRST = 3  # column of the first year
# (区分, 法区分, 指標) の 3 列のラベル → (law_category, metric)。この順で 6 行ちょうど。
_ROWS: tuple[tuple[tuple[str, str, str], tuple[str, str]], ...] = (
    (("総検挙", "", "件数(件)"), ("all", "cleared_cases")),
    (("", "", "人員(人)"), ("all", "arrested_persons")),
    (("", "刑法犯", "件数(件)"), ("penal_code", "cleared_cases")),
    (("", "", "人員(人)"), ("penal_code", "arrested_persons")),
    (("", "特別法犯", "件数(件)"), ("special_law", "cleared_cases")),
    (("", "", "人員(人)"), ("special_law", "arrested_persons")),
)
_PARTS = ("penal_code", "special_law")
_CHECKED_METRIC = "arrested_persons"
_OTHER_GROUP = "foreign_other"


def _nfkc(v: object) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else unicodedata.normalize("NFKC", re.sub(r"\s+", "", str(v)))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if i < len(row) else None


def _count(v: object, where: str) -> int:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        msg = f"{where}: cell {v!r} is not a count"
        raise ValueError(msg)
    return v


def parse(sheets: npa.Sheets) -> list[dict[str, object]]:
    """図表 4-10 → 1 行 = 年 × 法区分 × 指標（60 行）。

    検算: シート名、表題（図表 4-10・「永住者の検挙状況の推移」）、年の見出しが平成 28 年〜令和 7 年
    の 10 列ちょうど、行ラベルが 6 行ちょうど、セルが 0 以上の整数、総検挙 = 刑法犯 + 特別法犯
    （件数・人員、全年）。表の下の空行と「注」の行は読まない。
    """
    if SHEET not in sheets:
        msg = f"sheet {SHEET} not found"
        raise ValueError(msg)
    rows = [r for r in sheets[SHEET] if any(_nfkc(c) for c in r)]
    title = _nfkc(_cell(rows[0], 0)) if rows else ""
    if not title.startswith(TABLE_NO) or _TITLE not in title:
        msg = f"title is not {TABLE_NO} {_TITLE} ({title!r})"
        raise ValueError(msg)
    head = [_nfkc(c) for c in rows[1][_FIRST:]] if len(rows) > 1 else []
    while head and not head[-1]:
        head.pop()
    if head != _YEAR_HEAD:
        msg = f"year header is not {'／'.join(_YEAR_HEAD)} ({head})"
        raise ValueError(msg)
    body = rows[2:]
    for i, r in enumerate(body):
        if _nfkc(_cell(r, 0)).startswith("注"):
            body = body[:i]
            break
    labels = [tuple(_nfkc(_cell(r, i)) for i in range(_FIRST)) for r in body]
    if labels != [k for k, _ in _ROWS]:
        msg = f"rows are {labels} (expected {[k for k, _ in _ROWS]})"
        raise ValueError(msg)
    values: dict[tuple[str, str], list[int]] = {}
    for r, (_, (law, metric)) in zip(body, _ROWS, strict=True):
        values[law, metric] = [
            _count(_cell(r, _FIRST + i), f"{law} {metric} {year}") for i, year in enumerate(YEARS)
        ]
    for metric in dict.fromkeys(m for _, m in values):
        for i, year in enumerate(YEARS):
            total, parts = values["all", metric][i], [values[w, metric][i] for w in _PARTS]
            if total != sum(parts):
                msg = f"{metric} {year}: 総検挙 {total} != 刑法犯 + 特別法犯 {sum(parts)}"
                raise ValueError(msg)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "law_category": law,
            "metric": metric,
            "value": cells[i],
            "edition": EDITION,
            "table_no": TABLE_NO,
            "source": SOURCE,
        }
        for (law, metric), cells in values.items()
        for i, year in enumerate(YEARS)
    ]


def check_against_foreign(
    rows: Sequence[Mapping[str, object]], foreign: Sequence[Mapping[str, object]]
) -> None:
    """永住者の検挙人員 ≤ 犯罪統計書「年次別 外国人」（``staged/npa/hanzai_tokei_foreign``）の
    「その他の外国人」の検挙人員（同じ年は最新年版）。刑法犯・特別法犯の全年で確かめる。

    永住者は「その他の外国人」の一部なので、上回る年があれば表の対象の理解が違う。別の公表物
    どうしの照合で、上回る年・相手の値が無い年を全部挙げて止める。
    """
    best: dict[tuple[int, str], Mapping[str, object]] = {}
    for r in foreign:
        if r["group"] != _OTHER_GROUP:
            continue
        key = (int(str(r["year"])), str(r["law_category"]))
        kept = best.get(key)
        if kept is None or _edition_year(r) > _edition_year(kept):
            best[key] = r
    mine = {
        (str(r["law_category"]), int(str(r["year"]))): int(str(r["value"]))
        for r in rows
        if r["metric"] == _CHECKED_METRIC and r["law_category"] in _PARTS
    }
    if not mine:
        msg = f"{TABLE_NO}: no rows of 検挙人員 to check"
        raise ValueError(msg)
    bad: list[str] = []
    for (law, year), value in sorted(mine.items()):
        other = best.get((year, law))
        theirs = None if other is None else other["arrested_persons"]
        if theirs is None:
            bad.append(f"{law} {year}: 犯罪統計書のその他の外国人の検挙人員が無い")
        elif value > int(str(theirs)):
            bad.append(f"{law} {year}: 永住者 {value} > その他の外国人 {theirs}")
    if bad:
        raise ValueError(f"{TABLE_NO}: " + "; ".join(bad))


def _edition_year(row: Mapping[str, object]) -> int:
    return npa.EDITIONS[str(row["edition"])].year
