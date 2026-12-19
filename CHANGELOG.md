# Changelog

## Unreleased

- `SKILL.md` を入口だけにしました（126行・7,277字 → 55行・2,628字）。Mode・Track の表、素材DBの解決、どの参照文書をいつ読むか、優先順位と停止条件だけを残し、Stage 0〜5 の詳細は `references/essay-workflow.md` に一本化しました。環境別アダプタの説明は削りました。
- `short` トラックでは `yomiyasu/SKILL.md` を読まず、`draft_audit.py audit --yomiyasu-lint` の指摘だけを使うようにしました（`references/short-application.md` 5）。書き始める前に読む量は約3.2万字から約1.2万字に減ります。
- スキルに agent-core を同梱しない方針を明記しました。`draft_audit.py` は agent-core がないと導入コマンドを示して終了コード 2 で止まり、`install_all.py` は警告を出します。agent-core を `lib/` に同梱した未公開ビルドの配置物（`lib/agent_core/`・`lib/CORE_COMMIT`・`scripts/_core_path.py`）は、`install_all.py` がバックアップしてから撤去します。
- `resolve_material_db.py` は、命名規則に合わない（`共通素材DB` を含まない）のに採用したDBより新しい `.md`（例：`db_2026_12_5.md`）が同じフォルダにあると警告します（標準エラーと `--json` の `warnings`）。`draft_audit.py --auto-db` も同じ警告を出します。引数と終了コードは変わりません。

## v2.1.1 (2026-12-10)

- 提出用の `.docx` を組み立てる `scripts/build_submission_docx.py`（表紙・目次・セクション別ページ番号・フォント固定）と、Word で目次を更新して PDF を書き出す `scripts/word_export_pdf.ps1` をスキルに戻しました。v2.1.0 の更新で導入先から消えていました。
- `SKILL.md` の Stage 5 と `references/local-workflow.md` の「4.1 提出用 Word / PDF の実務チェック」を戻しました。
- `install_all.py` が、配布物にないファイルを確認なしで削除しないようにしました。手で追加したファイルは残して `[kept]` と表示します。以前の版で配布物から外したファイルと、前回の導入で置いたファイルだけを削除します。

## v2.1.0 (2026-12-07)

- 共通基盤を統合版 Agent Core（`https://github.com/dev-yoshitani/agent-core.git`、`v0.3.0`）へ移行し、`core-lock.json` を公開確定版へ固定しました（原稿監査の下限要件は Agent Core 0.2 以上を維持）。
- README とスキルの導入案内に公開版 Agent Core `v0.3.0` の HTTPS タグ導入手順（およびローカル開発向け editable 手順）を記載し、README にテスト依存（`python-docx`・`PyYAML`・`agent-core`）を明記しました。

## v2.0.1 (2026-11-28)

- **同梱 `tsuzuri` を公式最新版 `v1.1.2`（`MaryCache/tsuzuri`）へ更新**（`SKILL.md` のリファレンス分割、`revise.md`/`read-review.md`・全角句読点チェック追加）。
- **過剰な状態管理・Codex フックの削減（スリム化）**:
  - Antigravity 主担当運用には大げさだった `scholarship_runtime.py`・`intake_audit.py`・`.codex/hooks.json`（4要素 SHA-256 状態管理・`audit-state.json` / `final-review.json`・Codex Stop フック）と `local-loops.md` を削除し、`draft_audit.py` と `validate_artifacts.py` を直接呼び出す簡潔な構成へ整理。
  - `install_all.py` に旧 `.codex/hooks.json` の `scholarship_runtime.py` エントリ自動クリーンアップ（他フックは保持）を追加。
- **Windows バッチファイル修正**: `START_APPLICATION.bat` / `INSTALL_ALL.bat` を CRLF＋フラット `goto` 構造に修正し、`.gitattributes` で CRLF を固定。

## v2.0.0 (2026-11-28)

`lab-report-workflow`（v1.14）の品質保証アーキテクチャを取り込みつつ、**Antigravity 主担当完結 ＋ Codex 任意セカンドオピニオン**へ最適化したメジャーアップデート。

