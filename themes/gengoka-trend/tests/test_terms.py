import pytest

from theme_gengoka_trend.terms import counts_as_target, preceding_chars


@pytest.mark.parametrize(
    "title",
    ["言語化の技術", "「好き」を言語化する", "思考の再言語化", "多言語化と言語化のあいだ"],
)
def test_titles_with_the_word_itself_count(title: str) -> None:
    assert counts_as_target(title)


@pytest.mark.parametrize(
    "title",
    ["Web サイトの多言語化", "二言語化する社会", "複言語化と教育", "言語学入門", ""],
)
def test_localisation_compounds_and_unrelated_titles_do_not_count(title: str) -> None:
    assert not counts_as_target(title)


def test_preceding_chars_reports_every_occurrence_for_the_report_table() -> None:
    assert preceding_chars("言語化と多言語化、非言語化") == ["", "多", "非"]
