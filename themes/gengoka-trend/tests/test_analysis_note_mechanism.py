from pathlib import Path

from theme_gengoka_trend.analysis.a20261229_note_mechanism import (
    LINKS,
    fig_mechanism,
    nodes,
)

PNG = b"\x89PNG\r\n\x1a\n"


def test_nodes_carry_the_numbers_of_the_part2_evidence() -> None:
    by_key = {n.key: n for n in nodes()}
    assert list(by_key) == ["skills", "sns", "telework", "worry", "name", "publish", "ai"]
    assert "82.0〜87.0%" in "".join(by_key["skills"].lines)
    assert "48.9% → 78.7%" in "".join(by_key["sns"].lines)
    assert "20.2% → 47.5%" in "".join(by_key["telework"].lines)
    assert "11 冊" in "".join(by_key["publish"].lines)
    assert "30 冊（暫定）" in "".join(by_key["publish"].lines)
    assert "152 冊" in "".join(by_key["ai"].lines)


def test_only_what_the_data_shows_is_marked_as_data() -> None:
    basis = {n.key: n.basis for n in nodes()}
    assert basis == {
        "skills": "data",
        "sns": "data",
        "telework": "data",
        "worry": "view",
        "name": "view",
        "publish": "data",
        "ai": "data",
    }
    # 箱と箱のつながりは、すべて著者の解釈（データで確かめていない）
    keys = set(basis)
    assert all(a in keys and b in keys for a, b, _ in LINKS)
    assert {(a, b) for a, b, _ in LINKS} == {
        ("skills", "worry"),
        ("sns", "worry"),
        ("telework", "worry"),
        ("worry", "name"),
        ("name", "publish"),
        ("ai", "publish"),
    }


def test_figure_is_written_and_deterministic(tmp_path: Path) -> None:
    fig_mechanism(tmp_path / "a.png")
    fig_mechanism(tmp_path / "b.png")
    assert (tmp_path / "a.png").read_bytes().startswith(PNG)
    assert (tmp_path / "a.png").read_bytes() == (tmp_path / "b.png").read_bytes()
