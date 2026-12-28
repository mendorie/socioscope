"""第 6 段（design「第 6 段: 社会的な要因の候補の整理」）。

図書の 16 語（表記のゆれごとに検索する、26 の表記）。側の区別も除外の規則も無い。「心理的安全性」は
第 3 段の語でもあり、同じ raw を読む。合成データだけを使う。"""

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
    NDL_STAGE5_QUERIES_TABLE,
    NDL_STAGE6_HITS_TABLE,
    NDL_STAGE6_QUERIES_TABLE,
    NDL_TOTALS_TABLE,
    PANEL_TABLE,
    THEME,
)
from theme_gengoka_trend.testing import record, response
from theme_gengoka_trend.wiring import PIPELINE

# 合成データでは第 5 段の書誌が 0 件なので、第 5 段の書誌の表は作られない。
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
    NDL_STAGE5_QUERIES_TABLE,
)
SHARED = "心理的安全性"  # 第 3 段の raw を読む語
NEW_SEARCHES = tuple(s for s in ndl.STAGE6_SEARCHES if s[2] != SHARED)
N_NEW = len(NEW_SEARCHES) * len(ndl.YEARS)
REFERENCE = "1 on 1"  # 語「1on1」から外した参考の語（空白ありの表記だけ）
NEW_TERMS = (*(t for t in ndl.STAGE6_TERMS if t != SHARED), REFERENCE)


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


J = record("R3-J", "心理的安全性のつくりかた", issued="2021", subjects=("ndc10/336",))


def put_earlier_raw(ctx: Context, *, leave_out: str | None = None) -> None:
    """第 1 段〜第 5 段の raw が全部ある状態（*leave_out* の表記だけ無い）。"""
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    for year in ndl.YEARS:
        for term in (*ndl.STAGE2_TERMS, *ndl.STAGE3_TERMS):
            if term not in ndl.TERMS and (term, year) != (SHARED, 2021):
                put_raw(ctx, "books", term, year, response(0))
        for corpus, _, variant in (*ndl.STAGE4_SEARCHES, *ndl.STAGE5_SEARCHES):
            if variant not in ndl.STAGE2_TERMS and variant != leave_out:
                put_raw(ctx, corpus, variant, year, response(0))
    put_raw(
        ctx,
        "books",
        "言語化",
        2024,
        response(1, record("R1-I1", "言語化の技術", issued="2024", subjects=("ndc10/336",))),
    )
    put_raw(ctx, "books", SHARED, 2021, response(1, J))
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
        "わからない",
        2020,
        response(1, record("R4-A", "わからない世界", issued="2020", subjects=("ndc10/104",))),
    )


def stage6_responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    out = {ndl.url(c, v, y): response(0) for c, _, v in NEW_SEARCHES for y in ndl.YEARS}
    out.update(overrides or {})
    return out


A = record("R6-A", "1on1の技術", issued="2020", subjects=("ndc10/336",))
B = record("R6-B", "１ｏｎ１と1 on 1", issued="2020", subjects=("ndc10/366",))
C = record("R6-C", "ワンオンワン入門", issued="2020", subjects=())
D = record("R6-D", "ＳＮＳの教科書", issued="2015", subjects=("ndc10/007",))
E = record("R6-E", "Sns疲れ", issued="2015", subjects=("ndc10/361",))
F = record("R6-F", "全集", issued="2015", part_titles=("SNS",), subjects=("ndc10/918",))
G = record("R6-G", "ソーシャルメディアとSNS", issued="2015", subjects=("ndc10/007",))
H = record("R6-H", "生成ＡＩ時代の推し", issued="2023", subjects=("ndc10/007",))
K = record("R6-K", "chatGPT活用", issued="2023", subjects=("ndc10/007",))
OVERRIDES = {
    ndl.url("books", "1on1", 2020): response(2, A, B),
    ndl.url("books", "1 on 1", 2020): response(1, B),
    ndl.url("books", "ワンオンワン", 2020): response(1, C),
    ndl.url("books", "SNS", 2015): response(4, D, E, F, G),
    ndl.url("books", "ソーシャルメディア", 2015): response(1, G),
    ndl.url("books", "生成AI", 2023): response(1, H),
    ndl.url("books", "ChatGPT", 2023): response(1, K),
    ndl.url("books", "推し", 2023): response(1, H),
}
STAGE6_BIBS = {f"R6-{c}" for c in "ABCDEFGHK"}


def staged_ctx(overrides: dict[str, bytes] | None = None) -> Context:
    ctx, _ = make_ctx(stage6_responses(OVERRIDES if overrides is None else overrides))
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)
    return ctx


