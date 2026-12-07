# 異種エージェント間の手動往復査読（奨学金・小論文ドメイン固有）

共通の引き継ぎ原則・盲検独立評価・標準指摘フォーマット・採否・収束規約は **`review-core/references/review-protocol.md`** および **`agent-core/writing/adapters/cross-agent-handoff.md`** を正本とする。

## 1. 奨学金・小論文固有のパケット生成

```powershell
# 環境中立パケット（REVIEW_CONTEXT.json / HANDOFF.md / REVIEW_PROMPT.txt）
python -B -X utf8 <skill_dir>/scripts/prepare_review_round.py <case_name> --review-mode six-stage --stage 1 --adapter generic --round 1 --draft applications/<case_name>/output/draft_v1.md

# Antigravity /swarm 用プロンプト付き
python -B -X utf8 <skill_dir>/scripts/prepare_review_round.py <case_name> --review-mode six-stage --stage 1 --adapter antigravity --round 1 --draft applications/<case_name>/output/draft_v1.md

# Codex Verifier セカンドオピニオン用
python -B -X utf8 <skill_dir>/scripts/prepare_review_round.py <case_name> --review-mode six-stage --stage 1 --adapter codex --round 1 --draft applications/<case_name>/output/draft_v1.md
```

## 2. 反映後の必須機械監査（ドメイン固有）

採用分を反映した後は、必ず以下を実行してから完了または次ラウンドへ進む：
- `draft_audit.py compare <修正前.md> <修正後.md>`（短縮・自然化による事実確度の昇格がないか）
- `draft_audit.py audit --auto-db --yomiyasu-lint`（文字数・引用・AI注記・NG語・`yomiyasu` lint）
- Word 提出時は `validate_artifacts.py <after.docx> --preset <preset> --md <after.md>`
- 往復上限は原則最大3往復（ユーザー明示指定時のみ最大4往復）。
