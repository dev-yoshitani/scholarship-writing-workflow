# -*- coding: utf-8 -*-
"""昭和池田賞 提出用 .docx 生成（表紙・目次・梗概・本文・参考文献・AI注記）.
usage: python build_submission_docx.py draft.md cover.json out.docx
"""
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

MINCHO = "游明朝"
GOTHIC = "游ゴシック"
BODY_PT = 11.0
LINE_PITCH_TWIPS = 350  # 17.5pt -> 40 lines in 247mm


def set_font(run, name, size=None, bold=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(k), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)


def style_fonts(style, name, size, bold=False):
    style.font.name = name
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor(0, 0, 0)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(k), name)
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(k)) is not None:
            del rfonts.attrib[qn(k)]


def add_field(paragraph, instr, placeholder=""):
    r1 = paragraph.add_run()
    fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), "begin"); r1._r.append(fc)
    r2 = paragraph.add_run()
    it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = instr; r2._r.append(it)
    r3 = paragraph.add_run()
    fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), "separate"); r3._r.append(fc)
    r4 = paragraph.add_run(placeholder)
    set_font(r4, MINCHO, BODY_PT)
    r5 = paragraph.add_run()
    fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), "end"); r5._r.append(fc)


def para(doc, text="", *, align=None, size=BODY_PT, font=MINCHO, bold=False,
         first_indent=True, left_indent=0.0, hanging=0.0, before=0, after=0, keep_next=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    p.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    if left_indent:
        pf.left_indent = Pt(left_indent)
    if hanging:
        pf.first_line_indent = Pt(-hanging)
    elif first_indent:
        pf.first_line_indent = Pt(size)
    if keep_next:
        pf.keep_with_next = True
    if text:
        set_font(p.add_run(text), font, size, bold)
    return p


def heading(doc, text, level):
    p = doc.add_heading(level=level)
    p.paragraph_format.space_before = Pt(8 if level == 1 else 4)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.line_spacing = Pt(21)
    set_font(p.add_run(text), GOTHIC, 12.5 if level == 1 else 11.0, True)
    return p


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def add_table(doc, rows):
    ncols = max(len(r) for r in rows)
    t = doc.add_table(rows=len(rows), cols=ncols)
    t.style = doc.styles["Table Grid"]
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [Mm(25.5), Mm(35.5), Mm(36.8), Mm(38)] if ncols == 4 else None
    for ri, row in enumerate(rows):
        trPr = t.rows[ri]._tr.get_or_add_trPr()
        cs = OxmlElement('w:cantSplit'); trPr.append(cs)
        if ri == 0:
            th = OxmlElement('w:tblHeader'); trPr.append(th)
        for ci in range(ncols):
            cell = t.cell(ri, ci)
            if widths:
                cell.width = widths[ci]
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.first_line_indent = Pt(0)
            if ri == 0:
                p.paragraph_format.keep_with_next = True
            p.paragraph_format.line_spacing = Pt(13.5)
            ppr = p._p.get_or_add_pPr()
            snap = OxmlElement("w:snapToGrid"); snap.set(qn("w:val"), "0"); ppr.append(snap)
            txt = row[ci] if ci < len(row) else ""
            set_font(p.add_run(txt), GOTHIC if ri == 0 else MINCHO, 9.5, ri == 0)
            if ri == 0:
                shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "EDEDED")
                cell._tc.get_or_add_tcPr().append(shd)
    return t


