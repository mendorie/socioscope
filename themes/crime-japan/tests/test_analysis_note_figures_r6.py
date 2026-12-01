import pytest

from theme_crime_japan.analysis import a20261201_r6_trend_change as r6
from theme_crime_japan.analysis.a20261201_note_figures_r6 import (
    PART_LABEL,
    contrib_bars,
    plain_modus_label,
    top_bottom,
)


def _parts() -> dict[str, float]:
    return {
        "A": 2.0,
        "B": 5.0,
        "C": -18.0,
        "D": 41.0,
        r6.E_EXCL: 1.0,
        r6.NEW_KEY: 10.0,
        "F": -16.0,
    }


def test_contrib_bars_uses_plain_labels_sorted_by_value() -> None:
    bars = contrib_bars(_parts(), 25.0)
    assert [b[1] for b in bars] == [41.0, 10.0, 5.0, 2.0, 1.0, -16.0, -18.0]
    assert bars[0][0] == "知能犯（詐欺など）"
    assert bars[1][0] == "2023 年に新設された 2 罪種"
    assert bars[-1][0] == "窃盗犯"
    for label, _v in bars:
        assert not any(c in label for c in ("A", "B", "C", "D", "E", "F"))


def test_part_label_covers_exactly_the_seven_parts() -> None:
    assert set(PART_LABEL) == {"A", "B", "C", "D", r6.E_EXCL, r6.NEW_KEY, "F"}


def test_contrib_bars_rejects_sum_mismatch() -> None:
    with pytest.raises(ValueError, match="add up"):
        contrib_bars(_parts(), 26.0)


def test_contrib_bars_rejects_missing_or_extra_part() -> None:
    p = _parts()
    del p["F"]
    with pytest.raises(ValueError, match="parts"):
        contrib_bars(p, 41.0)
    p = _parts() | {"X": 0.0}
    with pytest.raises(ValueError, match="parts"):
        contrib_bars(p, 25.0)


def test_top_bottom_picks_largest_and_smallest() -> None:
    d = {"a": 5.0, "b": -3.0, "c": 9.0, "d": -10.0, "e": 1.0, "f": 0.0, "g": -1.0}
    top, bottom = top_bottom(d, 2)
    assert top == [("c", 9.0), ("a", 5.0)]
    assert bottom == [("d", -10.0), ("b", -3.0)]


def test_top_bottom_breaks_ties_by_key() -> None:
    top, bottom = top_bottom({"b": 1.0, "a": 1.0, "c": -1.0, "d": -1.0}, 1)
    assert top == [("a", 1.0)]
    assert bottom == [("c", -1.0)]


def test_top_bottom_rejects_overlap() -> None:
    with pytest.raises(ValueError, match="at least"):
        top_bottom({"a": 1.0, "b": 2.0, "c": 3.0}, 2)


def test_plain_modus_label_drops_code_and_rewrites_other() -> None:
    assert plain_modus_label("C-c-(23) 万引き") == "万引き"
    assert plain_modus_label("C-a-(16) 侵入盗その他") == "その他の侵入盗（区分に入らないもの）"
    assert plain_modus_label("C-c-(27) 非侵入盗その他") == "その他の非侵入盗（区分に入らないもの）"


def test_plain_modus_label_rejects_label_without_code() -> None:
    with pytest.raises(ValueError, match="code"):
        plain_modus_label("万引き")
