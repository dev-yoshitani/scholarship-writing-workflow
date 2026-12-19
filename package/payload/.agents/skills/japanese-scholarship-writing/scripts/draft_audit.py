#!/usr/bin/env python3
"""Deterministic auditor for scholarship applications and essays (char counts, citations, AI-slop, fidelity regression)."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from resolve_material_db import extract_db_guard_phrases, newer_unconventional_warnings, resolve_db  # noqa: E402

COUNT_MODES = ("raw", "no-newlines", "no-whitespace", "form", "showa-ikeda", "rikokei")

CORE_GUIDANCE = (
    "ERROR: agent-core（0.2 以上、推奨 0.3）が見つかりません。このスキルは agent-core を同梱せず、"
    "pip で導入した版を使います。\n"
    f"この Python（{sys.executable}）で次を実行してください:\n"
    '  python -m pip install "agent-core @ git+https://github.com/dev-yoshitani/agent-core.git@v0.3.0"\n'
    "ローカルのチェックアウトを使う場合は python -m pip install -e <agent-core のパス>"
)
ESCALATION_ERROR_CODES = [
    "causal_hedge",
    "measurement_temporal",
    "conditional_change",
    "policy_tense",
    "project_tense",
]


PROTECTED_ESCALATION_CODES: frozenset[str] = frozenset(ESCALATION_ERROR_CODES)


def validate_override_safety(override: Mapping[str, Any] | None) -> None:
    """Reject any upper-layer setting attempt to weaken mandatory scholarship safety gates (§5.4, §5.7)."""
    if not override:
        return
    if override.get("disable_safety_gates") or override.get("disable_checks"):
        raise ValueError("必須安全ゲート（text.style / text.fact_preservation）を無効化することはできません。")
    fail_on = override.get("fail_on")
    if fail_on is not None and fail_on != "error":
        raise ValueError(f"必須安全ゲートの fail_on を弱体化することはできません: {fail_on!r}")
    if override.get("escalation_checks") is False:
        raise ValueError("必須安全ゲート escalation_checks を無効化することはできません。")
    if override.get("ai_note_check") is False:
        raise ValueError("必須安全ゲート ai_note_check を無効化することはできません。")
    if "escalation_error_codes" in override:
        codes = override.get("escalation_error_codes")
        if not isinstance(codes, list) or not PROTECTED_ESCALATION_CODES.issubset(set(codes)):
            raise ValueError("旧 FAIL 5 項目（escalation_error_codes）を削除・弱体化することはできません。")
    for nested_key in ("text.style", "text.fact_preservation"):
        nested = override.get(nested_key)
        if isinstance(nested, Mapping):
            if nested.get("required") is False:
                raise ValueError(f"必須チェック {nested_key!r} の required=false は禁止されています。")
            if nested.get("fail_on") not in (None, "error"):
                raise ValueError(f"必須チェック {nested_key!r} の fail_on 弱体化は禁止されています。")
            validate_override_safety(nested)


def _validate_audit_values(sec: Mapping[str, Any], *, source: str) -> dict[str, Any]:
    """Validate non-safety audit option values from Level 2/3/4 configs (fail closed with ValueError -> exit 2)."""
    validated: dict[str, Any] = {}
    if "count_mode" in sec and sec["count_mode"] is not None:
        cm = sec["count_mode"]
        if not isinstance(cm, str) or cm not in COUNT_MODES:
            raise ValueError(f"{source}: count_mode が不正です: {cm!r}（許可: {', '.join(COUNT_MODES)}）")
        validated["count_mode"] = cm
    if "yomiyasu_doc_type" in sec and sec["yomiyasu_doc_type"] is not None:
        dt = sec["yomiyasu_doc_type"]
        if not isinstance(dt, str) or dt not in ("paper", "essay"):
            raise ValueError(f"{source}: yomiyasu_doc_type が不正です: {dt!r}（許可: paper, essay）")
        validated["yomiyasu_doc_type"] = dt
    for int_key in ("max_chars", "min_chars", "abstract_max"):
        if int_key in sec and sec[int_key] is not None:
            val = sec[int_key]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise ValueError(f"{source}: {int_key} は 0 以上の整数である必要があります: {val!r}")
            validated[int_key] = val
    return validated


def load_effective_audit_config(
    *,
    cwd: Path | None = None,
    profile_path: Path | None = None,
    cli_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve non-safety audit defaults with 4-level precedence (default < profile < project < CLI)."""
    effective: dict[str, Any] = {
        "count_mode": "no-newlines",
        "yomiyasu_doc_type": "paper",
    }

    # Level 2: Personal overlay profile (SCHOLARSHIP_PROFILE)
    raw_prof = str(profile_path) if profile_path else os.environ.get("SCHOLARSHIP_PROFILE", "").strip()
    if raw_prof:
        pp = Path(os.path.expandvars(raw_prof)).expanduser()
        if not pp.is_file():
            raise ValueError(f"指定された SCHOLARSHIP_PROFILE が見つかりません: {pp}")
        try:
            data = tomllib.loads(pp.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f"SCHOLARSHIP_PROFILE の読み込みに失敗しました ({pp}): {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"SCHOLARSHIP_PROFILE の形式が不正です: {pp}")
        audit_sec = data.get("audit", {})
        if not isinstance(audit_sec, Mapping):
            raise ValueError(f"SCHOLARSHIP_PROFILE の [audit] はテーブルである必要があります: {pp}")
        validate_override_safety(audit_sec)
        effective.update(_validate_audit_values(audit_sec, source=str(pp)))

    # Level 3: Project-local .scholarship-workflow.json
    start = (cwd or Path.cwd()).resolve()
    for parent in (start, *start.parents):
        cfg_file = parent / ".scholarship-workflow.json"
        if cfg_file.is_file():
            try:
                proj = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"プロジェクト設定ファイルの読み込みに失敗しました ({cfg_file}): {exc}") from exc
            if not isinstance(proj, dict):
                raise ValueError(f"プロジェクト設定ファイルの形式が不正です: {cfg_file}")
            audit_sec = proj.get("audit", {})
            if not isinstance(audit_sec, Mapping):
                raise ValueError(f"プロジェクト設定の audit はオブジェクトである必要があります: {cfg_file}")
            validate_override_safety(audit_sec)
            effective.update(_validate_audit_values(audit_sec, source=str(cfg_file)))
            break

    # Level 4: Explicit CLI overrides
    if cli_overrides:
        validate_override_safety(cli_overrides)
        effective.update(_validate_audit_values(cli_overrides, source="CLI"))
    return effective


