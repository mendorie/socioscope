import math

import pytest

from theme_crime_japan.analysis.a20261201_r6_trend_change import (
    contributions,
    drop_return_group,
    excluded_below_threshold,
    level_label,
    loglinear_extension,
    parent_code,
    pattern_types,
    pick_editions,
    same_offense,
)

# ---- 年版の選択


def test_pick_editions_uses_the_primary_edition_where_it_covers_the_year() -> None:
    cov = {"R03": (2012, 2021), "R06": (2015, 2024), "R07": (2016, 2025)}
    out = pick_editions(cov, range(2012, 2026), primary="R07")
    assert {y: out[y] for y in range(2016, 2026)} == dict.fromkeys(range(2016, 2026), "R07")
    # 主の年版に無い年は、その年を含む年版のうち最も新しいもの
    assert out[2015] == "R06"
    assert out[2012] == "R03"
    assert out[2013] == "R03"


def test_pick_editions_stops_when_a_year_is_not_covered() -> None:
    with pytest.raises(ValueError, match="2011"):
        pick_editions({"R07": (2016, 2025), "H30": (2012, 2018)}, [2011, 2016], primary="R07")
    with pytest.raises(ValueError, match="primary"):
        pick_editions({"H30": (2009, 2018)}, [2012], primary="R07")


# ---- 罪名の照合


def test_same_offense_accepts_only_the_known_renames() -> None:
    assert same_offense("A-d 強姦（致死傷を含む）", "A-d 不同意性交等（致死傷を含む）")
    assert same_offense("A-d 強制性交等（致死傷を含む）", "A-d 不同意性交等（致死傷を含む）")
    assert same_offense(
        "E-b-1 強制わいせつ罪（致死傷を含む）", "E-b-1 不同意わいせつ罪（致死傷を含む）"
    )
    assert same_offense("F-40 決闘罪ニ関スル件", "F-40 決闘罪に関する件")
    assert same_offense("B-b 暴行", "B-b 暴行")
    # 別の罪種・別のコード
    assert not same_offense("B-b 暴行", "B-b 傷害")
    assert not same_offense("B-b 暴行", "B-c 暴行")


# ---- 寄与


def test_contributions_return_differences_and_shares_that_add_up() -> None:
    start = {"a": 100.0, "b": 50.0, "c": 10.0}
    end = {"a": 90.0, "b": 80.0, "c": 10.0}
    out = contributions(start, end, total_start=160.0, total_end=180.0)
    assert out["a"] == (-10.0, pytest.approx(-0.5))
    assert out["b"] == (30.0, pytest.approx(1.5))
    assert out["c"] == (0.0, 0.0)


def test_contributions_stop_when_the_parts_do_not_add_up_to_the_total() -> None:
    with pytest.raises(ValueError, match="add up"):
        contributions({"a": 1.0, "b": 1.0}, {"a": 2.0, "b": 2.0}, total_start=2.0, total_end=5.0)
    with pytest.raises(ValueError, match="add up"):
        contributions({"a": 1.0}, {"a": 2.0}, total_start=1.5, total_end=2.0)
    # 系列の欠け
    with pytest.raises(ValueError, match="b"):
        contributions({"a": 1.0, "b": 1.0}, {"a": 2.0}, total_start=2.0, total_end=2.0)


def test_contributions_tolerate_float_rounding_of_per_capita_rates() -> None:
    pop0, pop1 = 126_167_000.0, 123_000_000.0
    c0, c1 = {"a": 532_565.0, "b": 215_994.0}, {"a": 500_000.0, "b": 274_142.0}
    r0 = {k: v / pop0 * 1e5 for k, v in c0.items()}
    r1 = {k: v / pop1 * 1e5 for k, v in c1.items()}
    out = contributions(
        r0, r1, total_start=748_559.0 / pop0 * 1e5, total_end=774_142.0 / pop1 * 1e5
    )
    assert sum(s for _, s in out.values()) == pytest.approx(1.0)


# ---- 2019 年比の区分


def test_level_label_uses_the_design_bands() -> None:
    assert level_label(1.10) == "上回る"
    assert level_label(1.2) == "上回る"
    assert level_label(1.0999) == "同じ水準"
    assert level_label(0.90) == "同じ水準"
    assert level_label(0.8999) == "下回る"
    # 浮動小数の丸めで境界が動かない
    assert level_label(0.55 + 0.55) == "上回る"
    assert level_label(0.3 * 3) == "同じ水準"
    assert level_label(math.nan) == "–"


