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

年齢（各歳）× 男女別の総人口（2016–2025 年、H4 の間接標準化の基準率の分母）は ``AGE_FILES`` の
6 ファイルから ``parse_age`` で読む（様式 3 種: 長期時系列 第 4 表 / DB 形式 / 2025 年版）。

都道府県別の総人口（男女計、2012–2025 年、H5 の都道府県 × 年パネルの分母）は ``PREF_FILES`` の
3 ファイルから ``parse_pref`` で読む（長期時系列 第 5 表 / 各年版 第 5 表 = 全国の系列と同じ
ファイル / 2025 年版 第 2 表）。重複年（2015 年の 2 シート、2020 年の 2 ファイル）は一致を確かめる。
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from theme_crime_japan import npa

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


@dataclass(frozen=True)
class AgeFile:
    stat_inf_id: str
    file_kind: int
    layout: str  # t4 / db / age
    years: tuple[int, ...]  # the years read from the file


# 年齢（各歳）× 男女別。2025 年は総人口の系列と同じファイル（raw も 1 つ）。
AGE_FILES: dict[str, AgeFile] = {
    # 長期時系列 第 4 表。2015–2020 年のシートから 2016 年以降だけ読む（表 45 が 2016 年から）。
    "t4_2000_2020": AgeFile("000013168604", 4, "t4", tuple(range(2016, 2021))),
    "age_2021": AgeFile("000032191042", 0, "db", (2021,)),
    "age_2022": AgeFile("000040045487", 0, "db", (2022,)),
    "age_2023": AgeFile("000040166025", 0, "db", (2023,)),
    "age_2024": AgeFile("000040268910", 0, "db", (2024,)),
    "t1_2025": AgeFile(FILES["t1_2025"].stat_inf_id, FILES["t1_2025"].file_kind, "age", (2025,)),
}
AGE_YEARS = range(2016, 2026)
TOP_AGE = 100  # 「100歳以上」。どのファイルも最高齢の階級は同じ
AGE_SEXES: tuple[str, ...] = ("male", "female")
AGE_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "age",
    "sex",
    "population_thousand",
    "file",
    "source",
)
# 年齢の和と総数の行の差の許容幅（千人）。各歳も総数も独立に千人単位へ丸めてあるので、和は総数と
# ずれる。丸め誤差は 1 セルあたり ±0.5 の一様分布（標準偏差 0.29）で、101 歳階級の和と総数の差の
# 標準偏差は sqrt(102 / 12) ≈ 2.9。実ファイル（2016–2025 年 × 男女計・男・女の 30 組、2026-11-29）
# の差は最大 8（2020 年 女）。12 は約 4 標準偏差で、丸めだけで超える確率は 1 組あたり 1 万分の 1
# 未満。年齢の行が 1 つ欠ける・重複する（数百千人）や桁の誤りは確実に超える。
AGE_SUM_TOLERANCE = 12


@dataclass(frozen=True)
class PrefFile:
    stat_inf_id: str
    file_kind: int
    layout: str  # t5long / t5 / t2
    years: tuple[int, ...]  # the years read from the file


# 都道府県別の総人口。2020–2024 年は総人口の系列と同じファイル（raw も 1 つ）。
PREF_FILES: dict[str, PrefFile] = {
    # 長期時系列 第 5 表。2000–2015 年と 2015–2020 年のシートから 2012 年以降だけ読む
    # （在留外国人統計が 2012 年末から）。
    "t5_2000_2020": PrefFile("000013168605", 4, "t5long", tuple(range(2012, 2021))),
    "t5_2020_2024": PrefFile(
        FILES["t5_2020_2024"].stat_inf_id,
        FILES["t5_2020_2024"].file_kind,
        "t5",
        tuple(range(2020, 2025)),
    ),
    "t2_2025": PrefFile("000040526975", 4, "t2", (2025,)),
}
PREF_YEARS = range(2012, 2026)
PREF_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "unit",  # pref:<2 桁コード>
    "population_thousand",  # 総人口・男女計
    "file",
    "source",
)
# 都道府県の和と全国の行の差の許容幅（千人）。47 都道府県も全国も独立に千人単位へ丸めてあるので、
# 和は全国とずれる。丸め誤差は 1 セルあたり ±0.5 の一様分布（標準偏差 0.29）で、差の標準偏差は
# sqrt(48 / 12) = 2.0。実ファイル（2000–2025 年の 28 組: 長期時系列の 2 シート 22 年分、2020–2024
# 年版、2025 年版。2026-11-29）の差は最大 4（2006・2011・2012 年が −4）。8 は 4 標準偏差で、丸め
# だけで超える確率は 1 年あたり 1 万分の 1 未満。都道府県が 1 つ欠ける・重複する（最小の鳥取県で
# 約 530 千人）や桁の誤りは確実に超える。
PREF_SUM_TOLERANCE = 8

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


