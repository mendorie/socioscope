"""第 4 段（design「第 4 段: 『速く・短く・分かりやすく』の語と、それに対抗する語の探索」）。

図書の 18 語（表記のゆれごとに検索する）と、3 語の雑誌記事。合成データだけを使う。"""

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
)
# 「伝え方」は第 2 段の語でもある（図書の raw は第 2 段と同じファイル）。
SHARED = ("伝え方",)
NEW_TERMS = tuple(t for t in ndl.STAGE4_TERMS if t not in SHARED)
# 第 4 段で初めて取る検索（資料群, 語, 表記）。
NEW_SEARCHES = tuple(s for s in ndl.STAGE4_SEARCHES if not (s[0] == "books" and s[2] in SHARED))
N_NEW = len(NEW_SEARCHES) * len(ndl.YEARS)
HIT_COLUMNS_ADDED = ("term_group", "variant")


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


TSUTAEKATA_2013 = response(
    2,
    record("R1-I5", "伝え方が九割", issued="2013", subjects=("ndc10/361",)),
    record("R1-I6", "論集", issued="2013", part_titles=("伝え方",), subjects=()),
)


def put_earlier_raw(ctx: Context) -> None:
    """第 1 段〜第 3 段の raw が全部ある状態。"""
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            put_raw(ctx, corpus, None, year, response(1000, record("R0-I0", "何か")))
            for term in ndl.TERMS:
                put_raw(ctx, corpus, term, year, response(0))
    for year in ndl.YEARS:
        for term in (*ndl.STAGE2_TERMS, *ndl.STAGE3_TERMS):
            if term not in ndl.TERMS:
                put_raw(ctx, "books", term, year, response(0))
        # 第 5 段の検索も 0 件で置く（第 4 段の取得・stage だけを見るため）。
        for corpus, _, variant in (
            *ndl.STAGE5_SEARCHES,
            *(s for s in ndl.STAGE6_SEARCHES if s[2] not in ndl.STAGE3_TERMS),
        ):
            put_raw(ctx, corpus, variant, year, response(0))
    put_raw(
        ctx,
        "books",
        "言語化",
        2024,
        response(1, record("R1-I1", "言語化の技術", issued="2024", subjects=("ndc10/336",))),
    )
    put_raw(ctx, "books", "伝え方", 2013, TSUTAEKATA_2013)
    put_raw(
        ctx,
        "books",
        "解像度",
        2022,
        response(1, record("R1-I20", "解像度を上げる", issued="2022", subjects=("ndc10/336",))),
    )


def stage4_responses(overrides: dict[str, bytes] | None = None) -> dict[str, bytes]:
    out = {ndl.url(c, v, y): response(0) for c, _, v in NEW_SEARCHES for y in ndl.YEARS}
    out.update(overrides or {})
    return out


A = record("R4-A", "わかりやすい統計", issued="2020", subjects=("ndc10/417",))
B = record("R4-B", "わかりやすい、分かりやすい文章", issued="2020", subjects=("ndc10/816",))
C = record("R4-C", "わかりやすさの罪", issued="2020", subjects=("ndc10/361",))
D = record("R4-D", "分かりやすい法律", issued="2020", subjects=())
E = record("R4-E", "1分で話せ", issued="2020", subjects=("ndc10/336",))
F = record("R4-F", "11分でわかる", issued="2020", subjects=("ndc10/336",))
G = record("R4-G", "二十一分で読む", issued="2020", subjects=("ndc10/019",))
H = record("R4-H", "タイパ（タイムパフォーマンス）考", issued="2023", subjects=())
OVERRIDES = {
    ndl.url("books", "わかりやすい", 2020): response(3, A, B, C),
    ndl.url("books", "分かりやすい", 2020): response(2, B, D),
    ndl.url("books", "わかりやすさ", 2020): response(1, C),
    ndl.url("books", "1分で", 2020): response(2, E, F),
    ndl.url("books", "一分で", 2020): response(1, G),
    ndl.url("articles", "タイパ", 2023): response(1, H),
    ndl.url("articles", "タイムパフォーマンス", 2023): response(1, H),
}
STAGE4_BIBS = {f"R4-{c}" for c in "ABCDEFGH"}


def staged_ctx(overrides: dict[str, bytes] | None = None) -> Context:
    ctx, _ = make_ctx(stage4_responses(OVERRIDES if overrides is None else overrides))
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.FETCH, ctx)
    return ctx


