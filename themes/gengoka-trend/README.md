# theme: gengoka-trend
設計: `design/themes/gengoka-trend.md`。採用済みソース: 国立国会図書館サーチ API（図書、雑誌記事索引。2026-12-13）、Google Trends の検索指数（著者が画面から保存した CSV のみ。2026-12-14）。
```bash
uv run socioscope themes                      # gengoka-trend が出る
uv run socioscope run gengoka-trend fetch     # 第 1 段 約 312 回 ＋ 第 2 段 104 回を 20 秒間隔で取る。raw にあるものは取り直さない
uv run socioscope run gengoka-trend stage     # → data/staged/ndl/{title_hits,queries,totals}.parquet ＋ 第 2 段の表（下）
uv run socioscope run gengoka-trend mart      # → data/marts/gengoka_trend_panel.parquet
```

## 第 2 段（背景の仮説 B1〜B3 のデータ）
設計書「第 2 段: 背景の仮説」。図書の題名の 4 語（語彙力・伝え方・話し方・文章術）と、書誌の追加項目（雑誌名・NDLC・刊行月・出版者。著者名は読まない）。
```bash
uv run socioscope run gengoka-trend fetch --only ndl_search   # 第 1 段の raw があれば、図書の 4 語 × 26 年の 104 回だけ（約 35 分）
uv run socioscope run gengoka-trend stage                     # → data/staged/ndl/{stage2_title_hits,stage2_queries,record_details}.parquet
uv run socioscope run gengoka-trend mart                      # パネルに 4 語の api_hits / hits（corpus = books）が入る。第 1 段の行は変わらない
```
| 表 | 内容 |
|---|---|
| `staged/ndl/stage2_title_hits`・`stage2_queries` | 4 語について `title_hits`・`queries` と同じ列・同じ照合。分母は `totals` の books |
| `staged/ndl/record_details` | 題名「言語化」の検索（図書・雑誌記事）と 4 語の検索の書誌ごとの、雑誌名・NDLC・刊行の年月・出版者・issued の全部。`corpus, term, year, bib_id` で hits の表と結合する |

4 語の raw が無い間は、`stage2_*` は作られず（`skipped` に「raw missing」）、`record_details` は「言語化」の分だけになる。

## Google Trends の CSV（手で保存したものだけを使う。自動取得はしない）
1. 画面（trends.google.com）で 地域 = 日本、期間 = 2004 年〜現在、ウェブ検索、語 = 「言語化」1 つ にして CSV を保存する。ファイル名は変えない。
2. `data/raw/_inbox/gengoka-trend/google_trends/` に置く（git 管理外）。
3. 取り込む。
```bash
uv run socioscope run gengoka-trend fetch --only google_trends   # 受け口 → raw ＋ manifest（HTTP のリクエストなし）
uv run socioscope run gengoka-trend stage --only google_trends   # → data/staged/google_trends/monthly.parquet
uv run socioscope run gengoka-trend mart                         # パネルに corpus = search の行が入る（--only は付けない）
```
検査が通らない CSV（ヘッダ・日付・値・ファイル名の地域など）は raw に入らず、`skipped` に理由が出る。raw に CSV が複数あるときは保存時刻が最も新しい 1 つだけを使う。保存した月（月の途中）は staged で `partial = true`、パネルには入れない。

## report
| report | 内容 |
|---|---|
| `reports/2026-12-14-summary.md` | 総括（R1〜R7 の数値の引用だけ。新しい計算とスクリプトは無い。10 節が第 2 段） |
| `reports/2026-12-14-r1-takeoff.md` | R1: 図書の比率と離陸年（H1）、比較語との頂点比（H5） |
| `reports/2026-12-14-r2-fields.md` | R2: NDC 綱別の構成と広がり（H2） |
| `reports/2026-12-14-r3-articles.md` | R3: 雑誌記事と図書の倍率（H3） |
| `reports/2026-12-14-r4-search.md` | R4: 検索指数の折れ点と、コロナ禍・生成 AI の時期との照合（H4） |
| `reports/2026-12-15-r5-journals.md` | R5（第 2 段）: 掲載誌の種類（B1） |
| `reports/2026-12-15-r6-labels.md` | R6（第 2 段）: 看板の語の入れ替わり（B2） |
| `reports/2026-12-15-r7-months.md` | R7（第 2 段）: ヒット作の前後の刊行月（B3） |

各 report の標準出力は同名の `.stdout.txt`、図は `reports/figures/r{1,...,7}_*.png`。

出典: 国立国会図書館書誌データ（2026-12-13 に取得）を加工して作成。NDL サーチの API を使用。
Data source: Google Trends (https://www.google.com/trends)
