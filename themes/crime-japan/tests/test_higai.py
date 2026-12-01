"""犯罪統計書 表 52「年次別 財物被害額及び被害回復額」の純粋変換。様式は実物、値は合成。"""

from types import SimpleNamespace

import pytest

from theme_crime_japan import higai

METRICS = (
    "damage_thousand_yen",
    "recovered_thousand_yen",
    "cash_damage_thousand_yen",
    "cash_recovered_thousand_yen",
)


def offenses(hfx: SimpleNamespace, edition: str, *, shift: int = 0) -> list[dict[str, object]]:
    """staged/npa/hanzai_tokei_offenses の形（全国、強盗・窃盗・詐欺の認知件数）。"""
    labels = {"A-b": "A-b 強盗", "C": "C 窃盗犯", "D-a": "D-a 詐欺"}
    return [
        {
            "year": year,
            "unit": "national",
            "crime_code": code,
            "crime_label": labels[code],
            "recognized_cases": hfx.cases(crime, year) + shift,
            "edition": edition,
        }
        for year in hfx.YEARS[edition]
        for crime, code in hfx.CODES.items()
    ]


def test_editions_are_the_three_whose_files_were_checked() -> None:
    assert list(higai.EDITIONS) == ["R07", "R05", "R02"]  # R03 は 2021 年の行が 1,000 倍で不採用
    assert higai.url("R07") == "https://www.npa.go.jp/toukei/soubunkan/R07/excel/R07_052.xlsx"
    assert higai.raw_name("R02") == "R02_052.xlsx"
    assert higai.SOURCE == "npa_hanzai_tokei"


@pytest.mark.parametrize("edition", ["R07", "R05", "R02"])
def test_parse_gives_one_row_per_crime_year_and_metric(hfx: SimpleNamespace, edition: str) -> None:
    rows = higai.parse(hfx.sheets(edition), edition)

    assert len(rows) == 7 * 5 * 4 and all(tuple(r) == higai.COLUMNS for r in rows)
    assert higai.COLUMNS == (
        "iso3",
        "year",
        "crime_label",
        "metric",
        "value",
        "edition",
        "table_no",
        "source",
    )
    keys = [(r["crime_label"], r["year"], r["metric"]) for r in rows]
    assert sorted(keys) == sorted(
        (c, y, m) for c in hfx.CRIMES for y in hfx.YEARS[edition] for m in METRICS
    )
    assert {(r["iso3"], r["edition"], r["table_no"], r["source"]) for r in rows} == {
        ("JPN", edition, 52, "npa_hanzai_tokei")
    }
    for r in rows:
        assert r["value"] == hfx.cells(r["crime_label"], r["year"])[METRICS.index(r["metric"])]
        assert type(r["value"]) is int and type(r["year"]) is int


def test_parse_does_not_read_the_side_table_or_the_block_under_the_notes(
    hfx: SimpleNamespace,
) -> None:
    # 令和 5 年版: 右の「計算用」の表と、注の下の確認用の表（値が 0）は読まない
    rows = higai.parse(hfx.sheets("R05"), "R05")

    assert not [r for r in rows if r["value"] in (0, 7)]


def test_parse_accepts_whole_number_floats(hfx: SimpleNamespace) -> None:
    value = float(hfx.cells("横領", 2022)[0])
    rows = higai.parse(hfx.sheets("R07", {("横領", 2022, 0): value}), "R07")

    (cell,) = [
        r["value"]
        for r in rows
        if (r["crime_label"], r["year"], r["metric"]) == ("横領", 2022, "damage_thousand_yen")
    ]
    assert cell == value and type(cell) is int


def test_parse_rejects_a_total_that_is_not_the_sum_of_the_six_crimes(hfx: SimpleNamespace) -> None:
    over = {("詐欺", 2023, 0): hfx.cells("詐欺", 2023)[0] + 1}
    with pytest.raises(ValueError, match=r"2023.*総数"):
        higai.parse(hfx.sheets("R07", over), "R07")


def test_parse_rejects_cash_above_the_total_amount(hfx: SimpleNamespace) -> None:
    d = hfx.cells("横領", 2021)
    total = hfx.cells("総数", 2021)
    over = {("横領", 2021, 2): d[0] + 1, ("総数", 2021, 2): total[2] - d[2] + d[0] + 1}
    with pytest.raises(ValueError, match="現金"):
        higai.parse(hfx.sheets("R07", over), "R07")


def test_parse_rejects_a_cell_that_is_not_a_count(hfx: SimpleNamespace) -> None:
    for bad in ("-", None, 1.5, -1):
        with pytest.raises(ValueError, match="詐欺 2024"):
            higai.parse(hfx.sheets("R07", {("詐欺", 2024, 1): bad}), "R07")


