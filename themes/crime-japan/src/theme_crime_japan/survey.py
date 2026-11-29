"""治安の認識（H6）: 出典 URL つきの手入力表と、照合用の警察白書 平成 30 年版 図表特-34. Pure.

Licence, URL and what was checked: design/data-sources.md（治安に関する世論調査・アンケート、
crime-japan H6）。

内閣府の世論調査サイトはプロジェクト既定の UA に 403 を返し（UA の例外は設けない）、警察庁の
アンケートの結果は PDF の本文にしか無い。このため「悪くなった」の割合はパッケージ内の CSV
（``survey_chian.csv``。一次ページを開いて転記、行ごとに ``source_url``・``verified``）とし、ここで
検証する（:func:`parse_perception`）。内閣府の面接調査 4 回（2004・2006・2012・2017 年）の選択肢別
の値だけは、機械可読な二次掲載（警察白書の図表 Excel、:func:`parse_hakusho`）と完全一致することを
:func:`check_against_hakusho` で確かめる。それ以外の行（郵送調査、警察庁のインターネット調査）と
理由の表（``survey_chian_reasons.csv``、H6b）は**機械照合の対象外**で、転記の確認は ``verified``
列の記録だけである。

この module は CSV のテキストを受け取るだけでファイルを読まない。パッケージ内の CSV を読むのは
結線（``wiring.py``）で、:class:`ManualTables` に入れて ``pipeline.stage`` へ渡す。
"""

import csv
import io
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from theme_crime_japan import npa

# ---- 警察白書 平成 30 年版 図表特-34 ---------------------------------------------------------

SOURCE = "npa_hakusho_h30"
LICENSE = "PDL1.0（出典：警察庁ウェブサイト）"
URL = "https://www.npa.go.jp/hakusyo/h30/honbun/excel/ufz00340.xlsx"
PAGE_URL = "https://www.npa.go.jp/hakusyo/h30/honbun/html/uf131000.html"
RAW_NAME = "H30_hakusho_ufz00340.xlsx"
SHEET = "特-34"
YEARS: tuple[int, ...] = (2004, 2006, 2012, 2017)

HAKUSHO_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "option",  # 表の文言から「（％）」「（注）」を除いたもの
    "share_pct",  # 「-」（その回に選択肢なし）は NULL
    "source",
)

# 表の選択肢（「（％）」「（注）」を除いた文言）→ 手入力表の列。
OPTION_KEYS: dict[str, str] = {
    "よくなったと思う": "better",
    "どちらかといえばよくなったと思う": "somewhat_better",
    "どちらかと言えば悪くなったと思う": "somewhat_worse",
    "悪くなったと思う": "worse",
    "どちらともいえない": "neither",
    "わからない": "dont_know",
}

_TITLE = "図表特-34"
# 同じシートに「安全で安心して暮らせる国か」の設問のブロックもある: 設問文でブロックを特定する。
_QUESTION = "ここ10年間で日本の治安はよくなったと思いますか。それとも悪くなったと思いますか。"
_YEAR_HEAD = ["平成16年", "18年", "24年", "29年"]
_FIRST = 2  # column of the first year
_MISSING = ("-", "－")
_SUM_TOLERANCE = 0.5  # 選択肢の和と 100 の差（小数第 1 位への丸め × 6 選択肢）


def _squash(v: object) -> str:
    return "" if v is None else re.sub(r"\s+", "", str(v))


def _nfkc(v: object) -> str:
    return unicodedata.normalize("NFKC", _squash(v))


def _cell(row: Sequence[object], i: int) -> object:
    return row[i] if i < len(row) else None


def _option(label: str) -> str:
    return re.sub(r"（％）|（注[0-9０-９]*）", "", label)


def _share_cell(v: object, where: str) -> float | None:
    if isinstance(v, str) and v.strip() in _MISSING:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 100:
        msg = f"{where}: cell {v!r} is not a share"
        raise ValueError(msg)
    return float(v)


