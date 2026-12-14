import math

import pytest

from theme_gengoka_trend.analysis.a20261215_r5_journals import (
    ACADEMIC_KEYS,
    Share,
    is_academic,
    join_details,
    judge_b1,
    main_title,
    mean_of_yearly_shares,
    ndlc_section,
    period_share,
    reclassify,
    rows_to_flip,
    yearly_counts,
)

# ---- the rule -----------------------------------------------------------------------------------


def test_the_keyword_list_is_the_design_list_verbatim() -> None:
    assert ACADEMIC_KEYS == (
        "紀要",
        "研究",
        "学会",
        "論集",
        "論叢",
        "論究",
        "年報",
        "学報",
        "ジャーナル",
        "Journal",
        "Bulletin",
        "Review",
        "Annals",
        "Proceedings",
    )


@pytest.mark.parametrize(
    "name",
    [
        "東京大学教育学部紀要",
        "看護研究",
        "日本心理学会大会発表論文集",  # 「学会」
        "人文論集",
        "法学論叢",
        "論究ジュリスト",
        "社会学年報",
        "大学学報",
        "ナースジャーナル",
        "The Journal of X",
        "BULLETIN of Y",
        "review of z",
        "Annals of Q",
        "Proceedings of R",
    ],
)
def test_any_keyword_makes_a_journal_academic(name: str) -> None:
    assert is_academic(name) is True


def test_names_without_keywords_are_other() -> None:
    assert is_academic("日経ビジネス") is False
    assert is_academic("看護") is False
    assert is_academic("論文") is False  # 「論文」はリストに無い


def test_case_is_ignored() -> None:
    assert is_academic("JOURNAL OF X") is True
    assert is_academic("journal of x") is True


def test_full_width_latin_matches_after_nfkc_but_not_without() -> None:
    name = "ＪＯＵＲＮＡＬ　ｏｆ　Ｘ"
    assert is_academic(name) is True
    assert is_academic(name, nfkc=False) is False


def test_substring_matches_count_even_inside_longer_words() -> None:
    # 規則は文字列の包含だけ。「研究所」「Reviewer」も当たる（誤りがあっても直さない）。
    assert is_academic("研究所ニュース") is True
    assert is_academic("Reviewers Digest") is True


def test_multiple_names_are_academic_if_any_name_is() -> None:
    assert is_academic("日経ビジネス|経営研究") is True
    assert is_academic("日経ビジネス|週刊東洋経済") is False


def test_missing_name_is_none() -> None:
    assert is_academic(None) is None
    assert is_academic("") is None
    assert is_academic("  ") is None


# ---- shares -------------------------------------------------------------------------------------


def test_period_share_pools_counts_and_skips_missing_names() -> None:
    rows = [(2005, True), (2005, True), (2006, False), (2014, None), (2015, True)]
    s = period_share(rows, (2005, 2014))
    assert s == Share(academic=2, total=3, missing=1, share=pytest.approx(2 / 3 * 100))


def test_period_share_with_no_rows_is_nan() -> None:
    s = period_share([(2000, True)], (2005, 2014))
    assert s.total == 0
    assert math.isnan(s.share)


def test_yearly_counts_fill_every_year() -> None:
    out = yearly_counts([(2005, True), (2005, False), (2007, False)], range(2005, 2008))
    assert out == {2005: (1, 1, 0), 2006: (0, 0, 0), 2007: (0, 1, 0)}


# ---- judge --------------------------------------------------------------------------------------


def sh(pct: float) -> Share:
    return Share(academic=0, total=1, missing=0, share=pct)


@pytest.mark.parametrize(
    ("base", "recent", "want"),
    [
        (60.0, 45.0, "整合"),  # 境界: 基準期 60%、差 15 ポイント
        (80.0, 50.0, "整合"),
        (60.0, 45.000001, "部分的"),  # 差が 15 にわずかに届かない
        (70.0, 65.0, "部分的"),  # 差 5 ちょうどは部分的
        (70.0, 65.000001, "不支持"),  # 差 5 未満
        (70.0, 75.0, "不支持"),  # 2023〜2025 年の方が高い
        (59.999, 10.0, "不支持"),  # 前提（基準期 60% 以上）が成り立たない
    ],
)
def test_judge_b1_thresholds(base: float, recent: float, want: str) -> None:
    assert judge_b1(sh(base), sh(recent)) == want


