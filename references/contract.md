# 调用契约 CONTRACT（SSOT）

本文件是 `ssh-device-connection` 技能的调用契约**唯一事实源（SSOT）**。
`SKILL.md §0 契约` 中的**枚举取值与错误码集合**必须与本文件**逐字一致**（由 `scripts/verify-consistency.py` 校验）。
此处定义 Agent 的任务输入输出。命令行工具输出各步骤的证据，字段见 [迁移和选路说明](portable.md)。`doctor`、`plan` 和 `validate` 属于只读步骤。`--roundtrip` 属于显式写入验证。均沿用现有 Agent 动作。

## 0.1 触发条件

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
| 去已登记的机器查看日志、传文件 | `connect` | 只处理连接，不登记设备或扩大任务范围 |
| 生成一对 SSH 密钥 / generate an SSH keypair | N/A | 禁止（除非同时要求接入设备） |
| 解释一下 known_hosts 是什么 / explain known_hosts | N/A | 禁止（纯知识问答） |
| 帮我配一下 git 的 SSH / configure git over SSH | N/A | 禁止（非本技能范围） |

> 负例硬约束：命中「禁止」行时，**不得**对 `config` / `known_hosts` / `authorized_keys` 执行任何写操作；如需进入，须用户显式改口。

## 0.2 输入字段

| 字段 | 类型 | 必填 | 取值约束 | 说明 |
|---|---|---|---|---|
| `action` | enum | 是 | `export` \| `import` \| `merge` \| `verify` \| `add_device` \| `configure_as_target` \| `connect` | 动作标识（7 值闭集） |
| `device_alias` | string | 条件 | 已登记的 SSH `Host` 别名或可唯一解析的简称，显示名作为单个参数传给工具 | `add_device` / `connect` 且无 `endpoint` 时必填 |
| `target_selector` | string \| array | 条件 | 一个或多个已登记的设备。用户明确说全部时，先确定对象集合，传给工具具体别名 | `verify` / `export` |
| `options.task` | enum | 否 | `shell` / `transfer` | 默认 `shell` |
| `options.roundtrip` | boolean | 否 | 默认 `false` | 仅在用户要求临时读写验收时启用。使用 `transfer` 选路，验收结果包含内容校验和清理状态 |
| `options.via` | enum | 否 | `auto` / `ts` / `lan` / `wan` | 登录默认自动选路。导出省略该选项时包含全部关联路径。指定后不换路 |
| `endpoint` | object | 条件 | 见下 5 行 | `add_device` 且用户已给连接字段时必填 |
| `endpoint.host` | string | 是 | IPv4 / IPv6 / 主机名 | 不得回显到持久化日志 |
| `endpoint.port` | integer | 否 | 1–65535；默认 `22` | |
| `endpoint.user` | string | 是 | `^[A-Za-z0-9._-]{1,32}$` | |
| `endpoint.auth.type` | enum | 是 | `password` \| `key` \| `agent` | |
| `endpoint.auth.password` | string | 条件 | 仅 `auth.type=password` | 敏感，禁止落盘（RULE-09） |
| `endpoint.auth.identity_file` | path | 条件 | 仅 `auth.type=key` | |
| `bundle_path` | path | 条件 | 指向 `*.zip` | `import` / `merge` 必填 |
| `options.dry_run` | boolean | 否 | 迁移默认 `true` | 要求预览时不写文件、不连接远程 |
| `options.install_public_key` | boolean | 否 | 默认 `false` | |
| `options.verify` | boolean | 否 | 按授权执行 | 离线合并和实际登录分开报告 |
| `platform_hint` | string | 否 | 默认自动探测 | 仅供测试 / 覆盖 |

```text
action 闭集（7 值，superset）：
  export | import | merge | verify | add_device | configure_as_target | connect
```

- 缺必填字段 → `E_ARG_REQUIRED_MISSING`，列出缺失字段名，不猜测补全（`endpoint.port` 默认 `22` 除外）。
- 显式参数为可选加速路径；平台不提供传参时回退到自然语言规范化，**不得**以「必须收到结构化参数」为前提。

## 0.3 输出字段

| 字段 | 类型 | 出现条件 |
|---|---|---|
| `ok` | boolean | 总是；任一必需步骤失败即 `false` |
| `action` | enum | 总是；回显输入 `action` |
| `device_alias` | string \| null | 当前作用对象；多目标时为 `null` |
| `endpoint_resolved` | object `{host, port, user}` | `add_device` / `connect`；`host` 按需打码 |
| `host_fingerprint` | object \| null `{algorithm, sha256, raw}` | 取到主机指纹时 |
| `verification` | object \| array | `verify` 或 `options.verify=true`；多目标时为数组 |
| `verification.reachable` | boolean \| null | 结果未知时填 null |
| `verification.banner` | string \| null | 实际取得才填写 |
| `verification.remote_os` | enum | `linux` \| `windows` \| `macos` \| `unknown` |
| `verification.remote_user` | string \| null | 实际取得才填写 |
| `verification.auth_mode` | enum | `key` \| `password` \| `agent` |
| `verification.key_auth_ok` | boolean \| null | 只在确认目标服务与认证方式后填写，单凭 BatchMode 不足以判定 |
| `verification.read_ok` | boolean \| null | 只记录已经执行的读取验证 |
| `verification.write_ok` | boolean \| null | 未获得授权或未实测填 null |
| `verification.sha256_match`、`verification.cleanup_verified` | boolean \| null | 对应 SFTP 临时文件的回读摘要和远端清理结果，未确认填 null |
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

