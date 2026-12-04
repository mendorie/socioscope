"""治安の認識（H6）: 手入力表の検証、警察白書 図表特-34 の変換、両者の照合。"""

from importlib import resources
from types import SimpleNamespace

import pytest

from theme_crime_japan import survey

Staged = list[dict[str, object]]


def one(rows: Staged, series: str, year: int) -> dict[str, object]:
    hit = [r for r in rows if (r["series"], r["survey_year"]) == (series, year)]
    assert len(hit) == 1, hit
    return hit[0]


def share(rows: Staged, year: int, option: str) -> object:
    hit = [r for r in rows if (r["year"], r["option"]) == (year, option)]
    assert len(hit) == 1, hit
    return hit[0]["share_pct"]


# ---- 手入力表（治安の認識）---------------------------------------------------------------


def test_perception_rows_keep_the_entered_values_with_types_and_nulls(vfx: SimpleNamespace) -> None:
    rows = survey.parse_perception(vfx.perception_csv())

    assert len(rows) == 6 and tuple(rows[0]) == survey.PERCEPTION_COLUMNS
    r2004 = one(rows, "cao_interview", 2004)
    assert (r2004["iso3"], r2004["year"], r2004["source"]) == ("JPN", 2004, "survey_chian_manual")
    assert (r2004["n"], r2004["better"], r2004["worse_total"]) == (2000, 2.5, 85.0)
    assert isinstance(r2004["n"], int) and isinstance(r2004["worse_total"], float)
    assert r2004["no_answer"] is None and r2004["note"] is None
    assert one(rows, "cao_interview", 2012)["neither"] is None  # 選択肢なし
    npa_row = one(rows, "npa_internet", 2021)
    assert (npa_row["better_total"], npa_row["better"], npa_row["worse"]) == (20.5, None, None)
    assert npa_row["note"] == "参考値"


def test_perception_keeps_the_published_subtotal_when_the_parts_add_up_differently(
    vfx: SimpleNamespace,
) -> None:
    # 公表の小計は丸め前の値から計算される: 8.5 + 35.4 = 43.9 でも小計は 44.0 のまま
    row = one(survey.parse_perception(vfx.perception_csv()), "cao_mail", 2021)

    assert (row["better"], row["somewhat_better"], row["better_total"]) == (8.5, 35.4, 44.0)


def test_perception_rejects_a_table_with_other_columns(vfx: SimpleNamespace) -> None:
    header = [c for c in vfx.PERCEPTION_HEADER if c != "verified"]

    with pytest.raises(ValueError, match="columns"):
        survey.parse_perception(vfx.table_csv(header, vfx.perception_rows()))


def test_perception_rejects_an_empty_table(vfx: SimpleNamespace) -> None:
    with pytest.raises(ValueError, match="no rows"):
        survey.parse_perception(vfx.perception_csv([]))


