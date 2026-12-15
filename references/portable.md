# 选路与换机操作手册

## 先分清三件事

1. **名字能否解析**。`plan` 在本地读取受支持的配置与公开主机信任条目。它不联网。
2. **能否登录**。`verify` 默认通过当前用户的 OpenSSH 执行 `hostname`，用退出码和非空返回确认本次检查。它不证明任意目录可读写，也不报告具体使用了哪把密钥。
3. **业务是否完成**。拿到 `selected` 后，用同一别名和严格的主机校验执行用户交代的操作，单独检查其结果。超时后先弄清执行状态，不自动重放。

下面的命令都从 `SKILL.md` 所在目录运行。在其他目录调用时，给脚本和包传完整路径。使用 `python -B` 或 `python3 -B`。Windows 上可将 `python -B scripts/ssh_devices.py` 替换成 `pwsh.exe -NoProfile -File .\scripts\ssh_devices.ps1`，自动查找已有运行环境。无需安装第三方 Python 包。`ssh-keygen` 用来查询公开的主机记录。

## 当前电脑

```sh
python -B scripts/ssh_devices.py doctor studio laptop
python -B scripts/ssh_devices.py plan studio laptop
python -B scripts/ssh_devices.py verify studio --timeout 10
python -B scripts/ssh_devices.py verify studio --task transfer
python -B scripts/ssh_devices.py verify studio --via ts
```

`doctor` 不联网，也不修改文件。省略设备名只检查工具和可解析配置数量。有设备名时，逐台核实是否有本地身份文件和匹配的主机信任记录。`network_checked=false` 表示尚未测试网络。`sftp` 仅用于文件验收。`plan` 允许在身份文件尚未准备好时查看计划。

需要区分设备是否在 Tailscale 中可见时，使用 `doctor studio --tailscale` 读取本机客户端状态。`registered_endpoint` 按已登记的 Tailscale 端点匹配。尚无该路径时，`exact_name` 仅表示完整设备名唯一匹配。`ambiguous` 或 `not_listed` 表示无法唯一确认。`online` 来自客户端的当前状态，未发起连接。工具不按数字尾号猜测设备，不输出其他节点，也不把网络名称自动加入 SSH 配置。即使 `online=true`，缺少 SSH 配置仍返回 `no_config`。

| 诊断结果 | 下一步 |
|---|---|
| `no_config`、`empty_config` | 当前系统用户缺少配置或没有显式设备。先在旧电脑预览目标范围，按授权迁移或登记 |
| `alias_not_registered` | 已有配置，但没有这个称呼。核对导出预览的 `usable_alias` |
| `missing_identity` | 核对当前用户的身份文件和独立授权。导入前可用 `--bind` 选择本机已有身份 |
| `missing_host_trust`、`host_key_changed` | 暂停该设备的连接，通过可信渠道核实主机身份 |
| `destination_defaults_need_review` | 原有默认项可能覆盖新条目，保留原文件，单独核对 |

`studio` 是示例。使用 SSH 中已登记的字面别名，或能唯一对应 `studio-ts`、`studio-lan`、`studio-win` 的简称。`"Studio Windows"` 作为一个参数传入时，工具会检查已登记的 `studio-win` 或 `studio-windows`。若指向不同设备，会停止并要求使用完整别名。未登记的设备编号或名称不能直接当作网络地址。一个 `Host` 可以有多个别名。相同账号、身份文件和主机查询键是分组条件，主机信任还要核验。已有 `ssh <名称>` 的行为不受影响。

| 请求 | 候选顺序 | 缺少路径时 |
|---|---|---|
| 普通会话 | 已登记的 Tailscale → LAN | 只有独立直连时，沿用原连接 |
| `--task transfer` | LAN → Tailscale | LAN 未登记也可完成 |
| `--via ts`、`--via lan`、`--via wan` 或带路径后缀的别名 | 仅指定路径 | 报未登记或不可用 |

