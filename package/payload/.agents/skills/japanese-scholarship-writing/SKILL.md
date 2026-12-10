---
name: japanese-scholarship-writing
description: 本人の日本語奨学金申請書（志望動機・自己PR・学業・課外活動・資金使途）および小論文・懸賞論文（調査・構成・執筆・引用照合・tsuzuri構造検査・yomiyasu推敲・AI感除去・Word出力・DOCX検証・独立6工程レビュー）を、ローカルの最新共通素材DBと募集要項に基づいて一貫して作成・推敲する。一般的な文章添削のみや他人の応募には使わない。
---

# 奨学金申請書・小論文・懸賞論文の作成と検証（v2.1）

最小の往復で、**あくまでも応募者本人（私／筆者）が書いている視座**から日本語文章・論文を作成し、共通基盤 **`review-core`** の抽象ロール契約（Author / Reviewer / Verifier）に基づいて執筆・推敲・独立6工程レビュー・Wordビルド・機械検証を一貫して行う。実行環境（Antigravity / Codex / T3 Code / 単一エージェント）は固定せず、利用環境に対応する `agent-core/writing/adapters/` を選択して運用する。

本文を立派に見せる表現や、外部のAI監査官が「手元の抜粋だけを読んで整理した」ように見える**「AI目線」**を完全に排除し、**応募先・設問との接点、一次資料の根拠、一般論に逃げない論旨の鋭さ、人間が書いた自然な日本語、事実確度の維持**を優先する。

- **AI目線・防衛的AI語の完全禁止**: チャット上でAIに渡されていない資料や質問し忘れた事実を、本人自身の無知であるかのように「抜粋しか見ておらず」「手元では分かっておらず」「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」「自分が何を見聞きしたかは未確認」と本文に書かない。必要な事実は先に本人に尋ね、共有の欠落を述べる場合も「共有チャンネルを見返すだけでは分からない」「作業前に見る手順書には載っていない」と現場の対象を絞って自然に書き、論旨に不要なら書かずに済ませる。
- **2段階日本語推敲（`tsuzuri` ＋ `yomiyasu`）**:
  - `essay`（長文・懸賞論文）では、`agent-core/writing` 管理の **`tsuzuri`**（構造・論旨の飛び・cold-read 検査。`review-core/references/tsuzuri-isolated.md` に従い非汚染実行）→ **`yomiyasu`**（表現・AI感・当事者文体）→ `draft_audit.py` の順で仕上げる。
  - `short`（50〜1,200字の奨学金申請書）は軽量性を保ち、**`yomiyasu` ＋ `draft_audit.py`** で単独完結させる（`tsuzuri` や 6 工程レビューを必須にしない）。

---

## 1. Mode と Track の判定

| Mode | 選択条件 | 動作 |
| --- | --- | --- |
| `audit` | 「指摘」「問題点」「チェック」「AI感の確認」 | 本文は書き換えず、問題箇所・根拠・事実確認事項・局所修正方針を返す |
| `edit` | 既存文の「自然に」「読みやすく」「推敲」「修正」 | 目的を満たす箇所は残し、必要な箇所だけを局所修正する（既存文の既定値） |
| `rewrite` | 「構成から」「全面的に」「問いを変えて」 | 事実と条件を保ったまま構成・問い・順序を組み直す |
| `draft` | 新規作成の依頼（「初稿を書いて」「草案を作って」） | 確認済み資料と本人の答えに基づいて新規作成する |
| `review-handoff` | 「6工程レビュー」「別AI（Codex等）へ確認」「査読結果を反映」 | `six-stage-review.md` / `codex-delegation.md` / `cross-agent-review.md` と `prepare_review_round.py` で実施・統合する |

| Track | 対象 | 必須で読むリファレンス |
| --- | --- | --- |
| `short` | 奨学金申請書の設問（概ね50〜1,200字：志望動機・自己PR・学業・課外活動・資金使途など） | `references/core-and-voice.md`, `references/anti-ai-style.md`, `references/short-application.md` |
| `essay` | 小論文・懸賞論文・長文テーマ論述（概ね1,500〜12,000字、調査・引用・Word提出を含む） | `references/core-and-voice.md`, `references/anti-ai-style.md`, `references/essay-workflow.md`, `references/thesis-sharpness.md`, `references/evidence-and-citations.md` |

状況に応じた追加リファレンス：
- 共通レビュー規約・抽象ロール契約・AI感除去共通層：`review-core/SKILL.md`
- 実行環境アダプタ（Antigravity / Codex / T3 Code / 手動往復 / 単独）：`agent-core/writing/adapters/`
- ローカルファイル・DB・Word生成・DOCX検証：`references/local-workflow.md`
- 独立6工程レビュー（奨学金・小論文固有）：`references/six-stage-review.md`
- 独立 Verifier・委譲運用（Codex アダプタ含む）：`references/codex-delegation.md`
- 異種エージェント間の手動往復査読：`references/cross-agent-review.md`

