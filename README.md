# SSH Device Connection

一个**跨 agent 平台通用**的 SSH 设备连接与迁移技能（Skill）。

平台覆盖为**动态口径**：以本机 magpie `~/.config/magpie/library.json` 挂载的 agent 清单为准（截至 2026-12-01 实测 **15 个 agent**，取值来源与清单见 `SKILL.md §4.1`）；本仓库文档按已实测适配的平台（codex / opencode / Claude Code / WorkBuddy / DeepSeek Harness）维护能力矩阵。

结构为「**单源核心 + 平台薄适配层**」：技能内容只维护**一份**（magpie library 单源；各平台端点是 7 行路由壳，只做指路——见 `SKILL.md §4.0`），平台差异全部下沉到 `references/` 适配文件与 `agents/openai.yaml`。

## 目标

让一台已经配置好的 Agent 把自己的 SSH 工作环境迁移到另一台 macOS / Windows 设备。新设备安装技能并导入迁移包后，可继续复用原有设备别名、连接配置、私钥与主机信任记录，不需要逐台重新配置。

## 它做什么

- 识别用户指定的 SSH 设备，复用当前系统用户已有的 SSH 配置与凭据；
- 在 macOS / Windows / Linux 之间导出、导入、合并 SSH 连接环境（`export` / `import` / `merge`）；
- 新增单台设备（`add_device`），装公钥免密并验证；
- 配置当前设备作为 SSH 目标（`configure_as_target`）；
- 验证连接与远程读写能力（`verify` / `connect`）。

## 它不做什么

- 不维护独立的设备清单 / inventory（SSH `Host` 别名即设备标识）；
- 不替用户判断普通远程操作是否安全，不拦截用户明确要求的普通读写；
- 不自动扫描网络，也不静默修改其他设备。

## 支持的平台

平台覆盖为**动态口径**：以本机 magpie `~/.config/magpie/library.json` 中 `skills[ssh-device-connection].agents` 的实际清单为准，本节**不写死数字**（口径与 `SKILL.md §4.1` 一致；最近一次实测快照见文首引言）。能力差异记录仅覆盖已实测适配的平台（codex / opencode / Claude Code / WorkBuddy / DeepSeek Harness，能力矩阵见 `SKILL.md §4.1`）；其余已挂载 agent 复用同一 library 单源，暂无独立能力差异记录。

## 依赖

与 `SKILL.md` frontmatter `compatibility` 逐项对应：

- **OpenSSH 客户端**（`ssh` / `sftp` / `ssh-keygen`）：连接、传输与密钥操作；
- **shell 执行能力**：本地 / 远程命令执行；无执行能力的平台进入只读降级模式（`SKILL.md §4.2`）；
- **用户级 SSH 目录读写**（`~/.ssh` / `%USERPROFILE%\.ssh`）；
- **paramiko（可选 fallback）**：密码认证路径在无 `sshpass` / `plink` 时使用，仅限隔离 venv。

工具脚本额外依赖：`scripts/verify-consistency.py` 需 Python 3（纯标准库）；`scripts/validate_migration_package.sh` 需 POSIX `sh` 与 `unzip` / `zipinfo` / `ssh`。

## 安装

最短路径见 `references/install-paths.md`（逐平台发现目录、magpie 单源 / skill-router / 路由壳拓扑、手工安装说明）。要点：

- **magpie 机器**：平台端点是 **7 行路由壳 ≠ 真实内容**——**不要**把全文手工复制去覆盖平台端点的路由壳；更新技能 = 更新 library 单源（或经发布管线从仓库分发）。
- **无 magpie 的机器**：把 `ssh-device-connection/` 整目录复制到该平台的发现目录即可（见 `references/install-paths.md`），核心区不修改任何字节；此时形成平台副本，跨机一致性靠 `scripts/verify-consistency.py` 自查。

## 安全边界

- 迁移包默认文件名为 `ssh-device-migration.zip`，**可能包含私钥**（现状保持）；
- 迁移包**必须**由用户自行通过安全渠道传输，**不得**提交到代码仓库、发布包或聊天文本；
- 迁移包清单只列**文件名与指纹**，**绝不**含私钥内容；
- 密码仅存于内存 / 会话，禁止落盘（见 RULE-09）。

## 目录与文件

- `SKILL.md`：运行时行为规范（■核心：契约 + 流程 + 规则 + 排错）。
- `README.md`：本文件（人读入口）。
- `references/contract.md`：调用契约 SSOT（触发 / 输入 / 输出 / 错误码）。
- `references/troubleshooting.md`：症状索引 + TRAP 详情。
- `references/install-paths.md`：安装路径映射（按实测重写，含 magpie 单源 / skill-router / 路由壳拓扑）。
- `references/invocation-per-platform.md`：逐平台触发方式（适配层）。
- `references/execution-boundaries.md`：逐平台沙箱 / 审批 / 超时边界（适配层）。
- `scripts/verify-consistency.py`：跨平台一致性自查（漂移检测，Python 3 标准库）。
- `scripts/validate_migration_package.sh`：迁移包完整性校验（校验 `ssh-device-migration.zip` 的非秘密结构；POSIX `sh`）。
- `agents/openai.yaml`：Codex 专属适配层（其余平台忽略）。
- `.gitignore`：忽略迁移包与凭据落盘产物。
- `LICENSE`：MIT 许可证全文。

> 安装方式见上「安装」一节（**路由壳 ≠ 真实内容**）。

## 去哪看

- 调用契约（触发 / 输入 / 输出 / 错误码）→ `SKILL.md §0` 或 `references/contract.md`。
- 平台差异与适配 → `SKILL.md §4` 与 `references/` 下的适配文件。
- 排错 → `SKILL.md §6` 或 `references/troubleshooting.md`。

> 本 README 不含「当前状态 / 下一步」类会腐烂的叙述；版本与变更记录见 `SKILL.md §7.4`（单一事实源）。
