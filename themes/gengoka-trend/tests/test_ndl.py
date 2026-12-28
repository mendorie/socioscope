import urllib.parse

import pytest

from theme_gengoka_trend import ndl
from theme_gengoka_trend.testing import record, response


def test_query_writes_the_year_as_full_dates_and_uses_the_same_corpus_condition() -> None:
    with_term = ndl.query("books", "言語化", 2015)
    total = ndl.query("books", None, 2015)

    assert with_term == (
        'title="言語化" AND from="2015-01-01" AND until="2015-12-31" '
        'AND mediatype="books" AND dpid="iss-ndl-opac"'
    )
    assert with_term == 'title="言語化" AND ' + total
    assert ndl.query("articles", None, 2024, 2) == (
        'from="2024-02-01" AND until="2024-02-29" AND dpid="zassaku"'
    )


def test_url_asks_for_500_records_with_a_term_and_one_without() -> None:
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(ndl.url("books", "可視化", 2001)).query)
    assert q["maximumRecords"] == ["500"] and q["recordSchema"] == ["dcndl"]
    assert q["query"] == [ndl.query("books", "可視化", 2001)]
    assert "maximumRecords=1&" in ndl.url("books", None, 2001)


def test_raw_names_are_ascii_and_distinct() -> None:
    names = {
        ndl.raw_name(c, t, 2015, m)
        for c in ndl.CORPORA
        for t in (None, *ndl.TERMS)
        for m in (None, 3)
    }
    assert len(names) == 2 * 6 * 2 and all(n.isascii() for n in names)
    assert ndl.raw_name("books", "言語化", 2015) == "books_gengoka_2015.xml"
    assert ndl.raw_name("articles", None, 2015, 3) == "articles_total_2015_m03.xml"


def test_parse_reads_the_main_title_not_the_contents_or_the_journal_name() -> None:
    payload = response(
        2,
        record("R1-I1", "伊丹公子全文集", part_titles=("詩と俳句",), subjects=("ndc9/918.6",)),
        record(
            "R4-I2", "愛唱する一句", issued="2015-01", subjects=("ndlc/ZK26",), publication="俳句"
        ),
    )
    page = ndl.parse(payload)

    assert page.number_of_records == 2
    assert [r["title"] for r in page.records] == ["伊丹公子全文集", "愛唱する一句"]
    assert [r["bib_id"] for r in page.records] == ["R1-I1", "R4-I2"]
    assert page.records[0]["ndc"] == "918.6" and page.records[0]["ndc_edition"] == 9
    assert page.records[1]["ndc"] is None and page.records[1]["issued"] == "2015-01"
    assert "creator" not in page.records[0]


def test_parse_prefers_the_newest_ndc_edition() -> None:
    page = ndl.parse(
        response(1, record("R1-I1", "x", subjects=("ndc9/336.1", "ndc10/159", "ndlc/A")))
    )

    assert (page.records[0]["ndc_edition"], page.records[0]["ndc"]) == (10, "159")


@pytest.mark.parametrize(
    "payload",
    [
        b"<html>blocked</html>",
        b"not xml",
        response(1, extra="<diagnostics/>"),
        b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"/>',
    ],
)
def test_parse_fails_closed(payload: bytes) -> None:
    with pytest.raises(ValueError, match="ndl"):
        ndl.parse(payload)


def test_looks_like_response_rejects_block_pages() -> None:
    assert ndl.looks_like_response(response(0))
    assert not ndl.looks_like_response(b'{"error": "too many requests"}')
    assert not ndl.looks_like_response(b"<html><body>429</body></html>")


def test_complete_rejects_truncated_and_oversized_pages() -> None:
    assert len(ndl.complete(ndl.parse(response(1, record("R1-I1", "x"))), "w")) == 1
    with pytest.raises(ValueError, match="got 1 of 3"):
        ndl.complete(ndl.parse(response(3, record("R1-I1", "x"))), "w")
    with pytest.raises(ValueError, match="exceed"):
        ndl.complete(ndl.parse(response(501)), "w")


