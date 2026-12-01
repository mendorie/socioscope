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


def test_editions_cover_h17_and_h23_to_r07_with_era_specific_directories() -> None:
    assert sorted(npa.EDITIONS, key=lambda e: npa.EDITIONS[e].year) == [
        "H17",  # Excel のある最古の年版。H18〜H22 は URL を確定できず未収録
        *(f"H{n}" for n in range(23, 31)),
        *(f"R{n:02d}" for n in range(1, 8)),
    ]
    assert [npa.EDITIONS[e].year for e in ("H23", "H24", "H29", "R01", "R06")] == [
        2011,
        2012,
        2017,
        2019,
        2024,
    ]
    root = "https://www.npa.go.jp/"
    assert npa.url("R06", "offenses") == f"{root}toukei/soubunkan/R06/excel/R06_003.xlsx"
    assert npa.url("R01", "offenses") == f"{root}toukei/soubunkan/R01/excel/R01_003.xlsx"
    assert npa.url("H25", "offenses") == f"{root}toukei/soubunkan/h25/excel/H25_003.xls"
    # 平成 24 年版以前は /archive/ 配下
    assert npa.url("H24", "offenses") == f"{root}archive/toukei/keiki/h24/excel/H24_003.xls"
    assert npa.url("H23", "foreign") == f"{root}archive/toukei/keiki/h23/excel/H23_133.xls"
    # 平成 17 年版は年版ディレクトリ直下、表番号は 2 桁詰め
    assert npa.url("H17", "offenses") == f"{root}archive/toukei/keiki/h17/H17_03.xls"
    assert npa.url("H17", "foreign") == f"{root}archive/toukei/keiki/h17/H17_134.xls"
    assert npa.raw_name("H17", "offenses") == "H17_003.xls"
    assert npa.EDITIONS["H17"].year == 2005


def test_an_edition_can_name_its_files_differently_but_raw_names_stay_uniform() -> None:
    # 古い年版はファイル名の桁数や置き場所が違う。URL だけ年版ごとの書式で作り、raw 名は揃える
    e = npa.Edition("H99", 2087, "archive/x/h99", "xls", 134, file_pattern="H99_{no:02d}.xls")

    assert npa.file_url(e, 3) == "https://www.npa.go.jp/archive/x/h99/H99_03.xls"
    assert npa.file_url(e, 134) == "https://www.npa.go.jp/archive/x/h99/H99_134.xls"
    assert npa.file_name(e, 3) == "H99_003.xls"
    default = npa.EDITIONS["R07"]
    assert npa.file_url(default, 3) == npa.url("R07", "offenses")


def test_only_editions_needed_for_the_foreign_series_fetch_the_foreign_table() -> None:
    # 年次別 外国人は 10 年分載るので、1996–2025 は H17・H23・H30・R07 の 4 年版で足りる
    with_foreign = {e for e in npa.EDITIONS if "foreign" in npa.keys(e)}
    assert with_foreign == {"H17", "H23", "H30", "R07"}
    assert all(npa.keys(e)[0] == "offenses" for e in npa.EDITIONS)
    assert npa.keys("R03") == ("offenses",)


def test_every_edition_fixes_the_six_offences_that_make_up_juyo() -> None:
    for e in npa.EDITIONS.values():
        assert len(e.juyo_codes) == 6 and e.juyo_codes[:4] == ("A-a", "A-b", "A-c", "A-d")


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
    # 令和 5〜7 年版「･･･」(半角)、平成 23〜令和元年版「…」、平成 17 年版「・・・」(全角)
    extra[7][2:9] = ["･･･"] * 3 + ["…"] * 2 + ["・・・"] * 2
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


