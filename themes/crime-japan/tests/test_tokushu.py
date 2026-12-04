"""警察庁「特殊詐欺の認知・検挙状況等について」統計データの純粋変換。様式は実物、値は合成。"""

from types import SimpleNamespace

import pytest

from theme_crime_japan import tokushu

Row = dict[str, object]


def pick(rows: list[Row], series: str, year: int, metric: str) -> list[Row]:
    return [r for r in rows if (r["series"], r["year"], r["metric"]) == (series, year, metric)]


def test_editions_and_constants() -> None:
    assert list(tokushu.EDITIONS) == ["2025", "2024_teisei", "2026H1"]
    main = tokushu.EDITIONS["2025"]
    assert main.url == (
        "https://www.npa.go.jp/bureau/criminal/souni/tokusyusagi/hurikomesagi_toukei2025.xlsx"
    )
    assert (main.raw_name, main.scheme, main.year) == ("tokushu_sagi_2025.xlsx", "r07", 2025)
    h1 = tokushu.EDITIONS["2026H1"]
    assert (h1.scheme, h1.year) == ("r08", 2025)  # 2026 年（暫定値・年の途中）は読まない
    assert tokushu.SOURCE == "npa_tokushu_sagi"
    assert tokushu.LICENSE == "PDL1.0（出典：警察庁ウェブサイト）"
    assert tokushu.COLUMNS == (
        "iso3",
        "year",
        "series",
        "series_label",
        "metric",
        "damage_basis",
        "value",
        "scheme",
        "edition",
        "table_no",
        "source",
    )


def test_parse_gives_the_total_and_ten_types_from_their_first_year(tfx: SimpleNamespace) -> None:
    rows = tokushu.parse(tfx.sheets("2025"), "2025")

    assert all(tuple(r) == tokushu.COLUMNS for r in rows)
    assert {(r["iso3"], r["scheme"], r["edition"], r["source"]) for r in rows} == {
        ("JPN", "r07", "2025", "npa_tokushu_sagi")
    }
    years = {
        s: sorted({r["year"] for r in rows if r["series"] == s})
        for s in ("total", *tfx.ORDER["r07"])
    }
    assert years == {
        "total": list(range(2004, 2026)),
        **{s: list(range(tfx.TYPES[s][2], 2026)) for s in tfx.ORDER["r07"]},
    }
    assert years["yochokin"][0] == 2020 and years["cash_card_theft"][0] == 2018
    for s in years:
        for y in years[s]:
            for m in ("recognized_cases", "recognized_cases_completed", "cleared_cases"):
                (r,) = pick(rows, s, y, m)
                assert r["value"] == tfx.value("r07", s, y, m) and r["damage_basis"] is None
    labels = {r["series"]: (r["series_label"], r["table_no"]) for r in rows}
    assert labels["total"] == ("特殊詐欺", "1")
    assert labels["oreore"] == ("オレオレ詐欺", "2-1(1)")
    assert labels["cash_card_theft"] == ("キャッシュカード詐欺盗", "2-10")


def test_parse_keeps_a_dash_as_null(tfx: SimpleNamespace) -> None:
    rows = tokushu.parse(tfx.sheets("2025"), "2025")

    for series in ("kinyu_shohin", "gamble", "kosai_assen", "other"):
        for metric in ("cleared_cases", "arrested_persons"):
            (r,) = pick(rows, series, 2010, metric)
            assert r["value"] is None
            assert pick(rows, series, 2011, metric)[0]["value"] is not None


def test_parse_reads_the_basis_of_the_damage_from_the_row_label(tfx: SimpleNamespace) -> None:
    rows = tokushu.parse(tfx.sheets("2025"), "2025")

    def basis(series: str, year: int) -> dict[object, object]:
        return {r["damage_basis"]: r["value"] for r in pick(rows, series, year, "damage_yen")}

    full = tfx.value("r07", "oreore", 2009, "damage_yen")
    # 「被害総額（平成22年～実質的な被害総額）」: 2009 年までは被害総額、2010 年から実質的な被害総額
    assert basis("oreore", 2009) == {"gross": full}
    assert basis("oreore", 2010) == {"effective": tfx.value("r07", "oreore", 2010, "damage_yen")}
    assert set(basis("total", 2009)) == {"gross"} and set(basis("total", 2010)) == {"effective"}
    # 「被害総額（平成25年～…）」
    assert set(basis("kakuu_ryokin", 2012)) == {"gross"}
    assert set(basis("kakuu_ryokin", 2013)) == {"effective"}
    # 還付金詐欺は「被害総額（既遂のみ）」だけ、預貯金詐欺の年次の表は「実質的な被害総額」
    assert set(basis("kanpukin", 2015)) == {"completed_only"}
    assert set(basis("yochokin", 2021)) == {"effective"}
    # 月別の表がある年（年版の年と前年）は「既遂のみ」と「実質的」の 2 行
    d = tfx.value("r07", "oreore", 2025, "damage_yen")
    assert basis("oreore", 2025) == {"completed_only": d - 1, "effective": d}
    assert set(basis("oreore", 2024)) == {"completed_only", "effective"}
    assert set(basis("oreore", 2023)) == {"effective"}