def test_merge_months_requires_the_monthly_counts_to_add_up() -> None:
    months = [ndl.parse(response(1, record(f"R1-I{m}", "x"))) for m in range(1, 13)]

    assert len(ndl.merge_months(12, months, "w")) == 12
    with pytest.raises(ValueError, match="do not add up"):
        ndl.merge_months(13, months, "w")
    with pytest.raises(ValueError, match="12 monthly"):
        ndl.merge_months(11, months[:11], "w")


def test_hit_rows_apply_the_counting_rule_per_term() -> None:
    records = ndl.parse(
        response(
            4,
            record("R1-I1", "言語化の技術", subjects=("ndc10/159",)),
            record("R1-I2", "Web サイトの多言語化", subjects=("ndc10/547.4",)),
            record("R1-I3", "全集", part_titles=("言語化について",), subjects=()),
            record("R1-I4", "思考を言語化する", issued="2015-03", subjects=("ndc9/336.2",)),
        )
    ).records
    rows = ndl.hit_rows("books", "言語化", 2015, records)

    assert [(r["in_title"], r["counted"]) for r in rows] == [
        (True, True),
        (True, False),
        (False, False),
        (True, True),
    ]
    assert [r["ndc2"] for r in rows] == ["15", "54", None, "33"]
    assert [r["preceding_chars"] for r in rows] == ["", "多", "", "を"]
    assert [r["date_precision"] for r in rows] == ["year", "year", "year", "month_or_finer"]
    assert ndl.hit_rows("books", "可視化", 2015, [records[0]])[0]["counted"] is False


def test_hit_rows_reject_a_repeated_record() -> None:
    records = ndl.parse(response(2, record("R1-I1", "a"), record("R1-I1", "a"))).records

    with pytest.raises(ValueError, match="duplicate bib_id"):
        ndl.hit_rows("books", "言語化", 2015, records)


def test_panel_rows_keep_numerator_denominator_and_ndc_segments_apart() -> None:
    records = ndl.parse(
        response(
            3,
            record("R1-I1", "言語化の技術", subjects=("ndc10/159",)),
            record("R1-I2", "多言語化", subjects=("ndc10/547",)),
            record("R1-I3", "言語化入門", subjects=()),
        )
    ).records
    hits = ndl.hit_rows("books", "言語化", 2015, records)
    queries = [{"corpus": "books", "term": "言語化", "year": 2015, "api_hits": 3, "counted": 2}]
    totals = [{"corpus": "books", "year": 2015, "total": 150000}]

    rows = ndl.panel_rows(queries, hits, totals)
    got = {(r["term"], r["segment"], r["metric"]): r["value"] for r in rows}

    assert got == {
        ("言語化", "all", "api_hits"): 3,
        ("言語化", "all", "hits"): 2,
        ("言語化", "ndc:15", "hits"): 1,
        ("言語化", "ndc:none", "hits"): 1,
        ("", "all", "total"): 150000,
    }
    assert {r["source"] for r in rows} == {"ndl_search"} and {r["month"] for r in rows} == {0}


_NO_HIT = (
    b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">\n  <diagnostics>\n'
    b'    <diagnostic xmlns="http://www.loc.gov/zing/srw/diagnostic/">\n'
    b"      <uri>info:srw/diagnostic/1/1</uri>\n      <details>An error occurred</details>\n"
    b"      <message>Record does not exist</message>\n    </diagnostic>\n  </diagnostics>\n"
    b"</searchRetrieveResponse>"
)


def test_parse_reads_the_no_hit_diagnostic_as_zero_records() -> None:
    # NDL は 0 件のとき numberOfRecords を返さず、この診断だけを返す（実データで確認）。
    assert ndl.parse(_NO_HIT) == ndl.Page(number_of_records=0, records=())


def test_parse_still_fails_on_any_other_diagnostic() -> None:
    other = _NO_HIT.replace(b"Record does not exist", b"Query syntax error")
    with pytest.raises(ValueError, match="diagnostics"):
        ndl.parse(other)


# ---- 第 2 段: 4 語（図書）と、書誌の追加項目（雑誌名・NDLC・刊行月・出版者）


