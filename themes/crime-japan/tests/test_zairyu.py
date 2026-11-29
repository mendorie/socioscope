"""e-Stat 在留外国人統計 第 1 表（各年末の在留外国人数）: sheets shaped like the real files."""

from types import SimpleNamespace

import pytest

from theme_crime_japan import zairyu


def test_urls_and_raw_names() -> None:
    assert zairyu.years() == tuple(range(2012, 2026))
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert zairyu.url(2012) == base + "000021315227&fileKind=0"
    assert zairyu.url(2020) == base + "000032104290&fileKind=4"
    assert zairyu.url(2025) == base + "000040472260&fileKind=0"
    assert zairyu.raw_name(2012) == "zairyu_2012_12.xlsx"


@pytest.mark.parametrize("year", [2012, 2018, 2019, 2021, 2022, 2023, 2025])
def test_every_layout_gives_the_year_end_total(zfx: SimpleNamespace, year: int) -> None:
    row = zairyu.parse(year, zfx.books()[year])

    assert tuple(row) == zairyu.COLUMNS
    assert row["year"] == year and row["foreign_residents"] == zfx.total(year)
    assert row["iso3"] == "JPN" and row["as_of"] == f"{year}-12-31"
    assert row["source"] == "estat_zairyu"


def test_a_region_subtotal_labelled_with_the_region_name_is_accepted(zfx: SimpleNamespace) -> None:
    # 2023 年末の表はオセアニアの小計行の「国籍・地域」が「総数」でなく「オセアニア」
    sheets = zfx.long_sheet(2023, mislabel="オセアニア")

    assert zairyu.parse(2023, sheets)["foreign_residents"] == zfx.total(2023)


@pytest.mark.parametrize("year", [2015, 2020, 2022, 2024])
def test_a_total_that_is_not_the_sum_of_the_regions_is_rejected(
    zfx: SimpleNamespace, year: int
) -> None:
    sheets = zfx.books()[year]
    rows = next(iter(sheets.values()))
    target = next(
        r for r in rows if r and str(r[0]).replace("　", "") == "総数" or r[1:3] == ["総数", "総数"]
    )
    target[-3 if year <= 2021 else -1] += 1

    with pytest.raises(ValueError, match="地域"):
        zairyu.parse(year, sheets)


@pytest.mark.parametrize("year", [2015, 2024])
def test_a_table_without_one_region_is_rejected(zfx: SimpleNamespace, year: int) -> None:
    sheets = zfx.books()[year]
    name = next(iter(sheets))
    sheets[name] = [
        r for r in sheets[name] if "アフリカ" not in "".join(map(str, r)).replace(" ", "")
    ]

    with pytest.raises(ValueError, match="アフリカ"):
        zairyu.parse(year, sheets)


@pytest.mark.parametrize("year", [2015, 2020, 2022, 2024])
def test_a_table_of_another_year_is_rejected(zfx: SimpleNamespace, year: int) -> None:
    with pytest.raises(ValueError, match=str(year)):
        zairyu.parse(year, zfx.books()[year - 1 if year != 2022 else 2023])


def test_a_long_table_for_june_is_rejected(zfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="12月末"):
        zairyu.parse(2024, zfx.long_sheet(2024, period="令和6年6月末"))


def test_a_changed_header_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.long_sheet(2024)
    next(iter(sheets.values()))[3][2] = "国籍"

    with pytest.raises(ValueError, match="header"):
        zairyu.parse(2024, sheets)


def test_a_non_integer_total_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.wide_sheet(2016, blank_col=True)
    next(iter(sheets.values()))[6][2] = "-"

    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse(2016, sheets)


# ---- panel rows -------------------------------------------------------------------------


def staged(zfx: SimpleNamespace) -> list[dict[str, object]]:
    return [zairyu.parse(year, sheets) for year, sheets in zfx.books().items()]


def test_panel_rows_are_the_foreign_resident_population_by_year(zfx: SimpleNamespace) -> None:
    rows, notes = zairyu.build_panel_rows(staged(zfx))

    assert [r["year"] for r in rows] == list(range(2012, 2026))
    assert {
        (r["iso3"], r["unit"], r["category"], r["group"], r["metric"], r["source"]) for r in rows
    } == {("JPN", "national", "all", "foreign_resident", "population", "estat_zairyu")}
    assert rows[0]["value"] == zfx.total(2012)
    assert notes == []


def test_panel_rows_stop_when_a_year_is_missing(zfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="not consecutive"):
        zairyu.build_panel_rows([r for r in staged(zfx) if r["year"] != 2019])


def test_panel_rows_stop_on_a_repeated_year(zfx: SimpleNamespace) -> None:
    rows = staged(zfx)

    with pytest.raises(ValueError, match="2012"):
        zairyu.build_panel_rows([*rows, rows[0]])


