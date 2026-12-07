# リポジトリ保守ルール（scholarship-writing-workflow）

このリポジトリは、奨学金申請書および小論文・懸賞論文向けスキル `japanese-scholarship-writing` と同期インストーラの管理元です。

## 編集原則

1. **編集元の統一**: スキル・ルール・スクリプト・テンプレートの編集は必ず `package/payload/` 配下で行います。配置先（`<SCHOLARSHIP_WORKSPACE>` や `~/.gemini/config/skills/`、`~/.codex/skills/`）を直接編集して分岐させないでください。
2. **Zero-PII（個人情報・秘密情報のコミット禁止）**:
   - 実在の個人名、病名・健康状態、実GPA・順位・受給奨学金名・金額、プライベートなSlackワークスペースURL、またはローカルの共通素材DB（`奨学金応募文章・共通素材DB*.md`）の本文・抜粋をリポジトリ内の追跡ファイルへ一切書き込まないでください。
   - 個人固有のNG表現チェックは、実行時に `resolve_material_db.py` がローカルDBから動的に読み込みます。
   - テストフィクスチャは架空の学生データのみを使用してください。
3. **検証後の同期・Push**:
   - 変更後は必ず `python -m unittest discover -s tests -v` を実行し、全テスト（PII混入検査を含む）が通ることを確認してから `python package/install_all.py` で同期および `git push` を行ってください。
4. **他スキル・個人データの保護**:
   - `japanese-writing` スキルや、配置先ワークスペース内の個人フォルダ・申請書類・素材DB自体を削除・改変するコードを `install_all.py` に入れないでください。
