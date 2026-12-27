from pathlib import Path

from socioscope_core.config import Settings
from socioscope_core.core.pipeline import Context, Pipeline, Stage, StageResult
from theme_gengoka_trend import pipeline, trends

PIPELINE = Pipeline(slug="gengoka-trend", title="「言語化」という言葉はいつ、どこから広がったか")


def inbox_files(directory: Path) -> dict[str, bytes]:
    """The CSVs the author saved by hand (file name -> content). Reading files is I/O, so it
    happens here in the wiring and not in pipeline.py / trends.py. Nothing is downloaded."""
    if not directory.is_dir():
        return {}
    return {p.name: p.read_bytes() for p in sorted(directory.glob("*.csv")) if p.is_file()}


def _fetch(ctx: Context) -> StageResult:
    manual: dict[str, bytes] = {}
    if ctx.wants(trends.SOURCE):
        # Same data directory as the CLI's stores (SOCIOSCOPE_DATA_DIR, default ./data).
        manual = inbox_files(Settings().data_dir / pipeline.TRENDS_INBOX)
    return pipeline.fetch(ctx, manual)


PIPELINE.register(Stage.FETCH)(_fetch)
PIPELINE.register(Stage.STAGE)(pipeline.stage)
PIPELINE.register(Stage.MART)(pipeline.mart)
