#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台技能一致性自查（漂移检测）。

仅使用 Python 3 标准库。检查项（对**真全量副本**位点执行；magpie 路由壳
位点记 SKIP 并改查「指路目标可穿透」，见下方「平台口径」）：
  1. 各真全量副本位点 SKILL.md 的 frontmatter 只含规范白名单键
     （name/description/description_zh/description_en/license/compatibility/metadata）；
     且不得含任何 Claude-Code-only 字段（argument-hint / when_to_use / paths /
     allowed-tools 等，黑名单，见 check 1）——黑名单保持判红。
  2. name 为 kebab-case 且等于目录名
  3. description 长度 <= 500 字符
  4. §0 契约块可被「## 0.」→「## 1.」独立截出，含四个固定子标题，且不含散文
  5. action 7 值闭集与错误码闭集在 §0 与 references/contract.md 中逐字一致
  6. 错误码命名符合 E_<DOMAIN>_<CONDITION>，DOMAIN ∈ {ARG,CONN,AUTH,VERIFY,PLATFORM}
  7. 核心区（LOCK）文件在真全量副本位点间 md5 一致（路由壳不参与内容比对）
  8. 锚点闭集：被引用的 TRAP-0N / RULE-0N / §编号 都有定义
  9. §3 标准流程每个编号步骤行恰好一个作用域标签
  10. 凭据守卫：已安装平台位点下全部文件（含 references/ scripts/ agents/ .gitignore）
      不得命中私钥标记 / **真实形态**明文口令字面量 / 真实 IPv4（保留段除外）。
      占位符 / 脱敏写法（<...>、***、…、${VAR}/$VAR/{{var}}、REDACTED/CHANGEME/…、xxx）
      视为合法文档示例，放行（治误报面）；私钥标记与非保留段 IPv4 仍判红。
      「已知敏感值」判据为可选外部注入（环境变量 WB_KNOWN_SECRET_SHA256，
      逗号分隔摘要），默认空 ⇒ 静默跳过；脚本自身不内联任何真实 IP / 口令
      （明文 / Base64 / 摘要一律不内联 —— 摘要可离线爆破，等效披露）。

平台口径（动态）：
  - 平台清单**优先读本机 magpie `~/.config/magpie/library.json`** 中
    `skills[ssh-device-connection].agents`，映射到已知用户级技能位点；
  - 可用环境变量 **MAGPIE_LIBRARY_JSON** 覆盖 library.json 的路径
    （例：MAGPIE_LIBRARY_JSON=/path/to/library.json python3 verify-consistency.py）；
  - library.json 不可读 / 无该技能条目时，**先打印明确告警**，再回退到内置硬编码清单
    （绝不静默回退）；
  - 未安装（目录 / SKILL.md 缺失）的平台位点记 **SKIP**（不算失败、不中断、
    不抛栈），依赖该位点的检查项同样降级为 SKIP；
  - **路由壳识别**：magpie 平台端点的 7 行路由壳（frontmatter 含
    `disable-model-invocation: true`、正文为指向真实 SKILL.md 的一句指路语；
    形态见 SKILL.md §4.0）**不是真全量副本**——frontmatter 白名单 / 核心区
    md5 一致等「真全量」检查对壳记 **SKIP**（附原因），不判 FAIL；但壳必须
    指路到**存在且可穿透**的真实 SKILL.md（目标缺失 / 不可读 / 仍为壳 ⇒
    FAIL）。真全量副本的既有检查一项不削弱。
  - master（主版）优先取 magpie library 单源目录，其次取任一**真全量**平台
    位点（路由壳不作主版）。

用法：python3 verify-consistency.py [--source]。--source 只检查脚本所在项目。
环境变量：MAGPIE_LIBRARY_JSON —— 覆盖 magpie library.json 的读取路径
  （默认 ~/.config/magpie/library.json）。设置后脚本从该路径读平台清单；
  读不到 / 非法 JSON / 无 ssh-device-connection 条目时打印明确告警，
  再回退到内置硬编码平台清单（绝不静默回退）。
