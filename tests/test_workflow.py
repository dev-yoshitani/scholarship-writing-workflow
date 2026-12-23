#!/usr/bin/env python3
"""Unit tests for scholarship-writing-workflow v2.0 (stdlib unittest only)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from docx import Document
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_test_core_root() -> Path:
    env_w = os.environ.get("AGENT_CORE_WRITING_DIR", "").strip()
    if env_w:
        return Path(env_w).expanduser()
    try:
        from agent_core.resources import resolve_writing_dir

        return resolve_writing_dir()
    except Exception:
        pass
    return REPO_ROOT.parent.parent / "writing"


CORE_ROOT = _resolve_test_core_root()
SKILL_DIR = REPO_ROOT / "package" / "payload" / ".agents" / "skills" / "japanese-scholarship-writing"
TSUZURI_DIR = (
    CORE_ROOT / "vendor" / "tsuzuri"
    if (CORE_ROOT / "vendor" / "tsuzuri").is_dir()
    else (Path.home() / ".gemini" / "config" / "skills" / "tsuzuri")
)
SCRIPTS_DIR = SKILL_DIR / "scripts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
PACKAGE_DIR = REPO_ROOT / "package"

for p in (str(SCRIPTS_DIR), str(PACKAGE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_docx  # noqa: E402
import draft_audit  # noqa: E402
import init_application  # noqa: E402
import install_all  # noqa: E402
import prepare_review_round  # noqa: E402
import resolve_material_db  # noqa: E402
import start_application  # noqa: E402
import validate_artifacts  # noqa: E402


class TestScholarshipWorkflow(unittest.TestCase):
    def test_resolve_material_db_newest_and_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            old_db = tdir / "奨学金応募文章・共通素材DB（2026-08-13更新）.md"
            new_db = tdir / "奨学金応募文章・共通素材DB（2026-10-03更新）.md"
            old_db.write_text((FIXTURES_DIR / "dummy_db_2026-08-13.md").read_text(encoding="utf-8"), encoding="utf-8")
            new_db.write_text((FIXTURES_DIR / "dummy_db_2026-10-03.md").read_text(encoding="utf-8"), encoding="utf-8")

            resolved, source = resolve_material_db.resolve_db(str(tdir))
            self.assertEqual(resolved, new_db.resolve())
            self.assertIn("cli:--db", source)

            prev = os.environ.get("SCHOLARSHIP_MATERIAL_DB")
            try:
                os.environ["SCHOLARSHIP_MATERIAL_DB"] = str(old_db)
                env_res, env_src = resolve_material_db.resolve_db(None, cwd=tdir)
                self.assertEqual(env_res, old_db.resolve())
                self.assertTrue(env_src.startswith("env:"))
            finally:
                if prev is None:
                    os.environ.pop("SCHOLARSHIP_MATERIAL_DB", None)
                else:
                    os.environ["SCHOLARSHIP_MATERIAL_DB"] = prev

            sub = tdir / "sub" / "nested"
            sub.mkdir(parents=True)
            (tdir / ".scholarship-workflow.json").write_text(
                json.dumps({"db_dir": str(tdir)}, ensure_ascii=False), encoding="utf-8"
            )
            cfg_res, cfg_src = resolve_material_db.resolve_db(None, cwd=sub)
            self.assertEqual(cfg_res, new_db.resolve())
            self.assertIn("project-config", cfg_src)

            phrases = resolve_material_db.extract_db_guard_phrases(new_db)
            self.assertIn("絶対に壊れない機構を設計できる", phrases)
            self.assertIn("ロケット開発の全工程を独力で完了させた", phrases)

            meta = resolve_material_db.get_db_metadata(new_db, cfg_src)
            self.assertEqual(meta["detected_date"], "2026-10-03")
            self.assertEqual(len(meta["sha256"]), 64)

    def test_draft_audit_slop_and_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "dummy_db.md"
            db_path.write_text((FIXTURES_DIR / "dummy_db_2026-10-03.md").read_text(encoding="utf-8"), encoding="utf-8")

            slop_text = (FIXTURES_DIR / "sample_ai_slop_draft.md").read_text(encoding="utf-8")
            slop_res = draft_audit.audit_text(
                slop_text,
                count_mode="showa-ikeda",
                min_chars=100,
                max_chars=12000,
                abstract_max=800,
                require_ai_note=True,
                db_path=db_path,
            )
            self.assertEqual(slop_res["status"], "FAIL")
            codes = {f["code"] for f in slop_res["findings"]}
            self.assertIn("citation.missing_bib_entry", codes)
            self.assertIn("citation.draft_source", codes)
            self.assertIn("privacy.slack_url", codes)
            self.assertIn("placeholder.leak", codes)
            self.assertIn("ai_note.missing", codes)
            self.assertIn("db.forbidden_phrase", codes)
            self.assertIn("auditor.auditor_excerpt_disclaimer", codes)
            self.assertIn("ai_slop.slide_heading_dash", codes)
            self.assertIn("ai_slop.slide_heading_pattern", codes)
            self.assertIn("ai_slop.colon_headings", codes)
            self.assertIn("ai_slop.canned_mie_tekitano", codes)
            self.assertIn("ai_slop.artificial_main_case", codes)
            self.assertIn("rhythm.connective_run", codes)

            clean_text = (FIXTURES_DIR / "sample_clean_draft.md").read_text(encoding="utf-8")
            clean_res = draft_audit.audit_text(
                clean_text,
                count_mode="showa-ikeda",
                min_chars=100,
                max_chars=12000,
                abstract_max=800,
                require_ai_note=True,
                db_path=db_path,
            )
            self.assertEqual(clean_res["status"], "PASS", msg=f"Unexpected findings: {clean_res['findings']}")

    def test_draft_audit_compare_regression(self) -> None:
        before = (FIXTURES_DIR / "sample_before_naturalize.md").read_text(encoding="utf-8")
        after = (FIXTURES_DIR / "sample_after_escalated.md").read_text(encoding="utf-8")
        cmp_res = draft_audit.compare_versions(before, after)
        self.assertEqual(cmp_res["status"], "FAIL")
        by_code = {f["code"]: f["severity"] for f in cmp_res["findings"]}
        self.assertEqual(by_code.get("fidelity.escalation.evidence_absence"), "WARN")
        self.assertEqual(by_code.get("fidelity.escalation.excerpt_absence"), "WARN")
        self.assertEqual(by_code.get("fidelity.escalation.causal_hedge"), "FAIL")
        self.assertEqual(by_code.get("fidelity.escalation.conditional_change"), "FAIL")
        self.assertEqual(by_code.get("compare.dropped_ai_note"), "FAIL")

        scoped_before = (
            "# テスト\n手元の記録からは修理後の確認結果が確認できなかった。"
            "資料の読んだ範囲には判定基準が見当たらなかった[1]。\n"
            "# 参考文献一覧\n[1] 資料\n# 生成AIの利用に関する注記\n利用した。\n"
        )
        scoped_after = (
            "# テスト\n共有チャンネルには修理後の確認記録が残っていない。"
            "作業前に見る手順書には判定基準が書かれていない[1]。\n"
            "# 参考文献一覧\n[1] 資料\n# 生成AIの利用に関する注記\n利用した。\n"
        )
        scoped_res = draft_audit.compare_versions(scoped_before, scoped_after)
        self.assertEqual(scoped_res["status"], "PASS", msg=f"Unexpected findings: {scoped_res['findings']}")

        unscoped_after = (
            "# テスト\n記録は残っていない[1]。\n"
            "# 参考文献一覧\n[1] 資料\n# 生成AIの利用に関する注記\n利用した。\n"
        )
        unscoped_res = draft_audit.compare_versions(scoped_before, unscoped_after)
        self.assertEqual(unscoped_res["status"], "WARN", msg=f"Expected WARN only: {unscoped_res['findings']}")

        same_res = draft_audit.compare_versions(before, before)
        self.assertEqual(same_res["status"], "PASS")

        active_before = (
            "# テスト\n測った流量が仕様値より少なかったため、ポンプの劣化が疑われた[1]。\n"
            "# 参考文献一覧\n[1] 資料\n# 生成AIの利用に関する注記\n利用した。\n"
        )
        active_after = (
            "# テスト\n測った流量が仕様値より少なかったため、私はポンプの劣化を疑った[1]。\n"
            "# 参考文献一覧\n[1] 資料\n# 生成AIの利用に関する注記\n利用した。\n"
        )
        active_res = draft_audit.compare_versions(active_before, active_after)
        self.assertEqual(active_res["status"], "PASS", msg=f"Active voice hedge should not escalate: {active_res['findings']}")

    def test_char_count_modes(self) -> None:
        sample = "# 題目\n\n# 梗概\nあいうえお。\n\n# 本文\n## 1. 導入\nかきくけこ[1]。\n\n| A | B |\n| --- | --- |\n| 12 | 34 |\n\n# 参考文献一覧\n[1] テスト文献\n\n# 生成AIの利用に関する注記\n利用した。\n"
        si = draft_audit.compute_counts(sample, "showa-ikeda")
        self.assertEqual(si["abstract"], len("あいうえお。"))
        self.assertEqual(si["body_without_tables"], len("1.導入かきくけこ[1]。"))
        self.assertEqual(si["body_with_tables"], len("1.導入かきくけこ[1]。AB1234"))

        rk = draft_audit.compute_counts("# 主題\n本文 123[1]。\n\n# 参考文献一覧\n[1] 文献", "rikokei")
        self.assertEqual(rk["primary"], len("主題本文 123[1]。"))

        fm = draft_audit.compute_counts("## 志望動機\nテスト文章です。\n（7字）", "form")
        self.assertEqual(fm["primary"], len("テスト文章です。"))

    def test_init_application_and_prepare_review_round(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_dir = root / "db"
            db_dir.mkdir()
            (db_dir / "奨学金応募文章・共通素材DB（2026-10-03更新）.md").write_text(
                (FIXTURES_DIR / "dummy_db_2026-10-03.md").read_text(encoding="utf-8"), encoding="utf-8"
            )

            init_res = init_application.init_application("sample_contest", root=root, track="essay", db_arg=str(db_dir))
            case_dir = Path(init_res["case_dir"])
            self.assertTrue((case_dir / "input").is_dir())
            self.assertTrue((case_dir / "work" / "thesis_gate.md").is_file())
            self.assertTrue((case_dir / "work" / "evidence_ledger.md").is_file())
            self.assertIn("2026-10-03", (case_dir / "work" / "application_brief.md").read_text(encoding="utf-8"))

            draft_path = case_dir / "output" / "draft_v1.md"
            draft_path.write_text((FIXTURES_DIR / "sample_clean_draft.md").read_text(encoding="utf-8"), encoding="utf-8")

            r1 = prepare_review_round.prepare_review_round("sample_contest", root=root, round_number=1, draft_path=draft_path, db_arg=str(db_dir))
            handoff1 = Path(r1["handoff_path"]).read_text(encoding="utf-8")
            self.assertIn(r1["draft_sha256"], handoff1)
            self.assertIn("架空ロボットサークル", handoff1)
            self.assertTrue(Path(r1["return_prompt_path"]).is_file())
            self.assertTrue(Path(r1["context_path"]).is_file())

            r2 = prepare_review_round.prepare_review_round("sample_contest", root=root, round_number=2, draft_path=draft_path, db_arg=str(db_dir))
            self.assertIn("第2回査読", Path(r2["handoff_path"]).read_text(encoding="utf-8"))
            log_text = Path(r2["log_path"]).read_text(encoding="utf-8")
            self.assertIn("Round 1", log_text)
            self.assertIn("Round 2", log_text)

            with self.assertRaises(ValueError):
                prepare_review_round.prepare_review_round("sample_contest", root=root, round_number=4, draft_path=draft_path, max_rounds=3)

    def test_prepare_review_round_six_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "奨学金応募文章・共通素材DB（2026-10-03更新）.md").write_text(
                (FIXTURES_DIR / "dummy_db_2026-10-03.md").read_text(encoding="utf-8"), encoding="utf-8"
            )
            init_application.init_application("essay_six", root=root, track="essay", db_arg=str(root))
            case_dir = root / "applications" / "essay_six"
            draft_path = case_dir / "output" / "draft_v1.md"
            draft_path.write_text((FIXTURES_DIR / "sample_clean_draft.md").read_text(encoding="utf-8"), encoding="utf-8")
            (case_dir / "review" / "roundtrip-log.md").write_text("# 履歴\n前回の極秘判定: 重大指摘99件\n", encoding="utf-8")

            # 1) Environment-neutral core (adapter='generic')
            s_gen = prepare_review_round.prepare_review_round(
                "essay_six",
                root=root,
                round_number=2,
                draft_path=draft_path,
                review_mode="six-stage",
                stage=1,
                adapter="generic",
                db_arg=str(root),
            )
            self.assertIsNone(s_gen["swarm_prompt_path"])
            gen_prompt = Path(s_gen["review_prompt_path"]).read_text(encoding="utf-8")
            self.assertFalse(gen_prompt.startswith("/swarm"))
            gen_ctx = json.loads(Path(s_gen["context_path"]).read_text(encoding="utf-8"))
            self.assertEqual(gen_ctx["adapter"], "generic")
            self.assertEqual(gen_ctx["roles"]["author"], "Author")

            # 2) T3 Cross-Model Swarm adapter
            s_t3 = prepare_review_round.prepare_review_round(
                "essay_six",
                root=root,
                round_number=3,
                draft_path=draft_path,
                review_mode="six-stage",
                stage=1,
                adapter="t3-cross-swarm",
                db_arg=str(root),
            )
            self.assertTrue(Path(s_t3["adapter_prompt_path"]).read_text(encoding="utf-8").startswith("/cross-swarm "))

            # 3) Antigravity /swarm adapter
            s1 = prepare_review_round.prepare_review_round(
                "essay_six",
                root=root,
                round_number=1,
                draft_path=draft_path,
                review_mode="six-stage",
                stage=1,
                adapter="antigravity",
                db_arg=str(root),
            )
            handoff_s1 = Path(s1["handoff_path"]).read_text(encoding="utf-8")
            self.assertNotIn("前回の極秘判定: 重大指摘99件", handoff_s1)
            self.assertIn("盲検保護", handoff_s1)
            self.assertIn("Keep候補", handoff_s1)
            self.assertIn("声の弱体化・掘り起こし", handoff_s1)
            return_s1 = Path(s1["return_prompt_path"]).read_text(encoding="utf-8")
            self.assertIn("Keep候補", return_s1)
            self.assertIsNotNone(s1["swarm_prompt_path"])
            swarm_txt = Path(s1["swarm_prompt_path"]).read_text(encoding="utf-8")
            self.assertTrue(swarm_txt.startswith("/swarm "))
            self.assertIn("Keep候補", swarm_txt)

            draft_path.write_text(draft_path.read_text(encoding="utf-8") + "\n追記段落。\n", encoding="utf-8")
            (root / ".yomiyasu-words").mkdir(parents=True, exist_ok=True)
            (root / ".yomiyasu-words" / "flag-patterns.txt").write_text("パターン\tテスト\n", encoding="utf-8")

            s6 = prepare_review_round.prepare_review_round(
                "essay_six",
                root=root,
                round_number=1,
                draft_path=draft_path,
                review_mode="six-stage",
                stage=6,
                target_agent="antigravity",
                db_arg=str(root),
            )
            changes = s6["context_changes"]
            self.assertTrue(any("対象原稿" in c for c in changes), msg=f"Expected draft change: {changes}")
            self.assertTrue(any("flag-patterns.txt" in c for c in changes), msg=f"Expected workspace file change: {changes}")
            self.assertIn("工程1（REVIEW_CONTEXT.json）からの変更検出", Path(s6["handoff_path"]).read_text(encoding="utf-8"))

    def test_format_baselines_and_validate_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            md_path = FIXTURES_DIR / "sample_clean_draft.md"

            for preset in ("showa-ikeda", "rikokei", "standard"):
                out_docx = tdir / f"{preset}.docx"
                build_docx.build_docx(md_path, out_docx, preset_name=preset, title="テスト題目")
                res = validate_artifacts.inspect_docx(out_docx, preset=preset, md_path=md_path)
                self.assertTrue(res["valid"], msg=f"Preset {preset} failed validation: {res}")
                self.assertIsNotNone(res["page_size_mm"])
                self.assertTrue(205.0 <= res["page_size_mm"]["width_mm"] <= 215.0)
                self.assertTrue(res["has_page_numbers"])

            cover_md = tdir / "cover.md"
            cover_md.write_text("氏名：［要記入］\n\n" + md_path.read_text(encoding="utf-8"), encoding="utf-8")
            cover_docx = tdir / "cover.docx"
            build_docx.build_docx(cover_md, cover_docx, preset_name="showa-ikeda", title="テスト題目")
            cover_res = validate_artifacts.inspect_docx(cover_docx, preset="showa-ikeda", md_path=cover_md)
            self.assertTrue(cover_res["valid"], msg=f"Cover fill marker should only WARN: {cover_res}")
            self.assertTrue(any("要記入" in m for m in cover_res["cover_fill_markers"]))
            self.assertTrue(any("要記入" in w for w in cover_res["warnings"]))

            bad_md = tdir / "bad.md"
            bad_md.write_text(md_path.read_text(encoding="utf-8") + "\n\nここに TODO を残す。\n", encoding="utf-8")
            bad_docx = tdir / "bad.docx"
            build_docx.build_docx(bad_md, bad_docx, preset_name="standard", title="不良テスト")
            bad_res = validate_artifacts.inspect_docx(bad_docx, preset="standard", md_path=bad_md)
            self.assertFalse(bad_res["valid"])
            self.assertTrue(any("TODO" in e for e in bad_res["errors"]), msg=f"Expected TODO error: {bad_res['errors']}")

            short_md = tdir / "short.md"
            short_md.write_text("# 題目\n" + ("短いテスト文章です。" * 20) + "\n", encoding="utf-8")
            drift_res = validate_artifacts.inspect_docx(tdir / "standard.docx", preset="standard", md_path=short_md)
            self.assertFalse(drift_res["valid"])
            self.assertTrue(any("文字数差" in e for e in drift_res["errors"]), msg=f"Expected drift error: {drift_res['errors']}")

    def test_start_application_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            init_application.init_application("launcher_case", root=ws, track="essay")
            init_application.init_application("short_case", root=ws, track="short")

            # Environment-neutral core actions
            r_gen = start_application.write_start_prompt("launcher_case", "new", root=ws, clipboard=False)
            self.assertIn("Author として完結", r_gen["prompt"])
            self.assertNotIn("/swarm ", r_gen["prompt"])
            self.assertIn("tsuzuri", r_gen["prompt"])

            r_gen_rev = start_application.write_start_prompt("launcher_case", "review", root=ws, clipboard=False)
            self.assertFalse(r_gen_rev["prompt"].startswith("/swarm "))
            self.assertIn("独立6工程レビュー", r_gen_rev["prompt"])

            # Adapter-specific actions
            r_ag = start_application.write_start_prompt("launcher_case", "ag-new", root=ws, clipboard=False)
            self.assertIn("Author として完結", r_ag["prompt"])
            self.assertIn("tsuzuri", r_ag["prompt"])
            self.assertNotIn("scholarship_runtime", r_ag["prompt"])
            self.assertTrue(Path(r_ag["prompt_path"]).is_file())

            r_short = start_application.write_start_prompt("short_case", "ag-new", root=ws, clipboard=False)
            self.assertIn("track: short", r_short["prompt"])
            self.assertNotIn("独立6工程レビュー", r_short["prompt"])

            r_rev = start_application.write_start_prompt("launcher_case", "ag-review", root=ws, clipboard=False)
            self.assertTrue(r_rev["prompt"].startswith("/swarm "))

            r_t3_rev = start_application.write_start_prompt("launcher_case", "review", root=ws, adapter="t3-cross-swarm", clipboard=False)
            self.assertTrue(r_t3_rev["prompt"].startswith("/cross-swarm "))

            r_so = start_application.write_start_prompt("launcher_case", "codex-second-opinion", root=ws, clipboard=False)
            self.assertIn("scholarship_verifier", r_so["prompt"])
            self.assertIn("直接編集しない", r_so["prompt"])
            self.assertNotIn("SCHOLARSHIP_TASK", r_so["prompt"])

            r_cw = start_application.write_start_prompt("launcher_case", "codex-write", root=ws, clipboard=False)
            self.assertIn("draft_audit.py", r_cw["prompt"])
            self.assertNotIn("SCHOLARSHIP_READY", r_cw["prompt"])

            cases = start_application.list_cases(ws)
            self.assertEqual({c["name"] for c in cases}, {"launcher_case", "short_case"})

    def test_windows_batch_files_execute_cleanly(self) -> None:
        if sys.platform != "win32":
            self.skipTest("Windows batch test only runs on win32")
        for bat in (
            REPO_ROOT / "package" / "INSTALL_ALL.bat",
            REPO_ROOT / "package" / "payload" / "START_APPLICATION.bat",
        ):
            raw = bat.read_bytes()
            self.assertIn(b"\r\n", raw, msg=f"{bat.name} must use CRLF line endings")
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), msg=f"{bat.name} contains bare LF")

        proc_inst = subprocess.run(
            ["cmd", "/c", str(REPO_ROOT / "package" / "INSTALL_ALL.bat"), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc_inst.returncode, 0, msg=f"INSTALL_ALL.bat failed: {proc_inst.stdout}\n{proc_inst.stderr}")
        self.assertIn("--check", proc_inst.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "ws"
            ag = base / "ag"
            cx = base / "cx"
            ws.mkdir()
            ops = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=None, sync_global=False)
            install_all.apply_plan(ops, ws)
            proc_start = subprocess.run(
                ["cmd", "/c", str(ws / "START_APPLICATION.bat"), "--case", "bat_test", "--new", "--action", "ag-new", "--no-clip"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc_start.returncode, 0, msg=f"START_APPLICATION.bat failed: {proc_start.stdout}\n{proc_start.stderr}")
            self.assertTrue((ws / "applications" / "bat_test" / "START_PROMPT.txt").is_file())

    def test_tsuzuri_bundled_cli(self) -> None:
        tsuzuri_script = TSUZURI_DIR / "scripts" / "tsuzuri.py"
        self.assertTrue(tsuzuri_script.is_file(), msg="Bundled tsuzuri.py missing")
        # Confirm v1.1.2 split reference files are present
        self.assertTrue((TSUZURI_DIR / "references" / "revise.md").is_file())
        self.assertTrue((TSUZURI_DIR / "references" / "read-review.md").is_file())
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            draft = tdir / "draft.md"
            draft.write_text("# 題目\n\nこれはテスト用の日本語本文である。\n", encoding="utf-8")
            env = dict(os.environ)
            env["TSUZURI_NO_GITIGNORE"] = "1"
            env["TSUZURI_REGISTRY"] = str(tdir / "records.json")
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(tsuzuri_script), "init", str(draft)],
                cwd=str(tdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"tsuzuri init failed: {proc.stderr}")
            self.assertTrue((tdir / "draft.md.tsuzuri").is_dir())
            self.assertFalse((tdir / ".gitignore").exists(), msg="tsuzuri must not create .gitignore when TSUZURI_NO_GITIGNORE=1")

    def test_install_all_isolated_idempotent_and_custom_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "workspace"
            ag = base / "antigravity_skills"
            cx = base / "codex_skills"
            ucfg = base / "user_config" / "config.json"
            ws.mkdir()
            (ws / ".agent" / "rules").mkdir(parents=True)
            (ws / ".agent" / "rules" / "scholarship-db.md").write_text("# 既存ルール\n保持される本文。\n", encoding="utf-8")
            (ws / "AGENTS.md").write_text("# 既存のAGENTS\nユーザー独自メモ。\n", encoding="utf-8")
            (ws / "GEMINI.md").write_text("# 既存のGEMINI\n", encoding="utf-8")
            (ws / "個人書類").mkdir()
            (ws / "個人書類" / "keep.txt").write_text("do not touch", encoding="utf-8")

            # Seed legacy hooks.json containing BOTH our retired hook AND an unrelated user hook -> only ours is stripped
            (ws / ".codex").mkdir(parents=True)
            (ws / ".codex" / "hooks.json").write_text(
                json.dumps(
                    {
                        "hooks": {
                            "Stop": [
                                {"hooks": [{"type": "command", "command": "echo keep-other-hook"}]},
                                {"hooks": [{"type": "command", "command": "python scholarship_runtime.py --hook"}]},
                            ]
                        }
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            # Seed obsolete workspace yomiyasu 3.4.0 to verify backup & anti-shadowing removal
            old_ws_yomiyasu = ws / ".agents" / "skills" / "yomiyasu"
            (old_ws_yomiyasu / "scripts").mkdir(parents=True)
            (old_ws_yomiyasu / "SKILL.md").write_text("---\nname: yomiyasu\nmetadata:\n  version: \"3.4.0\"\n---\n", encoding="utf-8")
            (old_ws_yomiyasu / "scripts" / "yomiyasu_lint.py").write_text("# obsolete 3.4.0\n", encoding="utf-8")

            # Seed stale legacy Codex skill to verify backup & stale file removal
            old_codex_skill = cx / "japanese-scholarship-writing"
            (old_codex_skill / "references").mkdir(parents=True)
            (old_codex_skill / "references" / "applicant-materials.md").write_text("stale snapshot", encoding="utf-8")

            jw_dir = ag / "japanese-writing"
            jw_dir.mkdir(parents=True)
            (jw_dir / "SKILL.md").write_text("untouched japanese-writing", encoding="utf-8")

            ops1 = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=ucfg)
            self.assertGreater(len(ops1), 0)
            backup_dir = install_all.apply_plan(ops1, ws)
            self.assertIsNotNone(backup_dir)
            self.assertTrue((backup_dir / "codex_japanese-scholarship-writing" / "references" / "applicant-materials.md").is_file())
            self.assertFalse((old_codex_skill / "references" / "applicant-materials.md").exists())
            self.assertTrue((old_codex_skill / "SKILL.md").is_file())
            self.assertTrue((ag / "japanese-scholarship-writing" / "SKILL.md").is_file())
            self.assertTrue((ws / ".agents" / "skills" / "japanese-scholarship-writing" / "SKILL.md").is_file())

            # Shared core skills (tsuzuri v1.1.2, yomiyasu 3.4.1, review-core) synced to global dirs,
            # and obsolete workspace yomiyasu 3.4.0 backed up and removed (anti-shadowing)
            self.assertFalse(old_ws_yomiyasu.exists())
            self.assertTrue((backup_dir / "legacy_workspace_yomiyasu" / "SKILL.md").is_file())
            for t_root in (ag / "tsuzuri", cx / "tsuzuri"):
                self.assertTrue((t_root / "SKILL.md").is_file())
                self.assertTrue((t_root / "scripts" / "tsuzuri.py").is_file())
                self.assertTrue((t_root / "references" / "revise.md").is_file())
                self.assertTrue((t_root / "references" / "templates" / "論文（LaTeX）.md").is_file())
            for y_root in (ag / "yomiyasu", cx / "yomiyasu"):
                self.assertTrue((y_root / "SKILL.md").is_file())
            for r_root in (ag / "review-core", cx / "review-core"):
                self.assertTrue((r_root / "SKILL.md").is_file())

            # Workspace-only files deployed; retired hooks stripped while unrelated hook kept
            self.assertTrue((ws / "START_APPLICATION.bat").is_file())
            self.assertTrue((ws / "templates" / "format-baselines" / "showa-ikeda.json").is_file())
            verifier_path = ws / ".codex" / "agents" / "scholarship-verifier.toml"
            self.assertTrue(verifier_path.is_file())
            parsed_toml = tomllib.loads(verifier_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed_toml["name"], "scholarship_verifier")

            cleaned_hooks = json.loads((ws / ".codex" / "hooks.json").read_text(encoding="utf-8"))
            stop_cmds = [h["command"] for entry in cleaned_hooks["hooks"]["Stop"] for h in entry["hooks"]]
            self.assertEqual(stop_cmds, ["echo keep-other-hook"])
            self.assertFalse((cx.parent / "hooks.json").exists())

            # If hooks.json ONLY contained our retired hook, installer removes hooks.json cleanly
            (ws / ".codex" / "hooks.json").write_text(
                json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python scholarship_runtime.py --hook"}]}]}}),
                encoding="utf-8",
            )
            ops_clean = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=ucfg)
            install_all.apply_plan(ops_clean, ws)
            self.assertFalse((ws / ".codex" / "hooks.json").exists())

            self.assertEqual((jw_dir / "SKILL.md").read_text(encoding="utf-8"), "untouched japanese-writing")
            self.assertEqual((ws / "個人書類" / "keep.txt").read_text(encoding="utf-8"), "do not touch")
            self.assertIn("ユーザー独自メモ。", (ws / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertIn("START_APPLICATION.bat", (ws / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertIn("保持される本文。", (ws / ".agent" / "rules" / "scholarship-db.md").read_text(encoding="utf-8"))
            self.assertTrue((ws / ".yomiyasu-words" / "flag-patterns.txt").is_file())
            self.assertTrue(ucfg.is_file())

            # Second run must be a strict no-op (0 operations)
            ops2 = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=ucfg)
            self.assertEqual(len(ops2), 0, msg=f"Not idempotent: {[o.target for o in ops2]}")

            # Custom-edit protection
            verifier_path.write_text(verifier_path.read_text(encoding="utf-8") + "\n# custom user note\n", encoding="utf-8")
            skipped: list[str] = []
            ops3 = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=ucfg, skipped_custom=skipped)
            self.assertIn(".codex/agents/scholarship-verifier.toml", skipped)
            self.assertFalse(any(o.target == verifier_path for o in ops3))

            ops4 = install_all.build_plan(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=ucfg, force_overwrite_custom=True)
            self.assertTrue(any(o.target == verifier_path for o in ops4))

            for root_skill in (
                ws / ".agents" / "skills" / "japanese-scholarship-writing",
                ag / "japanese-scholarship-writing",
                cx / "japanese-scholarship-writing",
            ):
                skill_md = (root_skill / "SKILL.md").read_text(encoding="utf-8")
                fm = skill_md.split("---", 2)[1]
                parsed_fm = yaml.safe_load(fm)
                self.assertEqual(parsed_fm["name"], "japanese-scholarship-writing")
                parsed_yaml = yaml.safe_load((root_skill / "agents" / "openai.yaml").read_text(encoding="utf-8"))
                self.assertTrue(parsed_yaml["policy"]["allow_implicit_invocation"])

    def test_install_all_keeps_unknown_files_and_removes_dropped_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws, ag, cx = base / "workspace", base / "ag", base / "cx"
            ws.mkdir()
            kw = dict(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=None)
            install_all.apply_plan(install_all.build_plan(**kw), ws)

            codex_scripts = cx / "japanese-scholarship-writing" / "scripts"
            user_added = codex_scripts / "my_local_helper.py"
            user_added.write_text("# added by hand\n", encoding="utf-8")
            retired = codex_scripts / "scholarship_runtime.py"
            retired.write_text("# retired in v2.0.1\n", encoding="utf-8")

            kept: list[str] = []
            ops = install_all.build_plan(**kw, kept_unknown=kept)
            self.assertIn("codex_japanese-scholarship-writing/scripts/my_local_helper.py", kept)
            self.assertFalse(any(o.target == user_added for o in ops))
            self.assertTrue(any(o.kind == "delete" and o.target == retired for o in ops))
            install_all.apply_plan(ops, ws)
            self.assertTrue(user_added.is_file())
            self.assertFalse(retired.exists())

            # A file the installer itself placed earlier is removed once it leaves the payload.
            ledger = json.loads((ws / install_all.INSTALLED_HASHES_FILE).read_text(encoding="utf-8"))
            ledger["managed_files"]["codex_japanese-scholarship-writing"].append("scripts/dropped_tool.py")
            (ws / install_all.INSTALLED_HASHES_FILE).write_text(json.dumps(ledger), encoding="utf-8")
            dropped = codex_scripts / "dropped_tool.py"
            dropped.write_text("# shipped by an older release\n", encoding="utf-8")
            ops = install_all.build_plan(**kw)
            self.assertTrue(any(o.kind == "delete" and o.target == dropped for o in ops))

    def test_install_all_retires_vendored_agent_core(self) -> None:
        """Copies placed by the unreleased build that shipped agent-core in lib/ are cleaned without a ledger."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws, ag, cx = base / "workspace", base / "ag", base / "cx"
            ws.mkdir()
            skill = cx / "japanese-scholarship-writing"
            vendored = [
                skill / "lib" / "CORE_COMMIT",
                skill / "lib" / "agent_core" / "__init__.py",
                skill / "lib" / "agent_core" / "_bundled" / "writing" / "vendor" / "yomiyasu" / "SKILL.md",
                skill / "scripts" / "_core_path.py",
            ]
            for f in vendored:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("# vendored\n", encoding="utf-8")
            own_file = skill / "lib" / "my_notes.txt"
            own_file.write_text("keep\n", encoding="utf-8")

            kept: list[str] = []
            kw = dict(workspace=ws, antigravity_skills=ag, codex_skills=cx, user_config=None)
            ops = install_all.build_plan(**kw, kept_unknown=kept)
            deleted = {o.target for o in ops if o.kind == "delete"}
            for f in vendored:
                self.assertIn(f, deleted)
            self.assertIn("codex_japanese-scholarship-writing/lib/my_notes.txt", kept)
            install_all.apply_plan(ops, ws)
            for f in vendored:
                self.assertFalse(f.exists())
            self.assertFalse((skill / "lib" / "agent_core").exists())
            self.assertTrue(own_file.is_file())
            self.assertFalse((SKILL_DIR / "lib").exists(), "the payload must not ship agent-core")

    def test_draft_audit_reports_missing_agent_core(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.md"
            draft.write_text("本文です。\n", encoding="utf-8")
            blocker = Path(tmp) / "block"
            (blocker / "agent_core").mkdir(parents=True)
            (blocker / "agent_core" / "__init__.py").write_text("raise ImportError('blocked for test')\n", encoding="utf-8")
            env = dict(os.environ, PYTHONPATH=str(blocker), PYTHONIOENCODING="utf-8")
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(SCRIPTS_DIR / "draft_audit.py"), "audit", str(draft)],
                capture_output=True, text=True, encoding="utf-8", env=env,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("agent-core", proc.stderr)
            self.assertIn("pip install", proc.stderr)

    def test_resolve_material_db_warns_about_newer_unconventional_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            db = tdir / "奨学金応募文章・共通素材DB（2026-10-03更新）.md"
            db.write_text((FIXTURES_DIR / "dummy_db_2026-10-03.md").read_text(encoding="utf-8"), encoding="utf-8")
            newer = tdir / "db_2026_12_5.md"
            newer.write_text("# 架空の新しいDB\n", encoding="utf-8")
            (tdir / "db_2026_09_1.md").write_text("# 古い\n", encoding="utf-8")
            for name in ("AGENTS.md", "feedback.md", "志望動機メモ.md", "db_backup_2026_12_9.md"):
                (tdir / name).write_text("x\n", encoding="utf-8")
            os.utime(db, (1_700_000_000, 1_700_000_000))

            found = resolve_material_db.find_newer_unconventional_mds(db)
            self.assertEqual([p.name for p in found], ["db_2026_12_5.md"])

            undated_db = tdir / "素材メモ.md"
            undated_db.write_text("x\n", encoding="utf-8")
            self.assertIn(undated_db.resolve(), resolve_material_db.find_newer_unconventional_mds(db))
            undated_db.unlink()

            env = dict(os.environ, SCHOLARSHIP_MATERIAL_DB=str(tdir), PYTHONIOENCODING="utf-8")
            cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS_DIR / "resolve_material_db.py")]
            proc = subprocess.run([*cmd, "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(proc.returncode, 0)
            meta = json.loads(proc.stdout)
            self.assertEqual(Path(meta["path"]), db.resolve())
            self.assertEqual(len(meta["warnings"]), 1)
            self.assertIn("db_2026_12_5.md", meta["warnings"][0])
            self.assertIn("WARNING", proc.stderr)

            proc = subprocess.run([*cmd, "--print-path"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout.strip(), str(db.resolve()))

            proc = subprocess.run([*cmd, "--db", str(db), "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout)["warnings"], [])

    def test_skill_md_is_an_entry_point(self) -> None:
        import re

        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 60)
        self.assertNotIn("adapters/", text)
        for rel in re.findall(r"\]\((references/[^)#]+)", text):
            self.assertTrue((SKILL_DIR / rel).is_file(), msg=rel)
        short_doc = (SKILL_DIR / "references" / "short-application.md").read_text(encoding="utf-8")
        self.assertIn("`yomiyasu/SKILL.md` を読まない", short_doc)
        self.assertIn("--yomiyasu-lint", short_doc)

    def test_skill_docs_only_reference_shipped_scripts(self) -> None:
        import re

        shipped = {p.name for p in SCRIPTS_DIR.iterdir() if p.is_file()}
        for doc in [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]:
            for name in re.findall(r"scripts[\\/]([A-Za-z0-9_]+\.(?:py|ps1))", doc.read_text(encoding="utf-8")):
                self.assertIn(name, shipped, msg=f"{doc.name} references missing script {name}")

    def test_build_submission_docx_layout(self) -> None:
        draft = "\n".join(
            [
                "# 梗概",
                "架空の梗概です。",
                "# 本文",
                "## 1. はじめに",
                "架空の本文です。",
                "| 項目 | 値 |",
                "| --- | --- |",
                "| 長さ | 10 mm |",
                "# 参考文献一覧",
                "[1] 架空著者『架空の本』架空出版, 2026.",
                "# 生成AIの利用に関する注記",
                "構成の相談に生成AIを使用した。",
            ]
        )
        cover_info = {
            "contest": "架空論文賞",
            "theme": "その他",
            "subtitle": "架空の副題",
            "school": "架空大学",
            "faculty": "架空学部",
            "grade": "1年",
            "age": "【要記入】",
            "name": "【要記入】",
        }
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "draft.md").write_text(draft, encoding="utf-8")
            (base / "cover.json").write_text(json.dumps(cover_info, ensure_ascii=False), encoding="utf-8")
            out = base / "out.docx"
            result = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", str(SCRIPTS_DIR / "build_submission_docx.py"),
                 str(base / "draft.md"), str(base / "cover.json"), str(out)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            doc = Document(str(out))
            texts = "\n".join(p.text for p in doc.paragraphs)
            for expected in ("架空論文賞", "課題：その他", "架空の本文です。", "構成の相談に生成AIを使用した。"):
                self.assertIn(expected, texts)
            self.assertEqual(len(doc.sections), 3)
            self.assertEqual(len(doc.tables), 1)
            body_xml = doc.element.xml
            self.assertIn("lowerRoman", body_xml)
            self.assertIn("TOC", body_xml)

    def test_ai_perspective_detection(self) -> None:
        text = (FIXTURES_DIR / "sample_ai_perspective_5_3.md").read_text(encoding="utf-8")
        res = draft_audit.audit_text(text, count_mode="showa-ikeda", require_ai_note=True)
        self.assertEqual(res["status"], "FAIL")
        codes = {f["code"] for f in res["findings"]}
        self.assertIn("ai_perspective.excerpt_only", codes)
        self.assertIn("ai_perspective.self_ignorance", codes)
        self.assertIn("ai_perspective.hand_not_known", codes)
        self.assertIn("ai_perspective.observer_timeline", codes)
        self.assertIn("ai_perspective.defensive_auditor_ese", codes)
        self.assertIn("ai_perspective.meta_stance_heading", codes)
        self.assertIn("ai_perspective.unconfirmed_dump", codes)

    def test_yomiyasu_flag_patterns_and_integration(self) -> None:
        y_dir = draft_audit.find_yomiyasu_dir()
        if y_dir is None:
            self.skipTest("yomiyasu is not installed on this machine")
        words_dir = REPO_ROOT / "package" / "payload" / ".yomiyasu-words"
        text = (FIXTURES_DIR / "sample_ai_perspective_5_3.md").read_text(encoding="utf-8")
        y_res = draft_audit.run_yomiyasu_lint(text, doc_type="paper", words_dir=words_dir)
        self.assertTrue(y_res["available"])
        self.assertNotIn("error", y_res)
        self.assertGreater(y_res["finding_count"], 0)
        rules = {f.get("rule") for f in y_res["findings"]}
        self.assertIn("project_term", rules)

    def test_no_hardcoded_models_or_machine_paths_in_package(self) -> None:
        forbidden_drive = "C" + ":\\" + "奨学金"
        for p in (REPO_ROOT / "package").rglob("*"):
            if "__pycache__" in p.parts or not p.is_file():
                continue
            if p.suffix.lower() in (".md", ".py", ".txt", ".toml"):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn("gpt-6.2", txt.lower(), msg=f"Hardcoded model name in {p}")
                self.assertNotIn(forbidden_drive, txt, msg=f"Hardcoded personal path in {p}")
                self.assertNotIn("writing-workflow-core", txt, msg=f"Legacy core ref in {p}")
        self.assertFalse(
            (REPO_ROOT / "package" / "payload" / ".agents" / "skills" / "tsuzuri").exists(),
            msg="Duplicate tsuzuri copy must not remain in scholarship-writing-workflow",
        )

    def test_four_level_config_precedence_and_safety_gate_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            prof = base / "profile.toml"
            prof.write_text('[audit]\ncount_mode = "form"\nmax_chars = 1000\n', encoding="utf-8")
            proj_dir = base / "case"
            proj_dir.mkdir()
            (proj_dir / ".scholarship-workflow.json").write_text(
                json.dumps({"audit": {"count_mode": "no-whitespace", "min_chars": 200}}),
                encoding="utf-8",
            )
            # 1) Public default
            eff1 = draft_audit.load_effective_audit_config(cwd=base)
            self.assertEqual(eff1["count_mode"], "no-newlines")
            # 2) Personal profile overrides default
            eff2 = draft_audit.load_effective_audit_config(cwd=base, profile_path=prof)
            self.assertEqual(eff2["count_mode"], "form")
            self.assertEqual(eff2["max_chars"], 1000)
            # 3) Project config overrides personal profile
            eff3 = draft_audit.load_effective_audit_config(cwd=proj_dir, profile_path=prof)
            self.assertEqual(eff3["count_mode"], "no-whitespace")
            self.assertEqual(eff3["max_chars"], 1000)
            self.assertEqual(eff3["min_chars"], 200)
            # 4) CLI overrides project config
            eff4 = draft_audit.load_effective_audit_config(
                cwd=proj_dir, profile_path=prof, cli_overrides={"count_mode": "raw"}
            )
            self.assertEqual(eff4["count_mode"], "raw")

            # Real CLI end-to-end 4-level precedence and negative safety gate tests
            draft = proj_dir / "draft.md"
            draft.write_text("# 題目\n\n私は架空の町で科学教室を開いた。\n", encoding="utf-8")
            script_path = SCRIPTS_DIR / "draft_audit.py"
            base_env = os.environ.copy()
            base_env.pop("SCHOLARSHIP_PROFILE", None)

            # Level 1 (default): no-newlines
            bare_dir = base / "bare"
            bare_dir.mkdir()
            bare_draft = bare_dir / "draft.md"
            bare_draft.write_text("# 題目\n\n私は架空の町で科学教室を開いた。\n", encoding="utf-8")
            p1 = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=base_env, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            self.assertEqual(json.loads(p1.stdout)["count_mode"], "no-newlines")

            # Level 2 (SCHOLARSHIP_PROFILE): form + max_chars=1000
            env_l2 = dict(base_env, SCHOLARSHIP_PROFILE=str(prof))
            p2 = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=env_l2, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            self.assertEqual(json.loads(p2.stdout)["count_mode"], "form")

            # Level 3 (.scholarship-workflow.json): no-whitespace (overrides profile)
            p3 = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(draft), "--json"],
                env=env_l2, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p3.returncode, 1, p3.stdout + p3.stderr)  # min_chars=200 fails count check
            d3 = json.loads(p3.stdout)
            self.assertEqual(d3["count_mode"], "no-whitespace")
            self.assertTrue(any(f["code"] == "count.under_min" for f in d3["findings"]))

            # Level 4 (CLI --count-mode raw --min-chars 1): overrides Level 3
            p4 = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(draft),
                 "--count-mode", "raw", "--min-chars", "1", "--json"],
                env=env_l2, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p4.returncode, 0, p4.stdout + p4.stderr)
            self.assertEqual(json.loads(p4.stdout)["count_mode"], "raw")

            # Negative CLI test: upper-layer config attempting to weaken safety gate exits 2
            bad_prof = base / "bad_profile.toml"
            bad_prof.write_text('[audit]\nfail_on = "never"\n', encoding="utf-8")
            p_bad = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=dict(base_env, SCHOLARSHIP_PROFILE=str(bad_prof)),
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_bad.returncode, 2, p_bad.stdout + p_bad.stderr)
            self.assertIn("安全性検証", p_bad.stderr)

            # Negative CLI tests: invalid / corrupt / missing upper-layer configs must fail closed with exit 2
            bad_mode_prof = base / "bad_mode.toml"
            bad_mode_prof.write_text('[audit]\ncount_mode = "bogus"\n', encoding="utf-8")
            p_bad_mode = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=dict(base_env, SCHOLARSHIP_PROFILE=str(bad_mode_prof)),
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_bad_mode.returncode, 2, p_bad_mode.stdout + p_bad_mode.stderr)

            bad_type_prof = base / "bad_type.toml"
            bad_type_prof.write_text('[audit]\nmax_chars = "10"\n', encoding="utf-8")
            p_bad_type = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=dict(base_env, SCHOLARSHIP_PROFILE=str(bad_type_prof)),
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_bad_type.returncode, 2, p_bad_type.stdout + p_bad_type.stderr)

            p_missing_prof = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(bare_draft), "--json"],
                env=dict(base_env, SCHOLARSHIP_PROFILE=str(base / "does_not_exist.toml")),
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_missing_prof.returncode, 2, p_missing_prof.stdout + p_missing_prof.stderr)

            corrupt_dir = base / "corrupt_proj"
            corrupt_dir.mkdir()
            (corrupt_dir / ".scholarship-workflow.json").write_text("{broken json", encoding="utf-8")
            corrupt_draft = corrupt_dir / "draft.md"
            corrupt_draft.write_text("# 題目\n\n本文。\n", encoding="utf-8")
            p_corrupt = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(script_path), "audit", str(corrupt_draft), "--json"],
                env=base_env, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_corrupt.returncode, 2, p_corrupt.stdout + p_corrupt.stderr)

            # Negative tests: weakening mandatory safety gates MUST be rejected
            for bad in (
                {"disable_safety_gates": True},
                {"fail_on": "none"},
                {"escalation_checks": False},
                {"ai_note_check": False},
                {"escalation_error_codes": ["causal_hedge"]},
                {"text.style": {"required": False}},
                {"text.fact_preservation": {"fail_on": "warning"}},
            ):
                with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                    draft_audit.validate_override_safety(bad)

            # Installer safety test: refuses missing workspace (no implicit cwd) & preserves existing user_config
            env_clean = dict(base_env)
            env_clean.pop("SCHOLARSHIP_WORKSPACE", None)
            env_clean.pop("SCHOLARSHIP_PROFILE", None)
            p_nows = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(REPO_ROOT / "package" / "install_all.py"),
                 "--no-global", "--no-user-config", "--check"],
                cwd=str(REPO_ROOT), env=env_clean, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_nows.returncode, 2, p_nows.stdout + p_nows.stderr)
            p_repo_ws = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(REPO_ROOT / "package" / "install_all.py"),
                 "--workspace", str(REPO_ROOT), "--no-global", "--no-user-config", "--check"],
                cwd=str(REPO_ROOT), env=env_clean, capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(p_repo_ws.returncode, 2, p_repo_ws.stdout + p_repo_ws.stderr)

            # Existing user_config pointing to another workspace must not be overwritten without --update-user-config
            existing_uc = base / "user_config.json"
            existing_uc.write_text(json.dumps({"workspace_root": str(base / "existing_ws")}), encoding="utf-8")
            other_ws = base / "other_ws"
            other_ws.mkdir()
            skipped: list[str] = []
            ops = install_all.build_plan(
                workspace=other_ws,
                antigravity_skills=base / "ag",
                codex_skills=base / "cx",
                user_config=existing_uc,
                sync_global=False,
                skipped_custom=skipped,
            )
            self.assertIn("user_config/config.json", skipped)
            self.assertFalse(any(op.target == existing_uc.resolve() for op in ops))

    def test_install_all_refuses_link_or_junction_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "ws"
            ag = base / "ag"
            cx = base / "cx"
            real_target = base / "real_skill_repo"
            real_target.mkdir()
            sentinel = real_target / "KEEP_ME.txt"
            sentinel.write_text("source repo content\n", encoding="utf-8")
            (ws / ".agents" / "skills").mkdir(parents=True)
            link_path = ws / ".agents" / "skills" / "japanese-scholarship-writing"
            if sys.platform == "win32":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_path), str(real_target)],
                    capture_output=True, text=True, check=False,
                )
                if proc.returncode != 0:
                    self.skipTest(
                        "junction could not be created here: "
                        + (proc.stderr or "") + (proc.stdout or "")
                    )
            else:
                link_path.symlink_to(real_target, target_is_directory=True)
            try:
                self.assertTrue(install_all._is_link_or_junction(link_path))
                with self.assertRaises(ValueError) as ctx:
                    install_all.build_plan(
                        workspace=ws,
                        antigravity_skills=ag,
                        codex_skills=cx,
                        user_config=None,
                        sync_global=False,
                    )
                self.assertIn("ジャンクション", str(ctx.exception))
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "source repo content\n")
            finally:
                if link_path.exists():
                    if sys.platform == "win32":
                        subprocess.run(["cmd", "/c", "rmdir", str(link_path)], check=False)
                    else:
                        link_path.unlink()

    def test_no_pii_in_repo(self) -> None:
        import re
        # Generic public-safe privacy/secret/machine-path checks (zero personal tokens stored in repo).
        # Optional private token file may be supplied via SCHOLARSHIP_PII_PATTERNS_FILE outside the repo.
        win_user_rx = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+", re.IGNORECASE)
        posix_user_rx = re.compile(r"/(?:Users|home)/[^/\s\"']+")
        secret_rx = re.compile(
            r"(?:ghp_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|sk-[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]{3,}PRIVATE KEY-----)"
        )
        email_rx = re.compile(r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com|example\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

        extra_tokens: list[str] = []
        ext_file = os.environ.get("SCHOLARSHIP_PII_PATTERNS_FILE", "").strip()
        if ext_file and Path(ext_file).is_file():
            extra_tokens = [
                ln.strip() for ln in Path(ext_file).read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]

        for p in REPO_ROOT.rglob("*"):
            if ".git" in p.parts or "__pycache__" in p.parts or not p.is_file():
                continue
            self.assertFalse(
                p.name.startswith("奨学金応募文章・共通素材DB"),
                msg=f"Real material DB file must never be in repo: {p}",
            )
            if p.suffix.lower() in (".md", ".py", ".yaml", ".yml", ".txt", ".bat", ".json", ".toml"):
                text = p.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(win_user_rx.search(text), msg=f"Windows user path in {p}")
                self.assertIsNone(posix_user_rx.search(text), msg=f"POSIX user path in {p}")
                self.assertIsNone(secret_rx.search(text), msg=f"Secret-like token in {p}")
                self.assertIsNone(email_rx.search(text), msg=f"Non-noreply email in {p}")
                for tok in extra_tokens:
                    self.assertNotIn(tok, text, msg=f"External private token detected in {p}")


if __name__ == "__main__":
    unittest.main()