def without_stage4() -> Context:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    PIPELINE.run(Stage.MART, ctx)
    return ctx


def test_the_stage4_terms_groups_and_variants_are_the_ones_in_the_design() -> None:
    assert ndl.STAGE4_GROUPS == {
        "tsutaeru": ("わかりやすい", "1分で", "3分で", "図解", "超入門", "要約", "時短", "伝え方"),
        "taikou": (
            "ネガティブ・ケイパビリティ",
            "わからない",
            "モヤモヤ",
            "言葉にできない",
            "答えのない",
            "問い",
            "余白",
        ),
        "mitei": ("タイパ", "ファスト教養", "わかりやすさ"),
    }
    assert len(ndl.STAGE4_TERMS) == 18
    assert tuple(t for g in ndl.STAGE4_GROUPS.values() for t in g) == ndl.STAGE4_TERMS
    assert ndl.STAGE4_GROUP_OF["伝え方"] == "tsutaeru"
    assert ndl.STAGE4_GROUP_OF["問い"] == "taikou"
    assert ndl.STAGE4_GROUP_OF["ファスト教養"] == "mitei"
    multi = {t: v for t, v in ndl.STAGE4_VARIANTS.items() if v != (t,)}
    assert multi == {
        "わかりやすい": ("わかりやすい", "分かりやすい", "分りやすい", "解りやすい"),
        "1分で": ("1分で", "１分で", "一分で"),
        "3分で": ("3分で", "３分で", "三分で"),
        "ネガティブ・ケイパビリティ": ("ネガティブ・ケイパビリティ", "ネガティブケイパビリティ"),
        "わからない": ("わからない", "分からない", "解らない"),
        "モヤモヤ": ("モヤモヤ", "もやもや"),
        "タイパ": ("タイパ", "タイムパフォーマンス"),
        "わかりやすさ": ("わかりやすさ", "分かりやすさ", "分りやすさ", "解りやすさ"),
    }
    assert tuple(ndl.STAGE4_VARIANTS) == ndl.STAGE4_TERMS
    assert ndl.STAGE4_ARTICLE_TERMS == ("ネガティブ・ケイパビリティ", "ファスト教養", "タイパ")
    assert {"1分で", "１分で", "一分で", "3分で", "３分で", "三分で"} == ndl.STAGE4_NO_DIGIT_BEFORE


def test_the_stage4_searches_are_every_variant_for_books_and_three_terms_for_articles() -> None:
    books = [s for s in ndl.STAGE4_SEARCHES if s[0] == "books"]
    articles = [s for s in ndl.STAGE4_SEARCHES if s[0] == "articles"]

    assert len(ndl.STAGE4_SEARCHES) == len(set(ndl.STAGE4_SEARCHES)) == 33 + 5
    assert sorted((t, v) for _, t, v in books) == sorted(
        (t, v) for t in ndl.STAGE4_TERMS for v in ndl.STAGE4_VARIANTS[t]
    )
    assert ndl.STAGE4_SEARCHES[-1] == ("books", "図解", "図解")
    assert [(t, v) for _, t, v in articles] == [
        ("ネガティブ・ケイパビリティ", "ネガティブ・ケイパビリティ"),
        ("ネガティブ・ケイパビリティ", "ネガティブケイパビリティ"),
        ("ファスト教養", "ファスト教養"),
        ("タイパ", "タイパ"),
        ("タイパ", "タイムパフォーマンス"),
    ]
    assert len(NEW_SEARCHES) == 37 and N_NEW == 962


def test_every_stage4_variant_has_its_own_raw_key_and_the_earlier_constants_stay() -> None:
    variants = [v for vs in ndl.STAGE4_VARIANTS.values() for v in vs]
    assert set(ndl.STAGE4_TERM_KEYS) == set(variants) and len(variants) == 33
    names = [ndl.raw_name("books", v, 2020) for v in variants]
    assert len(set(names)) == 33 and all(n.isascii() for n in names)
    assert ndl.raw_name("books", "わかりやすい", 2020) == "books_wakariyasui_hira_2020.xml"
    assert ndl.raw_name("books", "分かりやすい", 2020, 3) == "books_wakariyasui_bun_2020_m03.xml"
    assert ndl.raw_name("books", "１分で", 2020) == "books_ippun_de_zenkaku_2020.xml"
    assert ndl.raw_name("articles", "タイパ", 2020) == "articles_taipa_2020.xml"
    # 第 2 段と同じ語は同じ鍵 = 同じ raw。ほかは第 1〜3 段のどの鍵とも重ならない。
    assert ndl.raw_name("books", "伝え方", 2020) == "books_tsutaekata_2020.xml"
    earlier = {**ndl.TERM_KEYS, **ndl.STAGE2_TERM_KEYS, **ndl.STAGE3_TERM_KEYS}
    assert {v for v in variants if v in earlier} == set(SHARED)
    new_keys = [k for v, k in ndl.STAGE4_TERM_KEYS.items() if v not in earlier]
    assert not set(new_keys) & {*earlier.values(), "total"}
    assert ndl.TERMS == ("言語化", "見える化", "可視化", "メタ認知", "自己肯定感")
    assert ndl.STAGE2_TERMS == ("語彙力", "伝え方", "話し方", "文章術")
    assert len(ndl.STAGE3_TERMS) == 12
    assert not set(ndl.STAGE4_TERMS) & {t for _, t in ndl.DETAIL_SCOPE if t not in SHARED}


