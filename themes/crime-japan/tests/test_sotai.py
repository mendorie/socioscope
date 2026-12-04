"""警察庁 組織犯罪の情勢 図表 3-10（在留資格別検挙人員）: CSV shaped like the real file."""

from types import SimpleNamespace

import pytest

from theme_crime_japan import npa, sotai

Staged = list[dict[str, object]]


def pick(rows: Staged, year: int, status: str, law: str, stay: str) -> object:
    hit = [
        r
        for r in rows
        if (r["year"], r["status"], r["law_category"], r["stay"]) == (year, status, law, stay)
    ]
    assert len(hit) == 1, hit
    return hit[0]["arrested_persons"]


def find(rows: list[list[str]], status: str, *labels: str) -> list[str]:
    """The CSV row of *status* whose own label cells (columns 1–3) are *labels*."""
    start = next(i for i, r in enumerate(rows) if r[0] == status)
    for r in rows[start:]:
        if [c for c in r[1:4] if c] == list(labels):
            return r
    raise AssertionError(labels)


def test_url_raw_name_and_licence() -> None:
    assert sotai.URL == (
        "https://www.npa.go.jp/publications/statistics/kikakubunseki/r7toukeisotai0310.csv"
    )
    assert sotai.RAW_NAME == "R07_sotai_0310.csv"
    assert sotai.SOURCE == "npa_sotai"
    assert sotai.LICENSE == npa.LICENSE == "PDL1.0（出典：警察庁ウェブサイト）"


def test_parse_gives_one_row_per_year_status_law_and_stay(sfx: SimpleNamespace) -> None:
    rows = sotai.parse(sfx.csv())

    assert (
        tuple(rows[0])
        == sotai.COLUMNS
        == (
            *("iso3", "year", "status", "law_category", "stay", "arrested_persons"),
            *("edition", "table_no", "source"),
        )
    )
    # 総ブロック 9 行、小計のある資格 7 行 × 2、正規滞在だけの資格 3 行、× 10 年
    assert len(rows) == (9 + 7 * 2 + 3) * 10
    assert sorted({r["year"] for r in rows}) == list(range(2016, 2026))  # H28〜R7、R元 = 2019
    assert {r["status"] for r in rows} == {"total", "技能実習", "特定技能", "定住者"}
    assert {(r["iso3"], r["edition"], r["table_no"], r["source"]) for r in rows} == {
        ("JPN", "R07", "図表3-10", "npa_sotai")
    }


def test_parse_reads_the_total_block(sfx: SimpleNamespace) -> None:
    rows = sotai.parse(sfx.csv())

    assert pick(rows, 2019, "total", "penal_code", "total") == sfx.total(
        "penal_code", "total", 2019
    )
    assert pick(rows, 2025, "total", "penal_code", "regular") == (
        sfx.total("penal_code", "regular", 2025)
    )
    assert pick(rows, 2016, "total", "special_law", "illegal") == 100
    assert pick(rows, 2016, "total", "special_law", "overstay") == 95  # 「うち不法残留」
    assert pick(rows, 2016, "total", "all", "total") == 1000 + 500 + 2 * 2016  # カンマ入り


def test_parse_reads_the_status_blocks(sfx: SimpleNamespace) -> None:
    rows = sotai.parse(sfx.csv())

    assert pick(rows, 2021, "技能実習", "penal_code", "regular") == 50
    assert pick(rows, 2021, "技能実習", "special_law", "overstay") == 30
    assert pick(rows, 2021, "技能実習", "all", "total") == 110
    assert pick(rows, 2021, "定住者", "penal_code", "regular") == 70
    assert pick(rows, 2021, "定住者", "all", "total") == 100
    assert not [r for r in rows if r["status"] == "定住者" and r["stay"] == "overstay"]
    assert {r["stay"] for r in rows} == {"total", "regular", "illegal", "overstay"}


def test_a_dash_is_kept_as_null(sfx: SimpleNamespace) -> None:
    rows = sotai.parse(sfx.csv())

    assert pick(rows, 2019, "特定技能", "penal_code", "regular") is None  # 「－」、0 にしない
    assert pick(rows, 2019, "特定技能", "all", "total") is None
    assert pick(rows, 2020, "特定技能", "penal_code", "regular") == 50


def test_payload_guard_accepts_the_table_and_rejects_an_error_page(sfx: SimpleNamespace) -> None:
    assert sotai.looks_like_table(sfx.csv())
    assert not sotai.looks_like_table(b"<html>Access Denied</html>")
    assert not sotai.looks_like_table("図表３－10".encode())  # UTF-8 は様式が違う


def test_a_payload_that_is_not_cp932_is_rejected() -> None:
    with pytest.raises(ValueError, match="cp932"):
        sotai.parse(b"\x81\x00\xff\xfe")


def test_another_title_is_rejected(sfx: SimpleNamespace) -> None:
    rows = sfx.rows()
    rows[0][0] = "図表３－９主な在留資格別検挙人員の推移"

    with pytest.raises(ValueError, match="title"):
        sotai.parse(sfx.csv(rows))


@pytest.mark.parametrize(("col", "cell"), [(7, "R2"), (13, "R8"), (14, "構成比率"), (4, "2016")])
def test_a_changed_year_header_is_rejected(sfx: SimpleNamespace, col: int, cell: str) -> None:
    rows = sfx.rows()
    rows[2][col] = cell

    with pytest.raises(ValueError, match="header"):
        sotai.parse(sfx.csv(rows))


