"""警察庁「特殊詐欺の認知・検挙状況等について」の統計データ（xlsx）. Pure.

Licence, URL and what was checked in the real files: design/data-sources.md（警察庁 特殊詐欺の
認知・検挙状況等、crime-japan R6b）。

統計データは 1 シートに「１ 特殊詐欺」（総数）と手口ごとの節が縦に並ぶ。節の中は、月別の表
（年版の年と前年。「合計(１月～N月)」と 12 か月）と、年次の表（平成 16 年から。年の見出しは
「平成１６年」「令和元年」）で、行は 認知件数／うち既遂／被害総額（見出しは節と表で違う）／
検挙件数／検挙人員。手口の節のうち「形態（文言）別」の表と「３ 組織的犯罪処罰法違反」以降は
読まない。

**整理が 2 つある**（``scheme``）:
- ``r07``: 令和 7 年までの確定値の資料。特殊詐欺 = 10 手口（年で増える: 2004 年 3 → 2006 年 4 →
  2010 年 8 → 2018 年 9（キャッシュカード詐欺盗）→ 2020 年 10（預貯金詐欺））。SNS 型投資・
  ロマンス詐欺は**含まない**。
- ``r08``: 令和 8 年からの資料。SNS 型投資詐欺・SNS 型ロマンス詐欺が特殊詐欺の手口になり（2023 年
  からの総数に入る）、2025 年からニセ警察詐欺がオレオレ詐欺などから分かれる。

年の途中までの表（「合計(１月～６月)」）は読まない。したがって令和 8 年上半期の資料から読むのは
2025 年まで（確定値）で、暫定値（2026 年）は staged に入らない。

fail-closed: 表題、節の見出しの並び、行の見出し、年の書式、セル（0 以上の整数か「-」）が違えば
``ValueError``。「-」は NULL（0 にしない）。
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from theme_crime_japan import npa

SOURCE = "npa_tokushu_sagi"
LICENSE = "PDL1.0（出典：警察庁ウェブサイト）"
PAGE_URL = "https://www.npa.go.jp/publications/statistics/sousa/sagi.html"
_ROOT = "https://www.npa.go.jp/bureau/criminal/souni/tokusyusagi/"

COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "series",  # total / 手口のキー（_TYPES）
    "series_label",  # 節の見出しの名称（NFKC）
    "metric",  # recognized_cases / recognized_cases_completed / damage_yen / cleared_cases / …
    "damage_basis",  # damage_yen だけ: effective / completed_only / gross。他は NULL
    "value",
    "scheme",  # r07 / r08
    "edition",
    "table_no",  # 節の番号（1 / 2-1(1) / 2-10 …）
    "source",
)

TOTAL = "total"
# 手口のキー → (節の見出しの名称, 「形態（文言）別」の表が続くか, 統計の最初の年)。
_TYPES: dict[str, tuple[str, bool, int]] = {
    "sns_investment": ("SNS型投資詐欺", False, 2023),
    "sns_romance": ("SNS型ロマンス詐欺", False, 2023),
    "nise_keisatsu": ("ニセ警察詐欺", False, 2025),
    "oreore": ("オレオレ詐欺", True, 2004),
    "yochokin": ("預貯金詐欺", False, 2020),
    "kakuu_ryokin": ("架空料金請求詐欺", True, 2004),
    "kanpukin": ("還付金詐欺", True, 2006),
    "yushi_hoshokin": ("融資保証金詐欺", False, 2004),
    "kinyu_shohin": ("金融商品詐欺", True, 2010),
    "gamble": ("ギャンブル詐欺", True, 2010),
    "kosai_assen": ("交際あっせん詐欺", False, 2010),
    "other": ("その他の特殊詐欺", False, 2010),
    "cash_card_theft": ("キャッシュカード詐欺盗", False, 2018),
}
_TOTAL_LABEL, _TOTAL_FIRST = "特殊詐欺", 2004
# 節の並び（scheme ごと）。番号は並び順に 2-1, 2-2, … と振られる。
_ORDER: dict[str, tuple[str, ...]] = {
    "r07": (
        *("oreore", "yochokin", "kakuu_ryokin", "kanpukin", "yushi_hoshokin", "kinyu_shohin"),
        *("gamble", "kosai_assen", "other", "cash_card_theft"),
    ),
    "r08": (
        *("sns_investment", "sns_romance", "nise_keisatsu", "oreore", "yochokin"),
        *("kakuu_ryokin", "kanpukin", "yushi_hoshokin", "kinyu_shohin", "gamble"),
        *("kosai_assen", "cash_card_theft", "other"),
    ),
}
SNS_SERIES: tuple[str, ...] = ("sns_investment", "sns_romance")
# r08 でニセ警察詐欺が分かれる年。この年から手口別の値は r07 と一致しない。
_RECLASSIFIED_FROM = 2025
_END = "3組織的犯罪処罰法違反"
_KEITAI = "形態(文言)別認知件数"

_COUNTS: dict[str, str] = {
    "認知件数": "recognized_cases",
    "うち既遂": "recognized_cases_completed",
    "検挙件数": "cleared_cases",
    "検挙人員": "arrested_persons",
}
DAMAGE = "damage_yen"
_SUMMED = (*_COUNTS.values(), DAMAGE)
# 被害総額の基準。総数 = 手口の和 の検算では、手口ごとにこの順で最初にある行を使う。
_BASIS_ORDER = ("effective", "gross", "completed_only")
_FIRST = 5  # column of the first value
_MONTHS = [f"{m}月" for m in range(1, 13)]


@dataclass(frozen=True)
class Edition:
    code: str
    url: str
    raw_name: str
    title: str  # 表題（NFKC・空白除去後）
    scheme: str
    year: int  # 読む最後の年（1 年分が載っている最後の年）


def _editions() -> dict[str, Edition]:
    head = "特殊詐欺の認知・検挙状況等について"
    out = [
        # 令和 7 年・確定値。staged/npa/tokushu_sagi の本体（2004–2025 年）。
        Edition(
            "2025",
            f"{_ROOT}hurikomesagi_toukei2025.xlsx",
            "tokushu_sagi_2025.xlsx",
            f"{head}(令和7年1月~12月)",
            "r07",
            2025,
        ),
        # 令和 6 年・確定値（訂正後）。重複年 2004–2024 の照合用。
        Edition(
            "2024_teisei",
            f"{_ROOT}hurikomesagi_toukei2024_teisei.xlsx",
            "tokushu_sagi_2024_teisei.xlsx",
            f"{head}(令和6年1月~12月)",
            "r07",
            2024,
        ),
        # 令和 8 年上半期・暫定値。SNS 型の 2 手口の 2023–2025 年（確定値）だけを使う。
        Edition(
            "2026H1",
            f"{_ROOT}hurikomesagi_toukei2026.xlsx",
            "tokushu_sagi_2026H1.xlsx",
            f"{head}(令和8年1月~6月)",
            "r08",
            2025,
        ),
    ]
    return {e.code: e for e in out}


# Every entry was added after its workbook was fetched once and passed the parser's checks.
EDITIONS: dict[str, Edition] = _editions()
MAIN, PREVIOUS, NEXT_SCHEME = "2025", "2024_teisei", "2026H1"

Key = tuple[str, int, str, str | None]  # (series, year, metric, damage_basis)


def _nfkc(v: object) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else unicodedata.normalize("NFKC", re.sub(r"\s+", "", str(v)))


def _sections(scheme: str) -> list[tuple[str, str | None, str]]:
    """節の見出し（NFKC・空白除去後）の並び → (見出し, series または None = 読まない, 番号)。"""
    out: list[tuple[str, str | None, str]] = [(f"1{_TOTAL_LABEL}", TOTAL, "1")]
    for i, series in enumerate(_ORDER[scheme], start=1):
        label, keitai, _ = _TYPES[series]
        no = f"2-{i}(1)" if keitai else f"2-{i}"
        out.append((f"{no}{label}", series, no))
        if keitai:
            out.append((f"2-{i}(2){label}{_KEITAI}", None, f"2-{i}(2)"))
    return out


def _era_year(label: str) -> int | None:
    m = re.fullmatch(r"(平成|令和)(\d+|元)年", label)
    if m is None:
        return None
    n = 1 if m.group(2) == "元" else int(m.group(2))
    return (1988 if m.group(1) == "平成" else 2018) + n


def _basis(label: str, year: int) -> tuple[str, str | None] | None:
    """行の見出し → (metric, damage_basis)。見たことのない見出しは None。"""
    if label in _COUNTS:
        return _COUNTS[label], None
    if label == "実質的な被害総額(単位:円)":
        return DAMAGE, "effective"
    if label == "被害総額(既遂のみ)(単位:円)":
        return DAMAGE, "completed_only"
    m = re.fullmatch(r"被害総額\(平成(\d+)年~実質的な被害総額\)\(単位:円\)", label)
    if m is None:
        return None
    # 「平成 N 年から実質的な被害総額」: それより前の年は被害総額（表に定義の注は無い）。
    return DAMAGE, "effective" if year >= 1988 + int(m.group(1)) else "gross"


def _value(v: object, where: str) -> int | None:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, str) and _nfkc(v) == "-":
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        msg = f"{where}: cell {v!r} is neither a count nor '-'"
        raise ValueError(msg)
    return v


def _is_header(row: Sequence[object], label: str) -> bool:
    return bool(re.match(r"\d+(-\d+)?(\(\d\))?[^\d年月,.]", label)) and not any(
        _nfkc(c) for c in row[_FIRST:]
    )


class _Reader:
    """One section of the sheet: walks its rows and collects (series, year, metric, basis)."""

    def __init__(self, series: str, last_year: int, values: dict[Key, int | None]) -> None:
        self.series, self.last_year, self.values = series, last_year, values
        # None = 表の外 / ("annual", 年の列) / ("month", 年) / ("skip",) = 年の途中までの表
        self.block: tuple[object, ...] | None = None

    def feed(self, row: Sequence[object], following: Sequence[object]) -> None:
        label = _nfkc(row[1] if len(row) > 1 else None) or _nfkc(row[3] if len(row) > 3 else None)
        heads = [_nfkc(c) for c in row[_FIRST:]]
        cells = [(j, h) for j, h in enumerate(heads) if h]
        years = [(j, _era_year(h)) for j, h in cells]
        if cells and all(y is not None for _, y in years):
            self._open(years, [_nfkc(c) for c in following[_FIRST:]])
        elif re.match(r"\(?注", label):
            self.block = None
        elif heads[:1] and heads[0].startswith("合計("):
            self._months(heads)
        elif label or cells:
            self._metric(label, row)

    def _open(self, years: list[tuple[int, int | None]], following: list[str]) -> None:
        if len(years) == 1 and following[:1] and following[0].startswith("合計("):
            full = following[0] == "合計(1月~12月)"
            self.block = ("month", years[0][1]) if full else ("skip",)
        else:
            self.block = ("annual", years)

    def _months(self, heads: list[str]) -> None:
        if self.block is None or self.block[0] not in ("month", "skip"):
            msg = f"{self.series}: 合計 row outside a monthly table"
            raise ValueError(msg)
        if heads[1:13] != _MONTHS or not re.fullmatch(r"合計\(1月~\d+月\)", heads[0]):
            msg = f"{self.series}: month header is {heads[:13]}"
            raise ValueError(msg)

    def _metric(self, label: str, row: Sequence[object]) -> None:
        if self.block is None:
            msg = f"{self.series}: row {label!r} outside a table"
            raise ValueError(msg)
        if self.block[0] == "skip":
            return
        if self.block[0] == "month":
            year = int(str(self.block[1]))
            where = f"{self.series} {year} {label}"
            cells = [_value(c, where) for c in row[_FIRST : _FIRST + 13]]
            total, months = cells[0], [c for c in cells[1:] if c is not None]
            if len(cells) != 13 or (total is None) != (not months) or len(months) not in (0, 12):
                msg = f"{where}: 月別の行が 合計 + 12 か月でない"
                raise ValueError(msg)
            if total is not None and sum(months) != total:
                msg = f"{where}: 12 か月の和 {sum(months)} != 合計 {total}"
                raise ValueError(msg)
            self._put(label, year, total)
            return
        for j, year in self.block[1]:  # type: ignore[attr-defined]
            cell = row[_FIRST + j] if _FIRST + j < len(row) else None
            self._put(label, year, _value(cell, f"{self.series} {year} {label}"))

    def _put(self, label: str, year: int, value: int | None) -> None:
        found = _basis(label, year)
        if found is None:
            msg = f"{self.series}: unknown row label {label!r}"
            raise ValueError(msg)
        key: Key = (self.series, year, *found)
        if year > self.last_year:
            msg = f"{self.series}: year {year} is after the edition's last year {self.last_year}"
            raise ValueError(msg)
        if key in self.values and self.values[key] != value:
            # 前年は月別の表の合計と年次の表の両方にある
            msg = (
                f"{self.series} {year} {found[0]}: the monthly table says {self.values[key]}, "
                f"the annual table {value}"
            )
            raise ValueError(msg)
        self.values[key] = value


def _read(sheets: npa.Sheets, e: Edition) -> tuple[dict[Key, int | None], dict[str, str]]:
    if len(sheets) != 1:
        msg = f"{e.code}: one sheet expected, got {list(sheets)}"
        raise ValueError(msg)
    (rows,) = sheets.values()
    expected = _sections(e.scheme)
    values: dict[Key, int | None] = {}
    numbers: dict[str, str] = {}
    titles = [_nfkc(c) for r in rows[:8] for c in r if _nfkc(c)]
    if e.title not in titles:
        msg = f"{e.code}: title is not {e.title} ({titles[:3]})"
        raise ValueError(msg)
    reader: _Reader | None = None
    seen = 0
    started = ended = False
    for i, row in enumerate(rows):
        label = _nfkc(row[1] if len(row) > 1 else None)
        if _is_header(row, label):
            if label == _END:
                ended = True
                break
            if seen >= len(expected) or label != expected[seen][0]:
                want = expected[seen][0] if seen < len(expected) else _END
                msg = f"{e.code}: section {label!r} where {want!r} was expected"
                raise ValueError(msg)
            _, series, no = expected[seen]
            seen, started = seen + 1, True
            reader = None if series is None else _Reader(series, e.year, values)
            if series is not None:
                numbers[series] = no
            continue
        if started and reader is not None:
            reader.feed(row, rows[i + 1] if i + 1 < len(rows) else [])
    if not ended or seen != len(expected):
        msg = f"{e.code}: sections end after {seen} of {len(expected)} (no {_END!r}: {not ended})"
        raise ValueError(msg)
    return values, numbers


def _first_year(series: str) -> int:
    return _TOTAL_FIRST if series == TOTAL else _TYPES[series][2]


def _check(values: Mapping[Key, int | None], e: Edition) -> None:
    """年の範囲（手口ごとの最初の年〜年版の年）、指標が揃う、総数 = その年にある手口の和。"""
    series_all = (TOTAL, *_ORDER[e.scheme])
    for series in series_all:
        want = list(range(_first_year(series), e.year + 1))
        for metric in _COUNTS.values():
            got = sorted(y for (s, y, m, _) in values if s == series and m == metric)
            if got != want:
                msg = f"{e.code} {series} {metric}: years are {got} (expected {want})"
                raise ValueError(msg)
        for year in want:
            if _damage(values, series, year) is None:
                msg = f"{e.code} {series} {year}: no 被害総額"
                raise ValueError(msg)
    for year in range(_TOTAL_FIRST, e.year + 1):
        present = [s for s in _ORDER[e.scheme] if year >= _first_year(s)]
        for metric in _SUMMED:
            total = _one(values, TOTAL, year, metric)
            parts = [_one(values, s, year, metric) for s in present]
            if total is None or total != sum(p for p in parts if p is not None):
                msg = (
                    f"{e.code} {year} {metric}: total {total} != "
                    f"手口の和 {sum(p for p in parts if p is not None)}"
                )
                raise ValueError(msg)


def _damage(values: Mapping[Key, int | None], series: str, year: int) -> int | None:
    for basis in _BASIS_ORDER:
        if (series, year, DAMAGE, basis) in values:
            return values[series, year, DAMAGE, basis]
    return None


def _one(values: Mapping[Key, int | None], series: str, year: int, metric: str) -> int | None:
    if metric == DAMAGE:
        return _damage(values, series, year)
    return values.get((series, year, metric, None))


def parse(sheets: npa.Sheets, edition: str) -> list[dict[str, object]]:
    """統計データ → 1 行 = 系列 × 年 × 指標（被害総額は基準ごと）。年は年版の ``year`` まで。

    検算: 表題、節の見出しの並び、行の見出し、年の書式、セル、月別の表の 12 か月の和 = 合計、
    前年の月別の表の合計 = 年次の表、手口ごとの年の範囲、総数 = その年にある手口の和（認知件数・
    うち既遂・検挙件数・検挙人員・被害総額、全年）。
    """
    e = EDITIONS[edition]
    values, numbers = _read(sheets, e)
    _check(values, e)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "series": series,
            "series_label": _TOTAL_LABEL if series == TOTAL else _TYPES[series][0],
            "metric": metric,
            "damage_basis": basis,
            "value": value,
            "scheme": e.scheme,
            "edition": e.code,
            "table_no": numbers[series],
            "source": SOURCE,
        }
        for (series, year, metric, basis), value in sorted(
            values.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3] or "")
        )
    ]


def _keyed(rows: Sequence[Mapping[str, object]]) -> dict[Key, object]:
    return {
        (
            str(r["series"]),
            int(str(r["year"])),
            str(r["metric"]),
            None if r["damage_basis"] is None else str(r["damage_basis"]),
        ): r["value"]
        for r in rows
    }


def _name(key: Key) -> str:
    return " ".join(str(k) for k in key if k is not None)


def check_overlap(
    rows: Sequence[Mapping[str, object]], older: Sequence[Mapping[str, object]]
) -> int:
    """同じ整理の 2 つの年版で、両方にある 系列 × 年 × 指標（× 基準）の値が全部一致する。

    照合したセルの数を返す。違うセルは全部挙げて止める（過去の年の値が改定されたことになる）。
    """
    a, b = _keyed(rows), _keyed(older)
    common = sorted(set(a) & set(b), key=_name)
    if not common:
        msg = "特殊詐欺: no overlap between the two editions"
        raise ValueError(msg)
    bad = [f"{_name(k)}: {a[k]} != {b[k]}" for k in common if a[k] != b[k]]
    if bad:
        raise ValueError("特殊詐欺 年版の間の不一致: " + "; ".join(bad))
    return len(common)


def check_schemes(r07: Sequence[Mapping[str, object]], r08: Sequence[Mapping[str, object]]) -> None:
    """2 つの整理のつながり: r08 の総数 − SNS 型の 2 手口 = r07 の総数（全年・全指標）、手口別は
    ニセ警察詐欺が分かれる前（2024 年まで）の値が一致する。合わない組を全部挙げて止める。"""
    a, b = _keyed(r07), _keyed(r08)
    bad: list[str] = []
    totals = sorted((k for k in a if k[0] == TOTAL), key=_name)
    for key in totals:
        _, year, metric, basis = key
        ours, theirs = a[key], b.get(key)
        sns = [b.get((s, year, metric, basis)) for s in SNS_SERIES]
        if not isinstance(ours, int) or not isinstance(theirs, int):
            bad.append(f"{_name(key)}: {ours} / {theirs}")
            continue
        rest = theirs - sum(v for v in sns if isinstance(v, int))
        if rest != ours:
            bad.append(f"{_name(key)}: r08 {theirs} − SNS 型 = {rest} != r07 {ours}")
    # 両方にある組だけ（月別の表にしか無い「既遂のみ」の被害総額は年版で載る年が違う）
    shared = [k for k in a if k in b and k[0] != TOTAL and k[1] < _RECLASSIFIED_FROM]
    for key in sorted(shared, key=_name):
        if a[key] != b[key]:
            bad.append(f"{_name(key)}: r07 {a[key]} != r08 {b[key]}")
    if not totals or not shared:
        bad.append("nothing to compare")
    if bad:
        raise ValueError("特殊詐欺 整理の間の不一致: " + "; ".join(bad))


def sns_rows(r08: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """r08 の年版の行のうち SNS 型投資詐欺・SNS 型ロマンス詐欺（staged/npa/sns_sagi）。"""
    return [dict(r) for r in r08 if r["series"] in SNS_SERIES]
