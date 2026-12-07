# 独立6工程レビュー ＆ 異種エージェント往復ルール

- 共通規約（抽象ロール・盲検・標準指摘フォーマット・採否ログ・防衛的AI語逆戻り禁止・正直なフォールバック）は **`review-core`**、環境別の起動手順は **`agent-core/writing/adapters/`** に従う。
- 長文（`essay`）の最終品質確認は、独立6工程レビュー（`references/six-stage-review.md`）で行う。短文（`short`）や軽微な誤字修正では使用しない。
- 引き継ぎ時は `prepare_review_round.py` で `HANDOFF.md`・`REVIEW_CONTEXT.json`（対象原稿・DOCX・最新DB・スキル群の SHA-256 付き）・`REVIEW_PROMPT.txt`（および指定アダプタ用プロンプト）を生成する。
- Reviewer / Verifier は読み取りと構造化指摘に徹し、Author と同時編集しない。ツール間往復は原則最大3往復（ユーザー明示時のみ最大4往復）。
- Author は採用分を反映後、`draft_audit.py compare`・`draft_audit.py audit`・必要時 `validate_artifacts.py` で検証する。
