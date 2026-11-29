"""法務省 犯罪白書 資料編（令和 7 年版）: workbook sheets -> staged rows -> panel rows. Pure.

Licence, URL and what was checked in the real files: design/data-sources.md（法務省 犯罪白書）。
The tables are a republication of 警察庁の統計 and give the national series back to 1946, which
警察庁 犯罪統計書 (Excel from 1996) does not reach.

- 資料 1-1「刑法犯 認知件数・発生率・検挙件数・検挙率・検挙人員」: three sheets (昭和／平成／令和),
  one row per year. 「刑法犯」 excludes 危険運転致死傷・過失運転致死傷等; the series that includes
  them is the separate 「総数（参考値）」 column.
- 資料 1-2「刑法犯 認知件数・検挙件数・検挙人員（罪名別）」: one sheet per metric, one column per
  offence, plus 「（参考値）」 sheets that are not read.

The definition is not the same over the whole period. The break years below are tied to the
tables' own footnotes: the parsers stop if a footnote is no longer there, so a changed
definition is read by a person before it reaches staged.
"""

import re
from collections.abc import Mapping, Sequence

SOURCE = "moj_hakusho"
LICENSE = "PDL1.0（出典：法務省ウェブサイト）"
EDITION = "R07"  # 令和 7 年版（第 72 号）。2024 年まで
BASE = "https://hakusyo1.moj.go.jp/jp/72/nfm/excel/"
FILES: dict[str, str] = {"totals": "shiryo1-1.xlsx", "offenses": "shiryo1-2.xlsx"}
TABLE_NO: dict[str, str] = {"totals": "資料1-1", "offenses": "資料1-2"}

# 昭和 30 年以前は 14 歳未満の少年による触法行為を含む（資料 1-1 注 2、資料 1-2 注 2）。
LAST_YEAR_WITH_UNDER14 = 1955
# 昭和 40 年以前の「刑法犯」は業務上（重）過失致死傷を含まない（資料 1-1 注 3）。同じ年まで
# 「公然わいせつ」が「不同意わいせつ」に計上されている（資料 1-2 注 3）ので、重要犯罪の 6 罪種計も
# ここで断絶する。
LAST_YEAR_OLD_DEFINITION = 1965
_NOTE_UNDER14 = "昭和30年以前は、14歳未満の少年による触法行為を含む"
_NOTE_GYOKA = "昭和40年以前の「刑法犯」は、業務上（重）過失致死傷を含まない"
_NOTE_KOZEN = "「公然わいせつ」は、昭和40年以前については「不同意わいせつ」に"

# 警察庁 犯罪統計書（marts の source = npa_hanzai_tokei）が 1996 年から持つ。panel にはその前の
# 年だけを足す。重複年（1996–2024）の一致は実ファイルで確認済み（design/data-sources.md）。
PANEL_LAST_YEAR = 1995
SOURCE_DEF1965 = "moj_hakusho_def1965"  # 1956–1965 年
SOURCE_DEF1955 = "moj_hakusho_def1955"  # 1955 年以前

Rows = list[list[object]]


def tables() -> tuple[str, ...]:
    return tuple(FILES)


def url(key: str) -> str:
    return BASE + FILES[key]


def raw_name(key: str) -> str:
    return f"{EDITION}_{FILES[key]}"


# ---- helpers ---------------------------------------------------------------------------


