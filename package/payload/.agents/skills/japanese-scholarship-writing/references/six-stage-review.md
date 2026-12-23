# 独立6工程レビュー手順（Six-Stage Review）

本ガイドは、長文の小論文・懸賞論文（`essay` トラック）に対して、**独立した多角査読〜修正反映〜最終確認**を行うためのドメイン固有手順である。
短文の奨学金申請書（`short` トラック）や軽微な誤字修正では使用しない。

> **共通レビュー規約（必須参照）**：抽象ロール契約（Author / Reviewer / Verifier）、盲検原則、標準指摘フォーマット、採否ログ、`tsuzuri` 非汚染実行プロトコル、防衛的AI語への逆戻り禁止、正直なフォールバック報告は共通スキル **`review-core`**（`review-core/SKILL.md`・`references/review-protocol.md`・`tsuzuri-isolated.md`・`anti-ai-style-core.md`）に従う。
> **実行環境ごとの起動手順**（Antigravity `/swarm`、Codex Verifier、T3 Code `/cross-swarm`、単一エージェント完結）は `agent-core/writing/adapters/` の該当アダプタを参照する。

---

## 1. 全体構成（工程 1〜6）

| 工程 | 担当視点 | 主な確認対象 | 編集可否 |
| --- | --- | --- | --- |
| **工程 1** | 募集要項・DB表現境界 | 設問への正面回答、計数条件、最新共通素材DBとの整合、健康/家計情報の非露出 | 読み取り専用 |
| **工程 2** | 論旨シャープネス | 一般論への後退、置換テスト、判断の逆転条件、公平な比較対照 | 読み取り専用 |
| **工程 3** | 一次資料・引用・事実確度 | URL/PDF 原典確認、統計母集団・年次、時制、未計測値の断定、AI利用注記の章節一致 | 読み取り専用 |
| **工程 4** | 構造・読解負荷（`tsuzuri`） | 章立て・段落の飛び・未回収の伏線・cold-read での引っかかり | 読み取り専用 |
| **工程 5** | 当事者文体・AI感（`yomiyasu`） | AI目線、防衛的AI語、スライド調見出し、定型句、不要な装飾、**核の文（Keep候補）の保持・声の弱体化防止、無難な箇所の掘り起こし提案** | 読み取り専用 |
| **工程 6** | 修正反映後の総合最終確認 | 工程1〜5指摘の解消確認、核の文の保持確認、DOCX構造検証、`draft_audit.py compare` / `audit` | 反映後に最終確認 |

---

## 2. 事前準備（盲検パケット生成）

必要に応じて、工程1〜5用のパケットと `REVIEW_CONTEXT.json` を生成する。
```powershell
python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/prepare_review_round.py <case_name> --review-mode six-stage --stage 1 --target antigravity --round 1 --draft applications/<case_name>/output/<draft.md>
```
- `review/round-01/REVIEW_CONTEXT.json`（対象 `.md`/`.docx`・最新DB・スキルファイルの SHA-256）と `ANTIGRAVITY_SWARM_PROMPT.txt`（先頭に `/swarm ` 付き）が生成される。
- 工程1〜5の `HANDOFF.md` には過去のレビュー判定本文を埋め込まない（確証バイアス防止）。

---

## 3. 工程 4・工程 5 の共通規約参照

- **工程 4（`tsuzuri` 非汚染実行）**：`review-core/references/tsuzuri-isolated.md` に従い、一時フォルダへ原稿の写しを置いて `TSUZURI_NO_GITIGNORE=1`＋一時 `TSUZURI_REGISTRY` で実行する。`tsuzuri` の診断結果は構造・論理の欠陥整理に使い、`yomiyasu`（工程 5）と混ぜない。
- **工程 5（`yomiyasu`・当事者文体・声の保護）**：`review-core/references/anti-ai-style-core.md`・[core-and-voice.md](core-and-voice.md) 4・[anti-ai-style.md](anti-ai-style.md) に従い、AI目線・防衛的AI語の検出と「防衛的AI語への逆戻り禁止」を厳守するとともに、次の**ラチェット防止・掘り起こしルール**を実施する。
  1. **核の文（Keep候補）を先に宣言する**: 指摘の冒頭で、**本人の発言・素材・一次記録・本人が書いた文に由来する**「この稿で最も本人らしい核の文（Keep候補：2〜3文）」を明示する（AIが創作した言い回しは保護対象にしない）。
  2. **Keep候補の削減・弱体化を原則禁止する**: Keep候補を削る・受け身や留保へ弱める提案は、**事実誤認・要項違反・論理破綻・字数超過**のいずれかに該当する場合のみ許可する。「少し強い」「主観的」という理由だけの削減・丸め込みは不可。
  3. **「足す／引き上げる」観点を入れる**: 削る指摘だけでなく、結びや判断箇所が無難に丸まっている箇所・受け身で声が消えている箇所を指摘し、**本人に聞くべき1問**または**既存素材から引き上げるべき細部**を提案する（査読役が感情や体験を創作して足すことは禁止）。

---

## 4. 修正反映と工程 6（最終確認）

1. 工程1〜5の指摘を統合し、各項目を「採用 / 不採用 / 要本人確認」に仕分けて `review/roundtrip-log.md` に記録する。防衛的AI語への逆戻り提案・軽微な言い換えの繰り返しに加え、**事実誤認・要項違反・論理破綻・字数超過に当たらない Keep候補の削除・弱体化提案は不採用**とする。
2. 採用分を原稿へ反映し、必要なら `build_docx.py` で `.docx` を再ビルドする。
3. 改稿前後を機械検証する：
   ```powershell
   python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/draft_audit.py compare <before.md> <after.md> --json
   python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/draft_audit.py audit <after.md> --auto-db --yomiyasu-lint --yomiyasu-doc-type paper --json
   python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/validate_artifacts.py <after.docx> --preset <preset> --md <after.md> --json
   ```
4. 工程6パケットを生成し（工程1からルール・原稿・DBの変更があれば自動検出される）、現在版の最終確認を行う：
   ```powershell
   python -B -X utf8 .agents/skills/japanese-scholarship-writing/scripts/prepare_review_round.py <case_name> --review-mode six-stage --stage 6 --target antigravity --round 1 --draft applications/<case_name>/output/<after.md>
   ```

---

## 5. フォールバック報告ルール

- 並列独立査読を起動できなかった場合の扱いと報告義務は `review-core/references/review-protocol.md`（正直なフォールバック報告規約）に従う。
