# GitHub 发布文件清单（M7 提交版）

> 按 .gitignore 规则自动计算，与 scripts/security_scan.py、暂存区实际文件三方一致。
> 状态：ForgeFlow 上游（126 文件）已排除；等待用户最终确认后 push，仓库保持 Private。

## 一、统计概览

| 目录 | 文件数 | 内容 |
|---|---:|---|
| (root) | 6 | README / LICENSE / gitignore / Dashboard / 采购分析报告 |
| .workbuddy | 1 | Skill 定义（SKILL.md） |
| config | 1 | 评分权重配置 |
| data | 12 | 模拟数据 + 评测样本 |
| docs | 24 | PRD/方案/阶段报告/测试报告/演示说明/发布清单/发布指南/验收报告/安全检查结果/M7发布准备 |
| knowledge_base | 4 | 本地采购知识库（模拟规则） |
| prompts | 4 | 4 个中文 Prompt 模板 |
| runs | 48 | 真实运行结果与证据（含扫描结果） |
| scripts | 10 | 运行与评测脚本（含安全扫描脚本） |
| src | 8 | 核心代码模块 |
| tests | 3 | 单元测试 |
| **合计** | **121** | 将提交（与暂存区、安全扫描一致） |

## 二、明确排除（不上传）

| 路径 | 原因 |
|---|---|
| ForgeFlow/ （126 文件） | 上游完整克隆，只读参考；MIT 来源见根目录 LICENSE 与 docs/ATTRIBUTION.md |
| ForgeFlow/.git | 上游版本历史，避免嵌套仓库 |
| data/procurement.db 及 *.db-wal/*.db-shm/*.db-journal | 二进制数据库及日志，可由 data/mock + scripts 重建 |
| .env / .env.* / *.env | 环境变量与密钥文件，防止 API Key / Token 泄露（.env.example 例外保留） |
| *.log / tmp/ / temp/ / *.tmp / *.swp / *.bak | 日志与临时文件 |
| __pycache__/ / *.pyc / *.pyo / *.egg-info | Python 缓存 |
| .workbuddy/memory/ / .workbuddy/tmp/ | WorkBuddy 内部记忆与临时 |
| .DS_Store / Thumbs.db | 操作系统临时文件 |

## 三、逐文件清单（121 个）

- .gitignore
- .workbuddy/skills/ai-procurement/SKILL.md
- Dashboard.html
- LICENSE
- README.md
- config/weights.json
- data/eval/bad_cases.json
- data/eval/formats/quote_lingyue.txt
- data/eval/formats/quote_nonstandard.txt
- data/eval/formats/quote_shengda.eml
- data/eval/formats/quote_shengda.txt
- data/eval/golden_answers.json
- data/eval/independent_samples.json
- data/eval/m3_test_cases.json
- data/mock/报价_东莞聆悦科技.md
- data/mock/报价_宁波音科的.md
- data/mock/报价_深圳声达电子.md
- data/mock/采购需求_500无线蓝牙耳机.md
- docs/ATTRIBUTION.md
- docs/GitHub_发布操作指南.md
- docs/GitHub_发布文件清单.md
- docs/M1_设计决策记录.md
- docs/M1阶段报告.html
- docs/M2阶段报告.html
- docs/M3_设计决策记录.md
- docs/M3阶段报告.html
- docs/M4.1_设计决策记录.md
- docs/M4.1阶段报告.html
- docs/M4.2_设计决策记录.md
- docs/M4.2阶段报告.html
- docs/M4_设计决策记录.md
- docs/M4阶段报告.html
- docs/M5_测试报告.md
- docs/M5_演示说明.md
- docs/M5阶段报告.html
- docs/M6_最终发布安全检查结果.html
- docs/M6_最终验收报告.html
- docs/M7_GitHub发布准备.html
- docs/PRD.md
- docs/workflow_architecture.svg
- docs/二次开发方案.md
- docs/第二阶段报告.html
- knowledge_base/人工审核规则.md
- knowledge_base/供应商评估标准.md
- knowledge_base/采购业务流程.md
- knowledge_base/风险分类规则.md
- prompts/quote_extract.md
- prompts/report_write.md
- prompts/requirement_extract.md
- prompts/risk_identify.md
- runs/ai_json/quote_lingyue.json
- runs/ai_json/quote_shengda.json
- runs/ai_json/quote_yingkedi.json
- runs/ai_json/report_draft.json
- runs/ai_json/requirement.json
- runs/ai_raw/quote_lingyue.json
- runs/ai_raw/quote_shengda.json
- runs/ai_raw/quote_yingkedi.json
- runs/ai_raw/report_draft.json
- runs/ai_raw/requirement.json
- runs/ai_raw/risk_raw.json
- runs/independent/eval_result.json
- runs/independent/quote_lingyue.json
- runs/independent/quote_shengda.json
- runs/independent/quote_yingkedi.json
- runs/independent/raw_output.txt
- runs/independent/requirement.json
- runs/independent_v2/eval_result.json
- runs/independent_v2/notice.json
- runs/independent_v2/quote_lingyue.json
- runs/independent_v2/quote_shengda.json
- runs/independent_v2/quote_yingkedi.json
- runs/independent_v2/requirement.json
- runs/m2_demo_output.json
- runs/m3_cases/quote_nonstandard.json
- runs/m3_eval_result.json
- runs/m3_failure_log.md
- runs/m4/audit_context.json
- runs/m4/comparison.json
- runs/m4/failure_log.md
- runs/m4/final.json
- runs/m4/m4.1_failure_log.md
- runs/m4/report_draft.json
- runs/m4/result.json
- runs/m4/risks.json
- runs/m4/scores.json
- runs/m5/badcase_results.json
- runs/m5/failure_log.md
- runs/m5/skill_orchestration.json
- runs/m6/security_scan_result.json
- runs/report_draft.md
- runs/review.json
- runs/review_history.jsonl
- runs/risks.json
- runs/validation/quote_lingyue.json
- runs/validation/quote_shengda.json
- runs/validation/quote_yingkedi.json
- runs/validation/requirement.json
- scripts/build_m4_outputs.py
- scripts/check_independent_normalized.py
- scripts/check_m3_results.py
- scripts/regen_report_m42.py
- scripts/run_badcase_tests.py
- scripts/run_m2_demo.py
- scripts/run_m3_validation.py
- scripts/run_m4.py
- scripts/scan_staged.py
- scripts/security_scan.py
- src/procurement/__init__.py
- src/procurement/models.py
- src/procurement/normalize.py
- src/procurement/parse_files.py
- src/procurement/scoring.py
- src/procurement/store.py
- src/procurement/validate.py
- src/procurement/weights.py
- tests/test_m2.py
- tests/test_m4.py
- tests/test_m5.py
- 采购分析报告.html
- 采购分析报告.md

## 四、发布前最终检查（已执行，全部通过）

- 暂存区 blob 安全扫描：scripts/scan_staged.py → runs/m6/staged_scan_result.json，121 文件 0 发现
- 无 API Key / Token / Secret / 账号密码；提交身份为 noreply
- 无个人信息、无本地绝对路径（已清理）
- 无 WorkBuddy 内部数据落地（排除规则本身不计入泄露）
- LICENSE / ATTRIBUTION.md / README 三处 MIT 来源声明一致
- 仓库描述用「AI 多角色协作工作流」，不夸大技术实现
- ForgeFlow 上游、数据库、缓存、内部会话数据均未暂存；SKILL.md 已保留