def _squash(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", "", str(v))


def _int(v: object, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int | float) or float(v) != int(v):
        msg = f"{where}: non-integer cell {v!r}"
        raise ValueError(msg)
    return int(v)


# Printed where the offence was not counted separately in that year. NULL, never 0.
NOT_APPLICABLE = frozenset(("…",))


def _count(v: object, where: str) -> int | None:
    return None if _squash(v) in NOT_APPLICABLE else _int(v, where)


def _table(name: str, rows: Rows) -> tuple[list[str], str, list[tuple[int, list[object]]], str]:
    """(header names, label printed above the header, [(year, cells under the header)], notes).

    The header row is the one whose second cell is 「年次（和暦）」; data rows carry 「1946年」 in
    the next column; the footnotes start at the first cell that begins with 「注」.
    """
    h = next((i for i, r in enumerate(rows) if len(r) > 1 and r[1] == "年次（和暦）"), None)
    if h is None or h == 0:
        msg = f"{name}: header row (年次（和暦）) not found"
        raise ValueError(msg)
    head = [_squash(c) for c in rows[h][1:]]
    while head and not head[-1]:
        head.pop()
    label = _squash(rows[h - 1][1]) if len(rows[h - 1]) > 1 else ""
    data: list[tuple[int, list[object]]] = []
    notes: list[str] = []
    for r in rows[h + 1 :]:
        cells = [*r[1:], *[None] * len(head)][: len(head)]
        if notes or _squash(cells[0]).startswith("注"):
            notes += [_squash(c) for c in r]
            continue
        if not any(c is not None for c in cells):
            continue
        year = re.match(r"^(\d{4})年$", _squash(cells[1]))
        if not year:
            msg = f"{name}: unrecognised year cell {cells[1]!r}"
            raise ValueError(msg)
        data.append((int(year.group(1)), cells))
    return head, label, data, "".join(notes)


def _check_consecutive(years: Sequence[int], where: str) -> None:
    if not years or list(years) != list(range(years[0], years[0] + len(years))):
        msg = f"{where}: years are not consecutive ({years[0] if years else None}…)"
        raise ValueError(msg)


def _check_note(notes: str, wanted: str, where: str) -> None:
    if _squash(wanted) not in notes:
        msg = f"{where}: note not found ({wanted}). The definition may have changed"
        raise ValueError(msg)


# ---- 資料 1-1 ---------------------------------------------------------------------------

TOTALS_HEADER: tuple[str, ...] = (
    "年次（和暦）",
    "年次（西暦）",
    "認知件数_総数（参考値）",
    "認知件数_刑法犯",
    "発生率_総数（参考値）",
    "発生率_刑法犯",
    "検挙件数_総数（参考値）",
    "検挙件数_刑法犯",
    "検挙率_総数（参考値）",
    "検挙率_刑法犯",
    "検挙人員_総数（参考値）",
    "検挙人員_刑法犯",
    "検挙人員_刑法犯_男性_人員",
    "検挙人員_刑法犯_男性_人口比",
    "検挙人員_刑法犯_女性_人員",
    "検挙人員_刑法犯_女性_人口比",
    "検挙人員_刑法犯_女性比",
    "総人口（千人）",
)
# staged column -> header name. Rates are not kept: they follow from the counts and population.
_TOTALS_COUNTS: tuple[tuple[str, str], ...] = (
    ("recognized_cases", "認知件数_刑法犯"),
    ("cleared_cases", "検挙件数_刑法犯"),
    ("arrested_persons", "検挙人員_刑法犯"),
    ("arrested_male", "検挙人員_刑法犯_男性_人員"),
    ("arrested_female", "検挙人員_刑法犯_女性_人員"),
    ("recognized_cases_incl_traffic", "認知件数_総数（参考値）"),
    ("cleared_cases_incl_traffic", "検挙件数_総数（参考値）"),
    ("arrested_persons_incl_traffic", "検挙人員_総数（参考値）"),
)
TOTALS_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    *(c for c, _ in _TOTALS_COUNTS),
    "population_thousand",
    "includes_under14",
    "excludes_gyoka",
    "edition",
    "table_no",
    "source",
)


def parse_totals(sheets: Mapping[str, Rows]) -> list[dict[str, object]]:
    """資料 1-1 の 3 シート → 1 行 = 年。検算: 検挙人員 = 男性 + 女性、年が連続。"""
    out: list[dict[str, object]] = []
    notes = ""
    for name, rows in sheets.items():
        if not rows:
            continue
        head, _, data, sheet_notes = _table(name, rows)
        if tuple(head) != tuple(_squash(c) for c in TOTALS_HEADER):
            msg = f"{name}: header columns changed"
            raise ValueError(msg)
        notes += sheet_notes
        at = {h: i for i, h in enumerate(TOTALS_HEADER)}
        for year, cells in data:
            where = f"{name}: {year}"
            row: dict[str, object] = {"iso3": "JPN", "year": year}
            for col, jp in _TOTALS_COUNTS:
                row[col] = _int(cells[at[jp]], f"{where} {jp}")
            if row["arrested_persons"] != int(str(row["arrested_male"])) + int(
                str(row["arrested_female"])
            ):
                msg = f"{where}: 検挙人員 != 男性 + 女性"
                raise ValueError(msg)
            population = cells[at["総人口（千人）"]]
            if isinstance(population, bool) or not isinstance(population, int | float):
                msg = f"{where}: non-numeric 総人口 {population!r}"
                raise ValueError(msg)
            row["population_thousand"] = float(population)
            row["includes_under14"] = year <= LAST_YEAR_WITH_UNDER14
            row["excludes_gyoka"] = year <= LAST_YEAR_OLD_DEFINITION
            row |= {"edition": EDITION, "table_no": TABLE_NO["totals"], "source": SOURCE}
            out.append(row)
    out.sort(key=lambda r: int(str(r["year"])))
    _check_consecutive([int(str(r["year"])) for r in out], "資料 1-1")
    _check_note(notes, _NOTE_UNDER14, "資料 1-1")
    _check_note(notes, _NOTE_GYOKA, "資料 1-1")
    return out