公网不作为自动回退。路径类型按配置地址判断，Tailscale 专用域名和常用地址段是线索，不证明在线、同属一个网络或开启原生 Tailscale SSH。其他 VPN 也可能使用共享地址段。短 DNS 名称不能证明走 LAN 或 tailnet。确认目标后优先使用完整 MagicDNS 名。工具不改网络路由，不跑带宽测试，`transfer` 仅为连接选择策略。

`--timeout` 为每条连接的建连超时秒数，范围 1 至 30，默认 6。另有整体进程时限。`unreachable` 限于明确的建连前网络错误。自动传输选路时，若本机 OpenSSH 确认 LAN 在对方发送 SSH 版本前就关闭了连接（`closed_before_banner`），可继续验证同设备的 Tailscale 路径。原始诊断留在内存中。`host_key_changed`、`host_key_unverified`、`authentication_failed`、`unconfirmed`、`timeout_unconfirmed` 一律停止。缺少身份或信任文件也不尝试其他账号。对于 Tailscale 原生 SSH、硬件密钥和交互式登录，改用对应的已授权原生流程。

## 文件往返验收

仅在获准创建和清理临时测试文件时使用。连接选择自动采用 `transfer` 策略。也可指定 `--via ts` 或 `--via lan`，单独验收一条路径。

```sh
python -B scripts/ssh_devices.py verify studio laptop --roundtrip
```

登录成功后，工具在所选别名的 SFTP 起始目录内新建一个带随机后缀的 `ssh-check-` 子目录。建目录失败就停止。工具只写入该目录下的 64 KiB 随机文件，回读后删除该文件和空目录。`sha256_match=true` 证明往返内容一致，`cleanup_verified=true` 证明清理成功。两项均通过才报告成功。测试不涉及用户业务文件，也不代表其他目录可写或某条路径更快。

若超时、中断或清理未确认，按 `check_directory` 核对本次目录。不要按前缀批量清理。`previous_roundtrip_incomplete` 表示同一批请求中该设备已有未完成的写入测试，其他别名也暂停写入。`reused_result_from` 表示该路径已在本批验证成功，无须重复写入。其他设备照常检查。

## 旧电脑导出

```sh
python -B scripts/ssh_devices.py export studio laptop --via ts
python -B scripts/ssh_devices.py export studio laptop --via ts --output devices.zip
```

第一条只预览，`written=false`。检查 `scope` 的路径、别名和 `address_aliases`（隐藏的地址别名数量）。`--via ts` 只迁 Tailscale 路径，可以在之后为有需要的设备单独迁 `--via lan`。若有设备缺少指定路径，整批停止。省略 `--via` 会选择设备的全部关联路径，包括已登记的公网入口。指定 `-ts`、`-lan`、`-wan` 或明确的 IP 别名只选那个 `Host` 块，块内其他别名也会保留。若只允许导出其中部分别名，先停止。第二条带 `--output`，会创建新包，拒绝覆盖已有文件。只在用户明确要求导出且选中范围正确时使用。

查看 `selectors`。`name_preserved` 表示只安装这批配置时，工具能否继续用原称呼指向同一设备。若为 `false`，在新电脑使用 `usable_alias`。工具保留原始 `Host` 大小写。新机若已有同名、简称或口语名冲突，导入预览会单独报告。

保留最后一条返回的 SHA-256。通过受信任的独立方式核对导入端收到的包。仅查看接收包自己的摘要无法证明其来源。v2 ZIP 没有加密，包含账号、地址、身份文件名、公开主机密钥等个人环境信息。即使只选 Tailscale，`HostKeyAlias` 也可能用原有地址作为信任查询键。请私密传送，勿提交到仓库或发到聊天。包内不含客户端私钥、密码、授权文件、服务端私钥及 Tailscale 登录状态。

## 新电脑导入

先准备 OpenSSH。使用 Tailscale 时，新电脑需独立加入获准网络。新电脑可以使用自己的 SSH 身份。获得远端授权是独立动作，导入不会代办。

```sh
python -B scripts/ssh_devices.py validate devices.zip
python -B scripts/ssh_devices.py import devices.zip
python -B scripts/ssh_devices.py import devices.zip --bind old_key=new_key
```

