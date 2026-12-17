"""国立国会図書館サーチ API（SRU、鍵不要）: 題名に語を含む図書・雑誌記事の書誌と、同じ条件の総数。

Pure transforms only (no I/O). 仕様は design/themes/gengoka-trend.md「ソース調査後の追記」に固定:
出版年は年月日で書く（年だけで書くと 1 月と年だけの日付にしか当たらない）、API の ``title`` は
内容細目・雑誌名にも当たるので本題名で数え直す、1 回 500 件まで（超えた年は月に分ける）。

License: 国立国会図書館作成の書誌（図書 ``iss-ndl-opac``・雑誌記事索引 ``zassaku``）は出典を付けて
営利・非営利を問わず利用できる（https://www.ndl.go.jp/data/data_service/quickguide、
https://ndlsearch.ndl.go.jp/help/api/provider、2026-12-13 確認）。
出典表記「国立国会図書館書誌データ（取得日）を加工して作成。NDL サーチの API を使用」。
"""

from __future__ import annotations

import calendar
import re
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from theme_gengoka_trend.terms import COMPARISON_TERMS, TARGET, counts_as_target, preceding_chars

SOURCE = "ndl_search"
LICENSE = "出典明示で利用可（国立国会図書館書誌データ、https://www.ndl.go.jp/data/data_service/quickguide）"
BASE = "https://ndlsearch.ndl.go.jp/api/sru"
YEARS: tuple[int, ...] = tuple(range(2000, 2026))
PAGE_LIMIT = 500  # 501 件目以降は startRecord を使っても取れない（仕様書 3.(5)）
MAGIC = b"<"

# corpus -> CQL の資料群の条件。分子と分母で同じものを使う。
CORPORA: dict[str, str] = {
    "books": 'mediatype="books" AND dpid="iss-ndl-opac"',
    "articles": 'dpid="zassaku"',
}
TERMS: tuple[str, ...] = (TARGET, *COMPARISON_TERMS)
# raw のファイル名に使う ASCII の鍵
TERM_KEYS: dict[str, str] = {
    "言語化": "gengoka",
    "見える化": "mieruka",
    "可視化": "kashika",
    "メタ認知": "metaninchi",
    "自己肯定感": "jikokoteikan",
}
# 第 2 段（design「第 2 段: 背景の仮説」B2。2026-12-14 に事後追加）: 図書だけ。数え方は比較語と同じ
# （本題名に文字列があれば 1 件）。分母は第 1 段の図書の総数。第 1 段の TERMS とは別に持つ。
STAGE2_CORPUS = "books"
STAGE2_TERMS: tuple[str, ...] = ("語彙力", "伝え方", "話し方", "文章術")
STAGE2_TERM_KEYS: dict[str, str] = {
    "語彙力": "goiryoku",
    "伝え方": "tsutaekata",
    "話し方": "hanashikata",
    "文章術": "bunshojutsu",
}
# 第 3 段（design「第 3 段: 前後の語の探索」。2026-12-15 に事後追加、判定しない）: 図書だけ。
# 除外の規則は無い（本題名に文字列があれば 1 件）。分母は第 1 段の図書の総数。「自己肯定感」
# 「メタ認知」は第 1 段の比較語でもあり、鍵が同じなので図書の raw は第 1 段のものをそのまま読む。
STAGE3_CORPUS = "books"
STAGE3_TERMS: tuple[str, ...] = (
    "自己肯定感",
    "自己効力感",
    "マインドフルネス",
    "レジリエンス",
    "心理的安全性",
    "傾聴",
    "意思決定",
    "解像度",
    "メタ認知",
    "構造化",
    "抽象化",
    "自己理解",
)
STAGE3_TERM_KEYS: dict[str, str] = {
    "自己肯定感": "jikokoteikan",
    "自己効力感": "jikokoryokukan",
    "マインドフルネス": "mindfulness",
    "レジリエンス": "resilience",
    "心理的安全性": "shinriteki_anzensei",
    "傾聴": "keicho",
    "意思決定": "ishikettei",
    "解像度": "kaizodo",
    "メタ認知": "metaninchi",
    "構造化": "kozoka",
    "抽象化": "chushoka",
    "自己理解": "jikorikai",
}
_RAW_KEYS: dict[str, str] = {**TERM_KEYS, **STAGE2_TERM_KEYS, **STAGE3_TERM_KEYS}
# 書誌の追加項目（record_details）を読む検索: 対象語は図書・雑誌記事、第 2 段の語は図書。
DETAIL_SCOPE: tuple[tuple[str, str], ...] = (
    *((corpus, TARGET) for corpus in CORPORA),
    *((STAGE2_CORPUS, term) for term in STAGE2_TERMS),
)
DETAIL_COLUMNS: tuple[str, ...] = (
    "corpus",
    "term",
    "year",
    "bib_id",
    "publication_name",
    "ndlc",
    "date_raw",
    "pub_year",
    "pub_month",
    "publisher",
    "issued_all",
    "source",
)
MULTI_SEP = "|"  # 1 つの書誌に同じ項目が複数あるとき、出現順にこの区切りでつなぐ

