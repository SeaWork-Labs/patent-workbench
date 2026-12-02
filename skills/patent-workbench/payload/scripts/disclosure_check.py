#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交底书硬校验：支持 JSON 与 Markdown 两种输入，缺项 exit 1。

用法：
    python disclosure_check.py <disclosure.json 或 disclosure.md>

- JSON 模式：校验 9 个必填字段、三要素实质内容、技术效果含可量化描述。
- Markdown 模式：校验八节结构齐全、发明名称 <=25 字、摘要 <=300 字、
  技术效果含数字+单位、至少一个实施例、无占位符残留（{{...}}/【待补】提示级）。

Markdown 章节识别采用关键词模糊匹配（见 SECTIONS），适配不同写法。
"""
import json
import re
import sys
from pathlib import Path

REQUIRED_TOP = [
    "invention_title",
    "technical_field",
    "background",
    "technical_problem",
    "technical_solution",
    "technical_effects",
    "embodiments",
    "drawings_notes",
    "alternatives",
]

SAN_YAOSU = ["technical_problem", "technical_solution", "technical_effects"]

NUM_RE = re.compile(r"\d+(\.\d+)?\s*(%|ms|s|MB|GB|QPS|TPS|倍|x|X|毫秒|秒|分|小时|dB|℃|mm|cm|m|kg|MPa|rpm)?")

# Markdown 八节结构：每节给多个候选标题关键词（命中其一即算该节存在）
MD_SECTIONS = {
    "发明名称": ["发明名称", "发明创造名称", "名称"],
    "技术领域": ["技术领域"],
    "背景技术": ["背景技术", "现有技术", "背景技术及现有技术"],
    "技术问题": ["技术问题", "要解决的技术问题", "现有技术存在的缺陷", "缺陷"],
    "技术方案": ["技术方案", "发明内容", "具体的技术方案", "技术方案的详细描述"],
    "有益效果": ["有益效果", "优点", "技术效果", "相比现有技术的优点"],
    "实施方式": ["具体实施方式", "实施方式", "实施例"],
    "附图说明": ["附图说明", "附图"],
    "保护点": ["技术关键点", "欲保护点", "保护点", "拟保护点"],
}

PLACEHOLDER_RE = re.compile(r"\{\{[^}]{1,40}\}\}|【待补[^】]{0,30}】")


def fail(errors, mode):
    print(f"交底书校验未通过（{mode} 模式）：")
    for e in errors:
        print(f"  - {e}")
    print("请补齐缺项后再交付。")
    sys.exit(1)


def check_json(data):
    errors, warnings = [], []
    for field in REQUIRED_TOP:
        val = data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and not val):
            errors.append(f"必填字段缺失或为空：{field}")
    for field in SAN_YAOSU:
        val = data.get(field, "")
        text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
        if len(text.strip()) < 10:
            errors.append(f"三要素字段过短（<10字），请补充实质内容：{field}")
    effects = data.get("technical_effects", "")
    effects_text = effects if isinstance(effects, str) else json.dumps(effects, ensure_ascii=False)
    if not errors and not NUM_RE.search(effects_text):
        warnings.append("技术效果未发现可量化描述（数字+单位），建议补充指标与测试条件以增强说服力")
    return errors, warnings


def extract_headings(text):
    """抽取 Markdown 标题行（# 开头）与加粗行，返回 (原始标题, 去标记小写) 列表。"""
    heads = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            heads.append(re.sub(r"^#+\s*", "", s))
        elif s.startswith("**") and s.endswith("**") and len(s) < 60:
            heads.append(s.strip("*"))
    return heads


def check_markdown(text):
    errors, warnings = [], []
    heads = extract_headings(text)
    head_blob = "\n".join(heads)

    # 1) 八节结构（技术领域/附图说明/保护点允许缺失时降级为警告）
    optional = {"附图说明": "无附图时需在文中说明理由", "保护点": "建议补充，便于布局"}
    for sec, keys in MD_SECTIONS.items():
        if not any(k in head_blob for k in keys):
            msg = f"缺少章节：{sec}（标题需含以下之一：{' / '.join(keys[:3])}）"
            if sec in optional:
                warnings.append(msg + f"（{optional[sec]}）")
            else:
                errors.append(msg)

    # 2) 发明名称 <=25 字
    m = re.search(r"^#+\s*(?:发明(?:创造)?名称)[：:\s]*(.+)$", text, re.M)
    if m:
        name = m.group(1).strip().strip("*").strip()
        if len(name) > 25:
            errors.append(f"发明名称超长（{len(name)}>25 字）：{name}")
        if not name.startswith("一种"):
            warnings.append(f"发明名称建议以「一种」开头：{name}")

    # 3) 摘要 <=300 字（去空白）
    m = re.search(r"^#+\s*(?:说明书)?摘要\s*\n+(.+?)(?=\n#+\s|\Z)", text, re.M | re.S)
    if m:
        abstract = re.sub(r"\s", "", m.group(1))
        if len(abstract) > 300:
            errors.append(f"摘要超长（{len(abstract)}>300 字）")
    else:
        warnings.append("未找到摘要章节（申请文件需要；纯交底书可忽略）")

    # 4) 技术效果含数字+单位
    m = re.search(r"^#+\s*(?:有益效果|优点|技术效果)[^\n]*\n+(.+?)(?=\n#+\s|\Z)", text, re.M | re.S)
    if m and not NUM_RE.search(m.group(1)):
        warnings.append("有益效果章节未发现数字+单位，建议补充可验证指标")

    # 5) 至少一个实施例
    if not re.search(r"实施例\s*[一二三四1-9]|实施例一", text):
        errors.append("未找到具体实施例（至少一个端到端可实施的例子）")

    # 6) 占位符残留
    hits = PLACEHOLDER_RE.findall(text)
    if hits:
        warnings.append(f"发现 {len(hits)} 处占位符/待补标记（交付前需确认或集中到文末待确认清单）：如 {hits[:3]}")

    return errors, warnings


def main():
    if len(sys.argv) != 2:
        print("用法：python disclosure_check.py <disclosure.json 或 disclosure.md>")
        sys.exit(2)
    path = Path(sys.argv[1])
    if not path.is_file():
        fail([f"文件不存在：{path}"], "未知")

    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            fail([f"JSON 解析失败：{e}"], "JSON")
        errors, warnings = check_json(data)
        mode = "JSON"
    else:
        errors, warnings = check_markdown(path.read_text(encoding="utf-8"))
        mode = "Markdown"

    if errors:
        fail(errors, mode)
    print(f"交底书校验通过（{mode} 模式）：结构齐全，必填章节完整。")
    for w in warnings:
        print(f"提示：{w}")
    sys.exit(0)


if __name__ == "__main__":
    main()