def test_perception_rejects_a_repeated_series_and_year(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()

    with pytest.raises(ValueError, match="cao_interview 2004.*twice"):
        survey.parse_perception(vfx.perception_csv([*rows, rows[0]]))


def test_perception_rejects_an_unknown_series(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()
    rows[0]["series"] = "cao_web"

    with pytest.raises(ValueError, match="unknown series 'cao_web'"):
        survey.parse_perception(vfx.perception_csv(rows))


@pytest.mark.parametrize("value", ["100.1", "-0.1", "8割", "nan"])
def test_perception_rejects_a_share_outside_0_to_100(vfx: SimpleNamespace, value: str) -> None:
    rows = vfx.perception_rows()
    rows[5]["better_total"] = value

    with pytest.raises(ValueError, match="npa_internet 2021: better_total"):
        survey.parse_perception(vfx.perception_csv(rows))


def test_perception_rejects_a_row_without_the_worse_subtotal(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()
    rows[5]["worse_total"] = ""

    with pytest.raises(ValueError, match="npa_internet 2021: worse_total is empty"):
        survey.parse_perception(vfx.perception_csv(rows))


@pytest.mark.parametrize(
    ("column", "value", "total"),
    [("better", "2.7", "better_total"), ("worse", "44.3", "worse_total")],
)
def test_perception_rejects_parts_more_than_a_tenth_away_from_the_subtotal(
    vfx: SimpleNamespace, column: str, value: str, total: str
) -> None:
    rows = vfx.perception_rows()
    rows[0][column] = value  # 0.2 below / above the entered subtotal

    with pytest.raises(ValueError, match=f"cao_interview 2004: {total}"):
        survey.parse_perception(vfx.perception_csv(rows))


def test_perception_rejects_a_row_with_only_one_part_of_a_subtotal(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()
    rows[0]["somewhat_worse"] = ""

    with pytest.raises(ValueError, match="cao_interview 2004: worse_total.*both or neither"):
        survey.parse_perception(vfx.perception_csv(rows))


def test_perception_rejects_parts_without_their_subtotal(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()
    rows[0]["better_total"] = ""

    with pytest.raises(ValueError, match="cao_interview 2004: better_total"):
        survey.parse_perception(vfx.perception_csv(rows))


@pytest.mark.parametrize("url", ["http://survey.example.test/a.html", "", "survey.example.test"])
def test_perception_rejects_a_source_url_that_is_not_https(vfx: SimpleNamespace, url: str) -> None:
    rows = vfx.perception_rows()
    rows[4]["source_url"] = url

    with pytest.raises(ValueError, match="cao_mail 2021: source_url"):
        survey.parse_perception(vfx.perception_csv(rows))


@pytest.mark.parametrize(("column", "value"), [("survey_year", "令和3"), ("n", "5,000"), ("n", "")])
def test_perception_rejects_a_year_or_sample_size_that_is_not_an_integer(
    vfx: SimpleNamespace, column: str, value: str
) -> None:
    rows = vfx.perception_rows()
    rows[5][column] = value

    with pytest.raises(ValueError, match=column):
        survey.parse_perception(vfx.perception_csv(rows))


# ---- 手入力表（悪くなった理由、H6b）--------------------------------------------------------


def test_reasons_rows_keep_the_entered_values(vfx: SimpleNamespace) -> None:
    rows = survey.parse_reasons(vfx.reasons_csv())

    assert len(rows) == 2 and tuple(rows[0]) == survey.REASONS_COLUMNS
    assert rows[0] == {
        "iso3": "JPN",
        "year": 2004,
        "survey_year": 2004,
        "base_n": 1800,
        "reason_label": "外国人の不法滞在者が増えたから",
        "share_pct": 50.5,
        "rank_note": "複数回答",
        "source_title": "内閣府世論調査（2004）",
        "source_url": "https://survey.example.test/2004/2-1.html",
        "verified": "合成",
        "source": "survey_chian_manual",
    }


def test_reasons_reject_other_columns_repeats_bad_shares_and_non_https(
    vfx: SimpleNamespace,
) -> None:
    rows = vfx.reasons_rows()
    with pytest.raises(ValueError, match="columns"):
        survey.parse_reasons(vfx.table_csv(vfx.REASONS_HEADER[:-1], rows))
    with pytest.raises(ValueError, match="2004.*twice"):
        survey.parse_reasons(vfx.reasons_csv([*rows, rows[0]]))
    with pytest.raises(ValueError, match="2006: share_pct"):
        survey.parse_reasons(vfx.reasons_csv([rows[0], rows[1] | {"share_pct": "101"}]))
    with pytest.raises(ValueError, match="2006: source_url"):
        survey.parse_reasons(vfx.reasons_csv([rows[0], rows[1] | {"source_url": "ftp://x"}]))
    with pytest.raises(ValueError, match="2006: reason_label"):
        survey.parse_reasons(vfx.reasons_csv([rows[0], rows[1] | {"reason_label": ""}]))
    with pytest.raises(ValueError, match="no rows"):
        survey.parse_reasons(vfx.reasons_csv([]))


# ---- 警察白書 平成 30 年版 図表特-34 --------------------------------------------------------


def test_hakusho_takes_the_block_of_the_ten_year_question_only(vfx: SimpleNamespace) -> None:
    rows = survey.parse_hakusho(vfx.sheets())

    assert len(rows) == 24 and tuple(rows[0]) == survey.HAKUSHO_COLUMNS
    assert {r["year"] for r in rows} == {2004, 2006, 2012, 2017}
    assert {(r["iso3"], r["source"]) for r in rows} == {("JPN", "npa_hakusho_h30")}
    assert share(rows, 2004, "よくなったと思う") == 2.5
    assert share(rows, 2017, "どちらかと言えば悪くなったと思う") == 47.5
    # 別の設問のブロックにも「わからない」があるが、そちらの値（86 など）は入らない
    assert [share(rows, y, "わからない") for y in vfx.YEARS] == [1.5, 0.5, 3.0, 4.0]
    assert "そう思う" not in {r["option"] for r in rows}


def test_hakusho_reads_a_dash_as_null(vfx: SimpleNamespace) -> None:
    rows = survey.parse_hakusho(vfx.sheets())

    assert [share(rows, y, "どちらともいえない") for y in vfx.YEARS] == [4.5, 5.0, None, None]
    assert isinstance(share(rows, 2006, "どちらともいえない"), float)  # the sheet has the int 5


def test_hakusho_rejects_a_workbook_without_the_sheet_or_the_question(
    vfx: SimpleNamespace,
) -> None:
    sheets = vfx.sheets()
    with pytest.raises(ValueError, match="sheet 特-34 not found"):
        survey.parse_hakusho({"Sheet1": sheets["特-34"]})
    without = [r for r in sheets["特-34"] if "ここ10年間" not in str(r[0])]
    with pytest.raises(ValueError, match="question"):
        survey.parse_hakusho({"特-34": without})


def test_hakusho_rejects_other_years_in_the_header(vfx: SimpleNamespace) -> None:
    sheets = vfx.sheets()
    head = [r for r in sheets["特-34"] if str(r[1]).startswith("区分")][-1]
    i = next(i for i, r in enumerate(sheets["特-34"]) if r is head)
    sheets["特-34"][i] = [None, head[1], "平成16年", "18年", "24年", "30年"]

    with pytest.raises(ValueError, match="header"):
        survey.parse_hakusho(sheets)


def test_hakusho_rejects_a_missing_or_unknown_option(vfx: SimpleNamespace) -> None:
    fewer = {k: v for k, v in vfx.VALUES.items() if not k.startswith("わからない")}
    with pytest.raises(ValueError, match="options"):
        survey.parse_hakusho(vfx.sheets(fewer))
    renamed = {
        ("無回答（％）" if k.startswith("わからない") else k): v for k, v in vfx.VALUES.items()
    }
    with pytest.raises(ValueError, match="options"):
        survey.parse_hakusho(vfx.sheets(renamed))


def test_hakusho_rejects_a_cell_that_is_not_a_share(vfx: SimpleNamespace) -> None:
    values = {k: list(v) for k, v in vfx.VALUES.items()}
    values["悪くなったと思う（％）"][1] = "＊"

    with pytest.raises(ValueError, match="悪くなったと思う 2006"):
        survey.parse_hakusho(vfx.sheets(values))


def test_hakusho_rejects_a_year_whose_options_do_not_add_up_to_100(vfx: SimpleNamespace) -> None:
    values = {k: list(v) for k, v in vfx.VALUES.items()}
    values["悪くなったと思う（％）"][3] = 31.5  # 13.5 → 31.5: 2017 年の和が 118

    with pytest.raises(ValueError, match="2017.*sum"):
        survey.parse_hakusho(vfx.sheets(values))


# ---- 照合: 手入力表の cao_interview × 警察白書 ---------------------------------------------


def test_check_passes_when_every_option_of_the_four_surveys_is_identical(
    vfx: SimpleNamespace,
) -> None:
    survey.check_against_hakusho(
        survey.parse_perception(vfx.perception_csv()), survey.parse_hakusho(vfx.sheets())
    )


def test_check_names_every_cell_that_differs(vfx: SimpleNamespace) -> None:
    perception = survey.parse_perception(vfx.perception_csv())
    one(perception, "cao_interview", 2006)["dont_know"] = 0.6
    one(perception, "cao_interview", 2012)["neither"] = 0.0  # the table has 「-」

    with pytest.raises(ValueError) as e:
        survey.check_against_hakusho(perception, survey.parse_hakusho(vfx.sheets()))

    assert "2006 dont_know: 0.6 != 0.5" in str(e.value)
    assert "2012 neither: 0.0 != None" in str(e.value)


def test_check_fails_when_the_survey_years_are_not_the_years_of_the_table(
    vfx: SimpleNamespace,
) -> None:
    hakusho = survey.parse_hakusho(vfx.sheets())
    rows = [r for r in vfx.perception_rows() if r["survey_year"] != "2017"]

    with pytest.raises(ValueError, match="years"):
        survey.check_against_hakusho(survey.parse_perception(vfx.perception_csv(rows)), hakusho)


def test_check_ignores_the_series_the_table_does_not_cover(vfx: SimpleNamespace) -> None:
    perception = survey.parse_perception(vfx.perception_csv())
    one(perception, "cao_mail", 2021)["worse"] = 99.0

    survey.check_against_hakusho(perception, survey.parse_hakusho(vfx.sheets()))


# ---- リポジトリ内の実 CSV -------------------------------------------------------------------


def _packaged(name: str) -> str:
    return resources.files("theme_crime_japan").joinpath(name).read_text(encoding="utf-8")


def test_the_packaged_perception_table_passes_validation() -> None:
    rows = survey.parse_perception(_packaged(survey.PERCEPTION_CSV))

    assert len(rows) == 10
    assert [r["survey_year"] for r in rows if r["series"] == "cao_interview"] == [
        2004,
        2006,
        2012,
        2017,
    ]
    assert [r["survey_year"] for r in rows if r["series"] == "npa_internet"] == list(
        range(2021, 2026)
    )
    r2012 = one(rows, "cao_interview", 2012)
    # 小計は公表値（81.1）。選択肢の和は 81.2 で、置き換えていない
    assert (r2012["worse_total"], r2012["somewhat_worse"], r2012["worse"]) == (81.1, 52.6, 28.6)
    assert all(str(r["verified"]).startswith("2026-11-29") for r in rows)


def test_the_packaged_reasons_table_passes_validation() -> None:
    rows = survey.parse_reasons(_packaged(survey.REASONS_CSV))

    assert [(r["survey_year"], r["base_n"], r["share_pct"]) for r in rows] == [
        (2004, 1816, 54.4),
        (2006, 1513, 55.1),
        (2012, 1587, 28.2),
    ]
