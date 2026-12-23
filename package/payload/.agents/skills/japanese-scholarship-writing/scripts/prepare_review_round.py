#!/usr/bin/env python3
"""Generate Antigravity 6-stage review or Antigravity <-> Codex handoff packets with REVIEW_CONTEXT.json."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from init_application import validate_case_name  # noqa: E402
from resolve_material_db import get_db_metadata, resolve_db  # noqa: E402


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_skill_hashes(root: Path) -> dict[str, str]:
    ws = root.resolve()
    skill_dir = SCRIPT_DIR.parent
    tracked: list[tuple[str, Path]] = []

    if skill_dir.is_dir():
        p_skill = skill_dir / "SKILL.md"
        if p_skill.is_file():
            tracked.append(("skill/SKILL.md", p_skill))
        for sub in ("references", "scripts"):
            d = skill_dir / sub
            if d.is_dir():
                for p in sorted(d.rglob("*")):
                    if p.is_file() and p.suffix in {".md", ".py", ".json"} and "__pycache__" not in p.parts:
                        tracked.append((f"skill/{p.relative_to(skill_dir).as_posix()}", p))

    for rel_ws in (
        ".yomiyasu-words/flag-patterns.txt",
        ".codex/agents/scholarship-verifier.toml",
    ):
        p = ws / rel_ws
        if p.is_file():
            tracked.append((f"workspace/{rel_ws}", p))

    hashes: dict[str, str] = {}
    for key, p in tracked:
        try:
            hashes[key] = file_sha256(p)
        except OSError:
            continue
    return hashes


def _diff_context(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    changes: list[str] = []
    for field, label in (
        ("draft_sha256", "対象原稿 (.md)"),
        ("docx_sha256", "対象Word (.docx)"),
        ("db_sha256", "共通素材DB"),
    ):
        if prev.get(field) != cur.get(field):
            changes.append(f"{label} が変更されました")

    prev_skills = prev.get("skill_hashes") or {}
    cur_skills = cur.get("skill_hashes") or {}
    for key in sorted(set(prev_skills.keys()) | set(cur_skills.keys())):
        if prev_skills.get(key) != cur_skills.get(key):
            if key not in prev_skills:
                changes.append(f"追加: `{key}`")
            elif key not in cur_skills:
                changes.append(f"削除: `{key}`")
            else:
                changes.append(f"更新: `{key}`")
    return changes


def prepare_review_round(
    case_name: str,
    *,
    root: Path,
    round_number: int,
    draft_path: Path,
    docx_path: Path | None = None,
    max_rounds: int = 3,
    review_mode: str = "standard",
    stage: int = 1,
    target_agent: str | None = None,
    adapter: str | None = None,
    db_arg: str | None = None,
    force: bool = False,
) -> dict[str, object]:
    safe_name = validate_case_name(case_name)
    if max_rounds not in (3, 4):
        raise ValueError("--max-rounds は 3 または 4 のみ指定できます")
    if not (1 <= round_number <= max_rounds):
        raise ValueError(f"round は 1〜{max_rounds} の範囲で指定してください")
    if review_mode not in ("standard", "six-stage"):
        raise ValueError("--review-mode は standard または six-stage のみ指定できます")
    if stage not in (1, 6):
        raise ValueError("--stage は 1 または 6 のみ指定できます")
    resolved_adapter = adapter if adapter is not None else (target_agent or "generic")
    if resolved_adapter not in ("generic", "antigravity", "codex", "t3-cross-swarm", "standalone"):
        raise ValueError("--adapter は generic / antigravity / codex / t3-cross-swarm / standalone のみ指定できます")
    resolved_target = target_agent or resolved_adapter
    if not draft_path.is_file():
        raise FileNotFoundError(f"対象原稿ファイルが見つかりません: {draft_path}")

    ws = root.resolve()
    case_dir = ws / "applications" / safe_name
    review_dir = case_dir / "review"
    round_base = review_dir / f"round-{round_number:02d}"
    out_dir = round_base / "stage-6" if (review_mode == "six-stage" and stage == 6) else round_base
    out_dir.mkdir(parents=True, exist_ok=True)

    handoff_path = out_dir / "HANDOFF.md"
    return_prompt_path = out_dir / "RETURN_PROMPT.txt"
    review_prompt_path = out_dir / "REVIEW_PROMPT.txt"
    context_path = out_dir / "REVIEW_CONTEXT.json"
    swarm_prompt_path = out_dir / "ANTIGRAVITY_SWARM_PROMPT.txt"
    t3_prompt_path = out_dir / "T3_CROSS_SWARM_PROMPT.txt"
    codex_prompt_path = out_dir / "CODEX_VERIFIER_PROMPT.txt"
    log_path = review_dir / "roundtrip-log.md"
    if (handoff_path.exists() or return_prompt_path.exists()) and not force:
        raise FileExistsError(f"すでに {out_dir} が存在します。上書きする場合は --force を指定してください")

    draft_text = draft_path.read_text(encoding="utf-8-sig")
    draft_sha = file_sha256(draft_path)
    docx_sha: str | None = None
    docx_info = "なし"
    if docx_path is not None:
        if not docx_path.is_file():
            raise FileNotFoundError(f"指定されたWordファイルが見つかりません: {docx_path}")
        docx_sha = file_sha256(docx_path)
        docx_info = f"`{docx_path}` (SHA-256: `{docx_sha}`)"

    db_meta: dict[str, Any] | None = None
    try:
        db_p, db_src = resolve_db(db_arg, cwd=ws)
        db_meta = get_db_metadata(db_p, db_src)
    except FileNotFoundError:
        db_meta = None

    skill_hashes = _collect_skill_hashes(ws)
    context_data: dict[str, Any] = {
        "schema_version": 2,
        "case": safe_name,
        "round": round_number,
        "max_rounds": max_rounds,
        "review_mode": review_mode,
        "stage": stage,
        "adapter": resolved_adapter,
        "target_agent": resolved_target,
        "roles": {"author": "Author", "reviewer": "Independent Reviewer", "verifier": "Independent Verifier"},
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "draft_path": str(draft_path.resolve()),
        "draft_sha256": draft_sha,
        "docx_path": str(docx_path.resolve()) if docx_path else None,
        "docx_sha256": docx_sha,
        "db_path": db_meta["path"] if db_meta else None,
        "db_sha256": db_meta["sha256"] if db_meta else None,
        "skill_hashes": skill_hashes,
    }

    brief_path = case_dir / "work" / "application_brief.md"
    brief_text = brief_path.read_text(encoding="utf-8-sig").strip() if brief_path.is_file() else "（work/application_brief.md 未作成）"

    blind_mode = (review_mode == "six-stage" and stage == 1) or (resolved_adapter == "codex" and review_mode == "six-stage")
    if blind_mode:
        history_text = (
            "【盲検保護】確証バイアスを防ぐため、過去のレビュー判定本文はこのパケットへ埋め込んでいません。\n"
            f"- 参照履歴パス（工程6または反映時のみ参照）: `{log_path}`\n"
            "- 必ず本パケットの対象原稿・最新共通素材DB・`input/` 一次資料から独立に根拠を確認してください。"
        )
    elif round_number > 1:
        history_text = log_path.read_text(encoding="utf-8-sig").strip() if log_path.is_file() else "（roundtrip-log.md が見つかりません）"
    else:
        history_text = "初回のため履歴なし。"

    stage6_diff_section = ""
    context_changes: list[str] = []
    if review_mode == "six-stage" and stage == 6:
        prev_ctx_path = round_base / "REVIEW_CONTEXT.json"
        if prev_ctx_path.is_file():
            try:
                prev_ctx = json.loads(prev_ctx_path.read_text(encoding="utf-8-sig"))
                context_changes = _diff_context(prev_ctx, context_data)
            except (OSError, json.JSONDecodeError):
                context_changes = []
        if context_changes:
            lines = "\n".join(f"- {c}" for c in context_changes)
            stage6_diff_section = (
                "\n## 2.5 工程1（REVIEW_CONTEXT.json）からの変更検出\n"
                f"工程1開始時から以下の変更が検出されています（変更されたルール・スクリプト・原稿を踏まえて最終確認してください）:\n{lines}\n"
            )
        else:
            stage6_diff_section = "\n## 2.5 工程1（REVIEW_CONTEXT.json）からの変更検出\n- 工程1の `REVIEW_CONTEXT.json` と比較して変更なし（または工程1未実行）。\n"

    if review_mode == "six-stage" and stage == 1:
        scope = (
            "独立6工程レビュー（工程1〜5・読み取り専用・盲検）："
            "工程1=要件＆DB表現境界、工程2=論旨シャープネス（置換テスト・逆転条件・比較対照）、"
            "工程3=一次資料・引用・統計母集団・時制・AI注記・事実確度、"
            "工程4=tsuzuri構造＆cold-read（TSUZURI_NO_GITIGNORE=1＋一時TSUZURI_REGISTRY）、"
            "工程5=yomiyasu当事者文体（AI目線・防衛的AI語の排除、自然な範囲明示を防衛語へ戻させない、"
            "本人の発言・素材・既稿由来の核の文〈Keep候補〉の保護と無難な箇所の掘り起こし提案）。"
        )
    elif review_mode == "six-stage" and stage == 6:
        scope = (
            "独立6工程レビュー（工程6・修正反映後の総合最終確認）："
            "工程1〜5で挙がった重大・中程度指摘の解消、核の文（Keep候補）が弱体化・丸め込みされていないこと、"
            "DOCX構造検証（validate_artifacts.py）、AI目線・防衛的AI語への逆戻りがないこと、"
            "および draft_audit.py audit / compare の結果を確認する。"
        )
    elif round_number == 1:
        scope = (
            "初回査読：一般論に落ちていないか（置換テスト・逆転条件）、一次資料・記録との照合、"
            "AI感（監査官調の漏れ・スライド見出し・定型句）、事実確度の根拠、"
            "および本人の発言・素材・既稿由来の核の文（Keep候補）と声の弱体化を全文で確認する。"
        )
    else:
        scope = (
            f"第{round_number}回査読：前回指摘への修正差分、未解決の重大・中程度論点、"
            "AI目線・防衛的AI語（「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」等）の残存、"
            "核の文（Keep候補）が丸められていないか、および因果・計測・時制の逸脱とAI注記・引用番号の欠落がないかを重点確認する"
            "（自然な範囲明示を不自然な防衛語へ戻させない）。軽微な同義語言い換えだけで追加往復しない。"
        )

    title_mode = (
        f"独立6工程レビュー引き継ぎパケット（Round {round_number} / Stage {stage} / Target: {target_agent}）"
        if review_mode == "six-stage"
        else f"クロスエージェント査読引き継ぎパケット（Round {round_number} / Max {max_rounds}）"
    )
    db_display = f"`{db_meta['filename']}` (SHA-256: `{db_meta['sha256'][:12]}...`)" if db_meta else "未解決"

    handoff_content = f"""# {title_mode}

