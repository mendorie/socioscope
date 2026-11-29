from types import SimpleNamespace

import pytest

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_crime_japan import jinsui, moj, npa, zairyu
from theme_crime_japan.pipeline import (
    FOREIGN_TABLE,
    JINSUI_TABLE,
    MOJ_OFFENSES_TABLE,
    MOJ_TOTALS_TABLE,
    OFFENSES_TABLE,
    PANEL_COLUMNS,
    PANEL_TABLE,
    THEME,
    ZAIRYU_TABLE,
    build_panel,
)
from theme_crime_japan.wiring import PIPELINE


def make_ctx() -> Context:
    return Context(fetcher=FakeFetcher({}), raw=InMemoryRawStore(), tables=InMemoryTableStore())


def row(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "iso3": "JPN",
        "year": 2025,
        "unit": "national",
        "category": "penal_code",
        "group": "total",
        "metric": "recognized_cases",
        "value": 1,
        "source": "npa",
    }
    base.update(over)
    return base


def test_pipeline_is_registered_with_all_three_stages() -> None:
    assert PIPELINE.slug == THEME == "crime-japan"
    assert set(PIPELINE.stages) == {Stage.FETCH, Stage.STAGE, Stage.MART}


def test_theme_is_discoverable_through_the_entry_point() -> None:
    from socioscope_core.cli import discover_themes

    assert discover_themes()["crime-japan"] is PIPELINE


def npa_ctx(fx: SimpleNamespace, **extra: bytes) -> Context:
    """Fetcher that serves the 令和 7 年版 workbooks (xlsx built in-test); H30 is not served."""
    responses = {
        npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets()),
        npa.url("R07", "foreign"): fx.xlsx_bytes(fx.foreign_sheet(129)),
    }
    responses.update(extra)
    return Context(
        fetcher=FakeFetcher(responses), raw=InMemoryRawStore(), tables=InMemoryTableStore()
    )


def others() -> list[str]:
    """Raw names of every file the fake fetcher does not serve (all but 警察庁 R07)."""
    names = [npa.raw_name(e, k) for e in npa.EDITIONS if e != "R07" for k in npa.keys(e)]
    names += [moj.raw_name(k) for k in moj.tables()]
    names += [jinsui.raw_name(k) for k in jinsui.tables()]
    return sorted(names + [zairyu.raw_name(y) for y in zairyu.years()])


def test_fetch_does_not_download_a_workbook_that_is_already_in_raw(fx: SimpleNamespace) -> None:
    # 年版は確定版の刊行物。再実行のたびに npa.go.jp へ取りに行かない
    ctx = npa_ctx(fx)
    PIPELINE.run(Stage.FETCH, ctx)
    first = list(ctx.fetcher.requested)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert npa.url("R07", "offenses") in first
    new_requests = ctx.fetcher.requested[len(first) :]
    assert npa.url("R07", "offenses") not in new_requests
    assert npa.url("R07", "foreign") not in new_requests
    assert again.written == ()
    assert len(ctx.raw.records()) == 2
    assert any("R07_003.xlsx" in n and "already in raw" in n for n in again.notes)


def test_fetch_stores_each_workbook_with_licence_and_reports_unavailable_editions(
    fx: SimpleNamespace,
) -> None:
    ctx = npa_ctx(fx)

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == (
        "crime-japan/npa_hanzai_tokei/R07_003.xlsx",
        "crime-japan/npa_hanzai_tokei/R07_129.xlsx",
    )
    assert sorted(s.split(":")[0] for s in result.skipped) == others()
    records = ctx.raw.records()
    assert [r.name for r in records] == ["R07_003.xlsx", "R07_129.xlsx"]
    assert {r.license for r in records} == {"PDL1.0（出典：警察庁ウェブサイト）"}
    assert records[0].url == "https://www.npa.go.jp/toukei/soubunkan/R07/excel/R07_003.xlsx"
    assert all(len(r.sha256) == 64 for r in records)