def test_parse_offenses_normalises_sheet_names_seen_in_real_editions(fx: SimpleNamespace) -> None:
    # 令和 5・6 年版「E-ｃ」（全角 c）、平成 25 年版「F-20 -2」（空白入り）
    # 「F-46・48」（2 罪種の合算）
    sheets = fx.offense_sheets()
    for odd in ("E-ｃ", "F-20 -2", "F-46・48"):
        sheets[odd] = fx.offense_sheet("D", (2024, 2025))

    codes = {r["crime_code"] for r in npa.parse_offenses(sheets, "R07")}

    assert {"E-c", "F-20-2", "F-46・48"} <= codes
    assert not {"E-ｃ", "F-20 -2"} & codes


def test_parse_offenses_rejects_two_sheets_that_normalise_to_the_same_code(
    fx: SimpleNamespace,
) -> None:
    sheets = fx.offense_sheets()
    sheets["Ｄ"] = fx.offense_sheet("D", (2024, 2025))

    with pytest.raises(ValueError, match="D: duplicate sheet"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_keeps_a_hyphen_cell_as_null(fx: SimpleNamespace) -> None:
    # 平成 23・25 年版には「-」のセルがある。0 か不詳か表からは決められないので NULL にする
    sheets = fx.offense_sheets()
    extra = fx.offense_sheet("D", (2024, 2025))
    extra[2][2] = "D-e あっせん利得処罰法"
    extra[7][6] = "-"
    sheets["D-e"] = extra

    rows = [r for r in npa.parse_offenses(sheets, "R07") if r["crime_code"] == "D-e"]

    assert rows[0]["arrested_female"] is None and isinstance(rows[0]["arrested_persons"], int)


def test_known_source_defect_becomes_null_and_only_that_cell(fx: SimpleNamespace) -> None:
    # 平成 24 年版 F-4 公務執行妨害 京都府の検挙件数は 71.246 と印字されている
    # （件数として成立しない）
    assert npa.KNOWN_DEFECTS == {("H24", "F-4", "pref:26", "cleared_cases"): 71.246}
    years = (2011, 2012)
    sheets = fx.offense_sheets(years, h30=True)
    f4 = fx.offense_sheet("D", years, h30=True)
    f4[3][2] = "F-4 公務執行妨害罪"
    kyoto = next(r for r in f4 if len(r) > 1 and r[1] == "京都")
    kyoto[4] = 71.246
    sheets["F-4"] = f4

    rows = [r for r in npa.parse_offenses(sheets, "H24") if r["crime_code"] == "F-4"]

    cell = next(r for r in rows if r["unit"] == "pref:26")
    assert cell["cleared_cases"] is None and isinstance(cell["recognized_cases"], int)
    assert sum(r["cleared_cases"] is None for r in rows) == 1

    # 同じ値でも別のセルなら通さない
    kyoto[4], kyoto[5] = 71.0, 71.246
    with pytest.raises(ValueError, match="F-4: .*non-integer"):
        npa.parse_offenses(sheets, "H24")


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

    with pytest.raises(ValueError, match="F-28"):
        npa.parse_offenses(sheets, "R07")


def test_parse_offenses_checks_the_juyo_sheets_carry_the_expected_offence_names(
    fx: SimpleNamespace,
) -> None:
    # 年版で細目コードがずれて F-28 が別の罪種になっていたら、合計が偶然合っても通さない
    sheets = fx.offense_sheets()
    sheets["F-28"][2][2] = "F-28 名誉毀損罪"

    with pytest.raises(ValueError, match="F-28.*略取誘拐"):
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
    # 年・区分・列ごとの件数を出す（訂正情報による差かどうかを追えるように）
    assert notes[0].startswith("npa offenses: 24 cells differ between editions")
    assert "H30→R07: 24" in notes[0]
    assert "year 2017: 12" in notes[0] and "year 2018: 12" in notes[0]
    for code in ("刑法犯総数", "重要犯罪", "A", "C"):
        assert f"{code}: 6" in notes[0]
    for col in ("recognized_cases", "cleared_cases", "arrested_persons"):
        assert f"{col}: 8" in notes[0]
    assert notes[1].startswith("npa foreign: 4 cells differ between editions")
    assert "year 2018: 4" in notes[1] and "2017" not in notes[1]
    assert "foreign_rainichi: 4" in notes[1] and "foreign_other" not in notes[1]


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


# ---- 表 45 年次別 犯行時の年齢・性別 検挙人員 ------------------------------------------------


def age_pick(rows: list[dict[str, object]], crime: str, year: int, age: str, sex: str) -> object:
    hit = [
        r
        for r in rows
        if (r["crime_label"], r["year"], r["age_class"], r["sex"]) == (crime, year, age, sex)
    ]
    assert len(hit) == 1, hit
    return hit[0]["arrested_persons"]


def test_age_table_is_taken_from_the_reiwa_7_edition_only() -> None:
    assert {e for e in npa.EDITIONS if "age" in npa.keys(e)} == {"R07"}
    assert npa.keys("R07")[:3] == ("offenses", "foreign", "age")
    assert npa.url("R07", "age") == "https://www.npa.go.jp/toukei/soubunkan/R07/excel/R07_045.xlsx"
    assert npa.raw_name("R07", "age") == "R07_045.xlsx"
    with pytest.raises(ValueError, match="H30"):
        npa.table_no("H30", "age")


def test_age_table_gives_one_row_per_year_offence_age_class_and_sex(fx: SimpleNamespace) -> None:
    rows = npa.parse_age(fx.age_sheets(), "R07")

    assert (
        tuple(rows[0])
        == npa.AGE_COLUMNS
        == (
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
    )
    assert len(rows) == 3 * 2 * 9 * 2  # 罪種 × 年 × 年齢階級 × 性別
    assert [r["age_class"] for r in rows[:18:2]] == list(npa.AGE_CLASSES)
    assert (
        *("14-15", "16-17", "18-19", "20-24", "25-29", "30-39", "40-49", "50-59", "60+"),
    ) == npa.AGE_CLASSES
    assert {r["crime_label"] for r in rows} == {"刑法犯総数", "殺人", "窃盗"}
    assert {(r["iso3"], r["edition"], r["table_no"], r["source"]) for r in rows} == {
        ("JPN", "R07", 45, "npa_hanzai_tokei")
    }


def test_age_table_splits_each_class_into_male_and_female(fx: SimpleNamespace) -> None:
    rows = npa.parse_age(fx.age_sheets(), "R07")
    total, female = fx.age_persons("窃盗", 2025)

    # male = 計 − うち女
    assert age_pick(rows, "窃盗", 2025, "14-15", "female") == female[0]
    assert age_pick(rows, "窃盗", 2025, "14-15", "male") == total[0] - female[0]
    assert age_pick(rows, "窃盗", 2025, "60+", "male") == total[8] - female[8]
    assert (
        age_pick(rows, "刑法犯総数", 2024, "20-24", "female")
        == (fx.age_persons("刑法犯総数", 2024)[1][3])
    )
    by_year = sum(
        int(str(r["arrested_persons"]))
        for r in rows
        if (r["crime_label"], r["year"]) == ("刑法犯総数", 2025)
    )
    assert by_year == fx.metrics(700, 2025)[2]


@pytest.mark.parametrize(
    ("col", "match"),
    [(7, "20 歳未満"), (8, "20 歳未満"), (17, "20 歳以上"), (3, "総数"), (4, "総数")],
)
def test_age_table_whose_classes_do_not_add_up_is_rejected(
    fx: SimpleNamespace, col: int, match: str
) -> None:
    sheets = fx.age_sheets()
    sheets["045-2"][7][col] += 1

    with pytest.raises(ValueError, match=match):
        npa.parse_age(sheets, "R07")


def test_age_table_with_more_women_than_persons_is_rejected(fx: SimpleNamespace) -> None:
    sheets = fx.age_sheets()
    row = sheets["045-1"][6]
    row[4], row[6], row[8] = row[4] + row[7], row[6] + row[7], row[8] + row[7]

    with pytest.raises(ValueError, match="うち女"):
        npa.parse_age(sheets, "R07")


def test_age_table_with_a_changed_age_class_is_rejected(fx: SimpleNamespace) -> None:
    sheets = fx.age_sheets()
    sheets["045-1"][3][15] = "２０歳～２９歳"

    with pytest.raises(ValueError, match="header"):
        npa.parse_age(sheets, "R07")


def test_age_table_with_another_title_is_rejected(fx: SimpleNamespace) -> None:
    sheets = fx.age_sheets()
    sheets["045-2"][0][4] = "46　年次別犯行時の"

    with pytest.raises(ValueError, match="title"):
        npa.parse_age(sheets, "R07")


def test_age_table_with_a_gap_in_the_years_is_rejected(fx: SimpleNamespace) -> None:
    sheets = {"045-1": fx.age_sheet("045-1", (2023, 2024, 2025))}
    del sheets["045-1"][7]

    with pytest.raises(ValueError, match="consecutive"):
        npa.parse_age(sheets, "R07")


def test_age_table_with_an_unknown_row_or_cell_is_rejected(fx: SimpleNamespace) -> None:
    sheets = fx.age_sheets()
    sheets["045-1"][6][9] = "-"
    with pytest.raises(ValueError, match="non-integer"):
        npa.parse_age(sheets, "R07")

    sheets = fx.age_sheets()
    sheets["045-1"][7][2] = "令和7年"
    with pytest.raises(ValueError, match="row"):
        npa.parse_age(sheets, "R07")


def test_age_table_with_an_offence_printed_twice_is_rejected(fx: SimpleNamespace) -> None:
    sheets = fx.age_sheets()
    sheets["045-2"] = fx.age_sheet("045-1")
    sheets["045-2"][0][16] = "年齢・性別検挙人員(つづき)"

    with pytest.raises(ValueError, match="twice"):
        npa.parse_age(sheets, "R07")


def test_age_totals_match_the_arrested_persons_of_table_3(fx: SimpleNamespace) -> None:
    age = npa.parse_age(fx.age_sheets(), "R07")
    offenses = npa.parse_offenses(fx.offense_sheets(), "R07")

    npa.check_age_against_offenses(age, offenses)  # no error


def test_age_totals_are_compared_with_the_latest_edition_of_table_3(fx: SimpleNamespace) -> None:
    age = npa.parse_age(fx.age_sheets(), "R07")
    offenses = npa.parse_offenses(fx.offense_sheets(), "R07")
    old = npa.parse_offenses(fx.offense_sheets((2023, 2024), scale=2), "R06")

    npa.check_age_against_offenses(age, old + offenses)  # 2024 年は R07 の値と比べる


def test_age_totals_that_differ_from_table_3_are_rejected(fx: SimpleNamespace) -> None:
    age = npa.parse_age(fx.age_sheets(), "R07")
    offenses = npa.parse_offenses(fx.offense_sheets(), "R07")
    for r in offenses:
        if (r["crime_code"], r["unit"], r["year"]) == ("刑法犯総数", "national", 2024):
            r["arrested_persons"] = 1

    with pytest.raises(ValueError, match="2024"):
        npa.check_age_against_offenses(age, offenses)


def test_age_totals_without_table_3_for_a_year_are_rejected(fx: SimpleNamespace) -> None:
    age = npa.parse_age(fx.age_sheets(), "R07")
    offenses = [r for r in npa.parse_offenses(fx.offense_sheets(), "R07") if r["year"] != 2024]

    with pytest.raises(ValueError, match="2024"):
        npa.check_age_against_offenses(age, offenses)


# ---- 都道府県名の正規化（他の統計表の都道府県別の行を同じ unit に揃える）--------------------


@pytest.mark.parametrize(
    ("label", "unit"),
    [
        ("北海道", "pref:01"),
        ("北    海    道", "pref:01"),
        ("青森", "pref:02"),
        ("青森県", "pref:02"),
        ("青 森 県", "pref:02"),
        ("東京都", "pref:13"),
        ("京都", "pref:26"),
        ("京都府", "pref:26"),
        ("大阪府", "pref:27"),
        ("沖縄県　　　　", "pref:47"),
        ("01：北海道", "pref:01"),
        ("13:東京都", "pref:13"),
        ("４７：沖縄県", "pref:47"),
    ],
)
def test_prefecture_labels_are_normalised_to_the_unit_code(label: str, unit: str) -> None:
    assert npa.prefecture_unit(label) == unit


@pytest.mark.parametrize(
    "label",
    ["全国", "未定・不詳", "東京県", "北海道県", "札幌", "関東", "", None, "02：北海道", 13],
)
def test_a_label_that_is_not_a_prefecture_is_rejected(label: object) -> None:
    with pytest.raises(ValueError, match="prefecture"):
        npa.prefecture_unit(label)


# ---- 表 5・6 年次別 都道府県別 窃盗／詐欺 手口別 認知・検挙件数及び検挙人員 -------------------


def test_modus_tables_have_their_own_keys_urls_and_raw_names() -> None:
    assert npa.keys("R07") == ("offenses", "foreign", "age", "theft_modus", "fraud_modus")
    root = "https://www.npa.go.jp/toukei/soubunkan/R07/excel/"
    assert npa.url("R07", "theft_modus") == f"{root}R07_005.xlsx"
    assert npa.url("R07", "fraud_modus") == f"{root}R07_006.xlsx"
    assert npa.raw_name("R07", "theft_modus") == "R07_005.xlsx"
    assert npa.raw_name("R07", "fraud_modus") == "R07_006.xlsx"
    assert npa.keys("R03") == ("offenses",)
    with pytest.raises(ValueError, match="R03"):
        npa.table_no("R03", "theft_modus")


def modus_pick(rows: list[dict[str, object]], code: str, year: int) -> dict[str, object]:
    hit = [r for r in rows if (r["modus_code"], r["year"]) == (code, year)]
    assert len(hit) == 1, hit
    return hit[0]


def test_theft_modus_gives_one_national_row_per_year_and_sheet(fx: SimpleNamespace) -> None:
    rows = npa.parse_modus(fx.modus_sheets("theft_modus"), "R07", "theft_modus")

    assert len(rows) == 8 * 2  # 8 シート × 2 年。都道府県の行は読まない
    assert all(tuple(r) == npa.MODUS_COLUMNS for r in rows)
    assert npa.MODUS_COLUMNS == (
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
    recognized, cleared, persons = fx.metrics(60, 2025)[:3]
    assert modus_pick(rows, "C-a-(1)", 2025) == {
        "iso3": "JPN",
        "year": 2025,
        "modus_code": "C-a-(1)",
        "modus_label": "C-a-(1) 空き巣",
        "level": "detail",
        "recognized_cases": recognized,
        "cleared_cases": cleared,
        "arrested_persons": persons,
        "edition": "R07",
        "table_no": 5,
        "source": "npa_hanzai_tokei",
    }
    assert {r["year"] for r in rows} == {2024, 2025}


def test_theft_modus_marks_subtotals_and_their_breakdown(fx: SimpleNamespace) -> None:
    rows = npa.parse_modus(fx.modus_sheets("theft_modus"), "R07", "theft_modus")

    levels = {str(r["modus_code"]): r["level"] for r in rows}
    assert {c for c, level in levels.items() if level == "subtotal"} == {"C-a", "C-b", "C-c"}
    assert {c for c, level in levels.items() if level == "detail"} == {
        *("C-a-(1)", "C-a-(2)", "C-b-(1)", "C-c-(1)", "C-c-(2)")
    }
    assert modus_pick(rows, "C-a", 2024)["modus_label"] == "C-a 侵入盗"
    assert modus_pick(rows, "C-a", 2024)["recognized_cases"] == fx.metrics(100, 2024)[0]


def test_fraud_modus_has_only_a_breakdown(fx: SimpleNamespace) -> None:
    # 表 6 に小計・総数のシートは無い（総数は表 3 の D-a 詐欺）
    rows = npa.parse_modus(fx.modus_sheets("fraud_modus"), "R07", "fraud_modus")

    assert len(rows) == 2 * 2
    assert {r["level"] for r in rows} == {"detail"} and {r["table_no"] for r in rows} == {6}
    assert modus_pick(rows, "D-a-(2)", 2025)["modus_label"] == "D-a-(2) 詐欺その他"
    assert modus_pick(rows, "D-a-(2)", 2025)["arrested_persons"] == fx.metrics(30, 2025)[2]


@pytest.mark.parametrize("key", ["theft_modus", "fraud_modus"])
def test_modus_h30_layout_floats_fuken_title_and_empty_sheet(fx: SimpleNamespace, key: str) -> None:
    sheets = fx.modus_sheets(key, (2016, 2017, 2018), h30=True)

    rows = npa.parse_modus(sheets, "H30", key)

    assert {r["year"] for r in rows} == {2016, 2017, 2018}
    assert {r["edition"] for r in rows} == {"H30"}
    assert all(type(r["recognized_cases"]) is int for r in rows)
    name, (_, base) = next(iter(fx.MODUS[key].items()))
    assert modus_pick(rows, name, 2018)["cleared_cases"] == fx.metrics(base, 2018)[1]


def test_modus_rejects_the_other_tables_workbook(fx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="unexpected sheet"):
        npa.parse_modus(fx.modus_sheets("fraud_modus"), "R07", "theft_modus")
    sheets = fx.modus_sheets("fraud_modus")
    sheets["D-a-(1)"][0][1] = "５　年次別　都道府県別  窃盗　手口別　認知・検挙件数及び検挙人員"
    with pytest.raises(ValueError, match="title"):
        npa.parse_modus(sheets, "R07", "fraud_modus")


def test_modus_rejects_a_changed_header(fx: SimpleNamespace) -> None:
    sheets = fx.modus_sheets("theft_modus")
    sheets["C-b"][4][2] = "発生件数"
    with pytest.raises(ValueError, match="header"):
        npa.parse_modus(sheets, "R07", "theft_modus")


def test_modus_rejects_a_label_that_does_not_belong_to_the_sheet(fx: SimpleNamespace) -> None:
    sheets = fx.modus_sheets("theft_modus")
    sheets["C-b"][3][2] = "C-c 非侵入盗"
    with pytest.raises(ValueError, match="C-b"):
        npa.parse_modus(sheets, "R07", "theft_modus")


def test_modus_rejects_years_that_do_not_end_at_the_edition_year(fx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="years"):
        npa.parse_modus(fx.modus_sheets("fraud_modus", (2023, 2024)), "R07", "fraud_modus")


def test_modus_rejects_an_unknown_row_under_the_years(fx: SimpleNamespace) -> None:
    sheets = fx.modus_sheets("fraud_modus")
    sheets["D-a-(1)"][-2][1] = "合　計"
    with pytest.raises(ValueError, match="row label"):
        npa.parse_modus(sheets, "R07", "fraud_modus")


def test_modus_rejects_a_non_integer_count(fx: SimpleNamespace) -> None:
    sheets = fx.modus_sheets("fraud_modus")
    sheets["D-a-(1)"][7][2] = 12.5
    with pytest.raises(ValueError, match="non-integer"):
        npa.parse_modus(sheets, "R07", "fraud_modus")


def test_modus_does_not_read_a_missing_figure_as_zero(fx: SimpleNamespace) -> None:
    # 欠損記号は NULL。0 と読めば検算が通ってしまうセルで、検算できない旨で止まる
    sheets = fx.modus_sheets("theft_modus")
    for name in ("C-b", "C-b-(1)"):
        sheets[name][8][5] = "…"
    with pytest.raises(ValueError, match="no figure"):
        npa.parse_modus(sheets, "R07", "theft_modus")


def test_modus_checks_each_subtotal_is_the_sum_of_its_breakdown(fx: SimpleNamespace) -> None:
    sheets = fx.modus_sheets("theft_modus")
    sheets["C-c-(2)"][9][2] += 1
    with pytest.raises(ValueError, match=r"C-c.*2025"):
        npa.parse_modus(sheets, "R07", "theft_modus")


def test_modus_requires_the_whole_hierarchy(fx: SimpleNamespace) -> None:
    for missing in ("C-b", "C-b-(1)", "C-a-(1)"):  # 小計なし／内訳なし／内訳の番号が 1 から続かない
        sheets = fx.modus_sheets("theft_modus")
        del sheets[missing]
        with pytest.raises(ValueError, match="hierarchy"):
            npa.parse_modus(sheets, "R07", "theft_modus")


def modus_and_offenses(
    fx: SimpleNamespace, key: str
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    modus = npa.parse_modus(fx.modus_sheets(key), "R07", key)
    return modus, npa.parse_offenses(fx.offense_sheets_with_fraud(), "R07")


@pytest.mark.parametrize("key", ["theft_modus", "fraud_modus"])
def test_modus_totals_match_table_3(fx: SimpleNamespace, key: str) -> None:
    modus, offenses = modus_and_offenses(fx, key)

    npa.check_modus_against_offenses(modus, offenses, key)  # 窃盗 = C 窃盗犯、詐欺 = D-a 詐欺


@pytest.mark.parametrize(
    ("key", "code", "col"),
    [
        ("theft_modus", "C", "recognized_cases"),
        ("theft_modus", "C", "arrested_persons"),
        ("fraud_modus", "D-a", "cleared_cases"),
    ],
)
def test_modus_totals_that_differ_from_table_3_are_rejected(
    fx: SimpleNamespace, key: str, code: str, col: str
) -> None:
    modus, offenses = modus_and_offenses(fx, key)
    for r in offenses:
        if (r["crime_code"], r["unit"], r["year"]) == (code, "national", 2024):
            r[col] = int(str(r[col])) + 1
    with pytest.raises(ValueError, match=rf"2024.*{col}"):
        npa.check_modus_against_offenses(modus, offenses, key)


def test_modus_totals_are_compared_within_the_same_edition(fx: SimpleNamespace) -> None:
    modus, offenses = modus_and_offenses(fx, "theft_modus")
    other = npa.parse_offenses(fx.offense_sheets((2017, 2018), h30=True, scale=2), "H30")

    npa.check_modus_against_offenses(modus, other + offenses, "theft_modus")
    with pytest.raises(ValueError, match="R07"):
        npa.check_modus_against_offenses(modus, other, "theft_modus")


def test_modus_totals_need_the_expected_offence_in_table_3(fx: SimpleNamespace) -> None:
    modus, offenses = modus_and_offenses(fx, "fraud_modus")
    without = [r for r in offenses if r["crime_code"] != "D-a"]
    with pytest.raises(ValueError, match="D-a"):
        npa.check_modus_against_offenses(modus, without, "fraud_modus")
    for r in offenses:
        if r["crime_code"] == "D-a":
            r["crime_label"] = "D-a 横領"
    with pytest.raises(ValueError, match="詐欺"):
        npa.check_modus_against_offenses(modus, offenses, "fraud_modus")
    with pytest.raises(ValueError, match="no rows"):
        npa.check_modus_against_offenses([], offenses, "fraud_modus")


def test_modus_tables_are_taken_from_h30_and_r07() -> None:
    # 表番号は両年版の目次で確認（H30: 5 = 窃盗 手口別、6 = 詐欺 手口別）
    for key, no in (("theft_modus", 5), ("fraud_modus", 6)):
        assert {e for e in npa.EDITIONS if key in npa.keys(e)} == {"H30", "R07"}
        assert npa.table_no("H30", key) == no
    assert npa.url("H30", "theft_modus").endswith("/soubunkan/h30/excel/H30_005.xls")
    assert npa.raw_name("H30", "fraud_modus") == "H30_006.xls"