def age_tables() -> tuple[str, ...]:
    return tuple(AGE_FILES)


def pref_tables() -> tuple[str, ...]:
    return tuple(PREF_FILES)


def url(key: str) -> str:
    f = FILES.get(key) or AGE_FILES.get(key) or PREF_FILES[key]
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


# ---- 年齢（各歳）× 男女別 総人口 -----------------------------------------------------------

_SEX_KEYS: tuple[str, ...] = tuple(sex for _, sex in SEXES)  # both / male / female
_AgeCells = dict[tuple[int, int, str], int]  # (year, age, sex) -> 千人
_AgeTotals = dict[tuple[int, str], int]  # (year, sex) -> 総数の行（千人）
_AGE_TOTAL = -1  # 総数の行


def _age_of(label: object, where: str) -> int | None:
    """Row label → age, ``_AGE_TOTAL`` for 総数, None for an empty cell. Anything else stops."""
    s = _squash(label)
    if not s:
        return None
    if s == "総数":
        return _AGE_TOTAL
    if m := re.match(r"^(\d{1,3})(歳以上|歳)?$", s):
        age = int(m.group(1))
        if (m.group(2) == "歳以上") != (age == TOP_AGE) or age > TOP_AGE:
            msg = f"{where}: the top age class is not 100 歳以上 ({s!r})"
            raise ValueError(msg)
        return age
    msg = f"{where}: unknown age label {s!r}"
    raise ValueError(msg)


def _age_value(v: object, where: str) -> int:
    value = _thousand(v, where)
    if value is None:
        msg = f"{where}: non-integer cell {v!r}"
        raise ValueError(msg)
    return value


def _put_age(
    cells: _AgeCells, totals: _AgeTotals, year: int, age: int, sex: str, value: int, where: str
) -> None:
    if age == _AGE_TOTAL:
        if (year, sex) in totals:
            msg = f"{where}: 総数 is printed twice"
            raise ValueError(msg)
        totals[(year, sex)] = value
        return
    if (year, age, sex) in cells:
        msg = f"{where}: age {age} is printed twice"
        raise ValueError(msg)
    cells[(year, age, sex)] = value


_T4_SHEET = "総人口（2015年～2020年）"
_T4_TITLE = (
    "第４表年齢（各歳）、男女別人口（各年10月1日現在）－総人口、日本人人口（2015年～2020年）"
)


def _age_t4(sheets: Mapping[str, Rows], key: str) -> tuple[_AgeCells, _AgeTotals]:
    rows = sheets.get(_T4_SHEET)
    where = f"{key} {_T4_SHEET}"
    if not rows:
        msg = f"{key}: sheet {_T4_SHEET} not found"
        raise ValueError(msg)
    if _squash(_cell(rows[0], 0)) != _T4_TITLE:
        msg = f"{where}: title is not 第４表 年齢（各歳）、男女別人口 - 総人口（2015年～2020年）"
        raise ValueError(msg)
    h = next((i for i, r in enumerate(rows) if "男女計" in [_squash(c) for c in r]), None)
    if h is None or h < 2:
        msg = f"{where}: header row (男女計) not found"
        raise ValueError(msg)
    head = [_squash(c) for c in rows[h]]
    columns: dict[int, int] = {}  # year -> column of 男女計
    for i, c in enumerate(head):
        if c != "男女計":
            continue
        # "2 0 1 5 年  1)" → "2015年1)". The footnote marks the census years.
        m = re.match(r"^(\d{4})年(\d\))?$", _squash(_cell(rows[h - 2], i)))
        if head[i : i + 3] != ["男女計", "男", "女"] or m is None or int(m.group(1)) in columns:
            msg = f"{where}: header is not 年 × 男女計／男／女"
            raise ValueError(msg)
        columns[int(m.group(1))] = i
    wanted = AGE_FILES[key].years
    if any(y not in columns for y in wanted):
        msg = f"{where}: the sheet has years {sorted(columns)}, not {wanted[0]}–{wanted[-1]}"
        raise ValueError(msg)
    cells: _AgeCells = {}
    totals: _AgeTotals = {}
    for r in rows[h + 1 :]:
        text = _squash(_cell(r, 0))
        if text.startswith(("*", "注")):
            break
        if text == "Age":
            continue
        age = _age_of(_cell(r, 0), where)
        if age is None:
            continue
        for year in wanted:
            for n, sex in enumerate(_SEX_KEYS):
                at = f"{where}: {year} {text} {sex}"
                value = _age_value(_cell(r, columns[year] + n), at)
                _put_age(cells, totals, year, age, sex, value, at)
    return cells, totals


