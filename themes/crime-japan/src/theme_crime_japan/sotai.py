"""警察庁「令和 7 年における組織犯罪の情勢」図表 3-10 主な在留資格別検挙人員の推移. Pure.

Licence, URL and what was checked in the real file: design/data-sources.md（警察庁 組織犯罪の
情勢、crime-japan）。H4 の主仕様の分子（来日外国人の刑法犯検挙人員のうち正規滞在 − 短期滞在）。

対象は**来日外国人**の検挙人員、2016–2025 年。CSV（cp932）で、数値はカンマ入りの文字列、未該当
（その年に無い在留資格）は「－」。空行で区切られたブロックが並ぶ:

- 総検挙人員: 合計／刑法犯・特別法犯 × 小計・正規滞在・不法滞在・うち不法残留。
- 在留資格ごと: 合計／刑法犯・特別法犯 × 小計・正規滞在・不法残留、または 正規滞在 のみ。

図表番号と形式は年版で違う（令和 2 年版は図表 3-9 の xlsx）ので、ここは令和 7 年版だけを読み、
表題・見出し・行ラベル・ブロックの形が違えば ``ValueError`` で止まる。
"""

import csv
import io
import re
import unicodedata
from collections.abc import Mapping, Sequence

from theme_crime_japan import npa

SOURCE = "npa_sotai"
LICENSE = "PDL1.0（出典：警察庁ウェブサイト）"
URL = "https://www.npa.go.jp/publications/statistics/kikakubunseki/r7toukeisotai0310.csv"
RAW_NAME = "R07_sotai_0310.csv"
ENCODING = "cp932"
EDITION = "R07"
EDITION_YEAR = 2025
N_YEARS = 10
TABLE_NO = "図表3-10"
TOTAL_STATUS = "total"

COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "status",  # total = 総検挙人員のブロック。在留資格は表の表記のまま（技能実習, 短期滞在, …）
    "law_category",  # penal_code / special_law / all（ブロックの「合計」行）
    "stay",  # total（小計・合計）/ regular（正規滞在）/ illegal（不法滞在）/ overstay（不法残留）
    "arrested_persons",
    "edition",
    "table_no",
    "source",
)

_TITLE = "図表3-10主な在留資格別検挙人員の推移"
_TITLE_PREFIX = "図表".encode(ENCODING)
_TOTAL_BLOCK = "総検挙人員"
_TAIL_HEAD = ["増減数", "増減率", "構成比率"]  # not taken
_LAWS = {"刑法犯検挙人員": "penal_code", "特別法犯検挙人員": "special_law"}
_STAYS = {"小計": "total", "正規滞在": "regular", "不法滞在": "illegal", "不法残留": "overstay"}
_OVERSTAY_OF_ILLEGAL = "うち不法残留"
_MISSING = "－"
_FIRST = 4  # column of the first year
_LAW_KEYS = ("penal_code", "special_law")

_Key = tuple[str, str]  # (law_category, stay)
_Block = dict[_Key, list[int | None]]
_ALL: _Key = ("all", "total")
_SHAPE_TOTAL = {_ALL, *((w, s) for w in _LAW_KEYS for s in _STAYS.values())}
_SHAPE_FULL = {_ALL, *((w, s) for w in _LAW_KEYS for s in ("total", "regular", "overstay"))}
_SHAPE_REGULAR = {_ALL, *((w, "regular") for w in _LAW_KEYS)}


def looks_like_table(payload: bytes) -> bool:
    """True when the payload starts like the CSV（cp932 の「図表」）. An HTML error page served
    with HTTP 200 does not, and must not enter raw / the manifest."""
    return payload.startswith(_TITLE_PREFIX)


def _squash(v: str) -> str:
    return re.sub(r"\s+", "", v)


def _year(label: str) -> int | None:
    """H28 → 2016, R元 → 2019, R7 → 2025 (the only forms in the file)."""
    if m := re.match(r"^H(\d{1,2})$", label):
        return 1988 + int(m.group(1))
    if label == "R元":
        return 2019
    if m := re.match(r"^R(\d{1,2})$", label):
        return 2018 + int(m.group(1)) if int(m.group(1)) >= 2 else None
    return None


def _years(head: Sequence[str]) -> list[int]:
    cells = [_squash(c) for c in head]
    years = [_year(c) for c in cells[_FIRST : _FIRST + N_YEARS]]
    expected = list(range(EDITION_YEAR - N_YEARS + 1, EDITION_YEAR + 1))
    if any(cells[:_FIRST]) or years != expected or cells[_FIRST + N_YEARS :] != _TAIL_HEAD:
        msg = f"header is not H28〜R7 ＋ 増減数・増減率・構成比率 ({cells})"
        raise ValueError(msg)
    return expected


