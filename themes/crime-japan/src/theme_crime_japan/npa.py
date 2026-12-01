"""警察庁 犯罪統計書「令和◯年の犯罪」: workbook sheets -> staged rows -> panel rows. Pure.

Licence and table inventory: design/data-sources.md（警察庁 犯罪統計書）。Only the two layouts
that were opened and checked against the real files are in ``EDITIONS`` (令和 7 年版 xlsx,
平成 30 年版 xls). Table numbers and file formats shift between editions, so another edition is
added by appending to ``EDITIONS`` *after* looking at its files — the parsers fail closed
(``ValueError``) on a title, header, row label or year format they have not seen.

- 表 3「年次別 都道府県別 罪種別 認知・検挙件数及び検挙人員」: one sheet per offence class. Each
  sheet has the national figures for 10 years and the prefectures for the edition year only.
- 「年次別 外国人による犯罪の検挙件数及び検挙人員」(表 129 in R07, 131 in H30): 刑法犯／特別法犯 ×
  10 years × 総数／来日外国人／その他の外国人.
- 表 45「年次別 犯行時の年齢・性別 検挙人員」(令和 7 年版のみ): 罪種 × 10 years × 年齢階級 ×
  計／うち女. 国籍の区別はない（外国人を含む全体）。H4 の間接標準化の基準率の分子。
- 表 5・6「年次別 都道府県別 窃盗／詐欺 手口別 認知・検挙件数及び検挙人員」(平成 30・令和 7 年版):
  表 3 と同じ様式で手口ごとに 1 シート。全国の行だけを読む（R6 用）。総数のシートは無く、全体は
  表 3 の C 窃盗犯／D-a 詐欺。
"""

import io
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

SOURCE = "npa_hanzai_tokei"
LICENSE = "PDL1.0（出典：警察庁ウェブサイト）"
ROOT = "https://www.npa.go.jp/"
OFFENSES_TABLE_NO = 3

# 重要犯罪 = 殺人＋強盗＋放火＋強姦（2017 年から 強制性交等、2023 年から 不同意性交等）＋
# 略取誘拐・人身売買＋強制わいせつ（2023 年から 不同意わいせつ）。表 3 のシート名で固定し、
# parse で各シートの罪名も照合する（細目コードは年版でずれうる）。
JUYO_CODES: tuple[str, ...] = ("A-a", "A-b", "A-c", "A-d", "F-28", "E-b-1")
_JUYO_LABELS: tuple[str, ...] = (
    r"殺人",
    r"強盗",
    r"放火",
    r"(強姦|強制性交等|不同意性交等)",
    r"略取誘拐",
    r"(強制|不同意)わいせつ",
)


@dataclass(frozen=True)
class Edition:
    code: str  # file-name prefix, e.g. R07
    year: int  # the edition's own (latest) year
    directory: str  # under ROOT; the path and its case differ between eras
    ext: str
    # 年次別 外国人 の表番号。10 年分載るので、系列に必要な年版だけに持たせる（None = 取らない）。
    foreign_table_no: int | None = None
    # 年次別 犯行時の年齢・性別 検挙人員 の表番号（None = 取らない）。
    age_table_no: int | None = None
    # 年次別 都道府県別 窃盗／詐欺 手口別 認知・検挙件数及び検挙人員 の表番号（None = 取らない）。
    theft_modus_table_no: int | None = None
    fraud_modus_table_no: int | None = None
    juyo_codes: tuple[str, ...] = JUYO_CODES
    # Path of a table file under ``directory``; older editions use other digits / folders.
    file_pattern: str = "excel/{code}_{no:03d}.{ext}"


def _editions() -> dict[str, Edition]:
    out = [
        # 平成 17 年版が Excel のある最古の年版（平成 12〜16 年版は PDF のみ）。ファイルは年版の
        # ディレクトリ直下で、表番号は 2 桁詰め（H17_03.xls, H17_134.xls）。
        Edition(
            "H17", 2005, "archive/toukei/keiki/h17", "xls", 134, file_pattern="H17_{no:02d}.xls"
        ),
        Edition("H23", 2011, "archive/toukei/keiki/h23", "xls", 133),
        Edition("H24", 2012, "archive/toukei/keiki/h24", "xls"),
        *(Edition(f"H{n}", 1988 + n, f"toukei/soubunkan/h{n}", "xls") for n in range(25, 30)),
        Edition(
            "H30",
            2018,
            "toukei/soubunkan/h30",
            "xls",
            131,
            theft_modus_table_no=5,
            fraud_modus_table_no=6,
        ),
        *(
            Edition(f"R{n:02d}", 2018 + n, f"toukei/soubunkan/R{n:02d}", "xlsx")
            for n in range(1, 7)
        ),
        Edition(
            "R07",
            2025,
            "toukei/soubunkan/R07",
            "xlsx",
            129,
            age_table_no=45,
            theft_modus_table_no=5,
            fraud_modus_table_no=6,
        ),
    ]
    return {e.code: e for e in out}


# Every entry was added after its workbook was fetched once and passed the parser's checks.
EDITIONS: dict[str, Edition] = _editions()

MAGIC: dict[str, bytes] = {"xls": b"\xd0\xcf\x11\xe0", "xlsx": b"PK"}

# JIS X 0401 order; index + 1 is the prefecture code. Names as printed in the tables.
PREFECTURES: tuple[str, ...] = (
    *("北海道", "青森", "岩手", "宮城", "秋田", "山形", "福島", "茨城", "栃木", "群馬"),
    *("埼玉", "千葉", "東京", "神奈川", "新潟", "富山", "石川", "福井", "山梨", "長野"),
    *("岐阜", "静岡", "愛知", "三重", "滋賀", "京都", "大阪", "兵庫", "奈良", "和歌山"),
    *("鳥取", "島根", "岡山", "広島", "山口", "徳島", "香川", "愛媛", "高知", "福岡"),
    *("佐賀", "長崎", "熊本", "大分", "宮崎", "鹿児島", "沖縄"),
)
_PREF_CODE = {name: f"pref:{i + 1:02d}" for i, name in enumerate(PREFECTURES)}
# 他の統計表（e-Stat）の表記: 「青森県」「東京都」と接尾辞が付く年と付かない年がある。
_PREF_SUFFIX = {"北海道": "", "東京": "都", "京都": "府", "大阪": "府"}
_PREF_BY_LABEL = _PREF_CODE | {
    name + _PREF_SUFFIX.get(name, "県"): unit for name, unit in _PREF_CODE.items()
}
# Rows that are not prefectures: 北海道の方面本部 and 管区警察局 subtotals.
_NON_PREF = frozenset(
    ("札幌", "函館", "旭川", "釧路", "北見", "東北", "関東", "中部", "近畿", "中国", "四国", "九州")
)

