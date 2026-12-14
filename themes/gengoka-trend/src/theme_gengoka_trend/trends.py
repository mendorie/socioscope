"""Google Trends の検索指数（指標 S）: 著者が画面から手で保存した CSV だけを読む。

Pure transforms only (no I/O, no HTTP). 自動取得は Google 利用規約と robots.txt に反するので行わない
（design/data-sources.md の Google Trends の行）。``CONDITIONS_URL`` は保存時の条件（地域 = 日本、
期間 = 2004 年〜現在、ウェブ検索、語 = 「言語化」1 つ）を manifest に残す
ための記録で、取得には使わない。

値は最大 = 100 の相対値で、保存のたびに標本が変わってわずかに動く。複数の CSV の値は混ぜない。

License: Google 利用規約の範囲で利用できる。帰属表示「Data source: Google Trends
(https://www.google.com/trends)」。CSV の再配布の明示は無いので raw はコミットしない。
"""

from __future__ import annotations

import csv
import io
import re
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from theme_gengoka_trend.terms import TARGET

SOURCE = "google_trends"
ATTRIBUTION = "Data source: Google Trends (https://www.google.com/trends)"
LICENSE = (
    f"{ATTRIBUTION}。Google 利用規約の範囲で利用。"
    "著者が画面から保存した CSV（自動取得なし）。raw の再配布はしない"
)
GEO = "JP"
ISO3 = "JPN"
TERM = TARGET
CONDITIONS_URL = (
    f"https://trends.google.com/trends/explore?date=all&geo={GEO}&q={urllib.parse.quote(TERM)}"
)
HEADER = ("Time", TERM)

_NAME = re.compile(r"time_series_([A-Z]{2})_(\d{8})-(\d{4})_(\d{8})-(\d{4})\.csv")
_MONTH_START = re.compile(r"(\d{4})-(\d{2})-01")
_INTEGER = re.compile(r"\d{1,3}")


@dataclass(frozen=True)
class Point:
    year: int
    month: int
    value: int


@dataclass(frozen=True)
class FileInfo:
    geo: str
    start: date
    saved_at: datetime  # 保存した端末の時刻（ファイル名に時間帯は無い）


def file_info(name: str) -> FileInfo:
    """``time_series_<地域>_<期間の始まり>_<保存時刻>.csv`` から地域・始まり・保存時刻を読む。"""
    m = _NAME.fullmatch(name)
    if m is None:
        msg = f"{SOURCE} {name}: unexpected file name (want time_series_JP_<start>_<saved>.csv)"
        raise ValueError(msg)
    geo, start_day, start_time, saved_day, saved_time = m.groups()
    try:
        start = datetime.strptime(start_day + start_time, "%Y%m%d%H%M")
        saved_at = datetime.strptime(saved_day + saved_time, "%Y%m%d%H%M")
    except ValueError as e:
        msg = f"{SOURCE} {name}: unexpected file name (not a date and time)"
        raise ValueError(msg) from e
    if geo != GEO:
        msg = f"{SOURCE} {name}: region is {geo}, want {GEO}"
        raise ValueError(msg)
    return FileInfo(geo=geo, start=start.date(), saved_at=saved_at)


def parse(payload: bytes) -> tuple[Point, ...]:
    """CSV（1 行目 ``"Time","言語化"``、以後 ``"YYYY-MM-01",<0〜100 の整数>``）→ 月の並び。"""
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        msg = f"{SOURCE}: not UTF-8"
        raise ValueError(msg) from e
    lines = [cells for cells in csv.reader(io.StringIO(text, newline="")) if cells]
    if not lines:
        msg = f"{SOURCE}: no header"
        raise ValueError(msg)
    if tuple(lines[0]) != HEADER:
        msg = f"{SOURCE}: unexpected header {lines[0][:4]!r} (want {list(HEADER)!r})"
        raise ValueError(msg)
    points: list[Point] = []
    for n, cells in enumerate(lines[1:], start=2):
        if len(cells) != 2:
            msg = f"{SOURCE}: row {n} does not have 2 cells"
            raise ValueError(msg)
        day, raw_value = cells
        m = _MONTH_START.fullmatch(day)
        if m is None or not 1 <= int(m.group(2)) <= 12:
            msg = f"{SOURCE}: row {n} date {day!r} is not the first day of a month"
            raise ValueError(msg)
        if _INTEGER.fullmatch(raw_value) is None or int(raw_value) > 100:
            msg = f"{SOURCE}: row {n} value {raw_value!r} is not an integer 0..100"
            raise ValueError(msg)
        point = Point(year=int(m.group(1)), month=int(m.group(2)), value=int(raw_value))
        if points and _index(point) != _index(points[-1]) + 1:
            msg = f"{SOURCE}: row {n} ({day}) does not follow the previous month (not consecutive)"
            raise ValueError(msg)
        points.append(point)
    if not points:
        msg = f"{SOURCE}: no data rows"
        raise ValueError(msg)
    return tuple(points)


def _index(p: Point) -> int:
    return p.year * 12 + p.month - 1


def monthly_rows(name: str, payload: bytes) -> list[dict[str, object]]:
    """raw の CSV 1 つ → staged の行。ファイル名と中身が食い違えば ValueError。

    ``partial`` は、その月が保存した月と同じ（= 月の途中までの値）なら True。
    """
    info = file_info(name)
    try:
        points = parse(payload)
    except ValueError as e:
        msg = f"{name}: {e}"
        raise ValueError(msg) from e
    first, last = points[0], points[-1]
    if (first.year, first.month) != (info.start.year, info.start.month):
        msg = (
            f"{SOURCE} {name}: content starts at {first.year}-{first.month:02d}, "
            f"file name says {info.start:%Y-%m}"
        )
        raise ValueError(msg)
    saved = (info.saved_at.year, info.saved_at.month)
    if (last.year, last.month) > saved:
        msg = f"{SOURCE} {name}: content ends at {last.year}-{last.month:02d}, after the save time"
        raise ValueError(msg)
    return [
        {
            "iso3": ISO3,
            "year": p.year,
            "month": p.month,
            "term": TERM,
            "value": p.value,
            "raw_name": name,
            "saved_at": info.saved_at.isoformat(timespec="minutes"),
            "partial": (p.year, p.month) == saved,
            "source": SOURCE,
        }
        for p in points
    ]


def panel_rows(monthly: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """staged → long 形式の panel 行（corpus = search、metric = index）。月の途中の月は入れない。"""
    return [
        {
            "iso3": r["iso3"],
            "year": r["year"],
            "month": r["month"],
            "corpus": "search",
            "term": r["term"],
            "segment": "all",
            "metric": "index",
            "value": r["value"],
            "source": SOURCE,
        }
        for r in monthly
        if not r["partial"]
    ]