_DB_TITLE = "年齢(各歳)、男女別人口及び人口性比"


def _age_db(sheets: Mapping[str, Rows], key: str) -> tuple[_AgeCells, _AgeTotals]:
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{key}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
    where = f"{key} {name}"
    year = AGE_FILES[key].years[0]
    h = next((i for i, r in enumerate(rows) if "時点" in [_squash(c) for c in r]), None)
    if h is None or h < 2:
        msg = f"{where}: header row (時点) not found"
        raise ValueError(msg)
    if not any(_squash(c) == _DB_TITLE for r in rows[:h] for c in r):
        msg = f"{where}: title is not 年齢 (各歳) 、男女別人口及び人口性比"
        raise ValueError(msg)
    head = [_squash(c) for c in rows[h]]
    when = head.index("時点")
    columns = {
        sex: i
        for jp, sex in SEXES
        for i in range(len(head))
        if (_squash(_cell(rows[h - 2], i)), _squash(_cell(rows[h - 1], i))) == ("総人口", jp)
    }
    if (
        _squash(_cell(rows[h], when + 1)) != "年齢"
        or len(columns) != len(SEXES)
        or any(head[i] != "千人" for i in columns.values())
        or sum(_squash(c) == "総人口" for c in rows[h - 2]) != len(SEXES) + 1  # ＋人口性比
    ):
        msg = f"{where}: header is not 時点・年齢・総人口（男女計／男／女、千人）"
        raise ValueError(msg)
    cells: _AgeCells = {}
    totals: _AgeTotals = {}
    for r in rows[h + 1 :]:
        if _cell(r, when) is None and _cell(r, when + 1) is None:
            continue  # the note under the table
        if _squash(_cell(r, when)) != f"{year}年10月1日現在":
            msg = f"{where}: 時点 {_cell(r, when)!r} is not {year}年10月1日現在"
            raise ValueError(msg)
        age = _age_of(_cell(r, when + 1), where)
        if age is None:
            msg = f"{where}: a row has no age label"
            raise ValueError(msg)
        for sex, i in columns.items():
            at = f"{where}: {_squash(_cell(r, when + 1))} {sex}"
            _put_age(cells, totals, year, age, sex, _age_value(_cell(r, i), at), at)
    return cells, totals


def _age_single(sheets: Mapping[str, Rows], key: str) -> tuple[_AgeCells, _AgeTotals]:
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{key}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
    where = f"{key} {name}"
    year = AGE_FILES[key].years[0]
    if not any(
        f"（{year}年10月1日現在）" in _squash(c).replace("１", "1") for r in rows[:8] for c in r
    ):
        msg = f"{where}: the table is not for {year}年10月1日現在"
        raise ValueError(msg)
    h = next((i for i, r in enumerate(rows) if "男女計" in [_squash(c) for c in r]), None)
    if h is None:
        msg = f"{where}: header row (男女計) not found"
        raise ValueError(msg)
    columns = _group_columns(rows, h, where)
    first = min(columns.values())
    cells: _AgeCells = {}
    totals: _AgeTotals = {}
    for r in rows[h + 1 :]:
        # The label sits two columns before the figures (its English gloss is in between). The
        # page break repeats the title and header: those rows have no figure in the value columns.
        if not any(isinstance(c, int | float) for c in r[first:]):
            continue
        age = _age_of(_cell(r, first - 2), where)
        if age is None:
            msg = f"{where}: a row of figures has no age label"
            raise ValueError(msg)
        for sex in _SEX_KEYS:
            at = f"{where}: {_squash(_cell(r, first - 2))} {sex}"
            value = _age_value(_cell(r, columns[("total", sex)]), at)
            _put_age(cells, totals, year, age, sex, value, at)
    return cells, totals


