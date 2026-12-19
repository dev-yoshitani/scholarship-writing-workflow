# Antigravity 主担当 / Codex 併用 ローカル実行ガイド（Local Workflow）

本スキル（`japanese-scholarship-writing`）は、Windows 上の **Antigravity で作成〜独立6工程レビュー〜Wordビルド・検証まで完結できること**を基本とし、必要に応じて **Codex** からも同一構成でセカンドオピニオン確認や執筆ができるように設計されている。

---

## 1. スキル・設定の配置と同期先

ソースリポジトリの `package/install_all.py` により、以下へ同期される。

- **`japanese-scholarship-writing` スキル（3箇所同期）**:
  - ワークスペース: `<workspace>\.agents\skills\japanese-scholarship-writing\`（例：`<SCHOLARSHIP_WORKSPACE>\.agents\skills\japanese-scholarship-writing\`）
  - Antigravity グローバル: `%USERPROFILE%\.gemini\config\skills\japanese-scholarship-writing\`
  - Codex グローバル: `%USERPROFILE%\.codex\skills\japanese-scholarship-writing\`
- **公式 `tsuzuri` スキル（MIT・v1.1.2・3箇所同期）**:
  - `<workspace>\.agents\skills\tsuzuri\` / `%USERPROFILE%\.gemini\config\skills\tsuzuri\` / `%USERPROFILE%\.codex\skills\tsuzuri\`
- **ワークスペース限定配置（`<workspace>\` のみ・グローバル `~/.codex/` 非汚染）**:
  - `START_APPLICATION.bat`（対話型ランチャー入口）
  - `templates\format-baselines\*.json`（書式ベースライン参照用コピー）
  - `.yomiyasu-words\flag-patterns.txt`（カスタムNG/AI目線/防衛的AI語パターン）
  - `.codex\agents\scholarship-verifier.toml`（Codex セカンドオピニオン／独立査読用の読み取り専用エージェント）

`install_all.py` は `.workflow-installed-hashes.json` に配布時ハッシュを記録し、ユーザーが手動編集した `.yomiyasu-words/flag-patterns.txt`・`scholarship-verifier.toml`・`templates/format-baselines/*.json` を次回同期で勝手に上書きしない。

---

## 2. 最新共通素材DBの解決順序

リポジトリには個人情報・素材DB本体を含めず、実行時にスクリプト `scripts/resolve_material_db.py` が次の順でローカルの正本DBを特定する。

1. CLI引数 `--db <パス>`
2. 環境変数 `SCHOLARSHIP_MATERIAL_DB`
3. カレントディレクトリから親階層へ探索した `.scholarship-workflow.json`（`db_path` または `db_dir` / `workspace_root`）
4. `<SCHOLARSHIP_WORKSPACE>\.scholarship-workflow.json`
5. `%USERPROFILE%\.config\scholarship-writing-workflow\config.json`
6. 既定パス `<SCHOLARSHIP_WORKSPACE>`

対象がディレクトリの場合、ファイル名に `共通素材DB` を含む `.md` を検索し、ファイル名の日付（`YYYY-MM-DD`）が最も新しいファイル（同日時は更新時刻が新しいもの）を自動採用する。

同じフォルダに、命名規則に合わない（`共通素材DB` を含まない）のに採用したDBより新しい `.md`（例：`db_2026_12_5.md`）があると、`resolve_material_db.py` は標準エラーに `WARNING` を出し、`--json` の `warnings` にも載せる。日付はファイル名の日付で比べ、日付がなければ更新時刻で比べる。DBらしい名前（`db`・`素材` を含むか日付を含む）だけを対象とし、`AGENTS.md` などの指示ファイルは除く。警告が出たら、どれが最新のDBかを本人に確かめ、`--db` で指定するかファイル名を `奨学金応募文章・共通素材DB（YYYY-MM-DD更新）.md` の形に直してもらう。

---

## 3. 同梱スクリプト一覧（単一正本：`scripts/`）

| スクリプト | 主な用途 | 依存 |
| --- | --- | --- |
| `resolve_material_db.py` | 最新素材DBのパス・SHA-256・メタ情報取得 | Python 3.10+ 標準ライブラリのみ |
| `init_application.py` | `applications/<case>/` 案件フォルダと作業台帳の初期化 | Python 3.10+ 標準ライブラリのみ |
| `draft_audit.py` | `audit`（文字数・引用・AI注記・AI目線・防衛的AI語・PII/NG語・`yomiyasu` lint）と `compare`（確度回帰検査） | pip で導入した `agent-core`（0.2 以上、推奨 0.3） |
| `build_docx.py` | 書式ベースライン JSON に基づき Markdown から Word（`.docx`）を生成 | `python-docx` |
| `validate_artifacts.py` | `.docx` の OOXML 構造検査（A4・PAGEフィールド・必須セクション・未確定マーカー・MD同期文字数比） | Python 3.10+ 標準ライブラリのみ |
| `start_application.py` | 対話型／CLI起動ランチャー（`START_APPLICATION.bat` から呼出、Antigravity主担当＋Codexセカンドオピニオン） | Python 3.10+ 標準ライブラリのみ |
| `prepare_review_round.py` | 独立6工程レビュー／クロスエージェント査読の `HANDOFF.md`・`REVIEW_CONTEXT.json`・`ANTIGRAVITY_SWARM_PROMPT.txt` 生成 | Python 3.10+ 標準ライブラリのみ |

### 3.1 agent-core の導入

スキルには agent-core を同梱しない。監査を実行する Python 環境で、公開タグを指定して導入する。

```powershell
python -m pip install "agent-core @ git+https://github.com/dev-yoshitani/agent-core.git@v0.3.0"
```

ローカルのチェックアウトを使う場合は `python -m pip install -e <agent-core のパス>`。未導入のとき `draft_audit.py` は導入コマンドを示して終了コード 2 で止まる。`--yomiyasu-lint` が使う `yomiyasu_lint.py` も、この agent-core が持つ `writing/vendor/yomiyasu` から解決される。

Windows 環境では日本語パス・UTF-8出力を扱うため、コマンド実行時は `python -B -X utf8 <script> ...` を `pathlib` ベースのまま直接呼び出す。`python` が見つからない場合のみ `py -3` 等を試す。

---

## 4. Word / PDF の扱い

- `build_docx.py` は書式ベースライン JSON（`assets/format-baselines/showa-ikeda.json`・`rikokei.json`・`standard.json`）を読み込んで `.docx` を決定論的に構築する。
- `validate_artifacts.py` は `.docx` を ZIP/XML として直接検査し、表紙の `［要記入］`（WARN）と本文の未確定マーカー（FAIL）を分離して判定する。
- 現在の環境に LibreOffice（`soffice`）や Word COM（`pywin32`）がない場合、Python だけで PDF を自動レンダリングしたかのように報告してはならない。`.docx` 生成＋OOXML構造検査までを完了報告とし、Word上での最終目視・PDF出力が必要であることを明記する。

### 4.1 提出用 Word / PDF の実務チェック（2026-12 昭和池田賞で実際に起きたミス）

`build_docx.py` は簡易版で、表紙・ページ番号付き目次・見出し色・行送りの扱いが提出用には足りない。提出物は `scripts/build_submission_docx.py`（表紙・目次フィールド・梗概・本文・参考文献・AI注記、セクション別ページ番号）で作り、Word がある環境では `scripts/word_export_pdf.ps1`（Word COM で目次を更新し、保存後の .docx から PDF を書き出す）で PDF にする。

```powershell
python -I -X utf8 <skill>\scripts\build_submission_docx.py <draft.md> <cover_info.json> <out.docx>
& <skill>\scripts\word_export_pdf.ps1 -Docx <out.docx> -Pdf <out.pdf>
```

`cover_info.json` には `contest`・`theme`・`subtitle`・`school`・`faculty`・`grade`・`age`・`name`・`ai_note` を入れる。年齢・氏名・AI注記は本人から聞くまで `【要記入】` のままにし、推測で埋めない。

1. **行送り**: 游明朝・游ゴシックは行の高さが大きく、文書グリッドに「行にそろえる」だけだと1行が2マス分になる（12ページの原稿が23ページになった）。本文は行間を固定値（35字×40行なら A4・上下25mm で 17.5pt）にし、見出しは 21pt 程度の固定値にする。
2. **フォントの漏れ**: python-docx の既定テンプレートは既定フォント（docDefaults）とテーマのフォントが Calibri / Cambria 系のままで、目次などの一部に Cambria が混ざった。既定フォント・テーマの major/minor フォント・使う全スタイルを游明朝／游ゴシックに固定し、**PDF に埋め込まれたフォント一覧を必ず確認する**（游明朝・游ゴシックだけであること）。
3. **ページ番号**: 表紙は番号なし、目次はローマ数字（i）、梗概から算用数字の1で始める。セクションを3つに分け、各セクションに `pgNumType`（`lowerRoman` / 既定、`start=1`）を設定する。改ページだけで済ませると通し番号になってしまう。
4. **両端揃えと参考文献**: 本文は両端揃えにする。ただし URL を含む参考文献を両端揃えにすると、URL が次行に送られた行の文字間が大きく開く。参考文献は左揃えにする。
5. **表と改ページ**: 表の見出し行は「次ページでも繰り返す」設定にし、見出し行だけが前ページ末尾に取り残されないよう、見出し行の段落に「次の段落と分離しない」を付ける（全行に付けると表全体が次ページへ送られ、大きな空白ができる）。列幅はラベル（例：「ノーズコーン」「置き場所と確認の強さ」）が折り返さない幅にする。
6. **前置きと例文の分離**: 「たとえば次のようになる。」のような前置きの段落が、例文と別のページに分かれないよう「次の段落と分離しない」を付ける。
7. **見た目の確認**: PDF を全ページ画像にして目で確認する（文字間の間延び・孤立した見出し・空白・折り返し）。テキスト照合だけでは崩れに気づけない。
8. **Word と PDF の一致**: PDF は必ず「保存した .docx」から書き出す。提出用ファイルを差し替えたら `cmp` 等でバイト一致を確認する。
9. **開いているファイル**: 提出用 .docx を本人が Word で開いていると上書きに失敗する（`~$` で始まる一時ファイルが目印）。Word のプロセスを強制終了せず、本人に閉じてもらってから上書きする。片方だけ更新された状態で終わらせない。
10. **昭和池田賞（第46回）の提出条件**: ファイル名は「氏名　昭和池田賞」（全角空白）、上限5MB、Word と PDF の両方を内容一致で提出、締切は 2027年1月31日 23:59（応募フォーム）。表紙は課題と副題・学校名・学部学科専攻・学年・年齢・氏名の7項目（欠落は失格）。課題名は要項の表記どおりに書き、番号を付けない（例：「課題：その他」）。図表・注釈・参考文献一覧は本文字数に含まない。
