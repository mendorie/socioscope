# themes/crime-japan
設計（問い・事前登録仮説 H1〜H6・用語と区分・判定基準）: `design/themes/crime-japan.md`。規約: root `CLAUDE.md`、`.claude/rules/themes.md`。
データソースの調査記録: `design/data-sources.md`（候補表の crime-japan 行。採用時に「採用ソースの記録」へ節を足す）。採用済み（2026-11-29）: 警察庁 犯罪統計書（表 3、年次別 外国人、表 45 年齢・性別。2026-12-01 に表 5・6 窃盗／詐欺 手口別を追加、R6 用）、法務省 犯罪白書 資料 1-1・1-2、e-Stat 人口推計（全国の総人口・日本人人口、年齢各歳 × 男女別の総人口 2016–2025 年、都道府県別の総人口 2012–2025 年）、e-Stat 在留外国人統計（各年末の全国総数、年齢 × 男女別 2016–2025 年末、都道府県別 2012–2025 年末）、警察庁 組織犯罪の情勢 図表 3-10（来日外国人の在留資格別検挙人員 2016–2025 年）、治安に関する世論調査・アンケートの手入力表（内閣府 2004〜2021 年の 5 回、警察庁 2021〜2025 年）と、その照合用の警察白書 平成 30 年版 図表特-34、e-Stat 出入国管理統計 年報「出国外国人の滞在期間（短期滞在者）」の総数の行（2012–2021 年、R2b 用）、警察白書 令和 8 年版 図表 4-10（永住者の検挙件数・検挙人員 2016–2025 年、R3b の点検用）、警察庁 犯罪統計書 表 52（財物被害額及び被害回復額、令和 2・5・7 年版、2016–2025 年。2026-12-01、R6b 用）、警察庁「特殊詐欺の認知・検挙状況等について」統計データ（特殊詐欺の総数と 10 手口 2004–2025 年、SNS 型投資詐欺・SNS 型ロマンス詐欺 2023–2025 年。2026-12-01、R6b 用）。