- **公式 MIT `tsuzuri` スキルの同梱と 2段階推敲パイプライン**:
  - `package/payload/.agents/skills/tsuzuri/` を同梱し、`install_all.py` でワークスペース・Antigravity・Codex の 3 箇所へ同期配置。
  - `essay`（長文・懸賞論文）では `tsuzuri`（構造・cold-read、`TSUZURI_NO_GITIGNORE=1`＋一時 `TSUZURI_REGISTRY` で `.gitignore` 非汚染実行）→ `yomiyasu`（当事者文体）→ `draft_audit.py` の順で推敲（`short` は軽量性を維持し `yomiyasu` のみ）。
- **書式ベースライン JSON と OOXML DOCX 構造検証**:
  - `assets/format-baselines/`（`showa-ikeda.json` / `rikokei.json` / `standard.json`）を単一正本化し、`build_docx.py` のハードコードを廃止（`--baseline` 対応）。
  - `scripts/validate_artifacts.py` を新設（標準ライブラリのみ）。A4・PAGEフィールド・必須セクション・表紙 `［要記入］`（WARN）と本文未確定マーカー（FAIL）の分離・MD同期文字数比を検証。
- **対話型ランチャー（Antigravity 主担当）と Codex 独立 Verifier**:
  - `START_APPLICATION.bat` ＋ `scripts/start_application.py` を新設（既定アクション＝Antigravity 一気通貫、`/swarm` 6工程レビュー、局所修正、Codex セカンドオピニオン、Codex 主担当切替に対応しクリップボード自動コピー）。
  - `package/payload/.codex/agents/scholarship-verifier.toml`（読み取り専用・盲検・再委譲禁止・防衛的AI語への逆戻り禁止）を新設。
- **独立 6 工程レビューと `REVIEW_CONTEXT.json`**:
  - `scripts/prepare_review_round.py` に `--review-mode six-stage`・`--stage {1,6}`・`--target {antigravity,codex}` を追加。工程1〜5の盲検保護、`REVIEW_CONTEXT.json` 生成、`ANTIGRAVITY_SWARM_PROMPT.txt` 生成、工程6での変更差分自動検出に対応。
  - 新規リファレンス `six-stage-review.md`・`codex-delegation.md` を追加。
- **インストーラのカスタマイズ保護**:
  - `package/install_all.py` に `.workflow-installed-hashes.json` による手動編集保護（`scholarship-verifier.toml`・`.yomiyasu-words/flag-patterns.txt`・`templates/format-baselines/*.json`）を追加。

## v1.2.0 (2026-11-24)

- **防衛的AI語（「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」）の排除**:
  - `compare_versions` が「`確認できなかった` → `残っていない`」等を無条件に `FAIL` にして防衛的AI語へ逆戻りさせていた問題を解消し、無限定な不在断定を助言用の `WARN` に変更（`共有チャンネル／作業前に見る手順書` のように現場の範囲を明示した表現は `WARN` も出さず `PASS`）。
  - `draft_audit.py`（`ai_perspective.defensive_auditor_ese`）および `.yomiyasu-words/flag-patterns.txt`（`AI防衛語_記録確認` / `AI防衛語_資料読取` / `AI防衛語_履歴追跡` / `AI防衛語_確認範囲`）で審査員にマイナス印象を与える防衛的AI語を明示検出するよう追加。
  - `core-and-voice.md`・`anti-ai-style.md`・`SKILL.md`・管理ブロックへ「防衛的AI語をゼロにする3択ルール」を追記。

## v1.1.0 (2026-11-24)

- **AI目線（外部観察者視点）の排除を強化**、`yomiyasu` との正式連携、`.yomiyasu-words/flag-patterns.txt` の追加。

## v1.0.0 (2026-11-24)

- 初回リリース。`short`/`essay` 統合スキル、Stage 1 論旨シャープネスゲート、`draft_audit.py`、`build_docx.py`、`prepare_review_round.py`、`resolve_material_db.py`、`install_all.py` を実装。