退出码：0 = 已执行检查全部通过；1 = 有失败项（或无任何可检查对象）。
"""

import argparse
import hashlib
import json
import os
import re
import sys

HOME = os.path.expanduser("~")

# --- 平台口径（动态：优先 magpie library.json，回退硬编码） ---
# 可用环境变量 MAGPIE_LIBRARY_JSON 覆盖 library.json 的读取路径（未设置用默认路径）
_DEFAULT_MAGPIE_LIBRARY_JSON = os.path.join(HOME, ".config", "magpie", "library.json")
MAGPIE_LIBRARY_JSON_ENV = "MAGPIE_LIBRARY_JSON"
MAGPIE_LIBRARY_JSON = os.environ.get(MAGPIE_LIBRARY_JSON_ENV) or _DEFAULT_MAGPIE_LIBRARY_JSON
MAGPIE_LIBRARY_SKILL = os.path.join(HOME, ".config", "magpie", "library",
                                    "skills", "ssh-device-connection")

# 已知 agent 名 -> 用户级技能目录（位点映射依据；未列出的 agent 暂无已知映射）
AGENT_DIR_MAP = {
    "agy": os.path.join(HOME, ".gemini", "config", "skills"),
    "claude": os.path.join(HOME, ".claude", "skills"),
    "codebuddy": os.path.join(HOME, ".codebuddy", "skills"),
    "codex": os.path.join(HOME, ".codex", "skills"),
    "commandcode": os.path.join(HOME, ".commandcode", "skills"),
    "cursor": os.path.join(HOME, ".cursor", "skills"),
    "droid": os.path.join(HOME, ".factory", "skills"),
    "dsh": os.path.join(HOME, ".dsh", "skills"),
    "opencode": os.path.join(HOME, ".config", "opencode", "skills"),
    "openmausbot": os.path.join(HOME, ".openmausbot", "imported-skills"),
    "pi": os.path.join(HOME, ".pi", "agent", "skills"),
    "workbuddy": os.path.join(HOME, ".workbuddy", "skills"),
    "workbuddy-ai": os.path.join(HOME, ".workbuddy-ai", "skills"),
}

# 回退清单（library.json 不可读时使用）
FALLBACK_PLATFORM_DIRS = [
    ("workbuddy", os.path.join(HOME, ".workbuddy", "skills", "ssh-device-connection")),
    ("codex", os.path.join(HOME, ".codex", "skills", "ssh-device-connection")),
    ("opencode", os.path.join(HOME, ".config", "opencode", "skills", "ssh-device-connection")),
    ("dsh", os.path.join(HOME, ".dsh", "skills", "ssh-device-connection")),
]

# 核心区（LOCK）文件：可用平台位点间须逐字节一致
LOCK_FILES = [
    "SKILL.md",
    "README.md",
    ".gitignore",
    "references/contract.md",
    "references/troubleshooting.md",
    "references/install-paths.md",
    "references/invocation-per-platform.md",
    "references/execution-boundaries.md",
    "references/portable.md",
    "references/history.md",
    "references/workbuddy.yaml",
    "scripts/ssh_devices.py",
    "scripts/ssh_devices.ps1",
    "scripts/ssh_profiles.py",
    "scripts/ssh_bundle.py",
    "scripts/validate_migration_package.sh",
    "scripts/verify-consistency.py",
    "agents/openai.yaml",
]

ALLOWED_FM_KEYS = {"name", "description", "description_zh", "description_en",
                   "license", "compatibility", "metadata"}
ALLOWED_META_KEYS = {"version", "author"}

ACTION_SET = {"export", "import", "merge", "verify", "add_device", "configure_as_target", "connect"}
ERROR_SET = {
    "E_ARG_REQUIRED_MISSING", "E_ARG_ALIAS_NOT_FOUND", "E_ARG_CONFIRMATION_REQUIRED",
    "E_ARG_HOST_ALIAS_CONFLICT", "E_ARG_CREDENTIAL_AT_REST",
    "E_CONN_HOST_UNREACHABLE",
    "E_AUTH_FAILED", "E_AUTH_NO_METHOD", "E_AUTH_KEY_NOT_MATCHED",
    "E_VERIFY_HOSTKEY_UNKNOWN", "E_VERIFY_HOSTKEY_CHANGED", "E_VERIFY_KNOWN_HOSTS_POLLUTED",
    "E_VERIFY_AUTHORIZED_KEYS_MALFORMED", "E_VERIFY_FORCED_COMMAND_PRESENT", "E_VERIFY_SSHD_PERMISSIONS",
    "E_PLATFORM_UNSUPPORTED", "E_PLATFORM_NO_SHELL", "E_PLATFORM_SANDBOX_DENIED_WRITE",
}
ERROR_DOMAIN = {"ARG", "CONN", "AUTH", "VERIFY", "PLATFORM"}
SCOPE_TAGS = ["[本地]", "[远程]", "[平台相关]", "[双端]"]

CONTRACT_SUBHEADINGS = ["### 0.1 触发条件", "### 0.2 输入字段", "### 0.3 输出字段", "### 0.4 错误码"]

_fail = []
_ok = []
_skip = []


def check(cond, label, detail=""):
    if cond:
        _ok.append(label)
        print("PASS  " + label + (("  -> " + detail) if detail else ""))
    else:
        _fail.append(label)
        print("FAIL  " + label + (("  -> " + detail) if detail else ""))


def skip(label, detail=""):
    """降级记录：目标缺失 / 无法执行时记 SKIP，不算失败、不中断。"""
    _skip.append(label)
    print("SKIP  " + label + (("  -> " + detail) if detail else ""))


def read(path):
    """读文本；文件不存在 / 不可读返回 None（由调用方决定 SKIP）。"""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def md5(path):
    """算 md5；文件不存在 / 不可读返回 None。"""
    if not os.path.isfile(path):
        return None
    h = hashlib.md5()
    try:
        with open(path, "rb") as fh:
            h.update(fh.read())
    except OSError:
        return None
    return h.hexdigest()


def load_platform_dirs():
    """平台清单：优先读 magpie library.json（动态口径）；读不到回退硬编码。

    返回 (platform_dirs, unmapped)：
      platform_dirs = [(agent 名, 技能目录), ...]（已知位点映射成功的）
      unmapped      = [agent 名, ...]（library.json 挂载但无已知位点映射的）
    """
    shared = os.path.join(HOME, '.agents', 'skills', 'ssh-device-connection')
    if (MAGPIE_LIBRARY_JSON == _DEFAULT_MAGPIE_LIBRARY_JSON
            and os.path.isfile(os.path.join(shared, 'SKILL.md'))
            and not os.path.isfile(os.path.join(MAGPIE_LIBRARY_SKILL, 'SKILL.md'))):
        print('使用用户级共享技能目录。')
        return [('user-shared', shared)], []
    if MAGPIE_LIBRARY_JSON != _DEFAULT_MAGPIE_LIBRARY_JSON:
        print("note: 已设置 %s=%s，library.json 路径被环境变量覆盖（默认 %s）"
              % (MAGPIE_LIBRARY_JSON_ENV, MAGPIE_LIBRARY_JSON, _DEFAULT_MAGPIE_LIBRARY_JSON))
    try:
        with open(MAGPIE_LIBRARY_JSON, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("WARNING: 未找到 / 无法解析 library.json：%s（%s）；"
              "回退到内置硬编码平台清单" % (MAGPIE_LIBRARY_JSON, exc))
        return list(FALLBACK_PLATFORM_DIRS), []
    skills = data.get("skills")
    if skills is None:
        if "skills" in data:
            print("WARNING: %s 中 skills 为 null（装了 magpie 但未挂载任何技能），"
                  "按 0 个挂载技能处理；回退到内置硬编码平台清单" % MAGPIE_LIBRARY_JSON)
        else:
            print("WARNING: %s 中缺少 skills 字段，按 0 个挂载技能处理；"
                  "回退到内置硬编码平台清单" % MAGPIE_LIBRARY_JSON)
        return list(FALLBACK_PLATFORM_DIRS), []
    agents = []
    for sk in skills:
        if sk.get("name") == "ssh-device-connection":
            agents = sk.get("agents", [])
            break
    if not agents:
        print("WARNING: %s 中无 ssh-device-connection 条目，"
              "回退到内置硬编码平台清单" % MAGPIE_LIBRARY_JSON)
        return list(FALLBACK_PLATFORM_DIRS), []
    dirs, unmapped = [], []
    for a in agents:
        base = AGENT_DIR_MAP.get(a)
        if base is None:
            unmapped.append(a)
            continue
        direct = os.path.join(base, 'ssh-device-connection')
        routed = os.path.join(base, 'magpie-skills', '.skills', 'ssh-device-connection')
        if not os.path.isfile(os.path.join(direct, 'SKILL.md')) and os.path.isfile(os.path.join(routed, 'SKILL.md')):
            direct = routed
        dirs.append((a, direct))
    return dirs, unmapped


def strip_quotes(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1]
    return v


def load_frontmatter(text):
    """最小 YAML frontmatter 解析（标准库，支持标量 / 折叠块 / 一层嵌套映射）。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("frontmatter must start at line 1")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise ValueError("frontmatter not closed")
    fm = lines[1:end]
    data = {}
    i = 0
    while i < len(fm):
        raw = fm[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        if raw[0] in " \t":
            i += 1
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+):\s*(.*)$", raw)
        if not m:
            raise ValueError("bad frontmatter line: %r" % raw)
        key, val = m.group(1), m.group(2)
        if val in (">-", ">", "|", "|-", "|+"):
            block = []
            j = i + 1
            while j < len(fm) and (fm[j].strip() == "" or fm[j][0] in " \t"):
                block.append(fm[j].strip())
                j += 1
            if val.startswith(">"):
                data[key] = " ".join(x for x in block if x)
            else:
                data[key] = "\n".join(block)
            i = j
            continue
        if val == "":
            nested = {}
            j = i + 1
            while j < len(fm) and (fm[j].strip() == "" or fm[j][0] in " \t"):
                sub = fm[j].strip()
                if sub:
                    sm = re.match(r"^([A-Za-z0-9_.\-]+):\s*(.*)$", sub)
                    if sm:
                        nested[sm.group(1)] = strip_quotes(sm.group(2))
                j += 1
            data[key] = nested
            i = j
            continue
        data[key] = strip_quotes(val)
        i += 1
    return data


