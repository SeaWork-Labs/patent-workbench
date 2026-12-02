# -*- coding: utf-8 -*-
"""tc_build.py —— 专利/技术文稿「痕迹化四件套」生成器（通用内核，配置外置）

用途
    把一份「结构化内容源」一次性渲染为 4 件交付物，保证洁净版与痕迹版文本必然一致：
        {base}_{round}_{ts}.md            洁净 markdown
        {base}_{round}_{ts}_含痕迹.md     含痕迹 markdown
        {base}_{round}_{ts}.docx          洁净 Word
        {base}_{round}_{ts}_痕迹版.docx   痕迹 Word（w:ins / w:del，可按作者区分）

用法
    <venv>/python.exe tc_build.py --case tc_case.py [--outdir .] [--no-docx] [--force]

案件文件（tc_case.py，与本脚本同目录或经 sys.path 可导入）必须提供：
    CASE    : dict  案件配置，见 scripts/tc_case_template.py
    CONTENT : str   结构化内容源

内容源语法（两套标记，互不干扰）
    行首来源标记  [+v] / [+a] / [+c] / [+4] …   自定义作者代号，由 CASE["authors"] 映射为中文作者名
                 无标记 = 基线保留（不产生 w:ins）
    行内标记      {k|保留}   {d|删除}（仅痕迹版渲染为 w:del）   {i|插入}（以所属行作者渲染为 w:ins）
    表格          [作者]/不标 = 逐行作者；行首标记决定整行作者，缺省继承上一行
                  ★ 行首标记必须写在行首（`[+4]| a | b |`），绝不写进单元格（`| [+4]a |`）
    公式          `> ` 前缀（居中、斜体）
    图            `[IMG:相对路径|图注]`
    mermaid       `[MERMAID]` … `[/MERMAID]`

固化纪律（由脚本强制）
    · 产物文件名带 14 位时间戳；目标已存在时默认拒绝写入（--force 覆盖）
    · `w:del` 的 rPr 必须晚于 `w:sz`（实现上先设字号再 append w:del）
    · `pPr` 内不新建第二个 `w:rPr`（复用已有的，track-change 组置于最前）
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
import time

INLINE_MARK = ("k", "d", "i")

CASE_DEFAULTS = {
    "base": "案件名",
    "round": "",
    "ts": None,
    "date": None,
    "authors": {},
    "markers": (),
    "font_ascii": "Times New Roman",
    "font_eastasia": "宋体",
    "size_body": 10.5,
    "size_h": {"1": 16, "2": 13, "3": 11.5},
    "size_table": 9,
    "size_caption": 9.5,
    "img_max_h_in": 5.6,
    "img_max_w_in": 5.7,
}

CTX = {}


def load_case(path):
    """按路径加载案件模块，返回 (CASE, CONTENT)。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise SystemExit(f"[tc_build] 案件文件不存在：{path}")
    spec = importlib.util.spec_from_file_location("tc_case_mod", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(path))
    spec.loader.exec_module(mod)
    case = dict(CASE_DEFAULTS)
    case.update(getattr(mod, "CASE", {}) or {})
    content = getattr(mod, "CONTENT", None)
    if content is None:
        raise SystemExit("[tc_build] 案件文件缺少 CONTENT")
    return case, content


def _ts():
    return time.strftime("%Y%m%d%H%M%S", time.localtime())


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


_san = re.compile(r'[\\/:*?"<>|]')


def stage_name(case):
    base = _san.sub("", str(case["base"]).replace("[待填写]", "")).strip() or "案件名"
    if len(base) > 60:
        base = base[:60]
    rnd = str(case.get("round") or "").strip()
    return f"{base}_{rnd}" if rnd else base


def targets(case, outdir):
    stem = f"{stage_name(case)}_{case['ts']}"
    j = lambda s: os.path.join(outdir, s)
    return {
        "md": j(stem + ".md"),
        "md_t": j(stem + "_含痕迹.md"),
        "docx": j(stem + ".docx"),
        "docx_t": j(stem + "_痕迹版.docx"),
    }


# ---------------------------------------------------------------- 解析

_rid = [4000]


def nid():
    _rid[0] += 1
    return str(_rid[0])


