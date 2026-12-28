"""第 2 段（design「第 2 段: 背景の仮説」）: 図書の 4 語と書誌の追加項目。合成データだけを使う。"""

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_gengoka_trend import ndl
from theme_gengoka_trend.pipeline import (
    NDL_DETAILS_TABLE,
    NDL_HITS_TABLE,
    NDL_QUERIES_TABLE,
    NDL_STAGE2_HITS_TABLE,
    NDL_STAGE2_QUERIES_TABLE,
    NDL_STAGE3_QUERIES_TABLE,
    NDL_STAGE4_QUERIES_TABLE,
    NDL_STAGE5_QUERIES_TABLE,
    NDL_STAGE6_QUERIES_TABLE,
    NDL_TOTALS_TABLE,
    PANEL_TABLE,
    THEME,
)
from theme_gengoka_trend.testing import record, response
from theme_gengoka_trend.wiring import PIPELINE

STAGE1_TABLES = (NDL_HITS_TABLE, NDL_QUERIES_TABLE, NDL_TOTALS_TABLE)
KEY = ("corpus", "term", "year", "bib_id")


def make_ctx(resp: dict[str, bytes] | None = None) -> tuple[Context, FakeFetcher]:
    fetcher = FakeFetcher(resp or {})
    ctx = Context(
        fetcher=fetcher,
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({ndl.SOURCE}),
    )
    return ctx, fetcher


def put_raw(
    ctx: Context, corpus: str, term: str | None, year: int, payload: bytes, month: int | None = None
) -> None:
    ctx.raw.put(
        theme=THEME,
        source=ndl.SOURCE,
        name=ndl.raw_name(corpus, term, year, month),
        url=ndl.url(corpus, term, year, month),
        license=ndl.LICENSE,
        payload=payload,
    )


def put_stage1_raw(ctx: Context) -> None:
    """第 1 段の raw が全部ある状態（「言語化」は図書・雑誌記事とも 2024 年に書誌がある）。

    第 3 段の語と、第 4 段の検索（第 2 段の語でもある「伝え方」を除く）の raw も 0 件で置く
    （第 2 段の取得・stage だけを見るため）。"""
    for year in ndl.YEARS:
        for term in ndl.STAGE3_TERMS:
            put_raw(ctx, ndl.STAGE3_CORPUS, term, year, response(0))
        for corpus, _, variant in (
            *ndl.STAGE4_SEARCHES,
            *ndl.STAGE5_SEARCHES,
            *(s for s in ndl.STAGE6_SEARCHES if s[2] not in ndl.STAGE3_TERMS),
        ):
            if variant not in ndl.STAGE2_TERMS:
                put_raw(ctx, corpus, variant, year, response(0))
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    book = response(
        2,
        record(
            "R1-I1",
            "言語化の技術",
            issued="2024",
            dates=("2024.4",),
            subjects=("ndc10/336", "ndlc/DH1"),
            publishers=("甲社",),
        ),
        record("R1-I2", "サイトの多言語化", issued="2024", dates=("2024",), subjects=()),
    )
    article = response(
        1,
        record(
            "R4-I1",
            "実践の言語化",
            issued="2024-03",
            dates=("2024-03",),
            subjects=("ndlc/ZS47",),
            publication="ある看護研究",
            publishers=("ある学会",),
        ),
    )
    put_raw(ctx, "books", "言語化", 2024, book)
    put_raw(ctx, "articles", "言語化", 2024, article)
    put_raw(ctx, "articles", "可視化", 2024, response(1, record("R4-I9", "可視化の研究")))


def stage2_responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    out = {ndl.url("books", t, y): response(0) for t in ndl.STAGE2_TERMS for y in ndl.YEARS}
    out.update(overrides or {})
    return out


GOI_2018 = response(
    2,
    record(
        "R1-I5",
        "大人の語彙力",
        issued="2018",
        dates=("2018.2",),
        subjects=("ndc10/814", "ndlc/KF1"),
        publishers=("丙社",),
    ),
    record("R1-I6", "全集", issued="2018", part_titles=("語彙力について",)),
)


def test_fetch_takes_only_the_stage2_terms_when_the_stage1_raw_is_there() -> None:
    ctx, fetcher = make_ctx(stage2_responses({ndl.url("books", "語彙力", 2018): GOI_2018}))
    put_stage1_raw(ctx)
    before = len(ctx.raw.records())

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    want = [ndl.url("books", t, y) for y in ndl.YEARS for t in ndl.STAGE2_TERMS]
    assert sorted(fetcher.requested) == sorted(want) and len(want) == 104
    assert fetched.skipped == () and len(fetched.written) == 104
    assert f"{THEME}/{ndl.SOURCE}/books_goiryoku_2018.xml" in fetched.written
    new = ctx.raw.records()[before:]
    assert all(r.name.startswith("books_") and r.license == ndl.LICENSE for r in new)
    assert not [r for r in new if r.name.startswith("articles_")]

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 104 and again.written == ()


