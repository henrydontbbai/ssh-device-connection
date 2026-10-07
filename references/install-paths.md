# 安装路径映射 INSTALL PATHS（适配层）

> 事实取值截至 2026-10-05。文档说法与本机实证冲突时以本机实证为准并显式标注；查不到的写「未验证」。

## 用户级技能目录

| 平台 | 用户级技能目录 | 文件形态 | 本机实证 |
|---|---|---|---|
| codex | `$CODEX_HOME/skills`（实证 = `~/.codex/skills`）；文档另列 `$HOME/.agents/skills` | `<name>/SKILL.md` + 可选 `agents/openai.yaml` | ✅ `~/.codex/skills` |
| opencode | `~/.config/opencode/skills`；兼容 `~/.claude/skills`、`~/.agents/skills` | `<name>/SKILL.md` 或根级 `<name>.md` | ✅ `~/.config/opencode/skills` |
| Claude Code | `~/.claude/skills`（Personal） | `<name>/SKILL.md` | ❌ 本机未安装（**无本机实证**） |
| WorkBuddy | `~/.workbuddy/skills` | `<name>/SKILL.md` | ✅ `~/.workbuddy/skills` |
| DeepSeek Harness (dsh) | `$DSH_HOME/skills`（默认 `~/.dsh/skills`，rank 400）；另 `~/.agents/skills`（rank 500） | `<name>/SKILL.md` 或 `<name>.md`（**不支持嵌套递归发现**） | ✅ `~/.dsh/skills` |

## 项目级技能目录

| 平台 | 项目级技能目录 | 备注 |
|---|---|---|
| codex | `$CWD/.agents/skills` 向上至 repo root | repo 级 = `$REPO_ROOT/.agents/skills`；admin = `/etc/codex/skills` |
| opencode | `.opencode/skills`（向上至 git root）；兼容 `.claude/skills`、`.agents/skills` | V2 可用 `skills` 配置数组加任意目录 / HTTP catalog |
| Claude Code | `.claude/skills`、`<subdir>/.claude/skills` | 可提交共享；plugin = `<plugin>/skills/<name>/SKILL.md` |
| WorkBuddy | **未验证** | 官方未公开项目级技能路径 |
| DeepSeek Harness (dsh) | `<root>/.dsh/skills`（rank 100）、`<root>/.agents/skills`（rank 200） | project 根 = 最近含 `.git` 祖先 |

## 本机已安装位置（本次同步范围）

| 平台 | 路径 | 同步前状态 |
|---|---|---|
| WorkBuddy（主版 / 唯一事实源） | `~/.workbuddy/skills/ssh-device-connection/` | 190 行，md5 `c1126eee`（最新） |
| codex | `~/.codex/skills/ssh-device-connection/` | 130 行，md5 `b0efc3c2`（落后） |
| opencode | `~/.config/opencode/skills/ssh-device-connection/` | 130 行，md5 `b0efc3c2`（落后） |
| DeepSeek Harness (dsh) | `~/.dsh/skills/ssh-device-connection/` | 130 行，md5 `b0efc3c2`（落后） |

## 安装方式

将 `ssh-device-connection/` 整个目录复制到目标平台的用户级技能目录下即可。核心区（`SKILL.md`、`references/contract.md`）**不修改任何字节**；平台差异由本目录下适配文件与 `agents/openai.yaml` 表达。

> 本次交付**不提供**自动组装 / 安装脚本（用户裁决：单源核心 + 薄适配层，不写自动组装/安装脚本）。上表即为手工安装的路径映射。

## 未知字段容忍度

| 平台 | 未知 frontmatter 字段 / 未知文件 |
|---|---|
| codex / opencode / WorkBuddy / dsh | 忽略（无害） |
| Claude Code | **分发路径（claude.ai 上传 / Skills API / `package_skill.py`）对未知字段硬报错** → 核心 frontmatter 严格收敛到规范子集 |