def test_parse_fails_closed_on_an_unseen_layout(hfx: SimpleNamespace) -> None:
    def broken(edit: object) -> dict[str, list[list[object]]]:
        sheets = hfx.sheets("R07")
        edit(sheets["052"])  # type: ignore[operator]
        return sheets

    def title(rows: list[list[object]]) -> None:
        rows[0][1] = "53　年次別  財物被害額及び被害回復額"

    def unit(rows: list[list[object]]) -> None:
        rows[3][2] = "被害額\n(百万円)"

    def crime(rows: list[list[object]]) -> None:
        rows[4 + 6][0] = "強盗・準強盗"

    def year(rows: list[list[object]]) -> None:
        rows[5][1] = "令和4年"

    def extra(rows: list[list[object]]) -> None:
        rows.insert(9, [None, "2026年", 1, 1, 1.0, 1, 1])

    for edit in (title, unit, crime, year, extra):
        with pytest.raises(ValueError):
            higai.parse(broken(edit), "R07")
    with pytest.raises(ValueError, match="sheet"):
        higai.parse({"Sheet1": hfx.sheets("R07")["052"]}, "R07")
    with pytest.raises(ValueError):
        higai.parse(hfx.sheets("R05"), "R07")  # 年が年版と合わない
    with pytest.raises(KeyError):
        higai.parse(hfx.sheets("R07"), "R03")


def test_check_overlap_accepts_editions_that_agree_on_shared_years(hfx: SimpleNamespace) -> None:
    rows = [r for e in higai.EDITIONS for r in higai.parse(hfx.sheets(e), e)]

    higai.check_overlap(rows)

    assert sorted({r["year"] for r in rows}) == list(range(2016, 2026))


def test_check_overlap_rejects_editions_that_disagree(hfx: SimpleNamespace) -> None:
    # 令和 3 年版の実ファイルにあった形: 重複年の値が 1,000 倍
    r07 = higai.parse(hfx.sheets("R07"), "R07")
    over = {(c, 2021, k): hfx.cells(c, 2021)[k] * 1000 for c in hfx.CRIMES for k in range(4)}
    r05 = higai.parse(hfx.sheets("R05", over), "R05")
    r02 = higai.parse(hfx.sheets("R02"), "R02")

    with pytest.raises(ValueError, match=r"2021.*R07.*R05|2021.*R05.*R07"):
        higai.check_overlap(r07 + r05 + r02)


def test_check_overlap_rejects_a_missing_edition_or_a_gap(hfx: SimpleNamespace) -> None:
    r07 = higai.parse(hfx.sheets("R07"), "R07")
    r02 = higai.parse(hfx.sheets("R02"), "R02")

    with pytest.raises(ValueError, match="R05"):
        higai.check_overlap(r07 + r02)


def test_per_case_reads_the_published_amount_per_case(hfx: SimpleNamespace) -> None:
    per_case = higai.per_case(hfx.sheets("R05"), "R05")

    assert set(per_case) == {(c, y) for c in hfx.CRIMES for y in hfx.YEARS["R05"]}
    damage = hfx.cells("詐欺", 2020)[0]
    assert per_case["詐欺", 2020] == pytest.approx(damage * 1000 / hfx.cases("詐欺", 2020))


def test_check_against_offenses_accepts_matching_recognized_cases(hfx: SimpleNamespace) -> None:
    for edition in higai.EDITIONS:
        sheets = hfx.sheets(edition)
        higai.check_against_offenses(
            higai.parse(sheets, edition), higai.per_case(sheets, edition), offenses(hfx, edition)
        )


def test_check_against_offenses_rejects_a_different_denominator(hfx: SimpleNamespace) -> None:
    # 表 52 の「詐欺」が表 3 の D-a 詐欺と違う範囲なら、被害額 ÷ 1 件当たりが認知件数にならない
    sheets = hfx.sheets("R07")
    rows, per_case = higai.parse(sheets, "R07"), higai.per_case(sheets, "R07")

    with pytest.raises(ValueError, match=r"詐欺 2021"):
        higai.check_against_offenses(rows, per_case, offenses(hfx, "R07", shift=1))
    with pytest.raises(ValueError, match="R07"):
        higai.check_against_offenses(rows, per_case, offenses(hfx, "R05"))  # 同じ年版の表 3 が無い
    renamed = [
        {**r, "crime_label": "D-a 知能犯"} if r["crime_code"] == "D-a" else r
        for r in offenses(hfx, "R07")
    ]
    with pytest.raises(ValueError, match="D-a"):
        higai.check_against_offenses(rows, per_case, renamed)
