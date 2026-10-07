# 逐平台触发方式 INVOCATION PER PLATFORM（适配层）

> 各平台「显式调用语法」不互通（`/` vs `$` vs `@` vs `skill()`），故「怎么触发」必须分平台写。
> 本技能的核心触发依据统一为 `description`（隐式）+ 用户自然语言（必需入口）；下表仅为显式调用语法差异。

| 平台 | 模型侧（隐式） | 用户侧（显式） | 备注 |
|---|---|---|---|
| codex | 模型按 `description` 匹配 | `$ssh-device-connection`（CLI / IDE 内 `/skills` 唤起）；ChatGPT 内 `@` | `agents/openai.yaml: policy.allow_implicit_invocation`（默认 `true`）控制隐式；置 `false` 时 `$skill` 仍可 |
| opencode | 模型侧 `skill` 工具 | `@ssh-device-connection` | 技能 ID 由**路径**决定，与 frontmatter `name` 无关；本技能保证目录名 = `name` |
| Claude Code | 模型自动 | `/ssh-device-connection` | 斜杠命令只在**消息开头**直接执行；`disable-model-invocation` / `user-invocable` 可调 |
| WorkBuddy | 模型按 `description` + 触发词自动 | `@ssh-device-connection` | `disable-model-invocation: true` 关自动触发，`user-invocable: false` 隐藏菜单 |
| DeepSeek Harness (dsh) | 模型侧 `skill({ name })` 工具 | 通过模型按名调用 | 名称须 kebab-case；名字不匹配即不可达 |

## 参数传递

| 平台 | 原生传参 | 本技能做法 |
|---|---|---|
| Claude Code | **原生支持**（`$ARGUMENTS` / `$N` / 具名 `$name`） | 可映射到 §0.2 输入契约字段（加速路径） |
| codex / opencode / WorkBuddy / dsh | **无** | 仅自然语言规范化 → 标准输入契约；缺失字段按 `E_ARG_REQUIRED_MISSING` 询问 |

核心区**不得**以「必须收到结构化参数」为前提；显式参数是加速路径，非唯一路径。

## 调用开关字段

| 平台 | 开关字段 |
|---|---|
| codex | `agents/openai.yaml: policy.allow_implicit_invocation` |
| opencode | `disable-model-invocation` / `metadata.opencode/autoinvoke` |
| Claude Code | `disable-model-invocation` / `user-invocable` |
| WorkBuddy | `disable-model-invocation` / `user-invocable` |
| DeepSeek Harness (dsh) | `disable-model-invocation` / `user-invocable` |

本技能默认不设置任何关闭开关（保持自动触发 + 用户可显式调用）。