def test_minutes_are_not_counted_when_a_digit_comes_right_before() -> None:
    titles = ("1分で話せ", "11分でわかる", "２1分で", "二十1分で", "31分と1分で")
    records = ndl.parse(response(5, *(record(f"R4-{i}", t) for i, t in enumerate(titles)))).records

    rows = ndl.hit_rows("books", "1分で", 2020, records)

    assert [(r["in_title"], r["counted"]) for r in rows] == [
        (True, True),
        (True, False),
        (True, False),
        (True, False),
        (True, True),
    ]
    kanji = ndl.parse(response(2, record("R4-K1", "一分で"), record("R4-K2", "二十一分で"))).records
    assert [r["counted"] for r in ndl.hit_rows("books", "一分で", 2020, kanji)] == [True, False]
    wide = ndl.parse(
        response(2, record("R4-W1", "たった３分で"), record("R4-W2", "１３分で"))
    ).records
    assert [r["counted"] for r in ndl.hit_rows("books", "３分で", 2020, wide)] == [True, False]


def test_wakariyasui_and_wakariyasusa_do_not_mix() -> None:
    records = ndl.parse(response(3, A, B, C)).records

    yasui = ndl.hit_rows("books", "わかりやすい", 2020, records)
    yasusa = ndl.hit_rows("books", "わかりやすさ", 2020, records)

    assert [(r["bib_id"], r["counted"]) for r in yasui] == [
        ("R4-A", True),
        ("R4-B", True),
        ("R4-C", False),
    ]
    assert [(r["bib_id"], r["counted"]) for r in yasusa] == [
        ("R4-A", False),
        ("R4-B", False),
        ("R4-C", True),
    ]
    for term in ("わかりやすい", "わかりやすさ"):
        other = "わかりやすさ" if term == "わかりやすい" else "わかりやすい"
        for mine, theirs in zip(ndl.STAGE4_VARIANTS[term], ndl.STAGE4_VARIANTS[other], strict=True):
            assert mine not in theirs and theirs not in mine


def test_stage4_term_rows_count_a_record_once_per_term_and_year() -> None:
    def hit(variant: str, bib: str, counted: bool, ndc2: str | None, year: int = 2020) -> dict:
        return {
            "corpus": "books",
            "term": "わかりやすい",
            "variant": variant,
            "year": year,
            "bib_id": bib,
            "ndc2": ndc2,
            "in_title": counted,
            "counted": counted,
        }

    def q(variant: str, year: int) -> dict:
        return {"corpus": "books", "term": "わかりやすい", "variant": variant, "year": year}

    hits = [
        hit("わかりやすい", "b1", True, "41"),
        hit("わかりやすい", "b2", False, "81"),
        hit("分かりやすい", "b2", True, "81"),
        hit("分かりやすい", "b1", True, "41"),
        hit("わかりやすい", "b1", True, "41", 2021),
    ]
    queries = [q(v, y) for y in (2020, 2021, 2022) for v in ("わかりやすい", "分かりやすい")]

    term_queries, term_hits = ndl.stage4_term_rows(queries, hits)

    assert term_queries == [
        {
            "corpus": "books",
            "term": "わかりやすい",
            "year": y,
            "api_hits": a,
            "in_title": c,
            "counted": c,
            "source": "ndl_search",
        }
        for y, a, c in ((2020, 2, 2), (2021, 1, 1), (2022, 0, 0))
    ]
    assert [(r["year"], r["bib_id"], r["counted"], r["ndc2"]) for r in term_hits] == [
        (2020, "b1", True, "41"),
        (2020, "b2", True, "81"),
        (2021, "b1", True, "41"),
    ]


