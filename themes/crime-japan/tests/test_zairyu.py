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
