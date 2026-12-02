#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_disclosure_docx.py - 将技术交底书 markdown 转换为 docx

零第三方依赖：直接生成 Word 2003 XML（WordProcessingML 单文档格式，.doc 扩展名）
Word/WPS 均可直接打开，无需安装任何 Python 包。适合开放平台分发环境。

用法:
    python build_disclosure_docx.py <input.md> [output.docx]
        缺省输出: 同目录下 <输入名>.docx

支持的 markdown 子集:
    # ~ ###### 标题(映射 Word 样式) / 普通段落 / - 与 1. 列表 /
    **加粗** / *斜体* / 表格 / ![图](路径) / <!--注释(忽略)-->
"""
import sys
import re
import os
import html
from xml.sax.saxutils import escape


def read_text(path):
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"无法解码文件: {path}")


# ---------- 行内解析: 加粗/斜体/图片 ----------

IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITAL_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def inline_runs(text, runs):
    """把一行 markdown 解析成 (text, bold, italic) run 列表; 图片记入 img_paths"""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # 图片: 输出 [图片: 说明] 占位段并记录路径
    def img_sub(m):
        runs.append(("img", m.group(2)))
        return ""
    text = IMG_RE.sub(img_sub, text)
    pos, out = 0, []
    # 用双遍扫描拆 **bold** 与 *italic*
    tokens = []
    def emit(seg, b=False, i=False):
        if seg:
            tokens.append((seg, b, i))
    for m in BOLD_RE.finditer(text):
        emit(text[pos:m.start()]); emit(m.group(1), b=True); pos = m.end()
    emit(text[pos:])
    flat = []
    for seg, b, i in tokens:
        if i or ("*" in seg):
            p = 0
            for m in ITAL_RE.finditer(seg):
                if m.start() > p:
                    flat.append((seg[p:m.start()], b, False))
                flat.append((m.group(1), b, True)); p = m.end()
            if p < len(seg):
                flat.append((seg[p:], b, False))
        else:
            flat.append((seg, b, i))
    out.extend(flat)
    return out


def run_xml(runs, size=21):
    parts = []
    for item in runs:
        if item[0] == "img":
            continue
        seg, b, i = item
        rpr = f"<w:rPr><w:sz w:val='{size}'/><w:szCs w:val='{size}'/>"
        if b:
            rpr += "<w:b/>"
        if i:
            rpr += "<w:i/>"
        rpr += "</w:rPr>"
        parts.append(f"<w:r>{rpr}<w:t xml:space='preserve'>{escape(seg)}</w:t></w:r>")
    return "".join(parts)


# ---------- 块级解析 ----------

def para(runs, style=None, size=21, spacing_after=120):
    ppr = ""
    if style:
        ppr = (f"<w:pPr><w:pStyle w:val='{style}'/>"
               f"<w:spacing w:after='{spacing_after}'/></w:pPr>")
    else:
        ppr = f"<w:pPr><w:spacing w:after='{spacing_after}'/></w:pPr>"
    return f"<w:p>{ppr}{run_xml(runs, size)}</w:p>"


HEADING_SIZES = {1: 32, 2: 26, 3: 23, 4: 22, 5: 21, 6: 21}


def md_to_wordml(md_text):
    body = []
    img_paths = []
    lines = md_text.split("\n")
    i, n = 0, len(lines)

    def flush_table(rows):
        if not rows:
            return
        ncol = max(len(r) for r in rows)
        tbl = ["<w:tbl><w:tblPr><w:tblBorders>"
               + "".join(f"<w:{e} w:val='single' w:sz='4' w:color='999999'/>"
                         for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
               + "</w:tblBorders></w:tblPr>"]
        for ri, row in enumerate(rows):
            tbl.append("<w:tr>")
            for ci in range(ncol):
                cell_runs = inline_runs(row[ci], img_paths) if ci < len(row) else []
                shade = ("<w:shd w:val='clear' w:fill='EFEFEF'/>" if ri == 0 else "")
                tbl.append(
                    f"<w:tc><w:tcPr>{shade}<w:tcW w:w='0' w:type='auto'/></w:tcPr>"
                    + para(cell_runs, spacing_after=40).replace("<w:p>", "<w:p>", 1)
                    + "</w:tc>")
            tbl.append("</w:tr>")
        tbl.append("</w:tbl>")
        body.append("".join(tbl))
        body.append("<w:p/>")

    while i < n:
        line = lines[i].rstrip()
        # 跳过 HTML 注释块
        if line.strip().startswith("<!--"):
            if "-->" not in line:
                while i < n and "-->" not in lines[i]:
                    i += 1
            i += 1
            continue
        if not line.strip():
            i += 1
            continue
        # 表格
        if line.strip().startswith("|"):
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            flush_table(rows)
            continue
        # 标题
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            lvl = len(m.group(1))
            runs = inline_runs(m.group(2), img_paths)
            body.append(para(runs, size=HEADING_SIZES[lvl], spacing_after=160))
            i += 1
            continue
        # 无序列表
        m = re.match(r"^\s*[-*+]\s+(.*)", line)
        if m:
            runs = inline_runs("• " + m.group(1), img_paths)
            body.append(f"<w:p><w:pPr><w:ind w:left='480'/><w:spacing w:after='80'/></w:pPr>"
                        + run_xml(runs) + "</w:p>")
            i += 1
            continue
        # 有序列表
        m = re.match(r"^\s*(\d+)[.、)]\s+(.*)", line)
        if m:
            runs = inline_runs(m.group(1) + ". " + m.group(2), img_paths)
            body.append(f"<w:p><w:pPr><w:ind w:left='480'/><w:spacing w:after='80'/></w:pPr>"
                        + run_xml(runs) + "</w:p>")
            i += 1
            continue
        # 普通段落
        runs = inline_runs(line, img_paths)
        body.append(para(runs))
        i += 1

    # 图片占位提示
    for p in img_paths:
        body.append(para([("[附图待插入: " + p + "]", True, False)], size=18))
    return "".join(body), img_paths


WORDML_TEMPLATE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<?mso-application progid="Word.Document"?>
<w:wordDocument xmlns:w="http://schemas.microsoft.com/office/word/2003/wordml">
<w:body>
{body}
<w:sectPr><w:pgSz w:w='11906' w:h='16838'/><w:pgMar w:top='1440' w:right='1440' w:bottom='1440' w:left='1440'/></w:sectPr>
</w:body>
</w:wordDocument>
"""


def build(md_path, out_path):
    md = read_text(md_path)
    body, imgs = md_to_wordml(md)
    xml = WORDML_TEMPLATE.format(body=body)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"OK: {out_path}")
    if imgs:
        print(f"注意: 检测到 {len(imgs)} 张图片引用，已在文末生成占位说明，请在 Word 中手动插入:")
        for p in imgs:
            print(f"  - {p}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + ".docx"
    if not os.path.isfile(src):
        raise SystemExit(f"输入文件不存在: {src}")
    build(src, dst)
