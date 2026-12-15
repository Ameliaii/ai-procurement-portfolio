# GitHub 发布操作指南（待用户确认后执行）

> 本指南仅描述操作，**M6 阶段未执行任何 git init / commit / push，仓库未公开**。
> 以下步骤在用户最终确认后，由用户或经用户授权的会话执行。

## 0. 发布前状态（M6 已完成）

- 项目根目录目前**尚无 `.git`**（未初始化）。
- `.gitignore` 已创建：排除 ForgeFlow 上游、数据库、缓存、内部记忆。
- `LICENSE` 已创建：含上游 MIT 版权与来源声明。
- 发布文件清单：`docs/GitHub_发布文件清单.md`（114 个文件）。
- 安全检查已通过：无 API Key、无个人信息、无本地绝对路径。

## 1. 推荐的仓库信息

- 仓库地址（用户已创建）：`https://github.com/Ameliaii/ai-procurement-assistant.git`
- 描述建议：`基于 AI 多角色协作工作流的智能采购管理与风险评估系统（WorkBuddy Skill + Python 标准库，零第三方依赖）`
- 说明：使用「AI 多角色协作工作流」而非「多智能体 / 多 Agent」，如实反映当前是同一 Skill 内的 Prompt 角色分工，避免夸大技术实现。
- 可见性：**Private（按用户要求保持私有，不公开）**
- License：MIT（与上游 ForgeFlow 一致）

## 2. 本地初始化与首次提交（在项目根目录执行）

```bash
cd <项目根目录路径>

# 1) 初始化仓库
git init

# 2) 绑定远程（用户已创建的私有仓库）
git remote add origin https://github.com/Ameliaii/ai-procurement-assistant.git

# 3) 设置主分支名
git branch -M main

# 4) 确认将上传的文件（应不含 ForgeFlow/ 与 data/*.db）
git status

# 5) 暂存全部（.gitignore 会自动过滤）
git add .

# 6) 再次确认没有误加上游（关键：输出中不应出现 ForgeFlow/ 下的文件）
git status --short | grep ForgeFlow    # 期望：无输出

# 7) 提交
git commit -m "Initial release: AI Procurement Management Agent (M0-M7)"

# 8) 推送（GitHub 身份验证由用户在浏览器完成；推送前确认仓库为 Private）
git push -u origin main
```

## 3. 推送后必须复核（避免误传上游）

1. 打开 GitHub 仓库页面，确认文件树中**没有 `ForgeFlow/` 目录**。
2. 确认仓库根目录有 `README.md`、`LICENSE`、`Dashboard.html`。
3. 确认没有 `procurement.db`、`.pyc` 等被上传。
4. 确认 README 中的项目介绍、技术边界表述准确。

## 4. 如果发现误传 ForgeFlow 上游

```bash
# 从暂存区移除（若尚未 push）
git rm -r --cached ForgeFlow
git commit -m "chore: remove upstream ForgeFlow clone from tracking"
# .gitignore 已包含 ForgeFlow/，之后不会再被跟踪
```

## 5. 发布后的简历/面试使用建议

- README 的「快速运行」章节可直接给面试官演示。
- `docs/M5_演示说明.md` 提供 5 分钟演示流程与三个技术讲解点。
- `Dashboard.html` 可直接用浏览器打开，无需服务器。
- 强调真实边界：四角色是 Prompt 分工、审核为模拟、零外部 API 成本。

## 6. 本指南未执行的操作（明确）

- 未执行 `git init` / `git add` / `git commit` / `git push`
- 未创建或公开任何远程仓库
- 未修改 ForgeFlow 上游源码或其 `.git`
- 未购买或调用任何外部 API
- 未安装任何第三方依赖

**等待用户最终确认后再执行第 2、3 节。**