Rows = list[list[object]]
Sheets = dict[str, Rows]


def prefecture_unit(label: object) -> str:
    """都道府県名 → ``pref:NN``（``PREFECTURES`` の順）。都道府県でなければ ValueError。

    表によって違う表記を揃える: 接尾辞の有無（青森／青森県）、字間の空白（青 森 県）、全角・半角、
    コード付き（01：北海道。コードが名称と合わなければ止める）。
    """
    text = (
        unicodedata.normalize("NFKC", re.sub(r"\s+", "", label)) if isinstance(label, str) else ""
    )
    m = re.match(r"^(\d\d):(.+)$", text)
    unit = _PREF_BY_LABEL.get(m.group(2) if m else text)
    if unit is None or (m is not None and unit != f"pref:{m.group(1)}"):
        msg = f"not a prefecture: {label!r}"
        raise ValueError(msg)
    return unit


# Optional tables: key -> the Edition field with its table number in that edition.
_OPTIONAL_TABLES: dict[str, str] = {
    "foreign": "foreign_table_no",
    "age": "age_table_no",
    "theft_modus": "theft_modus_table_no",
    "fraud_modus": "fraud_modus_table_no",
}


def _optional_no(e: Edition, key: str) -> int | None:
    n = getattr(e, _OPTIONAL_TABLES[key])
    return n if isinstance(n, int) else None


def keys(edition: str) -> tuple[str, ...]:
    """Tables taken from this edition: 表 3 always, the optional tables where needed."""
    e = EDITIONS[edition]
    return ("offenses", *(key for key in _OPTIONAL_TABLES if _optional_no(e, key)))


def table_no(edition: str, key: str) -> int:
    if key == "offenses":
        return OFFENSES_TABLE_NO
    n = _optional_no(EDITIONS[edition], key)
    if n is None:
        msg = f"{edition}: the {key} table is not taken from this edition"
        raise ValueError(msg)
    return n


def file_name(e: Edition, no: int) -> str:
    """Name under data/raw: the same shape for every edition, whatever the site calls the file."""
    return f"{e.code}_{no:03d}.{e.ext}"


def file_url(e: Edition, no: int) -> str:
    return f"{ROOT}{e.directory}/{e.file_pattern.format(code=e.code, no=no, ext=e.ext)}"


def raw_name(edition: str, key: str) -> str:
    return file_name(EDITIONS[edition], table_no(edition, key))


def url(edition: str, key: str) -> str:
    return file_url(EDITIONS[edition], table_no(edition, key))


def magic(edition: str) -> bytes:
    return MAGIC[EDITIONS[edition].ext]


def workbook_sheets(payload: bytes, ext: str) -> Sheets:
    """All sheets of a workbook as {sheet name: rows of cell values}."""
    if ext == "xls":
        import xlrd

        try:
            book = xlrd.open_workbook(file_contents=payload)
            return {
                sh.name: [[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)]
                for sh in book.sheets()
            }
        except Exception as e:
            msg = "payload is not a readable xls"
            raise ValueError(msg) from e
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
        return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    except Exception as e:
        msg = "payload is not a readable xlsx"
        raise ValueError(msg) from e


# ---- helpers ---------------------------------------------------------------------------


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if 0 <= i < len(row) else None


def _squash(v: object) -> str:
    """Cell text with every kind of whitespace removed (labels are padded with spaces)."""
    return "" if v is None else re.sub(r"\s+", "", str(v))


