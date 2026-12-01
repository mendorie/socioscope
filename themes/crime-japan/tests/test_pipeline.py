from types import SimpleNamespace

import pytest

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_crime_japan import (
    eijusha,
    higai,
    jinsui,
    moj,
    npa,
    nyukan,
    sotai,
    survey,
    tokushu,
    zairyu,
)
from theme_crime_japan.pipeline import (
    EIJUSHA_TABLE,
    FOREIGN_TABLE,
    FRAUD_MODUS_TABLE,
    HAKUSHO_CHIAN_TABLE,
    HIGAI_TABLE,
    JINSUI_AGE_TABLE,
    JINSUI_PREF_TABLE,
    JINSUI_TABLE,
    MOJ_OFFENSES_TABLE,
    MOJ_TOTALS_TABLE,
    NPA_AGE_TABLE,
    NYUKAN_TABLE,
    OFFENSES_TABLE,
    PANEL_COLUMNS,
    PANEL_TABLE,
    PERCEPTION_TABLE,
    REASONS_TABLE,
    SNS_TABLE,
    SOTAI_TABLE,
    THEFT_MODUS_TABLE,
    THEME,
    TOKUSHU_TABLE,
    ZAIRYU_AGE_TABLE,
    ZAIRYU_PREF_TABLE,
    ZAIRYU_STATUS_AGE_TABLE,
    ZAIRYU_TABLE,
    build_panel,
)
from theme_crime_japan.pipeline import stage as stage_fn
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
    """Raw names of every file the fake fetcher does not serve (all but 警察庁 R07 表 3・129)."""
    names = [npa.raw_name(e, k) for e in npa.EDITIONS if e != "R07" for k in npa.keys(e)]
    names += [npa.raw_name("R07", k) for k in npa.keys("R07")[2:]]  # 表 45・5・6
    names += [sotai.RAW_NAME, survey.RAW_NAME, eijusha.RAW_NAME]
    names += [higai.raw_name(e) for e in higai.EDITIONS]  # 表 52
    names += [e.raw_name for e in tokushu.EDITIONS.values()]
    names += [moj.raw_name(k) for k in moj.tables()]
    names += [nyukan.raw_stem(y) for y in nyukan.years()]  # 拡張子は取得した中身で決まる
    names += [jinsui.raw_name(k) for k in jinsui_keys()]
    names += [zairyu.age_raw_name(y) for y in zairyu.age_years()]
    names += [zairyu.pref_raw_name(y) for y in zairyu.pref_years()]
    # 資格 × 年齢のテーブルデータ。2024・2025 年末は都道府県別と同じファイルなので 1 回だけ
    names += [zairyu.status_raw_name(y) for y in zairyu.status_years() if y < 2024]
    return sorted(names + [zairyu.raw_name(y) for y in zairyu.years()])


def jinsui_keys() -> tuple[str, ...]:
    """総人口の系列の 4 ファイル＋年齢別の 5 ファイル＋都道府県別の 2 ファイル（t1_2025 と
    t5_2020_2024 は 2 つの表が使うので 1 回）。"""
    return tuple(dict.fromkeys((*jinsui.tables(), *jinsui.age_tables(), *jinsui.pref_tables())))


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

    # 理由の手入力表（H6b）は raw に依らないので、ソースを絞らない stage では常に書かれる
    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, REASONS_TABLE)
    assert OFFENSES_TABLE == "staged/npa/hanzai_tokei_offenses"
    assert FOREIGN_TABLE == "staged/npa/hanzai_tokei_foreign"
    assert sorted(s.split(":")[0] for s in result.skipped) == sorted([*others(), PERCEPTION_TABLE])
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

    assert result.written == (OFFENSES_TABLE, REASONS_TABLE)
    assert any(s.startswith("R07_129.xlsx: layout not recognised") for s in result.skipped)
    assert FOREIGN_TABLE not in ctx.tables.list_tables()


def test_stage_without_raw_writes_nothing_derived_from_raw() -> None:
    ctx = make_ctx()

    result = PIPELINE.run(Stage.STAGE, ctx)

    # raw に依らない理由の手入力表（H6b）だけが書かれる。認識の手入力表は照合できないので書かれない
    assert result.written == (REASONS_TABLE,)
    assert len(result.skipped) == len(others()) + 3
    unchecked = f"{PERCEPTION_TABLE}: cannot be checked, not written"
    assert [s for s in result.skipped if "raw missing" not in s] == [
        f"{unchecked} (H30_hakusho_ufz00340.xlsx missing: run fetch)"
    ]
    assert ctx.tables.list_tables() == [REASONS_TABLE]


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


# ---- npa_hanzai_tokei: 表 45 年次別 犯行時の年齢・性別 検挙人員 -------------------------------


def npa_age_ctx(fx: SimpleNamespace, age: bytes | None = None) -> Context:
    """npa_ctx plus 表 45, restricted to the source."""
    payload = fx.xlsx_bytes(fx.age_sheets()) if age is None else age
    base = npa_ctx(fx, **{npa.url("R07", "age"): payload})
    return Context(
        fetcher=base.fetcher, raw=base.raw, tables=base.tables, sources=frozenset({npa.SOURCE})
    )


def test_fetch_stores_the_age_table_once(fx: SimpleNamespace) -> None:
    ctx = npa_age_ctx(fx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    assert "crime-japan/npa_hanzai_tokei/R07_045.xlsx" in result.written
    record = next(r for r in ctx.raw.records() if r.name == "R07_045.xlsx")
    assert record.url == "https://www.npa.go.jp/toukei/soubunkan/R07/excel/R07_045.xlsx"
    assert record.license == npa.LICENSE
    assert ctx.fetcher.requested.count(npa.url("R07", "age")) == 1


def test_fetch_does_not_store_an_age_table_payload_that_is_not_xlsx(fx: SimpleNamespace) -> None:
    ctx = npa_age_ctx(fx, b"<html>Access Denied</html>")

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert any(s.startswith("R07_045.xlsx: non-xlsx payload") for s in result.skipped)
    assert "R07_045.xlsx" not in [r.name for r in ctx.raw.records()]


def test_stage_writes_the_age_table(fx: SimpleNamespace) -> None:
    ctx = npa_age_ctx(fx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, NPA_AGE_TABLE)
    assert NPA_AGE_TABLE == "staged/npa/hanzai_tokei_age"
    rows = ctx.tables.read_table(NPA_AGE_TABLE)
    assert len(rows) == 3 * 2 * 9 * 2 and tuple(rows[0]) == npa.AGE_COLUMNS
    total = sum(
        int(str(r["arrested_persons"]))
        for r in rows
        if (r["crime_label"], r["year"]) == ("刑法犯総数", 2025)
    )
    assert total == fx.metrics(700, 2025)[2]  # 表 3 の刑法犯総数・全国の検挙人員


def test_stage_does_not_write_an_age_table_that_disagrees_with_table_3(
    fx: SimpleNamespace,
) -> None:
    # 2023 年は表 3（2024・2025 年）に無い → 照合できない年を含む表は書かない
    ctx = npa_age_ctx(fx, fx.xlsx_bytes(fx.age_sheets((2023, 2024, 2025))))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE)
    assert any(
        s.startswith(f"{NPA_AGE_TABLE}: check failed") and "2023" in s for s in result.skipped
    )
    assert NPA_AGE_TABLE not in ctx.tables.list_tables()


def test_stage_does_not_write_an_age_table_without_table_3(fx: SimpleNamespace) -> None:
    ctx = npa_age_ctx(fx)
    ctx.fetcher.responses[npa.url("R07", "offenses")] = b"<html></html>"
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (FOREIGN_TABLE,)
    assert any(s.startswith(f"{NPA_AGE_TABLE}: check failed") for s in result.skipped)


def test_stage_skips_an_age_table_whose_layout_is_not_recognised(fx: SimpleNamespace) -> None:
    ctx = npa_age_ctx(fx, fx.xlsx_bytes(fx.foreign_sheet(129)))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE)
    assert any(s.startswith("R07_045.xlsx: layout not recognised") for s in result.skipped)


