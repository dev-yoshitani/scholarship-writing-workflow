#!/usr/bin/env python3
"""Convert structured Markdown essay/application drafts into formatted Word (.docx) files."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_artifacts import load_baseline  # noqa: E402

try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Mm, Pt
except ImportError as exc:  # pragma: no cover
    raise SystemExit("ERROR: python-docx が必要です。`pip install python-docx` を実行してください。") from exc


PRESET_NAMES = ("showa-ikeda", "rikokei", "standard")


def _resolve_preset_cfg(preset_name: str, baseline_path: Path | None = None, search_root: Path | None = None) -> dict:
    b = load_baseline(preset_name, explicit_path=baseline_path, search_root=search_root)
    page = b.get("page", {})
    typo = b.get("typography", {})
    struct = b.get("structure", {})
    return {
        "font_name": typo.get("font_name", "游明朝"),
        "font_size_pt": float(typo.get("font_size_pt", 10.5)),
        "chars_per_line": typo.get("chars_per_line"),
        "lines_per_page": typo.get("lines_per_page"),
        "width_mm": float(page.get("width_mm", 210.0)),
        "height_mm": float(page.get("height_mm", 297.0)),
        "margin_top_mm": float(page.get("margin_top_mm", 25.0)),
        "margin_bottom_mm": float(page.get("margin_bottom_mm", 25.0)),
        "margin_left_mm": float(page.get("margin_left_mm", 25.0)),
        "margin_right_mm": float(page.get("margin_right_mm", 25.0)),
        "line_spacing": float(typo.get("line_spacing", 1.2)),
        "page_numbers": bool(struct.get("page_numbers", True)),
        "page_break_on_hr": bool(struct.get("page_break_on_hr", preset_name == "showa-ikeda")),
    }


def _set_east_asia_font(run, font_name: str, size_pt: float | None = None, bold: bool | None = None) -> None:
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:eastAsia"), font_name)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold


def _add_page_number_footer(section, font_name: str) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run()
    _set_east_asia_font(r, font_name, 9.5)
    fldChar1 = OxmlElement("w:fldChar")
    fldChar1.set(qn("w:fldCharType"), "begin")
    instrText = OxmlElement("w:instrText")
    instrText.set(qn("xml:space"), "preserve")
    instrText.text = "PAGE"
    fldChar2 = OxmlElement("w:fldChar")
    fldChar2.set(qn("w:fldCharType"), "separate")
    fldChar3 = OxmlElement("w:fldChar")
    fldChar3.set(qn("w:fldCharType"), "end")
    r._r.append(fldChar1)
    r._r.append(instrText)
    r._r.append(fldChar2)
    r._r.append(fldChar3)


def _apply_doc_grid(section, chars_per_line: int | None, lines_per_page: int | None) -> None:
    if not chars_per_line and not lines_per_page:
        return
    sectPr = section._sectPr
    grid = sectPr.find(qn("w:docGrid"))
    if grid is None:
        grid = OxmlElement("w:docGrid")
        sectPr.append(grid)
    grid.set(qn("w:type"), "linesAndChars")
    if lines_per_page:
        # 20 dxa per point; ~18pt line pitch -> 360 dxa
        grid.set(qn("w:linePitch"), "360")
    if chars_per_line:
        # approximate 11pt full-width char spacing (~220 dxa)
        grid.set(qn("w:charSpace"), "0")


def _add_formatted_runs(p, text: str, font_name: str, size_pt: float) -> None:
    """Render minimal inline markdown (**bold**) into Word runs cleanly."""
    clean = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    parts = re.split(r"(\*\*[^*]+\*\*)", clean)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            r = p.add_run(part[2:-2])
            _set_east_asia_font(r, font_name, size_pt, bold=True)
        else:
            r = p.add_run(part)
            _set_east_asia_font(r, font_name, size_pt, bold=False)


def _add_table(doc: Document, rows: list[list[str]], font_name: str, size_pt: float) -> None:
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=ncols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:left w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:right w:val="single" w:sz="6" w:space="0" w:color="444444"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="888888"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="888888"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)
    for r_idx, row in enumerate(rows):
        for c_idx in range(ncols):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            cell = table.cell(r_idx, c_idx)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            if r_idx == 0:
                shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="EFEFEF"/>')
                cell._tc.get_or_add_tcPr().append(shading)
                r = p.add_run(cell_text.replace("**", ""))
                _set_east_asia_font(r, font_name, max(size_pt - 1.0, 9.0), bold=True)
            else:
                _add_formatted_runs(p, cell_text, font_name, max(size_pt - 1.0, 9.0))


def build_docx(
    md_path: Path,
    out_path: Path,
    preset_name: str = "standard",
    title: str | None = None,
    baseline_path: Path | None = None,
) -> Path:
    cfg = _resolve_preset_cfg(preset_name, baseline_path=baseline_path, search_root=md_path.parent)
    font_name = str(cfg["font_name"])
    font_size = float(cfg["font_size_pt"])

    doc = Document()
    section = doc.sections[0]
    section.page_width = Mm(float(cfg["width_mm"]))
    section.page_height = Mm(float(cfg["height_mm"]))
    section.top_margin = Mm(float(cfg["margin_top_mm"]))
    section.bottom_margin = Mm(float(cfg["margin_bottom_mm"]))
    section.left_margin = Mm(float(cfg["margin_left_mm"]))
    section.right_margin = Mm(float(cfg["margin_right_mm"]))
    _apply_doc_grid(section, cfg["chars_per_line"], cfg["lines_per_page"])
    if cfg["page_numbers"]:
        _add_page_number_footer(section, font_name)

    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(font_size)
    normal.element.get_or_add_rPr().append(parse_xml(f'<w:rFonts {nsdecls("w")} w:eastAsia="{font_name}"/>'))

    if title:
        tp = doc.add_paragraph()
        tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        tp.paragraph_format.space_before = Pt(12)
        tp.paragraph_format.space_after = Pt(14)
        tr = tp.add_run(title)
        _set_east_asia_font(tr, font_name, font_size + 4.0, bold=True)

    lines = md_path.read_text(encoding="utf-8-sig").splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        if not s:
            i += 1
            continue
        if re.match(r"^---+$", s):
            if cfg["page_break_on_hr"]:
                doc.add_page_break()
            i += 1
            continue
        # Table block
        if s.startswith("|") and s.endswith("|"):
            tbl_rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                tline = lines[i].strip()
                if not re.match(r"^\|[\s\-:|]+\|$", tline):
                    tbl_rows.append([c.strip() for c in tline.strip("|").split("|")])
                i += 1
            _add_table(doc, tbl_rows, font_name, font_size)
            continue
        # Headings
        hm = re.match(r"^(#{1,3})\s+(.+)$", s)
        if hm:
            level = len(hm.group(1))
            htext = hm.group(2).strip()
            hp = doc.add_heading(level=level)
            hp.paragraph_format.space_before = Pt(12 if level == 1 else 8)
            hp.paragraph_format.space_after = Pt(4)
            hr = hp.add_run(htext.replace("**", ""))
            _set_east_asia_font(hr, font_name, font_size + (3.0 if level == 1 else 1.5 if level == 2 else 0.5), bold=True)
            i += 1
            continue
        # Bullet list
        bm = re.match(r"^[-*]\s+(.+)$", s)
        if bm:
            bp = doc.add_paragraph(style="List Bullet")
            bp.paragraph_format.line_spacing = float(cfg["line_spacing"])
            bp.paragraph_format.space_after = Pt(2)
            _add_formatted_runs(bp, bm.group(1), font_name, font_size)
            i += 1
            continue
        # Quote
        qm = re.match(r"^>\s*(.+)$", s)
        if qm:
            qp = doc.add_paragraph()
            qp.paragraph_format.left_indent = Mm(8)
            qp.paragraph_format.line_spacing = float(cfg["line_spacing"])
            qp.paragraph_format.space_after = Pt(4)
            _add_formatted_runs(qp, qm.group(1), font_name, font_size)
            i += 1
            continue
        # Normal paragraph
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = float(cfg["line_spacing"])
        p.paragraph_format.space_after = Pt(4)
        _add_formatted_runs(p, s, font_name, font_size)
        i += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Markdown原稿からWord (.docx) ファイルを生成する")
    ap.add_argument("input_md", help="入力Markdownファイル")
    ap.add_argument("output_docx", help="出力Word (.docx) ファイル")
    ap.add_argument("--preset", choices=PRESET_NAMES, default="standard")
    ap.add_argument("--baseline", help="明示指定する書式ベースラインJSONパス")
    ap.add_argument("--title", help="文書先頭へ挿入する表題（任意）")
    args = ap.parse_args()

    in_path = Path(args.input_md)
    if not in_path.is_file():
        print(f"ERROR: 入力ファイルが見つかりません: {in_path}", file=sys.stderr)
        return 2
    saved = build_docx(
        in_path,
        Path(args.output_docx),
        preset_name=args.preset,
        title=args.title,
        baseline_path=Path(args.baseline) if args.baseline else None,
    )
    print(f"Generated DOCX: {saved} (preset={args.preset})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
