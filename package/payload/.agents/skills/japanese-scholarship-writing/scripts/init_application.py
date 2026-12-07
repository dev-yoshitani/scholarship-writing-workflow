#!/usr/bin/env python3
"""Initialize an isolated per-application working folder inside applications/<case_name>/."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from resolve_material_db import get_db_metadata, resolve_db  # noqa: E402

FORBIDDEN_CHARS = set('<>:"/\\|?*')
RESERVED_WIN = {"CON", "NUL", "AUX", "PRN", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def validate_case_name(name: str) -> str:
    cleaned = name.strip()
    if (
        not cleaned
        or cleaned in {".", ".."}
        or cleaned.endswith((".", " "))
        or any(c in FORBIDDEN_CHARS or ord(c) < 32 for c in cleaned)
    ):
        raise ValueError("案件名にはパス区切りや禁止文字を含めず、安全なフォルダ名を指定してください")
    if cleaned.split(".")[0].upper() in RESERVED_WIN:
        raise ValueError(f"Windows予約名は使用できません: {cleaned}")
    return cleaned


def _brief_template(case_name: str, track: str, db_info: str) -> str:
    return f"""# 応募案件ブリーフ：{case_name}

- 作成日時：{datetime.now().strftime("%Y-%m-%d %H:%M")}
- トラック：`{track}`
- 参照した最新共通素材DB：{db_info}

## 公式募集要項・条件
- 財団・主催者：
- 賞・奨学金名／年度：
- 主題・設問原文：
- 文字数上限・計数条件（見出し/表/空白/改行/参考文献の扱い）：
- 提出形式（Webフォーム / Word .docx / PDF）：
- 生成AIに関する規定・注記義務：

## 今回の中心軸・使用範囲
- 採用する軸（例：TSRP×電気推進 / 衛星通信×医療アクセス / 個別課題）：
- 健康情報・家計情報の使用可否（本人明示許可の有無）：
- 本文に含めない非公開情報：
"""


def _thesis_gate_template(case_name: str) -> str:
    return f"""# Stage 1 論旨シャープネスゲート：{case_name}

1. **中心となる問い（1文）**：
2. **中心主張（1文）**：
3. **置換テスト（他団体・他手段へ置き換えても成立しない固有条件）**：
   - 置き換えが効かない理由：
4. **判断が逆転する条件（同一事例・条件下の分岐）**：
   - 条件Aのとき：
   - 条件Bのとき：
5. **公平な比較対照・不利条件（交絡変数の統制）**：
   - 比較する条件群：
   - 想定する不利条件・限界：
6. **本人への確認質問（論旨を左右するものだけ最大3問）**：
   1. 
   2. 
   3. 
"""


def _evidence_ledger_template(case_name: str) -> str:
    return f"""# 根拠・一次資料照合台帳：{case_name}

> 注意：このファイルは調査・照合用の作業台帳です。「確認した抜粋では〜」「現時点で未確認」などの文言を論文本文へそのまま転記しないでください。

## 1. 確認済み一次資料（URL・PDF）
| 番号 | 資料名・発行元 | 参照URL / 所在 | 確認日 | 確認できた事実・頁・母集団 | 未確認・制約 |
| --- | --- | --- | --- | --- | --- |
| [1] |  |  |  |  |  |

## 2. 本人経験・一次記録との突合
| 対象事例 | 本人申告内容 | 一次記録（議事録・ログ・計測値）との照合結果 | 採用できる確度範囲 |
| --- | --- | --- | --- |
|  |  |  |  |

## 3. 生成AI利用注記の記録（改稿ごとに同期）
- 利用したツール：
- 利用した作業内容：
- 反映した章・節・参考文献：
"""


def init_application(
    case_name: str,
    *,
    root: Path,
    track: str = "essay",
    db_arg: str | None = None,
    force: bool = False,
) -> dict[str, object]:
    safe_name = validate_case_name(case_name)
    case_dir = root.resolve() / "applications" / safe_name
    subdirs = ["input", "work", "output", "review"]
    for sub in subdirs:
        (case_dir / sub).mkdir(parents=True, exist_ok=True)

    db_info = "未解決（--db で指定してください）"
    try:
        db_path, src = resolve_db(db_arg, cwd=root)
        meta = get_db_metadata(db_path, src)
        db_info = f"{meta['filename']} (SHA256: {meta['sha256'][:12]}..., date={meta['detected_date']})"
    except FileNotFoundError:
        pass

    files_to_create = {
        case_dir / "work" / "application_brief.md": _brief_template(safe_name, track, db_info),
    }
    if track == "essay":
        files_to_create[case_dir / "work" / "thesis_gate.md"] = _thesis_gate_template(safe_name)
        files_to_create[case_dir / "work" / "evidence_ledger.md"] = _evidence_ledger_template(safe_name)

    written: list[str] = []
    skipped: list[str] = []
    for path, content in files_to_create.items():
        if path.exists() and not force:
            skipped.append(str(path))
            continue
        path.write_text(content, encoding="utf-8")
        written.append(str(path))

    return {
        "case_dir": str(case_dir),
        "track": track,
        "db_info": db_info,
        "written": written,
        "skipped": skipped,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="案件別の隔離作業フォルダ applications/<case>/ を初期化する")
    ap.add_argument("case_name", help="案件フォルダ名（例：showa_ikeda_46）")
    ap.add_argument("--root", default=".", help="ワークスペースルート（既定：カレントディレクトリ）")
    ap.add_argument("--track", choices=("short", "essay"), default="essay")
    ap.add_argument("--db", help="参照する共通素材DBのパス")
    ap.add_argument("--force", action="store_true", help="既存の作業テンプレートを上書きする")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        res = init_application(
            args.case_name,
            root=Path(args.root),
            track=args.track,
            db_arg=args.db,
            force=args.force,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Initialized: {res['case_dir']} (track={res['track']})")
            print(f"DB: {res['db_info']}")
        return 0
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
