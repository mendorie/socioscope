"""fetch -> stage -> mart for crime-japan. All I/O goes through ports.

Each source gets its own pure-transform module (``npa.py`` …) plus a ``# ---- <source>`` block
here; sources stay independent so a missing raw is reported in ``skipped`` and the others still
run. Sources are adopted one by one after `/new-source` checks licence and tables
(design/data-sources.md); the remaining candidates are listed in design/themes/crime-japan.md.
"""

from socioscope_core.core.pipeline import Context, Stage, StageResult
from socioscope_core.ports.fetcher import FetchError
from theme_crime_japan import jinsui, moj, npa, zairyu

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
    written, skipped, notes = _fetch_moj(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_jinsui(ctx, written, skipped, notes)
    written, skipped, notes = _fetch_zairyu(ctx, written, skipped, notes)
    return StageResult(
        stage=Stage.FETCH, written=tuple(written), skipped=tuple(skipped), notes=tuple(notes)
    )


def stage(ctx: Context) -> StageResult:
    written: list[str] = []
    skipped: list[str] = []
    written, skipped = _stage_npa(ctx, written, skipped)
    written, skipped = _stage_moj(ctx, written, skipped)
    written, skipped = _stage_jinsui(ctx, written, skipped)
    written, skipped = _stage_zairyu(ctx, written, skipped)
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


# ---- npa_hanzai_tokei: 警察庁 犯罪統計書（表 3、年次別 外国人）------------------------------

OFFENSES_TABLE = "staged/npa/hanzai_tokei_offenses"
FOREIGN_TABLE = "staged/npa/hanzai_tokei_foreign"
_NPA_TABLES = {"offenses": OFFENSES_TABLE, "foreign": FOREIGN_TABLE}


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
    staged: dict[str, list[dict[str, object]]] = {key: [] for key in _NPA_TABLES}
    for edition in sorted(npa.EDITIONS, key=lambda e: npa.EDITIONS[e].year, reverse=True):
        for key in npa.keys(edition):
            name = npa.raw_name(edition, key)
            payload = ctx.raw.get(theme=THEME, source=npa.SOURCE, name=name)
            if payload is None:
                skipped.append(f"{name}: raw missing (run fetch)")
                continue
            try:
                sheets = npa.workbook_sheets(payload, npa.EDITIONS[edition].ext)
                parse = npa.parse_offenses if key == "offenses" else npa.parse_foreign
                staged[key] += parse(sheets, edition)
            except ValueError as e:
                skipped.append(f"{name}: layout not recognised ({e})")
    for key in _NPA_TABLES:
        if staged[key]:
            ctx.tables.write_table(_NPA_TABLES[key], staged[key])
            written.append(_NPA_TABLES[key])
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


def _fetch_jinsui(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(jinsui.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for key in jinsui.tables():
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


def _fetch_zairyu(
    ctx: Context, written: list[str], skipped: list[str], notes: list[str]
) -> tuple[list[str], list[str], list[str]]:
    if not ctx.wants(zairyu.SOURCE):
        return written, skipped, notes
    kept: list[str] = []
    for year in zairyu.years():
        url, name = zairyu.url(year), zairyu.raw_name(year)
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
