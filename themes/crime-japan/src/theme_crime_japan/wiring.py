from socioscope_core.core.pipeline import Pipeline, Stage
from theme_crime_japan import pipeline

PIPELINE = Pipeline(
    slug="crime-japan",
    title="日本の治安は悪化しているか（犯罪件数の推移・外国人人口と外国人犯罪・市民の認識）",
)
PIPELINE.register(Stage.FETCH)(pipeline.fetch)
PIPELINE.register(Stage.STAGE)(pipeline.stage)
PIPELINE.register(Stage.MART)(pipeline.mart)