`validate` 只读验证格式和内容。旧 v1 可能含私钥或任意配置，`legacy_layout_only` 仅表示辨识了结构，`can_import=false`。不要执行其中的指令。优先回原电脑重新导出。不把旧包内凭据放进新包。

预览返回 `add`、`unchanged`、`conflicts`、`missing_local_identities`。路径会改成新机的 `~/.ssh/文件名`。**首次应用前**决定本机身份映射，`--bind` 两侧仅填文件名，可重复传入。关联到正确的新机身份，不要依据文件同名推断已经获得授权。应用后改变映射属于修改现有别名，会被合并器视为冲突。缺少身份文件可完成离线合并，登录仍待授权。

核对预览、获得配置写入授权后，用源端独立核实的 64 位十六进制摘要替换下方占位，并保留预览使用的相同映射。没有映射时省略 `--bind`。

```sh
python -B scripts/ssh_devices.py import devices.zip --bind old_key=new_key --apply --sha256 SOURCE_SHA256
python -B scripts/ssh_devices.py verify studio laptop
```

同名等价的别名跳过，含义、信任或路径分组冲突会阻止整批应用。新增的信任文件按包摘要单独命名，不覆盖默认 `known_hosts`。已有主配置先做本地备份。旧条目保留原顺序，工具对拟新增条目逐别名运行 `ssh -G`。确认包已应用后，再实测新电脑。`login_verified=null` 表示未验证。

**回退**。记录 `backup` 和本次新增的别名。先检查导入后有无其他改动。原配置未再变化时，可按用户授权恢复备份。有新改动则保留它们，仅撤销本次加入的条目。首次创建没有旧配置可恢复。独立信任文件不影响未引用它的设备，清理前确认没有引用。写入异常时先复查实际文件和导入预览，避免覆盖并发改动。

## 自动化边界

- 普通显式 `Host` 块需有 `HostName`、`User`、单个 `IdentityFile`、`IdentitiesOnly yes`。支持 `Port`、`HostKeyAlias`、多个 `UserKnownHostsFile`、`ServerAliveInterval` 和 `ServerAliveCountMax`。本机信任由 `ssh-keygen -F` 按实际查询键查找，包括哈希记录和非标准端口。新包仅写匹配的主机密钥，不复制整份信任文件。
- 支持上述字段的全局及 `Host *` 静态默认项，标量按最先适用的值解析。重复别名单独阻止。合并时仅允许已确认与新条目等价的 `IdentitiesOnly yes`、`StrictHostKeyChecking yes` 默认项。其他默认项需先单独核对。
- 迁移只接受 SSH 目录内的顶层静态 `Include`。在 macOS 和 Linux 上，当前用户实际配置中的顶层绝对路径还可用于 `doctor`、`plan` 和 `verify`。仅接受家目录内、当前用户所有、其他人不可写且不为符号链接的 `config`、`ssh_config` 或 `.conf` 文件。复杂 `Match`、其他通配 `Host`、条件包含、多身份、证书、代理、CA、撤销标记和不一致的信任记录均需单独审阅。
- `--ssh-dir` 在子命令前传入，用于离线操作及隔离测试，建议使用某用户目录下的 `.ssh`。`verify` 拒绝自定义 SSH 根目录，以免验证落在另一个用户的环境中。
- JSON 的 `ok` 只对应当前操作。正常完成返回 0，失败返回 1，命令参数错误返回 2。部分设备失败时读取每台的 `results`。日志只摘要报告，原始路径、地址、账号和指纹不要原样转发给无关接收者。

## 包格式

v2 顶层 `ssh-device-migration/` 下仅允许 `manifest.json` 和 `profiles.json`。前者含 `format`、`routes` 和 `profiles_sha256`。后者为路由数组，仅保留 `aliases`、`host`、`user`、`port`、`pin`、`identity`、`alive`、`trust`。不解压到文件系统，不调用导入内容中的指令。压缩包和展开数据各限 8 MiB，最多 256 条路径、1024 个别名。
