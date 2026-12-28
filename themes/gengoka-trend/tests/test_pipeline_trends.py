from pathlib import Path

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.core.provenance import sha256_hex
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_gengoka_trend import ndl, pipeline, trends, wiring
from theme_gengoka_trend.pipeline import PANEL_TABLE, THEME, TRENDS_MONTHLY_TABLE
from theme_gengoka_trend.testing import record, response, trends_csv
from theme_gengoka_trend.wiring import PIPELINE

OLD = "time_series_JP_20040101-0900_20040315-1601.csv"
NEW = "time_series_JP_20040101-0900_20040420-0930.csv"


def make_ctx(
    sources: frozenset[str] | None = frozenset({trends.SOURCE}),
    responses: dict[str, bytes] | None = None,
) -> tuple[Context, FakeFetcher]:
    fetcher = FakeFetcher(responses or {})
    ctx = Context(
        fetcher=fetcher, raw=InMemoryRawStore(), tables=InMemoryTableStore(), sources=sources
    )
    return ctx, fetcher


def ndl_responses() -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            out[ndl.url(corpus, None, year)] = response(1000, record("R0-I0", "何か"))
            for term in ndl.TERMS:
                out[ndl.url(corpus, term, year)] = response(0)
    for year in ndl.YEARS:
        for term in ndl.STAGE2_TERMS:
            out[ndl.url(ndl.STAGE2_CORPUS, term, year)] = response(0)
        for term in ndl.STAGE3_TERMS:
            out[ndl.url(ndl.STAGE3_CORPUS, term, year)] = response(0)
        for corpus, _, variant in (
            *ndl.STAGE4_SEARCHES,
            *ndl.STAGE5_SEARCHES,
            *ndl.STAGE6_SEARCHES,
        ):
            out[ndl.url(corpus, variant, year)] = response(0)
    return out


def test_fetch_puts_the_saved_csv_into_raw_with_a_manifest_row_and_requests_nothing() -> None:
    ctx, fetcher = make_ctx()
    payload = trends_csv([7, 8, 9])

    fetched = pipeline.fetch(ctx, {OLD: payload})

    assert fetched.written == (f"{THEME}/{trends.SOURCE}/{OLD}",) and fetched.skipped == ()
    assert ctx.raw.get(theme=THEME, source=trends.SOURCE, name=OLD) == payload
    (rec,) = ctx.raw.records()
    assert (rec.theme, rec.source, rec.name) == (THEME, trends.SOURCE, OLD)
    assert rec.sha256 == sha256_hex(payload) and rec.size_bytes == len(payload)
    assert rec.url == trends.CONDITIONS_URL and rec.license == trends.LICENSE
    assert fetcher.requested == []


def test_fetch_does_not_put_the_same_name_twice() -> None:
    ctx, _ = make_ctx()
    payload = trends_csv([7, 8, 9])
    pipeline.fetch(ctx, {OLD: payload})

    again = pipeline.fetch(ctx, {OLD: payload})

    assert again.written == () and again.skipped == ()
    assert len(ctx.raw.records()) == 1


def test_fetch_keeps_raw_as_it_is_when_the_same_name_comes_with_other_content() -> None:
    ctx, _ = make_ctx()
    payload = trends_csv([7, 8, 9])
    pipeline.fetch(ctx, {OLD: payload})

    again = pipeline.fetch(ctx, {OLD: trends_csv([1, 2, 3])})

    assert again.written == ()
    assert any(OLD in s and "different content" in s for s in again.skipped)
    assert ctx.raw.get(theme=THEME, source=trends.SOURCE, name=OLD) == payload
    assert len(ctx.raw.records()) == 1


def test_an_invalid_csv_or_file_name_never_reaches_raw() -> None:
    ctx, _ = make_ctx()
    manual = {
        OLD: b"<html>Sign in</html>",
        "time_series_US_20040101-0900_20040315-1601.csv": trends_csv([7, 8, 9]),
        "time_series_JP_20040101-0900_20040215-1601.csv": trends_csv([7, 8, 9]),
    }

    fetched = pipeline.fetch(ctx, manual)

    assert fetched.written == () and ctx.raw.records() == []
    assert len(fetched.skipped) == 3
    assert any("header" in s for s in fetched.skipped)
    assert any("region" in s for s in fetched.skipped)
    assert any("after the save time" in s for s in fetched.skipped)


def test_fetch_without_a_manual_csv_says_so_and_stage_and_mart_write_nothing() -> None:
    ctx, _ = make_ctx()

    fetched = pipeline.fetch(ctx)
    staged = pipeline.stage(ctx)
    marted = pipeline.mart(ctx)

    assert fetched.written == () and any("no CSV" in s for s in fetched.skipped)
    assert any(f"{trends.SOURCE}: raw missing" in s for s in staged.skipped)
    assert any(f"{trends.SOURCE}: staged table missing" in s for s in marted.skipped)
    assert ctx.tables.list_tables() == []


def test_fetch_without_a_manual_csv_is_silent_once_raw_has_one() -> None:
    ctx, _ = make_ctx()
    pipeline.fetch(ctx, {OLD: trends_csv([7, 8, 9])})

    again = pipeline.fetch(ctx)

    assert again.written == () and again.skipped == ()


