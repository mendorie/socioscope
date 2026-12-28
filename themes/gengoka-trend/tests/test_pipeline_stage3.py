"""第 3 段（design「第 3 段: 前後の語の探索」）: 図書の 12 語。合成データだけを使う。"""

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
    NDL_STAGE4_QUERIES_TABLE,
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
)
# 第 1 段の比較語でもある 2 語（図書の raw は第 1 段と同じファイル）と、第 3 段で初めて取る 10 語。
SHARED = ("自己肯定感", "メタ認知")
NEW = tuple(t for t in ndl.STAGE3_TERMS if t not in SHARED)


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
    """第 1 段・第 2 段の raw が全部ある状態。"""
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    for year in ndl.YEARS:
        for term in ndl.STAGE2_TERMS:
            put_raw(ctx, "books", term, year, response(0))
        # 第 4 段の検索も 0 件で置く（第 3 段の取得・stage だけを見るため）。
        for corpus, _, variant in (
            *ndl.STAGE4_SEARCHES,
            *ndl.STAGE5_SEARCHES,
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
        "語彙力",
        2018,
        response(1, record("R1-I5", "大人の語彙力", issued="2018", subjects=("ndc10/814",))),
    )
    put_raw(
        ctx,
        "books",
        "メタ認知",
        2019,
        response(1, record("R1-I8", "メタ認知入門", issued="2019", subjects=("ndc10/141",))),
    )


def stage3_responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    out = {ndl.url("books", t, y): response(0) for t in NEW for y in ndl.YEARS}
    out.update(overrides or {})
    return out


KAIZODO_2022 = response(
    3,
    record("R1-I20", "解像度を上げる", issued="2022", subjects=("ndc10/336",)),
    record("R1-I21", "高解像度ディスプレイ", issued="2022", subjects=("ndc10/547",)),
    record("R1-I22", "論集", issued="2022", part_titles=("解像度について",), subjects=()),
)
KOZOKA_2022 = response(1, record("R1-I23", "非構造化データ", issued="2022", subjects=()))
OVERRIDES = {
    ndl.url("books", "解像度", 2022): KAIZODO_2022,
    ndl.url("books", "構造化", 2022): KOZOKA_2022,
}


def staged_ctx() -> Context:
    ctx, _ = make_ctx(stage3_responses(OVERRIDES))
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)
    return ctx


def without_stage3() -> Context:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    PIPELINE.run(Stage.MART, ctx)
    return ctx


def test_the_stage3_terms_are_books_only_and_leave_the_earlier_constants_alone() -> None:
    assert ndl.STAGE3_TERMS == (
        "自己肯定感",
        "自己効力感",
        "マインドフルネス",
        "レジリエンス",
        "心理的安全性",
        "傾聴",
        "意思決定",
        "解像度",
        "メタ認知",
        "構造化",
        "抽象化",
        "自己理解",
    )
    assert ndl.STAGE3_CORPUS == "books"
    assert [ndl.raw_name("books", t, 2020) for t in ndl.STAGE3_TERMS] == [
        f"books_{k}_2020.xml"
        for k in (
            "jikokoteikan",
            "jikokoryokukan",
            "mindfulness",
            "resilience",
            "shinriteki_anzensei",
            "keicho",
            "ishikettei",
            "kaizodo",
            "metaninchi",
            "kozoka",
            "chushoka",
            "jikorikai",
        )
    ]
    assert ndl.TERMS == ("言語化", "見える化", "可視化", "メタ認知", "自己肯定感")
    assert ndl.STAGE2_TERMS == ("語彙力", "伝え方", "話し方", "文章術")
    assert not set(ndl.STAGE3_TERMS) & {t for _, t in ndl.DETAIL_SCOPE if t != "言語化"}
    assert tuple(t for t in ndl.STAGE3_TERMS if t in ndl.TERMS) == SHARED


def test_the_stage3_terms_have_no_exclusion_rule() -> None:
    rows = ndl.hit_rows("books", "構造化", 2022, ndl.parse(KOZOKA_2022).records)

    assert [(r["in_title"], r["counted"]) for r in rows] == [(True, True)]