def test_stage2_terms_are_separate_from_the_stage1_terms() -> None:
    assert ndl.TERMS == ("言語化", "見える化", "可視化", "メタ認知", "自己肯定感")
    assert set(ndl.TERM_KEYS) == set(ndl.TERMS)
    assert ndl.STAGE2_TERMS == ("語彙力", "伝え方", "話し方", "文章術")
    assert set(ndl.STAGE2_TERM_KEYS) == set(ndl.STAGE2_TERMS)
    assert not set(ndl.STAGE2_TERMS) & set(ndl.TERMS)
    keys = [*ndl.TERM_KEYS.values(), *ndl.STAGE2_TERM_KEYS.values(), "total"]
    assert len(set(keys)) == len(keys) and all(k.isascii() for k in keys)


def test_stage2_raw_names_and_urls_follow_the_stage1_rule() -> None:
    assert ndl.raw_name("books", "語彙力", 2015) == "books_goiryoku_2015.xml"
    assert ndl.raw_name("books", "文章術", 2015, 7) == "books_bunshojutsu_2015_m07.xml"
    assert ndl.query("books", "伝え方", 2015) == 'title="伝え方" AND ' + ndl.query(
        "books", None, 2015
    )


def test_stage2_terms_are_counted_like_comparison_terms() -> None:
    records = ndl.parse(
        response(
            3,
            record("R1-I1", "大人の語彙力"),
            record("R1-I2", "多語彙力"),
            record("R1-I3", "全集", part_titles=("語彙力について",)),
        )
    ).records
    rows = ndl.hit_rows("books", "語彙力", 2015, records)

    assert [(r["in_title"], r["counted"]) for r in rows] == [
        (True, True),
        (True, True),  # 除外規則は対象語だけ
        (False, False),
    ]


def test_parse_keeps_returning_the_same_fields() -> None:
    payload = response(
        1,
        record("R1-I1", "x", publication="誌", publishers=("版元",), subjects=("ndlc/EC1",)),
    )

    assert set(ndl.parse(payload).records[0]) == {
        "bib_id",
        "title",
        "issued",
        "date",
        "ndc_edition",
        "ndc",
        "language",
    }


def test_parse_details_reads_journal_ndlc_date_and_publisher_but_no_author() -> None:
    payload = response(
        2,
        record(
            "R4-I1",
            "記事",
            issued="2015-01",
            dates=("2015-01",),
            subjects=("ndlc/ZK26",),
            publication="ある紀要",
            publishers=("ある学会",),
        ),
        record(
            "R1-I2",
            "報告書",
            dates=("2003-2005", "2006.5"),
            issued_all=("2003", "2005"),
            subjects=("ndc9/336.1", "ndlc/EC1", "ndlc/M121", "ndlc/EC1"),
            publishers=("甲社", "乙社"),
        ),
    )
    page = ndl.parse_details(payload)

    assert page.number_of_records == 2
    assert page.records[0] == {
        "bib_id": "R4-I1",
        "publication_name": "ある紀要",
        "ndlc": "ZK26",
        "date_raw": "2015-01",
        "pub_year": 2015,
        "pub_month": None,
        "publisher": "ある学会",
        "issued_all": "2015-01",
    }
    assert page.records[1] == {
        "bib_id": "R1-I2",
        "publication_name": None,
        "ndlc": "EC1|M121",
        "date_raw": "2006.5",
        "pub_year": 2006,
        "pub_month": 5,
        "publisher": "甲社|乙社",
        "issued_all": "2003|2005",
    }
    assert "著者の名前" not in repr(page.records) and "誰か" not in repr(page.records)


def test_parse_details_passes_a_record_without_the_extra_items_as_nulls() -> None:
    page = ndl.parse_details(
        response(1, record("R1-I1", "x", dates=(), issued_all=(), subjects=()))
    )

    assert page.records == (
        {
            "bib_id": "R1-I1",
            "publication_name": None,
            "ndlc": None,
            "date_raw": None,
            "pub_year": None,
            "pub_month": None,
            "publisher": None,
            "issued_all": None,
        },
    )


