"""e-Stat 在留外国人統計（出入国在留管理庁）第 1 表: 各年末の在留外国人数. Pure.

Licence, URLs and what was checked in the real files: design/data-sources.md（e-Stat 在留外国人
統計、crime-japan）。H3〜H5 の分母。

「在留外国人」= 中長期在留者＋特別永住者（2012 年 7 月の在留管理制度から）。短期滞在者は入らない
ので、警察統計の「来日外国人」（短期滞在を含み、永住者等を除く）とは母集団が違う。

第 1 表「国籍・地域別 在留資格別 在留外国人」は年末ごとに 1 ファイルで、様式が 2 種類ある:

- wide（2012–2021 年末）: 1 行 = 国籍・地域、1 列 = 在留資格。総数の行と「総数」の列の交点を読む。
  2018 年末までは国名が 2 列目に入り、総数の列が 1 つ右にずれる。
- long（2022 年末以降）: 1 行 = 州 × 国籍・地域 × 在留資格（2022 年末だけ 在留目的 の列がある）。

ここでは全国の総数だけを取る。検算: 総数 = 7 地域（州）の小計の和。

年齢 × 男女別（H4 の間接標準化で当てはめる構成）は「国籍・地域別 年齢・男女別 在留外国人」
（2022 年末まで第 2 表、2023 年末から第 3 表）の総数の行を ``parse_age`` で読む（``AGE_FILES``）:

- wide（2016–2021 年末）: 列 = 総数（計・男・女）と各歳（男・女）〜「８０歳以上」。2016・2017 年末は
  「不詳」の列がある。
- long（2022 年末以降）: 1 行 = 州 × 国籍・地域 × 年齢（5 歳階級）× 性別（計・男・女・その他）。

都道府県別の在留外国人数（H5 の都道府県 × 年パネルの説明変数）は ``PREF_FILES`` の表から読む。
年によって載っている表が違う:

- wide（2012–2020 年末 第 4 表「都道府県別 国籍・地域別 在留外国人」）: 1 行 = 都道府県、総数の列。
- city（2021 年末以降の市区町村別の表）: コードが ``NN000`` の行が都道府県。
- table_data（2024 年末以降「在留外国人統計テーブルデータ」、約 20 MB）: 1 行 = 国籍 × 在留資格 ×
  性別 × 年齢 × 都道府県。都道府県で合計する。ピボットのシート（キャッシュ値）は読まない。
  このファイルだけはシート全体をメモリに載せず、``read_table_data`` が bytes から流し読みする
  （``parse_pref_table_data`` = 読み ＋ ``pref_rows_from_table_data``）。

どの様式も 47 都道府県と「未定・不詳」が 1 回ずつ。和は第 1 表の総数と照合する
（``check_pref_total``）。

在留資格 × 性別 × 年齢（各歳）の全国計（R3b: 14 歳の実数、来日外国人／定着居住者の分母）は、
同じ「テーブルデータ」の 2016–2025 年末（``STATUS_FILES``）から ``read_table_data`` →
``status_age_rows`` で作る。1 回の流し読みで都道府県別と資格 × 性別 × 年齢の両方を数える
（``TableData``）。様式は年で違う（列の順、シート名、年齢・性別の表記。``_TABLE_DATA_HEADS``
ほか）。
検算は ``check_status_age_total``（第 1 表の総数）と ``check_status_age_against_age``（年齢 ×
男女別の表）。
"""

import io
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from theme_crime_japan import npa

SOURCE = "estat_zairyu"
LICENSE = (
    "政府標準利用規約2.0（出典：政府統計の総合窓口(e-Stat)、在留外国人統計（出入国在留管理庁））"
)
BASE = "https://www.e-stat.go.jp/stat-search/file-download"


@dataclass(frozen=True)
class File:
    stat_inf_id: str
    file_kind: int


# 年末（12 月末）の第 1 表。各ファイルは 2026-11-29 に取得して parse の検算を通したもの。
FILES: dict[int, File] = {
    2012: File("000021315227", 0),
    2013: File("000024395065", 0),
    2014: File("000029226524", 0),
    2015: File("000031399575", 0),
    2016: File("000031557945", 0),
    2017: File("000031669224", 0),
    2018: File("000031832809", 0),
    2019: File("000031964914", 0),
    2020: File("000032104290", 4),
    2021: File("000032212359", 4),
    2022: File("000040068461", 0),
    2023: File("000040186952", 0),
    2024: File("000040292366", 0),
    2025: File("000040472260", 0),
}

# 年末（12 月末）の年齢 × 男女別の表。2026-11-29 に取得して parse_age の検算を通したもの。
AGE_FILES: dict[int, File] = {
    2016: File("000031557947", 0),
    2017: File("000031669226", 0),
    2018: File("000031832811", 0),
    2019: File("000031964916", 0),
    2020: File("000032104292", 4),
    2021: File("000032213274", 4),
    2022: File("000040068660", 0),
    2023: File("000040186954", 0),
    2024: File("000040292369", 0),
    2025: File("000040472263", 0),
}
AGE_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "as_of",
    "age_lo",
    "age_hi",  # NULL = 以上（最高齢の階級）。年齢不詳は age_lo も NULL
    "age_label",  # "17" / "10-14" / "80+" / "unknown"
    "sex",  # male / female / other（other は long 様式のみ）
    "foreign_residents",
    "file",
    "source",
)
AGE_UNKNOWN = "unknown"


@dataclass(frozen=True)
class PrefFile:
    stat_inf_id: str
    file_kind: int
    layout: str  # wide / city / table_data


# 年末（12 月末）の都道府県別の数が取れる表。2026-11-29 に取得して検算を通したもの。
PREF_FILES: dict[int, PrefFile] = {
    2012: PrefFile("000021315232", 0, "wide"),
    2013: PrefFile("000024395141", 0, "wide"),
    2014: PrefFile("000029226529", 0, "wide"),
    2015: PrefFile("000031399580", 0, "wide"),
    2016: PrefFile("000031559330", 0, "wide"),
    2017: PrefFile("000031669229", 0, "wide"),
    2018: PrefFile("000031832814", 0, "wide"),
    2019: PrefFile("000031964919", 0, "wide"),
    2020: PrefFile("000032104295", 4, "wide"),
    2021: PrefFile("000032213255", 0, "city"),
    2022: PrefFile("000040068661", 0, "city"),
    2023: PrefFile("000040186955", 0, "city"),
    2024: PrefFile("000040292372", 0, "table_data"),
    2025: PrefFile("000040472265", 0, "table_data"),
}
PREF_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "as_of",
    "unit",  # pref:<2 桁コード> / unknown（未定・不詳）
    "foreign_residents",
    "file",
    "source",
)
PREF_UNKNOWN = "unknown"