def test_fetch_takes_only_the_new_stage4_searches_when_the_earlier_raw_is_there() -> None:
    ctx, fetcher = make_ctx(stage4_responses(OVERRIDES))
    put_earlier_raw(ctx)
    before = len(ctx.raw.records())

    fetched = PIPELINE.run(Stage.FETCH, ctx)

    want = [ndl.url(c, v, y) for c, _, v in NEW_SEARCHES for y in ndl.YEARS]
    assert sorted(fetcher.requested) == sorted(want) and len(want) == 962
    assert fetched.skipped == () and len(fetched.written) == 962
    assert f"{THEME}/{ndl.SOURCE}/books_wakariyasui_bun_2020.xml" in fetched.written
    assert f"{THEME}/{ndl.SOURCE}/articles_fast_kyoyo_2022.xml" in fetched.written
    new = ctx.raw.records()[before:]
    assert all(r.license == ndl.LICENSE and r.theme == THEME for r in new)
    assert len([r for r in new if r.name.startswith("articles_")]) == 5 * 26

    again = PIPELINE.run(Stage.FETCH, ctx)

    assert len(fetcher.requested) == 962 and again.written == ()


def test_fetch_finishes_one_search_before_the_next_so_a_stopped_run_leaves_whole_terms() -> None:
    ctx, fetcher = make_ctx(stage4_responses())
    put_earlier_raw(ctx)

    PIPELINE.run(Stage.FETCH, ctx)

    first = fetcher.requested[: len(ndl.YEARS)]
    assert first == [ndl.url("books", "わかりやすい", y) for y in ndl.YEARS]


def test_fetch_splits_a_stage4_year_over_the_limit_into_months() -> None:
    months = {
        ndl.url("books", "図解", 2010, m): response(
            50 if m == 1 else 41,
            *(record(f"R4-Z{m}-{i}", "図解の本") for i in range(50 if m == 1 else 41)),
        )
        for m in range(1, 13)
    }
    over = response(501, record("R4-Z0", "図解の本"))
    ctx, fetcher = make_ctx(stage4_responses({ndl.url("books", "図解", 2010): over, **months}))
    put_earlier_raw(ctx)

    fetched = PIPELINE.run(Stage.FETCH, ctx)
    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert len(fetcher.requested) == 962 + 12
    assert f"{THEME}/{ndl.SOURCE}/books_zukai_2010_m12.xml" in fetched.written
    assert staged.skipped == ()
    q = [
        r
        for r in ctx.tables.read_table(NDL_STAGE4_QUERIES_TABLE)
        if (r["term"], r["year"]) == ("図解", 2010)
    ]
    assert [(r["corpus"], r["variant"], r["api_hits"], r["counted"]) for r in q] == [
        ("books", "図解", 501, 501)
    ]


