import numpy as np
import polars as pl
import pytest

from theme_crime_japan.analysis.a20261129_note_figures import prefecture_changes, signed


def test_signed_uses_unicode_minus() -> None:
    assert signed(-0.4851) == "−0.485"
    assert signed(0.25, 2) == "0.25"


def _frame(y0_b: float = 200.0) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "unit": ["a", "a", "a", "b", "b", "b"],
            "year": [2012, 2013, 2025, 2012, 2013, 2025],
            "x": [1.0, 1.5, 2.0, 0.5, 0.6, 1.5],
            "y_penal_code": [100.0, 90.0, 60.0, y0_b, 150.0, 150.0],
        }
    )


def test_prefecture_changes_orders_by_units() -> None:
    c = prefecture_changes(_frame(), 2012, 2025, ["b", "a"])
    assert c.units == ("b", "a")
    np.testing.assert_allclose(c.dx, [1.0, 1.0])
    np.testing.assert_allclose(c.dy, [-50.0, -40.0])
    np.testing.assert_allclose(c.y0, [200.0, 100.0])
    np.testing.assert_allclose(c.pct, [-25.0, -40.0])


def test_prefecture_changes_rejects_zero_base() -> None:
    with pytest.raises(ValueError, match="zero"):
        prefecture_changes(_frame(y0_b=0.0), 2012, 2025, ["a", "b"])


def test_prefecture_changes_rejects_missing_year() -> None:
    df = _frame().filter(~((pl.col("unit") == "a") & (pl.col("year") == 2025)))
    with pytest.raises(ValueError, match="missing"):
        prefecture_changes(df, 2012, 2025, ["a", "b"])
