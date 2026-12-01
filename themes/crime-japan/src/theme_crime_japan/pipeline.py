"""fetch -> stage -> mart for crime-japan. All I/O goes through ports.

Each source gets its own pure-transform module (``npa.py`` …) plus a ``# ---- <source>`` block
here; sources stay independent so a missing raw is reported in ``skipped`` and the others still
run. Sources are adopted one by one after `/new-source` checks licence and tables
(design/data-sources.md); the remaining candidates are listed in design/themes/crime-japan.md.
"""

from socioscope_core.core.pipeline import Context, Stage, StageResult
from socioscope_core.ports.fetcher import FetchError
from theme_crime_japan import (
    eijusha,
    higai,
    jinsui,
    moj,
    npa,
    nyukan,
    sotai,
    survey,
    tokushu,
    zairyu,
)

THEME = "crime-japan"
PANEL_TABLE = "marts/crime_japan_panel"

# Cross-source panel, long format. Offence class and population group are separate columns so
# that "重要犯罪 vs それ以外" (H2) and "日本人 vs 来日外国人 vs その他の外国人" (H3/H4) never get
# folded into the metric name.
PANEL_COLUMNS: tuple[str, ...] = (
    "iso3",
    "year",
    "unit",  # national / pref:<2-digit code>
    "category",  # penal_code / juyo / kyoaku / theft / other_penal / special_law / all
    "group",  # total / japanese / foreign_rainichi / foreign_other / foreign_resident
    "metric",  # recognized_cases / cleared_cases / arrested_persons / population / share_pct
    "value",
    "source",
)
PANEL_KEY: tuple[str, ...] = ("iso3", "year", "unit", "category", "group", "metric", "source")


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