@pytest.mark.parametrize(
    ("dates", "want"),
    [
        (("2006.5",), ("2006.5", 2006, 5)),
        (("2023.12",), ("2023.12", 2023, 12)),
        (("2015.1.20",), ("2015.1.20", 2015, 1)),
        (("[2020.4]",), ("[2020.4]", 2020, 4)),
        (("2003-2005", "2006.5"), ("2006.5", 2006, 5)),
        (("2006.5", "2007.3"), ("2006.5", 2006, 5)),
        (("2003-2005",), ("2003-2005", 2003, None)),
        (("2015",), ("2015", 2015, None)),
        (("2015-03",), ("2015-03", 2015, None)),  # 「年.月」の形だけを月として読む
        (("2020.13",), ("2020.13", 2020, None)),
        (("2020.0",), ("2020.0", 2020, None)),
        (("刊行年不明",), ("刊行年不明", None, None)),
        (("20061",), ("20061", None, None)),
        ((), (None, None, None)),
    ],
)
def test_pick_date_prefers_the_year_dot_month_form(
    dates: tuple[str, ...], want: tuple[str | None, int | None, int | None]
) -> None:
    assert ndl.pick_date(dates) == want


def test_parse_details_fails_closed_like_parse() -> None:
    for payload in (b"<html>blocked</html>", b"not xml", response(1, extra="<diagnostics/>")):
        with pytest.raises(ValueError, match="ndl"):
            ndl.parse_details(payload)
    assert ndl.parse_details(_NO_HIT) == ndl.Page(number_of_records=0, records=())


def test_detail_rows_carry_the_key_of_the_hit_rows_and_reject_repeats() -> None:
    payload = response(2, record("R1-I1", "a", publishers=("甲社",)), record("R1-I2", "b"))
    rows = ndl.detail_rows("books", "言語化", 2015, ndl.parse_details(payload).records)
    hits = ndl.hit_rows("books", "言語化", 2015, ndl.parse(payload).records)

    assert [tuple(r) for r in rows] == [ndl.DETAIL_COLUMNS] * 2
    key = ("corpus", "term", "year", "bib_id")
    assert [tuple(r[k] for k in key) for r in rows] == [tuple(h[k] for k in key) for h in hits]
    assert rows[0]["publisher"] == "甲社" and rows[0]["source"] == "ndl_search"
    twice = ndl.parse_details(response(2, record("R1-I1", "a"), record("R1-I1", "a"))).records
    with pytest.raises(ValueError, match="duplicate bib_id"):
        ndl.detail_rows("books", "言語化", 2015, twice)


def test_panel_rows_for_stage2_have_no_ndc_segment_and_no_total() -> None:
    queries = [{"corpus": "books", "term": "語彙力", "year": 2015, "api_hits": 3, "counted": 2}]

    rows = ndl.panel_rows(queries, [], [])

    assert {(r["term"], r["segment"], r["metric"]): r["value"] for r in rows} == {
        ("語彙力", "all", "api_hits"): 3,
        ("語彙力", "all", "hits"): 2,
    }


def test_merge_months_keeps_a_record_that_spans_every_month_once() -> None:
    # 刊行が複数年にまたがる書誌は 12 か月すべての検索に当たる。年の件数は 13（12 冊 + 1 冊）。
    months = [
        ndl.parse(response(2, record(f"R1-I{m}", "x"), record("R1-MULTI", "y")))
        for m in range(1, 13)
    ]

    merged = ndl.merge_months(13, months, "w")

    assert len(merged) == 13
    assert sum(r["bib_id"] == merged[1]["bib_id"] for r in merged) == 1
    with pytest.raises(ValueError, match="do not add up"):
        ndl.merge_months(14, months, "w")


# ---- 第 5 段: 図書の 8 語（表記のゆれごとに検索。側の区別・除外の規則なし）