def test_judge_b1_rounds_before_comparing() -> None:
    # 0.6 * 100 は 60.00000000000001 にならないが、差の計算の誤差で境界が動かないこと
    assert judge_b1(sh(0.6 * 100), sh(0.45 * 100)) == "整合"


def test_judge_b1_without_rows_cannot_judge() -> None:
    assert judge_b1(sh(math.nan), sh(10.0)) == "判定不能"
    assert judge_b1(sh(70.0), sh(math.nan)) == "判定不能"


# ---- NDLC ---------------------------------------------------------------------------------------


def test_ndlc_section_takes_the_leading_letters_of_the_first_symbol() -> None:
    assert ndlc_section("ZF21|ZM35") == "ZF"
    assert ndlc_section("Z71") == "Z"
    assert ndlc_section("ZF21", level=1) == "Z"
    assert ndlc_section(None) == "（なし）"
    assert ndlc_section("") == "（なし）"
    assert ndlc_section("123") == "（英字なし）"


# ---- join ---------------------------------------------------------------------------------------


def test_join_details_is_one_to_one_on_the_key() -> None:
    hits = [
        {"corpus": "articles", "term": "言語化", "year": 2005, "bib_id": "a", "title": "t"},
        {"corpus": "articles", "term": "言語化", "year": 2006, "bib_id": "b", "title": "u"},
    ]
    det = [
        {"corpus": "articles", "term": "言語化", "year": 2005, "bib_id": "a", "x": 1},
        {"corpus": "articles", "term": "言語化", "year": 2006, "bib_id": "b", "x": 2},
        {"corpus": "articles", "term": "言語化", "year": 2007, "bib_id": "c", "x": 3},
    ]
    out = join_details(hits, det)
    assert [(r["bib_id"], r["x"], r["title"]) for r in out] == [("a", 1, "t"), ("b", 2, "u")]


def test_join_details_stops_on_a_missing_or_duplicate_key() -> None:
    hits = [{"corpus": "articles", "term": "言語化", "year": 2005, "bib_id": "a"}]
    with pytest.raises(ValueError, match="no detail"):
        join_details(hits, [])
    dup = [
        {"corpus": "articles", "term": "言語化", "year": 2005, "bib_id": "a"},
        {"corpus": "articles", "term": "言語化", "year": 2005, "bib_id": "a"},
    ]
    with pytest.raises(ValueError, match="duplicate"):
        join_details(hits, dup)


# ---- exploratory helpers ------------------------------------------------------------------------


def test_main_title_cuts_at_the_first_parallel_title_subtitle_or_editor() -> None:
    assert main_title("がん看護 = Japanese journal of cancer care") == "がん看護"
    assert main_title("The21 : ざ・にじゅういち / PHP研究所 [編]") == "The21"
    assert main_title("労政時報 / 労務行政研究所 編") == "労政時報"
    assert main_title("TP&Dフォーラム") == "TP&Dフォーラム"
    assert main_title("A = B|C / D") == "A|C"


def test_reclassify_moves_listed_prefixes_and_keeps_the_rest() -> None:
    assert reclassify("商工ジャーナル", True, to_other=("商工",), to_academic=()) is False
    assert reclassify("ファジィ論文集", False, to_other=(), to_academic=("ファジィ",)) is True
    assert reclassify("看護研究", True, to_other=("商工",), to_academic=()) is True
    assert reclassify("x", None, to_other=(), to_academic=()) is None


def test_mean_of_yearly_shares_skips_empty_years() -> None:
    rows = [(2005, True), (2005, False), (2007, True)]
    assert mean_of_yearly_shares(rows, (2005, 2007)) == pytest.approx((50.0 + 100.0) / 2)
    assert math.isnan(mean_of_yearly_shares(rows, (2010, 2011)))


def test_rows_to_flip_counts_moves_until_the_drop_falls_below_15() -> None:
    base = Share(80, 100, 0, 80.0)
    recent = Share(60, 100, 0, 60.0)  # 差 20
    # 差 < 15 になるのは学術誌 66 件（差 14）→ 6 件
    assert rows_to_flip(base, recent) == 6
    assert rows_to_flip(base, Share(70, 100, 0, 70.0)) is None  # 整合でない