_SRW = "{http://www.loc.gov/zing/srw/}"
_DIAG = "{http://www.loc.gov/zing/srw/diagnostic/}"
NO_HIT_MESSAGE = "Record does not exist"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
_DCT = "{http://purl.org/dc/terms/}"
_DCNDL = "{http://ndl.go.jp/dcndl/terms/}"
_FOAF = "{http://xmlns.com/foaf/0.1/}"
_NDC = re.compile(r"/class/ndc(\d*)/([^/]+)$")
_NDLC = re.compile(r"^https?://id\.ndl\.go\.jp/class/ndlc/([^/]+)$")
_YEAR_DOT_MONTH = re.compile(r"(?<!\d)(\d{4})\.(\d{1,2})(?!\d)")
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")


@dataclass(frozen=True)
class Page:
    number_of_records: int
    records: tuple[dict[str, object], ...]


def _period(year: int, month: int | None) -> tuple[str, str]:
    if month is None:
        return f"{year}-01-01", f"{year}-12-31"
    last = calendar.monthrange(year, month)[1]
    return f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last:02d}"


def query(corpus: str, term: str | None, year: int, month: int | None = None) -> str:
    start, end = _period(year, month)
    parts = [f'from="{start}"', f'until="{end}"', CORPORA[corpus]]
    if term is not None:
        if '"' in term:
            msg = f"ndl: term must not contain a double quote: {term!r}"
            raise ValueError(msg)
        parts.insert(0, f'title="{term}"')
    return " AND ".join(parts)


def url(corpus: str, term: str | None, year: int, month: int | None = None) -> str:
    """term=None は題名条件なしの総数（1 件だけ取り、``numberOfRecords`` を使う）。"""
    q = {
        "operation": "searchRetrieve",
        "version": "1.2",
        "recordSchema": "dcndl",
        "recordPacking": "xml",
        "onlyBib": "true",
        "maximumRecords": 1 if term is None else PAGE_LIMIT,
        "query": query(corpus, term, year, month),
    }
    return BASE + "?" + urllib.parse.urlencode(q)


def raw_name(corpus: str, term: str | None, year: int, month: int | None = None) -> str:
    key = "total" if term is None else _RAW_KEYS[term]
    suffix = "" if month is None else f"_m{month:02d}"
    return f"{corpus}_{key}_{year}{suffix}.xml"


def looks_like_response(payload: bytes) -> bool:
    """Cheap check before a payload reaches raw (a block page or JSON error must not)."""
    return payload.lstrip().startswith(MAGIC) and b"searchRetrieveResponse" in payload[:500]


def _record(res: ET.Element, where: str) -> dict[str, object]:
    about = res.get(f"{_RDF}about") or ""
    bib_id = about.split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    title = res.findtext(f"{_DCT}title")  # 直下の最初の題名 = 本題名（内容細目は孫要素）
    if not bib_id or title is None:
        msg = f"ndl {where}: record without id/title"
        raise ValueError(msg)
    edition, code = -1, None
    for subj in res.findall(f"{_DCT}subject"):
        m = _NDC.search(subj.get(f"{_RDF}resource") or "")
        if m and int(m.group(1) or 0) > edition:
            edition, code = int(m.group(1) or 0), m.group(2)
    return {
        "bib_id": bib_id,
        "title": title,
        "issued": res.findtext(f"{_DCT}issued") or "",
        "date": res.findtext(f"{_DCT}date") or "",
        "ndc_edition": edition if code is not None else None,
        "ndc": code,
        "language": res.findtext(f"{_DCT}language") or "",
    }


def _is_no_hit(root: ET.Element, diag: ET.Element) -> bool:
    """NDL は 0 件のとき件数を返さず「Record does not exist」の診断 1 つだけを返す。"""
    messages = [d.findtext(f"{_DIAG}message") for d in diag]
    return (
        messages == [NO_HIT_MESSAGE]
        and root.find(f"{_SRW}numberOfRecords") is None
        and root.find(f"{_SRW}records") is None
    )


def parse(payload: bytes, where: str = "") -> Page:
    """SRU の応答 → 総件数と書誌（本題名・出版年・NDC・言語）。著者などは読まない。fail-closed。"""
    return _parse(payload, where, _record)