_AGE_LAYOUTS = {"t4": _age_t4, "db": _age_db, "age": _age_single}


def parse_age(
    key: str, sheets: Mapping[str, Rows]
) -> tuple[list[dict[str, object]], dict[tuple[int, str], int]]:
    """One file → (rows, totals)。rows: 1 行 = 年 × 年齢（0〜99、100 = 100 歳以上）× 性別（male /
    female）の総人口（千人）。totals: (年, both / male / female) → 総数の行の値。

    検算: 年齢が 0〜100 で欠けも重複もない、各歳で 男女計 = 男 + 女（丸めで ±1 まで）、総数の行も
    同じ、年齢の和 = 総数（``AGE_SUM_TOLERANCE`` まで。男女計・男・女とも）。
    """
    if key not in AGE_FILES:
        msg = f"{key}: not a file with population by single year of age"
        raise ValueError(msg)
    cells, totals = _AGE_LAYOUTS[AGE_FILES[key].layout](sheets, key)
    out: list[dict[str, object]] = []
    for year in AGE_FILES[key].years:
        for sex in _SEX_KEYS:
            ages = sorted(a for (y, a, s) in cells if (y, s) == (year, sex))
            if ages != list(range(TOP_AGE + 1)):
                missing = sorted(set(range(TOP_AGE + 1)) - set(ages))
                msg = f"{key}: {year} {sex}: age rows are not 0–{TOP_AGE} (missing {missing})"
                raise ValueError(msg)
            if (year, sex) not in totals:
                msg = f"{key}: {year} {sex}: 総数 row not found"
                raise ValueError(msg)
            summed = sum(cells[(year, a, sex)] for a in ages)
            if abs(summed - totals[(year, sex)]) > AGE_SUM_TOLERANCE:
                msg = f"{key}: {year} {sex}: 年齢の和 {summed} != 総数 {totals[(year, sex)]}"
                raise ValueError(msg)
        for age in (_AGE_TOTAL, *range(TOP_AGE + 1)):
            both, male, female = (
                totals[(year, s)] if age == _AGE_TOTAL else cells[(year, age, s)] for s in _SEX_KEYS
            )
            if abs(both - male - female) > 1:
                what = "総数" if age == _AGE_TOTAL else f"{age} 歳"
                msg = f"{key}: {year} {what}: 男女計 {both} != 男 + 女 ({male} + {female})"
                raise ValueError(msg)
            if age == _AGE_TOTAL:
                continue
            for sex in AGE_SEXES:
                out.append(
                    {
                        "iso3": "JPN",
                        "year": year,
                        "age": age,
                        "sex": sex,
                        "population_thousand": cells[(year, age, sex)],
                        "file": key,
                        "source": SOURCE,
                    }
                )
    return out, totals


def check_age_totals(
    totals: Mapping[tuple[int, str], int], national: Sequence[Mapping[str, object]]
) -> None:
    """年齢別の表の総数の行 = 総人口の年次系列（``parse`` の行、group = total）の同じ年・性別の値。

    ``AGE_YEARS`` の全年 × 男女計・男・女が両方にあり、一致しなければ止める（同じ年が複数ファイルに
    あれば、その全部と一致すること）。
    """
    series: dict[tuple[int, str], set[object]] = {}
    for r in national:
        if r["group"] == "total":
            key = (int(str(r["year"])), str(r["sex"]))
            series.setdefault(key, set()).add(r["population_thousand"])
    for year in AGE_YEARS:
        for sex in _SEX_KEYS:
            mine, theirs = totals.get((year, sex)), series.get((year, sex))
            if mine is None or theirs != {mine}:
                shown = None if theirs is None else sorted(str(v) for v in theirs)
                msg = f"年齢別人口 {year} {sex}: 総数 {mine} != 総人口の系列 {shown}"
                raise ValueError(msg)


# ---- 都道府県別 総人口 ---------------------------------------------------------------------

_PREF_UNITS: tuple[str, ...] = tuple(f"pref:{n:02d}" for n in range(1, len(npa.PREFECTURES) + 1))
_PrefCells = dict[tuple[int, str], int]  # (year, unit) -> 千人
_PrefNational = dict[int, int]  # year -> 全国の行（千人）
_NATIONAL = "全国"


