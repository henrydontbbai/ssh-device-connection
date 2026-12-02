---
name: ssh-device-connection
description: >-
  SSH 设备连接与迁移（跨 macOS / Windows / Linux）：导出、导入、合并 SSH 设备迁移包，
  连接并验证 SSH 设备，把本机配置为可被其他 Agent SSH 连接的目标，新增单台 SSH 设备。
  当任务涉及 SSH 迁移包、SSH config 合并、known_hosts、authorized_keys、免密登录、跨设备复用 SSH 环境时使用。
  Cross-platform SSH device connection & migration: export/import/merge SSH migration bundles,
  connect to and verify SSH devices, configure a host as an SSH target, add a new SSH device.
description_zh: >-
  SSH 设备连接与迁移（跨 macOS / Windows / Linux）：导出、导入、合并 SSH 设备迁移包，
  连接并验证 SSH 设备，把本机配置为可被其他 Agent SSH 连接的目标，新增单台 SSH 设备。
  当任务涉及 SSH 迁移包、SSH config 合并、known_hosts、authorized_keys、免密登录、
  跨设备复用 SSH 环境时使用。
description_en: >-
  Cross-platform SSH device connection and migration for macOS / Windows / Linux:
  export, import and merge SSH migration bundles; connect to and verify SSH devices;
  configure this host as an SSH target for other agents; add a single SSH device.
  Use for SSH migration bundles, SSH config merging, known_hosts, authorized_keys,
  passwordless login, and reusing an SSH environment across devices.
license: MIT
compatibility: >-
  需要 OpenSSH 客户端（ssh / sftp / ssh-keygen）与 shell 执行能力；需要读写用户级 SSH 目录；
  密码认证路径以隔离 venv 中的 paramiko 作为 fallback；无执行能力的平台进入只读降级模式。
metadata:
  version: "2.2.0"
  author: VibeCraft
---

# SSH Device Connection

## 0. 契约

### 0.1 触发条件

| 用户意图（自然语言，中 / 英） | action | 隐式触发 |
|---|---|---|
| 导出 SSH 设备迁移包 / export SSH migration bundle | `export` | 允许 |
| 导入 SSH 设备迁移包 / import SSH migration bundle | `import` | 允许 |
| 合并这份 SSH 配置 / merge this SSH config | `merge` | 允许 |
| 检查所有设备连接 / check all device connections | `verify` | 允许 |
| 连接某个 SSH 设备 / connect to an SSH device | `connect` | 允许 |
| 用 IP / 端口 / 用户名 / 密码新增一台 SSH 设备 / add a new SSH device | `add_device` | 允许 |
| 配置这台机器让其他 Agent 可以 SSH 连接 / configure this host so other agents can SSH in | `configure_as_target` | 允许 |
| 迁移我的 SSH 环境 / migrate my SSH environment | 先确认，再进入 `export` | 需先确认 |
| 这批服务器都连得上吗 / can I reach all these hosts | 先确认，再进入 `verify` | 需先确认 |
| 帮我在远程跑一条命令 /  ssh 上去看看日志 / run a remote command | N/A | 禁止 |
| 生成一对 SSH 密钥 / generate an SSH keypair | N/A | 禁止（除非同时要求接入设备） |
| 解释一下 known_hosts 是什么 / explain known_hosts | N/A | 禁止（纯知识问答） |
| 帮我配一下 git 的 SSH / configure git over SSH | N/A | 禁止（非本技能范围） |

### 0.2 输入字段

| 字段 | 类型 | 必填 | 取值约束 | 说明 |
|---|---|---|---|---|
| `action` | enum | 是 | `export` \| `import` \| `merge` \| `verify` \| `add_device` \| `configure_as_target` \| `connect` | 动作标识（7 值闭集） |
| `device_alias` | string | 条件 | `^[A-Za-z0-9._-]{1,64}$`；即 SSH `Host` 别名 | `add_device` / `connect` 且无 `endpoint` 时必填 |
| `target_selector` | string \| array | 否 | 单别名 / 别名数组 / 字面量 `all`；默认 `all` | 仅 `verify` 使用 |
| `endpoint` | object | 条件 | 见下 5 行 | `add_device` 且用户已给连接字段时必填 |
| `endpoint.host` | string | 是 | IPv4 / IPv6 / 主机名 | 不得回显到持久化日志 |
| `endpoint.port` | integer | 否 | 1–65535；默认 `22` | |
| `endpoint.user` | string | 是 | `^[A-Za-z0-9._-]{1,32}$` | |
| `endpoint.auth.type` | enum | 是 | `password` \| `key` \| `agent` | |
| `endpoint.auth.password` | string | 条件 | 仅 `auth.type=password` | 敏感，禁止落盘（RULE-09） |
| `endpoint.auth.identity_file` | path | 条件 | 仅 `auth.type=key` | |
| `bundle_path` | path | 条件 | 指向 `*.zip` | `import` / `merge` 必填 |
| `options.dry_run` | boolean | 否 | 默认 `false` | `true` 时零写入、仅预览 |
| `options.install_public_key` | boolean | 否 | 默认 `false` | |
| `options.verify` | boolean | 否 | 默认 `true` | 动作后是否自动验证 |
| `platform_hint` | string | 否 | 默认自动探测 | 仅供测试 / 覆盖 |

### 0.3 输出字段