def _label(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


def _int(v: object, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int | float) or float(v) != int(v):
        msg = f"{where}: non-integer cell {v!r}"
        raise ValueError(msg)
    return int(v)


# Printed where a figure does not exist for that year (an offence created later, e.g. 面会要求等
# before 2023). Kept as NULL, never as 0.
# 「-」(平成 23・25 年版) は 0 とも不詳とも表からは決められないので、同じく NULL にする。
NOT_APPLICABLE = frozenset(("･･･", "・・・", "…", "-"))

# 元ファイルの誤記で、件数として成立しないセル（年版, シート, 単位, 列）→ 印字値。NULL にして
# 残す（推定で埋めない）。ここに無い非整数は ValueError のまま。
KNOWN_DEFECTS: dict[tuple[str, str, str, str], float] = {
    ("H24", "F-4", "pref:26", "cleared_cases"): 71.246,
}


def _count(v: object, where: str) -> int | None:
    return None if _squash(v) in NOT_APPLICABLE else _int(v, where)


def _check_years(years: Sequence[int], edition: Edition, where: str) -> None:
    ok = bool(years) and years[-1] == edition.year
    ok = ok and list(years) == list(range(years[0], years[0] + len(years)))
    if not ok:
        msg = f"{where}: years {list(years)} are not consecutive up to {edition.year}"
        raise ValueError(msg)


# ---- 表 3 年次別 都道府県別 罪種別 認知・検挙件数及び検挙人員 -------------------------------

_OFFENSES_TITLE = re.compile(
    r"^３年次別(都道)?府県別罪種別認知・検挙件数及び検挙人員(（つづき）)?$"
)
_COUNTS: tuple[tuple[str, int], ...] = (
    ("recognized_cases", 2),
    ("cleared_cases", 4),
    ("arrested_persons", 5),
    ("arrested_female", 6),
    ("arrested_juvenile", 7),
    ("arrested_juvenile_female", 8),
)
_CHECKED: tuple[str, ...] = ("recognized_cases", "cleared_cases", "arrested_persons")


def _offense_header(name: str, rows: Rows) -> int:
    """Row of the header 「年次及び都道府県｜認知件数｜検挙件数 検挙率｜検挙人員」(表 3・5・6)."""
    h = next((i for i, r in enumerate(rows) if _squash(_cell(r, 1)) == "年次及び都道府県"), None)
    if h is None or h == 0:
        msg = f"{name}: header row not found"
        raise ValueError(msg)
    head = rows[h]
    if (
        _squash(_cell(head, 2)) != "認知件数"
        or _squash(_cell(head, 3)) != "検挙件数検挙率"
        or _squash(_cell(head, 5)) != "検挙人員"
        or _squash(_cell(_cell_row(rows, h + 2), 6)) != "うち）女"
        or _squash(_cell(_cell_row(rows, h + 1), 7)) != "うち）少年"
    ):
        msg = f"{name}: header columns changed"
        raise ValueError(msg)
    return h


_YEAR_ROW = re.compile(r"^\s*([0-9]{4})(?:\s|$)")


def _parse_offense_sheet(name: str, rows: Rows, edition: Edition) -> list[dict[str, object]]:
    h = _offense_header(name, rows)
    if not any(_OFFENSES_TITLE.match(_squash(c)) for r in rows[:h] for c in r):
        msg = f"{name}: title is not 表 3 (年次別 都道府県別 罪種別 認知・検挙件数及び検挙人員)"
        raise ValueError(msg)
    crime_label = _label(_cell(rows[h - 1], 2))
    if not crime_label:
        msg = f"{name}: header has no offence label above it"
        raise ValueError(msg)

    national: list[dict[str, object]] = []
    prefs: list[dict[str, object]] = []
    defects: set[str] = set()  # columns of this sheet with a known defective cell
    for r in rows[h + 1 :]:
        label = _squash(_cell(r, 1))
        if label == "確認用" or label.startswith("注"):
            break  # check block (H30) / footnotes: nothing below is data
        if not label or label in ("%",):
            continue
        # "2017     29" / "2020 　　２": the western year, then the era year after spaces
        year = _YEAR_ROW.match(str(_cell(r, 1)))
        if year:
            unit = "national"
        elif label in _PREF_CODE:
            unit = _PREF_CODE[label]
        elif label.removesuffix("管区") in _NON_PREF:
            continue
        else:
            msg = f"{name}: unknown row label {label!r}"
            raise ValueError(msg)
        row: dict[str, object] = {
            "iso3": "JPN",
            "year": int(year.group(1)) if year else edition.year,
            "unit": unit,
            "crime_code": name,
            "crime_label": crime_label,
        }
        for col, i in _COUNTS:
            value = _cell(r, i)
            if KNOWN_DEFECTS.get((edition.code, name, unit, col), object()) == value:
                row[col] = None
                defects.add(col)
                continue
            row[col] = _count(value, f"{name}: {label} {col}")
        rate = _cell(r, 3)
        row["clearance_rate_pct"] = (
            float(rate) if year and isinstance(rate, int | float) and rate is not True else None
        )
        row |= {"edition": edition.code, "table_no": OFFENSES_TABLE_NO, "source": SOURCE}
        (national if year else prefs).append(row)

    _check_years([int(str(r["year"])) for r in national], edition, name)
    if len({r["unit"] for r in prefs}) != len(PREFECTURES) or len(prefs) != len(PREFECTURES):
        msg = f"{name}: {len(prefs)} prefectures (expected {len(PREFECTURES)})"
        raise ValueError(msg)
    for col in _CHECKED:
        if col in defects:
            continue  # the sum cannot be checked against a cell the source misprinted
        values = [r[col] for r in prefs]
        total = None if None in values else sum(int(str(v)) for v in values)
        if total != national[-1][col]:
            msg = f"{name}: prefectures sum to {total}, national {col} is {national[-1][col]}"
            raise ValueError(msg)
    ordered = {k: None for k in _STAGED_OFFENSE_COLUMNS}
    return [{**ordered, **r} for r in national + prefs]


_STAGED_OFFENSE_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "unit",
    "crime_code",
    "crime_label",
    "recognized_cases",
    "cleared_cases",
    "clearance_rate_pct",
    "arrested_persons",
    "arrested_female",
    "arrested_juvenile",
    "arrested_juvenile_female",
    "edition",
    "table_no",
    "source",
)


def _cell_row(rows: Rows, i: int) -> Sequence[object]:
    return rows[i] if i < len(rows) else ()


def _national(rows: Sequence[Mapping[str, object]], code: str) -> dict[int, tuple[int, ...]] | None:
    out: dict[int, tuple[int, ...]] = {}
    for r in rows:
        if r["crime_code"] != code or r["unit"] != "national":
            continue
        if any(r[c] is None for c in _CHECKED):
            msg = f"{code}: {r['year']} has no figure (･･･) but is needed for a check"
            raise ValueError(msg)
        out[int(str(r["year"]))] = tuple(int(str(r[c])) for c in _CHECKED)
    return out or None


def _check_composition(
    rows: Sequence[Mapping[str, object]], whole: str, parts: Sequence[str], what: str
) -> None:
    total = _national(rows, whole)
    series = [_national(rows, p) for p in parts]
    if total is None or any(s is None for s in series):
        msg = f"{what}: a sheet needed for the check is missing ({whole} = {' + '.join(parts)})"
        raise ValueError(msg)
    for year, values in total.items():
        summed = tuple(sum(s[year][i] for s in series if s) for i in range(len(_CHECKED)))
        if summed != values:
            msg = f"{what}: {year} parts {summed} != {whole} {values}"
            raise ValueError(msg)


