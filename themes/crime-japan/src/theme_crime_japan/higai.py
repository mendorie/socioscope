"""警察庁 犯罪統計書 表 52「年次別 財物被害額及び被害回復額」. Pure.

Licence, URL and what was checked in the real files: design/data-sources.md（警察庁 犯罪統計書、
表 52、crime-japan R6b）。R6b の「出す量 4」（詐欺の財産被害額）の入力。

表は 総数・強盗・恐喝・窃盗・詐欺・横領・占有離脱物横領 × 5 年 × 総被害額（被害額・回復額・1 件
当たりの被害額）・うち現金（被害額・回復額）。金額は千円（1 件当たりだけ円）。年版は 5 年分しか
載らないので、令和 7 年版（2021–2025）・令和 5 年版（2019–2023）・令和 2 年版（2016–2020）を
つなぐ。令和 7 年版は A 列から、令和 5・2 年版は B 列からで、右に「計算用」の表、注の下に確認用の
表が付く（どちらも読まない）。

**令和 3 年版（2017–2021）は採らない**: 2021 年の行だけが他の年版の 1,000 倍（単位が円）で、
重複年の照合が通らない。平成 30 年版（xls）は xlrd で開けない。

「1 件当たりの被害額」は派生値なので staged に入れず、``per_case`` で読んで
``check_against_offenses``（被害額 ÷ 1 件当たり = 表 3 の認知件数）の照合にだけ使う。
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence

from theme_crime_japan import npa

SOURCE = npa.SOURCE
LICENSE = npa.LICENSE
TABLE_NO = 52

# 年版 → (シート名, 載っている年)。実ファイルを開いて確かめた年版だけ。
EDITIONS: dict[str, tuple[str, tuple[int, ...]]] = {
    "R07": ("052", tuple(range(2021, 2026))),
    "R05": ("52", tuple(range(2019, 2024))),
    "R02": ("52", tuple(range(2016, 2021))),
}

COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "crime_label",  # 総数 / 強盗 / 恐喝 / 窃盗 / 詐欺 / 横領 / 占有離脱物横領（表の表記）
    "metric",  # 下の METRICS（単位は千円）
    "value",
    "edition",
    "table_no",
    "source",
)
TOTAL = "総数"
CRIMES: tuple[str, ...] = (TOTAL, "強盗", "恐喝", "窃盗", "詐欺", "横領", "占有離脱物横領")
# 表の 5 列（総被害額: 被害額・回復額・1 件当たり、うち現金: 被害額・回復額）のうち金額の 4 列。
METRICS: tuple[str, ...] = (
    "damage_thousand_yen",
    "recovered_thousand_yen",
    "cash_damage_thousand_yen",
    "cash_recovered_thousand_yen",
)
_AMOUNT_COLS = (0, 1, 3, 4)
_PER_CASE_COL = 2
_TITLE = "52年次別財物被害額及び被害回復額"
_HEAD = "罪種及び年次"
_GROUPS = [_HEAD, "", "総被害額", "", "", "うち)現金", ""]
_UNITS = ["", "", "被害額(千円)", "回復額(千円)", "1件当たりの被害額(円)"]
_UNITS += ["被害額(千円)", "回復額(千円)"]
# 現金の列 → それを含む総被害額の列（現金 ≤ 総額）
_CASH_OF = {"cash_damage_thousand_yen": "damage_thousand_yen"}
_CASH_OF |= {"cash_recovered_thousand_yen": "recovered_thousand_yen"}
# 1 件当たりの被害額の分母を確かめる罪種 → 表 3 のシート（crime_code）。詐欺 = D-a 詐欺。
OFFENSE_CODES: dict[str, str] = {"強盗": "A-b", "窃盗": "C", "詐欺": "D-a"}
_CASES_TOLERANCE = 0.01  # 件。被害額 × 1000 ÷ 1 件当たり は浮動小数の誤差しか持たない

Table = dict[tuple[str, int], list[object]]


def url(edition: str) -> str:
    return npa.file_url(npa.EDITIONS[_known(edition)], TABLE_NO)


def raw_name(edition: str) -> str:
    return npa.file_name(npa.EDITIONS[_known(edition)], TABLE_NO)


def _known(edition: str) -> str:
    if edition not in EDITIONS:
        raise KeyError(edition)
    return edition


def _nfkc(v: object) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else unicodedata.normalize("NFKC", re.sub(r"\s+", "", str(v)))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if i < len(row) else None


def _amount(v: object, where: str) -> int:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        msg = f"{where}: cell {v!r} is not an amount"
        raise ValueError(msg)
    return v


def _table(sheets: npa.Sheets, edition: str) -> Table:
    """(罪種, 年) → 表の 5 列（検証前のセル）。表題・見出し・罪種の並び・年版の 5 年を確かめる。"""
    sheet, years = EDITIONS[_known(edition)]
    if list(sheets) != [sheet]:
        msg = f"{edition}: sheets are {list(sheets)} (expected the one sheet {sheet!r})"
        raise ValueError(msg)
    rows = sheets[sheet]
    at = [
        (i, j) for i, r in enumerate(rows) for j, c in enumerate(r) if _nfkc(c) == _HEAD and j < 2
    ]
    if len(at) != 1:
        msg = f"{edition}: header {_HEAD} not found exactly once"
        raise ValueError(msg)
    h, c0 = at[0]
    if _TITLE not in [_nfkc(c) for r in rows[:h] for c in r]:
        msg = f"{edition}: title is not {_TITLE}"
        raise ValueError(msg)
    width = len(_GROUPS)
    groups = [_nfkc(_cell(rows[h], c0 + k)) for k in range(width)]
    units = [_nfkc(_cell(rows[h + 1], c0 + k)) for k in range(width)] if h + 1 < len(rows) else []
    if groups != _GROUPS or units != _UNITS:
        msg = f"{edition}: header is {groups} / {units}"
        raise ValueError(msg)
    table: Table = {}
    crime = ""
    for r in rows[h + 2 :]:
        label, year_label = _nfkc(_cell(r, c0)), _nfkc(_cell(r, c0 + 1))
        if label.startswith("注"):
            break  # 注の下（令和 5・2 年版の確認用の表）は読まない
        if not label and not year_label:
            continue
        crime = label or crime
        m = re.fullmatch(r"(\d{4})年", year_label)
        if m is None or (crime, int(m.group(1))) in table:
            msg = f"{edition}: row {label!r} / {year_label!r} is not a new crime × year"
            raise ValueError(msg)
        table[crime, int(m.group(1))] = [_cell(r, c0 + 2 + k) for k in range(5)]
    expected = [(c, y) for c in CRIMES for y in years]
    if list(table) != expected:
        msg = f"{edition}: rows are {list(table)} (expected {expected})"
        raise ValueError(msg)
    return table


def parse(sheets: npa.Sheets, edition: str) -> list[dict[str, object]]:
    """表 52 → 1 行 = 罪種 × 年 × 指標（7 × 5 × 4 = 140 行）。

    検算: シート名、表題、見出し（単位が千円）、罪種 7 つの並び、年が年版の 5 年、金額が 0 以上の
    整数、総数 = 6 罪種の和（4 指標、全年）、現金 ≤ 総額（被害額・回復額）。
    """
    table = _table(sheets, edition)
    values: dict[tuple[str, int, str], int] = {}
    for (crime, year), cells in table.items():
        for metric, k in zip(METRICS, _AMOUNT_COLS, strict=True):
            values[crime, year, metric] = _amount(cells[k], f"{edition} {crime} {year} {metric}")
    for year in EDITIONS[edition][1]:
        for metric in METRICS:
            total = values[TOTAL, year, metric]
            parts = sum(values[c, year, metric] for c in CRIMES[1:])
            if total != parts:
                msg = f"{edition} {year} {metric}: 総数 {total} != 6 罪種の和 {parts}"
                raise ValueError(msg)
        for crime in CRIMES:
            for cash, whole in _CASH_OF.items():
                if values[crime, year, cash] > values[crime, year, whole]:
                    msg = f"{edition} {crime} {year}: 現金 {cash} が {whole} を上回る"
                    raise ValueError(msg)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "crime_label": crime,
            "metric": metric,
            "value": value,
            "edition": edition,
            "table_no": TABLE_NO,
            "source": SOURCE,
        }
        for (crime, year, metric), value in values.items()
    ]


def per_case(sheets: npa.Sheets, edition: str) -> dict[tuple[str, int], float]:
    """(罪種, 年) → 「1 件当たりの被害額（円）」。照合用（staged には入れない）。"""
    out: dict[tuple[str, int], float] = {}
    for (crime, year), cells in _table(sheets, edition).items():
        v = cells[_PER_CASE_COL]
        if isinstance(v, bool) or not isinstance(v, int | float) or v <= 0:
            msg = f"{edition} {crime} {year}: 1 件当たりの被害額 {v!r} is not a positive number"
            raise ValueError(msg)
        out[crime, year] = float(v)
    return out


def check_overlap(rows: Sequence[Mapping[str, object]]) -> None:
    """3 年版が全部あり、重複年（2019・2020 年と 2021〜2023 年）の値が年版の間で一致する。

    年版が欠ける・年が連続しない・値が違うときは、違う組を全部挙げて止める（緩めない）。
    """
    editions = {str(r["edition"]) for r in rows}
    missing = [e for e in EDITIONS if e not in editions]
    if missing:
        msg = f"表 {TABLE_NO}: editions missing: {', '.join(missing)}"
        raise ValueError(msg)
    seen: dict[tuple[str, int, str], tuple[str, object]] = {}
    bad: list[str] = []
    for r in rows:
        key = (str(r["crime_label"]), int(str(r["year"])), str(r["metric"]))
        kept = seen.setdefault(key, (str(r["edition"]), r["value"]))
        if kept[1] != r["value"]:
            bad.append(
                f"{key[0]} {key[1]} {key[2]}: {kept[0]} {kept[1]} != {r['edition']} {r['value']}"
            )
    years = sorted({k[1] for k in seen})
    if years != list(range(years[0], years[-1] + 1)):
        bad.append(f"years are not contiguous: {years}")
    if bad:
        raise ValueError(f"表 {TABLE_NO}: " + "; ".join(bad))


def check_against_offenses(
    rows: Sequence[Mapping[str, object]],
    amounts_per_case: Mapping[tuple[str, int], float],
    offenses: Sequence[Mapping[str, object]],
) -> None:
    """被害額 × 1000 ÷ 1 件当たりの被害額 = 同じ年版の表 3 の認知件数（強盗 A-b・窃盗 C・
    詐欺 D-a）。

    表 52 の罪種が表 3 のどの罪種の範囲かを確かめる照合（表 52 に範囲の注は無い）。*rows* と
    *amounts_per_case* は 1 つの年版のもの。表 3 のシートの罪名も照合する。
    """
    editions = {str(r["edition"]) for r in rows}
    if len(editions) != 1:
        msg = f"表 {TABLE_NO}: rows of one edition expected, got {sorted(editions)}"
        raise ValueError(msg)
    (edition,) = editions
    cases: dict[tuple[str, int], object] = {}
    bad: list[str] = []
    for r in offenses:
        if r["edition"] != edition or r["unit"] != "national":
            continue
        for crime, code in OFFENSE_CODES.items():
            if r["crime_code"] != code:
                continue
            if crime not in str(r["crime_label"]):
                bad.append(f"表 3 {code} is {r['crime_label']!r}, not {crime}")
            cases[crime, int(str(r["year"]))] = r["recognized_cases"]
    for r in rows:
        crime, year = str(r["crime_label"]), int(str(r["year"]))
        if crime not in OFFENSE_CODES or r["metric"] != METRICS[0]:
            continue
        theirs = cases.get((crime, year))
        if theirs is None:
            bad.append(f"{crime} {year}: {edition} の表 3 の認知件数が無い")
            continue
        implied = int(str(r["value"])) * 1000 / amounts_per_case[crime, year]
        if abs(implied - int(str(theirs))) > _CASES_TOLERANCE:
            bad.append(f"{crime} {year}: 被害額 ÷ 1 件当たり = {implied:.2f} != 認知件数 {theirs}")
    if bad:
        raise ValueError(f"表 {TABLE_NO} {edition}: " + "; ".join(bad))