def _nfkc(v: object) -> str:
    return unicodedata.normalize("NFKC", _squash(v))


def _pref_unit(code: str, name: object, where: str) -> str:
    """都道府県コード（2 桁）と名称の両方から unit を決める。食い違えば止める。"""
    unit = npa.prefecture_unit(name)
    if unit != f"pref:{code}":
        msg = f"{where}: code {code} does not match the name {_squash(name)!r}"
        raise ValueError(msg)
    return unit


def _put_pref(cells: _PrefCells, year: int, unit: str, value: int, where: str) -> None:
    if (year, unit) in cells and cells[(year, unit)] != value:
        msg = f"{where}: {year} {unit} is {value}, another sheet has {cells[(year, unit)]}"
        raise ValueError(msg)
    cells[(year, unit)] = value


_T5LONG_SHEETS = ("総人口（2000年～2015年）", "総人口 (2015年～2020年)")
_T5LONG_TITLE = "第5表都道府県別人口(各年10月1日現在)"


def _t5long_year(v: object) -> int | None:
    """Header cell → year: 2012（数値）or「2015年」."""
    if (year := _year(v)) is not None:
        return year
    m = re.match(r"^(\d{4})年$", _squash(v))
    return int(m.group(1)) if m else None


def _pref_t5long(sheets: Mapping[str, Rows], key: str) -> tuple[_PrefCells, _PrefNational]:
    wanted = PREF_FILES[key].years
    cells: _PrefCells = {}
    national: _PrefNational = {}
    for name in _T5LONG_SHEETS:
        rows = sheets.get(name)
        where = f"{key} {name}"
        if not rows:
            msg = f"{key}: sheet {name} not found"
            raise ValueError(msg)
        title = _nfkc(_cell(rows[0], 0))
        t = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == _NATIONAL), None)
        if (
            not title.startswith(_T5LONG_TITLE)
            or title.endswith("(続き)")
            or t is None
            or not any(_squash(c) == "総人口" for r in rows[:t] for c in r)
        ):
            msg = f"{where}: title is not 第５表 都道府県別人口（各年10月1日現在）の総人口"
            raise ValueError(msg)
        # 年の行: 全国の行より上で、年が入っている最後の行（その上は和暦、下は脚注の印）。
        h = next(
            (i for i in range(t - 1, -1, -1) if any(_t5long_year(c) is not None for c in rows[i])),
            None,
        )
        if h is None:
            msg = f"{where}: header row (年) not found"
            raise ValueError(msg)
        found = [(y, i) for i, c in enumerate(rows[h]) if (y := _t5long_year(c)) is not None]
        columns = dict(found)
        if len(columns) != len(found):
            msg = f"{where}: years are not consecutive (a year is printed twice)"
            raise ValueError(msg)
        _check_consecutive(list(columns), where)
        first = min(columns.values())
        for year in (y for y in wanted if y in columns):
            at = f"{where}: {year} 全国"
            value = _age_value(_cell(rows[t], columns[year]), at)
            if national.setdefault(year, value) != value:
                msg = f"{at} is {value}, another sheet has {national[year]}"
                raise ValueError(msg)
        for r in rows[t + 1 :]:
            text = _squash(_cell(r, 0))
            if text.startswith(("*", "注")):
                break
            code, label = _squash(_cell(r, 1)), _cell(r, 2)
            if not any(c is not None and _squash(c) for c in r[: first + 1]):
                continue
            if text or not re.match(r"^\d\d$", code):
                msg = f"{where}: not a prefecture row: {[text, code, _squash(label)]}"
                raise ValueError(msg)
            unit = _pref_unit(code, label, where)
            for year in (y for y in wanted if y in columns):
                at = f"{where}: {year} {unit}"
                _put_pref(cells, year, unit, _age_value(_cell(r, columns[year]), at), at)
    return cells, national


