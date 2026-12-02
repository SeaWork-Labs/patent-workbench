# 专利全能工作台（patent-workbench）更新说明

## v1.1.0（2026-10-19）

### 一、本次更新概览

本次为**文档结构与易用性升级**，不改任何脚本代码、不改模块编号、不改命令行参数。

v1.0.0 的说明集中在「流程怎么走」，但缺少三样东西：资源在哪、照着做一遍长什么样、出问题怎么办。v1.1.0 把这三样补齐——把 SKILL.md 从一份「说明书」升级成「可核对、可照做、可自查」的操作手册。

一句话概括：**路径写死、清单列全、示例给全、报错给解法、问题有 FAQ。**

### 二、具体改了什么

**1. 路径绝对化 + 资源清单（新增 §0、§2）**

- 新增「§0 三个路径」表：给出 `SKILL_DIR`（技能根目录）、`PY`（本机 Python）、`案件目录` 的本机绝对路径，并附两条定位命令（`dir /s /b` 找技能、`where python` 找解释器），技能装到别处也能立刻定位。
- 明确禁止用裸 `python`，统一用 venv 绝对路径，避免版本串味。
- 新增「§2 资源清单」：逐个列出 **14 个脚本**（含用途、第三方依赖、零依赖标记）、**8 份方法论文档**、**9 份模板文件**，并给出三条 `dir /b` 一键自检命令，随时可核对文件是否齐全。
- 全文所有 `references/`、`scripts/`、`assets/` 引用统一加显式子目录前缀。

**2. 30 秒上手 + 端到端示例（新增 §1、§7）**

- §1「30 秒上手」：建目录 → 查路由表选模块 → 复制即跑，三步起步；末尾给「最短判断」（只有想法走 M1→M2，材料齐走 M3→M6，收到通知书走 M5）。
- §7 端到端示例：以「高速线材精轧区轧制工艺」为例，给出交底书→权项→核稿→交付的七步命令链，并列出交付目录里每个产出物是什么（正文 md/docx、质检报告、修订记录、待确认清单），第一次用就知道做出来长什么样。

**3. 故障速查表 + 续跑规则（新增 §8）**

- 11 类常见报错逐条给「现象 → 原因 → 动作」：缺 python-docx / mammoth / pypdf / olefile、路径找不到、中文乱码、`UnicodeDecodeError`、`disclosure_check` 退出码 1、`tc_verify` FAIL、`tc_case.py` SyntaxError 等。
- 装包命令统一改清华源（默认源会卡死），一次给全：`pip install -i https://pypi.tuna.tsinghua.edu.cn/simple python-docx mammoth pypdf olefile`。
- 新增四条续跑规则：脚本幂等可反复重跑、产出按时间戳命名不覆盖旧稿、哪个模块失败就从哪个模块续跑（不必回到 M1）、先跑 `patent_cli.py selfcheck` 确认技能本体完好。

**4. FAQ 与反模式（新增 §9 + 新文件）**

- SKILL.md §9 内置精简 10 条：能否保证授权、材料不全怎么办、资料会不会外传、检索结论效力、不会命令行怎么办、修改会不会超范围、旧细则条号能否直引、实施例与参数怎么定、怎么出 Word 修订版、多模块怎么串。
- 附反模式 8 条（编造专利号/法条/数据、承诺授权率、修改无出处、AI 生成实验数据、代递交、引旧条号、覆盖旧稿、FAIL 仍交付）。
- 新增 `references/faq-and-antipatterns.md` 完整版：13 问详细答法 + 12 条反模式对照表（禁止 / 为什么错 / 正确做法）+ 完整报错处理表 + 边界声明。

**5. 路径与依赖规范化**

- 所有脚本命令改为「`set PY=` / `set SKILL_DIR=` + 全路径调用」的形式，复制即跑，不再因工作目录不同而失败。
- 依赖分级表补全：明确哪些脚本零第三方依赖，哪些需要 python-docx / mammoth / olefile / pypdf。
- 模块路由表新增「跳过规则」：材料已齐全可直接从 M3 起步，只答 OA 不必回头跑 M1/M2。
- frontmatter 补充触发词：驳回、技术交底、修订模式、独权从权等。
- 交付前总自检新增一项：脚本质检无 FAIL（`tc_verify` / lint）。

### 三、文件变动清单

| 文件 | 变动 |
|---|---|
| `SKILL.md` | 重写。9951 → 20559 字符；version 1.0.0 → **1.1.0**；章节由 8 节扩为 13 节（新增 §0 三路径、§1 30 秒上手、§2 资源清单、§7 端到端示例、§8 故障速查、§9 FAQ） |
| `references/faq-and-antipatterns.md` | **新增**。FAQ 完整版（13 问）+ 反模式清单（12 条）+ 报错处理完整版 + 边界声明 |
| `CHANGELOG.md` | **新增**。本文件 |
| 14 个脚本 / 8 份方法论 / 9 份模板 | 未改动，仅更新引用路径写法 |

> 说明：包内 `references/` 共 9 份 = 原有 8 份方法论 + 本次新增 1 份 FAQ；`assets/` 9 份、`scripts/` 14 个均与 v1.0.0 一致。

### 四、保持不变（保证兼容）

1. **模块编号与路由不变**：M1-M8 八条路由照旧，旧案件目录可直接续用；
2. **脚本命令行参数不变**：v1.0.0 的调用方式继续可用，只是建议改用绝对路径；
3. **七条硬红线原文保留**：禁编造 / 法条口径 / 不承诺授权 / 材料保密 / 不超范围 / 不代提交 / AI 身份。

### 五、校验结果

- 路径引用校验：脚本扫描 SKILL.md 内 **22 处资源引用，缺失 0**，全部落到真实文件；
- 本体自检：`patent_cli.py selfcheck` 实跑 **通过 26，失败 0**；
- 打包校验：`quick_validate.py` 校验通过后出包；zip 内 34 个文件，CRC 校验通过。

### 六、升级方式

1. 解压 `patent-workbench-v1.1.0.zip`，将 `patent-workbench/` 整个目录放到技能目录 `C:\Users\Administrator\.workbuddy\skills\` 下（建议先备份原目录）；
2. 跑一次自检确认完好：

```bat
C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe "C:\Users\Administrator\.workbuddy\skills\patent-workbench\scripts\patent_cli.py" selfcheck
```

应输出「自检项通过：26，失败：0」。

> v1.0.0 原始 SKILL.md 已备份至 `C:\Users\Administrator\.workbuddy\skills\_backups\patent-workbench_SKILL_备份_20261019.md`，未被覆盖。