# ---- 資料 1-2 ---------------------------------------------------------------------------

_METRIC_SHEETS: tuple[tuple[str, str], ...] = (
    ("recognized_cases", "認知件数"),
    ("cleared_cases", "検挙件数"),
    ("arrested_persons", "検挙人員"),
)
TOTAL_LABEL = "刑法犯"
THEFT_LABEL = "窃盗"
# 警察庁の「重要犯罪」と同じ 6 罪種（npa.JUYO_CODES）。先頭 4 つが「凶悪犯」。
JUYO_LABELS: tuple[str, ...] = (
    "殺人",
    "強盗",
    "放火",
    "不同意性交等",
    "略取誘拐・人身売買",
    "不同意わいせつ",
)
KYOAKU_LABELS: tuple[str, ...] = JUYO_LABELS[:4]
OFFENSES_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "crime_label",
    *(m for m, _ in _METRIC_SHEETS),
    "edition",
    "table_no",
    "source",
)


def parse_offenses(sheets: Mapping[str, Rows]) -> list[dict[str, object]]:
    """資料 1-2 の 3 シート（認知件数・検挙件数・検挙人員）→ 1 行 = 年 × 罪名。「…」は NULL。"""
    found: dict[str, tuple[list[str], dict[int, list[object]]]] = {}
    for name, rows in sheets.items():
        if not rows or "参考値" in name:
            continue
        head, label, data, notes = _table(name, rows)
        metric = next((m for m, jp in _METRIC_SHEETS if label.endswith(jp)), None)
        if metric is None or metric in found:
            msg = f"{name}: unexpected sheet in 資料 1-2 (label {label!r})"
            raise ValueError(msg)
        _check_note(notes, _NOTE_UNDER14, name)
        _check_note(notes, _NOTE_KOZEN, name)
        _check_consecutive([y for y, _ in data], name)
        found[metric] = (head, dict(data))
    for metric, jp in _METRIC_SHEETS:
        if metric not in found:
            msg = f"資料 1-2: sheet for {jp} not found"
            raise ValueError(msg)
    head, first = found["recognized_cases"]
    for metric, jp in _METRIC_SHEETS:
        if found[metric][0] != head or list(found[metric][1]) != list(first):
            msg = f"資料 1-2: header columns or years of the {jp} sheet differ from 認知件数"
            raise ValueError(msg)
    labels = head[2:]
    if len(set(labels)) != len(labels) or "" in labels:
        msg = "資料 1-2: header has an empty or repeated offence name"
        raise ValueError(msg)
    for needed in (TOTAL_LABEL, THEFT_LABEL, *JUYO_LABELS):
        if needed not in labels:
            msg = f"資料 1-2: header has no column {needed}"
            raise ValueError(msg)

    out: list[dict[str, object]] = []
    for year in first:
        for i, crime in enumerate(labels, start=2):
            row: dict[str, object] = {"iso3": "JPN", "year": year, "crime_label": crime}
            for metric, jp in _METRIC_SHEETS:
                row[metric] = _count(found[metric][1][year][i], f"資料 1-2 {jp}: {year} {crime}")
            row |= {"edition": EDITION, "table_no": TABLE_NO["offenses"], "source": SOURCE}
            out.append(row)
    return out


# ---- mart rows for marts/crime_japan_panel -----------------------------------------------