def test_mart_is_the_same_with_and_without_the_age_table(fx: SimpleNamespace) -> None:
    # 年齢の次元は panel に無い: staged だけで、mart は変わらない
    with_age, without = npa_age_ctx(fx), npa_ctx(fx)
    for ctx in (with_age, without):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert NPA_AGE_TABLE in with_age.tables.list_tables()
    assert with_age.tables.read_table(PANEL_TABLE) == without.tables.read_table(PANEL_TABLE)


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
    books = {**jfx.pref_books(), **jfx.books(), **jfx.age_books()}
    responses = {jinsui.url(k): fx.xlsx_bytes(sheets) for k, sheets in books.items()}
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
        f"crime-japan/estat_jinsui/{jinsui.raw_name(k)}" for k in jinsui_keys()
    )
    assert result.skipped == () and again.written == ()
    assert len(ctx.fetcher.requested) == 11  # 2 つの表が使うファイルは 1 回だけ
    assert {r.license for r in ctx.raw.records()} == {jinsui.LICENSE}
    assert [r.url for r in ctx.raw.records()] == [jinsui.url(k) for k in jinsui_keys()]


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

    assert result.written == (JINSUI_TABLE, JINSUI_AGE_TABLE, JINSUI_PREF_TABLE)
    assert result.skipped == ()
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
    assert ctx.tables.list_tables() == []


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


def test_stage_writes_the_population_by_age_table(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)

    assert JINSUI_AGE_TABLE == "staged/estat/jinsui_age"
    rows = ctx.tables.read_table(JINSUI_AGE_TABLE)
    assert len(rows) == 10 * 101 * 2 and tuple(rows[0]) == jinsui.AGE_COLUMNS
    assert sorted({r["year"] for r in rows}) == list(range(2016, 2026))
    assert [(r["year"], r["age"], r["sex"]) for r in rows[:3]] == [
        (2016, 0, "male"),
        (2016, 0, "female"),
        (2016, 1, "male"),
    ]


def test_stage_writes_no_population_by_age_table_when_a_year_is_not_recognised(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    # 年の欠けた年齢別人口は基準率の分母に使えない。総人口の系列はそのまま書く
    wrong = fx.xlsx_bytes({"第１表": jfx.db_sheet(2021)})
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("age_2022"): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE, JINSUI_PREF_TABLE)
    assert any(s.startswith("age_2022.xlsx: layout not recognised") for s in result.skipped)
    assert JINSUI_AGE_TABLE not in ctx.tables.list_tables()


def test_stage_writes_no_population_by_age_table_that_disagrees_with_the_national_series(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    sheet = jfx.db_sheet(2023)
    sheet[9][10] += 1  # 総数 男女計
    sheet[9][11] += 1  # 総数 男（表の中の検算は通るが、総人口の系列と 1 違う）
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("age_2023"): fx.xlsx_bytes({"第１表": sheet})})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE, JINSUI_PREF_TABLE)
    assert any(
        s.startswith(f"{JINSUI_AGE_TABLE}: check failed") and "2023" in s for s in result.skipped
    )
    assert JINSUI_AGE_TABLE not in ctx.tables.list_tables()