def test_every_stage5_variant_has_its_own_raw_key_and_the_earlier_constants_stay() -> None:
    variants = [v for vs in ndl.STAGE5_VARIANTS.values() for v in vs]
    assert set(ndl.STAGE5_TERM_KEYS) == set(variants) and len(variants) == 12
    names = [ndl.raw_name("books", v, 2020) for v in variants]
    assert len(set(names)) == 12 and all(n.isascii() for n in names)
    assert ndl.raw_name("books", "わかったつもり", 2020) == "books_wakatta_tsumori_hira_2020.xml"
    assert ndl.raw_name("books", "聴く力", 2012, 3) == "books_kiku_chikara_cho_2012_m03.xml"
    assert ndl.raw_name("books", "待つ", 2020) == "books_matsu_2020.xml"
    # 第 1〜4 段のどの語・表記・鍵とも重ならない（同じ raw を読む語は無い）。
    earlier = {
        **ndl.TERM_KEYS,
        **ndl.STAGE2_TERM_KEYS,
        **ndl.STAGE3_TERM_KEYS,
        **ndl.STAGE4_TERM_KEYS,
    }
    assert not set(variants) & set(earlier)
    assert not set(ndl.STAGE5_TERM_KEYS.values()) & {*earlier.values(), "total"}
    assert not set(ndl.STAGE5_TERMS) & {
        *ndl.TERMS,
        *ndl.STAGE2_TERMS,
        *ndl.STAGE3_TERMS,
        *ndl.STAGE4_TERMS,
    }
    assert ndl.TERMS == ("言語化", "見える化", "可視化", "メタ認知", "自己肯定感")
    assert ndl.STAGE2_TERMS == ("語彙力", "伝え方", "話し方", "文章術")
    assert len(ndl.STAGE3_TERMS) == 12 and len(ndl.STAGE4_TERMS) == 18
    assert len(ndl.STAGE4_SEARCHES) == 38
    assert ndl.raw_name("books", "わからない", 2020) == "books_wakaranai_hira_2020.xml"
    assert not set(ndl.STAGE5_TERMS) & {t for _, t in ndl.DETAIL_SCOPE}


def test_stage5_variants_are_counted_when_the_main_title_has_the_string() -> None:
    titles = ("待つということ", "お待ちください", "11待つ", "分からなさを抱えて", "沈黙")
    records = ndl.parse(response(5, *(record(f"R5-{i}", t) for i, t in enumerate(titles)))).records

    matsu = ndl.hit_rows("books", "待つ", 2020, records)
    wakaranasa = ndl.hit_rows("books", "分からなさ", 2020, records)

    assert [(r["in_title"], r["counted"]) for r in matsu] == [
        (True, True),
        (False, False),
        (True, True),
        (False, False),
        (False, False),
    ]
    assert [r["counted"] for r in wakaranasa] == [False, False, False, True, False]
    assert all("creator" not in r and "term_group" not in r for r in matsu)


def test_stage5_variants_of_one_term_do_not_contain_each_other_or_a_stage4_variant() -> None:
    for variants in ndl.STAGE5_VARIANTS.values():
        for a in variants:
            assert not [b for b in variants if a != b and a in b]
    # 第 4 段の「わからない」と第 5 段の「わからなさ」は別の文字列（互いに含まない）。
    for mine in ndl.STAGE5_VARIANTS["わからなさ"]:
        for theirs in ndl.STAGE4_VARIANTS["わからない"]:
            assert mine not in theirs and theirs not in mine


def test_stage5_row_swaps_the_variant_for_the_term_and_adds_no_group() -> None:
    row = {"corpus": "books", "term": "聴く力", "year": 2012, "api_hits": 1, "source": "ndl_search"}

    assert ndl.stage5_row("聞く力", row) == {
        "corpus": "books",
        "term": "聞く力",
        "variant": "聴く力",
        "year": 2012,
        "api_hits": 1,
        "source": "ndl_search",
    }
    assert list(ndl.stage5_row("聞く力", row)) == [
        "corpus",
        "term",
        "variant",
        "year",
        "api_hits",
        "source",
    ]