def parse_runs(text, default="k"):
    """括号感知扫描：支持标记内容中再出现花括号（如 min{...}、Σ 下标）。"""
    out = []
    i = 0
    n = len(text)
    last = 0
    while i < n - 2:
        if text[i] == "{" and text[i + 1] in INLINE_MARK and text[i + 2] == "|":
            m = text[i + 1]
            if i > last:
                out.append((default, text[last:i]))
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            content = text[i + 3:j - 1] if depth == 0 else text[i + 3:]
            out.append((m, content))
            last = j if depth == 0 else n
            i = j
        else:
            i += 1
    if last < n:
        out.append((default, text[last:]))
    return out


def kind_of(runs):
    ms = set(m for m, _ in runs if _)
    if ms == {"i"}:
        return "ins"
    if ms == {"d"}:
        return "del"
    if ms == {"k"}:
        return "keep"
    return "mixed"


def split_cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells = []
    buf = ""
    depth = 0
    for ch in s:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "|" and depth == 0:
            cells.append(buf)
            buf = ""
        else:
            buf += ch
    cells.append(buf)
    return [c.strip() for c in cells]


def strip_mark(s, markers):
    for mk in markers:
        if s.startswith(mk):
            return mk[2], s[len(mk):].strip()
    return None, s


def parse_blocks(content, markers):
    lines = content.split("\n")
    blocks = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        author, s = strip_mark(s, markers)
        dflt = "i" if author else "k"
        if s == "[MERMAID]":
            code = []
            i += 1
            while i < len(lines) and lines[i].strip() != "[/MERMAID]":
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append({"kind": "mermaid", "code": "\n".join(code), "author": author})
            continue
        if s.startswith("[IMG:"):
            body = s[len("[IMG:"):].rstrip("]")
            path, cap = (body.split("|", 1) + [""])[:2]
            blocks.append({"kind": "img", "path": path.strip(),
                           "runs": parse_runs(cap.strip(), dflt), "author": author})
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            authors = []
            fa = author
            while i < len(lines):
                ls = lines[i].strip()
                mk, ls = strip_mark(ls, markers)
                if not ls.startswith("|"):
                    break
                a = mk or fa
                if mk and not fa:
                    fa = mk
                rows.append([parse_runs(c, "i" if a else "k") for c in split_cells(ls)])
                authors.append(a)
                i += 1
            blocks.append({"kind": "table", "rows": rows, "authors": authors, "author": fa})
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            blocks.append({"kind": "h", "level": len(m.group(1)),
                           "runs": parse_runs(m.group(2), dflt), "author": author})
            i += 1
            continue
        if s.startswith("- "):
            blocks.append({"kind": "li", "runs": parse_runs(s[2:], dflt), "author": author})
            i += 1
            continue
        if s.startswith("> "):
            blocks.append({"kind": "formula", "runs": parse_runs(s[2:], dflt), "author": author})
            i += 1
            continue
        blocks.append({"kind": "p", "runs": parse_runs(s, dflt), "author": author})
        i += 1
    return blocks


def runs_text(runs, tracked):
    return "".join(t for m, t in runs if not (m == "d" and not tracked))


def build_markdown(blocks, tracked=False):
    L = []
    for b in blocks:
        k = b["kind"]
        if k == "h":
            txt = runs_text(b["runs"], tracked)
            if txt.strip():
                if L and L[-1] != "":
                    L.append("")
                L.append("#" * b["level"] + " " + txt)
        elif k in ("p", "li"):
            txt = runs_text(b["runs"], tracked)
            if txt.strip():
                L.append(("- " if k == "li" else "") + txt)
        elif k == "formula":
            txt = runs_text(b["runs"], tracked)
            if txt.strip():
                L.append("> " + txt)
        elif k == "table":
            rows = [[runs_text(c, tracked) for c in r] for r in b["rows"]]
            if rows:
                L.append("| " + " | ".join(rows[0]) + " |")
                L.append("|" + "|".join(["---"] * len(rows[0])) + "|")
                for r in rows[1:]:
                    L.append("| " + " | ".join(r) + " |")
            L.append("")
        elif k == "img":
            L.append(f"![{runs_text(b['runs'], tracked)}]({b['path']})")
            L.append("")
        elif k == "mermaid":
            L.append("```mermaid")
            L.append(b["code"])
            L.append("```")
            L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- OOXML