| 字段 | 类型 | 出现条件 |
|---|---|---|
| `ok` | boolean | 总是；任一必需步骤失败即 `false` |
| `action` | enum | 总是；回显输入 `action` |
| `device_alias` | string \| null | 当前作用对象；多目标时为 `null` |
| `endpoint_resolved` | object `{host, port, user}` | `add_device` / `connect`；`host` 按需打码 |
| `host_fingerprint` | object \| null `{algorithm, sha256, raw}` | 取到主机指纹时 |
| `verification` | object \| array | `verify` 或 `options.verify=true`；多目标时为数组 |
| `verification.reachable` | boolean | 同上 |
| `verification.banner` | string | 同上；形如 `SSH-2.0-<software> <version>` |
| `verification.remote_os` | enum | `linux` \| `windows` \| `macos` \| `unknown` |
| `verification.remote_user` | string | 同上 |
| `verification.auth_mode` | enum | `key` \| `password` \| `agent` |
| `verification.key_auth_ok` | boolean | 同上；以 `BatchMode=yes` 实测为准（RULE-03） |
| `verification.read_ok` | boolean | 同上 |
| `verification.write_ok` | boolean | 同上 |
| `changes` | array `{file, operation, scope, backup_path, confirmed}` | 有写操作时 |
| `artifacts` | array `{path, kind, sha256, contains_private_key}` | 产出迁移包 / 备份 / 清单时 |
| `errors` | array `{code, message, remediation, scope}` | 有错误时 |
| `summary` | string | 总是；人类可读，≤ 500 字符，已脱敏（RULE-09） |
| `next_steps` | array | 总是；建议的下一步动作 |

| 子枚举 | 闭集 |
|---|---|
| `changes.operation` | `append` \| `merge` \| `create` \| `chmod` \| `chown` \| `service_enable` |
| `changes.scope` | `local` \| `remote` |
| `artifacts.kind` | `bundle` \| `backup` \| `manifest` |
| `errors[].scope` | `local` \| `remote` |

### 0.4 错误码

| 错误码 | 触发条件 | 建议动作 |
|---|---|---|
| `E_ARG_REQUIRED_MISSING` | 缺必填字段 | 列出缺失字段名，不猜测补全 |
| `E_ARG_ALIAS_NOT_FOUND` | 别名不在 config 中 | 引导添加，不猜字段 |
| `E_ARG_CONFIRMATION_REQUIRED` | 破坏性动作未经确认 | 返回待确认清单 |
| `E_ARG_HOST_ALIAS_CONFLICT` | 导入时同名 `Host` 双方均不可用 | 保留冲突信息并报告原因 |
| `E_ARG_CREDENTIAL_AT_REST` | 检测到凭据被要求落盘 | 拒绝并解释 |
| `E_CONN_HOST_UNREACHABLE` | 端口不可达 | 报告具体地址与端口 |
| `E_AUTH_FAILED` | 认证被拒 | 区分密钥 / 密码路径 |
| `E_AUTH_NO_METHOD` | 无 `sshpass` / `plink` 且 fallback 不可用 | 提示启用隔离 venv `paramiko` |
| `E_AUTH_KEY_NOT_MATCHED` | `BatchMode=yes` 失败（未走密钥） | 检查是否装入 `IdentityFile` 指定那把（RULE-01） |
| `E_VERIFY_HOSTKEY_UNKNOWN` | 首连且严格校验、key 无记录 | 先核验指纹再写入（RULE-08） |
| `E_VERIFY_HOSTKEY_CHANGED` | 主机指纹变化 | 拒绝连接并告警（RULE-08） |
| `E_VERIFY_KNOWN_HOSTS_POLLUTED` | `known_hosts` 含非三列垃圾行 | 提示清理（RULE-05） |
| `E_VERIFY_AUTHORIZED_KEYS_MALFORMED` | 行结构非法 / 含字面 `\n` / 垃圾行 | 提示修复（RULE-06） |
| `E_VERIFY_FORCED_COMMAND_PRESENT` | 目标含 `command=` / `restrict` / `from=` | 走特殊谨慎流程（RULE-07） |
| `E_VERIFY_SSHD_PERMISSIONS` | 属主 / 权限不符导致 sshd 忽略 | `chown` / `chmod` + `sshd -t`（RULE-04） |
| `E_PLATFORM_UNSUPPORTED` | 平台未在适配矩阵中 | 提示只读降级模式或补适配（§4） |
| `E_PLATFORM_NO_SHELL` | 平台无执行能力 | 进入只读降级模式（§4.2） |
| `E_PLATFORM_SANDBOX_DENIED_WRITE` | 沙箱禁止写用户级 SSH 目录 | 编辑器改写 / 追加模式 / 申请升级；禁止删重建（TRAP-01） |

## 1. 核心目的与边界

这是一个可迁移、跨 agent 平台通用的 SSH 连接环境规范，不是独立的设备数据库、权限管理器或远程操作安全判断器。

它负责：

- 识别用户指定的 SSH 设备；
- 复用当前系统用户已有的 SSH 配置与凭据；
- 在 macOS、Windows 与其他 SSH 客户端环境之间导出、导入、合并连接环境；
- 配置当前设备作为 SSH 目标；
- 验证导入后的远程读写能力。

用户要求在远程设备上执行什么读写操作，由调用方按用户请求与自身授权策略处理。本技能不替用户决定普通远程操作是否安全，也不拦截用户明确要求的普通读写操作。

本规范为「单源核心 + 平台薄适配层」结构：本文件正文为**平台无关核心**（LOCK，内容只维护**一份**，分发拓扑见 §4.0），平台差异集中在 `§4 平台适配层` 与 `references/` 适配文件（FREE）。

## 2. 连接信息来源

本技能只用当前系统用户的**标准 SSH 目录** `[本地]`（下文记为 `<user_ssh_dir>`；核心区不写死盘符 / 用户名）。`<user_ssh_dir>` 的解析规则：**Windows** = `%USERPROFILE%\.ssh`（运行时读 `USERPROFILE` 环境变量，通常为 `C:\Users\<user>\.ssh`）；**macOS / Linux** = `~/.ssh`（即 `$HOME/.ssh`，运行时读 `HOME` 环境变量）；平台判定按当前系统取值（Windows 判据 = `os.name == "nt"` / `%OS%` 含 `Windows_NT`，其余按类 Unix 处理）。

- 不创建、不要求维护独立的 YAML / JSON / 其他设备 inventory。
- SSH `Host` 别名即设备标识（`device_alias`），SSH 配置及其引用文件即连接信息来源。

```text
ssh <device_alias>
```

不要重新询问或猜测已存在的 `HostName`、`User`、`Port`、`IdentityFile` 或主机指纹。找不到别名时，说明缺少配置并引导用户如何添加，不要猜测连接字段。

