# themes/gengoka-trend
設計（問い・事前登録仮説 H1〜H5・用語と数え方・判定基準）: `design/themes/gengoka-trend.md`。規約: root `CLAUDE.md`、`.claude/rules/themes.md`。
データソースの調査記録: `design/data-sources.md`（候補表の gengoka-trend 行）。採用済み: 国立国会図書館サーチ API（図書 = 指標 B、雑誌記事索引 = 指標 A。2026-12-13）、Google Trends の検索指数（指標 S。著者が画面から保存した CSV のみ、自動取得はしない。2026-12-14）。未実装: 国会会議録の発言検索（指標 D）。不採用: CiNii Research、Wikimedia Pageviews。
第 2 段（設計書「第 2 段: 背景の仮説」B1〜B3。2026-12-15 に取得・stage を実装）: 図書の 4 語と、書誌の追加項目（雑誌名・NDLC・刊行月・出版者）。第 1 段の定数・表とは別に置く。
第 3 段（設計書「第 3 段: 前後の語の探索」。2026-12-15 に取得・stage を実装。仮説なし・判定しない）: 図書の 12 語。`STAGE3_*` の定数と `stage3_*` の表に置き、`record_details` には入れない。
第 4 段（設計書「第 4 段: 『速く・短く・分かりやすく』の語と、それに対抗する語の探索」。2026-12-19 に取得・stage を実装。仮説なし・判定しない）: 図書の 18 語（表記のゆれごとに検索、33 の表記）と、3 語の雑誌記事。`STAGE4_*` の定数と `stage4_*` の表に置き、`record_details` には入れない。
第 5 段（設計書「第 5 段: 『言語化』『分かりやすさ』を疑う側の語の追加探索」。2026-12-27 に取得・stage を実装。仮説なし・判定しない）: 図書の 8 語（表記のゆれごとに検索、12 の表記）。側の区別・除外の規則は無い。`STAGE5_*` の定数と `stage5_*` の表に置き、`record_details` には入れない。
第 6 段（設計書「第 6 段: 社会的な要因の候補の整理」。2026-12-27 に取得・stage を実装。仮説なし・判定しない）: 図書の 16 語と参考の 1 語「1 on 1」（表記のゆれごとに検索、合わせて 26 の表記）。側の区別・除外の規則は無い。「心理的安全性」は第 3 段と同じ raw を読む。語「1on1」は「1on1」「ワンオンワン」の 2 表記で数え、空白ありの「1 on 1」は別の参考の語（2026-12-28 の事後追加。検索が題名に文字列の無い書誌を大量に返し、14 の年で全件を取れないため）。`STAGE6_*` の定数と `stage6_*` の表に置き、`record_details` には入れない。
第 7 段（設計書「第 7 段: 『言語化』の次に増えそうな語の予想の材料」。2026-12-28。仮説なし・判定しない・予想しない）: 取得・stage・mart の追加は無い。R12（`analysis/a20261228_r12_next.py`）が、第 1〜6 段の題名の表と mart から 17 語を読む。4 語は値を見てから選んだので、増えていることを裏づけに使わない。

