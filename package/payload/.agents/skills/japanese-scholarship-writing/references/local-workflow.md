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

対象がディレクトリの場合、`奨学金応募文章・共通素材DB*.md` を検索し、ファイル名の日付（`YYYY-MM-DD`）が最も新しいファイル（同日時は更新時刻が新しいもの）を自動採用する。

---

## 3. 同梱スクリプト一覧（単一正本：`scripts/`）

| スクリプト | 主な用途 | 依存 |
| --- | --- | --- |
| `resolve_material_db.py` | 最新素材DBのパス・SHA-256・メタ情報取得 | Python 3.10+ 標準ライブラリのみ |
| `init_application.py` | `applications/<case>/` 案件フォルダと作業台帳の初期化 | Python 3.10+ 標準ライブラリのみ |
| `draft_audit.py` | `audit`（文字数・引用・AI注記・AI目線・防衛的AI語・PII/NG語・`yomiyasu` lint）と `compare`（確度回帰検査） | Python 3.10+ 標準ライブラリのみ |
| `build_docx.py` | 書式ベースライン JSON に基づき Markdown から Word（`.docx`）を生成 | `python-docx` |
| `validate_artifacts.py` | `.docx` の OOXML 構造検査（A4・PAGEフィールド・必須セクション・未確定マーカー・MD同期文字数比） | Python 3.10+ 標準ライブラリのみ |
| `start_application.py` | 対話型／CLI起動ランチャー（`START_APPLICATION.bat` から呼出、Antigravity主担当＋Codexセカンドオピニオン） | Python 3.10+ 標準ライブラリのみ |
| `prepare_review_round.py` | 独立6工程レビュー／クロスエージェント査読の `HANDOFF.md`・`REVIEW_CONTEXT.json`・`ANTIGRAVITY_SWARM_PROMPT.txt` 生成 | Python 3.10+ 標準ライブラリのみ |

Windows 環境では日本語パス・UTF-8出力を扱うため、コマンド実行時は `python -B -X utf8 <script> ...` を `pathlib` ベースのまま直接呼び出す。`python` が見つからない場合のみ `py -3` 等を試す。

---

## 4. Word / PDF の扱い

- `build_docx.py` は書式ベースライン JSON（`assets/format-baselines/showa-ikeda.json`・`rikokei.json`・`standard.json`）を読み込んで `.docx` を決定論的に構築する。
- `validate_artifacts.py` は `.docx` を ZIP/XML として直接検査し、表紙の `［要記入］`（WARN）と本文の未確定マーカー（FAIL）を分離して判定する。
- 現在の環境に LibreOffice（`soffice`）や Word COM（`pywin32`）がない場合、Python だけで PDF を自動レンダリングしたかのように報告してはならない。`.docx` 生成＋OOXML構造検査までを完了報告とし、Word上での最終目視・PDF出力が必要であることを明記する。
