"""e-Stat 出入国管理統計 出国外国人の滞在期間（短期滞在者）: sheets shaped like the real files."""

from types import SimpleNamespace

import pytest

from theme_crime_japan import nyukan

Rows = list[list[object]]

BINS = (
    *("le_5d", "le_10d", "le_15d", "le_20d", "le_1m", "le_2m", "le_3m", "le_6m"),
    *("le_1y", "le_2y", "le_3y", "le_5y", "le_10y", "gt_10y", "unknown"),
)
LABELS = (
    *("5日以内", "10日以内", "15日以内", "20日以内", "1月以内", "2月以内", "3月以内", "6月以内"),
    *("1年以内", "2年以内", "3年以内", "5年以内", "10年以内", "10年を超える", "不詳"),
)


def only(book: dict[str, Rows]) -> Rows:
    (rows,) = book.values()
    return rows


def test_source_licence_urls_and_raw_names() -> None:
    assert nyukan.SOURCE == "estat_nyukan"
    assert "政府標準利用規約2.0" in nyukan.LICENSE and "出入国管理統計" in nyukan.LICENSE
    assert nyukan.years() == tuple(range(2012, 2022))
    assert nyukan.url(2012) == (
        "https://www.e-stat.go.jp/stat-search/file-download?statInfId=000021238897&fileKind=0"
    )
    assert nyukan.url(2021) == (
        "https://www.e-stat.go.jp/stat-search/file-download?statInfId=000032216467&fileKind=4"
    )
    assert nyukan.raw_stem(2012) == "nyukan_short_stay_2012"
    assert nyukan.raw_name(2012, "xls") == "nyukan_short_stay_2012.xls"
    assert nyukan.raw_names(2012) == (
        "nyukan_short_stay_2012.xls",
        "nyukan_short_stay_2012.xlsx",
    )


