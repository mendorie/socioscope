# theme: crime-japan
設計: `design/themes/crime-japan.md`。採用済みソース: 警察庁 犯罪統計書（表 3、年次別 外国人。平成 17 年版と平成 23〜令和 7 年版）。ほかは候補（設計書の「データ候補」、`design/data-sources.md`）。
```bash
uv run socioscope themes                    # crime-japan が出る
uv run socioscope run crime-japan fetch     # npa.go.jp から Excel 20 件（24.7 MB。raw にあるものは取り直さない）→ data/raw/crime-japan/npa_hanzai_tokei/
uv run socioscope run crime-japan stage     # → data/staged/npa/hanzai_tokei_offenses.parquet, hanzai_tokei_foreign.parquet
uv run socioscope run crime-japan mart      # → data/marts/crime_japan_panel.parquet
```
出典: 警察庁ウェブサイト「犯罪統計書」（https://www.npa.go.jp/publications/statistics/sousa/year.html）を加工して作成（PDL1.0）。