> 限定：仅当用户**明确提供**连接字段（IP / 端口 / 用户名 / 密码）并要求新增设备时，才走 `§3.3 新增单台设备`（`add_device`）流程。

## 3. 标准流程

> 作用域标签闭集：`[本地]` = 当前 agent 主机；`[远程]` = 目标主机；`[平台相关]` = 随平台分叉（查 §4）；`[双端]` = 两端都发生。每个编号步骤**行首恰好带一个**标签。

### 3.1 导出 Export

1. [本地] 检测当前 SSH 配置及其真实依赖（主 `config` 与 `Include` 引用的配置）。
2. [本地] 收集实际引用的客户端私钥、公钥、证书，以及实际使用的 `known_hosts`。
3. [本地] 列出**不可伪装迁移的外部依赖**并在预览清单中逐项给出处理方式：系统级 known-hosts、`ProxyCommand` / `KnownHostsCommand` 引用的脚本、`IdentityAgent` socket、PKCS#11 / security-key provider、`Match exec` 外部命令，以及不存在的 `Include` 或密钥文件——这些无法随迁移包迁移，必须显式列示，不得声称已迁移。
4. [本地] 收集当前设备的 `authorized_keys`，用于让其他 Agent 连接当前设备。
5. [本地] 识别当前设备的 SSH 用户、服务端口与可作为目标的网络地址。
6. [本地] 为当前设备保留全部候选可达 IP；多网络路径使用网络类型后缀，例如 `<device_alias>-lan` / `<device_alias>-wifi` / `<device_alias>-vpn`。
7. [本地] 排除 SSH socket、缓存、临时文件、旧备份与未被配置引用的无关私钥。
8. [本地] 不复制旧设备的 SSH 主机私钥；新设备作为 SSH 目标时生成自己的主机身份。
9. [本地] 收集与组装先在**临时 staging 目录**完成，staging 用后清理，不留在 `<user_ssh_dir>` 内。
10. [本地] 生成 `migration_bundle`（默认 `ssh-device-migration.zip`），并提供**不泄露私钥内容**的文件清单与指纹摘要（见 RULE-09）。

本机单方面无法证明某个 IP 对其他网络中的 Agent 可达。导入后必须由实际导入设备再次测试，失败时报告具体地址与错误（`E_CONN_HOST_UNREACHABLE`）。

### 3.2 导入 Import

1. [本地] 检测当前平台、系统用户、SSH 目录与现有配置（能力探测，见 §4）。
2. [本地] 读取迁移包内容，先做只读预览；`options.dry_run=true` 时全程零写入。
3. [本地] 解包前校验 ZIP 路径安全：列出包内容，**拒绝**绝对路径、`..` 上跳、反斜杠路径分隔、符号链接 / 硬链接条目与任何包外写入；校验不过则拒绝导入并报明违规条目。
4. [本地] 把包解到**临时 staging 目录**，全部合并与改写先在 staging 内完成；最终结果经统一确认后才落到 `<user_ssh_dir>`，staging 用后清理。
5. [平台相关] 按当前平台改写用户目录、私钥路径、证书路径与 SSH 服务配置（见 §4）。
6. [本地] 合并 `config`、引用文件、实际使用的密钥、`known_hosts` 与 `authorized_keys`，去重并保留现有内容，不整份覆盖 `<user_ssh_dir>`；`Include` 顺序敏感，不得把迁移文件简单追加到 `config` 末尾（RULE-13）。
7. [本地] 合并后对每个显式 `Host` 别名运行 `ssh -G -F <staging 内最终 config> <alias>` 做语法与解析检查，并与迁移前结果逐别名比对；解析失败的别名保留为显式阻塞项，不静默丢弃。
8. [双端] 同名 `Host` 冲突：分别实测双方配置；仅一方可用则保留可用者；两方都可用保留当前配置、迁移侧加唯一数字后缀（如 `<device_alias>-2`）；两方均不可用则保留冲突信息并返回 `E_ARG_HOST_ALIAS_CONFLICT`。
9. [本地] 将当前设备自身加入连接集合；其主机身份在当前设备本地生成，不从迁移包复制。
10. [本地] 若需启用 SSH 服务、复制私钥、修改 `authorized_keys` 或写入配置，先做一次统一确认（RULE-10）；确认后批量执行。
11. [本地] 导入完成后重新生成新版完整迁移包，包含：当前设备自身、当前设备已有可用连接、以及迁移包中已导入的全部设备。

### 3.3 新增单台设备 Add Device（`add_device`）

1. [本地] 能力探测：平台执行能力、对 `<user_ssh_dir>` 的写权限、目标 OS、可用认证手段（见 §4）；探测失败返回明确错误码，不静默降级。
2. [平台相关] 探测可达性并读取 `banner`（`SSH-2.0-<software> <version>`），据此选择远程命令风格；不可达返回 `E_CONN_HOST_UNREACHABLE`。
3. [本地] 首次认证：无 `sshpass` / `plink` 时，用隔离 venv 的 `paramiko` 密码认证（`look_for_keys=False, allow_agent=False`），同会话取回主机公钥指纹；密码**禁止**写入命令行 / 脚本 / 日志（`E_ARG_CREDENTIAL_AT_REST`）。
4. [本地] 在 `<user_ssh_dir>/config` **追加**一个 `Host` 别名条目（不改动既有条目），`device_alias` 即该别名。
5. [本地] 按 RULE-02 写入 `known_hosts`：按**实际查询键**（默认 = `HostName`）写入；**仅当**设置了 `HostKeyAlias` 时，才补别名条目。
6. [本地] 按 RULE-08 先核验主机指纹、后写入；核验失败返回 `E_VERIFY_HOSTKEY_UNKNOWN`，指纹变化返回 `E_VERIFY_HOSTKEY_CHANGED` 并拒绝连接。
7. [远程] 按 RULE-03 判定 `authorized_keys` 末行是否含换行，并在**远程主机**执行备份 `cp -a ~/.ssh/authorized_keys ~/.ssh/authorized_keys.wb-bak-<timestamp>`。
8. [远程] 按 RULE-07 前置探测 forced-command 行；命中返回 `E_VERIFY_FORCED_COMMAND_PRESENT` 并走特殊谨慎流程。
9. [远程] 按 RULE-01 装入与该 `Host` 块 `IdentityFile` **同源**的 `identity_public_key`；末行不足换行则先补换行再追加。
10. [远程] 按 RULE-04 执行 `chown root:root <authorized_keys>` / `chmod 600 <authorized_keys>` / `chmod 700 ~/.ssh`，并 `sshd -t` 校验。
11. [本地] 按 §3.4 以 `ssh -o BatchMode=yes <device_alias>` 实测确走密钥；未走密钥返回 `E_AUTH_KEY_NOT_MATCHED`。

