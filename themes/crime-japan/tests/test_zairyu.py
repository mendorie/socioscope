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