def detect_routing_shell(text):
    """判定该 SKILL.md 是否为 magpie 路由壳；是则返回指路目标路径，否则 None。

    判定依据（实测壳形态，见 SKILL.md §4.0，三条**同时**满足才判壳）：
      1. frontmatter 含 disable-model-invocation: true（magpie 挂载器标记键）；
      2. 正文（frontmatter 结束后）非空行 <= 3（真全量副本为数百行）；
      3. 正文含一个指向 SKILL.md 的路径（指路语）。
    真全量副本不会误判：无该标记键，且正文远超 3 行。判不出壳的位点按
    真全量副本走全部检查（宁可误红，不可漏检）。
    """
    if not text:
        return None
    try:
        fm = load_frontmatter(text)
    except Exception:
        return None
    if str(fm.get("disable-model-invocation", "")).strip().lower() != "true":
        return None
    lines = text.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return None
    body = [ln for ln in lines[end + 1:] if ln.strip()]
    if not body or len(body) > 3:
        return None
    body_text = "\n".join(body)
    # 指路目标提取：取全部 SKILL.md 形态的令牌，优先「像路径」的（含分隔符 /
    # 盘符），取最后一个——指路语通常先提"its SKILL.md"再给真实路径，裸令牌
    # 不是目标。不做「存在即优先」（避免目标缺失时误命中 cwd 下同名文件）。
    quoted = re.findall(r'`([^`\n]+[\\/]SKILL\.md)`', body_text)
    if quoted:
        return os.path.expanduser(quoted[-1])
    cands = [m.group(0).strip("`'\"") for m in re.finditer(r"\S*SKILL\.md", body_text)]
    if not cands:
        return None
    pathlike = [c for c in cands if re.search(r"[\\/:]", c)]
    return os.path.expanduser(pathlike[-1] if pathlike else cands[-1])


def extract_contract_block(text):
    lines = text.splitlines()
    start = None
    for idx, ln in enumerate(lines):
        if ln.startswith("## 0."):
            start = idx
            break
    if start is None:
        return None
    end = None
    for idx in range(start + 1, len(lines)):
        if lines[idx].startswith("## 1."):
            end = idx
            break
    if end is None:
        return None
    return "\n".join(lines[start:end])


