"""警察庁 犯罪統計書 (npa.py): pure transforms from workbook sheets to staged / mart rows."""

import copy
from types import SimpleNamespace

import pytest

from theme_crime_japan import npa

# ---- editions / URLs -------------------------------------------------------------------


def test_urls_and_raw_names_follow_the_edition_table(fx: SimpleNamespace) -> None:
    assert npa.url("R07", "offenses") == (
        "https://www.npa.go.jp/toukei/soubunkan/R07/excel/R07_003.xlsx"
    )
    assert npa.url("R07", "foreign").endswith("/R07/excel/R07_129.xlsx")
    assert npa.url("H30", "offenses").endswith("/soubunkan/h30/excel/H30_003.xls")
    assert npa.url("H30", "foreign").endswith("/h30/excel/H30_131.xls")
    assert npa.raw_name("H30", "foreign") == "H30_131.xls"
    assert npa.magic("R07") == b"PK" and npa.magic("H30") == b"\xd0\xcf\x11\xe0"
    assert npa.EDITIONS["R07"].year == 2025 and npa.EDITIONS["H30"].year == 2018
    assert npa.LICENSE == "PDL1.0（出典：警察庁ウェブサイト）"


def test_prefecture_list_is_the_47_in_jis_order(fx: SimpleNamespace) -> None:
    assert len(npa.PREFECTURES) == 47
    assert npa.PREFECTURES[0] == "北海道" and npa.PREFECTURES[12] == "東京"
    assert npa.PREFECTURES[46] == "沖縄"


def test_workbook_sheets_reads_xlsx_by_sheet_name_and_rejects_garbage(fx: SimpleNamespace) -> None:
    sheets = npa.workbook_sheets(fx.xlsx_bytes({"刑法犯総数": [[None, "x", 1]], "A": []}), "xlsx")

    assert list(sheets) == ["刑法犯総数", "A"]
    assert sheets["刑法犯総数"] == [[None, "x", 1]]
    with pytest.raises(ValueError, match="not a readable xlsx"):
        npa.workbook_sheets(b"<html>", "xlsx")
    with pytest.raises(ValueError, match="not a readable xls"):
        npa.workbook_sheets(b"<html>", "xls")


# ---- 表 3 offences ---------------------------------------------------------------------


def test_parse_offenses_r07_layout_gives_national_years_and_latest_year_prefectures(
    fx: SimpleNamespace,
) -> None:
    rows = npa.parse_offenses(fx.offense_sheets(), "R07")

    total = [r for r in rows if r["crime_code"] == "刑法犯総数"]
    assert len(total) == 2 + 47
    assert len(rows) == 14 * (2 + 47)
    m = fx.metrics(700, 2025)
    assert total[1] == {
        "iso3": "JPN",
        "year": 2025,
        "unit": "national",
        "crime_code": "刑法犯総数",
        "crime_label": "刑法犯総数（交通業過を除く）",
        "recognized_cases": m[0],
        "cleared_cases": m[1],
        "clearance_rate_pct": m[1] / m[0] * 100,
        "arrested_persons": m[2],
        "arrested_female": m[3],
        "arrested_juvenile": m[4],
        "arrested_juvenile_female": m[5],
        "edition": "R07",
        "table_no": 3,
        "source": "npa_hanzai_tokei",
    }
    assert [r["year"] for r in total[:2]] == [2024, 2025]
    prefs = total[2:]
    assert [r["unit"] for r in prefs][:2] == ["pref:01", "pref:02"]
    assert prefs[12]["unit"] == "pref:13" and prefs[-1]["unit"] == "pref:47"
    assert {r["year"] for r in prefs} == {2025}
    assert all(r["clearance_rate_pct"] is None for r in prefs)
    assert all(isinstance(r["recognized_cases"], int) for r in rows)


def test_parse_offenses_drops_police_regions_notes_and_keeps_labels(fx: SimpleNamespace) -> None:
    rows = npa.parse_offenses(fx.offense_sheets(), "R07")

    units = {r["unit"] for r in rows}
    assert len(units) == 48  # national + 47 prefectures; 札幌方面・東北管区 are not units
    wai = [r for r in rows if r["crime_code"] == "E-b-1"]
    assert len(wai) == 49  # the 注 lines under the table are not data
    assert wai[0]["crime_label"] == "E-b-1 不同意わいせつ罪（致死傷を含む）"
    assert next(r for r in rows if r["crime_code"] == "A")["crime_label"] == "A 凶悪犯"