def _check_juyo_labels(rows: Sequence[Mapping[str, object]], edition: Edition) -> None:
    labels = {str(r["crime_code"]): str(r["crime_label"]) for r in rows}
    for code, pattern in zip(edition.juyo_codes, _JUYO_LABELS, strict=True):
        label = labels.get(code)
        if label is None or not re.match(rf"^{re.escape(code)} ?{pattern}", label):
            msg = f"重要犯罪: sheet {code} should be {pattern} but is {label!r}"
            raise ValueError(msg)


# 交通業過 is outside 刑法犯総数（交通業過を除く）and its two sheets use another column layout.
_TRAFFIC_SHEETS = frozenset(("交通含む刑法犯総数", "交通総数"))
# "F-46・48" (H25) is one sheet for two offences that were printed together.
_OFFENSE_SHEET = re.compile(r"^(刑法犯総数|重要犯罪|重要窃盗犯|[A-F](-[a-z0-9]+)*(・[0-9]+)?)$")


def parse_offenses(sheets: Mapping[str, Rows], edition: str) -> list[dict[str, object]]:
    """表 3 の全シート → 1 行 = 年 × 単位（全国／都道府県）× 罪種。

    検算: 都道府県の合計 = 全国（最新年）、重要犯罪 = 殺人＋強盗＋放火＋不同意(強制)性交等＋
    略取誘拐・人身売買＋不同意(強制)わいせつ、凶悪犯 = A-a..A-d、刑法犯総数 = A..F（各年、
    認知件数・検挙件数・検挙人員）。
    """
    e = EDITIONS[edition]
    out: list[dict[str, object]] = []
    seen: set[str] = set()
    for raw_name_, rows in sheets.items():
        if not rows or raw_name_ in _TRAFFIC_SHEETS:
            continue  # H30 has an empty trailing "Sheet1"
        # Sheet names are typed by hand: "E-ｃ" (full-width, R05/R06), "F-20 -2" (H25).
        name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw_name_))
        if not _OFFENSE_SHEET.match(name):
            msg = f"{raw_name_}: unexpected sheet in 表 3"
            raise ValueError(msg)
        if name in seen:
            msg = f"{name}: duplicate sheet after normalising the name"
            raise ValueError(msg)
        seen.add(name)
        out += _parse_offense_sheet(name, rows, e)
    violent = ("A-a", "A-b", "A-c", "A-d")
    _check_composition(out, "A", violent, "凶悪犯")
    _check_juyo_labels(out, e)
    _check_composition(out, "重要犯罪", e.juyo_codes, "重要犯罪")
    _check_composition(out, "刑法犯総数", ("A", "B", "C", "D", "E", "F"), "刑法犯総数")
    return out


# ---- 年次別 外国人による犯罪の検挙件数及び検挙人員 ----------------------------------------

_GROUPS: tuple[tuple[str, str], ...] = (
    ("総数", "total"),
    ("来日外国人", "foreign_rainichi"),
    ("その他の外国人", "foreign_other"),
)
_LAWS: tuple[tuple[str, str], ...] = (("刑法犯", "penal_code"), ("特別法犯", "special_law"))
_HEISEI = 1988


def _year_of(cell: object, era: int | None) -> tuple[int | None, int | None]:
    """(year, era base). Only the formats seen in the real files: '2016年', '平成21年' followed by
    bare numbers (22.0 …) that continue the same era."""
    s = _squash(cell)
    if m := re.match(r"^(\d{4})年$", s):
        return int(m.group(1)), None
    if m := re.match(r"^平成(\d{1,2})年$", s):
        return _HEISEI + int(m.group(1)), _HEISEI
    if era and isinstance(cell, int | float) and not isinstance(cell, bool) and cell == int(cell):
        return era + int(cell), era
    return None, era


def parse_foreign(sheets: Mapping[str, Rows], edition: str) -> list[dict[str, object]]:
    """年次別 外国人の表 → 1 行 = 年 × 刑法犯／特別法犯 × 総数／来日外国人／その他の外国人。"""
    e = EDITIONS[edition]
    number = table_no(edition, "foreign")
    title = f"{number}年次別外国人による犯罪の検挙件数及び検挙人員"
    rows = next(
        (rs for rs in sheets.values() if any(_squash(c) == title for r in rs[:4] for c in r)),
        None,
    )
    if rows is None:
        msg = f"{edition}: no sheet with the title {title!r}"
        raise ValueError(msg)
    h = next((i for i, r in enumerate(rows) if "来日外国人" in [_squash(c) for c in r]), None)
    if h is None:
        msg = f"{edition}: header row (総数／来日外国人／その他の外国人) not found"
        raise ValueError(msg)
    head = [_squash(c) for c in rows[h]]
    sub = _cell_row(rows, h + 1)
    cols: dict[str, int] = {}
    for jp, group in _GROUPS:
        if head.count(jp) != 1:
            msg = f"{edition}: header column {jp!r} not found exactly once"
            raise ValueError(msg)
        i = head.index(jp)
        if (_squash(_cell(sub, i)), _squash(_cell(sub, i + 1))) != ("検挙件数", "検挙人員"):
            msg = f"{edition}: header under {jp!r} is not 検挙件数／検挙人員"
            raise ValueError(msg)
        cols[group] = i
    first = min(cols.values())

    out: list[dict[str, object]] = []
    years: dict[str, list[int]] = {law: [] for _, law in _LAWS}
    law: str | None = None
    era: int | None = None
    for r in rows[h + 2 :]:
        lead = [c for c in r[:first] if c not in (None, "")]
        if not lead:
            continue
        text = _squash(lead[0])
        if text.startswith("注"):
            break
        for jp, code in _LAWS:
            if text.startswith(jp):
                law, era = code, None
        year, era = _year_of(lead[-1], era)
        if year is None or law is None:
            msg = f"{edition}: unrecognised year cell {lead[-1]!r} (law section {law})"
            raise ValueError(msg)
        years[law].append(year)
        got: dict[str, tuple[int, int]] = {}
        for group, i in cols.items():
            where = f"{edition}: 外国人 {law} {year} {group}"
            got[group] = (_int(_cell(r, i), where), _int(_cell(r, i + 1), where))
            out.append(
                {
                    "iso3": "JPN",
                    "year": year,
                    "law_category": law,
                    "group": group,
                    "cleared_cases": got[group][0],
                    "arrested_persons": got[group][1],
                    "edition": e.code,
                    "table_no": number,
                    "source": SOURCE,
                }
            )
        for k in (0, 1):
            if got["total"][k] != got["foreign_rainichi"][k] + got["foreign_other"][k]:
                msg = f"{edition}: 外国人 {law} {year}: 総数 != 来日外国人 + その他の外国人"
                raise ValueError(msg)
    for code, ys in years.items():
        _check_years(ys, e, f"{edition}: 外国人 {code}")
    return out