## 構成
```
src/theme_crime_japan/
  pipeline.py   fetch / stage / mart（Port 経由。I/O はここだけ）。ソースごとに `# ---- <source>` ブロックを足す。
                `build_panel`: long 形式 mart（iso3, year, unit, category, group, metric, value, source）のソート・キー重複検査
  wiring.py     PIPELINE（entry point）。stage 関数の登録と、パッケージ内の手入力 CSV の読み込み（`manual_tables`、
                `importlib.resources`）。読んだテキストを `pipeline.stage(ctx, manual)` に渡す（pipeline・survey はファイルを読まない）
  npa.py        警察庁 犯罪統計書（表 3 罪種別・都道府県別、年次別 外国人）の純粋変換。`EDITIONS`（年版 → URL・拡張子・
                表番号。実ファイルで確認した平成 17 年版と平成 23〜令和 7 年版）、`PREFECTURES` / `prefecture_unit`（都道府県名の表記ゆれ → `pref:NN`。他の統計表でも使う）、`JUYO_CODES`、`KNOWN_DEFECTS`（元ファイルの誤記）、`parse_offenses` / `parse_foreign`（検算つき）、`build_panel_rows`。
                表 45（年齢階級 × 性別の検挙人員、令和 7 年版のみ）は `parse_age` / `check_age_against_offenses`（表 3 の検挙人員と照合）
                表 5・6（窃盗／詐欺 手口別、平成 30・令和 7 年版、全国の行だけ、R6 用）は `MODUS_TABLES`、`parse_modus(sheets, edition, key)`（key = `theft_modus` / `fraud_modus`。fail-closed: 表題・見出し・シート名・手口名・年の連続・階層、小計 = 内訳の和）、`check_modus_against_offenses`（手口の和 = 同じ年版の表 3 の C 窃盗犯／D-a 詐欺、全年・3 指標）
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
                在留資格 × 性別 × 年齢（R3b）は `STATUS_FILES`（テーブルデータ 10 年。2024・2025 年末は都道府県別と同じ raw）、`read_table_data`（1 回の流し読みで都道府県別と資格 × 性別 × 年齢を数える `TableData`）→ `pref_rows_from_table_data` / `status_age_rows`、`check_status_age_total`、`check_status_age_against_age`（`zairyu_age` と完全一致）
  sotai.py      警察庁「組織犯罪の情勢」令和 7 年版 図表 3-10（来日外国人の在留資格別検挙人員、CSV・cp932）の純粋変換。
                `parse(payload)`（検算つき。「－」は NULL）、`looks_like_table`（raw に入れる前の判定）、
                `check_against_foreign`（犯罪統計書の来日外国人の検挙人員と照合）。source 名は `npa_sotai`
  eijusha.py    警察白書 令和 8 年版 図表 4-10「永住者の検挙状況の推移」（xlsx、R3b の点検用）の純粋変換。`parse(sheets)`（fail-closed: 表題・年の見出し `平成28`〜`7` の 10 列・行ラベル 6 行・整数のセル、総検挙 = 刑法犯 + 特別法犯）、`check_against_foreign`（永住者の検挙人員 ≤ 犯罪統計書の「その他の外国人」の検挙人員、全年・両法区分）。source 名は `npa_hakusho_r08`
  higai.py      警察庁 犯罪統計書 表 52「年次別 財物被害額及び被害回復額」（R6b 用）の純粋変換。`EDITIONS`（令和 7・5・2 年版。1 年版に 5 年分。**令和 3 年版は 2021 年の行が 1,000 倍で不採用**、平成 30 年版は xlrd で開けない）、`parse(sheets, edition)`（fail-closed: シート名・表題・見出しの単位・罪種 7 つ・年、総数 = 6 罪種の和、現金 ≤ 総額。「計算用」の表と注の下の確認用の表は読まない）、`per_case`（1 件当たりの被害額。照合用で staged に入れない）、`check_overlap`（3 年版が揃い重複年が一致）、`check_against_offenses`（被害額 ÷ 1 件当たり = 同じ年版の表 3 の認知件数: 強盗 A-b・窃盗 C・詐欺 D-a）。source 名は `npa_hanzai_tokei`（raw は `R07_052.xlsx` など）
  tokushu.py    警察庁「特殊詐欺の認知・検挙状況等について」統計データ（xlsx、R6b 用）の純粋変換。`EDITIONS`（`2025` = 令和 7 年・確定値 / `2024_teisei` = 令和 6 年・確定値の訂正後（照合用）/ `2026H1` = 令和 8 年上半期（SNS 型の 2023–2025 年だけ使う））、`parse(sheets, edition)`（fail-closed: 表題・節の見出しの並び・行の見出し・年の書式・セル。「-」は NULL。月の和 = 合計、前年の月別の合計 = 年次の表、手口ごとの年の範囲、総数 = その年にある手口の和。年の途中までの表（暫定値）は読まない）、`check_overlap`（2 つの年版の重複セルが全部一致）、`check_schemes`（令和 8 年からの整理の総数 − SNS 型 = 令和 7 年までの整理の総数、手口別は 2024 年まで一致）、`sns_rows`。整理（`scheme`）は `r07`（SNS 型を含まない 10 手口）と `r08`（SNS 型とニセ警察詐欺が手口に入る）。source 名は `npa_tokushu_sagi`
  nyukan.py     e-Stat 出入国管理統計 年報「国籍・地域別 出国外国人の滞在期間（短期滞在者）」（2012–2021 年、R2b 用）の純粋変換。
                `FILES`（10 年。2012・2013 年は xls、2014 年から xlsx: `ext_of` が magic で判定し raw 名の拡張子に使う）、
                `parse`（「総数」の行だけ。見出しは `BINS` の 15 階級と完全一致で fail-closed、階級の和 = 総数、年はシート名
                `YY-00-15`）、`check_years`（2012〜2021 年の連続・各年 15 階級）。source 名は `estat_nyukan`
  standardize.py 間接標準化（H4）の純粋関数。`CELLS`（7 年齢階級 × 男女）、`aggregate_arrests`（表 45 の 9 階級 → 7）、
                `aggregate_population`（各歳 0〜100）、`aggregate_residents`（各歳・5 歳階級。14 歳 = 10–14 歳 × `share14`、
                年齢不詳・性別その他は数えずに人数を返す。切れ目・重なり・階級またぎで止まる）、`base_rates` / `expected` /
                `sir` / `crude_ratio`、判定 `judge_a` / `judge_b` / `level_label`、基準率の偏りの算術 `expected_japanese` /
                `proportional_allocation` / `extreme_allocations`（期待値の最大・最小を与える配分）、R3b 用の
                `single_age_bins`（テーブルデータの各歳の行 → `aggregate_residents` の入力。欠けた年齢は 0、age >= 80 は 80 歳以上へ）
  panel.py      パネル回帰（H5）の純粋関数。numpy のみ（外部の統計パッケージ・scipy は使わない）。`fe_ols`（年ダミー＋
                単位の within 変換で二方向 FE、任意で単位別線形トレンド。完全な多重共線で ValueError）、`Fit`（係数、
                CR1 = CR0 × G/(G−1) × (N−1)/(N−K)、K = within 変換後の列数、`ci` は自由度 G−1 の t）、`cluster_vcov`、
                `cr1_factor`、`ols_hc1`（長期差分の単回帰、HC1）、`ols_robust`（定数項つき重回帰、HC1）、`within` / `twoway_residual` / `sd_decomposition`（xtsum の between・
                within）、`t_cdf` / `t_ppf`（不完全ベータ関数＋二分法）、判定 `judge_h5`
  survey.py     治安の認識（H6）の純粋関数。手入力表の検証 `parse_perception` / `parse_reasons`（CSV のテキスト → 行。
                fail-closed: 列・一意・0〜100・`worse_total` 必須・選択肢の和と公表の小計が ±0.1・https。小計は公表値のまま）、
                警察白書 平成 30 年版 図表特-34 の `parse_hakusho`（設問文でブロックを特定、「-」は NULL）、
                `check_against_hakusho`（内閣府の面接調査 4 回の選択肢別 6 列が完全一致）、`ManualTables`。
                source 名は `npa_hakusho_h30`（警察白書の raw）と `survey_chian_manual`（手入力表）
  survey_chian.csv          手入力表: 「ここ 10 年で治安は…」の割合（内閣府 面接 2004・2006・2012・2017、郵送 2021、
                警察庁 インターネット 2021〜2025）。行ごとに source_url・verified・note。**値を直すときは一次ページを
                開いて確認し、verified を更新する。空欄を補わない**
  survey_chian_reasons.csv  手入力表（H6b）: 内閣府 2004・2006・2012 年の「悪くなった原因」のうち外国人に関する選択肢。機械照合なし
  <source>.py   （予定）警察白書 図表 / estat.py 犯罪統計 CSV
  analysis/     report 用スクリプト（決定的、1 report 1 ファイル）: a20261129_r1_trend.py（H1・H2 の判定、
                頑健性、1946–2025 の長期推移、図 3 枚。純粋関数は tests/test_analysis_r1.py）、
                a20261129_r2_foreign.py（H3 の判定、併記 1・2、探索的な件数版・特別法犯、図 3 枚。R1 の比・図の関数を import。純粋関数は tests/test_analysis_r2.py）
                a20261129_r3_standardized.py（H4 の判定: 未調整の比と間接標準化、主仕様・上限値、2016–2025 の各年、14 歳の感度、
                基準率の偏りの幅、探索的な分解・時点の感度、図 2 枚。mart と staged 4 表を読み、照合で止まる。
                計算は standardize.py、テストは tests/test_standardize.py）
                a20261129_r4_prefecture.py（H5 の判定: 都道府県 × 年 2012–2025 の二方向 FE、事前リストの頑健性 4 つと
                長期差分、記述（分布・between / within）、探索的なプール／片方の FE・leave-one-out・都道府県別トレンド・
                結果を見た後の点検（対数・期間）、図 4 枚。mart と staged/estat/jinsui_pref・zairyu_pref を結合し、
                欠け・NULL・全国との不一致で止まる。回帰は panel.py（tests/test_panel.py）、結合は tests/test_analysis_r4.py）
                a20261129_r5_perception.py（H6 の判定: 系列 (A) 内閣府面接・(B) 警察庁ネットごとに (i) 公表の「悪くなった」小計と (ii) (Y−1)÷(Y−11)−1、「過半」= 半数超、感度 Y÷(Y−10)、別掲 cao_mail・よくなった・時点間の向き・1 年変化（探索的）、H6b、図 3 枚。staged/survey 2 表と mart を読む。純粋関数と判定は tests/test_analysis_r5.py）
                a20261129_r3b_status_split.py（R3 の点検、事前登録外・探索的・判定語なし: (1) 14 歳の実数で R3 の主仕様を再計算、(2) 来日外国人（3 資格以外）／定着居住者（永住者・永住者の配偶者等・特別永住者）に分けた未調整の比・期待検挙人員・SIR・分解・構成、図 2 枚。R3 の build_years に staged/estat/zairyu_status_age を足し、R3 の年齢別の表・2 群の和との照合で止まる。テストは tests/test_analysis_r3b.py）
                a20261129_r2b_short_stay.py（H3 の併記 3 の部分的な計算、2012–2021、探索的・判定語なし: 短期滞在者の年平均人数 V（出国者の滞在期間の階級 × 滞在日数の下限・中点・上限、年の日数で頭打ち、不詳は入れない）を在留外国人数に足した分母で、外国人計・来日のみの率と 2012 年起点の比、3 月以内までの版、R2 の損益分岐の検算、図 3 枚。mart と staged/estat/nyukan_short_stay を読み、check_years・V = 0 が R2 と一致・比の分解の恒等式で止まる。R2 の関数を import。テストは tests/test_analysis_r2b.py）
                a20261201_r6_trend_change.py（R6、事前登録外・探索的・判定語なし: 表 3 の包括罪種 A〜F・2019 年 1,000 件以上の細目、表 5 の小計・内訳、表 6 の内訳（2019 年 1,000 件以上）について、2019 → 2025・2021 → 2025 年の寄与（足すと刑法犯総数の差になる A〜D・E（新設除く）・新設 2 罪種・F の 7 区分と、細目・手口の別表）、2025 ÷ 2019 の区分（上回る／同じ水準／下回る）、2016–19 年（感度 2012–19 年）の対数線形の延長値との比、2021 ÷ 2019 と 2025 ÷ 2021 の 2 × 2、型 (a)(b)(d)、閾値未満の系列の件数（参考）、分類の運用が変わった疑いのある 4 手口（職権・留守宅・職権盗・募集）の年次の別掲、図 4 枚。2012–2015 年はその年を含む最新の年版から読み、全年版の重複年の値と見出し・A〜F の和・mart・表 5・6 の和と表 3・R1 の値の照合で止まる。R1 の関数を import。テストは tests/test_analysis_r6.py）
                a20261201_r6b_fraud_series.py（R6b、事前登録外・探索的・判定語なし・割り算なし: 表 3 の D-a 詐欺と表 6 の 14 手口（2012–2025 年、R6 の `offense_counts` / `modus_counts` / `pick_editions` を import）、`staged/npa/tokushu_sagi`（r07、総数と 10 手口、2004–2025 年）、`sns_sagi`（2023–2025 年）、`hanzai_tokei_property_damage` の詐欺の被害額（2016–2025 年、千円）を並べる。2019 → 2025 年（SNS 型は 2023 → 2025 年）の差、前年差の全表、前年差の絶対値が最大の年（窓 Δ2013〜Δ2025 と全期間）が 2020・2024 年かどうか、被害額（damage_basis は effective → gross → completed_only の順）。オレオレ詐欺の 2020 年は括りが変わるので出さず、オレオレ詐欺＋預貯金詐欺（`combine_split`）を足す。総数の手口が加わった年（2006・2010・2018）は † で判定から除く。D-a 詐欺 = R6 の値、表 6 の和 = D-a、総数 = 手口の和（件数・被害総額）、表 52 の重複年の一致で止まる。ロマンス詐欺の 2024 年の前年差を除いた場合の 2024 年の数も出す。図 5 枚（統計ごとに別パネル、積み上げない。前年差は表 6 の 14 手口 `r6b_yoy_table6.png` と特殊詐欺・SNS 型 `r6b_yoy_tokushu_sns.png` を別の図にし、どちらも全系列を描く）。テストは tests/test_analysis_r6b.py）
                a20261129_note_figures.py（note 記事用の図 3 枚 note_r5_perception / note_r3_ratios / note_r4_changes。report の図と同じ数値で表記だけ平易にしたもの。新しい推定なし、R3・R4・R5 の関数を import。テストは tests/test_analysis_note_figures.py）
                a20261201_note_figures_r6.py（note 番外編用の図 2 枚 note_r6_contrib / note_r6_theft。R6 の図・stdout と同じ数値で表記だけ平易にしたもの。新しい推定なし、R6 の関数を import し、R6 の stdout の値と一致しなければ止まる。窃盗の手口は 2019 年 1,000 件以上の 28 手口から差の上位 3・下位 3 を機械的に選ぶ。表 6 は描かない。テストは tests/test_analysis_note_figures_r6.py）
