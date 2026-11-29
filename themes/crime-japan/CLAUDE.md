# themes/crime-japan
設計（問い・事前登録仮説 H1〜H6・用語と区分・判定基準）: `design/themes/crime-japan.md`。規約: root `CLAUDE.md`、`.claude/rules/themes.md`。
データソースの調査記録: `design/data-sources.md`（候補表の crime-japan 行。採用時に「採用ソースの記録」へ節を足す）。採用済み（2026-11-29）: 警察庁 犯罪統計書（表 3、年次別 外国人、表 45 年齢・性別）、法務省 犯罪白書 資料 1-1・1-2、e-Stat 人口推計（全国の総人口・日本人人口、年齢各歳 × 男女別の総人口 2016–2025 年、都道府県別の総人口 2012–2025 年）、e-Stat 在留外国人統計（各年末の全国総数、年齢 × 男女別 2016–2025 年末、都道府県別 2012–2025 年末）、警察庁 組織犯罪の情勢 図表 3-10（来日外国人の在留資格別検挙人員 2016–2025 年）。

## 構成
```
src/theme_crime_japan/
  pipeline.py   fetch / stage / mart（Port 経由。I/O はここだけ）。ソースごとに `# ---- <source>` ブロックを足す。
                `build_panel`: long 形式 mart（iso3, year, unit, category, group, metric, value, source）のソート・キー重複検査
  wiring.py     PIPELINE（entry point）。stage 関数の登録のみ
  npa.py        警察庁 犯罪統計書（表 3 罪種別・都道府県別、年次別 外国人）の純粋変換。`EDITIONS`（年版 → URL・拡張子・
                表番号。実ファイルで確認した平成 17 年版と平成 23〜令和 7 年版）、`PREFECTURES` / `prefecture_unit`（都道府県名の表記ゆれ → `pref:NN`。他の統計表でも使う）、`JUYO_CODES`、`KNOWN_DEFECTS`（元ファイルの誤記）、`parse_offenses` / `parse_foreign`（検算つき）、`build_panel_rows`。
                表 45（年齢階級 × 性別の検挙人員、令和 7 年版のみ）は `parse_age` / `check_age_against_offenses`（表 3 の検挙人員と照合）
  moj.py        法務省 犯罪白書 令和 7 年版 資料 1-1（刑法犯の年次系列）・資料 1-2（罪名別）の純粋変換。`parse_totals` /
                `parse_offenses`（検算つき。断絶の年は表の注に結び付け、注が変わると止まる）、`build_panel_rows`
                （1995 年以前だけ。`KNOWN_TOTAL_DIFFS` = 2 表の既知の食い違い）
  jinsui.py     e-Stat 人口推計（総人口・日本人人口、各年 10 月 1 日現在）の純粋変換。`FILES`（4 表、様式 3 種）、`parse`
                （検算つき）、`build_panel_rows`（重複年が一致しなければ止まる）。年齢（各歳）× 男女別は `AGE_FILES`
                （6 ファイル、様式 3 種）、`parse_age`（年齢の和 = 総数、許容幅 `AGE_SUM_TOLERANCE`）、`check_age_totals`。
                都道府県別の総人口は `PREF_FILES`（3 ファイル、様式 3 種）、`parse_pref`（都道府県の和 = 全国、許容幅
                `PREF_SUM_TOLERANCE`）、`merge_pref`（重複年の一致）、`check_pref_national`
  zairyu.py     e-Stat 在留外国人統計 第 1 表（各年末の在留外国人数、全国総数）の純粋変換。`FILES`（14 年、様式は wide / long）、
                `parse`（総数 = 7 地域の小計の和）、`build_panel_rows`（年が欠けると止まる）。年齢 × 男女別（総数の行）は
                `AGE_FILES`（10 年、wide = 各歳 / long = 5 歳階級）、`parse_age`、`check_age_total`（第 1 表の総数と照合）。
                都道府県別は `PREF_FILES`（14 年、wide / city / table_data）、`parse_pref`、`parse_pref_table_data`
                （約 20 MB のテーブルデータを bytes から流し読み）、`check_pref_total`（第 1 表の総数と照合）
  sotai.py      警察庁「組織犯罪の情勢」令和 7 年版 図表 3-10（来日外国人の在留資格別検挙人員、CSV・cp932）の純粋変換。
                `parse(payload)`（検算つき。「－」は NULL）、`looks_like_table`（raw に入れる前の判定）、
                `check_against_foreign`（犯罪統計書の来日外国人の検挙人員と照合）。source 名は `npa_sotai`
  standardize.py 間接標準化（H4）の純粋関数。`CELLS`（7 年齢階級 × 男女）、`aggregate_arrests`（表 45 の 9 階級 → 7）、
                `aggregate_population`（各歳 0〜100）、`aggregate_residents`（各歳・5 歳階級。14 歳 = 10–14 歳 × `share14`、
                年齢不詳・性別その他は数えずに人数を返す。切れ目・重なり・階級またぎで止まる）、`base_rates` / `expected` /
                `sir` / `crude_ratio`、判定 `judge_a` / `judge_b` / `level_label`、基準率の偏りの算術 `expected_japanese` /
                `proportional_allocation` / `extreme_allocations`（期待値の最大・最小を与える配分）
  <source>.py   （予定）警察白書 図表 / estat.py 犯罪統計 CSV /
                survey.py 治安に関する世論調査・アンケート
  analysis/     report 用スクリプト（決定的、1 report 1 ファイル）: a20261129_r1_trend.py（H1・H2 の判定、
                頑健性、1946–2025 の長期推移、図 3 枚。純粋関数は tests/test_analysis_r1.py）、
                a20261129_r2_foreign.py（H3 の判定、併記 1・2、探索的な件数版・特別法犯、図 3 枚。R1 の比・図の関数を import。純粋関数は tests/test_analysis_r2.py）
                a20261129_r3_standardized.py（H4 の判定: 未調整の比と間接標準化、主仕様・上限値、2016–2025 の各年、14 歳の感度、
                基準率の偏りの幅、探索的な分解・時点の感度、図 2 枚。mart と staged 4 表を読み、照合で止まる。
                計算は standardize.py、テストは tests/test_standardize.py）
