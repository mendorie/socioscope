import math

import polars as pl
import pytest

from theme_gengoka_trend.analysis.a20261214_r1_takeoff import BASE, RECENT, SPAN
from theme_gengoka_trend.analysis.a20261228_r12_next import (
    ALL_TERMS,
    CHOSEN,
    EARLIER,
    GROUPS,
    NOT_CHOSEN,
    after_peak,
    check_unit,
    class_gains,
    group_counts,
    group_gains,
    rising_in_last_year,
    top_year,
)

YEARS = range(SPAN[0], SPAN[1] + 1)
TOTAL = dict.fromkeys(YEARS, 100_000)


def _s(**kw: int) -> dict[int, int]:
    return {y: kw.get(f"y{y}", 0) for y in YEARS}


def _row(year: int, bib: str, ndc: str | None, *, counted: bool = True) -> dict[str, object]:
    return {"term": "問い", "year": year, "bib_id": bib, "ndc2": ndc, "counted": counted}


def test_terms_follow_the_design() -> None:
    assert CHOSEN == ("答えのない", "問い", "意思決定", "解像度")
    assert len(NOT_CHOSEN) == 7
    assert len(EARLIER) == 5
    assert len(set(ALL_TERMS)) == 17  # 言語化 + 4 + 7 + 5
    assert set(GROUPS) == set(CHOSEN)


# ---- 最大の年の後 --------------------------------------------------------------------------------


def test_after_peak_gives_counts_and_shares_of_the_peak() -> None:
    total = {**TOTAL, 2011: 50_000}
    a = after_peak(_s(y2010=20, y2011=5, y2012=10, y2014=1), total, end=2025)
    assert (a.year, a.count) == (2010, 20)
    assert [(s.year, s.count) for s in a.steps] == [(2011, 5), (2012, 10), (2013, 0), (2014, 1)]
    assert [s.count_share for s in a.steps] == [0.25, 0.5, 0.0, 0.05]
    assert a.steps[0].rate_share == pytest.approx(0.5)  # 分母が半分


def test_after_peak_stops_at_the_end_year() -> None:
    a = after_peak(_s(y2023=8, y2024=4, y2025=2), TOTAL, end=2024)
    assert [s.year for s in a.steps] == [2024]
    assert after_peak(_s(y2025=2), TOTAL, end=2025).steps == ()


def test_after_peak_uses_the_rate_and_the_earlier_year_on_ties() -> None:
    a = after_peak(_s(y2010=9, y2020=8), {**TOTAL, 2020: 50_000}, end=2025)
    assert a.year == 2020
    assert after_peak(_s(y2010=9, y2020=9), TOTAL, end=2025).year == 2010


# ---- NDC の内訳 ----------------------------------------------------------------------------------


def test_class_gains_are_differences_of_mean_yearly_rates_and_add_up() -> None:
    rows = [
        _row(2005, "a", None),
        _row(2006, "b", "37"),
        _row(2023, "c", "37"),
        _row(2024, "d", "37"),
        _row(2025, "e", "14"),
        _row(2025, "f", "14", counted=False),
    ]
    g = {x.ndc: x for x in class_gains(rows, "問い", TOTAL)}
    assert (g["37"].base_n, g["37"].recent_n) == (1, 2)
    assert g["37"].gain == pytest.approx(2 / 3 - 0.1)
    assert g["none"].gain == pytest.approx(-0.1)
    assert g["14"].gain == pytest.approx(1 / 3)
    assert sum(x.gain for x in g.values()) == pytest.approx(3 / 3 - 0.2)
    assert [x.ndc for x in class_gains(rows, "問い", TOTAL)] == ["37", "14", "none"]


def test_group_gains_follow_the_groups_and_add_up() -> None:
    rows = [
        _row(2005, "a", None),
        _row(2023, "b", "37"),
        _row(2024, "c", "12"),
        _row(2025, "d", "33"),
    ]
    g = class_gains(rows, "問い", TOTAL)
    got = group_gains(g, GROUPS["問い"])
    assert got == pytest.approx([1 / 3, 1 / 3, 1 / 3, -0.1])


def test_top_year_takes_the_earlier_year_on_ties() -> None:
    assert top_year(_s(y2014=9, y2016=3, y2020=3), (2015, 2022)) == 2016


def test_group_counts_partition_the_rows() -> None:
    got = group_counts({"15": 2, "10": 1, "37": 3, "33": 4, "none": 5}, GROUPS["問い"])
    assert got == [("10〜19 哲学", 3), ("37 教育", 3), ("そのほか", 4), ("分類なし", 5)]


def test_kaizodo_groups_separate_science_technology_from_the_rest() -> None:
    got = dict(group_counts({"45": 1, "54": 2, "74": 3, "33": 4}, GROUPS["解像度"]))
    assert got["40〜59・74 自然科学・技術・写真"] == 6
    assert got["そのほか"] == 0
    assert got["33 経済"] == 4


def test_groups_do_not_overlap() -> None:
    for gs in GROUPS.values():
        allc = [c for _, cs in gs for c in cs]
        assert len(allc) == len(set(allc))


# ---- 選び取りを見せる一覧 ------------------------------------------------------------------------


def test_rising_in_last_year_compares_rates_with_both_earlier_periods() -> None:
    assert rising_in_last_year(_s(y2023=2, y2024=2, y2025=3), TOTAL)
    assert not rising_in_last_year(_s(y2023=2, y2024=3, y2025=3), TOTAL)
    # 冊数が同じでも分母が減れば比率は上がる
    assert rising_in_last_year(_s(y2024=3, y2025=3), {**TOTAL, 2025: 90_000})


# ---- 照合 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2])
def test_check_unit_stops_when_mart_and_titles_differ(n: int) -> None:
    base = {"corpus": "books", "month": 0, "term": "問い", "segment": "all"}
    panel = pl.DataFrame(
        [
            {**base, "year": y, "metric": m, "value": 0}
            for y in YEARS
            if y != 2020
            for m in ("hits", "api_hits")
        ]
        + [
            {**base, "year": 2020, "metric": "hits", "value": n},
            {**base, "year": 2020, "metric": "api_hits", "value": 2},
        ]
    )
    rows = [_row(2020, "a", "37"), _row(2020, "b", None, counted=False)]
    if n == 1:
        assert check_unit(panel, rows, "問い")[2020] == 1
    else:
        with pytest.raises(ValueError, match="hits"):
            check_unit(panel, rows, "問い")


def test_periods_are_the_registered_ones() -> None:
    assert (BASE, RECENT) == ((2005, 2014), (2023, 2025))
    assert math.isnan(after_peak(_s(), TOTAL, end=2025).steps[0].count_share)