def test_the_stage6_terms_and_variants_are_the_ones_in_the_design() -> None:
    assert ndl.STAGE6_TERMS == (
        "1on1",
        "フィードバック",
        "テレワーク",
        "心理的安全性",
        "推し",
        "SNS",
        "発信力",
        "感想",
        "コミュニケーション能力",
        "自己分析",
        "説明力",
        "伝わらない",
        "自己責任",
        "能力主義",
        "生成AI",
        "プロンプト",
    )
    # 「1 on 1」（空白あり）は語「1on1」に入れず、別の参考の語として持つ（設計書の事後追加）。
    assert ndl.STAGE6_REFERENCE_TERMS == (REFERENCE,)
    assert REFERENCE not in ndl.STAGE6_TERMS and len(ndl.STAGE6_TERMS) == 16
    assert tuple(ndl.STAGE6_VARIANTS) == (*ndl.STAGE6_TERMS, REFERENCE)
    assert ndl.STAGE6_VARIANTS[REFERENCE] == (REFERENCE,)
    assert {t: v for t, v in ndl.STAGE6_VARIANTS.items() if v != (t,)} == {
        "1on1": ("1on1", "ワンオンワン"),
        "テレワーク": ("テレワーク", "リモートワーク", "在宅勤務"),
        "SNS": ("SNS", "ソーシャルメディア"),
        "発信力": ("発信力", "発信術"),
        "コミュニケーション能力": ("コミュニケーション能力", "コミュニケーション力", "コミュ力"),
        "能力主義": ("能力主義", "メリトクラシー"),
        "生成AI": ("生成AI", "ChatGPT"),
    }


def test_the_stage6_searches_are_every_variant_for_books_only() -> None:
    terms = (*ndl.STAGE6_TERMS, REFERENCE)
    assert tuple(("books", t) for t in terms) == ndl.STAGE6_SCOPE and len(terms) == 17
    assert (
        tuple(("books", t, v) for t in terms for v in ndl.STAGE6_VARIANTS[t]) == ndl.STAGE6_SEARCHES
    )
    assert ndl.STAGE6_SEARCHES[-1] == ("books", REFERENCE, REFERENCE)
    assert len(ndl.STAGE6_SEARCHES) == len(set(ndl.STAGE6_SEARCHES)) == 26
    assert len(ndl.STAGE6_SEARCHES) * len(ndl.YEARS) == 676 and N_NEW == 650


def test_fetch_takes_only_the_new_stage6_searches_when_the_earlier_raw_is_there() -> None:
    ctx, fetcher = make_ctx(stage6_responses(OVERRIDES))
    put_earlier_raw(ctx)
    before = len(ctx.raw.records())

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    # 「心理的安全性」は第 3 段の raw があるので取り直さない。
    want = [ndl.url("books", v, y) for _, _, v in NEW_SEARCHES for y in ndl.YEARS]
    assert sorted(fetcher.requested) == sorted(want) and len(want) == 650
    assert fetched.skipped == () and len(fetched.written) == 650
    assert f"{THEME}/{ndl.SOURCE}/books_one_on_one_space_2020.xml" in fetched.written
    assert f"{THEME}/{ndl.SOURCE}/books_prompt_2025.xml" in fetched.written
    new = ctx.raw.records()[before:]
    assert len(new) == 650
    assert all(r.license == ndl.LICENSE and r.theme == THEME for r in new)
    assert all(r.name.startswith("books_") for r in new)

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 650 and again.written == ()


def test_fetch_finishes_one_search_before_the_next_so_a_stopped_run_leaves_whole_terms() -> None:
    ctx, fetcher = make_ctx(stage6_responses())
    put_earlier_raw(ctx)

    PIPELINE.run(Stage.FETCH, ctx)

    n = len(ndl.YEARS)
    assert fetcher.requested[:n] == [ndl.url("books", "1on1", y) for y in ndl.YEARS]
    assert fetcher.requested[n : 2 * n] == [ndl.url("books", "ワンオンワン", y) for y in ndl.YEARS]
    assert fetcher.requested[-n:] == [ndl.url("books", "1 on 1", y) for y in ndl.YEARS]


def test_fetch_takes_the_stage5_searches_before_the_stage6_searches() -> None:
    ctx, fetcher = make_ctx(
        {**stage6_responses(), **{ndl.url("books", "沈黙", y): response(0) for y in ndl.YEARS}}
    )
    put_earlier_raw(ctx, leave_out="沈黙")

    PIPELINE.run(Stage.FETCH, ctx)

    n = len(ndl.YEARS)
    assert fetcher.requested[:n] == [ndl.url("books", "沈黙", y) for y in ndl.YEARS]
    assert len(fetcher.requested) == n + 650