## 構成
```
src/theme_gengoka_trend/
  pipeline.py   fetch / stage / mart（Port 経由。I/O はここだけ）。ソースごとに `# ---- <source>` ブロックを足す。
                `build_panel`: long 形式 mart のソート・キー重複検査
  wiring.py     PIPELINE（entry point）。stage 関数の登録と、受け口の CSV を読む `inbox_files`（ファイル I/O はここだけ。
                `Settings().data_dir` の下の `raw/_inbox/gengoka-trend/google_trends/*.csv` を fetch に `manual` として渡す）
  terms.py      対象語の数え方の純粋関数。`TARGET`、`EXCLUDED_PREFIXES`（「多言語化」などの除外）、`COMPARISON_TERMS`、
                `counts_as_target(title)`、`preceding_chars(title)`（report の「直前の文字ごとの件数」用）、
                `DIGITS`・`counts_unless_preceded_by(title, term, excluded)`（第 4 段の「1分で」「3分で」: 直前が数字なら数えない）
  ndl.py        国立国会図書館サーチ API（SRU）の純粋変換。`CORPORA`（books = 図書・NDL 蔵書 / articles = 雑誌記事索引）、
                `TERMS`、`YEARS`（2000〜2025）、`url` / `raw_name`（年は年月日で書く。500 件超の年は月に分ける）、
                `parse`（本題名・出版年・NDC の版と記号・言語。著者は読まない。fail-closed）、`complete` / `merge_months`
                （全件が入っているか、月の和 = 年の件数）、`hit_rows`（本題名で数え直す）、`panel_rows`。
                第 2 段: `STAGE2_TERMS` / `STAGE2_TERM_KEYS`（図書の 4 語。`TERMS` / `TERM_KEYS` には足さない）、
                第 3 段: `STAGE3_TERMS` / `STAGE3_TERM_KEYS`（図書の 12 語。除外の規則なし。「自己肯定感」「メタ認知」は
                第 1 段の比較語と同じ鍵 = 同じ raw を読む。`DETAIL_SCOPE` には足さない）。
                第 4 段: `STAGE4_GROUPS`（側 tsutaeru / taikou / mitei → 語）/ `STAGE4_TERMS`（18 語）/ `STAGE4_GROUP_OF` /
                `STAGE4_VARIANTS`（語 → 検索に投げる表記）/ `STAGE4_TERM_KEYS`（表記 → raw の鍵。「伝え方」は第 2 段と
                同じ鍵 = 同じ raw）/ `STAGE4_NO_DIGIT_BEFORE` / `STAGE4_ARTICLE_TERMS`（雑誌記事も取る 3 語）/
                `STAGE4_SCOPE`（資料群×語）/ `STAGE4_SEARCHES`（資料群×語×表記 = 38）、`stage4_row`（表記の行に語・側・
                表記の列を付ける）、`stage4_term_rows`（表記をまとめた語の単位。同じ年の同じ書誌は 1 回。第 5 段も使う）。
                第 5 段: `STAGE5_TERMS`（図書の 8 語）/ `STAGE5_VARIANTS`（語 → 検索に投げる表記）/ `STAGE5_TERM_KEYS`
                （表記 → raw の鍵。第 1〜4 段のどの鍵とも重ならない = 同じ raw を読む語は無い）/ `STAGE5_SCOPE`
                （資料群×語。図書だけ）/ `STAGE5_SEARCHES`（資料群×語×表記 = 12）、`stage5_row`（表記の行に語・表記の
                列を付ける。側の列は無い）。除外の規則なし（本題名に表記の文字列があれば counted）。
                第 6 段: `STAGE6_TERMS`（図書の 16 語）/ `STAGE6_REFERENCE_TERMS`（参考の語「1 on 1」。語「1on1」の表記
                には入れない。`STAGE6_TERMS` にも入らない）/ `STAGE6_VARIANTS`（16 語 ＋ 参考の語）/ `STAGE6_TERM_KEYS`（「心理的安全性」は
                第 3 段と同じ鍵 = 同じ raw。ほかは第 1〜5 段のどの鍵とも重ならない）/ `STAGE6_SCOPE`（図書だけ。16 語の後に参考の語）/
                `STAGE6_SEARCHES`（資料群×語×表記 = 26）、`stage6_row`（形は `stage5_row` と同じ）。
                `STAGE6_FOLDED`（英数字を含む第 6 段の表記: 1on1・1 on 1・SNS・生成AI・ChatGPT）は、題名との照合
                （in_title・counted・preceding_chars）だけ `fold`（NFKC ＋ casefold）を通し、全角半角・大文字小文字を
                区別しない。`title` の列は元のまま。第 1〜5 段の語と、第 6 段のほかの表記は文字列そのままで照合する。
                `DETAIL_SCOPE`（追加項目を読む検索）、`parse_details`（雑誌名・NDLC・刊行の日付・出版者・issued。
                著者は読まない。応答の検査は `parse` と同じ）、`pick_date`（「年.月」の形を優先）、`detail_rows`
  trends.py     Google Trends の CSV の純粋変換（HTTP なし）。`SOURCE`（google_trends）、`LICENSE`（帰属表示つき）、
                `CONDITIONS_URL`（保存時の条件の記録。取得には使わない）、`file_info`（ファイル名 → 地域・期間の始まり・
                保存時刻。JP 以外はエラー）、`parse`（fail-closed）、`monthly_rows`（staged の行。ファイル名と中身の照合、
                `partial`）、`panel_rows`（partial の月を除く）
  public_stats.py  公的統計などの手入力表（`data_manual/stage6_public_stats.csv`）の純粋変換。`load_rows(bytes)`（Pydantic で検査、
                fail-closed）、`segments`（年の欠け・定義の変更で線を切る）。ファイルは R11 の `main` が読む。mart には入れない
  testing.py    テスト用: 実物と同じ形の SRU 応答を組み立てる `record` / `response`（NDLC・複数の date / issued・出版者・雑誌名も足せる）、Trends の CSV を組み立てる `trends_csv`
  <source>.py   （予定）kokkai.py 会議録の発言
  analysis/     report 用スクリプト（決定的、1 report 1 ファイル）