# 年末（12 月末）の「在留外国人統計テーブルデータ」（国籍・地域 × 在留資格 × 性別 × 年齢各歳 ×
# 都道府県）。在留資格 × 性別 × 年齢の全国計に使う。2024・2025 年末は PREF_FILES と同じファイル。
STATUS_FILES: dict[int, File] = {
    2016: File("000040281956", 0),
    2017: File("000040281959", 0),
    2018: File("000040281962", 0),
    2019: File("000032257717", 0),
    2020: File("000032104608", 0),
    2021: File("000032213277", 0),
    2022: File("000040068664", 0),
    2023: File("000040186956", 0),
    2024: File("000040292372", 0),
    2025: File("000040472265", 0),
}

STATUS_AGE_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "as_of",
    "status",  # 在留資格の名称（表記のまま。NFKC・空白除去だけ）
    "status_code",  # 表のコード（"35" など）
    "sex",  # male / female / other
    "age",  # 各歳。上端の階級はその下限。年齢不詳は NULL
    "age_open",  # True = 「◯歳以上」の階級（age はその下限）
    "age_unknown",  # True = 年齢不詳（age は NULL）
    "foreign_residents",
    "file",
    "source",
)
# R3b の「定着居住者」の 3 資格。どの年の表にもこの名称で載っていること（無ければ止める）。
SETTLED_STATUSES: tuple[str, ...] = ("永住者", "永住者の配偶者等", "特別永住者")

_REGIONS_WIDE = ("アジア", "ヨーロッパ", "アフリカ", "北米", "南米", "オセアニア", "無国籍")
_REGIONS_LONG = (
    "アジア",
    "ヨーロッパ",
    "アフリカ",
    "北アメリカ",
    "南アメリカ",
    "オセアニア",
    "無国籍",
)
_TOTAL = "総数"
COLUMNS: tuple[str, ...] = ("iso3", "year", "as_of", "foreign_residents", "file", "source")

Rows = list[list[object]]


def years() -> tuple[int, ...]:
    return tuple(FILES)


def url(year: int) -> str:
    f = FILES[year]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def raw_name(year: int) -> str:
    return f"zairyu_{year}_12.xlsx"


def age_years() -> tuple[int, ...]:
    return tuple(AGE_FILES)


def age_url(year: int) -> str:
    f = AGE_FILES[year]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def age_raw_name(year: int) -> str:
    return f"zairyu_age_{year}_12.xlsx"


def pref_years() -> tuple[int, ...]:
    return tuple(PREF_FILES)


def pref_url(year: int) -> str:
    f = PREF_FILES[year]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def pref_raw_name(year: int) -> str:
    return f"zairyu_pref_{year}_12.xlsx"


def status_years() -> tuple[int, ...]:
    return tuple(STATUS_FILES)


def status_url(year: int) -> str:
    f = STATUS_FILES[year]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def status_raw_name(year: int) -> str:
    """The raw name of the year's テーブルデータ. A file that is already fetched for the
    prefecture table (same statInfId) keeps that raw name, so it is stored once."""
    pref = PREF_FILES.get(year)
    if pref is not None and pref.stat_inf_id == STATUS_FILES[year].stat_inf_id:
        return pref_raw_name(year)
    return f"zairyu_table_data_{year}_12.xlsx"


# ---- helpers ---------------------------------------------------------------------------


def _squash(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", "", str(v))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if 0 <= i < len(row) else None


def _int(v: object, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int | float) or float(v) != int(v):
        msg = f"{where}: non-integer cell {v!r}"
        raise ValueError(msg)
    return int(v)


def _check_regions(
    total: int, regions: Mapping[str, int], names: Sequence[str], where: str
) -> None:
    missing = [n for n in names if n not in regions]
    if missing:
        msg = f"{where}: no subtotal row for 地域 {'・'.join(missing)}"
        raise ValueError(msg)
    if sum(regions.values()) != total:
        msg = f"{where}: 総数 {total} != 地域の小計の和 {sum(regions.values())}"
        raise ValueError(msg)


# ---- layouts ---------------------------------------------------------------------------

_WIDE_SHEET = re.compile(r"^(\d\d)-12-01")
_WIDE_TITLE = "第１表国籍・地域別在留資格（在留目的）別在留外国人"


def _parse_wide(name: str, rows: Rows, year: int) -> int:
    where = f"{year} {name}"
    m = _WIDE_SHEET.match(name)
    if not m or 2000 + int(m.group(1)) != year:
        msg = f"{where}: the sheet is not the {year} 年 12 月末 table"
        raise ValueError(msg)
    if not any(_squash(c) == _WIDE_TITLE for r in rows[:4] for c in r):
        msg = f"{where}: title is not 第１表 国籍・地域別 在留資格（在留目的）別 在留外国人"
        raise ValueError(msg)
    t = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == _TOTAL), None)
    if t is None:
        msg = f"{where}: 総数 row not found"
        raise ValueError(msg)
    columns = {j for r in rows[:t] for j, c in enumerate(r) if _squash(c) == _TOTAL}
    if len(columns) != 1:
        msg = f"{where}: header has {len(columns)} 総数 columns (expected 1)"
        raise ValueError(msg)
    col = columns.pop()
    total = _int(_cell(rows[t], col), f"{where}: 総数")
    regions: dict[str, int] = {}
    for r in rows[t + 1 :]:
        label = _squash(_cell(r, 0))
        if label in _REGIONS_WIDE:
            if label in regions:
                msg = f"{where}: 地域 {label} appears twice"
                raise ValueError(msg)
            regions[label] = _int(_cell(r, col), f"{where}: {label}")
    _check_regions(total, regions, _REGIONS_WIDE, where)
    return total


_LONG_HEAD = ("時点", "州", "国籍・地域", "在留資格")
_VALUE_HEAD = "在留外国人数"
_PURPOSE_HEAD = "在留目的"
_REIWA = 2018


def _period_year(cell: object) -> int | None:
    s = _squash(cell)
    if m := re.match(r"^(\d{4})年12月末$", s):
        return int(m.group(1))
    if m := re.match(r"^令和(\d{1,2})年12月末$", s):
        return _REIWA + int(m.group(1))
    return None