def test_fetch_splits_a_stage6_year_over_the_limit_into_months() -> None:
    months = {
        ndl.url("books", "推し", 2022, m): response(
            50 if m == 1 else 41,
            *(record(f"R6-Z{m}-{i}", "推しの人") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R6-Z0", "推しの人"))
    ctx, fetcher = make_ctx(stage6_responses({ndl.url("books", "推し", 2022): over, **months}))
    put_earlier_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert len(fetcher.requested) == 650 + 12
    assert f"{THEME}/{ndl.SOURCE}/books_oshi_2022_m12.xml" in fetched.written
    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE)
        if (r["term"], r["year"]) == ("推し", 2022)
    ]
    assert [(r["corpus"], r["variant"], r["api_hits"], r["counted"]) for r in q] == [
        ("books", "推し", 501, 501)
    ]


def test_stage_writes_the_stage6_tables_one_row_per_variant() -> None:
    ctx = staged_ctx()

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    assert set(staged.written) == {*EARLIER_TABLES, NDL_STAGE6_HITS_TABLE, NDL_STAGE6_QUERIES_TABLE}
    hits1, hits6 = (ctx.tables.read_table(t) for t in (NDL_HITS_TABLE, NDL_STAGE6_HITS_TABLE))
    q1, q6 = (ctx.tables.read_table(t) for t in (NDL_QUERIES_TABLE, NDL_STAGE6_QUERIES_TABLE))
    # 列は第 1 段の表 ＋ 表記（variant）。側（term_group）・著者などの列は無い。
    assert {tuple(r) for r in hits6} == {("corpus", "term", "variant", *tuple(hits1[0])[2:])}
    assert {tuple(r) for r in q6} == {("corpus", "term", "variant", *tuple(q1[0])[2:])}
    assert len(q6) == 26 * 26
    assert [(r["corpus"], r["term"], r["variant"]) for r in q6 if r["year"] == 2000] == list(
        ndl.STAGE6_SEARCHES
    )
    assert {r["source"] for r in (*q6, *hits6)} == {"ndl_search"}
    got = [
        (r["term"], r["variant"], r["year"], r["bib_id"], r["in_title"], r["counted"], r["ndc2"])
        for r in hits6
    ]
    assert got == [
        # 全角の「１ｏｎ１」は表記「1on1」で数える（英数字の表記は全角半角・大文字小文字を
        # 区別しない）。
        ("1on1", "1on1", 2020, "R6-A", True, True, "33"),
        ("1on1", "1on1", 2020, "R6-B", True, True, "36"),
        ("1on1", "ワンオンワン", 2020, "R6-C", True, True, None),
        ("心理的安全性", "心理的安全性", 2021, "R3-J", True, True, "33"),
        ("推し", "推し", 2023, "R6-H", True, True, "00"),
        ("SNS", "SNS", 2015, "R6-D", True, True, "00"),
        ("SNS", "SNS", 2015, "R6-E", True, True, "36"),
        ("SNS", "SNS", 2015, "R6-F", False, False, "91"),
        ("SNS", "SNS", 2015, "R6-G", True, True, "00"),
        ("SNS", "ソーシャルメディア", 2015, "R6-G", True, True, "00"),
        ("生成AI", "生成AI", 2023, "R6-H", True, True, "00"),
        ("生成AI", "ChatGPT", 2023, "R6-K", True, True, "00"),
        # 空白ありの表記は別の語。語「1on1」の行にはならない。
        ("1 on 1", "1 on 1", 2020, "R6-B", True, True, "36"),
    ]
    assert [r["title"] for r in hits6 if r["bib_id"] == "R6-D"] == ["ＳＮＳの教科書"]
    assert {r["corpus"] for r in hits6} == {"books"}
    by_variant = {
        r["variant"]: (r["api_hits"], r["in_title"], r["counted"]) for r in q6 if r["api_hits"]
    }
    assert by_variant == {
        "1on1": (2, 2, 2),
        "1 on 1": (1, 1, 1),
        "ワンオンワン": (1, 1, 1),
        "心理的安全性": (1, 1, 1),
        "推し": (1, 1, 1),
        "SNS": (4, 3, 3),
        "ソーシャルメディア": (1, 1, 1),
        "生成AI": (1, 1, 1),
        "ChatGPT": (1, 1, 1),
    }


def test_the_shared_term_rows_are_the_stage3_rows() -> None:
    ctx = staged_ctx()

    PIPELINE.run(Stage.STAGE, ctx)

    def shared(table: str) -> list[dict[str, object]]:
        return [
            {k: v for k, v in r.items() if k != "variant"}
            for r in ctx.tables.read_table(table)
            if r["term"] == SHARED
        ]

    assert shared(NDL_STAGE6_HITS_TABLE) == shared(NDL_STAGE3_HITS_TABLE)
    assert shared(NDL_STAGE6_QUERIES_TABLE) == shared(NDL_STAGE3_QUERIES_TABLE)
    assert len(shared(NDL_STAGE6_QUERIES_TABLE)) == 26


def without_stage6_raw() -> tuple[Context, tuple[str, ...]]:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)
    PIPELINE.run(Stage.MART, ctx)
    return ctx, staged.skipped