# ---- 表 45 年次別 犯行時の年齢・性別 検挙人員 ----------------------------------------------

AGE_CLASSES: tuple[str, ...] = (
    *("14-15", "16-17", "18-19"),  # 20 歳未満
    *("20-24", "25-29", "30-39", "40-49", "50-59", "60+"),  # 20 歳以上
)
_AGE_YOUNG = 3  # the first three classes add up to 「20歳未満 計」
AGE_SEXES: tuple[str, ...] = ("male", "female")
AGE_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "crime_label",
    "age_class",
    "sex",
    "arrested_persons",
    "edition",
    "table_no",
    "source",
)
AGE_TOTAL_LABEL = "刑法犯総数"
_AGE_HEAD = "罪種・年次"
# Header cells (NFKC, no whitespace) of the 12 pairs 計／うち女, left to right, as (行 1, 行 2):
# 総数, 20歳未満 計 + 3 階級, 20歳以上 計 + 6 階級.
_AGE_PAIRS: tuple[tuple[str, str], ...] = (
    ("総数", ""),
    ("20歳未満", "計"),
    ("", "14歳・15歳"),
    ("", "16歳・17歳"),
    ("", "18歳・19歳"),
    ("20歳以上", "計"),
    ("20歳以上", "20歳~24歳"),
    ("", "25歳~29歳"),
    ("", "30歳~39歳"),
    ("", "40歳~49歳"),
    ("", "50歳~59歳"),
    ("", "60歳以上"),
)


def _nfkc(v: object) -> str:
    return unicodedata.normalize("NFKC", _squash(v))


def _age_columns(rows: Rows, h: int, where: str) -> int:
    """Column of 「総数 計」; the 12 pairs follow two columns apart. Stops on any other header."""
    head = [_nfkc(c) for c in rows[h]]
    start = head.index("総数") if "総数" in head else -1
    ok = start >= 1
    for k, (top, sub) in enumerate(_AGE_PAIRS):
        i = start + 2 * k
        ok = (
            ok
            and _nfkc(_cell(rows[h], i)) == top
            and _nfkc(_cell(_cell_row(rows, h + 1), i)) == sub
        )
        kind = _nfkc(_cell(_cell_row(rows, h + 2), i))
        ok = ok and kind == ("総数" if k == 0 else "計")
        ok = ok and _nfkc(_cell(_cell_row(rows, h + 2), i + 1)) == "うち)"
        ok = ok and _nfkc(_cell(_cell_row(rows, h + 3), i + 1)) == "女"
    if not ok:
        msg = f"{where}: header columns changed (総数／20歳未満／20歳以上 × 計・うち女)"
        raise ValueError(msg)
    return start


def _check_age_row(pairs: Sequence[tuple[int, int]], where: str) -> None:
    """One table row: 12 × (計, うち女). 階級の和 = 小計、小計の和 = 総数（計・うち女とも）。"""
    for k in (0, 1):
        total, young, adult = pairs[0][k], pairs[1][k], pairs[5][k]
        if sum(p[k] for p in pairs[2:5]) != young:
            msg = f"{where}: 20 歳未満 計 {young} != 3 階級の和"
            raise ValueError(msg)
        if sum(p[k] for p in pairs[6:]) != adult:
            msg = f"{where}: 20 歳以上 計 {adult} != 6 階級の和"
            raise ValueError(msg)
        if young + adult != total:
            msg = f"{where}: 総数 {total} != 20 歳未満 計 + 20 歳以上 計 ({young} + {adult})"
            raise ValueError(msg)
    if any(not 0 <= female <= persons for persons, female in pairs):
        msg = f"{where}: うち女 exceeds 計"
        raise ValueError(msg)


def _parse_age_sheet(
    name: str, rows: Rows, edition: Edition, number: int
) -> dict[str, list[dict[str, object]]]:
    title = unicodedata.normalize("NFKC", "".join(_squash(c) for r in rows[:2] for c in r))
    if not re.match(rf"^{number}年次別犯行時の年齢・性別検挙人員(\(つづき\))?$", title):
        msg = f"{name}: title is not 表 {number} (年次別 犯行時の年齢・性別 検挙人員)"
        raise ValueError(msg)
    h = next((i for i, r in enumerate(rows) if _squash(_cell(r, 0)) == _AGE_HEAD), None)
    if h is None:
        msg = f"{name}: header row ({_AGE_HEAD}) not found"
        raise ValueError(msg)
    start = _age_columns(rows, h, name)
    end = start + 2 * len(_AGE_PAIRS)
    out: dict[str, list[dict[str, object]]] = {}
    years: dict[str, list[int]] = {}
    crime: str | None = None
    for r in rows[h + 4 :]:
        if not any(_squash(c) for c in r):
            continue
        label = _label(_cell(r, 0))
        if label.startswith("注"):
            break
        m = re.match(r"^(\d{4})年$", _squash(_cell(r, start - 1)))
        if label and label not in out:
            crime = label
            out[crime], years[crime] = [], []
        elif label:
            msg = f"{name}: offence {label!r} is printed twice"
            raise ValueError(msg)
        if m is None or crime is None:
            msg = f"{name}: unrecognised row {[c for c in r[: start + 1]]!r}"
            raise ValueError(msg)
        year = int(m.group(1))
        where = f"{name}: {crime} {year}"
        if _squash(_cell(r, end)) != f"{year}年" or _label(_cell(r, end + 2)) != label:
            msg = f"{where}: the labels at the right edge of the row differ from the left"
            raise ValueError(msg)
        cells = [_int(_cell(r, i), where) for i in range(start, end)]
        pairs = [(cells[2 * k], cells[2 * k + 1]) for k in range(len(_AGE_PAIRS))]
        _check_age_row(pairs, where)
        years[crime].append(year)
        classes = [*pairs[2:5], *pairs[6:]]
        for age_class, (persons, female) in zip(AGE_CLASSES, classes, strict=True):
            for sex, value in zip(AGE_SEXES, (persons - female, female), strict=True):
                out[crime].append(
                    {
                        "iso3": "JPN",
                        "year": year,
                        "crime_label": crime,
                        "age_class": age_class,
                        "sex": sex,
                        "arrested_persons": value,
                        "edition": edition.code,
                        "table_no": number,
                        "source": SOURCE,
                    }
                )
    for label, ys in years.items():
        _check_years(ys, edition, f"{name}: {label}")
    return out


