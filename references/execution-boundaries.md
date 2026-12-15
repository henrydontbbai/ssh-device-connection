# 逐平台执行边界 EXECUTION BOUNDARIES（适配层）

> 本文件声明各平台的沙箱 / 审批 / 超时边界，以及本技能在这些边界下的降级行为。
> 事实取值截至 2026-10-05；未逐平台验证处显式标注「未验证」。

## 沙箱 / 审批模型

| 平台 | 执行模型 | 对写用户级 SSH 目录的影响 |
|---|---|---|
| codex | 内核级沙箱：`sandbox_mode ∈ {read-only, workspace-write, danger-full-access}`；`approval_policy ∈ {on-request, never}` | `read-only` 下无法写；`workspace-write` 越界前询问；本机 `config.toml` 为 `danger-full-access` + `approval_policy="never"`（实证） |
| opencode | 由 agent 的 `tools` / `permission` 决定；可用 `permission.skill` 做 `allow`/`deny`/`ask` | 取决于 agent 工具集（默认集**未验证**） |
| Claude Code | `allowed-tools`（仅调用轮免询问）/ `disallowed-tools` / `Skill(...)` 规则 / `disableSkillShellExecution`；Bash 工具默认 **2 分钟**超时；`!`command`` 渲染期执行（渲染期不弹权限提示） | 受 deny / ask 规则约束（**无本机实证**） |
| WorkBuddy | Bash 工具 + 本地文件读写（需授权）；**实证存在对 `~/.ssh` 既有文件的写入限制**（见 TRAP-01） | 既有文件某些写入方式失败 → 走 TRAP-01 优先级 |
| DeepSeek Harness (dsh) | 多模式（Standard / Minimal / Creator / PTC）+ 沙箱插件；**developer preview，官方明示安全审计未完成** | 沙箱插件决定（**未验证**） |

## 本技能的边界响应

| 边界情况 | 期望行为 |
|---|---|
| 平台无 shell 执行能力 | **必须**只读降级：输出脚本 + 操作清单 + 迁移包清单；返回 `E_PLATFORM_NO_SHELL`；**禁止**声称已执行 |
| 沙箱禁止写用户级 SSH 目录 | 保留原文件和未应用的预览。返回 `E_PLATFORM_SANDBOX_DENIED_WRITE`，不要绕开限制 |
| 非交互公钥验证失败 | 报告失败阶段。不要代填密码、切换凭据或安装工具 |
| 平台未在适配矩阵中 | 返回 `E_PLATFORM_UNSUPPORTED`，提示补适配或降级 |
| 目标机为 Windows | **必须**先探测 `banner` 与 `remote_os`，再选命令族（`powershell` / `cmd` vs POSIX）；**禁止**把 macOS / Linux 命令直接套到 Windows |
| 审批 / 确认 | 破坏性动作前统一确认（RULE-10）；不绑定任何平台专有审批字段，用语义表述 |

## 超时

| 平台 | 已知超时 | 建议 |
|---|---|---|
| Claude Code | Bash 工具默认 2 分钟 | 长任务拆分为多个短命令；**无本机实证** |
| 其他平台 | 未验证 | 区分明确的建连超时和整体结果未知，后者不能自动重试 |
