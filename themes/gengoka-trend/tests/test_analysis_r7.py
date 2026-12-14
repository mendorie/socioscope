import pytest

from theme_gengoka_trend.analysis.a20261215_r7_months import (
    NDC2_TARGET,
    Book,
    dedupe_books,
    is_hit_title,
    judge_b3,
    monthly_counts,
    publisher_key,
    publisher_spread,
    window_count,
)


def row(bib: str, year: int, y: int | None, m: int | None, **kw: object) -> dict[str, object]:
    r: dict[str, object] = {
        "bib_id": bib,
        "year": year,
        "title": kw.get("title", "t"),
        "ndc2": kw.get("ndc2", "33"),
        "pub_year": y,
        "pub_month": m,
        "publisher": kw.get("publisher", "P"),
    }
    return r


def book(bib: str, y: int | None, m: int | None, ndc2: str | None = "33", pub: str = "P") -> Book:
    return Book(bib_id=bib, title="t", ndc2=ndc2, pub_year=y, pub_month=m, publisher=pub)


def test_ndc_list_is_the_design_list() -> None:
    assert NDC2_TARGET == ("15", "33", "36", "67", "80", "81")


# ---- hit --------------------------------------------------------------------------------------


def test_hit_title_matches_with_width_and_space_differences() -> None:
    assert is_hit_title("瞬時に「言語化できる人」が、うまくいく。")
    assert is_hit_title("瞬時に「言語化できる人」が、うまくいく")
    assert is_hit_title("瞬時に 「言語化できる人」 が, うまくいく")
    assert not is_hit_title("言語化できる人の習慣")
    assert not is_hit_title("瞬時に伝わる言語化")


# ---- dedupe -------------------------------------------------------------------------------------


def test_dedupe_keeps_one_book_per_bib_id() -> None:
    rows = [row("a", 2003, 2006, 5), row("a", 2005, 2006, 5), row("b", 2023, 2023, 4)]
    out = dedupe_books(rows)
    assert [b.bib_id for b in out] == ["a", "b"]
    assert out[0].pub_year == 2006
    assert out[0].pub_month == 5


def test_dedupe_stops_when_the_same_bib_has_different_dates_or_ndc() -> None:
    with pytest.raises(ValueError, match="differ"):
        dedupe_books([row("a", 2003, 2006, 5), row("a", 2004, 2006, 6)])
    with pytest.raises(ValueError, match="differ"):
        dedupe_books([row("a", 2003, 2006, 5, ndc2="33"), row("a", 2004, 2006, 5, ndc2="81")])


# ---- window -------------------------------------------------------------------------------------


def test_window_count_bounds_and_filters() -> None:
    books = [
        book("jan", 2023, 1),
        book("oct", 2023, 10),
        book("nov", 2023, 11),  # 窓の外
        book("dec22", 2022, 12),  # 窓の外
        book("nomonth", 2023, None),  # 月なしは数えない
        book("ndc49", 2023, 5, ndc2="49"),  # 綱が対象外
        book("nondc", 2023, 5, ndc2=None),
        book("hit", 2023, 4),  # ヒット作は除く
        *(book(f"n{c}", 2023, 6, ndc2=c) for c in ("15", "36", "67", "80", "81")),
    ]
    w = window_count(books, exclude={"hit"})
    assert sorted(w.counted) == ["jan", "n15", "n36", "n67", "n80", "n81", "oct"]
    assert w.no_month == 1
    assert w.other_ndc == 1
    assert w.no_ndc == 1
    w7 = window_count(books, end=(2023, 7), exclude={"hit"})
    assert sorted(w7.counted) == ["jan", "n15", "n36", "n67", "n80", "n81"]


@pytest.mark.parametrize(
    ("n", "want"),
    [(0, "low"), (1, "low"), (2, "mid"), (3, "mid"), (4, "high"), (9, "high")],
)
def test_judge_b3(n: int, want: str) -> None:
    texts = {
        "low": "追随と矛盾しない",
        "mid": "判別できない",
        "high": "ヒット作と同じ時期に、別々に企画された本が出ていた（追随だけでは説明できない）",
    }
    assert judge_b3(n) == texts[want]


# ---- monthly ------------------------------------------------------------------------------------


def test_monthly_counts_fill_every_month_and_skip_missing_months() -> None:
    books = [book("a", 2022, 1), book("b", 2022, 1), book("c", 2022, 3), book("d", 2022, None)]
    out = monthly_counts(books, (2022, 1), (2022, 3))
    assert out == {(2022, 1): 2, (2022, 2): 0, (2022, 3): 1}


# ---- publishers ---------------------------------------------------------------------------------


def test_publisher_key_normalises_width_and_spaces_and_takes_the_first_name() -> None:
    assert publisher_key("ＡＢＣ 出版|別名") == "ABC出版"
    assert publisher_key(None) is None
    assert publisher_key(" ") is None


def test_publisher_spread_counts_single_and_multi_publishers() -> None:
    books = [
        book("a", 2023, 1, pub="X"),
        book("b", 2023, 2, pub="Ｘ"),
        book("c", 2023, 3, pub="Y"),
        book("d", 2023, 4, pub=""),
    ]
    s = publisher_spread(books)
    assert s.publishers == 2
    assert s.single == 1
    assert s.multi == 1
    assert s.max_books == 2
    assert s.no_publisher == 1
    assert s.books_by_multi == 2