def parse_age(sheets: Mapping[str, Rows], edition: str) -> list[dict[str, object]]:
    """表 45 の全シート → 1 行 = 年 × 罪種 × 年齢階級（9）× 性別（male = 計 − うち女 / female）。

    検算（計・うち女とも）: 20 歳未満 計 = 3 階級の和、20 歳以上 計 = 6 階級の和、総数 = 両者の和、
    うち女 ≤ 計、年が年版の年まで連続。欠損記号は実ファイルに無く、整数でないセルは止める。
    """
    e = EDITIONS[edition]
    number = table_no(edition, "age")
    out: list[dict[str, object]] = []
    seen: set[str] = set()
    for name, rows in sheets.items():
        if not rows:
            continue
        for crime, crime_rows in _parse_age_sheet(name, rows, e, number).items():
            if crime in seen:
                msg = f"{name}: offence {crime!r} is printed twice"
                raise ValueError(msg)
            seen.add(crime)
            out += crime_rows
    if AGE_TOTAL_LABEL not in seen:
        msg = f"{edition}: 表 {number} has no {AGE_TOTAL_LABEL} block"
        raise ValueError(msg)
    return out


def check_age_against_offenses(
    age: Sequence[Mapping[str, object]], offenses: Sequence[Mapping[str, object]]
) -> None:
    """表 45 の刑法犯総数（年齢階級 × 性別の和）= 表 3 の刑法犯総数・全国の検挙人員（最新年版）。

    表 45 は表 3 と同じ検挙人員を年齢で分けたものなので、年ごとに一致しなければ止める。
    """
    summed: dict[int, int] = {}
    for r in age:
        if r["crime_label"] == AGE_TOTAL_LABEL:
            year = int(str(r["year"]))
            summed[year] = summed.get(year, 0) + int(str(r["arrested_persons"]))
    used = [r for r in offenses if r["crime_code"] == AGE_TOTAL_LABEL and r["unit"] == "national"]
    best, _ = _latest(used, ("year",), ("arrested_persons",), "offenses", "crime_code")
    if not summed:
        msg = f"表 45: no {AGE_TOTAL_LABEL} rows"
        raise ValueError(msg)
    for year, total in sorted(summed.items()):
        row = best.get((year,))
        if row is None or row["arrested_persons"] != total:
            other = None if row is None else row["arrested_persons"]
            msg = f"表 45 {AGE_TOTAL_LABEL} {year}: 年齢階級の和 {total} != 表 3 の検挙人員 {other}"
            raise ValueError(msg)


# ---- 表 5・6 年次別 都道府県別 窃盗／詐欺 手口別 認知・検挙件数及び検挙人員 -------------------

MODUS_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "modus_code",
    "modus_label",
    "level",
    "recognized_cases",
    "cleared_cases",
    "arrested_persons",
    "edition",
    "table_no",
    "source",
)
MODUS_SUBTOTAL = "subtotal"  # 小計のシート（C-a 侵入盗 …）
MODUS_DETAIL = "detail"  # 内訳のシート（C-a-(1) 空き巣 …）


@dataclass(frozen=True)
class ModusTable:
    crime: str  # the word in the title: 窃盗 / 詐欺
    total_code: str  # 表 3 のシートで、この表の全体に当たるもの
    total_label: str  # その罪名（表 3 の crime_label を照合する）
    subtotal: re.Pattern[str] | None  # 小計のシート名。None = 表に小計が無い
    detail: re.Pattern[str]  # 内訳のシート名: (親のコード)-(番号)


# 表 5 は 小計 3（C-a 侵入盗・C-b 乗り物盗・C-c 非侵入盗）＋内訳、表 6 は内訳だけ。どちらにも総数の
# シートは無く、全体は表 3 の C 窃盗犯／D-a 詐欺。
MODUS_TABLES: dict[str, ModusTable] = {
    "theft_modus": ModusTable(
        "窃盗", "C", "窃盗犯", re.compile(r"^C-[a-z]$"), re.compile(r"^(C-[a-z])-\((\d+)\)$")
    ),
    "fraud_modus": ModusTable("詐欺", "D-a", "詐欺", None, re.compile(r"^(D-a)-\((\d+)\)$")),
}

_ModusSeries = dict[int, tuple[int | None, ...]]


