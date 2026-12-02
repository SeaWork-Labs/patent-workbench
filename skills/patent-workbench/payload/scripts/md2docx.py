# -*- coding: utf-8 -*-
"""Minimal Markdown -> DOCX converter with inline **bold** support."""
import re, sys, os
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


def set_font(run, name='宋体', size=None, bold=None, ascii_name='Times New Roman'):
    run.font.name = ascii_name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def add_runs(par, text, base_bold=False, size=10.5, font='宋体'):
    """Split on **bold** (新增/黑体) and ~~strike~~ (删除/删除线) markers."""
    parts = re.split(r'(\*\*[^*]+\*\*|~~[^~]+~~)', text)
    for p in parts:
        if not p:
            continue
        if p.startswith('**') and p.endswith('**') and len(p) > 4:
            r = par.add_run(p[2:-2])
            set_font(r, name='黑体', size=size, bold=True)
        elif p.startswith('~~') and p.endswith('~~') and len(p) > 4:
            r = par.add_run(p[2:-2])
            set_font(r, name=font, size=size, bold=base_bold)
            r.font.strike = True                      # 删除线
            r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)   # 红色，便于一眼辨识
        else:
            r = par.add_run(p)
            set_font(r, name=font, size=size, bold=base_bold)


def conv(md_path, docx_path, title=None):
    lines = open(md_path, encoding='utf-8').read().split('\n')
    doc = Document()
    st = doc.styles['Normal']
    st.font.name = 'Times New Roman'
    st.font.size = Pt(10.5)
    st._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    for s in doc.sections:
        s.top_margin = Cm(2.2); s.bottom_margin = Cm(2.2)
        s.left_margin = Cm(2.5); s.right_margin = Cm(2.5)

    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        is_q = s.startswith('>')
        if is_q:
            s = s.lstrip('>').strip()
        if not s:
            i += 1
            continue
        if s == '---':
            i += 1
            continue
        # table (also inside blockquote)
        if s.startswith('|'):
            j = i + 1
            nxt = lines[j].strip().lstrip('>').strip() if j < len(lines) else ''
            if re.match(r'^\|[\s:\-\|]+\|$', nxt):
                rows = []
                while i < len(lines):
                    cur = lines[i].strip().lstrip('>').strip()
                    if not cur.startswith('|'):
                        break
                    rows.append([c.strip() for c in cur.strip('|').split('|')])
                    i += 1
                rows = [r for r in rows if not re.match(r'^[\s:\-|]+$', '|'.join(r))]
                if rows:
                    ncol = max(len(r) for r in rows)
                    t = doc.add_table(rows=0, cols=ncol)
                    t.style = 'Table Grid'
                    for ri, r in enumerate(rows):
                        cells = t.add_row().cells
                        for ci in range(ncol):
                            txt = r[ci] if ci < len(r) else ''
                            p = cells[ci].paragraphs[0]
                            p.paragraph_format.space_before = Pt(1)
                            p.paragraph_format.space_after = Pt(1)
                            add_runs(p, txt, base_bold=(ri == 0), size=9)
                continue
        # headings
        m = re.match(r'^(#{1,6})\s+(.*)$', s)
        if m:
            lvl = len(m.group(1)); txt = m.group(2)
            if lvl == 1:
                p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(10); p.paragraph_format.space_after = Pt(8)
                add_runs(p, txt, size=16)
            else:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(8); p.paragraph_format.space_after = Pt(4)
                add_runs(p, txt, size=13.5 if lvl == 2 else 12)
            i += 1
            continue
        # inline-code cleanup
        s = s.replace('`', '')
        # blockquote / normal paragraph
        p = doc.add_paragraph()
        if is_q:
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.space_before = Pt(1); p.paragraph_format.space_after = Pt(1)
            add_runs(p, s, size=9.5)
        elif s.startswith('- '):
            p.style = doc.styles['List Bullet']
            p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(0)
            add_runs(p, s[2:], size=10.5)
        else:
            p.paragraph_format.space_before = Pt(1); p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.first_line_indent = Cm(0.74)
            add_runs(p, s, size=10.5)
        i += 1
    doc.save(docx_path)
    print('OK', docx_path)


if __name__ == '__main__':
    # 用法：python md2docx.py <in.md> <out.docx>
    if len(sys.argv) < 3:
        print(__doc__)
        print('用法: python md2docx.py <in.md> <out.docx>')
        sys.exit(2)
    conv(sys.argv[1], sys.argv[2])