### 3.4 连接验证 Verify（`verify`）

1. [本地] 对 `target_selector` 逐个建立 SSH 连接，不只检查配置文件语法。
2. [远程] 读取远程主机名、系统类型与远程用户名等基本信息。
3. [远程] 验证远程读取能力（`verification.read_ok`）。
4. [远程] 在远程用户临时目录创建唯一测试文件并立即删除，验证写入能力（`verification.write_ok`）。
5. [本地] 不触碰业务目录与用户文件。
6. [平台相关] 按 `verification.remote_os` 选择命令族（`powershell` / `cmd` vs POSIX），不把 macOS / Linux 命令直接套到 Windows。

验证可直接执行。所有配置写入、私钥复制、`authorized_keys` 修改与 SSH 服务启用，必须在执行前统一确认（RULE-10）。

## 4. 平台适配层

> 本节为适配层：允许按平台分叉。事实取值：安装拓扑截至 2026-12-01（本机实测）；能力矩阵截至 2026-10-05。未由实测确证处显式标注「未验证」。

### 4.0 安装拓扑（magpie 单源 + 每平台路由壳）

本技能的真实分发为三层拓扑（本机实测；**不存在**「每平台一份全文副本」的形态）：

1. **单源层**：`~/.config/magpie/library/skills/ssh-device-connection/` —— 技能真实内容的**唯一事实源**（完整目录：`SKILL.md` + `references/` + `scripts/` 等）。本机该处当前为 110 行旧版；本仓库为开发源，版本见 §7.4。
2. **路由层**：`~/.config/magpie/skill-router/<hash>/` —— 每个挂载点一个路由目录；其 `.skills/ssh-device-connection` 为指向 library 的符号链接，`<hash>-slash/ssh-device-connection` 为 7 行壳目录。
3. **平台端点层**：各平台 skills 目录下的** 7 行路由壳**（如 `~/.codex/skills/ssh-device-connection`，为指向 `-slash` 壳的符号链接）。壳只含 frontmatter（`name` / `description` / `disable-model-invocation: true`）与一句指向真实内容的重定向——**壳只做指路，真实内容永远只有 library 一份**。

> 维护纪律：更新技能 = 更新 library 单源（或经发布管线从仓库分发）。**禁止**把全文手工复制到各平台端点、覆盖路由壳；端点内容出现漂移时回到单源排查，不在端点就地修补。

### 4.1 平台发现目录 × 能力矩阵

> 平台数量为**动态口径**：以本机 `~/.config/magpie/library.json` 的 `skills[ssh-device-connection].agents` 为准——截至 2026-12-01 实测挂载 **15 个 agent**（claude / codebuddy / codex / codex@wsl / commandcode / cursor / droid / dsh / grok / kimi / opencode / qoder / qoder-cn / workbuddy / workbuddy-ai）。`scripts/verify-consistency.py` 可映射到已知用户级技能位点的为 6 个（claude / codebuddy / codex / opencode / dsh / workbuddy），其余 agent 暂无已知位点映射，自查时记 SKIP。下表仅列**已实测适配、有能力差异记录**的 5 个平台（与挂载总数 15 无冲突：其余已挂载 agent 复用同一单源，暂无独立能力差异记录）；「发现目录」指各平台从哪里**发现**本技能（**非副本存放目录**；本机实际形态多为 §4.0 所述 7 行路由壳）。

| 能力维度 | codex | opencode | Claude Code | WorkBuddy | DeepSeek Harness (dsh) |
|---|---|---|---|---|---|
| 用户级技能目录（发现） | `$CODEX_HOME/skills`（实证 = `~/.codex/skills`）；文档另列 `$HOME/.agents/skills` | `~/.config/opencode/skills` | `~/.claude/skills`（Personal；本机经 `magpie-skills` 挂载可达，见 §4.0） | `~/.workbuddy/skills` | `$DSH_HOME/skills`（默认 `~/.dsh/skills`，rank 400）；另 `~/.agents/skills`（rank 500） |
| 项目级技能目录 | `$CWD/.agents/skills` 向上至 repo root | `.opencode/skills` | `.claude/skills` | 未验证 | `<root>/.dsh/skills` |
| 文件形态 | `<name>/SKILL.md` + 可选 `agents/openai.yaml` | `<name>/SKILL.md` | `<name>/SKILL.md` | `<name>/SKILL.md` | `<name>/SKILL.md` 或 `<name>.md`（**不支持嵌套递归发现**） |
| 未知字段容忍 | 忽略 | 忽略 | **分发路径硬报错** | 忽略 | 忽略 |
| 显式参数传递 | 无 | 无 | **原生** `$ARGUMENTS` | 无 | 无 |
| 执行能力 | 内核沙箱 + 审批 | 由 agent `tools` / `permission` 决定 | `allowed-tools` | Bash 工具（需授权） | 多模式 + 插件 |
| `description` 展示上限 | 列表预算 2% / 8000 字符 | 1024 | 合并截断 1536 | 未验证 | 截断 500 |
| 本机实证 | 有（7 行壳端点） | 有（经 `magpie-skills` 挂载可达；无直接条目） | 有（经 magpie 挂载） | 有（经 `magpie-skills` 挂载可达；无直接条目） | 有（7 行壳端点） |

