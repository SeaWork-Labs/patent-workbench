# -*- coding: utf-8 -*-
"""tc_verify.py —— 痕迹化交付物的机器核验器（通用内核，清单外置）

用途
    对 tc_build.py 产出的「洁净版 / 痕迹版」成对做交付前核验，输出 PASS / FAIL / WARN，
    任一 FAIL 时以非零退出码结束（可接 CI 或串联在交付脚本末尾）。

用法
    <venv>/python.exe tc_verify.py --case tc_case.py [--dir .] [--json report.json]

案件文件可选提供（缺省则跳过对应检查）：
    KEY       : list[str]  关键内容落地清单（逐条 in 检查，须全部命中）
    NEG       : list[str]  应删除项（只允许出现在否定/删除语境）
    NEG_CTX   : list[str]  否定语境词（默认 {"不含","删除","取消","未经验证","不再","排除"}）
    SECTIONS  : tuple(str, str)  正文域起止标题（如 ("说明书","权利要求书")），用于段号/权项检查
    RESIDUAL  : list[str]  应已统一替换的历史术语（正文域内须 0 命中）

核验项（★ 为最强判据）
    1  四件产物存在性 + docx zip 完整性（testzip）
    2  痕迹计数 w:ins / w:del / w:delText
    3  分作者计数
    4  洁净版残留 w:ins / w:del 必须为 0
    5  rPr 顺序异常（w:del 出现在 w:sz 之前）必须为 0
    6★ 痕迹版去删除文本后的字符数 == 洁净版字符数（逐字一致性）
    7  关键内容落地清单（KEY）逐条命中
    8  应删除项仅出现在否定/删除语境（逐行语境判定）
    9  文档结构统计（段落 / 表格 / 内联图片）
    10 段号 [NNNN] 连续无缺号（正文域）
    11 权利要求编号连续 + 从属引用一律向前（正文域）
    12 历史术语残留 0 命中（正文域）
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import zipfile

NEG_CTX_DEFAULT = {"不含", "删除", "取消", "未经验证", "不再", "排除", "不作", "去除"}

RESULTS = []


def record(level, name, detail=""):
    RESULTS.append({"level": level, "name": name, "detail": detail})
    icon = {"PASS": "OK  ", "FAIL": "FAIL", "WARN": "WARN", "INFO": "    "}[level]
    print(f"  {icon} {name}" + (f" —— {detail}" if detail else ""))


def load_case(path):
    path = os.path.abspath(path)
    spec = importlib.util.spec_from_file_location("tc_case_mod", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(path))
    spec.loader.exec_module(mod)
    return {k: getattr(mod, k, None) for k in
            ("CASE", "KEY", "NEG", "NEG_CTX", "SECTIONS", "RESIDUAL")}


def _san(s):
    return re.sub(r'[\\/:*?"<>|]', "", str(s or "")).strip()


def targets(case, d, ts_override=None):
    """定位一对产物。ts 未显式给出时，从目录里发现最新一组（避免与 tc_build 各取当前时间而错位）。"""
    base = _san(case.get("base")) or "案件名"
    rnd = str(case.get("round") or "").strip()
    prefix = f"{base}_{rnd}_" if rnd else f"{base}_"
    ts = str(ts_override or case.get("ts") or "").strip()
    if not ts:
        found = set()
        if os.path.isdir(d):
            for fn in os.listdir(d):
                if fn.startswith(prefix):
                    m = re.search(r"(\d{14})", fn)
                    if m:
                        found.add(m.group(1))
        if not found:
            return {k: os.path.join(d, prefix + "「未找到产物」") for k in ("md", "md_t", "docx", "docx_t")}
        ts = max(found)
        print(f"  [ts 自动发现] {ts}（可用 --ts 显式指定）")
    stem = f"{base}_{rnd}_{ts}" if rnd else f"{base}_{ts}"
    return {
        "md": os.path.join(d, stem + ".md"),
        "md_t": os.path.join(d, stem + "_含痕迹.md"),
        "docx": os.path.join(d, stem + ".docx"),
        "docx_t": os.path.join(d, stem + "_痕迹版.docx"),
    }


def xml_of(p):
    with zipfile.ZipFile(p) as z:
        return z.read("word/document.xml").decode("utf-8")


def para_texts(p):
    """按 w:p 逐段归并文本（含表格单元格），返回 [段落文本]。"""
    from docx import Document
    from docx.oxml.ns import qn
    d = Document(p)
    out = []
    for para in d.element.body.iter(qn('w:p')):
        out.append("".join((ch.text or "") for ch in para.iter()
                           if ch.tag in (qn('w:t'), qn('w:delText'))))
    return out


def flat_text(p):
    from docx import Document
    from docx.oxml.ns import qn
    return "".join((ch.text or "") for ch in Document(p).element.body.iter()
                   if ch.tag in (qn('w:t'), qn('w:delText')))


def main(argv=None):
    ap = argparse.ArgumentParser(description="痕迹化交付物机器核验器")
    ap.add_argument("--case", required=True)
    ap.add_argument("--dir", default=".")
    ap.add_argument("--ts", default=None, help="显式指定 14 位时间戳；缺省自动发现目录中最新一组")
    ap.add_argument("--json", default=None, help="把核验结果另存为 JSON")
    a = ap.parse_args(argv)

    M = load_case(a.case)
    case = M["CASE"] or {}
    T = targets(case, a.dir, a.ts)

    print("== 1) 产物存在性与完整性 ==")
    missing = [k for k, p in T.items() if not os.path.exists(p)]
    if missing:
        record("FAIL", "产物缺失", ", ".join(missing))
        return _finish(a.json)
    for k, p in T.items():
        record("INFO", f"{k:6s} {os.path.getsize(p):>9} B", os.path.basename(p))
    for k in ("docx", "docx_t"):
        try:
            bad = zipfile.ZipFile(T[k]).testzip()
            record("PASS" if bad is None else "FAIL", f"zip 完整性 {k}", str(bad))
        except Exception as e:
            record("FAIL", f"zip 完整性 {k}", repr(e))

    cc = xml_of(T["docx"])
    tc = xml_of(T["docx_t"])

    print("== 2) 痕迹计数 ==")
    n_ins = len(re.findall(r"<w:ins ", tc))
    n_del = len(re.findall(r"<w:del ", tc))
    n_dt = len(re.findall(r"<w:delText", tc))
    record("INFO", f"w:ins={n_ins}  w:del={n_del}  w:delText={n_dt}")
    if n_ins == 0 and n_del == 0:
        record("WARN", "痕迹版无任何修订标记", "确认本轮是否确实无改动")

    print("== 3) 分作者计数 ==")
    for key, cn in (case.get("authors") or {}).items():
        record("INFO", f"[+{key}] {cn}", f"{tc.count(cn)} 处")

    print("== 4) 洁净版残留修订标记（须为 0）==")
    c_ins = len(re.findall(r"<w:ins ", cc))
    c_del = len(re.findall(r"<w:del ", cc))
    record("PASS" if (c_ins == 0 and c_del == 0) else "FAIL",
           "洁净版 w:ins/w:del", f"{c_ins}/{c_del}")

    print("== 5) rPr 顺序（w:del 不得早于 w:sz）==")
    bad = re.findall(r"<w:rPr>(?:(?!</w:rPr>).)*?<w:del (?:(?!</w:rPr>).)*?<w:sz ", tc, re.S)
    record("PASS" if not bad else "FAIL", "rPr 顺序异常", f"{len(bad)} 处")
    dbl = re.findall(r"<w:pPr>(?:(?!</w:pPr>).)*?<w:rPr>(?:(?!</w:rPr>).)*?<w:rPr>", tc, re.S)
    record("PASS" if not dbl else "FAIL", "pPr 内双 rPr", f"{len(dbl)} 处")

    print("== 6) ★ 字符守恒（去删除文本 == 洁净版）==")
    tc_flat, cc_flat = flat_text(T["docx_t"]), flat_text(T["docx"])
    from docx import Document
    from docx.oxml.ns import qn
    td = "".join((ch.text or "") for ch in Document(T["docx_t"]).element.body.iter()
                 if ch.tag == qn('w:delText'))
    ok = (len(tc_flat) - len(td)) == len(cc_flat)
    record("PASS" if ok else "FAIL", "字符守恒",
           f"痕迹{len(tc_flat)} − 删除{len(td)} = {len(tc_flat) - len(td)} vs 洁净{len(cc_flat)}")

    cc_lines = para_texts(T["docx"])
    cc_text = "\n".join(cc_lines)

    if M.get("KEY"):
        print("== 7) 关键内容落地 ==")
        miss = [k for k in M["KEY"] if k not in cc_text]
        record("PASS" if not miss else "FAIL", f"KEY 命中 {len(M['KEY']) - len(miss)}/{len(M['KEY'])}",
               "未命中: " + ", ".join(miss) if miss else "")

    if M.get("NEG"):
        print("== 8) 应删除项的语境 ==")
        ctx = set(M.get("NEG_CTX") or NEG_CTX_DEFAULT)
        bad_neg = []
        for k in M["NEG"]:
            hits = [ln for ln in cc_lines if k in ln]
            viol = [ln for ln in hits if not any(c in ln for c in ctx)]
            if viol:
                bad_neg.append(f"{k}(非否定语境 {len(viol)} 处)")
            else:
                record("PASS", f"应删项 {k}", f"{len(hits)} 处，均属否定/删除语境")
        if bad_neg:
            record("FAIL", "应删项出现在非否定语境", "; ".join(bad_neg))

    print("== 9) 文档结构 ==")
    from docx import Document
    d = Document(T["docx_t"])
    record("INFO", f"段落={len(d.paragraphs)} 表格={len(d.tables)} 内联图片={len(d.inline_shapes)}")

    body_lines, body_text = cc_lines, cc_text
    if M.get("SECTIONS"):
        s, e = M["SECTIONS"]
        i0 = next((i for i, x in enumerate(cc_lines) if x.strip() == s), None)
        i1 = next((i for i, x in enumerate(cc_lines) if x.strip().startswith(e)), None)
        if i0 is None or i1 is None or i1 <= i0:
            record("FAIL", "正文域定位失败", f"未找到 '{s}' → '{e}'")
        else:
            body_lines = cc_lines[i0:i1]
            body_text = "\n".join(body_lines)
            record("PASS", "正文域定位", f"段 {i0}–{i1}（{i1 - i0} 段）")

    if M.get("SECTIONS"):
        print("== 10) 段号 [NNNN] 连续性（正文域）==")
        nums = sorted({int(x) for x in re.findall(r"\[(\d{4})\]", body_text)})
        if not nums:
            record("WARN", "正文域内未出现 [NNNN] 段号", "若为交底书可忽略")
        else:
            gaps = [n for n in range(nums[0], nums[-1] + 1) if n not in nums]
            record("PASS" if not gaps else "FAIL", f"段号 {nums[0]:04d}–{nums[-1]:04d}",
                   "缺号: " + ", ".join(f"[{g:04d}]" for g in gaps) if gaps else "连续无缺号")

        print("== 11) 权利要求编号与引用方向（正文域）==")
        claims = re.findall(r"\*\*(\d+)\.\*\*", body_text) or re.findall(r"^(\d+)\.\s", body_text, re.M)
        if not claims:
            record("WARN", "正文域内未识别到权项编号", "如该次实践已撤下权项可忽略")
        else:
            cs = [int(x) for x in claims]
            seq_bad = [b for i, b in enumerate(cs) if i and b != cs[i - 1] + 1]
            record("PASS" if not seq_bad else "FAIL", f"权项编号 {cs[0]}–{cs[-1]}",
                   f"跳号: {seq_bad}" if seq_bad else "连续")
            back = []
            for m in re.finditer(r"根据权利要求\s*(\d+)\s*所述", body_text):
                n = int(m.group(1))
                head = body_text[:m.start()]
                cur = [int(x) for x in re.findall(r"\*\*(\d+)\.\*\*", head)]
                if cur and n >= cur[-1]:
                    back.append((cur[-1], n))
            record("PASS" if not back else "FAIL", "从属权引用方向",
                   f"向后引用: {back}" if back else "全部向前")

    if M.get("RESIDUAL"):
        print("== 12) 历史术语残留（正文域，须 0）==")
        left = {k: body_text.count(k) for k in M["RESIDUAL"] if k in body_text}
        record("PASS" if not left else "FAIL", "残留术语", str(left) if left else "0 命中")

    return _finish(a.json)


def _finish(json_path=None):
    nf = sum(1 for r in RESULTS if r["level"] == "FAIL")
    nw = sum(1 for r in RESULTS if r["level"] == "WARN")
    print("\n== 核验结论 ==")
    print(f"  FAIL={nf}  WARN={nw}  PASS={sum(1 for r in RESULTS if r['level'] == 'PASS')}")
    print("  已通过" if nf == 0 else "  未通过：请先修复 FAIL 项再交付")
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump({"fail": nf, "warn": nw, "results": RESULTS}, f, ensure_ascii=False, indent=2)
        print(f"  报告已写入 {json_path}")
    return 1 if nf else 0


if __name__ == "__main__":
    raise SystemExit(main())