def _parse_long(name: str, rows: Rows, h: int, year: int) -> int:
    where = f"{year} {name}"
    head = [_squash(c) for c in rows[h]]
    while head and not head[-1]:
        head.pop()
    if head not in ([*_LONG_HEAD, _VALUE_HEAD], [*_LONG_HEAD, _PURPOSE_HEAD, _VALUE_HEAD]):
        msg = f"{where}: header columns changed ({head})"
        raise ValueError(msg)
    value = len(head) - 1
    purpose = head.index(_PURPOSE_HEAD) if _PURPOSE_HEAD in head else None
    totals: list[int] = []
    regions: dict[str, int] = {}
    for r in rows[h + 1 :]:
        if not any(c is not None for c in r):
            continue
        if _period_year(_cell(r, 0)) != year:
            msg = f"{where}: 時点 {_cell(r, 0)!r} is not {year} 年 12月末"
            raise ValueError(msg)
        if _squash(_cell(r, 3)) != _TOTAL:
            continue
        if purpose is not None and _squash(_cell(r, purpose)) != "計":
            continue
        region, nationality = _squash(_cell(r, 1)), _squash(_cell(r, 2))
        if region == _TOTAL and nationality == _TOTAL:
            totals.append(_int(_cell(r, value), f"{where}: 総数"))
        elif region != _TOTAL and nationality in (_TOTAL, region):
            # The subtotal row normally has 国籍・地域 = 総数; the 2023 年末 table labels
            # オセアニア's with the region name instead.
            if region in regions:
                msg = f"{where}: 地域 {region} has two subtotal rows"
                raise ValueError(msg)
            regions[region] = _int(_cell(r, value), f"{where}: {region}")
    if len(totals) != 1:
        msg = f"{where}: {len(totals)} 総数 rows (expected 1)"
        raise ValueError(msg)
    extra = [n for n in regions if n not in _REGIONS_LONG]
    if extra:
        msg = f"{where}: unexpected 地域 {extra}"
        raise ValueError(msg)
    _check_regions(totals[0], regions, _REGIONS_LONG, where)
    return totals[0]


def parse(year: int, sheets: Mapping[str, Rows]) -> dict[str, object]:
    """One year-end file → 1 行（その年末の在留外国人数）。検算: 総数 = 7 地域の小計の和。"""
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{year}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
    h = next((i for i, r in enumerate(rows[:10]) if _squash(_cell(r, 0)) == "時点"), None)
    total = _parse_wide(name, rows, year) if h is None else _parse_long(name, rows, h, year)
    return {
        "iso3": "JPN",
        "year": year,
        "as_of": f"{year}-12-31",
        "foreign_residents": total,
        "file": FILES[year].stat_inf_id,
        "source": SOURCE,
    }


# ---- 年齢 × 男女別（総数の行）---------------------------------------------------------------

_Band = tuple[int | None, int | None, str]  # (age_lo, age_hi, age_label)
_UNKNOWN_BAND: _Band = (None, None, AGE_UNKNOWN)


def _nfkc(v: object) -> str:
    """全角・半角の表記ゆれ（「０～４歳」「0～4歳」）を揃える。「～」は NFKC で "~" になる。"""
    return unicodedata.normalize("NFKC", _squash(v))


def _band(label: object, where: str) -> _Band:
    s = _nfkc(label)
    if m := re.match(r"^(\d{1,3})歳$", s):
        return int(m.group(1)), int(m.group(1)), m.group(1)
    if m := re.match(r"^(\d{1,3})[~〜](\d{1,3})歳$", s):
        return int(m.group(1)), int(m.group(2)), f"{m.group(1)}-{m.group(2)}"
    if m := re.match(r"^(\d{1,3})歳以上$", s):
        return int(m.group(1)), None, f"{m.group(1)}+"
    if s == "不詳":
        return _UNKNOWN_BAND
    msg = f"{where}: unknown age label {s!r}"
    raise ValueError(msg)


def _check_bands(bands: Sequence[_Band], where: str) -> None:
    """0 歳から切れ目なく並び、最後が「◯歳以上」（その後に不詳があってもよい）。"""
    known = [b for b in bands if b != _UNKNOWN_BAND]
    expected = 0
    for lo, hi, label in known:
        if (
            lo != expected
            or (hi is None) != (label == known[-1][2])
            or (hi is not None and hi < lo)
        ):
            msg = (
                f"{where}: age classes are not contiguous from 0 to an open top class (at {label})"
            )
            raise ValueError(msg)
        expected = (hi if hi is not None else lo) + 1
    if not known or bands.count(_UNKNOWN_BAND) > 1 or _UNKNOWN_BAND in bands[:-1]:
        msg = f"{where}: age classes are not contiguous from 0 to an open top class"
        raise ValueError(msg)


_Counts = dict[str, int]  # sex (both / male / female / other) -> 人


def _check_age_counts(
    total: _Counts, by_band: Sequence[tuple[_Band, _Counts]], sexes: Sequence[str], where: str
) -> None:
    for label, counts in [("総数", total), *((b[2], c) for b, c in by_band)]:
        if "both" in counts and counts["both"] != sum(counts[s] for s in sexes):
            parts = " + ".join(str(counts[s]) for s in sexes)
            msg = f"{where}: {label}: 計 {counts['both']} != 男 + 女（+ その他）({parts})"
            raise ValueError(msg)
    for sex in sexes:
        summed = sum(c[sex] for _, c in by_band)
        if summed != total[sex]:
            msg = f"{where}: {sex}: 年齢の和 {summed} != 総数 {total[sex]}"
            raise ValueError(msg)


_AGE_WIDE_SHEET = re.compile(r"^(\d\d)-12-02")
_AGE_WIDE_TITLE = "第2表国籍・地域別年齢・男女別在留外国人"


