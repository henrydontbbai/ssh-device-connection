---
name: ssh-device-connection
description: >-
  用已登记的设备名或编号连接 SSH、诊断新机、验证登录或文件传输、在 Tailscale 与局域网间选路，或在 Windows、macOS、Linux 间迁移和合并 SSH 配置。
  用户说「去某台机器看任务」「用 NAS 传大文件」「换电脑沿用这些连接」「登记设备」「让本机可被连接」时，处理其中的连接环节。
  Resolve named SSH devices, verify logins, choose Tailscale or LAN and migrate OpenSSH profiles without private keys.
license: MIT
metadata:
  version: "3.1.0"
  author: VibeCraft
---

# SSH Device Connection

先识别设备，再决定走哪条路。用户说「去某设备查看任务」时，完成连接后继续原任务，不擅自改配置或扩大操作范围。新机器单独取得访问权限。不要从对话、历史地址或后缀推测设备身份。

**入口** 在真实技能目录下，Windows 优先执行 `pwsh.exe -NoProfile -File .\scripts\ssh_devices.ps1`，macOS / Linux 使用 `python3 -B scripts/ssh_devices.py`，下文以 `tool` 代指。在其他工作目录调用时使用脚本绝对路径。Windows 入口会查找系统 Python、Codex 或 DeepSeek 已有运行环境，不用修改 PATH。脚本需要 Python 3.9+ 和 OpenSSH。只读计划、验证和迁移均返回 JSON。设备名作为独立参数传递。

首次在一台电脑使用时，先运行 `tool doctor <设备> ...`。区分技能可用、设备已登记、网络可达、登录成功和文件往返成功。缺少本机配置时，优先说明如何从已授权的旧电脑预览所需设备。未经用户同意，不从其他电脑导出配置或授予访问权限。

| 用户要做的事 | 先做什么 | 什么算完成 |
|---|---|---|
| 换机后检查准备情况 | `tool doctor <设备> ...` | 离线核对工具、配置、信任和本机身份文件。无设备参数时只给配置概况 |
| Tailscale 能否看到指定设备 | `tool doctor <设备> ... --tailscale` | 只查本机客户端状态。`exact_name` 仅表示名称匹配，缺少 SSH 登记时不得据此登录 |
| 看配置、选择路径 | `tool plan <设备> ...` | 说明计划、备用路径和身份文件是否在场，不声称已登录 |
| 连接、检查登录 | `tool verify <设备> ...` | `login_verified=true`，使用返回的 `selected` 继续工作 |
| 传大文件 | `tool verify <设备> --task transfer` | 优先尝试已登记 LAN，未测速不声称更快。按用户授权走一次实际传输 |
| 明确要求文件读写验收 | `tool verify <设备> ... --roundtrip` | 逐台核对 `login_verified`、`sha256_match` 和 `cleanup_verified`，缺一项就不能报告验收通过 |
| 强制一条路径 | `--via ts`、`--via lan`、`--via wan` 或明确的路径别名 | 只用所指定路径，无自动切换 |
| 换电脑 | 先看 [迁移和选路说明](references/portable.md)，优先预览 `tool export <设备> ... --via ts` | 预览完成不等于已导出。新机合并后逐台验证 |
| 新增设备、配置为目标 | 见 §3.3，先确认方向和身份 | 在发起连接的一端验证，不能用本机监听状态代替 |

## 0. 契约

### 0.1 触发条件

| 范围 | 动作 |
|---|---|
| 连接和复核 | `connect`、`verify` |
| 迁移 | `export`、`import`、`merge` |
| 主机接入 | `add_device`、`configure_as_target` |

### 0.2 输入字段

| 字段 | 使用方式 |
|---|---|
| `device_alias`、`target_selector` | 用户明确的设备或有界集合，解析不唯一时停下确认 |
| `options.task`、`options.via` | `shell` / `transfer`，`auto` / `ts` / `lan` / `wan` |
| `bundle_path`、`options.dry_run` | 导入默认只读。详情见 [Agent 契约](references/contract.md) |

### 0.3 输出字段

| 状态 | 证据 |
|---|---|
| `ok` | 当前操作是否完成。逐台看 `results`，计划、合并、登录分开报告 |
| `verification` | 未验证的读写、身份或系统信息填 `null`，不把未测写成失败 |
| `artifacts`、`changes`、`errors` | 包摘要、备份、冲突和缺失依赖。禁止回显私钥、密码或原始调试输出 |

### 0.4 错误码