def test_stage_writes_the_stage4_tables_one_row_per_variant() -> None:
    ctx = staged_ctx()

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ()
    assert set(staged.written) == {
        *EARLIER_TABLES,
        NDL_STAGE4_HITS_TABLE,
        NDL_STAGE4_QUERIES_TABLE,
        NDL_STAGE5_QUERIES_TABLE,
        NDL_STAGE6_QUERIES_TABLE,
    }
    hits3, hits4 = (
        ctx.tables.read_table(t) for t in (NDL_STAGE3_HITS_TABLE, NDL_STAGE4_HITS_TABLE)
    )
    q3, q4 = (
        ctx.tables.read_table(t) for t in (NDL_STAGE3_QUERIES_TABLE, NDL_STAGE4_QUERIES_TABLE)
    )
    # 列は第 3 段の表 ＋ 側（term_group）と表記（variant）。著者などの列は無い。
    assert {tuple(r) for r in hits4} == {
        ("corpus", "term", *HIT_COLUMNS_ADDED, *tuple(hits3[0])[2:]),
    }
    assert {tuple(r) for r in q4} == {("corpus", "term", *HIT_COLUMNS_ADDED, *tuple(q3[0])[2:])}
    assert len(q4) == 38 * 26
    assert [(r["corpus"], r["term"], r["variant"]) for r in q4 if r["year"] == 2000] == list(
        ndl.STAGE4_SEARCHES
    )
    assert {r["source"] for r in q4} == {"ndl_search"}
    assert all(r["term_group"] == ndl.STAGE4_GROUP_OF[str(r["term"])] for r in (*q4, *hits4))
    got = [
        (r["corpus"], r["term"], r["variant"], r["bib_id"], r["in_title"], r["counted"], r["ndc2"])
        for r in hits4
    ]
    assert got == [
        ("books", "わかりやすい", "わかりやすい", "R4-A", True, True, "41"),
        ("books", "わかりやすい", "わかりやすい", "R4-B", True, True, "81"),
        ("books", "わかりやすい", "わかりやすい", "R4-C", False, False, "36"),
        ("books", "わかりやすい", "分かりやすい", "R4-B", True, True, "81"),
        ("books", "わかりやすい", "分かりやすい", "R4-D", True, True, None),
        ("books", "1分で", "1分で", "R4-E", True, True, "33"),
        ("books", "1分で", "1分で", "R4-F", True, False, "33"),
        ("books", "1分で", "一分で", "R4-G", True, False, "01"),
        ("books", "伝え方", "伝え方", "R1-I5", True, True, "36"),
        ("books", "伝え方", "伝え方", "R1-I6", False, False, None),
        ("books", "わかりやすさ", "わかりやすさ", "R4-C", True, True, "36"),
        ("articles", "タイパ", "タイパ", "R4-H", True, True, None),
        ("articles", "タイパ", "タイムパフォーマンス", "R4-H", True, True, None),
    ]
    by_variant = {
        (r["corpus"], r["variant"]): (r["api_hits"], r["in_title"], r["counted"])
        for r in q4
        if r["year"] in (2020, 2023) and r["api_hits"]
    }
    assert by_variant == {
        ("books", "わかりやすい"): (3, 2, 2),
        ("books", "分かりやすい"): (2, 2, 2),
        ("books", "1分で"): (2, 2, 1),
        ("books", "一分で"): (1, 1, 0),
        ("books", "わかりやすさ"): (1, 1, 1),
        ("articles", "タイパ"): (1, 1, 1),
        ("articles", "タイムパフォーマンス"): (1, 1, 1),
    }
    # 第 2 段と同じ raw を読む語は、第 2 段の表と同じ値になる。
    q2 = {
        r["year"]: r
        for r in ctx.tables.read_table(NDL_STAGE2_QUERIES_TABLE)
        if r["term"] == "伝え方"
    }
    shared = [r for r in q4 if r["term"] == "伝え方"]
    assert len(shared) == 26
    assert all(
        {k: v for k, v in r.items() if k not in HIT_COLUMNS_ADDED} == q2[r["year"]] for r in shared
    )


def test_stage4_leaves_every_earlier_table_unchanged_and_stays_out_of_record_details() -> None:
    without = without_stage4()
    ctx = staged_ctx()

    PIPELINE.run(Stage.STAGE, ctx)

    for table in EARLIER_TABLES:
        assert ctx.tables.read_table(table) == without.tables.read_table(table)
    details = ctx.tables.read_table(NDL_DETAILS_TABLE)
    assert not {r["bib_id"] for r in details} & STAGE4_BIBS
    for table in EARLIER_TABLES:
        assert not {r.get("bib_id") for r in ctx.tables.read_table(table)} & STAGE4_BIBS


def test_without_the_stage4_raw_the_new_searches_are_skipped_and_the_rest_is_staged() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert set(staged.written) >= set(EARLIER_TABLES)
    assert len(staged.skipped) == 962
    assert all("raw missing (run fetch)" in s for s in staged.skipped)
    assert "books_zukai_2000.xml: raw missing (run fetch)" in staged.skipped
    assert "articles_taipa_2025.xml: raw missing (run fetch)" in staged.skipped
    # 第 2 段の raw を共有する語だけが第 4 段の表に入る。
    q4 = ctx.tables.read_table(NDL_STAGE4_QUERIES_TABLE)
    assert {r["term"] for r in q4} == set(SHARED) and len(q4) == 26
    assert {r["bib_id"] for r in ctx.tables.read_table(NDL_STAGE4_HITS_TABLE)} == {
        "R1-I5",
        "R1-I6",
    }


def test_a_missing_shared_raw_is_reported_once() -> None:
    ctx = staged_ctx({})
    put_raw(ctx, "books", "伝え方", 2001, response(2, record("R1-I9", "伝え方の本")))

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_tsutaekata_2001.xml: got 1 of 2 records",)
    q4 = ctx.tables.read_table(NDL_STAGE4_QUERIES_TABLE)
    assert not [r for r in q4 if (r["term"], r["year"]) == ("伝え方", 2001)]


