"""第 5 段（design「第 5 段: 『言語化』『分かりやすさ』を疑う側の語の追加探索」）。

図書の 8 語（表記のゆれごとに検索する、12 の表記）。側の区別も除外の規則も無い。
合成データだけを使う。"""

from socioscope_core.core.pipeline import Context, Stage
from socioscope_core.testing.fakes import FakeFetcher, InMemoryRawStore, InMemoryTableStore
from theme_gengoka_trend import ndl
from theme_gengoka_trend.pipeline import (
    NDL_DETAILS_TABLE,
    NDL_HITS_TABLE,
    NDL_QUERIES_TABLE,
    NDL_STAGE2_HITS_TABLE,
    NDL_STAGE2_QUERIES_TABLE,
    NDL_STAGE3_HITS_TABLE,
    NDL_STAGE3_QUERIES_TABLE,
    NDL_STAGE4_HITS_TABLE,
    NDL_STAGE4_QUERIES_TABLE,
    NDL_STAGE5_HITS_TABLE,
    NDL_STAGE5_QUERIES_TABLE,
    NDL_STAGE6_QUERIES_TABLE,
    NDL_TOTALS_TABLE,
    PANEL_TABLE,
    THEME,
)
from theme_gengoka_trend.testing import record, response
from theme_gengoka_trend.wiring import PIPELINE

EARLIER_TABLES = (
    NDL_HITS_TABLE,
    NDL_QUERIES_TABLE,
    NDL_TOTALS_TABLE,
    NDL_STAGE2_HITS_TABLE,
    NDL_STAGE2_QUERIES_TABLE,
    NDL_DETAILS_TABLE,
    NDL_STAGE3_HITS_TABLE,
    NDL_STAGE3_QUERIES_TABLE,
    NDL_STAGE4_HITS_TABLE,
    NDL_STAGE4_QUERIES_TABLE,
    # 第 6 段の検索は 0 件で置くので、第 6 段は件数の表だけできる。
    NDL_STAGE6_QUERIES_TABLE,
)
N_NEW = len(ndl.STAGE5_SEARCHES) * len(ndl.YEARS)


def make_ctx(resp: dict[str, bytes] | None = None) -> tuple[Context, FakeFetcher]:
    fetcher = FakeFetcher(resp or {})
    ctx = Context(
        fetcher=fetcher,
        raw=InMemoryRawStore(),
        tables=InMemoryTableStore(),
        sources=frozenset({ndl.SOURCE}),
    )
    return ctx, fetcher


def put_raw(ctx: Context, corpus: str, term: str | None, year: int, payload: bytes) -> None:
    ctx.raw.put(
        theme=THEME,
        source=ndl.SOURCE,
        name=ndl.raw_name(corpus, term, year),
        url=ndl.url(corpus, term, year),
        license=ndl.LICENSE,
        payload=payload,
    )


def put_earlier_raw(ctx: Context) -> None:
    """第 1 段〜第 4 段の raw が全部ある状態。"""
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    for year in ndl.YEARS:
        for term in (*ndl.STAGE2_TERMS, *ndl.STAGE3_TERMS):
            if term not in ndl.TERMS:
                put_raw(ctx, "books", term, year, response(0))
        for corpus, _, variant in (
            *ndl.STAGE4_SEARCHES,
            *(s for s in ndl.STAGE6_SEARCHES if s[2] not in ndl.STAGE3_TERMS),
        ):
            if variant not in ndl.STAGE2_TERMS:
                put_raw(ctx, corpus, variant, year, response(0))
    put_raw(
        ctx,
        "books",
        "言語化",
        2024,
        response(1, record("R1-I1", "言語化の技術", issued="2024", subjects=("ndc10/336",))),
    )
    put_raw(
        ctx,
        "books",
        "伝え方",
        2013,
        response(1, record("R1-I5", "伝え方が九割", issued="2013", subjects=("ndc10/361",))),
    )
    put_raw(
        ctx,
        "books",
        "解像度",
        2022,
        response(1, record("R1-I20", "解像度を上げる", issued="2022", subjects=("ndc10/336",))),
    )
    put_raw(
        ctx,
        "books",
        "わからない",
        2020,
        response(1, record("R4-A", "わからない世界", issued="2020", subjects=("ndc10/104",))),
    )