# ---- 年齢 × 男女別（第 2 表／第 3 表、2016–2025 年末）---------------------------------------


def age_pick(rows: list[dict[str, object]], label: str, sex: str) -> object:
    hit = [r for r in rows if (r["age_label"], r["sex"]) == (label, sex)]
    assert len(hit) == 1, hit
    return hit[0]["foreign_residents"]


def total_of(rows: list[dict[str, object]]) -> int:
    return sum(int(str(r["foreign_residents"])) for r in rows)


def test_age_files_and_urls() -> None:
    assert zairyu.age_years() == tuple(range(2016, 2026))
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    ids = {
        2016: "000031557947&fileKind=0",
        2017: "000031669226&fileKind=0",
        2018: "000031832811&fileKind=0",
        2019: "000031964916&fileKind=0",
        2020: "000032104292&fileKind=4",
        2021: "000032213274&fileKind=4",
        2022: "000040068660&fileKind=0",
        2023: "000040186954&fileKind=0",
        2024: "000040292369&fileKind=0",
        2025: "000040472263&fileKind=0",
    }
    assert {y: zairyu.age_url(y) for y in zairyu.age_years()} == {
        y: base + tail for y, tail in ids.items()
    }
    assert zairyu.age_raw_name(2016) == "zairyu_age_2016_12.xlsx"


@pytest.mark.parametrize("year", [2016, 2018, 2019, 2021])
def test_wide_age_table_gives_single_years_by_sex(zfx: SimpleNamespace, year: int) -> None:
    rows = zairyu.parse_age(year, zfx.age_books()[year])
    counts = zfx.age_counts(year, 82 if year == 2016 else 81, other=False)

    assert (
        tuple(rows[0])
        == zairyu.AGE_COLUMNS
        == (
            *("iso3", "year", "as_of", "age_lo", "age_hi", "age_label", "sex"),
            *("foreign_residents", "file", "source"),
        )
    )
    assert len(rows) == (82 if year == 2016 else 81) * 2
    assert {r["sex"] for r in rows} == {"male", "female"}  # この様式に「その他」は無い
    first, last = rows[0], [r for r in rows if r["age_label"] == "80+"][0]
    assert (first["age_lo"], first["age_hi"], first["age_label"]) == (0, 0, "0")
    assert (last["age_lo"], last["age_hi"]) == (80, None)
    assert age_pick(rows, "17", "male") == counts["male"][17]
    assert age_pick(rows, "80+", "female") == counts["female"][80]
    assert total_of(rows) == zfx.total(year)
    assert {(r["iso3"], r["year"], r["as_of"], r["source"]) for r in rows} == {
        ("JPN", year, f"{year}-12-31", "estat_zairyu")
    }
    assert {r["file"] for r in rows} == {zairyu.AGE_FILES[year].stat_inf_id}


def test_unknown_age_is_kept_as_its_own_row(zfx: SimpleNamespace) -> None:
    rows = zairyu.parse_age(2017, zfx.age_books()[2017])
    unknown = [r for r in rows if r["age_label"] == "unknown"]

    assert [(r["age_lo"], r["age_hi"], r["sex"]) for r in unknown] == [
        (None, None, "male"),
        (None, None, "female"),
    ]
    assert unknown[0]["foreign_residents"] == zfx.age_counts(2017, 82, other=False)["male"][81]
    assert not [r for r in zairyu.parse_age(2018, zfx.age_books()[2018]) if r["age_lo"] is None]


@pytest.mark.parametrize("year", [2022, 2023, 2025])
def test_long_age_table_gives_five_year_bands_by_sex(zfx: SimpleNamespace, year: int) -> None:
    rows = zairyu.parse_age(year, zfx.age_books()[year])
    counts = zfx.age_counts(year, 17, other=True)

    assert len(rows) == 17 * 3
    # 「０～４歳」（全角）も「0～4歳」も同じ表記に正規化する
    assert [r["age_label"] for r in rows[::3]] == [
        *(f"{lo}-{lo + 4}" for lo in range(0, 80, 5)),
        "80+",
    ]
    assert [(r["age_lo"], r["age_hi"]) for r in rows[:6:3]] == [(0, 4), (5, 9)]
    assert (rows[-1]["age_lo"], rows[-1]["age_hi"], rows[-1]["sex"]) == (80, None, "other")
    assert age_pick(rows, "10-14", "male") == counts["male"][2]
    assert age_pick(rows, "0-4", "other") == counts["other"][0]
    assert sum(int(str(r["foreign_residents"])) for r in rows if r["sex"] == "other") == zfx.OTHER
    assert total_of(rows) == zfx.total(year)
    assert {r["as_of"] for r in rows} == {f"{year}-12-31"}