- **案件名**：`{safe_name}`
- **生成日時**：{datetime.now().strftime("%Y-%m-%d %H:%M")}
- **対象エージェント**：`{target_agent}`（モード：`{review_mode}` / Stage `{stage}`）
- **対象原稿パス**：`{draft_path.resolve()}`
- **対象原稿 SHA-256**：`{draft_sha}`
- **関連Wordファイル**：{docx_info}
- **最新共通素材DB**：{db_display}
- **今回の査読範囲**：{scope}

> 査読役ルール：読み取りと構造化指摘に徹し、同じファイルを直接書き換えないでください。別案件をこのスレッドに混ぜないでください。自然な範囲明示（「共有チャンネルを見返すだけでは分からない」等）を「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」等の防衛的AI語へ戻す修正案は出さないでください。本人の発言・素材・一次記録・本人が書いた文に由来する核の文（Keep候補）は、事実誤認・要項違反・論理破綻・字数超過のいずれかに該当しない限り削る・受け身へ弱める提案を出さないでください。無難に丸まった箇所を指摘するときも、感情や体験を創作せず「本人に聞く1問」または「既存素材から引き上げる細部」を提案してください。

## 1. 案件ブリーフ（要件・DB境界）
{brief_text}

## 2. 前回までの往復履歴
{history_text}
{stage6_diff_section}
## 3. 必須の返却フォーマット
工程5または文体査読では、指摘の前に「残すべき核の文（Keep候補：2〜3文、本人の発言・素材・既稿由来のみ）」を挙げてください。各指摘は次の形式で返してください（新しい主張や感情を事実として創作しないこと）：
```text
指摘ID: R{round_number}-01
対象: 章節・段落冒頭
重要度: 重大 / 中程度 / 軽微
分類: 一般論 / 事実確度・因果 / 引用・原典 / AI感・文体 / 声の弱体化・掘り起こし / 文字数・要件
問題と根拠:
確認範囲:
修正案: 元の文 → 差し替え案（声の掘り起こし時は「本人に聞く1問」または「既存素材の引き上げ案」）
反映後に必要な検証:
```