def test_ext_of_tells_xls_from_xlsx_by_magic() -> None:
    assert nyukan.ext_of(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest") == "xls"
    assert nyukan.ext_of(b"PK\x03\x04rest") == "xlsx"
    assert nyukan.ext_of(b"<html>Access Denied</html>") is None


def test_parse_gives_one_row_per_bin_of_the_total_row(nfx: SimpleNamespace) -> None:
    rows = nyukan.parse(2012, nfx.sheet(2012), "nyukan_short_stay_2012.xls")

    assert (
        tuple(rows[0])
        == nyukan.COLUMNS
        == ("iso3", "year", "bin", "bin_label", "departures", "total", "file", "source")
    )
    assert tuple(r["bin"] for r in rows) == nyukan.BINS == BINS
    assert tuple(r["bin_label"] for r in rows) == LABELS  # NFKC、2 行の見出しは 1 つに
    assert [r["departures"] for r in rows] == nfx.counts(2012)
    assert all(type(r["departures"]) is int and type(r["total"]) is int for r in rows)
    assert {r["total"] for r in rows} == {sum(nfx.counts(2012))}
    assert {(r["iso3"], r["year"], r["file"], r["source"]) for r in rows} == {
        ("JPN", 2012, "nyukan_short_stay_2012.xls", "estat_nyukan")
    }


def test_parse_does_not_read_the_nationality_rows(nfx: SimpleNamespace) -> None:
    book = nfx.sheet(2015)
    rows = only(book)
    rows[7][4] = "x"  # アジアの行は読まないので、壊れていても止まらない
    rows.append(["", "総数", "", 1.0, *[0.0] * 15])  # 国籍の列にある「総数」は総数の行ではない

    assert len(nyukan.parse(2015, book, "f")) == 15


def test_parse_reads_the_one_row_header_layout_of_2021(nfx: SimpleNamespace) -> None:
    rows = nyukan.parse(2021, nfx.narrow_sheet(2021), "nyukan_short_stay_2021.xlsx")

    assert tuple(r["bin_label"] for r in rows) == LABELS
    assert [r["departures"] for r in rows] == nfx.counts(2021)
    assert {r["total"] for r in rows} == {sum(nfx.counts(2021))}


def test_parse_rejects_an_unknown_heading_in_the_one_row_header_layout(
    nfx: SimpleNamespace,
) -> None:
    book = nfx.narrow_sheet(2021)
    only(book)[1][5] = "21日以内"

    with pytest.raises(ValueError, match="階級の見出し.*21日以内"):
        nyukan.parse(2021, book, "f")


def test_parse_absorbs_width_spaces_and_line_breaks_in_the_header(nfx: SimpleNamespace) -> None:
    book = nfx.sheet(2013)
    rows = only(book)
    rows[2][4] = "5日 以内"
    rows[2][17], rows[3][17] = "１０年を\n超える", ""
    rows[2][18] = "不　詳"
    rows[5][0] = "総　数"

    assert tuple(r["bin_label"] for r in nyukan.parse(2013, book, "f")) == LABELS


@pytest.mark.parametrize(
    ("col", "label"), [(4, "７日以内"), (8, "30日以内"), (17, "10年超"), (18, "不明")]
)
def test_parse_rejects_a_bin_heading_it_does_not_know(
    nfx: SimpleNamespace, col: int, label: str
) -> None:
    book = nfx.sheet(2012)
    only(book)[2][col] = label
    only(book)[3][col] = ""

    with pytest.raises(ValueError, match="2012.*階級の見出し"):
        nyukan.parse(2012, book, "f")


def test_parse_rejects_an_added_or_a_missing_bin(nfx: SimpleNamespace) -> None:
    added = nfx.sheet(2012)
    for i, r in enumerate(only(added)):
        r.append("90日以内" if i == 2 else 0.0 if i == 5 else "")
    missing = nfx.sheet(2012)
    for r in only(missing):
        del r[10]

    for book in (added, missing):
        with pytest.raises(ValueError, match="階級の見出し"):
            nyukan.parse(2012, book, "f")


def test_parse_rejects_bins_that_do_not_add_up_to_the_total(nfx: SimpleNamespace) -> None:
    book = nfx.sheet(2012)
    only(book)[5][6] += 1.0

    with pytest.raises(ValueError, match="階級の和"):
        nyukan.parse(2012, book, "f")


@pytest.mark.parametrize("bad", ["-", "", 1.5, -1.0, None, True])
def test_parse_rejects_a_cell_that_is_not_a_count(nfx: SimpleNamespace, bad: object) -> None:
    book = nfx.sheet(2012)
    only(book)[5][9] = bad

    with pytest.raises(ValueError, match="2012"):
        nyukan.parse(2012, book, "f")


def test_parse_rejects_another_table(nfx: SimpleNamespace) -> None:
    book = nfx.sheet(2012)
    only(book)[0][0] = "14　国籍・地域別　出国外国人の滞在期間"

    with pytest.raises(ValueError, match="title"):
        nyukan.parse(2012, book, "f")


def test_parse_rejects_a_sheet_of_another_year(nfx: SimpleNamespace) -> None:
    # 年を確かめられるのはシート名（YY-00-NN）だけ。違う年の年報を取り違えたら止まる
    with pytest.raises(ValueError, match="2013"):
        nyukan.parse(2013, nfx.sheet(2012), "f")


def test_parse_rejects_a_sheet_name_without_a_year(nfx: SimpleNamespace) -> None:
    book = {"Sheet1": only(nfx.sheet(2012))}

    with pytest.raises(ValueError, match="year"):
        nyukan.parse(2012, book, "f")


def test_parse_rejects_a_workbook_with_more_than_one_table(nfx: SimpleNamespace) -> None:
    book = nfx.sheet(2012) | {"12-00-16": only(nfx.sheet(2012))}

    with pytest.raises(ValueError, match="sheet"):
        nyukan.parse(2012, book, "f")


def test_parse_rejects_a_table_without_or_with_two_total_rows(nfx: SimpleNamespace) -> None:
    none = nfx.sheet(2012)
    only(none)[5][0] = "合計"
    two = nfx.sheet(2012)
    only(two).append(list(only(two)[5]))

    for book in (none, two):
        with pytest.raises(ValueError, match="総数"):
            nyukan.parse(2012, book, "f")


def all_rows(nfx: SimpleNamespace, years: tuple[int, ...]) -> list[dict[str, object]]:
    return [r for y in years for r in nyukan.parse(y, nfx.sheet(y), "f")]


def test_check_years_accepts_the_ten_consecutive_years(nfx: SimpleNamespace) -> None:
    assert nyukan.check_years(all_rows(nfx, nfx.YEARS)) == tuple(range(2012, 2022))


def test_check_years_rejects_a_missing_year(nfx: SimpleNamespace) -> None:
    years = tuple(y for y in nfx.YEARS if y != 2016)

    with pytest.raises(ValueError, match="2016"):
        nyukan.check_years(all_rows(nfx, years))


def test_check_years_rejects_a_year_without_all_bins_or_with_a_bin_twice(
    nfx: SimpleNamespace,
) -> None:
    rows = all_rows(nfx, nfx.YEARS)

    with pytest.raises(ValueError, match="2012"):
        nyukan.check_years(rows[1:])
    with pytest.raises(ValueError, match="2012"):
        nyukan.check_years([rows[0], *rows])


def test_check_years_rejects_a_year_outside_the_range(nfx: SimpleNamespace) -> None:
    rows = all_rows(nfx, nfx.YEARS)

    with pytest.raises(ValueError, match="2022"):
        nyukan.check_years([*rows, *({**r, "year": 2022} for r in rows[:15])])