def test_stage_writes_the_monthly_table_and_mart_adds_search_rows_without_the_partial_month() -> (
    None
):
    ctx, _ = make_ctx()
    pipeline.fetch(ctx, {OLD: trends_csv([7, 8, 9])})

    staged = pipeline.stage(ctx)
    marted = pipeline.mart(ctx)

    assert staged.written == (TRENDS_MONTHLY_TABLE,) and staged.skipped == ()
    rows = ctx.tables.read_table(TRENDS_MONTHLY_TABLE)
    assert [(r["year"], r["month"], r["value"], r["partial"]) for r in rows] == [
        (2004, 1, 7, False),
        (2004, 2, 8, False),
        (2004, 3, 9, True),
    ]
    assert {r["raw_name"] for r in rows} == {OLD}
    assert {(r["iso3"], r["source"]) for r in rows} == {("JPN", trends.SOURCE)}
    assert marted.written == (PANEL_TABLE,)
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert [
        (r["year"], r["month"], r["corpus"], r["term"], r["segment"], r["metric"], r["value"])
        for r in panel
    ] == [
        (2004, 1, "search", "言語化", "all", "index", 7),
        (2004, 2, "search", "言語化", "all", "index", 8),
    ]
    assert any("2004-03" in n and "partial" in n for n in marted.notes)


def test_stage_uses_only_the_most_recently_saved_csv_and_names_the_others() -> None:
    ctx, _ = make_ctx()
    # The newer file is put first so that the choice cannot follow the order of arrival.
    pipeline.fetch(ctx, {NEW: trends_csv([70, 80, 90, 100])})
    pipeline.fetch(ctx, {OLD: trends_csv([7, 8, 9])})

    staged = pipeline.stage(ctx)

    rows = ctx.tables.read_table(TRENDS_MONTHLY_TABLE)
    assert [r["value"] for r in rows] == [70, 80, 90, 100]
    assert {r["raw_name"] for r in rows} == {NEW}
    assert {r["saved_at"] for r in rows} == {"2004-04-20T09:30"}
    assert any(f"used {NEW}" in n and f"not used: {OLD}" in n for n in staged.notes)


def test_stage_does_not_fall_back_to_an_older_csv_when_the_newest_is_broken() -> None:
    ctx, _ = make_ctx()
    pipeline.fetch(ctx, {OLD: trends_csv([7, 8, 9])})
    # A broken payload cannot come in through fetch; this is a raw file damaged afterwards.
    ctx.raw.put(theme=THEME, source=trends.SOURCE, name=NEW, url="", license="", payload=b"broken")

    staged = pipeline.stage(ctx)

    assert staged.written == () and any(NEW in s for s in staged.skipped)
    assert TRENDS_MONTHLY_TABLE not in ctx.tables.list_tables()


def test_trends_and_ndl_run_side_by_side_and_neither_changes_the_other() -> None:
    ndl_only, _ = make_ctx(frozenset({ndl.SOURCE}), ndl_responses())
    for stage in (pipeline.fetch, pipeline.stage, pipeline.mart):
        stage(ndl_only)
    both, fetcher = make_ctx(None, ndl_responses())

    fetched = pipeline.fetch(both, {OLD: trends_csv([7, 8, 9])})
    staged = pipeline.stage(both)
    marted = pipeline.mart(both)

    assert fetched.skipped == () and staged.skipped == () and marted.skipped == ()
    assert all("trends.google" not in u for u in fetcher.requested)
    panel = both.tables.read_table(PANEL_TABLE)
    assert [r for r in panel if r["source"] == ndl.SOURCE] == ndl_only.tables.read_table(
        PANEL_TABLE
    )
    assert len([r for r in panel if r["source"] == trends.SOURCE]) == 2


def test_ndl_still_runs_when_no_csv_was_saved() -> None:
    ctx, fetcher = make_ctx(None, ndl_responses())

    fetched = pipeline.fetch(ctx)
    pipeline.stage(ctx)
    marted = pipeline.mart(ctx)

    assert len(fetched.written) == len(fetcher.requested) > 0
    assert [s for s in fetched.skipped if trends.SOURCE not in s] == []
    assert marted.written == (PANEL_TABLE,)
    assert {r["source"] for r in ctx.tables.read_table(PANEL_TABLE)} == {ndl.SOURCE}


def test_a_trends_only_run_sends_no_request() -> None:
    ctx, fetcher = make_ctx(frozenset({trends.SOURCE}), ndl_responses())

    for stage in (Stage.FETCH, Stage.STAGE, Stage.MART):
        PIPELINE.run(stage, ctx)

    assert fetcher.requested == []


def test_wiring_reads_the_inbox_under_the_data_dir_and_passes_it_to_fetch(
    isolated_data_dir: Path,
) -> None:
    inbox = isolated_data_dir / "raw" / "_inbox" / THEME / trends.SOURCE
    inbox.mkdir(parents=True)
    payload = trends_csv([7, 8, 9])
    (inbox / OLD).write_bytes(payload)
    (inbox / "memo.txt").write_text("not a csv", encoding="utf-8")
    ctx, _ = make_ctx()

    assert wiring.inbox_files(inbox) == {OLD: payload}
    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert fetched.written == (f"{THEME}/{trends.SOURCE}/{OLD}",)
    assert ctx.raw.get(theme=THEME, source=trends.SOURCE, name=OLD) == payload


def test_wiring_with_no_inbox_directory_reads_nothing(isolated_data_dir: Path) -> None:
    ctx, _ = make_ctx()

    assert wiring.inbox_files(isolated_data_dir / "raw" / "_inbox" / THEME / trends.SOURCE) == {}
    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert fetched.written == () and any("no CSV" in s for s in fetched.skipped)


def test_wiring_does_not_read_the_inbox_when_the_source_is_filtered_out(
    isolated_data_dir: Path,
) -> None:
    inbox = isolated_data_dir / "raw" / "_inbox" / THEME / trends.SOURCE
    inbox.mkdir(parents=True)
    (inbox / OLD).write_bytes(trends_csv([7, 8, 9]))
    ctx, _ = make_ctx(frozenset({"something_else"}))

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert fetched.written == () and fetched.skipped == () and ctx.raw.records() == []