def test_parse_reads_reiwa_gannen_as_2019(tfx: SimpleNamespace) -> None:
    over = {("oreore", 2019, "arrested_persons"): 7}
    total = tfx.value("r07", "total", 2019, "arrested_persons")
    over[("total", 2019, "arrested_persons")] = (
        total - tfx.value("r07", "oreore", 2019, "arrested_persons") + 7
    )
    rows = tokushu.parse(tfx.sheets("2025", over), "2025")

    assert pick(rows, "oreore", 2019, "arrested_persons")[0]["value"] == 7


def test_parse_rejects_a_total_that_is_not_the_sum_of_the_types(tfx: SimpleNamespace) -> None:
    for metric in ("recognized_cases", "damage_yen", "arrested_persons"):
        over = {("kanpukin", 2017, metric): tfx.value("r07", "kanpukin", 2017, metric) + 1}
        with pytest.raises(ValueError, match=r"2017.*total"):
            tokushu.parse(tfx.sheets("2025", over), "2025")


def test_parse_rejects_a_monthly_block_that_disagrees_with_the_annual_table(
    tfx: SimpleNamespace,
) -> None:
    # 前年（2024 年）は月別の表の合計と年次の表の両方にある
    over = {("total", 2024, "cleared_cases"): 1}
    with pytest.raises(ValueError, match=r"total 2024 cleared_cases"):
        tokushu.parse(tfx.sheets("2025", annual_over=over), "2025")


def test_parse_rejects_months_that_do_not_add_up(tfx: SimpleNamespace) -> None:
    sheets = tfx.sheets("2025")
    rows = sheets[" "]
    i = next(i for i, r in enumerate(rows) if len(r) > 1 and r[1] == "認知件数")
    rows[i][7] = 1  # ２月

    with pytest.raises(ValueError, match="月"):
        tokushu.parse(sheets, "2025")


def test_parse_fails_closed_on_an_unseen_layout(tfx: SimpleNamespace) -> None:
    def broken(edit: object, edition: str = "2025") -> dict[str, list[list[object]]]:
        sheets = tfx.sheets(edition)
        edit(sheets[" "])  # type: ignore[operator]
        return sheets

    def find(rows: list[list[object]], text: str) -> int:
        return next(i for i, r in enumerate(rows) if len(r) > 1 and r[1] == text)

    def title(rows: list[list[object]]) -> None:
        rows[3][7] = "特殊詐欺の認知・検挙状況等について（令和７年\n１月～１１月）"

    def section(rows: list[list[object]]) -> None:
        rows[find(rows, "２－２　預貯金詐欺")][1] = "２－２　ニセ警察詐欺"

    def label(rows: list[list[object]]) -> None:
        rows[find(rows, "検挙人員")][1] = "検挙人員（うち少年）"

    def year(rows: list[list[object]]) -> None:
        rows[find(rows, "平成２０年以前")][6] = "17年"

    def cell(rows: list[list[object]]) -> None:
        rows[find(rows, "平成２０年以前") + 1][5] = "･･･"

    def end(rows: list[list[object]]) -> None:
        del rows[find(rows, "３　組織的犯罪処罰法違反")]

    for edit in (title, section, label, year, cell, end):
        with pytest.raises(ValueError):
            tokushu.parse(broken(edit), "2025")
    with pytest.raises(ValueError, match="sheet"):
        tokushu.parse({**tfx.sheets("2025"), "Sheet2": []}, "2025")
    with pytest.raises(ValueError):
        tokushu.parse(tfx.sheets("2024_teisei"), "2025")  # 表題の期間が年版と合わない
    with pytest.raises(ValueError):
        tokushu.parse(tfx.sheets("2026H1"), "2025")