def contract_is_structured(block):
    """契约块内除标题 / 表格 / 代码块外不得有散文。"""
    bad = []
    in_code = False
    for ln in block.splitlines():
        s = ln.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s:
            continue
        if s.startswith("#") or s.startswith("|"):
            continue
        bad.append(ln)
    return bad


def heading_numbers(text):
    nums = set()
    for ln in text.splitlines():
        m = re.match(r"^#{2,6}\s+(\d+(?:\.\d+)*)\.?\s", ln)
        if m:
            nums.add(m.group(1))
    return nums


def id_pattern(prefix):
    # 排除占位记法 TRAP-0N / RULE-0N（后随字母者不算真实编号）
    return re.compile(prefix + r"-\d+(?![A-Za-z0-9])")


def defined_ids(text, prefix):
    ids = set()
    pat = id_pattern(prefix)
    for ln in text.splitlines():
        if ln.startswith("#"):
            ids |= set(pat.findall(ln))
    return ids


# ---------------------------------------------------------------------------
# 凭据守卫（check 10）
#
# 通用判据（与环境无关，始终生效，原强度不变）：
#   - 私钥标记（BEGIN … PRIVATE KEY）；
#   - **真实形态**口令赋值（password / passwd / … = 真值）；
#   - 非保留段 IPv4 字面量。
#
# 「已知敏感值」判据为**外部、可选、默认空**：本脚本自身**不内联任何**真实 IP /
# 口令（明文 / Base64 / SHA-256 摘要一律不内联 —— 摘要可离线爆破，等效披露，
# 违反 RULE-CRED-01）。使用者如需自检「自己的敏感值是否泄漏进包内」，可在本机
# 临时注入环境变量 WB_KNOWN_SECRET_SHA256（逗号分隔的 SHA-256 十六进制摘要）；
# 未注入时该判据**静默跳过**（不报错、不判红），其余判据照常执行。
#
# 自指问题处理：本文件是扫描目标之一（scripts/ 不整体排除，否则守卫失效）。
# 为避免脚本源码自身命中通用判据：
#   (a) 私钥标记与口令关键字的**字面量在运行时拼接**，源码文本中不出现完整串；
#   (b) 保留段以「八位组比较」表达，源码中不出现完整 IPv4 字面量。
#
# 误报面治理（承 Phase 6 P2）：口令赋值仅当右值**像真实凭据**时才判红；
# 占位符 / 脱敏写法（<...>、***、…、${VAR}/$VAR/{{var}}、REDACTED/CHANGEME/EXAMPLE/
# PLACEHOLDER…、xxx）一律放行，避免文档示例被误伤。私钥标记与非保留段 IPv4
# 不受此豁免影响，仍判红（确保守卫不空转）。
# ---------------------------------------------------------------------------

# 可选外部注入：WB_KNOWN_SECRET_SHA256 = "摘要1,摘要2,..."（默认空 ⇒ 静默跳过）
_KNOWN_SECRET_ENV = "WB_KNOWN_SECRET_SHA256"
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def load_known_secret_digests():
    """从环境变量读取「已知敏感值」摘要集（可选、默认空）。

    未设置 / 为空 ⇒ 返回空集，_line_has_known_secret() 恒 False（判据静默跳过）。
    仅接受 64 位十六进制项，空白项 / 非法项忽略（避免误配把守卫变成噪声源）。
    """
    raw = os.environ.get(_KNOWN_SECRET_ENV, "")
    out = set()
    for part in raw.split(","):
        tok = part.strip().lower()
        if tok and _SHA256_HEX_RE.fullmatch(tok):
            out.add(tok)
    return out


_KNOWN_SECRET_SHA256 = load_known_secret_digests()

# 从一行中抽取「疑似值」令牌（用于与已注入的已知敏感值做摘要比对；不含 = : @ 等分隔符）
_TOKEN_RE = re.compile(r"[A-Za-z0-9._\-]{3,}")


def build_sensitive_patterns():
    # 运行时拼接：源码中不出现完整的关键字字面量（私钥头、口令键）
    pk = "BEGIN" + r"[ -]?" + "[A-Z ]*" + "PRIVATE" + " " + "KEY"
    # 触发键：口令类关键字；裸 "key" 过于泛化会误伤普通文档，故只取其复合形态
    # （具体键名见下方 kws 列表，均为运行时拼接，源码中不出现完整字面量）
    kws = [
        "pass" + "word",
        "pass" + "wd",
        "pass" + "phrase",
        "sec" + "ret",
        "sec" + "ret_key",
        "to" + "ken",
        "api" + "_key",
        "apikey",
        "access" + "_key",
        "private" + "_key",
    ]
    # 右值：带引号串优先（可含空格），否则取连续非空白串；捕获为 group(1)
    val = r"(\"[^\"]*\"|'[^']*'|\S+)"
    cred = r"(?i)\b(?:" + "|".join(kws) + r")\s*[=:]\s*" + val
    ipv4 = r"\b(?:\d{1,3}\.){3}\d{1,3}\b"
    return {
        "pkey_marker": re.compile(pk),
        "credential_literal": re.compile(cred),
        "raw_ipv4_literal": re.compile(ipv4),
    }


# 脱敏词（整值匹配，大小写不敏感）
_PLACEHOLDER_WORDS = re.compile(
    r"(?i)^(?:REDACTED|REDACT|CHANGEME|CHANGE_?ME|EXAMPLE|PLACEHOLDER|MASKED"
    r"|DUMMY|FAKE|SAMPLE|NONE|NULL|N/?A)$"
)


