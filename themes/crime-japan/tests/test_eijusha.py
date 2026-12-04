"""警察白書 令和 8 年版 図表 4-10（永住者の検挙状況の推移）の純粋変換。様式は実物、値は合成。"""

from types import SimpleNamespace

import pytest

from theme_crime_japan import eijusha

LAWS = ("all", "penal_code", "special_law")
METRICS = ("cleared_cases", "arrested_persons")


def foreign(
    efx: SimpleNamespace, edition: str = "R07", *, shift: int = 0
) -> list[dict[str, object]]:
    """staged/npa/hanzai_tokei_foreign の形（その他の外国人の検挙人員 = 永住者 + 100 + shift）。"""
    return [
        {
            "iso3": "JPN",
            "year": year,
            "law_category": law,
            "group": group,
            "cleared_cases": 0,
            "arrested_persons": efx.value(law, "arrested_persons", year) + 100 + shift,
            "edition": edition,
        }
        for year in efx.YEARS
        for law in ("penal_code", "special_law")
        for group in ("foreign_other", "foreign_rainichi")
    ]


def test_parse_gives_one_row_per_year_law_category_and_metric(efx: SimpleNamespace) -> None:
    rows = eijusha.parse(efx.sheets())

    assert len(rows) == 60 and all(tuple(r) == eijusha.COLUMNS for r in rows)
    assert eijusha.COLUMNS == (
        "iso3",
        "year",
        "law_category",
        "metric",
        "value",
        "edition",
        "table_no",
        "source",
    )
    keys = [(r["year"], r["law_category"], r["metric"]) for r in rows]
    assert sorted(keys) == sorted((y, w, m) for y in efx.YEARS for w in LAWS for m in METRICS)
    assert {(r["iso3"], r["edition"], r["table_no"], r["source"]) for r in rows} == {
        ("JPN", "R08", "図表4-10", "npa_hakusho_r08")
    }
    for r in rows:
        assert r["value"] == efx.value(r["law_category"], r["metric"], r["year"])
        assert type(r["value"]) is int and type(r["year"]) is int


def test_parse_reads_the_era_header_with_reiwa_gannen_as_2019(efx: SimpleNamespace) -> None:
    special = efx.value("special_law", "arrested_persons", 2019)
    over = {
        ("penal_code", "arrested_persons", 2019): 7,
        ("all", "arrested_persons", 2019): 7 + special,
    }

    rows = eijusha.parse(efx.sheets(over))

    (cell,) = [
        r["value"]
        for r in rows
        if (r["year"], r["law_category"], r["metric"]) == (2019, "penal_code", "arrested_persons")
    ]
    assert cell == 7  # 見出しの 4 列目（令和元）= 2019 年


def test_parse_is_deterministic_and_accepts_integral_floats(efx: SimpleNamespace) -> None:
    sheets = efx.sheets()
    as_float = {
        k: [[float(c) if type(c) is int else c for c in r] for r in v] for k, v in sheets.items()
    }

    assert eijusha.parse(sheets) == eijusha.parse(efx.sheets()) == eijusha.parse(as_float)


def test_parse_rejects_a_workbook_without_the_sheet_or_with_another_title(
    efx: SimpleNamespace,
) -> None:
    sheets = efx.sheets()
    with pytest.raises(ValueError, match="sheet"):
        eijusha.parse({"Sheet1": sheets[efx.SHEET]})
    sheets[efx.SHEET][0][0] = "図表4-10 来日外国人の検挙状況の推移（平成28年～令和7年）"
    with pytest.raises(ValueError, match="title"):
        eijusha.parse(sheets)
    sheets[efx.SHEET][0][0] = "図表4-11 永住者の検挙状況の推移（平成28年～令和7年）"
    with pytest.raises(ValueError, match="title"):
        eijusha.parse(sheets)


@pytest.mark.parametrize(
    ("col", "cell"),
    [(3, "平成29"), (6, 31), (6, "令和2"), (12, 8), (12, None), (4, "29年度")],
)
def test_parse_rejects_a_year_header_that_is_not_2016_to_2025(
    efx: SimpleNamespace, col: int, cell: object
) -> None:
    sheets = efx.sheets()
    sheets[efx.SHEET][2][col] = cell
    with pytest.raises(ValueError, match="year"):
        eijusha.parse(sheets)


def test_parse_rejects_an_eleventh_year_column(efx: SimpleNamespace) -> None:
    sheets = efx.sheets()
    for i, r in enumerate(sheets[efx.SHEET]):
        r.append(8 if i == 2 else (1 if i > 2 else None))
    with pytest.raises(ValueError, match="year"):
        eijusha.parse(sheets)


