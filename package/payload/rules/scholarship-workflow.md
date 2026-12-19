# 奨学金・論文作成ワークフロー入口（環境中立）

奨学金申請書・小論文・懸賞論文の作成、改稿、査読、文字数確認、Word生成を行う場合は、必ずスキル `japanese-scholarship-writing`（`.agents/skills/japanese-scholarship-writing/SKILL.md`）および共通基盤 `review-core`（`review-core/SKILL.md`）を読み、その手順に従ってください。
実行環境（Antigravity / Codex / T3 Code / 単一エージェント）は固定せず、利用環境に対応する `agent-core/writing/adapters/` を選択します。

## 必須ルール

1. **最新共通素材DBの自動解決**:
   - 作業開始時に必ず `python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/resolve_material_db.py --json` を実行し、最新の `奨学金応募文章・共通素材DB*.md` を特定して読む。
   - 過去バージョンのDB数値を転記しない。
2. **案件別隔離（1案件1フォルダ・1スレッド）**:
   - 長文・論文案件では `START_APPLICATION.bat`（または `init_application.py <case_name> --track essay`）を使い、`applications/<case_name>/` へ隔離して別論文と混線させない。
3. **一般論・AI目線・防衛的AI語の防止と 2段階推敲（`tsuzuri` ＋ `yomiyasu`）**:
   - 新規論文では Stage 1（置換テスト・判断逆転条件・公平比較対照・最大3問）を先に固める。
   - AI目線・防衛的AI語の禁止および逆戻り禁止は `review-core/references/anti-ai-style-core.md` を厳守する。
   - 長文（`essay`）では、`agent-core/writing` 管理の **`tsuzuri`**（`review-core/references/tsuzuri-isolated.md` に従い非汚染実行）で構造・cold-read を整えた後、**`yomiyasu`** および `.yomiyasu-words/flag-patterns.txt`（共通＋奨学金差分の合成版）で当事者文体へ推敲する（`short` は `yomiyasu/SKILL.md` を読まず、`draft_audit.py --yomiyasu-lint` の指摘だけで軽量に完結させる）。
   - 出力前に `draft_audit.py audit --auto-db --yomiyasu-lint`（改稿時は `compare`、Word提出時は `validate_artifacts.py`）を必ず実行する。
   - 長文の最終提出版は、独立6工程レビュー（`references/six-stage-review.md`）で利用環境のアダプタを用いて確認する。