def parse_details(payload: bytes, where: str = "") -> Page:
    """SRU の応答 → 総件数と、書誌ごとの追加項目（雑誌名・NDLC・刊行の日付・出版者・issued）。

    応答の検査は ``parse`` と同じ（fail-closed）。追加項目が無い書誌は None で通す。著者
    （``dcterms:creator``）は読まない。
    """
    return _parse(payload, where, _detail)


def _month(m: re.Match[str]) -> int | None:
    month = int(m.group(2))
    return month if 1 <= month <= 12 else None


def pick_date(dates: Sequence[str]) -> tuple[str | None, int | None, int | None]:
    """``dcterms:date`` の列 → (使う文字列, 年, 月)。

    「年.月」の形（例 ``2006.5``）で月が 1〜12 の最初のものを使う。無ければ最初の 1 つを使い、
    月は None（科研費の報告書は研究期間 ``2003-2005`` と刊行 ``2006.5`` の 2 つを持つ）。
    月として読むのは「年.月」の形だけ（``2015-03`` は期間の略記と区別できないので月を読まない）。
    """
    for d in dates:
        m = _YEAR_DOT_MONTH.search(d)
        if m and _month(m) is not None:
            return d, int(m.group(1)), _month(m)
    if not dates:
        return None, None, None
    y = _YEAR.search(dates[0])
    return dates[0], (int(y.group(1)) if y else None), None


def _join(values: Sequence[str]) -> str | None:
    """空でない値を出現順に、重複を除いてつなぐ。1 つも無ければ None。"""
    kept = list(dict.fromkeys(v.strip() for v in values if v and v.strip()))
    return MULTI_SEP.join(kept) if kept else None


def _detail(res: ET.Element, where: str) -> dict[str, object]:
    about = res.get(f"{_RDF}about") or ""
    bib_id = about.split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    if not bib_id:
        msg = f"ndl {where}: record without id"
        raise ValueError(msg)
    ndlc = [
        m.group(1)
        for subj in res.findall(f"{_DCT}subject")
        if (m := _NDLC.match(subj.get(f"{_RDF}resource") or ""))
    ]
    date_raw, pub_year, pub_month = pick_date(
        [d.text.strip() for d in res.findall(f"{_DCT}date") if d.text and d.text.strip()]
    )
    return {
        "bib_id": bib_id,
        "publication_name": _join([e.text or "" for e in res.findall(f"{_DCNDL}publicationName")]),
        "ndlc": _join(ndlc),
        "date_raw": date_raw,
        "pub_year": pub_year,
        "pub_month": pub_month,
        # 出版者（団体）の名前だけ。dcterms:creator の下の foaf:name は通らない。
        "publisher": _join(
            [e.text or "" for e in res.findall(f"{_DCT}publisher/{_FOAF}Agent/{_FOAF}name")]
        ),
        "issued_all": _join([e.text or "" for e in res.findall(f"{_DCT}issued")]),
    }


def _parse(
    payload: bytes, where: str, read: Callable[[ET.Element, str], dict[str, object]]
) -> Page:
    try:
        root = ET.fromstring(payload)  # noqa: S314 - trusted public API, stdlib
    except ET.ParseError as e:
        msg = f"ndl {where}: not XML ({e})"
        raise ValueError(msg) from e
    if root.tag != f"{_SRW}searchRetrieveResponse":
        msg = f"ndl {where}: unexpected root {root.tag}"
        raise ValueError(msg)
    diag = root.find(f"{_SRW}diagnostics")
    if diag is not None:
        if _is_no_hit(root, diag):
            return Page(number_of_records=0, records=())
        msg = f"ndl {where}: API returned diagnostics"
        raise ValueError(msg)
    n = root.findtext(f"{_SRW}numberOfRecords")
    if n is None or not n.isdigit():
        msg = f"ndl {where}: missing numberOfRecords"
        raise ValueError(msg)
    records: list[dict[str, object]] = []
    for rec in root.iter(f"{_SRW}record"):
        res = rec.find(f"{_SRW}recordData/{_RDF}RDF/{_DCNDL}BibResource")
        if res is None:
            msg = f"ndl {where}: record without BibResource"
            raise ValueError(msg)
        records.append(read(res, where))
    return Page(number_of_records=int(n), records=tuple(records))


def ndc2(code: object) -> str | None:
    """NDC の綱（先頭 2 桁）。数字 2 桁で始まらない記号は None。"""
    s = str(code or "")
    return s[:2] if len(s) >= 2 and s[:2].isdigit() else None


def in_title(title: str, term: str) -> bool:
    return term in title


def counted(title: str, term: str) -> bool:
    """設計書の数え方: 対象語は「多言語化」などを除く。比較語は本題名に文字列があれば数える。"""
    return counts_as_target(title) if term == TARGET else term in title