def test_parse_offenses_h30_layout_shifted_header_floats_and_check_columns(
    fx: SimpleNamespace,
) -> None:
    rows = npa.parse_offenses(fx.offense_sheets((2017, 2018), h30=True), "H30")

    total = [r for r in rows if r["crime_code"] == "刑法犯総数"]
    assert [(r["year"], r["unit"]) for r in total[:3]] == [
        (2017, "national"),
        (2018, "national"),
        (2018, "pref:01"),
    ]
    assert len(total) == 49  # the 確認用 block (総数・北海道 …) below the table is ignored
    assert total[1]["recognized_cases"] == fx.metrics(700, 2018)[0]
    assert isinstance(total[1]["recognized_cases"], int)
    assert {r["edition"] for r in rows} == {"H30"} and {r["table_no"] for r in rows} == {3}


def test_parse_offenses_rejects_a_wrong_title(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["C"][0][1] = "４  年次別 都道府県別 窃盗 手口別 認知・検挙件数及び検挙人員"

    with pytest.raises(ValueError, match="C: title"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_rejects_a_changed_header(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["B"][3][2] = "検挙件数"

    with pytest.raises(ValueError, match="B: header"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_rejects_years_that_do_not_end_at_the_edition_year(
    fx: SimpleNamespace,
) -> None:
    with pytest.raises(ValueError, match="years"):
        npa.parse_offenses(fx.offense_sheets((2023, 2024)), "R07")
    with pytest.raises(ValueError, match="years"):
        npa.parse_offenses(fx.offense_sheets((2022, 2025)), "R07")


def test_parse_offenses_rejects_an_unknown_row_label(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["D"][12][1] = "満　　州"

    with pytest.raises(ValueError, match="D: unknown row label"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_rejects_a_missing_prefecture(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["D"] = [r for r in sheets["D"] if len(r) < 2 or r[1] != "奈良"]

    with pytest.raises(ValueError, match="D: 46 prefectures"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_rejects_a_non_numeric_count(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["B"][8][2] = "12x"

    with pytest.raises(ValueError, match="B: .*non-integer"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_keeps_not_applicable_cells_as_null(fx: SimpleNamespace) -> None:
    # 面会要求等（2023 年新設）は、それ以前の年が「･･･」で印字される
    sheets = fx.offense_sheets()
    extra = fx.offense_sheet("D", (2024, 2025))
    extra[2][2] = "E-b-4 面会要求等"
    extra[7][2:9] = ["･･･"] * 3 + ["…"] * 4  # 令和 7 年版は「･･･」、平成 30 年版は「…」
    sheets["E-b-4"] = extra

    rows = [r for r in npa.parse_offenses(sheets, "R07") if r["crime_code"] == "E-b-4"]

    assert (rows[0]["year"], rows[0]["recognized_cases"], rows[0]["arrested_persons"]) == (
        2024,
        None,
        None,
    )
    assert rows[0]["clearance_rate_pct"] is None
    assert isinstance(rows[1]["recognized_cases"], int)


def test_parse_offenses_refuses_a_not_applicable_cell_in_a_checked_series(
    fx: SimpleNamespace,
) -> None:
    sheets = fx.offense_sheets()
    sheets["A-a"][7][2] = "･･･"

    with pytest.raises(ValueError, match="A-a: 2024 has no figure"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_skips_traffic_sheets_and_rejects_unknown_sheets(
    fx: SimpleNamespace,
) -> None:
    sheets = fx.offense_sheets()
    sheets["交通総数"] = [[None, "別様式"], [None, "年次及び\n都道府県", "認知件数"]]
    sheets["交通含む刑法犯総数"] = [[None, "別様式"]]

    assert len(npa.parse_offenses(sheets, "R07")) == 14 * 49

    sheets["Sheet9"] = [[None, "x"]]
    with pytest.raises(ValueError, match="Sheet9: unexpected sheet"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_checks_prefectures_sum_to_the_national_row(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    row = next(r for r in sheets["C"] if len(r) > 1 and r[1] == "大阪")
    row[2] = int(str(row[2])) + 1

    with pytest.raises(ValueError, match="C: prefectures sum"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_checks_juyo_is_the_sum_of_its_six_offences(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    sheets["重要犯罪"] = fx.offense_sheet("刑法犯総数", (2024, 2025))
    sheets["重要犯罪"][2][2] = "重要犯罪"

    with pytest.raises(ValueError, match="重要犯罪"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_checks_kyoaku_and_the_penal_code_total(fx: SimpleNamespace) -> None:
    bad_a = fx.offense_sheets()
    bad_a["A-c"] = copy.deepcopy(fx.offense_sheet("A-b", (2024, 2025)))
    with pytest.raises(ValueError, match="凶悪犯|重要犯罪"):
        npa.parse_offenses(bad_a, "R07")

    bad_total = fx.offense_sheets()
    bad_total["B"] = fx.offense_sheet("D", (2024, 2025))
    with pytest.raises(ValueError, match="刑法犯総数"):
        npa.parse_offenses(bad_total, "R07")


def test_parse_offenses_requires_the_sheets_used_by_the_checks(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets()
    del sheets["F-28"]

    with pytest.raises(ValueError, match="略取誘拐"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_accepts_the_pre_2023_offence_names(fx: SimpleNamespace) -> None:
    sheets = fx.offense_sheets((2017, 2018), h30=True)
    sheets["A-d"][3][2] = "A-d 強制性交等（致死傷を含む）"
    sheets["E-b-1"][3][2] = "E-b-1 強制わいせつ罪（致死傷を含む）"

    rows = npa.parse_offenses(sheets, "H30")

    assert any(r["crime_label"] == "E-b-1 強制わいせつ罪（致死傷を含む）" for r in rows)


# ---- 年次別 外国人 ----------------------------------------------------------------------


def test_parse_foreign_r07_layout(fx: SimpleNamespace) -> None:
    rows = npa.parse_foreign(fx.foreign_sheet(129), "R07")

    assert len(rows) == 2 * 2 * 3
    assert rows[0] == {
        "iso3": "JPN",
        "year": 2024,
        "law_category": "penal_code",
        "group": "total",
        "cleared_cases": 2 * (3024 + 2524),
        "arrested_persons": 3024 + 2524,
        "edition": "R07",
        "table_no": 129,
        "source": "npa_hanzai_tokei",
    }
    assert [(r["group"], r["arrested_persons"]) for r in rows[1:3]] == [
        ("foreign_rainichi", 3024),
        ("foreign_other", 2524),
    ]
    assert [r["law_category"] for r in rows[6:]] == ["special_law"] * 6
    assert rows[-1]["year"] == 2025 and rows[-1]["group"] == "foreign_other"


def test_parse_foreign_h30_layout_reads_japanese_era_years(fx: SimpleNamespace) -> None:
    rows = npa.parse_foreign(fx.foreign_sheet(131, (2017, 2018), h30=True), "H30")

    assert sorted({r["year"] for r in rows}) == [2017, 2018]
    assert {r["table_no"] for r in rows} == {131}
    assert rows[1]["arrested_persons"] == 3017 and isinstance(rows[1]["arrested_persons"], int)


def test_parse_foreign_rejects_another_editions_table_number(fx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="title"):
        npa.parse_foreign(fx.foreign_sheet(131), "R07")


def test_parse_foreign_checks_total_is_rainichi_plus_other(fx: SimpleNamespace) -> None:
    sheets = fx.foreign_sheet(129)
    row = next(r for r in sheets["129"] if len(r) > 3 and r[2] == "2025年")
    row[6] = int(str(row[6])) + 1

    with pytest.raises(ValueError, match="総数"):
        npa.parse_foreign(sheets, "R07")


def test_parse_foreign_rejects_missing_section_and_bad_years(fx: SimpleNamespace) -> None:
    sheets = fx.foreign_sheet(129)
    sheets["129"] = [r for r in sheets["129"] if not (r and str(r[0]).startswith("特別法犯"))]
    with pytest.raises(ValueError, match="special_law|years"):
        npa.parse_foreign(sheets, "R07")
    with pytest.raises(ValueError, match="years"):
        npa.parse_foreign(fx.foreign_sheet(129, (2023, 2024)), "R07")


def test_parse_foreign_rejects_an_unverified_year_format(fx: SimpleNamespace) -> None:
    sheets = fx.foreign_sheet(129)
    for r in sheets["129"]:
        if len(r) > 2 and r[2] == "2025年":
            r[2] = "令和７年"

    with pytest.raises(ValueError, match="year"):
        npa.parse_foreign(sheets, "R07")


# ---- mart ------------------------------------------------------------------------------


def panel_inputs(fx: SimpleNamespace) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    offenses = npa.parse_offenses(fx.offense_sheets(), "R07")
    foreign = npa.parse_foreign(fx.foreign_sheet(129), "R07")
    return offenses, foreign


def pick(rows: list[dict[str, object]], **want: object) -> list[dict[str, object]]:
    return [r for r in rows if all(r[k] == v for k, v in want.items())]


def test_build_panel_rows_maps_offence_classes_to_categories(fx: SimpleNamespace) -> None:
    offenses, foreign = panel_inputs(fx)

    rows, notes = npa.build_panel_rows(offenses, foreign)

    assert notes == []
    nat = pick(rows, year=2025, unit="national", group="total", metric="recognized_cases")
    assert {r["category"]: r["value"] for r in nat} == {
        "penal_code": fx.metrics(700, 2025)[0],
        "juyo": fx.metrics(110, 2025)[0],
        "kyoaku": fx.metrics(100, 2025)[0],
        "theft": fx.metrics(300, 2025)[0],
        "other_penal": fx.metrics(590, 2025)[0],
    }
    assert {r["metric"] for r in pick(rows, group="total")} == {
        "recognized_cases",
        "cleared_cases",
        "arrested_persons",
    }
    assert {r["source"] for r in rows} == {"npa_hanzai_tokei"}
    assert {r["iso3"] for r in rows} == {"JPN"}
    pref = pick(rows, unit="pref:13", category="juyo", metric="recognized_cases")
    assert [r["year"] for r in pref] == [2025]


def test_build_panel_rows_keeps_foreign_groups_apart_and_omits_the_foreign_total(
    fx: SimpleNamespace,
) -> None:
    offenses, foreign = panel_inputs(fx)

    rows, _ = npa.build_panel_rows(offenses, foreign)

    fr = [r for r in rows if str(r["group"]).startswith("foreign")]
    assert {r["group"] for r in fr} == {"foreign_rainichi", "foreign_other"}
    assert {r["category"] for r in fr} == {"penal_code", "special_law"}
    assert {r["metric"] for r in fr} == {"cleared_cases", "arrested_persons"}
    assert {r["unit"] for r in fr} == {"national"}
    one = pick(rows, year=2025, category="penal_code", group="foreign_rainichi")
    assert {r["metric"]: r["value"] for r in one} == {
        "cleared_cases": 2 * 3025,
        "arrested_persons": 3025,
    }
    # 全体の total と外国人は同じキー空間で衝突しない
    assert len(pick(rows, year=2025, unit="national", category="penal_code", group="total")) == 3


def test_build_panel_rows_prefers_the_latest_edition_and_reports_disagreement(
    fx: SimpleNamespace,
) -> None:
    new = npa.parse_offenses(
        fx.offense_sheets((2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025)), "R07"
    )
    old = npa.parse_offenses(fx.offense_sheets((2017, 2018), h30=True, scale=2), "H30")
    f_new = npa.parse_foreign(
        fx.foreign_sheet(129, (2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025)), "R07"
    )
    f_old = npa.parse_foreign(fx.foreign_sheet(131, (2017, 2018), h30=True, bump=5), "H30")

    rows, notes = npa.build_panel_rows(old + new, f_old + f_new)

    nat = pick(
        rows, unit="national", category="penal_code", group="total", metric="recognized_cases"
    )
    assert [r["year"] for r in nat] == list(range(2017, 2026))
    assert nat[1]["value"] == fx.metrics(700, 2018)[0]  # R07 wins over H30 (scaled ×2)
    # 2018 年の都道府県別は H30 にしか無いので残る
    assert pick(rows, year=2018, unit="pref:01", category="theft", metric="recognized_cases")
    rainichi = pick(
        rows, group="foreign_rainichi", category="penal_code", metric="arrested_persons"
    )
    assert [r["year"] for r in rainichi] == list(range(2017, 2026))
    assert rainichi[1]["value"] == 1000 + 2018  # R07 value, not the bumped H30 one
    assert len(notes) == 2
    assert "offenses" in notes[0] and "H30" in notes[0] and "R07" in notes[0]
    assert "foreign" in notes[1]


def test_build_panel_rows_is_silent_when_editions_agree(fx: SimpleNamespace) -> None:
    new = npa.parse_offenses(
        fx.offense_sheets((2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025)), "R07"
    )
    old = npa.parse_offenses(fx.offense_sheets((2017, 2018), h30=True), "H30")

    _, notes = npa.build_panel_rows(old + new, [])

    assert notes == []


def test_build_panel_rows_is_deterministic_under_input_order(fx: SimpleNamespace) -> None:
    offenses, foreign = panel_inputs(fx)

    a, _ = npa.build_panel_rows(offenses, foreign)
    b, _ = npa.build_panel_rows(offenses[::-1], foreign[::-1])

    assert a == b