def _age_wide(name: str, rows: Rows, year: int) -> tuple[_Counts, list[tuple[_Band, _Counts]]]:
    where = f"{year} {name}"
    m = _AGE_WIDE_SHEET.match(name)
    if not m or 2000 + int(m.group(1)) != year:
        msg = f"{where}: the sheet is not the {year} 年 12 月末 年齢・男女別 table"
        raise ValueError(msg)
    if not any(_nfkc(c) == _AGE_WIDE_TITLE for r in rows[:4] for c in r):
        msg = f"{where}: title is not 第２表 国籍・地域別 年齢・男女別 在留外国人"
        raise ValueError(msg)
    t = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == _TOTAL), None)
    if t is None or t < 2:
        msg = f"{where}: 総数 row not found"
        raise ValueError(msg)
    found = [
        (i, j) for i, r in enumerate(rows[:t]) for j, c in enumerate(r) if _squash(c) == _TOTAL
    ]
    if len(found) != 1 or found[0][0] + 1 >= t:
        msg = f"{where}: header has {len(found)} 総数 columns (expected 1)"
        raise ValueError(msg)
    h, col = found[0]
    head, sub = rows[h], rows[h + 1]
    # 総数 = 計・男・女 の 3 列、続いて年齢区分ごとに 男・女 の 2 列。
    ok = [_squash(_cell(sub, col + n)) for n in range(3)] == ["", "男", "女"]
    ok = ok and not _squash(_cell(head, col + 1)) and not _squash(_cell(head, col + 2))
    width = max(len(head), len(sub))
    bands: list[_Band] = []
    for j in range(col + 3, width, 2):
        cells = [_squash(_cell(head, j)), _squash(_cell(head, j + 1))]
        sexes = [_squash(_cell(sub, j)), _squash(_cell(sub, j + 1))]
        if not any(cells + sexes):
            continue  # unused columns to the right of the table
        ok = ok and bool(cells[0]) and not cells[1] and sexes == ["男", "女"]
        ok = ok and j == col + 3 + 2 * len(bands)
        if not ok:
            break
        bands.append(_band(cells[0], where))
    if not ok:
        msg = f"{where}: header is not 総数（計・男・女）＋ 年齢 × 男・女"
        raise ValueError(msg)
    _check_bands(bands, where)
    row = rows[t]
    names = ("both", "male", "female")
    total = {s: _int(_cell(row, col + n), f"{where}: 総数 {s}") for n, s in enumerate(names)}
    by_band: list[tuple[_Band, _Counts]] = []
    for k, band in enumerate(bands):
        j = col + 3 + 2 * k
        at = f"{where}: {band[2]}"
        by_band.append(
            (band, {"male": _int(_cell(row, j), at), "female": _int(_cell(row, j + 1), at)})
        )
    _check_age_counts(total, by_band, ("male", "female"), where)
    return total, by_band


_AGE_LONG_HEAD = ("時点", "州", "国籍・地域", "年齢", "性別")
_AGE_VALUE_HEADS = ("在留外国人", "在留外国人数")  # 2023 年末まで／2024 年末から
_AGE_LONG_TITLE = "国籍・地域別年齢(5歳階級)・性別在留外国人"
_AGE_SEXES: dict[str, str] = {"計": "both", "男": "male", "女": "female", "その他": "other"}


def _age_long(
    name: str, rows: Rows, h: int, year: int
) -> tuple[_Counts, list[tuple[_Band, _Counts]]]:
    where = f"{year} {name}"
    head = [_squash(c) for c in rows[h]]
    while head and not head[-1]:
        head.pop()
    if tuple(head[:-1]) != _AGE_LONG_HEAD or head[-1] not in _AGE_VALUE_HEADS:
        msg = f"{where}: header columns changed ({head})"
        raise ValueError(msg)
    if not any(_nfkc(c) == _AGE_LONG_TITLE for r in rows[:h] for c in r):
        msg = f"{where}: title is not 国籍・地域別 年齢（5歳階級）・性別 在留外国人"
        raise ValueError(msg)
    total: _Counts = {}
    by_label: dict[str, tuple[_Band, _Counts]] = {}
    for r in rows[h + 1 :]:
        if not any(c is not None for c in r):
            continue
        if _period_year(_cell(r, 0)) != year:
            msg = f"{where}: 時点 {_cell(r, 0)!r} is not {year} 年 12月末"
            raise ValueError(msg)
        if _squash(_cell(r, 1)) != _TOTAL or _squash(_cell(r, 2)) != _TOTAL:
            continue
        sex = _AGE_SEXES.get(_squash(_cell(r, 4)))
        if sex is None:
            msg = f"{where}: unknown 性別 {_cell(r, 4)!r}"
            raise ValueError(msg)
        if _squash(_cell(r, 3)) == _TOTAL:
            counts = total
        else:
            band = _band(_cell(r, 3), where)
            counts = by_label.setdefault(band[2], (band, {}))[1]
        if sex in counts:
            msg = f"{where}: {_nfkc(_cell(r, 3))} {sex} is printed twice"
            raise ValueError(msg)
        counts[sex] = _int(_cell(r, 5), f"{where}: {_nfkc(_cell(r, 3))} {sex}")
    by_band = list(by_label.values())
    _check_bands([b for b, _ in by_band], where)
    sexes = [s for s in ("male", "female", "other") if s in total]
    if any(
        set(c) != {"both", *sexes} or "female" not in c or "male" not in c
        for c in (total, *(c for _, c in by_band))
    ):
        msg = f"{where}: a 総数 or age row lacks 計／男／女（／その他）"
        raise ValueError(msg)
    _check_age_counts(total, by_band, sexes, where)
    return total, by_band


def parse_age(year: int, sheets: Mapping[str, Rows]) -> list[dict[str, object]]:
    """One year-end file → 1 行 = 年齢区分 × 性別（国籍・地域 = 総数 の行だけ）。

    各歳の年（wide）は age_lo = age_hi。最高齢の階級は age_hi = NULL。年齢不詳は age_lo = NULL・
    age_label = "unknown" の行として残す。sex は male / female、long 様式は other も。
    検算: 計 = 男 + 女（+ その他）、年齢の和（不詳を含む）= 総数（性別ごと）、年齢区分が 0 歳から
    切れ目なく並ぶ。行の和はその年末の総数に等しい（``check_age_total`` で第 1 表と照合する）。
    """
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{year}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
    h = next((i for i, r in enumerate(rows[:10]) if _squash(_cell(r, 0)) == "時点"), None)
    if h is None:
        total, by_band = _age_wide(name, rows, year)
    else:
        total, by_band = _age_long(name, rows, h, year)
    sexes = [s for s in ("male", "female", "other") if s in total]
    return [
        {
            "iso3": "JPN",
            "year": year,
            "as_of": f"{year}-12-31",
            "age_lo": lo,
            "age_hi": hi,
            "age_label": label,
            "sex": sex,
            "foreign_residents": counts[sex],
            "file": AGE_FILES[year].stat_inf_id,
            "source": SOURCE,
        }
        for (lo, hi, label), counts in by_band
        for sex in sexes
    ]


def check_age_total(age: Sequence[Mapping[str, object]], national: Mapping[str, object]) -> None:
    """年齢 × 性別の行の和 = 第 1 表（``parse`` の行）の同じ年末の在留外国人数。違えば止める。"""
    years = {int(str(r["year"])) for r in age}
    summed = sum(int(str(r["foreign_residents"])) for r in age)
    if years != {int(str(national["year"]))} or summed != national["foreign_residents"]:
        msg = (
            f"在留外国人 年齢別 {sorted(years)}: 年齢 × 性別の和 {summed} != 第 1 表の総数 "
            f"{national['foreign_residents']}（{national['year']} 年末）"
        )
        raise ValueError(msg)