---

## 2. 最優先：ローカル最新素材DBの解決と参照

本人の経歴・成績・活動・受給状況・表現の境界を使う前に、必ずローカルの最新共通素材DBを解決して読む。

1. まずスキル内の `scripts/resolve_material_db.py` を実行して正本DBのパスを特定する。
   ```powershell
   python -B -X utf8 <skill_dir>/scripts/resolve_material_db.py --json
   ```
2. スクリプトが実行できない環境では、`<SCHOLARSHIP_WORKSPACE>\` 内の最新日付の `奨学金応募文章・共通素材DB*.md` を直接確認する。
3. 取得したDBをそのまま読んだうえで、**今回の会話で本人が明示した事実・今回の公式募集要項・一次記録（証明書や議事録・ログ等）がDBより新しい場合は新しい方を優先**する。矛盾を平均・曖昧化・推測で埋めない。
4. DBから得た個人情報（健康状態・家庭状況・他奨学金の受給明細・非公開URLなど）は、設問が必要とし本人が使用を明示許可した場合を除き、回答本文へ露出しない。

---

## 3. 作業手順（Track 別・往復抑制ゲート）

### A. `short` トラック（奨学金申請書：軽量・単独完結）

1. **要件確認**: 財団名、設問原文、文字数上限と数え方、評価軸を確認する。
2. **軸と素材の選定**: DBの基本軸・禁止表現・事実境界を確認し、設問へ直接答える1本の軸に絞る（専門分野を詰め込みすぎない）。
3. **執筆・推敲**: 過去文の使い回しではなく、今回の設問に合わせて組み直す。
4. **自然化（`yomiyasu`併用）＋機械監査**:
   - `core-and-voice.md` と `anti-ai-style.md` で「AI目線」とAI調を取り除き、導入済みの `yomiyasu` スキル（`--doc-type essay --stance=説明`、本人の語り・一人称を保持）で読みやすさと不要な装飾を整える（`yomiyasu` の確認記録欄などは提出本文へ混ぜない）。
   - `scripts/draft_audit.py audit <draft.md> --count-mode form --max-chars <上限> --auto-db --yomiyasu-lint --yomiyasu-doc-type essay`（既存文修正時は `compare` も）を実行し、文字数（原則上限の90〜95%目標、指示があれば従う）・禁止表現・プレースホルダ漏れ・事実確度を検証する。
5. **出力**: 完成稿、実測文字数と数え方、本文外の最小限の確認事項（結論を左右する点だけ最大3点）を返す。確認事項を本文中に混ぜない。

### B. `essay` トラック（小論文・懸賞論文：Stage 0〜5 ＋ 独立レビュー）

出戻りを防ぐため、次の **Stage 0〜5** の順に進める。

1. **Stage 0（受付と隔離）**:
   - 公式要項の原典を開き、主題・字数上限・計数条件（見出し/表/空白/改行/参考文献の扱い）・提出形式・生成AI利用と注記の条件を確認する。
   - 募集要項の「単独応募（個人応募）」を「AI利用禁止」と誤認しない。AI規定は公式記載のまま正確に従う。
   - 作業フォルダがある場合は `scripts/init_application.py <case_name> --track essay`（または `START_APPLICATION.bat`）で案件を隔離し、別論文とスレッド・ファイルを混ぜない。
2. **Stage 1（論旨シャープネスゲート ― 新規論文における唯一の設計確認停止点）**:
   - いきなり長文初稿を書かず、`references/thesis-sharpness.md` に沿って次を先に固める。
     1. 中心となる問い（1文）と主張（1文）
     2. **置換テスト**: 他団体・他手段（電話/無線/一般運営等）へ置き換えても成立しない固有条件
     3. **判断の逆転条件**: 同じ事例・条件下で、何が変わると確認順や停止/延長・引継ぎ内容が逆転するか
     4. **公平な比較対象**: 比較実験・訓練設計で交絡変数（稼働時間差など）が統制されているか
     5. **本人にしか答えられない質問（最大3問）**: 既に提示済みの事実やDB記載事項は聞き直さない。
   - **例外**: ユーザーが「質問は不要、初稿まで一気に出してほしい」と明示した場合は Stage 1 を内部で完結させ、Stage 2〜5 まで進める。
3. **Stage 2（一次資料と一次記録の照合）**:
   - 参考文献は必ず原典URL/PDFを実際に開いて確認する。開けないURL・未確認PDF・確定版があるのに古い`（案）`資料を使わない。
   - 本人の記憶・メモと班内ログ等の一次記録にズレがあれば記録側を優先照合する。
   - 調査結果・未確認事項・確度境界は作業メモ（`work/evidence_ledger.md` 等）に分離し、**論文本文に監査チェックリストを持ち込まない**。
4. **Stage 3（当事者の声での執筆）**:
   - 応募者・当事者本人の自然な日本語（「だ・である調」等、提出先指定に合わせる）で書く。
   - 公開不可の資料名・URL・個人名は本文・参考文献から伏せ、匿名化した出典情報で追跡可能性だけを保つ。
5. **Stage 4（`tsuzuri`構造検査 ＋ AI感除去 ＋ `yomiyasu`推敲 ＋ 事実確度回帰監査）**:
   - **Pass 0（`tsuzuri` 構造・cold-read 検査）**: `agent-core/writing` 準拠の `tsuzuri` を使い、`review-core/references/tsuzuri-isolated.md` に従って一時フォルダ＋`TSUZURI_NO_GITIGNORE=1`＋一時 `TSUZURI_REGISTRY` で構造の飛び・重複・読解負荷を点検する（ワークスペース `.gitignore` を汚さない）。
   - **Pass 1（AI目線・防衛的AI語・AI感除去）**: `anti-ai-style.md`（Layer A〜B）に従い、「抜粋しか見ておらず」「手元では分かっておらず」「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」「1.2 事実確認の立場 / 5.3 未確認事項チェックリスト」といったAI目線・防衛的AI語、スライド調見出し、1行予告段落、定型クッション語、漢語過密を削る。
   - **Pass 2（`yomiyasu` 推敲パス）**: 導入済みの `yomiyasu/SKILL.md` の手順に従い、`--doc-type paper --stance=説明 --fact-gaps` を基準として文長・読点・否定対比・比喩・直訳語を整える。ただし `yomiyasu` 出力のメタ欄（`### 変えたところ`・`### 確認の記録`）は提出用 `.md`/`.docx` に混入させない。
   - **Pass 3（事実確度回帰チェック＋機械検査）**: `scripts/draft_audit.py audit --auto-db --yomiyasu-lint --yomiyasu-doc-type paper`（改稿時は `compare`）で検証する。**注意：`compare` の注意を消すためだけに「記録から確認できておらず」等の不自然な防衛表現へ逆戻りさせない。**