def test_fetch_takes_only_the_new_stage3_terms_when_the_earlier_raw_is_there() -> None:
    ctx, fetcher = make_ctx(stage3_responses(OVERRIDES))
    put_earlier_raw(ctx)
    before = len(ctx.raw.records())

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    want = [ndl.url("books", t, y) for y in ndl.YEARS for t in NEW]
    assert sorted(fetcher.requested) == sorted(want) and len(want) == 260
    assert fetched.skipped == () and len(fetched.written) == 260
    assert f"{THEME}/{ndl.SOURCE}/books_kaizodo_2022.xml" in fetched.written
    new = ctx.raw.records()[before:]
    assert all(r.name.startswith("books_") and r.license == ndl.LICENSE for r in new)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 260 and again.written == ()


def test_fetch_splits_a_stage3_year_over_the_limit_into_months() -> None:
    months = {
        ndl.url("books", "意思決定", 2010, m): response(
            50 if m == 1 else 41,
            *(record(f"R1-I{m}-{i}", "意思決定論") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R1-I0", "意思決定論"))
    ctx, fetcher = make_ctx(stage3_responses({ndl.url("books", "意思決定", 2010): over, **months}))
    put_earlier_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert len(fetcher.requested) == 260 + 12
    assert f"{THEME}/{ndl.SOURCE}/books_ishikettei_2010_m12.xml" in fetched.written
    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_STAGE3_QUERIES_TABLE)
        if (r["term"], r["year"]) == ("意思決定", 2010)
    ]
    assert [(r["corpus"], r["api_hits"], r["counted"]) for r in q] == [("books", 501, 501)]


def test_stage_writes_the_stage3_tables_with_the_columns_of_the_stage2_tables() -> None:
    ctx = staged_ctx()

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    assert set(staged.written) == {
        *EARLIER_TABLES,
        NDL_STAGE3_HITS_TABLE,
        NDL_STAGE3_QUERIES_TABLE,
        NDL_STAGE4_QUERIES_TABLE,
        NDL_STAGE5_QUERIES_TABLE,
        NDL_STAGE6_QUERIES_TABLE,
    }
    hits2, hits3 = (
        ctx.tables.read_table(t) for t in (NDL_STAGE2_HITS_TABLE, NDL_STAGE3_HITS_TABLE)
    )
    q2, q3 = (
        ctx.tables.read_table(t) for t in (NDL_STAGE2_QUERIES_TABLE, NDL_STAGE3_QUERIES_TABLE)
    )
    assert {tuple(r) for r in hits3} == {tuple(r) for r in hits2}
    assert {tuple(r) for r in q3} == {tuple(r) for r in q2}
    assert len(q3) == 12 * 26
    assert list(dict.fromkeys(r["term"] for r in q3)) == list(ndl.STAGE3_TERMS)
    assert {(r["corpus"], r["source"]) for r in q3} == {("books", "ndl_search")}
    got = [(r["term"], r["bib_id"], r["in_title"], r["counted"], r["ndc2"]) for r in hits3]
    assert got == [
        ("解像度", "R1-I20", True, True, "33"),
        ("解像度", "R1-I21", True, True, "54"),
        ("解像度", "R1-I22", False, False, None),
        ("メタ認知", "R1-I8", True, True, "14"),
        ("構造化", "R1-I23", True, True, None),
    ]
    kaizodo = [r for r in q3 if (r["term"], r["year"]) == ("解像度", 2022)]
    assert [(r["api_hits"], r["in_title"], r["counted"]) for r in kaizodo] == [(3, 2, 2)]
    # 第 1 段と同じ raw を読む 2 語は、第 1 段の表と同じ値になる。
    q1 = {
        (r["term"], r["year"]): r
        for r in ctx.tables.read_table(NDL_QUERIES_TABLE)
        if r["corpus"] == "books"
    }
    assert all(q1[(r["term"], r["year"])] == r for r in q3 if r["term"] in SHARED)


def test_stage3_leaves_every_earlier_table_unchanged_and_stays_out_of_record_details() -> None:
    without = without_stage3()
    ctx = staged_ctx()

    PIPELINE.run(Stage.STAGE, ctx)

    for table in EARLIER_TABLES:
        assert ctx.tables.read_table(table) == without.tables.read_table(table)
    details = ctx.tables.read_table(NDL_DETAILS_TABLE)
    assert {r["term"] for r in details} == {"言語化", "語彙力"}
    assert not {r["bib_id"] for r in details} & {"R1-I8", "R1-I20", "R1-I21", "R1-I22", "R1-I23"}


def test_without_the_stage3_raw_the_new_terms_are_skipped_and_the_rest_is_staged() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert set(staged.written) >= set(EARLIER_TABLES)
    assert len(staged.skipped) == 260
    assert all("raw missing (run fetch)" in s for s in staged.skipped)
    assert "books_kaizodo_2000.xml: raw missing (run fetch)" in staged.skipped
    # 第 1 段の raw を共有する 2 語だけが第 3 段の表に入る。
    q3 = ctx.tables.read_table(NDL_STAGE3_QUERIES_TABLE)
    assert {r["term"] for r in q3} == set(SHARED) and len(q3) == 52
    assert {r["bib_id"] for r in ctx.tables.read_table(NDL_STAGE3_HITS_TABLE)} == {"R1-I8"}


def test_a_missing_shared_raw_is_reported_once() -> None:
    ctx, _ = make_ctx(stage3_responses())
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)
    broken = response(2, record("R1-I9", "メタ認知の本"))
    put_raw(ctx, "books", "メタ認知", 2001, broken)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_metaninchi_2001.xml: got 1 of 2 records",)
    q3 = ctx.tables.read_table(NDL_STAGE3_QUERIES_TABLE)
    assert not [r for r in q3 if (r["term"], r["year"]) == ("メタ認知", 2001)]


