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
