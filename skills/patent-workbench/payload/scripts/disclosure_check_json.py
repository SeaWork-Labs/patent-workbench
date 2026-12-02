#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交底书 JSON 硬校验：缺项 exit 1，通过打印加分提示。

用法：
    python3 disclosure_check.py <disclosure.json>

JSON 结构示例见 references/disclosure-template.md。
"""
import json
import re
import sys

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

NUM_RE = re.compile(r"\d+(\.\d+)?\s*(%|ms|s|MB|GB|QPS|TPS|倍|x|X|毫秒|秒|分|小时)?")


def fail(errors):
    print("交底书校验未通过：")
    for e in errors:
        print(f"  - {e}")
    print("请补齐缺项后再交付。")
    sys.exit(1)


def main():
    if len(sys.argv) != 2:
        print("用法：python3 disclosure_check.py <disclosure.json>")
        sys.exit(2)
    path = sys.argv[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        fail([f"文件不存在：{path}"])
    except json.JSONDecodeError as e:
        fail([f"JSON 解析失败：{e}"])

    errors = []
    warnings = []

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

    embodiments = data.get("embodiments", [])
    if isinstance(embodiments, list) and len(embodiments) == 0 and "embodiments" not in [e.split("：")[-1] for e in errors]:
        pass  # 已在必填检查中报错

    if errors:
        fail(errors)

    print("交底书校验通过：三要素齐全，必填章节完整。")
    for w in warnings:
        print(f"加分提示：{w}")
    sys.exit(0)


if __name__ == "__main__":
    main()
