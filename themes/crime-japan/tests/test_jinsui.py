"""e-Stat 人口推計（総人口・日本人人口の年次系列）: sheets shaped like the real files."""

from types import SimpleNamespace

import pytest

from theme_crime_japan import jinsui


def parse_all(jfx: SimpleNamespace) -> list[dict[str, object]]:
    return [r for key, sheets in jfx.books().items() for r in jinsui.parse(key, sheets)]


def pick(rows: list[dict[str, object]], year: int, group: str, sex: str = "both") -> object:
    hit = [r for r in rows if (r["year"], r["group"], r["sex"]) == (year, group, sex)]
    assert len(hit) == 1, hit
    return hit[0]["population_thousand"]


def test_urls_and_raw_names() -> None:
    assert jinsui.tables() == ("t1_1920_2000", "t1_2000_2020", "t5_2020_2024", "t1_2025")
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert jinsui.url("t1_1920_2000") == base + "000000090261&fileKind=0"
    assert jinsui.url("t1_2000_2020") == base + "000013168601&fileKind=4"
    assert jinsui.url("t5_2020_2024") == base + "000040268859&fileKind=0"
    assert jinsui.url("t1_2025") == base + "000040526742&fileKind=4"
    assert jinsui.raw_name("t1_2025") == "t1_2025.xlsx"