# ---- 都道府県別 ---------------------------------------------------------------------------

_UNKNOWN_LABEL = "未定・不詳"
_PREF_UNITS: tuple[str, ...] = tuple(f"pref:{n:02d}" for n in range(1, len(npa.PREFECTURES) + 1))
_UNKNOWN_CODE = f"{len(npa.PREFECTURES) + 1:02d}"  # 「48」: 都道府県の次のコードが未定・不詳


def _put_pref(counts: dict[str, int], unit: str, value: int, where: str) -> None:
    if unit in counts:
        msg = f"{where}: {unit} appears twice"
        raise ValueError(msg)
    counts[unit] = value


def _pref_rows(
    year: int, counts: Mapping[str, int], total: int | None, where: str
) -> list[dict[str, object]]:
    """検算（47 都道府県と未定・不詳が揃う、和 = 表の総数）をして staged の行にする。"""
    missing = [u for u in _PREF_UNITS if u not in counts]
    if missing:
        msg = f"{where}: no row for {', '.join(missing)}"
        raise ValueError(msg)
    if PREF_UNKNOWN not in counts:
        msg = f"{where}: no {_UNKNOWN_LABEL} row"
        raise ValueError(msg)
    summed = sum(counts.values())
    if total is not None and summed != total:
        msg = f"{where}: 総数 {total} != 都道府県 + {_UNKNOWN_LABEL} の和 {summed}"
        raise ValueError(msg)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "as_of": f"{year}-12-31",
            "unit": unit,
            "foreign_residents": counts[unit],
            "file": PREF_FILES[year].stat_inf_id,
            "source": SOURCE,
        }
        for unit in (*_PREF_UNITS, PREF_UNKNOWN)
    ]


_PREF_WIDE_SHEET = re.compile(r"^(\d\d)-12-04")
_PREF_WIDE_TITLE = "第4表都道府県別国籍・地域別在留外国人"


def _pref_wide(name: str, rows: Rows, year: int) -> tuple[dict[str, int], int | None]:
    where = f"{year} {name}"
    m = _PREF_WIDE_SHEET.match(name)
    if not m or 2000 + int(m.group(1)) != year:
        msg = f"{where}: the sheet is not the {year} 年 12 月末 第 4 表"
        raise ValueError(msg)
    if not any(_nfkc(c) == _PREF_WIDE_TITLE for r in rows[:4] for c in r):
        msg = f"{where}: title is not 第４表 都道府県別 国籍・地域別 在留外国人"
        raise ValueError(msg)
    t = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == _TOTAL), None)
    if t is None:
        msg = f"{where}: 総数 row not found"
        raise ValueError(msg)
    columns = {j for r in rows[:t] for j, c in enumerate(r) if _squash(c) == _TOTAL}
    if len(columns) != 1:
        msg = f"{where}: header has {len(columns)} 総数 columns (expected 1)"
        raise ValueError(msg)
    col = columns.pop()
    total = _int(_cell(rows[t], col), f"{where}: 総数")
    counts: dict[str, int] = {}
    for r in rows[t + 1 :]:
        # 都道府県名は総数の列より左（2018 年末までは 2 列目、2019 年末からは 1 列目）。
        labels = [_squash(c) for c in r[:col] if _squash(c)]
        if not labels and not any(c is not None for c in r):
            continue
        if len(labels) != 1:
            msg = f"{where}: a row has {len(labels)} labels (expected 1): {labels}"
            raise ValueError(msg)
        unit = PREF_UNKNOWN if labels[0] == _UNKNOWN_LABEL else npa.prefecture_unit(labels[0])
        _put_pref(counts, unit, _int(_cell(r, col), f"{where}: {labels[0]}"), where)
    return counts, total


_PREF_CITY_SHEET = re.compile(r"^(\d\d)-12-")
# 表題（NFKC・空白なし）と、都道府県の数が入る列の見出し。
_PREF_CITY_TITLES: dict[str, str] = {
    "第3表市区町村別国籍・地域別在留外国人": "総数",  # 2021・2022 年末
    "A都道府県市区町村別在留外国人": "在留外国人",  # 2023 年末
}
_PREF_CITY_HEAD = ("市区町村コード", "都道府県市区町村")


def _pref_city(name: str, rows: Rows, year: int) -> tuple[dict[str, int], int | None]:
    where = f"{year} {name}"
    m = _PREF_CITY_SHEET.match(name)
    if not m or 2000 + int(m.group(1)) != year:
        msg = f"{where}: the sheet is not a {year} 年 12 月末 table"
        raise ValueError(msg)
    titles = [_nfkc(c) for r in rows[:4] for c in r if _nfkc(c) in _PREF_CITY_TITLES]
    if len(titles) != 1:
        msg = f"{where}: title is not a 市区町村別 在留外国人 table"
        raise ValueError(msg)
    found = [
        (i, j)
        for i, r in enumerate(rows[:6])
        for j, c in enumerate(r)
        if _squash(c) == "市区町村コード"
    ]
    if len(found) != 1:
        msg = f"{where}: header row (市区町村コード) not found"
        raise ValueError(msg)
    h, code_col = found[0]
    head = tuple(_squash(_cell(rows[h], code_col + n)) for n in range(3))
    if head != (*_PREF_CITY_HEAD, _PREF_CITY_TITLES[titles[0]]):
        msg = f"{where}: header columns changed ({head})"
        raise ValueError(msg)
    counts: dict[str, int] = {}
    totals: list[int] = []
    for r in rows[h + 1 :]:
        code, label = _nfkc(_cell(r, code_col)), _squash(_cell(r, code_col + 1))
        value = _cell(r, code_col + 2)
        if not code and not label:
            continue
        if code.startswith("(注") and not label:
            continue  # the note under the table sits in the code column
        if not code and label == _TOTAL:
            totals.append(_int(value, f"{where}: 総数"))
        elif label == _UNKNOWN_LABEL and code in ("", f"{_UNKNOWN_CODE}000"):
            # 2022 年末まではコードが空白、2023 年末は 48000。
            _put_pref(counts, PREF_UNKNOWN, _int(value, f"{where}: {label}"), where)
        elif re.match(r"^\d\d000$", code):
            unit = f"pref:{code[:2]}"
            try:
                named = npa.prefecture_unit(label)
            except ValueError:
                named = ""
            if named != unit:
                msg = f"{where}: code {code} does not match the name {label!r}"
                raise ValueError(msg)
            _put_pref(counts, unit, _int(value, f"{where}: {label}"), where)
        elif not re.match(r"^\d{5}$", code):
            msg = f"{where}: unexpected row {code!r} {label!r}"
            raise ValueError(msg)
    if len(totals) > 1:
        msg = f"{where}: {len(totals)} 総数 rows (expected at most 1)"
        raise ValueError(msg)
    return counts, totals[0] if totals else None


