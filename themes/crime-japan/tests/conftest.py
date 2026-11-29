"""In-test fixtures for 警察庁 犯罪統計書: sheets shaped like the real files, synthetic values.

The layouts mirror what was seen in the real workbooks (令和 7 年版 xlsx, 平成 30 年版 xls); the
numbers are made up so that every check in ``npa.parse_offenses`` holds (prefectures sum to the
national row, 重要犯罪 = 6 罪種, 凶悪犯 = A-a..A-d, 刑法犯総数 = A..F).
"""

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
    """各年版 第 5 表（都道府県、男女別人口）。全国と 1 県だけ。"""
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
            for code, area, div in (("00000", "全国", 1), ("01000", "北海道　　　　", 20)):
                values = [jinsui_pop(y, group, sex) // div for y in years]
                rows.append(
                    ["00500", " ", "01 ", "01", None, None, None, jp, sex_jp, code, area]
                    + ["人口", "千人", *values]
                )
    rows.append([None] * 7 + ["注）2020年10月1日現在は総務省統計局「国勢調査」"])
    return rows


def jinsui_age_sheet(year: int) -> Rows:
    """各年版 第 1 表（年齢各歳、男女別人口）。総数の行と 0 歳の行だけ。"""
    pad: list[object] = [None] * 9
    rows: Rows = [[], [], []]
    rows.append(
        [None] * 14
        + [
            "第１表   年  齢  （各  歳）、男  女  別  人  口",
            f"－総人口、日本人人口、外国人人口（{year}年10月１日現在）",
        ]
    )
    rows += [[], [], [], [None] * 7 + ["（単位  千人）"], [], []]
    rows.append(
        [
            *pad,
            "        総  人  口   Total population",
            None,
            None,
            "    日 本 人 人 口   Japanese population",
            None,
            None,
            "    外 国 人 人 口   Foreign population",
        ]
    )
    rows += [[], [None] * 7 + ["年      齢"]]
    rows.append([*pad, *["男 女 計", "男", "女"] * 3])
    rows += [[], [], [], []]
    t = [jinsui_pop(year, "total", s) for s in ("both", "male", "female")]
    j = [jinsui_pop(year, "japanese", s) for s in ("both", "male", "female")]
    f = [a - b for a, b in zip(t, j, strict=True)]
    rows.append(["00100", " ", " ", "01", None, None, None, "総     数", "Total", *t, *j, *f])
    rows.append(["00100", " ", " ", "01", None, None, None, "    0  歳", "years old"] + [9] * 9)
    return rows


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


@pytest.fixture
def zfx() -> SimpleNamespace:
    """Builders for e-Stat 在留外国人統計 第 1 表."""
    return SimpleNamespace(
        total=zairyu_total,
        wide_sheet=zairyu_wide_sheet,
        long_sheet=zairyu_long_sheet,
        books=zairyu_books,
    )
