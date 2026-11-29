"""法務省 犯罪白書 資料編（資料 1-1・1-2）: sheets shaped like the real files, synthetic values."""

from types import SimpleNamespace

import pytest

from theme_crime_japan import moj

# ---- names ------------------------------------------------------------------------------


def test_urls_and_raw_names_of_the_two_tables() -> None:
    assert moj.tables() == ("totals", "offenses")
    assert moj.url("totals") == "https://hakusyo1.moj.go.jp/jp/72/nfm/excel/shiryo1-1.xlsx"
    assert moj.url("offenses") == "https://hakusyo1.moj.go.jp/jp/72/nfm/excel/shiryo1-2.xlsx"
    assert moj.raw_name("totals") == "R07_shiryo1-1.xlsx"
    assert moj.raw_name("offenses") == "R07_shiryo1-2.xlsx"
    assert moj.LICENSE == "PDL1.0（出典：法務省ウェブサイト）"


# ---- 資料 1-1 ---------------------------------------------------------------------------


def test_parse_totals_reads_every_year_of_the_three_sheets(mfx: SimpleNamespace) -> None:
    rows = moj.parse_totals(mfx.totals_sheets())

    assert [r["year"] for r in rows] == list(range(1954, 1999))
    first = rows[0]
    assert tuple(first) == moj.TOTALS_COLUMNS
    assert first["iso3"] == "JPN" and first["source"] == "moj_hakusho"
    assert first["edition"] == "R07" and first["table_no"] == "資料1-1"
    assert first["recognized_cases"] == mfx.base(1954, 0)
    assert first["cleared_cases"] == mfx.base(1954, 1)
    assert first["arrested_persons"] == mfx.base(1954, 2)
    assert first["arrested_female"] == 100 + 1954 % 7
    assert first["arrested_male"] == mfx.base(1954, 2) - (100 + 1954 % 7)
    assert first["recognized_cases_incl_traffic"] == mfx.base(1954, 0) + 50
    assert first["cleared_cases_incl_traffic"] == mfx.base(1954, 1) + 40
    assert first["arrested_persons_incl_traffic"] == mfx.base(1954, 2) + 30
    assert first["population_thousand"] == 80_000.5 + 1954


def test_parse_totals_marks_the_years_whose_definition_differs(mfx: SimpleNamespace) -> None:
    by_year = {r["year"]: r for r in moj.parse_totals(mfx.totals_sheets())}

    # 昭和 30 年以前は触法少年を含む／昭和 40 年以前は業務上（重）過失致死傷を含まない
    assert [by_year[y]["includes_under14"] for y in (1955, 1956)] == [True, False]
    assert [by_year[y]["excludes_gyoka"] for y in (1965, 1966)] == [True, False]


def test_parse_totals_rejects_arrests_that_are_not_male_plus_female(mfx: SimpleNamespace) -> None:
    sheets = mfx.totals_sheets()
    sheets["資料1-1②"][7][13] = 1  # 男性の検挙人員

    with pytest.raises(ValueError, match="男性 \\+ 女性"):
        moj.parse_totals(sheets)


def test_parse_totals_rejects_a_gap_in_the_years(mfx: SimpleNamespace) -> None:
    sheets = mfx.totals_sheets()
    del sheets["資料1-1②"]

    with pytest.raises(ValueError, match="not consecutive"):
        moj.parse_totals(sheets)


def test_parse_totals_rejects_a_changed_header(mfx: SimpleNamespace) -> None:
    sheets = mfx.totals_sheets()
    sheets["資料1-1①"][5][4] = "認知件数"

    with pytest.raises(ValueError, match="header"):
        moj.parse_totals(sheets)


@pytest.mark.parametrize("which", ["NOTE_U14", "NOTE_GYOKA"])
def test_parse_totals_rejects_a_table_without_the_definition_notes(
    which: str, mfx: SimpleNamespace
) -> None:
    # 断絶の年は注の文言に結び付けてある。注が変わったら読み直すまで止める
    sheets = mfx.totals_sheets()
    sheets["資料1-1①"] = [r for r in sheets["資料1-1①"] if getattr(mfx, which) not in r]

    with pytest.raises(ValueError, match="note"):
        moj.parse_totals(sheets)