def _load_core():
    try:
        from agent_core import __version__, api
    except ImportError as exc:
        raise RuntimeError(CORE_GUIDANCE) from exc
    version = re.match(r"^(\d+)\.(\d+)", __version__ or "")
    if version is None or tuple(map(int, version.groups())) < (0, 2):
        raise RuntimeError(CORE_GUIDANCE)
    return api

CITATION_RE = re.compile(r"[\[［](\d+(?:\s*[-〜～]\s*\d+)?(?:\s*[,，、]\s*[^\]］]{1,30})?)[\]］](?!\()")
BIB_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:[\[［](\d+)[\]］]|(\d+)[.)．])\s*(.+)$")


@dataclass
class Finding:
    code: str
    severity: str  # FAIL | WARN
    message: str
    line: int | None = None
    excerpt: str = ""


def _strip_inline_md(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return text


def _split_top_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown by H1 (`# `) headings into (heading, body_text)."""
    sections: list[tuple[str, str]] = []
    cur_title = "__ROOT__"
    buf: list[str] = []
    for line in text.splitlines():
        if re.match(r"^#\s+", line):
            if buf or cur_title != "__ROOT__":
                sections.append((cur_title, "\n".join(buf)))
            cur_title = re.sub(r"^#\s+", "", line).strip()
            buf = []
        else:
            buf.append(line)
    sections.append((cur_title, "\n".join(buf)))
    return sections


def _clean_markdown_for_counting(text: str, *, include_headings: bool, include_tables: bool, remove_spaces: bool) -> str:
    lines_out: list[str] = []
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s or re.match(r"^---+$", s):
            continue
        if re.match(r"^[（(]\d[\d,]*\s*字[）)]$", s):
            continue
        if re.match(r"^\|[\s\-:|]+\|$", s):
            continue
        if s.startswith("|") and s.endswith("|"):
            if not include_tables:
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            cleaned = _strip_inline_md("".join(cells) if remove_spaces else " ".join(cells))
            if cleaned:
                lines_out.append(cleaned)
            continue
        if re.match(r"^#{1,6}\s+", s):
            if not include_headings:
                continue
            cleaned = _strip_inline_md(re.sub(r"^#{1,6}\s+", "", s))
            if cleaned:
                lines_out.append(cleaned)
            continue
        cleaned = _strip_inline_md(re.sub(r"^>\s*", "", s))
        if cleaned:
            lines_out.append(cleaned)
    joined = "".join(lines_out)
    if remove_spaces:
        joined = re.sub(r"[ \t\u3000]+", "", joined)
    return joined


def compute_counts(text: str, mode: str) -> dict[str, int]:
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    if mode == "raw":
        return {"primary": len(norm)}
    if mode == "no-newlines":
        return {"primary": len(norm.replace("\n", ""))}
    if mode == "no-whitespace":
        return {"primary": len(re.sub(r"\s+", "", norm))}
    if mode == "form":
        cleaned = _clean_markdown_for_counting(norm, include_headings=False, include_tables=True, remove_spaces=False)
        return {
            "primary": len(cleaned),
            "no_whitespace": len(re.sub(r"\s+", "", cleaned)),
        }
    if mode == "showa-ikeda":
        sections = _split_top_sections(norm)
        abstract_text = ""
        body_chunks: list[str] = []
        seen_body = False
        for title, sec_body in sections:
            if "梗概" in title or "要旨" in title:
                abstract_text = sec_body
            elif title == "本文":
                seen_body = True
                body_chunks.append(sec_body)
            elif any(k in title for k in ("参考文献", "引用文献", "生成AI", "確認事項", "チェックリスト", "作業メモ")):
                continue
            elif seen_body:
                body_chunks.append(f"# {title}\n{sec_body}")
        if not body_chunks:
            for title, sec_body in sections:
                if any(k in title for k in ("梗概", "要旨", "目次", "表紙", "参考文献", "引用文献", "生成AI", "確認事項", "チェックリスト", "作業メモ")):
                    continue
                if title != "__ROOT__":
                    body_chunks.append(f"# {title}\n{sec_body}")
                elif not abstract_text:
                    body_chunks.append(sec_body)
        body_raw = "\n".join(body_chunks)
        abs_cnt = len(_clean_markdown_for_counting(abstract_text, include_headings=False, include_tables=False, remove_spaces=True))
        body_with_tables = len(_clean_markdown_for_counting(body_raw, include_headings=True, include_tables=True, remove_spaces=True))
        body_no_tables = len(_clean_markdown_for_counting(body_raw, include_headings=True, include_tables=False, remove_spaces=True))
        return {
            "primary": body_with_tables,
            "abstract": abs_cnt,
            "body_with_tables": body_with_tables,
            "body_without_tables": body_no_tables,
        }
    if mode == "rikokei":
        sections = _split_top_sections(norm)
        kept: list[str] = []
        for title, sec_body in sections:
            if any(k in title for k in ("参考文献", "引用文献", "生成AI", "確認事項", "チェックリスト", "作業メモ")):
                continue
            if title != "__ROOT__":
                kept.append(f"# {title}\n{sec_body}")
            else:
                kept.append(sec_body)
        cleaned = _clean_markdown_for_counting("\n".join(kept), include_headings=True, include_tables=True, remove_spaces=False)
        return {
            "primary": len(cleaned),
            "no_whitespace": len(re.sub(r"\s+", "", cleaned)),
        }
    raise ValueError(f"Unsupported count mode: {mode}")


def _extract_prose_and_bib(norm: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]], bool]:
    """Return (body_lines, bib_lines, has_ai_note)."""
    body_lines: list[tuple[int, str]] = []
    bib_lines: list[tuple[int, str]] = []
    has_ai_note = False
    state = "body"
    for idx, line in enumerate(norm.splitlines(), 1):
        heading_match = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading_match:
            htitle = heading_match.group(1).strip()
            if any(k in htitle for k in ("参考文献", "引用文献")):
                state = "bib"
                continue
            if "生成AI" in htitle:
                has_ai_note = True
                state = "ai"
                continue
            if any(k in htitle for k in ("確認事項", "チェックリスト", "作業メモ")):
                state = "notes"
                continue
            if state in ("bib", "ai", "notes") and re.match(r"^#\s+", line):
                state = "body"
        if state == "body":
            body_lines.append((idx, line))
        elif state == "bib":
            bib_lines.append((idx, line))
    return body_lines, bib_lines, has_ai_note


def _parse_citation_ids(body_lines: list[tuple[int, str]]) -> dict[int, int]:
    cited: dict[int, int] = {}
    for line_no, line in body_lines:
        for m in CITATION_RE.finditer(line):
            inner = m.group(1)
            range_m = re.match(r"^(\d+)\s*[-〜～]\s*(\d+)$", inner.strip())
            if range_m:
                lo, hi = int(range_m.group(1)), int(range_m.group(2))
                if 0 < lo <= hi and (hi - lo) <= 50:
                    for num in range(lo, hi + 1):
                        cited.setdefault(num, line_no)
            else:
                num_m = re.match(r"^(\d+)", inner.strip())
                if num_m:
                    num = int(num_m.group(1))
                    cited.setdefault(num, line_no)
    return cited


def _parse_bib_ids(bib_lines: list[tuple[int, str]]) -> dict[int, tuple[int, str]]:
    entries: dict[int, tuple[int, str]] = {}
    for line_no, line in bib_lines:
        m = BIB_LINE_RE.match(line)
        if m:
            num = int(m.group(1) or m.group(2))
            entries[num] = (line_no, m.group(3).strip())
    return entries


def audit_text(
    text: str,
    *,
    count_mode: str = "no-newlines",
    min_chars: int | None = None,
    max_chars: int | None = None,
    abstract_max: int | None = None,
    require_ai_note: bool = False,
    db_path: Path | None = None,
    target: Path | None = None,
) -> dict[str, Any]:
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    counts = compute_counts(norm, count_mode)
    findings: list[Finding] = []
    body_lines, bib_lines, has_ai_note = _extract_prose_and_bib(norm)
    body_text = "\n".join(line for _, line in body_lines)

    # 1. Character count checks
    primary = counts["primary"]
    if max_chars is not None and primary > max_chars:
        findings.append(
            Finding("count.over_max", "FAIL", f"文字数上限超過: {primary}字 > {max_chars}字 (mode={count_mode})")
        )
    if min_chars is not None and primary < min_chars:
        findings.append(
            Finding("count.under_min", "FAIL", f"文字数下限未満: {primary}字 < {min_chars}字 (mode={count_mode})")
        )
    if abstract_max is not None and "abstract" in counts and counts["abstract"] > abstract_max:
        findings.append(
            Finding("count.abstract_over_max", "FAIL", f"梗概の文字数上限超過: {counts['abstract']}字 > {abstract_max}字")
        )
    if count_mode == "form" and max_chars is not None and primary < int(max_chars * 0.80):
        findings.append(
            Finding("count.low_fill", "WARN", f"上限に対して文字数が少なめです ({primary}/{max_chars}字)")
        )

    # 2. Citation integrity & bibliography checks
    cited = _parse_citation_ids(body_lines)
    bib_entries = _parse_bib_ids(bib_lines)
    if cited and not bib_entries:
        findings.append(Finding("citation.no_bibliography", "FAIL", "本文に引用番号がありますが参考文献一覧が見つかりません"))
    for num, line_no in sorted(cited.items()):
        if bib_entries and num not in bib_entries:
            findings.append(
                Finding("citation.missing_bib_entry", "FAIL", f"本文の引用 [{num}] が参考文献一覧にありません", line=line_no)
            )
    for num, (line_no, _) in sorted(bib_entries.items()):
        if num not in cited:
            findings.append(
                Finding("citation.uncited_bib_entry", "FAIL", f"参考文献 [{num}] が本文中で引用されていません", line=line_no)
            )
    for line_no, line in bib_lines:
        if "（案）" in line or "(案)" in line:
            findings.append(
                Finding("citation.draft_source", "FAIL", "参考文献に「（案）」の資料が残っています。確定版へ差し替えてください", line=line_no, excerpt=line.strip()[:80])
            )

    # 3. Required AI note
    if require_ai_note and not has_ai_note:
        findings.append(
            Finding("ai_note.missing", "FAIL", "必須の「生成AIの利用に関する注記」セクションが見つかりません")
        )

    # 4. Dynamic DB forbidden phrases (never hardcoded in repo)
    if db_path is not None and db_path.is_file():
        for phrase in extract_db_guard_phrases(db_path):
            if phrase in body_text:
                findings.append(
                    Finding("db.forbidden_phrase", "FAIL", f"共通素材DBで禁止・言い過ぎとされた表現に一致: 「{phrase}」", excerpt=phrase)
                )

    if target is None:
        with tempfile.TemporaryDirectory(prefix="scholarship-audit-") as tmp:
            draft = Path(tmp) / "draft.md"
            draft.write_text(text, encoding="utf-8")
            report = _audit_style(draft)
    else:
        report = _audit_style(target)
    findings.extend(_core_findings(report))
    fail_count = sum(1 for f in findings if f.severity == "FAIL")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    status = "FAIL" if fail_count > 0 else "WARN" if warn_count > 0 else "PASS"

    return _finish_report({
        "status": status,
        "count_mode": count_mode,
        "counts": counts,
        "summary": {"fail": fail_count, "warn": warn_count, "cited_ids": sorted(cited.keys()), "bib_ids": sorted(bib_entries.keys()), "has_ai_note": has_ai_note},
        "findings": [asdict(f) for f in findings],
    }, report)


_STYLE_CODE_ALIASES = {
    **{
        f"auditor.{suffix}": f"auditor.auditor_{suffix}"
        for suffix in ("excerpt_disclaimer", "unconfirmed_meta", "rule_echo", "limitation_template")
    },
    **{
        f"ai_slop.{suffix}": f"ai_slop.canned_{suffix}"
        for suffix in (
            "mie_tekitano", "osaetsutsu", "sono_mono", "ryoho_fusegi", "yoyaku_suruto",
            "kekkyoku", "point_ninaru", "dodai_toto", "kanou_dearu", "toiu_koto",
        )
    },
    **{
        f"ai_slop.meta.{suffix}": f"ai_slop.meta_{suffix}"
        for suffix in ("chapter_plan", "follow_below", "next_chapter", "kantan_setsumei")
    },
    "ai_slop.artificial.main_case": "ai_slop.artificial_main_case",
    "ai_slop.artificial.comp_case": "ai_slop.artificial_comp_case",
}


def _audit_style(target: Path):
    return _load_core().run_profile(
        "scholarship",
        paths=[target],
        options={"text.fact_preservation": {"required": False}},
    )


def _core_findings(report, *, compare: bool = False) -> list[Finding]:
    findings = []
    dropped_citations = []
    for result in report.results:
        for item in result.findings:
            if item.severity not in ("error", "warning"):
                continue
            # Agent Core 0.2 includes the rule ID at the start of diagnostic messages.
            prefix = re.match(r"^\[([a-z][\w.]*)\] ", item.message)
            code = getattr(item, "code", None) or (prefix.group(1) if prefix else result.check_id)
            message = item.message[prefix.end():] if prefix else item.message
            severity = "FAIL" if item.severity == "error" else "WARN"
            if compare:
                if code == "refs.citation":
                    if item.excerpt and item.excerpt.isdecimal():
                        dropped_citations.append(int(item.excerpt))
                        continue
                    code = "compare.dropped_citations"
                elif code.startswith("refs."):
                    continue
                elif code == "ai_note.dropped":
                    code = "compare.dropped_ai_note"
                elif code.startswith("escalation."):
                    code = f"fidelity.{code}"
            else:
                code = _STYLE_CODE_ALIASES.get(code, code)
            findings.append(
                Finding(code, severity, message, item.line, item.excerpt or "")
            )
    if dropped_citations:
        findings.append(Finding(
            "compare.dropped_citations", "WARN",
            f"改稿前と比べ引用番号が減少しています: {sorted(dropped_citations)}",
        ))
    return findings


def _finish_report(data: dict[str, Any], report) -> dict[str, Any]:
    if report.verdict in ("ERROR", "PARTIAL"):
        data["status"] = report.verdict
        data["summary"]["reason"] = " / ".join(
            reason
            for result in report.results
            if result.status == "error" or (result.status == "skip" and result.check_id in report.required)
            for reason in ([result.skip_reason] if result.skip_reason else [f.message for f in result.findings])
            if reason
        ) or f"Agent Core: {report.verdict}"
    return data


def compare_versions(
    before_text: str,
    after_text: str,
    *,
    before: Path | None = None,
    after: Path | None = None,
) -> dict[str, Any]:
    if before is None or after is None:
        with tempfile.TemporaryDirectory(prefix="scholarship-compare-") as tmp:
            before = Path(tmp) / "before.md"
            after = Path(tmp) / "after.md"
            before.write_text(before_text, encoding="utf-8")
            after.write_text(after_text, encoding="utf-8")
            return compare_versions(before_text, after_text, before=before, after=after)
    report = _load_core().run_fact(
        before,
        after,
        options={
            "escalation_checks": True,
            "ai_note_check": True,
            "exclude_sections": ["生成AI"],
            "escalation_error_codes": ESCALATION_ERROR_CODES,
        },
    )
    _, _, before_note = _extract_prose_and_bib(before_text)
    _, _, after_note = _extract_prose_and_bib(after_text)
    findings = _core_findings(report, compare=True)
    fail_count = sum(f.severity == "FAIL" for f in findings)
    warn_count = sum(f.severity == "WARN" for f in findings)
    return _finish_report({
        "status": "FAIL" if fail_count else "WARN" if warn_count else "PASS",
        "summary": {
            "fail": fail_count, "warn": warn_count,
            "before_has_ai_note": before_note, "after_has_ai_note": after_note,
        },
        "findings": [asdict(f) for f in findings],
    }, report)

def _parse_yomiyasu_semver(skill_dir: Path) -> tuple[int, ...] | None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return None
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    m = re.match(r"\A---\s*\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not m:
        return None
    vm = re.search(r"^\s*version:\s*[\"']?(\d+)\.(\d+)(?:\.(\d+))?[\"']?\s*$", m.group(1), re.MULTILINE)
    if not vm:
        return None
    return (int(vm.group(1)), int(vm.group(2)), int(vm.group(3) or 0))


def _is_obsolete_yomiyasu(skill_dir: Path, min_ver: tuple[int, ...] = (3, 4, 1)) -> bool:
    ver = _parse_yomiyasu_semver(skill_dir)
    return ver is not None and ver < min_ver


def find_yomiyasu_dir(project_root: Path | None = None) -> Path | None:
    """Locate yomiyasu skill directory while avoiding obsolete workspace shadowing."""
    env_dir = os.environ.get("YOMIYASU_DIR", "").strip()
    if env_dir:
        cand = Path(env_dir).expanduser()
        if (cand / "scripts" / "yomiyasu_lint.py").is_file():
            if _is_obsolete_yomiyasu(cand):
                print(f"[WARN] YOMIYASU_DIR={cand} is obsolete (< 3.4.1).", file=sys.stderr)
            return cand.resolve()

    obsolete_fallback: Path | None = None
    if project_root is not None:
        ws_cand = Path(project_root) / ".agents" / "skills" / "yomiyasu"
        if (ws_cand / "scripts" / "yomiyasu_lint.py").is_file():
            if _is_obsolete_yomiyasu(ws_cand):
                print(
                    f"[WARN] Skipping obsolete workspace yomiyasu at {ws_cand}; falling back to global skill.",
                    file=sys.stderr,
                )
                obsolete_fallback = ws_cand.resolve()
            else:
                return ws_cand.resolve()

    global_candidates: list[Path] = []
    # Prefer consolidated agent-core writing/ vendor first when available
    try:
        from agent_core.resources import resolve_writing_dir

        global_candidates.append(resolve_writing_dir() / "vendor" / "yomiyasu")
    except Exception:
        pass
    writing_env = os.environ.get("AGENT_CORE_WRITING_DIR", "").strip()
    if writing_env:
        global_candidates.append(Path(writing_env).expanduser() / "vendor" / "yomiyasu")
    global_candidates.extend([
        Path.home() / ".gemini" / "config" / "skills" / "yomiyasu",
        Path.home() / ".codex" / "skills" / "yomiyasu",
    ])
    for cand in global_candidates:
        if (cand / "scripts" / "yomiyasu_lint.py").is_file():
            if not _is_obsolete_yomiyasu(cand):
                return cand.resolve()
            if obsolete_fallback is None:
                obsolete_fallback = cand.resolve()
    return obsolete_fallback


def find_yomiyasu_words_dir(target: Path | None = None) -> Path | None:
    env_words = os.environ.get("YOMIYASU_WORDS_DIR", "").strip()
    if env_words:
        p = Path(env_words).expanduser()
        if p.is_dir():
            return p
    roots: list[Path] = []
    if target is not None:
        cur = target.resolve()
        start = cur if cur.is_dir() else cur.parent
        roots.extend([start, *start.parents])
    cwd = Path.cwd().resolve()
    if cwd not in roots:
        roots.append(cwd)
    for root in roots:
        wd = root / ".yomiyasu-words"
        if wd.is_dir():
            return wd
    return None


def run_yomiyasu_lint(text: str, *, doc_type: str = "paper", words_dir: Path | None = None) -> dict[str, Any]:
    skill_dir = find_yomiyasu_dir()
    if skill_dir is None:
        return {"available": False, "skill_dir": None, "doc_type": doc_type, "finding_count": 0, "findings": []}

    lint_script = skill_dir / "scripts" / "yomiyasu_lint.py"
    attempts: list[tuple[list[str], str | None]] = []
    if words_dir is not None and words_dir.is_dir():
        attempts.append((["--words", str(words_dir)], str(words_dir.parent)))
    attempts.append((["--no-words"], None))

    for words_args, run_cwd in attempts:
        cmd = [sys.executable, str(lint_script), "--json", "--doc-type", doc_type, *words_args, "-"]
        proc = subprocess.run(
            cmd,
            input=text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            cwd=run_cwd,
        )
        if proc.returncode in (0, 1) and proc.stdout.strip():
            data = json.loads(proc.stdout)
            findings = data.get("findings", [])
            return {
                "available": True,
                "skill_dir": str(skill_dir),
                "doc_type": doc_type,
                "words_dir": str(words_dir) if "--words" in words_args and words_dir else None,
                "finding_count": len(findings),
                "counts": data.get("counts", {}),
                "findings": findings,
            }
    return {
        "available": True,
        "skill_dir": str(skill_dir),
        "doc_type": doc_type,
        "finding_count": 0,
        "findings": [],
        "error": "yomiyasu_lint execution returned non-zero status",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="奨学金申請書・論文の文字数・引用・AI感・事実確度回帰を検査する")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit", help="原稿ファイルを監査する")
    p_audit.add_argument("file", help="検査対象のMarkdown/テキストファイル")
    p_audit.add_argument("--count-mode", choices=COUNT_MODES, default=None)
    p_audit.add_argument("--min-chars", type=int, default=None)
    p_audit.add_argument("--max-chars", type=int, default=None)
    p_audit.add_argument("--abstract-max", type=int, default=None)
    p_audit.add_argument("--require-ai-note", action="store_true")
    p_audit.add_argument("--db", help="参照する共通素材DBのパス")
    p_audit.add_argument("--auto-db", action="store_true", help="ローカル最新DBを自動解決してNG表現を検査する")
    p_audit.add_argument("--yomiyasu-lint", action="store_true", help="導入済みyomiyasu_lint.pyを併用して表現候補を追加取得する")
    p_audit.add_argument("--yomiyasu-doc-type", choices=("paper", "essay"), default=None, help="yomiyasuに渡す文書種別")
    p_audit.add_argument("--yomiyasu-words", help="明示指定する.yomiyasu-wordsフォルダ（省略時は自動探索）")
    p_audit.add_argument("--json", action="store_true")

    p_cmp = sub.add_parser("compare", help="自然化・短縮前後の原稿を比較し、事実確度の昇格や注記脱落を検査する")
    p_cmp.add_argument("before", help="修正前ファイル")
    p_cmp.add_argument("after", help="修正後ファイル")
    p_cmp.add_argument("--json", action="store_true")

    args = ap.parse_args()
    try:
        _load_core()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.cmd == "audit":
        target = Path(args.file)
        if not target.is_file():
            print(f"ERROR: ファイルが見つかりません: {target}", file=sys.stderr)
            return 2
        try:
            eff_cfg = load_effective_audit_config(
                cwd=target.parent,
                cli_overrides={
                    "count_mode": args.count_mode,
                    "min_chars": args.min_chars,
                    "max_chars": args.max_chars,
                    "abstract_max": args.abstract_max,
                    "yomiyasu_doc_type": args.yomiyasu_doc_type,
                },
            )
        except ValueError as exc:
            print(f"ERROR: 設定の安全性検証に失敗しました: {exc}", file=sys.stderr)
            return 2
        db_path: Path | None = None
        if args.db or args.auto_db:
            try:
                db_path, db_source = resolve_db(args.db, cwd=target.parent)
                if db_source != "cli:--db":
                    for msg in newer_unconventional_warnings(db_path):
                        print(f"WARNING: {msg}", file=sys.stderr)
            except FileNotFoundError:
                if args.db:
                    print(f"ERROR: 指定DBが見つかりません: {args.db}", file=sys.stderr)
                    return 2
        raw_text = target.read_text(encoding="utf-8-sig")
        res = audit_text(
            raw_text,
            count_mode=str(eff_cfg["count_mode"]),
            min_chars=eff_cfg.get("min_chars"),
            max_chars=eff_cfg.get("max_chars"),
            abstract_max=eff_cfg.get("abstract_max"),
            require_ai_note=args.require_ai_note,
            db_path=db_path,
            target=target,
        )
        if args.yomiyasu_lint:
            wdir = Path(args.yomiyasu_words).expanduser() if args.yomiyasu_words else find_yomiyasu_words_dir(target)
            res["yomiyasu"] = run_yomiyasu_lint(raw_text, doc_type=str(eff_cfg["yomiyasu_doc_type"]), words_dir=wdir)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[{res['status']}] counts={res['counts']}")
            if "reason" in res["summary"]:
                print(res["summary"]["reason"])
            for f in res["findings"]:
                loc = f"L{f['line']} " if f["line"] else ""
                print(f"  - {f['severity']} ({f['code']}) {loc}{f['message']}")
            if "yomiyasu" in res:
                ym = res["yomiyasu"]
                print(f"[yomiyasu] available={ym['available']} findings={ym['finding_count']}")
                for yf in ym.get("findings", [])[:15]:
                    print(f"  - yomiyasu ({yf.get('rule')}) L{yf.get('line')} {yf.get('message')}")
        return {"FAIL": 1, "ERROR": 2, "PARTIAL": 2}.get(res["status"], 0)

    if args.cmd == "compare":
        b_path, a_path = Path(args.before), Path(args.after)
        for p in (b_path, a_path):
            if not p.is_file():
                print(f"ERROR: ファイルが見つかりません: {p}", file=sys.stderr)
                return 2
        try:
            load_effective_audit_config(cwd=a_path.parent)
        except ValueError as exc:
            print(f"ERROR: 設定の安全性検証に失敗しました: {exc}", file=sys.stderr)
            return 2
        res = compare_versions(
            b_path.read_text(encoding="utf-8-sig"),
            a_path.read_text(encoding="utf-8-sig"),
            before=b_path,
            after=a_path,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[{res['status']}] summary={res['summary']}")
            for f in res["findings"]:
                print(f"  - {f['severity']} ({f['code']}) {f['message']}")
        return {"FAIL": 1, "ERROR": 2, "PARTIAL": 2}.get(res["status"], 0)

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
