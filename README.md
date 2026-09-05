# SSH Device Connection

一个面向 Codex Agent 的跨平台 SSH 设备连接与迁移 Skill。

## 目标

让一台已经配置好的 Agent 可以把自己的 SSH 工作环境迁移到另一台 macOS 或 Windows 设备。新设备安装 Skill 并导入迁移包后，可以继续复用原有设备别名、连接配置、私钥和主机信任记录，不需要逐台重新配置。

## 迁移包

默认文件名：

```text
ssh-device-migration.zip
```

迁移包由 Agent 根据当前 SSH 配置的实际依赖生成，可能包含私钥。项目不保存真实迁移包、私钥、`known_hosts` 或 `authorized_keys`。

## 项目边界

- 使用系统标准 SSH 配置，不维护独立设备清单；
- 不依赖 Python、PyYAML 或自定义 backend；
- 支持导出、导入、合并和连接验证；
- 支持当前设备作为 SSH 目标；
- 不替用户判断普通远程读写操作是否安全；
- 不把真实凭据提交到仓库。

## Skill 文件

- [`SKILL.md`](./SKILL.md)：运行时行为规范。
- [`agents/openai.yaml`](./agents/openai.yaml)：Skill 的界面元数据。

## 当前状态

项目初始化于 2026-09-05，下一步是进行本地 Skill 校验、补充真实迁移场景测试，然后提交到 Gitee。
