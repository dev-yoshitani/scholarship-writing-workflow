#!/usr/bin/env python3
"""Interactive and CLI launcher for scholarship-writing-workflow (Antigravity-primary + Codex second opinion)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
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

from init_application import init_application, validate_case_name  # noqa: E402

ACTIONS: list[tuple[str, str, str]] = [
    ("new", "Generic", "新規作成〜検証まで一気通貫（環境中立）"),
    ("continue", "Generic", "続きを進める（中断・別チャットから再開）"),
    ("edit", "Generic", "局所修正（誤字・表現・部分改稿）"),
    ("review", "Generic", "独立6工程レビュー（環境中立／アダプタ別）"),
    ("apply-review", "Generic", "外部査読の指摘を反映する"),
    ("ag-new", "Antigravity", "新規作成〜検証まで一気通貫（Antigravity アダプタ）"),
    ("ag-continue", "Antigravity", "続きを進める（Antigravity アダプタ）"),
    ("ag-edit", "Antigravity", "局所修正（Antigravity アダプタ）"),
    ("ag-review", "Antigravity", "独立6工程レビュー（Antigravity /swarm アダプタ）"),
    ("ag-apply-review", "Antigravity", "外部査読の指摘を反映する（Antigravity アダプタ）"),
    ("codex-second-opinion", "Codex", "セカンドオピニオン独立確認（Codex Verifier アダプタ・読み取り専用）"),
    ("codex-write", "Codex", "執筆・修正を担当させる（Codex アダプタ）"),
]
ACTION_KEYS = {k for k, _, _ in ACTIONS}


def _default_workspace_root() -> Path:
    parents = SCRIPT_DIR.parents
    if len(parents) >= 5 and parents[2].name == "skills" and parents[3].name == ".agents":
        return parents[4].resolve()
    return Path.cwd().resolve()


def _is_link(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
    except OSError:
        return True
    return False


def _pick_latest_file(output_dir: Path, suffix: str) -> str | None:
    if not output_dir.is_dir():
        return None
    cands = [
        p
        for p in output_dir.iterdir()
        if p.is_file() and p.suffix.lower() == suffix and not p.name.startswith("~$") and not p.name.startswith(".")
    ]
    if not cands:
        return None
    cands.sort(key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    return cands[0].name


def _detect_track(case_dir: Path) -> str:
    brief = case_dir / "work" / "application_brief.md"
    if brief.is_file():
        text = brief.read_text(encoding="utf-8-sig")
        if "`short`" in text or "トラック：short" in text:
            return "short"
        if "`essay`" in text or "トラック：essay" in text:
            return "essay"
    if (case_dir / "work" / "thesis_gate.md").is_file() or (case_dir / "work" / "evidence_ledger.md").is_file():
        return "essay"
    return "short"


def list_cases(root: Path) -> list[dict[str, Any]]:
    apps_dir = root.resolve() / "applications"
    if not apps_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(apps_dir.iterdir(), key=lambda x: x.name.lower()):
        if not p.is_dir() or p.name.startswith(".") or _is_link(p):
            continue
        out_dir = p / "output"
        items.append(
            {
                "name": p.name,
                "track": _detect_track(p),
                "brief": (p / "work" / "application_brief.md").is_file(),
                "draft_md": _pick_latest_file(out_dir, ".md"),
                "docx": _pick_latest_file(out_dir, ".docx"),
                "review_rounds": len(list((p / "review").glob("round-*"))) if (p / "review").is_dir() else 0,
            }
        )
    return items


def build_prompt(case_name: str, action: str, *, track: str, adapter: str | None = None) -> str:
    if action not in ACTION_KEYS:
        raise ValueError(f"不明なアクションです: {action}")
    safe = validate_case_name(case_name)
    case_rel = f"applications/{safe}"
    is_essay = track == "essay"
    scripts = ".agents/skills/japanese-scholarship-writing/scripts"

    if action in ("new", "ag-new"):
        resolved_adapter = adapter or ("antigravity" if action == "ag-new" else "generic")
        if is_essay:
            review_hint = (
                "独立6工程レビュー（Antigravity `/swarm` アダプタ）"
                if resolved_adapter == "antigravity"
                else "独立6工程レビュー（`review-core`＋利用環境のアダプタ）"
            )
            return (
                f"japanese-scholarship-writing と review-core を使い、案件 `{safe}`（track: essay）を"
                f"調査・構成・執筆・検証まで Author として完結させてください。\n\n"
                f"- 案件フォルダ: `{case_rel}/`（資料は `input/`、作業記録は `work/`、成果物は `output/`）\n"
                f"- 開始手順:\n"
                f"  1. `python -B -X utf8 {scripts}/resolve_material_db.py --json` で最新の共通素材DBを確認し、本文へ個人情報を漏らさず表現境界を守る。\n"
                f"  2. `work/application_brief.md` と `work/thesis_gate.md`（Stage 1：中心問い・主張・置換テスト・逆転条件・比較対照・確認質問最大3問）を確定し、必要なら先に確認を挟む。\n"
                f"  3. 本文作成後、`tsuzuri`（構造・cold-read、`review-core/references/tsuzuri-isolated.md` 準拠で非汚染実行）→ `yomiyasu`（当事者文体）→ "
                f"`draft_audit.py audit --auto-db --yomiyasu-lint` → 必要時 `build_docx.py` ＋ `validate_artifacts.py` を実行する。\n"
                f"- 表現厳守: AI目線および防衛的AI語（`review-core/references/anti-ai-style-core.md` 参照）を使わず、書き手本人の自然な範囲明示で書く。\n"
                f"- 完了前: 長文の最終提出版にする前に、必要に応じて{review_hint}を実施する。"
            )
        return (
            f"japanese-scholarship-writing スキルを使い、案件 `{safe}`（track: short）の奨学金申請書を作成してください。\n\n"
            f"- 案件フォルダ: `{case_rel}/`（設問・資料は `input/`、要件メモは `work/application_brief.md`、成果物は `output/`）\n"
            f"- 手順:\n"
            f"  1. `python -B -X utf8 {scripts}/resolve_material_db.py --json` で最新共通素材DBを確認する（健康・家計情報は本人明示許可時のみ）。\n"
            f"  2. 設問の文字数条件・軸を確認し、本人視点の自然な日本語で執筆する。\n"
            f"  3. `draft_audit.py audit --count-mode form --auto-db --yomiyasu-lint` で文字数・表現・DB境界を検証し、`[yomiyasu]` の指摘を見て AI感を局所的に除く（`yomiyasu` の SKILL.md は読まない）。\n"
            f"- 注意: short トラックでは過度に重い手順を省き、簡潔に一気通貫で仕上げる。防衛的AI語やAI目線は使わない。"
        )

    if action in ("continue", "ag-continue"):
        return (
            f"japanese-scholarship-writing スキルを使い、案件 `{safe}`（track: {track}）の作業を続きから再開してください。\n\n"
            f"- 最初に `python -B -X utf8 {scripts}/resolve_material_db.py --json` で最新共通素材DBを確認し、`{case_rel}/work/` の最新メモと `{case_rel}/output/` の最新原稿から未完了の工程を引き継ぐ。\n"
            f"- 原稿を修正した場合は、`yomiyasu`（構成変更時は `tsuzuri` も）→ `draft_audit.py compare` → `draft_audit.py audit --auto-db --yomiyasu-lint`（Word提出時は `validate_artifacts.py` も）を実行する。\n"
            f"- 表現厳守: AI目線・防衛的AI語（「記録から確認できておらず」「資料から読み取れない」等）へ逆戻りさせない。"
        )

    if action in ("edit", "ag-edit"):
        return (
            f"japanese-scholarship-writing スキルを使い、案件 `{safe}`（track: {track}）の局所修正を行ってください。\n\n"
            f"- `{case_rel}/output/` の最新原稿を確認し、指示された箇所と影響範囲だけを変更する（不要な全面書き直しをしない）。\n"
            f"- 修正後は `draft_audit.py compare <変更前> <変更後>` と `draft_audit.py audit --auto-db --yomiyasu-lint` で文字数・引用・AI注記・事実確度の劣化がないことを確認する。\n"
            f"- 防衛的AI語へ逆戻りさせない。\n\n"
            f"【修正してほしい箇所】\n（ここに修正内容を記入）"
        )

    if action in ("review", "ag-review"):
        resolved_adapter = adapter or ("antigravity" if action == "ag-review" else "generic")
        prefix = "/swarm " if resolved_adapter == "antigravity" else ("/cross-swarm " if resolved_adapter == "t3-cross-swarm" else "")
        return (
            f"{prefix}review-core と japanese-scholarship-writing の `references/six-stage-review.md` に従い、"
            f"案件 `{safe}`（track: {track}）の最新原稿に対して独立6工程レビューを実施してください。\n\n"
            f"- 準備:\n"
            f"  - 必要なら `prepare_review_round.py {safe} --review-mode six-stage --stage 1 --adapter {resolved_adapter} --draft <最新md>` で `HANDOFF.md` と `REVIEW_CONTEXT.json` を作成する。\n"
            f"- 工程1〜5（独立検査・先行判定の盲検維持・原稿直接編集禁止）:\n"
            f"  - 工程1: 募集要項・文字数・最新DB表現境界\n"
            f"  - 工程2: 論旨シャープネス（一般論・置換テスト・逆転条件・比較対照）\n"
            f"  - 工程3: 一次資料・引用番号・統計母集団・時制・AI注記・事実確度\n"
            f"  - 工程4: `tsuzuri` 構造・cold-read 検査（`TSUZURI_NO_GITIGNORE=1`＋一時 `TSUZURI_REGISTRY`、`.gitignore` 非汚染）\n"
            f"  - 工程5: `yomiyasu` 当事者文体検査（AI目線・防衛的AI語の排除、自然な範囲明示を防衛語へ戻さない）\n"
            f"- 工程6（修正反映後の総合最終確認）:\n"
            f"  - 重大・中程度の指摘を反映し、`draft_audit.py compare` / `audit` と必要時 `build_docx.py` ＋ `validate_artifacts.py` で最終確認する。\n"
            f"- 注意: 並列独立査読を起動できなかった場合は単独確認として正直に報告し、並列検証済みと偽装しない。"
        )

    if action in ("apply-review", "ag-apply-review"):
        return (
            f"japanese-scholarship-writing スキル（review-handoff モード）を使い、案件 `{safe}` に外部査読の確認指摘を反映してください。\n\n"
            f"- 手順:\n"
            f"  1. 各指摘を「採用 / 不採用 / 要本人確認」に仕分け、`{case_rel}/review/roundtrip-log.md` に理由を記録する。\n"
            f"     ※防衛的AI語（「記録から確認できておらず」「資料から読み取れない」等）へ戻す提案や、軽微な同義語言い換えは不採用とする。\n"
            f"  2. 採用分を反映し、必要なら `build_docx.py` で DOCX を再ビルドしたうえで `draft_audit.py compare`・`draft_audit.py audit`・`validate_artifacts.py` を実行する。\n\n"
            f"--- ここに外部査読からの指摘を貼り付けてください ---"
        )

    if action == "codex-second-opinion":
        return (
            f"$japanese-scholarship-writing の `references/codex-delegation.md` に従い、"
            f"案件 `{safe}` の最新原稿について Codex によるセカンドオピニオン独立確認（読み取り専用）を行ってください。\n\n"
            f"- 役割: Antigravity で作成した原稿に対する独立した第三者確認（`.codex/agents/scholarship-verifier.toml` の `scholarship_verifier` を使用、再委譲禁止）。\n"
            f"- 禁止事項: 原稿・`input/`・`work/`・共通素材DB・設定ファイルを直接編集しないこと。\n"
            f"- 評価方針: 先行レビュー判定を見ずに独立評価する。一般論・置換テスト・逆転条件、一次資料・統計母集団・時制・AI注記、最新DB表現境界、AI目線・防衛的AI語の残存を確認する。\n"
            f"- 表現原則: 「共有チャンネルを見返すだけでは分からない」等の自然な範囲明示を、「記録から確認できておらず」「資料から読み取れない」「履歴からたどれない」といった防衛的AI語へ戻す修正案は出さない。\n"
            f"- 返却形式: 重大 / 中程度 / 軽微 に分類した構造化指摘（対象・根拠・確認範囲・修正案）のみを返す。"
        )

    # codex-write
    return (
        f"$japanese-scholarship-writing を使い、案件 `{safe}`（track: {track}）の執筆・修正・検証を Codex 主担当で進めてください。\n\n"
        f"- 開始時に `python -B -X utf8 {scripts}/resolve_material_db.py --json` で最新共通素材DBを確認する。\n"
        f"- `essay` の場合は `tsuzuri`（一時 `TSUZURI_REGISTRY`, `TSUZURI_NO_GITIGNORE=1`）→ `yomiyasu` → `draft_audit.py audit --auto-db --yomiyasu-lint` → 必要時 `build_docx.py` ＋ `validate_artifacts.py` を実施し、最終版は `scholarship_verifier` で独立確認する。\n"
        f"- `short` の場合は `yomiyasu` の SKILL.md を読まず、`draft_audit.py audit --count-mode form --auto-db --yomiyasu-lint` の指摘だけで簡潔に仕上げる。\n"
        f"- 防衛的AI語やAI目線を使わず、自然な本人視点で書く。"
    )


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows以外の環境のためクリップボード自動コピーを省略しました"
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
            input=text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return True, "Set-Clipboard"
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc = subprocess.run(
            ["clip"],
            input=text.encode("utf-16-le"),
            capture_output=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return True, "clip"
    except (OSError, subprocess.SubprocessError):
        pass
    return False, "クリップボードへのコピーに失敗しました（START_PROMPT.txt からコピーしてください）"


def write_start_prompt(case_name: str, action: str, *, root: Path, track: str | None = None, adapter: str | None = None, clipboard: bool = True) -> dict[str, Any]:
    ws = root.resolve()
    safe = validate_case_name(case_name)
    case_dir = ws / "applications" / safe
    if not case_dir.is_dir():
        raise FileNotFoundError(f"案件フォルダが見つかりません: {case_dir}")
    if _is_link(case_dir):
        raise ValueError("リンク/ジャンクションの案件フォルダには書き込めません")

    resolved_track = track or _detect_track(case_dir)
    prompt = build_prompt(safe, action, track=resolved_track, adapter=adapter)
    out_path = case_dir / "START_PROMPT.txt"
    if out_path.exists() and _is_link(out_path):
        raise ValueError("START_PROMPT.txt がリンク/ジャンクションのため書き込みを中止しました")
    out_path.write_text(prompt + "\n", encoding="utf-8")

    copied = False
    clip_msg = "skipped"
    if clipboard:
        copied, clip_msg = copy_to_clipboard(prompt)

    return {
        "case": safe,
        "track": resolved_track,
        "action": action,
        "prompt_path": str(out_path),
        "clipboard_copied": copied,
        "clipboard_method": clip_msg,
        "prompt": prompt,
    }


def _interactive_flow(root: Path, clipboard: bool) -> int:
    print("=" * 68)
    print(" 奨学金・小論文ワークフロー 起動ランチャー（Antigravity 主担当）")
    print("=" * 68)
    print(f"ワークスペース: {root.resolve()}\n")

    cases = list_cases(root)
    print("[0] 新規案件を作成する")
    for idx, c in enumerate(cases, start=1):
        md_tag = c["draft_md"] or "未作成"
        docx_tag = "DOCXあり" if c["docx"] else "DOCXなし"
        print(
            f"[{idx}] {c['name']}  ({c['track']}) | 原稿:{md_tag} | {docx_tag} | 査読:{c['review_rounds']}回"
        )

    sel = input("\n案件番号を選択してください [0]: ").strip() or "0"
    if sel == "0":
        raw_name = input("新しい案件フォルダ名（例: showa_ikeda_46 / foundation_a_2026）: ").strip()
        if not raw_name:
            print("キャンセルしました。")
            return 1
        safe = validate_case_name(raw_name)
        t_sel = input("トラックを選択してください [1] essay（長文・懸賞論文・既定） / [2] short（申請書50〜1200字）: ").strip() or "1"
        track = "short" if t_sel == "2" else "essay"
        init_res = init_application(safe, root=root, track=track)
        print(f"\n作成しました: {init_res['case_dir']} (DB: {init_res['db_info']})")
        case_name = safe
    else:
        if not sel.isdigit() or not (1 <= int(sel) <= len(cases)):
            print("無効な番号です。", file=sys.stderr)
            return 2
        chosen = cases[int(sel) - 1]
        case_name = chosen["name"]
        track = chosen["track"]

    print(f"\n対象案件: {case_name} (track: {track})")
    print("実行するアクションを選択してください（既定 = 1: Antigravity 一気通貫）:")
    for idx, (key, tool_name, desc) in enumerate(ACTIONS, start=1):
        print(f"  [{idx}] [{tool_name:11s}] {desc} ({key})")

    act_sel = input("\nアクション番号 [1]: ").strip() or "1"
    if not act_sel.isdigit() or not (1 <= int(act_sel) <= len(ACTIONS)):
        print("無効なアクション番号です。", file=sys.stderr)
        return 2
    action_key = ACTIONS[int(act_sel) - 1][0]

    res = write_start_prompt(case_name, action_key, root=root, track=track, clipboard=clipboard)
    print("\n" + "-" * 68)
    print(f"プロンプトを保存しました: {res['prompt_path']}")
    if res["clipboard_copied"]:
        print(f"クリップボードへコピー済み（{res['clipboard_method']}）— そのままチャットへ貼り付けて開始できます。")
    else:
        print(f"クリップボード: {res['clipboard_method']}")
    print("-" * 68)
    print(res["prompt"])
    print("-" * 68)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="奨学金・小論文案件の対話型起動ランチャー（Antigravity主担当＋Codexセカンドオピニオン）")
    ap.add_argument("--root", help="ワークスペースルート（既定：自動検出）")
    ap.add_argument("--case", help="非対話モードで対象案件名を指定")
    ap.add_argument("--new", action="store_true", help="非対話モードで案件フォルダが存在しない場合に作成する")
    ap.add_argument("--track", choices=("essay", "short"), help="案件トラック（省略時は自動判定、新規時は essay）")
    ap.add_argument("--action", choices=sorted(ACTION_KEYS), default="ag-new", help="生成するアクション（既定: ag-new）")
    ap.add_argument("--no-clip", action="store_true", help="クリップボードへの自動コピーを抑止する")
    ap.add_argument("--json", action="store_true", help="非対話結果をJSON出力する")
    args = ap.parse_args()

    ws = Path(args.root).resolve() if args.root else _default_workspace_root()
    try:
        if args.case:
            safe = validate_case_name(args.case)
            case_dir = ws / "applications" / safe
            if not case_dir.is_dir():
                if not args.new:
                    raise FileNotFoundError(f"案件フォルダが見つかりません（新規作成する場合は --new を付けてください）: {case_dir}")
                init_application(safe, root=ws, track=args.track or "essay")
            res = write_start_prompt(
                safe,
                args.action,
                root=ws,
                track=args.track,
                clipboard=not args.no_clip,
            )
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(f"Generated: {res['prompt_path']} (action={res['action']}, clipboard={res['clipboard_copied']})")
            return 0
        return _interactive_flow(ws, clipboard=not args.no_clip)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