def _parse_modus_sheet(
    name: str, rows: Rows, edition: Edition, table: ModusTable, number: int
) -> tuple[str, _ModusSeries]:
    """One sheet → (label above the header, {year: 認知件数, 検挙件数, 検挙人員}). 全国の行だけ。"""
    h = _offense_header(name, rows)
    title = re.compile(
        rf"^{number}年次別(都道)?府県別{table.crime}手口別認知・検挙件数及び検挙人員(\(つづき\))?$"
    )
    if not any(title.match(_nfkc(c)) for r in rows[:h] for c in r):
        msg = f"{name}: title is not 表 {number} (年次別 都道府県別 {table.crime} 手口別 …)"
        raise ValueError(msg)
    label = _label(_cell(rows[h - 1], 2))
    if not re.match(rf"^{re.escape(name)} \S", unicodedata.normalize("NFKC", label)):
        msg = f"{name}: the label above the header is {label!r}, not this sheet's"
        raise ValueError(msg)
    series: _ModusSeries = {}
    for r in rows[h + 1 :]:
        text = _squash(_cell(r, 1))
        if not text or text == "%":
            continue
        year = _YEAR_ROW.match(str(_cell(r, 1)))
        if year is None:
            # The national years end where the prefectures (not read) begin, with 北海道.
            if text != PREFECTURES[0] or not series:
                msg = f"{name}: unknown row label {text!r}"
                raise ValueError(msg)
            break
        y = int(year.group(1))
        if y in series:
            msg = f"{name}: year {y} is printed twice"
            raise ValueError(msg)
        series[y] = tuple(
            _count(_cell(r, i), f"{name}: {y} {col}") for col, i in _COUNTS[: len(_CHECKED)]
        )
    _check_years(list(series), edition, name)
    return label, series


def _modus_sum(
    series: Mapping[str, _ModusSeries], codes: Sequence[str], year: int, what: str
) -> tuple[int, ...]:
    out = []
    for k, col in enumerate(_CHECKED):
        values = [series[c][year][k] for c in codes]
        if any(v is None for v in values):
            msg = f"{what}: {year} {col} has no figure (欠損記号) but is needed for a check"
            raise ValueError(msg)
        out.append(sum(v for v in values if v is not None))
    return tuple(out)


def _check_modus_hierarchy(series: Mapping[str, _ModusSeries], table: ModusTable) -> None:
    """Every 内訳 has its 小計 sheet (表 5) and is numbered 1..n; 小計 = 内訳の和 for every year."""
    children: dict[str, list[tuple[int, str]]] = {}
    for code in series:
        m = table.detail.match(code)
        if m:
            children.setdefault(m.group(1), []).append((int(m.group(2)), code))
    subtotals = {c for c in series if table.subtotal is not None and table.subtotal.match(c)}
    parents = subtotals if table.subtotal is not None else {table.total_code}
    numbered = all(
        sorted(n for n, _ in kids) == list(range(1, len(kids) + 1)) for kids in children.values()
    )
    if set(children) != parents or not numbered:
        msg = (
            f"表の階層 (hierarchy) is incomplete: 小計 {sorted(parents)}, "
            f"内訳 {sorted(c for kids in children.values() for _, c in kids)}"
        )
        raise ValueError(msg)
    for parent in sorted(subtotals):
        codes = [c for _, c in sorted(children[parent])]
        for year in series[parent]:
            whole = _modus_sum(series, [parent], year, parent)
            parts = _modus_sum(series, codes, year, parent)
            if whole != parts:
                msg = f"{parent}: {year} 内訳の和 {parts} != 小計 {whole}"
                raise ValueError(msg)


def parse_modus(sheets: Mapping[str, Rows], edition: str, key: str) -> list[dict[str, object]]:
    """表 5（key = theft_modus）／表 6（fraud_modus）の全シート → 1 行 = 年 × 手口（全国）。

    シートは表 3 と同じ様式で、都道府県の行は読まない。level は表の階層そのまま: 小計のシート
    （C-a 侵入盗 …）が ``subtotal``、内訳（C-a-(1) 空き巣 …、表 6 は全部）が ``detail``。
    検算: 表題、見出し、シートの手口名がシート名で始まる、年が年版の年まで連続、階層が揃う（内訳の
    番号が 1 から続く）、小計 = 内訳の和（各年、認知件数・検挙件数・検挙人員）。欠損記号は NULL に
    するが、検算に要るセルが NULL なら止まる（0 とは読まない）。表 3 との照合は
    ``check_modus_against_offenses``。
    """
    e = EDITIONS[edition]
    table = MODUS_TABLES[key]
    number = table_no(edition, key)
    labels: dict[str, str] = {}
    series: dict[str, _ModusSeries] = {}
    for raw_name_, rows in sheets.items():
        if not rows:
            continue  # H30 has an empty trailing "Sheet1"
        name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw_name_))
        is_subtotal = table.subtotal is not None and table.subtotal.match(name)
        if not is_subtotal and not table.detail.match(name):
            msg = f"{raw_name_}: unexpected sheet in 表 {number}"
            raise ValueError(msg)
        if name in series:
            msg = f"{name}: duplicate sheet after normalising the name"
            raise ValueError(msg)
        labels[name], series[name] = _parse_modus_sheet(name, rows, e, table, number)
    _check_modus_hierarchy(series, table)
    out: list[dict[str, object]] = []
    for name, by_year in series.items():
        level = MODUS_DETAIL if table.detail.match(name) else MODUS_SUBTOTAL
        for year, values in by_year.items():
            row: dict[str, object] = {
                "iso3": "JPN",
                "year": year,
                "modus_code": name,
                "modus_label": labels[name],
                "level": level,
            }
            row |= dict(zip(_CHECKED, values, strict=True))
            out.append(row | {"edition": e.code, "table_no": number, "source": SOURCE})
    return out


