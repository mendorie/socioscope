from pathlib import Path

import pytest

from theme_gengoka_trend.analysis.a20261217_note_figures import NAVY, ORANGE
from theme_gengoka_trend.analysis.a20261228_note_figures_part3 import (
    EXPECTED_BOOKS,
    EXPECTED_NEXT,
    EXPECTED_STATS,
    MARK_YEAR,
    NEXT_TERMS,
    NEXT_YEARS,
    STATS,
    WHY_TERMS,
    WHY_YEARS,
    fig_term_books,
    fig_why_stats,
    pick,
    stat_values,
    term_color,
)
from theme_gengoka_trend.analysis.a20261228_r12_next import CHOSEN
from theme_gengoka_trend.public_stats import StatRow

PNG = b"\x89PNG\r\n\x1a\n"


def _row(series: str, year: int, value: float) -> StatRow:
    return StatRow.model_validate(
        {
            "series": series,
            "year": year,
            "value": value,
            "unit": "percent",
            "definition": "d",
            "source_url": "https://example.com/",
            "source_title": "t",
            "retrieved": "2026-12-27",
            "note": "n",
        }
    )


def test_only_the_target_is_orange() -> None:
    assert term_color("言語化") == ORANGE
    assert {term_color(t) for t in (*WHY_TERMS, *NEXT_TERMS) if t != "言語化"} == {NAVY}


def test_pick_keeps_only_the_shown_years_in_order() -> None:
    assert pick({2016: 3, 2014: 1, 2015: 2}, [2015, 2016]) == {2015: 2, 2016: 3}


def test_pick_rejects_a_missing_year() -> None:
    with pytest.raises(ValueError, match="2017"):
        pick({2015: 2, 2016: 3}, [2016, 2017])


def test_stat_values_reads_one_series_and_keeps_gaps() -> None:
    rows = [
        _row("sns_use_internet_users", 2015, 48.9),
        _row("keidanren_communication_ability", 2014, 82.8),
        _row("keidanren_communication_ability", 2016, 87.0),
    ]
    assert stat_values(rows, "keidanren_communication_ability") == {2014: 82.8, 2016: 87.0}


def test_stat_values_rejects_a_series_without_rows() -> None:
    with pytest.raises(ValueError, match="no rows"):
        stat_values([_row("sns_use_internet_users", 2015, 48.9)], "telework_adoption_enterprise")


def test_expected_values_cover_every_bar_and_point_shown() -> None:
    assert WHY_TERMS[0] == NEXT_TERMS[0] == "言語化"
    assert set(NEXT_TERMS[1:]) == set(CHOSEN)
    assert set(EXPECTED_BOOKS) == set(WHY_TERMS)
    assert all(list(v) == list(WHY_YEARS) for v in EXPECTED_BOOKS.values())
    assert set(EXPECTED_NEXT) == set(NEXT_TERMS)
    assert all(list(v) == list(NEXT_YEARS) for v in EXPECTED_NEXT.values())
    assert set(EXPECTED_STATS) == {s for s, _ in STATS}
    assert 2015 not in EXPECTED_STATS["keidanren_communication_ability"]
    assert MARK_YEAR in WHY_YEARS


def test_the_two_book_figures_agree_on_the_target() -> None:
    a, b = EXPECTED_BOOKS["言語化"], EXPECTED_NEXT["言語化"]
    assert {y: a[y] for y in NEXT_YEARS} == b


def test_figures_are_written_and_deterministic(tmp_path: Path) -> None:
    for n in ("a", "b"):
        fig_term_books(EXPECTED_NEXT, NEXT_TERMS, ["注"], tmp_path / f"{n}.png", mark=None)
        fig_why_stats(EXPECTED_STATS, tmp_path / f"{n}_s.png")
    assert (tmp_path / "a.png").read_bytes().startswith(PNG)
    assert (tmp_path / "a.png").read_bytes() == (tmp_path / "b.png").read_bytes()
    assert (tmp_path / "a_s.png").read_bytes() == (tmp_path / "b_s.png").read_bytes()