@pytest.mark.parametrize(
    ("row", "col", "cell"),
    [
        (3, 0, "総数"),
        (5, 1, "特別法犯"),
        (4, 2, "件数（件）"),
        (6, 2, "人員（千人）"),
        (7, 1, None),
    ],
)
def test_parse_rejects_unexpected_row_labels(
    efx: SimpleNamespace, row: int, col: int, cell: object
) -> None:
    sheets = efx.sheets()
    sheets[efx.SHEET][row][col] = cell
    with pytest.raises(ValueError, match="rows"):
        eijusha.parse(sheets)


def test_parse_rejects_a_missing_or_an_extra_row(efx: SimpleNamespace) -> None:
    fewer = efx.sheets()
    del fewer[efx.SHEET][-1]
    with pytest.raises(ValueError, match="rows"):
        eijusha.parse(fewer)
    more = efx.sheets()
    more[efx.SHEET].append([None, "うち窃盗", "人員（人）", *[1] * 10])
    with pytest.raises(ValueError, match="rows"):
        eijusha.parse(more)


def test_parse_ignores_blank_rows_and_notes_under_the_table(efx: SimpleNamespace) -> None:
    sheets = efx.sheets()
    sheets[efx.SHEET] += [[None] * 13, ["注：永住者とは…", *[None] * 12]]

    assert eijusha.parse(sheets) == eijusha.parse(efx.sheets())


@pytest.mark.parametrize("cell", ["－", "-", None, "2,482", 12.5, -1, True])
def test_parse_rejects_a_cell_that_is_not_a_count(efx: SimpleNamespace, cell: object) -> None:
    # 実ファイルに欠損記号は無い: 整数でないセルは NULL にせず止める
    with pytest.raises(ValueError, match="not a count"):
        eijusha.parse(efx.sheets({("special_law", "cleared_cases", 2020): cell}))


@pytest.mark.parametrize("metric", METRICS)
def test_parse_rejects_a_total_that_is_not_penal_code_plus_special_law(
    efx: SimpleNamespace, metric: str
) -> None:
    off = efx.value("all", metric, 2023) + 1
    with pytest.raises(ValueError, match="2023"):
        eijusha.parse(efx.sheets({("all", metric, 2023): off}))


def test_check_passes_when_permanent_residents_do_not_exceed_other_foreigners(
    efx: SimpleNamespace,
) -> None:
    rows = eijusha.parse(efx.sheets())

    eijusha.check_against_foreign(rows, foreign(efx))
    eijusha.check_against_foreign(rows, foreign(efx, shift=-100))  # 等しい年は通す


def test_check_lists_every_year_and_law_category_that_exceeds(efx: SimpleNamespace) -> None:
    rows = eijusha.parse(efx.sheets())
    theirs = foreign(efx)
    for r in theirs:
        if r["group"] == "foreign_other" and (r["year"], r["law_category"]) in {
            (2018, "penal_code"),
            (2024, "special_law"),
        }:
            r["arrested_persons"] = efx.value(r["law_category"], "arrested_persons", r["year"]) - 1

    with pytest.raises(ValueError) as e:
        eijusha.check_against_foreign(rows, theirs)

    text = str(e.value)
    assert "penal_code 2018" in text and "special_law 2024" in text and "2019" not in text


def test_check_compares_with_other_foreigners_and_not_with_rainichi(efx: SimpleNamespace) -> None:
    rows = eijusha.parse(efx.sheets())
    theirs = foreign(efx)
    for r in theirs:
        if r["group"] == "foreign_rainichi":
            r["arrested_persons"] = 0

    eijusha.check_against_foreign(rows, theirs)


def test_check_uses_the_latest_edition_of_a_year(efx: SimpleNamespace) -> None:
    rows = eijusha.parse(efx.sheets())
    stale = [r for r in foreign(efx, "H30", shift=-200) if r["year"] <= 2017]

    eijusha.check_against_foreign(rows, stale + foreign(efx))
    eijusha.check_against_foreign(rows, foreign(efx) + stale)


def test_check_stops_when_a_year_or_a_value_is_missing_on_the_other_side(
    efx: SimpleNamespace,
) -> None:
    rows = eijusha.parse(efx.sheets())
    without = [r for r in foreign(efx) if r["year"] != 2021]
    with pytest.raises(ValueError, match="2021"):
        eijusha.check_against_foreign(rows, without)
    null = foreign(efx)
    for r in null:
        if r["year"] == 2022 and r["group"] == "foreign_other":
            r["arrested_persons"] = None
    with pytest.raises(ValueError, match="2022"):
        eijusha.check_against_foreign(rows, null)
    with pytest.raises(ValueError, match="no rows"):
        eijusha.check_against_foreign([], foreign(efx))