def fetch(ctx: Context) -> StageResult:
    written: list[str] = []
    skipped: list[str] = []
    notes: list[str] = []
    written, skipped, notes = _fetch_npa(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_sotai(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_moj(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_jinsui(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_zairyu(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_nyukan(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_survey(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_eijusha(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_higai(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_tokushu(ctx, written, skipped, notes)
    return StageResult(
        stage=Stage.FETCH, written=tuple(written), skipped=tuple(skipped), notes=tuple(notes)
    )


def stage(ctx: Context, manual: survey.ManualTables | None = None) -> StageResult:
    """*manual* = the hand-entered survey tables (text of the packaged CSVs). The wiring reads
    the files and passes them in, so this module keeps all I/O behind the ports."""
    written: list[str] = []
    skipped: list[str] = []
    written, skipped = _stage_npa(ctx, written, skipped)
    written, skipped = _stage_sotai(ctx, written, skipped)
    written, skipped = _stage_moj(ctx, written, skipped)
    written, skipped = _stage_jinsui(ctx, written, skipped)
    written, skipped = _stage_zairyu(ctx, written, skipped)
    written, skipped = _stage_nyukan(ctx, written, skipped)
    written, skipped = _stage_survey(ctx, manual, written, skipped)
    written, skipped = _stage_eijusha(ctx, written, skipped)
    written, skipped = _stage_higai(ctx, written, skipped)
    written, skipped = _stage_tokushu(ctx, written, skipped)
    return StageResult(stage=Stage.STAGE, written=tuple(written), skipped=tuple(skipped))


def mart(ctx: Context) -> StageResult:
    # An empty Parquet has no columns and DuckDB cannot read it, so the panel is written only
    # when a source produced rows.
    written: list[str] = []
    skipped: list[str] = []
    notes: list[str] = []
    rows: list[dict[str, object]] = []
    rows, skipped, notes = _mart_npa(ctx, rows, skipped, notes)
    rows, skipped, notes = _mart_moj(ctx, rows, skipped, notes)
    rows, skipped, notes = _mart_jinsui(ctx, rows, skipped, notes)
    rows, skipped, notes = _mart_zairyu(ctx, rows, skipped, notes)
    if rows:
        ctx.tables.write_table(PANEL_TABLE, build_panel(rows))
        written.append(PANEL_TABLE)
    return StageResult(
        stage=Stage.MART, written=tuple(written), skipped=tuple(skipped), notes=tuple(notes)
    )


# ---- npa_hanzai_tokei: 警察庁 犯罪統計書（表 3、年次別 外国人、表 45 年齢・性別、表 5・6 手口別）

OFFENSES_TABLE = "staged/npa/hanzai_tokei_offenses"
FOREIGN_TABLE = "staged/npa/hanzai_tokei_foreign"
# 表 45（年齢階級 × 性別の検挙人員）。年齢の次元は panel に無いので staged だけ（mart は読まない）。
NPA_AGE_TABLE = "staged/npa/hanzai_tokei_age"
# 表 5・6（窃盗／詐欺 手口別、全国の行）。手口の次元は panel に無いので staged だけ。年版ごとの行を
# そのまま持つ（重複年を選ばない）。
THEFT_MODUS_TABLE = "staged/npa/hanzai_tokei_theft_modus"
FRAUD_MODUS_TABLE = "staged/npa/hanzai_tokei_fraud_modus"
_NPA_TABLES = {"offenses": OFFENSES_TABLE, "foreign": FOREIGN_TABLE}
_NPA_MODUS_TABLES = {"theft_modus": THEFT_MODUS_TABLE, "fraud_modus": FRAUD_MODUS_TABLE}
_NPA_KEYS = ("offenses", "foreign", "age", *_NPA_MODUS_TABLES)


def _parse_npa(key: str, sheets: npa.Sheets, edition: str) -> list[dict[str, object]]:
    if key in _NPA_MODUS_TABLES:
        return npa.parse_modus(sheets, edition, key)
    parsers = {"offenses": npa.parse_offenses, "foreign": npa.parse_foreign, "age": npa.parse_age}
    return parsers[key](sheets, edition)


def _fetch_npa(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(npa.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for edition in sorted(npa.EDITIONS, key=lambda e: npa.EDITIONS[e].year, reverse=True):
        for key in npa.keys(edition):
            url, name = npa.url(edition, key), npa.raw_name(edition, key)
            if ctx.raw.get(theme=THEME, source=npa.SOURCE, name=name) is not None:
                # An edition is a published yearbook: one download each, not one per run.
                kept.append(name)
                continue
            try:
                payload = ctx.fetcher.fetch(url)
            except FetchError as e:
                skipped.append(f"{name}: {e}")
                continue
            if not payload.startswith(npa.magic(edition)):
                # An error page served with HTTP 200 must not enter raw / the manifest.
                skipped.append(f"{name}: non-{npa.EDITIONS[edition].ext} payload")
                continue
            rec = ctx.raw.put(
                theme=THEME,
                source=npa.SOURCE,
                name=name,
                url=url,
                license=npa.LICENSE,
                payload=payload,
            )
            written.append(rec.relative_path)
    if kept:
        notes.append(f"npa: {len(kept)} already in raw, not fetched again: {', '.join(kept)}")
    return written, skipped, notes


def _stage_npa(ctx: Context, written: list[str], skipped: list[str]) -> tuple[list[str], list[str]]:
    if not ctx.wants(npa.SOURCE):
        return written, skipped
    staged: dict[str, list[dict[str, object]]] = {key: [] for key in _NPA_KEYS}
    for edition in sorted(npa.EDITIONS, key=lambda e: npa.EDITIONS[e].year, reverse=True):
        for key in npa.keys(edition):
            name = npa.raw_name(edition, key)
            payload = ctx.raw.get(theme=THEME, source=npa.SOURCE, name=name)
            if payload is None:
                skipped.append(f"{name}: raw missing (run fetch)")
                continue
            try:
                sheets = npa.workbook_sheets(payload, npa.EDITIONS[edition].ext)
                staged[key] += _parse_npa(key, sheets, edition)
            except ValueError as e:
                skipped.append(f"{name}: layout not recognised ({e})")
    for key in _NPA_TABLES:
        if staged[key]:
            ctx.tables.write_table(_NPA_TABLES[key], staged[key])
            written.append(_NPA_TABLES[key])
    if staged["age"]:
        # 表 45 は表 3 の検挙人員を年齢で分けた表: 刑法犯総数が合わなければ書かない。
        try:
            npa.check_age_against_offenses(staged["age"], staged["offenses"])
        except ValueError as e:
            skipped.append(f"{NPA_AGE_TABLE}: check failed, not written ({e})")
        else:
            ctx.tables.write_table(NPA_AGE_TABLE, staged["age"])
            written.append(NPA_AGE_TABLE)
    for key, table in _NPA_MODUS_TABLES.items():
        if not staged[key]:
            continue
        # 手口の和が同じ年版の表 3（C 窃盗犯／D-a 詐欺）と全年で合わなければ書かない。
        try:
            npa.check_modus_against_offenses(staged[key], staged["offenses"], key)
        except ValueError as e:
            skipped.append(f"{table}: check failed, not written ({e})")
        else:
            ctx.tables.write_table(table, staged[key])
            written.append(table)
    return written, skipped


def _mart_npa(
    ctx: Context, rows: list[dict[str, object]], skipped: list[str], notes: list[str]
) -> tuple[list[dict[str, object]], list[str], list[str]]:
    if not ctx.wants(npa.SOURCE):
        return rows, skipped, notes
    tables = set(ctx.tables.list_tables())
    inputs: dict[str, list[dict[str, object]]] = {}
    for key in _NPA_TABLES:
        if _NPA_TABLES[key] in tables:
            inputs[key] = ctx.tables.read_table(_NPA_TABLES[key])
        else:
            inputs[key] = []
            skipped.append(f"{_NPA_TABLES[key]}: staged missing (run stage)")
    new_rows, new_notes = npa.build_panel_rows(inputs["offenses"], inputs["foreign"])
    return rows + new_rows, skipped, notes + new_notes


# ---- npa_sotai: 警察庁 組織犯罪の情勢 図表 3-10（来日外国人の在留資格別検挙人員）-------------

# staged だけ（H4 の主仕様の分子。在留資格・滞在区分の次元は panel に無いので mart は読まない）。
SOTAI_TABLE = "staged/npa/sotai_status"


def _fetch_sotai(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(sotai.SOURCE):
        return written, skipped, notes
    name = sotai.RAW_NAME
    if ctx.raw.get(theme=THEME, source=sotai.SOURCE, name=name) is not None:
        # One table of a published yearly report: one download, not one per run.
        notes.append(f"sotai: {name} already in raw, not fetched again")
        return written, skipped, notes
    try:
        payload = ctx.fetcher.fetch(sotai.URL)
    except FetchError as e:
        skipped.append(f"{name}: {e}")
        return written, skipped, notes
    if not sotai.looks_like_table(payload):
        # CSV has no magic number: an error page served with HTTP 200 is told by the title.
        skipped.append(f"{name}: not the table (payload does not start with the cp932 title)")
        return written, skipped, notes
    rec = ctx.raw.put(
        theme=THEME,
        source=sotai.SOURCE,
        name=name,
        url=sotai.URL,
        license=sotai.LICENSE,
        payload=payload,
    )
    written.append(rec.relative_path)
    return written, skipped, notes


def _stage_sotai(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(sotai.SOURCE):
        return written, skipped
    payload = ctx.raw.get(theme=THEME, source=sotai.SOURCE, name=sotai.RAW_NAME)
    if payload is None:
        skipped.append(f"{sotai.RAW_NAME}: raw missing (run fetch)")
        return written, skipped
    try:
        rows = sotai.parse(payload)
    except ValueError as e:
        skipped.append(f"{sotai.RAW_NAME}: layout not recognised ({e})")
        return written, skipped
    # 別の公表物（犯罪統計書の年次別 外国人）と来日外国人の検挙人員が合うときだけ書く。
    if FOREIGN_TABLE not in ctx.tables.list_tables():
        skipped.append(
            f"{SOTAI_TABLE}: cannot be checked, not written "
            f"({FOREIGN_TABLE} missing: run stage for {npa.SOURCE} first)"
        )
        return written, skipped
    try:
        sotai.check_against_foreign(rows, ctx.tables.read_table(FOREIGN_TABLE))
    except ValueError as e:
        skipped.append(f"{SOTAI_TABLE}: check failed, not written ({e})")
        return written, skipped
    ctx.tables.write_table(SOTAI_TABLE, rows)
    written.append(SOTAI_TABLE)
    return written, skipped


# ---- moj_hakusho: 法務省 犯罪白書 資料 1-1・1-2（1995 年以前の全国系列）----------------------

MOJ_TOTALS_TABLE = "staged/moj/hakusho_totals"
MOJ_OFFENSES_TABLE = "staged/moj/hakusho_offenses"
_MOJ_TABLES = {"totals": MOJ_TOTALS_TABLE, "offenses": MOJ_OFFENSES_TABLE}
_XLSX_MAGIC = npa.MAGIC["xlsx"]


def _fetch_moj(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(moj.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for key in moj.tables():
        url, name = moj.url(key), moj.raw_name(key)
        if ctx.raw.get(theme=THEME, source=moj.SOURCE, name=name) is not None:
            # One edition of a published white paper: one download, not one per run.
            kept.append(name)
            continue
        try:
            payload = ctx.fetcher.fetch(url)
        except FetchError as e:
            skipped.append(f"{name}: {e}")
            continue
        if not payload.startswith(_XLSX_MAGIC):
            skipped.append(f"{name}: non-xlsx payload")
            continue
        rec = ctx.raw.put(
            theme=THEME, source=moj.SOURCE, name=name, url=url, license=moj.LICENSE, payload=payload
        )
        written.append(rec.relative_path)
    if kept:
        notes.append(f"moj: {len(kept)} already in raw, not fetched again: {', '.join(kept)}")
    return written, skipped, notes


def _stage_moj(ctx: Context, written: list[str], skipped: list[str]) -> tuple[list[str], list[str]]:
    if not ctx.wants(moj.SOURCE):
        return written, skipped
    for key in moj.tables():
        name = moj.raw_name(key)
        payload = ctx.raw.get(theme=THEME, source=moj.SOURCE, name=name)
        if payload is None:
            skipped.append(f"{name}: raw missing (run fetch)")
            continue
        try:
            sheets = npa.workbook_sheets(payload, "xlsx")
            rows = moj.parse_totals(sheets) if key == "totals" else moj.parse_offenses(sheets)
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            continue
        ctx.tables.write_table(_MOJ_TABLES[key], rows)
        written.append(_MOJ_TABLES[key])
    return written, skipped


def _mart_moj(
    ctx: Context, rows: list[dict[str, object]], skipped: list[str], notes: list[str]
) -> tuple[list[dict[str, object]], list[str], list[str]]:
    if not ctx.wants(moj.SOURCE):
        return rows, skipped, notes
    tables = set(ctx.tables.list_tables())
    missing = [t for t in _MOJ_TABLES.values() if t not in tables]
    if missing:
        # The two tables are checked against each other, so neither is used alone.
        skipped += [f"{t}: staged missing (run stage)" for t in missing]
        return rows, skipped, notes
    try:
        new_rows, new_notes = moj.build_panel_rows(
            ctx.tables.read_table(MOJ_TOTALS_TABLE), ctx.tables.read_table(MOJ_OFFENSES_TABLE)
        )
    except ValueError as e:
        skipped.append(f"{moj.SOURCE}: check failed, no rows added ({e})")
        return rows, skipped, notes
    return rows + new_rows, skipped, notes + new_notes


# ---- estat_jinsui: e-Stat 人口推計（総人口・日本人人口、各年 10 月 1 日現在）-----------------

JINSUI_TABLE = "staged/estat/jinsui_national"
# 年齢（各歳）× 男女別の総人口、2016–2025 年。staged だけ（mart は読まない）。
JINSUI_AGE_TABLE = "staged/estat/jinsui_age"
# 都道府県別の総人口、2012–2025 年（H5 のパネルの分母）。staged だけ（mart は読まない）。
JINSUI_PREF_TABLE = "staged/estat/jinsui_pref"


def _jinsui_keys() -> tuple[str, ...]:
    """Every file of the source once (t1_2025 and t5_2020_2024 each serve two tables)."""
    return tuple(dict.fromkeys((*jinsui.tables(), *jinsui.age_tables(), *jinsui.pref_tables())))


def _fetch_jinsui(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(jinsui.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for key in _jinsui_keys():
        url, name = jinsui.url(key), jinsui.raw_name(key)
        if ctx.raw.get(theme=THEME, source=jinsui.SOURCE, name=name) is not None:
            # Each file is a fixed table (statInfId): one download, not one per run.
            kept.append(name)
            continue
        try:
            payload = ctx.fetcher.fetch(url)
        except FetchError as e:
            skipped.append(f"{name}: {e}")
            continue
        if not payload.startswith(_XLSX_MAGIC):
            skipped.append(f"{name}: non-xlsx payload")
            continue
        rec = ctx.raw.put(
            theme=THEME,
            source=jinsui.SOURCE,
            name=name,
            url=url,
            license=jinsui.LICENSE,
            payload=payload,
        )
        written.append(rec.relative_path)
    if kept:
        notes.append(f"jinsui: {len(kept)} already in raw, not fetched again: {', '.join(kept)}")
    return written, skipped, notes


def _stage_jinsui(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(jinsui.SOURCE):
        return written, skipped
    rows: list[dict[str, object]] = []
    complete = True
    for key in jinsui.tables():
        name = jinsui.raw_name(key)
        payload = ctx.raw.get(theme=THEME, source=jinsui.SOURCE, name=name)
        if payload is None:
            skipped.append(f"{name}: raw missing (run fetch)")
            complete = False
            continue
        try:
            rows += jinsui.parse(key, npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            complete = False
    # A population table with some years missing is not a usable denominator: all or nothing.
    if complete:
        ctx.tables.write_table(JINSUI_TABLE, rows)
        written.append(JINSUI_TABLE)
    national = rows if complete else []
    written, skipped = _stage_jinsui_age(ctx, national, written, skipped)
    return _stage_jinsui_pref(ctx, national, written, skipped)


def _stage_jinsui_age(
    ctx: Context, national: list[dict[str, object]], written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    """年齢別の総人口。全年が読め、総数が総人口の系列（*national*）と一致したときだけ書く。"""
    rows: list[dict[str, object]] = []
    totals: dict[tuple[int, str], int] = {}
    complete = True
    for key in jinsui.age_tables():
        name = jinsui.raw_name(key)
        payload = ctx.raw.get(theme=THEME, source=jinsui.SOURCE, name=name)
        if payload is None:
            if f"{name}: raw missing (run fetch)" not in skipped:  # shared with the national table
                skipped.append(f"{name}: raw missing (run fetch)")
            complete = False
            continue
        try:
            new_rows, new_totals = jinsui.parse_age(key, npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            complete = False
            continue
        rows += new_rows
        totals |= new_totals
    if not complete:
        return written, skipped
    try:
        jinsui.check_age_totals(totals, national)
    except ValueError as e:
        skipped.append(f"{JINSUI_AGE_TABLE}: check failed, not written ({e})")
        return written, skipped
    ctx.tables.write_table(JINSUI_AGE_TABLE, rows)
    written.append(JINSUI_AGE_TABLE)
    return written, skipped


def _stage_jinsui_pref(
    ctx: Context, national: list[dict[str, object]], written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    """都道府県別の総人口。全ファイルが読め、重複年がファイル間で一致し、全国の行が総人口の系列
    （*national*）と一致したときだけ書く。"""
    rows: list[dict[str, object]] = []
    totals: dict[tuple[str, int], int] = {}
    complete = True
    for key in jinsui.pref_tables():
        name = jinsui.raw_name(key)
        payload = ctx.raw.get(theme=THEME, source=jinsui.SOURCE, name=name)
        if payload is None:
            if f"{name}: raw missing (run fetch)" not in skipped:  # shared with the national table
                skipped.append(f"{name}: raw missing (run fetch)")
            complete = False
            continue
        try:
            new_rows, new_totals = jinsui.parse_pref(key, npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            complete = False
            continue
        rows += new_rows
        totals |= new_totals
    if not complete:
        return written, skipped
    try:
        merged = jinsui.merge_pref(rows)
        jinsui.check_pref_national(totals, national)
    except ValueError as e:
        skipped.append(f"{JINSUI_PREF_TABLE}: check failed, not written ({e})")
        return written, skipped
    ctx.tables.write_table(JINSUI_PREF_TABLE, merged)
    written.append(JINSUI_PREF_TABLE)
    return written, skipped


def _mart_jinsui(
    ctx: Context, rows: list[dict[str, object]], skipped: list[str], notes: list[str]
) -> tuple[list[dict[str, object]], list[str], list[str]]:
    if not ctx.wants(jinsui.SOURCE):
        return rows, skipped, notes
    if JINSUI_TABLE not in ctx.tables.list_tables():
        skipped.append(f"{JINSUI_TABLE}: staged missing (run stage)")
        return rows, skipped, notes
    try:
        new_rows, new_notes = jinsui.build_panel_rows(ctx.tables.read_table(JINSUI_TABLE))
    except ValueError as e:
        skipped.append(f"{jinsui.SOURCE}: check failed, no rows added ({e})")
        return rows, skipped, notes
    return rows + new_rows, skipped, notes + new_notes


# ---- estat_zairyu: e-Stat 在留外国人統計 第 1 表（各年末の在留外国人数）-----------------------

ZAIRYU_TABLE = "staged/estat/zairyu_national"
# 年齢 × 男女別の在留外国人（総数の行）、2016–2025 年末。staged だけ（mart は読まない）。
ZAIRYU_AGE_TABLE = "staged/estat/zairyu_age"
# 都道府県別の在留外国人数、2012–2025 年末（H5 のパネル）。staged だけ（mart は読まない）。
ZAIRYU_PREF_TABLE = "staged/estat/zairyu_pref"
# 在留資格 × 性別 × 年齢（各歳）の全国計、2016–2025 年末（R3b）。staged だけ（mart は読まない）。
ZAIRYU_STATUS_AGE_TABLE = "staged/estat/zairyu_status_age"


def _fetch_zairyu(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(zairyu.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    files = [(zairyu.url(y), zairyu.raw_name(y)) for y in zairyu.years()]
    files += [(zairyu.age_url(y), zairyu.age_raw_name(y)) for y in zairyu.age_years()]
    files += [(zairyu.pref_url(y), zairyu.pref_raw_name(y)) for y in zairyu.pref_years()]
    # テーブルデータ（資格 × 年齢）。都道府県別と同じファイルの年は上の 1 件で足りる。
    files += [(zairyu.status_url(y), zairyu.status_raw_name(y)) for y in zairyu.status_years()]
    for url, name in dict.fromkeys(files):
        if ctx.raw.get(theme=THEME, source=zairyu.SOURCE, name=name) is not None:
            # A year-end table is published once: one download, not one per run.
            kept.append(name)
            continue
        try:
            payload = ctx.fetcher.fetch(url)
        except FetchError as e:
            skipped.append(f"{name}: {e}")
            continue
        if not payload.startswith(_XLSX_MAGIC):
            skipped.append(f"{name}: non-xlsx payload")
            continue
        rec = ctx.raw.put(
            theme=THEME,
            source=zairyu.SOURCE,
            name=name,
            url=url,
            license=zairyu.LICENSE,
            payload=payload,
        )
        written.append(rec.relative_path)
    if kept:
        notes.append(f"zairyu: {len(kept)} already in raw, not fetched again")
    return written, skipped, notes


def _stage_zairyu(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(zairyu.SOURCE):
        return written, skipped
    rows: list[dict[str, object]] = []
    for year in zairyu.years():
        name = zairyu.raw_name(year)
        payload = ctx.raw.get(theme=THEME, source=zairyu.SOURCE, name=name)
        if payload is None:
            skipped.append(f"{name}: raw missing (run fetch)")
            continue
        try:
            rows.append(zairyu.parse(year, npa.workbook_sheets(payload, "xlsx")))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
    if rows:
        ctx.tables.write_table(ZAIRYU_TABLE, rows)
        written.append(ZAIRYU_TABLE)
    # 年齢別: 年ごとに、その年末の第 1 表の総数と一致した年だけを書く。
    national = {int(str(r["year"])): r for r in rows}
    age_rows: list[dict[str, object]] = []
    for year in zairyu.age_years():
        name = zairyu.age_raw_name(year)
        payload = ctx.raw.get(theme=THEME, source=zairyu.SOURCE, name=name)
        if payload is None:
            skipped.append(f"{name}: raw missing (run fetch)")
            continue
        try:
            new_rows = zairyu.parse_age(year, npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            continue
        try:
            if year not in national:
                msg = f"no 第 1 表 total for {year} to compare with"
                raise ValueError(msg)
            zairyu.check_age_total(new_rows, national[year])
        except ValueError as e:
            skipped.append(f"{name}: check failed, year not written ({e})")
            continue
        age_rows += new_rows
    if age_rows:
        ctx.tables.write_table(ZAIRYU_AGE_TABLE, age_rows)
        written.append(ZAIRYU_AGE_TABLE)
    # テーブルデータ（12〜21 MB）は都道府県別と資格 × 年齢の両方が使う。読むのは 1 回。
    table_data: dict[int, zairyu.TableData] = {}
    written, skipped = _stage_zairyu_pref(ctx, national, table_data, written, skipped)
    return _stage_zairyu_status(ctx, national, age_rows, table_data, written, skipped)


def _stage_zairyu_status(
    ctx: Context,
    national: dict[int, dict[str, object]],
    age_rows: list[dict[str, object]],
    table_data: dict[int, zairyu.TableData],
    written: list[str],
    skipped: list[str],
) -> tuple[list[str], list[str]]:
    """在留資格 × 性別 × 年齢: 年ごとに、和が第 1 表の総数と一致し、性別 × 年齢の集計が年齢 ×
    男女別の表（*age_rows* = 書かれた zairyu_age の行）と一致した年だけ書く。"""
    rows: list[dict[str, object]] = []
    label = ZAIRYU_STATUS_AGE_TABLE.rsplit("/", 1)[-1]
    for year in zairyu.status_years():
        name = zairyu.status_raw_name(year)
        try:
            if year not in table_data:
                payload = ctx.raw.get(theme=THEME, source=zairyu.SOURCE, name=name)
                if payload is None:
                    if f"{name}: raw missing (run fetch)" not in skipped:  # shared with pref
                        skipped.append(f"{name}: raw missing (run fetch)")
                    continue
                table_data[year] = zairyu.read_table_data(year, payload)
            new_rows = zairyu.status_age_rows(table_data.pop(year))
        except ValueError as e:
            skipped.append(f"{name}: {label}: layout not recognised ({e})")
            continue
        try:
            age = [r for r in age_rows if r["year"] == year]
            if year not in national or not age:
                missing = "第 1 表 total" if year not in national else "年齢 × 男女別 table"
                msg = f"no {missing} for {year} to compare with"
                raise ValueError(msg)
            zairyu.check_status_age_total(new_rows, national[year])
            zairyu.check_status_age_against_age(new_rows, age)
        except ValueError as e:
            skipped.append(f"{name}: {label}: check failed, year not written ({e})")
            continue
        rows += new_rows
    if rows:
        ctx.tables.write_table(ZAIRYU_STATUS_AGE_TABLE, rows)
        written.append(ZAIRYU_STATUS_AGE_TABLE)
    return written, skipped


def _stage_zairyu_pref(
    ctx: Context,
    national: dict[int, dict[str, object]],
    table_data: dict[int, zairyu.TableData],
    written: list[str],
    skipped: list[str],
) -> tuple[list[str], list[str]]:
    """都道府県別: 年ごとに、都道府県 ＋ 未定・不詳の和が第 1 表の総数と一致した年だけ書く。
    読んだテーブルデータは *table_data* に残す（資格 × 年齢の集計が同じ読みを使う）。"""
    rows: list[dict[str, object]] = []
    for year in zairyu.pref_years():
        name = zairyu.pref_raw_name(year)
        payload = ctx.raw.get(theme=THEME, source=zairyu.SOURCE, name=name)
        if payload is None:
            skipped.append(f"{name}: raw missing (run fetch)")
            continue
        try:
            if zairyu.PREF_FILES[year].layout == "table_data":
                # 約 20 MB・47 万行: 全シートをメモリに載せず、データのシートを流し読みする。
                table_data[year] = zairyu.read_table_data(year, payload)
                new_rows = zairyu.pref_rows_from_table_data(table_data[year])
            else:
                new_rows = zairyu.parse_pref(year, npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            continue
        try:
            if year not in national:
                msg = f"no 第 1 表 total for {year} to compare with"
                raise ValueError(msg)
            zairyu.check_pref_total(new_rows, national[year])
        except ValueError as e:
            skipped.append(f"{name}: check failed, year not written ({e})")
            continue
        rows += new_rows
    if rows:
        ctx.tables.write_table(ZAIRYU_PREF_TABLE, rows)
        written.append(ZAIRYU_PREF_TABLE)
    return written, skipped


def _mart_zairyu(
    ctx: Context, rows: list[dict[str, object]], skipped: list[str], notes: list[str]
) -> tuple[list[dict[str, object]], list[str], list[str]]:
    if not ctx.wants(zairyu.SOURCE):
        return rows, skipped, notes
    if ZAIRYU_TABLE not in ctx.tables.list_tables():
        skipped.append(f"{ZAIRYU_TABLE}: staged missing (run stage)")
        return rows, skipped, notes
    try:
        new_rows, new_notes = zairyu.build_panel_rows(ctx.tables.read_table(ZAIRYU_TABLE))
    except ValueError as e:
        skipped.append(f"{zairyu.SOURCE}: check failed, no rows added ({e})")
        return rows, skipped, notes
    return rows + new_rows, skipped, notes + new_notes


# ---- npa_hakusho_h30 / survey_chian_manual: 治安の認識（H6）-------------------------------------

# staged だけ（調査の系列・選択肢の次元は panel に無いので mart は読まない）。
HAKUSHO_CHIAN_TABLE = "staged/npa/hakusho_h30_chian"
PERCEPTION_TABLE = "staged/survey/chian_perception"
REASONS_TABLE = "staged/survey/chian_reasons"


def _fetch_survey(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """警察白書 平成 30 年版 図表特-34 だけを取りに行く（手入力表は fetch しない）。"""
    if not ctx.wants(survey.SOURCE):
        return written, skipped, notes
    name = survey.RAW_NAME
    if ctx.raw.get(theme=THEME, source=survey.SOURCE, name=name) is not None:
        # One figure of a published white paper: one download, not one per run.
        notes.append(f"hakusho_h30: {name} already in raw, not fetched again")
        return written, skipped, notes
    try:
        payload = ctx.fetcher.fetch(survey.URL)
    except FetchError as e:
        skipped.append(f"{name}: {e}")
        return written, skipped, notes
    if not payload.startswith(_XLSX_MAGIC):
        skipped.append(f"{name}: non-xlsx payload")
        return written, skipped, notes
    rec = ctx.raw.put(
        theme=THEME,
        source=survey.SOURCE,
        name=name,
        url=survey.URL,
        license=survey.LICENSE,
        payload=payload,
    )
    written.append(rec.relative_path)
    return written, skipped, notes


def _stage_survey(
    ctx: Context, manual: survey.ManualTables | None, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    """警察白書の表と、手入力の 2 表。認識の表（手入力）は、内閣府の面接調査 4 回の選択肢別の値が
    警察白書の raw と完全一致したときだけ書く（照合なしの手入力値を staged に入れない）。"""
    wants_table, wants_manual = ctx.wants(survey.SOURCE), ctx.wants(survey.MANUAL_SOURCE)
    if not (wants_table or wants_manual):
        return written, skipped
    name = survey.RAW_NAME
    hakusho: list[dict[str, object]] | None = None
    unchecked = ""
    payload = ctx.raw.get(theme=THEME, source=survey.SOURCE, name=name)
    if payload is None:
        skipped.append(f"{name}: raw missing (run fetch)")
        unchecked = f"{name} missing: run fetch"
    else:
        try:
            hakusho = survey.parse_hakusho(npa.workbook_sheets(payload, "xlsx"))
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            unchecked = f"{name} not readable"
    if hakusho is not None and wants_table:
        ctx.tables.write_table(HAKUSHO_CHIAN_TABLE, hakusho)
        written.append(HAKUSHO_CHIAN_TABLE)
    if not wants_manual:
        return written, skipped
    if manual is None:
        skipped.append(f"{survey.MANUAL_SOURCE}: manual tables not supplied (wiring passes them)")
        return written, skipped
    try:
        perception = survey.parse_perception(manual.perception)
        if hakusho is None:
            skipped.append(f"{PERCEPTION_TABLE}: cannot be checked, not written ({unchecked})")
        else:
            try:
                survey.check_against_hakusho(perception, hakusho)
            except ValueError as e:
                skipped.append(f"{PERCEPTION_TABLE}: check failed, not written ({e})")
            else:
                ctx.tables.write_table(PERCEPTION_TABLE, perception)
                written.append(PERCEPTION_TABLE)
    except ValueError as e:
        skipped.append(f"{PERCEPTION_TABLE}: manual table invalid, not written ({e})")
    # 理由の表（H6b）は機械可読な照合先が無い: 検証（列・一意・範囲・出典 URL）だけで書く。
    # 転記の確認は CSV の verified 列（ブラウザで一次ページを確認した記録）に依る。
    try:
        reasons = survey.parse_reasons(manual.reasons)
    except ValueError as e:
        skipped.append(f"{REASONS_TABLE}: manual table invalid, not written ({e})")
        return written, skipped
    ctx.tables.write_table(REASONS_TABLE, reasons)
    written.append(REASONS_TABLE)
    return written, skipped


# ---- estat_nyukan: e-Stat 出入国管理統計 出国外国人の滞在期間（短期滞在者、2012–2021 年）------

# staged だけ（追加の分析 R2b の入力。滞在期間の階級の次元は panel に無いので mart は読まない）。
NYUKAN_TABLE = "staged/estat/nyukan_short_stay"


def _nyukan_raw(ctx: Context, year: int) -> tuple[str, bytes] | None:
    """The year's raw under whichever format it was stored (xls / xlsx)."""
    for name in nyukan.raw_names(year):
        payload = ctx.raw.get(theme=THEME, source=nyukan.SOURCE, name=name)
        if payload is not None:
            return name, payload
    return None


def _fetch_nyukan(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(nyukan.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for year in nyukan.years():
        stem, url = nyukan.raw_stem(year), nyukan.url(year)
        if (found := _nyukan_raw(ctx, year)) is not None:
            # A yearbook table is published once: one download, not one per run.
            kept.append(found[0])
            continue
        try:
            payload = ctx.fetcher.fetch(url)
        except FetchError as e:
            skipped.append(f"{stem}: {e}")
            continue
        ext = nyukan.ext_of(payload)
        if ext is None:
            # An error page served with HTTP 200 must not enter raw / the manifest.
            skipped.append(f"{stem}: non-Excel payload")
            continue
        rec = ctx.raw.put(
            theme=THEME,
            source=nyukan.SOURCE,
            name=nyukan.raw_name(year, ext),
            url=url,
            license=nyukan.LICENSE,
            payload=payload,
        )
        written.append(rec.relative_path)
    if kept:
        notes.append(f"nyukan: {len(kept)} already in raw, not fetched again")
    return written, skipped, notes


def _stage_nyukan(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    """検算（見出し・階級の和 = 総数・シート名の年）を通った年だけ書く。"""
    if not ctx.wants(nyukan.SOURCE):
        return written, skipped
    rows: list[dict[str, object]] = []
    for year in nyukan.years():
        found = _nyukan_raw(ctx, year)
        if found is None:
            skipped.append(f"{nyukan.raw_stem(year)}: raw missing (run fetch)")
            continue
        name, payload = found
        try:
            sheets = npa.workbook_sheets(payload, name.rsplit(".", 1)[1])
            rows.extend(nyukan.parse(year, sheets, name))
        except ValueError as e:
            skipped.append(f"{name}: check failed, not written ({e})")
    if rows:
        ctx.tables.write_table(NYUKAN_TABLE, rows)
        written.append(NYUKAN_TABLE)
    return written, skipped


# ---- npa_hakusho_r08: 警察白書 令和 8 年版 図表 4-10（永住者の検挙状況の推移）------------------

# staged だけ（R3b の点検「永住者のみの版」の分子。mart は読まない）。
EIJUSHA_TABLE = "staged/npa/hakusho_r08_eijusha"


def _fetch_eijusha(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(eijusha.SOURCE):
        return written, skipped, notes
    name = eijusha.RAW_NAME
    if ctx.raw.get(theme=THEME, source=eijusha.SOURCE, name=name) is not None:
        # One figure of a published white paper: one download, not one per run.
        notes.append(f"hakusho_r08: {name} already in raw, not fetched again")
        return written, skipped, notes
    try:
        payload = ctx.fetcher.fetch(eijusha.URL)
    except FetchError as e:
        skipped.append(f"{name}: {e}")
        return written, skipped, notes
    if not payload.startswith(_XLSX_MAGIC):
        # An error page served with HTTP 200 must not enter raw / the manifest.
        skipped.append(f"{name}: non-xlsx payload")
        return written, skipped, notes
    rec = ctx.raw.put(
        theme=THEME,
        source=eijusha.SOURCE,
        name=name,
        url=eijusha.URL,
        license=eijusha.LICENSE,
        payload=payload,
    )
    written.append(rec.relative_path)
    return written, skipped, notes


def _stage_eijusha(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(eijusha.SOURCE):
        return written, skipped
    name = eijusha.RAW_NAME
    payload = ctx.raw.get(theme=THEME, source=eijusha.SOURCE, name=name)
    if payload is None:
        skipped.append(f"{name}: raw missing (run fetch)")
        return written, skipped
    try:
        rows = eijusha.parse(npa.workbook_sheets(payload, "xlsx"))
    except ValueError as e:
        skipped.append(f"{name}: layout not recognised ({e})")
        return written, skipped
    # 別の公表物（犯罪統計書の年次別 外国人）の「その他の外国人」を上回らないときだけ書く。
    if FOREIGN_TABLE not in ctx.tables.list_tables():
        skipped.append(
            f"{EIJUSHA_TABLE}: cannot be checked, not written "
            f"({FOREIGN_TABLE} missing: run stage for {npa.SOURCE} first)"
        )
        return written, skipped
    try:
        eijusha.check_against_foreign(rows, ctx.tables.read_table(FOREIGN_TABLE))
    except ValueError as e:
        skipped.append(f"{EIJUSHA_TABLE}: check failed, not written ({e})")
        return written, skipped
    ctx.tables.write_table(EIJUSHA_TABLE, rows)
    written.append(EIJUSHA_TABLE)
    return written, skipped


# ---- npa_hanzai_tokei 表 52: 年次別 財物被害額及び被害回復額（R6b の被害額）---------------------

# staged だけ（mart は読まない）。3 年版をつなぎ、年版ごとの行をそのまま持つ（重複年を選ばない）。
HIGAI_TABLE = "staged/npa/hanzai_tokei_property_damage"


def _fetch_one_xlsx(
    ctx: Context, source: str, name: str, url: str, license: str
) -> tuple[str | None, str | None]:
    """One published xlsx into raw unless it is already there → (written path, skip reason)."""
    try:
        payload = ctx.fetcher.fetch(url)
    except FetchError as e:
        return None, f"{name}: {e}"
    if not payload.startswith(_XLSX_MAGIC):
        # An error page served with HTTP 200 must not enter raw / the manifest.
        return None, f"{name}: non-xlsx payload"
    rec = ctx.raw.put(
        theme=THEME, source=source, name=name, url=url, license=license, payload=payload
    )
    return rec.relative_path, None


def _fetch_higai(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(higai.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for edition in higai.EDITIONS:
        name = higai.raw_name(edition)
        if ctx.raw.get(theme=THEME, source=higai.SOURCE, name=name) is not None:
            kept.append(name)
            continue
        path, reason = _fetch_one_xlsx(ctx, higai.SOURCE, name, higai.url(edition), higai.LICENSE)
        written += [path] if path else []
        skipped += [reason] if reason else []
    if kept:
        notes.append(f"npa 表 52: {len(kept)} already in raw, not fetched again: {', '.join(kept)}")
    return written, skipped, notes


def _stage_higai(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(higai.SOURCE):
        return written, skipped
    payloads = {
        e: ctx.raw.get(theme=THEME, source=higai.SOURCE, name=higai.raw_name(e))
        for e in higai.EDITIONS
    }
    missing = [e for e, p in payloads.items() if p is None]
    skipped += [f"{higai.raw_name(e)}: raw missing (run fetch)" for e in missing]
    if missing:
        return written, skipped  # 3 年版が揃わなければ書かない（重複年の照合ができない）
    if OFFENSES_TABLE not in ctx.tables.list_tables():
        skipped.append(
            f"{HIGAI_TABLE}: cannot be checked, not written "
            f"({OFFENSES_TABLE} missing: run stage for {npa.SOURCE} first)"
        )
        return written, skipped
    offenses = ctx.tables.read_table(OFFENSES_TABLE)
    rows: list[dict[str, object]] = []
    for edition, payload in payloads.items():
        name = higai.raw_name(edition)
        try:
            sheets = npa.workbook_sheets(payload or b"", "xlsx")
            parsed = higai.parse(sheets, edition)
            per_case = higai.per_case(sheets, edition)
        except ValueError as e:
            skipped.append(f"{name}: layout not recognised ({e})")
            return written, skipped
        # 被害額 ÷ 1 件当たり = 同じ年版の表 3 の認知件数（表 52 の罪種の範囲の確認）
        try:
            higai.check_against_offenses(parsed, per_case, offenses)
        except ValueError as e:
            skipped.append(f"{HIGAI_TABLE}: check failed, not written ({e})")
            return written, skipped
        rows += parsed
    try:
        higai.check_overlap(rows)
    except ValueError as e:
        skipped.append(f"{HIGAI_TABLE}: check failed, not written ({e})")
        return written, skipped
    ctx.tables.write_table(HIGAI_TABLE, rows)
    written.append(HIGAI_TABLE)
    return written, skipped


# ---- npa_tokushu_sagi: 警察庁 特殊詐欺の認知・検挙状況等（統計データ xlsx、R6b）-----------------

# staged だけ（mart は読まない）。TOKUSHU = 令和 7 年までの整理（SNS 型を含まない）の総数と
# 10 手口、SNS = 令和 8 年上半期の資料に載る SNS 型投資詐欺・SNS 型ロマンス詐欺（2023–2025 年の
# 確定値）。
TOKUSHU_TABLE = "staged/npa/tokushu_sagi"
SNS_TABLE = "staged/npa/sns_sagi"


def _fetch_tokushu(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(tokushu.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for e in tokushu.EDITIONS.values():
        if ctx.raw.get(theme=THEME, source=tokushu.SOURCE, name=e.raw_name) is not None:
            # A published release: one download each, not one per run.
            kept.append(e.raw_name)
            continue
        path, reason = _fetch_one_xlsx(ctx, tokushu.SOURCE, e.raw_name, e.url, tokushu.LICENSE)
        written += [path] if path else []
        skipped += [reason] if reason else []
    if kept:
        notes.append(f"tokushu: {len(kept)} already in raw, not fetched again: {', '.join(kept)}")
    return written, skipped, notes


def _stage_tokushu(
    ctx: Context, written: list[str], skipped: list[str]
) -> tuple[list[str], list[str]]:
    if not ctx.wants(tokushu.SOURCE):
        return written, skipped
    parsed: dict[str, list[dict[str, object]]] = {}
    for e in tokushu.EDITIONS.values():
        payload = ctx.raw.get(theme=THEME, source=tokushu.SOURCE, name=e.raw_name)
        if payload is None:
            skipped.append(f"{e.raw_name}: raw missing (run fetch)")
            continue
        try:
            parsed[e.code] = tokushu.parse(npa.workbook_sheets(payload, "xlsx"), e.code)
        except ValueError as err:
            skipped.append(f"{e.raw_name}: layout not recognised ({err})")
    main, previous = parsed.get(tokushu.MAIN), parsed.get(tokushu.PREVIOUS)
    if main is None or previous is None:
        return written, skipped  # 前の年版と照合できなければ書かない
    try:
        tokushu.check_overlap(main, previous)
    except ValueError as err:
        skipped.append(f"{TOKUSHU_TABLE}: check failed, not written ({err})")
        return written, skipped
    ctx.tables.write_table(TOKUSHU_TABLE, main)
    written.append(TOKUSHU_TABLE)
    r08 = parsed.get(tokushu.NEXT_SCHEME)
    if r08 is None:
        return written, skipped
    # r08 の総数 − SNS 型 = r07 の総数、2024 年までの手口別が一致、のときだけ SNS 型を書く。
    try:
        tokushu.check_schemes(main, r08)
    except ValueError as err:
        skipped.append(f"{SNS_TABLE}: check failed, not written ({err})")
        return written, skipped
    ctx.tables.write_table(SNS_TABLE, tokushu.sns_rows(r08))
    written.append(SNS_TABLE)
    return written, skipped