def test_fetch_splits_a_stage2_year_over_the_limit_into_months() -> None:
    months = {
        ndl.url("books", "話し方", 2010, m): response(
            50 if m == 1 else 41,
            *(record(f"R1-I{m}-{i}", "話し方入門") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R1-I0", "話し方入門"))
    ctx, fetcher = make_ctx(stage2_responses({ndl.url("books", "話し方", 2010): over, **months}))
    put_stage1_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert len(fetcher.requested) == 104 + 12
    assert f"{THEME}/{ndl.SOURCE}/books_hanashikata_2010_m12.xml" in fetched.written
    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_STAGE2_QUERIES_TABLE)
        if (r["term"], r["year"]) == ("話し方", 2010)
    ]
    assert [(r["corpus"], r["api_hits"], r["counted"]) for r in q] == [("books", 501, 501)]
    details = [
        r
        for r in ctx.tables.read_table(NDL_DETAILS_TABLE)
        if (r["term"], r["year"]) == ("話し方", 2010)
    ]
    assert len(details) == 501


def test_fetch_stops_after_three_consecutive_failures_on_stage2_terms() -> None:
    ctx, fetcher = make_ctx({})
    put_stage1_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 3 and fetched.written == ()
    assert any("stopped after 3 consecutive failures" in s for s in fetched.skipped)


def test_stage_writes_the_stage2_tables_with_the_columns_of_the_stage1_tables() -> None:
    ctx, _ = make_ctx(stage2_responses({ndl.url("books", "語彙力", 2018): GOI_2018}))
    put_stage1_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    assert set(staged.written) == {
        *STAGE1_TABLES,
        NDL_STAGE2_HITS_TABLE,
        NDL_STAGE2_QUERIES_TABLE,
        NDL_DETAILS_TABLE,
        NDL_STAGE3_QUERIES_TABLE,
        NDL_STAGE4_QUERIES_TABLE,
        NDL_STAGE5_QUERIES_TABLE,
        NDL_STAGE6_QUERIES_TABLE,
    }
    hits1, hits2 = (ctx.tables.read_table(t) for t in (NDL_HITS_TABLE, NDL_STAGE2_HITS_TABLE))
    q1, q2 = (ctx.tables.read_table(t) for t in (NDL_QUERIES_TABLE, NDL_STAGE2_QUERIES_TABLE))
    assert {tuple(r) for r in hits2} == {tuple(r) for r in hits1}
    assert {tuple(r) for r in q2} == {tuple(r) for r in q1}
    assert {r["term"] for r in hits1} | {r["term"] for r in q1} <= set(ndl.TERMS)
    assert {r["term"] for r in q2} == set(ndl.STAGE2_TERMS) and {r["corpus"] for r in q2} == {
        "books"
    }
    assert len(q2) == 104
    assert [(r["bib_id"], r["in_title"], r["counted"], r["ndc2"]) for r in hits2] == [
        ("R1-I5", True, True, "81"),
        ("R1-I6", False, False, "91"),
    ]
    goi = [r for r in q2 if (r["term"], r["year"]) == ("語彙力", 2018)]
    assert [(r["api_hits"], r["in_title"], r["counted"]) for r in goi] == [(2, 1, 1)]


def test_record_details_cover_the_target_term_and_the_stage2_terms_only() -> None:
    ctx, _ = make_ctx(stage2_responses({ndl.url("books", "語彙力", 2018): GOI_2018}))
    put_stage1_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)

    details = ctx.tables.read_table(NDL_DETAILS_TABLE)
    assert all(tuple(r) == ndl.DETAIL_COLUMNS for r in details)
    hit_keys = {
        tuple(h[k] for k in KEY)
        for h in ctx.tables.read_table(NDL_HITS_TABLE)
        if h["term"] == "言語化"
    } | {tuple(h[k] for k in KEY) for h in ctx.tables.read_table(NDL_STAGE2_HITS_TABLE)}
    assert {tuple(r[k] for k in KEY) for r in details} == hit_keys
    assert len(details) == len(hit_keys) == 5
    by_bib = {r["bib_id"]: r for r in details}
    assert by_bib["R1-I1"] | {"corpus": 0, "term": 0, "year": 0} == {
        "corpus": 0,
        "term": 0,
        "year": 0,
        "bib_id": "R1-I1",
        "publication_name": None,
        "ndlc": "DH1",
        "date_raw": "2024.4",
        "pub_year": 2024,
        "pub_month": 4,
        "publisher": "甲社",
        "issued_all": "2024",
        "source": "ndl_search",
    }
    assert by_bib["R1-I2"]["ndlc"] is None and by_bib["R1-I2"]["pub_month"] is None
    assert by_bib["R4-I1"]["publication_name"] == "ある看護研究"
    assert by_bib["R4-I1"]["ndlc"] == "ZS47" and by_bib["R4-I1"]["corpus"] == "articles"
    assert by_bib["R1-I5"]["term"] == "語彙力" and by_bib["R1-I5"]["publisher"] == "丙社"
    assert "R4-I9" not in by_bib  # 比較語（可視化）の書誌は対象外
    assert "著者の名前" not in repr(details)