@pytest.mark.parametrize("year", [2016, 2020])
def test_wide_ages_that_do_not_add_up_to_the_total_are_rejected(
    zfx: SimpleNamespace, year: int
) -> None:
    sheets = zfx.age_books()[year]
    next(iter(sheets.values()))[5][40] += 1

    with pytest.raises(ValueError, match="年齢の和"):
        zairyu.parse_age(year, sheets)


def test_wide_total_that_is_not_male_plus_female_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.age_books()[2020]
    next(iter(sheets.values()))[5][1] += 1

    with pytest.raises(ValueError, match="男 \\+ 女"):
        zairyu.parse_age(2020, sheets)


def test_long_ages_that_do_not_add_up_are_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.age_books()[2024]
    rows = next(iter(sheets.values()))
    target = next(r for r in rows if r[1:5] == ["総数", "総数", "20～24歳", "男"])
    target[5] += 1
    with pytest.raises(ValueError, match="男 \\+ 女"):
        zairyu.parse_age(2024, sheets)

    next(r for r in rows if r[1:5] == ["総数", "総数", "20～24歳", "計"])[5] += 1
    with pytest.raises(ValueError, match="年齢の和"):
        zairyu.parse_age(2024, sheets)


def test_a_missing_age_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.age_books()[2024]
    name = next(iter(sheets))
    sheets[name] = [r for r in sheets[name] if r[3:4] != ["20～24歳"]]
    with pytest.raises(ValueError, match="age"):
        zairyu.parse_age(2024, sheets)

    sheets = zfx.age_books()[2019]
    head = next(iter(sheets.values()))[3]
    head[4 + 2 * 30] = "３１歳"
    with pytest.raises(ValueError, match="age"):
        zairyu.parse_age(2019, sheets)


def test_an_unknown_age_or_sex_label_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.age_books()[2025]
    next(r for r in next(iter(sheets.values())) if r[3:4] == ["80歳以上"])[3] = "高齢"
    with pytest.raises(ValueError, match="label"):
        zairyu.parse_age(2025, sheets)

    sheets = zfx.age_books()[2025]
    next(r for r in next(iter(sheets.values())) if r[4:5] == ["その他"])[4] = "不明"
    with pytest.raises(ValueError, match="性別"):
        zairyu.parse_age(2025, sheets)

    sheets = zfx.age_books()[2018]
    next(iter(sheets.values()))[4][9] = "計"
    with pytest.raises(ValueError, match="header"):
        zairyu.parse_age(2018, sheets)


@pytest.mark.parametrize("year", [2017, 2021, 2022, 2024])
def test_an_age_table_of_another_year_is_rejected(zfx: SimpleNamespace, year: int) -> None:
    with pytest.raises(ValueError, match=str(year)):
        zairyu.parse_age(year, zfx.age_books()[year - 1 if year != 2022 else 2023])


def test_another_table_of_the_same_year_is_rejected(zfx: SimpleNamespace) -> None:
    # 第 1 表（在留資格別）を年齢の表として読まない
    with pytest.raises(ValueError, match="2020"):
        zairyu.parse_age(2020, zfx.books()[2020])
    with pytest.raises(ValueError, match="header"):
        zairyu.parse_age(2024, zfx.books()[2024])

    sheets = zfx.age_books()[2024]
    next(iter(sheets.values()))[2][1] = "国籍・地域別　年齢・性別　在留外国人"
    with pytest.raises(ValueError, match="title"):
        zairyu.parse_age(2024, sheets)


def test_a_long_age_table_for_june_is_rejected(zfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="12月末"):
        zairyu.parse_age(2024, zfx.age_long_sheet(2024, period="令和6年6月末"))


def test_a_non_integer_age_cell_is_rejected(zfx: SimpleNamespace) -> None:
    sheets = zfx.age_books()[2019]
    next(iter(sheets.values()))[5][10] = "-"

    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_age(2019, sheets)


def test_age_rows_match_the_year_end_total(zfx: SimpleNamespace) -> None:
    rows = zairyu.parse_age(2023, zfx.age_books()[2023])

    zairyu.check_age_total(rows, zairyu.parse(2023, zfx.books()[2023]))  # no error


def test_age_rows_that_differ_from_the_year_end_total_are_rejected(zfx: SimpleNamespace) -> None:
    rows = zairyu.parse_age(2023, zfx.age_books()[2023])
    national = zairyu.parse(2023, zfx.books()[2023])
    national["foreign_residents"] = zfx.total(2023) + 1

    with pytest.raises(ValueError, match="2023"):
        zairyu.check_age_total(rows, national)
    with pytest.raises(ValueError, match="2023"):
        zairyu.check_age_total(rows, zairyu.parse(2024, zfx.books()[2024]))


# ---- 都道府県別 在留外国人数（2012–2025 年末）------------------------------------------------


