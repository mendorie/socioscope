"""In-test fixtures for 警察庁 犯罪統計書: sheets shaped like the real files, synthetic values.

The layouts mirror what was seen in the real workbooks (令和 7 年版 xlsx, 平成 30 年版 xls); the
numbers are made up so that every check in ``npa.parse_offenses`` holds (prefectures sum to the
national row, 重要犯罪 = 6 罪種, 凶悪犯 = A-a..A-d, 刑法犯総数 = A..F).
"""

import csv
import io
from types import SimpleNamespace

import openpyxl
import pytest

from theme_crime_japan import moj, npa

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
    "D-a": ("D-a　詐欺", 40),  # SHEET_ORDER には無い: 表 6 の照合を試すテストだけが足す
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


def spread(total: int, n: int) -> list[int]:
    """*total* split over *n* cells as evenly as integers allow (the cells sum to *total*)."""
    q, rem = divmod(total, n)
    return [q + (1 if k < rem else 0) for k in range(n)]


AGE_CRIMES: dict[str, tuple[str, ...]] = {"045-1": ("刑法犯総数", "殺人"), "045-2": ("窃盗",)}
_AGE_BASE = {"刑法犯総数": 700, "殺人": 10, "窃盗": 300}


def age_persons(crime: str, year: int) -> tuple[list[int], list[int]]:
    """表 45 の 9 年齢階級の（計, うち女）。計の和は表 3 の同じ罪種の検挙人員（metrics()[2]）。"""
    total = spread(metrics(_AGE_BASE[crime], year)[2], 9)
    return total, [v // 4 for v in total]


def age_sheet(name: str, years: tuple[int, ...] = (2024, 2025)) -> Rows:
    """令和 7 年版 表 45 の 1 シート（1 ブロック = 罪種 × 年、列 = 総数・20 歳未満・20 歳以上）。"""
    title = "年齢・性別検挙人員" + ("" if name == "045-1" else "(つづき)")
    young = ["計", "１４歳・１５歳", "１６歳・１７歳", "１８歳・１９歳"]
    adult = ["計", "２０歳～２４歳", "２５歳～２９歳", "３０歳～３９歳", "４０歳～４９歳"]
    adult += ["５０歳～５９歳", "６０歳以上"]
    rows: Rows = [[None] * 4 + ["45　年次別犯行時の"] + [None] * 11 + [title], []]
    top: list[object] = ["罪種・年次", None, None, "総数", None, "２０歳未満", *[None] * 7]
    rows.append([*top, "２０歳以上", None, "２０歳以上", *[None] * 11, "罪種・年次"])
    rows.append([None] * 5 + [c for label in young + adult for c in (label, None)])
    rows.append([None, None, None, "総数", " うち）", *["計", " うち）"] * 11])
    rows.append([None, None, None, *[None, "女"] * 12])
    for crime in AGE_CRIMES[name]:
        for i, y in enumerate(years):
            t, f = age_persons(crime, y)
            cells = [sum(t), sum(f), sum(t[:3]), sum(f[:3])]
            cells += [c for k in range(3) for c in (t[k], f[k])]
            cells += [sum(t[3:]), sum(f[3:])]
            cells += [c for k in range(3, 9) for c in (t[k], f[k])]
            label = crime if i == 0 else None
            rows.append([label, None, f"{y}年", *cells, f"{y}年", None, label])
        rows.append([None] * 30)
    rows.append([None, None, "　"])
    return rows


def age_sheets(years: tuple[int, ...] = (2024, 2025)) -> dict[str, Rows]:
    return {name: age_sheet(name, years) for name in AGE_CRIMES}


# 表 5（窃盗 手口別）・表 6（詐欺 手口別）: sheet name -> (label printed above the header, base).
# 小計 = 内訳の和、小計の和 = 表 3 の C 窃盗犯（300）／内訳の和 = 表 3 の D-a 詐欺（40）。
MODUS: dict[str, dict[str, tuple[str, int]]] = {
    "theft_modus": {
        "C-a": ("C-a 侵入盗", 100),
        "C-a-(1)": ("C-a-(1) 空き巣", 60),
        "C-a-(2)": ("C-a-(2) 侵入盗その他", 40),
        "C-b": ("C-b 乗り物盗", 50),
        "C-b-(1)": ("C-b-(1) 自動車盗", 50),
        "C-c": ("C-c 非侵入盗", 150),
        "C-c-(1)": ("C-c-(1) 職権盗", 100),
        "C-c-(2)": ("C-c-(2) 非侵入盗その他", 50),
    },
    "fraud_modus": {
        "D-a-(1)": ("D-a-(1) 売付", 10),
        "D-a-(2)": ("D-a-(2) 詐欺その他", 30),
    },
}
_MODUS_TITLE = {"theft_modus": ("５", "窃盗"), "fraud_modus": ("６", "詐欺")}


def modus_sheet(
    key: str, name: str, years: tuple[int, ...] = (2024, 2025), *, h30: bool = False
) -> Rows:
    """表 5・6 の 1 シート。様式は表 3 と同じ（全国の年次＋当年の都道府県）。都道府県の行は読まない
    ので北海道と方面の 2 行に縮約。令和 7 年版の表 6 だけ先頭の「総括」行が無く、見出しの
    「検挙人員」に字間が入る。一部のシートには右端に「確認用」の列がある（C-a）。"""
    label, base = MODUS[key][name]
    number, crime = _MODUS_TITLE[key]
    num = float if h30 else int
    first = name == next(iter(MODUS[key]))
    wide = "年次別　府県別" if h30 else "年次別　都道府県別 "
    title = f"{number}　{wide} {crime}　手口別　認知・検挙件数及び検挙人員"
    title += "" if first else (" （つづき）" if key == "theft_modus" else "（つづき）")
    check: list[object] = [None, 0, 0] if name == "C-a" else []
    rows: Rows = [] if key == "fraud_modus" and not h30 else [[None, "総括118"]]
    rows.append([None, title])
    rows.append([None] * 9)
    rows.append([None, None, label])
    persons = "検 　挙 　人 　員" if key == "fraud_modus" and not h30 else "検挙人員"
    rows.append([None, "年次及び\n都道府県", "認知件数", "検挙件数\n検挙率", None, persons])
    confirm: list[object] = [None, None, "確認用"] if name == "C-a" else []
    rows.append([None, None, None, None, None, "総数", None, "うち）少年", *confirm])
    rows.append([None, None, None, None, None, None, "うち）女", None, "うち）女"])
    rows.append([None, None, None, "%", *([None] * 6 + ["認知", "検挙"] if name == "C-a" else [])])
    for i, y in enumerate(years):
        m = metrics(base, y)
        if h30:
            era = f"{y - 1988}"
            ylabel = f"{y}  平成{era}年" if i == 0 else f"{y}      {era}"
            ylabel += "年" if i == len(years) - 1 and i > 0 else ""
        else:
            ylabel = f"{y}　令和{y - 2018}年" if i == 0 else f"{y}  　　{y - 2018}"
        rows.append([None, ylabel, num(m[0]), m[1] / m[0] * 100, *map(num, m[1:]), *check])
    rows.append([None] * 9)
    per_pref = [v // 47 for v in metrics(base, years[-1])]
    for pref in ("北 海 道", "札　　幌"):
        rows.append([None, pref, num(per_pref[0]), None, *map(num, per_pref[1:]), *check])
    return rows


def modus_sheets(
    key: str, years: tuple[int, ...] = (2024, 2025), *, h30: bool = False
) -> dict[str, Rows]:
    sheets = {name: modus_sheet(key, name, years, h30=h30) for name in MODUS[key]}
    if h30:
        sheets["Sheet1"] = []
    return sheets


def offense_sheets_with_fraud(
    years: tuple[int, ...] = (2024, 2025), *, h30: bool = False
) -> dict[str, Rows]:
    """表 3 に D-a 詐欺のシートを足したもの（表 6 の照合先）。"""
    sheets = offense_sheets(years, h30=h30)
    return {**sheets, "D-a": offense_sheet("D-a", years, h30=h30)}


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
        age_persons=age_persons,
        age_sheet=age_sheet,
        age_sheets=age_sheets,
        MODUS=MODUS,
        modus_sheet=modus_sheet,
        modus_sheets=modus_sheets,
        offense_sheets_with_fraud=offense_sheets_with_fraud,
        xlsx_bytes=xlsx_bytes,
    )


# ---- 法務省 犯罪白書 資料 1-1・1-2（実ファイルの様式、値は合成）--------------------------------


NOTE_U14 = "　  ２　昭和30年以前は、14歳未満の少年による触法行為を含む。"
NOTE_GYOKA = "　　３　昭和40年以前の「刑法犯」は、業務上（重）過失致死傷を含まない。"
NOTE_KOZEN = (
    "　　３　「公然わいせつ」は、昭和40年以前については「不同意わいせつ」に、41年及び42年に"
    "ついては「わいせつ物頒布等」に、それぞれ計上されている。"
)


def moj_base(year: int, k: int) -> int:
    """刑法犯 の値（k = 0 認知件数, 1 検挙件数, 2 検挙人員）。検挙人員は男女の和にしてある。"""
    return (10_000 + year, 5_000 + year, 400 + year % 7)[k]


def moj_totals_sheet(years: range, label: str, notes: tuple[str, ...]) -> Rows:
    rows: Rows = [[], [None, "資料１－１　刑法犯 認知件数・発生率・検挙件数・検挙率・検挙人員"]]
    rows += [[], [None, *[None] * 17, f"（{years[0]}年～{years[-1]}年）"], [None, label]]
    rows.append([None, *moj.TOTALS_HEADER])
    for y in years:
        rec, clr, arr = moj_base(y, 0), moj_base(y, 1), moj_base(y, 2)
        female = 100 + y % 7
        rows.append(
            [None, "昭和◯年", f"{y}年", rec + 50, rec, 1.5, 1.4, clr + 40, clr, 60.1, 50.2]
            + [arr + 30, arr, arr - female, 500.5, female, 100.5, 20.5, 80_000.5 + y]
        )
    rows.append([None, "注  １  警察庁の統計及び総務省統計局の人口資料による。"])
    rows += [[None, n] for n in notes]
    return rows


def moj_totals_sheets() -> dict[str, Rows]:
    return {
        "資料1-1①": moj_totals_sheet(range(1954, 1968), "①　昭和", (NOTE_U14, NOTE_GYOKA)),
        "資料1-1②": moj_totals_sheet(range(1968, 1997), "②　平成", ()),
        "資料1-1③ ": moj_totals_sheet(range(1997, 1999), "③　令和", ()),
    }


MOJ_CRIMES = ("殺人", "強盗", "強盗_強盗致死", "窃盗", "不同意性交等", "不同意わいせつ", "放火")
MOJ_CRIMES += ("略取誘拐・人身売買",)


def moj_offense_value(year: int, k: int, crime: str) -> object:
    if crime == "刑法犯":
        return moj_base(year, k)
    if crime == "強盗_強盗致死" and year < 1956:
        return "…"
    return 10 * (MOJ_CRIMES.index(crime) + 1) + k + year % 5


def moj_offense_sheet(k: int, years: range = range(1954, 1999), *, ref: bool = False) -> Rows:
    label = ("①　認知件数", "②　検挙件数", "③　検挙人員")[k]
    head = ("総数（参考値）",) if ref else ("刑法犯", *MOJ_CRIMES)
    rows: Rows = [[], [None, "資料１－２  刑法犯 認知件数・検挙件数・検挙人員（罪名別）"], []]
    rows += [[None, f"（{years[0]}年～{years[-1]}年）"], [None, label]]
    rows.append([None, "年次（和暦）", "年次（西暦）", *head])
    for y in years:
        values = [99] if ref else [moj_offense_value(y, k, c) for c in head]
        rows.append([None, "昭和◯年", f"{y}年", *values])
    rows.append([None, "注  １  警察庁の統計による。"])
    rows.append([None, NOTE_U14])
    if not ref:
        rows.append([None, NOTE_KOZEN])
    return rows


def moj_offense_sheets() -> dict[str, Rows]:
    out: dict[str, Rows] = {}
    for k, n in enumerate("①②③"):
        out[f"資料1-2{n}"] = moj_offense_sheet(k)
        out[f"資料1-2{n}（参考値）"] = moj_offense_sheet(k, ref=True)
    return out


@pytest.fixture
def mfx() -> SimpleNamespace:
    """Builders for 犯罪白書 資料 1-1・1-2."""
    return SimpleNamespace(
        NOTE_U14=NOTE_U14,
        NOTE_GYOKA=NOTE_GYOKA,
        NOTE_KOZEN=NOTE_KOZEN,
        CRIMES=MOJ_CRIMES,
        base=moj_base,
        totals_sheet=moj_totals_sheet,
        totals_sheets=moj_totals_sheets,
        offense_value=moj_offense_value,
        offense_sheet=moj_offense_sheet,
        offense_sheets=moj_offense_sheets,
    )


# ---- e-Stat 人口推計（実ファイルの様式、値は合成）-------------------------------------------

JINSUI_NOTE_OKINAWA = "*　昭和20年～46年は沖縄県を含まない。"


def jinsui_pop(year: int, group: str = "total", sex: str = "both") -> int:
    both = 100_000 + 10 * year - (1_000 if group == "japanese" else 0)
    return {"both": both, "male": both // 2, "female": both - both // 2}[sex]


def pref_full(name: str) -> str:
    """「青森」→「青森県」（表に印字される都道府県名）。"""
    return name + {"北海道": "", "東京": "都", "京都": "府", "大阪": "府"}.get(name, "県")


PREF_FULL: tuple[str, ...] = tuple(pref_full(name) for name in npa.PREFECTURES)


def jinsui_pref_pops(year: int, group: str = "total", sex: str = "both") -> list[int]:
    """47 都道府県の人口（千人）。和は jinsui_pop(year, group, sex) にちょうど等しい。"""
    return spread(jinsui_pop(year, group, sex), 47)


def jinsui_t1_sheet(
    years: range, *, era: bool = True, japanese_from: int = 0, okinawa: bool = False
) -> Rows:
    """長期時系列 第 1 表。era=True は和暦の列つき（年は 2 列目）、False は年が 1 列目。"""
    lead: list[object] = [None, None, None] if era else [None, None]
    rows: Rows = [["第１表   男女別人口 (各年10月1日現在) - 総人口,日本人人口"], [], ["Table 1."]]
    rows += [[], ["(単位　千人)"], []]
    rows.append([*lead, "総　人　口        Total population", None, None, "日本人人口       Japan"])
    rows.append(["　年　　次　　", *lead[1:], "男女計", "男", "女", "男女計", "男", "女"])
    rows.append(
        ["Year ", *lead[1:], "Both sexes", "Male", "Female", "Both sexes", "Male", "Female"]
    )
    rows.append([])
    for y in years:
        head: list[object] = ["　　◯年", y, "1)" if y % 5 == 0 else None] if era else [y, None]
        total = [jinsui_pop(y, "total", s) for s in ("both", "male", "female")]
        if y < japanese_from:
            japanese: list[object] = ["          －"] * 3
        else:
            japanese = [jinsui_pop(y, "japanese", s) for s in ("both", "male", "female")]
        rows.append([*head, *total, *japanese])
    rows += [[], [], ["*　補間補正人口である。"]]
    if okinawa:
        rows.append([JINSUI_NOTE_OKINAWA])
    rows.append(["注  1） 国勢調査による人口"])
    return rows


def jinsui_t5_sheet(years: range) -> Rows:
    """各年版 第 5 表（都道府県、男女別人口）。全国と 47 都道府県 × 人口区分 × 性別。"""
    rows: Rows = [
        [],
        [],
        [],
        [None] * 7 + ["統計名：", "人口推計"],
        [None] * 7 + ["統計表番号：", "第５表"],
    ]
    rows.append([None] * 7 + ["表題：", "都道府県 、男女別人口（各年10月１日現在）"])
    head = ["人口区分", "性別", "都道府県コード", "地域", "区分", "単位"]
    rows.append([None] * 7 + head + [f"{y}年" for y in years])
    for jp, group in (("総人口", "total"), ("日本人人口", "japanese")):
        for sex_jp, sex in (("男女計", "both"), ("男", "male"), ("女", "female")):
            by_year = [[jinsui_pop(y, group, sex), *jinsui_pref_pops(y, group, sex)] for y in years]
            for n, area in enumerate(["全国", *(f"{name}　　　　" for name in PREF_FULL)]):
                rows.append(
                    ["00500", " ", "01 ", "01", None, None, None, jp, sex_jp, f"{n:02d}000", area]
                    + ["人口", "千人", *(values[n] for values in by_year)]
                )
    rows.append([None] * 7 + ["注）2020年10月1日現在は総務省統計局「国勢調査」"])
    return rows


def jinsui_age_pop(year: int, age: int, sex: str) -> int:
    """年齢（0〜99、100 = 100 歳以上）× 性別の総人口。年齢の和は jinsui_pop(year, "total", sex)。"""
    if sex == "both":
        return jinsui_age_pop(year, age, "male") + jinsui_age_pop(year, age, "female")
    return spread(jinsui_pop(year, "total", sex), 101)[age]


def _age_triple(year: int, age: int) -> list[object]:
    return [jinsui_age_pop(year, age, s) for s in ("both", "male", "female")]


def jinsui_age_sheet(year: int) -> Rows:
    """各年版 第 1 表（年齢各歳、男女別人口）。50 歳の前に改ページ（見出しの繰り返し）が入る。"""
    pad: list[object] = [None] * 9
    lead: list[object] = ["00100", " ", " ", "01", None, None, None]
    title = "第１表   年  齢  （各  歳）、男  女  別  人  口"
    groups = [
        *pad,
        "        総  人  口   Total population",
        None,
        None,
        "    日 本 人 人 口   Japanese population",
        None,
        None,
        "    外 国 人 人 口   Foreign population",
    ]
    rows: Rows = [[], [], []]
    rows.append([None] * 14 + [title, f"－総人口、日本人人口、外国人人口（{year}年10月１日現在）"])
    rows += [[], [], [], [None] * 7 + ["（単位  千人）"], [], []]
    rows.append(groups)
    rows += [[], [None] * 7 + ["年      齢"]]
    rows.append([*pad, *["男 女 計", "男", "女"] * 3])
    rows += [[], [], [], []]
    t = [jinsui_pop(year, "total", s) for s in ("both", "male", "female")]
    j = [jinsui_pop(year, "japanese", s) for s in ("both", "male", "female")]
    f = [a - b for a, b in zip(t, j, strict=True)]
    rows.append([*lead, "総     数", "Total", *t, *j, *f])
    for age in range(101):
        if age == 50:
            rows += [[], [None] * 7 + ["  注)  国勢調査（不詳補完値）をあん分した人口"], []]
            rows.append(
                [None] * 14
                + [title, f"－総人口、日本人人口、外国人人口（{year}年10月１日現在）（続き）"]
            )
            rows += [[None] * 7 + ["（単位  千人）"], groups, [None] * 7 + ["年      齢"]]
            rows.append([*pad, *["男 女 計", "男", "女"] * 3])
            rows.append([])
        if age in (0, 50):
            label: list[object] = [f"   {age:2d}  歳", "years old"]
        elif age == 100:
            label = ["  100 歳以上", "and over"]
        else:
            label = [f"   {age:2d}", None]
        rows.append([*lead, *label, *_age_triple(year, age), *[9] * 6])
    rows += [[], [None] * 7 + ["  注)  国勢調査（不詳補完値）をあん分した人口"]]
    return rows


JINSUI_T4_SHEET = "総人口（2015年～2020年）"


def jinsui_t4_sheet(years: range = range(2015, 2021)) -> Rows:
    """長期時系列 第 4 表（年齢各歳、男女別人口）の総人口のシート。1 年 = 3 列。"""
    n = 3 * len(years)
    rows: Rows = [
        [
            "第４表   年  齢（各  歳）、男  女  別  人  口（各年10月1日現在）"
            f"－総人口、日本人人口（{years[0]}年～{years[-1]}年）"
        ],
        [],
        ["Table 4.   Population by Age (Single Year) and Sex"],
        ["(単位　千人)"],
        [],
        [None] * 5 + ["　　　総  人  口", *[None] * 7, "               Total population"],
    ]
    labels: list[object] = []
    for y in years:
        spaced = " ".join(str(y))
        mark = "  1)" if y == years[0] else "  2)" if y == years[-1] else ""
        labels += [f"    {spaced} 年{mark}" if mark else f"{spaced} 年", None, None]
    rows.append([None, None, *labels])
    rows.append(["年      齢"])
    rows.append([None, None, *["男 女 計", "男", "女"] * len(years)])
    rows.append([])
    rows.append(["Age", None, *["Both sexes", "Male", "Female"] * len(years)])
    rows.append([None] * (2 + n))
    totals = [jinsui_pop(y, "total", s) for y in years for s in ("both", "male", "female")]
    rows.append(["総     数", "Total", *totals])
    for age in range(101):
        if age == 0:
            label: list[object] = ["  0 歳", "years old"]
        elif age == 100:
            label = [" 100 歳以上", "and over"]
        else:
            label = [f" {age:2d}", None]
        rows.append([*label, *[c for y in years for c in _age_triple(y, age)]])
    rows += [[], ["*　補間補正人口である。"], ["注  1） 国勢調査による人口"]]
    return rows


def jinsui_db_sheet(year: int) -> Rows:
    """各年版 第 1 表の DB 形式（2021–2024 年）: 時点・年齢・総人口 3 列・人口性比・日本人人口…。"""
    lead: list[object] = ["00100", " ", " ", "01", None, None, None]
    rows: Rows = [[None] * 10 + list(range(1, 9)), [], []]
    rows.append([None] * 7 + ["統計名：", "人口推計"])
    rows.append([None] * 7 + ["統計表番号：", "第１表"])
    rows.append([None] * 7 + ["表題：", "年齢 (各歳) 、男女別人口及び人口性比"])
    rows.append([None] * 10 + ["総人口"] * 4 + ["日本人人口"] * 4)
    rows.append([None] * 10 + ["男女計", "男", "女", "人口性比"] * 2)
    rows.append([None] * 7 + ["時間軸コード", "時点", "年齢", *["千人", "千人", "千人", None] * 2])
    when = [year * 1_000_000 + 1010, f"{year}年10月1日現在"]
    total = [jinsui_pop(year, "total", s) for s in ("both", "male", "female")]
    rows.append([*lead, *when, "総数", *total, 94.6, 8, 8, 8, 94.6])
    for age in range(101):
        label = "100歳以上" if age == 100 else f"{age}歳"
        rows.append([*lead, *when, label, *_age_triple(year, age), 104.8, 8, 8, 8, 104.7])
    rows.append([None] * 7 + [" 注)  人口性比は女性100人に対する男性の数"])
    return rows


def jinsui_age_books() -> dict[str, dict[str, Rows]]:
    """key -> sheets, for the six files in ``jinsui.AGE_FILES`` (2016–2025 年)."""
    out: dict[str, dict[str, Rows]] = {
        "t4_2000_2020": {
            "総人口（2000年～2015年）": [["第４表（2000年～2015年）"], ["年      齢"]],
            "日本人人口（2000年～2015年）": [["第４表（2000年～2015年）"]],
            JINSUI_T4_SHEET: jinsui_t4_sheet(),
            "日本人人口（2015年～2020年）": [["第４表（2015年～2020年）"]],
        }
    }
    for year in range(2021, 2025):
        out[f"age_{year}"] = {"第１表": jinsui_db_sheet(year)}
    out["t1_2025"] = {"第１表": jinsui_age_sheet(2025)}
    return out


def jinsui_books() -> dict[str, dict[str, Rows]]:
    """key -> sheets, for the four files in ``jinsui.FILES`` (1946–2025 年)."""
    return {
        "t1_1920_2000": {
            "第1表": jinsui_t1_sheet(range(1946, 2001), japanese_from=1950, okinawa=True)
        },
        "t1_2000_2020": {
            "2000年～2015年": jinsui_t1_sheet(range(2000, 2016)),
            "2015年～2020年": jinsui_t1_sheet(range(2015, 2021), era=False),
        },
        "t5_2020_2024": {"第５表": jinsui_t5_sheet(range(2020, 2025))},
        "t1_2025": {"第１表": jinsui_age_sheet(2025)},
    }


@pytest.fixture
def jfx() -> SimpleNamespace:
    """Builders for e-Stat 人口推計."""
    return SimpleNamespace(
        NOTE_OKINAWA=JINSUI_NOTE_OKINAWA,
        pop=jinsui_pop,
        t1_sheet=jinsui_t1_sheet,
        t5_sheet=jinsui_t5_sheet,
        age_sheet=jinsui_age_sheet,
        books=jinsui_books,
        age_pop=jinsui_age_pop,
        T4_SHEET=JINSUI_T4_SHEET,
        t4_sheet=jinsui_t4_sheet,
        db_sheet=jinsui_db_sheet,
        age_books=jinsui_age_books,
        pref_books=jinsui_pref_books,
    )


# ---- e-Stat 在留外国人統計 第 1 表（実ファイルの様式、値は合成）-----------------------------

ZAIRYU_REGIONS_WIDE = ("アジア", "ヨーロッパ", "アフリカ", "北米", "南米", "オセアニア", "無国籍")
ZAIRYU_REGIONS_LONG = ("アジア", "ヨーロッパ", "アフリカ", "北アメリカ", "南アメリカ", "オセアニア")
ZAIRYU_REGIONS_LONG += ("無国籍",)


def zairyu_total(year: int) -> int:
    return 7 * (1_000 + year)  # 7 地域に (1000 + year) ずつ


def zairyu_wide_sheet(year: int, *, blank_col: bool) -> dict[str, Rows]:
    """2012–2021 年末の様式。blank_col=True は 2012–2018（国名が 2 列目、総数が 3 列目）。"""
    pad: list[object] = [None] if blank_col else []
    each = 1_000 + year
    rows: Rows = [[], ["第１表　国籍・地域別　在留資格（在留目的）別　在留外国人"], []]
    rows.append(["国籍・地域", *pad, "総　　　数", "教　　　授", "芸　　　術"])
    rows += [[], []]
    rows.append(["総　　数", *pad, 7 * each, 70, 7])
    for region in ZAIRYU_REGIONS_WIDE:
        rows.append([f"{region[0]}  {region[1:]}", *pad, each, 10, 1])
        if region != "無国籍":
            country: list[object] = [None, "某国"] if blank_col else ["某国"]
            rows.append([*country, each, 10, 1])
    return {f"{year % 100:02d}-12-01-1": rows}


def zairyu_long_sheet(
    year: int, *, purpose_col: bool = False, period: str | None = None, mislabel: str | None = None
) -> dict[str, Rows]:
    """2022 年末以降の様式（1 行 = 州 × 国籍 × 在留資格）。purpose_col=True は 2022 年末の 6 列。

    mislabel: その州の小計行の「国籍・地域」が「総数」でなく州名になっている（2023 年末の
    オセアニア）。
    """
    each = 1_000 + year
    when = period or f"令和{year - 2018}年12月末"
    extra: list[object] = ["計"] if purpose_col else []
    head = ["時点", "州", "国籍・地域", "在留資格"] + (["在留目的"] if purpose_col else [])
    rows: Rows = [["統計名：", "在留外国人統計"], ["統計表番号：", "第1表"]]
    rows.append(["表題：", "国籍・地域別　在留資格別　在留外国人"])
    rows.append([*head, "在留外国人数"])
    rows.append([when, "総数", "総数", "総数", *extra, 7 * each])
    rows.append([when, "総数", "総数", "教授", *extra, 70])
    for region in ZAIRYU_REGIONS_LONG:
        nationality = region if region == mislabel else "総数"
        rows.append([when, region, nationality, "総数", *extra, each])
        rows.append([when, region, nationality, "教授", *extra, 10])
        if region != "無国籍":
            rows.append([when, region, "某国", "総数", *extra, each])
            if purpose_col:
                rows.append([when, region, "某国", "特定活動", "ワーキング・ホリデー", 3])
    return {f"{year % 100:02d}-12-01m": rows}


def zairyu_books() -> dict[int, dict[str, Rows]]:
    """年 -> sheets。``zairyu.FILES`` の 14 年分を、実際の様式の切り替わりに合わせて作る。"""
    out: dict[int, dict[str, Rows]] = {}
    for year in range(2012, 2026):
        if year <= 2018:
            out[year] = zairyu_wide_sheet(year, blank_col=True)
        elif year <= 2021:
            out[year] = zairyu_wide_sheet(year, blank_col=False)
        elif year == 2022:
            out[year] = zairyu_long_sheet(year, purpose_col=True, period="2022年12月末")
        else:
            out[year] = zairyu_long_sheet(year, mislabel="オセアニア" if year == 2023 else None)
    return out


_FULLWIDTH = str.maketrans("0123456789", "０１２３４５６７８９")
ZAIRYU_OTHER = 3  # 性別「その他」の総数（long 様式のみ）
ZAIRYU_BANDS = [(lo, lo + 4) for lo in range(0, 80, 5)]


def zairyu_age_counts(year: int, n: int, *, other: bool) -> dict[str, list[int]]:
    """性別 → n 個の年齢区分の人数。全部の和は zairyu_total(year)（第 1 表の総数）。"""
    rest = zairyu_total(year) - (ZAIRYU_OTHER if other else 0)
    out = {"male": spread(rest // 2, n), "female": spread(rest - rest // 2, n)}
    if other:
        out["other"] = spread(ZAIRYU_OTHER, n)
    return out


def zairyu_age_wide_sheet(
    year: int, *, blank_col: bool, unknown: bool = False, head_label: bool = True
) -> dict[str, Rows]:
    """2016–2021 年末の第 2 表（1 行 = 国籍・地域、列 = 総数 3 列＋各歳の男・女）。

    blank_col=True は 2018 年末まで（国名が 2 列目）。unknown=True は「不詳」の列（2016・2017）。
    head_label=False は見出しの「国籍・地域」が無い年（2019・2020）。
    """
    pad: list[object] = [None] if blank_col else []
    n = 81 + (1 if unknown else 0)
    counts = zairyu_age_counts(year, n, other=False)
    labels = [f"{a}歳".translate(_FULLWIDTH) for a in range(80)] + ["８０歳以上"]
    labels += ["不詳"] if unknown else []

    def line(first: list[object], div: int) -> list[object]:
        m, f = ([v // div for v in counts[s]] for s in ("male", "female"))
        cells = [c for k in range(n) for c in (m[k], f[k])]
        return [*first, sum(m) + sum(f), sum(m), sum(f), *cells]

    title = "第２表　国籍・地域別　年齢・男女別　在留外国人"
    rows: Rows = [[], [*pad, title], []]
    head: list[object] = ["国籍・地域" if head_label else None, *pad, "総　　　数", None, None]
    rows.append(head + [c for label in labels for c in (label, None)])
    rows.append([None, *pad, None, "男", "女", *["男", "女"] * n])
    rows.append(line(["総数", *pad], 1))
    rows.append(line(["アジア", *pad], 2))
    rows.append(line([None, "某国"] if blank_col else ["某国"], 3))
    rows.append([])
    return {f"{year % 100:02d}-12-02-1": rows}


def zairyu_age_long_sheet(
    year: int,
    *,
    fullwidth: bool = True,
    value_head: str = "在留外国人数",
    period: str | None = None,
    table: int = 3,
) -> dict[str, Rows]:
    """2022 年末以降（1 行 = 州 × 国籍・地域 × 年齢 5 歳階級 × 性別）。

    fullwidth=True は 2023 年末以降の表記（「０～４歳」「５～９歳」だけ全角、表題の「５」も全角）。
    """
    when = period or f"令和{year - 2018}年12月末"
    counts = zairyu_age_counts(year, 17, other=True)
    labels = [f"{lo}～{hi}歳" for lo, hi in ZAIRYU_BANDS] + ["80歳以上"]
    if fullwidth:
        labels[:2] = [label.translate(_FULLWIDTH) for label in labels[:2]]
    five = "５" if fullwidth else "5"
    rows: Rows = [["統計名：", "在留外国人統計"], ["統計表番号：", f"第{table}表"]]
    rows.append(["表題：", f"国籍・地域別　年齢（{five}歳階級）・性別　在留外国人"])
    rows.append(["時点", "州", "国籍・地域", "年齢", "性別", value_head])
    sexes = (("男", "male"), ("女", "female"), ("その他", "other"))
    for region, nationality, div in (
        ("総数", "総数", 1),
        ("アジア", "総数", 2),
        ("アジア", "某国", 3),
    ):
        by_sex = {jp: [v // div for v in counts[sex]] for jp, sex in sexes}
        for k, label in enumerate(["総数", *labels]):
            cells = {jp: sum(v) if k == 0 else v[k - 1] for jp, v in by_sex.items()}
            for jp in ("計", "男", "女", "その他"):
                value = sum(cells.values()) if jp == "計" else cells[jp]
                rows.append([when, region, nationality, label, jp, value])
    return {f"{year % 100:02d}-12-{table:02d}m": rows}


def zairyu_age_books() -> dict[int, dict[str, Rows]]:
    """年 -> sheets。``zairyu.AGE_FILES`` の 10 年分を、実際の様式の切り替わりに合わせて作る。"""
    out: dict[int, dict[str, Rows]] = {}
    for year in range(2016, 2026):
        if year <= 2018:
            out[year] = zairyu_age_wide_sheet(year, blank_col=True, unknown=year <= 2017)
        elif year <= 2021:
            out[year] = zairyu_age_wide_sheet(year, blank_col=False, head_label=year == 2021)
        elif year <= 2023:
            out[year] = zairyu_age_long_sheet(
                year,
                fullwidth=year == 2023,
                value_head="在留外国人",
                period=f"{year}年12月末",
                table=2 if year == 2022 else 3,
            )
        else:
            out[year] = zairyu_age_long_sheet(year)
    return out


@pytest.fixture
def zfx() -> SimpleNamespace:
    """Builders for e-Stat 在留外国人統計 第 1 表."""
    return SimpleNamespace(
        total=zairyu_total,
        wide_sheet=zairyu_wide_sheet,
        long_sheet=zairyu_long_sheet,
        books=zairyu_books,
        OTHER=ZAIRYU_OTHER,
        age_counts=zairyu_age_counts,
        age_wide_sheet=zairyu_age_wide_sheet,
        age_long_sheet=zairyu_age_long_sheet,
        age_books=zairyu_age_books,
        pref_books=zairyu_pref_books,
        single_ages=zairyu_single_ages,
        table_data=zairyu_table_data,
        table_data_books=zairyu_table_data_books,
        TABLE_DATA_SHEETS=ZAIRYU_TABLE_DATA_SHEETS,
    )


# ---- 警察庁 組織犯罪の情勢 図表 3-10 在留資格別検挙人員（実ファイルの様式、値は合成）----------

SOTAI_YEARS = tuple(range(2016, 2026))
SOTAI_HEAD = ["H28", "H29", "H30", "R元", "R2", "R3", "R4", "R5", "R6", "R7"]
SOTAI_NEW_FROM = 2020  # 特定技能: それより前の年は「－」


def sotai_total(law: str, stay: str, year: int) -> int:
    """総検挙人員のブロック。小計は foreign_sheet() の来日外国人の検挙人員（base + year）。"""
    subtotal = (1000 if law == "penal_code" else 500) + year
    illegal = 100 + (year - 2016)
    return {
        "total": subtotal,
        "regular": subtotal - illegal,
        "illegal": illegal,
        "overstay": illegal - 5,
    }[stay]


def sotai_rows() -> list[list[str]]:
    """令和 7 年版 図表 3-10 の CSV の行（数値はカンマ入りの文字列、未該当は「－」）。"""

    def line(labels: list[str], values: list[int | None], share: str = "") -> list[str]:
        cells = ["－" if v is None else f"{v:,}" for v in values]
        return [*labels, *cells, "-1", "-1.00%", share]

    def by_year(f: object) -> list[int | None]:
        return [f(y) for y in SOTAI_YEARS]  # type: ignore[operator]

    blank = [""] * 17
    rows = [["図表３－10主な在留資格別検挙人員の推移", *[""] * 16], blank]
    rows.append(["", "", "", "", *SOTAI_HEAD, "増減数", "増減率", "構成比率"])
    both = ("penal_code", "special_law")
    rows.append(
        line(
            ["総検挙人員", "", "合計", ""],
            by_year(lambda y: sum(sotai_total(law, "total", y) for law in both)),
            "100.00%",
        )
    )
    for jp, law in (("刑法犯検挙人員", "penal_code"), ("特別法犯検挙人員", "special_law")):
        rows.append(
            line(["", jp, "小計", ""], by_year(lambda y, w=law: sotai_total(w, "total", y)))
        )
        for stay_jp, stay in (("正規滞在", "regular"), ("不法滞在", "illegal")):
            values = by_year(lambda y, w=law, s=stay: sotai_total(w, s, y))
            rows.append(line(["", "", stay_jp, ""], values))
        overstay = by_year(lambda y, w=law: sotai_total(w, "overstay", y))
        rows.append(line(["", "", "", "うち不法残留"], overstay))
    for status, start in (("技能実習", 0), ("特定技能", SOTAI_NEW_FROM)):
        rows.append(blank)

        def v(n: int, start: int = start) -> list[int | None]:
            return [None if y < start else n for y in SOTAI_YEARS]

        rows.append(line([status, "", "合計", ""], v(110), "22.00%"))
        rows.append(line(["", "刑法犯検挙人員", "小計", ""], v(60)))
        rows.append(line(["", "", "正規滞在", ""], v(50)))
        rows.append(line(["", "", "不法残留", ""], v(10)))
        rows.append(line(["", "特別法犯検挙人員", "小計", ""], v(50)))
        rows.append(line(["", "", "正規滞在", ""], v(20)))
        rows.append(line(["", "", "不法残留", ""], v(30)))
    rows.append(blank)
    rows.append(line(["定住者", "", "合計", ""], [100] * 10, "11.50%"))
    rows.append(line(["", "刑法犯検挙人員", "正規滞在", ""], [70] * 10))
    rows.append(line(["", "特別法犯検挙人員", "正規滞在", ""], [30] * 10))
    return rows


def sotai_csv(rows: list[list[str]] | None = None) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(sotai_rows() if rows is None else rows)
    return buf.getvalue().encode("cp932")


@pytest.fixture
def sfx() -> SimpleNamespace:
    """Builders for 警察庁 組織犯罪の情勢 図表 3-10."""
    return SimpleNamespace(
        YEARS=SOTAI_YEARS,
        total=sotai_total,
        rows=sotai_rows,
        csv=sotai_csv,
        NEW_FROM=SOTAI_NEW_FROM,
    )


# ---- e-Stat 人口推計 都道府県別 総人口（実ファイルの様式、値は合成）---------------------------

JINSUI_PREF_SHEETS = ("総人口（2000年～2015年）", "総人口 (2015年～2020年)")
_WAREKI = {y: f"平成{y - 1988}年" for y in range(2000, 2019)}


def jinsui_t5long_sheet(years: range, *, era: bool, group: str = "total") -> Rows:
    """長期時系列 第 5 表（行 = 全国と 47 都道府県、列 = 年）。

    era=True は 2000–2015 年のシート（和暦の行の下に西暦が数値で入る）、False は 2015–2020 年の
    シート（「2015年」の文字列）。
    """
    span = "平成12年～27年" if era else "2015年～2020年"
    cont = "" if group == "total" else "　（続き）"
    title = (
        f"第５表   都  道  府  県  別  人  口 (各年10月1日現在)－ 総人口，日本人（{span}）{cont}"
    )
    label = "　　　総  人  口" if group == "total" else " 　 日　本  人　人  口"
    rows: Rows = [[title], [], ["Table 5.  Population by Prefectures"], [], ["(単位　千人)"], []]
    rows.append([None, None, None, None, None, None, label])
    lead: list[object] = ["都   道   府   県", None, None, None]
    if era:
        rows.append([*lead, *(_WAREKI[y] for y in years)])
        rows.append([None, None, None, None, *years])
    else:
        rows.append(lead)
        rows.append([None, None, None, None, *(f"{y}年" for y in years)])
    rows.append(["Prefectures", None, None, None, *("1)" if y % 5 == 0 else None for y in years)])
    by_year = [jinsui_pref_pops(y, group) for y in years]
    rows.append(["全　　　国", None, None, "Japan", *(jinsui_pop(y, group) for y in years)])
    for n, name in enumerate(PREF_FULL):
        spaced = " ".join(name)  # 「北 海 道」「青 森 県」
        rows.append([None, f"{n + 1:02d}", spaced, "X-ken", *(values[n] for values in by_year)])
    rows += [[], ["*　補間補正人口である。"], ["注  1） 国勢調査による人口"], []]
    rows.append(["* With intercensal adjustment."])
    return rows


def jinsui_t2_sheet(year: int = 2025) -> Rows:
    """2025 年版 第 2 表（都道府県、年齢 5 歳階級、男女別人口）。人口区分 × 性別ごとに 1 ブロック。

    年齢階級は 2 つに縮約（総数の列だけ読む）。
    """
    rows: Rows = [[None] * 12 + [1, 2, 3], [], []]
    for jp, group in (("総　人　口", "total"), ("日 本 人 人 口", "japanese")):
        for sex_jp, sex in (("男　女　計", "both"), ("男", "male"), ("女", "female")):
            cont = "" if (group, sex) == ("total", "both") else "（続き）"
            rows.append(
                [None] * 13
                + ["第２表   都  道  府  県 、年  齢　（５  歳  階  級）、"]
                + [f"男  女  別  人  口－総人口、日本人人口（{year}年10月１日現在）{cont}"]
            )
            rows.append([None] * 13 + ["Table 2.   Population by Age (Five-Year Groups) and Sex"])
            rows += [[], [None] * 7 + ["（単位  千人）"], []]
            rows.append([None] * 13 + [f"{jp}　　　　{sex_jp}", "Total population"])
            rows.append([None] * 7 + ["都     道     府     県"])
            rows.append([])
            rows.append([None] * 12 + ["総    数", "0～4歳", "5歳以上"])
            rows.append([None] * 7 + ["Prefectures"])
            rows.append([None] * 12 + ["Total", "years old", "and over"])
            lead: list[object] = ["01000", "            ", "01          ", "01", None, None, None]
            total = jinsui_pop(year, group, sex)
            rows.append([*lead, "全国　　　　　", None, None, None, "Japan", total, 1, total - 1])
            for n, v in enumerate(jinsui_pref_pops(year, group, sex)):
                name = f"{PREF_FULL[n]}　　　　"
                rows.append([*lead, None, f"{n + 1:02d}", name, None, "X-ken", v, 1, v - 1])
            rows += [[], []]
            rows.append(
                [None] * 8 + ["  注)  令和７年国勢調査（不詳補完値）の年齢不詳を更にあん分した人口"]
            )
            rows.append([])
    return rows


def jinsui_pref_books() -> dict[str, dict[str, Rows]]:
    """key -> sheets, for the three files in ``jinsui.PREF_FILES``（2012–2025 年）."""
    return {
        "t5_2000_2020": {
            JINSUI_PREF_SHEETS[0]: jinsui_t5long_sheet(range(2000, 2016), era=True),
            "日本人人口（2000年～2015年）": jinsui_t5long_sheet(
                range(2000, 2016), era=True, group="japanese"
            ),
            JINSUI_PREF_SHEETS[1]: jinsui_t5long_sheet(range(2015, 2021), era=False),
            "日本人人口 (2015年～2020年)": jinsui_t5long_sheet(
                range(2015, 2021), era=False, group="japanese"
            ),
        },
        "t5_2020_2024": {"第５表": jinsui_t5_sheet(range(2020, 2025))},
        "t2_2025": {"第２表": jinsui_t2_sheet(2025)},
    }


# ---- e-Stat 在留外国人統計 都道府県別（実ファイルの様式、値は合成）-----------------------------

ZAIRYU_PREF_UNKNOWN = 5  # 「未定・不詳」の人数


def zairyu_pref_counts(year: int) -> list[int]:
    """47 都道府県の在留外国人数。未定・不詳を足すと zairyu_total(year)（第 1 表の総数）。"""
    return spread(zairyu_total(year) - ZAIRYU_PREF_UNKNOWN, 47)


def zairyu_pref_wide_sheet(year: int, *, name_col: bool, suffix: bool = True) -> dict[str, Rows]:
    """2012–2020 年末の第 4 表（1 行 = 都道府県、列 = 総数・地域・国籍）。

    name_col=True は 2018 年末までの様式（都道府県名が 2 列目、「青          森」と空白入りで
    「県」なし）、False は 2019 年末から（1 列目）。suffix=False は 2019 年末（「青森」）、True は
    2020 年末（「青森県」）。
    """
    pad: list[object] = [None] if name_col else []
    counts = zairyu_pref_counts(year)
    title = "第４表　都道府県別　国籍・地域別　在留外国人"
    rows: Rows = [[], [*pad, title], []]
    rows.append(["都 道 府 県" if name_col else None, *pad, "総数", "アジア", "某国"])
    total = sum(counts) + ZAIRYU_PREF_UNKNOWN
    rows.append(["総          数" if name_col else "総数", *pad, total, total - 47, 47])
    for n, name in enumerate(npa.PREFECTURES):
        if name_col:
            label: list[object] = [None, name if name == "沖縄" else (" " * 4).join(name)]
        else:
            label = [PREF_FULL[n] if suffix else name]
        rows.append([*label, counts[n], counts[n] - 1, 1])
    unknown: list[object] = [None, "未定・不詳"] if name_col else ["未定・不詳"]
    rows.append([*unknown, ZAIRYU_PREF_UNKNOWN, ZAIRYU_PREF_UNKNOWN, 0])
    rows.append([])
    return {f"{year % 100:02d}-12-04": rows}


def zairyu_pref_city_sheet(year: int, *, plain: bool = False) -> dict[str, Rows]:
    """2021 年末以降の市区町村別の表（コードが NN000 の行が都道府県）。

    plain=False は 2021・2022 年末（列 = コード・名称・総数・主な国籍。先頭に「総数」の行、未定・
    不詳はコードが空白）、True は 2023 年末（左に空の列、列 = コード・名称・在留外国人。総数の行は
    無く、未定・不詳のコードは 48000）。
    """
    counts = zairyu_pref_counts(year)
    lead: list[object] = [None] if plain else []
    tail: list[object] = [] if plain else [1, 0]
    rows: Rows = []
    if plain:
        rows.append(["Ａ　都道府県市区町村別　在留外国人"])
        rows.append([None, "市区町村コード", "都道府県市区町村", "在留外国人"])
    else:
        rows.append(["第３表　市区町村別　国籍・地域別　在留外国人"])
        rows.append(["市区町村コード", "都道府県市区町村", "総数", "中国", "ベトナム"])
        rows.append([None, "総数", sum(counts) + ZAIRYU_PREF_UNKNOWN, *tail])
    for n, name in enumerate(PREF_FULL):
        code = f"{n + 1:02d}"
        rows.append([*lead, f"{code}000", name, counts[n], *tail])
        rows.append([*lead, f"{code}100", "某市", counts[n] - 2, *tail])
        rows.append([*lead, f"{code}101", "某市某区", 1, *tail])
        rows.append([*lead, f"{code}201", "某町", 2, *tail])
    rows.append([*lead, "48000" if plain else "     ", "未定・不詳", ZAIRYU_PREF_UNKNOWN, *tail])
    note = "（注）北方領土(歯舞群島、色丹島、国後島、択捉島)の村を除く。"
    rows.append([*lead, note])
    return {f"{year % 100:02d}-12-a" if plain else f"{year % 100:02d}-12-03-1": rows}


ZAIRYU_TABLE_DATA_HEAD = ["国籍・地域", "在留資格", "性別", "年齢（５歳階級）", "年齢", "都道府県"]
ZAIRYU_TABLE_DATA_HEAD += ["在留外国人数"]


def zairyu_pref_table_data(year: int) -> dict[str, Rows]:
    """2024 年末以降の「テーブルデータ」。ピボットのシート PVT（キャッシュ値。読まない）と、
    1 行 = 国籍 × 在留資格 × 性別 × 年齢 × 都道府県のシート。行の順は都道府県順ではない。
    """
    counts = zairyu_pref_counts(year)
    pvt: Rows = [["国籍・地域", "(すべて)"], [], ["都道府県", "合計 / 在留外国人数"]]
    pvt += [[f"{n + 1:02d}：{name}", 999] for n, name in enumerate(PREF_FULL)]  # 古いキャッシュ
    data: Rows = [list(ZAIRYU_TABLE_DATA_HEAD)]
    cells = (
        ("01_011：韓国", "35：永住者", "2:女", "17_80歳以上", "80歳以上"),
        ("01_021：タイ", "36：日本人の配偶者等", "1:男", "01_０～４歳", "3歳"),
        ("01_022：台湾", "34：特定活動", "3:その他", "09_40～44歳", "43歳"),
    )
    for k, cell in enumerate(cells):
        for n in reversed(range(47)):
            part = spread(counts[n], 3)[k]
            data.append([*cell, f"{n + 1:02d}：{PREF_FULL[n]}", part])
        data.append([*cell, "48：未定・不詳", spread(ZAIRYU_PREF_UNKNOWN, 3)[k]])
    return {"PVT": pvt, f"令和{year - 2018}年12月末": data}


# 在留資格（コード付きの表記）。R3b が使う 3 資格と、全角数字を含む名称、2019 年末からの資格。
ZAIRYU_STATUSES = ("35：永住者", "37：永住者の配偶者等", "39：特別永住者", "31：留学")
ZAIRYU_STATUSES += ("16：技術・人文知識・国際業務", "07：高度専門職１号イ")
ZAIRYU_STATUS_NEW = "21：特定技能１号"  # 2019 年末から
ZAIRYU_SEX_LABELS = {"male": "1:男", "female": "2:女", "other": "3:その他"}


def zairyu_single_ages(year: int) -> list[tuple[str, int | None, int]]:
    """(sex, age, 人数)。age = 80 は「80歳以上」、None は「不詳」。

    性別 × 年齢で集計すると zairyu_age_books() の同じ年の表（2021 年末までは各歳、2022 年末からは
    5 歳階級）と一致する。
    """
    out: list[tuple[str, int | None, int]] = []
    if year <= 2021:
        unknown = year <= 2017
        counts = zairyu_age_counts(year, 81 + (1 if unknown else 0), other=False)
        for sex, values in counts.items():
            ages: list[int | None] = [*range(81), *([None] if unknown else [])]
            out += [(sex, a, v) for a, v in zip(ages, values, strict=True)]
        return out
    for sex, values in zairyu_age_counts(year, 17, other=True).items():
        for k, v in enumerate(values):
            if k == 16:
                out.append((sex, 80, v))
            else:
                out += [(sex, 5 * k + n, part) for n, part in enumerate(spread(v, 5))]
    return out


ZAIRYU_TABLE_DATA_SHEETS: dict[int, tuple[str, str]] = {  # 年 -> (ピボット, データ) のシート名
    2016: ("PVT", "平成28年末"),
    2017: ("PVT", "平成29年末"),
    2018: ("PVT", "平成30年末"),
    2019: ("ピボットテーブル", "ページ1_1"),
    2020: ("ピボットテーブル", "基データ"),
    2021: ("ピボットテーブル", "ページ1_1"),
    2022: ("ピボットテーブル", "ページ1_1"),
    2023: ("PVT", "page"),
    2024: ("PVT", "令和6年12月末"),
    2025: ("PVT", "令和7年12月末"),
}
ZAIRYU_OLDEST_2019 = (80, 81, 105)  # 2019 年末だけ「80歳以上」が無く、各歳が 100 歳を超えて続く


def _table_data_age(year: int, age: int | None) -> tuple[object, str]:
    """(年齢のセル, 5 歳階級のセル)。年齢の表記は年で違う。"""
    if age is None:
        return "不詳", ""
    if year == 2019:
        return str(age), ""
    if age == 80:
        return "80歳以上", "17_80歳以上"
    if year == 2020:
        return age, ""
    lo = age - age % 5
    band = f"{lo}～{lo + 4}歳".translate(_FULLWIDTH) if lo < 10 else f"{lo}～{lo + 4}歳"
    return f"{age:02d}歳", f"{lo // 5 + 1:02d}_{band}"


def zairyu_table_data(year: int) -> dict[str, Rows]:
    """「在留外国人統計テーブルデータ」2016–2025 年末（1 行 = 国籍 × 在留資格 × 性別 × 年齢 ×
    都道府県）。都道府県で集計すると zairyu_pref_counts(year) ＋ 未定・不詳、性別 × 年齢で集計
    すると zairyu_single_ages(year) になる。値が 0 の行は無い。

    実ファイルの様式の違い（10 件）: 列の順は 2016–2018 年末が 性別・年齢、2019–2023 年末が
    年齢・性別、2024 年末からは 性別・年齢（５歳階級）・年齢。シート名は ZAIRYU_TABLE_DATA_SHEETS
    （2020 年末だけデータのシートが先）。年齢は「00歳」〜「80歳以上」、2019 年末は "0"〜"118"
    （文字列、上端の階級なし）、2020 年末は数値の 0〜79 と「80歳以上」。性別は「1:男」、2020 年末
    だけ「01：男」。国籍・地域の表記も年で違う（読まない）。
    """
    pivot, sheet = ZAIRYU_TABLE_DATA_SHEETS[year]
    if year <= 2018:
        head = ["国籍・地域", "在留資格", "性別", "年齢", "都道府県", "在留外国人数"]
    elif year <= 2023:
        head = ["国籍・地域", "在留資格", "年齢", "性別", "都道府県", "在留外国人数"]
    else:
        head = list(ZAIRYU_TABLE_DATA_HEAD)
    statuses = [*ZAIRYU_STATUSES, *([ZAIRYU_STATUS_NEW] if year >= 2019 else [])]
    nationalities = ("02アジア　　001某国", "08無国籍") if 2019 <= year <= 2023 else None
    counts = zairyu_pref_counts(year)
    prefs = [(f"{n + 1:02d}：{name}", counts[n]) for n, name in enumerate(PREF_FULL)]
    prefs.append(("48：未定・不詳", ZAIRYU_PREF_UNKNOWN))
    cells: list[tuple[str, int | None, int]] = []
    for sex, age, count in zairyu_single_ages(year):
        if year == 2019 and age == 80:
            parts = spread(count, len(ZAIRYU_OLDEST_2019))
            cells += [(sex, a, part) for a, part in zip(ZAIRYU_OLDEST_2019, parts, strict=True)]
        else:
            cells.append((sex, age, count))
    data: Rows = []
    i, left = 0, prefs[0][1]
    for sex, age, count in cells:
        while count > 0:
            if left == 0:
                i += 1
                left = prefs[i][1]
            take = min(count, left)
            count, left = count - take, left - take
            k = len(data)
            label, band = _table_data_age(year, age)
            sex_label = ZAIRYU_SEX_LABELS[sex]
            if year == 2020:
                sex_label = "0" + sex_label.replace(":", "：")
            row: dict[str, object] = {
                "国籍・地域": (nationalities or ("01_011：韓国", "01_021：タイ"))[k % 2],
                "在留資格": statuses[k % len(statuses)],
                "性別": sex_label,
                "年齢（５歳階級）": band,
                "年齢": label,
                "都道府県": prefs[i][0],
                "在留外国人数": take,
            }
            data.append([row[h] for h in head])
    pvt: Rows = [["国籍・地域", "(すべて)"], [], ["都道府県", "合計 / 在留外国人数"]]
    pvt += [[label, 999] for label, _ in prefs]  # 古いキャッシュ
    sheets = {pivot: pvt, sheet: [head, *reversed(data)]}
    return dict(reversed(sheets.items())) if year == 2020 else sheets


def zairyu_table_data_books() -> dict[int, dict[str, Rows]]:
    """年 -> sheets。``zairyu.STATUS_FILES`` の 10 年分。"""
    return {year: zairyu_table_data(year) for year in range(2016, 2026)}


def zairyu_pref_books() -> dict[int, dict[str, Rows]]:
    """年 -> sheets。``zairyu.PREF_FILES`` の 14 年分を、実際の様式の切り替わりに合わせて作る。"""
    out: dict[int, dict[str, Rows]] = {}
    for year in range(2012, 2026):
        if year <= 2020:
            out[year] = zairyu_pref_wide_sheet(year, name_col=year <= 2018, suffix=year == 2020)
        elif year <= 2023:
            out[year] = zairyu_pref_city_sheet(year, plain=year == 2023)
        else:
            out[year] = zairyu_pref_table_data(year)
    return out


@pytest.fixture
def pfx() -> SimpleNamespace:
    """Builders for the prefecture tables of e-Stat 人口推計・在留外国人統計."""
    return SimpleNamespace(
        FULL=PREF_FULL,
        pops=jinsui_pref_pops,
        PREF_SHEETS=JINSUI_PREF_SHEETS,
        t5long_sheet=jinsui_t5long_sheet,
        t2_sheet=jinsui_t2_sheet,
        jinsui_books=jinsui_pref_books,
        UNKNOWN=ZAIRYU_PREF_UNKNOWN,
        total_of=zairyu_total,
        counts=zairyu_pref_counts,
        wide_sheet=zairyu_pref_wide_sheet,
        city_sheet=zairyu_pref_city_sheet,
        table_data=zairyu_pref_table_data,
        zairyu_books=zairyu_pref_books,
    )


# ---- 治安の認識: 警察白書 平成 30 年版 図表特-34 と手入力表（実物の様式、値は合成）-----------

HAKUSHO_SHEET = "特-34"
HAKUSHO_YEARS = (2004, 2006, 2012, 2017)
_HAKUSHO_HEAD: list[object] = [None, "区分　　　年次", "平成16年", "18年", "24年", "29年"]
_HAKUSHO_Q_OTHER = "○　あなたは、現在の日本が、治安がよく、安全で安心して暮らせる国だと思いますか。"
_HAKUSHO_Q = (
    "○　あなたは、ここ10年間で日本の治安はよくなったと思いますか。それとも悪くなったと思いますか。"
)
# 選択肢 → 4 年の値（「-」= 選択肢なし）。各年の和は 100。
HAKUSHO_VALUES: dict[str, list[object]] = {
    "よくなったと思う（％）": [2.5, 3, 4.5, 9.5],
    "どちらかといえばよくなったと思う（％）": [6.5, 9.5, 12.5, 25.5],
    "どちらかと言えば悪くなったと思う（％）": [40.5, 45.5, 50.5, 47.5],
    "悪くなったと思う（％）": [44.5, 36.5, 29.5, 13.5],
    "どちらともいえない（％）（注）": [4.5, 5, "-", "-"],
    "わからない（％）": [1.5, 0.5, 3, 4],
}
_HAKUSHO_KEYS = ("better", "somewhat_better", "somewhat_worse", "worse", "neither", "dont_know")


def hakusho_sheets(values: dict[str, list[object]] | None = None) -> dict[str, Rows]:
    """図表特-34: 別の設問のブロック（同じ見出し・似た選択肢）が先にあり、対象の設問が後に来る。"""
    values = HAKUSHO_VALUES if values is None else values
    blank: list[object] = [None] * 6
    rows: Rows = [
        ["図表特－34　治安に関する国民の意識の推移（平成16～29年）", *[None] * 5],
        blank,
        [_HAKUSHO_Q_OTHER, *[None] * 5],
        blank,
        list(_HAKUSHO_HEAD),
        [None, "そう思う（％）", 11.5, 12.5, 14.5, 28.5],
        [None, "どちらともいえない（％）（注２）", 2.5, 1, "-", "-"],
        [None, "わからない（％）", 86, 86.5, 85.5, 71.5],
        blank,
        [None, "注２：24年の調査及び29年の調査では、選択肢にない。", *[None] * 4],
        blank,
        [_HAKUSHO_Q, *[None] * 5],
        blank,
        list(_HAKUSHO_HEAD),
        *([None, label, *cells] for label, cells in values.items()),
        blank,
        [None, "注：24年の調査及び29年の調査では、選択肢にない。", *[None] * 4],
    ]
    return {HAKUSHO_SHEET: rows}


PERCEPTION_HEADER = [
    "series",
    "survey_year",
    "survey_period",
    "mode",
    "population",
    "n",
    "better_total",
    "better",
    "somewhat_better",
    "worse_total",
    "somewhat_worse",
    "worse",
    "neither",
    "dont_know",
    "no_answer",
    "source_title",
    "source_url",
    "verified",
    "note",
]


def _pct(v: object) -> str:
    return "" if v in ("-", None) else f"{float(str(v)):.1f}"


def perception_rows() -> list[dict[str, str]]:
    """手入力表: cao_interview の 4 年（選択肢別は `HAKUSHO_VALUES` と同じ）＋ cao_mail ＋
    npa_internet（小計だけ）。"""
    by_key = dict(zip(_HAKUSHO_KEYS, HAKUSHO_VALUES.values(), strict=True))
    rows: list[dict[str, str]] = []
    for i, year in enumerate(HAKUSHO_YEARS):
        cell = {k: _pct(v[i]) for k, v in by_key.items()}
        better = float(cell["better"]) + float(cell["somewhat_better"])
        worse = float(cell["somewhat_worse"]) + float(cell["worse"])
        rows.append(
            {
                "series": "cao_interview",
                "survey_year": str(year),
                "survey_period": f"{year}-07",
                "mode": "調査員による個別面接聴取",
                "population": "全国20歳以上の者",
                "n": "2000",
                "better_total": f"{better:.1f}",
                "worse_total": f"{worse:.1f}",
                **cell,
                "no_answer": "",
                "source_title": f"内閣府世論調査「治安に関する世論調査（{year}）」",
                "source_url": f"https://survey.example.test/{year}/2-1.html",
                "verified": "合成",
                "note": "",
            }
        )
    empty = dict.fromkeys(PERCEPTION_HEADER, "")
    rows.append(
        empty
        | {
            "series": "cao_mail",
            "survey_year": "2021",
            "n": "1790",
            "better_total": "44.0",
            "better": "8.5",
            "somewhat_better": "35.4",  # 小計と 0.1 ずれる（丸め前の値から計算された公表値）
            "worse_total": "54.5",
            "somewhat_worse": "44.5",
            "worse": "10.0",
            "no_answer": "1.5",
            "source_url": "https://survey.example.test/2021/table.csv",
        }
    )
    rows.append(
        empty
        | {
            "series": "npa_internet",
            "survey_year": "2021",
            "n": "5000",
            "better_total": "20.5",
            "worse_total": "64.5",
            "source_url": "https://npa.example.test/r3.pdf",
            "note": "参考値",
        }
    )
    return rows


REASONS_HEADER = [
    "survey_year",
    "base_n",
    "reason_label",
    "share_pct",
    "rank_note",
    "source_title",
    "source_url",
    "verified",
]


def reasons_rows() -> list[dict[str, str]]:
    return [
        {
            "survey_year": str(year),
            "base_n": str(1800 - i),
            "reason_label": label,
            "share_pct": f"{50.5 - 10 * i:.1f}",
            "rank_note": "複数回答",
            "source_title": f"内閣府世論調査（{year}）",
            "source_url": f"https://survey.example.test/{year}/2-1.html",
            "verified": "合成",
        }
        for i, (year, label) in enumerate(
            [(2004, "外国人の不法滞在者が増えたから"), (2006, "来日外国人による犯罪が増えたから")]
        )
    ]


def table_csv(header: list[str], rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([[r.get(c, "") for c in header] for r in rows])
    return buf.getvalue()


@pytest.fixture
def vfx() -> SimpleNamespace:
    """Builders for 警察白書 図表特-34 and the hand-entered survey tables."""
    return SimpleNamespace(
        YEARS=HAKUSHO_YEARS,
        VALUES=HAKUSHO_VALUES,
        sheets=hakusho_sheets,
        xlsx=lambda values=None: xlsx_bytes(hakusho_sheets(values)),
        PERCEPTION_HEADER=PERCEPTION_HEADER,
        REASONS_HEADER=REASONS_HEADER,
        perception_rows=perception_rows,
        reasons_rows=reasons_rows,
        perception_csv=lambda rows=None: table_csv(
            PERCEPTION_HEADER, perception_rows() if rows is None else rows
        ),
        reasons_csv=lambda rows=None: table_csv(
            REASONS_HEADER, reasons_rows() if rows is None else rows
        ),
        table_csv=table_csv,
    )


# ---- e-Stat 出入国管理統計 出国外国人の滞在期間（短期滞在者）（実ファイルの様式、値は合成）------

NYUKAN_YEARS = tuple(range(2012, 2022))
# 2012 年の年報の見出し（全角の数字、「10年を／超える」は 2 行に分かれる）
NYUKAN_HEAD_TOP = [
    *("総数", "５日以内", "10日以内", "15日以内", "20日以内", "１月以内", "２月以内", "３月以内"),
    *("６月以内", "１年以内", "２年以内", "３年以内", "５年以内", "10年以内", "10年を", "不詳"),
]
NYUKAN_HEAD_BOTTOM = [*[""] * 14, "超える", ""]


def nyukan_counts(year: int) -> list[int]:
    """総数の行の 15 階級（不詳を含む）。合成値。"""
    return [(15 - i) * 1000 + (year - 2000) * (i + 1) for i in range(15)]


def nyukan_sheet(year: int) -> dict[str, Rows]:
    counts = nyukan_counts(year)
    asia = [c // 2 for c in counts]
    blank: list[object] = [""] * 19
    rows: Rows = [
        ["15　国籍・地域別　出国外国人の滞在期間（短期滞在者）", *[""] * 18],
        list(blank),
        ["国籍・地域", "", "", *NYUKAN_HEAD_TOP],
        ["", "", "", *NYUKAN_HEAD_BOTTOM],
        list(blank),
        ["総数", "", "", float(sum(counts)), *[float(c) for c in counts]],
        list(blank),
        ["アジア", "", "", float(sum(asia)), *[float(c) for c in asia]],
        list(blank),
        ["", "ミャンマー", "", float(sum(asia)), *[float(c) for c in asia]],
    ]
    return {f"{year - 2000:02d}-00-15": rows}


def nyukan_narrow_sheet(year: int) -> dict[str, Rows]:
    """2021 年の年報の様式: 17 列、見出しは 1 行（セル内改行）、国籍も最初の列、空きは None、
    値は int。表題は 2 列目（2015〜2020 年は 4 列目）。"""
    counts = nyukan_counts(year)
    asia = [c // 2 for c in counts]
    head = [
        a + ("\n" + b if b else "")
        for a, b in zip(NYUKAN_HEAD_TOP, NYUKAN_HEAD_BOTTOM, strict=True)
    ]
    rows: Rows = [
        [None, "15\u3000国籍・地域別\u3000出国外国人の滞在期間（短期滞在者）", *[None] * 15],
        ["国籍・地域", *head],
        ["総数", sum(counts), *counts],
        ["アジア", sum(asia), *asia],
        ["ミャンマー", sum(asia), *asia],
        [None, " (注)\u3000この表は，再入国の許可を得て出国した者を含まない。", *[None] * 15],
    ]
    return {f"{year - 2000:02d}-00-15": rows}


@pytest.fixture
def nfx() -> SimpleNamespace:
    """Builders for e-Stat 出入国管理統計 出国外国人の滞在期間（短期滞在者）."""
    return SimpleNamespace(
        YEARS=NYUKAN_YEARS,
        counts=nyukan_counts,
        sheet=nyukan_sheet,
        narrow_sheet=nyukan_narrow_sheet,
    )


# ---- 警察白書 令和 8 年版 図表 4-10 永住者の検挙状況の推移（実ファイルの様式、値は合成）--------

EIJUSHA_YEARS = tuple(range(2016, 2026))
EIJUSHA_SHEET = "4-10"
EIJUSHA_HEAD: list[object] = ["平成28", 29, 30, "令和元", 2, 3, 4, 5, 6, 7]
EIJUSHA_CORNER = "\u3000" * 20 + "年次\n区分"


def eijusha_value(law: str, metric: str, year: int) -> int:
    """検挙人員は foreign_sheet() の「その他の外国人」（刑法犯 500 + 年、特別法犯 250 + 年）より
    小さく、総検挙 = 刑法犯 + 特別法犯。"""
    if law == "all":
        return sum(eijusha_value(w, metric, year) for w in ("penal_code", "special_law"))
    persons = (400 if law == "penal_code" else 100) + (year - 2016)
    return persons + (50 if metric == "cleared_cases" else 0)


def eijusha_sheets(over: dict[tuple[str, str, int], object] | None = None) -> dict[str, Rows]:
    """令和 8 年版 図表 4-10 のシート。*over* = {(law, metric, year): セルの値} で差し替える。"""
    over = over or {}

    def line(labels: list[object], law: str, metric: str) -> list[object]:
        cells = [over.get((law, metric, y), eijusha_value(law, metric, y)) for y in EIJUSHA_YEARS]
        return [*labels, *cells]

    rows: Rows = [
        ["図表4-10 永住者の検挙状況の推移（平成28年～令和7年）", *[None] * 12],
        [None] * 13,
        [EIJUSHA_CORNER, None, None, *EIJUSHA_HEAD],
        line(["総検挙", None, "件数（件）"], "all", "cleared_cases"),
        line([None, None, "人員（人）"], "all", "arrested_persons"),
        line([None, "刑法犯", "件数（件）"], "penal_code", "cleared_cases"),
        line([None, None, "人員（人）"], "penal_code", "arrested_persons"),
        line([None, "特別法犯", "件数（件）"], "special_law", "cleared_cases"),
        line([None, None, "人員（人）"], "special_law", "arrested_persons"),
    ]
    return {EIJUSHA_SHEET: rows}


@pytest.fixture
def efx() -> SimpleNamespace:
    """Builders for 警察白書 令和 8 年版 図表 4-10."""
    return SimpleNamespace(
        YEARS=EIJUSHA_YEARS,
        SHEET=EIJUSHA_SHEET,
        value=eijusha_value,
        sheets=eijusha_sheets,
        xlsx=lambda over=None: xlsx_bytes(eijusha_sheets(over)),
    )


# ---- 警察庁 犯罪統計書 表 52 年次別 財物被害額及び被害回復額（実ファイルの様式、値は合成）------

HIGAI_CRIMES = ("総数", "強盗", "恐喝", "窃盗", "詐欺", "横領", "占有離脱物横領")
HIGAI_YEARS = {
    "R07": tuple(range(2021, 2026)),
    "R05": tuple(range(2019, 2024)),
    "R02": tuple(range(2016, 2021)),
}
# 表 3 のシート（1 件当たりの被害額の分母 = 認知件数の照合先）
HIGAI_CODES = {"強盗": "A-b", "窃盗": "C", "詐欺": "D-a"}
HIGAI_NOTE = (
    "注１　「被害額」は、被害発生時における時価（公定価格のあるものはそれによる。）で計上してある。"
)


def higai_cells(crime: str, year: int) -> tuple[int, int, int, int]:
    """(被害額, 回復額, 現金の被害額, 現金の回復額) 千円。総数 = 6 罪種の和。"""
    if crime == "総数":
        parts = [higai_cells(c, year) for c in HIGAI_CRIMES[1:]]
        return (
            sum(p[0] for p in parts),
            sum(p[1] for p in parts),
            sum(p[2] for p in parts),
            sum(p[3] for p in parts),
        )
    d = (HIGAI_CRIMES.index(crime) * 1000 + year) * 100
    return d, d // 10, d // 2, d // 20


def higai_cases(crime: str, year: int) -> int:
    code = HIGAI_CODES.get(crime)
    return metrics(LEAVES[code][1], year)[0] if code else 100 + HIGAI_CRIMES.index(crime)


def higai_sheets(
    edition: str = "R07",
    over: dict[tuple[str, int, int], object] | None = None,
    per_case: dict[tuple[str, int], float] | None = None,
) -> dict[str, Rows]:
    """表 52 のシート。令和 7 年版は A 列から、令和 5・2 年版は B 列からで右に「計算用」の表と、
    注の下に確認用の表が付く。*over* = {(罪種, 年, 0〜3): セル}、*per_case* = {(罪種, 年): 円}。"""
    over, per_case = over or {}, per_case or {}
    old = edition != "R07"
    pad: list[object] = [None] if old else []
    rows: Rows = []
    if old:
        rows.append([None, "被害330"])
        rows.append([None, None, "52　年次別  財物被害額及び被害回復額"])
        rows.append([*[None] * 11, "計算用"])
    else:
        rows.append([None, "52　年次別  財物被害額及び被害回復額"])
        rows.append([None] * 7)
    rows.append([*pad, "罪種及び年次", None, "総被害額", None, None, "うち）現金", None])
    rows.append(
        [
            *pad,
            None,
            None,
            "被害額\n(千円)",
            "回復額\n(千円)",
            "１件当たりの\n被害額(円)",
            "被害額\n(千円)",
            "回復額\n(千円)",
            *([None, None, "年次", "認知", "一件当たりの被害額", None, "総数確認"] if old else []),
        ]
    )
    for crime in HIGAI_CRIMES:
        for i, year in enumerate(HIGAI_YEARS[edition]):
            cells = [over.get((crime, year, k), v) for k, v in enumerate(higai_cells(crime, year))]
            pc = per_case.get(
                (crime, year), higai_cells(crime, year)[0] * 1000 / higai_cases(crime, year)
            )
            side: list[object] = (
                [None, crime if i == 0 else None, f"{year}年", 7, 1.5] if old else []
            )
            rows.append(
                [*pad, crime if i == 0 else None, f"{year}年", *cells[:2], pc, *cells[2:], *side]
            )
        rows.append([None] * 8)
    rows.append([*pad, HIGAI_NOTE])
    rows.append([*pad, "　２ (1)「回復額」は、検挙した事件について計上したもので、"])
    if old:
        rows.append([None] * 8)
        for i, year in enumerate(HIGAI_YEARS[edition]):
            rows.append([None, "総数" if i == 0 else None, f"{year}年", 0, 0, None, 0, 0])
    return {"052" if edition == "R07" else "52": rows}


@pytest.fixture
def hfx() -> SimpleNamespace:
    """Builders for 犯罪統計書 表 52."""
    return SimpleNamespace(
        CRIMES=HIGAI_CRIMES,
        YEARS=HIGAI_YEARS,
        CODES=HIGAI_CODES,
        cells=higai_cells,
        cases=higai_cases,
        sheets=higai_sheets,
        xlsx=lambda edition="R07", over=None, per_case=None: xlsx_bytes(
            higai_sheets(edition, over, per_case)
        ),
    )


# ---- 警察庁「特殊詐欺の認知・検挙状況等について」統計データ（実ファイルの様式、値は合成）------

# (series, 手口名, 形態別の表が続くか, 最初の年, 年次の表の被害額の見出し, 月別の表の被害額の行)
TK_TYPES: dict[str, tuple[str, bool, int, str, str]] = {
    "sns_investment": ("ＳＮＳ型投資詐欺", False, 2023, "eff", "eff"),
    "sns_romance": ("ＳＮＳ型ロマンス詐欺", False, 2023, "eff", "eff"),
    "nise_keisatsu": ("ニセ警察詐欺", False, 2025, "eff", "eff"),
    "oreore": ("オレオレ詐欺", True, 2004, "h22", "both"),
    "yochokin": ("預貯金詐欺", False, 2020, "eff", "both"),
    "kakuu_ryokin": ("架空料金請求詐欺", True, 2004, "h25", "both"),
    "kanpukin": ("還付金詐欺", True, 2006, "completed", "completed"),
    "yushi_hoshokin": ("融資保証金詐欺", False, 2004, "h25", "both"),
    "kinyu_shohin": ("金融商品詐欺", True, 2010, "h25", "both"),
    "gamble": ("ギャンブル詐欺", True, 2010, "h25", "both"),
    "kosai_assen": ("交際あっせん詐欺", False, 2010, "h25", "both"),
    "other": ("その他の特殊詐欺", False, 2010, "h25", "both"),
    "cash_card_theft": ("キャッシュカード詐欺盗", False, 2018, "eff", "eff"),
}
TK_ORDER = {
    "r07": (
        *("oreore", "yochokin", "kakuu_ryokin", "kanpukin", "yushi_hoshokin", "kinyu_shohin"),
        *("gamble", "kosai_assen", "other", "cash_card_theft"),
    ),
    "r08": (
        *("sns_investment", "sns_romance", "nise_keisatsu", "oreore", "yochokin", "kakuu_ryokin"),
        *("kanpukin", "yushi_hoshokin", "kinyu_shohin", "gamble", "kosai_assen"),
        *("cash_card_theft", "other"),
    ),
}
# edition -> (scheme, 表題の期間, 月別の表の年, 月数, 年次の表の最後の年)
TK_EDITIONS = {
    "2025": ("r07", "令和７年\n１月～１２月", 2025, 12, 2024),
    "2024_teisei": ("r07", "令和６年\n１月～１２月", 2024, 12, 2023),
    "2026H1": ("r08", "令和８年１月～６月", 2026, 6, 2025),
}
TK_METRICS = ("recognized_cases", "recognized_cases_completed", "damage_yen", "cleared_cases")
TK_METRICS += ("arrested_persons",)
TK_DAMAGE_LABEL = {
    "eff": "実質的な被害総額(単位：円)",
    "completed": "被害総額（既遂のみ）(単位：円)",
    "h22": "被害総額（平成22年～実質的な被害総額）(単位：円)",
    "h25": "被害総額（平成25年～実質的な被害総額）(単位：円)",
}
_ZEN = str.maketrans("0123456789", "０１２３４５６７８９")


def tk_era(year: int) -> str:
    era, n = ("令和", year - 2018) if year >= 2019 else ("平成", year - 1988)
    return f"{era}{'元' if n == 1 else str(n).translate(_ZEN)}年"


def tk_missing(series: str, year: int, metric: str) -> bool:
    """「-」のセル: 検挙件数・検挙人員の集計が認知件数より 1 年遅く始まった手口。"""
    late = {"kinyu_shohin": 2010, "gamble": 2010, "kosai_assen": 2010, "other": 2010}
    late |= {"sns_investment": 2023, "sns_romance": 2023, "nise_keisatsu": 2025}
    return metric in ("cleared_cases", "arrested_persons") and late.get(series) == year


def tk_value(scheme: str, series: str, year: int, metric: str) -> int | None:
    """合成値。総数 = その年にある手口の和。令和 8 年からの整理（r08）では 2025 年のオレオレ詐欺
    からニセ警察詐欺が分かれ、2023 年からの総数に SNS 型の 2 手口が入る。"""
    if series == "total":
        parts = [
            tk_value(scheme, s, year, metric) for s in TK_ORDER[scheme] if year >= TK_TYPES[s][2]
        ]
        return sum(p for p in parts if p is not None)
    if tk_missing(series, year, metric):
        return None
    k, f = list(TK_TYPES).index(series) + 1, year - 2000
    base = {
        "recognized_cases": 1000 * k + f,
        "recognized_cases_completed": 1000 * k + f - 5,
        "damage_yen": k * 10_000_000 + year * 1000,
        "cleared_cases": 100 * k + f,
        "arrested_persons": 10 * k + f,
    }[metric]
    if scheme == "r08" and series == "oreore" and year >= 2025:
        carved = tk_value(scheme, "nise_keisatsu", year, metric)
        return base - (carved or 0)
    return base


def _tk_metric_rows(cells: dict[str, list[object]], damage_labels: list[tuple[str, int]]) -> Rows:
    """指標の行。*damage_labels* = [(見出し, 値からの差)]（既遂のみは実質的より 1 円少ない）。"""

    def line(label: str, values: list[object], *, sub: bool = False) -> list[object]:
        head: list[object] = (
            [None, None, None, label, None] if sub else [None, label, None, None, None]
        )
        return [*head, *values]

    rows: Rows = [
        line("認知件数", cells["recognized_cases"]),
        line("うち既遂", cells["recognized_cases_completed"], sub=True),
    ]
    for label, delta in damage_labels:
        rows.append(line(label, [v if delta == 0 else _minus(v, 1) for v in cells["damage_yen"]]))
    rows += [line("検挙件数", cells["cleared_cases"]), line("検挙人員", cells["arrested_persons"])]
    return rows


def _minus(v: object, n: int) -> object:
    return v - n if isinstance(v, int) and v > 0 else v  # 月別の表の 0 の月はそのまま


def _tk_cell(v: int | None) -> object:
    return "-" if v is None else v


def tokushu_sheets(
    edition: str = "2025",
    over: dict[tuple[str, int, str], object] | None = None,
    annual_over: dict[tuple[str, int, str], object] | None = None,
) -> dict[str, Rows]:
    """統計データのシート 1 枚。*over* = {(series, 年, metric): 値} は年次の表と月別の表の合計の
    両方、*annual_over* は年次の表だけを差し替える。"""
    scheme, period, block_year, months, last = TK_EDITIONS[edition]
    over, annual_over = over or {}, annual_over or {}

    def value(series: str, year: int, metric: str, *, annual: bool) -> object:
        key = (series, year, metric)
        if annual and key in annual_over:
            return annual_over[key]
        return over.get(key, _tk_cell(tk_value(scheme, series, year, metric)))

    def section(header: str, series: str, first: int, annual_kind: str, monthly_kind: str) -> Rows:
        rows: Rows = [[None, header]]
        total_label = "実質的な被害総額　（単位：円）"
        monthly_labels = {
            "both": [(TK_DAMAGE_LABEL["completed"], 1), (TK_DAMAGE_LABEL["eff"], 0)],
            "completed": [(TK_DAMAGE_LABEL["completed"], 0)],
            "eff": [(total_label if series == "total" else TK_DAMAGE_LABEL["eff"], 0)],
        }[monthly_kind]
        for year in (block_year, block_year - 1):
            if year < first:
                continue
            rows.append([*[None] * 5, tk_era(year)])
            names = [f"{m}月".translate(_ZEN) for m in range(1, 13)]
            rows.append([*[None] * 5, f"合計(１月～{str(months).translate(_ZEN)}月)", *names])
            cells: dict[str, list[object]] = {}
            for metric in TK_METRICS:
                v = value(series, year, metric, annual=False)
                if months < 12:  # 年の途中までの表（読まれない）
                    v = 6 if isinstance(v, int) else v
                tail = [0] * 11 if isinstance(v, int) else ["-"] * 11
                cells[metric] = [v, v, *tail]
            rows += _tk_metric_rows(cells, monthly_labels)
            rows.append([None])
        groups = [
            ("平成２０年以前", range(2004, 2009)),
            ("平成２１～３０年", range(2009, 2019)),
            ("令和元年以降", range(2019, last + 1)),
        ]
        for label, years in groups:
            ys = [y for y in years if y >= first]
            if not ys:
                continue
            rows.append([None, label, None, None, None, *map(tk_era, ys)])
            cells = {m: [value(series, y, m, annual=True) for y in ys] for m in TK_METRICS}
            rows += _tk_metric_rows(cells, [(TK_DAMAGE_LABEL[annual_kind], 0)])
            rows.append([None])
        rows.append([None, f"（注）{header}の定義の注。"])
        rows.append([None])
        return rows

    rows: Rows = [[None], [None], [None]]
    rows.append([*[None] * 7, f"特殊詐欺の認知・検挙状況等について（{period}）"])
    rows.append([None])
    rows += section("１　特殊詐欺", "total", 2004, "h22", "eff")
    for i, series in enumerate(TK_ORDER[scheme], start=1):
        name, keitai, first, annual_kind, monthly_kind = TK_TYPES[series]
        no = f"２－{i}" if i >= 10 else f"２－{str(i).translate(_ZEN)}"
        rows += section(
            f"{no}{'(1)' if keitai else ''}　{name}", series, first, annual_kind, monthly_kind
        )
        if keitai:
            rows.append([None, f"{no}(2)　{name}　形態（文言）別　認知件数"])
            rows.append([*[None] * 5, tk_era(block_year)])
            rows.append([None, "その他の名目", None, None, None, 3, 1, 2])
            rows.append([None, "その他の名目", "わいせつ行為示談金", None, None, None, 1])
            rows.append([None])
    rows.append([None, "３　組織的犯罪処罰法違反"])
    rows.append([*[None] * 5, tk_era(block_year)])
    rows.append([None, "検挙件数", None, None, None, 9])
    return {" ": rows}


@pytest.fixture
def tfx() -> SimpleNamespace:
    """Builders for 特殊詐欺の統計データ."""
    return SimpleNamespace(
        TYPES=TK_TYPES,
        ORDER=TK_ORDER,
        METRICS=TK_METRICS,
        value=tk_value,
        missing=tk_missing,
        era=tk_era,
        sheets=tokushu_sheets,
        xlsx=lambda edition="2025", over=None, annual_over=None: xlsx_bytes(
            tokushu_sheets(edition, over, annual_over)
        ),
    )