PANEL_METRICS: tuple[str, ...] = tuple(m for m, _ in _METRIC_SHEETS)

# 資料 1-2 の「刑法犯」が資料 1-1（＝警察庁 犯罪統計書）と違うセル: (年, 指標) → (1-2, 1-1)。
# 2026-11-29 に実ファイルで確認した 2 セルだけ。刑法犯総数は資料 1-1 から採るので値には影響しない。
# ここに無い食い違いは ValueError。
KNOWN_TOTAL_DIFFS: dict[tuple[int, str], tuple[int, int]] = {
    (2008, "recognized_cases"): (1_826_499, 1_826_500),
    (2008, "cleared_cases"): (573_391, 573_392),
}


def _regime(total: Mapping[str, object]) -> str:
    if total["includes_under14"]:
        return SOURCE_DEF1955
    return SOURCE_DEF1965 if total["excludes_gyoka"] else SOURCE


def build_panel_rows(
    totals: Sequence[Mapping[str, object]], offenses: Sequence[Mapping[str, object]]
) -> tuple[list[dict[str, object]], list[str]]:
    """staged → long panel rows (iso3, year, unit, category, group, metric, value, source).

    - 件数・人員は ``PANEL_LAST_YEAR`` 以前だけ（以後は警察庁 犯罪統計書を正とする）。category は
      警察庁と同じ組み立て: penal_code（資料 1-1）、juyo = 6 罪種計、kyoaku = 4 罪種計、theft、
      other_penal = penal_code − juyo。
    - 定義の違う年は source を分ける（``SOURCE_DEF1955`` / ``SOURCE_DEF1965``）。source を明示して
      選ばない限り、1966 年以降や警察庁の系列と連結されない。
    - 総人口（千人 → 人）は全年、category = all / metric = population。
    検算: 資料 1-2 の「刑法犯」= 資料 1-1（``KNOWN_TOTAL_DIFFS`` 以外は停止）。
    """
    by_crime: dict[tuple[int, str], Mapping[str, object]] = {
        (int(str(r["year"])), str(r["crime_label"])): r for r in offenses
    }
    out: list[dict[str, object]] = []
    known: list[str] = []

    def emit(year: int, category: str, metric: str, value: int, source: str) -> None:
        out.append(
            {
                "iso3": "JPN",
                "year": year,
                "unit": "national",
                "category": category,
                "group": "total",
                "metric": metric,
                "value": value,
                "source": source,
            }
        )

    def summed(year: int, labels: Sequence[str], metric: str) -> int:
        total = 0
        for label in labels:
            r = by_crime.get((year, label))
            if r is None or r[metric] is None:
                msg = f"資料 1-2: {year} {label} {metric} has no figure but is needed for a sum"
                raise ValueError(msg)
            total += int(str(r[metric]))
        return total

    for t in totals:
        year = int(str(t["year"]))
        emit(year, "all", "population", round(float(str(t["population_thousand"])) * 1000), SOURCE)
        for metric in PANEL_METRICS:
            a, b = summed(year, (TOTAL_LABEL,), metric), int(str(t[metric]))
            if a == b:
                continue
            if KNOWN_TOTAL_DIFFS.get((year, metric)) != (a, b):
                msg = f"{year} {metric}: 資料 1-2 刑法犯 {a} != 資料 1-1 {b}"
                raise ValueError(msg)
            known.append(f"{year} {metric} {a} vs {b}")
        if year > PANEL_LAST_YEAR:
            continue
        source = _regime(t)
        for metric in PANEL_METRICS:
            penal = int(str(t[metric]))
            juyo = summed(year, JUYO_LABELS, metric)
            emit(year, "penal_code", metric, penal, source)
            emit(year, "juyo", metric, juyo, source)
            emit(year, "kyoaku", metric, summed(year, KYOAKU_LABELS, metric), source)
            emit(year, "theft", metric, summed(year, (THEFT_LABEL,), metric), source)
            emit(year, "other_penal", metric, penal - juyo, source)
    out.sort(key=lambda r: tuple(str(r[k]) for k in ("year", "category", "metric", "source")))
    notes = (
        [
            "moj: 資料 1-2 の刑法犯が資料 1-1 と違う既知のセル（資料 1-1 を採用）: "
            + ", ".join(known)
        ]
        if known
        else []
    )
    return out, notes
