import pytest

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_gengoka_trend.pipeline import PANEL_COLUMNS, PANEL_TABLE, THEME, build_panel
from theme_gengoka_trend.wiring import PIPELINE


def make_ctx() -> Context:
    return Context(fetcher=FakeFetcher({}), raw=InMemoryRawStore(), tables=InMemoryTableStore())


def row(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "iso3": "JPN",
        "year": 2024,
        "month": 0,
        "corpus": "books",
        "term": "言語化",
        "segment": "all",
        "metric": "hits",
        "value": 1,
        "source": "ndl",
    }
    base.update(over)
    return base


def test_pipeline_is_registered_with_all_three_stages() -> None:
    assert PIPELINE.slug == THEME == "gengoka-trend"
    assert set(PIPELINE.stages) == {Stage.FETCH, Stage.STAGE, Stage.MART}


def test_theme_is_discoverable_through_the_entry_point() -> None:
    from socioscope_core.cli import discover_themes

    assert discover_themes()["gengoka-trend"] is PIPELINE


def test_stages_without_raw_write_no_table_and_say_what_is_missing() -> None:
    ctx = make_ctx()

    staged = PIPELINE.run(Stage.STAGE, ctx)
    marted = PIPELINE.run(Stage.MART, ctx)

    assert staged.written == () and marted.written == ()
    assert any("raw missing (run fetch)" in s for s in staged.skipped)
    assert any("staged tables missing" in s for s in marted.skipped)
    assert ctx.tables.list_tables() == [] and PANEL_TABLE not in ctx.tables.list_tables()


def test_build_panel_sorts_by_key_and_keeps_only_panel_columns() -> None:
    rows = [row(year=2024, extra="dropped"), row(year=2005), row(year=2024, segment="ndc:15")]
    out = build_panel(rows)

    assert [tuple(r) for r in out] == [PANEL_COLUMNS] * 3
    assert [(r["year"], r["segment"]) for r in out] == [
        (2005, "all"),
        (2024, "all"),
        (2024, "ndc:15"),
    ]


def test_build_panel_keeps_numerator_and_denominator_rows_apart() -> None:
    rows = [row(), row(term="", metric="total"), row(term="見える化")]

    assert len(build_panel(rows)) == 3


def test_build_panel_rejects_duplicate_keys() -> None:
    with pytest.raises(ValueError, match="duplicate panel key"):
        build_panel([row(), row(value=2)])