def test_stage4_term_rows_also_merge_the_stage5_variants() -> None:
    def hit(variant: str, bib: str, counted: bool) -> dict[str, object]:
        return ndl.stage5_row(
            "聞く力",
            {
                "corpus": "books",
                "term": variant,
                "year": 2012,
                "bib_id": bib,
                "ndc2": "80",
                "in_title": counted,
                "counted": counted,
            },
        )

    hits = [hit("聞く力", "b1", True), hit("聴く力", "b1", False), hit("聴く力", "b2", True)]
    queries = [
        ndl.stage5_row("聞く力", {"corpus": "books", "term": v, "year": y})
        for y in (2012, 2013)
        for v in ("聞く力", "聴く力")
    ]

    term_queries, term_hits = ndl.stage4_term_rows(queries, hits)

    assert [(q["term"], q["year"], q["api_hits"], q["counted"]) for q in term_queries] == [
        ("聞く力", 2012, 2, 2),
        ("聞く力", 2013, 0, 0),
    ]
    assert [(h["bib_id"], h["counted"]) for h in term_hits] == [("b1", True), ("b2", True)]


# ---- 第 6 段: 図書の 16 語（表記のゆれごとに検索、26 の表記。側の区別・除外の規則なし）


def test_every_stage6_variant_has_a_raw_key_and_only_one_reads_an_earlier_raw() -> None:
    variants = [v for vs in ndl.STAGE6_VARIANTS.values() for v in vs]
    assert set(ndl.STAGE6_TERM_KEYS) == set(variants) and len(variants) == 26
    names = [ndl.raw_name("books", v, 2020) for v in variants]
    assert len(set(names)) == 26 and all(n.isascii() and " " not in n for n in names)
    assert ndl.raw_name("books", "1 on 1", 2020) == "books_one_on_one_space_2020.xml"
    assert ndl.raw_name("books", "SNS", 2012, 3) == "books_sns_2012_m03.xml"
    assert ndl.raw_name("books", "生成AI", 2023) == "books_seisei_ai_2023.xml"
    # 「心理的安全性」は第 3 段の語でもあり、同じ鍵 = 同じ raw を読む。ほかは第 1〜5 段のどの
    # 語・表記・鍵とも重ならない。
    earlier = {
        **ndl.TERM_KEYS,
        **ndl.STAGE2_TERM_KEYS,
        **ndl.STAGE3_TERM_KEYS,
        **ndl.STAGE4_TERM_KEYS,
        **ndl.STAGE5_TERM_KEYS,
    }
    assert set(variants) & set(earlier) == {"心理的安全性"}
    assert ndl.STAGE6_TERM_KEYS["心理的安全性"] == ndl.STAGE3_TERM_KEYS["心理的安全性"]
    mine = {v: k for v, k in ndl.STAGE6_TERM_KEYS.items() if v != "心理的安全性"}
    assert not set(mine.values()) & {*earlier.values(), "total"}
    assert ndl.STAGE6_VARIANTS["1on1"] == ("1on1", "ワンオンワン")
    assert ndl.STAGE6_REFERENCE_TERMS == ("1 on 1",) and "1 on 1" not in ndl.STAGE6_TERMS
    assert set(ndl.STAGE6_TERMS) & {
        *ndl.TERMS,
        *ndl.STAGE2_TERMS,
        *ndl.STAGE3_TERMS,
        *ndl.STAGE4_TERMS,
        *ndl.STAGE5_TERMS,
    } == {"心理的安全性"}
    assert ndl.TERMS == ("言語化", "見える化", "可視化", "メタ認知", "自己肯定感")
    assert len(ndl.STAGE3_TERMS) == 12 and len(ndl.STAGE4_SEARCHES) == 38
    assert len(ndl.STAGE5_SEARCHES) == 12
    assert ndl.raw_name("books", "待つ", 2020) == "books_matsu_2020.xml"
    assert not set(ndl.STAGE6_TERMS) & {t for _, t in ndl.DETAIL_SCOPE}


def test_stage6_url_quotes_a_variant_with_spaces_as_one_phrase() -> None:
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(ndl.url("books", "1 on 1", 2020)).query)

    assert q["query"][0].startswith('title="1 on 1" AND from="2020-01-01"')


