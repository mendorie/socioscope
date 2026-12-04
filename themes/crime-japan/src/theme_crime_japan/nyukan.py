"""e-Stat 出入国管理統計 年報「国籍・地域別 出国外国人の滞在期間（短期滞在者）」. Pure.

Licence, statInfId and what was checked in the real files: design/data-sources.md（H3 の併記 3 の
ソース調査、crime-japan）。追加の分析 R2b（設計書 H3）の入力: 短期滞在者の延べ滞在の幅を、階級の
上限・下限から出す。

表があるのは 2012〜2021 年の年報だけ（2022 年以降の年報には無い）。1 ファイル 1 シートで、
「総数」の行と地域・国籍の行が並ぶ。**読むのは「総数」の行だけ**（R2b は国籍別の値を出さない）。

階級の見出しは fail-closed: ``BINS`` の 15 個と文言が違う・増減がある年は ``ValueError`` で止まる
（全角・半角・改行・空白の違いだけ NFKC と空白除去で吸収する）。階級を勝手に対応づけない。

年の確認: 表題にもセルにも年の表記が無いので、シート名 ``YY-00-NN``（年報の年の下 2 桁）で確かめる。
照合できる全国総数は他の staged に無い。
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from theme_crime_japan import npa

SOURCE = "estat_nyukan"
LICENSE = (
    "政府標準利用規約2.0（出典：政府統計の総合窓口(e-Stat)、出入国管理統計（出入国在留管理庁））"
)
BASE = "https://www.e-stat.go.jp/stat-search/file-download"


@dataclass(frozen=True)
class File:
    stat_inf_id: str
    file_kind: int


# 各年の年報の表。各ファイルは 2026-11-29 に取得して parse の検算を通したもの。
FILES: dict[int, File] = {
    2012: File("000021238897", 0),
    2013: File("000025370663", 0),
    2014: File("000030220414", 0),
    2015: File("000031419171", 0),
    2016: File("000031585944", 0),
    2017: File("000031724907", 0),
    2018: File("000031832804", 0),
    2019: File("000031961974", 0),
    2020: File("000032104460", 4),
    2021: File("000032216467", 4),
}

# (bin, 表の見出しを NFKC・空白除去したもの)。表の列の順。
_BIN_LABELS: tuple[tuple[str, str], ...] = (
    ("le_5d", "5日以内"),
    ("le_10d", "10日以内"),
    ("le_15d", "15日以内"),
    ("le_20d", "20日以内"),
    ("le_1m", "1月以内"),
    ("le_2m", "2月以内"),
    ("le_3m", "3月以内"),
    ("le_6m", "6月以内"),
    ("le_1y", "1年以内"),
    ("le_2y", "2年以内"),
    ("le_3y", "3年以内"),
    ("le_5y", "5年以内"),
    ("le_10y", "10年以内"),
    ("gt_10y", "10年を超える"),
    ("unknown", "不詳"),
)
BINS: tuple[str, ...] = tuple(b for b, _ in _BIN_LABELS)
COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "bin",  # 滞在期間の階級（le_5d … gt_10y / unknown = 不詳）
    "bin_label",  # 表の見出し（NFKC・空白除去）
    "departures",  # その年に出国した短期滞在者の人数（総数の行）
    "total",  # その年の総数（全行に同じ値）= 階級の和（不詳を含む）
    "file",
    "source",
)

Rows = list[list[object]]

_TOTAL = "総数"
_HEAD = "国籍・地域"
_TITLE = re.compile(r"^\d+国籍・地域別出国外国人の滞在期間\(短期滞在者\)$")
_SHEET = re.compile(r"^(\d\d)-00-\d+$")
_EXTS: tuple[str, ...] = ("xls", "xlsx")


def years() -> tuple[int, ...]:
    return tuple(FILES)


def url(year: int) -> str:
    f = FILES[year]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def raw_stem(year: int) -> str:
    return f"nyukan_short_stay_{year}"


def raw_name(year: int, ext: str) -> str:
    return f"{raw_stem(year)}.{ext}"


def raw_names(year: int) -> tuple[str, ...]:
    """The names the year's raw may have: the format (xls / xlsx) differs by year and is told
    from the payload, not from the URL."""
    return tuple(raw_name(year, ext) for ext in _EXTS)


def ext_of(payload: bytes) -> str | None:
    """xls / xlsx by magic number; None for anything else (an error page served with 200)."""
    return next((ext for ext in _EXTS if payload.startswith(npa.MAGIC[ext])), None)


def _nfkc(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(v)))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if 0 <= i < len(row) else None


def _count(v: object, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int | float) or float(v) != int(v) or v < 0:
        msg = f"{where}: cell {v!r} is not a count"
        raise ValueError(msg)
    return int(v)


def _sheet(year: int, sheets: Mapping[str, Rows]) -> tuple[str, Rows]:
    if len(sheets) != 1:
        msg = f"{year}: the workbook has {len(sheets)} sheets {sorted(sheets)} (expected 1)"
        raise ValueError(msg)
    ((name, rows),) = sheets.items()
    m = _SHEET.match(_nfkc(name))
    if not m:
        msg = f"{year} {name}: no year in the sheet name (expected YY-00-NN)"
        raise ValueError(msg)
    if 2000 + int(m.group(1)) != year:
        msg = f"{year} {name}: the sheet is not the {year} 年 table"
        raise ValueError(msg)
    return name, rows


def parse(year: int, sheets: Mapping[str, Rows], file: str) -> list[dict[str, object]]:
    """1 シートの表 → 1 行 = 滞在期間の階級（「総数」の行だけ。国籍・地域の行は読まない）。

    検算: シートが 1 つでシート名の年 = *year*、表題、「総数」の行が 1 つ、見出しが 総数 ＋ ``BINS``
    の 15 階級ちょうど（文言は NFKC・空白除去の後で完全一致）、セルが非負の整数、階級の和（不詳を
    含む）= 総数。どれかが合わなければ ``ValueError``。
    """
    name, rows = _sheet(year, sheets)
    where = f"{year} {name}"
    if not any(_TITLE.match(_nfkc(c)) for r in rows[:4] for c in r):
        msg = f"{where}: title is not 国籍・地域別 出国外国人の滞在期間（短期滞在者）"
        raise ValueError(msg)
    totals = [i for i, r in enumerate(rows) if _nfkc(_cell(r, 0)) == _TOTAL]
    if len(totals) != 1:
        msg = f"{where}: {len(totals)} 総数 rows (expected 1)"
        raise ValueError(msg)
    t = totals[0]
    h = next((i for i, r in enumerate(rows[:t]) if _nfkc(_cell(r, 0)) == _HEAD), None)
    if h is None:
        msg = f"{where}: header row (国籍・地域) not found above the 総数 row"
        raise ValueError(msg)
    width = max(len(r) for r in rows[h : t + 1])
    heads = {
        j: label
        for j in range(1, width)
        if (label := "".join(_nfkc(_cell(r, j)) for r in rows[h:t]))
    }
    expected = (_TOTAL, *(label for _, label in _BIN_LABELS))
    if tuple(heads.values()) != expected:
        msg = f"{where}: 階級の見出し {list(heads.values())} != {list(expected)}"
        raise ValueError(msg)
    stray = [j for j in range(1, width) if j not in heads and _nfkc(_cell(rows[t], j))]
    if stray:
        msg = f"{where}: 総数 row has values in columns without a heading {stray}"
        raise ValueError(msg)
    values = [_count(_cell(rows[t], j), f"{where}: 総数 {label}") for j, label in heads.items()]
    total, counts = values[0], values[1:]
    if sum(counts) != total:
        msg = f"{where}: 階級の和 {sum(counts)} != 総数 {total}"
        raise ValueError(msg)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "bin": bin_,
            "bin_label": label,
            "departures": n,
            "total": total,
            "file": file,
            "source": SOURCE,
        }
        for (bin_, label), n in zip(_BIN_LABELS, counts, strict=True)
    ]


def check_years(rows: Sequence[Mapping[str, object]]) -> tuple[int, ...]:
    """Staged 行が 2012〜2021 年の連続した 10 年で、各年に 15 階級が 1 回ずつあり、階級の和 = 総数
    であることを確かめて、年を返す（R2b の分析が使う）。欠け・余分な年・重複で ``ValueError``。"""
    by_year: dict[int, list[Mapping[str, object]]] = {}
    for r in rows:
        by_year.setdefault(int(str(r["year"])), []).append(r)
    expected = years()
    missing = [y for y in expected if y not in by_year]
    extra = sorted(y for y in by_year if y not in expected)
    if missing or extra:
        msg = f"years are not {expected[0]}〜{expected[-1]}: missing {missing}, unexpected {extra}"
        raise ValueError(msg)
    for year in expected:
        bins = sorted(str(r["bin"]) for r in by_year[year])
        if bins != sorted(BINS):
            msg = f"{year}: bins {bins} are not the {len(BINS)} bins once each"
            raise ValueError(msg)
        totals = {int(str(r["total"])) for r in by_year[year]}
        summed = sum(int(str(r["departures"])) for r in by_year[year])
        if totals != {summed}:
            msg = f"{year}: 階級の和 {summed} != 総数 {sorted(totals)}"
            raise ValueError(msg)
    return expected