def test_fetch_does_not_store_a_payload_that_is_not_excel(fx: SimpleNamespace) -> None:
    ctx = npa_ctx(fx, **{npa.url("R07", "foreign"): b"<html>Access Denied</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert "crime-japan/npa_hanzai_tokei/R07_129.xlsx" not in result.written
    assert any(s.startswith("R07_129.xlsx: non-xlsx payload") for s in result.skipped)
    assert [r.name for r in ctx.raw.records()] == ["R07_003.xlsx"]


def test_stage_writes_offenses_and_foreign_tables(fx: SimpleNamespace) -> None:
    ctx = npa_ctx(fx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE)
    assert OFFENSES_TABLE == "staged/npa/hanzai_tokei_offenses"
    assert FOREIGN_TABLE == "staged/npa/hanzai_tokei_foreign"
    assert sorted(s.split(":")[0] for s in result.skipped) == others()
    offenses = ctx.tables.read_table(OFFENSES_TABLE)
    assert len(offenses) == 14 * 49
    assert tuple(offenses[0]) == (
        "iso3",
        "year",
        "unit",
        "crime_code",
        "crime_label",
        "recognized_cases",
        "cleared_cases",
        "clearance_rate_pct",
        "arrested_persons",
        "arrested_female",
        "arrested_juvenile",
        "arrested_juvenile_female",
        "edition",
        "table_no",
        "source",
    )
    foreign = ctx.tables.read_table(FOREIGN_TABLE)
    assert len(foreign) == 12
    assert tuple(foreign[0]) == (
        "iso3",
        "year",
        "law_category",
        "group",
        "cleared_cases",
        "arrested_persons",
        "edition",
        "table_no",
        "source",
    )


def test_stage_skips_a_workbook_whose_layout_is_not_recognised(fx: SimpleNamespace) -> None:
    wrong = fx.xlsx_bytes(fx.foreign_sheet(131))  # another edition's table number
    ctx = npa_ctx(fx, **{npa.url("R07", "foreign"): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE,)
    assert any(s.startswith("R07_129.xlsx: layout not recognised") for s in result.skipped)
    assert FOREIGN_TABLE not in ctx.tables.list_tables()


def test_stage_without_raw_writes_nothing() -> None:
    ctx = make_ctx()

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert len(result.skipped) == len(others()) + 2
    assert all("raw missing" in s for s in result.skipped)
    assert ctx.tables.list_tables() == []


def test_mart_builds_the_panel_from_staged(fx: SimpleNamespace) -> None:
    ctx = npa_ctx(fx)
    PIPELINE.run(Stage.FETCH, ctx)
    PIPELINE.run(Stage.STAGE, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,) and result.notes == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert tuple(panel[0]) == PANEL_COLUMNS
    # 5 categories × 3 metrics × (2 national years + 47 prefectures)
    # + 外国人 2 法 × 2 群 × 2 指標 × 2 年
    assert len(panel) == 5 * 3 * 49 + 16
    assert {r["category"] for r in panel} == {
        "penal_code",
        "juyo",
        "kyoaku",
        "theft",
        "other_penal",
        "special_law",
    }
    assert panel == build_panel(panel)


def test_mart_without_staged_writes_no_empty_panel() -> None:
    ctx = make_ctx()

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == ()
    assert any("staged missing" in s for s in result.skipped)
    assert PANEL_TABLE not in ctx.tables.list_tables()


def test_source_filter_leaves_other_sources_alone(fx: SimpleNamespace) -> None:
    base = npa_ctx(fx)
    ctx = Context(
        fetcher=base.fetcher, raw=base.raw, tables=base.tables, sources=frozenset({"other"})
    )

    for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
        result = PIPELINE.run(stage, ctx)
        assert result.written == () and result.skipped == ()
    assert ctx.raw.records() == []


def test_build_panel_sorts_by_key_and_keeps_only_panel_columns() -> None:
    rows = [
        row(year=2025, extra="dropped"),
        row(year=2002),
        row(year=2025, group="foreign_rainichi", metric="arrested_persons"),
    ]
    out = build_panel(rows)

    assert [tuple(r) for r in out] == [PANEL_COLUMNS] * 3
    assert [(r["year"], r["group"]) for r in out] == [
        (2002, "total"),
        (2025, "foreign_rainichi"),
        (2025, "total"),
    ]


def test_build_panel_keeps_offence_category_and_group_apart() -> None:
    rows = [row(category="juyo"), row(category="penal_code"), row(group="japanese")]

    assert len(build_panel(rows)) == 3


def test_build_panel_rejects_duplicate_keys() -> None:
    with pytest.raises(ValueError, match="duplicate panel key"):
        build_panel([row(), row(value=2)])


# ---- moj_hakusho: 法務省 犯罪白書 資料 1-1・1-2 ---------------------------------------------


def moj_ctx(fx: SimpleNamespace, mfx: SimpleNamespace, **extra: bytes) -> Context:
    """Fetcher that serves the two 犯罪白書 workbooks only, restricted to that source."""
    responses = {
        moj.url("totals"): fx.xlsx_bytes(mfx.totals_sheets()),
        moj.url("offenses"): fx.xlsx_bytes(mfx.offense_sheets()),
    }
    responses.update(extra)
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({moj.SOURCE}),
    )


def test_fetch_stores_the_white_paper_tables_with_licence(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx)

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == (
        "crime-japan/moj_hakusho/R07_shiryo1-1.xlsx",
        "crime-japan/moj_hakusho/R07_shiryo1-2.xlsx",
    )
    assert result.skipped == ()
    records = ctx.raw.records()
    assert [r.url for r in records] == [moj.url("totals"), moj.url("offenses")]
    assert {r.license for r in records} == {"PDL1.0（出典：法務省ウェブサイト）"}


def test_fetch_does_not_download_a_white_paper_table_twice(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx)
    PIPELINE.run(Stage.FETCH, ctx)
    first = len(ctx.fetcher.requested)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(ctx.fetcher.requested) == first == 2
    assert again.written == ()
    assert any("R07_shiryo1-1.xlsx" in n and "already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_white_paper_payload_that_is_not_xlsx(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx, **{moj.url("offenses"): b"<html>403 Forbidden</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == ("crime-japan/moj_hakusho/R07_shiryo1-1.xlsx",)
    assert any(s.startswith("R07_shiryo1-2.xlsx: non-xlsx payload") for s in result.skipped)
    assert [r.name for r in ctx.raw.records()] == ["R07_shiryo1-1.xlsx"]


def test_stage_writes_the_white_paper_tables(fx: SimpleNamespace, mfx: SimpleNamespace) -> None:
    ctx = moj_ctx(fx, mfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (MOJ_TOTALS_TABLE, MOJ_OFFENSES_TABLE)
    assert MOJ_TOTALS_TABLE == "staged/moj/hakusho_totals"
    assert MOJ_OFFENSES_TABLE == "staged/moj/hakusho_offenses"
    assert result.skipped == ()
    totals = ctx.tables.read_table(MOJ_TOTALS_TABLE)
    assert len(totals) == 45 and tuple(totals[0]) == moj.TOTALS_COLUMNS
    offenses = ctx.tables.read_table(MOJ_OFFENSES_TABLE)
    assert len(offenses) == 45 * 9 and tuple(offenses[0]) == moj.OFFENSES_COLUMNS


def test_stage_skips_a_white_paper_table_whose_layout_is_not_recognised(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    sheets = mfx.totals_sheets()
    del sheets["資料1-1②"]
    ctx = moj_ctx(fx, mfx, **{moj.url("totals"): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (MOJ_OFFENSES_TABLE,)
    assert any(s.startswith("R07_shiryo1-1.xlsx: layout not recognised") for s in result.skipped)


def test_mart_adds_the_white_paper_years_to_the_panel(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,) and result.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    # 5 categories × 3 metrics × 1954–1995 年
    assert len(panel) == 5 * 3 * 42
    assert {r["source"] for r in panel} == {
        "moj_hakusho",
        "moj_hakusho_def1965",
        "moj_hakusho_def1955",
    }
    assert panel == build_panel(panel)


def test_mart_without_one_white_paper_table_adds_no_rows_from_it(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx, **{moj.url("offenses"): b"<html></html>"})
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == ()
    assert any(MOJ_OFFENSES_TABLE in s and "staged missing" in s for s in result.skipped)


def test_mart_reports_white_paper_tables_that_fail_their_cross_check(
    fx: SimpleNamespace, mfx: SimpleNamespace
) -> None:
    ctx = moj_ctx(fx, mfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    offenses = ctx.tables.read_table(MOJ_OFFENSES_TABLE)
    for r in offenses:
        if (r["year"], r["crime_label"]) == (1990, "刑法犯"):
            r["cleared_cases"] = 1
    ctx.tables.write_table(MOJ_OFFENSES_TABLE, offenses)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == ()
    assert any(s.startswith("moj_hakusho: check failed") for s in result.skipped)


# ---- estat_jinsui: e-Stat 人口推計（総人口・日本人人口）--------------------------------------


def jinsui_ctx(fx: SimpleNamespace, jfx: SimpleNamespace, **extra: bytes) -> Context:
    responses = {jinsui.url(k): fx.xlsx_bytes(sheets) for k, sheets in jfx.books().items()}
    responses.update(extra)
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({jinsui.SOURCE}),
    )


def test_fetch_stores_the_population_files_once(fx: SimpleNamespace, jfx: SimpleNamespace) -> None:
    ctx = jinsui_ctx(fx, jfx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == tuple(
        f"crime-japan/estat_jinsui/{jinsui.raw_name(k)}" for k in jinsui.tables()
    )
    assert result.skipped == () and again.written == ()
    assert len(ctx.fetcher.requested) == 4
    assert {r.license for r in ctx.raw.records()} == {jinsui.LICENSE}
    assert [r.url for r in ctx.raw.records()] == [jinsui.url(k) for k in jinsui.tables()]


def test_fetch_does_not_store_a_population_payload_that_is_not_xlsx(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t1_2025"): b"<html>error</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert any(s.startswith("t1_2025.xlsx: non-xlsx payload") for s in result.skipped)
    assert "t1_2025.xlsx" not in [r.name for r in ctx.raw.records()]


def test_stage_writes_the_population_table(fx: SimpleNamespace, jfx: SimpleNamespace) -> None:
    ctx = jinsui_ctx(fx, jfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE,) and result.skipped == ()
    assert JINSUI_TABLE == "staged/estat/jinsui_national"
    rows = ctx.tables.read_table(JINSUI_TABLE)
    # 1946–2000, 2000–2020, 2020–2024, 2025 年 × 2 区分 × 3 性別
    assert len(rows) == (55 + 21 + 5 + 1) * 6
    assert tuple(rows[0]) == jinsui.COLUMNS


def test_stage_writes_no_population_table_when_a_file_is_not_recognised(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    # 一部の年だけの人口表は分母に使えない: 1 つでも読めなければ staged を書かない
    wrong = fx.xlsx_bytes({"第１表": jfx.age_sheet(2024)})
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t1_2025"): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert any(s.startswith("t1_2025.xlsx: layout not recognised") for s in result.skipped)
    assert JINSUI_TABLE not in ctx.tables.list_tables()


def test_mart_adds_the_population_to_the_panel(fx: SimpleNamespace, jfx: SimpleNamespace) -> None:
    ctx = jinsui_ctx(fx, jfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,) and result.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert len(panel) == 80 + 76  # 総人口 1946–2025、日本人人口 1950–2025
    assert {(r["category"], r["metric"], r["source"]) for r in panel} == {
        ("all", "population", "estat_jinsui")
    }
    assert panel == build_panel(panel)


def test_mart_reports_population_files_that_disagree(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    rows = ctx.tables.read_table(JINSUI_TABLE)
    for r in rows:
        if (r["file"], r["year"], r["group"], r["sex"]) == ("t5_2020_2024", 2020, "total", "both"):
            r["population_thousand"] = 1
    ctx.tables.write_table(JINSUI_TABLE, rows)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == ()
    assert any(s.startswith("estat_jinsui: check failed") for s in result.skipped)


# ---- estat_zairyu: e-Stat 在留外国人統計 第 1 表（各年末の在留外国人数）-----------------------


def zairyu_ctx(fx: SimpleNamespace, zfx: SimpleNamespace, **extra: bytes) -> Context:
    responses = {zairyu.url(y): fx.xlsx_bytes(sheets) for y, sheets in zfx.books().items()}
    responses.update(extra)
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({zairyu.SOURCE}),
    )


def test_fetch_stores_the_foreign_resident_files_once(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == tuple(
        f"crime-japan/estat_zairyu/{zairyu.raw_name(y)}" for y in zairyu.years()
    )
    assert result.skipped == () and again.written == ()
    assert len(ctx.fetcher.requested) == 14
    assert {r.license for r in ctx.raw.records()} == {zairyu.LICENSE}


def test_fetch_does_not_store_a_foreign_resident_payload_that_is_not_xlsx(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): b"<html>error</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert any(s.startswith("zairyu_2020_12.xlsx: non-xlsx payload") for s in result.skipped)
    assert len(ctx.raw.records()) == 13


def test_stage_writes_one_row_per_year_end(fx: SimpleNamespace, zfx: SimpleNamespace) -> None:
    ctx = zairyu_ctx(fx, zfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (ZAIRYU_TABLE,) and result.skipped == ()
    assert ZAIRYU_TABLE == "staged/estat/zairyu_national"
    rows = ctx.tables.read_table(ZAIRYU_TABLE)
    assert [r["year"] for r in rows] == list(range(2012, 2026))
    assert tuple(rows[0]) == zairyu.COLUMNS


def test_stage_reports_a_foreign_resident_file_it_cannot_read(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    wrong = fx.xlsx_bytes(zfx.books()[2019])
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(s.startswith("zairyu_2020_12.xlsx: layout not recognised") for s in result.skipped)
    assert 2020 not in [r["year"] for r in ctx.tables.read_table(ZAIRYU_TABLE)]


def test_mart_adds_the_foreign_residents_to_the_panel(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,) and result.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert len(panel) == 14
    assert {(r["group"], r["metric"], r["source"]) for r in panel} == {
        ("foreign_resident", "population", "estat_zairyu")
    }
    assert panel == build_panel(panel)


def test_mart_adds_no_foreign_residents_when_a_year_is_missing(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    # 年の欠けた分母で 2012 → 最新年の比（H3）を出さない
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): fx.xlsx_bytes(zfx.books()[2019])})
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == ()
    assert any(s.startswith("estat_zairyu: check failed") for s in result.skipped)