def _count(cell: str, where: str) -> int | None:
    s = cell.strip()
    if s == _MISSING:
        return None
    if not re.match(r"^(\d{1,3}(,\d{3})+|\d+)$", s):
        msg = f"{where}: cell {cell!r} is not a count"
        raise ValueError(msg)
    return int(s.replace(",", ""))


def _blocks(rows: Sequence[Sequence[str]]) -> dict[str, _Block]:
    blocks: dict[str, _Block] = {}
    status: str | None = None
    law: str | None = None
    for r in rows:
        if not any(_squash(c) for c in r):
            continue
        c0, c1, c2, c3 = (_squash(c) for c in (*r[:_FIRST], "", "", "", "")[:_FIRST])
        if c0:
            if c0 in blocks:
                msg = f"在留資格 {c0!r} is printed twice"
                raise ValueError(msg)
            if (c1, c2, c3) != ("", "合計", ""):
                msg = f"{c0}: a block must start with its 合計 row (unknown label {(c1, c2, c3)})"
                raise ValueError(msg)
            status, law, key = c0, None, _ALL
            blocks[status] = {}
        else:
            if status is None:
                msg = f"row outside a block (the table must start with {_TOTAL_BLOCK})"
                raise ValueError(msg)
            if c1:
                if c1 not in _LAWS:
                    msg = f"{status}: unknown label {c1!r}"
                    raise ValueError(msg)
                law = _LAWS[c1]
            stay = _STAYS.get(c2) if not c3 else "overstay" if c3 == _OVERSTAY_OF_ILLEGAL else None
            if law is None or stay is None or (c2 and c3):
                msg = f"{status}: unknown label {(c1, c2, c3)}"
                raise ValueError(msg)
            key = (law, stay)
        if key in blocks[status]:
            msg = f"{status}: {key} is printed twice"
            raise ValueError(msg)
        where = f"{status} {key[0]} {key[1]}"
        values = [_count(c, where) for c in (*r, *[""] * N_YEARS)[_FIRST : _FIRST + N_YEARS]]
        blocks[status][key] = values
    return blocks


def _check_total(block: _Block, years: Sequence[int]) -> None:
    if set(block) != _SHAPE_TOTAL:
        msg = f"{_TOTAL_BLOCK}: block has rows {sorted(block)} (expected 合計 ＋ 2 法区分 × 4 行)"
        raise ValueError(msg)
    for i, year in enumerate(years):
        cells = {k: v[i] for k, v in block.items()}
        if any(v is None for v in cells.values()):
            msg = f"{_TOTAL_BLOCK} {year}: 「－」 is not expected in this block"
            raise ValueError(msg)
        n = {k: int(v or 0) for k, v in cells.items()}
        for law in _LAW_KEYS:
            where = f"{_TOTAL_BLOCK} {law} {year}"
            if n[(law, "total")] != n[(law, "regular")] + n[(law, "illegal")]:
                msg = f"{where}: 小計 {n[(law, 'total')]} != 正規滞在 + 不法滞在"
                raise ValueError(msg)
            if n[(law, "overstay")] > n[(law, "illegal")]:
                msg = f"{where}: うち不法残留 {n[(law, 'overstay')]} > 不法滞在"
                raise ValueError(msg)
        if n[_ALL] != sum(n[(law, "total")] for law in _LAW_KEYS):
            msg = f"{_TOTAL_BLOCK} {year}: 合計 {n[_ALL]} != 刑法犯 小計 + 特別法犯 小計"
            raise ValueError(msg)


def _check_status(status: str, block: _Block, years: Sequence[int]) -> None:
    full = set(block) == _SHAPE_FULL
    if not full and set(block) != _SHAPE_REGULAR:
        expected = "小計・正規滞在・不法残留 or 正規滞在"
        msg = f"{status}: block has rows {sorted(block)} (expected {expected})"
        raise ValueError(msg)
    for i, year in enumerate(years):
        cells = {k: v[i] for k, v in block.items()}
        missing = [v is None for v in cells.values()]
        if all(missing):
            continue  # the status did not exist that year: nothing to check
        if any(missing):
            msg = f"{status} {year}: 「－」 in part of the block"
            raise ValueError(msg)
        n = {k: int(v or 0) for k, v in cells.items()}
        if full:
            for law in _LAW_KEYS:
                if n[(law, "total")] != n[(law, "regular")] + n[(law, "overstay")]:
                    msg = f"{status} {law} {year}: 小計 {n[(law, 'total')]} != 正規滞在 + 不法残留"
                    raise ValueError(msg)
        part = "total" if full else "regular"
        if n[_ALL] != sum(n[(law, part)] for law in _LAW_KEYS):
            msg = f"{status} {year}: 合計 {n[_ALL]} != 刑法犯 + 特別法犯"
            raise ValueError(msg)


