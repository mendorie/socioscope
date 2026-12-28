# theme: gengoka-trend
設計: `design/themes/gengoka-trend.md`。採用済みソース: 国立国会図書館サーチ API（図書、雑誌記事索引。2026-12-13）、Google Trends の検索指数（著者が画面から保存した CSV のみ。2026-12-14）。
```bash
uv run socioscope themes                      # gengoka-trend が出る
uv run socioscope run gengoka-trend fetch     # 第 1 段 約 312 回 ＋ 第 2 段 104 回 ＋ 第 3 段 260 回を 20 秒間隔で取る。raw にあるものは取り直さない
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

## 第 3 段（前後の語の探索。仮説なし・判定しない）
設計書「第 3 段: 前後の語の探索」。図書の題名の 12 語（自己肯定感・自己効力感・マインドフルネス・レジリエンス・心理的安全性・傾聴・意思決定・解像度・メタ認知・構造化・抽象化・自己理解）。除外の規則は無い。
```bash
uv run socioscope run gengoka-trend fetch --only ndl_search   # raw に無い 10 語 × 26 年の 260 回だけ（約 87 分。500 件超の年は 12 回増える）
uv run socioscope run gengoka-trend stage                     # → data/staged/ndl/{stage3_title_hits,stage3_queries}.parquet
uv run socioscope run gengoka-trend mart                      # パネルに 10 語の api_hits / hits と NDC 綱別の hits（corpus = books）が入る。既存の行は変わらない
```
| 表 | 内容 |
|---|---|
| `staged/ndl/stage3_title_hits`・`stage3_queries` | 12 語について `title_hits`・`queries` と同じ列・同じ照合。分母は `totals` の books。NDC 2 桁の内訳は `stage3_title_hits` の `ndc2`（mart では `ndc:NN` / `ndc:none`） |

「自己肯定感」「メタ認知」は第 1 段の比較語でもあり、図書の raw を共有する（取り直さない。mart では第 1 段の行をそのまま使う）。残り 10 語の raw が無い間は、`stage3_*` にはこの 2 語の分だけが入る。`record_details` に第 3 段の語は入らない。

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
| `reports/2026-12-15-r8-neighbors.md` | R8（第 3 段、探索・判定なし）: 前後の語の探索（12 語と第 1 段・第 2 段の語の比率、最大の年、頂点比、NDC の内訳） |

各 report の標準出力は同名の `.stdout.txt`、図は `reports/figures/r{1,...,8}_*.png`。

note 記事（3 part。`docs/articles/2026-12-15-note-gengoka-trend-part{1,2,3}-*.md`）用の図 `reports/figures/note_*.png` は `uv run python -m theme_gengoka_trend.analysis.a20261217_note_figures` で作る（R1〜R8 の関数を import し、各 R の stdout の値と一致しなければ止まる。新しい推定なし。標準出力は `reports/2026-12-17-note-figures.stdout.txt`）。

出典: 国立国会図書館書誌データ（2026-12-13 に取得）を加工して作成。NDL サーチの API を使用。
Data source: Google Trends (https://www.google.com/trends)
