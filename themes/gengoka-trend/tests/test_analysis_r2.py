import math

import pytest

from theme_gengoka_trend.analysis.a20261214_r2_fields import (
    FOCAL,
    NDC2_NAMES,
    books_to_flip,
    class_counts,
    edition_counts,
    effective_number,
    increase_by_class,
    judge_h2a,
    judge_h2b,
    largest,
    rarefied_richness,
    share_of,
    top_k,
)

# ---- effective_number ---------------------------------------------------------------------------


def test_effective_number_of_equal_classes_is_the_number_of_classes() -> None:
    assert effective_number({"33": 4, "81": 4, "15": 4}) == pytest.approx(3.0)


def test_effective_number_of_one_class_is_one() -> None:
    assert effective_number({"33": 7}) == pytest.approx(1.0)


def test_effective_number_matches_exp_shannon_and_ignores_zero_classes() -> None:
    # p = (3/4, 1/4): H = −(0.75 ln 0.75 + 0.25 ln 0.25)
    h = -(0.75 * math.log(0.75) + 0.25 * math.log(0.25))
    assert effective_number({"33": 3, "81": 1, "15": 0}) == pytest.approx(math.exp(h))


def test_effective_number_is_nan_without_books() -> None:
    assert math.isnan(effective_number({}))
    assert math.isnan(effective_number({"33": 0}))


def test_effective_number_refuses_negative_counts() -> None:
    with pytest.raises(ValueError, match="negative"):
        effective_number({"33": -1})


# ---- rarefied_richness --------------------------------------------------------------------------


def test_rarefied_richness_with_the_full_sample_is_the_observed_number_of_classes() -> None:
    assert rarefied_richness({"33": 5, "81": 2, "15": 1}, 8) == pytest.approx(3.0)


def test_rarefied_richness_of_one_book_is_one() -> None:
    assert rarefied_richness({"33": 5, "81": 2, "15": 1}, 1) == pytest.approx(1.0)


def test_rarefied_richness_uses_the_hypergeometric_expectation() -> None:
    # N = 4（33 が 3 冊、81 が 1 冊）、n = 2。C(4,2) = 6 通り。
    # 33 が入らない組 C(1,2) = 0 → 1、81 が入らない組 C(3,2) = 3 → 1 − 3/6 = 0.5。期待値 1.5
    assert rarefied_richness({"33": 3, "81": 1}, 2) == pytest.approx(1.5)


def test_rarefied_richness_of_two_from_two_equal_halves() -> None:
    # 2 冊ずつ 2 綱から 2 冊: 同じ綱の組は 2/6 → 期待値 1 × 2/6 + 2 × 4/6 = 5/3
    assert rarefied_richness({"a": 2, "b": 2}, 2) == pytest.approx(5 / 3)


def test_rarefied_richness_refuses_n_outside_one_to_total() -> None:
    with pytest.raises(ValueError, match="n"):
        rarefied_richness({"33": 2}, 3)
    with pytest.raises(ValueError, match="n"):
        rarefied_richness({"33": 2}, 0)


# ---- judge_h2a ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ratio", "label"),
    [(1.5, "整合"), (2.0, "整合"), (1.4999, "部分的"), (1.2, "部分的"), (1.1999, "不支持")],
)
def test_judge_h2a_bands_when_the_base_period_has_enough_books(ratio: float, label: str) -> None:
    assert judge_h2a(ratio, base_n=30) == label


def test_judge_h2a_is_undecidable_below_thirty_base_books() -> None:
    assert judge_h2a(5.0, base_n=29) == "判定不能"
    assert judge_h2a(5.0, base_n=0) == "判定不能"


def test_judge_h2a_is_undecidable_for_nan() -> None:
    assert judge_h2a(math.nan, base_n=100) == "判定不能"


def test_judge_h2a_rounding_does_not_move_the_edge() -> None:
    assert judge_h2a(0.1 * 15, base_n=30) == "整合"  # 1.5000000000000002


# ---- increase_by_class / share_of / judge_h2b ---------------------------------------------------


def test_increase_is_the_difference_of_annual_means() -> None:
    base = {"49": 1, "94": 1}  # 10 年 → 0.1 冊/年
    recent = {"33": 6, "49": 3}  # 6 年 → 1.0、0.5 冊/年
    inc = increase_by_class(base, 10, recent, 6)
    assert inc == pytest.approx({"33": 1.0, "49": 0.4, "94": -0.1})


def test_increase_refuses_a_period_without_years() -> None:
    with pytest.raises(ValueError, match="years"):
        increase_by_class({"33": 1}, 0, {"33": 1}, 6)


def test_share_of_the_focal_classes_in_the_total_increase() -> None:
    inc = {"33": 1.0, "81": 0.5, "49": 0.4, "94": -0.1}  # 合計 1.8
    assert share_of(inc, FOCAL) == pytest.approx(1.5 / 1.8)


def test_share_can_leave_out_classes_that_shrank() -> None:
    inc = {"33": 1.0, "81": 0.5, "49": 0.4, "94": -0.1}  # 増えた綱の合計 1.9
    assert share_of(inc, FOCAL, positive_only=True) == pytest.approx(1.5 / 1.9)


def test_share_positive_only_is_nan_without_any_increase() -> None:
    assert math.isnan(share_of({"33": -0.5, "49": 0.0}, FOCAL, positive_only=True))


def test_share_is_nan_when_the_total_increase_is_not_positive() -> None:
    assert math.isnan(share_of({"33": 0.5, "49": -0.5}, FOCAL))
    assert math.isnan(share_of({}, FOCAL))


def test_share_can_exceed_one_when_other_classes_shrink() -> None:
    assert share_of({"33": 1.0, "49": -0.5}, FOCAL) == pytest.approx(2.0)


