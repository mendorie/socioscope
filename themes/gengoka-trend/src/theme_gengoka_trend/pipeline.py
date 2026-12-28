"""fetch -> stage -> mart for gengoka-trend. All I/O goes through ports.

Each source gets its own pure-transform module plus a ``# ---- <source>`` block here; sources stay
independent so a missing raw is reported in ``skipped`` and the others still run.
"""

from collections.abc import Callable, Mapping

from socioscope_core.core.pipeline import Context, Stage, StageResult
from socioscope_core.ports.fetcher import FetchError
from theme_gengoka_trend import ndl, trends

THEME = "gengoka-trend"
PANEL_TABLE = "marts/gengoka_trend_panel"

# Cross-corpus panel, long format. Numerator (hits) and denominator (total) are separate rows
# so that ratios are always computed in the analysis, never stored without their parts.
PANEL_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "month",  # 0 = annual row, 1..12 = monthly row
    "corpus",  # books / articles / diet / search / wikipedia
    "term",  # 言語化 / 見える化 / ... / "" for a denominator row
    "segment",  # all / ndc:<2 digits> / ndc:none
    "metric",  # hits（本題名で数えた件数）/ api_hits（API が返した件数）/ total / index
    "value",
    "source",
)
PANEL_KEY: tuple[str, ...] = (
    "iso3",
    "year",
    "month",
    "corpus",
    "term",
    "segment",
    "metric",
    "source",
)


