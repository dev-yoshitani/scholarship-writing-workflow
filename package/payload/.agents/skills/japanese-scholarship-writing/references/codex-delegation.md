# 独立 Verifier 確認 ＆ 委譲運用ガイド（奨学金・小論文ドメイン固有）

環境固有の Codex サブエージェント運用規約（同時起動上限2名・再委譲禁止・モデル親継承・`.codex/agents/*.toml` 保護）は **`agent-core/writing/adapters/codex.md`** を正本とし、盲検・標準指摘形式・防衛的AI語逆戻り禁止は **`review-core`** を正本とする。

## 1. セカンドオピニオン独立確認（読み取り専用）

1. `START_APPLICATION.bat`（または `start_application.py --case <case> --action review --adapter codex` / 後方互換 `codex-second-opinion`）または `prepare_review_round.py <case> --review-mode six-stage --stage 1 --adapter codex --draft <draft.md>` で盲検パケットを生成する。
2. Codex アダプタ利用時は `.codex/agents/scholarship-verifier.toml`（エージェント名：`scholarship_verifier`）へ読み取り専用・盲検で独立評価を委譲する。
3. 返却された構造化指摘を Author 側へ持ち帰り、「採用 / 不採用 / 要本人確認」を仕分けて `review/roundtrip-log.md` に記録して反映する。

## 2. ドメイン固有の節約・保護ルール

- **`short` トラック・軽微修正での節約**：50〜1,200字の奨学金申請書（`short`）や誤字・局所修正では、独立 Verifier 委譲や 6 工程レビューを必須にしない（`yomiyasu` と `draft_audit.py` で完結）。
- **Verifier のカスタマイズ保護**：`.codex/agents/scholarship-verifier.toml` を手動調整した場合、`package/install_all.py` のハッシュ台帳（`.workflow-installed-hashes.json`）が差分を検出し自動上書きを回避する（強制上書きは `--force-overwrite-custom` 指定時のみ）。