def stage5_responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    out = {ndl.url(c, v, y): response(0) for c, _, v in ndl.STAGE5_SEARCHES for y in ndl.YEARS}
    out.update(overrides or {})
    return out


A = record("R5-A", "わかったつもり", issued="2020", subjects=("ndc10/141",))
B = record("R5-B", "わかったつもり、分かったつもり", issued="2020", subjects=("ndc10/019",))
C = record("R5-C", "分かったつもりの罠", issued="2020", subjects=())
D = record("R5-D", "沈黙", issued="2020", subjects=("ndc10/913",))
E = record("R5-E", "全集", issued="2020", part_titles=("沈黙",), subjects=("ndc10/918",))
F = record("R5-F", "沈黙の春を待つ", issued="2020", subjects=("ndc10/519",))
G = record("R5-G", "聞く力", issued="2012", subjects=("ndc10/809",))
H = record("R5-H", "聴く力", issued="2012", subjects=("ndc10/809",))
OVERRIDES = {
    ndl.url("books", "わかったつもり", 2020): response(2, A, B),
    ndl.url("books", "分かったつもり", 2020): response(2, B, C),
    ndl.url("books", "沈黙", 2020): response(3, D, E, F),
    ndl.url("books", "待つ", 2020): response(1, F),
    ndl.url("books", "聞く力", 2012): response(1, G),
    ndl.url("books", "聴く力", 2012): response(1, H),
}
STAGE5_BIBS = {f"R5-{c}" for c in "ABCDEFGH"}


def staged_ctx(overrides: dict[str, bytes] | None = None) -> Context:
    ctx, _ = make_ctx(stage5_responses(OVERRIDES if overrides is None else overrides))
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)
    return ctx


def without_stage5() -> Context:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    PIPELINE.run(Stage.MART, ctx)
    return ctx


def test_the_stage5_terms_and_variants_are_the_ones_in_the_design() -> None:
    assert ndl.STAGE5_TERMS == (
        "わかったつもり",
        "わからなさ",
        "言葉にならない",
        "聞く力",
        "沈黙",
        "待つ",
        "急がない",
        "考え続ける",
    )
    assert tuple(ndl.STAGE5_VARIANTS) == ndl.STAGE5_TERMS
    assert {t: v for t, v in ndl.STAGE5_VARIANTS.items() if v != (t,)} == {
        "わかったつもり": ("わかったつもり", "分かったつもり"),
        "わからなさ": ("わからなさ", "分からなさ"),
        "言葉にならない": ("言葉にならない", "ことばにならない"),
        "聞く力": ("聞く力", "聴く力"),
    }


def test_the_stage5_searches_are_every_variant_for_books_only() -> None:
    assert tuple(("books", t) for t in ndl.STAGE5_TERMS) == ndl.STAGE5_SCOPE
    assert (
        tuple(("books", t, v) for t in ndl.STAGE5_TERMS for v in ndl.STAGE5_VARIANTS[t])
        == ndl.STAGE5_SEARCHES
    )
    assert len(ndl.STAGE5_SEARCHES) == len(set(ndl.STAGE5_SEARCHES)) == 12 and N_NEW == 312


def test_fetch_takes_only_the_stage5_searches_when_the_earlier_raw_is_there() -> None:
    ctx, fetcher = make_ctx(stage5_responses(OVERRIDES))
    put_earlier_raw(ctx)
    before = len(ctx.raw.records())

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    want = [ndl.url("books", v, y) for _, _, v in ndl.STAGE5_SEARCHES for y in ndl.YEARS]
    assert sorted(fetcher.requested) == sorted(want) and len(want) == 312
    assert fetched.skipped == () and len(fetched.written) == 312
    assert f"{THEME}/{ndl.SOURCE}/books_wakatta_tsumori_bun_2020.xml" in fetched.written
    assert f"{THEME}/{ndl.SOURCE}/books_chinmoku_2025.xml" in fetched.written
    new = ctx.raw.records()[before:]
    assert len(new) == 312
    assert all(r.license == ndl.LICENSE and r.theme == THEME for r in new)
    assert all(r.name.startswith("books_") for r in new)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 312 and again.written == ()