def test_parse_totals_rejects_a_missing_figure(mfx: SimpleNamespace) -> None:
    sheets = mfx.totals_sheets()
    sheets["資料1-1①"][6][4] = "…"

    with pytest.raises(ValueError, match="non-integer"):
        moj.parse_totals(sheets)


# ---- 資料 1-2 ---------------------------------------------------------------------------


def test_parse_offenses_gives_one_row_per_year_and_offence(mfx: SimpleNamespace) -> None:
    rows = moj.parse_offenses(mfx.offense_sheets())

    assert len(rows) == 45 * 9  # 参考値のシートは読まない
    assert tuple(rows[0]) == moj.OFFENSES_COLUMNS
    got = {(r["year"], r["crime_label"]): r for r in rows}
    r = got[(1990, "窃盗")]
    assert r["recognized_cases"] == mfx.offense_value(1990, 0, "窃盗")
    assert r["cleared_cases"] == mfx.offense_value(1990, 1, "窃盗")
    assert r["arrested_persons"] == mfx.offense_value(1990, 2, "窃盗")
    assert r["table_no"] == "資料1-2" and r["source"] == "moj_hakusho" and r["iso3"] == "JPN"
    assert got[(1998, "刑法犯")]["recognized_cases"] == mfx.base(1998, 0)


def test_parse_offenses_keeps_a_missing_figure_as_null(mfx: SimpleNamespace) -> None:
    got = {(r["year"], r["crime_label"]): r for r in moj.parse_offenses(mfx.offense_sheets())}

    assert got[(1955, "強盗_強盗致死")]["recognized_cases"] is None
    assert got[(1956, "強盗_強盗致死")]["recognized_cases"] is not None


def test_parse_offenses_rejects_sheets_with_different_columns(mfx: SimpleNamespace) -> None:
    sheets = mfx.offense_sheets()
    sheets["資料1-2②"][5][5] = "強盗（新）"

    with pytest.raises(ValueError, match="header"):
        moj.parse_offenses(sheets)


def test_parse_offenses_rejects_a_table_without_an_offence_it_needs(mfx: SimpleNamespace) -> None:
    sheets = mfx.offense_sheets()
    for name in ("資料1-2①", "資料1-2②", "資料1-2③"):
        sheets[name][5][7] = "窃盗犯"

    with pytest.raises(ValueError, match="窃盗"):
        moj.parse_offenses(sheets)


def test_parse_offenses_rejects_a_missing_metric_sheet(mfx: SimpleNamespace) -> None:
    sheets = mfx.offense_sheets()
    del sheets["資料1-2③"]

    with pytest.raises(ValueError, match="検挙人員"):
        moj.parse_offenses(sheets)


def test_parse_offenses_rejects_a_table_without_the_definition_note(mfx: SimpleNamespace) -> None:
    sheets = mfx.offense_sheets()
    sheets["資料1-2①"] = [r for r in sheets["資料1-2①"] if mfx.NOTE_KOZEN not in r]

    with pytest.raises(ValueError, match="note"):
        moj.parse_offenses(sheets)


def test_parse_offenses_rejects_an_unknown_text_cell(mfx: SimpleNamespace) -> None:
    sheets = mfx.offense_sheets()
    sheets["資料1-2①"][6][5] = "不詳"

    with pytest.raises(ValueError, match="non-integer"):
        moj.parse_offenses(sheets)


# ---- panel rows -------------------------------------------------------------------------


def staged(mfx: SimpleNamespace) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    return moj.parse_totals(mfx.totals_sheets()), moj.parse_offenses(mfx.offense_sheets())


def cell(rows: list[dict[str, object]], year: int, category: str, metric: str) -> object:
    hit = [r for r in rows if (r["year"], r["category"], r["metric"]) == (year, category, metric)]
    assert len(hit) == 1, hit
    return hit[0]["value"]


def test_panel_rows_cover_only_the_years_before_the_police_series(mfx: SimpleNamespace) -> None:
    rows, notes = moj.build_panel_rows(*staged(mfx))

    crime = [r for r in rows if r["metric"] != "population"]
    assert {r["year"] for r in crime} == set(range(1954, 1996))
    assert {r["category"] for r in crime} == {
        "penal_code",
        "juyo",
        "kyoaku",
        "theft",
        "other_penal",
    }
    assert {(r["iso3"], r["unit"], r["group"]) for r in rows} == {("JPN", "national", "total")}
    assert notes == []


