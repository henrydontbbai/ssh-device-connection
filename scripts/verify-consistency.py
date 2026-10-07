#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台技能一致性自查（漂移检测）。

仅使用 Python 3 标准库。检查项：
  1. 四平台 SKILL.md 的 frontmatter 只含规范白名单键
     （name/description/description_zh/description_en/license/compatibility/metadata）；
     且不得含任何 Claude-Code-only 字段（argument-hint / when_to_use / paths /
     allowed-tools 等，黑名单，见 check 1）——黑名单保持判红。
  2. name 为 kebab-case 且等于目录名
  3. description 长度 <= 500 字符
  4. §0 契约块可被「## 0.」→「## 1.」独立截出，含四个固定子标题，且不含散文
  5. action 7 值闭集与错误码闭集在 §0 与 references/contract.md 中逐字一致
  6. 错误码命名符合 E_<DOMAIN>_<CONDITION>，DOMAIN ∈ {ARG,CONN,AUTH,VERIFY,PLATFORM}
  7. 四平台核心区文件 md5 一致
  8. 锚点闭集：被引用的 TRAP-0N / RULE-0N / §编号 都有定义
  9. §3 标准流程每个编号步骤行恰好一个作用域标签
  10. 凭据守卫：四平台目录下全部文件（含 references/ scripts/ agents/ .gitignore）
      不得命中私钥标记 / **真实形态**明文口令字面量 / 真实 IPv4（保留段除外）。
      占位符 / 脱敏写法（<...>、***、…、${VAR}/$VAR/{{var}}、REDACTED/CHANGEME/…、xxx）
      视为合法文档示例，放行（治误报面）；私钥标记与非保留段 IPv4 仍判红。
      「已知敏感值」判据为可选外部注入（环境变量 WB_KNOWN_SECRET_SHA256，
      逗号分隔摘要），默认空 ⇒ 静默跳过；脚本自身不内联任何真实 IP / 口令
      （明文 / Base64 / 摘要一律不内联 —— 摘要可离线爆破，等效披露）。