| 类型 | 由 Agent 按证据映射，完整含义见契约 |
|---|---|
| 请求 | `E_ARG_REQUIRED_MISSING` `E_ARG_ALIAS_NOT_FOUND` `E_ARG_CONFIRMATION_REQUIRED` `E_ARG_HOST_ALIAS_CONFLICT` `E_ARG_CREDENTIAL_AT_REST` |
| 网络与认证 | `E_CONN_HOST_UNREACHABLE` `E_AUTH_FAILED` `E_AUTH_NO_METHOD` `E_AUTH_KEY_NOT_MATCHED` |
| 验证 | `E_VERIFY_HOSTKEY_UNKNOWN` `E_VERIFY_HOSTKEY_CHANGED` `E_VERIFY_KNOWN_HOSTS_POLLUTED` `E_VERIFY_AUTHORIZED_KEYS_MALFORMED` `E_VERIFY_FORCED_COMMAND_PRESENT` `E_VERIFY_SSHD_PERMISSIONS` |
| 平台 | `E_PLATFORM_UNSUPPORTED` `E_PLATFORM_NO_SHELL` `E_PLATFORM_SANDBOX_DENIED_WRITE` |

## 1. 行为边界

默认只读。明确授权后才导出、应用配置、改远端授权、启用服务或做写入测试。每次操作只访问指定设备。不扫网、不导出整个用户目录、不新增当前主机或自动重新打包。概念问答、纯 Git SSH、生成密钥或业务命令不触发设备登记。

## 2. 设备身份

当前系统用户的 OpenSSH `config` 和引用文件是连接来源。`~/.ssh` 在 Windows 对应 `%USERPROFILE%\.ssh`。不同 Agent 只有在使用同一用户和同一配置时才能直接共享。不要把设备清单、用户地址、密钥、指纹或其摘要写进技能目录。

普通 sshd 的多条路径须有一致的目标账号、本地身份路径和实际主机查询键，并有可核对的主机信任记录。`HostKeyAlias` 是查询键，不代表已有信任。`Host` 块中可声明多个别名。优先保留现有命名，新增路径推荐 `<名称>-ts` 和 `<名称>-lan`。原来的裸 `ssh` 命令依旧遵循 OpenSSH 配置。

## 3. 标准流程

### 3.1 导出

1. [本地] 按设备名和用户要求预览范围。多台设备仅迁 Tailscale 用 `--via ts`，之后可单独补 `--via lan`。省略过滤会纳入设备的全部关联路径，可能含公网。具体的 `-ts`、`-lan`、`-wan` 别名或显式登记的 IP 只选对应的 `Host` 块。若 `name_preserved=false`，告知新机需使用的 `usable_alias`。无法表达用户指定范围时先停止。
2. [本地] 获得导出授权后加 `--output <新文件.zip>`。v2 包只含连接字段、身份文件名和相应的公开主机信任记录。保留导出端 SHA-256，用户通过受信渠道传输包和核对摘要。

### 3.2 导入和合并

1. [本地] `tool validate <包>`，再 `tool import <包>`。两步均离线。列出冲突与缺失的本地身份。旧 v1 仅辨识结构，先在原机重新导出或单独审阅，勿对包内配置直接运行 OpenSSH。
2. [本地] 对照来源端摘要，确认计划后 `tool import <包> --apply --sha256 <来源摘要>`。可用 `--bind 原文件名=新机文件名` 指向新机已授权的身份。重新执行相同计划应无变化。
3. [双端] 在新机确认其独立的网络和登录授权，再执行 `verify`。合并成功且缺少本地身份时，报告「配置已迁移，登录待授权」。

### 3.3 新增设备和配置为目标

1. [本地] 区分本机要连接远端，还是允许别人连接本机。复用已有设置。优先登记已确认的 Tailscale 路径，有可用 LAN 再补充。缺少其中一条不阻塞已验证路径。
2. [双端] 确认账号、端口、操作系统及服务类型。从可信渠道核对主机指纹，再登记信任。新机器应有独立主机身份，不迁移服务端私钥。
3. [平台相关] 书面列出需要改动的文件和授权范围。检查既有 SSH 配置、权限及备份。按 §5 和 [执行边界](references/execution-boundaries.md) 处理平台差异，未经授权不操作服务或修改授权。
4. [本地] 合并前后用 OpenSSH 检查可信配置的解析结果，严格核验后登录。若配置本机作为目标，由另一台已授权设备实测。

### 3.4 验证和交接

1. [本地] `doctor` 和 `plan` 不联网。`verify` 默认使用严格、非交互、禁转发的普通 SSH，只请求远端 `hostname`。`--task transfer` 只调整选路顺序。
2. [远程] 明确要求测试读写时才加 `--roundtrip`。它在 SFTP 起始目录新建随机子目录，写入并回读 64 KiB 随机数据，校验 SHA-256，清理该文件和空目录。`check_directory` 表示清理情况待核对，仅检查该次生成的目录。该测试不证明业务路径权限或吞吐量。
3. [双端] 传输或业务命令一旦发出，不因超时切路重放。先查原操作的结果。多台设备分别报告，无需因一台失败放弃其余已授权的设备。

### 3.5 Tailscale 与局域网