def test_stage6_variants_of_one_term_do_not_contain_each_other() -> None:
    for variants in ndl.STAGE6_VARIANTS.values():
        for a in variants:
            assert not [b for b in variants if a != b and ndl.fold(a) in ndl.fold(b)]


def test_the_folded_variants_are_the_stage6_variants_with_ascii_letters_or_digits() -> None:
    assert {"1on1", "1 on 1", "SNS", "生成AI", "ChatGPT"} == ndl.STAGE6_FOLDED
    earlier = {
        *ndl.TERM_KEYS,
        *ndl.STAGE2_TERM_KEYS,
        *ndl.STAGE3_TERM_KEYS,
        *ndl.STAGE4_TERM_KEYS,
        *ndl.STAGE5_TERM_KEYS,
    }
    assert not ndl.STAGE6_FOLDED & earlier


def test_fold_ignores_width_and_case() -> None:
    assert ndl.fold("ＳＮＳ") == ndl.fold("Sns") == ndl.fold("SNS") == "sns"
    assert ndl.fold("１　ｏｎ　１") == "1 on 1"
    assert ndl.fold("推しの子") == "推しの子"


def test_stage6_alphanumeric_variants_match_whatever_the_width_or_case_of_the_title() -> None:
    titles = (
        "SNSの教科書",
        "ＳＮＳの教科書",
        "Sns疲れ",
        "snsとわたし",
        "ソーシャルメディア論",
        "１ｏｎ１ミーティング",
        "1 ON 1",
        "生成ＡＩ入門",
        "chatGPT活用",
    )
    records = ndl.parse(response(9, *(record(f"R6-{i}", t) for i, t in enumerate(titles)))).records

    def counted(variant: str) -> list[bool]:
        rows = ndl.hit_rows("books", variant, 2020, records)
        assert [r["in_title"] for r in rows] == [r["counted"] for r in rows]
        assert [r["title"] for r in rows] == list(titles)  # 題名の列は元のまま
        return [bool(r["counted"]) for r in rows]

    t, f = True, False
    assert counted("SNS") == [t, t, t, t, f, f, f, f, f]
    assert counted("1on1") == [f, f, f, f, f, t, f, f, f]
    assert counted("1 on 1") == [f, f, f, f, f, f, t, f, f]
    assert counted("生成AI") == [f, f, f, f, f, f, f, t, f]
    assert counted("ChatGPT") == [f, f, f, f, f, f, f, f, t]
    assert [r["preceding_chars"] for r in ndl.hit_rows("books", "SNS", 2020, records)][:5] == [
        "",
        "",
        "",
        "",
        "",
    ]
    assert ndl.in_title("ＳＮＳ", "SNS") and ndl.counted("ＳＮＳ", "SNS")


def test_the_terms_of_stages_1_to_5_and_the_other_stage6_variants_still_match_exactly() -> None:
    # 第 1〜5 段の語と、第 6 段の英数字を含まない表記は、文字列がそのまま題名にあるときだけ数える。
    assert not ndl.counted("ﾌｨｰﾄﾞﾊﾞｯｸ", "フィードバック")
    assert ndl.counted("フィードバック入門", "フィードバック")
    assert not ndl.counted("１分で話せ", "1分で") and ndl.counted("１分で話せ", "１分で")
    assert not ndl.counted("11分で", "1分で")
    assert not ndl.counted("多言語化", "言語化") and ndl.counted("言語化", "言語化")
    assert not ndl.in_title("ﾒﾀ認知", "メタ認知")


def test_stage6_row_swaps_the_variant_for_the_term_and_adds_no_group() -> None:
    row = {
        "corpus": "books",
        "term": "ChatGPT",
        "year": 2023,
        "api_hits": 1,
        "source": "ndl_search",
    }

    assert ndl.stage6_row("生成AI", row) == {
        "corpus": "books",
        "term": "生成AI",
        "variant": "ChatGPT",
        "year": 2023,
        "api_hits": 1,
        "source": "ndl_search",
    }
    assert list(ndl.stage6_row("生成AI", row))[:3] == ["corpus", "term", "variant"]
