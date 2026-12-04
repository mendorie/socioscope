import polars as pl
import pytest

from theme_crime_japan.analysis.a20261129_r4_prefecture import (
    CATEGORIES,
    UNITS,
    YEARS,
    added_offense_share,
    build_frame,
    long_difference,
    pref_name,
)


def _inputs() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    keys = [(u, y) for u in UNITS for y in YEARS]
    jinsui = pl.DataFrame(
        {
            "year": [y for _u, y in keys],
            "unit": [u for u, _y in keys],
            "population_thousand": [1000 + i for i in range(len(keys))],
        }
    )
    zairyu = pl.DataFrame(
        {
            "year": [y for _u, y in keys] + list(YEARS),
            "unit": [u for u, _y in keys] + ["unknown"] * len(YEARS),
            "foreign_residents": [20_000 + i for i in range(len(keys))] + [99_999] * len(YEARS),
        }
    )
    rows = []
    for c in CATEGORIES:
        for i, (u, y) in enumerate(keys):
            rows.append((y, u, c, "total", "recognized_cases", 5_000 + i, "npa_hanzai_tokei"))
            # 別の metric・別の source の行は使わない
            rows.append((y, u, c, "total", "cleared_cases", 1, "npa_hanzai_tokei"))
    panel = pl.DataFrame(
        rows,
        schema=["year", "unit", "category", "group", "metric", "value", "source"],
        orient="row",
    )
    return panel, jinsui, zairyu


def test_build_frame_rates_and_unknown_excluded() -> None:
    panel, jinsui, zairyu = _inputs()
    df, unknown = build_frame(panel, jinsui, zairyu)
    assert df.height == 47 * 14
    r = df.filter((pl.col("unit") == "pref:01") & (pl.col("year") == YEARS[0])).row(0, named=True)
    assert r["pop"] == 1_000_000
    assert r["x"] == pytest.approx(20_000 / 1_000_000 * 100)
    assert r["y_penal_code"] == pytest.approx(5_000 / 1_000_000 * 100_000)
    assert set(df["unit"].to_list()) == set(UNITS)  # unknown は x に入らない
    assert unknown["unknown"].to_list() == [99_999] * len(YEARS)


def test_build_frame_stops_on_null_missing_or_duplicate() -> None:
    panel, jinsui, zairyu = _inputs()
    with pytest.raises(ValueError, match="NULL"):
        build_frame(
            panel.with_columns(
                value=pl.when((pl.col("unit") == "pref:05") & (pl.col("category") == "juyo"))
                .then(None)
                .otherwise(pl.col("value"))
            ),
            jinsui,
            zairyu,
        )
    with pytest.raises(ValueError, match="unit-year"):
        build_frame(panel, jinsui.filter(pl.col("unit") != "pref:47"), zairyu)
    with pytest.raises(ValueError, match="unit-year"):
        build_frame(pl.concat([panel, panel.head(1)]), jinsui, zairyu)
    with pytest.raises(ValueError, match="unknown"):
        build_frame(panel, jinsui, zairyu.filter(pl.col("unit") != "unknown"))


def test_long_difference() -> None:
    df = pl.DataFrame(
        {"unit": ["a", "a", "a", "b", "b", "b"], "year": [1, 2, 3] * 2, "v": [1.0, 5, 4, 2, 0, -1]}
    )
    assert long_difference(df, "v", 1, 3) == {"a": 3.0, "b": -3.0}
    with pytest.raises(ValueError):
        long_difference(df.filter(~((pl.col("unit") == "b") & (pl.col("year") == 3))), "v", 1, 3)


def test_pref_name() -> None:
    assert pref_name("pref:01") == "北海道"
    assert pref_name("pref:13") == "東京都"
    assert pref_name("pref:26") == "京都府"
    assert pref_name("pref:27") == "大阪府"
    assert pref_name("pref:10") == "群馬県"


def _offenses(years: tuple[int, ...] = (2023, 2024, 2025)) -> pl.DataFrame:
    rows = []
    for y in years:
        ed = {2023: "R05", 2024: "R06", 2025: "R07"}[y]
        for i, u in enumerate(UNITS):
            rows.append((y, u, "E-c", "E-c 性的姿態撮影等処罰法", 10 + i, ed))
            rows.append((y, u, "E-b-4", "E-b-4 面会要求等", 1, ed))
            rows.append((y, u, "E-a", "E-a 賭博", 99, ed))  # 使わない
        rows.append(
            (y, "national", "E-c", "E-c 性的姿態撮影等処罰法", sum(10 + i for i in range(47)), ed)
        )
        rows.append((y, "national", "E-b-4", "E-b-4 面会要求等", 47, ed))
    return pl.DataFrame(
        rows,
        schema=["year", "unit", "crime_code", "crime_label", "recognized_cases", "edition"],
        orient="row",
    )


def test_added_offense_share() -> None:
    panel, jinsui, zairyu = _inputs()
    df, _ = build_frame(panel, jinsui, zairyu)
    out = added_offense_share(_offenses(), df)
    assert out.height == 47 * 3
    r = out.filter((pl.col("unit") == "pref:01") & (pl.col("year") == 2023)).row(0, named=True)
    base = df.filter((pl.col("unit") == "pref:01") & (pl.col("year") == 2023))["cases_penal_code"]
    assert r["added"] == 11
    assert r["share"] == pytest.approx(11 / base.item())


def test_added_offense_share_stops_on_gaps() -> None:
    panel, jinsui, zairyu = _inputs()
    df, _ = build_frame(panel, jinsui, zairyu)
    off = _offenses()
    with pytest.raises(ValueError):
        added_offense_share(
            off.filter(~((pl.col("unit") == "pref:03") & (pl.col("year") == 2024))), df
        )
    with pytest.raises(ValueError, match="national"):
        added_offense_share(
            off.with_columns(
                recognized_cases=pl.when(pl.col("unit") == "national")
                .then(pl.col("recognized_cases") + 1)
                .otherwise(pl.col("recognized_cases"))
            ),
            df,
        )