queries/        DuckDB 用 SQL（? バインド）
reports/        <yyyy-mm-dd>-<slug>.md ＋ figures/
                2026-11-29-summary.md: R1〜R5・R2b・R3b・R6・R6b の総括（R6・R6b は追補 2026-12-01 で反映。既存の report・stdout の数値の引用だけで、新しい計算と analysis スクリプトは無い）
                2026-12-01-r6-trend-change.md: R6（2019 年の水準に戻った・上回った罪種・手口、探索的）。stdout は同名の .stdout.txt、図は figures/r6_*.png
                2026-12-01-r6b-fraud-series.md: R6b（詐欺の認知件数と特殊詐欺・SNS 型投資・ロマンス詐欺の統計を並べる、探索的）。stdout は同名の .stdout.txt、図は figures/r6b_*.png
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
| `staged/npa/hanzai_tokei_theft_modus` | year×modus_code×edition | iso3, year, modus_code（表 5 のシート名: `C-a` / `C-a-(1)` …）, modus_label（シートの手口名、表記のまま: `C-a 侵入盗` / `C-a-(1) 空き巣` …）, level（`subtotal` = 小計のシート C-a 侵入盗・C-b 乗り物盗・C-c 非侵入盗 / `detail` = 内訳 46）, recognized_cases, cleared_cases, arrested_persons, edition（`H30` = 2009–2018 年 / `R07` = 2016–2025 年）, table_no, source。980 行（49 × 10 年 × 2 年版）。**全国の行だけ。重複年 2016–2018 は年版ごとに 2 行ある**（値は全セル一致。使う側で年版を選ぶ）。**subtotal と detail を足すと二重になる**。表に総数の行は無く、小計 3 つの和 = `hanzai_tokei_offenses` の同じ年版の `C`（窃盗犯）。小計 = 内訳の和と、表 3 との一致（全年・3 指標）が通らなければ stage が書かない。手口のコード・名称・階層は 2 年版で同じ。mart には載せない |
| `staged/npa/hanzai_tokei_fraud_modus` | year×modus_code×edition | 列は theft_modus と同じ。modus_code は表 6 のシート名 `D-a-(1)`〜`D-a-(14)`（売付 / 借用 / 不動産利用 / 有価証券等利用 / 買受け / 無銭 / 募集 / 職権 / 釣銭・両替 / 留守宅 / 保険 / 横取り / 受託 / 詐欺その他）、level は全部 `detail`（表に小計・総数が無い）。280 行（14 × 10 年 × 2 年版）。内訳 14 の和 = `hanzai_tokei_offenses` の同じ年版の `D-a`（詐欺）と全年・3 指標で一致したときだけ書く。**この区分は特殊詐欺・SNS 型投資詐欺の統計の区分とは別**（対応づけない）。mart には載せない |
| `staged/estat/jinsui_age` | year×age×sex | iso3, year, age（0〜99、100 = 100 歳以上）, sex（male / female）, population_thousand（総人口、千人、各年 10 月 1 日）, file, source。2016–2025 年、2,020 行。各歳は千人単位の丸めで、和は `jinsui_national` の総数と最大 8 千人ずれる（総数の行そのものは一致）。6 ファイルが揃わなければ書かない。mart には載せない |
| `staged/estat/zairyu_age` | year×年齢区分×sex | iso3, year, as_of, age_lo, age_hi（NULL = 以上）, age_label（`17` / `10-14` / `80+` / `unknown`）, sex（male / female / other）, foreign_residents, file, source。2016–2025 年末、1,180 行。**2021 年末までは各歳（age_lo = age_hi、80 歳以上は一括）、2022 年末からは 5 歳階級**。年齢不詳（2016・2017 年末、age_lo = NULL）と性別 other（2022 年末以降）も行として残す。年ごとの和は `zairyu_national` と一致（合わない年は書かない）。mart には載せない |
| `staged/estat/jinsui_pref` | year×unit | iso3, year, unit（`pref:NN`）, population_thousand（総人口・男女計、千人、各年 10 月 1 日）, file, source。2012–2025 年、658 行（14 年 × 47）。千人単位の丸めで、都道府県の和は `jinsui_national` の総人口と最大 4 千人ずれる（表の全国の行そのものは一致）。重複年（2020 年）は 2 ファイルの一致を確かめて後のファイルを採る。3 ファイルが揃わなければ書かない。mart には載せない |
| `staged/estat/zairyu_pref` | year×unit | iso3, year, as_of, unit（`pref:NN` / `unknown` = 住居地が未定・不詳）, foreign_residents, file, source。2012–2025 年末、672 行（14 年 × 48）。年ごとの和（unknown を含む）は `zairyu_national` と一致（合わない年は書かない）。unknown は 2020 年末だけ 21,622 人と多い（他の年は 1,100〜7,900 人）。mart には載せない |
| `staged/estat/zairyu_status_age` | year×status_code×sex×age | iso3, year, as_of, status（在留資格の名称。表記のまま、統合しない）, status_code（表のコード。`35` 永住者 / `37` 永住者の配偶者等 / `39` 特別永住者 は全年同じ）, sex（male / female / other）, age（各歳。上端の階級は下限）, age_open（True = 「80歳以上」）, age_unknown（True = 年齢不詳、age は NULL）, foreign_residents, file, source。2016–2025 年末、35,777 行（人数 0 の組は行なし）。全国計（国籍・地域と都道府県は集計済み）。**2019 年末だけ上端の階級が無く 0〜118 歳の各歳**（80 歳以上は `age >= 80` で足す）。資格は 31（2016 年末）〜36（2022 年末以降）で、コードと名称の対応は全年同じ。年齢不詳は 2016 年末 2 人・2017 年末 1 人、other は 2022 年末以降。年ごとに 和 = `zairyu_national`、性別 × 年齢の集計 = `zairyu_age`（2021 年末まで各歳、2022 年末から 5 歳階級）と完全一致した年だけ書く。mart には載せない |
| `staged/npa/sotai_status` | year×status×law_category×stay | iso3, year, status（`total` = 総検挙人員 / 技能実習 / 短期滞在 / 留学 / 定住者 / 技術・人文知識・国際業務 / 日本人の配偶者等 / 特定技能 / 家族滞在 / 特定活動）, law_category（penal_code / special_law / all = 合計行）, stay（total = 小計・合計 / regular = 正規滞在 / illegal = 不法滞在（総ブロックのみ）/ overstay = 不法残留）, arrested_persons（「－」は NULL: 特定技能の 2016–2019 年）, edition, table_no, source（`npa_sotai`）。2016–2025 年、520 行。**対象は来日外国人だけ**（その他の外国人は入らない）。定住者など 5 資格は regular と合計だけ。総ブロックの小計は `hanzai_tokei_foreign` の foreign_rainichi と全年一致（合わなければ stage が書かない。npa の stage が先に要る）。mart には載せない |
| `staged/npa/hakusho_r08_eijusha` | year×law_category×metric | iso3, year, law_category（penal_code / special_law / all = 総検挙）, metric（cleared_cases / arrested_persons）, value, edition（`R08`）, table_no（`図表4-10`）, source（`npa_hakusho_r08`）。2016–2025 年、60 行。**対象は在留資格「永住者」の者だけ**（永住者の配偶者等・特別永住者は含まない）。総検挙 = 刑法犯 + 特別法犯。検挙人員が `hanzai_tokei_foreign`（最新年版）の foreign_other の検挙人員以下であることを刑法犯・特別法犯の全年で確かめてから書く（上限の確認で、一致の照合ではない。npa の stage が先に要る）。mart には載せない |
| `staged/npa/hanzai_tokei_property_damage` | year×crime_label×metric×edition | iso3, year, crime_label（表 52 の表記: 総数 / 強盗 / 恐喝 / 窃盗 / 詐欺 / 横領 / 占有離脱物横領）, metric（`damage_thousand_yen` = 被害額 / `recovered_thousand_yen` = 回復額 / `cash_damage_thousand_yen`・`cash_recovered_thousand_yen` = うち現金。**単位は千円**）, value, edition（`R07` = 2021–2025 年 / `R05` = 2019–2023 年 / `R02` = 2016–2020 年）, table_no（52）, source（`npa_hanzai_tokei`）。420 行、2016–2025 年。**重複年（2019・2020・2021–2023 年）は年版ごとの行を両方持つ**（値は全セル一致。使う側で年版を選ぶ）。被害額は被害発生時の時価、回復額は検挙した事件の分だけ（表の注）。総数 = 6 罪種の和、3 年版の重複年の一致、被害額 ÷ 1 件当たりの被害額 = 同じ年版の表 3 の認知件数（強盗 A-b・窃盗 C・**詐欺 D-a**）が通ったときだけ書く（npa の stage が先に要る）。「1 件当たりの被害額」は入れていない。2015 年以前は無い。mart には載せない |
| `staged/npa/tokushu_sagi` | year×series×metric×damage_basis | iso3, year, series（`total` = 特殊詐欺 / `oreore` / `yochokin` 預貯金詐欺（2020–）/ `kakuu_ryokin` 架空料金請求詐欺 / `kanpukin` 還付金詐欺（2006–）/ `yushi_hoshokin` 融資保証金詐欺 / `kinyu_shohin` 金融商品詐欺・`gamble`・`kosai_assen` 交際あっせん詐欺・`other` その他の特殊詐欺（2010–）/ `cash_card_theft` キャッシュカード詐欺盗（2018–）。他は 2004–）, series_label, metric（`recognized_cases` / `recognized_cases_completed` = うち既遂 / `damage_yen` = 被害総額（円）/ `cleared_cases` / `arrested_persons`）, damage_basis（`damage_yen` だけ: `effective` = 実質的な被害総額（ATM から引き出された額を加えた額）/ `completed_only` = 既遂のみ / `gross` = 実質的な被害総額の集計が始まる前の年。他の指標は NULL）, value, scheme（`r07` = 令和 7 年までの整理）, edition（`2025` = 令和 7 年・確定値）, table_no（資料の節の番号）, source（`npa_tokushu_sagi`）。946 行、2004–2025 年、全部確定値。**SNS 型投資・ロマンス詐欺を含まない**。罪名は詐欺のほか恐喝と窃盗（キャッシュカード詐欺盗）、還付金詐欺は電子計算機使用詐欺を含む（資料の注）。**手口の数は年で増える**（2004 年 3 → 2006 年 4 → 2010 年 8 → 2018 年 9 → 2020 年 10。総数 = その年にある手口の和）。**`damage_yen` は 系列 × 年 に 2 行ある年がある**（2024・2025 年の `completed_only` と `effective`）ので damage_basis を必ず指定する。総数の被害総額は 2009 年まで `gross`、2010 年から `effective`。「-」は NULL（4 手口の 2010 年の検挙件数・検挙人員）。令和 6 年・確定値（訂正後）と重複する 883 セルが一致したときだけ書く。表 3 の D-a 詐欺・表 6 の手口とは別の括りで、対応づけない。mart には載せない |
| `staged/npa/sns_sagi` | year×series×metric | 列は tokushu_sagi と同じ。series = `sns_investment`（SNS 型投資詐欺）/ `sns_romance`（SNS 型ロマンス詐欺）、scheme = `r08`、edition = `2026H1`（令和 8 年上半期の資料の年次の表。**読むのは 2025 年までの確定値で、暫定値の 2026 年は入らない**）。30 行、2023–2025 年。被害総額は `effective` だけ。2023 年の検挙件数・検挙人員は NULL（集計は 2024 年から。組織的犯罪処罰法違反を含む）。**2023 年のロマンス詐欺は相手方が外国人又は海外居住者を名乗ったものだけが対象**（資料の注）。`tokushu_sagi` の総数には入っていない（資料の総数 − この 2 系列 = `tokushu_sagi` の総数、を全年・全指標で確かめてから書く）。mart には載せない |
| `staged/estat/nyukan_short_stay` | year×bin | iso3, year, bin（滞在期間の階級: `le_5d` / `le_10d` / `le_15d` / `le_20d` / `le_1m` / `le_2m` / `le_3m` / `le_6m` / `le_1y` / `le_2y` / `le_3y` / `le_5y` / `le_10y` / `gt_10y` / `unknown` = 不詳）, bin_label（表の見出しを NFKC・空白除去したもの: `5日以内` … `10年を超える` / `不詳`）, departures（その年に出国した短期滞在者の人数）, total（その年の総数。全行に同じ値）, file, source（`estat_nyukan`）。2012–2021 年、150 行（10 年 × 15）。**表の「総数」の行だけ**（国籍・地域別は読まない）。再入国許可による出国者を含まない（2017 年の年報から注に「みなし再入国」が加わる）。階級の和（不詳を含む）= 総数、シート名の年 = 年報の年、の検算を通った年だけ書く（照合できる別の表は無い）。**2022 年以降の年報にはこの表が無い**。分析は `nyukan.check_years` で 10 年の連続を確かめてから使う。mart には載せない |
| `staged/npa/hakusho_h30_chian` | year×option | iso3, year（2004 / 2006 / 2012 / 2017）, option（表の文言から「（％）」「（注）」を除いたもの: よくなったと思う / どちらかといえばよくなったと思う / どちらかと言えば悪くなったと思う / 悪くなったと思う / どちらともいえない / わからない）, share_pct（「-」= 選択肢なしは NULL: 2012・2017 年の「どちらともいえない」）, source（`npa_hakusho_h30`）。24 行。手入力表の照合用で、分析は `chian_perception` を使う。mart には載せない |
| `staged/survey/chian_perception` | series×survey_year | iso3, year（= survey_year）, series（`cao_interview` / `cao_mail` / `npa_internet`）, survey_year（調査開始月の暦年）, survey_period, mode, population, n（有効回収数）, better_total, better, somewhat_better, worse_total, somewhat_worse, worse, neither, dont_know, no_answer（%。空欄は NULL）, source_title, source_url, verified, note, source（`survey_chian_manual`）。10 行。**手入力表**（`survey_chian.csv`）の行そのまま。**2021 年は cao_mail と npa_internet の 2 行があるので、year だけでは一意でない**。`cao_interview` の選択肢別 6 列が警察白書 図表特-34 と完全一致したときだけ書く（raw が無い・不一致なら書かない）。小計（`*_total`）は公表値で、選択肢の和と 0.1 ずれる行がある。`npa_internet` は小計だけ。mart には載せない |
| `staged/survey/chian_reasons` | survey_year×reason_label | iso3, year（= survey_year）, survey_year, base_n（「悪くなった」と答えた人数）, reason_label（選択肢の文言のまま）, share_pct（複数回答）, rank_note, source_title, source_url, verified, source（`survey_chian_manual`）。3 行（2004・2006・2012 年）。**手入力表**（`survey_chian_reasons.csv`）。**機械照合の対象外**（検証だけで書く）。選択肢の文言が回で違うので系列として接続しない。mart には載せない |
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
- 治安の認識（H6）の系列は調査が違えばつながない: 内閣府は 2012 年から「どちらともいえない」が無く、2017 年から 18 歳以上、2021 年は調査方法が違う（`cao_mail`）。警察庁（`npa_internet`）は 2021 年開始で 2021 年は参考値、インターネット調査・15 歳以上で、内閣府の水準と直接比べない。report では series を分けて示し、調査方法と母集団を書く。
- 内閣府の世論調査サイト（survey.gov-online.go.jp）は既定の UA に 403。UA の例外は設けない（手入力表で扱う。詳細は `design/data-sources.md`）。
