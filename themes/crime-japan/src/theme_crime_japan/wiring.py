from importlib import resources

from socioscope_core.core.pipeline import Context, Pipeline, Stage, StageResult
from theme_crime_japan import pipeline, survey

PIPELINE = Pipeline(
    slug="crime-japan",
    title="日本の治安は悪化しているか（犯罪件数の推移・外国人人口と外国人犯罪・市民の認識）",
)


def manual_tables() -> survey.ManualTables:
    """The hand-entered survey tables shipped in the package (git-managed, not raw). Reading
    package files is I/O, so it happens here in the wiring and not in pipeline.py / survey.py."""
    package = resources.files("theme_crime_japan")
    return survey.ManualTables(
        perception=package.joinpath(survey.PERCEPTION_CSV).read_text(encoding="utf-8"),
        reasons=package.joinpath(survey.REASONS_CSV).read_text(encoding="utf-8"),
    )


def _stage(ctx: Context) -> StageResult:
    return pipeline.stage(ctx, manual_tables())


PIPELINE.register(Stage.FETCH)(pipeline.fetch)
PIPELINE.register(Stage.STAGE)(_stage)
PIPELINE.register(Stage.MART)(pipeline.mart)