def parse_pref(pfx: SimpleNamespace, fx: SimpleNamespace, year: int) -> list[dict[str, object]]:
    sheets = pfx.zairyu_books()[year]
    if zairyu.PREF_FILES[year].layout == "table_data":
        return zairyu.parse_pref_table_data(year, fx.xlsx_bytes(sheets))
    return zairyu.parse_pref(year, sheets)


def test_prefecture_urls_and_raw_names() -> None:
    assert zairyu.pref_years() == tuple(range(2012, 2026))
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert zairyu.pref_url(2012) == base + "000021315232&fileKind=0"
    assert zairyu.pref_url(2020) == base + "000032104295&fileKind=4"
    assert zairyu.pref_url(2021) == base + "000032213255&fileKind=0"
    assert zairyu.pref_url(2023) == base + "000040186955&fileKind=0"
    assert zairyu.pref_url(2025) == base + "000040472265&fileKind=0"
    assert zairyu.pref_raw_name(2025) == "zairyu_pref_2025_12.xlsx"
    assert [zairyu.PREF_FILES[y].layout for y in (2012, 2020, 2021, 2022, 2023, 2024, 2025)] == [
        *["wide"] * 2,
        *["city"] * 3,
        *["table_data"] * 2,
    ]
    assert not set(f.stat_inf_id for f in zairyu.PREF_FILES.values()) & set(
        f.stat_inf_id for f in (*zairyu.FILES.values(), *zairyu.AGE_FILES.values())
    )


@pytest.mark.parametrize("year", [2012, 2019, 2020, 2021, 2023, 2025])
def test_every_prefecture_layout_gives_47_prefectures_and_the_unknown_row(
    pfx: SimpleNamespace, fx: SimpleNamespace, year: int
) -> None:
    rows = parse_pref(pfx, fx, year)

    assert tuple(rows[0]) == zairyu.PREF_COLUMNS
    assert [r["unit"] for r in rows] == [f"pref:{n:02d}" for n in range(1, 48)] + ["unknown"]
    assert [r["foreign_residents"] for r in rows] == [*pfx.counts(year), pfx.UNKNOWN]
    assert {(r["iso3"], r["year"], r["as_of"], r["source"]) for r in rows} == {
        ("JPN", year, f"{year}-12-31", "estat_zairyu")
    }
    assert {r["file"] for r in rows} == {zairyu.PREF_FILES[year].stat_inf_id}
    assert sum(int(str(r["foreign_residents"])) for r in rows) == pfx.total_of(year)


def test_prefecture_parse_is_deterministic(pfx: SimpleNamespace, fx: SimpleNamespace) -> None:
    assert parse_pref(pfx, fx, 2025) == parse_pref(pfx, fx, 2025)
    assert parse_pref(pfx, fx, 2021) == parse_pref(pfx, fx, 2021)


def only_rows(sheets: dict[str, list[list[object]]]) -> list[list[object]]:
    return next(iter(sheets.values()))


def test_a_wide_prefecture_table_whose_rows_do_not_add_up_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    sheets = pfx.wide_sheet(2015, name_col=True)
    only_rows(sheets)[5][2] += 1  # 北海道

    with pytest.raises(ValueError, match="総数"):
        zairyu.parse_pref(2015, sheets)


def test_a_wide_prefecture_table_with_a_missing_or_repeated_prefecture_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    missing = pfx.wide_sheet(2020, name_col=False)
    del only_rows(missing)[6]  # 青森県
    twice = pfx.wide_sheet(2020, name_col=False)
    only_rows(twice)[6][0] = "北海道"

    with pytest.raises(ValueError, match="pref:02"):
        zairyu.parse_pref(2020, missing)
    with pytest.raises(ValueError, match="twice"):
        zairyu.parse_pref(2020, twice)


def test_a_wide_prefecture_table_without_the_unknown_row_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    sheets = pfx.wide_sheet(2020, name_col=False)
    rows = only_rows(sheets)
    rows[4][1] -= pfx.UNKNOWN  # 総数は都道府県の和に合わせておく
    del rows[5 + 47]

    with pytest.raises(ValueError, match="未定・不詳"):
        zairyu.parse_pref(2020, sheets)


def test_a_wide_prefecture_table_with_an_unknown_row_label_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    sheets = pfx.wide_sheet(2020, name_col=False)
    only_rows(sheets)[10][0] = "関東"

    with pytest.raises(ValueError, match="prefecture"):
        zairyu.parse_pref(2020, sheets)