def test_stage_writes_no_population_by_age_table_without_the_national_series(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t5_2020_2024"): b"<html></html>"})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert any(s.startswith(f"{JINSUI_AGE_TABLE}: check failed") for s in result.skipped)


def test_mart_population_rows_do_not_depend_on_the_age_files(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    missing = {jinsui.url(k): b"<html></html>" for k in jinsui.age_tables() if k != "t1_2025"}
    full, partial = jinsui_ctx(fx, jfx), jinsui_ctx(fx, jfx, **missing)
    for ctx in (full, partial):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert JINSUI_AGE_TABLE not in partial.tables.list_tables()
    assert full.tables.read_table(JINSUI_TABLE) == partial.tables.read_table(JINSUI_TABLE)
    assert full.tables.read_table(PANEL_TABLE) == partial.tables.read_table(PANEL_TABLE)


def test_stage_writes_the_population_by_prefecture_table(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)

    assert JINSUI_PREF_TABLE == "staged/estat/jinsui_pref"
    rows = ctx.tables.read_table(JINSUI_PREF_TABLE)
    assert len(rows) == 14 * 47 and tuple(rows[0]) == jinsui.PREF_COLUMNS
    assert [(r["year"], r["unit"]) for r in rows[:2]] == [(2012, "pref:01"), (2012, "pref:02")]
    assert sorted({r["year"] for r in rows}) == list(range(2012, 2026))
    for year in (2012, 2020, 2025):
        total = sum(int(str(r["population_thousand"])) for r in rows if r["year"] == year)
        assert total == jfx.pop(year)


def test_stage_writes_no_population_by_prefecture_table_when_a_file_is_not_recognised(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    # 年の欠けた都道府県別人口はパネルの分母に使えない。他の 2 表はそのまま書く
    wrong = fx.xlsx_bytes(jfx.pref_books()["t5_2020_2024"])
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t2_2025"): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE, JINSUI_AGE_TABLE)
    assert any(s.startswith("t2_2025.xlsx: layout not recognised") for s in result.skipped)
    assert JINSUI_PREF_TABLE not in ctx.tables.list_tables()


def test_stage_writes_no_population_by_prefecture_table_whose_national_row_disagrees(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    book = jfx.pref_books()["t2_2025"]
    national = next(r for r in book["第２表"] if len(r) > 7 and str(r[7]).startswith("全国"))
    national[12] += 1  # 都道府県の和との差は許容幅の中だが、総人口の系列と 1 違う
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t2_2025"): fx.xlsx_bytes(book)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE, JINSUI_AGE_TABLE)
    assert any(
        s.startswith(f"{JINSUI_PREF_TABLE}: check failed") and "2025" in s for s in result.skipped
    )


def test_stage_writes_no_population_by_prefecture_table_when_files_disagree_on_a_shared_year(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    book = jfx.pref_books()["t5_2000_2020"]
    sheet = book["総人口 (2015年～2020年)"]
    sheet[11][9] += 1  # 北海道 2020 年
    sheet[12][9] -= 1  # 青森県 2020 年（和は変えない）
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t5_2000_2020"): fx.xlsx_bytes(book)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (JINSUI_TABLE, JINSUI_AGE_TABLE)
    assert any(
        s.startswith(f"{JINSUI_PREF_TABLE}: check failed") and "2020 pref:01" in s
        for s in result.skipped
    )


def test_stage_writes_no_population_by_prefecture_table_without_the_national_series(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t1_2000_2020"): b"<html></html>"})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert any(s.startswith(f"{JINSUI_PREF_TABLE}: check failed") for s in result.skipped)


def test_stage_reports_a_missing_shared_population_file_once(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    ctx = jinsui_ctx(fx, jfx, **{jinsui.url("t5_2020_2024"): b"<html></html>"})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.skipped.count("t5_2020_2024.xlsx: raw missing (run fetch)") == 1
    assert JINSUI_PREF_TABLE not in ctx.tables.list_tables()


def test_other_population_tables_do_not_depend_on_the_prefecture_files(
    fx: SimpleNamespace, jfx: SimpleNamespace
) -> None:
    missing = {jinsui.url(k): b"<html></html>" for k in ("t5_2000_2020", "t2_2025")}
    full, partial = jinsui_ctx(fx, jfx), jinsui_ctx(fx, jfx, **missing)
    for ctx in (full, partial):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert JINSUI_PREF_TABLE not in partial.tables.list_tables()
    for table in (JINSUI_TABLE, JINSUI_AGE_TABLE, PANEL_TABLE):
        assert full.tables.read_table(table) == partial.tables.read_table(table)
    assert "pref" not in {str(r["unit"])[:4] for r in full.tables.read_table(PANEL_TABLE)}


# ---- estat_zairyu: e-Stat 在留外国人統計 第 1 表（各年末の在留外国人数）-----------------------


_TABLE_DATA_BYTES: dict[int, bytes] = {}


def table_data_bytes(fx: SimpleNamespace, zfx: SimpleNamespace, year: int) -> bytes:
    """The table-data workbook of one year (built once: the builders are deterministic)."""
    if year not in _TABLE_DATA_BYTES:
        _TABLE_DATA_BYTES[year] = fx.xlsx_bytes(zfx.table_data(year))
    return _TABLE_DATA_BYTES[year]


def zairyu_ctx(fx: SimpleNamespace, zfx: SimpleNamespace, **extra: bytes) -> Context:
    responses = {zairyu.url(y): fx.xlsx_bytes(sheets) for y, sheets in zfx.books().items()}
    responses |= {zairyu.age_url(y): fx.xlsx_bytes(b) for y, b in zfx.age_books().items()}
    responses |= {zairyu.pref_url(y): fx.xlsx_bytes(b) for y, b in zfx.pref_books().items()}
    # テーブルデータ（2024・2025 年末は都道府県別と同じ URL。両方の集計に合うファイルで上書きする）
    responses |= {zairyu.status_url(y): table_data_bytes(fx, zfx, y) for y in zairyu.status_years()}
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

    assert result.written == (
        *(f"crime-japan/estat_zairyu/{zairyu.raw_name(y)}" for y in zairyu.years()),
        *(f"crime-japan/estat_zairyu/{zairyu.age_raw_name(y)}" for y in zairyu.age_years()),
        *(f"crime-japan/estat_zairyu/{zairyu.pref_raw_name(y)}" for y in zairyu.pref_years()),
        *(f"crime-japan/estat_zairyu/zairyu_table_data_{y}_12.xlsx" for y in range(2016, 2024)),
    )
    assert result.skipped == () and again.written == ()
    # 2024・2025 年末のテーブルデータは都道府県別と同じファイル: 取得も raw も 1 回だけ
    assert len(ctx.fetcher.requested) == 14 + 10 + 14 + 8
    assert any("46 already in raw" in n for n in again.notes)
    urls = [r.url for r in ctx.raw.records()]
    assert urls[14:24] == [zairyu.age_url(y) for y in range(2016, 2026)]
    assert urls[24:38] == [zairyu.pref_url(y) for y in range(2012, 2026)]
    assert urls[38:] == [zairyu.status_url(y) for y in range(2016, 2024)]
    assert {r.license for r in ctx.raw.records()} == {zairyu.LICENSE}


def test_fetch_does_not_store_a_foreign_resident_payload_that_is_not_xlsx(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): b"<html>error</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert any(s.startswith("zairyu_2020_12.xlsx: non-xlsx payload") for s in result.skipped)
    assert len(ctx.raw.records()) == 13 + 10 + 14 + 8


def test_stage_writes_one_row_per_year_end(fx: SimpleNamespace, zfx: SimpleNamespace) -> None:
    ctx = zairyu_ctx(fx, zfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (
        ZAIRYU_TABLE,
        ZAIRYU_AGE_TABLE,
        ZAIRYU_PREF_TABLE,
        ZAIRYU_STATUS_AGE_TABLE,
    )
    assert result.skipped == ()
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


def test_stage_writes_the_foreign_residents_by_age_table(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)

    assert ZAIRYU_AGE_TABLE == "staged/estat/zairyu_age"
    rows = ctx.tables.read_table(ZAIRYU_AGE_TABLE)
    # 各歳 81 区分（2016・2017 は不詳つき 82）× 男女、2022 年末から 5 歳階級 17 × 男・女・その他
    assert len(rows) == 2 * 82 * 2 + 4 * 81 * 2 + 4 * 17 * 3
    assert tuple(rows[0]) == zairyu.AGE_COLUMNS
    assert sorted({r["year"] for r in rows}) == list(range(2016, 2026))
    for year in (2016, 2021, 2025):
        total = sum(int(str(r["foreign_residents"])) for r in rows if r["year"] == year)
        assert total == zfx.total(year)


def test_stage_leaves_out_a_year_whose_age_table_cannot_be_read(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    wrong = fx.xlsx_bytes(zfx.age_books()[2023])
    ctx = zairyu_ctx(fx, zfx, **{zairyu.age_url(2024): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (
        ZAIRYU_TABLE,
        ZAIRYU_AGE_TABLE,
        ZAIRYU_PREF_TABLE,
        ZAIRYU_STATUS_AGE_TABLE,
    )
    assert any(
        s.startswith("zairyu_age_2024_12.xlsx: layout not recognised") for s in result.skipped
    )
    years = {r["year"] for r in ctx.tables.read_table(ZAIRYU_AGE_TABLE)}
    assert years == set(range(2016, 2026)) - {2024}


def test_stage_leaves_out_a_year_whose_ages_disagree_with_the_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    sheets = zfx.age_books()[2019]
    total_row = next(iter(sheets.values()))[5]
    for col in (1, 2, 4):  # 総数 計・男、0 歳 男: 表の中の検算は通るが、第 1 表より 1 多い
        total_row[col] += 1
    ctx = zairyu_ctx(fx, zfx, **{zairyu.age_url(2019): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(
        s.startswith("zairyu_age_2019_12.xlsx: check failed") and "2019" in s
        for s in result.skipped
    )
    assert 2019 not in {r["year"] for r in ctx.tables.read_table(ZAIRYU_AGE_TABLE)}


def test_stage_leaves_out_an_age_year_without_a_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): b"<html></html>"})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(s.startswith("zairyu_age_2020_12.xlsx: check failed") for s in result.skipped)
    assert 2020 not in {r["year"] for r in ctx.tables.read_table(ZAIRYU_AGE_TABLE)}


def test_mart_foreign_resident_rows_do_not_depend_on_the_age_files(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    missing = {zairyu.age_url(y): b"<html></html>" for y in zairyu.age_years()}
    full, partial = zairyu_ctx(fx, zfx), zairyu_ctx(fx, zfx, **missing)
    for ctx in (full, partial):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert ZAIRYU_AGE_TABLE not in partial.tables.list_tables()
    assert full.tables.read_table(PANEL_TABLE) == partial.tables.read_table(PANEL_TABLE)


def test_stage_writes_the_foreign_residents_by_prefecture_table(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)

    assert ZAIRYU_PREF_TABLE == "staged/estat/zairyu_pref"
    rows = ctx.tables.read_table(ZAIRYU_PREF_TABLE)
    assert len(rows) == 14 * 48 and tuple(rows[0]) == zairyu.PREF_COLUMNS
    assert [(r["year"], r["unit"]) for r in rows[46:49]] == [
        (2012, "pref:47"),
        (2012, "unknown"),
        (2013, "pref:01"),
    ]
    for year in range(2012, 2026):
        total = sum(int(str(r["foreign_residents"])) for r in rows if r["year"] == year)
        assert total == zfx.total(year)


def test_stage_leaves_out_a_year_whose_prefecture_table_cannot_be_read(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    wrong = fx.xlsx_bytes(zfx.pref_books()[2025])
    ctx = zairyu_ctx(fx, zfx, **{zairyu.pref_url(2024): wrong, zairyu.pref_url(2014): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (
        ZAIRYU_TABLE,
        ZAIRYU_AGE_TABLE,
        ZAIRYU_PREF_TABLE,
        ZAIRYU_STATUS_AGE_TABLE,
    )
    for year in (2014, 2024):
        assert any(
            s.startswith(f"zairyu_pref_{year}_12.xlsx: layout not recognised")
            for s in result.skipped
        )
    years = {r["year"] for r in ctx.tables.read_table(ZAIRYU_PREF_TABLE)}
    assert years == set(range(2012, 2026)) - {2014, 2024}


def test_stage_leaves_out_a_year_whose_prefectures_disagree_with_the_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    sheets = zfx.pref_books()[2016]
    rows = next(iter(sheets.values()))
    rows[4][2] += 1  # 総数
    rows[5][2] += 1  # 北海道: 表の中の検算は通るが、第 1 表より 1 多い
    ctx = zairyu_ctx(fx, zfx, **{zairyu.pref_url(2016): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(
        s.startswith("zairyu_pref_2016_12.xlsx: check failed") and "2016" in s
        for s in result.skipped
    )
    assert 2016 not in {r["year"] for r in ctx.tables.read_table(ZAIRYU_PREF_TABLE)}


def test_stage_leaves_out_a_prefecture_year_without_a_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.url(2020): b"<html></html>"})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(s.startswith("zairyu_pref_2020_12.xlsx: check failed") for s in result.skipped)
    assert 2020 not in {r["year"] for r in ctx.tables.read_table(ZAIRYU_PREF_TABLE)}


def test_fetch_does_not_store_a_prefecture_payload_that_is_not_xlsx(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.pref_url(2025): b"<html>error</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.skipped == ("zairyu_pref_2025_12.xlsx: non-xlsx payload",)
    assert "zairyu_pref_2025_12.xlsx" not in [r.name for r in ctx.raw.records()]


def test_other_foreign_resident_tables_do_not_depend_on_the_prefecture_files(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    missing = {zairyu.pref_url(y): b"<html></html>" for y in zairyu.pref_years()}
    full, partial = zairyu_ctx(fx, zfx), zairyu_ctx(fx, zfx, **missing)
    for ctx in (full, partial):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert ZAIRYU_PREF_TABLE not in partial.tables.list_tables()
    for table in (ZAIRYU_TABLE, ZAIRYU_AGE_TABLE, PANEL_TABLE):
        assert full.tables.read_table(table) == partial.tables.read_table(table)
    assert {r["unit"] for r in full.tables.read_table(PANEL_TABLE)} == {"national"}


# 在留資格 × 性別 × 年齢（テーブルデータ、2016–2025 年末）


def staged_status(ctx: Context) -> list[dict[str, object]]:
    return ctx.tables.read_table(ZAIRYU_STATUS_AGE_TABLE)


def test_stage_writes_the_foreign_residents_by_status_and_age_table(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert ZAIRYU_STATUS_AGE_TABLE == "staged/estat/zairyu_status_age"
    assert result.written[-1] == ZAIRYU_STATUS_AGE_TABLE and result.skipped == ()
    rows = staged_status(ctx)
    assert tuple(rows[0]) == zairyu.STATUS_AGE_COLUMNS
    assert sorted({int(str(r["year"])) for r in rows}) == list(range(2016, 2026))
    assert [r["year"] for r in rows] == sorted(int(str(r["year"])) for r in rows)
    for year in range(2016, 2026):
        total = sum(int(str(r["foreign_residents"])) for r in rows if r["year"] == year)
        assert total == zfx.total(year)
    # 都道府県別（2024・2025 年末は同じファイル）はそのまま
    assert len(ctx.tables.read_table(ZAIRYU_PREF_TABLE)) == 14 * 48


def shifted_table_data(fx: SimpleNamespace, zfx: SimpleNamespace, year: int) -> bytes:
    """テーブルデータの 1 行の年齢を 14 歳 → 15 歳に変える（総数・都道府県別は変わらない）。"""
    sheets = zfx.table_data(year)
    rows = sheets[zfx.TABLE_DATA_SHEETS[year][1]]
    age, band = rows[0].index("年齢"), rows[0].index("年齢（５歳階級）")
    hit = next(r for r in rows[1:] if r[age] == "14歳")
    hit[age], hit[band] = "15歳", "04_15～19歳"
    return fx.xlsx_bytes(sheets)


def test_stage_leaves_out_a_status_year_that_disagrees_with_the_age_table(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    ctx = zairyu_ctx(fx, zfx, **{zairyu.status_url(2024): shifted_table_data(fx, zfx, 2024)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert len(result.skipped) == 1
    assert result.skipped[0].startswith(
        "zairyu_pref_2024_12.xlsx: zairyu_status_age: check failed, year not written"
    )
    assert "10-14" in result.skipped[0] and "15-19" in result.skipped[0]
    assert {r["year"] for r in staged_status(ctx)} == set(range(2016, 2026)) - {2024}
    # 同じファイルから作る都道府県別の 2024 年末は、都道府県の和が合うので書かれる
    assert 2024 in {r["year"] for r in ctx.tables.read_table(ZAIRYU_PREF_TABLE)}


def test_stage_leaves_out_a_status_year_that_disagrees_with_the_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    sheets = zfx.table_data(2017)
    sheets["平成28年末"] = sheets.pop("平成29年末")  # 2017 年末の数を 2016 年末のファイルとして出す
    ctx = zairyu_ctx(fx, zfx, **{zairyu.status_url(2016): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert [s.split(" (")[0] for s in result.skipped] == [
        "zairyu_table_data_2016_12.xlsx: zairyu_status_age: check failed, year not written"
    ]
    assert "第 1 表" in result.skipped[0]
    assert 2016 not in {r["year"] for r in staged_status(ctx)}


def test_stage_leaves_out_a_status_year_without_the_age_table_or_the_year_end_total(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    broken = {zairyu.age_url(2018): b"<html></html>", zairyu.url(2021): b"<html></html>"}
    ctx = zairyu_ctx(fx, zfx, **broken)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    for year in (2018, 2021):
        assert any(
            s.startswith(f"zairyu_table_data_{year}_12.xlsx: zairyu_status_age: check failed")
            for s in result.skipped
        )
    assert {r["year"] for r in staged_status(ctx)} == set(range(2016, 2026)) - {2018, 2021}


def test_stage_leaves_out_a_status_year_whose_table_data_cannot_be_read(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    sheets = zfx.table_data(2022)
    for r in sheets["ページ1_1"][1:]:
        r[1] = str(r[1]).replace("35：永住者", "35：永住")
    ctx = zairyu_ctx(fx, zfx, **{zairyu.status_url(2022): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert [s.split(" (")[0] for s in result.skipped] == [
        "zairyu_table_data_2022_12.xlsx: zairyu_status_age: layout not recognised"
    ]
    assert {r["year"] for r in staged_status(ctx)} == set(range(2016, 2026)) - {2022}


def test_other_foreign_resident_tables_do_not_depend_on_the_older_table_data(
    fx: SimpleNamespace, zfx: SimpleNamespace
) -> None:
    missing = {zairyu.status_url(y): b"<html></html>" for y in range(2016, 2024)}
    full, partial = zairyu_ctx(fx, zfx), zairyu_ctx(fx, zfx, **missing)
    for ctx in (full, partial):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert {r["year"] for r in staged_status(partial)} == {2024, 2025}
    for table in (ZAIRYU_TABLE, ZAIRYU_AGE_TABLE, ZAIRYU_PREF_TABLE, PANEL_TABLE):
        assert full.tables.read_table(table) == partial.tables.read_table(table)


# ---- npa_sotai: 警察庁 組織犯罪の情勢 図表 3-10（在留資格別検挙人員）--------------------------


def sotai_ctx(
    fx: SimpleNamespace, sfx: SimpleNamespace, payload: bytes | None = None, *, bump: int = 0
) -> Context:
    """図表 3-10 の CSV と、照合先の犯罪統計書 令和 7 年版（年次別 外国人は 2016–2025 年）。"""
    foreign = fx.foreign_sheet(129, sfx.YEARS, bump=bump)
    responses = {
        npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets()),
        npa.url("R07", "foreign"): fx.xlsx_bytes(foreign),
        sotai.URL: sfx.csv() if payload is None else payload,
    }
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({npa.SOURCE, sotai.SOURCE}),
    )


def only_sotai(ctx: Context) -> Context:
    return Context(
        fetcher=ctx.fetcher, raw=ctx.raw, tables=ctx.tables, sources=frozenset({sotai.SOURCE})
    )


def test_fetch_stores_the_status_table_once_with_licence(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    ctx = only_sotai(sotai_ctx(fx, sfx))

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == ("crime-japan/npa_sotai/R07_sotai_0310.csv",)
    assert result.skipped == () and again.written == ()
    assert ctx.fetcher.requested == [sotai.URL]  # type: ignore[attr-defined]
    (record,) = ctx.raw.records()
    assert (record.url, record.license) == (sotai.URL, "PDL1.0（出典：警察庁ウェブサイト）")
    assert any("R07_sotai_0310.csv" in n and "already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_status_payload_that_is_not_the_table(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    ctx = only_sotai(sotai_ctx(fx, sfx, b"<html>Access Denied</html>"))

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == ()
    assert any(s.startswith("R07_sotai_0310.csv: not the table") for s in result.skipped)
    assert ctx.raw.records() == []


def test_stage_writes_the_status_table(fx: SimpleNamespace, sfx: SimpleNamespace) -> None:
    ctx = sotai_ctx(fx, sfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, SOTAI_TABLE)
    assert SOTAI_TABLE == "staged/npa/sotai_status"
    rows = ctx.tables.read_table(SOTAI_TABLE)
    assert len(rows) == 260 and tuple(rows[0]) == sotai.COLUMNS


def test_stage_checks_the_status_table_against_the_staged_yearbook(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    # 犯罪統計書の staged が先にあれば、図表 3-10 だけの stage でも照合して書ける
    ctx = sotai_ctx(fx, sfx)
    PIPELINE.run(Stage.FETCH, ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    ctx.tables.write_table(SOTAI_TABLE, [{"iso3": "stale"}])

    result = PIPELINE.run(Stage.STAGE, only_sotai(ctx))

    assert result.written == (SOTAI_TABLE,) and result.skipped == ()
    assert len(ctx.tables.read_table(SOTAI_TABLE)) == 260


def test_stage_does_not_write_the_status_table_without_the_staged_yearbook(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    ctx = only_sotai(sotai_ctx(fx, sfx))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert any(
        s.startswith(f"{SOTAI_TABLE}: cannot be checked") and FOREIGN_TABLE in s
        for s in result.skipped
    )
    assert ctx.tables.list_tables() == []


def test_stage_does_not_write_a_status_table_that_disagrees_with_the_yearbook(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    ctx = sotai_ctx(fx, sfx, bump=1)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE)
    assert any(s.startswith(f"{SOTAI_TABLE}: check failed") for s in result.skipped)
    assert SOTAI_TABLE not in ctx.tables.list_tables()


def test_stage_skips_a_status_table_whose_layout_is_not_recognised(
    fx: SimpleNamespace, sfx: SimpleNamespace
) -> None:
    rows = sfx.rows()
    rows[2][7] = "R1"
    ctx = sotai_ctx(fx, sfx, sfx.csv(rows))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(s.startswith("R07_sotai_0310.csv: layout not recognised") for s in result.skipped)
    assert SOTAI_TABLE not in ctx.tables.list_tables()


def test_mart_does_not_read_the_status_table(fx: SimpleNamespace, sfx: SimpleNamespace) -> None:
    ctx = sotai_ctx(fx, sfx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    PIPELINE.run(Stage.MART, ctx)
    before = ctx.tables.read_table(PANEL_TABLE)
    ctx.tables.write_table(SOTAI_TABLE, [{"iso3": "changed"}])

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,)
    assert ctx.tables.read_table(PANEL_TABLE) == before
    assert not [r for r in before if r["source"] == sotai.SOURCE]


# ---- estat_nyukan: e-Stat 出入国管理統計 出国外国人の滞在期間（短期滞在者）-------------------

XLS_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def nyukan_ctx(fx: SimpleNamespace, nfx: SimpleNamespace, **extra: bytes) -> Context:
    responses = {nyukan.url(y): fx.xlsx_bytes(nfx.sheet(y)) for y in nfx.YEARS}
    responses.update(extra)
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({nyukan.SOURCE}),
    )


def test_fetch_stores_the_departure_tables_once_with_licence_under_the_format_they_have(
    fx: SimpleNamespace, nfx: SimpleNamespace
) -> None:
    # 年によって xls と xlsx が混じる: 拡張子は中身の magic で決める
    ctx = nyukan_ctx(fx, nfx, **{nyukan.url(2012): XLS_MAGIC + b"old excel"})

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written[:2] == (
        "crime-japan/estat_nyukan/nyukan_short_stay_2012.xls",
        "crime-japan/estat_nyukan/nyukan_short_stay_2013.xlsx",
    )
    assert len(result.written) == 10 and result.skipped == ()
    assert again.written == () and again.skipped == ()
    assert ctx.fetcher.requested == [nyukan.url(y) for y in nfx.YEARS]  # type: ignore[attr-defined]
    records = ctx.raw.records()
    assert len(records) == 10
    assert {r.license for r in records} == {nyukan.LICENSE}
    assert records[0].url == nyukan.url(2012)
    assert any("10 already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_departure_payload_that_is_not_excel(
    fx: SimpleNamespace, nfx: SimpleNamespace
) -> None:
    ctx = nyukan_ctx(fx, nfx, **{nyukan.url(2014): b"<html>Access Denied</html>"})

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.skipped == ("nyukan_short_stay_2014: non-Excel payload",)
    assert len(result.written) == 9
    assert "nyukan_short_stay_2014" not in " ".join(r.name for r in ctx.raw.records())


def test_stage_writes_the_departures_by_length_of_stay_table(
    fx: SimpleNamespace, nfx: SimpleNamespace
) -> None:
    ctx = nyukan_ctx(fx, nfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (NYUKAN_TABLE,) and result.skipped == ()
    assert NYUKAN_TABLE == "staged/estat/nyukan_short_stay"
    rows = ctx.tables.read_table(NYUKAN_TABLE)
    assert len(rows) == 150 and tuple(rows[0]) == nyukan.COLUMNS
    assert nyukan.check_years(rows) == nfx.YEARS
    assert [r["year"] for r in rows] == sorted(r["year"] for r in rows)
    first = rows[0]
    assert (first["year"], first["bin"], first["file"]) == (
        *(2012, "le_5d"),
        "nyukan_short_stay_2012.xlsx",
    )
    assert first["departures"] == nfx.counts(2012)[0] and first["total"] == sum(nfx.counts(2012))


def test_stage_leaves_out_a_departure_year_that_fails_its_checks(
    fx: SimpleNamespace, nfx: SimpleNamespace
) -> None:
    heading = nfx.sheet(2015)
    next(iter(heading.values()))[2][8] = "30日以内"
    total = nfx.sheet(2018)
    next(iter(total.values()))[5][3] += 1.0
    extra = {
        nyukan.url(2015): fx.xlsx_bytes(heading),
        nyukan.url(2018): fx.xlsx_bytes(total),
        nyukan.url(2020): fx.xlsx_bytes(nfx.sheet(2019)),  # 違う年の年報
        nyukan.url(2021): b"PK not a workbook",
    }
    ctx = nyukan_ctx(fx, nfx, **extra)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (NYUKAN_TABLE,)
    assert [s.split(":")[0] for s in result.skipped] == [
        f"nyukan_short_stay_{y}.xlsx" for y in (2015, 2018, 2020, 2021)
    ]
    assert "階級の見出し" in result.skipped[0] and "階級の和" in result.skipped[1]
    rows = ctx.tables.read_table(NYUKAN_TABLE)
    assert sorted({r["year"] for r in rows}) == [2012, 2013, 2014, 2016, 2017, 2019]
    with pytest.raises(ValueError, match="2015"):
        nyukan.check_years(rows)


def test_stage_writes_no_departure_table_without_raw(nfx: SimpleNamespace) -> None:
    ctx = Context(
        fetcher=FakeFetcher({}),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({nyukan.SOURCE}),
    )

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert result.skipped == tuple(
        f"nyukan_short_stay_{y}: raw missing (run fetch)" for y in nfx.YEARS
    )
    assert ctx.tables.list_tables() == []


def test_mart_does_not_read_the_departure_table(fx: SimpleNamespace, nfx: SimpleNamespace) -> None:
    responses = {
        npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets()),
        npa.url("R07", "foreign"): fx.xlsx_bytes(fx.foreign_sheet(129)),
    }
    ctx = nyukan_ctx(fx, nfx, **responses)
    ctx = Context(fetcher=ctx.fetcher, raw=ctx.raw, tables=ctx.tables)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    PIPELINE.run(Stage.MART, ctx)
    before = ctx.tables.read_table(PANEL_TABLE)
    assert NYUKAN_TABLE in ctx.tables.list_tables()
    ctx.tables.write_table(NYUKAN_TABLE, [{"iso3": "changed"}])

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,)
    assert ctx.tables.read_table(PANEL_TABLE) == before
    assert not [r for r in before if r["source"] == nyukan.SOURCE]


# ---- 治安の認識（H6）: 警察白書 図表特-34（npa_hakusho_h30）と手入力表（survey_chian_manual）----

SURVEY_SOURCES = frozenset({survey.SOURCE, survey.MANUAL_SOURCE})


def survey_ctx(vfx: SimpleNamespace, payload: bytes | None = None) -> Context:
    return Context(
        fetcher=FakeFetcher({survey.URL: vfx.xlsx() if payload is None else payload}),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=SURVEY_SOURCES,
    )


def manual(vfx: SimpleNamespace, rows: list[dict[str, str]] | None = None) -> survey.ManualTables:
    return survey.ManualTables(perception=vfx.perception_csv(rows), reasons=vfx.reasons_csv())


def test_fetch_stores_the_white_paper_table_once_with_licence(vfx: SimpleNamespace) -> None:
    ctx = survey_ctx(vfx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == ("crime-japan/npa_hakusho_h30/H30_hakusho_ufz00340.xlsx",)
    assert result.skipped == () and again.written == ()
    assert ctx.fetcher.requested == [  # type: ignore[attr-defined]
        "https://www.npa.go.jp/hakusyo/h30/honbun/excel/ufz00340.xlsx"
    ]
    (record,) = ctx.raw.records()
    assert (record.url, record.license) == (survey.URL, "PDL1.0（出典：警察庁ウェブサイト）")
    assert any("H30_hakusho_ufz00340.xlsx" in n and "already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_police_white_paper_payload_that_is_not_xlsx(
    vfx: SimpleNamespace,
) -> None:
    ctx = survey_ctx(vfx, b"<html>Access Denied</html>")

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == () and ctx.raw.records() == []
    assert result.skipped == ("H30_hakusho_ufz00340.xlsx: non-xlsx payload",)


def test_stage_writes_the_three_survey_tables_when_the_entered_values_match_the_white_paper(
    vfx: SimpleNamespace,
) -> None:
    ctx = survey_ctx(vfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = stage_fn(ctx, manual(vfx))

    assert (HAKUSHO_CHIAN_TABLE, PERCEPTION_TABLE, REASONS_TABLE) == (
        "staged/npa/hakusho_h30_chian",
        "staged/survey/chian_perception",
        "staged/survey/chian_reasons",
    )
    assert result.written == (HAKUSHO_CHIAN_TABLE, PERCEPTION_TABLE, REASONS_TABLE)
    assert result.skipped == ()
    hakusho = ctx.tables.read_table(HAKUSHO_CHIAN_TABLE)
    assert len(hakusho) == 24 and tuple(hakusho[0]) == survey.HAKUSHO_COLUMNS
    perception = ctx.tables.read_table(PERCEPTION_TABLE)
    assert len(perception) == 6 and tuple(perception[0]) == survey.PERCEPTION_COLUMNS
    assert {r["source"] for r in perception} == {"survey_chian_manual"}
    assert len(ctx.tables.read_table(REASONS_TABLE)) == 2


def test_stage_does_not_write_perception_when_an_entered_value_differs_from_the_white_paper(
    vfx: SimpleNamespace,
) -> None:
    values = {k: list(v) for k, v in vfx.VALUES.items()}
    values["よくなったと思う（％）"][0] = 3.5  # 2.5 → 3.5、和を保つため
    values["わからない（％）"][0] = 0.5  # 1.5 → 0.5
    ctx = survey_ctx(vfx, vfx.xlsx(values))
    PIPELINE.run(Stage.FETCH, ctx)

    result = stage_fn(ctx, manual(vfx))

    # 照合の対象でない 2 表は書く。手入力の認識の表は書かない
    assert result.written == (HAKUSHO_CHIAN_TABLE, REASONS_TABLE)
    assert PERCEPTION_TABLE not in ctx.tables.list_tables()
    (reason,) = result.skipped
    assert reason.startswith(f"{PERCEPTION_TABLE}: check failed, not written")
    assert "2004 better: 2.5 != 3.5" in reason and "2004 dont_know: 1.5 != 0.5" in reason


def test_stage_does_not_write_perception_without_the_white_paper_raw(vfx: SimpleNamespace) -> None:
    ctx = survey_ctx(vfx)  # fetch not run

    result = stage_fn(ctx, manual(vfx))

    assert result.written == (REASONS_TABLE,)
    assert result.skipped == (
        "H30_hakusho_ufz00340.xlsx: raw missing (run fetch)",
        f"{PERCEPTION_TABLE}: cannot be checked, not written "
        "(H30_hakusho_ufz00340.xlsx missing: run fetch)",
    )


def test_stage_does_not_write_perception_when_the_white_paper_layout_is_not_recognised(
    vfx: SimpleNamespace,
) -> None:
    fewer = {k: v for k, v in vfx.VALUES.items() if not k.startswith("わからない")}
    ctx = survey_ctx(vfx, vfx.xlsx(fewer))
    PIPELINE.run(Stage.FETCH, ctx)

    result = stage_fn(ctx, manual(vfx))

    assert result.written == (REASONS_TABLE,)
    assert result.skipped[0].startswith("H30_hakusho_ufz00340.xlsx: layout not recognised")
    assert result.skipped[1].startswith(f"{PERCEPTION_TABLE}: cannot be checked, not written")


def test_stage_writes_neither_manual_table_that_fails_validation(vfx: SimpleNamespace) -> None:
    rows = vfx.perception_rows()
    rows[5]["worse_total"] = ""
    ctx = survey_ctx(vfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = stage_fn(ctx, manual(vfx, rows))

    assert result.written == (HAKUSHO_CHIAN_TABLE, REASONS_TABLE)
    assert result.skipped == (
        f"{PERCEPTION_TABLE}: manual table invalid, not written "
        "(npa_internet 2021: worse_total is empty)",
    )


def test_stage_checks_the_manual_table_against_the_raw_even_when_only_it_is_selected(
    vfx: SimpleNamespace,
) -> None:
    ctx = survey_ctx(vfx)
    PIPELINE.run(Stage.FETCH, ctx)
    only = Context(
        fetcher=ctx.fetcher,
        raw=ctx.raw,
        tables=ctx.tables,
        sources=frozenset({survey.MANUAL_SOURCE}),
    )

    result = stage_fn(only, manual(vfx))

    assert result.written == (PERCEPTION_TABLE, REASONS_TABLE) and result.skipped == ()


def test_stage_reports_manual_tables_that_were_not_handed_in(vfx: SimpleNamespace) -> None:
    ctx = survey_ctx(vfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = stage_fn(ctx)

    assert result.written == (HAKUSHO_CHIAN_TABLE,)
    assert result.skipped == (
        f"{survey.MANUAL_SOURCE}: manual tables not supplied (wiring passes them)",
    )


def test_wired_stage_reads_the_packaged_tables_and_holds_perception_back_without_the_raw() -> None:
    # 結線（wiring）がパッケージ内の実 CSV を渡す。警察白書の raw が無いので認識の表は書かれない
    ctx = Context(
        fetcher=FakeFetcher({}),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=SURVEY_SOURCES,
    )

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (REASONS_TABLE,)
    assert len(ctx.tables.read_table(REASONS_TABLE)) == 3
    assert any(s.startswith(f"{PERCEPTION_TABLE}: cannot be checked") for s in result.skipped)


def test_mart_does_not_read_the_survey_tables(vfx: SimpleNamespace) -> None:
    ctx = survey_ctx(vfx)
    PIPELINE.run(Stage.FETCH, ctx)
    stage_fn(ctx, manual(vfx))

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == () and PANEL_TABLE not in ctx.tables.list_tables()


# ---- npa_hakusho_r08: 警察白書 令和 8 年版 図表 4-10（永住者の検挙状況の推移）------------------


def eijusha_ctx(
    fx: SimpleNamespace, efx: SimpleNamespace, payload: bytes | None = None, *, bump: int = 0
) -> Context:
    """図表 4-10 の xlsx と、照合先の犯罪統計書 令和 7 年版（年次別 外国人は 2016–2025 年）。"""
    foreign = fx.foreign_sheet(129, efx.YEARS, bump=bump)
    responses = {
        npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets()),
        npa.url("R07", "foreign"): fx.xlsx_bytes(foreign),
        eijusha.URL: efx.xlsx() if payload is None else payload,
    }
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({npa.SOURCE, eijusha.SOURCE}),
    )


def only_eijusha(ctx: Context) -> Context:
    return Context(
        fetcher=ctx.fetcher, raw=ctx.raw, tables=ctx.tables, sources=frozenset({eijusha.SOURCE})
    )


def test_fetch_stores_the_permanent_resident_table_once_with_licence(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    ctx = only_eijusha(eijusha_ctx(fx, efx))

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == ("crime-japan/npa_hakusho_r08/R08_hakusho_cc4z00100.xlsx",)
    assert result.skipped == () and again.written == ()
    assert ctx.fetcher.requested == [eijusha.URL]  # type: ignore[attr-defined]
    (record,) = ctx.raw.records()
    assert (record.url, record.license) == (eijusha.URL, "PDL1.0（出典：警察庁ウェブサイト）")
    assert any("R08_hakusho_cc4z00100.xlsx" in n and "already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_permanent_resident_payload_that_is_not_xlsx(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    ctx = only_eijusha(eijusha_ctx(fx, efx, b"<html>Access Denied</html>"))

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == () and ctx.raw.records() == []
    assert result.skipped == ("R08_hakusho_cc4z00100.xlsx: non-xlsx payload",)


def test_stage_writes_the_permanent_resident_table(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    ctx = eijusha_ctx(fx, efx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, EIJUSHA_TABLE)
    assert EIJUSHA_TABLE == "staged/npa/hakusho_r08_eijusha"
    rows = ctx.tables.read_table(EIJUSHA_TABLE)
    assert len(rows) == 60 and tuple(rows[0]) == eijusha.COLUMNS
    assert {r["year"] for r in rows} == set(efx.YEARS)


def test_stage_checks_the_permanent_resident_table_against_the_staged_yearbook(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    # 犯罪統計書の staged が先にあれば、図表 4-10 だけの stage でも照合して書ける
    ctx = eijusha_ctx(fx, efx)
    PIPELINE.run(Stage.FETCH, ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    ctx.tables.write_table(EIJUSHA_TABLE, [{"iso3": "stale"}])

    result = PIPELINE.run(Stage.STAGE, only_eijusha(ctx))

    assert result.written == (EIJUSHA_TABLE,) and result.skipped == ()
    assert len(ctx.tables.read_table(EIJUSHA_TABLE)) == 60


def test_stage_does_not_write_the_permanent_resident_table_without_the_staged_yearbook(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    ctx = only_eijusha(eijusha_ctx(fx, efx))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert any(
        s.startswith(f"{EIJUSHA_TABLE}: cannot be checked") and FOREIGN_TABLE in s
        for s in result.skipped
    )
    assert ctx.tables.list_tables() == []


def test_stage_does_not_write_a_permanent_resident_table_that_exceeds_other_foreigners(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    # 2020 年: その他の外国人の刑法犯検挙人員（合成値 500 + 2020）を 1 人上回る
    over = {
        ("penal_code", "arrested_persons", 2020): 2521,
        ("all", "arrested_persons", 2020): 2521
        + efx.value("special_law", "arrested_persons", 2020),
    }
    ctx = eijusha_ctx(fx, efx, efx.xlsx(over))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE)
    (reason,) = [s for s in result.skipped if s.startswith(f"{EIJUSHA_TABLE}: check failed")]
    assert "penal_code 2020" in reason and "2521" in reason and "2520" in reason
    assert EIJUSHA_TABLE not in ctx.tables.list_tables()


def test_stage_skips_a_permanent_resident_table_whose_layout_is_not_recognised(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    sheets = efx.sheets()
    sheets[efx.SHEET][2][6] = "令和2"
    ctx = eijusha_ctx(fx, efx, fx.xlsx_bytes(sheets))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(
        s.startswith("R08_hakusho_cc4z00100.xlsx: layout not recognised") for s in result.skipped
    )
    assert EIJUSHA_TABLE not in ctx.tables.list_tables()


def test_mart_does_not_read_the_permanent_resident_table(
    fx: SimpleNamespace, efx: SimpleNamespace
) -> None:
    ctx = eijusha_ctx(fx, efx)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    PIPELINE.run(Stage.MART, ctx)
    before = ctx.tables.read_table(PANEL_TABLE)
    ctx.tables.write_table(EIJUSHA_TABLE, [{"iso3": "changed"}])

    result = PIPELINE.run(Stage.MART, ctx)

    assert result.written == (PANEL_TABLE,)
    assert ctx.tables.read_table(PANEL_TABLE) == before
    assert not [r for r in before if r["source"] == eijusha.SOURCE]


# ---- npa_hanzai_tokei: 表 5・6 窃盗／詐欺 手口別 -----------------------------------------------


def npa_modus_ctx(fx: SimpleNamespace, **extra: bytes) -> Context:
    """令和 7 年版の表 3（D-a 詐欺のシートつき）・129・5・6, restricted to the source."""
    responses = {
        npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets_with_fraud()),
        npa.url("R07", "theft_modus"): fx.xlsx_bytes(fx.modus_sheets("theft_modus")),
        npa.url("R07", "fraud_modus"): fx.xlsx_bytes(fx.modus_sheets("fraud_modus")),
    }
    base = npa_ctx(fx, **{**responses, **extra})
    return Context(
        fetcher=base.fetcher, raw=base.raw, tables=base.tables, sources=frozenset({npa.SOURCE})
    )


def test_fetch_stores_the_modus_tables_once(fx: SimpleNamespace) -> None:
    ctx = npa_modus_ctx(fx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    for name in ("R07_005.xlsx", "R07_006.xlsx"):
        assert f"crime-japan/npa_hanzai_tokei/{name}" in result.written
        record = next(r for r in ctx.raw.records() if r.name == name)
        assert record.url == f"https://www.npa.go.jp/toukei/soubunkan/R07/excel/{name}"
        assert record.license == npa.LICENSE
        assert ctx.fetcher.requested.count(record.url) == 1


def test_stage_writes_the_modus_tables(fx: SimpleNamespace) -> None:
    ctx = npa_modus_ctx(fx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, THEFT_MODUS_TABLE, FRAUD_MODUS_TABLE)
    assert THEFT_MODUS_TABLE == "staged/npa/hanzai_tokei_theft_modus"
    assert FRAUD_MODUS_TABLE == "staged/npa/hanzai_tokei_fraud_modus"
    theft = ctx.tables.read_table(THEFT_MODUS_TABLE)
    fraud = ctx.tables.read_table(FRAUD_MODUS_TABLE)
    assert len(theft) == 8 * 2 and len(fraud) == 2 * 2
    assert tuple(theft[0]) == npa.MODUS_COLUMNS == tuple(fraud[0])
    subtotals = sum(
        int(str(r["recognized_cases"]))
        for r in theft
        if (r["level"], r["year"]) == ("subtotal", 2025)
    )
    assert subtotals == fx.metrics(300, 2025)[0]  # 表 3 の C 窃盗犯・全国の認知件数


def test_stage_does_not_write_a_modus_table_that_disagrees_with_table_3(
    fx: SimpleNamespace,
) -> None:
    sheets = fx.modus_sheets("fraud_modus")
    sheets["D-a-(1)"][7][2] += 1  # 2024 年の認知件数
    ctx = npa_modus_ctx(fx, **{npa.url("R07", "fraud_modus"): fx.xlsx_bytes(sheets)})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, THEFT_MODUS_TABLE)
    assert any(
        s.startswith(f"{FRAUD_MODUS_TABLE}: check failed, not written") and "2024" in s
        for s in result.skipped
    )
    assert FRAUD_MODUS_TABLE not in ctx.tables.list_tables()


def test_stage_does_not_write_a_modus_table_without_its_offence_in_table_3(
    fx: SimpleNamespace,
) -> None:
    # 既定の表 3 の合成シートには D-a 詐欺が無い → 表 6 は照合できないので書かない
    ctx = npa_modus_ctx(fx, **{npa.url("R07", "offenses"): fx.xlsx_bytes(fx.offense_sheets())})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, THEFT_MODUS_TABLE)
    assert any(s.startswith(f"{FRAUD_MODUS_TABLE}: check failed") for s in result.skipped)


def test_stage_skips_a_modus_table_whose_layout_is_not_recognised(fx: SimpleNamespace) -> None:
    wrong = fx.xlsx_bytes(fx.modus_sheets("fraud_modus"))  # 表 6 のファイルが表 5 の名前で来た
    ctx = npa_modus_ctx(fx, **{npa.url("R07", "theft_modus"): wrong})
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (OFFENSES_TABLE, FOREIGN_TABLE, FRAUD_MODUS_TABLE)
    assert any(s.startswith("R07_005.xlsx: layout not recognised") for s in result.skipped)
    assert THEFT_MODUS_TABLE not in ctx.tables.list_tables()


def test_mart_is_the_same_with_and_without_the_modus_tables(fx: SimpleNamespace) -> None:
    # 手口の次元は panel に無い: staged だけで、mart の行は変わらない
    with_modus = npa_modus_ctx(fx)
    without = npa_ctx(
        fx, **{npa.url("R07", "offenses"): with_modus.fetcher.responses[npa.url("R07", "offenses")]}
    )
    for ctx in (with_modus, without):
        for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
            PIPELINE.run(stage, ctx)

    assert THEFT_MODUS_TABLE in with_modus.tables.list_tables()
    assert THEFT_MODUS_TABLE not in without.tables.list_tables()
    assert with_modus.tables.read_table(PANEL_TABLE) == without.tables.read_table(PANEL_TABLE)


# ---- npa_hanzai_tokei 表 52: 年次別 財物被害額及び被害回復額 ------------------------------------


def higai_ctx(fx: SimpleNamespace, hfx: SimpleNamespace, **payloads: bytes | None) -> Context:
    """表 52 の 3 年版と、照合先の表 3（同じ 3 年版、D-a 詐欺のシートつき）。*payloads* で年版の
    表 52 を差し替える（None = 配信しない）。"""
    responses: dict[str, bytes] = {}
    for edition in higai.EDITIONS:
        years = hfx.YEARS[edition]
        responses[npa.url(edition, "offenses")] = fx.xlsx_bytes(fx.offense_sheets_with_fraud(years))
        payload = payloads.get(edition, hfx.xlsx(edition))
        if payload is not None:
            responses[higai.url(edition)] = payload
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({npa.SOURCE}),
    )


def test_fetch_stores_the_property_damage_tables_once_with_licence(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    for name in ("R07_052.xlsx", "R05_052.xlsx", "R02_052.xlsx"):
        assert f"crime-japan/npa_hanzai_tokei/{name}" in result.written
    assert again.written == ()
    assert ctx.fetcher.requested.count(higai.url("R05")) == 1  # type: ignore[attr-defined]
    (record,) = [r for r in ctx.raw.records() if r.name == "R05_052.xlsx"]
    assert record.url == "https://www.npa.go.jp/toukei/soubunkan/R05/excel/R05_052.xlsx"
    assert record.license == "PDL1.0（出典：警察庁ウェブサイト）"
    assert any("R02_052.xlsx" in n and "already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_property_damage_payload_that_is_not_xlsx(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx, R05=b"<html>Access Denied</html>")

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert "R05_052.xlsx: non-xlsx payload" in result.skipped
    assert "R05_052.xlsx" not in [r.name for r in ctx.raw.records()]


def test_stage_writes_the_property_damage_table_of_three_editions(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert HIGAI_TABLE == "staged/npa/hanzai_tokei_property_damage"
    assert HIGAI_TABLE in result.written
    rows = ctx.tables.read_table(HIGAI_TABLE)
    assert len(rows) == 3 * 140 and tuple(rows[0]) == higai.COLUMNS
    assert sorted({r["year"] for r in rows}) == list(range(2016, 2026))
    assert {r["edition"] for r in rows} == {"R07", "R05", "R02"}
    # 重複年は年版ごとの行を両方持つ
    assert len([r for r in rows if r["year"] == 2021 and r["crime_label"] == "詐欺"]) == 8


def test_stage_does_not_write_the_property_damage_table_without_all_editions(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx, R02=None)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert "R02_052.xlsx: raw missing (run fetch)" in result.skipped
    assert HIGAI_TABLE not in ctx.tables.list_tables()


def test_stage_does_not_write_the_property_damage_table_when_editions_disagree(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    # 重複年 2021 年の横領の被害額が年版で違う（総数も合わせてあるので年版の中の検算は通る）
    d, t = hfx.cells("横領", 2021)[0], hfx.cells("総数", 2021)[0]
    over = {("横領", 2021, 0): d + 1000, ("総数", 2021, 0): t + 1000}
    ctx = higai_ctx(fx, hfx, R05=hfx.xlsx("R05", over))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    (reason,) = [s for s in result.skipped if s.startswith(f"{HIGAI_TABLE}: check failed")]
    assert "横領 2021 damage_thousand_yen" in reason
    assert HIGAI_TABLE not in ctx.tables.list_tables()


def test_stage_does_not_write_the_property_damage_table_when_the_cases_do_not_match(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    # 詐欺の 1 件当たりの被害額が、表 3 の D-a 詐欺の認知件数で割った値でない
    payload = hfx.xlsx("R07", None, {("詐欺", 2024): 123.0})
    ctx = higai_ctx(fx, hfx, R07=payload)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    (reason,) = [s for s in result.skipped if s.startswith(f"{HIGAI_TABLE}: check failed")]
    assert "詐欺 2024" in reason
    assert HIGAI_TABLE not in ctx.tables.list_tables()


def test_stage_skips_a_property_damage_table_whose_layout_is_not_recognised(
    fx: SimpleNamespace, hfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx, R05=hfx.xlsx("R02"))  # 別の年版の年
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert any(s.startswith("R05_052.xlsx: layout not recognised") for s in result.skipped)
    assert HIGAI_TABLE not in ctx.tables.list_tables()


# ---- npa_tokushu_sagi: 特殊詐欺の認知・検挙状況等（統計データ）----------------------------------


def tokushu_ctx(tfx: SimpleNamespace, **payloads: bytes | None) -> Context:
    """統計データの 3 つの資料。*payloads* = {年版: bytes か None（配信しない）} で差し替える。"""
    responses: dict[str, bytes] = {}
    for code, e in tokushu.EDITIONS.items():
        payload = payloads.get(f"e{code}", tfx.xlsx(code))
        if payload is not None:
            responses[e.url] = payload
    return Context(
        fetcher=FakeFetcher(responses),
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({tokushu.SOURCE}),
    )


def test_fetch_stores_the_special_fraud_workbooks_once_with_licence(tfx: SimpleNamespace) -> None:
    ctx = tokushu_ctx(tfx)

    result = PIPELINE.run(Stage.FETCH, ctx)
    again = PIPELINE.run(Stage.FETCH, ctx)

    assert result.written == (
        "crime-japan/npa_tokushu_sagi/tokushu_sagi_2025.xlsx",
        "crime-japan/npa_tokushu_sagi/tokushu_sagi_2024_teisei.xlsx",
        "crime-japan/npa_tokushu_sagi/tokushu_sagi_2026H1.xlsx",
    )
    assert result.skipped == () and again.written == ()
    assert len(ctx.fetcher.requested) == 3  # type: ignore[attr-defined]
    records = ctx.raw.records()
    assert {r.license for r in records} == {"PDL1.0（出典：警察庁ウェブサイト）"}
    assert records[0].url == tokushu.EDITIONS["2025"].url
    assert any("already in raw" in n for n in again.notes)


def test_fetch_does_not_store_a_special_fraud_payload_that_is_not_xlsx(
    tfx: SimpleNamespace,
) -> None:
    ctx = tokushu_ctx(tfx, e2025=b"<html>Access Denied</html>")

    result = PIPELINE.run(Stage.FETCH, ctx)

    assert result.skipped == ("tokushu_sagi_2025.xlsx: non-xlsx payload",)
    assert len(ctx.raw.records()) == 2


def test_stage_writes_the_special_fraud_and_sns_tables(tfx: SimpleNamespace) -> None:
    ctx = tokushu_ctx(tfx)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert (TOKUSHU_TABLE, SNS_TABLE) == ("staged/npa/tokushu_sagi", "staged/npa/sns_sagi")
    assert result.written == (TOKUSHU_TABLE, SNS_TABLE) and result.skipped == ()
    rows = ctx.tables.read_table(TOKUSHU_TABLE)
    assert tuple(rows[0]) == tokushu.COLUMNS
    assert {(r["scheme"], r["edition"]) for r in rows} == {("r07", "2025")}
    assert {r["series"] for r in rows} == {"total", *tfx.ORDER["r07"]}
    assert (min(r["year"] for r in rows), max(r["year"] for r in rows)) == (2004, 2025)  # type: ignore[type-var]
    sns = ctx.tables.read_table(SNS_TABLE)
    assert len(sns) == 30 and {r["series"] for r in sns} == {"sns_investment", "sns_romance"}
    assert {(r["scheme"], r["edition"]) for r in sns} == {("r08", "2026H1")}


def test_stage_does_not_write_special_fraud_without_the_previous_edition(
    tfx: SimpleNamespace,
) -> None:
    ctx = tokushu_ctx(tfx, e2024_teisei=None)
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == ()
    assert result.skipped == ("tokushu_sagi_2024_teisei.xlsx: raw missing (run fetch)",)
    assert ctx.tables.list_tables() == []


def test_stage_does_not_write_special_fraud_when_a_past_year_was_revised(
    tfx: SimpleNamespace,
) -> None:
    v = tfx.value("r07", "oreore", 2015, "recognized_cases")
    t = tfx.value("r07", "total", 2015, "recognized_cases")
    over = {("oreore", 2015, "recognized_cases"): v + 1, ("total", 2015, "recognized_cases"): t + 1}
    ctx = tokushu_ctx(tfx, e2024_teisei=tfx.xlsx("2024_teisei", over))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    (reason,) = result.skipped
    assert reason.startswith(f"{TOKUSHU_TABLE}: check failed, not written")
    assert "oreore 2015 recognized_cases" in reason
    assert ctx.tables.list_tables() == []


def test_stage_writes_special_fraud_but_not_sns_when_the_schemes_do_not_reconcile(
    tfx: SimpleNamespace,
) -> None:
    v = tfx.value("r08", "yochokin", 2024, "recognized_cases")
    t = tfx.value("r08", "total", 2024, "recognized_cases")
    over = {
        ("yochokin", 2024, "recognized_cases"): v + 1,
        ("total", 2024, "recognized_cases"): t + 1,
    }
    ctx = tokushu_ctx(tfx, e2026H1=tfx.xlsx("2026H1", over))
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (TOKUSHU_TABLE,)
    (reason,) = result.skipped
    assert reason.startswith(f"{SNS_TABLE}: check failed, not written")
    assert SNS_TABLE not in ctx.tables.list_tables()


def test_stage_skips_a_special_fraud_workbook_whose_layout_is_not_recognised(
    tfx: SimpleNamespace,
) -> None:
    ctx = tokushu_ctx(tfx, e2026H1=tfx.xlsx("2025"))  # 表題の期間が違う
    PIPELINE.run(Stage.FETCH, ctx)

    result = PIPELINE.run(Stage.STAGE, ctx)

    assert result.written == (TOKUSHU_TABLE,)
    (reason,) = result.skipped
    assert reason.startswith("tokushu_sagi_2026H1.xlsx: layout not recognised")


def test_mart_does_not_read_the_fraud_tables(
    fx: SimpleNamespace, hfx: SimpleNamespace, tfx: SimpleNamespace
) -> None:
    ctx = higai_ctx(fx, hfx)
    extra = tokushu_ctx(tfx)
    ctx.fetcher.responses.update(extra.fetcher.responses)  # type: ignore[attr-defined]
    ctx = Context(fetcher=ctx.fetcher, raw=ctx.raw, tables=ctx.tables)
    for stage in (Stage.FETCH, Stage.STAGE):
        PIPELINE.run(stage, ctx)
    assert {HIGAI_TABLE, TOKUSHU_TABLE, SNS_TABLE} <= set(ctx.tables.list_tables())
    PIPELINE.run(Stage.MART, ctx)
    before = ctx.tables.read_table(PANEL_TABLE)
    for table in (HIGAI_TABLE, TOKUSHU_TABLE, SNS_TABLE):
        ctx.tables.write_table(table, [{"iso3": "changed"}])

    PIPELINE.run(Stage.MART, ctx)

    assert ctx.tables.read_table(PANEL_TABLE) == before
    assert not [r for r in before if r["source"] == tokushu.SOURCE]