def test_a_term_year_with_one_failing_variant_is_left_out_whole() -> None:
    truncated = response(3, record("R4-X", "分りやすい本"))
    ctx = staged_ctx({**OVERRIDES, ndl.url("books", "分りやすい", 2020): truncated})

    staged = PIPELINE.run(Stage.STAGE, ctx)

    assert staged.skipped == ("ndl books_wakariyasui_bun_ri_2020.xml: got 1 of 3 records",)
    for table in (NDL_STAGE4_HITS_TABLE, NDL_STAGE4_QUERIES_TABLE):
        rows = ctx.tables.read_table(table)
        assert not [r for r in rows if (r["term"], r["year"]) == ("わかりやすい", 2020)]
        assert [r for r in rows if (r["term"], r["year"]) == ("わかりやすさ", 2020)]
    q4 = ctx.tables.read_table(NDL_STAGE4_QUERIES_TABLE)
    assert len(q4) == 38 * 26 - 4
    assert len([r for r in q4 if r["term"] == "わかりやすい" and r["year"] == 2021]) == 4


def test_mart_adds_the_stage4_terms_counting_a_record_once_and_keeps_every_earlier_row() -> None:
    without = without_stage4()
    ctx = staged_ctx()
    PIPELINE.run(Stage.STAGE, ctx)

    marted = PIPELINE.run(Stage.MART, ctx)

    assert marted.written == (PANEL_TABLE,) and marted.skipped == ()
    panel = ctx.tables.read_table(PANEL_TABLE)
    old = [r for r in panel if r["term"] not in NEW_TERMS]
    new = [r for r in panel if r["term"] in NEW_TERMS]
    assert old == without.tables.read_table(PANEL_TABLE)
    assert {(r["month"], r["source"], r["iso3"]) for r in new} == {(0, "ndl_search", "JPN")}
    assert {r["term"] for r in new} == set(NEW_TERMS)
    whole = [r for r in new if r["segment"] == "all"]
    assert len(whole) == (17 + 3) * 26 * 2 and {r["metric"] for r in whole} == {"api_hits", "hits"}
    assert {r["term"] for r in new if r["corpus"] == "articles"} == set(ndl.STAGE4_ARTICLE_TERMS)
    assert {r["segment"] for r in new if r["corpus"] == "articles"} == {"all"}

    def values(corpus: str, term: str, year: int) -> dict[tuple[object, object], object]:
        return {
            (r["segment"], r["metric"]): r["value"]
            for r in new
            if (r["corpus"], r["term"], r["year"]) == (corpus, term, year)
        }

    # 2 つの表記に当たった書誌（R4-B、R4-H）は語の単位で 1 回だけ数える。
    assert values("books", "わかりやすい", 2020) == {
        ("all", "api_hits"): 4,
        ("all", "hits"): 3,
        ("ndc:41", "hits"): 1,
        ("ndc:81", "hits"): 1,
        ("ndc:none", "hits"): 1,
    }
    assert values("books", "1分で", 2020) == {
        ("all", "api_hits"): 3,
        ("all", "hits"): 1,
        ("ndc:33", "hits"): 1,
    }
    assert values("books", "わかりやすさ", 2020) == {
        ("all", "api_hits"): 1,
        ("all", "hits"): 1,
        ("ndc:36", "hits"): 1,
    }
    assert values("articles", "タイパ", 2023) == {("all", "api_hits"): 1, ("all", "hits"): 1}
    assert values("books", "タイパ", 2023) == {("all", "api_hits"): 0, ("all", "hits"): 0}
    # 「伝え方」は第 2 段の行（segment = all だけ）のまま。
    tsutaekata = [r for r in panel if r["term"] == "伝え方"]
    assert len(tsutaekata) == 52 and {r["segment"] for r in tsutaekata} == {"all"}
    assert len([r for r in panel if r["metric"] == "total"]) == 52  # 分母は取り直さない


def test_mart_with_only_the_shared_term_staged_is_the_earlier_panel() -> None:
    ctx, _ = make_ctx()
    put_earlier_raw(ctx)
    PIPELINE.run(Stage.STAGE, ctx)
    assert NDL_STAGE4_QUERIES_TABLE in ctx.tables.list_tables()
    tables = ctx.tables
    before = InMemoryTableStore()
    for name in tables.list_tables():
        if name not in (NDL_STAGE4_HITS_TABLE, NDL_STAGE4_QUERIES_TABLE):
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
