#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
权利要求树结构校验
==================

输入：权利要求 JSON（结构见 assets/claims_template.json）

    {
      "title": "一种基于亮度反馈的车牌识别补光控制装置",
      "claims": [
        {"no": 1, "type": "independent", "category": "product",
         "dependent_on": [], "text": "一种...，其特征在于...",
         "features": ["图像采集单元", "自适应曝光反馈单元"]},
        {"no": 2, "type": "dependent", "category": "",
         "dependent_on": [1], "text": "如权利要求1所述的...",
         "features": ["PID 控制器"]}
      ],
      "glossary": {"自适应曝光反馈单元": ["自适应曝光反馈单元", "反馈单元", "曝光控制器"]}
    }

输出：Markdown 检查报告（stdout 或 --out 文件）

检查项：
  E01 错误 编号必须从 1 开始且连续递增
  E02 错误 独立权利要求 dependent_on 必须为空
  E03 错误 从属权利要求 dependent_on 必须非空
  E04 错误 只能引用在前权利要求
  E05 错误 引用编号必须真实存在
  E06 错误 循环引用
  E07 错误 至少有一项独立权利要求
  E08 错误 权利要求正文为空
  W01 警告 多项从属权利要求被另一项多项从属引用（违反细则第 25 条）
  W02 警告 从属层级深度 > 4，退守纵深过大、可读性下降
  W03 警告 独立权利要求数量 > 4，需重点核查单一性（法第 31 条）
  W04 警告 同一技术特征使用多个名称（术语不一致，违反细则第 22 条）
  W05 警告 出现禁止用语（"如说明书……所述""如图……所示"等，违反细则第 22 条）
  W06 警告 出现商业性宣传用语（违反细则第 20、26 条）
  W07 警告 开放式与封闭式措辞混用（"包括"与"由……组成"）
  W08 警告 未覆盖并列类型（仅产品或仅方法，实施主体覆盖不足）
  I01 提示 独立权利要求特征数 > 12，必要技术特征可能过多，建议下沉
  I02 提示 主题名称含"智能""新型"等泛化词，建议反映技术本质

用法：
    python claim_tree_check.py --claims analysis/claims.json
    python claim_tree_check.py --claims analysis/claims.json --out analysis/claim_check.md
