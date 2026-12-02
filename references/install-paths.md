# 安装路径映射 INSTALL PATHS（适配层）

> 事实取值截至 **2026-12-01**（本机实测：`ls` / `readlink` / `wc -l` / `md5sum`；依据 `~/.config/magpie/library.json`）。文档说法与本机实证冲突时以本机实证为准并显式标注；查不到的写「未验证」。
>
> 平台数量为**动态口径**：本机 magpie 实际挂载 **15 个 agent**（取值来源 = `~/.config/magpie/library.json` 的 `skills[ssh-device-connection].agents`；清单见 `SKILL.md §4.1`）。

## 真实分发拓扑（magpie 单源 + 每平台路由壳）

本机技能分发**不是**「每个平台复制一份全文」，而是三层（详见 `SKILL.md §4.0`）：

| 层 | 路径（本机实测） | 形态 |
|---|---|---|
| 单源（唯一真实内容） | `~/.config/magpie/library/skills/ssh-device-connection/` | 完整技能目录（`SKILL.md` 110 行旧版 + `references/` + `scripts/` 等；本仓库 v2.2.0 为开发源，尚未发布安装） |
| 路由 | `~/.config/magpie/skill-router/<hash>/` | 共 15 个路由目录；其中 `.skills/ssh-device-connection` 为指向 library 的符号链接，另有 **3 个含本技能的** `<hash>-slash/ssh-device-connection` 形式的 7 行壳目录（`c5254f6cd015-slash` / `815d38d4708f-slash` / `80150c027404-slash`；本机 `-slash` 目录总数为 4 个，第 4 个 `234ed89d5218-slash` 不含本技能，属正常） |
| 平台端点 | 各平台 skills 目录（见下表） | 多为指向 `-slash` 壳的符号链接；壳只含 frontmatter（`name` / `description` / `disable-model-invocation: true`）与一句指向真实内容的重定向 |

> 维护纪律：更新技能 = 更新 library 单源（或经发布管线从仓库分发）；**禁止**把全文手工复制到平台端点、覆盖路由壳。端点内容出现漂移时回到单源排查。

## 平台发现目录（本机实测，每行可用 `ls` 复现）

| 平台（agent） | 发现目录 | 本机实际形态（`ssh-device-connection`） | 真实内容位置 |
|---|---|---|---|
| codex | `~/.codex/skills` | **符号链接** → `~/.config/magpie/skill-router/c5254f6cd015-slash/ssh-device-connection`（7 行壳） | library |
| DeepSeek Harness (dsh) | `~/.dsh/skills` | **符号链接** → `~/.config/magpie/skill-router/815d38d4708f-slash/ssh-device-connection`（7 行壳） | library |
| factory（未见于 library.json agents 清单，实测存在端点） | `~/.factory/skills` | **符号链接** → `~/.config/magpie/skill-router/80150c027404-slash/ssh-device-connection`（7 行壳） | library |
| Claude Code | `~/.claude/skills` | 无直接 `ssh-device-connection` 条目；经 `magpie-skills`（→ `skill-router/8214c05c45e8`）的 `.skills/ssh-device-connection`（→ library 符号链接）**可达** | library |
| WorkBuddy | `~/.workbuddy/skills` | 无直接 `ssh-device-connection` 条目；经 `magpie-skills`（→ `skill-router/32ea4a99d77a`）的 `.skills/ssh-device-connection`（→ library 符号链接）**可达** | library |
| opencode | `~/.config/opencode/skills` | 无直接 `ssh-device-connection` 条目；经 `magpie-skills`（→ `skill-router/ef276eead809`）的 `.skills/ssh-device-connection`（→ library 符号链接）**可达** | library |
| codebuddy | `~/.codebuddy/skills` | **不存在**（`~/.codebuddy/` 存在但仅含 `diagnostics/`、`logs/`，无 skills 目录；library.json `applied.codebuddy.skills` 已列本技能，说明该位点曾为分发端点，现状见历史备份） | 不适用（本机该位点无本技能内容） |
| 通用兼容目录 `.agents` | `~/.agents/skills` | **存在但无本技能**（目录内有其他技能；本技能不经此分发） | 不适用（本机该位点无本技能内容） |

## 项目级技能目录（文档口径，非本机安装形态）

| 平台 | 项目级技能目录 | 备注 |
|---|---|---|
| codex | `$CWD/.agents/skills` 向上至 repo root | repo 级 = `$REPO_ROOT/.agents/skills`；admin = `/etc/codex/skills` |
| opencode | `.opencode/skills`（向上至 git root）；兼容 `.claude/skills`、`.agents/skills` | V2 可用 `skills` 配置数组加任意目录 / HTTP catalog |
| Claude Code | `.claude/skills`、`<subdir>/.claude/skills` | 可提交共享；plugin = `<plugin>/skills/<name>/SKILL.md` |
| WorkBuddy | **未验证** | 官方未公开项目级技能路径 |
| DeepSeek Harness (dsh) | `<root>/.dsh/skills`、`<root>/.agents/skills` | project 根 = 最近含 `.git` 祖先 |

## 安装方式

**本机不采用手工复制**：技能分发由 magpie 以「library 单源 + skill-router 路由 + 平台端点壳」完成（见上）。要更新本机各平台可见的技能内容，更新 library 单源（或经发布管线从本仓库分发），**不要**把仓库目录手工复制到平台端点覆盖路由壳。

若某平台确需脱离 magpie 手工安装（无 magpie 环境的机器），将 `ssh-device-connection/` 整个目录复制到该平台的发现目录下即可；核心区（`SKILL.md`、`references/contract.md`）**不修改任何字节**，平台差异由本目录下适配文件与 `agents/openai.yaml` 表达。手工安装的机器上会形成平台副本，与 magpie 单源机器的拓扑不同——此时跨机一致性需靠 `scripts/verify-consistency.py` 自查。

> 本次交付**不提供**自动组装 / 安装脚本（用户裁决：单源核心 + 薄适配层，不写自动组装 / 安装脚本）。

## 未知字段容忍度

| 平台 | 未知 frontmatter 字段 / 未知文件 |
|---|---|
| codex / opencode / WorkBuddy / dsh | 忽略（无害） |
| Claude Code | **分发路径（claude.ai 上传 / Skills API / `package_skill.py`）对未知字段硬报错** → 核心 frontmatter 严格收敛到规范子集 |
