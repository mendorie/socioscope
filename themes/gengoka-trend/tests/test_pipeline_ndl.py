from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_gengoka_trend import ndl
from theme_gengoka_trend.pipeline import (
    NDL_HITS_TABLE,
    NDL_QUERIES_TABLE,
    NDL_TOTALS_TABLE,
    PANEL_TABLE,
    THEME,
)
from theme_gengoka_trend.testing import record, response
from theme_gengoka_trend.wiring import PIPELINE


def responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    """Every term x year has no hit and every year has 1,000 records, unless overridden."""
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
    out.update(overrides or {})
    return out


def ctx_with(resp: dict[str, bytes]) -> tuple[Context, FakeFetcher]:
    fetcher = FakeFetcher(resp)
    # NDL だけを動かす（ほかのソースとの同居は test_pipeline_trends.py で確かめる）。
    ctx = Context(
        fetcher=fetcher,
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({ndl.SOURCE}),
    )
    return ctx, fetcher


def panel_value(ctx: Context, **key: object) -> object:
    rows = [r for r in ctx.tables.read_table(PANEL_TABLE) if all(r[k] == v for k, v in key.items())]
    assert len(rows) == 1, rows
    return rows[0]["value"]


def test_fetch_stage_mart_count_titles_and_keep_the_denominator() -> None:
    hit = response(
        3,
        record("R1-I1", "言語化の技術", subjects=("ndc10/159",)),
        record("R1-I2", "サイトの多言語化", subjects=("ndc10/547",)),
        record("R1-I3", "全集", part_titles=("言語化について",)),
    )
    ctx, fetcher = ctx_with(responses({ndl.url("books", "言語化", 2024): hit}))

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)
    marted = PIPELINE.run(Stage.MART, ctx)

    # 第 1 段 312 回 ＋ 第 2 段（図書の 4 語 × 26 年）104 回 ＋ 第 3 段（12 語のうち第 1 段に
    # 無い 10 語 × 26 年）260 回
    n_requests = len(ndl.CORPORA) * len(ndl.YEARS) * (1 + len(ndl.TERMS))
    n_requests += len(ndl.YEARS) * len(ndl.STAGE2_TERMS)
    n_requests += len(ndl.YEARS) * len(set(ndl.STAGE3_TERMS) - set(ndl.TERMS))
    # ＋ 第 4 段（38 の検索のうち第 2 段に無い 37 × 26 年）962 回
    n_requests += len(ndl.YEARS) * (len(ndl.STAGE4_SEARCHES) - 1)
    # ＋ 第 5 段（図書の 12 の検索 × 26 年）312 回
    n_requests += len(ndl.YEARS) * len(ndl.STAGE5_SEARCHES)
    # ＋ 第 6 段（26 の検索のうち第 3 段に無い 25 × 26 年）650 回
    n_requests += len(ndl.YEARS) * (len(ndl.STAGE6_SEARCHES) - 1)
    assert n_requests == 312 + 104 + 260 + 962 + 312 + 650
    assert len(fetched.written) == len(fetcher.requested) == n_requests and fetched.skipped == ()
    assert all(r.license == ndl.LICENSE and r.theme == THEME for r in ctx.raw.records())
    assert set(staged.written) >= {NDL_HITS_TABLE, NDL_QUERIES_TABLE, NDL_TOTALS_TABLE}
    assert staged.skipped == () and marted.written == (PANEL_TABLE,)

    key = {"corpus": "books", "year": 2024, "term": "言語化"}
    assert panel_value(ctx, **key, segment="all", metric="api_hits") == 3
    assert panel_value(ctx, **key, segment="all", metric="hits") == 1
    assert panel_value(ctx, **key, segment="ndc:15", metric="hits") == 1
    assert panel_value(ctx, corpus="books", year=2024, term="", metric="total") == 1000
    assert panel_value(ctx, corpus="articles", year=2000, term="可視化", metric="hits") == 0
    hits = ctx.tables.read_table(NDL_HITS_TABLE)
    assert [h["counted"] for h in hits] == [True, False, False]
    assert all("creator" not in h for h in hits)


def test_fetch_does_not_refetch_what_is_already_in_raw() -> None:
    ctx, fetcher = ctx_with(responses())
    PIPELINE.run(Stage.FETCH, ctx)
    first = len(fetcher.requested)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == first and again.written == ()


def test_a_year_over_the_limit_is_split_into_months_and_checked() -> None:
    year_url = ndl.url("articles", "可視化", 2020)
    months = {
        ndl.url("articles", "可視化", 2020, m): response(
            50 if m == 1 else 41,
            *(record(f"R4-I{m}-{i}", "可視化の研究") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R4-I0", "可視化の研究"))
    ctx, _ = ctx_with(responses({year_url: over, **months}))

    PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_QUERIES_TABLE)
        if (r["corpus"], r["term"], r["year"]) == ("articles", "可視化", 2020)
    ]
    assert [(r["api_hits"], r["counted"]) for r in q] == [(501, 501)]


def test_monthly_counts_that_do_not_add_up_keep_the_year_out() -> None:
    months = {ndl.url("books", "可視化", 2020, m): response(0) for m in range(1, 13)}
    over = response(501, record("R1-I0", "可視化"))
    ctx, _ = ctx_with(responses({ndl.url("books", "可視化", 2020): over, **months}))

    PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert any("do not add up" in s for s in staged.skipped)
    assert not [
        r
        for r in ctx.tables.read_table(NDL_QUERIES_TABLE)
        if (r["corpus"], r["term"], r["year"]) == ("books", "可視化", 2020)
    ]


def test_fetch_stops_the_source_after_three_consecutive_failures() -> None:
    ctx, fetcher = ctx_with({})

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 3 and fetched.written == ()
    assert any("stopped after 3 consecutive failures" in s for s in fetched.skipped)


def test_a_block_page_never_reaches_raw() -> None:
    resp = responses({ndl.url("books", None, 2000): b"<html>Too Many Requests</html>"})
    ctx, _ = ctx_with(resp)

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert any("books_total_2000.xml: unexpected payload" in s for s in fetched.skipped)
    assert ctx.raw.get(theme=THEME, source=ndl.SOURCE, name="books_total_2000.xml") is None