# ---- 対数線形の延長


def test_loglinear_extension_recovers_an_exact_exponential_trend() -> None:
    s = {y: 100.0 * 0.9 ** (y - 2016) for y in range(2012, 2026)}
    assert loglinear_extension(s, range(2016, 2020), 2025) == pytest.approx(100.0 * 0.9**9)
    assert loglinear_extension(s, range(2012, 2020), 2025) == pytest.approx(100.0 * 0.9**9)


def test_loglinear_extension_is_a_least_squares_line_on_the_log_scale() -> None:
    # log 値 0, 0, 2, 2 → 傾き 0.8, 切片（中心 2017.5）1 → 2025 年 = exp(1 + 0.8 × 7.5)
    s = {2016: 1.0, 2017: 1.0, 2018: math.e**2, 2019: math.e**2}
    assert loglinear_extension(s, range(2016, 2020), 2025) == pytest.approx(math.exp(1 + 0.8 * 7.5))


def test_loglinear_extension_stops_on_missing_or_non_positive_values() -> None:
    with pytest.raises(ValueError, match="2018"):
        loglinear_extension({2016: 1.0, 2017: 1.0, 2019: 1.0}, range(2016, 2020), 2025)
    with pytest.raises(ValueError, match="positive"):
        loglinear_extension({2016: 1.0, 2017: 0.0, 2018: 1.0, 2019: 1.0}, range(2016, 2020), 2025)
    with pytest.raises(ValueError, match="window"):
        loglinear_extension({2019: 1.0}, [2019], 2025)


# ---- 落ち込みと戻り、型


def test_drop_return_group_follows_item_4() -> None:
    # 落ち込みが大きく（2021/2019 < 0.90）、2025 年が 2019 年と同じ水準以下（< 1.10）
    assert drop_return_group(0.7, 0.95) == "落ち込み・2019 年の水準以下"
    assert drop_return_group(0.7, 0.5) == "落ち込み・2019 年の水準以下"
    # 落ち込まず（≥ 0.90）、2025 年が 2019 年を上回る（≥ 1.10）
    assert drop_return_group(0.90, 1.10) == "落ち込まず・上回る"
    # どちらでもない
    assert drop_return_group(0.7, 1.3) == "落ち込み・上回る"
    assert drop_return_group(1.0, 1.0) == "落ち込まず・2019 年の水準以下"


def test_pattern_types_mark_a_b_d() -> None:
    # (a) 落ち込んで（< 0.90）2019 年の水準に戻った（2025/2019 ≥ 0.90）
    assert pattern_types(drop=0.7, level=0.95, vs_extension=0.8) == ("a",)
    assert pattern_types(drop=0.7, level=1.3, vs_extension=2.0) == ("a",)
    # (b) 落ち込まず（≥ 0.90）2019 年を上回る（≥ 1.10）
    assert pattern_types(drop=0.95, level=1.3, vs_extension=2.0) == ("b",)
    # (d) 延長値より多い（> 1）が 2019 年は上回らない（< 1.10）
    assert pattern_types(drop=0.95, level=0.95, vs_extension=1.2) == ("d",)
    assert pattern_types(drop=0.7, level=0.95, vs_extension=1.2) == ("a", "d")
    # どれにも当たらない
    assert pattern_types(drop=0.7, level=0.5, vs_extension=0.9) == ()
    assert pattern_types(drop=0.95, level=0.95, vs_extension=1.0) == ()


# ---- 閾値未満の系列


def test_parent_code() -> None:
    assert parent_code("A-b-1") == "A-b"
    assert parent_code("F-20-1") == "F-20"
    assert parent_code("F-4") == "F"
    assert parent_code("A") is None


def test_excluded_below_threshold_counts_without_double_counting_children() -> None:
    v2019 = {
        "A-a": 950,  # 除外（親 A は包括罪種）
        "A-a-1": 898,  # 除外。親 A-a も除外なので件数には足さない
        "A-b": 1511,  # 対象
        "A-b-1": 21,  # 除外。親 A-b は対象なので件数に足す
        "B-b": 30276,  # 対象
        "E-c": None,  # 2019 年に無い（新設）。除外の数に入れない
    }
    n, total = excluded_below_threshold(v2019, 1000)
    assert n == 3
    assert total == 950 + 21