def set_cjk(run, size=None, bold=None):
    from docx.shared import Pt
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    rPr = run._element.get_or_add_rPr()
    rf = rPr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts')
        rPr.insert(0, rf)
    rf.set(qn('w:ascii'), CTX["font_ascii"])
    rf.set(qn('w:hAnsi'), CTX["font_ascii"])
    rf.set(qn('w:eastAsia'), CTX["font_eastasia"])
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def wrap_run(run_el, tag, author):
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    p = run_el.getparent()
    idx = list(p).index(run_el)
    w = OxmlElement(tag)
    w.set(qn('w:id'), nid())
    w.set(qn('w:author'), author)
    w.set(qn('w:date'), CTX["date"])
    p.insert(idx, w)
    w.append(run_el)
    return w


def del_run(p, text, author, size=None):
    """w:del 包裹的 run：w:t → w:delText；rPr 内 w:del 必须晚于 w:sz。"""
    from docx.shared import Pt
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    run = p.add_run(text)
    if size:
        run.font.size = Pt(size)
    r = run._element
    for t in r.findall(qn('w:t')):
        dt = OxmlElement('w:delText')
        dt.set(qn('xml:space'), 'preserve')
        dt.text = t.text
        r.replace(t, dt)
    rPr = r.find(qn('w:rPr'))
    if rPr is None:
        rPr = OxmlElement('w:rPr')
        r.insert(0, rPr)
    d = OxmlElement('w:del')
    d.set(qn('w:id'), nid())
    d.set(qn('w:author'), author)
    d.set(qn('w:date'), CTX["date"])
    rPr.append(d)
    wrap_run(r, 'w:del', author)


