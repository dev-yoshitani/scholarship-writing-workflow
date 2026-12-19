#!/usr/bin/env python3
"""Resolve the latest local scholarship material DB without embedding PII in the repository."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

DEFAULT_WORKSPACE_DIR: Path | None = None
USER_CONFIG_PATH = Path.home() / ".config" / "scholarship-writing-workflow" / "config.json"
PROJECT_CONFIG_NAME = ".scholarship-workflow.json"
DATE_RE = re.compile(r"(\d{4})[-_/年](\d{1,2})[-_/月](\d{1,2})")
DB_NAME_TOKEN = "共通素材DB"
DB_LIKE_RE = re.compile(r"(?<![a-z])db(?![a-z])|素材", re.IGNORECASE)
INSTRUCTION_FILE_NAMES = frozenset({"agents.md", "gemini.md", "claude.md", "readme.md", "changelog.md"})


def _read_toml_profile(path: Path | None = None) -> tuple[dict[str, Any] | None, Path | None]:
    raw_env = os.environ.get("SCHOLARSHIP_PROFILE", "").strip()
    target = path or (Path(os.path.expandvars(raw_env)).expanduser() if raw_env else None)
    if target is None or not target.is_file():
        return None, None
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
        return (data if isinstance(data, dict) else None), target.resolve()
    except (OSError, tomllib.TOMLDecodeError):
        return None, None


def resolve_workspace_dir(explicit: str | Path | None = None) -> Path:
    """Resolve workspace dir without hardcoded machine paths (4-level precedence)."""
    if explicit:
        return Path(os.path.expandvars(str(explicit))).expanduser()
    env_ws = os.environ.get("SCHOLARSHIP_WORKSPACE", "").strip()
    if env_ws:
        return Path(os.path.expandvars(env_ws)).expanduser()
    profile_data, profile_path = _read_toml_profile()
    if profile_data and profile_path:
        ws_sec = profile_data.get("workspace", {})
        if isinstance(ws_sec, dict) and isinstance(ws_sec.get("root"), str) and ws_sec["root"].strip():
            p = Path(os.path.expandvars(ws_sec["root"])).expanduser()
            return p if p.is_absolute() else (profile_path.parent / p).resolve()
    user_cfg = _read_json_config(USER_CONFIG_PATH)
    if user_cfg and isinstance(user_cfg.get("workspace_root"), str) and user_cfg["workspace_root"].strip():
        return Path(os.path.expandvars(user_cfg["workspace_root"])).expanduser()
    if DEFAULT_WORKSPACE_DIR is not None:
        return DEFAULT_WORKSPACE_DIR
    return Path.cwd()


def _read_json_config(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _extract_date_tuple(filename: str) -> tuple[int, int, int]:
    m = DATE_RE.search(filename)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _is_skipped_name(name: str) -> bool:
    lower = name.lower()
    return name.startswith(".") or any(tok in lower for tok in ("backup", "bak", "tmp", "copy"))


def _is_candidate_db(path: Path) -> bool:
    if not path.is_file() or path.suffix.lower() != ".md":
        return False
    if _is_skipped_name(path.name):
        return False
    return DB_NAME_TOKEN in path.name


def find_newer_unconventional_mds(db_path: Path) -> list[Path]:
    """List DB-like .md files beside db_path that miss the naming rule but look newer than it.

    Newer means a later filename date when both names carry one, otherwise a later mtime.
    Only names containing "db"/"素材" or a date are considered, and instruction files are skipped.
    """
    directory = db_path.parent
    if not directory.is_dir():
        return []
    db_date = _extract_date_tuple(db_path.name)
    try:
        db_mtime = db_path.stat().st_mtime_ns
    except OSError:
        return []
    db_resolved = db_path.resolve()
    newer: list[Path] = []
    for p in directory.iterdir():
        if not p.is_file() or p.suffix.lower() != ".md" or p.resolve() == db_resolved:
            continue
        name = p.name
        if DB_NAME_TOKEN in name or _is_skipped_name(name) or name.lower() in INSTRUCTION_FILE_NAMES:
            continue
        p_date = _extract_date_tuple(name)
        if p_date == (0, 0, 0) and not DB_LIKE_RE.search(p.stem):
            continue
        if p_date != (0, 0, 0) and db_date != (0, 0, 0):
            is_newer = p_date > db_date
        else:
            is_newer = p.stat().st_mtime_ns > db_mtime
        if is_newer:
            newer.append(p.resolve())
    return sorted(newer, key=lambda x: x.name)


def newer_unconventional_warnings(db_path: Path) -> list[str]:
    return [
        f"命名規則に合わない、より新しい .md があります: {p.name}"
        f"（ファイル名に「{DB_NAME_TOKEN}」がないため候補外。採用したDB: {db_path.name}）。"
        "最新のDBなら --db で指定するか、ファイル名を「奨学金応募文章・共通素材DB（YYYY-MM-DD更新）.md」の形に直してください。"
        for p in find_newer_unconventional_mds(db_path)
    ]


def _pick_latest_db_in_dir(directory: Path) -> Path | None:
    if not directory.is_dir():
        return None
    candidates = [p for p in directory.iterdir() if _is_candidate_db(p)]
    if not candidates:
        return None

    def sort_key(p: Path) -> tuple[int, tuple[int, int, int], int, str]:
        prefix_rank = 1 if p.name.startswith("奨学金応募文章・共通素材DB") else 0
        date_tuple = _extract_date_tuple(p.name)
        mtime_ns = p.stat().st_mtime_ns
        return (prefix_rank, date_tuple, mtime_ns, p.name)

    candidates.sort(key=sort_key, reverse=True)
    return candidates[0]


def _candidate_from_config(cfg: dict[str, Any], cfg_path: Path) -> Path | None:
    for key in ("db_path", "db_dir", "workspace_root"):
        raw = cfg.get(key)
        if not raw or not isinstance(raw, str):
            continue
        p = Path(os.path.expandvars(raw)).expanduser()
        if not p.is_absolute():
            p = (cfg_path.parent / p).resolve()
        if p.is_file():
            return p
        if p.is_dir():
            picked = _pick_latest_db_in_dir(p)
            if picked is not None:
                return picked
    return None


def resolve_db(explicit_path: str | None = None, cwd: Path | None = None) -> tuple[Path, str]:
    """Resolve the latest material DB path and return (path, resolution_source)."""
    if explicit_path:
        p = Path(os.path.expandvars(explicit_path)).expanduser()
        if p.is_file():
            return p.resolve(), "cli:--db"
        if p.is_dir():
            picked = _pick_latest_db_in_dir(p)
            if picked is not None:
                return picked.resolve(), "cli:--db(dir)"
            raise FileNotFoundError(f"指定フォルダ内に共通素材DBが見つかりません: {p}")
        raise FileNotFoundError(f"指定された共通素材DBが見つかりません: {p}")

    env_val = os.environ.get("SCHOLARSHIP_MATERIAL_DB", "").strip()
    if env_val:
        p = Path(os.path.expandvars(env_val)).expanduser()
        if p.is_file():
            return p.resolve(), "env:SCHOLARSHIP_MATERIAL_DB"
        if p.is_dir():
            picked = _pick_latest_db_in_dir(p)
            if picked is not None:
                return picked.resolve(), "env:SCHOLARSHIP_MATERIAL_DB(dir)"
        raise FileNotFoundError(f"SCHOLARSHIP_MATERIAL_DB の指定先が見つかりません: {p}")

    start_dir = (cwd or Path.cwd()).resolve()
    for parent in (start_dir, *start_dir.parents):
        cfg_path = parent / PROJECT_CONFIG_NAME
        cfg = _read_json_config(cfg_path)
        if cfg is not None:
            found = _candidate_from_config(cfg, cfg_path)
            if found is not None:
                return found.resolve(), f"project-config:{cfg_path}"

    env_ws = os.environ.get("SCHOLARSHIP_WORKSPACE", "").strip()
    if env_ws:
        ws_dir = Path(os.path.expandvars(env_ws)).expanduser()
        ws_cfg_path = ws_dir / PROJECT_CONFIG_NAME
        ws_cfg = _read_json_config(ws_cfg_path)
        if ws_cfg is not None:
            found = _candidate_from_config(ws_cfg, ws_cfg_path)
            if found is not None:
                return found.resolve(), f"env-workspace-config:{ws_cfg_path}"
        picked = _pick_latest_db_in_dir(ws_dir)
        if picked is not None:
            return picked.resolve(), f"env:SCHOLARSHIP_WORKSPACE:{ws_dir}"

    profile_data, profile_path = _read_toml_profile()
    if profile_data and profile_path:
        ws_sec = profile_data.get("workspace", {})
        if isinstance(ws_sec, dict):
            found = _candidate_from_config(
                {"db_path": ws_sec.get("db_path"), "db_dir": ws_sec.get("db_dir"), "workspace_root": ws_sec.get("root")},
                profile_path,
            )
            if found is not None:
                return found.resolve(), f"profile:{profile_path}"

    if DEFAULT_WORKSPACE_DIR is not None:
        ws_cfg_path = DEFAULT_WORKSPACE_DIR / PROJECT_CONFIG_NAME
        ws_cfg = _read_json_config(ws_cfg_path)
        if ws_cfg is not None:
            found = _candidate_from_config(ws_cfg, ws_cfg_path)
            if found is not None:
                return found.resolve(), f"workspace-config:{ws_cfg_path}"

    user_cfg = _read_json_config(USER_CONFIG_PATH)
    if user_cfg is not None:
        found = _candidate_from_config(user_cfg, USER_CONFIG_PATH)
        if found is not None:
            return found.resolve(), f"user-config:{USER_CONFIG_PATH}"

    if DEFAULT_WORKSPACE_DIR is not None:
        picked = _pick_latest_db_in_dir(DEFAULT_WORKSPACE_DIR)
        if picked is not None:
            return picked.resolve(), f"default-dir:{DEFAULT_WORKSPACE_DIR}"

    raise FileNotFoundError(
        "共通素材DBが見つかりませんでした。--db、環境変数 SCHOLARSHIP_MATERIAL_DB / SCHOLARSHIP_WORKSPACE / "
        "SCHOLARSHIP_PROFILE、または ~/.config/scholarship-writing-workflow/config.json で指定してください。"
    )


def get_db_metadata(db_path: Path, source: str) -> dict[str, Any]:
    raw = db_path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    date_tuple = _extract_date_tuple(db_path.name)
    detected_date = (
        f"{date_tuple[0]:04d}-{date_tuple[1]:02d}-{date_tuple[2]:02d}"
        if date_tuple != (0, 0, 0)
        else None
    )
    sections = [
        line[2:].strip()
        for line in text.splitlines()
        if line.startswith("# ") and len(line) > 2
    ]
    return {
        "path": str(db_path),
        "filename": db_path.name,
        "detected_date": detected_date,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "line_count": len(text.splitlines()),
        "char_count": len(text),
        "sections": sections,
        "resolved_from": source,
    }


def extract_db_guard_phrases(db_path: Path) -> list[str]:
    """Dynamically extract forbidden/overclaim phrases from a local DB at runtime."""
    text = db_path.read_text(encoding="utf-8-sig", errors="replace")
    phrases: list[str] = []
    seen: set[str] = set()

    def add_phrase(val: str) -> None:
        cleaned = val.strip().strip("「」『』")
        if len(cleaned) >= 6 and len(cleaned) <= 80 and cleaned not in seen:
            seen.add(cleaned)
            phrases.append(cleaned)

    in_avoid_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            in_avoid_section = stripped == "# 避ける表現"
            continue
        if in_avoid_section:
            for quoted in re.findall(r"「([^」]{4,80})」", stripped):
                add_phrase(quoted)
        elif stripped.startswith("【言い過ぎになる表現】") or stripped.startswith("【避ける表現】"):
            body = re.sub(r"^【[^】]+】", "", stripped).strip()
            for part in body.split("。"):
                add_phrase(part)
    return phrases


def main() -> int:
    ap = argparse.ArgumentParser(description="最新の共通素材DBを解決してパスまたはメタ情報を表示する")
    ap.add_argument("--db", help="明示的に指定するDBファイルまたはディレクトリパス")
    ap.add_argument("--print-path", action="store_true", help="解決したファイルパスのみを1行出力する")
    ap.add_argument("--json", action="store_true", help="メタ情報をJSON形式で出力する")
    args = ap.parse_args()

    try:
        db_path, source = resolve_db(args.db)
        warnings = [] if source == "cli:--db" else newer_unconventional_warnings(db_path)
        for msg in warnings:
            print(f"WARNING: {msg}", file=sys.stderr)
        if args.print_path:
            print(str(db_path))
            return 0
        meta = get_db_metadata(db_path, source)
        if args.json:
            meta["warnings"] = warnings
            print(json.dumps(meta, ensure_ascii=False, indent=2))
        else:
            print(f"Path: {meta['path']}")
            print(f"Date: {meta['detected_date']}")
            print(f"SHA256: {meta['sha256']}")
            print(f"Source: {meta['resolved_from']}")
        return 0
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