- 输出**必须同时**含结构化字段与 `summary`，不得只给人读文本。
- `summary` / `errors[].message` / 日志必须对密码、私钥、Base64 公钥、内网 IP 打码。

## 0.4 错误码

> 命名规范 `E_<DOMAIN>_<CONDITION>`，全大写 + 下划线；`DOMAIN` 限定闭集 `{E_ARG, E_CONN, E_AUTH, E_VERIFY, E_PLATFORM}`。错误码为**闭集**，正文引用必须 ≤ 本表定义集合。

| 错误码 | 触发条件 | 建议动作 |
|---|---|---|
| `E_ARG_REQUIRED_MISSING` | 缺必填字段 | 列出缺失字段名，不猜测补全 |
| `E_ARG_ALIAS_NOT_FOUND` | 别名不在 config 中 | 引导添加，不猜字段 |
| `E_ARG_CONFIRMATION_REQUIRED` | 破坏性动作未经确认 | 返回待确认清单 |
| `E_ARG_HOST_ALIAS_CONFLICT` | 同名异义或存在歧义 | 保留现有配置，阻止整批写入 |
| `E_ARG_CREDENTIAL_AT_REST` | 检测到凭据被要求落盘 | 拒绝并解释 |
| `E_CONN_HOST_UNREACHABLE` | 端口不可达 | 报告具体地址与端口 |
| `E_AUTH_FAILED` | 认证被拒 | 区分密钥 / 密码路径 |
| `E_AUTH_NO_METHOD` | 当前平台缺少已授权的认证方式 | 提示通过受信任的客户端完成所需授权 |
| `E_AUTH_KEY_NOT_MATCHED` | 已确认目标授权与本地密钥不符 | 核对 `IdentityFile` 和授权身份（RULE-01） |
| `E_VERIFY_HOSTKEY_UNKNOWN` | 首连且严格校验、key 无记录 | 先核验指纹再写入（RULE-08） |
| `E_VERIFY_HOSTKEY_CHANGED` | 主机指纹变化 | 拒绝连接并告警（RULE-08） |
| `E_VERIFY_KNOWN_HOSTS_POLLUTED` | `known_hosts` 存在已确认损坏的记录 | 保护有效标记和注释，明确授权后仅处理损坏行（RULE-05） |
| `E_VERIFY_AUTHORIZED_KEYS_MALFORMED` | 行结构非法 / 含字面 `\n` / 垃圾行 | 提示修复（RULE-06） |
| `E_VERIFY_FORCED_COMMAND_PRESENT` | 目标含 `command=` / `restrict` / `from=` | 走特殊谨慎流程（RULE-07） |
| `E_VERIFY_SSHD_PERMISSIONS` | 属主 / 权限不符导致 sshd 忽略 | `chown` / `chmod` + `sshd -t`（RULE-04） |
| `E_PLATFORM_UNSUPPORTED` | 平台未在适配矩阵中 | 提示只读降级模式或补适配 |
| `E_PLATFORM_NO_SHELL` | 平台无执行能力 | 进入只读降级模式 |
| `E_PLATFORM_SANDBOX_DENIED_WRITE` | 沙箱禁止写用户级 SSH 目录 | 编辑器改写 / 追加模式 / 申请升级；禁止删重建（TRAP-01） |

```text
错误码域闭集（DOMAIN）：
  E_ARG | E_CONN | E_AUTH | E_VERIFY | E_PLATFORM
```

## 调用三段式

```text
[输入 IN]
  用户自然语言意图
    └─(适配层规范化)→ 标准输入契约 { action, 目标, 连接信息?, 选项 }
[处理 PROCESS]
  1) 能力探测：平台执行能力 / 写权限 / 目标 OS / 可用认证手段
  2) 意图分派：按 action 选择流程（export | import | merge | verify | add_device | configure_as_target | connect）
  3) 前置校验：别名存在性、已知主机状态、authorized_keys 结构、凭据处理规则
  4) 确认门：破坏性动作执行前统一确认（RULE-10）
  5) 执行 + 自检：按授权范围验证。配置落盘与联网登录分别给出证据
[输出 OUT]
  标准输出契约 { ok, action, device_alias, endpoint_resolved, host_fingerprint,
                 verification{...}, changes[], artifacts[], errors[], summary, next_steps }
```