def test_stage6_leaves_every_earlier_table_unchanged_and_stays_out_of_record_details() -> None:
    without, _ = without_stage6_raw()
    ctx = staged_ctx()

    PIPELINE.run(Stage.STAGE, ctx)

    for table in EARLIER_TABLES:
        assert ctx.tables.read_table(table) == without.tables.read_table(table)
        assert not {r.get("bib_id") for r in ctx.tables.read_table(table)} & STAGE6_BIBS


def test_without_the_stage6_raw_only_the_shared_term_is_in_the_stage6_tables() -> None:
    ctx, skipped = without_stage6_raw()

    assert len(skipped) == 650
    assert all("raw missing (run fetch)" in s for s in skipped)
    assert "books_one_on_one_tsume_2000.xml: raw missing (run fetch)" in skipped
    assert "books_prompt_2025.xml: raw missing (run fetch)" in skipped
    q6 = ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE)
    assert {r["term"] for r in q6} == {SHARED} and len(q6) == 26
    assert [r["bib_id"] for r in ctx.tables.read_table(NDL_STAGE6_HITS_TABLE)] == ["R3-J"]


def test_a_term_year_with_one_failing_variant_is_left_out_whole() -> None:
    truncated = response(3, record("R6-X", "ワンオンワンの本"))
    ctx = staged_ctx({**OVERRIDES, ndl.url("books", "ワンオンワン", 2020): truncated})

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_one_on_one_kana_2020.xml: got 1 of 3 records",)
    for table in (NDL_STAGE6_HITS_TABLE, NDL_STAGE6_QUERIES_TABLE):
        rows = ctx.tables.read_table(table)
        assert not [r for r in rows if (r["term"], r["year"]) == ("1on1", 2020)]
        assert [r for r in rows if (r["term"], r["year"]) == ("SNS", 2015)]
        assert [r for r in rows if (r["term"], r["year"]) == (REFERENCE, 2020)]
    q6 = ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE)
    assert len(q6) == 26 * 26 - 2
    assert len([r for r in q6 if r["term"] == "1on1" and r["year"] == 2021]) == 2


def test_a_failing_year_of_the_spaced_variant_does_not_take_the_term_1on1_with_it() -> None:
    # 実データでは「1 on 1」の検索が 1 か月 500 件を超える年がある。その年も語「1on1」は残る。
    over = response(501, record("R6-Z0", "何か"))
    months = {
        ndl.url("books", REFERENCE, 2020, m): response(600 if m == 1 else 0) for m in range(1, 13)
    }
    ctx = staged_ctx({**OVERRIDES, ndl.url("books", REFERENCE, 2020): over, **months})

    staged = PIPELINE.run(Stage.STAGE, ctx)
    PIPELINE.run(Stage.MART, ctx)

    assert staged.skipped == (
        "ndl books_one_on_one_space_2020.xml m01: 600 records exceed the 500 limit",
    )
    q6 = ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE)
    assert len(q6) == 26 * 26 - 1
    assert [r["variant"] for r in q6 if (r["term"], r["year"]) == ("1on1", 2020)] == [
        "1on1",
        "ワンオンワン",
    ]
    assert not [r for r in q6 if (r["term"], r["year"]) == (REFERENCE, 2020)]
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert not [r for r in panel if (r["term"], r["year"]) == (REFERENCE, 2020)]
    assert len([r for r in panel if (r["term"], r["year"]) == (REFERENCE, 2021)]) == 2
    assert {
        (r["segment"], r["metric"]): r["value"]
        for r in panel
        if (r["term"], r["year"]) == ("1on1", 2020)
    }[("all", "hits")] == 3