完整路径映射见 `references/install-paths.md`；逐平台触发方式见 `references/invocation-per-platform.md`；逐平台沙箱 / 审批 / 超时边界见 `references/execution-boundaries.md`。

### 4.2 降级模式（无执行能力平台）

`[平台相关]` 若平台无 shell 执行能力（`E_PLATFORM_NO_SHELL`）：

- **必须**进入只读降级模式：输出可执行脚本、操作清单与迁移包清单（`artifacts[]`）与 `next_steps`；
- **禁止**声称已执行任何动作；`ok` 可为 `false` 但产出须可用。

### 4.3 目录写受限时的优先级

`[平台相关]` 写 `<user_ssh_dir>` 内**既有**文件失败时（`E_PLATFORM_SANDBOX_DENIED_WRITE`）：

1. 优先用编辑器改写；
2. 次选**追加模式**（如 `open(path, "a")`）而非「读出全文再回写」；
3. 仍失败则申请沙箱升级；
4. **禁止**用「删除重建」或「整份覆盖」绕开。

适用范围见 TRAP-01 的作用域声明。

### 4.4 WorkBuddy 项目级技能路径

`[平台相关]` 官方未公开 WorkBuddy 项目级技能路径，**未验证**；项目内共享需求降级为用户级安装 + 正文约定。

### 4.5 frontmatter 字段与发布路径差异

`description_zh` / `description_en` 两个顶层键为 **WorkBuddy 开放平台发布**所需字段；`description`（中英双语合并）保留，作为各平台通用描述。各平台行为：

- **codex / opencode / dsh**：视这两个键为**未知字段**，**被忽略、无害**；
- **WorkBuddy**：发布表单读取 `description_zh` / `description_en` 作为中 / 英文描述；
- **Claude Code**：**本地加载**同样忽略未知字段（**不报错**）；但其**分发路径**（claude.ai 上传 / Skills API / `package_skill.py`）对未知字段**硬报错** ⇒ 将来若要经 CC 分发，**需先移除这两个键**（连同其它非 CC 规范子集键）。

> ⛔ 不得表述为「CC 本地加载会报错」——本地加载只忽略未知字段；硬报错仅发生在 CC **分发路径**。

## 5. 规则条款

#### RULE-01 用哪把公钥
`identity_public_key` = 该 `Host` 块 `IdentityFile` 指向的那把**公钥**；装入时公私钥必须同源，禁止使用含糊的「本机公钥」。对齐 `E_AUTH_KEY_NOT_MATCHED`。

#### RULE-02 known_hosts 写入策略
按**实际查询键**写入 `host_key_entry`——默认 = 实际连接主机名（通常为 `HostName`，如 IP）。**仅当**设置了 `HostKeyAlias`（或以别名作为查询键）时，才**再补**别名条目。「必须同时写别名与 IP 两条」是过度约束，予以废止。

#### RULE-03 追加前末行换行判定 + 远程备份
向 `authorized_keys` 追加前，`[远程]` 用 `sftp.open(path, "rb").read()` 判 `raw.endswith(b"\n")`；不以换行结尾则**先补一个换行再追加**。备份**必须在远程主机执行**（`cp -a ~/.ssh/authorized_keys ~/.ssh/authorized_keys.wb-bak-<timestamp>`），不是在本地 cwd 执行。`key_auth_ok` 以 `BatchMode=yes` 实测为准。

#### RULE-04 属主 / 权限 + sshd 校验
写入 `authorized_keys` 后 `[远程]` 必须：`chown root:root <authorized_keys>`、`chmod 600 <authorized_keys>`、`chmod 700 ~/.ssh`，并 `sshd -t` 校验。属主或权限不符会使 sshd **静默忽略整个文件** → `E_VERIFY_SSHD_PERMISSIONS`。

#### RULE-05 known_hosts 清理
`known_hosts` 每行只保留 `<host> <keytype> <b64>` 三列；丢弃注释行、`Connection closed` / `CategoryInfo` 错误行与 `ssh-keyscan` 的 `# host:port SSH-…` 提示行 → `E_VERIFY_KNOWN_HOSTS_POLLUTED`。

#### RULE-06 authorized_keys 结构校验
每行须为 `[options ]keytype b64 [comment]`；检出**字面 `\n`**（应为真实换行）与垃圾行（如 `install -d -m 700 /root/.ssh`）→ `E_VERIFY_AUTHORIZED_KEYS_MALFORMED`。

#### RULE-07 forced-command 前置探测
追加前须探测目标是否已含 `command=` / `restrict` / `from=` 等选项行；命中则返回 `E_VERIFY_FORCED_COMMAND_PRESENT` 并走特殊谨慎流程。

#### RULE-08 主机指纹先核验后写入
首次连接须先将 sshd 公布的指纹与已知值比对，再写入 `known_hosts`。key 无记录 → `E_VERIFY_HOSTKEY_UNKNOWN`；指纹变化 → `E_VERIFY_HOSTKEY_CHANGED`（拒绝连接）。

#### RULE-09 凭据落盘禁忌
密码仅存于内存 / 会话；私钥仅经安全渠道由用户自行传输。`summary` / 日志 / 迁移包清单必须脱敏（打码密码、私钥、Base64 公钥、内网 IP）。迁移包清单只列文件名与指纹。检测到要求落盘凭据 → `E_ARG_CREDENTIAL_AT_REST`。

#### RULE-10 破坏性动作确认策略
覆盖 `config`、写 `authorized_keys`、改 sshd 等破坏性动作执行前须统一确认一次；仅追加且不改既有内容时可在同一批次一次确认后执行，并保留备份。未经确认 → `E_ARG_CONFIRMATION_REQUIRED`。

#### RULE-11 作用域声明
作用域标签闭集：`[本地]` / `[远程]` / `[平台相关]` / `[双端]`。本机写入限制（TRAP-01）只适用于 `[本地]` 用户级 SSH 目录下的既有文件；`[远程]` 文件经 `sftp` / `exec` 操作不受此限。两者不得混为一谈。

