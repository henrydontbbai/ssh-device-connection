# 安装位置与跨 Agent 复用

## 一台电脑上换 Agent

只有能加载该技能、使用同一系统用户的 OpenSSH 配置并有执行权限的 Agent 才能复用连接。技能文件不包含个人设备登记。沙箱、其他用户和其他电脑可能使用不同的 SSH 目录。新会话中可先说「用 ssh-device-connection 检查 studio 的 SSH 登录」。

## Magpie 分发

以 `~/.config/magpie/library.json` 记录的分发对象和文件系统实际入口为准。以下路径来自 Windows 环境的核验，其他版本可能不同。`~` 为当前用户目录。

| 形态 | 位置或识别方式 | 验证方法 |
|---|---|---|
| 技能源目录 | `~/.config/magpie/library/skills/ssh-device-connection/` | 核对 `SKILL.md` 版本和配套脚本 |
| 统一入口 | `<发现目录>/magpie-skills/.skills/ssh-device-connection/` | 跟随链接，确认能读到脚本和实际技能说明 |
| 独立命令入口 | `<发现目录>/ssh-device-connection/SKILL.md` 只有很短的转向说明 | 按其中指向的绝对路径加载真正的技能 |
| 托管副本 | 技能目录内有 `.magpie-library` 和全套文件 | 比对实际版本和内容。源目录变更后需核实副本是否同步 |

更新 Magpie 的源目录或使用既有发布流程。不要把全文写入命令入口，不在托管副本里单独开发。`python -B scripts/verify-consistency.py` 检查已知入口及其目标。`--source` 只检查当前开发目录。未映射或缺失的位置会显示 `SKIP`。文件一致性不证明每个平台都已用新会话触发过技能。

| 平台 | 用户级发现目录 |
|---|---|
| Codex、DeepSeek Harness、Claude Code | `~/.codex/skills`、`~/.dsh/skills`、`~/.claude/skills` |
| OpenCode、Cursor、Command Code | `~/.config/opencode/skills`、`~/.cursor/skills`、`~/.commandcode/skills` |
| Droid、Pi | `~/.factory/skills`、`~/.pi/agent/skills` |
| WorkBuddy、WorkBuddy AI | `~/.workbuddy/skills`、`~/.workbuddy-ai/skills` |
| agy、OpenMausBot | `~/.gemini/config/skills`、`~/.openmausbot/imported-skills` |

## 在没有 Magpie 的电脑安装

在尚未使用 Magpie 管理技能的电脑上，可以安装到 `~/.agents/skills/ssh-device-connection/`。用 Codex 的 `skills/list` 刷新并核实发现结果。用 Windows 的 `scripts/ssh_devices.ps1` 测试入口，即使系统 PATH 没有 Python，也能尝试 Codex 和 DeepSeek 已安装的 Python。安装技能不自动导入设备或授权。

安装完整的 `ssh-device-connection/` 技能目录，保留 `SKILL.md`、`scripts/`、`references/`、`agents/` 和许可文件。排除开发快照、仓库元数据、迁移包及个人 SSH 文件。分发给 WorkBuddy 时，如发布流程要求本地化字段，可在分发副本中采用 `workbuddy.yaml`。安装后的选路和迁移见 [换机手册](portable.md)。

## 项目级技能目录（文档口径，非本机安装形态）

| 平台 | 项目级技能目录 | 备注 |
|---|---|---|
| codex | `$CWD/.agents/skills` 向上至 repo root | repo 级 = `$REPO_ROOT/.agents/skills`；admin = `/etc/codex/skills` |
| opencode | `.opencode/skills`（向上至 git root）；兼容 `.claude/skills`、`.agents/skills` | V2 可用 `skills` 配置数组加任意目录 / HTTP catalog |
| Claude Code | `.claude/skills`、`<subdir>/.claude/skills` | 可提交共享；plugin = `<plugin>/skills/<name>/SKILL.md` |
| WorkBuddy | **未验证** | 官方未公开项目级技能路径 |
| DeepSeek Harness (dsh) | `<root>/.dsh/skills`、`<root>/.agents/skills` | project 根 = 最近含 `.git` 祖先 |
