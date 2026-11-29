"""e-Stat 人口推計（総務省統計局）: 総人口・日本人人口の年次系列. sheets -> staged -> panel. Pure.

Licence, URLs and what was checked in the real files: design/data-sources.md（e-Stat 人口推計、
crime-japan）。各年 10 月 1 日現在、千人。全仮説の人口当たり指標の分母。

Four files cover 1920–2025 between them; each has its own layout:

- ``t1``（長期時系列 第 1 表「男女別人口 - 総人口、日本人人口」）: one row per year. The older
  sheets carry a 和暦 column before the year, the 2015–2020 sheet does not.
- ``t5``（各年版 第 5 表「都道府県、男女別人口」）: one row per 人口区分 × 性別 × 都道府県, one
  column per year. Only the 全国 rows are read here.
- ``age``（各年版 第 1 表「年齢（各歳）、男女別人口」）: the 総数 row of a single year.

Years shared by two files (2000, 2020) or two sheets (2015) must agree, or the build stops.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

SOURCE = "estat_jinsui"
LICENSE = "政府標準利用規約2.0（出典：政府統計の総合窓口(e-Stat)、人口推計（総務省統計局））"
BASE = "https://www.e-stat.go.jp/stat-search/file-download"


@dataclass(frozen=True)
class File:
    stat_inf_id: str
    file_kind: int
    layout: str  # t1 / t5 / age
    year: int | None = None  # age: the single year the table is for


FILES: dict[str, File] = {
    "t1_1920_2000": File("000000090261", 0, "t1"),
    "t1_2000_2020": File("000013168601", 4, "t1"),
    "t5_2020_2024": File("000040268859", 0, "t5"),
    "t1_2025": File("000040526742", 4, "age", 2025),
}

# 「昭和20年～46年は沖縄県を含まない」（長期時系列 第 1 表の注）。
OKINAWA_EXCLUDED = range(1945, 1972)
_NOTE_OKINAWA = "昭和20年～46年は沖縄県を含まない"
_FILE_WITH_OKINAWA_NOTE = "t1_1920_2000"
# 刑法犯の系列（法務省 犯罪白書）が始まる年。panel にはここから載せる。
PANEL_FIRST_YEAR = 1946

GROUPS: tuple[tuple[str, str], ...] = (("総人口", "total"), ("日本人人口", "japanese"))
SEXES: tuple[tuple[str, str], ...] = (("男女計", "both"), ("男", "male"), ("女", "female"))
COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "group",
    "sex",
    "population_thousand",
    "excludes_okinawa",
    "file",
    "source",
)

Rows = list[list[object]]
_Values = dict[tuple[int, str, str], int | None]  # (year, group, sex) -> 千人


def tables() -> tuple[str, ...]:
    return tuple(FILES)


def url(key: str) -> str:
    f = FILES[key]
    return f"{BASE}?statInfId={f.stat_inf_id}&fileKind={f.file_kind}"


def raw_name(key: str) -> str:
    return f"{key}.xlsx"


# ---- helpers ---------------------------------------------------------------------------


def _squash(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", "", str(v))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if 0 <= i < len(row) else None


# Printed where no estimate was made (男女別 1941–46、日本人人口 1949 年以前). NULL, never 0.
NOT_ESTIMATED = frozenset(("－",))


def _thousand(v: object, where: str) -> int | None:
    if _squash(v) in NOT_ESTIMATED:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float) or float(v) != int(v):
        msg = f"{where}: non-integer cell {v!r}"
        raise ValueError(msg)
    return int(v)


def _year(v: object) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float) and float(v) == int(v) and 1800 < int(v) < 2200:
        return int(v)
    return None


def _check_consecutive(years: Sequence[int], where: str) -> None:
    ordered = sorted(years)
    if not ordered or ordered != list(range(ordered[0], ordered[0] + len(ordered))):
        msg = f"{where}: years are not consecutive"
        raise ValueError(msg)


def _put(values: _Values, key: tuple[int, str, str], value: int | None, where: str) -> None:
    if key in values and values[key] != value:
        msg = f"{where}: {key[0]} {key[1]} {key[2]} is {value}, another sheet has {values[key]}"
        raise ValueError(msg)
    values[key] = value


def _group_columns(rows: Rows, h: int, where: str) -> dict[tuple[str, str], int]:
    """Column of each (group, sex): 「男女計／男／女」 under 「総人口」「日本人人口」."""
    head = [_squash(c) for c in rows[h]]
    starts = [i for i, c in enumerate(head) if c == "男女計"]
    out: dict[tuple[str, str], int] = {}
    for start in starts:
        if head[start : start + 3] != ["男女計", "男", "女"]:
            msg = f"{where}: header is not 男女計／男／女"
            raise ValueError(msg)
        above = next(
            (_squash(_cell(rows[k], start)) for k in range(h - 1, -1, -1) if _cell(rows[k], start)),
            "",
        )
        for jp, group in GROUPS:
            if above.startswith(jp):
                for n, (_, sex) in enumerate(SEXES):
                    out[(group, sex)] = start + n
    if len(out) != len(GROUPS) * len(SEXES):
        msg = f"{where}: header has no 総人口／日本人人口 × 男女計／男／女"
        raise ValueError(msg)
    return out


# ---- layouts ---------------------------------------------------------------------------


def _parse_t1(sheets: Mapping[str, Rows], key: str) -> _Values:
    values: _Values = {}
    notes = ""
    for name, rows in sheets.items():
        if not rows:
            continue
        where = f"{key} {name}"
        h = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == "年次"), None)
        if h is None:
            msg = f"{where}: header row (年次) not found"
            raise ValueError(msg)
        cols = _group_columns(rows, h, where)
        first = min(cols.values())
        years: list[int] = []
        for r in rows[h + 1 :]:
            year = next((y for y in (_year(c) for c in r[:first]) if y is not None), None)
            if year is None:
                notes += "".join(_squash(c) for c in r)
                continue
            years.append(year)
            for (group, sex), i in cols.items():
                cell = _thousand(_cell(r, i), f"{where}: {year} {group} {sex}")
                _put(values, (year, group, sex), cell, where)
        _check_consecutive(years, where)
    if key == _FILE_WITH_OKINAWA_NOTE and _NOTE_OKINAWA not in notes:
        msg = f"{key}: note not found ({_NOTE_OKINAWA}). The coverage may have changed"
        raise ValueError(msg)
    return values


_T5_HEAD = ("人口区分", "性別", "都道府県コード", "地域", "区分", "単位")
_NATIONAL_CODE = "00000"


def _parse_t5(sheets: Mapping[str, Rows], key: str) -> _Values:
    values: _Values = {}
    for name, rows in sheets.items():
        if not rows:
            continue
        where = f"{key} {name}"
        h = next((i for i, r in enumerate(rows) if "人口区分" in [_squash(c) for c in r]), None)
        if h is None:
            msg = f"{where}: header row (人口区分) not found"
            raise ValueError(msg)
        head = [_squash(c) for c in rows[h]]
        at = head.index("人口区分")
        if tuple(head[at : at + len(_T5_HEAD)]) != _T5_HEAD:
            msg = f"{where}: header columns changed"
            raise ValueError(msg)
        years: dict[int, int] = {}
        for i, c in enumerate(head[at + len(_T5_HEAD) :], start=at + len(_T5_HEAD)):
            if m := re.match(r"^(\d{4})年$", c):
                years[int(m.group(1))] = i
            elif c:
                msg = f"{where}: unexpected header cell {c!r}"
                raise ValueError(msg)
        _check_consecutive(list(years), where)
        groups, sexes = dict(GROUPS), dict(SEXES)
        for r in rows[h + 1 :]:
            if _squash(_cell(r, at + 2)) != _NATIONAL_CODE:
                continue
            group, sex = groups.get(_squash(_cell(r, at))), sexes.get(_squash(_cell(r, at + 1)))
            if group is None or sex is None or _squash(_cell(r, at + 5)) != "千人":
                msg = f"{where}: unexpected 全国 row {[_squash(c) for c in r[at : at + 6]]}"
                raise ValueError(msg)
            for year, i in years.items():
                cell = _thousand(_cell(r, i), f"{where}: {year} {group} {sex}")
                _put(values, (year, group, sex), cell, where)
    return values


def _parse_age(sheets: Mapping[str, Rows], key: str) -> _Values:
    year = FILES[key].year
    values: _Values = {}
    for name, rows in sheets.items():
        if not rows:
            continue
        where = f"{key} {name}"
        if year is None or not any(
            f"（{year}年10月1日現在）" in _squash(c).replace("１", "1") for r in rows[:8] for c in r
        ):
            msg = f"{where}: the table is not for {year}年10月1日現在"
            raise ValueError(msg)
        h = next((i for i, r in enumerate(rows) if "男女計" in [_squash(c) for c in r]), None)
        if h is None:
            msg = f"{where}: header row (男女計) not found"
            raise ValueError(msg)
        cols = _group_columns(rows, h, where)
        first = min(cols.values())
        total = [r for r in rows[h + 1 :] if "総数" in [_squash(c) for c in r[:first]]]
        if len(total) != 1:
            msg = f"{where}: {len(total)} 総数 rows (expected 1)"
            raise ValueError(msg)
        for (group, sex), i in cols.items():
            cell = _thousand(_cell(total[0], i), f"{where}: {year} {group} {sex}")
            _put(values, (year, group, sex), cell, where)
    return values


_LAYOUTS = {"t1": _parse_t1, "t5": _parse_t5, "age": _parse_age}


def parse(key: str, sheets: Mapping[str, Rows]) -> list[dict[str, object]]:
    """One file → 1 行 = 年 × 人口区分（total / japanese）× 性別（both / male / female）。

    検算: 男女計 = 男 + 女（千人単位の丸めで ±1 まで）、年が連続、同じ年が複数シートにあれば一致。
    """
    values = _LAYOUTS[FILES[key].layout](sheets, key)
    if not values:
        msg = f"{key}: no population rows found"
        raise ValueError(msg)
    years = sorted({y for y, _, _ in values})
    _check_consecutive(years, key)
    out: list[dict[str, object]] = []
    for year in years:
        for _, group in GROUPS:
            both, male, female = (values.get((year, group, sex)) for _, sex in SEXES)
            if (
                None not in (both, male, female)
                and abs(int(both or 0) - int(male or 0) - int(female or 0)) > 1
            ):
                msg = f"{key}: {year} {group}: 男女計 {both} != 男 + 女 ({male} + {female})"
                raise ValueError(msg)
            for _, sex in SEXES:
                out.append(
                    {
                        "iso3": "JPN",
                        "year": year,
                        "group": group,
                        "sex": sex,
                        "population_thousand": values.get((year, group, sex)),
                        "excludes_okinawa": year in OKINAWA_EXCLUDED,
                        "file": key,
                        "source": SOURCE,
                    }
                )
    return out


# ---- mart rows for marts/crime_japan_panel -----------------------------------------------


def build_panel_rows(
    staged: Sequence[Mapping[str, object]],
) -> tuple[list[dict[str, object]], list[str]]:
    """staged → panel rows: category = all / metric = population（人）, group = total / japanese。

    男女計だけ、``PANEL_FIRST_YEAR`` 以降。推計のない年（日本人人口の 1949 年以前）は行を作らない。
    検算: 複数ファイルにある年は一致、総人口の年が連続。
    """
    best: dict[tuple[int, str], int] = {}
    for r in staged:
        year, value = int(str(r["year"])), r["population_thousand"]
        if r["sex"] != "both" or value is None or year < PANEL_FIRST_YEAR:
            continue
        key = (year, str(r["group"]))
        if key in best and best[key] != int(str(value)):
            msg = f"{year} {key[1]}: {r['file']} has {value}, another file has {best[key]}"
            raise ValueError(msg)
        best[key] = int(str(value))
    for _, group in GROUPS:
        _check_consecutive([y for y, g in best if g == group], f"人口推計 {group}")
    out = [
        {
            "iso3": "JPN",
            "year": year,
            "unit": "national",
            "category": "all",
            "group": group,
            "metric": "population",
            "value": value * 1000,
            "source": SOURCE,
        }
        for (year, group), value in sorted(best.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    ]
    out.sort(key=lambda r: (str(r["group"]) != "total", int(str(r["year"]))))
    return out, []