queries/        DuckDB 用 SQL（? バインド）
reports/        <yyyy-mm-dd>-<slug>.md ＋ figures/
tests/          Fake による状態テスト
```

## テーブル
| name | 粒度 | 列 |
|---|---|---|
| `staged/ndl/title_hits` | API が返した書誌 1 件（corpus×term×year×bib_id） | corpus, term, year, bib_id, title（本題名）, issued, date_precision（year / month_or_finer）, ndc_edition, ndc, ndc2, language, in_title, counted（設計書の数え方で数えたか）, preceding_chars, source |
| `staged/ndl/queries` | corpus×term×year | api_hits（API の件数）, in_title（本題名に語がある件数）, counted（数えた件数）, source |
| `staged/ndl/totals` | corpus×year | total（題名条件なしの総数 = 分母）, source |
| `staged/ndl/stage2_title_hits` | 第 2 段: 図書の 4 語（語彙力・伝え方・話し方・文章術）について API が返した書誌 1 件 | `title_hits` と同じ列（数え方は比較語と同じ: 本題名に文字列があれば counted） |
| `staged/ndl/stage2_queries` | 第 2 段: 図書 × 4 語 × year | `queries` と同じ列。分母は `totals` の books を使う |
| `staged/ndl/stage3_title_hits` | 第 3 段: 図書の 12 語（自己肯定感・自己効力感・マインドフルネス・レジリエンス・心理的安全性・傾聴・意思決定・解像度・メタ認知・構造化・抽象化・自己理解）について API が返した書誌 1 件 | `title_hits` と同じ列（`ndc2` で NDC 2 桁の内訳を見る。除外の規則なし: 本題名に文字列があれば counted）。「自己肯定感」「メタ認知」の行は `title_hits` の books の行と同じ書誌 |
| `staged/ndl/stage3_queries` | 第 3 段: 図書 × 12 語 × year | `queries` と同じ列。分母は `totals` の books を使う |
| `staged/ndl/stage4_title_hits` | 第 4 段: 表記ごとの検索が返した書誌 1 件（corpus×term×variant×year×bib_id）。図書の 18 語と、雑誌記事の 3 語（ネガティブ・ケイパビリティ・ファスト教養・タイパ） | corpus, term（語）, term_group（tsutaeru / taikou / mitei）, variant（検索した表記）, あとは `title_hits` と同じ列（in_title・counted・preceding_chars はその表記について。「1分で」「3分で」の表記は直前が数字なら counted = false）。同じ書誌が 1 つの語の複数の表記の行に出るので、語の単位で数えるときは bib_id で重複を除く。「伝え方」の行は `stage2_title_hits` と同じ書誌 |
| `staged/ndl/stage4_queries` | 第 4 段: corpus×term×variant×year | corpus, term, term_group, variant, あとは `queries` と同じ列（表記ごとの件数。語の合計は表記の和ではない）。分母は `totals` を使う。ある年に 1 つでも表記が欠ける語は、その年の全部の表記を入れない |
| `staged/ndl/stage5_title_hits` | 第 5 段: 表記ごとの検索が返した書誌 1 件（corpus×term×variant×year×bib_id）。図書の 8 語（わかったつもり・わからなさ・言葉にならない・聞く力・沈黙・待つ・急がない・考え続ける） | corpus（books だけ）, term（語）, variant（検索した表記）, あとは `title_hits` と同じ列（in_title・counted・preceding_chars はその表記について。除外の規則なし: 本題名に表記の文字列があれば counted）。`term_group` の列は無い。同じ書誌が 1 つの語の複数の表記の行に出るので、語の単位で数えるときは bib_id で重複を除く。1 件も書誌が無い間は表を作らない |
| `staged/ndl/stage5_queries` | 第 5 段: corpus×term×variant×year | corpus, term, variant, あとは `queries` と同じ列（表記ごとの件数。語の合計は表記の和ではない）。分母は `totals` の books を使う。ある年に 1 つでも表記が欠ける語は、その年の全部の表記を入れない |
| `staged/ndl/stage6_title_hits` | 第 6 段: 表記ごとの検索が返した書誌 1 件（corpus×term×variant×year×bib_id）。図書の 16 語（1on1・フィードバック・テレワーク・心理的安全性・推し・SNS・発信力・感想・コミュニケーション能力・自己分析・説明力・伝わらない・自己責任・能力主義・生成AI・プロンプト）と、参考の語「1 on 1」（term = variant = 「1 on 1」。全件を取れた 12 の年だけ） | `stage5_title_hits` と同じ列（corpus は books だけ、`term_group` は無い）。英数字を含む表記（`STAGE6_FOLDED`）の in_title・counted・preceding_chars は全角半角・大文字小文字を区別しない照合の結果。語の単位で数えるときは bib_id で重複を除く。「心理的安全性」の行は `stage3_title_hits` と同じ書誌 |
| `staged/ndl/stage6_queries` | 第 6 段: corpus×term×variant×year | `stage5_queries` と同じ列。分母は `totals` の books を使う。ある年に 1 つでも表記が欠ける語は、その年の全部の表記を入れない |
| `staged/ndl/record_details` | 書誌 × 検索（corpus×term×year×bib_id。`title_hits`（term = 言語化）・`stage2_title_hits` と 1 対 1 で結合できる） | corpus, term, year, bib_id, publication_name（雑誌名。図書は null）, ndlc（NDLC の記号）, date_raw（`dcterms:date`。複数あれば「年.月」の形で月が 1〜12 の最初のもの、無ければ最初のもの）, pub_year, pub_month（「年.月」の形のときだけ。ほかは null）, publisher（出版者 = 団体名。著者は読まない）, issued_all（`dcterms:issued` の全部）, source。同じ項目が複数あるときは出現順に重複を除いて `\|` でつなぐ（ndlc・publisher・issued_all・publication_name） |
| `staged/google_trends/monthly` | 月（iso3×year×month×term） | iso3（JPN）, year, month, term（言語化）, value（検索指数 0〜100）, raw_name（元の CSV）, saved_at（ファイル名の保存時刻、分まで）, partial（保存した月 = 月の途中なら true）, source |
| `marts/gengoka_trend_panel` | iso3×year×month×corpus×term×segment×metric×source（long） | iso3, year, month（0 = 年次、1〜12 = 月次）, corpus（books / articles / diet / search / wikipedia）, term（対象語・比較語・第 2 段の 4 語・第 3 段の語・第 4 段の語・第 5 段の語・第 6 段の語。分母の行は空文字）, segment（all / ndc:<2 桁> / ndc:none。第 2 段の 4 語は all だけ。第 3 段・第 4 段・第 5 段・第 6 段の語は図書の NDC の行も持つ）, metric（hits = 本題名で数えた件数 / api_hits = API が返した件数 / total / index。第 4 段・第 5 段・第 6 段の語は表記をまとめ、同じ年の同じ書誌を 1 回だけ数えた数: hits = どれかの表記で数えた書誌、api_hits = API が返した異なる書誌）, value, source |

## 第 2 段の取得と stage（手順）
1. `uv run socioscope run gengoka-trend fetch --only ndl_search`。raw にある第 1 段の 552 本は取り直さず、図書の 4 語 × 26 年（104 回、20 秒間隔で約 35 分。500 件を超えた年は 12 か月に分けて 12 回増える）だけを取る。続けて 3 回失敗したら止まるので、もう一度実行すれば続きから取る。
2. `stage` → `stage2_title_hits`・`stage2_queries`・`record_details`。4 語の raw が無い年・照合（取得した行数 = API の件数、月の和 = 年の件数）が通らない年は表に入れず、`skipped` に出る。`record_details` の「言語化」の分は第 1 段の raw だけでできる。
3. `mart`（`--only` は付けない）。パネルに 4 語の `api_hits`・`hits`（corpus = books、segment = all）が入る。第 1 段の行は変わらない。
4. 第 2 段の値（雑誌名・NDLC・刊行月・出版者、4 語の年別の件数）は、R5〜R7 の分析が事前登録の基準で初めて見る。実装・照合で確かめるのは行数・欠損の数・一致の数だけ。

## 第 3 段の取得と stage（手順）
1. `uv run socioscope run gengoka-trend fetch --only ndl_search`。raw にあるもの（第 1 段・第 2 段、「自己肯定感」「メタ認知」の図書）は取り直さず、残りの 10 語 × 26 年（260 回、20 秒間隔で約 87 分。500 件を超えた年は 12 回増える）だけを取る。
2. `stage` → `stage3_title_hits`・`stage3_queries`。raw が無い年・照合が通らない年は表に入れず、`skipped` に出る。10 語の raw が無い間も、第 1 段の raw を共有する 2 語の分（52 行）だけは表に入る。`record_details` には第 3 段の語を入れない（R5〜R7 の入力を変えない）。
3. `mart`（`--only` は付けない）。第 1 段に無い 10 語の `api_hits`・`hits`（corpus = books、segment = all）と NDC の綱別（`ndc:NN` / `ndc:none`）の `hits` が入る。「自己肯定感」「メタ認知」は第 1 段の行が同じキー・同じ値で既にあるので足さない。既存の行は変わらない。

## 第 4 段の取得と stage（手順）
1. `uv run socioscope run gengoka-trend fetch --only ndl_search`。raw にあるもの（第 1〜3 段。「伝え方」の図書は第 2 段の raw）は取り直さず、残りの 37 の検索（図書 32 表記 ＋ 雑誌記事 5 表記）× 26 年（962 回、20 秒間隔で約 5.3 時間。500 件を超えた年は 12 回ずつ増える）だけを取る。1 つの検索の 26 年を取り終えてから次の検索へ進む（途中で止まっても、取り終えた語は stage できる）。
2. `stage` → `stage4_title_hits`・`stage4_queries`。raw が無い・照合が通らない表記があると、その語のその年は全部の表記を表に入れず、`skipped` に出る。`record_details` には入れない。
3. `mart`（`--only` は付けない）。第 4 段の 17 語（「伝え方」以外）の `api_hits`・`hits`（図書は segment = all と NDC の綱別、雑誌記事の 3 語は all だけ）が入る。「伝え方」は第 2 段の行（all だけ）が既にあるので何も足さない（NDC の内訳は `stage4_title_hits` から数える）。既存の行は変わらない。
4. 表記ごとの内訳は `stage4_queries`、のべの行数と異なる書誌の数（年をまたぐ重複）は `stage4_title_hits` の bib_id から数える。

## 第 5 段の取得と stage（手順）
1. `uv run socioscope run gengoka-trend fetch --only ndl_search`。raw にあるもの（第 1〜4 段）は取り直さず、図書の 12 の検索（8 語の表記）× 26 年（312 回、20 秒間隔で約 1.7 時間。500 件を超えた年は 12 回ずつ増える）だけを取る。第 4 段の検索の後に、1 つの検索の 26 年を取り終えてから次の検索へ進む（途中で止まっても、取り終えた語は stage できる）。第 1〜4 段と同じ raw を読む語は無い。
2. `stage` → `stage5_title_hits`・`stage5_queries`。raw が無い・照合が通らない表記があると、その語のその年は全部の表記を表に入れず、`skipped` に出る。`record_details` には入れない。raw が 1 本も無い間は第 5 段の表を作らず、第 1〜4 段の表は変わらない。
3. `mart`（`--only` は付けない）。第 5 段の 8 語の `api_hits`・`hits`（corpus = books、segment = all と NDC の綱別 `ndc:NN` / `ndc:none`）が入る。数え方は第 4 段と同じ（表記をまとめ、同じ年の同じ書誌を 1 回）。既存の行は変わらない。
4. 表記ごとの内訳は `stage5_queries`、のべの行数と異なる書誌の数（年をまたぐ重複）は `stage5_title_hits` の bib_id から数える。文学・漫画を除いた版（NDC の綱 90〜99・72 と NDC の無い書誌を除く）は mart の `ndc:NN` / `ndc:none` の行か `stage5_title_hits` の `ndc2` から分析で作る（stage・mart は除かない）。設計書の「題名の規則」（「罠」「罪」などを含む題名の数）は第 4 段までの表の題名を分析で数えるもので、取得・stage・mart には入っていない。

## 第 6 段の取得と stage（手順）
1. `uv run socioscope run gengoka-trend fetch --only ndl_search`。raw にあるもの（第 1〜5 段。「心理的安全性」は第 3 段の raw）は取り直さず、残りの 25 の検索 × 26 年（650 回、20 秒間隔で約 3.6 時間。500 件を超えた年は 12 回ずつ増える。実績は「1 on 1」の 20 の年で 240 回）だけを取る。第 5 段の検索の後に、1 つの検索の 26 年を取り終えてから次の検索へ進む。
2. `stage` → `stage6_title_hits`・`stage6_queries`。raw が無い・照合が通らない表記があると、その語のその年は全部の表記を表に入れず、`skipped` に出る。参考の語「1 on 1」は 1 か月で 500 件を超える 14 の年が `skipped` に出て表に入らない（取り直しても同じ。語「1on1」には影響しない）。`record_details` には入れない。25 の検索の raw が無い間も、第 3 段の raw を読む「心理的安全性」の分だけは表に入る。第 1〜5 段の表は変わらない。
3. `mart`（`--only` は付けない）。第 6 段の 15 語（「心理的安全性」以外）と参考の語「1 on 1」（取れた年だけ）の `api_hits`・`hits`（corpus = books、segment = all と NDC の綱別）が入る。数え方は第 4 段・第 5 段と同じ（表記をまとめ、同じ年の同じ書誌を 1 回）。「心理的安全性」は第 3 段の行が同じキー・同じ値で既にあるので足さない。既存の行は変わらない。
4. 表記ごとの内訳は `stage6_queries`、のべの行数と異なる書誌の数は `stage6_title_hits` の bib_id から数える。文学・漫画・NDC なしを除いた版、立ち上がりの年、「言語化」の題名との重なりは分析で作る（stage・mart には入っていない）。

## Google Trends の CSV の受け口（手順）
1. 著者が画面から CSV を保存する（地域 = 日本、期間 = 2004 年〜現在、ウェブ検索、語 = 「言語化」1 つ）。ファイル名は変えない（`time_series_JP_<期間の始まり>_<保存時刻>.csv`。地域と保存時刻をここから読む）。
2. `data/raw/_inbox/gengoka-trend/google_trends/` に置く（`.gitignore` の `data/raw/**` で git 管理外）。
3. `uv run socioscope run gengoka-trend fetch --only google_trends`。検査が通った CSV だけが `data/raw/gengoka-trend/google_trends/` に入り、manifest に sha256 と条件の URL が残る。HTTP のリクエストは出ない。通らないものは `skipped` に理由が出る。同じ名前が raw にあれば入れ直さない。
4. `stage --only google_trends` → `mart`（`mart` は `--only` を付けない。付けるとパネルがそのソースの行だけになる）。

## テーマ固有の規約
- 検索指数は保存のたびに値が動く。raw に CSV が複数あるとき、stage は保存時刻が最も新しい 1 つだけを使い（使わなかったものは `note` に出る）、複数の CSV の値を混ぜない。保存した月は月の途中の値なので staged で `partial = true` とし、mart には入れない。mart には 2026 年の月も入るので、期間は分析側で設計書に合わせて絞る。
- Google Trends の値を使う report・記事には帰属表示「Data source: Google Trends (https://www.google.com/trends)」を付ける。raw の CSV はコミットしない。自動取得のコードを足さない。
- 件数（`hits`）と総数（`total`）は別の行で持つ。比率は分析で計算し、分子と分母を必ず併記する。
- 「多言語化」などは `terms.EXCLUDED_PREFIXES` で除外する。除外規則・比較語・基準期・判定基準は設計書で固定済みで、変えるときは設計書に「事後追加」と書く。
- 第 1 段の成果（`ndl.TERMS`・`TERM_KEYS`、`title_hits`・`queries`・`totals`、mart の第 1 段の行、R1〜R4 の出力）は変えない。第 2 段は `STAGE2_*` の定数と `stage2_*`・`record_details` の表に置く。第 3 段は `STAGE3_*` の定数と `stage3_*` の表に置き、第 1 段・第 2 段の表と mart の既存の行、R1〜R7 の出力を変えない。第 4 段は `STAGE4_*` の定数と `stage4_*` の表に置き、第 1〜3 段の表と mart の既存の行、R1〜R8 の出力を変えない。第 5 段は `STAGE5_*` の定数と `stage5_*` の表に置き、第 1〜4 段の表と mart の既存の行、R1〜R9 の出力を変えない。第 6 段は `STAGE6_*` の定数と `stage6_*` の表に置き、第 1〜5 段の表と mart の既存の行、R1〜R10 の出力を変えない。R1〜R4 の stdout は、mart の行数と source の一覧を表示する行だけが保存済みのものと違ってよい。
- 2025 年は書誌の登録の遅れがあるので暫定値として扱い、2024 年までの版を併記する。2026 年は使わない。
- 原因は書かない。report では「時期が合う／合わない」とだけ書く（設計書「言えないこと」）。
- 著者・発言者など個人別の集計はしない。集計件数のみ。
- LLM は使わない。