def fix_defaults(doc):
    """既定フォント（docDefaults）とテーマのフォントを游明朝・游ゴシックに固定する。"""
    st = doc.styles.element
    rpr = st.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
    for k in list(rf.attrib):
        del rf.attrib[k]
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(k), MINCHO)
    for rel in doc.part.rels.values():
        if rel.reltype.endswith("/theme"):
            part = rel.target_part
            xml = part.blob.decode("utf-8")
            def sub(block, face):
                return re.sub(r'(<a:%s>.*?<a:latin typeface=")[^"]*(".*?<a:ea typeface=")[^"]*(")' % block,
                              lambda m: m.group(1) + face + m.group(2) + face + m.group(3), xml, flags=re.S)
            xml = sub("majorFont", GOTHIC)
            xml = re.sub(r'(<a:minorFont>.*?<a:latin typeface=")[^"]*(".*?<a:ea typeface=")[^"]*(")',
                         lambda m: m.group(1) + MINCHO + m.group(2) + MINCHO + m.group(3), xml, flags=re.S)
            part._blob = xml.encode("utf-8")
    for name in ("Hyperlink", "Title", "Subtitle", "Heading 3", "Caption", "List Bullet"):
        try:
            style_fonts(doc.styles[name], GOTHIC if name in ("Title", "Subtitle", "Heading 3") else MINCHO,
                        doc.styles[name].font.size.pt if doc.styles[name].font.size else BODY_PT,
                        bool(doc.styles[name].font.bold))
        except KeyError:
            pass


def setup(doc):
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin = sec.bottom_margin = Mm(25)
    sec.left_margin = sec.right_margin = Mm(37.1)  # 35字 x 11pt
    sec.footer_distance = Mm(12)
    sectPr = sec._sectPr
    grid = sectPr.find(qn("w:docGrid"))
    if grid is None:
        grid = OxmlElement("w:docGrid"); sectPr.append(grid)
    grid.set(qn("w:type"), "linesAndChars")
    grid.set(qn("w:linePitch"), str(LINE_PITCH_TWIPS))
    grid.set(qn("w:charSpace"), "0")
    # 表紙にはページ番号を出さない
    sec.different_first_page_header_footer = True
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_field(fp, "PAGE", "1")
    normal = doc.styles["Normal"]
    style_fonts(normal, MINCHO, BODY_PT)
    normal.paragraph_format.line_spacing = Pt(17.5)
    normal.paragraph_format.space_after = Pt(0)
    for lvl, size in ((1, 12.5), (2, 11.0)):
        st = doc.styles[f"Heading {lvl}"]
        style_fonts(st, GOTHIC, size, True)
        st.paragraph_format.space_before = Pt(8 if lvl == 1 else 4)
        st.paragraph_format.space_after = Pt(0)
        st.paragraph_format.line_spacing = Pt(21)
    for lvl in (1, 2):
        try:
            st = doc.styles[f"TOC {lvl}"]
        except KeyError:
            st = doc.styles.add_style(f"TOC {lvl}", 1)
        style_fonts(st, MINCHO, BODY_PT)
        st.paragraph_format.left_indent = Pt(0 if lvl == 1 else 22)
        st.paragraph_format.space_after = Pt(0)


def cover(doc, c):
    for _ in range(5):
        para(doc, first_indent=False)
    para(doc, c["contest"], align=WD_ALIGN_PARAGRAPH.CENTER, size=14, font=GOTHIC, bold=True, first_indent=False)
    para(doc, first_indent=False)
    para(doc, "課題：" + c["theme"], align=WD_ALIGN_PARAGRAPH.CENTER, size=13, font=GOTHIC, first_indent=False)
    para(doc, first_indent=False)
    para(doc, "副題", align=WD_ALIGN_PARAGRAPH.CENTER, size=12, font=GOTHIC, first_indent=False)
    for part in c["subtitle"].split("　"):
        para(doc, part, align=WD_ALIGN_PARAGRAPH.CENTER, size=15, font=GOTHIC, bold=True, first_indent=False)
    for _ in range(8):
        para(doc, first_indent=False)
    for label, key in (("学校名", "school"), ("学部・学科・専攻", "faculty"), ("学年", "grade"), ("年齢", "age"), ("氏名", "name")):
        p = para(doc, first_indent=False, left_indent=Pt(11 * 5).pt)
        set_font(p.add_run(f"{label}："), MINCHO, 12)
        set_font(p.add_run(c[key]), MINCHO, 12)