def test_parse_of_the_2026_first_half_file_reads_only_full_years(tfx: SimpleNamespace) -> None:
    rows = tokushu.parse(tfx.sheets("2026H1"), "2026H1")

    assert {(r["scheme"], r["edition"]) for r in rows} == {("r08", "2026H1")}
    assert max(r["year"] for r in rows) == 2025  # type: ignore[type-var]
    assert not [r for r in rows if r["value"] == 6]  # 1〜6 月の表（合成値 6）は読まない
    assert {r["series"] for r in rows} == {"total", *tfx.ORDER["r08"]}
    for series in ("sns_investment", "sns_romance"):
        assert sorted({r["year"] for r in rows if r["series"] == series}) == [2023, 2024, 2025]
        assert pick(rows, series, 2023, "cleared_cases")[0]["value"] is None
        (d,) = pick(rows, series, 2024, "damage_yen")
        assert (d["damage_basis"], d["value"]) == (
            "effective",
            tfx.value("r08", series, 2024, "damage_yen"),
        )
    assert {r["year"] for r in rows if r["series"] == "nise_keisatsu"} == {2025}
    labels = {r["series"]: (r["series_label"], r["table_no"]) for r in rows}
    assert labels["sns_investment"] == ("SNS型投資詐欺", "2-1")
    assert labels["oreore"] == ("オレオレ詐欺", "2-4(1)")
    # 令和 8 年からの整理: 2023 年からの総数は SNS 型の 2 手口を含む
    assert pick(rows, "total", 2023, "recognized_cases")[0]["value"] == tfx.value(
        "r08", "total", 2023, "recognized_cases"
    )


def test_check_overlap_accepts_the_previous_edition(tfx: SimpleNamespace) -> None:
    new = tokushu.parse(tfx.sheets("2025"), "2025")
    old = tokushu.parse(tfx.sheets("2024_teisei"), "2024_teisei")

    assert tokushu.check_overlap(new, old) > 800  # 照合したセルの数


def test_check_overlap_rejects_a_revised_value(tfx: SimpleNamespace) -> None:
    new = tokushu.parse(tfx.sheets("2025"), "2025")
    v = tfx.value("r07", "oreore", 2015, "recognized_cases")
    t = tfx.value("r07", "total", 2015, "recognized_cases")
    over = {("oreore", 2015, "recognized_cases"): v + 1, ("total", 2015, "recognized_cases"): t + 1}
    old = tokushu.parse(tfx.sheets("2024_teisei", over), "2024_teisei")

    with pytest.raises(ValueError, match=r"oreore 2015 recognized_cases"):
        tokushu.check_overlap(new, old)
    with pytest.raises(ValueError, match="no overlap"):
        tokushu.check_overlap(new, [])


def test_check_schemes_accepts_the_total_minus_sns_types(tfx: SimpleNamespace) -> None:
    r07 = tokushu.parse(tfx.sheets("2025"), "2025")
    r08 = tokushu.parse(tfx.sheets("2026H1"), "2026H1")

    tokushu.check_schemes(r07, r08)


def test_check_schemes_rejects_a_total_that_does_not_reconcile(tfx: SimpleNamespace) -> None:
    r07 = tokushu.parse(tfx.sheets("2025"), "2025")
    # r08 の資料の中では 総数 = 手口の和 が成り立つが、SNS 型を引いても r07 の総数に戻らない
    v = tfx.value("r08", "yochokin", 2024, "recognized_cases")
    t = tfx.value("r08", "total", 2024, "recognized_cases")
    over = {
        ("yochokin", 2024, "recognized_cases"): v + 1,
        ("total", 2024, "recognized_cases"): t + 1,
    }
    r08 = tokushu.parse(tfx.sheets("2026H1", over), "2026H1")

    with pytest.raises(ValueError, match=r"total 2024 recognized_cases"):
        tokushu.check_schemes(r07, r08)


def test_check_schemes_rejects_a_type_that_changed_before_2025(tfx: SimpleNamespace) -> None:
    r07 = tokushu.parse(tfx.sheets("2025"), "2025")
    r08 = tokushu.parse(tfx.sheets("2026H1"), "2026H1")
    changed = [
        {**r, "value": 1}
        if (r["series"], r["year"], r["metric"]) == ("kanpukin", 2020, "cleared_cases")
        else r
        for r in r08
    ]

    with pytest.raises(ValueError, match=r"kanpukin 2020 cleared_cases"):
        tokushu.check_schemes(r07, changed)


def test_sns_rows_are_the_two_sns_series(tfx: SimpleNamespace) -> None:
    r08 = tokushu.parse(tfx.sheets("2026H1"), "2026H1")

    rows = tokushu.sns_rows(r08)

    assert len(rows) == 2 * 3 * 5 and all(tuple(r) == tokushu.COLUMNS for r in rows)
    assert {r["series"] for r in rows} == {"sns_investment", "sns_romance"}
    assert {r["year"] for r in rows} == {2023, 2024, 2025}
    assert len([r for r in rows if r["value"] is None]) == 4