#### RULE-12 Windows 用户级 SSH 目录 ACL 收紧
`[平台相关]` Windows 下用 `icacls` 做诊断与收紧：移除继承并仅保留当前用户 / `SYSTEM` / `Administrators` 的完全控制。另注意 **`administrators_authorized_keys` 特殊规则**：Windows OpenSSH 对**管理员组账户**默认不读用户级 `authorized_keys`，而读 `C:\ProgramData\ssh\administrators_authorized_keys`——把当前设备配置为 SSH 目标（`configure_as_target` / 远程侧 `add_device`）时，须先判定目标账户是否属管理员组：是则公钥写入 `administrators_authorized_keys`（属主须为 `Administrators`、权限同样收紧），否则写用户级 `authorized_keys`；写错位置是「公钥已装但免密仍失败」的常见根因。

#### RULE-13 `Include` 顺序敏感，禁止简单追加到 config 末尾
向 `config` 合并迁移内容时，OpenSSH 的 `Host` / `Match` 求值受文件内条目顺序与 `Include` 展开顺序影响：先出现的 `Host` 块先生效，靠后追加的条目可能被前面的通配块或 `Match` 拦截。因此**不得**把迁移文件简单追加到 `config` 末尾——合并须在 staging 副本中生成受控的最终 `Include` 顺序或显式 `Host` 块（§3.2 步骤 6-7），并对现有别名逐个比对迁移前后的 `ssh -G -F` 解析结果，只有既保持当前行为又落实冲突决策时才应用。

#### RULE-CRED-01 技能包零凭据载体
技能包内**任何**文件（含 `references/` / `scripts/` / `agents/` / `.gitignore`）**永远不得**携带凭据 / 口令 / 真实主机地址——**含经哈希 / 编码派生的形态**（Base64 / 十六进制 / SHA-256 摘要等；摘要可离线爆破，等效披露）。此约束为**设计约束，不可放宽**。检测到要求把凭据写入包内 / 落盘 → `E_ARG_CREDENTIAL_AT_REST`（对齐 RULE-09）。

#### RULE-CRED-02 包内跨平台一致性 / 防泄漏自查脚本
`scripts/verify-consistency.py` 为**跨平台一致性 + 凭据防泄漏**自查脚本（Python 3 标准库），可**随时运行**：`python3 scripts/verify-consistency.py`。平台清单**优先读本机 magpie `library.json`（动态口径），读不到回退内置清单**；未安装的平台位点记 `SKIP`（不算失败、不中断），**已执行检查全部通过 ⇒ 退出码 0**（PASS 数以实跑为准）；任一 `FAIL` ⇒ 退出码 1。magpie **路由壳**位点（7 行指路壳，见 §4.0）同样记 `SKIP`——壳非真全量副本，frontmatter 白名单 / md5 等真全量检查对其不适用；但壳必须通过「指路目标存在且可穿透」检查（目标缺失 / 不可读 / 仍为壳 ⇒ `FAIL`）。**真全量副本位点的检查一项不削弱**。

#### RULE-CRED-03 `WB_KNOWN_SECRET_SHA256` 外部注入（可选、默认空 ⇒ 静默跳过）
使用者可把**自己的**敏感值以 SHA-256 摘要形式**临时注入**，做本机防泄漏自检。机制说明：

- 技能包**默认不携带任何凭据或其摘要**（RULE-CRED-01 设计约束，不可放宽）；
- **注入格式**：环境变量 `WB_KNOWN_SECRET_SHA256` = **逗号分隔的 64 位十六进制 SHA-256 摘要**（仅接受合法十六进制项，空白 / 非法项忽略）；
- **未注入时该判据静默跳过**（不报错、不判红），**不影响其余断言**；
- **禁止**把真实值或其摘要写进技能包任何文件。

#### RULE-CRED-04 密码认证路径与系统级工具禁令
密码认证路径**优先能力探测**：无 `sshpass` / `plink` 时，用隔离 venv 的 `paramiko` 作 **fallback**（`look_for_keys=False, allow_agent=False`）。**禁止**为跑通而刻意安装系统级工具（如 `sshpass` / `plink`）；**禁止**把密码写入命令行参数（对齐 `E_AUTH_NO_METHOD`，详见 `references/execution-boundaries.md`）。

## 6. 故障与排错

### 6.1 症状索引

| 你看到的现象（真实日志串 / 报错文本） | 命中编号 | 一句话动作 |
|---|---|---|
| `debug1: hostkeys_find_by_key_cb: found matching key in <file>:<行号>` 紧跟 `Host key verification failed.` | TRAP-03（分支乙） | 该键以**别的名字**存在于同文件；按实际查询键补条目 |
| `No <alg> host key is known for <host> and you have requested strict checking.` 紧跟 `Host key verification failed.` | TRAP-03（分支甲） | key 无记录；先核验指纹再写入 |
| `debug1: Host '<host>' is known and matches the <alg> host key.` **与** `debug1: Found key in <known_hosts_path>:<line>`（成功侧**成对**出现） | TRAP-03（成功侧） | 同一 HOST_OK 分支相邻打印两条；已匹配成功，**非**失败信号 |
| `This host key is known by the following other names/addresses:` | TRAP-03（分支乙） | 同键不同名；按查询键补条目 / 设 `HostKeyAlias` |
| `WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!` / `Host key for <host> has changed` | TRAP-03（分支丙） | 指纹变化 → `E_VERIFY_HOSTKEY_CHANGED`，拒绝连接 |
| 追加公钥后免密登录仍失败，但文件里「看起来有」这行 | TRAP-02 / RULE-03 | 末行缺换行致新公钥并入上一行 comment；实测 `BatchMode=yes` 复核 |
| `Permission denied` 写 `[本地] ~/.ssh` 既有文件（`icacls` 显示有 `F`） | TRAP-01 | 换写入方式；根因未确证，禁止删重建 |
| `sshd -t` 报错，或权限/属主改动后免密失效 | RULE-04 | `chown` / `chmod` + `sshd -t` 复核 |
| `known_hosts` 里出现 `# host:port SSH-…` / `Connection closed` / `CategoryInfo` | RULE-05 | 清理为三列，丢弃垃圾行 |