## 4. 対象原稿全文（スナップショット）
```markdown
{draft_text.strip()}
```
"""

    return_prompt_content = f"""japanese-scholarship-writing スキルを使い、review-handoff モードで案件 `{safe_name}` の Round {round_number}（mode={review_mode}, stage={stage}）査読結果を反映してください。

- 対象原稿：{draft_path.resolve()}
- 対象 SHA-256：{draft_sha}
- 手順：
  1. 指摘ごとに「採用 / 不採用 / 要本人確認」を判定し、`{log_path}` へ理由を記録する。
     ※防衛的AI語へ戻す提案、軽微な同義語言い換え、および事実誤認・要項違反・論理破綻・字数超過に当たらない Keep候補（本人の発言・素材・既稿由来の核の文）の削除・弱体化提案は不採用とする。
  2. 採用分のみ対象原稿へ反映し、`draft_audit.py compare`・`draft_audit.py audit`・必要時 `validate_artifacts.py` を実行して事実確度の昇格・AI注記脱落・文字数超過・DOCX不整合がないことを検証する。
  3. 重大・中程度の問題が解消していれば完了とする（最大 {max_rounds} 往復、軽微な言い換えのみの継続は不可）。

--- ここに査読指摘を貼り付けてください ---
"""

    handoff_path.write_text(handoff_content, encoding="utf-8")
    return_prompt_path.write_text(return_prompt_content, encoding="utf-8")
    context_path.write_text(json.dumps(context_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if stage == 1:
        neutral_body = (
            f"review-core と japanese-scholarship-writing の `references/six-stage-review.md` に従い、"
            f"案件 `{safe_name}` の Round {round_number} 独立6工程レビュー（工程1〜5）を実施してください。\n\n"
            f"- パケット: `{handoff_path}`\n"
            f"- コンテキスト: `{context_path}`（対象 SHA-256: `{draft_sha}`）\n"
            f"- 工程1〜5は読み取り専用・盲検で独立実行し、原稿を直接編集しないでください。\n"
            f"- 工程4の `tsuzuri` は必ず `TSUZURI_NO_GITIGNORE=1` と一時 `TSUZURI_REGISTRY` を設定して実行してください。\n"
            f"- 工程5では AI目線・防衛的AI語を検出しつつ、自然な範囲明示を防衛語へ戻さないでください。"
            f"また指摘の前に本人の発言・素材・既稿由来の核の文（Keep候補：2〜3文）を挙げ、事実誤認・要項違反・論理破綻・字数超過以外の理由で削らないこと、"
            f"無難な箇所は感情を創作せず本人に聞く問いや既存素材の引き上げを提案してください。\n"
            f"- 並列検証を起動できなかった場合は単独確認として正直に報告してください。"
        )
    else:
        neutral_body = (
            f"review-core と japanese-scholarship-writing の `references/six-stage-review.md` に従い、"
            f"案件 `{safe_name}` の Round {round_number} 工程6（修正反映後の総合最終確認）を実施してください。\n\n"
            f"- パケット: `{handoff_path}`\n"
            f"- コンテキスト: `{context_path}`（対象 SHA-256: `{draft_sha}`）\n"
            f"- 工程1〜5の指摘解消、核の文（Keep候補）が弱体化していないこと、DOCX検証（`validate_artifacts.py`）、`draft_audit.py compare` / `audit`、および変更検出項目を確認してください。"
        )
    review_prompt_path.write_text(neutral_body + "\n", encoding="utf-8")

    swarm_written: str | None = None
    adapter_prompt_path: str | None = str(review_prompt_path)
    if review_mode == "six-stage" and resolved_adapter == "antigravity":
        swarm_prompt_path.write_text("/swarm " + neutral_body + "\n", encoding="utf-8")
        swarm_written = str(swarm_prompt_path)
        adapter_prompt_path = swarm_written
    elif review_mode == "six-stage" and resolved_adapter == "t3-cross-swarm":
        t3_prompt_path.write_text("/cross-swarm " + neutral_body + "\n", encoding="utf-8")
        adapter_prompt_path = str(t3_prompt_path)
    elif review_mode == "six-stage" and resolved_adapter == "codex":
        codex_prompt_path.write_text(
            "読み取り専用の独立 Verifier（`.codex/agents/scholarship-verifier.toml`）として評価してください。再委譲・ファイル編集は禁止です。\n\n"
            + neutral_body
            + "\n",
            encoding="utf-8",
        )
        adapter_prompt_path = str(codex_prompt_path)

    if not log_path.exists():
        log_path.write_text(f"# 往復査読履歴：{safe_name}\n\n", encoding="utf-8")
    with log_path.open("a", encoding="utf-8") as f:
        f.write(
            f"## Round {round_number} ({review_mode}/stage-{stage}/{resolved_adapter}, {datetime.now().strftime('%Y-%m-%d %H:%M')})\n"
            f"- 対象：`{draft_path.name}` (SHA-256: `{draft_sha[:12]}...`)\n"
            f"- 状態：査読待ち\n\n"
        )

    return {
        "case": safe_name,
        "round": round_number,
        "max_rounds": max_rounds,
        "review_mode": review_mode,
        "stage": stage,
        "adapter": resolved_adapter,
        "target_agent": resolved_target,
        "draft_sha256": draft_sha,
        "docx_sha256": docx_sha,
        "handoff_path": str(handoff_path),
        "review_prompt_path": str(review_prompt_path),
        "adapter_prompt_path": adapter_prompt_path,
        "return_prompt_path": str(return_prompt_path),
        "context_path": str(context_path),
        "swarm_prompt_path": swarm_written,
        "context_changes": context_changes,
        "log_path": str(log_path),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="独立6工程レビュー／クロスエージェント査読用の引き継ぎパケットを生成する")
    ap.add_argument("case_name", help="案件フォルダ名（applications/<case_name>/）")
    ap.add_argument("--root", default=".", help="ワークスペースルート（既定：カレントディレクトリ）")
    ap.add_argument("--round", type=int, default=1, help="査読ラウンド番号（1〜4）")
    ap.add_argument("--max-rounds", type=int, choices=(3, 4), default=3, help="最大往復数（既定3、明示指定時のみ4）")
    ap.add_argument("--review-mode", choices=("standard", "six-stage"), default="standard", help="査読モード（既定: standard）")
    ap.add_argument("--stage", type=int, choices=(1, 6), default=1, help="six-stage 時の工程区分（1=工程1〜5開始、6=工程6最終確認）")
    ap.add_argument("--adapter", choices=("generic", "antigravity", "codex", "t3-cross-swarm", "standalone"), default=None, help="出力する環境アダプタ（既定: generic）")
    ap.add_argument("--target", choices=("antigravity", "codex"), default=None, help="後方互換エイリアス（--adapter を推奨）")
    ap.add_argument("--draft", required=True, help="対象となるMarkdown原稿ファイルパス")
    ap.add_argument("--docx", help="併せて確認するWordファイルパス（任意）")
    ap.add_argument("--db", help="明示指定する共通素材DBパス")
    ap.add_argument("--force", action="store_true", help="既存のラウンドフォルダ内容を上書きする")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        res = prepare_review_round(
            args.case_name,
            root=Path(args.root),
            round_number=args.round,
            draft_path=Path(args.draft),
            docx_path=Path(args.docx) if args.docx else None,
            max_rounds=args.max_rounds,
            review_mode=args.review_mode,
            stage=args.stage,
            target_agent=args.target,
            adapter=args.adapter,
            db_arg=args.db,
            force=args.force,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Prepared Round {res['round']}/{res['max_rounds']} ({res['review_mode']}/stage-{res['stage']}): {res['handoff_path']}")
            print(f"Context: {res['context_path']}")
            if res["swarm_prompt_path"]:
                print(f"Swarm prompt: {res['swarm_prompt_path']}")
            print(f"Return prompt: {res['return_prompt_path']}")
        return 0
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
