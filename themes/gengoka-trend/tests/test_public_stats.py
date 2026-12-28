import pytest

from theme_gengoka_trend.public_stats import COLUMNS, SERIES_IDS, load_rows, segments

HEAD = ",".join(COLUMNS)


def _line(series: str = "sns_use_internet_users", year: str = "2020", value: str = "73.8") -> str:
    return f"{series},{year},{value},percent,定義,https://example.org/a.pdf,資料,2026-12-27,注"


def _csv(*lines: str) -> bytes:
    return ("\n".join([HEAD, *lines]) + "\n").encode()


def test_values_are_read_as_written_and_sorted() -> None:
    rows = load_rows(_csv(_line(year="2021", value="78.7"), _line()))
    assert [(r.series, r.year, r.value) for r in rows] == [
        ("sns_use_internet_users", 2020, 73.8),
        ("sns_use_internet_users", 2021, 78.7),
    ]


@pytest.mark.parametrize(
    "data",
    [
        _csv(),
        _csv(_line(), _line(value="1.0")),
        _csv(_line(series="unknown")),
        _csv(_line(value="")),
        _csv(_line(value="100.1")),
        _csv(_line(value="nan")),
        _csv(_line().replace("percent", "人")),
        _csv(_line().replace("https", "ftp")),
        _csv(_line() + ",extra"),
        _csv(_line()).replace(b"note", b"memo", 1),
    ],
)
def test_bad_tables_stop(data: bytes) -> None:
    with pytest.raises(ValueError, match=r".+"):
        load_rows(data)


def test_segments_break_at_missing_years_and_definition_changes() -> None:
    v = {2015: 1.0, 2016: 2.0, 2017: 3.0, 2019: 4.0}
    assert segments(v, breaks=()) == [[2015, 2016, 2017], [2019]]
    # 2016 は「2015 年までと定義が違う最初の年」
    assert segments(v, breaks=(2016,)) == [[2015], [2016, 2017], [2019]]


def test_series_ids_are_the_six_adopted_series() -> None:
    assert len(SERIES_IDS) == 6