"""

import argparse
import json
import os
import re
import sys

ERROR = "错误"
WARN = "警告"
INFO = "提示"

FORBIDDEN_PHRASES = [
    ("如说明书", "如说明书……所述"),
    ("如图所示", "如图……所示"),
    ("如图", "如图……所示"),
    ("见说明书", "引用说明书表述"),
]

AD_WORDS = ["最好", "最佳", "特别优良", "效果极佳", "世界领先", "国内首创", "独一无二"]

CLOSED_PAT = re.compile(r"由[^，。；]{0,20}组成|仅包括|仅包含|只包括|只由")
OPEN_MARKERS = ["包括", "包含", "含有"]

VAGUE_TITLE_WORDS = ["智能", "新型", "高效", "多功能", "一体化系统", "装置系统"]


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def depth_of(no, parents_map, cache=None):
    """计算某项权利要求的从属层级深度（独立 = 0）。"""
    if cache is None:
        cache = {}
    if no in cache:
        return cache[no]
    parents = parents_map.get(no) or []
    if not parents:
        cache[no] = 0
        return 0
    cache[no] = 1  # 防循环时先占位
    d = 1 + max(depth_of(p, parents_map, cache) for p in parents)
    cache[no] = d
    return d


def has_cycle(parents_map):
    """返回处于循环中的编号集合。"""
    in_cycle = set()
    state = {}

    def dfs(n, stack):
        state[n] = "visiting"
        for p in parents_map.get(n) or []:
            if state.get(p) == "visiting":
                in_cycle.update(stack)
                in_cycle.add(p)
            elif state.get(p) is None:
                dfs(p, stack + [p])
        state[n] = "done"

    for n in list(parents_map.keys()):
        if state.get(n) is None:
            dfs(n, [n])
    return in_cycle


def check(data):
    issues = []  # (level, code, claim_no, message)
    claims = data.get("claims") or []
    glossary = data.get("glossary") or {}
    by_no = {}
    order = []

    for idx, c in enumerate(claims):
        try:
            no = int(c.get("no", idx + 1))
        except (TypeError, ValueError):
            no = idx + 1
        c["_no"] = no
        by_no[no] = c
        order.append(no)

    # E01 编号连续性
    expected = list(range(1, len(order) + 1))
    if order != expected:
        issues.append((ERROR, "E01", None,
                       "权利要求编号必须从 1 开始连续递增，当前为 %s" % order))

    parents_map = {}
    for no in order:
        c = by_no[no]
        dep = c.get("dependent_on") or []
        dep = [int(x) for x in dep if str(x).strip() != ""]
        parents_map[no] = dep

        ctype = (c.get("type") or "").lower()
        is_indep = ctype in ("independent", "独立", "独立权利要求", "indep")

        # E02 / E03
        if is_indep and dep:
            issues.append((ERROR, "E02", no,
                           "标记为独立权利要求但存在引用 %s，独立权利要求不得引用其他权利要求" % dep))
        if not is_indep and not dep:
            issues.append((ERROR, "E03", no,
                           "标记为从属权利要求但未填写 dependent_on"))

        # E04 / E05
        for p in dep:
            if p >= no:
                issues.append((ERROR, "E04", no,
                               "引用了第 %d 项权利要求，从属权利要求只能引用在前的权利要求（细则第 25 条）" % p))
            if p not in by_no:
                issues.append((ERROR, "E05", no,
                               "引用的第 %d 项权利要求不存在" % p))

        # W01 多项从属作为另一项多项从属的基础
        if len(dep) > 1:
            for other_no in order:
                odep = parents_map.get(other_no) or []
                if no in odep and len(odep) > 1:
                    issues.append((WARN, "W01", other_no,
                                   "多项从属权利要求引用了多项从属权利要求第 %d 项，违反细则第 25 条"
                                   "（多项从属不得作为另一项多项从属的基础）" % no))

    # E06 循环引用
    for no in sorted(has_cycle(parents_map)):
        issues.append((ERROR, "E06", no, "存在循环引用链，权利要求引用关系必须无环"))

    # E07 至少一项独立
    indeps = [no for no in order if not parents_map.get(no)]
    if not indeps:
        issues.append((ERROR, "E07", None, "未找到任何独立权利要求（细则第 23 条要求应当有独立权利要求）"))

    # W02 层级深度
    for no in order:
        d = depth_of(no, parents_map)
        if d > 4:
            issues.append((WARN, "W02", no,
                           "从属层级深度为 %d（>4），建议拆分为并列从属以改善可读性" % d))

    # W03 独立权项数量
    if len(indeps) > 4:
        issues.append((WARN, "W03", None,
                       "共 %d 项独立权利要求（>4），须重点核查单一性（法第 31 条）与审查检索负担" % len(indeps)))

    # 正文与措辞检查
    open_seen = False
    closed_seen = False
    for no in order:
        c = by_no[no]
        text = (c.get("text") or "").strip()

        if not text:
            issues.append((ERROR, "E08", no, "权利要求正文为空"))
            continue

        for kw, desc in FORBIDDEN_PHRASES:
            if kw in text:
                issues.append((WARN, "W05", no,
                               "出现禁止用语“%s”（%s），违反细则第 22 条" % (kw, desc)))
                break

        for w in AD_WORDS:
            if w in text:
                issues.append((WARN, "W06", no,
                               "疑似商业性宣传用语“%s”，说明书与摘要不得使用（细则第 20、26 条）" % w))
                break

        for m in OPEN_MARKERS:
            if m in text:
                open_seen = True
                break
        if CLOSED_PAT.search(text):
            closed_seen = True

        feats = c.get("features") or []
        if not parents_map.get(no) and len(feats) > 12:
            issues.append((INFO, "I01", no,
                           "独立权利要求列出 %d 个技术特征（>12），建议复核是否存在可下沉到从属的优选特征" % len(feats)))

    if open_seen and closed_seen:
        issues.append((WARN, "W07", None,
                       "权利要求中同时出现开放式措辞（包括/包含）与封闭式措辞（由……组成），"
                       "保护范围解释口径不一致，建议统一"))

    # W08 并列类型覆盖
    cats = set()
    for no in indeps:
        cats.add((by_no[no].get("category") or "").lower())
    cats.discard("")
    if len(cats) == 1:
        only = list(cats)[0]
        issues.append((WARN, "W08", None,
                       "独立权利要求仅覆盖“%s”一种类型，建议评估是否补充对应%s"
                       "（覆盖不同实施主体 / 满足单一性前提下）"
                       % (only, "方法权利要求" if only in ("product", "产品", "装置") else "产品权利要求")))

    # W04 术语不一致（基于 glossary）
    for canonical, variants in glossary.items():
        used = []
        for no in order:
            text = (by_no[no].get("text") or "")
            for v in set(variants):
                if v and v in text:
                    used.append((no, v))
        names = sorted({v for _, v in used})
        if len(names) > 1:
            where = "、".join("权%d(%s)" % (n, v) for n, v in used[:6])
            issues.append((WARN, "W04", None,
                           "同一技术特征“%s”使用了多个名称：%s，全文须统一（细则第 22 条）"
                           % (canonical, " / ".join(names))))

    # I02 主题名称泛化
    title = data.get("title") or ""
    for w in VAGUE_TITLE_WORDS:
        if w in title:
            issues.append((INFO, "I02", None,
                           "主题名称含泛化词“%s”，建议改为反映技术本质的表述"
                           "（如“基于…的…控制装置”）" % w))
            break

    return issues, by_no, order, parents_map, indeps


def render(data, issues, by_no, order, parents_map, indeps):
    lines = []
    lines.append("# 权利要求结构校验报告")
    lines.append("")
    lines.append("- 项目名称：%s" % (data.get("title") or "（未填写）"))
    lines.append("- 权利要求总数：%d，其中独立 %d 项、从属 %d 项"
                 % (len(order), len(indeps), len(order) - len(indeps)))
    counts = {ERROR: 0, WARN: 0, INFO: 0}
    for lv, _, _, _ in issues:
        counts[lv] += 1
    lines.append("- 检查结果：**错误 %d / 警告 %d / 提示 %d**" % (counts[ERROR], counts[WARN], counts[INFO]))
    lines.append("")

    # 结构树
    lines.append("## 一、权利要求树")
    lines.append("")
    lines.append("```")
    for no in order:
        c = by_no[no]
        dep = parents_map.get(no) or []
        d = depth_of(no, parents_map)
        tag = "独立" if not dep else "从属→%s" % "/".join(str(x) for x in dep)
        cat = c.get("category") or ""
        indent = "  " * d
        line = "%s权%-3d [%s%s] %s" % (indent, no, tag, ("/" + cat) if cat else "",
                                       (c.get("text") or "").replace("\n", " ")[:60])
        lines.append(line)
    lines.append("```")
    lines.append("")

    # 问题清单
    lines.append("## 二、问题清单")
    lines.append("")
    if not issues:
        lines.append("未发现结构性问题。仍须人工复核：必要技术特征完整性（细则第 23 条）、"
                     "单一性（法第 31 条）、功能性限定支撑（指南第二部分第二章）。")
        lines.append("")
    else:
        lines.append("| 级别 | 编号 | 权项 | 说明 |")
        lines.append("|---|---|---|---|")
        order_lv = {ERROR: 0, WARN: 1, INFO: 2}
        for lv, code, no, msg in sorted(issues, key=lambda x: (order_lv[x[0]], x[1] or "", x[2] or 0)):
            lines.append("| %s | %s | %s | %s |" % (lv, code, ("权%d" % no) if no else "—", msg))
        lines.append("")

    # 统计
    lines.append("## 三、布局统计")
    lines.append("")
    lines.append("| 权项 | 类型 | 引用 | 层级 | 特征数 |")
    lines.append("|---|---|---|---|---|")
    for no in order:
        c = by_no[no]
        dep = parents_map.get(no) or []
        ctype = "独立" if not dep else "从属"
        lines.append("| %d | %s%s | %s | %d | %d |"
                     % (no, ctype, ("/" + c.get("category")) if c.get("category") else "",
                        "、".join(str(x) for x in dep) or "—",
                        depth_of(no, parents_map),
                        len(c.get("features") or [])))
    lines.append("")

    lines.append("## 四、人工复核项（脚本不覆盖）")
    lines.append("")
    for item in [
        "独立权利要求是否包含解决技术问题的**全部必要技术特征**（细则第 23 条）",
        "独立权利要求是否混入优选实施例特征（应下沉至从属）",
        "多项独立权利要求之间是否存在相同或相应的特定技术特征（法第 31 条单一性）",
        "数值范围端点是否有实施例支撑（法第 26.4 条）",
        "功能性限定是否有足够实施例支撑（指南第二部分第二章）",
        "方法权利要求的步骤顺序是否被不当限定",
        "是否覆盖竞争对手最可能规避的实施形态",
    ]:
        lines.append("- [ ] %s" % item)
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("_本报告由 patent-search-drafting 技能生成，属内部技术作业稿，"
                 "不构成法律意见，须由执业专利代理师复核。_")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="权利要求树结构校验")
    ap.add_argument("--claims", required=True, help="权利要求 JSON 文件路径")
    ap.add_argument("--out", default="", help="输出 Markdown 路径（默认输出到 stdout）")
    args = ap.parse_args()

    if not os.path.exists(args.claims):
        sys.stderr.write("找不到输入文件：%s\n" % args.claims)
        sys.exit(1)

    data = load_json(args.claims)
    issues, by_no, order, parents_map, indeps = check(data)
    md = render(data, issues, by_no, order, parents_map, indeps)

    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print("已生成：%s" % args.out)
        print("错误 %d / 警告 %d / 提示 %d"
              % (sum(1 for i in issues if i[0] == ERROR),
                 sum(1 for i in issues if i[0] == WARN),
                 sum(1 for i in issues if i[0] == INFO)))
    else:
        sys.stdout.buffer.write(md.encode("utf-8"))
        sys.stdout.buffer.write(b"\n")

    sys.exit(1 if any(i[0] == ERROR for i in issues) else 0)


if __name__ == "__main__":
    main()
