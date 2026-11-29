# themes/crime-japan
設計（問い・事前登録仮説 H1〜H6・用語と区分・判定基準）: `design/themes/crime-japan.md`。規約: root `CLAUDE.md`、`.claude/rules/themes.md`。
データソースの調査記録: `design/data-sources.md`（候補表の crime-japan 行。採用時に「採用ソースの記録」へ節を足す）。採用済み: 警察庁 犯罪統計書（2026-11-29）。

## 構成
```
src/theme_crime_japan/
  pipeline.py   fetch / stage / mart（Port 経由。I/O はここだけ）。ソースごとに `# ---- <source>` ブロックを足す。
                `build_panel`: long 形式 mart（iso3, year, unit, category, group, metric, value, source）のソート・キー重複検査
  wiring.py     PIPELINE（entry point）。stage 関数の登録のみ
  npa.py        警察庁 犯罪統計書（表 3 罪種別・都道府県別、年次別 外国人）の純粋変換。`EDITIONS`（年版 → URL・拡張子・
                表番号。実ファイルで確認した年版だけ）、`parse_offenses` / `parse_foreign`（検算つき）、`build_panel_rows`
  <source>.py   （予定）警察白書 図表 / estat.py 犯罪統計 CSV・在留外国人統計・人口推計 /
                moj.py 犯罪白書 xlsx / survey.py 治安に関する世論調査・アンケート / standardize.py 間接標準化の純粋関数
  analysis/     report 用スクリプト（決定的、1 report 1 ファイル）
queries/        DuckDB 用 SQL（? バインド）
reports/        <yyyy-mm-dd>-<slug>.md ＋ figures/
tests/          conftest.py（実ファイルの様式を縮約したシートをテスト内で組み立てる。値は合成）＋ Fake による状態テスト
```

## テーブル
| name | 粒度 | 列 |
|---|---|---|
| `marts/crime_japan_panel` | iso3×year×unit×category×group×metric×source（long） | iso3, year, unit（national / pref:<2 桁コード>）, category（penal_code / juyo / kyoaku / theft / other_penal / special_law / all）, group（total / japanese / foreign_rainichi / foreign_other / foreign_resident）, metric（recognized_cases / cleared_cases / arrested_persons / population / share_pct）, value, source。現在は `npa_hanzai_tokei` のみ（2009–2025、都道府県別は 2018・2025）。other_penal = 刑法犯総数 − 重要犯罪。外国人は category = penal_code / special_law × group = foreign_rainichi / foreign_other。行が 0 のときは書かない |
| `staged/npa/hanzai_tokei_offenses` | year×unit×crime_code×edition | iso3, year, unit, crime_code（表 3 のシート名: 刑法犯総数 / 重要犯罪 / A / A-a …）, crime_label, recognized_cases, cleared_cases, clearance_rate_pct（全国行のみ）, arrested_persons, arrested_female, arrested_juvenile, arrested_juvenile_female, edition, table_no, source。年版ごとに重複年を持つ（mart で最新年版を採る）。「･･･」は NULL。細目の crime_code は年版でずれうるので、年版をまたぐ集計は crime_label を確認する |
| `staged/npa/hanzai_tokei_foreign` | year×law_category×group×edition | iso3, year, law_category（penal_code / special_law）, group（total / foreign_rainichi / foreign_other）, cleared_cases, arrested_persons, edition, table_no, source |

## テーマ固有の規約
- 罪種の区分は警察庁の定義に従う。「軽犯罪」という語は使わない（軽犯罪法違反と紛れる）。「重要犯罪」「それ以外の刑法犯」「窃盗犯」と書く。
- 認知件数・検挙件数・検挙人員は `metric` で分け、混ぜない。検挙人員を「犯罪をした人の数」と書かない。
- 「来日外国人」（短期滞在を含み、永住者等を除く）と「その他の外国人」は `group` で分ける。在留外国人統計の人口は `foreign_resident`。分子と分母の母集団が違う比は、report でその旨を必ず書く。
- 日本人との比較は刑法犯に限る（入管法違反などの特別法犯は別掲）。
- 起点年の選択で結論が変わるため、推移は 2002・2012・2019・2021 の 4 起点を併記する（設計書 H1）。
- 国籍別の率は母数の大きい国籍に限り、順位表にしない。閾値は分析前に設計書へ固定する。
- 因果の主張はしない（設計書「言えないこと」）。都道府県パネルは関連の有無まで。
- 個別事件・個人を特定できる情報は扱わない。集計統計のみ。
