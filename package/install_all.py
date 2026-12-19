#!/usr/bin/env python3
"""Synchronized, backed-up installer for scholarship-writing-workflow v2.0 (Antigravity-primary + Codex)."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
PAYLOAD_DIR = PACKAGE_DIR / "payload"
SKILL_SRC = PAYLOAD_DIR / ".agents" / "skills" / "japanese-scholarship-writing"
BASELINES_SRC = SKILL_SRC / "assets" / "format-baselines"
RULES_SRC = PAYLOAD_DIR / "rules"
TEMPLATES_SRC = PAYLOAD_DIR / "templates"
YOMIYASU_WORDS_SRC = PAYLOAD_DIR / ".yomiyasu-words"
CODEX_AGENTS_SRC = PAYLOAD_DIR / ".codex" / "agents"
LAUNCHER_BAT_SRC = PAYLOAD_DIR / "START_APPLICATION.bat"


def _resolve_core_dir() -> Path | None:
    candidates: list[Path] = []
    env_writing = os.environ.get("AGENT_CORE_WRITING_DIR", "").strip()
    if env_writing:
        candidates.append(Path(env_writing).expanduser())
    try:
        from agent_core.resources import resolve_writing_dir

        candidates.append(resolve_writing_dir())
    except Exception:
        pass
    candidates.append(REPO_ROOT.parent / "agent-core" / "writing")
    for cand in candidates:
        if (cand / "manifest" / "versions.json").is_file():
            return cand.resolve()
    return None


def _load_core_resolver(core_dir: Path | None):
    if core_dir is None:
        return None
    scripts_dir = core_dir / "scripts"
    if not (scripts_dir / "skill_resolver.py").is_file():
        return None
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import skill_resolver  # type: ignore

    return skill_resolver

DEFAULT_ANTIGRAVITY_SKILLS = Path.home() / ".gemini" / "config" / "skills"
DEFAULT_CODEX_SKILLS = Path.home() / ".codex" / "skills"
DEFAULT_USER_CONFIG = Path.home() / ".config" / "scholarship-writing-workflow" / "config.json"


def resolve_install_workspace(
    explicit: str | Path | None,
    *,
    user_config: Path | None = DEFAULT_USER_CONFIG,
) -> Path:
    """Resolve install workspace without implicitly defaulting to cwd or the source repository."""
    if explicit is not None and str(explicit).strip():
        ws = Path(os.path.expandvars(str(explicit))).expanduser().resolve()
    else:
        env_ws = os.environ.get("SCHOLARSHIP_WORKSPACE", "").strip()
        if env_ws:
            ws = Path(os.path.expandvars(env_ws)).expanduser().resolve()
        else:
            ws = None
            raw_prof = os.environ.get("SCHOLARSHIP_PROFILE", "").strip()
            if raw_prof:
                prof_path = Path(os.path.expandvars(raw_prof)).expanduser()
                if prof_path.is_file():
                    import tomllib
                    try:
                        data = tomllib.loads(prof_path.read_text(encoding="utf-8-sig"))
                    except (OSError, tomllib.TOMLDecodeError):
                        data = {}
                    ws_sec = data.get("workspace", {}) if isinstance(data, dict) else {}
                    root_val = ws_sec.get("root") if isinstance(ws_sec, dict) else None
                    if isinstance(root_val, str) and root_val.strip():
                        p = Path(os.path.expandvars(root_val)).expanduser()
                        ws = (p if p.is_absolute() else (prof_path.parent / p)).resolve()
            if ws is None and user_config is not None:
                uc = Path(user_config).expanduser()
                if uc.is_file():
                    try:
                        uc_data = json.loads(uc.read_text(encoding="utf-8-sig"))
                    except (OSError, json.JSONDecodeError):
                        uc_data = {}
                    raw_root = uc_data.get("workspace_root") if isinstance(uc_data, dict) else None
                    if isinstance(raw_root, str) and raw_root.strip():
                        ws = Path(os.path.expandvars(raw_root)).expanduser().resolve()
            if ws is None:
                raise ValueError(
                    "導入先ワークスペースが未指定です。--workspace <dir> または環境変数 SCHOLARSHIP_WORKSPACE を指定してください。"
                )

    repo_resolved = REPO_ROOT.resolve()
    if ws == repo_resolved or ws.is_relative_to(repo_resolved):
        raise ValueError(
            "ソースリポジトリ配下への導入は安全のため禁止されています。別の --workspace ディレクトリを指定してください。"
        )
    return ws

MANAGED_START = "<!-- scholarship-workflow-managed:start -->"
MANAGED_END = "<!-- scholarship-workflow-managed:end -->"
INSTALLED_HASHES_FILE = ".workflow-installed-hashes.json"
LEGACY_HOOK_SIGNATURE = "scholarship_runtime.py"


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_link_or_junction(path: Path) -> bool:
    """Detect symlink or Windows NTFS junction (Python 3.10+ compatible)."""
    if path.is_symlink():
        return True
    if hasattr(os.path, "isjunction") and os.path.isjunction(path):
        return True
    try:
        st = path.lstat()
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return False


def _assert_no_link_on_path(target: Path, *, stop_at: Path | None = None) -> None:
    """Abort before reading/writing/deleting through a symlink or junction."""
    cur = target
    stop = stop_at.resolve() if stop_at is not None else None
    visited: set[Path] = set()
    while cur not in visited:
        visited.add(cur)
        if _is_link_or_junction(cur):
            raise ValueError(
                f"書き込み先がシンボリックリンク/ジャンクションのため安全停止しました: {cur}\n"
                "リンク運用環境ではインストーラではなく、リンク先正本の git pull で更新してください。"
            )
        if stop is not None:
            try:
                if cur.resolve() == stop:
                    break
            except OSError:
                pass
        if cur.parent == cur:
            break
        cur = cur.parent


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_swf_", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _collect_tree_bytes(root: Path) -> dict[str, bytes]:
    items: dict[str, bytes] = {}
    if not root.is_dir():
        return items
    for p in sorted(root.rglob("*")):
        if any(part == "__pycache__" or part.startswith(".") for part in p.relative_to(root).parts):
            continue
        if p.is_file() and p.suffix != ".pyc":
            rel = p.relative_to(root).as_posix()
            items[rel] = p.read_bytes()
    return items


def _build_managed_block() -> str:
    return (
        f"{MANAGED_START}\n"
        "## 統合ワークフロー連携（scholarship-writing-workflow v2.1）\n\n"
        "- 奨学金申請書（短文〜中文）および小論文・懸賞論文の作成・推敲・引用照合・AI感除去・Word出力・検証は、"
        "統合スキル **`japanese-scholarship-writing`**（`.agents/skills/japanese-scholarship-writing/SKILL.md`）および共通基盤 **`review-core`** を適用してください。\n"
        "- **環境中立な一貫実行**: 調査・執筆・`tsuzuri`構造検査（長文のみ、`review-core/references/tsuzuri-isolated.md` 準拠で非汚染実行）・`yomiyasu`推敲・Wordビルド＆OOXML検証・独立6工程レビューを一貫して実施できます。実行環境（Antigravity / Codex / T3 Code / 単独）は固定せず、`START_APPLICATION.bat` や `agent-core/writing/adapters/` から選択します。\n"
        "- **最新DBの自動解決**: 最新の共通素材DBは固定パスに依存せず `scripts/resolve_material_db.py --json` で自動検出し、日付の新しいDBを参照してください。\n"
        "- **案件隔離と構成ゲート**: 長文・論文案件は `applications/<case>/` に隔離して管理し、新規論文では Stage 1（論旨シャープネスゲート）を通過してから執筆へ進みます（`short` トラックは軽量に単独完結）。\n"
        "- **AI目線・防衛的AI語の禁止**: `review-core/references/anti-ai-style-core.md` を厳守し、応募者本人の視座を保ってください。\n"
        "- **機械検査**: 仕上げ後は `draft_audit.py audit --auto-db --yomiyasu-lint`（改稿時は `compare`、Word提出時は `validate_artifacts.py`）で文字数・引用・AI注記・事実確度・DOCX構造を確認してください。\n"
        f"{MANAGED_END}"
    )


def _merge_managed_block(existing: str | None) -> str:
    block = _build_managed_block()
    if not existing:
        return block + "\n"
    norm = existing.replace("\r\n", "\n")
    s_idx = norm.find(MANAGED_START)
    e_idx = norm.find(MANAGED_END)
    if s_idx >= 0 and e_idx > s_idx:
        after_end = e_idx + len(MANAGED_END)
        merged = norm[:s_idx] + block + norm[after_end:]
        if not merged.endswith("\n"):
            merged += "\n"
        return merged
    sep = "\n\n" if not norm.endswith("\n\n") else ""
    if not norm.endswith("\n"):
        sep = "\n\n"
    return norm + sep + block + "\n"


def _is_legacy_hook_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return False
    return any(isinstance(h, dict) and LEGACY_HOOK_SIGNATURE in str(h.get("command", "")) for h in hooks)


def _strip_legacy_hooks(existing_raw: bytes) -> tuple[bool, bytes | None]:
    """Remove retired scholarship_runtime.py entries while preserving unrelated hooks.
    Returns (changed, new_bytes_or_none_if_empty)."""
    try:
        current = json.loads(existing_raw.decode("utf-8-sig"))
    except json.JSONDecodeError:
        return False, existing_raw
    if not isinstance(current, dict) or not isinstance(current.get("hooks"), dict):
        return False, existing_raw

    changed = False
    cleaned_hooks: dict[str, Any] = {}
    for ev, entries in current["hooks"].items():
        if not isinstance(entries, list):
            cleaned_hooks[ev] = entries
            continue
        kept = [e for e in entries if not _is_legacy_hook_entry(e)]
        if len(kept) != len(entries):
            changed = True
        if kept:
            cleaned_hooks[ev] = kept

    if not changed:
        return False, existing_raw
    remaining_top = {k: v for k, v in current.items() if k != "hooks"}
    if not cleaned_hooks and not remaining_top:
        return True, None
    merged = dict(remaining_top)
    merged["hooks"] = cleaned_hooks
    return True, (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _load_installed_hashes(ws: Path) -> dict[str, str]:
    p = ws / INSTALLED_HASHES_FILE
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        files = data.get("files") if isinstance(data, dict) else None
        return {str(k): str(v) for k, v in files.items()} if isinstance(files, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _load_managed_files(ws: Path) -> dict[str, set[str]]:
    p = ws / INSTALLED_HASHES_FILE
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    managed = data.get("managed_files") if isinstance(data, dict) else None
    if not isinstance(managed, dict):
        return {}
    return {str(k): {str(x) for x in v} for k, v in managed.items() if isinstance(v, list)}


# Files dropped from the payload before managed_files was recorded; safe to delete without a ledger entry.
RETIRED_DOMAIN_FILES = frozenset(
    {
        "references/applicant-materials.md",
        "references/local-loops.md",
        "scripts/intake_audit.py",
        "scripts/scholarship_runtime.py",
        # Left by an unreleased build that vendored agent-core inside the skill; the pip package is used instead.
        "scripts/_core_path.py",
        "lib/CORE_COMMIT",
    }
)
RETIRED_DOMAIN_PREFIXES = ("lib/agent_core/",)

AGENT_CORE_INSTALL_HINT = (
    'python -m pip install "agent-core @ git+https://github.com/dev-yoshitani/agent-core.git@v0.3.0"'
)


def _is_retired_domain_file(rel: str) -> bool:
    return rel in RETIRED_DOMAIN_FILES or rel.startswith(RETIRED_DOMAIN_PREFIXES)


class Operation:
    def __init__(self, kind: str, target: Path, backup_rel: str, old_bytes: bytes | None, new_bytes: bytes | None):
        self.kind = kind  # write | delete
        self.target = target
        self.backup_rel = backup_rel
        self.old_bytes = old_bytes
        self.new_bytes = new_bytes


def build_plan(
    *,
    workspace: Path,
    antigravity_skills: Path,
    codex_skills: Path,
    user_config: Path | None,
    sync_global: bool = True,
    force_overwrite_custom: bool = False,
    update_user_config: bool = False,
    skipped_custom: list[str] | None = None,
    kept_unknown: list[str] | None = None,
) -> list[Operation]:
    if not SKILL_SRC.is_dir():
        raise FileNotFoundError(f"ソーススキルが見つかりません: {SKILL_SRC}")

    ops: list[Operation] = []
    ws = workspace.resolve()
    prev_hashes = _load_installed_hashes(ws)
    next_hashes = dict(prev_hashes)
    prev_managed = _load_managed_files(ws)
    next_managed = {label: sorted(rels) for label, rels in prev_managed.items()}

    # 1. Mirror-sync domain skill (japanese-scholarship-writing) to workspace + global,
    #    and sync shared core skills (tsuzuri, yomiyasu, review-core) to global only.
    core_dir = _resolve_core_dir()
    resolver = _load_core_resolver(core_dir)

    domain_src_map = _collect_tree_bytes(SKILL_SRC)
    domain_targets: list[tuple[str, Path]] = [
        ("workspace_japanese-scholarship-writing", ws / ".agents" / "skills" / "japanese-scholarship-writing"),
    ]
    if sync_global:
        domain_targets.append(("antigravity_japanese-scholarship-writing", antigravity_skills.resolve() / "japanese-scholarship-writing"))
        domain_targets.append(("codex_japanese-scholarship-writing", codex_skills.resolve() / "japanese-scholarship-writing"))

    for label, target_dir in domain_targets:
        _assert_no_link_on_path(target_dir)
        existing_map = _collect_tree_bytes(target_dir)
        previously_installed = prev_managed.get(label, set())
        for rel, new_raw in domain_src_map.items():
            old_raw = existing_map.get(rel)
            if old_raw != new_raw:
                ops.append(Operation("write", target_dir / Path(*rel.split("/")), f"{label}/{rel}", old_raw, new_raw))
        for rel, old_raw in existing_map.items():
            if rel in domain_src_map:
                continue
            if rel in previously_installed or _is_retired_domain_file(rel):
                ops.append(Operation("delete", target_dir / Path(*rel.split("/")), f"{label}/{rel}", old_raw, None))
            elif kept_unknown is not None:
                kept_unknown.append(f"{label}/{rel}")
        next_managed[label] = sorted(domain_src_map)

    if sync_global and core_dir is not None:
        shared_bundles = [
            ("tsuzuri", core_dir / "vendor" / "tsuzuri"),
            ("yomiyasu", core_dir / "vendor" / "yomiyasu"),
            ("review-core", core_dir / "skills" / "review-core"),
        ]
        for skill_name, src_root in shared_bundles:
            if not src_root.is_dir():
                continue
            src_map = _collect_tree_bytes(src_root)
            for label, target_dir in (
                (f"antigravity_{skill_name}", antigravity_skills.resolve() / skill_name),
                (f"codex_{skill_name}", codex_skills.resolve() / skill_name),
            ):
                _assert_no_link_on_path(target_dir)
                if resolver is not None and target_dir.is_dir() and skill_name in ("tsuzuri", "yomiyasu"):
                    st = resolver.classify_skill(skill_name, target_dir)["status"]
                    if st == "custom_or_unknown" and not force_overwrite_custom:
                        if skipped_custom is not None:
                            skipped_custom.append(f"{label}")
                        continue
                existing_map = _collect_tree_bytes(target_dir)
                for rel, new_raw in src_map.items():
                    old_raw = existing_map.get(rel)
                    if old_raw != new_raw:
                        ops.append(Operation("write", target_dir / Path(*rel.split("/")), f"{label}/{rel}", old_raw, new_raw))
                for rel, old_raw in existing_map.items():
                    if rel not in src_map:
                        ops.append(Operation("delete", target_dir / Path(*rel.split("/")), f"{label}/{rel}", old_raw, None))

    # 1b. Clean obsolete shadowing copies in workspace .agents/skills/{tsuzuri,yomiyasu}
    for legacy_skill in ("tsuzuri", "yomiyasu"):
        ws_legacy = ws / ".agents" / "skills" / legacy_skill
        if not ws_legacy.is_dir():
            continue
        if _is_link_or_junction(ws_legacy):
            raise ValueError(
                f"ワークスペース内の {ws_legacy} がシンボリックリンク/ジャンクションのため安全停止しました。"
            )
        should_remove = False
        if resolver is not None:
            st = resolver.classify_skill(legacy_skill, ws_legacy)["status"]
            should_remove = (st == "obsolete") or (force_overwrite_custom and st != "missing")
        else:
            should_remove = force_overwrite_custom
        if should_remove:
            for rel, old_raw in _collect_tree_bytes(ws_legacy).items():
                ops.append(
                    Operation(
                        "delete",
                        ws_legacy / Path(*rel.split("/")),
                        f"legacy_workspace_{legacy_skill}/{rel}",
                        old_raw,
                        None,
                    )
                )

    # 2. Non-destructive overlay for rules/ and templates/
    for src_dir, dest_rel, label in (
        (RULES_SRC, "rules", "workspace_rules"),
        (TEMPLATES_SRC, "templates", "workspace_templates"),
    ):
        for rel, new_raw in _collect_tree_bytes(src_dir).items():
            target_file = ws / dest_rel / Path(*rel.split("/"))
            old_raw = target_file.read_bytes() if target_file.is_file() else None
            if old_raw != new_raw:
                ops.append(Operation("write", target_file, f"{label}/{rel}", old_raw, new_raw))

    # 2b. Workspace launcher START_APPLICATION.bat
    if LAUNCHER_BAT_SRC.is_file():
        bat_new = LAUNCHER_BAT_SRC.read_bytes()
        bat_target = ws / "START_APPLICATION.bat"
        bat_old = bat_target.read_bytes() if bat_target.is_file() else None
        if bat_old != bat_new:
            ops.append(Operation("write", bat_target, "workspace_root/START_APPLICATION.bat", bat_old, bat_new))

    # 2c. Custom-edit-protected workspace files (.yomiyasu-words/, .codex/agents/, templates/format-baselines/)
    #     If agent-core/writing is available and flag-patterns.domain.txt exists, synthesize flag-patterns.txt dynamically.
    words_map = _collect_tree_bytes(YOMIYASU_WORDS_SRC)
    domain_fp = YOMIYASU_WORDS_SRC / "flag-patterns.domain.txt"
    if core_dir is not None and domain_fp.is_file():
        core_scripts = str(core_dir / "scripts")
        if core_scripts not in sys.path:
            sys.path.insert(0, core_scripts)
        import merge_yomiyasu_words  # type: ignore

        merged_text, _ = merge_yomiyasu_words.merge_flag_patterns(
            common_path=core_dir / "words" / "flag-patterns.common.txt",
            domain_path=domain_fp,
            header_comment="scholarship-writing-workflow (merged common + domain)",
        )
        words_map["flag-patterns.txt"] = merged_text.encode("utf-8")
    words_map.pop("flag-patterns.domain.txt", None)

    protected_groups: list[tuple[dict[str, bytes], str, str]] = [
        (words_map, ".yomiyasu-words", "workspace_yomiyasu_words"),
        (_collect_tree_bytes(CODEX_AGENTS_SRC), ".codex/agents", "workspace_codex_agents"),
        (_collect_tree_bytes(BASELINES_SRC), "templates/format-baselines", "workspace_format_baselines"),
    ]
    for src_items, dest_rel, label in protected_groups:
        for rel, new_raw in src_items.items():
            rel_key = f"{dest_rel}/{rel}"
            target_file = ws / Path(*rel_key.split("/"))
            old_raw = target_file.read_bytes() if target_file.is_file() else None
            new_sha = _sha256(new_raw)
            old_sha = _sha256(old_raw) if old_raw is not None else None
            recorded_sha = prev_hashes.get(rel_key)

            if old_raw is not None and old_sha != new_sha and recorded_sha is not None and old_sha != recorded_sha and not force_overwrite_custom:
                if skipped_custom is not None:
                    skipped_custom.append(rel_key)
                continue

            if old_raw != new_raw:
                ops.append(Operation("write", target_file, f"{label}/{rel}", old_raw, new_raw))
            next_hashes[rel_key] = new_sha

    # 2d. Retire legacy scholarship_runtime.py entries from workspace .codex/hooks.json (preserving any unrelated hooks)
    legacy_hooks = ws / ".codex" / "hooks.json"
    if legacy_hooks.is_file():
        old_hooks = legacy_hooks.read_bytes()
        changed, cleaned = _strip_legacy_hooks(old_hooks)
        if changed:
            if cleaned is None:
                ops.append(Operation("delete", legacy_hooks, "workspace_codex/hooks.json", old_hooks, None))
            else:
                ops.append(Operation("write", legacy_hooks, "workspace_codex/hooks.json", old_hooks, cleaned))

    # 3. Managed blocks in workspace AGENTS.md, GEMINI.md, and .agent/rules/scholarship-db.md
    doc_targets = [
        ("workspace_docs/AGENTS.md", ws / "AGENTS.md", True),
        ("workspace_docs/GEMINI.md", ws / "GEMINI.md", True),
        (
            "workspace_docs/.agent/rules/scholarship-db.md",
            ws / ".agent" / "rules" / "scholarship-db.md",
            (ws / ".agent" / "rules").is_dir() or (ws / ".agent" / "rules" / "scholarship-db.md").is_file(),
        ),
    ]
    for b_rel, target_file, should_manage in doc_targets:
        if not should_manage:
            continue
        old_raw = target_file.read_bytes() if target_file.is_file() else None
        old_text = old_raw.decode("utf-8-sig") if old_raw is not None else None
        merged = _merge_managed_block(old_text).encode("utf-8")
        if old_raw != merged:
            ops.append(Operation("write", target_file, b_rel, old_raw, merged))

    # 4. Locator configs (.scholarship-workflow.json and optional user config)
    cfg_payload = json.dumps(
        {"workspace_root": str(ws), "db_dir": str(ws)},
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8") + b"\n"

    ws_cfg = ws / ".scholarship-workflow.json"
    old_ws_cfg = ws_cfg.read_bytes() if ws_cfg.is_file() else None
    if old_ws_cfg != cfg_payload:
        ops.append(Operation("write", ws_cfg, "workspace_config/.scholarship-workflow.json", old_ws_cfg, cfg_payload))

    if user_config is not None:
        uc = user_config.expanduser().resolve()
        old_uc = uc.read_bytes() if uc.is_file() else None
        should_write_uc = True
        if old_uc is not None and not update_user_config:
            try:
                old_obj = json.loads(old_uc.decode("utf-8-sig"))
                prev_ws = old_obj.get("workspace_root") if isinstance(old_obj, dict) else None
                if isinstance(prev_ws, str) and prev_ws.strip() and Path(prev_ws).resolve() != ws:
                    should_write_uc = False
                    if skipped_custom is not None:
                        skipped_custom.append("user_config/config.json")
            except (UnicodeError, json.JSONDecodeError, OSError):
                should_write_uc = False
        if should_write_uc and old_uc != cfg_payload:
            ops.append(Operation("write", uc, "user_config/config.json", old_uc, cfg_payload))

    # 5. Record installed hashes for custom-edit protection
    hashes_path = ws / INSTALLED_HASHES_FILE
    hashes_payload = (
        json.dumps(
            {
                "schema_version": 1,
                "files": dict(sorted(next_hashes.items())),
                "managed_files": dict(sorted(next_managed.items())),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    old_hashes_raw = hashes_path.read_bytes() if hashes_path.is_file() else None
    if old_hashes_raw != hashes_payload:
        ops.append(Operation("write", hashes_path, f"workspace_config/{INSTALLED_HASHES_FILE}", old_hashes_raw, hashes_payload))

    return ops


def apply_plan(ops: list[Operation], workspace: Path) -> Path | None:
    if not ops:
        return None
    for op in ops:
        _assert_no_link_on_path(op.target)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = workspace.resolve() / ".workflow-backups" / stamp
    backup_root.mkdir(parents=True, exist_ok=True)

    manifest_records: list[dict[str, Any]] = []
    done: list[Operation] = []

    try:
        for op in ops:
            if op.old_bytes is not None:
                b_path = backup_root / Path(*op.backup_rel.split("/"))
                _atomic_write(b_path, op.old_bytes)
            manifest_records.append(
                {
                    "kind": op.kind,
                    "target": str(op.target),
                    "backup_rel": op.backup_rel,
                    "old_sha256": _sha256(op.old_bytes) if op.old_bytes is not None else None,
                    "new_sha256": _sha256(op.new_bytes) if op.new_bytes is not None else None,
                }
            )

        for op in ops:
            if op.kind == "write":
                assert op.new_bytes is not None
                _atomic_write(op.target, op.new_bytes)
            elif op.kind == "delete":
                if op.target.exists():
                    op.target.unlink()
            done.append(op)

        for op in ops:
            if op.kind == "delete":
                parent = op.target.parent
                while parent.exists() and parent != parent.parent:
                    try:
                        parent.rmdir()
                        parent = parent.parent
                    except OSError:
                        break

        _atomic_write(
            backup_root / "manifest.json",
            json.dumps({"status": "completed", "timestamp": stamp, "operations": manifest_records}, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        return backup_root
    except Exception:
        for op in reversed(done):
            try:
                if op.old_bytes is None:
                    op.target.unlink(missing_ok=True)
                else:
                    _atomic_write(op.target, op.old_bytes)
            except OSError:
                pass
        raise


def _format_agent_core_status(version: str | None) -> str:
    if version is None:
        return "Agent Core: 未導入（0.2 以上が必要）"
    parsed = re.match(r"^(\d+)\.(\d+)", version)
    if parsed and tuple(map(int, parsed.groups())) >= (0, 2):
        return f"Agent Core: {version}（利用可）"
    return f"Agent Core: {version}（0.2 以上が必要）"


def main() -> int:
    ap = argparse.ArgumentParser(description="scholarship-writing-workflow v2.0（japanese-scholarship-writing + tsuzuri 等）を同期配置する")
    ap.add_argument("--workspace", default=None, help="導入先ワークスペースルート（未指定時は SCHOLARSHIP_WORKSPACE / SCHOLARSHIP_PROFILE / 既存設定から解決）")
    ap.add_argument("--antigravity-skills", default=str(DEFAULT_ANTIGRAVITY_SKILLS), help="Antigravity グローバルスキルフォルダ")
    ap.add_argument("--codex-skills", default=str(DEFAULT_CODEX_SKILLS), help="Codex グローバルスキルフォルダ")
    ap.add_argument("--user-config", default=str(DEFAULT_USER_CONFIG), help="グローバルDB参照設定JSONの保存先")
    ap.add_argument("--no-global", action="store_true", help="Antigravity / Codex グローバル配置をスキップする")
    ap.add_argument("--no-user-config", action="store_true", help="ユーザーホームの config.json 作成をスキップする")
    ap.add_argument("--update-user-config", action="store_true", help="既存のユーザー config.json に別の workspace_root がある場合も上書きする")
    ap.add_argument("--force-overwrite-custom", action="store_true", help="手動編集済みの保護対象ファイルも強制上書きする")
    ap.add_argument("--check", action="store_true", help="書き込みを行わず変更予定だけ確認する")
    args = ap.parse_args()

    uc_path = None if args.no_user_config else Path(args.user_config)
    try:
        ws = resolve_install_workspace(args.workspace, user_config=uc_path)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    skipped_custom: list[str] = []
    kept_unknown: list[str] = []
    ops = build_plan(
        workspace=ws,
        antigravity_skills=Path(args.antigravity_skills),
        codex_skills=Path(args.codex_skills),
        user_config=uc_path,
        sync_global=not args.no_global,
        force_overwrite_custom=args.force_overwrite_custom,
        update_user_config=args.update_user_config,
        skipped_custom=skipped_custom,
        kept_unknown=kept_unknown,
    )

    if _resolve_core_dir() is None:
        print(
            "WARNING: agent-core が見つかりません。tsuzuri・yomiyasu・review-core の同期と"
            "flag-patterns.txt の合成を省きました。原稿監査（draft_audit.py）も動きません。"
            f"次のコマンドで導入してから再実行してください: {AGENT_CORE_INSTALL_HINT}",
            file=sys.stderr,
        )

    writes = sum(1 for o in ops if o.kind == "write")
    deletes = sum(1 for o in ops if o.kind == "delete")

    if skipped_custom:
        print(f"手動編集を保護してスキップ: {len(skipped_custom)}件")
        for rel in skipped_custom:
            print(f"  [protected] {rel}")

    if kept_unknown:
        print(f"配布物にないファイルを削除せず保持: {len(kept_unknown)}件（不要なら手動で削除してください）")
        for rel in kept_unknown:
            print(f"  [kept] {rel}")

    if args.check:
        try:
            import agent_core
        except ImportError:
            version = None
        else:
            version = getattr(agent_core, "__version__", "不明")
        print(_format_agent_core_status(version))
        print(f"確認のみ: 更新/作成 {writes}件, 削除 {deletes}件")
        for o in ops[:40]:
            print(f"  [{o.kind}] {o.target}")
        if len(ops) > 40:
            print(f"  ... 他 {len(ops) - 40}件")
        return 0

    if not ops:
        print("すべて最新です。変更はありません。")
        return 0

    backup = apply_plan(ops, ws)
    print(f"同期完了: 更新/作成 {writes}件, 削除 {deletes}件")
    print(f"バックアップ保存先: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