用法：python3 verify-consistency.py
退出码：0 = 全部通过；1 = 有失败项。
"""

import hashlib
import os
import re
import sys

HOME = os.path.expanduser("~")

SKILL_ROOT = os.path.join(HOME, ".workbuddy", "skills")  # 主版（唯一事实源）
PLATFORM_DIRS = [
    ("workbuddy", os.path.join(HOME, ".workbuddy", "skills", "ssh-device-connection")),
    ("codex", os.path.join(HOME, ".codex", "skills", "ssh-device-connection")),
    ("opencode", os.path.join(HOME, ".config", "opencode", "skills", "ssh-device-connection")),
    ("dsh", os.path.join(HOME, ".dsh", "skills", "ssh-device-connection")),
]

# 核心区（LOCK）文件：四平台必须逐字节一致
LOCK_FILES = [
    "SKILL.md",
    "README.md",
    ".gitignore",
    "references/contract.md",
    "references/troubleshooting.md",
    "references/install-paths.md",
    "references/invocation-per-platform.md",
    "references/execution-boundaries.md",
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


def check(cond, label, detail=""):
    if cond:
        _ok.append(label)
        print("PASS  " + label + (("  -> " + detail) if detail else ""))
    else:
        _fail.append(label)
        print("FAIL  " + label + (("  -> " + detail) if detail else ""))


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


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
    if re.fullmatch(r"\$[A-Za-z_][A-Za-z0-9_]*", s):    # $VAR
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
    if o[0] == 203 and o[1] == 0 and o[2] == 113:     # 203.0.113.0/24 TEST-NET-3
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
        dirnames[:] = [d for d in dirnames if d not in (".git",)]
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
    print("=" * 72)
    print("ssh-device-connection 跨平台一致性自查")
    print("=" * 72)

    # --- 0. 目录存在性 ---
    for name, d in PLATFORM_DIRS:
        check(os.path.isdir(d), "目录存在: %s (%s)" % (name, d))

    skill_paths = {name: os.path.join(d, "SKILL.md") for name, d in PLATFORM_DIRS}
    for name, p in skill_paths.items():
        check(os.path.isfile(p), "SKILL.md 存在: %s" % name)

    master_text = read(skill_paths["workbuddy"])
    master_dir = dict(PLATFORM_DIRS)["workbuddy"]

    # --- 1. frontmatter 规范子集 ---
    for name, p in skill_paths.items():
        try:
            fm = load_frontmatter(read(p))
        except Exception as exc:  # noqa: BLE001
            check(False, "frontmatter 可解析: %s" % name, str(exc))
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
    for name, p in skill_paths.items():
        fm = load_frontmatter(read(p))
        nm = fm.get("name", "")
        check(nm == "ssh-device-connection", "name == ssh-device-connection: %s" % name, "name=%r" % nm)
        check(re.fullmatch(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", nm or "") is not None,
              "name 为 kebab-case: %s" % name, "name=%r" % nm)
        check(os.path.basename(os.path.dirname(p)) == nm,
              "name == 目录名: %s" % name)

    # --- 3. description 长度 <= 500 ---
    for name, p in skill_paths.items():
        fm = load_frontmatter(read(p))
        desc = fm.get("description", "")
        check(len(desc) <= 500, "description <= 500 字符: %s" % name, "len=%d" % len(desc))

    # --- 4. §0 契约块 ---
    block = extract_contract_block(master_text)
    check(block is not None, "§0 契约块可被 ## 0. -> ## 1. 截出")
    if block is not None:
        for sub in CONTRACT_SUBHEADINGS:
            check(sub in block, "契约子标题存在: %s" % sub)
        bad = contract_is_structured(block)
        check(not bad, "契约块内无散文（仅标题/表格/代码块）",
              "offending=%r" % bad[:3])

    # --- 5. action / 错误码 逐字一致（§0 vs contract.md） ---
    contract_path = os.path.join(master_dir, "references", "contract.md")
    contract_text = read(contract_path)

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
    # 只取「含 >=2 个下划线」的形如 E_DOMAIN_CONDITION 的令牌；裸域令牌 E_ARG 等不计入
    tokens = set(re.findall(r"E_[A-Z_]+", master_text)) | set(re.findall(r"E_[A-Z_]+", contract_text))
    candidates = {t for t in tokens if t.count("_") >= 2}
    bad_domain = [e for e in candidates
                  if not re.fullmatch(r"E_(ARG|CONN|AUTH|VERIFY|PLATFORM)_[A-Z_]+", e)]
    check(not bad_domain, "错误码命名符合 E_<DOMAIN>_<CONDITION>", "bad=%s" % sorted(bad_domain))
    check(candidates == ERROR_SET, "全文错误码令牌 = 18 值闭集",
          "missing=%s extra=%s" % (sorted(ERROR_SET - candidates), sorted(candidates - ERROR_SET)))

    # --- 7. 四平台核心区 md5 一致 ---
    for rel in LOCK_FILES:
        digests = {}
        for name, d in PLATFORM_DIRS:
            fp = os.path.join(d, rel)
            if os.path.isfile(fp):
                digests[name] = md5(fp)
            else:
                digests[name] = "MISSING"
        uniq = set(digests.values())
        check(len(uniq) == 1 and "MISSING" not in uniq,
              "四平台 md5 一致: %s" % rel, "digests=%s" % digests)

    # --- 8. 锚点闭集 ---
    tshoot = read(os.path.join(master_dir, "references", "troubleshooting.md"))
    scan_texts = []
    for rel in ["SKILL.md", "README.md", "references/contract.md", "references/troubleshooting.md",
                "references/install-paths.md", "references/invocation-per-platform.md",
                "references/execution-boundaries.md"]:
        scan_texts.append(read(os.path.join(master_dir, rel)))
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
    lines = master_text.splitlines()
    s3 = None
    e3 = None
    for idx, ln in enumerate(lines):
        if ln.startswith("## 3."):
            s3 = idx
        if s3 is not None and ln.startswith("## 4."):
            e3 = idx
            break
    step_lines = [ln for ln in lines[s3:e3] if re.match(r"^\d+\. ", ln)]
    check(len(step_lines) > 0, "§3 检出编号步骤行", "count=%d" % len(step_lines))
    bad_steps = []
    for ln in step_lines:
        found = [t for t in SCOPE_TAGS if t in ln]
        if len(found) != 1:
            bad_steps.append(ln[:40])
    check(not bad_steps, "§3 每步骤行恰好一个作用域标签", "bad=%s" % bad_steps)

    # --- 10. 凭据 / 私钥 / 真实 IP 扫描（四平台全文件） ---
    if _KNOWN_SECRET_SHA256:
        print("      note: 已知敏感值判据已启用（%s 注入 %d 个摘要）"
              % (_KNOWN_SECRET_ENV, len(_KNOWN_SECRET_SHA256)))
    else:
        print("      note: 已知敏感值判据未启用（未注入 %s，静默跳过）" % _KNOWN_SECRET_ENV)
    findings = scan_sensitive([d for _, d in PLATFORM_DIRS])
    if findings:
        for cat, fp, lineno, snippet in findings[:20]:
            print("      HIT  [%s] %s:%d  %s" % (cat, fp, lineno, snippet))
        if len(findings) > 20:
            print("      ... 另有 %d 处命中未列出" % (len(findings) - 20))
    check(not findings, "四平台全文件无凭据 / 私钥 / 真实 IP",
          "hits=%d" % len(findings))

    # --- 汇总 ---
    print("-" * 72)
    print("PASS=%d  FAIL=%d" % (len(_ok), len(_fail)))
    if _fail:
        print("失败项：")
        for f in _fail:
            print("  - " + f)
        return 1
    print("全部检查通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