def test_without_the_stage2_raw_only_the_target_term_details_are_written() -> None:
    ctx, _ = make_ctx()
    put_stage1_raw(ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert set(staged.written) == {
        *STAGE1_TABLES,
        NDL_DETAILS_TABLE,
        NDL_STAGE3_QUERIES_TABLE,
        NDL_STAGE4_QUERIES_TABLE,
        NDL_STAGE5_QUERIES_TABLE,
        NDL_STAGE6_QUERIES_TABLE,
    }
    assert NDL_STAGE2_HITS_TABLE not in ctx.tables.list_tables()
    assert NDL_STAGE2_QUERIES_TABLE not in ctx.tables.list_tables()
    assert len(staged.skipped) == 104
    assert all("raw missing (run fetch)" in s for s in staged.skipped)
    assert "books_goiryoku_2000.xml: raw missing (run fetch)" in staged.skipped
    details = ctx.tables.read_table(NDL_DETAILS_TABLE)
    assert {r["term"] for r in details} == {"言語化"} and len(details) == 3


def test_a_stage2_year_that_fails_the_check_is_left_out_of_every_stage2_table() -> None:
    truncated = response(3, record("R1-I7", "伝え方の本"))
    ctx, _ = make_ctx(
        stage2_responses(
            {
                ndl.url("books", "伝え方", 2020): truncated,
                ndl.url("books", "語彙力", 2018): GOI_2018,
            }
        )
    )
    put_stage1_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert [s for s in staged.skipped if "got 1 of 3" in s] == [
        "ndl books_tsutaekata_2020.xml: got 1 of 3 records"
    ]
    assert len(staged.skipped) == 1
    for table in (NDL_STAGE2_HITS_TABLE, NDL_STAGE2_QUERIES_TABLE, NDL_DETAILS_TABLE):
        rows = ctx.tables.read_table(table)
        assert not [r for r in rows if (r["term"], r["year"]) == ("伝え方", 2020)]
    assert len(ctx.tables.read_table(NDL_STAGE2_QUERIES_TABLE)) == 103


def test_stage2_leaves_the_stage1_tables_and_the_stage1_panel_rows_unchanged() -> None:
    without, _ = make_ctx()
    put_stage1_raw(without)
    PIPELINE.run(Stage.STAGE, without)
    PIPELINE.run(Stage.MART, without)
    ctx, _ = make_ctx(stage2_responses({ndl.url("books", "語彙力", 2018): GOI_2018}))
    put_stage1_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    PIPELINE.run(Stage.STAGE, ctx)
    marted = PIPELINE.run(Stage.MART, ctx)

    for table in STAGE1_TABLES:
        assert ctx.tables.read_table(table) == without.tables.read_table(table)
    assert marted.written == (PANEL_TABLE,) and marted.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    old = [r for r in panel if r["term"] not in ndl.STAGE2_TERMS]
    new = [r for r in panel if r["term"] in ndl.STAGE2_TERMS]
    assert old == without.tables.read_table(PANEL_TABLE)
    assert len(new) == 104 * 2
    assert {(r["corpus"], r["segment"], r["month"], r["source"]) for r in new} == {
        ("books", "all", 0, "ndl_search")
    }
    assert {r["metric"] for r in new} == {"api_hits", "hits"}
    got = {r["metric"]: r["value"] for r in new if (r["term"], r["year"]) == ("語彙力", 2018)}
    assert got == {"api_hits": 2, "hits": 1}
    assert len([r for r in panel if r["metric"] == "total"]) == 52  # 分母は取り直さない


def test_mart_without_the_stage2_table_is_the_stage1_panel() -> None:
    ctx, _ = make_ctx()
    put_stage1_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,)
    assert not [r for r in ctx.tables.read_table(PANEL_TABLE) if r["term"] in ndl.STAGE2_TERMS]
