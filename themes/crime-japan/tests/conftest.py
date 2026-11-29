"""In-test fixtures for 警察庁 犯罪統計書: sheets shaped like the real files, synthetic values.

The layouts mirror what was seen in the real workbooks (令和 7 年版 xlsx, 平成 30 年版 xls); the
numbers are made up so that every check in ``npa.parse_offenses`` holds (prefectures sum to the
national row, 重要犯罪 = 6 罪種, 凶悪犯 = A-a..A-d, 刑法犯総数 = A..F).
"""

import io
from types import SimpleNamespace

import openpyxl
import pytest

from theme_crime_japan import npa

Rows = list[list[object]]

# sheet name -> (label printed above the header, base value)
LEAVES: dict[str, tuple[str, int]] = {
    "A-a": ("A-a　殺人", 10),
    "A-b": ("A-b　強盗", 20),
    "A-c": ("A-c　放火", 30),
    "A-d": ("A-d 不同意性交等（致死傷を含む）", 40),
    "B": ("B　粗暴犯", 200),
    "C": ("C　窃盗犯", 300),
    "D": ("D　知能犯", 50),
    "E-b-1": ("E-b-1 不同意わいせつ罪（致死傷を含む）", 7),
    "F-28": ("F-28 略取誘拐罪・人身売買", 3),
}
AGGREGATES: dict[str, tuple[str, int]] = {
    "刑法犯総数": ("刑法犯総数（交通業過を除く）", 700),
    "重要犯罪": ("重要犯罪", 110),
    "A": ("A　凶悪犯", 100),
    "E": ("E　風俗犯", 20),
    "F": ("F　その他の刑法犯", 30),
}
SHEET_ORDER = ("刑法犯総数", "重要犯罪", "A", "A-a", "A-b", "A-c", "A-d", "B", "C", "D", "E")
SHEET_ORDER += ("E-b-1", "F", "F-28")

_SPACED = {"北海道": "北 海 道", "東京": "東　　京", "青森": "青    森", "沖縄": "沖　　縄"}


def metrics(base: int, year: int) -> tuple[int, int, int, int, int, int]:
    """(認知, 検挙件数, 検挙人員, うち女, 少年, 少年うち女) — linear in *base* so sums hold."""
    f = year - 2000
    return (
        base * f * 47,
        base * (f - 1) * 47,
        base * (f - 2) * 47,
        base * 47,
        base * 94,
        base * 47,
    )


def offense_sheet(
    name: str, years: tuple[int, ...], *, h30: bool = False, scale: int = 1, note: bool = False
) -> Rows:
    label, base = {**LEAVES, **AGGREGATES}[name]
    base *= scale
    pad: list[object] = [0.0, None, 0.0] if h30 else []
    num = float if h30 else int
    rows: Rows = []
    if h30:
        rows.append([None, "総括－6"])
        rows.append([None, "３  年次別 府県別 罪種別 認知・検挙件数及び検挙人員（つづき）"])
    else:
        rows.append([None, "３  年次別 都道府県別 罪種別 認知・検挙件数及び検挙人員"])
    rows.append([None] * 9)
    rows.append([None, None, label])
    rows.append([None, "年次及び\n都道府県", "認知件数", "検挙件数\n検挙率", None, "検挙人員"])
    rows.append([None, None, None, None, None, "総数", None, "うち）少年"])
    rows.append([None, None, None, None, None, None, "うち）女", None, "うち）女"])
    rows.append([None, None, None, "%"])
    for i, y in enumerate(years):
        m = metrics(base, y)
        era = f"平成{y - 1988}年" if h30 else f"令和{y - 2018}年"
        ylabel = f"{y} {era}" if i == 0 else f"{y}     {y - 1988 if h30 else y - 2018}"
        rows.append([None, ylabel, num(m[0]), m[1] / m[0] * 100, *map(num, m[1:]), *pad])
    rows.append([None] * 9)
    per_pref = [v // 47 for v in metrics(base, years[-1])]
    for pref in npa.PREFECTURES:
        if pref == "青森":
            rows.append([None, "東北管区" if h30 else "東　　北", *region(per_pref, 6, num)])
        rows.append(
            [None, _SPACED.get(pref, pref), num(per_pref[0]), None, *map(num, per_pref[1:])]
        )
        if pref == "北海道":
            rows.append([None, "札　　幌", *region(per_pref, 1, num)])
    if note:
        rows.append([None, "注　令和５年7月12日以前に発生した事件については、強制わいせつに係る"])
        rows.append([None, "数値を計上している。"])
    if h30:
        rows.append([None, "確認用"])
        rows.append([None, "総数", 0.0, None, 0.0, 0.0, 0.0, 0.0, 0.0])
        rows.append([None, "北海道", 0.0, None, 0.0, 0.0, 0.0, 0.0, 0.0])
    return rows


def region(per_pref: list[int], n: int, num: type) -> list[object]:
    return [num(per_pref[0] * n), None, *[num(v * n) for v in per_pref[1:]]]


def offense_sheets(
    years: tuple[int, ...] = (2024, 2025), *, h30: bool = False, scale: int = 1
) -> dict[str, Rows]:
    sheets = {
        n: offense_sheet(n, years, h30=h30, scale=scale, note=(n == "E-b-1")) for n in SHEET_ORDER
    }
    if h30:
        sheets["Sheet1"] = []
    return sheets


def foreign_sheet(
    table_no: int, years: tuple[int, ...] = (2024, 2025), *, h30: bool = False, bump: int = 0
) -> dict[str, Rows]:
    """R07: label in col 0, year '2024年' in col 2, values from col 3.
    H30: one column to the right, 和暦 year ('平成29年' then 30.0), floats, 確認用 columns."""
    off = 1 if h30 else 0
    num = float if h30 else int
    title = f"{table_no}　年次別　外国人による犯罪の検挙件数及び検挙人員"
    head: list[object] = [None] * (9 + off)
    head[off] = "年　    次"
    head[3 + off], head[5 + off], head[7 + off] = "総数", "来日外国人", "その他の外国人"
    sub: list[object] = [None] * (3 + off) + ["検挙件数", "検挙人員"] * 3
    rows: Rows = [[None, "外国人533"]] if h30 else []
    rows += [[None] * off + [title], [None], head, sub, [None]]
    for law, base in (("刑法犯（交通業過を除く）", 1000), ("特別法犯（交通法令違反を除く）", 500)):
        for i, y in enumerate(years):
            r, o = base + y + bump, base // 2 + y
            vals = [2 * (r + o), r + o, 2 * r, r, 2 * o, o]
            if h30:
                ycell: object = f"平成{y - 1988}年" if i == 0 else float(y - 1988)
            else:
                ycell = f"{y}年"
            row: list[object] = [None] * (3 + off)
            row[off] = law if i == 0 else None
            row[2 + off] = ycell
            rows.append([*row, *map(num, vals), *([0.0, 0.0] if h30 else [])])
        rows.append([None])
    rows.append([None] * off + ["注　「来日外国人」とは、我が国にいる外国人のうち、いわゆる定"])
    return {str(table_no): rows}


def xlsx_bytes(sheets: dict[str, Rows]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def fx() -> SimpleNamespace:
    """The builders above, handed to tests (conftest modules are not importable by name)."""
    return SimpleNamespace(
        metrics=metrics,
        offense_sheet=offense_sheet,
        offense_sheets=offense_sheets,
        foreign_sheet=foreign_sheet,
        xlsx_bytes=xlsx_bytes,
    )
