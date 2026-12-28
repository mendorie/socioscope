"""公的統計などの年次の値の手入力表（data_manual/stage6_public_stats.csv）の純粋変換。

設計書「第 6 段」の時期の照合に使う。出典・定義・断絶は CSV の note 列と design/data-sources.md
「公的統計などの年次の値の手入力表」。値は書かれたまま読み、補完・加工をしない。ファイルは読まない
（呼ぶ側がバイト列を渡す）。列・系列名・単位・値の範囲・重複が合わなければ止まる（fail-closed）。
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Collection, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

COLUMNS: tuple[str, ...] = (
    "series",
    "year",
    "value",
    "unit",
    "definition",
    "source_url",
    "source_title",
    "retrieved",
    "note",
)
SeriesId = Literal[
    "telework_adoption_enterprise",
    "telework_employee_ever_mlit",
    "sns_use_internet_users",
    "kokugo_interest_total",
    "kotoba_care_total",
    "keidanren_communication_ability",
]
SERIES_IDS: tuple[SeriesId, ...] = (
    "telework_adoption_enterprise",
    "telework_employee_ever_mlit",
    "sns_use_internet_users",
    "kokugo_interest_total",
    "kotoba_care_total",
    "keidanren_communication_ability",
)


class StatRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    series: SeriesId
    year: int = Field(ge=1990, le=2025)
    value: float = Field(ge=0, le=100, allow_inf_nan=False)
    unit: Literal["percent"]
    definition: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https://")
    source_title: str = Field(min_length=1)
    retrieved: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str = Field(min_length=1)


def load_rows(data: bytes) -> list[StatRow]:
    """CSV のバイト列 → 行（系列の順、年の順）。"""
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")))
    if tuple(reader.fieldnames or ()) != COLUMNS:
        msg = f"unexpected columns {reader.fieldnames}"
        raise ValueError(msg)
    rows: list[StatRow] = []
    seen: set[tuple[str, int]] = set()
    for raw in reader:
        if None in raw:
            msg = f"line {reader.line_num}: too many cells"
            raise ValueError(msg)
        r = StatRow.model_validate(raw)
        if (r.series, r.year) in seen:
            msg = f"{r.series} {r.year}: two rows"
            raise ValueError(msg)
        seen.add((r.series, r.year))
        rows.append(r)
    if not rows:
        msg = "no rows"
        raise ValueError(msg)
    return sorted(rows, key=lambda r: (SERIES_IDS.index(r.series), r.year))


def segments(values: Mapping[int, float], breaks: Collection[int]) -> list[list[int]]:
    """線でつないでよい年のまとまり。間の年が無い所と、breaks（定義・方法が変わった最初の年）で切る。"""
    if any(math.isnan(v) for v in values.values()):
        msg = "nan in the series"
        raise ValueError(msg)
    out: list[list[int]] = []
    for y in sorted(values):
        if out and out[-1][-1] == y - 1 and y not in breaks:
            out[-1].append(y)
        else:
            out.append([y])
    return out