_PREF_LAYOUTS = {"wide": _pref_wide, "city": _pref_city}


def parse_pref(year: int, sheets: Mapping[str, Rows]) -> list[dict[str, object]]:
    """One year-end file（wide / city 様式）→ 1 行 = 都道府県（``pref:NN``）＋ 未定・不詳。

    検算: 47 都道府県と未定・不詳がちょうど 1 回ずつ、表に総数の行があれば 和 = 総数。
    テーブルデータ（2024 年末以降）は ``parse_pref_table_data``。
    """
    layout = _PREF_LAYOUTS.get(PREF_FILES[year].layout)
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if layout is None or len(found) != 1:
        msg = f"{year}: not a single-sheet 都道府県別 table ({len(found)} non-empty sheets)"
        raise ValueError(msg)
    name, rows = found[0]
    counts, total = layout(name, rows, year)
    return _pref_rows(year, counts, total, f"{year} {name}")


# テーブルデータの見出し（NFKC・空白なし）。実ファイル 10 件で見た 3 通り。
_TD_NATIONALITY, _TD_STATUS, _TD_SEX, _TD_AGE = "国籍・地域", "在留資格", "性別", "年齢"
_TD_BAND, _TD_PREF, _TD_VALUE = "年齢(5歳階級)", "都道府県", "在留外国人数"
_TABLE_DATA_HEADS: tuple[tuple[str, ...], ...] = (
    (_TD_NATIONALITY, _TD_STATUS, _TD_SEX, _TD_AGE, _TD_PREF, _TD_VALUE),  # 2016–2018 年末
    (_TD_NATIONALITY, _TD_STATUS, _TD_AGE, _TD_SEX, _TD_PREF, _TD_VALUE),  # 2019–2023 年末
    (_TD_NATIONALITY, _TD_STATUS, _TD_SEX, _TD_BAND, _TD_AGE, _TD_PREF, _TD_VALUE),  # 2024 年末〜
)
_TABLE_DATA_PIVOTS = ("PVT", "ピボットテーブル")  # Excel が保存したキャッシュ値。読まない
# データのシート名。2018 年末までと 2024 年末からは時点（年を確かめる）、その間は年が入らない。
_TABLE_DATA_SHEETS = ("ページ1_1", "基データ", "page")
_HEISEI = 1988

_Cell = tuple[object, object, object, object]  # 在留資格・性別・年齢・年齢（5 歳階級）のセルの値


@dataclass(frozen=True)
class TableData:
    """テーブルデータ 1 ファイルを 1 回読んで数えたもの。キーは表のセルの値のまま（正規化と
    検算は ``pref_rows_from_table_data`` / ``status_age_rows`` が別々に行う）。"""

    year: int
    sheet: str
    by_pref: Mapping[object, int]  # 都道府県のセル -> 人
    by_cell: Mapping[_Cell, int]  # (在留資格, 性別, 年齢, 5 歳階級 or None) -> 人


def _sum_table_data(
    rows: Iterable[Sequence[object]], where: str
) -> tuple[dict[object, int], dict[_Cell, int]]:
    """テーブルデータの行（見出し＋ 国籍 × 在留資格 × 性別 × 年齢 × 都道府県）→ 都道府県ごとの和と
    在留資格 × 性別 × 年齢ごとの和。30〜47 万行あるので、行ごとには足すだけにする。"""
    it = iter(rows)
    head = tuple(_nfkc(c) for c in next(it, ()))
    while head and not head[-1]:
        head = head[:-1]
    if head not in _TABLE_DATA_HEADS:
        msg = f"{where}: header columns changed ({head})"
        raise ValueError(msg)
    status_col, sex_col, age_col = (head.index(h) for h in (_TD_STATUS, _TD_SEX, _TD_AGE))
    band_col = head.index(_TD_BAND) if _TD_BAND in head else None
    pref_col, value_col = head.index(_TD_PREF), head.index(_TD_VALUE)
    by_pref: dict[object, int] = {}
    by_cell: dict[_Cell, int] = {}
    for n, r in enumerate(it, start=2):
        if not any(c is not None for c in r):
            continue
        value = _cell(r, value_col)
        # bool is an int: the type check is exact on purpose.
        if type(value) is not int or value < 0:
            msg = f"{where}: row {n}: non-integer cell {value!r}"
            raise ValueError(msg)
        pref = _cell(r, pref_col)
        by_pref[pref] = by_pref.get(pref, 0) + value
        key = (
            _cell(r, status_col),
            _cell(r, sex_col),
            _cell(r, age_col),
            None if band_col is None else _cell(r, band_col),
        )
        by_cell[key] = by_cell.get(key, 0) + value
    return by_pref, by_cell


def _table_data_sheet(names: Sequence[str], year: int, where: str) -> str:
    """ピボット以外のシートがちょうど 1 つで、名前が時点ならその年のもの。"""
    data = [n for n in names if n not in _TABLE_DATA_PIVOTS]
    if len(data) == 1:
        if m := re.match(r"^平成(\d{1,2})年末$", _squash(data[0])):
            named: int | None = _HEISEI + int(m.group(1))
        else:
            named = _period_year(data[0])
        if named == year or (named is None and data[0] in _TABLE_DATA_SHEETS):
            return data[0]
    msg = f"{where}: sheets are {list(names)}, expected a pivot and the {year} 年 12月末 data"
    raise ValueError(msg)


def read_table_data(year: int, payload: bytes) -> TableData:
    """「在留外国人統計テーブルデータ」の xlsx（bytes）を 1 回流し読みして数える。

    12〜21 MB・31〜47 万行あるので、データのシートだけを read_only で読み、都道府県別と 在留資格 ×
    性別 × 年齢別の和だけを持つ。ピボットのシートは Excel が保存したキャッシュ値なので読まない。
    表に総数の行は無い（和は ``check_pref_total`` / ``check_status_age_total`` で第 1 表と
    照合する）。
    """
    where = f"{year} テーブルデータ"
    if year not in STATUS_FILES:
        msg = f"{where}: no テーブルデータ is registered for {year} 年末"
        raise ValueError(msg)
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    except Exception as e:
        msg = f"{where}: payload is not a readable xlsx"
        raise ValueError(msg) from e
    try:
        name = _table_data_sheet(wb.sheetnames, year, where)
        by_pref, by_cell = _sum_table_data(wb[name].iter_rows(values_only=True), f"{where} {name}")
    finally:
        wb.close()
    return TableData(year=year, sheet=name, by_pref=by_pref, by_cell=by_cell)


