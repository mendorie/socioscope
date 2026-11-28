import pytest

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_crime_japan.pipeline import PANEL_COLUMNS, PANEL_TABLE, THEME, build_panel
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


@pytest.mark.parametrize("stage", [Stage.FETCH, Stage.STAGE, Stage.MART])
def test_stages_without_a_source_write_nothing_and_say_why(stage: Stage) -> None:
    ctx = make_ctx()
    result = PIPELINE.run(stage, ctx)

    assert result.stage == stage
    assert result.written == () and result.skipped == ()
    assert any("no data source adopted" in n for n in result.notes)
    assert ctx.raw.records() == [] and ctx.tables.list_tables() == []
    assert PANEL_TABLE not in ctx.tables.list_tables()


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