def looks_like_placeholder(raw):
    """右值是否为占位符 / 脱敏写法（是则视为合法文档示例，放行）。

    覆盖：尖括号 <...>（允许其后跟文档性注释）、星号遮蔽 ***、省略号 …/...、
    变量引用 ${VAR} / $VAR / {{var}}、脱敏词 REDACTED/CHANGEME/…、示意值 xxx/XXX。
    注意：含实值前缀的截断（如 8f3a...）**不**视为占位符，仍判红。
    """
    if raw is None:
        return True
    s = strip_quotes(raw).strip()
    if s == "":
        return True
    if re.match(r"^<[^<>]*>", s):                       # 尖括号占位
        return True
    if re.fullmatch(r"\*{2,}", s):                      # 星号遮蔽
        return True
    if re.fullmatch(r"(?:\.{3,}|…+)", s):               # 省略号截断（纯占位）
        return True
    if re.match(r"^\$\{[^}]*\}", s):                    # ${VAR}
        return True
    if re.fullmatch(r"^\{\{[^}]*\}\}$", s):             # {{var}}
        return True
    if re.fullmatch(r"\$[A-Za-z_][A-Za-z0-9_]*", s):   # $VAR
        return True
    if _PLACEHOLDER_WORDS.match(s):                     # 脱敏词
        return True
    if re.fullmatch(r"[xX]{3,}", s):                    # 示意值 xxx/XXX
        return True
    return False


def looks_like_real_secret(raw):
    """右值是否「像真实凭据」（非占位符 + 足够长度 + 含字母数字）。"""
    v = strip_quotes(raw).strip()
    if len(v) < 3:
        return False
    if not re.search(r"[A-Za-z0-9]", v):
        return False
    return True


def is_reserved_ip(ip):
    """文档用保留段（不计为真实 IP）：127/8、192.0.2/24、198.51.100/24、203.0.113/24、0.0.0.0、255.255.255.255。"""
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        o = [int(p) for p in parts]
    except ValueError:
        return False
    if any(x < 0 or x > 255 for x in o):
        return False
    if o[0] == 127:                                   # 127.0.0.0/8 环回
        return True
    if o[0] == 192 and o[1] == 0 and o[2] == 2:       # 192.0.2.0/24 TEST-NET-1
        return True
    if o[0] == 198 and o[1] == 51 and o[2] == 100:    # 198.51.100.0/24 TEST-NET-2
        return True
    if o[0] == 203 and o[1] == 0 and o[2] == 113:    # 203.0.113.0/24 TEST-NET-3
        return True
    if o[0] == 0 and o[1] == 0 and o[2] == 0 and o[3] == 0:      # 未指定
        return True
    if all(x == 255 for x in o):                      # 广播
        return True
    return False


def mask_hit(category, matched):
    """命中摘要：口令类只保留关键字、值打码；私钥头 / IP 原样（用于定位）。"""
    if category == "credential_literal":
        return re.sub(r"([=:]\s*).+$", r"\1***", matched)
    return matched


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", ".snapshots", "__pycache__")]
        for fn in filenames:
            yield os.path.join(dirpath, fn)


def _line_has_known_secret(line):
    """该行是否含**已注入**的「已知敏感值」（按 SHA-256 摘要比对，不涉明文）。

    未注入（_KNOWN_SECRET_SHA256 为空）⇒ 恒 False，该判据静默跳过。
    """
    if not _KNOWN_SECRET_SHA256:
        return False
    for tok in _TOKEN_RE.findall(line):
        if hashlib.sha256(tok.encode("utf-8")).hexdigest() in _KNOWN_SECRET_SHA256:
            return True
    return False


def scan_sensitive(roots):
    pats = build_sensitive_patterns()
    findings = []
    for root in roots:
        for fp in iter_files(root):
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as fh:
                    for lineno, line in enumerate(fh, 1):
                        hit = None
                        for cat, pat in pats.items():
                            m = pat.search(line)
                            if not m:
                                continue
                            if cat == "raw_ipv4_literal" and is_reserved_ip(m.group(0)):
                                continue
                            if cat == "credential_literal":
                                # 占位符 / 脱敏写法放行；非「真实形态」右值亦放行
                                if looks_like_placeholder(m.group(1)):
                                    continue
                                if not looks_like_real_secret(m.group(1)):
                                    continue
                            hit = (cat, fp, lineno, mask_hit(cat, m.group(0)))
                            break
                        if hit is None and _line_has_known_secret(line):
                            hit = ("known_secret", fp, lineno, "<redacted:known-secret>")
                        if hit is not None:
                            findings.append(hit)
            except OSError:
                continue
    return findings


