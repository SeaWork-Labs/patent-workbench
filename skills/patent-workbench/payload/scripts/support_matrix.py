#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
说明书支撑关系检查
==================

输入：支撑矩阵 JSON（结构见 assets/support_template.json）

    {
      "title": "...",
      "chain": {
        "problem": "...", "problem_source": "背景技术第[0004]段",
        "means": "...",   "means_source": "具体实施方式第[0032]-[0045]段",
        "effect": "...",  "effect_source": "第[0046]段、表1"
      },
      "features": [
        {"claim": 1, "feature": "图像采集单元",
         "source": "第[0032]段，图1标记10",
         "strength": "明确", "note": ""},
        {"claim": 3, "feature": "曝光时间 1/1000-1/200 s",
         "source": "第[0041]段（仅 1/500 s 一例）",
         "strength": "不足", "note": "端点无实施例"}
      ],
      "groups": {"A1": "pass", "A2": "fail", "C1": "todo"}
    }

strength 取值：明确 / 弱 / 不足 / 缺失

输出：Markdown 检查报告（stdout 或 --out 文件）

检查项：
  S01 错误 存在「缺失」支撑的技术特征 —— 权利要求特征在说明书中完全无出处（法 26.4）
  S02 高危 独立权利要求出现「不足」支撑特征 —— 最易被指"得不到说明书支持"
  S03 警告 存在「弱」支撑特征 —— 有提及但缺实现细节
  S04 警告 数值范围类特征支撑不足 —— 端点/中间值缺实施例
  S05 警告 三要素链条不完整（问题 / 手段 / 效果 任一为空）
  S06 警告 技术效果无出处（来源为空或无数据）
  S07 提示 某权利要求的所有特征均为「明确」，可直接确认
  S08 提示 检查组（A/B/C/D）存在未填写项
  S09 警告 功能性限定特征支撑为「弱」或「不足」

用法：
    python support_matrix.py --matrix analysis/support.json
    python support_matrix.py --matrix analysis/support.json --out analysis/support_check.md
