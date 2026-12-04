# theme: crime-japan
設計: `design/themes/crime-japan.md`。採用済みソース（2026-11-29）: 警察庁 犯罪統計書（表 3、年次別 外国人、表 45 年齢・性別。2026-12-01 に表 5・6 窃盗／詐欺 手口別を追加、R6 用）、法務省 犯罪白書 資料 1-1・1-2、e-Stat 人口推計（全国の総人口・日本人人口、年齢各歳 × 男女別、都道府県別）、e-Stat 在留外国人統計（全国総数、年齢 × 男女別、都道府県別、在留資格 × 性別 × 年齢）、警察庁 組織犯罪の情勢 図表 3-10、警察白書 令和 8 年版 図表 4-10、e-Stat 出入国管理統計 年報「出国外国人の滞在期間（短期滞在者）」（2012–2021 年）、治安に関する世論調査・アンケートの手入力表（内閣府・警察庁）と照合用の警察白書 平成 30 年版 図表特-34、警察庁 犯罪統計書 表 52（財物被害額及び被害回復額、2016–2025 年。2026-12-01、R6b 用）、警察庁「特殊詐欺の認知・検挙状況等について」統計データ（特殊詐欺の総数・手口別 2004–2025 年、SNS 型投資・ロマンス詐欺 2023–2025 年。2026-12-01、R6b 用）。一覧と staged・mart の表は `themes/crime-japan/CLAUDE.md`、各ソースの URL・ライセンス・取得の記録は `design/data-sources.md` を正とする。
```bash
uv run socioscope themes                    # crime-japan が出る
uv run socioscope run crime-japan fetch     # 手入力表を除く上のソースの raw を data/raw/crime-japan/<source>/ へ（raw にあるものは取り直さない）。ローカルで実行する
uv run socioscope run crime-japan stage     # → data/staged/{npa,moj,estat,survey}/*.parquet（照合が通らない表は書かない）
uv run socioscope run crime-japan mart      # → data/marts/crime_japan_panel.parquet
```
- fetch はローカルの回線で実行する。法務省の白書サイト（hakusyo1.moj.go.jp）はクラウドの回線から 403 になる（UA の偽装はしない）。
- 内閣府の世論調査サイト（survey.gov-online.go.jp）は既定の UA に 403 を返すので取得しない。世論調査・アンケートの値はパッケージ内の手入力表（`src/theme_crime_japan/survey_chian.csv`・`survey_chian_reasons.csv`）を stage が検証して使う。
- 取得はサイトに負荷をかけないよう間隔を空けて行う（採用時の取得の間隔は `design/data-sources.md` の各記録にある）。

出典（いずれも加工して作成。各ソースの出典表記と利用条件の詳細は `design/data-sources.md`）:
- 警察庁「犯罪統計書」「組織犯罪の情勢」「警察白書」「特殊詐欺の認知・検挙状況等について」、警察庁「治安に関するアンケート調査」（「犯罪情勢」）: 出典：警察庁ウェブサイト（PDL1.0）
- 法務省「犯罪白書」: 出典：法務省ウェブサイト（PDL1.0）
- 総務省統計局「人口推計」、出入国在留管理庁「在留外国人統計」「出入国管理統計」: 出典：政府統計の総合窓口(e-Stat)（政府標準利用規約 2.0）
- 内閣府「治安に関する世論調査」: 出典：内閣府世論調査（各調査の名称と URL は手入力表の `source_url` 列）（PDL1.0）

## Reports
- [総括（R1〜R5・R2b・R3b）](reports/2026-11-29-summary.md)
- [R1: 刑法犯認知件数の推移と罪種別（H1・H2）](reports/2026-11-29-r1-trend.md)
- [R2: 在留外国人数当たりの外国人の刑法犯検挙人員（H3）](reports/2026-11-29-r2-foreign.md)
- [R2b: 分母に短期滞在者を加えた版、2012–2021 年（探索的）](reports/2026-11-29-r2b-short-stay.md)
- [R3: 日本人との比較と年齢 × 男女の間接標準化（H4）](reports/2026-11-29-r3-standardized.md)
- [R3b: R3 の点検、14 歳の実数と在留資格で分けた標準化（探索的）](reports/2026-11-29-r3b-status-split.md)
- [R4: 都道府県 × 年パネル（H5）](reports/2026-11-29-r4-prefecture.md)
- [R5: 治安の認識と件数の 10 年の増減（H6）](reports/2026-11-29-r5-perception.md)
- [R6: 2019 年の水準に戻った・上回ったのは、どの罪種・手口か（探索的）](reports/2026-12-01-r6-trend-change.md)
- [R6b: 詐欺の認知件数の増加は、特殊詐欺・SNS 型投資・ロマンス詐欺の統計とどう並ぶか（探索的）](reports/2026-12-01-r6b-fraud-series.md)