def parse_hakusho(sheets: npa.Sheets) -> list[dict[str, object]]:
    """図表特-34 のうち「ここ10年間で日本の治安は…」の設問のブロック → 1 行 = 年 × 選択肢。

    検算: 表題、設問文が 1 回だけ現れること、年の見出し（平成16年／18年／24年／29年）、選択肢が
    :data:`OPTION_KEYS` の 6 つちょうど、セルが 0〜100 の数か「-」、年ごとの和が 100 ± 0.5。
    """
    if SHEET not in sheets:
        msg = f"sheet {SHEET} not found"
        raise ValueError(msg)
    rows = sheets[SHEET]
    if not rows or not _nfkc(_cell(rows[0], 0)).startswith(_TITLE):
        msg = f"title is not {_TITLE}"
        raise ValueError(msg)
    starts = [i for i, r in enumerate(rows) if _QUESTION in _nfkc(_cell(r, 0))]
    if len(starts) != 1:
        msg = f"question {_QUESTION!r} found {len(starts)} times (expected once)"
        raise ValueError(msg)
    body = [r for r in rows[starts[0] + 1 :] if any(_squash(c) for c in r)]
    head = [_squash(_cell(body[0], i)) for i in range(_FIRST + len(YEARS))] if body else []
    if not body or head[0] or not head[1].startswith("区分") or head[_FIRST:] != _YEAR_HEAD:
        msg = f"header is not 区分 ＋ {'／'.join(_YEAR_HEAD)} ({head})"
        raise ValueError(msg)
    values: dict[str, list[float | None]] = {}
    for r in body[1:]:
        label = _squash(_cell(r, 1))
        if _squash(_cell(r, 0)) or not label or label.startswith("注"):
            break  # the notes under the block, or the next question
        option = _option(label)
        if option in values:
            msg = f"options: {option!r} is printed twice"
            raise ValueError(msg)
        values[option] = [
            _share_cell(_cell(r, _FIRST + i), f"{option} {year}") for i, year in enumerate(YEARS)
        ]
    if set(values) != set(OPTION_KEYS):
        msg = f"options are {sorted(values)} (expected {sorted(OPTION_KEYS)})"
        raise ValueError(msg)
    for i, year in enumerate(YEARS):
        total = sum(v[i] or 0.0 for v in values.values())
        if abs(total - 100) > _SUM_TOLERANCE:
            msg = f"{year}: options sum to {total:.1f}, not 100"
            raise ValueError(msg)
    return [
        {"iso3": "JPN", "year": year, "option": option, "share_pct": cells[i], "source": SOURCE}
        for option, cells in values.items()
        for i, year in enumerate(YEARS)
    ]


# ---- 手入力表 --------------------------------------------------------------------------------

MANUAL_SOURCE = "survey_chian_manual"
PERCEPTION_CSV = "survey_chian.csv"
REASONS_CSV = "survey_chian_reasons.csv"
SERIES: tuple[str, ...] = ("cao_interview", "cao_mail", "npa_internet")
CHECKED_SERIES = "cao_interview"  # 警察白書の表と照合する系列
SUBTOTAL_TOLERANCE = 0.1  # 公表の小計は丸め前の値から計算されるので、選択肢の和と 0.1 ずれうる


@dataclass(frozen=True)
class ManualTables:
    """Text of the two packaged CSVs, read by the wiring and handed to the stage function."""

    perception: str
    reasons: str


_PERCEPTION_CSV_COLUMNS: tuple[str, ...] = (
    "series",
    "survey_year",  # 調査開始月の暦年
    "survey_period",
    "mode",
    "population",
    "n",  # 有効回収数
    "better_total",  # 「よくなった」小計（公表値）
    "better",
    "somewhat_better",
    "worse_total",  # 「悪くなった」小計（公表値）
    "somewhat_worse",
    "worse",
    "neither",
    "dont_know",
    "no_answer",
    "source_title",
    "source_url",
    "verified",
    "note",
)
_REASONS_CSV_COLUMNS: tuple[str, ...] = (
    "survey_year",
    "base_n",  # 「悪くなった」と答えた人数
    "reason_label",  # 選択肢の文言のまま
    "share_pct",
    "rank_note",
    "source_title",
    "source_url",
    "verified",
)
# staged の列: 手入力表の列そのまま ＋ iso3・year（= survey_year、共通キー）・source。
PERCEPTION_COLUMNS: tuple[str, ...] = ("iso3", "year", *_PERCEPTION_CSV_COLUMNS, "source")
REASONS_COLUMNS: tuple[str, ...] = ("iso3", "year", *_REASONS_CSV_COLUMNS, "source")

_SHARES: tuple[str, ...] = _PERCEPTION_CSV_COLUMNS[6:15]
# (公表の小計, その内訳の 2 選択肢)
_SUBTOTALS: tuple[tuple[str, str, str], ...] = (
    ("better_total", "better", "somewhat_better"),
    ("worse_total", "somewhat_worse", "worse"),
)


