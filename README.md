# 奨学金・小論文・懸賞論文 執筆・検証ワークフロー（v2.1）

共通基盤 **`dev-yoshitani/agent-core/writing`**（`tsuzuri`・`yomiyasu`・`review-core`・`adapters/`）と連携し、環境非依存の抽象ロール（Author / Reviewer / Verifier）で奨学金申請書・小論文・懸賞論文を作成・検証するワークフロー（`japanese-scholarship-writing`）のソースリポジトリです。外部スキルの正規バージョンは `core-lock.json` および `agent-core/writing/manifest/versions.json` で一元管理します。

## 主な特徴

### 1. 2 つのトラック（軽量性と厳密性の両立）
- **`short` トラック（奨学金申請書：概ね 50〜1,200 字）**
  - 志望動機・自己PR・学業・課外活動・資金使途などに対応します。
  - `draft_audit.py --yomiyasu-lint`（yomiyasu はスクリプトだけを使い、SKILL.md は読まない）で軽量に単独完結させます。
- **`essay` トラック（小論文・懸賞論文：概ね 1,500〜12,000 字）**
  - **Stage 0（受付と隔離）**: 公式要項・字数ルール・AI規定を確認し、`applications/<case>/` へ隔離します。
  - **Stage 1（論旨シャープネスゲート）**: 置換テスト・判断の逆転条件・公平比較対照・本人にしか答えられない最大3問を先に確定して往復を最小化します。
  - **Stage 2〜3（一次資料照合・当事者執筆）**: URL/PDF の実開通確認と一次記録突合を `work/evidence_ledger.md` に分離し、`review-core/references/anti-ai-style-core.md` に従って当事者本人の自然な言葉で書きます。
  - **Stage 4（2段階推敲＋回帰監査）**: `agent-core/writing` 管理の **`tsuzuri`**（`review-core/references/tsuzuri-isolated.md` 準拠で非汚染実行）→ **`yomiyasu`**（当事者文体・AI感除去）→ `draft_audit.py`（`audit` / `compare`）の順で検証します。
  - **Stage 5（Word出力・OOXML検証・独立6工程レビュー）**: 書式ベースライン JSON から `build_docx.py` で `.docx` を生成し、`validate_artifacts.py` で検証します。最終版は **独立6工程レビュー**（`references/six-stage-review.md`）を利用環境のアダプタ（Antigravity `/swarm`、Codex Verifier、T3 Code `/cross-swarm`、単独フォールバック）で実施します。

### 2. 開始・再開ランチャー（任意）
- ワークスペース直下の **`START_APPLICATION.bat`**（`start_application.py`）から、案件一覧を見ながら番号選択で開始プロンプトを生成し、クリップボードへ自動コピーできます（既定は Antigravity 一気通貫、`ag-review` は `/swarm ` 付き）。通常の Antigravity チャットからそのまま依頼することもできます。

## 最新素材DBの自動解決（Zero-PII 設計）

このリポジトリ自体には個人情報や素材DB本体を一切含めません。各環境では `scripts/resolve_material_db.py` が次の優先順位でローカルの最新素材DBを自動検出します。

1. `--db <パス>`
2. 環境変数 `SCHOLARSHIP_MATERIAL_DB`
3. カレントディレクトリから親へ辿った `.scholarship-workflow.json`
4. `<SCHOLARSHIP_WORKSPACE>\.scholarship-workflow.json`
5. `%USERPROFILE%\.config\scholarship-writing-workflow\config.json`
6. 既定パス `<SCHOLARSHIP_WORKSPACE>`

## 導入と同期（Windows / Antigravity & Codex）

`package\INSTALL_ALL.bat --workspace <導入先ワークスペース>` を実行するか、以下のコマンドを実行します（`--workspace` 省略時は環境変数 `SCHOLARSHIP_WORKSPACE`、`SCHOLARSHIP_PROFILE` の `[workspace].root`、または既存ユーザー設定から解決します。いずれも未指定の場合やリポジトリ配下を指定した場合は安全のためエラー終了コード 2 で停止します）。

```powershell
# 変更予定の事前確認（書き込みなし）
python package\install_all.py --workspace <導入先ワークスペース> --check

# 指定ワークスペースおよび Antigravity / Codex グローバルへ同期配置
python package\install_all.py --workspace <導入先ワークスペース>
```

同期先:
- **ドメインスキル（3箇所ミラー同期）**: `japanese-scholarship-writing`
  - ワークスペース `.agents\skills\`、`%USERPROFILE%\.gemini\config\skills\`、`%USERPROFILE%\.codex\skills\`
- **共通基盤スキル（グローバル2箇所へ単一同期・ワークスペース旧版は自動退避撤去）**: `agent-core/writing` から `tsuzuri`・`yomiyasu`・`review-core`
  - `%USERPROFILE%\.gemini\config\skills\`、`%USERPROFILE%\.codex\skills\`
- **ワークスペース限定配置（`<SCHOLARSHIP_WORKSPACE>\` のみ）**:
  - `START_APPLICATION.bat`、`rules\`、`templates\`（`format-baselines/*.json` 含む）、`.yomiyasu-words\`
  - `.codex\agents\scholarship-verifier.toml`
  - 管理ブロック付き設定ファイル（`AGENTS.md`, `GEMINI.md`, `.agent/rules/scholarship-db.md`）
- **カスタマイズ保護**: `.workflow-installed-hashes.json` により、手動編集した `scholarship-verifier.toml`・`.yomiyasu-words/flag-patterns.txt`・`templates/format-baselines/*.json` は自動上書きせず保護します（強制上書き時は `--force-overwrite-custom`）。
- 既存ファイルの上書き前には必ずタイムスタンプ付きバックアップ（`.workflow-backups/`）を作成し、`<SCHOLARSHIP_WORKSPACE>` 内の既存個人書類や `japanese-writing` スキルには一切触れません。

## 検証テスト

検証テストには `python-docx`、`PyYAML`、`agent-core` が必要です。
下記の手順で Agent Core を導入し、同じ Python 環境で実行してください。

```powershell
python -m pip install python-docx PyYAML
python -m unittest discover -s tests -v
```

## Agent Core の導入

原稿監査には Agent Core 0.3 以上を推奨します。最低要件は 0.2 以上です。
監査を実行する Python 環境で、公開タグ `v0.3.0` を指定してインストールします。

```powershell
python -m pip install "agent-core @ git+https://github.com/dev-yoshitani/agent-core.git@v0.3.0"
```

ローカル開発でチェックアウトを使う場合は、同じ Python 環境で
`python -m pip install -e <agent-core のパス>` を実行します。

スキルには agent-core を同梱しません（`lib/` は作りません）。`draft_audit.py` は pip で導入した agent-core を使い、見つからなければ導入コマンドを示して終了コード 2 で止まります。`install_all.py` も agent-core がなければ警告を出します。agent-core を `lib/` に同梱した未公開ビルドで配置したコピーが残っている場合、`install_all.py` が `lib/agent_core/`・`lib/CORE_COMMIT`・`scripts/_core_path.py` をバックアップしてから撤去します（`lib/` 内のそれ以外のファイルは残します）。