def test_a_prefecture_table_of_another_year_or_title_is_rejected(pfx: SimpleNamespace) -> None:
    retitled = pfx.wide_sheet(2020, name_col=False)
    only_rows(retitled)[1][0] = "第４表　都道府県別　在留資格別　在留外国人"
    city = pfx.city_sheet(2021)
    only_rows(city)[0][0] = "第３表　市区町村別　在留資格別　在留外国人"

    with pytest.raises(ValueError, match="2019"):
        zairyu.parse_pref(2019, pfx.wide_sheet(2020, name_col=False))
    with pytest.raises(ValueError, match="title"):
        zairyu.parse_pref(2020, retitled)
    with pytest.raises(ValueError, match="2022"):
        zairyu.parse_pref(2022, pfx.city_sheet(2021))
    with pytest.raises(ValueError, match="title"):
        zairyu.parse_pref(2021, city)
    with pytest.raises(ValueError, match="2020"):  # 様式が年に合わない
        zairyu.parse_pref(2020, pfx.city_sheet(2020))


def test_a_missing_figure_in_a_prefecture_row_is_rejected(pfx: SimpleNamespace) -> None:
    wide = pfx.wide_sheet(2020, name_col=False)
    only_rows(wide)[7][1] = "-"
    city = pfx.city_sheet(2023, plain=True)
    only_rows(city)[2][3] = None

    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_pref(2020, wide)
    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_pref(2023, city)


def test_a_city_table_reads_only_the_prefecture_rows(pfx: SimpleNamespace) -> None:
    sheets = pfx.city_sheet(2022)
    rows = only_rows(sheets)
    rows[4][2] += 1_000  # 某市（北海道）: 市区町村の行は読まない

    assert zairyu.parse_pref(2022, sheets) == zairyu.parse_pref(2022, pfx.city_sheet(2022))


def test_a_city_table_whose_prefectures_do_not_add_up_to_its_total_is_rejected(
    pfx: SimpleNamespace,
) -> None:
    sheets = pfx.city_sheet(2021)
    only_rows(sheets)[3][2] += 1  # 北海道

    with pytest.raises(ValueError, match="総数"):
        zairyu.parse_pref(2021, sheets)


def test_a_city_table_whose_code_and_name_disagree_is_rejected(pfx: SimpleNamespace) -> None:
    sheets = pfx.city_sheet(2023, plain=True)
    only_rows(sheets)[2][2] = "青森県"  # コードは 01000

    with pytest.raises(ValueError, match="01000"):
        zairyu.parse_pref(2023, sheets)


def test_a_city_table_with_an_unreadable_row_or_header_is_rejected(pfx: SimpleNamespace) -> None:
    odd = pfx.city_sheet(2023, plain=True)
    only_rows(odd)[5][1] = "合計"
    header = pfx.city_sheet(2023, plain=True)
    only_rows(header)[1][3] = "中国"
    missing = pfx.city_sheet(2023, plain=True)
    del only_rows(missing)[2 + 4 * 46]  # 沖縄県

    with pytest.raises(ValueError, match="合計"):
        zairyu.parse_pref(2023, odd)
    with pytest.raises(ValueError, match="header"):
        zairyu.parse_pref(2023, header)
    with pytest.raises(ValueError, match="pref:47"):
        zairyu.parse_pref(2023, missing)