def pref_rows_from_table_data(data: TableData) -> list[dict[str, object]]:
    """``TableData`` → ``parse_pref`` と同じ行（47 都道府県 ＋ 未定・不詳）。"""
    where = f"{data.year} テーブルデータ {data.sheet}"
    if data.year not in PREF_FILES or PREF_FILES[data.year].layout != "table_data":
        msg = f"{where}: the {data.year} 年末 prefecture file is not テーブルデータ"
        raise ValueError(msg)
    counts: dict[str, int] = {}
    for label, value in data.by_pref.items():
        if _nfkc(label) == f"{_UNKNOWN_CODE}:{_UNKNOWN_LABEL}":
            unit = PREF_UNKNOWN
        else:
            unit = npa.prefecture_unit(label)
        _put_pref(counts, unit, value, where)
    return _pref_rows(data.year, counts, None, where)


def parse_pref_table_data(year: int, payload: bytes) -> list[dict[str, object]]:
    """「在留外国人統計テーブルデータ」の xlsx（bytes）→ ``parse_pref`` と同じ行。"""
    if year not in PREF_FILES or PREF_FILES[year].layout != "table_data":
        msg = f"{year} テーブルデータ: the {year} 年末 prefecture file is not テーブルデータ"
        raise ValueError(msg)
    return pref_rows_from_table_data(read_table_data(year, payload))


# ---- 在留資格 × 性別 × 年齢（テーブルデータ）-------------------------------------------------

_SEX_LABELS: dict[str, str] = {"1:男": "male", "2:女": "female", "3:その他": "other"}
_SEX_ORDER = ("male", "female", "other")
_MAX_AGE = 150


def _status(label: object, where: str) -> tuple[str, str]:
    """「35：永住者」→ (code, 名称)。名称は表記のまま（NFKC と空白除去だけ）。"""
    m = re.match(r"^(\d{2}):(.+)$", _nfkc(label))
    if not m:
        msg = f"{where}: unknown 在留資格 label {label!r}"
        raise ValueError(msg)
    return m.group(1), m.group(2)


def _sex(label: object, where: str) -> str:
    """「1:男」「01：男」→ male。コードと名称の組が違えば止める。"""
    sex = _SEX_LABELS.get(_nfkc(label).removeprefix("0"))
    if sex is None:
        msg = f"{where}: unknown 性別 label {label!r}"
        raise ValueError(msg)
    return sex


def _single_age(label: object, where: str) -> tuple[int | None, bool]:
    """年齢のセル → (age, age_open)。「43歳」「43」・数値の 43 → (43, False)、「80歳以上」→
    (80, True)、「不詳」→ (None, False)。"""
    if type(label) is int:
        age, is_open = label, False
    else:
        s = _nfkc(label)
        if s == "不詳" and isinstance(label, str):
            return None, False
        m = re.match(r"^(\d{1,3})(歳|歳以上)?$", s) if isinstance(label, str) else None
        if not m:
            msg = f"{where}: unknown 年齢 label {label!r}"
            raise ValueError(msg)
        age, is_open = int(m.group(1)), m.group(2) == "歳以上"
    if not 0 <= age <= _MAX_AGE:
        msg = f"{where}: 年齢 {label!r} is out of range"
        raise ValueError(msg)
    return age, is_open


def _check_band(band: object, age: int | None, is_open: bool, where: str) -> None:
    """「年齢（５歳階級）」の列（「03_10～14歳」）と各歳が食い違えば止める。"""
    m = re.match(r"^\d{2}_(.+)$", _nfkc(band))
    if not m:
        msg = f"{where}: unknown 年齢（5歳階級） label {band!r}"
        raise ValueError(msg)
    lo, hi, label = _band(m.group(1), where)
    inside = age is not None and lo is not None and lo <= age and (hi is None or age <= hi)
    if age is None:
        inside = lo is None
    if not inside or (is_open and hi is not None):
        msg = f"{where}: 年齢 {age} is not in its 5 歳階級 {label}"
        raise ValueError(msg)


def status_age_rows(data: TableData) -> list[dict[str, object]]:
    """``TableData`` → 1 行 = 在留資格 × 性別 × 年齢（各歳）の全国計。人数が 0 の組は行が無い。

    在留資格は表のコードと名称を別の列に持ち、名称はまとめない。上端の階級（「80歳以上」）は
    age = 下限・age_open = True、年齢不詳は age = NULL・age_unknown = True。2019 年末の表は上端の
    階級が無く 100 歳を超える各歳が並ぶ（そのまま持つ）。
    検算: コードと名称が 1 対 1、``SETTLED_STATUSES`` の 3 資格がある、性別のコードと名称が合う、
    上端の階級は 1 つでそれより上の各歳が無い、5 歳階級の列があれば各歳と合う。
    """
    year, where = data.year, f"{data.year} テーブルデータ {data.sheet}"
    names: dict[str, str] = {}
    counts: dict[tuple[str, str, int | None, bool], int] = {}
    for (status_label, sex_label, age_label, band), value in data.by_cell.items():
        code, name = _status(status_label, where)
        if names.setdefault(code, name) != name:
            msg = f"{where}: 在留資格 code {code} has two names ({names[code]} / {name})"
            raise ValueError(msg)
        age, is_open = _single_age(age_label, where)
        if band is not None:
            _check_band(band, age, is_open, where)
        key = (code, _sex(sex_label, where), age, is_open)
        counts[key] = counts.get(key, 0) + value
    if len(set(names.values())) != len(names):
        msg = f"{where}: one 在留資格 name is printed under two codes ({sorted(names.items())})"
        raise ValueError(msg)
    missing = [s for s in SETTLED_STATUSES if s not in names.values()]
    if missing:
        msg = f"{where}: no 在留資格 named {'・'.join(missing)}"
        raise ValueError(msg)
    opens = {age for _, _, age, is_open in counts if is_open and age is not None}
    if len(opens) > 1:
        msg = f"{where}: {len(opens)} open top age classes ({sorted(opens)})"
        raise ValueError(msg)
    top = next(iter(opens), None)
    if top is not None and any(
        age is not None and age >= top and not is_open for _, _, age, is_open in counts
    ):
        msg = f"{where}: single years of age at or above the open class {top}歳以上"
        raise ValueError(msg)
    order = {sex: n for n, sex in enumerate(_SEX_ORDER)}
    ordered = sorted(
        counts, key=lambda k: (k[0], order[k[1]], k[2] is None, k[2] if k[2] is not None else 0)
    )
    return [
        {
            "iso3": "JPN",
            "year": year,
            "as_of": f"{year}-12-31",
            "status": names[code],
            "status_code": code,
            "sex": sex,
            "age": age,
            "age_open": is_open,
            "age_unknown": age is None,
            "foreign_residents": counts[(code, sex, age, is_open)],
            "file": STATUS_FILES[year].stat_inf_id,
            "source": SOURCE,
        }
        for code, sex, age, is_open in ordered
    ]