def test_a_term_year_with_one_missing_variant_is_left_out_whole() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    for _, _, variant in NEW_SEARCHES:
        for year in ndl.YEARS:
            if (variant, year) != ("ソーシャルメディア", 2015):
                put_raw(
                    ctx,
                    "books",
                    variant,
                    year,
                    OVERRIDES.get(ndl.url("books", variant, year)) or response(0),
                )

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("books_social_media_2015.xml: raw missing (run fetch)",)
    q6 = ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE)
    assert not [r for r in q6 if (r["term"], r["year"]) == ("SNS", 2015)]
    assert "R6-D" not in {r["bib_id"] for r in ctx.tables.read_table(NDL_STAGE6_HITS_TABLE)}
    PIPELINE.run(Stage.MART, ctx)
    panel = ctx.tables.read_table(PANEL_TABLE)
    assert not [r for r in panel if (r["term"], r["year"]) == ("SNS", 2015)]
    assert len([r for r in panel if (r["term"], r["year"]) == ("SNS", 2016)]) == 2


def test_mart_adds_the_stage6_terms_counting_a_record_once_and_keeps_every_earlier_row() -> None:
    without, _ = without_stage6_raw()
    ctx = staged_ctx()
    PIPELINE.run(Stage.STAGE, ctx)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,) and marted.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    old = [r for r in panel if r["term"] not in NEW_TERMS]
    new = [r for r in panel if r["term"] in NEW_TERMS]
    # 「心理的安全性」は第 3 段の行が既にあるので、何も足さない（行は第 3 段のまま）。
    assert old == without.tables.read_table(PANEL_TABLE)
    assert {(r["month"], r["source"], r["iso3"], r["corpus"]) for r in new} == {
        (0, "ndl_search", "JPN", "books")
    }
    assert {r["term"] for r in new} == set(NEW_TERMS) and len(NEW_TERMS) == 16
    whole = [r for r in new if r["segment"] == "all"]
    assert len(whole) == 16 * 26 * 2 and {r["metric"] for r in whole} == {"api_hits", "hits"}
    assert {r["metric"] for r in new if r["segment"] != "all"} == {"hits"}

    def values(term: str, year: int) -> dict[tuple[object, object], object]:
        return {
            (r["segment"], r["metric"]): r["value"]
            for r in panel
            if (r["term"], r["year"]) == (term, year)
        }

    # 空白ありの表記に当たった書誌は参考の語「1 on 1」で数える（語「1on1」には足さない）。
    assert values(REFERENCE, 2020) == {
        ("all", "api_hits"): 1,
        ("all", "hits"): 1,
        ("ndc:36", "hits"): 1,
    }
    # 2 つの表記に当たった書誌（R6-G）は語の単位で 1 回だけ数える。
    assert values("1on1", 2020) == {
        ("all", "api_hits"): 3,
        ("all", "hits"): 3,
        ("ndc:33", "hits"): 1,
        ("ndc:36", "hits"): 1,
        ("ndc:none", "hits"): 1,
    }
    assert values("SNS", 2015) == {
        ("all", "api_hits"): 4,
        ("all", "hits"): 3,
        ("ndc:00", "hits"): 2,
        ("ndc:36", "hits"): 1,
    }
    # 別の語に当たった同じ書誌（R6-H）は、それぞれの語で数える。
    assert values("生成AI", 2023) == {
        ("all", "api_hits"): 2,
        ("all", "hits"): 2,
        ("ndc:00", "hits"): 2,
    }
    assert values("推し", 2023) == {
        ("all", "api_hits"): 1,
        ("all", "hits"): 1,
        ("ndc:00", "hits"): 1,
    }
    assert values(SHARED, 2021) == {
        ("all", "api_hits"): 1,
        ("all", "hits"): 1,
        ("ndc:33", "hits"): 1,
    }
    assert values("プロンプト", 2020) == {("all", "api_hits"): 0, ("all", "hits"): 0}
    assert len([r for r in panel if r["metric"] == "total"]) == 52  # 分母は取り直さない


def test_stage_and_mart_are_deterministic() -> None:
    first, second = staged_ctx(), staged_ctx()
    for ctx in (first, second):
        PIPELINE.run(Stage.STAGE, ctx)
        PIPELINE.run(Stage.MART, ctx)

    for table in (NDL_STAGE6_HITS_TABLE, NDL_STAGE6_QUERIES_TABLE, PANEL_TABLE):
        assert first.tables.read_table(table) == second.tables.read_table(table)
