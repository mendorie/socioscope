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
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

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
