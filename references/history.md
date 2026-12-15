# 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-09-05 | 1.x | 项目初始化；单平台（Codex / workbuddy）SSH 连接与迁移规范 |
| 2026-10-05 | 2.0.0 | 跨 agent 平台通用化：规范子集 frontmatter + §0 契约块 + 平台适配层；吸收只读审计 D1–D11 / M1–M7（更正 TRAP-02 机制、TRAP-03 双分支与 `known_hosts` 策略、补权限 / 结构 / 指纹校验） |
| 2026-10-06 | 2.1.0 | 收口：补 WorkBuddy 发布字段 `description_zh` / `description_en`（§4.5 说明各平台容忍差异）；运行时机制入核心区（RULE-CRED-01 ~ RULE-CRED-04：零凭据载体 / 自查脚本 / `WB_KNOWN_SECRET_SHA256` 外部注入 / 密码路径与系统级工具禁令）。（历史注：2.0.0 / 2.1.0 当时的分发动作以平台副本同步方式进行，该模型已于 2.2.0 废止） |
| 2026-12-02 | 2.2.0 | 安装模型改写为 magpie 单源路由（新增 §4.0）；平台口径动态化（以 `library.json` 为准，不写死平台数）；`references/install-paths.md` 按实测重写；自查脚本加降级（PASS / FAIL / SKIP 三态，缺位点不崩）；恢复 A 代安全与运维细节（ZIP 路径校验 / staging 纪律 / `ssh -G -F` 检查 / `Include` 顺序 RULE-13 / 外部依赖清单 / `administrators_authorized_keys`）；修复 `<user_ssh_dir>` 解析失锚（§2 补 Windows / macOS / Linux 落地规则）；补齐 `MAGPIE_LIBRARY_JSON` 覆盖入口（`verify-consistency.py` 支持环境变量覆盖 library.json 路径，读不到告警后回退、不静默）与恢复 `scripts/validate_migration_package.sh`（自 A 代老版逐字节恢复）；发布前补齐（同版本 2.2.0 内）：补记新增的 `.snapshots/` 忽略规则（施工快照不入库）；§7.3 两工具条目按脚本实际能力重写（删除 `validate_migration_package.sh` 并不存在的权限校验宣称，逐项对齐实查行为）；新增 `LICENSE`（MIT 全文，版权人取仓库既有 git 身份）；`verify-consistency.py` 识别 magpie 路由壳（壳位点记 SKIP 并新增「指路目标存在且可穿透」检查，真全量检查一项不削弱；修复错误码令牌正则从 `MAGPIE_LIBRARY_JSON` 中截出伪错误码的误报）；README 增补「支持的平台 / 依赖 / 安装」三节；修复 `skills: null` 崩溃（`verify-consistency.py` 对 `library.json` 中 `skills` 为 `null` / 缺失 / `[]` 三态均不再抛 `TypeError`，改为打印明确告警后按 0 个挂载技能回退内置清单） |
| 2026-12-04 | 2.3.0 | 新增 RULE-14 / TRAP-04：tailnet 地址作**可选补充路径**登记（有则登记 `<alias>-ts`、无则静默跳过、不阻塞不告警、不自动发现）；明确 `ssh -G` 不验网络、tailnet 别名的「语法通过」非可用证据；声明原生 Tailscale SSH 服务不经 `authorized_keys`，不属本技能公钥装载路径；新增 §3.5 经 Tailscale 连接目标机器的补充流程（**分层语义**：Tailscale 负责跨网域 / 跨公网互联、SSH 负责系统级操作与权限；前置条件 / 两条路径选择 / `tailscale ssh [user@]<device>` 与 `ProxyCommand tailscale nc %h %p` 用法 / 失败分类不新增错误码） |
| 2026-12-15 | 3.0.0 | 新增按身份分组的计划与登录验证、任务选路、v2 无私钥迁移与幂等合并。工作区自检独立于安装位点。平台发布字段独立保存。 |
| 2026-12-15 | 3.0.1 | 新增 Windows 入口，可使用已有的 Codex 或 DeepSeek Python。支持核对用户级共享目录里的独立安装。首次使用时区分技能安装、设备登记和登录授权。 |
| 2026-12-15 | 3.1.0 | 新增离线 `doctor` 和显式 `verify --roundtrip`。支持静态默认项并隔离无关的重复别名。迁移保留大小写，显示筛选路径后仍可用的称呼，阻止口语名改指和默认项覆盖。单独选路不再受其他线路重复影响。验证写入结果不明后，阻止同批次从其他别名重试。 |
