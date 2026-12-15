# AI 智能采购管理与风险评估系统

**AI Procurement Management Agent** · 基于开源项目 ForgeFlow 二次开发的个人项目

> 面向消费电子采购场景（500 个无线蓝牙耳机），把非结构化的中文采购需求与多家供应商报价，转化为**结构化比价、五维供应商评分、9 类采购风险识别、可追溯的采购报告与可视化决策看板**。核心设计是「AI 做语义理解，Python 做确定性计算」，金额/评分/阈值全部可复现、有原文证据支撑。

> **声明**：本项目为个人学习与求职展示作品，基于 ForgeFlow 二次开发；全部使用**模拟数据**，不连接真实邮箱、不发送邮件、不执行真实采购、不调用外部付费 API。

### 核心成果摘要

| 维度 | 成果 |
|---|---|
| 采购分析 | 1 份中文需求 → 结构化字段；3 家供应商报价 → 单价/MOQ/交期/付款/质量/资质抽取，保留原文证据 |
| 比价与评分 | 成本基准 ¥228；五维评分最终得分 95.88 / 48.12 / 66.95（成本35/质量25/交付20/付款10/资质10） |
| 风险识别 | 覆盖 R-01～R-09 共 9 类风险，当前识别 14 条（严重 6 条），含价格异常、MOQ、替代料、提示词注入、原产国与关税 |
| 推荐结论 | 暂无可自动推荐供应商（保守处理，严重风险与待确认字段不自动放行） |
| 质量验证 | 42 个单元测试通过、9 类 Bad Case 全覆盖；100% 准确率仅适用于当前模拟样本（详见第五节口径说明） |
| 工程实现 | Python 标准库零第三方依赖、SQLite 落地、静态 HTML Dashboard，AI 与 Python 职责分离、结果可追溯 |

---

## 一、成果展示

> 以下截图是**基于模拟业务数据的实际程序运行结果，非手工制作的示意图**（Chrome headless 打开 `Dashboard.html` / `采购分析报告.html` 渲染生成）。

**可视化决策看板**

![采购管理 Dashboard](assets/dashboard.png)

**采购分析报告**

![采购分析报告](assets/report.png)

**WorkBuddy Skill 工作流设计（四 AI 角色）**（展示 AI / Skill / Prompt / 知识库 / Python / SQLite / Dashboard / 人工审核的关系；四角色为 Prompt 分工，非独立多 Agent，也非已验证的全自动编排）

![WorkBuddy Skill 工作流设计（四 AI 角色）](docs/workflow_architecture.svg)

> 关于链接：以上截图对应的交互版是仓库源文件 [Dashboard.html](Dashboard.html) 与 [采购分析报告.html](采购分析报告.html)（在 GitHub 上点击查看源码；下载到本地用浏览器打开即为可交互看板）。本项目**未部署在线演示站点**，GitHub 链接均为源文件链接，不是在线演示链接。

## 二、业务价值与 AI 应用

| 能力 | 业务价值 | 实现方式 |
|---|---|---|
| 采购需求分析 | 把中文需求转成结构化字段，缺字段标 `null` 不编造 | AI（requirement_extract）语义抽取 |
| 供应商报价提取 | 从报价中抽取单价/MOQ/交期/付款/COO/质量/资质，保留原文证据 | AI（quote_extract）语义抽取 |
| 多供应商比价 | 对齐需求数量金额、实际最低采购金额、超量金额、预算比例 | Python 确定性计算 |
| 供应商评估 | 成本35/质量25/交付20/付款10/资质10 五维评分 + 风险扣分 | Python 规则 + 可配置权重 |
| 风险管理 | 覆盖 R-01～R-09 共 9 类风险（含价格异常、MOQ、替代料、提示词注入、原产国与关税等） | AI 语义解释 + Python 确定性规则 |
| 报告与看板 | 7 章节中文报告 + 蓝白企业风静态 Dashboard，无外部 CDN | AI 报告初稿 + Python 生成 HTML |
| 人工审核 | 模拟审核，JSON + SQLite + 历史三处留痕，不自动批准 | 脚本写入，静态页不直写库 |

**AI 与 Python 分工**：四个 AI 角色（需求分析、报价分析、风险分析、报告生成）是**同一 Skill 内的 Prompt 角色分工**，不是独立多 Agent；比价、评分、风险判定、入库与看板由 Python 标准库确定性完成。详见 `runs/m5/skill_orchestration.json`。

## 三、技术栈与运行

- **Python 3.11+ 标准库**：`json` / `sqlite3` / `re` / `unittest` / `html`，**零第三方依赖**
- **WorkBuddy Skill + 内置 AI 模型**：AI 语义抽取与报告初稿，不调用外部付费 API
- **静态前端**：原生 HTML / CSS / SVG，无外部图表库或 CDN
- **数据**：模拟 `.md` 需求与报价 + SQLite 本地库

```bash
# 运行（项目根目录，Python 3.11+）
python scripts/run_m2_demo.py          # 解析模拟数据入库
python scripts/run_m3_validation.py    # 校验 AI 抽取结果
python scripts/run_m4.py               # 比价 → 评分 → 风险 → 排序
python scripts/build_m4_outputs.py     # 生成报告与 Dashboard
# 浏览器打开 Dashboard.html 与 采购分析报告.html
```