def parse_sections(md):
    """Return dict: abstract(list paras), body(list lines), refs(list), ainote(list)."""
    lines = md.splitlines()
    sec = None
    out = {"abstract": [], "body": [], "refs": [], "ainote": []}
    for ln in lines:
        s = ln.strip()
        m = re.match(r"^# (.+)$", s)
        if m:
            name = m.group(1).strip()
            sec = {"梗概": "abstract", "本文": "body", "参考文献一覧": "refs", "生成AIの利用に関する注記": "ainote"}.get(name)
            continue
        if sec is None or re.match(r"^---+$", s):
            continue
        out[sec].append(ln.rstrip())
    return out


def new_section(doc, fmt):
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.different_first_page_header_footer = False
    sec.footer.is_linked_to_previous = True
    sectPr = sec._sectPr
    pg = sectPr.find(qn("w:pgNumType"))
    if pg is None:
        pg = OxmlElement("w:pgNumType")
        grid = sectPr.find(qn("w:docGrid"))
        if grid is not None:
            grid.addprevious(pg)
        else:
            sectPr.append(pg)
    pg.set(qn("w:fmt"), fmt)
    pg.set(qn("w:start"), "1")
    return sec


def main():
    md_path, cover_path, out_path = map(Path, sys.argv[1:4])
    c = json.loads(cover_path.read_text(encoding="utf-8"))
    md = md_path.read_text(encoding="utf-8-sig")
    secs = parse_sections(md)

    doc = Document()
    setup(doc)
    fix_defaults(doc)

    cover(doc, c)
    new_section(doc, "lowerRoman")

    p = para(doc, "目　次", align=WD_ALIGN_PARAGRAPH.CENTER, size=13, font=GOTHIC, bold=True, first_indent=False, after=8)
    tp = para(doc, first_indent=False)
    add_field(tp, 'TOC \\o "1-2" \\h \\z \\u', "（目次はWordで更新されます）")
    new_section(doc, "decimal")

    heading(doc, "梗概", 1)
    for s in [x.strip() for x in secs["abstract"] if x.strip()]:
        para(doc, s)
    page_break(doc)

    body = secs["body"]
    i = 0
    first_chapter = True
    while i < len(body):
        s = body[i].strip()
        if not s:
            i += 1; continue
        if s.startswith("|") and s.endswith("|"):
            rows = []
            while i < len(body) and body[i].strip().startswith("|"):
                t = body[i].strip()
                if not re.match(r"^\|[\s\-:|]+\|$", t):
                    rows.append([x.strip() for x in t.strip("|").split("|")])
                i += 1
            add_table(doc, rows)
            para(doc, first_indent=False)
            continue
        m = re.match(r"^(#{2,3})\s+(.+)$", s)
        if m:
            lvl = len(m.group(1)) - 1
            if lvl == 1 and not first_chapter:
                pass
            first_chapter = False
            heading(doc, m.group(2).strip(), lvl)
            i += 1; continue
        if re.match(r"^表\d+　", s):
            para(doc, s, align=WD_ALIGN_PARAGRAPH.CENTER, font=GOTHIC, size=10.5, first_indent=False, before=4, keep_next=True)
            i += 1; continue
        if s.startswith("「") and s.endswith("」"):
            para(doc, s, first_indent=False, left_indent=22)
            i += 1; continue
        nxt = next((b.strip() for b in body[i + 1:] if b.strip()), "")
        para(doc, s, keep_next=nxt.startswith("「"))
        i += 1

    page_break(doc)
    heading(doc, "参考文献一覧", 1)
    for s in [x.strip() for x in secs["refs"] if x.strip()]:
        para(doc, s, align=WD_ALIGN_PARAGRAPH.LEFT, first_indent=False, left_indent=22, hanging=22, size=10.5)
    para(doc, first_indent=False)
    heading(doc, "生成AIの利用に関する注記", 1)
    note = c.get("ai_note") or [x.strip() for x in secs["ainote"] if x.strip()]
    if isinstance(note, str):
        note = [x.strip() for x in note.split("\n") if x.strip()]
    for s in note:
        para(doc, s)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    print("saved", out_path)


if __name__ == "__main__":
    main()
