# theme: crime-japan
設計: `design/themes/crime-japan.md`。データソースは未採用（候補は設計書の「データ候補」）。
```bash
uv run socioscope themes                    # crime-japan が出る
uv run socioscope run crime-japan fetch     # まだソースが無い旨の note を出すだけ
uv run socioscope run crime-japan stage
uv run socioscope run crime-japan mart      # → data/marts/crime_japan_panel.parquet（ソース採用後）
```