## 四、目录结构（与 Git 实际跟踪文件一致）

```
ai-procurement-agent/
├── src/procurement/         # 核心代码（8 个模块：models/parse_files/normalize/validate/scoring/weights/store 等）
├── prompts/                 # 4 个中文 Prompt 模板
├── knowledge_base/          # 4 份本地采购知识库（模拟业务规则）
├── config/weights.json      # 可配置评分权重（校验总和 100、无负权重）
├── data/mock/               # 模拟需求 + 3 家供应商报价（4 文件）
├── data/eval/               # 标准答案 / Bad Case / 独立样本（8 文件）
├── scripts/                 # 运行与评测脚本（10 个，含安全扫描）
├── tests/                   # 42 个单元测试（3 个测试文件）
├── docs/                    # PRD、方案、阶段报告、测试报告、演示说明、来源声明（24 文件）
├── runs/                    # 各阶段真实运行结果与证据（48 文件）
├── assets/                  # 真实运行截图（Dashboard / 报告）
├── .workbuddy/skills/       # AI 采购 Skill 定义（SKILL.md）
├── Dashboard.html           # 可视化看板
├── 采购分析报告.md / .html  # 采购报告
├── LICENSE / README.md
└── docs/ATTRIBUTION.md      # 上游 MIT 来源声明

说明：上游 ForgeFlow 原始克隆仅作本地只读参考，未上传至本仓库（见来源声明）。
```

## 五、测试结果（真实运行）

```bash
python -m unittest discover -s tests -v        # 42 个单元测试
python scripts/check_m3_results.py             # AI 抽取评测
python scripts/check_independent_normalized.py # 独立抽取归一化评测
python scripts/run_badcase_tests.py            # 9 类 Bad Case 全覆盖
```

| 项目 | 结果 |
|---|---|
| 单元测试 | 42/42 通过 |
| AI 抽取字段准确率 | 100%（55/55） |
| JSON 校验通过率 | 100% |
| 独立抽取评测 | 100%（55/55） |
| Bad Case 覆盖 | 9/9 = 100% |

> **准确率口径说明**：上述 100% 仅针对**当前内置的模拟测试样本与既定 Bad Case 集**，不代表真实生产环境或未知数据上的准确率。真实场景需扩充样本、持续做 Bad Case 驱动优化。

## 六、当前运行结果（真实计算）

- 成本基准单价：¥228（来自**通过「推荐资格」校验**的深圳声达；该资格仅表示可进入成本基准计算，不等同于最终推荐）
- 五维评分最终得分：深圳声达 95.88 / 东莞聆悦 48.12 / 宁波音科的 66.95
- 风险：14 条，其中严重风险 6 条
- **三者关系**：①「强制要求满足」=数据校验层通过；②「推荐资格」=可用于成本基准与评分；③「最终可推荐状态」=综合风险扣分与人工复核后的结论。深圳声达满足①②，但因报价有效期待确认，③为「待人工复核」。
- 最终推荐结论：**暂无可自动推荐供应商**（三家报价有效期均待确认，保守处理）
- 人工审核：`need_more_info`（模拟审核，不具真实审批效力）

## 七、与 ForgeFlow 上游的区别

| 维度 | ForgeFlow（上游） | 本项目（二次开发） |
|---|---|---|
| 定位 | 邮件驱动的采购报价 Agent | 中文采购分析与风险评估学习项目 |
| 模型 | 硬编码 Anthropic API | WorkBuddy 内置模型 + Python 标准库 |
| 依赖 | anthropic SDK、Next.js 等 | 零第三方依赖 |
| 数据 | 邮件样例 | 全模拟数据，不连邮箱 |
| 语言 | 英文为主 | 全中文 |
| 评分 | 无 | 五维评分 + 风险扣分 + 推荐排序 |
| 展示 | Next.js 前端 | 单文件静态 HTML Dashboard |

本项目保留 ForgeFlow 的 MIT 许可证与来源声明，详见 [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md) 与 [`LICENSE`](LICENSE)。

## 八、已知限制

1. 四个 AI 角色是同一 Skill 内的 Prompt 角色分工，不是独立多 Agent，也不是已验证的 Skill 全自动编排（`runs/m5/skill_orchestration.json`）。
2. 人工审核为模拟流程，静态 Dashboard 不直接写入 SQLite。
3. 演示数据规模较小（1 份需求 + 3 份报价），真实场景需扩充样本与规则。
4. 测试准确率仅适用于当前样本，不代表生产环境。

## 九、许可证与来源

- 上游：[JayleeBot/ForgeFlow](https://github.com/JayleeBot/ForgeFlow)，MIT License，Copyright (c) 2026 JayleeBot
- 本项目二次开发部分遵循相同开源精神，保留上游版权与许可声明
- 仅用于学习与展示，不代表任何真实企业标准

---

*最后更新：2026-12-15 · M7.2 作品集优化版（v1.0.0 预发布）*
