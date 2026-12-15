# SSH Device Connection 3.1

用设备名找到已登记的 SSH 连接，按任务选择 Tailscale 或局域网。换电脑时，可以把选中设备的连接配置和已核验的主机信任记录带过去。新电脑独立取得登录授权。

## 直接对 Agent 说

- 「连接 studio，看看任务进度。」普通会话优先走已登记的 Tailscale 地址。
- 「把大文件传到 studio。」先验证可用的局域网路径，缺少 LAN 时照常使用 Tailscale。
- 「只检查 studio 的 Tailscale 登录。」只走指定路径，失败也不换路。
- 「检查新电脑能否连接 studio。」离线核对客户端准备情况，按要求验证登录。
- 「给 studio 做一次文件读写验收。」用随机文件往返校验，清理完成才算通过。
- 「我要换电脑，先只预览 studio 和 laptop 的 Tailscale 连接。」不联网，不生成文件。

原有 `ssh studio` 和业务脚本保持原本的行为。上面的选择发生在调用 Skill 时。配置仍由当前系统用户的 OpenSSH 管理，多个 Agent 可以共享，不需要维护额外设备库。

## 六个入口

在技能根目录运行。需要 Python 3.9+、OpenSSH 的 `ssh` 与 `ssh-keygen`。示例中的 `studio`、`laptop` 是虚构别名。macOS 和 Linux 可以使用 `python3`。

在 Windows 上优先使用下面的入口。它能找到现有的 Python、Codex 或 DeepSeek 内置运行环境。后续示例中的 `python -B scripts/ssh_devices.py` 也可以替换成这个 PowerShell 入口。

```powershell
pwsh.exe -NoProfile -File .\scripts\ssh_devices.ps1 doctor studio
```

```sh
python -B scripts/ssh_devices.py doctor studio laptop
python -B scripts/ssh_devices.py doctor studio --tailscale
python -B scripts/ssh_devices.py plan studio laptop
python -B scripts/ssh_devices.py verify studio --task transfer
python -B scripts/ssh_devices.py export studio laptop --via ts
python -B scripts/ssh_devices.py validate devices.zip
python -B scripts/ssh_devices.py import devices.zip
```

上例中只有 `verify` 联网，它对指定设备执行只读 `hostname`。有临时写入授权时，`verify studio --roundtrip` 可额外通过 SFTP 写入、回读和清理 64 KiB 的随机文件，返回 SHA-256 比对和清理结果。`--via ts` 或 `--via lan` 可单独验收一条路径。

`export` 默认预览。`selectors` 会指出换机后哪些称呼仍能使用。指定新文件 `--output devices.zip` 才写包。`import` 默认预览，实际合并还需 `--apply --sha256` 和来自源电脑的可信摘要。完整步骤见 [迁移和选路说明](references/portable.md)。

## 换电脑时怎么选

先在新电脑安装完整技能并取得 Tailscale 访问权。旧电脑用 `export ... --via ts` 只选 Tailscale 路径。新电脑导入后，用自己获准的 SSH 身份逐台验证。平时在固定局域网传大文件的设备，可以另外用 `--via lan` 增量补入。选择全部路径时省略 `--via`，先核对预览是否含历史地址或公网入口。

在同一电脑上换会话时，Agent 只要能加载此技能并使用同一份 OpenSSH 配置，就能重新解析这些设备。若平台没有自动调用，可以说「用 ssh-device-connection 检查 studio 的 SSH 登录」。无需复制上次的聊天记录。

### 使用前要知道

- Tailscale 是可选网络层。新电脑需要独立获得网络访问权。只有局域网或已有独立直连的设备也可以使用。
- v2 ZIP 含设备地址、账号、身份文件名和公开主机密钥，**没有加密**。请私密传输，不提交或上传。包不含客户端私钥、密码、服务端授权文件或 Tailscale 登录状态。
- 迁移只处理可证明语义的显式 OpenSSH 配置。复杂规则需要人工确认。v1 旧包只识别目录结构，不解压或自动执行。建议从原电脑重新生成 v2 包。
- 认证失败、主机身份异常或远程执行结果不明时，停止该设备的动作。已发出的业务命令不自动重试。

## 安装与维护

Magpie 只维护 library 单源，各 Agent 的路由壳保留。没有 Magpie 时，安装完整技能目录。不要把个人设备数据放进技能目录。详见 [安装路径](references/install-paths.md)、[平台调用](references/invocation-per-platform.md) 与 [执行边界](references/execution-boundaries.md)。

| 检查 | 命令 |
|---|---|
| 当前工作区的契约、配套文件和敏感内容 | `python -B scripts/verify-consistency.py --source` |
| 已安装位点、路由壳和 Magpie 单源 | `python -B scripts/verify-consistency.py` |
| 模拟设备、选路、只读预览、导入、冲突和重复执行 | `python -B -m unittest discover -s tests -v` |

[技能入口](SKILL.md) · [Agent 契约](references/contract.md) · [故障排查](references/troubleshooting.md) · [版本记录](references/history.md) · [MIT 许可证](LICENSE)