def test_long_table_gives_total_and_japanese_population_by_sex(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t1_1920_2000", jfx.books()["t1_1920_2000"])

    assert tuple(rows[0]) == jinsui.COLUMNS
    assert {r["year"] for r in rows} == set(range(1946, 2001))
    assert len(rows) == 55 * 6
    assert pick(rows, 1990, "total") == jfx.pop(1990)
    assert pick(rows, 1990, "japanese", "female") == jfx.pop(1990, "japanese", "female")
    assert rows[0]["iso3"] == "JPN" and rows[0]["source"] == "estat_jinsui"
    assert rows[0]["file"] == "t1_1920_2000"


def test_long_table_keeps_years_without_an_estimate_as_null(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t1_1920_2000", jfx.books()["t1_1920_2000"])

    assert pick(rows, 1949, "japanese") is None  # 「－」
    assert pick(rows, 1950, "japanese") == jfx.pop(1950, "japanese")


def test_long_table_marks_the_years_without_okinawa(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t1_1920_2000", jfx.books()["t1_1920_2000"])
    flag = {r["year"]: r["excludes_okinawa"] for r in rows}

    assert [flag[y] for y in (1946, 1971, 1972)] == [True, True, False]


def test_long_table_without_the_okinawa_note_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = {"第1表": jfx.t1_sheet(range(1946, 2001), japanese_from=1950)}

    with pytest.raises(ValueError, match="note"):
        jinsui.parse("t1_1920_2000", sheets)


def test_second_long_table_reads_both_sheet_layouts(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t1_2000_2020", jfx.books()["t1_2000_2020"])

    assert {r["year"] for r in rows} == set(range(2000, 2021))
    assert len(rows) == 21 * 6  # 2015 年は 2 シートにあり、同じ値なので 1 回だけ
    assert pick(rows, 2020, "japanese", "male") == jfx.pop(2020, "japanese", "male")
    assert not any(r["excludes_okinawa"] for r in rows)


def test_sheets_that_disagree_on_a_shared_year_are_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.books()["t1_2000_2020"]
    sheets["2015年～2020年"][10][2] += 5

    with pytest.raises(ValueError, match="2015"):
        jinsui.parse("t1_2000_2020", sheets)


def test_sexes_that_do_not_add_up_are_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.books()["t1_2000_2020"]
    sheets["2000年～2015年"][12][4] += 2  # 千人単位の丸め（±1）を超える

    with pytest.raises(ValueError, match="男 \\+ 女"):
        jinsui.parse("t1_2000_2020", sheets)


def test_a_gap_in_the_years_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.books()["t1_2000_2020"]
    del sheets["2000年～2015年"][14]

    with pytest.raises(ValueError, match="not consecutive"):
        jinsui.parse("t1_2000_2020", sheets)


def test_an_unknown_text_cell_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.books()["t1_2000_2020"]
    sheets["2000年～2015年"][12][3] = "x"

    with pytest.raises(ValueError, match="non-integer"):
        jinsui.parse("t1_2000_2020", sheets)


def test_prefecture_table_gives_the_national_rows_only(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t5_2020_2024", jfx.books()["t5_2020_2024"])

    assert len(rows) == 5 * 6
    assert pick(rows, 2024, "total") == jfx.pop(2024)
    assert pick(rows, 2021, "japanese", "male") == jfx.pop(2021, "japanese", "male")


def test_prefecture_table_with_a_changed_header_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.books()["t5_2020_2024"]
    sheets["第５表"][6][9] = "地域コード"

    with pytest.raises(ValueError, match="header"):
        jinsui.parse("t5_2020_2024", sheets)


def test_age_table_gives_the_total_row_of_its_year(jfx: SimpleNamespace) -> None:
    rows = jinsui.parse("t1_2025", jfx.books()["t1_2025"])

    assert len(rows) == 6 and {r["year"] for r in rows} == {2025}
    assert pick(rows, 2025, "total") == jfx.pop(2025)
    assert pick(rows, 2025, "japanese", "female") == jfx.pop(2025, "japanese", "female")


def test_age_table_of_another_year_is_rejected(jfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="2025"):
        jinsui.parse("t1_2025", {"第１表": jfx.age_sheet(2024)})


# ---- panel rows -------------------------------------------------------------------------


def test_panel_rows_have_one_population_per_year_and_group(jfx: SimpleNamespace) -> None:
    rows, notes = jinsui.build_panel_rows(parse_all(jfx))

    total = [r for r in rows if r["group"] == "total"]
    japanese = [r for r in rows if r["group"] == "japanese"]
    assert [r["year"] for r in total] == list(range(1946, 2026))
    assert [r["year"] for r in japanese] == list(range(1950, 2026))  # 欠損の年は行を作らない
    assert {(r["iso3"], r["unit"], r["category"], r["metric"], r["source"]) for r in rows} == {
        ("JPN", "national", "all", "population", "estat_jinsui")
    }
    assert total[0]["value"] == jfx.pop(1946) * 1000
    assert notes == []


def test_panel_rows_stop_when_files_disagree_on_a_shared_year(jfx: SimpleNamespace) -> None:
    staged = parse_all(jfx)
    for r in staged:
        if (r["file"], r["year"], r["group"], r["sex"]) == ("t5_2020_2024", 2020, "total", "both"):
            r["population_thousand"] = 1

    with pytest.raises(ValueError, match="2020"):
        jinsui.build_panel_rows(staged)


def test_panel_rows_stop_when_a_year_is_missing(jfx: SimpleNamespace) -> None:
    staged = [r for r in parse_all(jfx) if r["file"] != "t5_2020_2024"]

    with pytest.raises(ValueError, match="not consecutive"):
        jinsui.build_panel_rows(staged)


# ---- 年齢（各歳）× 男女別 総人口（2016–2025 年）----------------------------------------------


def age_pick(rows: list[dict[str, object]], year: int, age: int, sex: str) -> object:
    hit = [r for r in rows if (r["year"], r["age"], r["sex"]) == (year, age, sex)]
    assert len(hit) == 1, hit
    return hit[0]["population_thousand"]


def test_age_files_and_urls() -> None:
    assert jinsui.age_tables() == (
        *("t4_2000_2020", "age_2021", "age_2022", "age_2023", "age_2024", "t1_2025"),
    )
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert jinsui.url("t4_2000_2020") == base + "000013168604&fileKind=4"
    assert jinsui.url("age_2021") == base + "000032191042&fileKind=0"
    assert jinsui.url("age_2022") == base + "000040045487&fileKind=0"
    assert jinsui.url("age_2023") == base + "000040166025&fileKind=0"
    assert jinsui.url("age_2024") == base + "000040268910&fileKind=0"
    assert jinsui.raw_name("age_2024") == "age_2024.xlsx"
    # 2025 年は総人口の系列と同じファイル（raw も同じ）
    assert jinsui.url("t1_2025") == base + "000040526742&fileKind=4"
    assert jinsui.tables() == ("t1_1920_2000", "t1_2000_2020", "t5_2020_2024", "t1_2025")


def test_long_age_table_gives_2016_to_2020_by_single_year_and_sex(jfx: SimpleNamespace) -> None:
    rows, totals = jinsui.parse_age("t4_2000_2020", jfx.age_books()["t4_2000_2020"])

    assert (
        tuple(rows[0])
        == jinsui.AGE_COLUMNS
        == (*("iso3", "year", "age", "sex", "population_thousand", "file", "source"),)
    )
    assert {r["year"] for r in rows} == set(range(2016, 2021))  # 2015 年は読まない
    assert len(rows) == 5 * 101 * 2
    assert [r["age"] for r in rows[:202:2]] == list(range(101))
    assert {r["sex"] for r in rows} == {"male", "female"}
    assert age_pick(rows, 2018, 0, "male") == jfx.age_pop(2018, 0, "male")
    assert age_pick(rows, 2020, 100, "female") == jfx.age_pop(2020, 100, "female")  # 100 歳以上
    assert {(r["iso3"], r["file"], r["source"]) for r in rows} == {
        ("JPN", "t4_2000_2020", "estat_jinsui")
    }
    assert totals[(2016, "both")] == jfx.pop(2016)
    assert totals[(2020, "female")] == jfx.pop(2020, "total", "female")
    assert set(totals) == {(y, s) for y in range(2016, 2021) for s in ("both", "male", "female")}


@pytest.mark.parametrize("year", [2021, 2024])
def test_annual_db_table_gives_its_year(jfx: SimpleNamespace, year: int) -> None:
    rows, totals = jinsui.parse_age(f"age_{year}", jfx.age_books()[f"age_{year}"])

    assert len(rows) == 101 * 2 and {r["year"] for r in rows} == {year}
    assert age_pick(rows, year, 17, "female") == jfx.age_pop(year, 17, "female")
    assert age_pick(rows, year, 100, "male") == jfx.age_pop(year, 100, "male")
    assert totals == {
        (year, sex): jfx.pop(year, "total", sex) for sex in ("both", "male", "female")
    }


def test_2025_table_gives_every_age_across_the_page_break(jfx: SimpleNamespace) -> None:
    rows, totals = jinsui.parse_age("t1_2025", jfx.age_books()["t1_2025"])

    assert [r["age"] for r in rows if r["sex"] == "male"] == list(range(101))
    assert age_pick(rows, 2025, 49, "male") == jfx.age_pop(2025, 49, "male")
    assert age_pick(rows, 2025, 50, "female") == jfx.age_pop(2025, 50, "female")
    assert totals[(2025, "both")] == jfx.pop(2025)
    assert {r["file"] for r in rows} == {"t1_2025"}


def test_age_parse_is_not_defined_for_the_other_files(jfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="t5_2020_2024"):
        jinsui.parse_age("t5_2020_2024", jfx.books()["t5_2020_2024"])


def test_ages_may_differ_from_the_total_by_rounding_only(jfx: SimpleNamespace) -> None:
    # 各歳は千人単位に丸めてあるので、和は総数とわずかにずれる（実ファイルで最大 8）
    sheets = jfx.age_books()["age_2022"]
    sheets["第１表"][20][10] += jinsui.AGE_SUM_TOLERANCE  # 男女計
    sheets["第１表"][20][11] += jinsui.AGE_SUM_TOLERANCE  # 男
    rows, _ = jinsui.parse_age("age_2022", sheets)
    assert len(rows) == 202

    sheets["第１表"][20][10] += 1
    sheets["第１表"][20][11] += 1
    with pytest.raises(ValueError, match="年齢の和"):
        jinsui.parse_age("age_2022", sheets)


def test_an_age_whose_sexes_do_not_add_up_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.age_books()["t4_2000_2020"]
    sheets[jfx.T4_SHEET][30][5] += 2  # 2016 年 男女計、17 歳

    with pytest.raises(ValueError, match="男 \\+ 女"):
        jinsui.parse_age("t4_2000_2020", sheets)


@pytest.mark.parametrize("key", ["t4_2000_2020", "age_2023", "t1_2025"])
def test_a_missing_age_is_rejected(jfx: SimpleNamespace, key: str) -> None:
    sheets = jfx.age_books()[key]
    name = jfx.T4_SHEET if key == "t4_2000_2020" else "第１表"
    sheets[name] = [
        r for r in sheets[name] if not {str(c).replace(" ", "") for c in r[:10]} & {"30", "30歳"}
    ]

    with pytest.raises(ValueError, match="age"):
        jinsui.parse_age(key, sheets)


def test_a_top_age_class_other_than_100_and_over_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.age_books()["age_2021"]
    sheets["第１表"][-2][9] = "100歳"

    with pytest.raises(ValueError, match="100 歳以上"):
        jinsui.parse_age("age_2021", sheets)


def test_an_unknown_age_label_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.age_books()["age_2021"]
    sheets["第１表"][15][9] = "5～9歳"

    with pytest.raises(ValueError, match="label"):
        jinsui.parse_age("age_2021", sheets)


def test_a_db_table_of_another_year_or_title_is_rejected(jfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="2021"):
        jinsui.parse_age("age_2021", jfx.age_books()["age_2022"])

    sheets = jfx.age_books()["age_2021"]
    sheets["第１表"][5][8] = "年齢（５歳階級）、男女別人口"
    with pytest.raises(ValueError, match="title"):
        jinsui.parse_age("age_2021", sheets)

    sheets = jfx.age_books()["age_2021"]
    sheets["第１表"][8][11] = "人"
    with pytest.raises(ValueError, match="header"):
        jinsui.parse_age("age_2021", sheets)


def test_a_long_age_table_without_its_sheet_or_years_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.age_books()["t4_2000_2020"]
    del sheets[jfx.T4_SHEET]
    with pytest.raises(ValueError, match="sheet"):
        jinsui.parse_age("t4_2000_2020", sheets)

    with pytest.raises(ValueError, match="2020"):
        jinsui.parse_age("t4_2000_2020", {jfx.T4_SHEET: jfx.t4_sheet(range(2015, 2020))})


def test_a_missing_figure_in_an_age_cell_is_rejected(jfx: SimpleNamespace) -> None:
    sheets = jfx.age_books()["t1_2025"]
    sheets["第１表"][25][10] = "x"

    with pytest.raises(ValueError, match="non-integer"):
        jinsui.parse_age("t1_2025", sheets)


def age_totals(jfx: SimpleNamespace) -> dict[tuple[int, str], int]:
    out: dict[tuple[int, str], int] = {}
    for key, sheets in jfx.age_books().items():
        out |= jinsui.parse_age(key, sheets)[1]
    return out


def test_age_totals_match_the_national_series(jfx: SimpleNamespace) -> None:
    jinsui.check_age_totals(age_totals(jfx), parse_all(jfx))  # no error


def test_age_totals_that_differ_from_the_national_series_are_rejected(
    jfx: SimpleNamespace,
) -> None:
    totals = age_totals(jfx)
    totals[(2019, "male")] += 1

    with pytest.raises(ValueError, match="2019"):
        jinsui.check_age_totals(totals, parse_all(jfx))


def test_age_totals_need_every_year_from_2016_to_2025(jfx: SimpleNamespace) -> None:
    totals = {k: v for k, v in age_totals(jfx).items() if k[0] != 2022}
    with pytest.raises(ValueError, match="2022"):
        jinsui.check_age_totals(totals, parse_all(jfx))

    national = [r for r in parse_all(jfx) if r["year"] != 2023]
    with pytest.raises(ValueError, match="2023"):
        jinsui.check_age_totals(age_totals(jfx), national)


# ---- 都道府県別 総人口（2012–2025 年）--------------------------------------------------------

UNITS = [f"pref:{n:02d}" for n in range(1, 48)]


def test_prefecture_files_urls_and_years() -> None:
    assert jinsui.pref_tables() == ("t5_2000_2020", "t5_2020_2024", "t2_2025")
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert jinsui.url("t5_2000_2020") == base + "000013168605&fileKind=4"
    assert jinsui.url("t2_2025") == base + "000040526975&fileKind=4"
    assert jinsui.raw_name("t2_2025") == "t2_2025.xlsx"
    # 2020–2024 年は総人口の系列と同じファイル（raw も 1 つ）
    assert jinsui.PREF_FILES["t5_2020_2024"].stat_inf_id == jinsui.FILES["t5_2020_2024"].stat_inf_id
    assert [jinsui.PREF_FILES[k].years for k in jinsui.pref_tables()] == [
        tuple(range(2012, 2021)),
        tuple(range(2020, 2025)),
        (2025,),
    ]


@pytest.mark.parametrize(
    ("key", "years"),
    [("t5_2000_2020", range(2012, 2021)), ("t5_2020_2024", range(2020, 2025)), ("t2_2025", [2025])],
)
def test_every_prefecture_layout_gives_47_prefectures_per_year(
    pfx: SimpleNamespace, jfx: SimpleNamespace, key: str, years: range
) -> None:
    rows, totals = jinsui.parse_pref(key, pfx.jinsui_books()[key])

    assert tuple(rows[0]) == jinsui.PREF_COLUMNS
    assert [(r["year"], r["unit"]) for r in rows] == [(y, u) for y in years for u in UNITS]
    for year in years:
        got = [r["population_thousand"] for r in rows if r["year"] == year]
        assert got == pfx.pops(year)
    assert totals == {(key, y): jfx.pop(y) for y in years}
    assert {(r["iso3"], r["file"], r["source"]) for r in rows} == {("JPN", key, "estat_jinsui")}


def test_the_2025_prefecture_table_reads_only_total_population_of_both_sexes(
    pfx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    rows, totals = jinsui.parse_pref("t2_2025", {"第２表": pfx.t2_sheet(2025)})

    assert len(rows) == 47 and totals == {("t2_2025", 2025): jfx.pop(2025)}
    assert rows[0]["population_thousand"] != pfx.pops(2025, "total", "male")[0]
    assert rows[0]["population_thousand"] != pfx.pops(2025, "japanese")[0]


def test_prefectures_may_differ_from_the_national_row_by_rounding_only(
    pfx: SimpleNamespace,
) -> None:
    def book(delta: int) -> dict[str, list[list[object]]]:
        sheets = pfx.jinsui_books()["t5_2020_2024"]
        row = next(r for r in sheets["第５表"] if r[7:10] == ["総人口", "男女計", "13000"])
        row[13 + 2] += delta  # 東京都 2022 年
        return sheets

    assert jinsui.PREF_SUM_TOLERANCE == 8
    rows, _ = jinsui.parse_pref("t5_2020_2024", book(-jinsui.PREF_SUM_TOLERANCE))
    assert len(rows) == 5 * 47
    with pytest.raises(ValueError, match="2022.*全国"):
        jinsui.parse_pref("t5_2020_2024", book(jinsui.PREF_SUM_TOLERANCE + 1))


@pytest.mark.parametrize("key", ["t5_2000_2020", "t5_2020_2024", "t2_2025"])
def test_a_missing_prefecture_is_rejected(pfx: SimpleNamespace, key: str) -> None:
    sheets = pfx.jinsui_books()[key]
    for name, rows in sheets.items():
        sheets[name] = [r for r in rows if not any(str(c).startswith("沖") for c in r if c)]

    with pytest.raises(ValueError, match="pref:47"):
        jinsui.parse_pref(key, sheets)


def test_a_prefecture_whose_code_and_name_disagree_is_rejected(pfx: SimpleNamespace) -> None:
    long = pfx.jinsui_books()["t5_2000_2020"]
    long[pfx.PREF_SHEETS[0]][11][1] = "02"  # 北 海 道
    annual = pfx.jinsui_books()["t5_2020_2024"]
    next(r for r in annual["第５表"] if r[7:10] == ["総人口", "男女計", "01000"])[10] = "青森県"
    single = {"第２表": pfx.t2_sheet()}
    next(r for r in single["第２表"] if len(r) > 8 and r[8] == "01")[9] = "青森県"

    for key, sheets in (("t5_2000_2020", long), ("t5_2020_2024", annual), ("t2_2025", single)):
        with pytest.raises(ValueError, match="does not match"):
            jinsui.parse_pref(key, sheets)


def test_the_two_sheets_of_the_long_prefecture_table_must_agree_on_2015(
    pfx: SimpleNamespace,
) -> None:
    sheets = pfx.jinsui_books()["t5_2000_2020"]
    sheets[pfx.PREF_SHEETS[1]][11][4] += 1  # 北海道 2015 年
    sheets[pfx.PREF_SHEETS[1]][12][4] -= 1  # 青森県 2015 年（和は変えない）

    with pytest.raises(ValueError, match="2015.*pref:01"):
        jinsui.parse_pref("t5_2000_2020", sheets)


def test_a_long_prefecture_table_without_its_sheets_years_or_title_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    books = pfx.jinsui_books()["t5_2000_2020"]
    no_sheet = {k: v for k, v in books.items() if k != pfx.PREF_SHEETS[1]}
    short = {**books, pfx.PREF_SHEETS[1]: pfx.t5long_sheet(range(2015, 2020), era=False)}
    swapped = {**books, pfx.PREF_SHEETS[0]: books["日本人人口（2000年～2015年）"]}
    gap = {**books, pfx.PREF_SHEETS[0]: pfx.t5long_sheet(range(2000, 2016), era=True)}
    gap[pfx.PREF_SHEETS[0]][8][10] = 2005  # 2006 年の列

    with pytest.raises(ValueError, match="not found"):
        jinsui.parse_pref("t5_2000_2020", no_sheet)
    with pytest.raises(ValueError, match="2020"):
        jinsui.parse_pref("t5_2000_2020", short)
    with pytest.raises(ValueError, match="title"):
        jinsui.parse_pref("t5_2000_2020", swapped)
    with pytest.raises(ValueError, match="consecutive"):
        jinsui.parse_pref("t5_2000_2020", gap)


def test_a_missing_figure_or_an_unknown_row_in_a_prefecture_table_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    long = pfx.jinsui_books()["t5_2000_2020"]
    long[pfx.PREF_SHEETS[0]][20][16] = "－"  # 2012 年
    odd = pfx.jinsui_books()["t5_2000_2020"]
    odd[pfx.PREF_SHEETS[0]].insert(30, [None, "99", "某 県", "X", *[1] * 16])
    single = {"第２表": pfx.t2_sheet()}
    next(r for r in single["第２表"] if len(r) > 8 and r[8] == "05")[12] = None

    with pytest.raises(ValueError, match="non-integer"):
        jinsui.parse_pref("t5_2000_2020", long)
    with pytest.raises(ValueError, match="prefecture"):
        jinsui.parse_pref("t5_2000_2020", odd)
    with pytest.raises(ValueError, match="non-integer"):
        jinsui.parse_pref("t2_2025", single)


def test_the_2025_prefecture_table_of_another_year_or_without_its_block_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    no_block = [r for r in pfx.t2_sheet() if "総　人　口　　　　男　女　計" not in r]

    with pytest.raises(ValueError, match="2025年10月1日現在"):
        jinsui.parse_pref("t2_2025", {"第２表": pfx.t2_sheet(2024)})
    with pytest.raises(ValueError, match="総人口・男女計"):
        jinsui.parse_pref("t2_2025", {"第２表": no_block})
    with pytest.raises(ValueError, match="not a file"):
        jinsui.parse_pref("t1_2025", {"第２表": pfx.t2_sheet()})


def parse_all_pref(
    pfx: SimpleNamespace,
) -> tuple[list[dict[str, object]], dict[tuple[str, int], int]]:
    rows: list[dict[str, object]] = []
    totals: dict[tuple[str, int], int] = {}
    for key, sheets in pfx.jinsui_books().items():
        new_rows, new_totals = jinsui.parse_pref(key, sheets)
        rows += new_rows
        totals |= new_totals
    return rows, totals


def test_merged_prefecture_rows_have_one_row_per_year_and_prefecture(
    pfx: SimpleNamespace,
) -> None:
    rows, _ = parse_all_pref(pfx)

    merged = jinsui.merge_pref(rows)

    assert [(r["year"], r["unit"]) for r in merged] == [
        (y, u) for y in range(2012, 2026) for u in UNITS
    ]
    # 重複年（2020 年）は総人口の系列と同じく後のファイルの行を採る
    assert {r["file"] for r in merged if r["year"] == 2020} == {"t5_2020_2024"}
    assert {r["file"] for r in merged if r["year"] == 2019} == {"t5_2000_2020"}
    assert merged == jinsui.merge_pref(list(reversed(rows)))


def test_files_that_disagree_on_a_shared_prefecture_year_are_rejected(
    pfx: SimpleNamespace,
) -> None:
    rows, _ = parse_all_pref(pfx)
    first = next(r for r in rows if (r["year"], r["unit"]) == (2020, "pref:13"))
    first["population_thousand"] = int(str(first["population_thousand"])) + 3
    other = next(r for r in rows if (r["year"], r["unit"]) == (2020, "pref:27"))
    other["population_thousand"] = int(str(other["population_thousand"])) - 1

    with pytest.raises(ValueError, match=r"2020 pref:13.*2020 pref:27"):
        jinsui.merge_pref(rows)


def test_merged_prefecture_rows_need_every_year_and_prefecture(pfx: SimpleNamespace) -> None:
    rows, _ = parse_all_pref(pfx)

    with pytest.raises(ValueError, match="2025"):
        jinsui.merge_pref([r for r in rows if r["year"] != 2025])
    with pytest.raises(ValueError, match="2013"):
        jinsui.merge_pref([r for r in rows if (r["year"], r["unit"]) != (2013, "pref:31")])


def test_prefecture_tables_match_the_national_series(
    pfx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    _, totals = parse_all_pref(pfx)
    national = parse_all(jfx)

    jinsui.check_pref_national(totals, national)  # does not raise

    with pytest.raises(ValueError, match="2018"):
        jinsui.check_pref_national({**totals, ("t5_2000_2020", 2018): 1}, national)
    with pytest.raises(ValueError, match="2025"):
        jinsui.check_pref_national({k: v for k, v in totals.items() if k[1] != 2025}, national)
    with pytest.raises(ValueError, match="2012"):
        jinsui.check_pref_national(totals, [r for r in national if r["year"] != 2012])