def _records(text: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows or tuple(rows[0]) != columns:
        msg = f"columns are {rows[0] if rows else []} (expected {list(columns)})"
        raise ValueError(msg)
    if len(rows) < 2:
        msg = "no rows"
        raise ValueError(msg)
    for r in rows[1:]:
        if len(r) != len(columns):
            msg = f"row {r[:2]} has {len(r)} cells for {len(columns)} columns"
            raise ValueError(msg)
    return [{c: v.strip() for c, v in zip(columns, r, strict=True)} for r in rows[1:]]


def _int(cell: str, where: str, column: str) -> int:
    if not re.fullmatch(r"\d+", cell):
        msg = f"{where}: {column} {cell!r} is not an integer"
        raise ValueError(msg)
    return int(cell)


def _share(cell: str, where: str, column: str) -> float | None:
    if not cell:
        return None
    if not re.fullmatch(r"\d{1,3}(\.\d+)?", cell) or float(cell) > 100:
        msg = f"{where}: {column} {cell!r} is not a share between 0 and 100"
        raise ValueError(msg)
    return float(cell)


def _https(cell: str, where: str) -> str:
    if not cell.startswith("https://"):
        msg = f"{where}: source_url {cell!r} does not start with https://"
        raise ValueError(msg)
    return cell


def parse_perception(text: str) -> list[dict[str, object]]:
    """``survey_chian.csv`` のテキスト → staged の行。値は入力のまま（空欄は NULL）で、補わない。

    検証（1 つでも外れたら ``ValueError``）: 列がそろう、series が既知、(series, survey_year) が
    一意、survey_year・n が整数、割合が 0〜100、``worse_total`` がある、選択肢別は 2 つとも有るか
    2 つとも無いかで、有る行は和と公表の小計の差が ±0.1 以内、source_url が https。小計は公表値を
    採り、足し直した値で置き換えない。
    """
    out: list[dict[str, object]] = []
    seen: set[tuple[str, int]] = set()
    for rec in _records(text, _PERCEPTION_CSV_COLUMNS):
        series = rec["series"]
        where = f"{series} {rec['survey_year']}"
        if series not in SERIES:
            msg = f"{where}: unknown series {series!r}"
            raise ValueError(msg)
        year = _int(rec["survey_year"], where, "survey_year")
        if (series, year) in seen:
            msg = f"{where}: entered twice"
            raise ValueError(msg)
        seen.add((series, year))
        shares = {c: _share(rec[c], where, c) for c in _SHARES}
        if shares["worse_total"] is None:
            msg = f"{where}: worse_total is empty"
            raise ValueError(msg)
        for total, a, b in _SUBTOTALS:
            va, vb, vt = shares[a], shares[b], shares[total]
            if va is None and vb is None:
                continue
            if va is None or vb is None:
                msg = f"{where}: {total}: {a} and {b} must be entered both or neither"
                raise ValueError(msg)
            if vt is None:
                msg = f"{where}: {total} is empty but {a} and {b} are entered"
                raise ValueError(msg)
            if abs(va + vb - vt) > SUBTOTAL_TOLERANCE + 1e-9:
                msg = f"{where}: {total} {vt} is not within {SUBTOTAL_TOLERANCE} of {a} + {b}"
                raise ValueError(msg)
        typed: dict[str, object] = {c: (v or None) for c, v in rec.items()}
        typed |= shares
        typed |= {
            "survey_year": year,
            "n": _int(rec["n"], where, "n"),
            "source_url": _https(rec["source_url"], where),
        }
        row: dict[str, object] = {"iso3": "JPN", "year": year, **typed, "source": MANUAL_SOURCE}
        out.append({c: row[c] for c in PERCEPTION_COLUMNS})
    return out


def parse_reasons(text: str) -> list[dict[str, object]]:
    """``survey_chian_reasons.csv`` のテキスト → staged の行（H6b、機械照合の対象外）。

    検証: 列がそろう、(survey_year, reason_label) が一意、survey_year・base_n が整数、share_pct が
    0〜100、reason_label が空でない、source_url が https。
    """
    out: list[dict[str, object]] = []
    seen: set[tuple[int, str]] = set()
    for rec in _records(text, _REASONS_CSV_COLUMNS):
        where = rec["survey_year"]
        year = _int(rec["survey_year"], where, "survey_year")
        label = rec["reason_label"]
        if not label:
            msg = f"{where}: reason_label is empty"
            raise ValueError(msg)
        if (year, label) in seen:
            msg = f"{where} {label}: entered twice"
            raise ValueError(msg)
        seen.add((year, label))
        share = _share(rec["share_pct"], where, "share_pct")
        if share is None:
            msg = f"{where}: share_pct is empty"
            raise ValueError(msg)
        typed: dict[str, object] = {c: (v or None) for c, v in rec.items()}
        typed |= {
            "survey_year": year,
            "base_n": _int(rec["base_n"], where, "base_n"),
            "share_pct": share,
            "source_url": _https(rec["source_url"], where),
        }
        row: dict[str, object] = {"iso3": "JPN", "year": year, **typed, "source": MANUAL_SOURCE}
        out.append({c: row[c] for c in REASONS_COLUMNS})
    return out


def check_against_hakusho(
    perception: Sequence[Mapping[str, object]], hakusho: Sequence[Mapping[str, object]]
) -> None:
    """手入力表の ``cao_interview`` の選択肢別 6 列 = 警察白書 図表特-34（完全一致、NULL どうしも
    一致）。年の集合が違うか、1 セルでも違えば、違うセルを全部挙げて止める。他の系列は見ない。
    """
    theirs: dict[tuple[int, str], object] = {
        (int(str(r["year"])), OPTION_KEYS[str(r["option"])]): r["share_pct"] for r in hakusho
    }
    mine = {int(str(r["survey_year"])): r for r in perception if r["series"] == CHECKED_SERIES}
    table_years = sorted({y for y, _ in theirs})
    if sorted(mine) != table_years:
        msg = f"{CHECKED_SERIES} years {sorted(mine)} are not the years of the table {table_years}"
        raise ValueError(msg)
    diffs = [
        f"{year} {key}: {mine[year][key]} != {theirs.get((year, key))}"
        for year in table_years
        for key in OPTION_KEYS.values()
        if mine[year][key] != theirs.get((year, key))
    ]
    if diffs:
        raise ValueError("; ".join(diffs))