@pytest.mark.parametrize(
    ("labels", "match"),
    [
        (("合計",), "合計"),
        (("刑法犯検挙人員", "小計"), "小計"),
        (("不法滞在",), "小計"),
    ],
)
def test_a_total_block_that_does_not_add_up_is_rejected(
    sfx: SimpleNamespace, labels: tuple[str, ...], match: str
) -> None:
    rows = sfx.rows()
    find(rows, "総検挙人員", *labels)[6] = "9"

    with pytest.raises(ValueError, match=match):
        sotai.parse(sfx.csv(rows))


def test_overstayers_above_illegal_stayers_are_rejected(sfx: SimpleNamespace) -> None:
    rows = sfx.rows()
    find(rows, "総検挙人員", "うち不法残留")[5] = "9,999"

    with pytest.raises(ValueError, match="不法残留"):
        sotai.parse(sfx.csv(rows))


@pytest.mark.parametrize(
    ("status", "labels", "match"),
    [
        ("技能実習", ("不法残留",), "小計"),
        ("技能実習", ("合計",), "合計"),
        ("定住者", ("刑法犯検挙人員", "正規滞在"), "合計"),
    ],
)
def test_a_status_block_that_does_not_add_up_is_rejected(
    sfx: SimpleNamespace, status: str, labels: tuple[str, ...], match: str
) -> None:
    rows = sfx.rows()
    find(rows, status, *labels)[8] = "7"

    with pytest.raises(ValueError, match=match):
        sotai.parse(sfx.csv(rows))


def test_statuses_with_more_regular_stayers_than_the_total_are_rejected(
    sfx: SimpleNamespace,
) -> None:
    rows = sfx.rows()
    for labels in (("合計",), ("刑法犯検挙人員", "正規滞在")):
        row = find(rows, "定住者", *labels)
        row[4] = str(int(row[4]) + 5000)

    with pytest.raises(ValueError, match="正規滞在の和"):
        sotai.parse(sfx.csv(rows))


def test_a_dash_in_part_of_a_block_is_rejected(sfx: SimpleNamespace) -> None:
    rows = sfx.rows()
    find(rows, "技能実習", "不法残留")[9] = "－"
    with pytest.raises(ValueError, match="－"):
        sotai.parse(sfx.csv(rows))

    rows = sfx.rows()
    find(rows, "総検挙人員", "合計")[9] = "－"
    with pytest.raises(ValueError, match="－"):
        sotai.parse(sfx.csv(rows))


@pytest.mark.parametrize("cell", ["x", "1,23", "12.5", "", "-3"])
def test_a_cell_that_is_not_a_count_is_rejected(sfx: SimpleNamespace, cell: str) -> None:
    rows = sfx.rows()
    find(rows, "技能実習", "合計")[10] = cell

    with pytest.raises(ValueError, match="count"):
        sotai.parse(sfx.csv(rows))


def test_unknown_labels_and_block_shapes_are_rejected(sfx: SimpleNamespace) -> None:
    rows = sfx.rows()
    find(rows, "技能実習", "不法残留")[2] = "不法在留"
    with pytest.raises(ValueError, match="label"):
        sotai.parse(sfx.csv(rows))

    rows = sfx.rows()
    find(rows, "技能実習", "特別法犯検挙人員", "小計")[1] = "条例違反検挙人員"
    with pytest.raises(ValueError, match="label"):
        sotai.parse(sfx.csv(rows))

    rows = [r for r in sfx.rows() if [c for c in r[:4] if c] != ["特別法犯検挙人員", "正規滞在"]]
    with pytest.raises(ValueError, match="rows"):
        sotai.parse(sfx.csv(rows))

    rows = sfx.rows()
    find(rows, "定住者", "合計")[0] = "技能実習"
    with pytest.raises(ValueError, match="twice"):
        sotai.parse(sfx.csv(rows))

    rows = [r for r in sfx.rows() if r[0] != "総検挙人員"]
    with pytest.raises(ValueError, match="総検挙人員"):
        sotai.parse(sfx.csv(rows))


# ---- 犯罪統計書（年次別 外国人）との照合 ------------------------------------------------------


def foreign(fx: SimpleNamespace, edition: str = "R07", bump: int = 0) -> Staged:
    years = tuple(range(npa.EDITIONS[edition].year - 9, npa.EDITIONS[edition].year + 1))
    number = npa.table_no(edition, "foreign")
    sheet = fx.foreign_sheet(number, years, h30=edition == "H30", bump=bump)
    return npa.parse_foreign(sheet, edition)


def test_subtotals_match_the_rainichi_arrests_of_the_yearbook(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    sotai.check_against_foreign(sotai.parse(sfx.csv()), foreign(fx))  # no error


def test_the_latest_edition_of_the_yearbook_is_used(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    old = foreign(fx, "H30", bump=7)  # 2016–2018 年が重なり、値が違う旧年版

    sotai.check_against_foreign(sotai.parse(sfx.csv()), old + foreign(fx))


def test_subtotals_that_differ_from_the_yearbook_are_rejected(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    with pytest.raises(ValueError, match="2016"):
        sotai.check_against_foreign(sotai.parse(sfx.csv()), foreign(fx, bump=1))


def test_a_year_missing_from_the_yearbook_is_rejected(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    rows = [r for r in foreign(fx) if r["year"] != 2020]

    with pytest.raises(ValueError, match="2020"):
        sotai.check_against_foreign(sotai.parse(sfx.csv()), rows)
