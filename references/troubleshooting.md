# 故障与排错 TROUBLESHOOTING

本文件为 `SKILL.md §6` 的扩写版，提供**可按真实日志串检索**的症状索引与 `TRAP-0N` 详情。
编号稳定：症状索引与陷阱详情共用 `TRAP-0N` 编号；正文引用只写编号。

> 规则：症状索引中出现的任何日志串 / 报错文本，必须是**真实可复现**的输出，且其「含义 / 归因」与实测一致。
> 本文件对每条串标注其**成功侧 / 失败侧**及根因。

## 6.1 症状索引

| 你看到的现象（真实日志串 / 报错文本） | 命中编号 | 侧别 | 一句话动作 |
|---|---|---|---|
| `debug1: hostkeys_find_by_key_cb: found matching key in <file>:<行号>` 紧跟 `Host key verification failed.` | TRAP-03（分支乙） | 失败 | 该键以**别的名字**存在于同文件；按实际查询键补 `host_key_entry` |
| `No <alg> host key is known for <host> and you have requested strict checking.` 紧跟 `Host key verification failed.` | TRAP-03（分支甲） | 失败 | key 无记录；先核验指纹再写入 |
| `debug1: Host '<host>' is known and matches the <alg> host key.` **与** `debug1: Found key in <known_hosts_path>:<line>`（**成对**出现） | TRAP-03 | **成功** | 同一 HOST_OK 分支相邻打印两条；已匹配成功，**非**失败信号 |
| `This host key is known by the following other names/addresses:` | TRAP-03（分支乙） | 失败 | 同键不同名；按查询键补条目 / 设 `HostKeyAlias` |
| `WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!` / `Host key for <host> has changed` | TRAP-03（分支丙） | 失败 | 指纹变化 → `E_VERIFY_HOSTKEY_CHANGED`，拒绝连接 |
| 追加公钥后免密登录仍失败，但文件里「看起来有」这行 | TRAP-02 / RULE-03 | 失败 | 末行缺换行致新公钥并入上一行 comment；实测 `BatchMode=yes` 复核 |
| `Permission denied` 写 `[本地]` 用户级 SSH 目录下既有文件（`icacls` 显示有 `F`） | TRAP-01 | 失败 | 换写入方式；根因未确证，禁止删重建 |
| `sshd -t` 报错，或权限 / 属主改动后免密失效 | RULE-04 | 失败 | `chown` / `chmod` + `sshd -t` 复核 |
| `known_hosts` 里混入终端错误文本 | RULE-05 | 待核对 | 保护注释、哈希和撤销记录，核实后只处理损坏的行 |
| `authorized_keys` 某行含字面 `\n` 或垃圾行（如 `install -d -m 700 /root/.ssh`） | RULE-06 | 失败（畸形） | 修复该行结构 |

## 6.2 陷阱详情

### TRAP-01 本地用户级 SSH 目录既有文件的写入方式限制

**现象**。`[本地]` 同一路径下，`<user_ssh_dir>` 里已存在的文件（`config`、`known_hosts`）与新建文件可能表现不一致。遇到过某些写入方式报 `Permission denied`，而追加模式成功。即使 `icacls` 显示当前用户有 `F`，仍需查明原因。

**作用域**：仅适用于 `[本地]` 用户级 SSH 目录下的**既有文件**；`[远程]` 文件经 `sftp` / `exec` 操作不受此限（RULE-11）。

**根因**：**未确证**。可能为进程 / 文件句柄占用 / 沙箱等层限制之一，不得断言为单一「沙箱 / 进程层限制」。

**应对优先级**：

1. 编辑器改写；
2. 追加模式（Python `open(path, "a")`）而非「读出全文再回写」；
3. 申请沙箱升级；
4. 仍失败 → `E_PLATFORM_SANDBOX_DENIED_WRITE`；**禁止**「删除重建」或「整份覆盖」。

**要确证还需（未验证）**：失败时完整异常与 `errno`、句柄占用快照（`handle.exe` / `openfiles`）、只读属性（`attrib`）、不同写入 API 对照实验。

### TRAP-02 `authorized_keys` 末行缺换行 → 追加并入上一行注释字段

**现象**：`[远程]` 用 `>>` 追加到末行**没有换行符**的 `authorized_keys` 时，追加内容会**整体并入上一行的注释字段（comment）**。

**机制（已用 `ssh-keygen -l -f` 解析实验确证）**：

- `authorized_keys` 每行语法为 `<options(逗号分隔)> <keytype> <base64> [<comment…>]`，comment **吞到行尾**。
- 因此追加文本整体成为上一行的 comment，**不被解析为独立 key**。
- 后果：**新公钥静默失效**；**旧公钥与旧规则完好无损**。

**已废止的旧表述（方向性错误）**：原规范称「旧规则被破坏 / 被冒用 / 新公钥被套上包装器 / 包装器失效后获得意外通道」。实验显示：首行 `command="/bin/false",restrict ssh-ed25519 <OLD> oldcomment`（无换行）后 `>>` 追加 `ssh-ed25519 <NEW> newcomment`，`ssh-keygen -l` **仅解析出 1 条** key（指纹 = OLD，comment = `oldcomment…ssh-ed25519 <NEW> newcomment`）。