def build_panel(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Deterministic mart: keep only the panel columns, sort by key, reject duplicate keys."""
    out = [{c: r.get(c) for c in PANEL_COLUMNS} for r in rows]
    out.sort(key=lambda r: tuple(str(r[k]) for k in PANEL_KEY))
    seen: set[tuple[object, ...]] = set()
    for r in out:
        k = tuple(r[c] for c in PANEL_KEY)
        if k in seen:
            msg = f"duplicate panel key {k}"
            raise ValueError(msg)
        seen.add(k)
    return out


def fetch(ctx: Context, manual: Mapping[str, bytes] | None = None) -> StageResult:
    """*manual*: hand-saved files (file name -> content) read by the wiring; never fetched."""
    written: list[str] = []
    skipped: list[str] = []
    _fetch_ndl(ctx, written, skipped)
    _fetch_trends(ctx, manual or {}, written, skipped)
    return StageResult(stage=Stage.FETCH, written=tuple(written), skipped=tuple(skipped))


def stage(ctx: Context) -> StageResult:
    written: list[str] = []
    skipped: list[str] = []
    notes: list[str] = []
    _stage_ndl(ctx, written, skipped)
    _stage_trends(ctx, written, skipped, notes)
    return StageResult(
        stage=Stage.STAGE, written=tuple(written), skipped=tuple(skipped), notes=tuple(notes)
    )


def mart(ctx: Context) -> StageResult:
    # An empty Parquet has no columns and DuckDB cannot read it, so the panel is written only
    # once a source has produced rows.
    written: list[str] = []
    skipped: list[str] = []
    notes: list[str] = []
    rows: list[dict[str, object]] = []
    tables = set(ctx.tables.list_tables())
    if ctx.wants(ndl.SOURCE):
        if {NDL_QUERIES_TABLE, NDL_TOTALS_TABLE} <= tables:
            hits = ctx.tables.read_table(NDL_HITS_TABLE) if NDL_HITS_TABLE in tables else []
            rows += ndl.panel_rows(
                ctx.tables.read_table(NDL_QUERIES_TABLE),
                hits,
                ctx.tables.read_table(NDL_TOTALS_TABLE),
            )
            if NDL_STAGE2_QUERIES_TABLE in tables:
                # 第 2 段の 4 語: api_hits / hits だけ（NDC の内訳と分母の行は足さない）。
                rows += ndl.panel_rows(ctx.tables.read_table(NDL_STAGE2_QUERIES_TABLE), [], [])
            if NDL_STAGE3_QUERIES_TABLE in tables:
                # 第 3 段の語: api_hits / hits と NDC の綱別（分母の行は足さない）。第 1 段の比較語
                # でもある語は、第 1 段の行が同じキー・同じ値で既にあるので足さない。
                hits3 = (
                    ctx.tables.read_table(NDL_STAGE3_HITS_TABLE)
                    if NDL_STAGE3_HITS_TABLE in tables
                    else []
                )
                rows += ndl.panel_rows(
                    _not_in_stage1(ctx.tables.read_table(NDL_STAGE3_QUERIES_TABLE)),
                    _not_in_stage1(hits3),
                    [],
                )
            if NDL_STAGE4_QUERIES_TABLE in tables:
                # 第 4 段の語: 表記をまとめた語の単位（同じ書誌は 1 回）の api_hits / hits と、
                # 図書の NDC の綱別。第 2 段の語でもある「伝え方」は第 2 段の行があるので足さない。
                hits4 = (
                    ctx.tables.read_table(NDL_STAGE4_HITS_TABLE)
                    if NDL_STAGE4_HITS_TABLE in tables
                    else []
                )
                term_queries, term_hits = ndl.stage4_term_rows(
                    ctx.tables.read_table(NDL_STAGE4_QUERIES_TABLE), hits4
                )
                rows += ndl.panel_rows(_only_new(term_queries), _only_new(term_hits), [])
            if NDL_STAGE5_QUERIES_TABLE in tables:
                # 第 5 段の語: 数え方は第 4 段と同じ（表記をまとめ、同じ年の同じ書誌は 1 回）。
                # api_hits / hits と NDC の綱別。第 1〜4 段と同じ語は無い。
                hits5 = (
                    ctx.tables.read_table(NDL_STAGE5_HITS_TABLE)
                    if NDL_STAGE5_HITS_TABLE in tables
                    else []
                )
                rows += ndl.panel_rows(
                    *ndl.stage4_term_rows(ctx.tables.read_table(NDL_STAGE5_QUERIES_TABLE), hits5),
                    [],
                )
            if NDL_STAGE6_QUERIES_TABLE in tables:
                # 第 6 段の語: 数え方は第 4 段・第 5 段と同じ。api_hits / hits と NDC の綱別。
                # 第 3 段の語でもある「心理的安全性」は第 3 段の行が同じキー・同じ値で既にあるので
                # 足さない。
                hits6 = (
                    ctx.tables.read_table(NDL_STAGE6_HITS_TABLE)
                    if NDL_STAGE6_HITS_TABLE in tables
                    else []
                )
                term_queries, term_hits = ndl.stage4_term_rows(
                    ctx.tables.read_table(NDL_STAGE6_QUERIES_TABLE), hits6
                )
                rows += ndl.panel_rows(_only_new(term_queries), _only_new(term_hits), [])
        else:
            skipped.append(f"{ndl.SOURCE}: staged tables missing (run stage)")
    if ctx.wants(trends.SOURCE):
        if TRENDS_MONTHLY_TABLE in tables:
            monthly = ctx.tables.read_table(TRENDS_MONTHLY_TABLE)
            rows += trends.panel_rows(monthly)
            left_out = [f"{r['year']}-{r['month']:02d}" for r in monthly if r["partial"]]
            if left_out:
                notes.append(
                    f"{trends.SOURCE}: partial month left out of the panel: {', '.join(left_out)}"
                )
        else:
            skipped.append(f"{trends.SOURCE}: staged table missing (run stage)")
    if rows:
        ctx.tables.write_table(PANEL_TABLE, build_panel(rows))
        written.append(PANEL_TABLE)
    return StageResult(
        stage=Stage.MART, written=tuple(written), skipped=tuple(skipped), notes=tuple(notes)
    )


# ---- 国立国会図書館サーチ API（図書・雑誌記事索引: 語 × 年の書誌と、年の総数）-------------
# 1 語 × 1 年を 1 回（500 件まで）で取る。500 件を超えた年だけ 12 か月に分けて取り直す。raw に
# あるものは取り直さない（途中で止まっても続きから取れる）。取得の間隔は fetcher の設定
# （ndlsearch.ndl.go.jp は 20 秒）。続けて 3 回失敗したら、このソースの取得をやめる。

NDL_HITS_TABLE = "staged/ndl/title_hits"  # API が返した書誌 1 件 1 行（本題名・NDC・数えたか）
NDL_QUERIES_TABLE = "staged/ndl/queries"  # 語 × 年: API の件数、本題名にある件数、数えた件数
NDL_TOTALS_TABLE = "staged/ndl/totals"  # 資料群 × 年の総数（分母）
# 第 2 段（design「第 2 段: 背景の仮説」）。第 1 段の 3 つの表には足さず、別の表に置く。
NDL_STAGE2_HITS_TABLE = "staged/ndl/stage2_title_hits"  # 図書の 4 語。列は title_hits と同じ
NDL_STAGE2_QUERIES_TABLE = "staged/ndl/stage2_queries"  # 図書の 4 語 × 年。列は queries と同じ
NDL_DETAILS_TABLE = "staged/ndl/record_details"  # 書誌 × 検索: 雑誌名・NDLC・刊行月・出版者
# 第 3 段（design「第 3 段: 前後の語の探索」）。図書の 12 語。record_details には入れない。
NDL_STAGE3_HITS_TABLE = "staged/ndl/stage3_title_hits"  # 列は title_hits と同じ
NDL_STAGE3_QUERIES_TABLE = "staged/ndl/stage3_queries"  # 列は queries と同じ
# 第 4 段（design「第 4 段」）。図書の 18 語と 3 語の雑誌記事。表記（variant）ごとに 1 行。
NDL_STAGE4_HITS_TABLE = "staged/ndl/stage4_title_hits"  # title_hits の列 ＋ term_group・variant
NDL_STAGE4_QUERIES_TABLE = "staged/ndl/stage4_queries"  # queries の列 ＋ term_group・variant
# 第 5 段（design「第 5 段」）。図書の 8 語。表記（variant）ごとに 1 行。側の列は無い。
NDL_STAGE5_HITS_TABLE = "staged/ndl/stage5_title_hits"  # title_hits の列 ＋ variant
NDL_STAGE5_QUERIES_TABLE = "staged/ndl/stage5_queries"  # queries の列 ＋ variant
# 第 6 段（design「第 6 段」）。図書の 16 語と参考の語「1 on 1」。表記（variant）ごとに 1 行。
# 側の列は無い。
NDL_STAGE6_HITS_TABLE = "staged/ndl/stage6_title_hits"  # title_hits の列 ＋ variant
NDL_STAGE6_QUERIES_TABLE = "staged/ndl/stage6_queries"  # queries の列 ＋ variant
_NDL_MAX_FAILURES = 3
_EARLIER_TERMS = frozenset((*ndl.TERMS, *ndl.STAGE2_TERMS, *ndl.STAGE3_TERMS))


class _StopSourceError(Exception):
    pass


def _not_in_stage1(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    return [r for r in rows if r["term"] not in ndl.TERMS]


def _only_new(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """第 4 段・第 6 段の語のうち、第 1〜3 段の語でもあるもの（行が既にある）を除く。"""
    return [r for r in rows if r["term"] not in _EARLIER_TERMS]


def _ndl_get(
    ctx: Context,
    written: list[str],
    skipped: list[str],
    failures: list[int],
    key: tuple[str, str | None, int, int | None],
) -> bytes | None:
    name = ndl.raw_name(*key)
    cached = ctx.raw.get(theme=THEME, source=ndl.SOURCE, name=name)
    if cached is not None:
        return cached
    url = ndl.url(*key)
    try:
        payload = ctx.fetcher.fetch(url)
        if not ndl.looks_like_response(payload):
            msg = "unexpected payload (not an SRU response)"
            raise FetchError(msg)
    except FetchError as e:
        skipped.append(f"{name}: {e}")
        failures[0] += 1
        if failures[0] >= _NDL_MAX_FAILURES:
            skipped.append(f"{ndl.SOURCE}: stopped after {failures[0]} consecutive failures")
            raise _StopSourceError from e
        return None
    failures[0] = 0
    rec = ctx.raw.put(
        theme=THEME, source=ndl.SOURCE, name=name, url=url, license=ndl.LICENSE, payload=payload
    )
    written.append(rec.relative_path)
    return payload


def _fetch_ndl(ctx: Context, written: list[str], skipped: list[str]) -> None:
    if not ctx.wants(ndl.SOURCE):
        return
    failures = [0]
    try:
        for corpus in ndl.CORPORA:
            for year in ndl.YEARS:
                _ndl_get(ctx, written, skipped, failures, (corpus, None, year, None))
                for term in ndl.TERMS:
                    _fetch_ndl_term_year(ctx, written, skipped, failures, corpus, term, year)
        # 第 2 段の 4 語（図書だけ。分母は上で取った図書の総数を使い、取り直さない）。
        for year in ndl.YEARS:
            for term in ndl.STAGE2_TERMS:
                _fetch_ndl_term_year(ctx, written, skipped, failures, ndl.STAGE2_CORPUS, term, year)
        # 第 3 段の 12 語（図書だけ。第 1 段の比較語でもある 2 語は raw にあるので取り直さない）。
        for year in ndl.YEARS:
            for term in ndl.STAGE3_TERMS:
                _fetch_ndl_term_year(ctx, written, skipped, failures, ndl.STAGE3_CORPUS, term, year)
        # 第 4 段: 表記ごとに検索する（図書の 18 語と、3 語の雑誌記事）。途中で止まっても語が丸ごと
        # 残るように、1 つの検索の全部の年を取ってから次の検索へ進む。第 2 段の語でもある「伝え方」
        # は raw にあるので取り直さない。
        for corpus, _, variant in ndl.STAGE4_SEARCHES:
            for year in ndl.YEARS:
                _fetch_ndl_term_year(ctx, written, skipped, failures, corpus, variant, year)
        # 第 5 段: 図書の 8 語を表記ごとに検索する。第 4 段と同じく 1 つの検索の全部の年を取って
        # から次の検索へ進む。
        for corpus, _, variant in ndl.STAGE5_SEARCHES:
            for year in ndl.YEARS:
                _fetch_ndl_term_year(ctx, written, skipped, failures, corpus, variant, year)
        # 第 6 段: 16 語と参考の語を表記ごとに検索する。進め方は第 5 段と同じ。第 3 段の語でもある
        # 「心理的安全性」は raw にあるので取り直さない。
        for corpus, _, variant in ndl.STAGE6_SEARCHES:
            for year in ndl.YEARS:
                _fetch_ndl_term_year(ctx, written, skipped, failures, corpus, variant, year)
    except _StopSourceError:
        return


def _fetch_ndl_term_year(
    ctx: Context,
    written: list[str],
    skipped: list[str],
    failures: list[int],
    corpus: str,
    term: str,
    year: int,
) -> None:
    """1 語 × 1 年を取る。500 件を超えていたら 12 か月に分けて取る。"""
    payload = _ndl_get(ctx, written, skipped, failures, (corpus, term, year, None))
    if payload is None:
        return
    try:
        n = ndl.parse(payload, ndl.raw_name(corpus, term, year)).number_of_records
    except ValueError as e:
        skipped.append(str(e))
        return
    if n > ndl.PAGE_LIMIT:
        for month in range(1, 13):
            _ndl_get(ctx, written, skipped, failures, (corpus, term, year, month))


def _ndl_records(
    ctx: Context,
    corpus: str,
    term: str,
    year: int,
    parse: Callable[[bytes, str], ndl.Page] = ndl.parse,
) -> tuple[int, tuple[dict[str, object], ...]] | None:
    """(API の件数, 全書誌)。raw が無ければ None。照合が通らなければ ValueError。"""
    name = ndl.raw_name(corpus, term, year)
    payload = ctx.raw.get(theme=THEME, source=ndl.SOURCE, name=name)
    if payload is None:
        return None
    page = parse(payload, name)
    if page.number_of_records <= ndl.PAGE_LIMIT:
        return page.number_of_records, ndl.complete(page, name)
    months: list[ndl.Page] = []
    for month in range(1, 13):
        mname = ndl.raw_name(corpus, term, year, month)
        mp = ctx.raw.get(theme=THEME, source=ndl.SOURCE, name=mname)
        if mp is None:
            msg = f"ndl {mname}: raw missing (run fetch)"
            raise ValueError(msg)
        months.append(parse(mp, mname))
    return page.number_of_records, ndl.merge_months(page.number_of_records, months, name)


def _stage_ndl(ctx: Context, written: list[str], skipped: list[str]) -> None:
    if not ctx.wants(ndl.SOURCE):
        return
    hits: list[dict[str, object]] = []
    queries: list[dict[str, object]] = []
    totals: list[dict[str, object]] = []
    for corpus in ndl.CORPORA:
        for year in ndl.YEARS:
            name = ndl.raw_name(corpus, None, year)
            payload = ctx.raw.get(theme=THEME, source=ndl.SOURCE, name=name)
            if payload is None:
                skipped.append(f"{name}: raw missing (run fetch)")
            else:
                try:
                    total = ndl.parse(payload, name).number_of_records
                except ValueError as e:
                    skipped.append(str(e))
                else:
                    totals.append(
                        {"corpus": corpus, "year": year, "total": total, "source": ndl.SOURCE}
                    )
            for term in ndl.TERMS:
                counted = _ndl_term_year(ctx, skipped, corpus, term, year)
                if counted is not None:
                    hits.extend(counted[0])
                    queries.append(counted[1])
    # 第 2 段: 4 語の表（第 1 段の表とは別）と、書誌の追加項目。
    hits2: list[dict[str, object]] = []
    queries2: list[dict[str, object]] = []
    details: list[dict[str, object]] = []
    for corpus, term in ndl.DETAIL_SCOPE:
        stage2 = term in ndl.STAGE2_TERMS
        for year in ndl.YEARS:
            # 第 1 段の語（対象語）の欠け・照合の失敗は上の loop が skipped に書いている。
            quiet: list[str] = []
            counted = _ndl_term_year(ctx, skipped if stage2 else quiet, corpus, term, year)
            if counted is None:
                continue
            try:
                got = _ndl_records(ctx, corpus, term, year, ndl.parse_details)
                rows = ndl.detail_rows(corpus, term, year, got[1] if got else ())
                if got is None or len(rows) != len(counted[0]):
                    msg = f"ndl {ndl.raw_name(corpus, term, year)}: details do not match the hits"
                    raise ValueError(msg)
            except ValueError as e:
                skipped.append(str(e))
                continue
            details.extend(rows)
            if stage2:
                hits2.extend(counted[0])
                queries2.append(counted[1])
    # 第 3 段: 12 語の表だけ（書誌の追加項目は読まない）。
    hits3: list[dict[str, object]] = []
    queries3: list[dict[str, object]] = []
    for term in ndl.STAGE3_TERMS:
        for year in ndl.YEARS:
            # 第 1 段の比較語でもある語の欠け・照合の失敗は、最初の loop が skipped に書いている。
            said = [] if term in ndl.TERMS else skipped
            counted = _ndl_term_year(ctx, said, ndl.STAGE3_CORPUS, term, year)
            if counted is not None:
                hits3.extend(counted[0])
                queries3.append(counted[1])
    # 第 4 段: 表記ごとに 1 行。ある年に 1 つでも表記が欠ける・照合が通らない語は、その年の全部の
    # 表記を表に入れない（語の単位の合算が欠けた表記を除いた数にならないようにする）。
    hits4: list[dict[str, object]] = []
    queries4: list[dict[str, object]] = []
    for corpus, term in ndl.STAGE4_SCOPE:
        for year in ndl.YEARS:
            whole = _ndl_variants_year(ctx, skipped, corpus, ndl.STAGE4_VARIANTS[term], year)
            for variant_hits, variant_query in whole:
                hits4.extend(ndl.stage4_row(term, r) for r in variant_hits)
                queries4.append(ndl.stage4_row(term, variant_query))
    # 第 5 段: 第 4 段と同じ決まり（表記ごとに 1 行、表記が欠ける語のその年は入れない）。側の列は
    # 無い。書誌の追加項目は読まない。
    hits5: list[dict[str, object]] = []
    queries5: list[dict[str, object]] = []
    for corpus, term in ndl.STAGE5_SCOPE:
        for year in ndl.YEARS:
            whole = _ndl_variants_year(ctx, skipped, corpus, ndl.STAGE5_VARIANTS[term], year)
            for variant_hits, variant_query in whole:
                hits5.extend(ndl.stage5_row(term, r) for r in variant_hits)
                queries5.append(ndl.stage5_row(term, variant_query))
    # 第 6 段: 第 5 段と同じ決まり。第 3 段の語でもある「心理的安全性」は第 3 段の raw を読む。
    hits6: list[dict[str, object]] = []
    queries6: list[dict[str, object]] = []
    for corpus, term in ndl.STAGE6_SCOPE:
        for year in ndl.YEARS:
            whole = _ndl_variants_year(ctx, skipped, corpus, ndl.STAGE6_VARIANTS[term], year)
            for variant_hits, variant_query in whole:
                hits6.extend(ndl.stage6_row(term, r) for r in variant_hits)
                queries6.append(ndl.stage6_row(term, variant_query))
    for table, rows in (
        (NDL_HITS_TABLE, hits),
        (NDL_QUERIES_TABLE, queries),
        (NDL_TOTALS_TABLE, totals),
        (NDL_STAGE2_HITS_TABLE, hits2),
        (NDL_STAGE2_QUERIES_TABLE, queries2),
        (NDL_DETAILS_TABLE, details),
        (NDL_STAGE3_HITS_TABLE, hits3),
        (NDL_STAGE3_QUERIES_TABLE, queries3),
        (NDL_STAGE4_HITS_TABLE, hits4),
        (NDL_STAGE4_QUERIES_TABLE, queries4),
        (NDL_STAGE5_HITS_TABLE, hits5),
        (NDL_STAGE5_QUERIES_TABLE, queries5),
        (NDL_STAGE6_HITS_TABLE, hits6),
        (NDL_STAGE6_QUERIES_TABLE, queries6),
    ):
        if rows:
            ctx.tables.write_table(table, rows)
            written.append(table)


def _ndl_variants_year(
    ctx: Context, skipped: list[str], corpus: str, variants: tuple[str, ...], year: int
) -> list[tuple[list[dict[str, object]], dict[str, object]]]:
    """1 つの語の全部の表記 × 1 年の (title_hits の行, queries の行)。1 つでも表記が欠ける・照合が
    通らないときは、理由を *skipped* に書いて空のリスト（その語のその年は表に入れない）。"""
    parts = [
        # 第 1〜3 段の語でもある表記の欠け・照合の失敗は、先の loop が書いている。
        _ndl_term_year(
            ctx,
            [] if corpus == "books" and variant in _EARLIER_TERMS else skipped,
            corpus,
            variant,
            year,
        )
        for variant in variants
    ]
    whole = [p for p in parts if p is not None]
    return whole if len(whole) == len(parts) else []


def _ndl_term_year(
    ctx: Context, skipped: list[str], corpus: str, term: str, year: int
) -> tuple[list[dict[str, object]], dict[str, object]] | None:
    """1 語 × 1 年の (title_hits の行, queries の行)。raw が無い・照合が通らないときは
    *skipped* に理由を書いて None（その年は表に入れない）。"""
    try:
        got = _ndl_records(ctx, corpus, term, year)
        if got is None:
            skipped.append(f"{ndl.raw_name(corpus, term, year)}: raw missing (run fetch)")
            return None
        rows = ndl.hit_rows(corpus, term, year, got[1])
    except ValueError as e:
        skipped.append(str(e))
        return None
    query: dict[str, object] = {
        "corpus": corpus,
        "term": term,
        "year": year,
        "api_hits": got[0],
        "in_title": sum(1 for r in rows if r["in_title"]),
        "counted": sum(1 for r in rows if r["counted"]),
        "source": ndl.SOURCE,
    }
    return rows, query


# ---- Google Trends（検索指数: 著者が画面から保存した CSV。HTTP では取りに行かない）-------------
# wiring が受け口（data/raw/_inbox/gengoka-trend/google_trends/*.csv）から読んだ中身を受け取り、
# ファイル名と中身の検査が通ったものだけを raw に入れる（manifest に sha256 と条件の URL が残る）。
# 値は保存のたびに動くので、stage は保存時刻が最も新しい 1 つだけを使い、ほかと混ぜない。

TRENDS_MONTHLY_TABLE = "staged/google_trends/monthly"  # 月 1 行: 指数、元の CSV、保存時刻、partial
TRENDS_INBOX = f"raw/_inbox/{THEME}/{trends.SOURCE}"  # data ディレクトリからの相対（wiring が読む）


def _trends_raw_names(ctx: Context) -> list[str]:
    return sorted(
        {r.name for r in ctx.raw.records() if (r.theme, r.source) == (THEME, trends.SOURCE)}
    )


def _fetch_trends(
    ctx: Context, manual: Mapping[str, bytes], written: list[str], skipped: list[str]
) -> None:
    if not ctx.wants(trends.SOURCE):
        return
    if not manual:
        if not _trends_raw_names(ctx):
            skipped.append(f"{trends.SOURCE}: no CSV in the inbox ({TRENDS_INBOX}/*.csv)")
        return
    for name in sorted(manual):
        payload = manual[name]
        try:
            trends.monthly_rows(name, payload)
        except ValueError as e:
            skipped.append(str(e))
            continue
        cached = ctx.raw.get(theme=THEME, source=trends.SOURCE, name=name)
        if cached is not None:
            if cached != payload:
                skipped.append(
                    f"{trends.SOURCE} {name}: already in raw with different content (raw kept)"
                )
            continue
        rec = ctx.raw.put(
            theme=THEME,
            source=trends.SOURCE,
            name=name,
            url=trends.CONDITIONS_URL,
            license=trends.LICENSE,
            payload=payload,
        )
        written.append(rec.relative_path)


def _stage_trends(ctx: Context, written: list[str], skipped: list[str], notes: list[str]) -> None:
    if not ctx.wants(trends.SOURCE):
        return
    saved: list[tuple[str, str]] = []  # (保存時刻, 名前)
    for name in _trends_raw_names(ctx):
        try:
            saved.append((trends.file_info(name).saved_at.isoformat(), name))
        except ValueError as e:
            skipped.append(str(e))
    if not saved:
        skipped.append(f"{trends.SOURCE}: raw missing (put the saved CSV in the inbox, run fetch)")
        return
    saved.sort()
    newest = saved[-1][1]
    payload = ctx.raw.get(theme=THEME, source=trends.SOURCE, name=newest)
    try:
        if payload is None:
            msg = f"{trends.SOURCE} {newest}: in the manifest but not in raw"
            raise ValueError(msg)
        rows = trends.monthly_rows(newest, payload)
    except ValueError as e:
        # 古い CSV には戻らない（どの保存を使ったかを黙って変えない）。
        skipped.append(str(e))
        return
    ctx.tables.write_table(TRENDS_MONTHLY_TABLE, rows)
    written.append(TRENDS_MONTHLY_TABLE)
    others = [n for _, n in saved[:-1]]
    if others:
        notes.append(f"{trends.SOURCE}: used {newest}; not used: {', '.join(others)}")