queries/        DuckDB 用 SQL（? バインド）
reports/        <yyyy-mm-dd>-<slug>.md ＋ figures/
tests/          conftest.py（実ファイルの様式を縮約したシートをテスト内で組み立てる。値は合成）＋ Fake による状態テスト
```

## テーブル
| name | 粒度 | 列 |
|---|---|---|
| `marts/crime_japan_panel` | iso3×year×unit×category×group×metric×source（long） | iso3, year, unit（national / pref:<2 桁コード>）, category（penal_code / juyo / kyoaku / theft / other_penal / special_law / all）, group（total / japanese / foreign_rainichi / foreign_other / foreign_resident）, metric（recognized_cases / cleared_cases / arrested_persons / population / share_pct）, value, source。source は `npa_hanzai_tokei`（全国 1996–2025、外国人 1996–2025、都道府県別 2005 と 2011–2025。**都道府県別 2006–2010 は無い**: 平成 18〜22 年版は URL 未確定）と、全国 1946–1995 年の `moj_hakusho`（1966–1995）／`moj_hakusho_def1965`（1956–1965）／`moj_hakusho_def1955`（1946–1955）。人口は `estat_jinsui`: category = all / metric = population、group = total（1946–2025 年）・japanese（1950–2025 年）、単位は人。在留外国人数は `estat_zairyu`: 同じ category / metric で group = foreign_resident（2012–2025 年、各年 12 月末）。other_penal = 刑法犯総数 − 重要犯罪。外国人は category = penal_code / special_law × group = foreign_rainichi / foreign_other。行が 0 のときは書かない |
| `staged/npa/hanzai_tokei_offenses` | year×unit×crime_code×edition | iso3, year, unit, crime_code（表 3 のシート名: 刑法犯総数 / 重要犯罪 / A / A-a …）, crime_label, recognized_cases, cleared_cases, clearance_rate_pct（全国行のみ）, arrested_persons, arrested_female, arrested_juvenile, arrested_juvenile_female, edition, table_no, source。年版ごとに重複年を持つ（mart で最新年版を採る）。「･･･」「・・・」「…」「-」と `KNOWN_DEFECTS` のセルは NULL。細目の crime_code は年版でずれうるので、年版をまたぐ集計は crime_label を確認する |
| `staged/moj/hakusho_totals` | year | iso3, year, recognized_cases, cleared_cases, arrested_persons, arrested_male, arrested_female, recognized_cases_incl_traffic, cleared_cases_incl_traffic, arrested_persons_incl_traffic（「総数（参考値）」= 交通関係を含む）, population_thousand, includes_under14, excludes_gyoka, edition, table_no, source。1946–2024 年の 79 行 |
| `staged/moj/hakusho_offenses` | year×crime_label | iso3, year, crime_label（資料 1-2 の列名: 刑法犯 / 殺人 / 強盗 / 強盗_強盗致死 / 窃盗 …の 35）, recognized_cases, cleared_cases, arrested_persons, edition, table_no, source。「…」は NULL。罪名の列を合計しても刑法犯にはならない |
| `staged/estat/jinsui_national` | year×group×sex×file | iso3, year, group（total / japanese）, sex（both / male / female）, population_thousand（千人。推計のない年は NULL）, excludes_okinawa（1945–1971 年）, file, source。1920–2025 年。重複年（2000・2020）は両方のファイルの行を持つ |
| `staged/estat/zairyu_national` | year | iso3, year, as_of（`<年>-12-31`）, foreign_residents（中長期在留者＋特別永住者。短期滞在者を含まない）, file, source。2012–2025 年 |
| `staged/npa/hanzai_tokei_age` | year×crime_label×age_class×sex | iso3, year, crime_label（表 45 の罪種: 刑法犯総数 / 殺人 / 強盗 / 不同意性交等 / 暴行 / 傷害 / 脅迫 / 恐喝 / 窃盗 / 詐欺 / 横領 / 賭博）, age_class（`14-15` / `16-17` / `18-19` / `20-24` / `25-29` / `30-39` / `40-49` / `50-59` / `60+`。犯行時の年齢）, sex（male = 計 − うち女 / female）, arrested_persons, edition, table_no, source。2016–2025 年、2,160 行。**国籍の区別はない（外国人を含む全体）**。刑法犯総数の年ごとの和は `hanzai_tokei_offenses` の最新年版の検挙人員と一致（合わなければ stage が書かない）。mart には載せない |
| `staged/estat/jinsui_age` | year×age×sex | iso3, year, age（0〜99、100 = 100 歳以上）, sex（male / female）, population_thousand（総人口、千人、各年 10 月 1 日）, file, source。2016–2025 年、2,020 行。各歳は千人単位の丸めで、和は `jinsui_national` の総数と最大 8 千人ずれる（総数の行そのものは一致）。6 ファイルが揃わなければ書かない。mart には載せない |
| `staged/estat/zairyu_age` | year×年齢区分×sex | iso3, year, as_of, age_lo, age_hi（NULL = 以上）, age_label（`17` / `10-14` / `80+` / `unknown`）, sex（male / female / other）, foreign_residents, file, source。2016–2025 年末、1,180 行。**2021 年末までは各歳（age_lo = age_hi、80 歳以上は一括）、2022 年末からは 5 歳階級**。年齢不詳（2016・2017 年末、age_lo = NULL）と性別 other（2022 年末以降）も行として残す。年ごとの和は `zairyu_national` と一致（合わない年は書かない）。mart には載せない |
| `staged/estat/jinsui_pref` | year×unit | iso3, year, unit（`pref:NN`）, population_thousand（総人口・男女計、千人、各年 10 月 1 日）, file, source。2012–2025 年、658 行（14 年 × 47）。千人単位の丸めで、都道府県の和は `jinsui_national` の総人口と最大 4 千人ずれる（表の全国の行そのものは一致）。重複年（2020 年）は 2 ファイルの一致を確かめて後のファイルを採る。3 ファイルが揃わなければ書かない。mart には載せない |
| `staged/estat/zairyu_pref` | year×unit | iso3, year, as_of, unit（`pref:NN` / `unknown` = 住居地が未定・不詳）, foreign_residents, file, source。2012–2025 年末、672 行（14 年 × 48）。年ごとの和（unknown を含む）は `zairyu_national` と一致（合わない年は書かない）。unknown は 2020 年末だけ 21,622 人と多い（他の年は 1,100〜7,900 人）。mart には載せない |
| `staged/npa/sotai_status` | year×status×law_category×stay | iso3, year, status（`total` = 総検挙人員 / 技能実習 / 短期滞在 / 留学 / 定住者 / 技術・人文知識・国際業務 / 日本人の配偶者等 / 特定技能 / 家族滞在 / 特定活動）, law_category（penal_code / special_law / all = 合計行）, stay（total = 小計・合計 / regular = 正規滞在 / illegal = 不法滞在（総ブロックのみ）/ overstay = 不法残留）, arrested_persons（「－」は NULL: 特定技能の 2016–2019 年）, edition, table_no, source（`npa_sotai`）。2016–2025 年、520 行。**対象は来日外国人だけ**（その他の外国人は入らない）。定住者など 5 資格は regular と合計だけ。総ブロックの小計は `hanzai_tokei_foreign` の foreign_rainichi と全年一致（合わなければ stage が書かない。npa の stage が先に要る）。mart には載せない |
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
- 外国人の特別法犯（category = special_law）は、平成 17・23 年版の表では「送致件数・送致人員」である旨の注が付く（平成 30 年版以降は注なし、重複年の数値は一致）。report で特別法犯の長期推移を書くときはこの注を添える。
- 都道府県パネルは 2011 年以降が連続。2005 年は平成 17 年版の 1 年分だけなので、パネル分析（H5）には使わない。
- **都道府県別の人口・在留外国人数は staged のみで panel には載せていない**（`staged/estat/jinsui_pref`・`staged/estat/zairyu_pref`）。panel の行数を変えると既存 report の出力が変わるため。H5（R4）の分析は panel の都道府県別の件数とこの 2 表を `iso3, year, unit` で結合する。在留外国人数は 12 月末、人口は 10 月 1 日で時点が違う。
- 犯罪白書の系列（1995 年以前）は定義の違う年を `source` で分けてある。1955 年以前は 14 歳未満の触法行為を含み、1965 年以前の刑法犯は業務上（重）過失致死傷を含まず、公然わいせつが不同意わいせつに入る。report で 1996 年以降の警察庁系列と並べるときは、どの `source` を使ったかと断絶の年を図と本文に書く。断絶をまたぐ増減率は出さない。
- 白書サイト（hakusyo1.moj.go.jp）はクラウドの回線から 403 になる。`fetch` はローカルで実行する（UA の偽装はしない）。
- 人口当たりの指標の分母は `estat_jinsui` の総人口（group = total）。1971 年以前の人口は沖縄県を含まない。犯罪白書の `staged/moj/hakusho_totals.population_thousand` は同じ系列の再収録なので分母に使わない。