def test_fetch_finishes_one_search_before_the_next_so_a_stopped_run_leaves_whole_terms() -> None:
    ctx, fetcher = make_ctx(stage5_responses())
    put_earlier_raw(ctx)

    PIPELINE.run(Stage.FETCH, ctx)

    n = len(ndl.YEARS)
    assert fetcher.requested[:n] == [ndl.url("books", "わかったつもり", y) for y in ndl.YEARS]
    assert fetcher.requested[n : 2 * n] == [
        ndl.url("books", "分かったつもり", y) for y in ndl.YEARS
    ]


def test_fetch_takes_the_stage4_searches_before_the_stage5_searches() -> None:
    ctx, fetcher = make_ctx(
        {
            **stage5_responses(),
            **{ndl.url("books", "図解", y): response(0) for y in ndl.YEARS},
        }
    )
    put_earlier_raw_without_zukai(ctx)

    PIPELINE.run(Stage.FETCH, ctx)

    n = len(ndl.YEARS)
    assert fetcher.requested[:n] == [ndl.url("books", "図解", y) for y in ndl.YEARS]
    assert len(fetcher.requested) == n + 312


def put_earlier_raw_without_zukai(ctx: Context) -> None:
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    for year in ndl.YEARS:
        for term in (*ndl.STAGE2_TERMS, *ndl.STAGE3_TERMS):
            if term not in ndl.TERMS:
                put_raw(ctx, "books", term, year, response(0))
        for corpus, _, variant in (
            *ndl.STAGE4_SEARCHES,
            *(s for s in ndl.STAGE6_SEARCHES if s[2] not in ndl.STAGE3_TERMS),
        ):
            if variant not in ndl.STAGE2_TERMS and variant != "図解":
                put_raw(ctx, corpus, variant, year, response(0))