### 6.2 陷阱详情

#### TRAP-01 本地用户级 SSH 目录既有文件的写入方式限制
`[本地]` 现象：同一路径下，`<user_ssh_dir>` 里**已存在**的文件（`config`、`known_hosts`）与新建文件可能表现不一致——实测某些写入方式报 `Permission denied`，而追加模式成功（`icacls` 显示 `Administrator` 有 `F`，**非 ACL 差异**）。

- **作用域**：仅适用于 `[本地]` 用户级 SSH 目录下的**既有文件**；`[远程]` 文件经 `sftp` / `exec` 操作不受此限（RULE-11）。
- **根因未确证**：可能为进程 / 文件句柄占用 / 沙箱等层限制之一，**不得**断言为单一「沙箱 / 进程层限制」。
- **应对优先级**：编辑器改写 > 追加模式（`open(path,"a")`）> 沙箱升级；仍失败返回 `E_PLATFORM_SANDBOX_DENIED_WRITE`；**禁止**用「删除重建 / 整份覆盖」绕开。
- **要确证还需**：失败时的完整异常与 `errno`、句柄占用快照、只读属性、不同写入 API 对照实验。**（未验证）**

#### TRAP-02 `authorized_keys` 末行缺换行 → 追加并入上一行注释字段
`[远程]` 用 `>>` 追加到末行**没有换行符**的 `authorized_keys` 时，追加内容会**整体并入上一行的注释字段（comment）**：

- 后果：**新公钥不生效**（被当作上一行的 comment，不解析为独立 key）；**旧公钥与旧规则完好无损**。
- **废止的旧表述**：原规范称「旧规则被破坏 / 被冒用 / 新公钥被套上包装器 / 包装器失效后获得意外通道」——经 `ssh-keygen -l` 解析实验证伪（仅解析出 1 条 key，指纹 = 旧 key），属方向性错误，已删除。
- **修复法（禁止删规则行）**：从被污染行中**切除追加进来的尾部**，或**按备份整体回写**。**绝不允许「删除被粘连的那一行」**——被粘连的就是那条真实规则行本身，删除它会删掉生产规则。
- 正确预防：RULE-03（追加前判末行换行、先补换行、远程备份）+ `BatchMode=yes` 实测自检（RULE-03）。

#### TRAP-03 `known_hosts` 主机名 / 别名不匹配
根因：该主机的键**未按被查询的主机名登记**。同一个根因在 `StrictHostKeyChecking` 两个取值下走**两条都是失败侧**的分支（症状串均须覆盖）：

- **分支甲**（`StrictHostKeyChecking=yes`，key 无任何记录）：`No <alg> host key is known for <host> and you have requested strict checking.` → `Host key verification failed.` → 先核验指纹后写入（RULE-08）。
- **分支乙**（`StrictHostKeyChecking=ask`，默认；key 已以**别的名字**存于同一文件）：`debug1: hostkeys_find_by_key_cb: found matching key in <file>:<行号>`（本机 OpenSSH 二进制确证存在该串）紧跟 `Host key verification failed.`，并常伴 `This host key is known by the following other names/addresses:` → **这是失败侧的定位线索，不是成功信号**；含义为「此键以别名存在于同一文件」（条目写的是别名、查询用的是 IP）。
- **成功侧（成对出现）**：同一 `check_host_key()` 的 HOST_OK 分支**相邻打印两条**（两条同属成功侧，须一并识别，勿把其中任一条当失败信号）：

```text
debug1: Host '<host>' is known and matches the ED25519 host key.
debug1: Found key in <known_hosts_path>:<line>
```

- **重要更正**：`found matching key in <file>:<行号>` **不是**「公钥匹配成功」的信号——它在**失败侧**（分支乙）。而 `Found key in <path>:<lineno>` 属**成功侧**，与 `Host '<host>' is known and matches the <alg> host key.` 由同一分支**成对打印**。二者切勿混淆。
- **正确写入策略**（RULE-02）：按**实际查询键**写 `host_key_entry`（默认 = `HostName`，如 IP）；**仅当**设置了 `HostKeyAlias` 时才补别名条目。「同时写别名与 IP 两条」为过度约束，已废止。
- **分支丙**（指纹变化）：`WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!` → 返回 `E_VERIFY_HOSTKEY_CHANGED` 并**拒绝连接**。

## 7. 附录

### 7.1 术语表

| 统一叫法 | 含义 / 禁用语 |
|---|---|
| `device_alias`（设备别名） | SSH `Host` 别名；禁用「设备标识」「Host 名」「设备名」混用 |
| `migration_bundle`（迁移包） | 默认 `ssh-device-migration.zip`；禁用「迁移环境」 |
| `identity_public_key` | 与该 `Host` 的 `IdentityFile` 同源的公钥；禁用含糊的「本机公钥」 |
| `host_key_entry`（主机键记录） | `known_hosts` 条目（数据）；核验动作叫「主机键核验」 |
| `[本地]` / `[远程]` / `[平台相关]` / `[双端]` | 作用域标签（四选一闭集） |
| `verify`（连接验证） | 统一动词；禁用 check / validate 混用 |
| `export`（导出） | 「备份」仅指 `wb-bak-<timestamp>` 局部备份动作，不指整体导出 |
| `TRAP-0N` / `RULE-0N` / `§0.x` | 稳定编号锚点；正文引用只写编号 |

占位符统一 `<snake_case>`（如 `<device_alias>` / `<bundle_path>` / `<timestamp>`）；禁用 `{alias}`、`$alias`、`「别名」`。

### 7.2 锚点索引

| 编号 | 标题原文 | 位置 |
|---|---|---|
| `§0.1` | 触发条件 | §0 |
| `§0.2` | 输入字段 | §0 |
| `§0.3` | 输出字段 | §0 |
| `§0.4` | 错误码 | §0 |
| `RULE-01` – `RULE-13` | 规则条款 | §5 |
| `RULE-CRED-01` – `RULE-CRED-04` | 凭据 / 自查规则 | §5 |
| `TRAP-01` – `TRAP-03` | 陷阱详情 | §6.2 |
| `§3.1` – `§3.4` | 标准流程 | §3 |
| `§4.0` – `§4.5` | 平台适配 | §4 |