@pytest.mark.parametrize(
    ("share", "label"),
    [(0.5, "整合"), (0.9, "整合"), (0.4999, "部分的"), (0.3, "部分的"), (0.2999, "不支持")],
)
def test_judge_h2b_bands(share: float, label: str) -> None:
    assert judge_h2b(share) == label


def test_judge_h2b_is_undecidable_for_nan() -> None:
    assert judge_h2b(math.nan) == "判定不能"


def test_books_to_flip_counts_books_moved_out_of_the_focal_classes() -> None:
    # 基準 0、比較期 6 年に 4 綱 6 冊・ほか 4 冊 → 割合 0.6（整合）。
    # 1 冊を 4 綱からほかへ移すと 5/10 = 0.5（整合のまま）、2 冊で 0.4（部分的）
    recent = {"33": 6, "49": 4}
    assert books_to_flip({}, 10, recent, 6) == 2


def test_books_to_flip_is_none_when_no_move_changes_the_label() -> None:
    # 4 綱が 0 冊: 移せる本が無い
    assert books_to_flip({}, 10, {"49": 3}, 6) is None


def test_focal_classes_are_the_preregistered_four() -> None:
    assert FOCAL == ("15", "33", "80", "81")


# ---- top_k / largest ----------------------------------------------------------------------------


def test_top_k_orders_by_count_then_code_and_reports_ties_at_the_edge() -> None:
    c = {"36": 3, "33": 22, "81": 8, "80": 6, "15": 5, "67": 5, "49": 1}
    top, tied = top_k(c, 5)
    assert top == [("33", 22), ("81", 8), ("80", 6), ("15", 5), ("67", 5)]
    assert tied == []
    top4, tied4 = top_k(c, 4)
    assert top4 == [("33", 22), ("81", 8), ("80", 6), ("15", 5)]
    assert tied4 == ["67"]  # 4 位と同数で表から外れた綱


def test_top_k_with_fewer_classes_than_k_and_zero_counts() -> None:
    top, tied = top_k({"49": 1, "94": 1, "33": 0}, 5)
    assert top == [("49", 1), ("94", 1)]
    assert tied == []


def test_largest_returns_every_class_tied_at_the_maximum() -> None:
    assert largest({"49": 1, "94": 1, "33": 0}) == ["49", "94"]
    assert largest({"33": 6, "81": 1}) == ["33"]
    assert largest({}) == []


# ---- class_counts -------------------------------------------------------------------------------


ROWS = [
    # 研究成果報告書: 同じ書誌が検索した年 2004・2005 に出る。出版年 2003、NDC なし
    {"bib_id": "k", "year": 2004, "issued": "2003", "ndc2": None, "counted": True},
    {"bib_id": "k", "year": 2005, "issued": "2003", "ndc2": None, "counted": True},
    {"bib_id": "a", "year": 2005, "issued": "2005", "ndc2": "49", "counted": True},
    {"bib_id": "b", "year": 2009, "issued": "2009", "ndc2": "94", "counted": True},
    {"bib_id": "m", "year": 2009, "issued": "2009", "ndc2": "33", "counted": False},  # 多言語化
    {"bib_id": "c", "year": 2023, "issued": "2023", "ndc2": "33", "counted": True},
    {"bib_id": "d", "year": 2024, "issued": "2024", "ndc2": "33", "counted": True},
]


def test_class_counts_by_searched_year_counts_every_row_in_the_period() -> None:
    cl, none = class_counts(ROWS, (2005, 2014), by="searched")
    assert cl == {"49": 1, "94": 1}
    assert none == 1  # 検索した年 2005 の報告書（2003 年出版）


def test_class_counts_by_issued_year_counts_each_bib_once() -> None:
    cl, none = class_counts(ROWS, (2005, 2014), by="issued")
    assert cl == {"49": 1, "94": 1}
    assert none == 0  # 報告書は出版年 2003 なので入らない
    cl2, none2 = class_counts(ROWS, (2000, 2004), by="issued")
    assert (cl2, none2) == ({}, 1)


def test_class_counts_skips_rows_that_were_not_counted() -> None:
    cl, _ = class_counts(ROWS, (2009, 2009), by="searched")
    assert cl == {"94": 1}


def test_class_counts_refuses_one_bib_with_two_classes() -> None:
    rows = [
        {"bib_id": "a", "year": 2005, "issued": "2005", "ndc2": "49", "counted": True},
        {"bib_id": "a", "year": 2006, "issued": "2005", "ndc2": "36", "counted": True},
    ]
    with pytest.raises(ValueError, match="class"):
        class_counts(rows, (2005, 2014), by="issued")


# ---- edition_counts / names ---------------------------------------------------------------------


def test_edition_counts_by_period() -> None:
    rows = [
        {"bib_id": "a", "year": 2005, "issued": "2005", "ndc_edition": 9, "counted": True},
        {"bib_id": "k", "year": 2006, "issued": "2003", "ndc_edition": None, "counted": True},
        {"bib_id": "c", "year": 2023, "issued": "2023", "ndc_edition": 10, "counted": True},
        {"bib_id": "x", "year": 2023, "issued": "2023", "ndc_edition": 10, "counted": False},
    ]
    assert edition_counts(rows, (2005, 2014)) == {"ndc10": 0, "ndc9": 1, "なし": 1}
    assert edition_counts(rows, (2020, 2025)) == {"ndc10": 1, "ndc9": 0, "なし": 0}


def test_every_two_digit_class_has_a_name() -> None:
    assert len(NDC2_NAMES) == 100
    assert NDC2_NAMES["33"] == "経済"
    assert NDC2_NAMES["81"] == "日本語"
