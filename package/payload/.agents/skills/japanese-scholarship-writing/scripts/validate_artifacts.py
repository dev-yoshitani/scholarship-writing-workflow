#!/usr/bin/env python3
"""Structure-level OOXML preflight validator for Word (.docx) scholarship/essay deliverables (stdlib only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
ASSETS_BASELINES_DIR = SCRIPT_DIR.parent / "assets" / "format-baselines"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

FAIL_PLACEHOLDER_RE = re.compile(r"要本人確認|(?<![^\s\[［(（])要確認|TODO|TBD|slack\.com/archives/")
COVER_FILL_RE = re.compile(r"[［\[]要記入[^］\]]*[］\]]")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_baseline(preset: str, explicit_path: Path | None = None, search_root: Path | None = None) -> dict[str, Any]:
    candidates: list[Path] = []
    if explicit_path is not None:
        candidates.append(explicit_path)
    if search_root is not None:
        for parent in (search_root.resolve(), *search_root.resolve().parents):
            candidates.append(parent / "templates" / "format-baselines" / f"{preset}.json")
    env_ws = os.environ.get("SCHOLARSHIP_WORKSPACE", "").strip()
    if env_ws:
        candidates.append(Path(os.path.expandvars(env_ws)).expanduser() / "templates" / "format-baselines" / f"{preset}.json")
    candidates.append(ASSETS_BASELINES_DIR / f"{preset}.json")
    for cand in candidates:
        if cand.is_file():
            return json.loads(cand.read_text(encoding="utf-8-sig"))
    raise FileNotFoundError(f"書式ベースラインJSONが見つかりません: preset={preset}")


def _extract_footer_has_page_field(z: zipfile.ZipFile) -> bool:
    for name in z.namelist():
        if re.fullmatch(r"word/footer\d*\.xml", name):
            xml_text = z.read(name).decode("utf-8", errors="ignore")
            if "PAGE" in xml_text:
                return True
    return False


def _is_a4(sect_pr: ET.Element | None) -> tuple[bool, dict[str, float] | None]:
    if sect_pr is None:
        return False, None
    pg_sz = sect_pr.find(W + "pgSz")
    if pg_sz is None:
        return False, None
    w_attr = pg_sz.get(W + "w")
    h_attr = pg_sz.get(W + "h")
    if not (w_attr and h_attr and w_attr.isdigit() and h_attr.isdigit()):
        return False, None
    # 1 mm = 56.6929 twips; A4 = 11906 x 16838 twips (~210 x 297 mm)
    w_mm = round(int(w_attr) / 56.6929, 1)
    h_mm = round(int(h_attr) / 56.6929, 1)
    ok = (205.0 <= w_mm <= 215.0) and (292.0 <= h_mm <= 302.0)
    return ok, {"width_mm": w_mm, "height_mm": h_mm}


def inspect_docx(
    docx_path: Path,
    *,
    preset: str = "standard",
    baseline_path: Path | None = None,
    md_path: Path | None = None,
) -> dict[str, Any]:
    baseline = load_baseline(preset, explicit_path=baseline_path, search_root=docx_path.parent)
    result: dict[str, Any] = {
        "exists": docx_path.is_file(),
        "path": str(docx_path.resolve()) if docx_path.exists() else str(docx_path),
        "sha256": file_sha256(docx_path) if docx_path.is_file() else None,
        "preset": preset,
        "valid": False,
        "paragraphs": 0,
        "tables": 0,
        "char_count_no_ws": 0,
        "page_size_mm": None,
        "has_page_numbers": False,
        "cover_fill_markers": [],
        "md_sync": None,
        "errors": [],
        "warnings": [],
    }
    if not docx_path.is_file():
        result["errors"].append(f"DOCXファイルが見つかりません: {docx_path}")
        return result

    try:
        with zipfile.ZipFile(docx_path) as z:
            if "word/document.xml" not in z.namelist():
                result["errors"].append("不正なDOCX構造です（word/document.xml がありません）")
                return result
            doc_root = ET.fromstring(z.read("word/document.xml"))
            paragraphs = doc_root.findall(".//" + W + "p")
            tables = doc_root.findall(".//" + W + "tbl")
            result["paragraphs"] = len(paragraphs)
            result["tables"] = len(tables)

            para_texts = ["".join(t.text or "" for t in p.findall(".//" + W + "t")) for p in paragraphs]
            full_text = "\n".join(para_texts)
            no_ws = re.sub(r"\s+", "", full_text)
            result["char_count_no_ws"] = len(no_ws)

            if len(no_ws) < 30:
                result["errors"].append("DOCX本文が極端に短いか空です")

            # Check cover/fill reminders separately from FAIL placeholders
            cover_markers = COVER_FILL_RE.findall(full_text)
            if cover_markers:
                result["cover_fill_markers"] = cover_markers
                result["warnings"].append(f"提出前に手動記入が必要な欄があります: {', '.join(dict.fromkeys(cover_markers))}")

            for idx, ptxt in enumerate(para_texts, 1):
                m = FAIL_PLACEHOLDER_RE.search(ptxt)
                if m:
                    result["errors"].append(f"未確定マーカーまたは非公開URLがDOCX内に残っています (段落{idx}): {m.group(0)}")

            # Page size & page numbers
            sect_pr = doc_root.find(".//" + W + "sectPr")
            is_a4, size_mm = _is_a4(sect_pr)
            result["page_size_mm"] = size_mm
            if baseline.get("page", {}).get("paper") == "A4" and not is_a4:
                result["warnings"].append(f"用紙サイズがA4縦ではありません: {size_mm}")

            has_pn = _extract_footer_has_page_field(z)
            result["has_page_numbers"] = has_pn
            if baseline.get("structure", {}).get("page_numbers") and not has_pn:
                result["warnings"].append("フッターにページ番号（PAGEフィールド）が確認できません")

            # Required / recommended sections
            for sec in baseline.get("structure", {}).get("required_sections", []):
                if sec not in full_text:
                    result["errors"].append(f"必須セクション「{sec}」がDOCX内に見つかりません")
            for sec in baseline.get("structure", {}).get("recommended_sections", []):
                if sec not in full_text:
                    result["warnings"].append(f"推奨セクション「{sec}」がDOCX内に見当たりません（要項のAI注記規定を確認）")

            # Optional MD sync check
            if md_path is not None and md_path.is_file():
                md_raw = md_path.read_text(encoding="utf-8-sig")
                md_clean = re.sub(r"[#*`>|_\-\s]+", "", md_raw)
                md_len = len(md_clean)
                ratio = round(len(no_ws) / md_len, 3) if md_len > 0 else 0.0
                result["md_sync"] = {
                    "md_path": str(md_path.resolve()),
                    "md_sha256": file_sha256(md_path),
                    "md_chars_approx": md_len,
                    "docx_chars_no_ws": len(no_ws),
                    "length_ratio": ratio,
                }
                if md_len > 100 and (ratio < 0.70 or ratio > 1.35):
                    result["errors"].append(
                        f"MD原稿とDOCXの文字数差が大きすぎます (ratio={ratio})。最新MDからWordを再生成してください"
                    )

            result["valid"] = len(result["errors"]) == 0
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        result["errors"].append(f"DOCX読込エラー: {exc}")

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Word (.docx) 提出物の構造・必須見出し・未確定マーカー・MD同期を検査する")
    ap.add_argument("docx_file", help="検査対象の .docx ファイル")
    ap.add_argument("--preset", choices=("showa-ikeda", "rikokei", "standard"), default="standard")
    ap.add_argument("--baseline", help="明示指定する書式ベースラインJSONパス")
    ap.add_argument("--md", help="同期整合を確認する元Markdown原稿パス（任意）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    res = inspect_docx(
        Path(args.docx_file),
        preset=args.preset,
        baseline_path=Path(args.baseline) if args.baseline else None,
        md_path=Path(args.md) if args.md else None,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        tag = "PASS" if res["valid"] else "FAIL"
        print(f"[{tag}] docx={res['path']} chars={res['char_count_no_ws']} tables={res['tables']} page_numbers={res['has_page_numbers']}")
        for err in res["errors"]:
            print(f"  - FAIL: {err}")
        for warn in res["warnings"]:
            print(f"  - WARN: {warn}")
    return 0 if res["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