def test_fetch_splits_a_stage5_year_over_the_limit_into_months() -> None:
    months = {
        ndl.url("books", "待つ", 2010, m): response(
            50 if m == 1 else 41,
            *(record(f"R5-Z{m}-{i}", "待つ人") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R5-Z0", "待つ人"))
    ctx, fetcher = make_ctx(stage5_responses({ndl.url("books", "待つ", 2010): over, **months}))
    put_earlier_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert len(fetcher.requested) == 312 + 12
    assert f"{THEME}/{ndl.SOURCE}/books_matsu_2010_m12.xml" in fetched.written
    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_STAGE5_QUERIES_TABLE)
        if (r["term"], r["year"]) == ("待つ", 2010)
    ]
    assert [(r["corpus"], r["variant"], r["api_hits"], r["counted"]) for r in q] == [
        ("books", "待つ", 501, 501)
    ]


def test_stage_writes_the_stage5_tables_one_row_per_variant() -> None:
    ctx = staged_ctx()

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    assert set(staged.written) == {*EARLIER_TABLES, NDL_STAGE5_HITS_TABLE, NDL_STAGE5_QUERIES_TABLE}
    hits1, hits5 = (ctx.tables.read_table(t) for t in (NDL_HITS_TABLE, NDL_STAGE5_HITS_TABLE))
    q1, q5 = (ctx.tables.read_table(t) for t in (NDL_QUERIES_TABLE, NDL_STAGE5_QUERIES_TABLE))
    # 列は第 1 段の表 ＋ 表記（variant）。側（term_group）・著者などの列は無い。
    assert {tuple(r) for r in hits5} == {("corpus", "term", "variant", *tuple(hits1[0])[2:])}
    assert {tuple(r) for r in q5} == {("corpus", "term", "variant", *tuple(q1[0])[2:])}
    assert len(q5) == 12 * 26
    assert [(r["corpus"], r["term"], r["variant"]) for r in q5 if r["year"] == 2000] == list(
        ndl.STAGE5_SEARCHES
    )
    assert {r["source"] for r in (*q5, *hits5)} == {"ndl_search"}
    got = [
        (r["term"], r["variant"], r["year"], r["bib_id"], r["in_title"], r["counted"], r["ndc2"])
        for r in hits5
    ]
    assert got == [
        ("わかったつもり", "わかったつもり", 2020, "R5-A", True, True, "14"),
        ("わかったつもり", "わかったつもり", 2020, "R5-B", True, True, "01"),
        ("わかったつもり", "分かったつもり", 2020, "R5-B", True, True, "01"),
        ("わかったつもり", "分かったつもり", 2020, "R5-C", True, True, None),
        ("聞く力", "聞く力", 2012, "R5-G", True, True, "80"),
        ("聞く力", "聴く力", 2012, "R5-H", True, True, "80"),
        ("沈黙", "沈黙", 2020, "R5-D", True, True, "91"),
        ("沈黙", "沈黙", 2020, "R5-E", False, False, "91"),
        ("沈黙", "沈黙", 2020, "R5-F", True, True, "51"),
        ("待つ", "待つ", 2020, "R5-F", True, True, "51"),
    ]
    assert {r["corpus"] for r in hits5} == {"books"}
    by_variant = {
        r["variant"]: (r["api_hits"], r["in_title"], r["counted"]) for r in q5 if r["api_hits"]
    }
    assert by_variant == {
        "わかったつもり": (2, 2, 2),
        "分かったつもり": (2, 2, 2),
        "聞く力": (1, 1, 1),
        "聴く力": (1, 1, 1),
        "沈黙": (3, 2, 2),
        "待つ": (1, 1, 1),
    }


def test_stage5_leaves_every_earlier_table_unchanged_and_stays_out_of_record_details() -> None:
    without = without_stage5()
    ctx = staged_ctx()

    PIPELINE.run(Stage.STAGE, ctx)

    for table in EARLIER_TABLES:
        assert ctx.tables.read_table(table) == without.tables.read_table(table)
        assert not {r.get("bib_id") for r in ctx.tables.read_table(table)} & STAGE5_BIBS


def test_without_the_stage5_raw_the_searches_are_skipped_and_no_stage5_table_is_written() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert set(staged.written) == set(EARLIER_TABLES)
    assert len(staged.skipped) == 312
    assert all("raw missing (run fetch)" in s for s in staged.skipped)
    assert "books_wakatta_tsumori_hira_2000.xml: raw missing (run fetch)" in staged.skipped
    assert "books_kangaetsuzukeru_2025.xml: raw missing (run fetch)" in staged.skipped
    assert not {NDL_STAGE5_HITS_TABLE, NDL_STAGE5_QUERIES_TABLE} & set(ctx.tables.list_tables())


def test_a_term_year_with_one_failing_variant_is_left_out_whole() -> None:
    truncated = response(3, record("R5-X", "分かったつもりの本"))
    ctx = staged_ctx({**OVERRIDES, ndl.url("books", "分かったつもり", 2020): truncated})

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_wakatta_tsumori_bun_2020.xml: got 1 of 3 records",)
    for table in (NDL_STAGE5_HITS_TABLE, NDL_STAGE5_QUERIES_TABLE):
        rows = ctx.tables.read_table(table)
        assert not [r for r in rows if (r["term"], r["year"]) == ("わかったつもり", 2020)]
        assert [r for r in rows if (r["term"], r["year"]) == ("沈黙", 2020)]
    q5 = ctx.tables.read_table(NDL_STAGE5_QUERIES_TABLE)
    assert len(q5) == 12 * 26 - 2
    assert len([r for r in q5 if r["term"] == "わかったつもり" and r["year"] == 2021]) == 2


def test_a_term_year_with_one_missing_variant_is_left_out_whole() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    for _, _, variant in ndl.STAGE5_SEARCHES:
        for year in ndl.YEARS:
            if (variant, year) != ("聴く力", 2012):
                put_raw(
                    ctx,
                    "books",
                    variant,
                    year,
                    OVERRIDES.get(ndl.url("books", variant, year)) or response(0),
                )

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("books_kiku_chikara_cho_2012.xml: raw missing (run fetch)",)
    q5 = ctx.tables.read_table(NDL_STAGE5_QUERIES_TABLE)
    assert not [r for r in q5 if (r["term"], r["year"]) == ("聞く力", 2012)]
    assert "R5-G" not in {r["bib_id"] for r in ctx.tables.read_table(NDL_STAGE5_HITS_TABLE)}
    PIPELINE.run(Stage.MART, ctx)
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert not [r for r in panel if (r["term"], r["year"]) == ("聞く力", 2012)]
    assert len([r for r in panel if (r["term"], r["year"]) == ("聞く力", 2013)]) == 2


def test_mart_adds_the_stage5_terms_counting_a_record_once_and_keeps_every_earlier_row() -> None:
    without = without_stage5()
    ctx = staged_ctx()
    PIPELINE.run(Stage.STAGE, ctx)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,) and marted.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    old = [r for r in panel if r["term"] not in ndl.STAGE5_TERMS]
    new = [r for r in panel if r["term"] in ndl.STAGE5_TERMS]
    assert old == without.tables.read_table(PANEL_TABLE)
    assert {(r["month"], r["source"], r["iso3"], r["corpus"]) for r in new} == {
        (0, "ndl_search", "JPN", "books")
    }
    assert {r["term"] for r in new} == set(ndl.STAGE5_TERMS)
    whole = [r for r in new if r["segment"] == "all"]
    assert len(whole) == 8 * 26 * 2 and {r["metric"] for r in whole} == {"api_hits", "hits"}
    assert {r["metric"] for r in new if r["segment"] != "all"} == {"hits"}

    def values(term: str, year: int) -> dict[tuple[object, object], object]:
        return {
            (r["segment"], r["metric"]): r["value"]
            for r in new
            if (r["term"], r["year"]) == (term, year)
        }

    # 2 つの表記に当たった書誌（R5-B）は語の単位で 1 回だけ数える。
    assert values("わかったつもり", 2020) == {
        ("all", "api_hits"): 3,
        ("all", "hits"): 3,
        ("ndc:01", "hits"): 1,
        ("ndc:14", "hits"): 1,
        ("ndc:none", "hits"): 1,
    }
    assert values("聞く力", 2012) == {
        ("all", "api_hits"): 2,
        ("all", "hits"): 2,
        ("ndc:80", "hits"): 2,
    }
    # 別の語に当たった同じ書誌（R5-F）は、それぞれの語で数える。
    assert values("沈黙", 2020) == {
        ("all", "api_hits"): 3,
        ("all", "hits"): 2,
        ("ndc:51", "hits"): 1,
        ("ndc:91", "hits"): 1,
    }
    assert values("待つ", 2020) == {
        ("all", "api_hits"): 1,
        ("all", "hits"): 1,
        ("ndc:51", "hits"): 1,
    }
    assert values("急がない", 2020) == {("all", "api_hits"): 0, ("all", "hits"): 0}
    assert len([r for r in panel if r["metric"] == "total"]) == 52  # 分母は取り直さない


def test_stage_and_mart_are_deterministic() -> None:
    first, second = staged_ctx(), staged_ctx()
    for ctx in (first, second):
        PIPELINE.run(Stage.STAGE, ctx)
        PIPELINE.run(Stage.MART, ctx)

    for table in (NDL_STAGE5_HITS_TABLE, NDL_STAGE5_QUERIES_TABLE, PANEL_TABLE):
        assert first.tables.read_table(table) == second.tables.read_table(table)