def hit_rows(
    corpus: str, term: str, year: int, records: Sequence[Mapping[str, object]]
) -> list[dict[str, object]]:
    """API が返した書誌 1 件 1 行。同じ書誌が 2 回あれば止まる。"""
    seen: set[str] = set()
    rows: list[dict[str, object]] = []
    for r in records:
        bib_id, title = str(r["bib_id"]), str(r["title"])
        if bib_id in seen:
            msg = f"ndl {corpus} {term} {year}: duplicate bib_id {bib_id}"
            raise ValueError(msg)
        seen.add(bib_id)
        issued = str(r["issued"])
        rows.append(
            {
                "corpus": corpus,
                "term": term,
                "year": year,
                "bib_id": bib_id,
                "title": title,
                "issued": issued,
                "date_precision": "year" if len(issued) <= 4 else "month_or_finer",
                "ndc_edition": r["ndc_edition"],
                "ndc": r["ndc"],
                "ndc2": ndc2(r["ndc"]),
                "language": str(r["language"]),
                "in_title": in_title(title, term),
                "counted": counted(title, term),
                "preceding_chars": "|".join(preceding_chars(title, term)),
                "source": SOURCE,
            }
        )
    return rows


def detail_rows(
    corpus: str, term: str, year: int, records: Sequence[Mapping[str, object]]
) -> list[dict[str, object]]:
    """``parse_details`` の書誌 1 件 1 行。キー（corpus・term・year・bib_id）は hit_rows と同じ。"""
    seen: set[str] = set()
    rows: list[dict[str, object]] = []
    for r in records:
        bib_id = str(r["bib_id"])
        if bib_id in seen:
            msg = f"ndl {corpus} {term} {year}: duplicate bib_id {bib_id}"
            raise ValueError(msg)
        seen.add(bib_id)
        row = {**r, "corpus": corpus, "term": term, "year": year, "source": SOURCE}
        rows.append({c: row[c] for c in DETAIL_COLUMNS})
    return rows


def merge_months(
    year_total: int, months: Sequence[Page], where: str
) -> tuple[dict[str, object], ...]:
    """500 件を超えた年: 12 か月の応答をつなぐ。月の件数の和 = 年の件数でなければ止まる。"""
    if len(months) != 12:
        msg = f"ndl {where}: expected 12 monthly pages, got {len(months)}"
        raise ValueError(msg)
    for i, p in enumerate(months, start=1):
        complete(p, f"{where} m{i:02d}")
    if sum(p.number_of_records for p in months) != year_total:
        msg = f"ndl {where}: monthly counts do not add up to the yearly count {year_total}"
        raise ValueError(msg)
    return tuple(r for p in months for r in p.records)


def complete(page: Page, where: str) -> tuple[dict[str, object], ...]:
    """1 回の応答に全件が入っていることを確かめて書誌を返す。"""
    if page.number_of_records > PAGE_LIMIT:
        msg = f"ndl {where}: {page.number_of_records} records exceed the {PAGE_LIMIT} limit"
        raise ValueError(msg)
    if len(page.records) != page.number_of_records:
        msg = f"ndl {where}: got {len(page.records)} of {page.number_of_records} records"
        raise ValueError(msg)
    return page.records


def panel_rows(
    queries: Sequence[Mapping[str, object]],
    hits: Sequence[Mapping[str, object]],
    totals: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    """staged → long 形式の panel 行。分子（hits）と分母（total）は別の行。

    ``api_hits`` = API が返した件数、``hits`` = 本題名で数えた件数。図書は ``hits`` を NDC の綱別
    （``ndc:NN`` / ``ndc:none``）にも分ける。
    """

    def base(
        r: Mapping[str, object], term: str, segment: str, metric: str, value: int
    ) -> dict[str, object]:
        return {
            "iso3": "JPN",
            "year": r["year"],
            "month": 0,
            "corpus": r["corpus"],
            "term": term,
            "segment": segment,
            "metric": metric,
            "value": value,
            "source": SOURCE,
        }

    out: list[dict[str, object]] = []
    for q in queries:
        term = str(q["term"])
        out.append(base(q, term, "all", "api_hits", int(str(q["api_hits"]))))
        out.append(base(q, term, "all", "hits", int(str(q["counted"]))))
    by_ndc: dict[tuple[str, str, int, str], int] = {}
    for h in hits:
        if h["corpus"] != "books" or not h["counted"]:
            continue
        seg = f"ndc:{h['ndc2']}" if h["ndc2"] is not None else "ndc:none"
        k = (str(h["corpus"]), str(h["term"]), int(str(h["year"])), seg)
        by_ndc[k] = by_ndc.get(k, 0) + 1
    for (corpus, term, year, seg), v in sorted(by_ndc.items()):
        out.append(base({"corpus": corpus, "year": year}, term, seg, "hits", v))
    for t in totals:
        out.append(base(t, "", "all", "total", int(str(t["total"]))))
    return out
