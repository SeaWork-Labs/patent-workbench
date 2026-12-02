#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patent_cli.py —— 中国发明／实用新型专利申请文件静态检查工具

子命令
    lint     检查权利要求书（可选带说明书、摘要），输出缺陷清单
    rules    打印全部规则及其法条依据
    selfcheck 内置正/反样例自检，断言每条规则都能被触发且干净样例无 FAIL

用法
    python patent_cli.py lint --claims claims.txt
    python patent_cli.py lint --claims claims.txt --spec spec.txt --type utility
    python patent_cli.py lint --claims claims.txt --abstract abstract.txt --format md -o report.md

零第三方依赖；输入文件按 UTF-8 读取（自动兼容 UTF-8-BOM）。

法条口径：专利法（2020 修正，2021-06-01 施行）、
          专利法实施细则（国务院令第 769 号，2024-01-20 施行）、
          专利审查指南（2023）。
"""

import argparse
import io
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 规则元数据

RULES = {
    "F01": ("权利要求编号须用阿拉伯数字顺序编号", "专利法实施细则§22第2款", "重排为 1、2、3……连续阿拉伯数字编号"),
    "F02": ("从属权利要求只能引用在前的权利要求", "专利法实施细则§25第2款", "调整权项顺序或更正引用的编号"),
    "F03": ("引用的权利要求编号必须存在", "专利法实施细则§25第2款", "更正为已存在的权项编号"),
    "F04": ("多项从属权利要求只能以择一方式引用", "专利法实施细则§25第2款", "改为'权利要求1或2''权利要求1-3中任一项'"),
    "F05": ("多项从属权利要求不得作为另一项多项从属权利要求的基础", "专利法实施细则§25第2款", "拆成单项从属，或改引用单项从属权利要求"),
    "F06": ("一项发明/实用新型应当只有一个独立权利要求，且独权在从权之前", "专利法实施细则§24第3款、专利法§31.1", "合并为一项独权，或确认属于并列独立权利要求并满足单一性"),
    "F07": ("独立权利要求须有'其特征是/其特征在于'标志用语", "专利法实施细则§24", "按'前序部分+其特征在于+特征部分'重排"),
    "F08": ("主题名称应当清楚表明产品权利要求或方法权利要求", "专利审查指南二部二章3.2.2", "不得用'一种……技术'，不得产品与方法混写"),
    "F09": ("实用新型只保护产品的形状、构造或者其结合，不得含方法权利要求", "专利法§2.3", "方法方案改报发明，或从实用新型权利要求中删除方法主题"),
    "F10": ("不得使用含义不确定或导致多项保护范围的用语", "专利审查指南二部二章3.2.2", "换成说明书中记载的更精确措辞或数值范围"),
    "F11": ("括号仅限附图标记、化学式、数学式及通常可接受含义", "专利审查指南二部二章3.2.2、细则§22", "删除括号或改写，如'（混凝土）模制砖'→'混凝土模制砖'"),
    "F12": ("除绝对必要外不得使用'如说明书……部分所述''如图……所示'", "专利法实施细则§22第3款", "把必要内容写进权利要求本身"),
    "F13": ("权利要求书不得有插图", "专利法实施细则§22第3款", "插图移入说明书附图，权利要求改用文字表述"),
    "F14": ("权利要求超过 10 项会触发权利要求附加费", "国家知识产权局现行收费标准", "按保护价值取舍，优先保留核心层次"),
    "C01": ("权利要求术语应能在说明书中找到出处（支持性初筛）", "专利法§26.4、细则§22第3款", "核对说明书是否记载该术语；未记载则应补入说明书或收缩权利要求"),
    "C02": ("说明书不得使用'如权利要求……所述的……'一类引用语", "专利法实施细则§20第3款", "改写为独立表述"),
    "C03": ("申请文件不得使用商业性宣传用语", "专利法实施细则§20第3款、§26", "删除宣传性表述，改用技术性描述"),
    "A01": ("说明书摘要应当简短", "专利法§26、细则§26", "压缩到 300 字以内，保留四要素"),
    "A02": ("摘要不得使用商业性宣传用语", "专利法实施细则§26", "删除宣传性表述"),
}

# ---------------------------------------------------------------- 文本解析

CLAIM_HEAD = re.compile(r"^\s*[0-9０-９]{1,3}\s*[.、．]\s*(.*)$")
NUM_CN = str.maketrans("０１２３４５６７８９．", "0123456789.")

# 引用片段：'根据权利要求1所述的…' / '如权利要求1或2所述的…' / '权利要求1-3中任一项所述的…'
REF_SEG = re.compile(
    r"(?:根据|如)?\s*(?:权利)?要求\s*([0-90-9\s、，,和或及与\-~—－至\.]{1,40}?)"
    r"(?:中\s*(?:的)?\s*任\s*(?:意|一)?\s*一项|中\s*任一|中的任一项|之一)?\s*(?:所述|记载)"
)

FUZZY_FAIL = ["例如", "最好", "尤其是", "必要时", "或类似物"]
FUZZY_WARN = ["高温", "高压", "很宽范围", "宽范围", "约", "接近"]

PAREN = re.compile(r"[（(]([^（）()]{1,30})[）)]")
PAREN_OK = re.compile(r"^[0-9A-Za-z\-－—\.]+$")
PAREN_UNIT = ("%", "℃", "°", "重量", "体积", "摩尔", "质量", "份", "mm", "cm", "kg", "Hz")

SPEC_REF = re.compile(r"如(?:说明书[^，。；]{0,10}部分|图[^，。；]{0,6})所(?:述|示)")
CLAIM_REF_IN_SPEC = re.compile(r"如(?:权利)?要求[^。；\n]{0,20}所述的")
HYPE = ["世界领先", "国际领先", "国内首创", "全球首创", "最先进", "独一无二", "革命性",
        "完美", "极佳", "最好的", "第一品牌"]
METHOD_SUBJ = re.compile(r"^\s*一种[^，。；]{0,40}(方法|工艺|流程)")
TERM_CUT = (r"(?:的|了|是|为|包括|包含|设有|设置|位于|连接|与|和|或|进行|采用|用于|朝向|靠近)")
BAD_TOPIC_TECH = re.compile(r"^\s*一种[^，。；]{0,40}技术\s*$")
BAD_TOPIC_MIX = re.compile(r"(产品|装置|设备|系统|器件)[^，。；]{0,10}及其(制造|制备|生产|加工)方法")


def _norm(s):
    return s.translate(NUM_CN)


def parse_claims(text):
    """按行首'数字.'切分权项，返回 [(编号, 全文), ...]；未能切分的行并入上一项。"""
    claims, cur = [], None
    for raw in text.splitlines():
        line = _norm(raw.rstrip())
        if not line.strip():
            continue
        m = CLAIM_HEAD.match(line)
        if m:
            num = int(re.match(r"\s*([0-9]{1,3})", line).group(1))
            cur = [num, m.group(1)]
            claims.append(cur)
        elif cur is not None:
            cur[1] += line.strip()
    return [(c[0], c[1]) for c in claims]


def parse_refs(body):
    """返回 (引用编号集合, 是否择一引用, 原文片段)。"""
    refs, snippet, alt = set(), "", False
    for m in REF_SEG.finditer(body):
        seg, full = m.group(1), m.group(0)
        snippet = (snippet + " / " if snippet else "") + full
        nums = [int(n) for n in re.findall(r"[0-9]{1,3}", seg)]
        rng = re.search(r"([0-9]{1,3})\s*[\-~—－至]\s*([0-9]{1,3})", seg)
        if rng:
            a, b = int(rng.group(1)), int(rng.group(2))
            if a <= b:
                nums += list(range(a, b + 1))
        refs.update(nums)
        # 择一标志必须整段匹配：'1-5中任一项'里的'任一项'出现在捕获组之外，
        # 只看捕获组会把合法的择一引用误判为并列引用（F04 误报）。
        if re.search(r"或|任\s*(?:意|一)?\s*一项|中任一|之一", full):
            alt = True
    return refs, alt, snippet


def is_independent(body):
    return REF_SEG.search(body) is None


# ---------------------------------------------------------------- 缺陷收集

class Report(object):
    def __init__(self):
        self.items = []

    def add(self, rule, severity, claim, message, snippet="", extra=""):
        title, statute, advice = RULES[rule]
        self.items.append({
            "rule": rule, "title": title, "severity": severity, "claim": claim,
            "statute": statute, "message": message, "snippet": snippet,
            "advice": advice + (("；" + extra) if extra else ""),
        })

    def count(self, sev):
        return sum(1 for i in self.items if i["severity"] == sev)


def lint_claims(text, rep, ptype="invention"):
    claims = parse_claims(text)
    if not claims:
        rep.add("F01", "FAIL", "-", "未解析到任何权利要求项，请检查是否以'1. '形式开头")
        return claims

    nums = [c[0] for c in claims]
    maxnum = max(nums)

    # F01 编号连续
    if nums != list(range(1, len(nums) + 1)):
        rep.add("F01", "FAIL", "-", "编号序列为 %s，应为 1..%d 连续" % (nums, len(nums)), str(nums))

    parsed = []
    for num, body in claims:
        refs, alt, snip = parse_refs(body)
        parsed.append({"num": num, "body": body, "refs": refs, "alt": alt, "snip": snip,
                       "indep": is_independent(body)})

    multi = {p["num"] for p in parsed if len(p["refs"]) > 1}
    by_num = {p["num"]: p for p in parsed}

    for p in parsed:
        n, body = p["num"], p["body"]

        # F02/F03 引用关系
        for r in sorted(p["refs"]):
            if r >= n:
                rep.add("F02", "FAIL", n, "引用了编号不小于自身的权利要求 %d" % r, p["snip"])
            if r > maxnum or r < 1:
                rep.add("F03", "FAIL", n, "引用的权利要求 %d 不存在" % r, p["snip"])

        # F04 多项从属择一
        if len(p["refs"]) > 1 and not p["alt"]:
            rep.add("F04", "FAIL", n, "引用了多项权利要求（%s）但未使用择一表述"
                    % ",".join(str(x) for x in sorted(p["refs"])), p["snip"],
                    "择一表述形如'权利要求1或2''权利要求1-3中任一项'")

        # F05 多项从属不得作为另一多项从属的基础
        if len(p["refs"]) > 1 and (p["refs"] & multi):
            hit = sorted(p["refs"] & multi)
            rep.add("F05", "FAIL", n, "作为多项从属权利要求引用了多项从属权利要求 %s"
                    % ",".join(str(x) for x in hit), p["snip"])

        if p["indep"]:
            # F07 独权特征部分标志用语
            if not re.search(r"其特征(?:是|在于)", body):
                rep.add("F07", "WARN", n, "独立权利要求缺少'其特征是/其特征在于'标志用语", body[:40])

            # F08 主题名称类型清楚
            head = re.split(r"[，。；,]", body.strip())[0]
            if BAD_TOPIC_TECH.search(head):
                rep.add("F08", "FAIL", n, "主题名称以'技术'结尾，类型不清楚", head)
            if BAD_TOPIC_MIX.search(head):
                rep.add("F08", "FAIL", n, "主题名称产品与方法混写", head)

            # F09 实用新型不得含方法权利要求
            if ptype == "utility" and METHOD_SUBJ.search(body):
                rep.add("F09", "FAIL", n, "实用新型权利要求的主题为方法，不属于§2.3 客体",
                        body[:40], "方法方案应改报发明专利")

        # F10 模糊用语
        for w in FUZZY_FAIL:
            if w in body:
                rep.add("F10", "FAIL", n, "使用了禁用用语“%s”，会限定出不同的保护范围" % w,
                        _around(body, w))
        for w in FUZZY_WARN:
            for m in re.finditer(re.escape(w), body):
                seg = body[max(0, m.start() - 4):m.start() + len(w) + 6]
                if re.search(r"[0-9]", seg) or w in ("高温", "高压", "很宽范围", "宽范围"):
                    rep.add("F10", "WARN", n, "出现“%s”，请人工确认是否属于含义不确定用法" % w, seg,
                            "该领域有公认确切含义的除外")

        # F11 括号
        for m in PAREN.finditer(body):
            inner = m.group(1)
            if PAREN_OK.match(inner):
                continue
            if any(u in inner for u in PAREN_UNIT):
                continue
            rep.add("F11", "WARN", n, "括号内容“%s”不属于附图标记/化学式/数学式/单位" % inner,
                    m.group(0))

        # F12 引用说明书/附图
        if SPEC_REF.search(body):
            rep.add("F12", "WARN", n, "使用了'如说明书……所述'或'如图……所示'",
                    SPEC_REF.search(body).group(0))

        # F13 插图
        if "![" in body or "<img" in body:
            rep.add("F13", "FAIL", n, "权利要求中出现插图语法", body[:40])

    # F06 独立权利要求数量
    indeps = [p["num"] for p in parsed if p["indep"]]
    if not indeps:
        rep.add("F06", "FAIL", "-", "未发现独立权利要求（全部权项均带引用）")
    elif len(indeps) > 1:
        rep.add("F06", "INFO", ",".join(str(x) for x in indeps),
                "存在 %d 项独立权利要求" % len(indeps),
                "细则§24 原则上一项发明/实用新型只有一个独立权利要求",
                "若属并列独立权利要求须满足专利法§31.1 单一性，否则应分案")
    if indeps and indeps[0] != 1:
        rep.add("F06", "WARN", str(indeps[0]), "首个独立权利要求不是第 1 项",
                "独权应写在同一发明/实用新型的从属权利要求之前")

    # F14 项数与费用
    if len(claims) > 10:
        rep.add("F14", "INFO", "-", "共 %d 项权利要求，超过 10 项部分将产生附加费" % len(claims))

    return claims


def lint_spec(text, claims_text, rep):
    if CLAIM_REF_IN_SPEC.search(text):
        rep.add("C02", "FAIL", "-", "说明书中出现'如权利要求……所述的……'一类引用语",
                CLAIM_REF_IN_SPEC.search(text).group(0))
    for w in HYPE:
        if w in text:
            rep.add("C03", "WARN", "-", "说明书出现商业性宣传用语“%s”" % w, _around(text, w))

    # C01 术语支持性初筛：权利要求中'所述X'是否在说明书出现
    miss = []
    for m in re.finditer(r"所述([^，。；、\n]{1,20})", claims_text):
        term = re.sub(r"[（(][^）)]*[）)]", "", m.group(1))
        term = re.sub(r"^(?:的|了|和|与|或)+", "", term)
        term = re.split(TERM_CUT, term)[0].strip()
        if not (2 <= len(term) <= 20):
            continue
        if term in text:
            continue
        # 复合词（如'支撑件高度'）只要其较长前缀在说明书中出现，即视为已记载
        if any(term[:k] in text for k in range(len(term) - 1, 1, -1)):
            continue
        if term not in miss:
            miss.append(term)
    if miss:
        rep.add("C01", "WARN", "-",
                "以下术语未能在说明书中检索到（如说明书确有记载请忽略）：%s" % "、".join(miss[:12]),
                "、".join(miss[:12]),
                "术语不一致或未记载会同时触发细则§22与专利法§26.4")


def lint_abstract(text, rep):
    body = re.sub(r"\s+", "", text)
    if len(body) > 300:
        rep.add("A01", "WARN", "-", "摘要 %d 字，建议压缩至 300 字以内" % len(body))
    for w in HYPE:
        if w in text:
            rep.add("A02", "WARN", "-", "摘要出现商业性宣传用语“%s”" % w, _around(text, w))


def _around(s, w, n=8):
    i = s.find(w)
    return s[max(0, i - n):i + len(w) + n]


# ---------------------------------------------------------------- 输出

def render_text(rep):
    out = io.StringIO()
    order = {"FAIL": 0, "WARN": 1, "INFO": 2}
    for it in sorted(rep.items, key=lambda x: (order[x["severity"]], x["rule"],
                                               str(x["claim"]))):
        out.write("[%s] %s | %s %s\n" % (it["severity"], it["rule"], it["title"],
                                         ("（权%s）" % it["claim"]) if it["claim"] != "-" else ""))
        out.write("       依据：%s\n" % it["statute"])
        out.write("       问题：%s\n" % it["message"])
        if it["snippet"]:
            out.write("       片段：%s\n" % it["snippet"])
        out.write("       建议：%s\n\n" % it["advice"])
    return out.getvalue()


def render_md(rep):
    out = io.StringIO()
    out.write("| 严重度 | 规则 | 权项 | 缺陷 | 法条依据 | 说明 | 修改建议 |\n")
    out.write("|---|---|---|---|---|---|---|\n")
    order = {"FAIL": 0, "WARN": 1, "INFO": 2}
    for it in sorted(rep.items, key=lambda x: (order[x["severity"]], x["rule"], str(x["claim"]))):
        out.write("| %s | %s | %s | %s | %s | %s | %s |\n" % (
            it["severity"], it["rule"], it["claim"], it["title"], it["statute"],
            it["message"].replace("|", "/"), it["advice"].replace("|", "/")))
    return out.getvalue()


# ---------------------------------------------------------------- 自检样例

BAD_CLAIMS = """\
1. 一种混凝土浇筑施工技术，包括模板（1）和支撑件（2），模板与支撑件连接。
2. 根据权利要求1所述的施工技术，其特征在于，所述模板采用例如铝合金材料制成。
3. 根据权利要求5所述的施工技术，其特征在于，还包括定位件（3）。
5. 根据权利要求1和2所述的施工技术，其特征在于，所述支撑件高度为约 200mm。
6. 根据权利要求3或5所述的施工技术，其特征在于，所述定位件最好是塑料件。
7. 根据权利要求1所述的施工技术，其特征在于，如说明书具体实施方式部分所述进行拼装。
8. 根据权利要求1所述的施工技术，其特征在于，所述模板为（混凝土）模制砖。
9. 根据权利要求1所述的施工技术，其特征在于，所述支撑件间距为高温环境下可调。
10. 根据权利要求1所述的施工技术，其特征在于，还包括 ![图](pic.png)。
11. 根据权利要求1所述的施工技术，其特征在于，所述模板表面设有加强筋（4）。
12. 根据权利要求1或99所述的施工技术，其特征在于，所述加强筋（4）呈网格状布置。
"""

GOOD_CLAIMS = """\
1. 一种装配式混凝土浇筑模板组件，其特征在于，包括模板（1）、支撑件（2）和定位件（3），
所述模板（1）与支撑件（2）可拆卸连接，所述定位件（3）设置于模板（1）的端面并用于限制模板（1）的横向位移。
2. 根据权利要求1所述的装配式混凝土浇筑模板组件，其特征在于，所述支撑件（2）为可伸缩套管。
3. 根据权利要求1所述的装配式混凝土浇筑模板组件，其特征在于，所述模板（1）的厚度为 8mm~20mm。
4. 根据权利要求2或3所述的装配式混凝土浇筑模板组件，其特征在于，所述可伸缩套管设有锁紧销（5）。
"""

BAD_SPEC = """\
技术领域
本实用新型涉及建筑施工领域。
背景技术
现有模板安装效率低。
发明内容
提供一种世界领先的模板组件。
具体实施方式
如权利要求1所述的模板，模板（1）与支撑件（2）通过螺栓连接，该连接方式达到极佳效果。
"""

UTILITY_METHOD_CLAIMS = """\
1. 一种板材，其特征在于，包括面板（1）和背板（2）。
2. 一种板材的制造方法，其特征在于，包括以下步骤：S1 备料；S2 热压；S3 裁切。
"""


def selfcheck():
    ok, fail = 0, []

    def check(cond, msg):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append(msg)

    rep = Report()
    lint_claims(BAD_CLAIMS, rep, "invention")
    lint_spec(BAD_SPEC, BAD_CLAIMS, rep)
    lint_abstract("一种世界领先的模板组件，" * 40, rep)
    hit = {i["rule"] for i in rep.items}

    for r in ["F01", "F02", "F03", "F04", "F05", "F07", "F08", "F10", "F11", "F12", "F13",
              "F14", "C01", "C02", "C03", "A01", "A02"]:
        check(r in hit, "反例未触发规则 %s（%s）" % (r, RULES[r][0]))

    # 实用新型方法权利要求检查
    rep2 = Report()
    lint_claims(UTILITY_METHOD_CLAIMS, rep2, "utility")
    check("F09" in {i["rule"] for i in rep2.items}, "反例未触发规则 F09（实用新型方法权利要求）")

    # 干净样例不得有 FAIL / WARN
    rep3 = Report()
    lint_claims(GOOD_CLAIMS, rep3, "invention")
    bad3 = [i for i in rep3.items if i["severity"] in ("FAIL", "WARN")]
    check(not bad3, "正例应当零 FAIL/WARN，实际：%s" % [(i["rule"], i["message"]) for i in bad3])

    # 正例结构断言
    claims = parse_claims(GOOD_CLAIMS)
    check(len(claims) == 4, "正例应解析出 4 项权利要求，实际 %d" % len(claims))
    check([c[0] for c in claims] == [1, 2, 3, 4], "正例编号应连续")
    _, alt, _ = parse_refs(claims[3][1])
    check(alt, "权4 应识别为择一引用")

    # 规则表完整性
    check(all(len(v) == 3 for v in RULES.values()), "规则表元数据缺项")
    check("F06" in RULES and "§24" in RULES["F06"][1], "F06 法条依据错误")
    check("§25" in RULES["F04"][1], "F04 法条依据错误")
    check("§23" not in RULES["F07"][1], "F07 依据应为细则§24（独权撰写格式），非§23")

    print("自检项通过：%d，失败：%d" % (ok, len(fail)))
    for f in fail:
        print("  [FAIL] %s" % f)
    if not fail:
        print("全部自检通过。")
    return 0 if not fail else 1


# ---------------------------------------------------------------- 主流程

def read_file(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def cmd_lint(args):
    rep = Report()
    claims_text = read_file(args.claims)
    lint_claims(claims_text, rep, args.type)
    if args.spec:
        lint_spec(read_file(args.spec), claims_text, rep)
    if args.abstract:
        lint_abstract(read_file(args.abstract), rep)

    body = render_md(rep) if args.format == "md" else render_text(rep)
    head = ("# 权利要求书缺陷清单\n\n" if args.format == "md" else
            "权利要求书缺陷清单\n" + "=" * 60 + "\n")
    tail = ("\n\n**统计**：FAIL %d / WARN %d / INFO %d\n" if args.format == "md" else
            "\n统计：FAIL %d / WARN %d / INFO %d\n")
    out = head + body + tail % (rep.count("FAIL"), rep.count("WARN"), rep.count("INFO"))

    if args.o:
        with open(args.o, "w", encoding="utf-8") as f:
            f.write(out)
        print("已写入 %s（FAIL %d / WARN %d / INFO %d）" %
              (args.o, rep.count("FAIL"), rep.count("WARN"), rep.count("INFO")))
    else:
        print(out)
    return 1 if rep.count("FAIL") else 0


def cmd_rules(args):
    print("| 规则 | 缺陷 | 法条依据 | 修改建议 |")
    print("|---|---|---|---|")
    for r in sorted(RULES):
        t, s, a = RULES[r]
        print("| %s | %s | %s | %s |" % (r, t, s, a))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="中国专利申请文件静态检查")
    sub = p.add_subparsers(dest="cmd")

    l = sub.add_parser("lint", help="检查权利要求书")
    l.add_argument("--claims", required=True, help="权利要求书文本文件")
    l.add_argument("--spec", help="说明书文本文件（术语一致性/引用语检查）")
    l.add_argument("--abstract", help="摘要文本文件")
    l.add_argument("--type", choices=["invention", "utility"], default="invention",
                   help="invention=发明（默认），utility=实用新型")
    l.add_argument("--format", choices=["text", "md"], default="text")
    l.add_argument("-o", help="输出文件路径（默认打印到标准输出）")
    l.set_defaults(func=cmd_lint)

    r = sub.add_parser("rules", help="打印规则表")
    r.set_defaults(func=cmd_rules)

    s = sub.add_parser("selfcheck", help="内置正反例自检")
    s.set_defaults(func=lambda a: selfcheck())

    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