def parse(payload: bytes) -> list[dict[str, object]]:
    """CSV（cp932）→ 1 行 = 年 × 在留資格（total = 総検挙人員）× 法区分 × 滞在区分。「－」は NULL。

    検算: 表題、年の見出し（H28〜R7 の 10 年）、ブロックの形。総ブロックは 合計 = 刑法犯 小計 +
    特別法犯 小計、小計 = 正規滞在 + 不法滞在、うち不法残留 ≤ 不法滞在。資格ブロックは 小計 =
    正規滞在 + 不法残留、合計 = 刑法犯 + 特別法犯（「－」の年は検算しない）。法区分・年ごとに、
    資格ブロックの正規滞在の和 ≤ 総ブロックの正規滞在（表に出ない資格があるので等号ではない）。
    """
    try:
        text = payload.decode(ENCODING)
    except UnicodeDecodeError as e:
        msg = "payload is not cp932 text"
        raise ValueError(msg) from e
    rows = [r for r in csv.reader(io.StringIO(text)) if any(_squash(c) for c in r)]
    if not rows or unicodedata.normalize("NFKC", _squash(rows[0][0])) != _TITLE:
        msg = f"title is not {_TITLE}"
        raise ValueError(msg)
    if len(rows) < 2:
        msg = "header row not found"
        raise ValueError(msg)
    years = _years(rows[1])
    blocks = _blocks(rows[2:])
    if _TOTAL_BLOCK not in blocks or next(iter(blocks)) != _TOTAL_BLOCK or len(blocks) < 2:
        msg = f"the table does not start with {_TOTAL_BLOCK} followed by 在留資格 blocks"
        raise ValueError(msg)
    _check_total(blocks[_TOTAL_BLOCK], years)
    for status, block in blocks.items():
        if status != _TOTAL_BLOCK:
            _check_status(status, block, years)
    for law in _LAW_KEYS:
        for i, year in enumerate(years):
            parts = [b[(law, "regular")][i] for s, b in blocks.items() if s != _TOTAL_BLOCK]
            summed = sum(v for v in parts if v is not None)
            total = blocks[_TOTAL_BLOCK][(law, "regular")][i]
            if total is None or summed > total:
                msg = (
                    f"{law} {year}: 在留資格の正規滞在の和 {summed} > 総検挙人員の正規滞在 {total}"
                )
                raise ValueError(msg)
    return [
        {
            "iso3": "JPN",
            "year": year,
            "status": TOTAL_STATUS if status == _TOTAL_BLOCK else status,
            "law_category": law,
            "stay": stay,
            "arrested_persons": values[i],
            "edition": EDITION,
            "table_no": TABLE_NO,
            "source": SOURCE,
        }
        for status, block in blocks.items()
        for (law, stay), values in block.items()
        for i, year in enumerate(years)
    ]


def check_against_foreign(
    rows: Sequence[Mapping[str, object]], foreign: Sequence[Mapping[str, object]]
) -> None:
    """総検挙人員の刑法犯・特別法犯の小計 = 犯罪統計書「年次別 外国人」（``staged/npa/
    hanzai_tokei_foreign``）の来日外国人の検挙人員（同じ年は最新年版）。別の公表物どうしの照合で、
    全年・両法区分で一致しなければ止める。
    """
    best: dict[tuple[int, str], Mapping[str, object]] = {}
    for r in foreign:
        if r["group"] != "foreign_rainichi":
            continue
        key = (int(str(r["year"])), str(r["law_category"]))
        kept = best.get(key)
        if kept is None or _edition_year(r) > _edition_year(kept):
            best[key] = r
    mine = {
        (int(str(r["year"])), str(r["law_category"])): r["arrested_persons"]
        for r in rows
        if r["status"] == TOTAL_STATUS and r["stay"] == "total" and r["law_category"] in _LAW_KEYS
    }
    if not mine:
        msg = f"{TABLE_NO}: no 総検挙人員 小計 rows"
        raise ValueError(msg)
    for (year, law), value in sorted(mine.items()):
        other = best.get((year, law))
        theirs = None if other is None else other["arrested_persons"]
        if value != theirs:
            where = f"{TABLE_NO} {law} {year}"
            msg = f"{where}: 小計 {value} != 犯罪統計書の来日外国人の検挙人員 {theirs}"
            raise ValueError(msg)


def _edition_year(row: Mapping[str, object]) -> int:
    return npa.EDITIONS[str(row["edition"])].year