def main():
    # Windows GBK 控制台等窄编码环境：遇不可编码字符（如 ⊆）以替换符输出，不抛栈
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:  # 非 reconfigure 环境（极旧 Python）忽略
        pass
    print("=" * 72)
    print("ssh-device-connection 跨平台一致性自查")
    print("=" * 72)

    parser = argparse.ArgumentParser(description="检查工作区或 Magpie 技能安装位点")
    parser.add_argument('--source', action='store_true', help='只检查当前脚本所在项目，不读取已安装版')
    source = parser.parse_args().source
    if source:
        platform_dirs, unmapped = [('source', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))], []
    else:
        platform_dirs, unmapped = load_platform_dirs()
    mounted = len(platform_dirs) + len(unmapped)
    print("检查开发源" if source else "检查用户级共享目录" if platform_dirs and platform_dirs[0][0] == 'user-shared' else "平台口径（动态）：本机 magpie library.json 挂载 %d 个 agent；"
          "可映射到已知技能位点 %d 个%s"
          % (mounted, len(platform_dirs),
             ("；无已知位点映射（记 SKIP）：%s" % ", ".join(unmapped)) if unmapped else ""))
    if not source and os.path.isfile(os.path.join(MAGPIE_LIBRARY_SKILL, 'SKILL.md')):
        platform_dirs.append(('magpie-library', MAGPIE_LIBRARY_SKILL))
    for name, root in platform_dirs:
        if name in ('source', 'magpie-library', 'user-shared'):
            missing = [rel for rel in LOCK_FILES if not os.path.isfile(os.path.join(root, rel))]
            check(not missing, '核心文件齐全: ' + name, 'missing=%s' % missing)
    for a in unmapped:
        skip("平台无已知技能位点映射: %s" % a)

    # --- 0. 目录存在性（缺失记 SKIP，不中断） ---
    for name, d in platform_dirs:
        if os.path.isdir(d):
            check(True, "目录存在: %s (%s)" % (name, d))
        else:
            skip("目录不存在: %s (%s)（未安装）" % (name, d))

    skill_paths = {name: os.path.join(d, "SKILL.md") for name, d in platform_dirs}
    available = {}
    for name, p in skill_paths.items():
        if os.path.isfile(p):
            check(True, "SKILL.md 存在: %s" % name)
            available[name] = p
        else:
            skip("SKILL.md 缺失: %s（未安装，跳过该位点的检查）" % name)

    # --- 0b. 路由壳识别：区分「真全量副本」与 magpie 7 行路由壳 ---
    # 壳不是真全量副本：frontmatter 白名单 / 核心区 md5 等「真全量」检查对壳
    # 记 SKIP（附原因），不判 FAIL；但壳必须指路到存在且可穿透的真实 SKILL.md
    # （检查 3b，FAIL 判红）。真全量副本的既有检查一项不削弱。
    shell_targets = {}
    for name, p in available.items():
        text = read(p)
        if text is None:
            skip("SKILL.md 可读: %s" % name)
            continue
        target = detect_routing_shell(text)
        if target is not None:
            shell_targets[name] = target
            print("      note: %s 位点为路由壳（真实内容在 library 单源，指路 -> %s）"
                  % (name, target))

    # master（主版）选择：优先 magpie library 单源；其次取任一真全量位点
    # （路由壳不作主版——壳不是真实内容；无真全量位点时主版检查记 SKIP）
    full_sites = {n: p for n, p in available.items() if n not in shell_targets}
    if not source and os.path.isfile(os.path.join(MAGPIE_LIBRARY_SKILL, "SKILL.md")):
        master_dir, master_name = MAGPIE_LIBRARY_SKILL, "magpie-library"
    elif full_sites:
        master_name = sorted(full_sites)[0]
        master_dir = dict(platform_dirs)[master_name]
    else:
        master_dir, master_name = None, None

    contract_text = None
    if master_dir is None:
        skip("主版可读（无任何可用位点）")
        master_text = None
    else:
        master_text = read(os.path.join(master_dir, "SKILL.md"))
        if master_text is None:
            skip("主版 SKILL.md 可读: %s" % master_name)
            master_dir = None
        else:
            print("      note: master = %s (%s)" % (master_name, master_dir))

    # 各可用位点 frontmatter 预解析（供 check 1-3）
    fm_map = {}
    for name, p in available.items():
        text = read(p)
        if text is None:
            skip("SKILL.md 可读: %s" % name)
            continue
        try:
            fm_map[name] = load_frontmatter(text)
        except Exception as exc:  # noqa: BLE001
            check(False, "frontmatter 可解析: %s" % name, str(exc))

    # --- 1. frontmatter 规范子集（仅真全量副本；路由壳记 SKIP） ---
    for name, fm in fm_map.items():
        if name in shell_targets:
            skip("frontmatter 仅规范子集键: %s（路由壳）" % name,
                 "该位点为 magpie 路由壳，真实内容在 library 单源；壳 frontmatter 由挂载器生成，不适用白名单检查")
            skip("无 Claude-Code-only 字段: %s（路由壳）" % name,
                 "同上：壳的 disable-model-invocation 为挂载器标记键，非技能 frontmatter 缺陷")
            skip("metadata 为映射: %s（路由壳）" % name,
                 "同上：壳不含 metadata，真实 metadata 在 library 单源")
            continue
        keys = set(fm.keys())
        check(keys <= ALLOWED_FM_KEYS, "frontmatter 仅规范子集键: %s" % name,
              "keys=%s" % sorted(keys))
        # Claude-Code-only 字段禁止出现
        forbidden = {"argument-hint", "when_to_use", "paths", "allowed-tools",
                     "disallowed-tools", "arguments", "model", "effort", "context",
                     "agent", "background", "hooks", "shell", "user-invocable",
                     "disable-model-invocation"}
        check(not (keys & forbidden), "无 Claude-Code-only 字段: %s" % name,
              "found=%s" % sorted(keys & forbidden))
        meta = fm.get("metadata")
        if isinstance(meta, dict):
            check(set(meta.keys()) <= ALLOWED_META_KEYS, "metadata 仅 {version,author}: %s" % name,
                  "keys=%s" % sorted(meta.keys()))
        else:
            check(isinstance(meta, dict), "metadata 为映射: %s" % name)

    # --- 2. name kebab-case 且等于目录名 ---
    for name, fm in fm_map.items():
        nm = fm.get("name", "")
        check(nm == "ssh-device-connection", "name == ssh-device-connection: %s" % name, "name=%r" % nm)
        check(re.fullmatch(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", nm or "") is not None,
              "name 为 kebab-case: %s" % name, "name=%r" % nm)
        check(os.path.basename(os.path.dirname(skill_paths[name])) == nm,
              "name == 目录名: %s" % name)

    # --- 3. description 长度 <= 500 ---
    for name, fm in fm_map.items():
        desc = fm.get("description", "")
        check(len(desc) <= 500, "description <= 500 字符: %s" % name, "len=%d" % len(desc))

    # --- 3b. 路由壳指路目标存在且可穿透（壳位点唯一的强检查，不降级） ---
    # 壳本身只做指路，但指路必须有效：目标缺失 / 不可读 / 仍为壳 / 指错技能
    # 均判 FAIL（这是壳位点上不削弱、反而新增的红线）。
    for name in sorted(shell_targets):
        target = shell_targets[name]
        ttext = read(target)
        if ttext is None:
            check(False, "路由壳指路目标存在且可穿透: %s" % name,
                  "-> %s（目标缺失 / 不可读）" % target)
            continue
        if detect_routing_shell(ttext) is not None:
            check(False, "路由壳指路目标存在且可穿透: %s" % name,
                  "-> %s（目标仍是路由壳，未指到真实内容）" % target)
            continue
        try:
            tname = load_frontmatter(ttext).get("name", "")
        except Exception:
            tname = ""
        detail = "-> %s" % target
        if tname != "ssh-device-connection":
            detail += "（目标 name=%r 与本技能不符）" % tname
        check(tname == "ssh-device-connection", "路由壳指路目标存在且可穿透: %s" % name, detail)
        if master_dir:
            routed_dir = os.path.dirname(target)
            differences = [rel for rel in LOCK_FILES if not os.path.isfile(os.path.join(routed_dir, rel))
                           or md5(os.path.join(routed_dir, rel)) != md5(os.path.join(master_dir, rel))]
            check(not differences, '路由目标与主版文件一致: ' + name, 'differences=%s' % differences)

    # --- 4. §0 契约块 ---
    block = None
    if master_text is None:
        skip("§0 契约块检查（需主版 SKILL.md）")
    else:
        block = extract_contract_block(master_text)
        check(block is not None, "§0 契约块可被 ## 0. -> ## 1. 截出")
        if block is not None:
            for sub in CONTRACT_SUBHEADINGS:
                check(sub in block, "契约子标题存在: %s" % sub)
            bad = contract_is_structured(block)
            check(not bad, "契约块内无散文（仅标题/表格/代码块）",
                  "offending=%r" % bad[:3])

    # --- 5. action / 错误码 逐字一致（§0 vs contract.md） ---
    if master_text is None or master_dir is None:
        skip("action / 错误码一致性检查（需主版与 contract.md）")
    else:
        contract_path = os.path.join(master_dir, "references", "contract.md")
        contract_text = read(contract_path)
        if contract_text is None:
            skip("contract.md 可读: %s" % contract_path)
        else:
            def extract_actions(text):
                return {a for a in re.findall(r"`([a-z_]+)`", text) if a in ACTION_SET}

            def extract_errors(text):
                return set(re.findall(r"`(E_[A-Z_]+)`", text))

            a0, e0 = extract_actions(block or ""), extract_errors(block or "")
            ac, ec = extract_actions(contract_text), extract_errors(contract_text)
            check(a0 == ACTION_SET, "§0 action 枚举 = 7 值闭集", "got=%s" % sorted(a0))
            check(ac == ACTION_SET, "contract.md action 枚举 = 7 值闭集", "got=%s" % sorted(ac))
            check(a0 == ac, "action 枚举 §0 与 contract.md 逐字一致")
            check(e0 == ERROR_SET, "§0 错误码 = 18 值闭集", "missing=%s extra=%s"
                  % (sorted(ERROR_SET - e0), sorted(e0 - ERROR_SET)))
            check(ec == ERROR_SET, "contract.md 错误码 = 18 值闭集", "missing=%s extra=%s"
                  % (sorted(ERROR_SET - ec), sorted(ec - ERROR_SET)))
            check(e0 == ec, "错误码集合 §0 与 contract.md 逐字一致")

    # --- 6. 错误码命名域闭集 ---
    if master_text is None or not contract_text:
        skip("错误码命名域闭集检查（需主版与 contract.md）")
    else:
        # 只取「含 >=2 个下划线」的形如 E_DOMAIN_CONDITION 的令牌；裸域令牌 E_ARG 等不计入。
        # \b 前置：避免从环境变量名（如 MAGPIE_LIBRARY_JSON）中截出 E_LIBRARY_JSON
        # 这类伪错误码（修前误报面，反向验证时暴露）；真实 E_<DOMAIN>_<CONDITION>
        # 令牌仍全部受检，闭集判据不变。
        tokens = set(re.findall(r"\bE_[A-Z_]+", master_text)) | set(re.findall(r"\bE_[A-Z_]+", contract_text))
        candidates = {t for t in tokens if t.count("_") >= 2}
        bad_domain = [e for e in candidates
                      if not re.fullmatch(r"E_(ARG|CONN|AUTH|VERIFY|PLATFORM)_[A-Z_]+", e)]
        check(not bad_domain, "错误码命名符合 E_<DOMAIN>_<CONDITION>", "bad=%s" % sorted(bad_domain))
        check(candidates == ERROR_SET, "全文错误码令牌 = 18 值闭集",
              "missing=%s extra=%s" % (sorted(ERROR_SET - candidates), sorted(candidates - ERROR_SET)))

    # --- 7. 核心区 md5 一致（仅比对真全量副本位点；路由壳不参与） ---
    # 壳由挂载器生成、允许内嵌平台路径（SKILL.md 必然互不相同），不参与内容
    # 比对；壳自身的健康由检查 3b（指路目标可穿透）覆盖。真全量副本之间的
    # 判据不变：存在即须逐字节一致，任一不一致仍判 FAIL。
    for rel in LOCK_FILES:
        digests = {}
        absent = []
        shells = []
        for name, d in platform_dirs:
            if name in shell_targets:
                shells.append(name)
                continue
            dg = md5(os.path.join(d, rel))
            if dg is None:
                absent.append(name)
            else:
                digests[name] = dg
        if shells:
            skip("md5 比对参与: %s（%s 为路由壳，真实内容在 library 单源，不参与内容比对）"
                 % (rel, ", ".join(sorted(shells))))
        if absent:
            skip("md5 比对参与: %s（%s 缺失）" % (rel, ", ".join(absent)))
        if not digests:
            skip("核心区文件存在（至少一个真全量位点）: %s" % rel)
            continue
        uniq = set(digests.values())
        check(len(uniq) == 1, "核心区 md5 一致（真全量位点）: %s" % rel, "digests=%s" % digests)

    # --- 8. 锚点闭集 ---
    if master_text is None or master_dir is None:
        skip("锚点闭集检查（需主版）")
    else:
        tshoot_path = os.path.join(master_dir, "references", "troubleshooting.md")
        tshoot = read(tshoot_path)
        if tshoot is None:
            skip("troubleshooting.md 可读: %s" % tshoot_path)
            tshoot = ""
        scan_texts = []
        for rel in ["SKILL.md", "README.md", "references/contract.md", "references/troubleshooting.md",
                    "references/install-paths.md", "references/invocation-per-platform.md",
                    "references/execution-boundaries.md", "references/portable.md"]:
            t = read(os.path.join(master_dir, rel))
            if t is None:
                skip("扫描文件可读: %s" % rel)
            else:
                scan_texts.append(t)
        scan_all = "\n".join(scan_texts)

        def_trap = defined_ids(master_text, "TRAP") | defined_ids(tshoot, "TRAP")
        def_rule = defined_ids(master_text, "RULE") | defined_ids(tshoot, "RULE")
        ref_trap = set(id_pattern("TRAP").findall(scan_all))
        ref_rule = set(id_pattern("RULE").findall(scan_all))
        check(ref_trap <= def_trap, "TRAP 引用 ⊆ 定义", "undef=%s" % sorted(ref_trap - def_trap))
        check(ref_rule <= def_rule, "RULE 引用 ⊆ 定义", "undef=%s" % sorted(ref_rule - def_rule))

        ref_sec = set(re.findall(r"§(\d+(?:\.\d+)*)", master_text))
        def_sec = heading_numbers(master_text)
        check(ref_sec <= def_sec, "SKILL.md 内 §编号引用 ⊆ 标题定义",
              "undef=%s" % sorted(ref_sec - def_sec))

    # --- 9. §3 步骤行作用域标签 ---
    if master_text is None:
        skip("§3 作用域标签检查（需主版 SKILL.md）")
    else:
        lines = master_text.splitlines()
        s3 = None
        e3 = None
        for idx, ln in enumerate(lines):
            if ln.startswith("## 3."):
                s3 = idx
            if s3 is not None and ln.startswith("## 4."):
                e3 = idx
                break
        if s3 is None or e3 is None:
            check(False, "§3 区块可被 ## 3. -> ## 4. 截出", "s3=%r e3=%r" % (s3, e3))
        else:
            step_lines = [ln for ln in lines[s3:e3] if re.match(r"^\d+\. ", ln)]
            check(len(step_lines) > 0, "§3 检出编号步骤行", "count=%d" % len(step_lines))
            bad_steps = []
            for ln in step_lines:
                found = [t for t in SCOPE_TAGS if t in ln]
                if len(found) != 1:
                    bad_steps.append(ln[:40])
            check(not bad_steps, "§3 每步骤行恰好一个作用域标签", "bad=%s" % bad_steps)

    # --- 10. 凭据 / 私钥 / 真实 IP 扫描（已安装位点全文件） ---
    if _KNOWN_SECRET_SHA256:
        print("      note: 已知敏感值判据已启用（%s 注入 %d 个摘要）"
              % (_KNOWN_SECRET_ENV, len(_KNOWN_SECRET_SHA256)))
    else:
        print("      note: 已知敏感值判据未启用（未注入 %s，静默跳过）" % _KNOWN_SECRET_ENV)
    roots = []
    for name, d in platform_dirs:
        if os.path.isdir(d):
            roots.append(d)
        else:
            skip("凭据扫描覆盖: %s（目录缺失）" % name)
    findings = scan_sensitive(roots)
    if findings:
        for cat, fp, lineno, snippet in findings[:20]:
            print("      HIT  [%s] %s:%d  %s" % (cat, fp, lineno, snippet))
        if len(findings) > 20:
            print("      ... 另有 %d 处命中未列出" % (len(findings) - 20))
    check(not findings, "已安装位点全文件无凭据 / 私钥 / 真实 IP",
          "hits=%d" % len(findings))

    # --- 汇总（PASS / FAIL / SKIP 三态） ---
    print("-" * 72)
    print("PASS=%d  FAIL=%d  SKIP=%d" % (len(_ok), len(_fail), len(_skip)))
    if _fail:
        print("失败项：")
        for f in _fail:
            print("  - " + f)
        return 1
    if not _ok:
        print("没有任何检查被执行（全部跳过），视为不可判定。")
        return 1
    print("全部已执行检查通过。未映射、缺失或不适用于路由壳的检查记作 SKIP。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