"""

import argparse
import json
import os
import re
import sys

LEVEL_ORDER = {"错误": 0, "高危": 1, "警告": 2, "提示": 3}
STRENGTH_ORDER = {"缺失": 0, "不足": 1, "弱": 2, "明确": 3}

NUMERIC_PAT = re.compile(r"(\d+\s*[–\-~至]\s*\d+|\d+\s*[%°℃]|[<>≤≥]\s*\d+)")
FUNCTIONAL_PAT = re.compile(r"(用于|配置为|适于|能够|以便|使得|模块|单元为)")

GROUP_META = {
    "A": ("说明书自身（法第 26.3 条 清楚完整 / 能够实现）", 12),
    "B": ("权要映射（法第 26.4 条 以说明书为依据）", 0),
    "C": ("修改超范围（法第 33 条）", 7),
    "D": ("一致性（术语 / 附图标记 / 主题名称）", 6),
}


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm_strength(s):
    s = (s or "").strip()
    mapping = {
        "明确": "明确", "强": "明确", "充分": "明确", "ok": "明确", "pass": "明确",
        "弱": "弱", "一般": "弱", "weak": "弱",
        "不足": "不足", "不充分": "不足", "insufficient": "不足",
        "缺失": "缺失", "无": "缺失", "missing": "缺失", "": "缺失",
    }
    return mapping.get(s, "缺失")


def check(data):
    issues = []
    feats = data.get("features") or []
    for f in feats:
        f["_strength"] = norm_strength(f.get("strength"))

    # S01 缺失
    for f in feats:
        if f["_strength"] == "缺失":
            issues.append(("错误", "S01", f.get("claim"),
                           "技术特征「%s」在说明书中无出处，须补入说明书或删除该特征"
                           "（补入时须核查是否超出原记载范围，法第 33 条）" % f.get("feature")))

    # S02 独立权利要求中的「不足」
    for f in feats:
        if f["_strength"] == "不足" and f.get("independent"):
            issues.append(("高危", "S02", f.get("claim"),
                           "独立权利要求特征「%s」支撑不足（%s），最易被指"
                           "「得不到说明书的支持」，建议补实施例或收窄概括范围"
                           % (f.get("feature"), f.get("source") or "无出处")))

    # S03 弱
    for f in feats:
        if f["_strength"] == "弱":
            issues.append(("警告", "S03", f.get("claim"),
                           "技术特征「%s」支撑较弱，建议补充实现细节（当前出处：%s）"
                           % (f.get("feature"), f.get("source") or "无")))

    # S04 数值范围
    for f in feats:
        name = f.get("feature") or ""
        if NUMERIC_PAT.search(name) and f["_strength"] in ("不足", "弱", "缺失"):
            issues.append(("警告", "S04", f.get("claim"),
                           "数值范围特征「%s」支撑不足，端点与中间值均须有实施例支撑"
                           % name))

    # S09 功能性限定
    for f in feats:
        name = f.get("feature") or ""
        if FUNCTIONAL_PAT.search(name) and f["_strength"] in ("不足", "弱"):
            issues.append(("警告", "S09", f.get("claim"),
                           "功能性限定「%s」支撑不足，建议改为结构/步骤限定，或补充对应实施例"
                           % name))

    # S05 / S06 三要素
    chain = data.get("chain") or {}
    missing_chain = [k for k in ("problem", "means", "effect") if not (chain.get(k) or "").strip()]
    if missing_chain:
        label = {"problem": "技术问题", "means": "技术手段", "effect": "技术效果"}
        issues.append(("警告", "S05", None,
                       "三要素链条不完整，缺失：%s。须形成"
                       "「问题 → 手段 → 效果」闭环" % "、".join(label[k] for k in missing_chain)))
    if (chain.get("effect") or "").strip() and not (chain.get("effect_source") or "").strip():
        issues.append(("警告", "S06", None,
                       "技术效果「%s」未注明出处，效果主张须有实验数据或机理分析支撑"
                       % chain.get("effect")[:40]))

    # S08 检查组未填
    groups = data.get("groups") or {}
    if groups:
        todo = [k for k, v in groups.items() if (v or "").strip().lower() in ("", "todo", "待确认")]
        if todo:
            issues.append(("提示", "S08", None,
                           "检查表存在 %d 项未填写：%s" % (len(todo), "、".join(sorted(todo)[:20]))))

    # S07 全明确
    by_claim = {}
    for f in feats:
        by_claim.setdefault(f.get("claim"), []).append(f)
    for cno, fs in sorted(by_claim.items(), key=lambda x: (x[0] is None, x[0])):
        if fs and all(x["_strength"] == "明确" for x in fs):
            issues.append(("提示", "S07", cno,
                           "权利要求 %s 的全部 %d 个特征支撑强度均为「明确」"
                           % (cno, len(fs))))

    return issues, by_claim, feats


def render(data, issues, by_claim, feats):
    lines = []
    lines.append("# 说明书支撑关系检查表")
    lines.append("")
    lines.append("- 项目名称：%s" % (data.get("title") or "（未填写）"))
    lines.append("- 技术特征条目：%d" % len(feats))

    dist = {}
    for f in feats:
        dist[f["_strength"]] = dist.get(f["_strength"], 0) + 1
    lines.append("- 支撑强度分布：%s"
                 % "、".join("%s %d" % (k, dist[k]) for k in sorted(dist, key=lambda x: STRENGTH_ORDER.get(x, 9))))
    counts = {}
    for lv, _, _, _ in issues:
        counts[lv] = counts.get(lv, 0) + 1
    lines.append("- 检查结果：%s" % " / ".join(
        "%s %d" % (k, counts[k]) for k in sorted(counts, key=lambda x: LEVEL_ORDER.get(x, 9))) or "无问题")
    lines.append("")

    # 三要素
    chain = data.get("chain") or {}
    lines.append("## 一、三要素链条")
    lines.append("")
    lines.append("| 要素 | 内容 | 出处 | 状态 |")
    lines.append("|---|---|---|---|")
    for key, label in (("problem", "技术问题"), ("means", "技术手段"), ("effect", "技术效果")):
        v = (chain.get(key) or "").strip()
        s = (chain.get(key + "_source") or "").strip()
        lines.append("| %s | %s | %s | %s |" % (label, v or "（未填写）", s or "（未填写）",
                                                "✅" if (v and s) else ("⚠️" if v else "❌")))
    lines.append("")

    # 映射矩阵
    lines.append("## 二、特征 → 说明书 映射矩阵")
    lines.append("")
    rows = sorted(feats, key=lambda f: (STRENGTH_ORDER.get(f["_strength"], 9),
                                        f.get("claim") if f.get("claim") is not None else 999))
    lines.append("| 权项 | 技术特征 | 说明书出处 | 支撑强度 | 独立权 | 备注 |")
    lines.append("|---|---|---|---|---|---|")
    for f in rows:
        lines.append("| %s | %s | %s | %s | %s | %s |"
                     % (f.get("claim") if f.get("claim") is not None else "—",
                        f.get("feature") or "—",
                        (f.get("source") or "—").replace("|", "/"),
                        f["_strength"],
                        "是" if f.get("independent") else "",
                        (f.get("note") or "").replace("|", "/")))
    lines.append("")

    # 问题清单
    lines.append("## 三、问题清单（按严重度排序）")
    lines.append("")
    if not issues:
        lines.append("未发现支撑性问题。")
        lines.append("")
    else:
        lines.append("| 级别 | 编号 | 权项 | 说明 |")
        lines.append("|---|---|---|---|")
        for lv, code, cno, msg in sorted(issues, key=lambda x: (LEVEL_ORDER.get(x[0], 9), x[1],
                                                                 x[2] if x[2] is not None else 999)):
            lines.append("| %s | %s | %s | %s |" % (lv, code, ("权%s" % cno) if cno is not None else "—", msg))
        lines.append("")

    # 整改建议
    lines.append("## 四、整改建议")
    lines.append("")
    recs = []
    for f in feats:
        if f["_strength"] == "缺失":
            recs.append("【高】权%s「%s」：说明书完全无出处 → ① 补入实施例（须核查是否超原范围，"
                        "超出则只能另案申请）；② 若非必要技术特征，从权利要求中删除。"
                        % (f.get("claim"), f.get("feature")))
        elif f["_strength"] == "不足":
            recs.append("【高】权%s「%s」：支撑不足 → ① 补充端点/中间值实施例；"
                        "② 收窄权利要求概括范围；③ 将功能性限定改为结构限定。"
                        % (f.get("claim"), f.get("feature")))
        elif f["_strength"] == "弱":
            recs.append("【中】权%s「%s」：支撑较弱 → 补充实现细节（参数、流程、硬件连接方式）。"
                        % (f.get("claim"), f.get("feature")))
    if recs:
        for i, r in enumerate(recs, 1):
            lines.append("%d. %s" % (i, r))
    else:
        lines.append("所有特征均有明确出处，无整改项。")
    lines.append("")

    # 检查组
    groups = data.get("groups") or {}
    if groups:
        lines.append("## 五、检查组填报情况")
        lines.append("")
        lines.append("| 组 | 检查项 | 结果 |")
        lines.append("|---|---|---|")
        mark = {"pass": "✅ 通过", "fail": "❌ 不通过", "todo": "⚠️ 待确认", "na": "— 不适用"}
        for k in sorted(groups):
            v = (groups.get(k) or "").strip().lower()
            lines.append("| %s | %s | %s |" % (k[:1], k, mark.get(v, v)))
        lines.append("")

    # 结论
    high = sum(1 for i in issues if i[0] in ("错误", "高危"))
    lines.append("## 六、结论")
    lines.append("")
    if high:
        lines.append("存在 %d 项高严重度问题，**尚未形成「权利要求—说明书」闭环**，"
                     "建议在提交前完成整改。" % high)
    else:
        lines.append("未发现高严重度问题，已形成「权利要求—说明书」基本闭环；"
                     "仍须人工复核法第 26.3 条「能够实现」与法第 33 条「修改不超范围」。")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("_本报告由 patent-search-drafting 技能生成，属内部技术作业稿，"
                 "不构成法律意见，须由执业专利代理师复核。_")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="说明书支撑关系检查")
    ap.add_argument("--matrix", required=True, help="支撑矩阵 JSON 文件路径")
    ap.add_argument("--out", default="", help="输出 Markdown 路径（默认输出到 stdout）")
    args = ap.parse_args()

    if not os.path.exists(args.matrix):
        sys.stderr.write("找不到输入文件：%s\n" % args.matrix)
        sys.exit(1)

    data = load_json(args.matrix)
    issues, by_claim, feats = check(data)
    md = render(data, issues, by_claim, feats)

    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print("已生成：%s" % args.out)
    else:
        sys.stdout.buffer.write(md.encode("utf-8"))
        sys.stdout.buffer.write(b"\n")

    sys.exit(1 if any(i[0] in ("错误", "高危") for i in issues) else 0)


if __name__ == "__main__":
    main()
