from datetime import date, datetime

import pytest

from theme_gengoka_trend import trends
from theme_gengoka_trend.testing import trends_csv

NAME = "time_series_JP_20040101-0900_20040315-1601.csv"


def test_parse_reads_month_and_value_in_file_order() -> None:
    points = trends.parse(trends_csv([100, 0, 55]))

    assert [(p.year, p.month, p.value) for p in points] == [
        (2004, 1, 100),
        (2004, 2, 0),
        (2004, 3, 55),
    ]


def test_parse_crosses_the_year_end() -> None:
    points = trends.parse(trends_csv([1, 2, 3], start=(2004, 11)))

    assert [(p.year, p.month) for p in points] == [(2004, 11), (2004, 12), (2005, 1)]


def test_parse_accepts_bom_crlf_and_a_trailing_blank_line() -> None:
    plain = trends_csv([10, 20])
    dressed = b"\xef\xbb\xbf" + plain.replace(b"\n", b"\r\n") + b"\r\n"

    assert trends.parse(dressed) == trends.parse(plain)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (b"", "no header"),
        ('"Time","言語化"\n'.encode(), "no data rows"),
        ('"Time","見える化"\n"2004-01-01",1\n'.encode(), "header"),
        ('"Time","言語化","見える化"\n"2004-01-01",1,2\n'.encode(), "header"),
        ('"Month","言語化"\n"2004-01-01",1\n'.encode(), "header"),
        ('"Time","言語化: (日本)"\n"2004-01-01",1\n'.encode(), "header"),
        ('"Time","言語化"\n"2004-01-02",1\n'.encode(), "first day of a month"),
        ('"Time","言語化"\n"2004-13-01",1\n'.encode(), "first day of a month"),
        ('"Time","言語化"\n"2004-01",1\n'.encode(), "first day of a month"),
        ('"Time","言語化"\n"2004-01-01",1\n"2004-03-01",1\n'.encode(), "consecutive"),
        ('"Time","言語化"\n"2004-01-01",1\n"2004-01-01",1\n'.encode(), "consecutive"),
        ('"Time","言語化"\n"2004-02-01",1\n"2004-01-01",1\n'.encode(), "consecutive"),
        ('"Time","言語化"\n"2004-01-01",<1\n'.encode(), "integer 0..100"),
        ('"Time","言語化"\n"2004-01-01",101\n'.encode(), "integer 0..100"),
        ('"Time","言語化"\n"2004-01-01",-1\n'.encode(), "integer 0..100"),
        ('"Time","言語化"\n"2004-01-01",1.5\n'.encode(), "integer 0..100"),
        ('"Time","言語化"\n"2004-01-01",\n'.encode(), "integer 0..100"),
        ('"Time","言語化"\n"2004-01-01"\n'.encode(), "2 cells"),
        ('"Time","言語化"\n"2004-01-01",1,2\n'.encode(), "2 cells"),
        ('"Time","言語化"\n"2004-01-01",1\n'.encode("utf-16"), "UTF-8"),
        (b"<html>Sign in</html>", "header"),
    ],
)
def test_parse_fails_closed(payload: bytes, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        trends.parse(payload)


def test_file_info_reads_region_range_start_and_save_time() -> None:
    info = trends.file_info("time_series_JP_20040101-0900_20261214-1601.csv")

    assert info.geo == "JP"
    assert info.start == date(2004, 1, 1)
    assert info.saved_at == datetime(2026, 12, 14, 16, 1)  # noqa: DTZ001 (zone is not in the name)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("time_series_US_20040101-0900_20261214-1601.csv", "region"),
        ("time_series_JP_20040101-0900_20261214-1601 (1).csv", "file name"),
        ("multiTimeline.csv", "file name"),
        ("time_series_JP_20040101-0900_20261314-1601.csv", "file name"),
        ("time_series_JP_20040101-0900_20261214-2561.csv", "file name"),
        ("../time_series_JP_20040101-0900_20261214-1601.csv", "file name"),
    ],
)
def test_file_info_fails_closed(name: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        trends.file_info(name)


def test_monthly_rows_carry_provenance_and_flag_the_month_of_saving_as_partial() -> None:
    rows = trends.monthly_rows(NAME, trends_csv([7, 8, 9]))

    assert rows[0] == {
        "iso3": "JPN",
        "year": 2004,
        "month": 1,
        "term": "言語化",
        "value": 7,
        "raw_name": NAME,
        "saved_at": "2004-03-15T16:01",
        "partial": False,
        "source": "google_trends",
    }
    assert [(r["month"], r["partial"]) for r in rows] == [(1, False), (2, False), (3, True)]


def test_a_file_saved_on_the_last_day_of_a_month_still_has_a_partial_month() -> None:
    rows = trends.monthly_rows(
        "time_series_JP_20040101-0900_20040331-2359.csv", trends_csv([7, 8, 9])
    )

    assert [r["partial"] for r in rows] == [False, False, True]


def test_a_file_whose_last_month_is_before_the_month_of_saving_has_no_partial_month() -> None:
    rows = trends.monthly_rows(NAME, trends_csv([7, 8]))

    assert [r["partial"] for r in rows] == [False, False]


def test_monthly_rows_reject_content_that_contradicts_the_file_name() -> None:
    with pytest.raises(ValueError, match="starts at 2004-02"):
        trends.monthly_rows(NAME, trends_csv([7, 8], start=(2004, 2)))
    with pytest.raises(ValueError, match="after the save time"):
        trends.monthly_rows(NAME, trends_csv([7, 8, 9, 10]))


def test_panel_rows_are_monthly_index_rows_without_the_partial_month() -> None:
    panel = trends.panel_rows(trends.monthly_rows(NAME, trends_csv([7, 8, 9])))

    assert panel == [
        {
            "iso3": "JPN",
            "year": 2004,
            "month": m,
            "corpus": "search",
            "term": "言語化",
            "segment": "all",
            "metric": "index",
            "value": v,
            "source": "google_trends",
        }
        for m, v in ((1, 7), (2, 8))
    ]


def test_conditions_url_records_region_period_and_term_and_license_names_the_source() -> None:
    assert (
        trends.CONDITIONS_URL
        == "https://trends.google.com/trends/explore?date=all&geo=JP&q=%E8%A8%80%E8%AA%9E%E5%8C%96"
    )
    assert "Data source: Google Trends (https://www.google.com/trends)" in trends.LICENSE