### 7.3 文件清单

| 文件 | 类型 | 作用 | 可改? |
|---|---|---|---|
| `SKILL.md` | ■核心 | 规范子集 frontmatter + 平台无关正文（契约 / 流程 / 规则 / 排错） | 契约区须版本比对 |
| `README.md` | 叙述 | 人读入口：是什么 / 为什么 / 去哪看 | 可自由改写 |
| `references/contract.md` | ■核心 | 调用契约 SSOT（触发 / 输入 / 输出 / 错误码） | 契约枚举逐字锁定 |
| `references/troubleshooting.md` | ◐ | 症状索引 + TRAP 详情（扩写） | 可扩写，编号锁定 |
| `references/install-paths.md` | □适配 | 安装路径映射（按实测，含 magpie 拓扑） | 单份维护，随实测重写；平台差异在**文件内部按平台分节** |
| `references/invocation-per-platform.md` | □适配 | 逐平台触发方式 | 单份维护（随 §4.0 单源分发）；平台差异在**文件内部按平台分节** |
| `references/execution-boundaries.md` | □适配 | 逐平台沙箱 / 审批 / 超时边界 | 单份维护（随 §4.0 单源分发）；平台差异在**文件内部按平台分节** |
| `scripts/verify-consistency.py` | 工具 | 跨平台一致性自查（漂移检测，Python 3 标准库）：平台清单动态口径（优先读本机 magpie `library.json`，可用 `MAGPIE_LIBRARY_JSON` 覆盖，读不到告警后回退内置清单）；frontmatter 白名单 / `name` / `description` 规范；§0 契约块结构与 action / 错误码闭集（对 `references/contract.md` 逐字比对）；核心区 md5 一致（真全量位点间）；锚点闭集；§3 作用域标签；凭据 / 私钥 / 真实 IP 扫描（`WB_KNOWN_SECRET_SHA256` 可选注入）；magpie 路由壳记 SKIP 并检查指路目标存在且可穿透 | 可维护 |
| `scripts/validate_migration_package.sh` | 工具 | 迁移包结构校验（POSIX `sh`；不打印包内容、不开 SSH 连接）：ZIP 完整性（`unzip -tq`）与顶层 `ssh-device-migration/` 目录；条目路径安全（拒绝包外条目 / 绝对路径 / `..` 上跳 / 反斜杠分隔 / 符号链接条目）；必需文件 `manifest.json` + `client/config`；`manifest.json` 的 `format` 须为 `ssh-device-migration/v1`；`client/config` 在隔离 HOME 下经 `ssh -G -F` 可解析。**不校验文件权限与属主**（那属于导入流程的 RULE-04，不在本脚本范围） | 可维护 |
| `agents/openai.yaml` | □适配 | Codex 专属适配层（其余平台忽略） | 可维护 |
| `.gitignore` | 工程 | 忽略迁移包与凭据落盘产物 | 可维护 |
| `LICENSE` | 工程 | MIT 许可证全文（版权人 = 仓库既有 git 身份） | 法律文本，不随意改写 |

### 7.4 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-09-05 | 1.x | 项目初始化；单平台（Codex / workbuddy）SSH 连接与迁移规范 |
| 2026-10-05 | 2.0.0 | 跨 agent 平台通用化：规范子集 frontmatter + §0 契约块 + 平台适配层；吸收只读审计 D1–D11 / M1–M7（更正 TRAP-02 机制、TRAP-03 双分支与 `known_hosts` 策略、补权限 / 结构 / 指纹校验） |
| 2026-10-06 | 2.1.0 | 收口：补 WorkBuddy 发布字段 `description_zh` / `description_en`（§4.5 说明各平台容忍差异）；运行时机制入核心区（RULE-CRED-01 ~ RULE-CRED-04：零凭据载体 / 自查脚本 / `WB_KNOWN_SECRET_SHA256` 外部注入 / 密码路径与系统级工具禁令）。（历史注：2.0.0 / 2.1.0 当时的分发动作以平台副本同步方式进行，该模型已于 2.2.0 废止） |
| 2026-12-02 | 2.2.0 | 安装模型改写为 magpie 单源路由（新增 §4.0）；平台口径动态化（以 `library.json` 为准，不写死平台数）；`references/install-paths.md` 按实测重写；自查脚本加降级（PASS / FAIL / SKIP 三态，缺位点不崩）；恢复 A 代安全与运维细节（ZIP 路径校验 / staging 纪律 / `ssh -G -F` 检查 / `Include` 顺序 RULE-13 / 外部依赖清单 / `administrators_authorized_keys`）；修复 `<user_ssh_dir>` 解析失锚（§2 补 Windows / macOS / Linux 落地规则）；补齐 `MAGPIE_LIBRARY_JSON` 覆盖入口（`verify-consistency.py` 支持环境变量覆盖 library.json 路径，读不到告警后回退、不静默）与恢复 `scripts/validate_migration_package.sh`（自 A 代老版逐字节恢复）；发布前补齐（同版本 2.2.0 内）：补记新增的 `.snapshots/` 忽略规则（施工快照不入库）；§7.3 两工具条目按脚本实际能力重写（删除 `validate_migration_package.sh` 并不存在的权限校验宣称，逐项对齐实查行为）；新增 `LICENSE`（MIT 全文，版权人取仓库既有 git 身份）；`verify-consistency.py` 识别 magpie 路由壳（壳位点记 SKIP 并新增「指路目标存在且可穿透」检查，真全量检查一项不削弱；修复错误码令牌正则从 `MAGPIE_LIBRARY_JSON` 中截出伪错误码的误报）；README 增补「支持的平台 / 依赖 / 安装」三节；修复 `skills: null` 崩溃（`verify-consistency.py` 对 `library.json` 中 `skills` 为 `null` / 缺失 / `[]` 三态均不再抛 `TypeError`，改为打印明确告警后按 0 个挂载技能回退内置清单） |