def test_table_data_is_summed_from_the_data_sheet_not_the_pivot(
    pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    sheets = pfx.table_data(2024)
    assert sheets["PVT"][3] == ["01：北海道", 999]  # ピボットのキャッシュ値は実データと違う

    rows = zairyu.parse_pref_table_data(2024, fx.xlsx_bytes(sheets))

    assert rows[0]["unit"] == "pref:01" and rows[0]["foreign_residents"] == pfx.counts(2024)[0]


def test_table_data_of_another_year_or_with_other_sheets_is_rejected(
    pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    extra = {**pfx.table_data(2025), "令和6年12月末": [["x"]]}
    no_data = {"PVT": pfx.table_data(2025)["PVT"]}

    with pytest.raises(ValueError, match="2024"):
        zairyu.parse_pref_table_data(2024, fx.xlsx_bytes(pfx.table_data(2025)))
    with pytest.raises(ValueError, match="sheets"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(extra))
    with pytest.raises(ValueError, match="sheets"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(no_data))
    with pytest.raises(ValueError, match="xlsx"):
        zairyu.parse_pref_table_data(2025, b"PK not a workbook")


def test_table_data_with_a_changed_header_or_bad_row_is_rejected(
    pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    name = "令和7年12月末"
    header = pfx.table_data(2025)
    header[name][0][5], header[name][0][4] = header[name][0][4], header[name][0][5]
    label = pfx.table_data(2025)
    label[name][3][5] = "99：外国"
    value = pfx.table_data(2025)
    value[name][3][6] = "…"
    short = pfx.table_data(2025)
    short[name] = [r for r in short[name] if r[5] != "47：沖縄県"]
    no_unknown = pfx.table_data(2025)
    no_unknown[name] = [r for r in no_unknown[name] if r[5] != "48：未定・不詳"]

    with pytest.raises(ValueError, match="header"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(header))
    with pytest.raises(ValueError, match="prefecture"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(label))
    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(value))
    with pytest.raises(ValueError, match="pref:47"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(short))
    with pytest.raises(ValueError, match="未定・不詳"):
        zairyu.parse_pref_table_data(2025, fx.xlsx_bytes(no_unknown))


def test_table_data_parse_is_not_defined_for_the_other_layouts(
    pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    with pytest.raises(ValueError, match="2020"):
        zairyu.parse_pref_table_data(2020, fx.xlsx_bytes(pfx.zairyu_books()[2020]))
    with pytest.raises(ValueError, match="2025"):
        zairyu.parse_pref(2025, pfx.table_data(2025))


def test_prefecture_rows_match_the_year_end_total(
    pfx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    rows = zairyu.parse_pref(2020, pfx.zairyu_books()[2020])
    national = zairyu.parse(2020, zfx.books()[2020])

    zairyu.check_pref_total(rows, national)  # does not raise

    with pytest.raises(ValueError, match="2020"):
        zairyu.check_pref_total(rows[:-1], national)  # 未定・不詳を落とすと合わない
    with pytest.raises(ValueError, match="2019"):
        zairyu.check_pref_total(rows, zairyu.parse(2019, zfx.books()[2019]))


# ---- 在留資格 × 性別 × 年齢（テーブルデータ、2016–2025 年末）-----------------------------------


def test_status_age_files_reuse_the_table_data_fetched_for_the_prefectures() -> None:
    base = "https://www.e-stat.go.jp/stat-search/file-download?statInfId="
    assert zairyu.status_years() == tuple(range(2016, 2026))
    assert zairyu.status_url(2016) == base + "000040281956&fileKind=0"
    assert zairyu.status_url(2023) == base + "000040186956&fileKind=0"
    assert zairyu.status_raw_name(2016) == "zairyu_table_data_2016_12.xlsx"
    # 2024・2025 年末は都道府県別（PREF_FILES）と同じファイル。raw を 2 つ持たない
    for year in (2024, 2025):
        assert zairyu.status_url(year) == zairyu.pref_url(year)
        assert zairyu.status_raw_name(year) == zairyu.pref_raw_name(year)


def status_rows(zfx: SimpleNamespace, fx: SimpleNamespace, year: int) -> list[dict[str, object]]:
    return zairyu.parse_status_age(year, fx.xlsx_bytes(zfx.table_data(year)))


def by_sex_age(rows: list[dict[str, object]]) -> dict[tuple[object, object], int]:
    out: dict[tuple[object, object], int] = {}
    for r in rows:
        key = (r["sex"], r["age"])
        out[key] = out.get(key, 0) + int(str(r["foreign_residents"]))
    return out


@pytest.mark.parametrize("year", [2016, 2018, 2020, 2021, 2023, 2025])
def test_every_table_data_layout_gives_status_by_sex_and_single_year_of_age(
    zfx: SimpleNamespace, fx: SimpleNamespace, year: int
) -> None:
    rows = status_rows(zfx, fx, year)

    assert tuple(rows[0]) == zairyu.STATUS_AGE_COLUMNS
    assert {(r["iso3"], r["year"], r["as_of"], r["file"], r["source"]) for r in rows} == {
        ("JPN", year, f"{year}-12-31", zairyu.STATUS_FILES[year].stat_inf_id, "estat_zairyu")
    }
    # 国籍・地域と都道府県は落ちて、性別 × 年齢の和は年齢別の表と同じ（80 = 80 歳以上）
    expected = {(sex, age): n for sex, age, n in zfx.single_ages(year) if n}
    assert by_sex_age(rows) == expected
    assert {r["age"] for r in rows if r["age_open"]} == {80}
    assert all(r["age_unknown"] == (r["age"] is None) for r in rows)
    keys = [(r["status_code"], r["sex"], r["age"]) for r in rows]
    assert len(set(keys)) == len(keys)  # 1 行 = 資格 × 性別 × 年齢


def test_status_keeps_the_printed_name_and_the_code_apart(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    old = {(r["status_code"], r["status"]) for r in status_rows(zfx, fx, 2018)}
    new = {(r["status_code"], r["status"]) for r in status_rows(zfx, fx, 2019)}

    assert old == {
        ("35", "永住者"),
        ("37", "永住者の配偶者等"),
        ("39", "特別永住者"),
        ("31", "留学"),
        ("16", "技術・人文知識・国際業務"),
        ("07", "高度専門職1号イ"),  # 全角数字は NFKC で半角に
    }
    assert new - old == {("21", "特定技能1号")}  # 新しい資格はそのまま 1 つの資格として持つ
    assert set(zairyu.SETTLED_STATUSES) == {"永住者", "永住者の配偶者等", "特別永住者"}


def test_unknown_age_and_sex_other_are_kept_as_rows(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    unknown = [r for r in status_rows(zfx, fx, 2016) if r["age_unknown"]]
    other = [r for r in status_rows(zfx, fx, 2023) if r["sex"] == "other"]

    assert unknown and all(r["age"] is None and not r["age_open"] for r in unknown)
    assert sum(int(str(r["foreign_residents"])) for r in other) == zfx.OTHER
    assert {r["sex"] for r in status_rows(zfx, fx, 2020)} == {"male", "female"}  # 「01：男」


def test_the_2019_table_has_single_years_past_100_and_no_open_class(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    rows = status_rows(zfx, fx, 2019)

    assert not any(r["age_open"] for r in rows)
    assert max(int(str(r["age"])) for r in rows) == 105
    oldest = sum(n for (_, age), n in by_sex_age(rows).items() if int(str(age)) >= 80)
    assert oldest == sum(n for _, age, n in zfx.single_ages(2019) if age == 80)


def test_status_age_parse_is_deterministic_and_sorted(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    rows = status_rows(zfx, fx, 2025)
    order = {"male": 0, "female": 1, "other": 2}

    assert rows == status_rows(zfx, fx, 2025)
    keys = [(str(r["status_code"]), order[str(r["sex"])], int(str(r["age"]))) for r in rows]
    assert keys == sorted(keys)


def test_one_read_of_the_table_data_gives_both_the_prefectures_and_the_statuses(
    zfx: SimpleNamespace, pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    payload = fx.xlsx_bytes(zfx.table_data(2025))

    data = zairyu.read_table_data(2025, payload)

    pref = zairyu.pref_rows_from_table_data(data)
    assert pref == zairyu.parse_pref_table_data(2025, payload)
    assert [r["foreign_residents"] for r in pref] == [*pfx.counts(2025), pfx.UNKNOWN]
    assert zairyu.status_age_rows(data) == zairyu.parse_status_age(2025, payload)


def data_sheet(zfx: SimpleNamespace, year: int) -> tuple[dict[str, list[list[object]]], str]:
    return zfx.table_data(year), zfx.TABLE_DATA_SHEETS[year][1]


def test_table_data_sheets_of_another_year_or_unknown_names_are_rejected(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    renamed, name = data_sheet(zfx, 2021)
    renamed["Sheet1"] = renamed.pop(name)
    two, name = data_sheet(zfx, 2021)
    two["page"] = two[name]

    with pytest.raises(ValueError, match="2017"):
        zairyu.parse_status_age(2017, fx.xlsx_bytes(zfx.table_data(2016)))  # 平成28年末
    with pytest.raises(ValueError, match="sheets"):
        zairyu.parse_status_age(2021, fx.xlsx_bytes(renamed))
    with pytest.raises(ValueError, match="sheets"):
        zairyu.parse_status_age(2021, fx.xlsx_bytes(two))
    with pytest.raises(ValueError, match="xlsx"):
        zairyu.parse_status_age(2021, b"PK not a workbook")
    with pytest.raises(ValueError, match="2015"):
        zairyu.parse_status_age(2015, fx.xlsx_bytes(zfx.table_data(2016)))  # 対象外の年


def set_cell(
    zfx: SimpleNamespace, fx: SimpleNamespace, year: int, column: str, old: object, new: object
) -> bytes:
    """The year's table data with every *old* in *column* replaced by *new*."""
    sheets, name = data_sheet(zfx, year)
    col = sheets[name][0].index(column)
    hit = [r for r in sheets[name][1:] if r[col] == old]
    assert hit, (column, old)
    for r in hit:
        r[col] = new
    return fx.xlsx_bytes(sheets)


@pytest.mark.parametrize(
    ("year", "column", "old", "new", "match"),
    [
        (2025, "在留資格", "31：留学", "留学", "在留資格"),  # コードが無い
        (2025, "在留資格", "31：留学", "35：留学", "在留資格"),  # 1 つのコードに 2 つの名称
        (2025, "在留資格", "31：留学", "40：永住者", "在留資格"),  # 1 つの名称に 2 つのコード
        (2025, "在留資格", "39：特別永住者", "39：特別永住", "特別永住者"),  # 3 資格が欠ける
        (2023, "性別", "3:その他", "9:不明", "性別"),
        (2020, "性別", "01：男", "02：男", "性別"),  # コードと名称が合わない
        (2025, "年齢", "43歳", "４３才", "年齢"),
        (2021, "年齢", "43歳", "81歳", "80歳以上"),  # 上端の階級より上の各歳
        (2021, "年齢", "43歳", "79歳以上", "open"),  # 上端の階級が 2 つ
        (2025, "年齢（５歳階級）", "09_40～44歳", "10_45～49歳", "45-49"),  # 階級と各歳が合わない
        (2020, "年齢", 43, 43.5, "年齢"),
        (2020, "年齢", 43, 200, "年齢"),
    ],
)
def test_a_label_that_cannot_be_read_stops_the_status_table(
    zfx: SimpleNamespace,
    fx: SimpleNamespace,
    year: int,
    column: str,
    old: object,
    new: object,
    match: str,
) -> None:
    with pytest.raises(ValueError, match=match):
        zairyu.parse_status_age(year, set_cell(zfx, fx, year, column, old, new))


def test_a_bad_status_label_does_not_stop_the_prefecture_table(
    zfx: SimpleNamespace, pfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    payload = set_cell(zfx, fx, 2025, "在留資格", "31：留学", "留学")

    rows = zairyu.parse_pref_table_data(2025, payload)

    assert [r["foreign_residents"] for r in rows] == [*pfx.counts(2025), pfx.UNKNOWN]


def test_a_changed_table_data_header_or_a_bad_count_is_rejected(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    header, name = data_sheet(zfx, 2019)
    header[name][0][1] = "在留資格（在留目的）"
    count, name = data_sheet(zfx, 2019)
    count[name][5][5] = "-"
    negative, name = data_sheet(zfx, 2019)
    negative[name][5][5] = -1

    with pytest.raises(ValueError, match="header"):
        zairyu.parse_status_age(2019, fx.xlsx_bytes(header))
    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_status_age(2019, fx.xlsx_bytes(count))
    with pytest.raises(ValueError, match="non-integer"):
        zairyu.parse_status_age(2019, fx.xlsx_bytes(negative))


def test_status_rows_match_the_year_end_total(zfx: SimpleNamespace, fx: SimpleNamespace) -> None:
    rows = status_rows(zfx, fx, 2020)

    zairyu.check_status_age_total(rows, zairyu.parse(2020, zfx.books()[2020]))  # does not raise

    with pytest.raises(ValueError, match="2020"):
        zairyu.check_status_age_total(rows[:-1], zairyu.parse(2020, zfx.books()[2020]))
    with pytest.raises(ValueError, match="2019"):
        zairyu.check_status_age_total(rows, zairyu.parse(2019, zfx.books()[2019]))


@pytest.mark.parametrize("year", [2016, 2019, 2020, 2022, 2025])
def test_status_rows_agree_with_the_age_table_of_the_same_year(
    zfx: SimpleNamespace, fx: SimpleNamespace, year: int
) -> None:
    # 2021 年末までは各歳（2016 年末は不詳も、2019 年末は 80 歳以上を足して）、2022 年末からは
    # 5 歳階級に足して、性別 other も含めて完全一致
    age = zairyu.parse_age(year, zfx.age_books()[year])

    zairyu.check_status_age_against_age(status_rows(zfx, fx, year), age)  # does not raise


def moved(rows: list[dict[str, object]], sex: str, age: int, by: int) -> list[dict[str, object]]:
    out = [dict(r) for r in rows]
    hit = next(r for r in out if r["sex"] == sex and r["age"] == age)
    hit["foreign_residents"] = int(str(hit["foreign_residents"])) + by
    return out


def test_status_rows_that_differ_from_the_age_table_are_rejected_with_the_cells(
    zfx: SimpleNamespace, fx: SimpleNamespace
) -> None:
    single = zairyu.parse_age(2020, zfx.age_books()[2020])
    bands = zairyu.parse_age(2023, zfx.age_books()[2023])
    rows_2020, rows_2023 = status_rows(zfx, fx, 2020), status_rows(zfx, fx, 2023)

    # 14 歳から 15 歳へ 1 人: 各歳の年は両方の歳、5 歳階級の年は両方の階級が合わない
    with pytest.raises(ValueError, match=r"female 14: -1.*female 15: \+1"):
        zairyu.check_status_age_against_age(
            moved(moved(rows_2020, "female", 14, -1), "female", 15, 1), single
        )
    with pytest.raises(ValueError, match=r"male 10-14: -1.*male 15-19: \+1"):
        zairyu.check_status_age_against_age(
            moved(moved(rows_2023, "male", 14, -1), "male", 15, 1), bands
        )
    # 同じ階級の中の移動は 5 歳階級の表では見えない（照合できるのは階級まで）
    zairyu.check_status_age_against_age(
        moved(moved(rows_2023, "male", 13, -1), "male", 14, 1), bands
    )
    with pytest.raises(ValueError, match="2020"):
        zairyu.check_status_age_against_age(rows_2023, single)  # 別の年
    with pytest.raises(ValueError, match="other"):
        zairyu.check_status_age_against_age(rows_2023, [r for r in bands if r["sex"] != "other"])
    with pytest.raises(ValueError, match="open class"):  # 上端の階級が 5 歳階級の途中にある
        zairyu.check_status_age_against_age(
            [{**r, "age_open": r["age"] == 12} for r in rows_2023], bands
        )