def check_modus_against_offenses(
    modus: Sequence[Mapping[str, object]], offenses: Sequence[Mapping[str, object]], key: str
) -> None:
    """表 5・6 の全体 = 同じ年版の表 3 の C 窃盗犯／D-a 詐欺（全国、全年、3 指標）。

    全体は表 5 では小計 3 つの和、表 6 では内訳の和。表 3 のシートの罪名も照合する。
    """
    table = MODUS_TABLES[key]
    top = MODUS_DETAIL if table.subtotal is None else MODUS_SUBTOTAL
    summed: dict[tuple[str, int], list[int]] = {}
    for r in modus:
        if r["level"] != top:
            continue
        cell = summed.setdefault((str(r["edition"]), int(str(r["year"]))), [0] * len(_CHECKED))
        for k, col in enumerate(_CHECKED):
            if r[col] is None:
                msg = f"{key}: {r['modus_code']} {r['year']} {col} has no figure, cannot check"
                raise ValueError(msg)
            cell[k] += int(str(r[col]))
    if not summed:
        msg = f"{key}: no rows to check against 表 3"
        raise ValueError(msg)
    whole: dict[tuple[str, int], Mapping[str, object]] = {}
    for r in offenses:
        if r["crime_code"] == table.total_code and r["unit"] == "national":
            whole[(str(r["edition"]), int(str(r["year"])))] = r
    for (edition, year), values in sorted(summed.items()):
        where = f"{key} {edition} {year}"
        row = whole.get((edition, year))
        if row is None:
            msg = f"{where}: 表 3 has no {table.total_code} row for this edition and year"
            raise ValueError(msg)
        label = unicodedata.normalize("NFKC", _label(row["crime_label"]))
        if label != f"{table.total_code} {table.total_label}":
            msg = f"{where}: 表 3 {table.total_code} should be {table.total_label}, is {label!r}"
            raise ValueError(msg)
        for k, col in enumerate(_CHECKED):
            if row[col] != values[k]:
                msg = f"{where} {col}: 手口の和 {values[k]} != 表 3 {table.total_code} {row[col]}"
                raise ValueError(msg)


# ---- mart rows for marts/crime_japan_panel -----------------------------------------------

# 表 3 のシート名 → panel の category。シート名（罪種コード）は細目では年版でずれうるので、
# 年版をまたいで使うのは確認済みのこの 4 つだけ。
CATEGORY_BY_CODE: dict[str, str] = {
    "刑法犯総数": "penal_code",
    "重要犯罪": "juyo",
    "A": "kyoaku",
    "C": "theft",
}
PANEL_METRICS: tuple[str, ...] = ("recognized_cases", "cleared_cases", "arrested_persons")
FOREIGN_METRICS: tuple[str, ...] = ("cleared_cases", "arrested_persons")

_Key = tuple[object, ...]


def _latest(
    rows: Sequence[Mapping[str, object]],
    key_cols: Sequence[str],
    value_cols: Sequence[str],
    what: str,
    by: str,
) -> tuple[dict[_Key, Mapping[str, object]], list[str]]:
    """One row per key, from the newest edition that has it.

    Every older edition is compared with the kept one. Cells (key × column) that differ are
    counted by edition pair, year, *by* column (offence class / group) and value column and
    reported in one note: 訂正情報 or a redefinition shows up as a cluster, not silently.
    """
    by_key: dict[_Key, list[Mapping[str, object]]] = {}
    for r in rows:
        by_key.setdefault(tuple(r[c] for c in key_cols), []).append(r)
    best: dict[_Key, Mapping[str, object]] = {}
    counts: dict[str, dict[str, int]] = {"editions": {}, "year": {}, by: {}, "column": {}}
    total = 0
    for key in sorted(by_key, key=lambda k: tuple(str(x) for x in k)):
        versions = sorted(by_key[key], key=lambda r: EDITIONS[str(r["edition"])].year)
        kept = versions[-1]
        best[key] = kept
        for old in versions[:-1]:
            for col in value_cols:
                if old[col] == kept[col]:
                    continue
                total += 1
                for group, name in (
                    ("editions", f"{old['edition']}→{kept['edition']}"),
                    ("year", f"year {kept['year']}"),
                    (by, str(kept[by])),
                    ("column", col),
                ):
                    counts[group][name] = counts[group].get(name, 0) + 1
    if not total:
        return best, []
    parts = [", ".join(f"{k}: {n}" for k, n in sorted(c.items())) for c in counts.values()]
    note = f"npa {what}: {total} cells differ between editions (latest edition kept); "
    return best, [note + "; ".join(parts)]


def build_panel_rows(
    offenses: Sequence[Mapping[str, object]], foreign: Sequence[Mapping[str, object]]
) -> tuple[list[dict[str, object]], list[str]]:
    """staged → long panel rows (iso3, year, unit, category, group, metric, value, source).

    - 全体: category = penal_code / juyo / kyoaku / theft と、other_penal = 刑法犯総数 − 重要犯罪
      （設計書の「それ以外の刑法犯」）。group = total。
    - 外国人: category = penal_code / special_law、group = foreign_rainichi / foreign_other。
      表の「総数」（両者の和）は全体の total と紛れるので載せない。
    同じ年が複数年版にあるときは最新年版を採り、旧版と値が違うセルは notes に出す。
    """
    used = [r for r in offenses if r["crime_code"] in CATEGORY_BY_CODE]
    best, notes = _latest(
        used, ("year", "unit", "crime_code"), PANEL_METRICS, "offenses", "crime_code"
    )
    cells: dict[tuple[int, str, str], Mapping[str, object]] = {}
    for (year, unit, code), r in best.items():
        cells[(int(str(year)), str(unit), CATEGORY_BY_CODE[str(code)])] = r
    out: list[dict[str, object]] = []

    def emit(year: int, unit: str, category: str, group: str, metric: str, value: int) -> None:
        out.append(
            {
                "iso3": "JPN",
                "year": year,
                "unit": unit,
                "category": category,
                "group": group,
                "metric": metric,
                "value": value,
                "source": SOURCE,
            }
        )

    for (year, unit, category), r in cells.items():
        for metric in PANEL_METRICS:
            emit(year, unit, category, "total", metric, int(str(r[metric])))
        juyo = cells.get((year, unit, "juyo"))
        if category == "penal_code" and juyo is not None:
            for metric in PANEL_METRICS:
                rest = int(str(r[metric])) - int(str(juyo[metric]))
                emit(year, unit, "other_penal", "total", metric, rest)

    f_used = [r for r in foreign if r["group"] != "total"]
    f_best, f_notes = _latest(
        f_used, ("year", "law_category", "group"), FOREIGN_METRICS, "foreign", "group"
    )
    for (year, law, group), r in f_best.items():
        for metric in FOREIGN_METRICS:
            emit(int(str(year)), "national", str(law), str(group), metric, int(str(r[metric])))

    out.sort(
        key=lambda r: tuple(str(r[k]) for k in ("year", "unit", "category", "group", "metric"))
    )
    return out, notes + f_notes