6. **Stage 5（Word出力・OOXML検証・独立6工程レビュー）**:
   - Word提出が必要な場合は `scripts/build_docx.py`（書式ベースラインJSON読込）で `.docx` を生成し、`scripts/validate_artifacts.py <out.docx> --preset <preset> --md <draft.md>` で A4設定・PAGEフィールド・必須セクション・未確定マーカー・MD同期文字数比を検証する。
   - **提出用の最終版**は `scripts/build_submission_docx.py`（表紙・目次・セクション別ページ番号・フォント固定）で作り、Word がある環境では `scripts/word_export_pdf.ps1` で目次を更新して PDF を書き出す。PDF の埋め込みフォントと全ページの見た目を確認する（`references/local-workflow.md` 4.1）。
   - 最終提出版にする前に、**独立6工程レビュー（`references/six-stage-review.md`）**を実施して重大指摘を解消する。起動方法は利用環境に応じたアダプタ（Antigravity `/swarm`、T3 Code `/cross-swarm`、Codex 独立 Verifier、単独フォールバック）を選ぶ。別環境のセカンドオピニオンが必要な場合は `references/codex-delegation.md` / `references/cross-agent-review.md` を参照する。

---

## 4. 競合時の優先順位と停止条件

1. 現在のユーザーの明示指示
2. 今回の公式募集要項・設問原文・提出テンプレート
3. 確認済みの一次資料・一次記録・最新素材DBの事実境界
4. 論旨の具体性（一般論排除）・AI感除去・事実確度維持
5. 表現・スタイルの好み

以下に該当する場合は、推測で補わず処理を止めて確認を求める（最大3点に絞る）：
- 応募先・設問・字数条件の根幹が不明で結論を決められない。
- 健康情報・家計情報など慎重使用情報の開示可否が本人から確認できていない。
- Stage 1 で提示した「本人にしか答えられない論旨上の分岐」が未回答のままでは一般論しか書けない。

原稿監査には Agent Core 0.3 以上を推奨します。最低要件は 0.2 以上です。
監査を実行する Python 環境で、公開タグ `v0.3.0` を指定してインストールします。

```powershell
python -m pip install "agent-core @ git+https://github.com/dev-yoshitani/agent-core.git@v0.3.0"
```

ローカル開発でチェックアウトを使う場合は、同じ Python 環境で
`python -m pip install -e <agent-core のパス>` を実行します。