1. [本地] 普通会话优先 Tailscale，批量传输优先已登记的 LAN。两者都可独立工作。Tailscale 本身可能已经直连，LAN 优先是一种尝试顺序，不保证速度更快。
2. [本地] 只在明确建连失败时尝试同设备的下一条已核验路径。大文件选路时，LAN 在收到 SSH 版本信息前明确关闭，也可改试 Tailscale。禁止自动降级到公网。未知指纹、指纹改变、认证失败、握手中断和结果不明均停止。见 [故障与排错](references/troubleshooting.md)。
3. [双端] 区分普通 OpenSSH 经 Tailscale 传输和[原生 Tailscale SSH](https://tailscale.com/docs/features/tailscale-ssh)。后者由目标 tailscaled 和 SSH 策略授权，走单独流程。`tailscale nc` 只提供传输。CLI 不配置或切换这两种认证模式。

## 4. 平台适配

### 4.0 Magpie 单源

更新真实 library 目录，保留各平台路由壳。复制到新电脑时使用完整技能目录。见 [安装路径](references/install-paths.md)。

### 4.1 能力矩阵

以当前平台实际可用的 Python、OpenSSH、文件和网络权限为准。见 [调用方式](references/invocation-per-platform.md)。

### 4.2 无执行能力

如实报告未执行项。没有 Python 时可按明确的原生别名做已授权的普通 SSH 检查，不自行仿制归档或自动切路。

### 4.3 文件写入限制

如果无法保留原配置或权限，停止写入并说明原因。禁止通过删除原件或降低校验要求绕过。

### 4.4 WorkBuddy 目录

使用用户级安装。项目级路径未验证。

### 4.5 平台元数据

核心 frontmatter 使用通用字段。WorkBuddy 发布需要的本地化字段独立保留在 [发布元数据](references/workbuddy.yaml) 中，按平台需要仅在分发副本合并。

## 5. 操作规则

### RULE-01 客户端身份

按对应 `IdentityFile` 核实身份。新电脑优先独立授权，文件存在不能证明授权成功。

### RULE-02 信任查询键

有 `HostKeyAlias` 时以该值查询，否则使用目标名，非默认端口使用 `[主机]:端口`。检查实际引用的各个 `UserKnownHostsFile`。

### RULE-03 授权文件

修改远端文件前在远端备份，检查末行换行，按公钥去重，保留原限制。`BatchMode` 本身不能证明用了哪把密钥。

### RULE-04 属主与权限

按实际目标用户、服务配置与系统要求核对属主。不要把普通用户文件统一改为 root 所有。改变服务配置后先验证配置，再按授权处理服务。

### RULE-05 主机信任记录

保留哈希、撤销标记、CA 规则和注释。遇到无法按原义迁移的规则停止并说明，禁止整份重写清洗。

### RULE-06 授权文件结构

分清选项、公钥类型、键和注释。损坏的条目先报告，未经授权不修补。

### RULE-07 既有授权限制

保留来源限制和强制命令，不自动增加权限更宽的重复条目。

### RULE-08 主机身份

未知或变化的指纹必须经独立可信来源确认。禁止删除旧记录或关闭校验来换取成功。

### RULE-09 凭据与隐私

不收集或展示私钥、密码和登录状态。迁移包含网络和账号信息，即使无私钥也要私密传递。禁止提交、上传或粘贴到聊天。首次接入若需交互式认证，让用户在可信客户端输入。禁止把凭据放入命令行、脚本、环境文件或日志。不要为此安装系统级工具。

### RULE-10 变更授权

一次列明同一批次内的具体影响。已授权的操作不重复询问。其他授权方向、机器或文件不能借用此批授权。

### RULE-11 执行范围

标明操作发生在本地、远程或双端，区分客户端授权与服务端权限。

### RULE-12 Windows

依据目标机实际的 `sshd_config` 和管理员组匹配规则判断生效的授权文件与 ACL，不盲改系统目录权限。

### RULE-13 合并

保留既有配置的顺序和字节。只接受可证明等价的默认项。复杂 `Include`、模式匹配、`Match` 或设备简称、口语名冲突需要单独审阅。冲突不依据临时在线状态裁决。

### RULE-14 路径策略

按 §3.5 选择路径。显式指定的路径优先于自动策略，认证方式、信任和业务操作均不自动降级。

## 6. 故障与排错

### 6.1 诊断

先查看各路由的 `status` 和当前操作。未尝试、未认证、未验证的写入不能报告为离线。

### 6.2 陷阱

TRAP-01 至 TRAP-04 详见 [故障与排错](references/troubleshooting.md)。

## 7. 维护

只在技能包内放通用规则和工具。工作区执行 `python -B scripts/verify-consistency.py --source`，已安装位点执行不带 `--source` 的版本。检查支持原有敏感值摘要环境变量，详细使用见脚本说明。历史变更记录见 [版本记录](references/history.md)。