def _pref_t5(sheets: Mapping[str, Rows], key: str) -> tuple[_PrefCells, _PrefNational]:
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{key}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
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
    columns = {int(m.group(1)): i for i, c in enumerate(head) if (m := re.match(r"^(\d{4})年$", c))}
    cells: _PrefCells = {}
    national: _PrefNational = {}
    for r in rows[h + 1 :]:
        if (_squash(_cell(r, at)), _squash(_cell(r, at + 1))) != ("総人口", "男女計"):
            continue
        code, label = _squash(_cell(r, at + 2)), _cell(r, at + 3)
        if not re.match(r"^\d\d000$", code) or _squash(_cell(r, at + 5)) != "千人":
            msg = f"{where}: unexpected 総人口・男女計 row {[_squash(c) for c in r[at : at + 6]]}"
            raise ValueError(msg)
        if code != _NATIONAL_CODE:
            unit = _pref_unit(code[:2], label, where)
        elif _squash(label) != _NATIONAL:
            msg = f"{where}: code {code} does not match the name {_squash(label)!r}"
            raise ValueError(msg)
        for year in (y for y in PREF_FILES[key].years if y in columns):
            value = _age_value(_cell(r, columns[year]), f"{where}: {year} {_squash(label)}")
            if code != _NATIONAL_CODE:
                _put_pref(cells, year, unit, value, where)
            elif national.setdefault(year, value) != value:
                msg = f"{where}: {year} 全国 is printed twice"
                raise ValueError(msg)
    return cells, national


_T2_TITLE = "第2表都道府県、年齢(5歳階級)、男女別人口-総人口、日本人人口"
_T2_BLOCK = "総人口男女計"


def _pref_t2(sheets: Mapping[str, Rows], key: str) -> tuple[_PrefCells, _PrefNational]:
    found = [(name, rows) for name, rows in sheets.items() if rows]
    if len(found) != 1:
        msg = f"{key}: {len(found)} non-empty sheets (expected 1)"
        raise ValueError(msg)
    name, rows = found[0]
    where = f"{key} {name}"
    year = PREF_FILES[key].years[0]
    # 人口区分 × 性別ごとに表題から始まるブロックが並ぶ（表題は 2 つのセルに分かれている）。
    titles = [
        (i, text)
        for i, r in enumerate(rows)
        if (text := "".join(_nfkc(c) for c in r)).startswith("第2表")
    ]
    if not titles or any(
        not text.startswith(f"{_T2_TITLE}({year}年10月1日現在)") for _, text in titles
    ):
        msg = f"{where}: the table is not 第２表 都道府県、年齢、男女別人口（{year}年10月1日現在）"
        raise ValueError(msg)
    starts = [i for i, _ in titles]
    blocks = [
        (b, e)
        for b, e in zip(starts, [*starts[1:], len(rows)], strict=True)
        if any(_nfkc(c) == _T2_BLOCK for r in rows[b:e] for c in r)
    ]
    if len(blocks) != 1:
        msg = f"{where}: {len(blocks)} blocks for 総人口・男女計 (expected 1)"
        raise ValueError(msg)
    block = rows[blocks[0][0] : blocks[0][1]]
    value_cols = {j for r in block for j, c in enumerate(r) if _squash(c) == "総数"}
    label_cols = {j for r in block for j, c in enumerate(r) if _squash(c) == "都道府県"}
    if len(value_cols) != 1 or len(label_cols) != 1:
        msg = f"{where}: header is not 都道府県 × 総数"
        raise ValueError(msg)
    col, at = value_cols.pop(), label_cols.pop()
    cells: _PrefCells = {}
    national: _PrefNational = {}
    for r in block:
        first, code, label = _squash(_cell(r, at)), _squash(_cell(r, at + 1)), _cell(r, at + 2)
        if first == _NATIONAL and not code:
            if year in national:
                msg = f"{where}: {year} 全国 is printed twice"
                raise ValueError(msg)
            national[year] = _age_value(_cell(r, col), f"{where}: {year} 全国")
        elif not first and re.match(r"^\d\d$", code):
            unit = _pref_unit(code, label, where)
            if (year, unit) in cells:
                msg = f"{where}: {unit} is printed twice"
                raise ValueError(msg)
            cells[(year, unit)] = _age_value(_cell(r, col), f"{where}: {year} {unit}")
        elif isinstance(_cell(r, col), int | float):
            msg = f"{where}: a row of figures is neither 全国 nor a prefecture"
            raise ValueError(msg)
    return cells, national


_PREF_LAYOUTS = {"t5long": _pref_t5long, "t5": _pref_t5, "t2": _pref_t2}