def parse_status_age(year: int, payload: bytes) -> list[dict[str, object]]:
    """テーブルデータの xlsx（bytes）→ ``status_age_rows`` の行。"""
    return status_age_rows(read_table_data(year, payload))


def check_status_age_total(
    rows: Sequence[Mapping[str, object]], national: Mapping[str, object]
) -> None:
    """資格 × 性別 × 年齢の行の和 = 第 1 表（``parse`` の行）の同じ年末の総数。違えば止める。"""
    years = {int(str(r["year"])) for r in rows}
    summed = sum(int(str(r["foreign_residents"])) for r in rows)
    if years != {int(str(national["year"]))} or summed != national["foreign_residents"]:
        msg = (
            f"在留外国人 在留資格 × 年齢 {sorted(years)}: 行の和 {summed} != 第 1 表の総数 "
            f"{national['foreign_residents']}（{national['year']} 年末）"
        )
        raise ValueError(msg)


_MAX_DIFFS_SHOWN = 12


def check_status_age_against_age(
    rows: Sequence[Mapping[str, object]], age: Sequence[Mapping[str, object]]
) -> None:
    """資格 × 性別 × 年齢の行を性別 × 年齢で足したものが、年齢 × 男女別の表（``parse_age`` の行）の
    同じ年末と完全に一致する。違えば、どの区分でどれだけ違うかを付けて止める。

    年齢別の表の区分に合わせて足す: 各歳は各歳、「80+」などの上端の階級はその下限以上の全部、
    5 歳階級はその範囲、不詳は不詳。性別 other も比べる。
    """
    years, age_years = {int(str(r["year"])) for r in rows}, {int(str(r["year"])) for r in age}
    if len(years) != 1 or years != age_years:
        msg = (
            f"在留外国人 在留資格 × 年齢 {sorted(years)}: the age table is for {sorted(age_years)}"
        )
        raise ValueError(msg)
    where = f"在留外国人 在留資格 × 年齢 {next(iter(years))}"
    got: dict[tuple[str, int | None], int] = {}
    opens: set[int] = set()
    for r in rows:
        a = None if r["age"] is None else int(str(r["age"]))
        key = (str(r["sex"]), a)
        got[key] = got.get(key, 0) + int(str(r["foreign_residents"]))
        if r["age_open"] and a is not None:
            opens.add(a)
    diffs: list[str] = []
    seen: set[str] = set()
    for r in age:
        sex, label = str(r["sex"]), str(r["age_label"])
        lo = None if r["age_lo"] is None else int(str(r["age_lo"]))
        hi = None if r["age_hi"] is None else int(str(r["age_hi"]))
        seen.add(sex)
        if lo is None:
            have = got.get((sex, None), 0)
        else:
            if hi is not None and any(lo <= o <= hi for o in opens):
                msg = f"{where}: the open class {sorted(opens)} 歳以上 falls inside {label}"
                raise ValueError(msg)
            have = sum(
                v
                for (s, a), v in got.items()
                if s == sex and a is not None and a >= lo and (hi is None or a <= hi)
            )
        diff = have - int(str(r["foreign_residents"]))
        if diff:
            diffs.append(f"{sex} {label}: {diff:+d}")
    for sex in sorted({s for s, _ in got} - seen):
        total = sum(v for (s, _), v in got.items() if s == sex)
        diffs.append(f"{sex}: {total:+d} (no such 性別 in the age table)")
    if diffs:
        shown = ", ".join(diffs[:_MAX_DIFFS_SHOWN])
        more = (
            f" … and {len(diffs) - _MAX_DIFFS_SHOWN} more" if len(diffs) > _MAX_DIFFS_SHOWN else ""
        )
        msg = f"{where}: differs from 年齢 × 男女別の表 in {len(diffs)} cells ({shown}{more})"
        raise ValueError(msg)


def check_pref_total(pref: Sequence[Mapping[str, object]], national: Mapping[str, object]) -> None:
    """都道府県 ＋ 未定・不詳の和 = 第 1 表（``parse`` の行）の同じ年末の総数。違えば止める。"""
    years = {int(str(r["year"])) for r in pref}
    summed = sum(int(str(r["foreign_residents"])) for r in pref)
    if years != {int(str(national["year"]))} or summed != national["foreign_residents"]:
        msg = (
            f"在留外国人 都道府県別 {sorted(years)}: 都道府県 + 未定・不詳の和 {summed} != "
            f"第 1 表の総数 {national['foreign_residents']}（{national['year']} 年末）"
        )
        raise ValueError(msg)


# ---- mart rows for marts/crime_japan_panel -----------------------------------------------


def build_panel_rows(
    staged: Sequence[Mapping[str, object]],
) -> tuple[list[dict[str, object]], list[str]]:
    """staged → panel rows: category = all / group = foreign_resident / metric = population。

    値は年末（12 月 31 日）現在の人数。検算: 年が重複せず連続。
    """
    by_year: dict[int, int] = {}
    for r in staged:
        year = int(str(r["year"]))
        if year in by_year:
            msg = f"在留外国人統計: {year} appears twice"
            raise ValueError(msg)
        by_year[year] = int(str(r["foreign_residents"]))
    ordered = sorted(by_year)
    if not ordered or ordered != list(range(ordered[0], ordered[0] + len(ordered))):
        msg = "在留外国人統計: years are not consecutive"
        raise ValueError(msg)
    out = [
        {
            "iso3": "JPN",
            "year": year,
            "unit": "national",
            "category": "all",
            "group": "foreign_resident",
            "metric": "population",
            "value": by_year[year],
            "source": SOURCE,
        }
        for year in ordered
    ]
    return out, []