**修复法（关键：禁止删规则行）**：

- 从被污染行中**切除追加进来的尾部**；或**按备份整体回写**。
- **绝不允许「删除被粘连的那一行」**——被粘连的就是那条真实规则行本身（可能是生产 forced-command 规则），删除它会**删掉生产规则**。

**正确预防**：RULE-03 —— 追加前判末行换行（`sftp.open(path,"rb").read().endswith(b"\n")`），不足则先补换行；在**远程主机**先备份；追加后以 `BatchMode=yes` 实测自检。

### TRAP-03 `known_hosts` 主机名 / 别名不匹配

**根因**：该主机的键**未按被查询的主机名登记**。同一根因在 `StrictHostKeyChecking` 两个取值下走**两条都是失败侧**的分支，两条症状串都须覆盖。

**分支甲**（`StrictHostKeyChecking=yes`，key 无任何记录）：

```text
No <alg> host key is known for <host> and you have requested strict checking.
Host key verification failed.
```

→ 处理：先核验指纹，再写入（RULE-08）；首连无记录 → `E_VERIFY_HOSTKEY_UNKNOWN`。

**分支乙**（`StrictHostKeyChecking=ask`，默认；key 已以**别的名字**存于同一文件）：

```text
debug1: hostkeys_find_by_key_cb: found matching key in <file>:<行号>
Host key verification failed.
```

并常伴随：

```text
This host key is known by the following other names/addresses:
```

→ **这是失败侧的定位线索，不是成功信号**。含义：此键以**别名**存在于同一文件（条目写的是别名、而查询用的是 IP），是「同一 key、不同主机名」。
→ 处理：按**实际查询键**补条目（RULE-02）。

**成功侧（成对出现）**：同一 `check_host_key()` 的 HOST_OK 分支**相邻打印两条**（两条同属成功侧，须一并识别，勿把其中任一条当失败信号）：

```text
debug1: Host '<host>' is known and matches the ED25519 host key.
debug1: Found key in <known_hosts_path>:<line>
```

**重要更正**：`found matching key in <file>:<行号>` **不是**「公钥匹配成功」的信号——它在**失败侧**（分支乙）。而 `Found key in <path>:<lineno>` 属**成功侧**，与 `Host '<host>' is known and matches the <alg> host key.` 由同一 HOST_OK 分支**成对打印**。旧文档 / 旧审计把 `found matching key in …` 当成成功串并据此推断「公钥匹配成功但主机名不匹配」，属归因反向，已更正。

**分支丙**（指纹变化）：

```text
WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!
Host key for <host> has changed
```

→ 返回 `E_VERIFY_HOSTKEY_CHANGED` 并**拒绝连接**。

**正确写入策略（RULE-02，更正旧 D6）**：按**实际查询键**写 `host_key_entry`——默认 = 实际连接主机名（通常为 `HostName`，如 IP）。**仅当**设置了 `HostKeyAlias`（或以别名作为查询键）时，才**再补**别名条目。「必须同时写别名与 IP 两条」是**过度约束**，予以废止。

### TRAP-04 配置、连通性与授权是三项检查

`plan` 成功只表示本地选路有依据。`ssh -G` 也不验证网络、身份或登录。`verify` 必须在实际发起连接的新电脑上运行。`missing_identity` 表示缺少本地身份文件。`missing_host_trust` 时核对所有已配置的信任文件，不能接受未知指纹来继续。

如果 `transfer` 的 LAN 候选遇到主机指纹变化或认证失败，先停止该设备的操作。`unconfirmed` 包括握手中断等无法确定阶段的情况。单独的 `Connection closed by ...` 不足以判断阶段。只有本机 OpenSSH 确认对方在发送 SSH 版本信息前关闭连接，才记为 `closed_before_banner`。此时仅限自动传输选路可以改试同设备的 Tailscale 路径。显式指定的路径始终不切换。Tailscale 地址本身不能证明目标运行了原生 Tailscale SSH 服务。

## 6.3 与规则条款的交叉引用

| 症状 / 场景 | 对应规则 |
|---|---|
| 装了公钥仍不走密钥 | RULE-01（用对公钥）、RULE-03（自检） |
| 免密忽然失效 | RULE-04（属主 / 权限 + `sshd -t`） |
| `known_hosts` 报错 / 污染 | RULE-02（写入策略）、RULE-05（清理） |
| 追加公钥出乱 | RULE-03（末行换行 + 远程备份）、RULE-07（前置探测） |
| 首连指纹不确定 | RULE-08（先核验后写入） |
| 写入被拒 / 沙箱 | TRAP-01、`E_PLATFORM_SANDBOX_DENIED_WRITE` |
| 凭据落盘风险 | RULE-09（脱敏 / 拒绝落盘） |
