---
name: japanese-scholarship-writing
description: 本人の日本語奨学金申請書（志望動機・自己PR・学業・課外活動・資金使途）および小論文・懸賞論文（調査・構成・執筆・引用照合・tsuzuri構造検査・yomiyasu推敲・AI感除去・Word出力・DOCX検証・独立6工程レビュー）を、ローカルの最新共通素材DBと募集要項に基づいて一貫して作成・推敲する。一般的な文章添削のみや他人の応募には使わない。
---

# 奨学金申請書・小論文・懸賞論文の作成と検証

応募者本人（私・筆者）が書いている視座で書く。本文を立派に見せる表現より、応募先・設問との接点、一次資料の根拠、一般論に逃げない論旨、自然な日本語、事実確度を優先する。AIに渡されていない資料や聞き忘れた事実を、本人の無知のように本文へ書かない（「抜粋しか見ておらず」「記録から確認できておらず」など）。必要な事実は先に本人に尋ねる。

## Mode と Track

| Mode | 選ぶ条件 | 動作 |
| --- | --- | --- |
| `audit` | 「指摘」「チェック」「AI感の確認」 | 本文は変えず、問題箇所・根拠・確認事項・局所修正方針を返す |
| `edit` | 既存文の「自然に」「推敲」「修正」（既存文の既定値） | 目的を満たす箇所は残し、必要な箇所だけ直す |
| `rewrite` | 「構成から」「全面的に」「問いを変えて」 | 事実と条件を保って構成・問い・順序を組み直す |
| `draft` | 「初稿を書いて」「草案を作って」 | 確認済み資料と本人の答えから新規に書く |
| `review-handoff` | 「6工程レビュー」「別AIへ確認」「査読結果を反映」 | 下の表のレビュー文書と `scripts/prepare_review_round.py` で実施・統合する |

| Track | 対象 | 進め方 |
| --- | --- | --- |
| `short` | 奨学金の設問（概ね50〜1,200字） | `short-application.md` の手順で書き、`scripts/draft_audit.py audit ... --yomiyasu-lint` で検査する。yomiyasu の SKILL.md は読まない。tsuzuri と6工程レビューは不要 |
| `essay` | 小論文・懸賞論文（概ね1,500〜12,000字） | `essay-workflow.md` の Stage 0〜5（要項確認→論旨ゲート→一次資料→執筆→tsuzuri・yomiyasu・機械検査→Word・6工程レビュー） |

## 素材DBの解決

1. `python -B -X utf8 <skill_dir>/scripts/resolve_material_db.py --json` で正本DBを特定して読む。`warnings` に命名規則外のより新しい `.md` が出たら、どれが最新のDBかを本人に確かめてから `--db` で指定する。
2. 今回の会話で本人が明示した事実、今回の募集要項、一次記録がDBより新しければそちらを優先する。矛盾を平均・推測で埋めない。
3. 健康状態・家庭状況・他奨学金の受給明細・非公開URLは、設問が必要とし本人が使用を許可した場合だけ本文に出す。

## 読む文書（`references/`）

| いつ | 読む文書 |
| --- | --- |
| 書き始める前（両トラック） | [core-and-voice.md](references/core-and-voice.md)・[anti-ai-style.md](references/anti-ai-style.md) |
| `short` | [short-application.md](references/short-application.md) |
| `essay` | [essay-workflow.md](references/essay-workflow.md)・[thesis-sharpness.md](references/thesis-sharpness.md)・[evidence-and-citations.md](references/evidence-and-citations.md) |
| `essay` の Stage 4 | `yomiyasu/SKILL.md`、`review-core/references/tsuzuri-isolated.md` |
| `essay` の最終版の前 | [six-stage-review.md](references/six-stage-review.md) |
| 別エージェントへの委譲・往復査読 | [codex-delegation.md](references/codex-delegation.md)・[cross-agent-review.md](references/cross-agent-review.md)・`review-core/SKILL.md` |
| DB・配置・スクリプト・Word/PDF提出・agent-core の導入 | [local-workflow.md](references/local-workflow.md) |

## 優先順位と停止条件

1. 現在のユーザーの明示指示
2. 今回の公式募集要項・設問原文・提出テンプレート
3. 確認済みの一次資料・一次記録・最新素材DBの事実境界
4. 事実確度の維持
5. 論旨の具体性・AI感の除去・当事者の声の保持
6. 表現・スタイルの好み

次の場合は推測で補わず、確認事項を最大3点に絞って止まる。

- 応募先・設問・字数条件の根幹が不明で、結論を決められない。
- 健康情報・家計情報など慎重に扱う情報を本文に出してよいか、本人に確認できていない。
- `essay` の Stage 1 で示した、本人にしか答えられない論旨上の分岐が未回答で、一般論しか書けない（本人が「質問せず初稿まで」と明示した場合を除く）。