def parse_pref(
    key: str, sheets: Mapping[str, Rows]
) -> tuple[list[dict[str, object]], dict[tuple[str, int], int]]:
    """One file → (rows, national)。rows: 1 行 = 年 × 都道府県（``pref:NN``）の総人口・男女計
    （千人）。national: (ファイル, 年) → 同じ表の全国の行の値。

    検算: 読む年（``PREF_FILES[key].years``）がすべてあり、47 都道府県がちょうど揃う、コードと名称が
    合う、都道府県の和 = 全国（``PREF_SUM_TOLERANCE`` まで）、同じ年が 2 シートにあれば一致。
    """
    if key not in PREF_FILES:
        msg = f"{key}: not a file with population by prefecture"
        raise ValueError(msg)
    cells, national = _PREF_LAYOUTS[PREF_FILES[key].layout](sheets, key)
    out: list[dict[str, object]] = []
    for year in PREF_FILES[key].years:
        missing = [u for u in _PREF_UNITS if (year, u) not in cells]
        if missing or year not in national:
            what = ", ".join(missing) if missing else "全国"
            msg = f"{key}: {year}: no figure for {what}"
            raise ValueError(msg)
        summed = sum(cells[(year, u)] for u in _PREF_UNITS)
        if abs(summed - national[year]) > PREF_SUM_TOLERANCE:
            msg = f"{key}: {year}: 都道府県の和 {summed} != 全国 {national[year]}"
            raise ValueError(msg)
        for unit in _PREF_UNITS:
            out.append(
                {
                    "iso3": "JPN",
                    "year": year,
                    "unit": unit,
                    "population_thousand": cells[(year, unit)],
                    "file": key,
                    "source": SOURCE,
                }
            )
    return out, {(key, year): national[year] for year in PREF_FILES[key].years}


def merge_pref(rows: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """全ファイルの ``parse_pref`` の行 → 年 × 都道府県ごとに 1 行（年・コード順）。

    重複年（2020 年）は総人口の系列と同じ規則: ファイル間で一致しなければ止め（食い違う年・
    都道府県・値をすべて挙げる）、一致すれば ``PREF_FILES`` で後のファイルの行を採る。
    ``PREF_YEARS`` × 47 都道府県が揃わなければ止める。
    """
    order = {key: n for n, key in enumerate(PREF_FILES)}
    best: dict[tuple[int, str], Mapping[str, object]] = {}
    differing: dict[tuple[int, str], dict[str, object]] = {}
    for r in sorted(rows, key=lambda r: order[str(r["file"])]):
        at = (int(str(r["year"])), str(r["unit"]))
        if at in best and best[at]["population_thousand"] != r["population_thousand"]:
            seen = differing.setdefault(
                at, {str(best[at]["file"]): best[at]["population_thousand"]}
            )
            seen[str(r["file"])] = r["population_thousand"]
        best[at] = r
    if differing:
        shown = "; ".join(
            f"{year} {unit}: " + " / ".join(f"{f} {v}" for f, v in differing[(year, unit)].items())
            for year, unit in sorted(differing)
        )
        msg = f"都道府県別人口: files disagree on {len(differing)} 年 × 都道府県 ({shown})"
        raise ValueError(msg)
    missing = [(y, u) for y in PREF_YEARS for u in _PREF_UNITS if (y, u) not in best]
    if missing or len(best) != len(PREF_YEARS) * len(_PREF_UNITS):
        shown = ", ".join(f"{y} {u}" for y, u in missing[:5])
        msg = f"都道府県別人口: {len(missing)} 年 × 都道府県 are missing ({shown} …)"
        raise ValueError(msg)
    return [dict(best[at]) for at in sorted(best)]


def check_pref_national(
    totals: Mapping[tuple[str, int], int], national: Sequence[Mapping[str, object]]
) -> None:
    """都道府県別の表の全国の行 = 総人口の年次系列（``parse`` の行、total・男女計）の同じ年。

    ``PREF_YEARS`` の全年が両方にあり、一致しなければ止める（同じ年が複数ファイルにあれば、その
    全部が一致すること）。
    """
    series: dict[int, set[object]] = {}
    for r in national:
        if (r["group"], r["sex"]) == ("total", "both"):
            series.setdefault(int(str(r["year"])), set()).add(r["population_thousand"])
    for year in PREF_YEARS:
        mine = {v for (_, y), v in totals.items() if y == year}
        theirs = series.get(year)
        if len(mine) != 1 or theirs != mine:
            shown = None if theirs is None else sorted(str(v) for v in theirs)
            msg = f"都道府県別人口 {year}: 全国 {sorted(mine)} != 総人口の系列 {shown}"
            raise ValueError(msg)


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