def mark_para(p, kind, author):
    """段落级修订标记。pPr 内复用已有 rPr，绝不新建第二个（schema 违规）。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    pPr = p._p.get_or_add_pPr()
    rPr = pPr.find(qn('w:rPr'))
    if rPr is None:
        rPr = OxmlElement('w:rPr')
        pPr.append(rPr)
    el = OxmlElement('w:' + kind)
    el.set(qn('w:id'), nid())
    el.set(qn('w:author'), author)
    el.set(qn('w:date'), CTX["date"])
    rPr.append(el)


def add_runs(p, runs, tracked, author, size=None, bold=None):
    au = CTX["authors"].get(author) or CTX["authors"].get(CTX["default_author"]) or "AI补充"
    for m, t in runs:
        if m == "d":
            if tracked:
                del_run(p, t, au, size)
            continue
        run = p.add_run(t)
        set_cjk(run, size, bold)
        if m == "i" and tracked:
            wrap_run(run._element, 'w:ins', au)
    if tracked:
        k = kind_of(runs)
        if k == "ins":
            mark_para(p, 'ins', au)
        elif k == "del":
            mark_para(p, 'del', au)


def build_docx(path, blocks, tracked):
    from docx import Document
    from docx.shared import Pt, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    doc = Document()
    st = doc.styles['Normal']
    st.font.name = CTX["font_ascii"]
    st.font.size = Pt(CTX["size_body"])
    st._element.rPr.rFonts.set(qn('w:eastAsia'), CTX["font_eastasia"])
    for b in blocks:
        k = b["kind"]
        au = b.get("author") or CTX["default_author"]
        if k == "h":
            lv = min(b["level"], 3)
            style = 'Title' if b["level"] == 1 else f'Heading {lv}'
            p = doc.add_paragraph(style=style)
            for r in list(p.runs):
                r._element.getparent().remove(r._element)
            add_runs(p, b["runs"], tracked, au, size=CTX["size_h"].get(str(b["level"]), 11.5), bold=True)
        elif k == "p":
            if not tracked and kind_of(b["runs"]) == "del":
                continue
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            add_runs(p, b["runs"], tracked, au)
        elif k == "li":
            if not tracked and kind_of(b["runs"]) == "del":
                continue
            p = doc.add_paragraph(style='List Bullet')
            add_runs(p, b["runs"], tracked, au)
        elif k == "formula":
            if not tracked and kind_of(b["runs"]) == "del":
                continue
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            au_cn = CTX["authors"].get(au) or CTX["authors"].get(CTX["default_author"]) or "AI补充"
            for m, t in b["runs"]:
                if m == "d":
                    if tracked:
                        del_run(p, t, au_cn, CTX["size_body"])
                    continue
                run = p.add_run(t)
                set_cjk(run, CTX["size_body"])
                run.font.italic = True
                if m == "i" and tracked:
                    wrap_run(run._element, 'w:ins', au_cn)
        elif k == "table":
            rows = b["rows"]
            aus = b["authors"]
            nr = len(rows)
            nc = max(len(r) for r in rows)
            tbl = doc.add_table(rows=nr, cols=nc)
            tbl.style = 'Table Grid'
            for ri, row in enumerate(rows):
                rau = aus[ri] or b["author"] or CTX["default_author"]
                for ci in range(nc):
                    cell = tbl.cell(ri, ci)
                    cell.text = ""
                    p = cell.paragraphs[0]
                    if ci < len(row):
                        add_runs(p, row[ci], tracked, rau, size=CTX["size_table"], bold=(ri == 0))
            doc.add_paragraph()
        elif k == "img":
            try:
                pic = doc.add_picture(b["path"])
                if pic.height > Inches(CTX["img_max_h_in"]):
                    r = Inches(CTX["img_max_h_in"]) / pic.height
                    pic.height = int(pic.height * r)
                    pic.width = int(pic.width * r)
                if pic.width > Inches(CTX["img_max_w_in"]):
                    r = Inches(CTX["img_max_w_in"]) / pic.width
                    pic.height = int(pic.height * r)
                    pic.width = int(pic.width * r)
            except Exception:
                doc.add_paragraph(f"[图片缺失: {b['path']}]")
            cp = doc.add_paragraph()
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(cp, b["runs"], tracked, au, size=CTX["size_caption"])
            doc.add_paragraph()
        elif k == "mermaid":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
            run = p.add_run(b["code"])
            run.font.name = 'Consolas'
            run.font.size = Pt(7.5)
            if tracked and b.get("author"):
                au_cn = CTX["authors"].get(au) or CTX["authors"].get(CTX["default_author"]) or "AI补充"
                wrap_run(run._element, 'w:ins', au_cn)
                mark_para(p, 'ins', au_cn)
    doc.save(path)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="专利/技术文稿痕迹化四件套生成器")
    ap.add_argument("--case", required=True, help="案件文件路径（提供 CASE 与 CONTENT）")
    ap.add_argument("--outdir", default=".", help="产物输出目录（默认当前目录）")
    ap.add_argument("--no-docx", action="store_true", help="只出 markdown，跳过 Word")
    ap.add_argument("--force", action="store_true", help="允许覆盖同名产物（默认禁止）")
    a = ap.parse_args(argv)

    case, content = load_case(a.case)
    case["ts"] = case["ts"] or _ts()
    case["date"] = case["date"] or _utc()
    case.setdefault("default_author", "a")
    if not case["authors"]:
        raise SystemExit("[tc_build] CASE['authors'] 为空：须提供作者代号 → 中文作者名映射")
    if not case.get("markers"):
        case["markers"] = tuple(f"[+{k}]" for k in case["authors"])
    CTX.update(case)

    T = targets(case, a.outdir)
    if not a.force:
        clash = [p for p in T.values() if os.path.exists(p)]
        if clash:
            raise SystemExit("[tc_build] 目标已存在（禁止覆盖）：\n  " + "\n  ".join(clash) +
                             "\n  若确需覆盖请加 --force")

    blocks = parse_blocks(content, tuple(case["markers"]))
    with open(T["md"], "w", encoding="utf-8") as f:
        f.write(build_markdown(blocks, False))
    with open(T["md_t"], "w", encoding="utf-8") as f:
        f.write(build_markdown(blocks, True))
    outs = [T["md"], T["md_t"]]
    if not a.no_docx:
        build_docx(T["docx"], blocks, False)
        build_docx(T["docx_t"], blocks, True)
        outs += [T["docx"], T["docx_t"]]

    print("== tc_build 产出 ==")
    for p in outs:
        print(f"  {os.path.getsize(p):>9} B  {os.path.basename(p)}")
    print(f"  时间戳 ts={case['ts']}  date={case['date']}  blocks={len(blocks)}")
    print("  下一步：python tc_verify.py --case %s --dir %s" % (os.path.abspath(a.case), os.path.abspath(a.outdir)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