def test_panel_rows_compose_the_offence_classes_as_the_police_tables_do(
    mfx: SimpleNamespace,
) -> None:
    rows, _ = moj.build_panel_rows(*staged(mfx))

    def v(crime: str) -> int:
        return int(str(mfx.offense_value(1990, 0, crime)))

    juyo = sum(v(c) for c in moj.JUYO_LABELS)
    assert (
        *("殺人", "強盗", "放火", "不同意性交等", "略取誘拐・人身売買", "不同意わいせつ"),
    ) == moj.JUYO_LABELS
    assert cell(rows, 1990, "penal_code", "recognized_cases") == mfx.base(1990, 0)
    assert cell(rows, 1990, "juyo", "recognized_cases") == juyo
    assert cell(rows, 1990, "kyoaku", "recognized_cases") == sum(
        v(c) for c in ("殺人", "強盗", "放火", "不同意性交等")
    )
    assert cell(rows, 1990, "theft", "recognized_cases") == v("窃盗")
    assert cell(rows, 1990, "other_penal", "recognized_cases") == mfx.base(1990, 0) - juyo
    assert cell(rows, 1990, "theft", "arrested_persons") == mfx.offense_value(1990, 2, "窃盗")


def test_panel_rows_carry_the_definition_regime_in_the_source(mfx: SimpleNamespace) -> None:
    # 定義の違う年は警察庁系列にも互いにも繋げない: source を分けて、意図せず連結されないようにする
    rows, _ = moj.build_panel_rows(*staged(mfx))
    crime = [r for r in rows if r["metric"] != "population"]

    def sources(year: int) -> set[object]:
        return {r["source"] for r in crime if r["year"] == year}

    assert sources(1955) == {"moj_hakusho_def1955"}
    assert sources(1956) == sources(1965) == {"moj_hakusho_def1965"}
    assert sources(1966) == sources(1995) == {"moj_hakusho"}


def test_panel_rows_carry_the_population_of_every_year(mfx: SimpleNamespace) -> None:
    rows, _ = moj.build_panel_rows(*staged(mfx))
    pop = [r for r in rows if r["metric"] == "population"]

    assert [r["year"] for r in pop] == list(range(1954, 1999))
    assert {(r["category"], r["group"], r["source"]) for r in pop} == {
        ("all", "total", "moj_hakusho")
    }
    assert pop[0]["value"] == 81_954_500  # 81,954.5 千人


def test_panel_rows_stop_when_the_two_tables_disagree_on_the_total(mfx: SimpleNamespace) -> None:
    totals, offenses = staged(mfx)
    for r in offenses:
        if (r["year"], r["crime_label"]) == (1990, "刑法犯"):
            r["cleared_cases"] = 1

    with pytest.raises(ValueError, match="1990.*資料 1-1"):
        moj.build_panel_rows(totals, offenses)


def test_panel_rows_report_the_known_one_case_difference_of_2008() -> None:
    def total(year: int, rec: int, clr: int) -> dict[str, object]:
        return {
            **dict.fromkeys(moj.TOTALS_COLUMNS),
            "year": year,
            "recognized_cases": rec,
            "cleared_cases": clr,
            "arrested_persons": 9,
            "population_thousand": 1.0,
            "includes_under14": False,
            "excludes_gyoka": False,
        }

    def offense(year: int, label: str, rec: int, clr: int) -> dict[str, object]:
        return {
            "year": year,
            "crime_label": label,
            "recognized_cases": rec,
            "cleared_cases": clr,
            "arrested_persons": 9,
        }

    totals = [total(2008, 1_826_500, 573_392)]
    offenses = [offense(2008, "刑法犯", 1_826_499, 573_391)]
    offenses += [offense(2008, c, 1, 1) for c in (*moj.JUYO_LABELS, "窃盗")]

    rows, notes = moj.build_panel_rows(totals, offenses)

    assert [r["metric"] for r in rows] == ["population"]  # 2008 年は警察庁系列の範囲
    assert len(notes) == 1 and "2008" in notes[0] and "資料 1-1" in notes[0]


def test_panel_rows_stop_when_a_component_of_juyo_is_missing(mfx: SimpleNamespace) -> None:
    totals, offenses = staged(mfx)
    for r in offenses:
        if (r["year"], r["crime_label"]) == (1990, "放火"):
            r["recognized_cases"] = None

    with pytest.raises(ValueError, match="放火"):
        moj.build_panel_rows(totals, offenses)