def test_a_stage3_year_that_fails_the_check_is_left_out_of_the_stage3_tables() -> None:
    truncated = response(3, record("R1-I30", "傾聴の本"))
    ctx, _ = make_ctx(stage3_responses({**OVERRIDES, ndl.url("books", "傾聴", 2020): truncated}))
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_keicho_2020.xml: got 1 of 3 records",)
    for table in (NDL_STAGE3_HITS_TABLE, NDL_STAGE3_QUERIES_TABLE):
        rows = ctx.tables.read_table(table)
        assert not [r for r in rows if (r["term"], r["year"]) == ("傾聴", 2020)]
    assert len(ctx.tables.read_table(NDL_STAGE3_QUERIES_TABLE)) == 12 * 26 - 1


def test_mart_adds_the_new_stage3_terms_and_keeps_every_earlier_row() -> None:
    without = without_stage3()
    ctx = staged_ctx()
    PIPELINE.run(Stage.STAGE, ctx)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,) and marted.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    old = [r for r in panel if r["term"] not in NEW]
    new = [r for r in panel if r["term"] in NEW]
    assert old == without.tables.read_table(PANEL_TABLE)
    assert {(r["corpus"], r["month"], r["source"], r["iso3"]) for r in new} == {
        ("books", 0, "ndl_search", "JPN")
    }
    whole = [r for r in new if r["segment"] == "all"]
    assert len(whole) == 260 * 2 and {r["metric"] for r in whole} == {"api_hits", "hits"}
    got = {
        (r["segment"], r["metric"]): r["value"]
        for r in new
        if (r["term"], r["year"]) == ("解像度", 2022)
    }
    assert got == {
        ("all", "api_hits"): 3,
        ("all", "hits"): 2,
        ("ndc:33", "hits"): 1,
        ("ndc:54", "hits"): 1,
    }
    ndc = [(r["term"], r["year"], r["segment"], r["value"]) for r in new if r["segment"] != "all"]
    assert sorted(ndc) == [
        ("構造化", 2022, "ndc:none", 1),
        ("解像度", 2022, "ndc:33", 1),
        ("解像度", 2022, "ndc:54", 1),
    ]
    assert len([r for r in panel if r["metric"] == "total"]) == 52  # 分母は取り直さない


def test_mart_with_only_the_shared_terms_staged_is_the_earlier_panel() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    assert NDL_STAGE3_QUERIES_TABLE in ctx.tables.list_tables()
    tables = ctx.tables
    before = InMemoryTableStore()
    for name in tables.list_tables():
        if name not in (NDL_STAGE3_HITS_TABLE, NDL_STAGE3_QUERIES_TABLE):
            before.write_table(name, tables.read_table(name))
    earlier = Context(
        fetcher=FakeFetcher({}),
        raw=InMemoryRawStore(),
        tables=before,
        sources=frozenset({ndl.SOURCE}),
    )
    PIPELINE.run(Stage.MART, earlier)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,)
    assert ctx.tables.read_table(PANEL_TABLE) == before.read_table(PANEL_TABLE)
