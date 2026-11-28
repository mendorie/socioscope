"""fetch -> stage -> mart for crime-japan. All I/O goes through ports.

No data source is wired yet (design/themes/crime-japan.md lists the candidates; every one is
still "候補" in design/data-sources.md until `/new-source` checks its licence and tables). Each
source gets its own pure-transform module plus a ``# ---- <source>`` block here; sources stay
independent so a missing raw is reported in ``skipped`` and the others still run.
"""

from socioscope_core.core.pipeline import Context, Stage, StageResult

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


_NO_SOURCE = f"{THEME}: no data source adopted yet (see design/themes/crime-japan.md)"


def fetch(ctx: Context) -> StageResult:
    return StageResult(stage=Stage.FETCH, notes=(_NO_SOURCE,))


def stage(ctx: Context) -> StageResult:
    return StageResult(stage=Stage.STAGE, notes=(_NO_SOURCE,))


def mart(ctx: Context) -> StageResult:
    # An empty Parquet has no columns and DuckDB cannot read it, so nothing is written until a
    # source produces rows.
    return StageResult(stage=Stage.MART, notes=(_NO_SOURCE,))
