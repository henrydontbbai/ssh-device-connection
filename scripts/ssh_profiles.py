"""Read explicit OpenSSH routes. Only public host keys are read, never client keys."""

import base64
import ipaddress
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path


# RFC 6598 shared space is also used by other networks. These ranges classify
# configured endpoints only. They do not establish host identity or membership.
SHARED_V4 = ipaddress.IPv4Network((0x64400000, 10))
TAILSCALE_V6 = ipaddress.IPv6Network('fd7a:115c:a1e0::/48')


class Problem(ValueError):
    """A short, non-secret, user-visible reason to stop."""


def require(condition, reason):
    if not condition:
        raise Problem(reason)


def token(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9._-]{0,252}', value))


def filename(value):
    return (token(value) and not value.endswith('.') and
            not re.fullmatch(r'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])', value.split('.')[0]))


def address(value):
    if token(value):
        return True
    try:
        return isinstance(value, str) and '%' not in value and bool(ipaddress.IPv6Address(value))
    except ValueError:
        return False


def kind(host):
    if host.lower().rstrip('.').endswith('.ts.net'):
        return 'ts'
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return 'other'
    if ip in SHARED_V4 or ip in TAILSCALE_V6:
        return 'ts'
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        return 'local'
    if ip.is_private and not ip.is_reserved:
        return 'lan'
    return 'wan'


def words(line):
    # Preserve backslashes in Windows paths. Reject syntax outside the portable subset.
    lexer = shlex.shlex(line, posix=True)
    lexer.whitespace_split = True
    lexer.escape = ''
    try:
        fields = list(lexer)
    except ValueError:
        raise Problem('invalid_config_quoting') from None
    if fields:
        key, sep, value = fields[0].partition('=')
        fields = [key.lower()] + ([value] if sep and value else []) + fields[1:]
        if fields[1:2] == ['=']:
            del fields[1]
    return fields


def expand(value, root):
    value = value.replace('\\', '/')
    require('%' not in value and '$' not in value, 'dynamic_file_path')
    if value.startswith('~/'):
        return root.parent / value[2:]
    require(Path(value).is_absolute(), 'relative_file_path')
    return Path(value)


def directives(path, root, seen, local_includes=False):
    resolved = path.resolve()
    require(resolved not in seen and len(seen) < 64, 'repeated_or_deep_include')
    seen.add(resolved)
    require(path.is_file() and path.stat().st_size <= 2**20, 'config_missing_or_too_large')
    conditional = False
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        parts = words(line)
        if not parts:
            continue
        key, *values = parts
        require(values, 'empty_directive')
        if key == 'include':
            require(not conditional, 'conditional_include_needs_review')
            for value in values:
                value = value.replace('\\', '/')
                if value.startswith('~/.ssh/'):
                    value = value[7:]
                # Desktop clients sometimes keep a static config in their own
                # per-user directory. Read it only for local diagnostics/login.
                external = Path(value).expanduser() if value.startswith('~/') else Path(value)
                if external.is_absolute():
                    require(local_includes and root == Path.home() / '.ssh' and os.name == 'posix'
                            and not any(c in value for c in '*?[') and not external.is_symlink()
                            and Path.home().resolve() in external.resolve().parents
                            and (external.name in ('config', 'ssh_config') or external.suffix == '.conf')
                            and external.is_file() and external.stat().st_uid == os.getuid()
                            and not external.stat().st_mode & 0o022, 'external_include_needs_review')
                    yield from directives(external, root, seen)
                    yield 'end_include', []
                    continue
                require(not Path(value).is_absolute() and '..' not in Path(value).parts
                        and '**' not in value, 'external_include_needs_review')
                require('/' in value or not any(c in value for c in '*?['), 'broad_include_needs_review')
                matches = sorted(root.glob(value))
                require(matches, 'missing_include')
                for child in matches:
                    require(root.resolve() in child.resolve().parents, 'external_include_needs_review')
                    yield from directives(child, root, seen, local_includes)
                    yield 'end_include', []
        else:
            if key in ('host', 'match'):
                conditional = True
            yield key, values


@dataclass(frozen=True)
class Route:
    aliases: tuple
    host: str
    user: str
    port: int
    hostkeyalias: str
    identity: Path
    known: tuple
    keepalive: tuple = ()

    @property
    def lookup(self):
        host = normalized(self.host)
        return self.hostkeyalias.lower() or (host if self.port == 22 else f'[{host}]:{self.port}')

    @property
    def via(self):
        return kind(self.host)

    @property
    def name(self):
        return next((x for x in self.aliases if x.lower().endswith('-' + self.via)),
                    next((x for x in self.aliases if not is_ip(x)), self.aliases[0]))

    @property
    def group(self):
        # Equal-looking suffixes or reused IdentityFiles alone cannot establish equivalence.
        return self.user, self.identity, self.lookup.lower()


def is_ip(name):
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def normalized(host):
    return str(ipaddress.ip_address(host)) if is_ip(host) else host.lower()


def make_route(root, aliases, opts):
    allowed = {'hostname', 'user', 'port', 'hostkeyalias', 'identityfile', 'identitiesonly',
               'userknownhostsfile', 'stricthostkeychecking', 'serveraliveinterval', 'serveralivecountmax'}
    require(not opts.keys() - allowed, 'unsupported_directive')
    require(all(len(v) == 1 or k == 'userknownhostsfile' for k, v in opts.items()), 'multiple_values')
    def opt(key, default=''):
        return opts.get(key, [default])[0]
    require(opt('stricthostkeychecking', 'ask').lower() in ('yes', 'ask', 'true'), 'weak_host_check')
    require(opt('identitiesonly').lower() in ('yes', 'true'), 'explicit_identity_required')
    host, user, pin = opt('hostname'), opt('user'), opt('hostkeyalias')
    require(address(host) and token(user) and (not pin or address(pin)), 'incomplete_host_or_user')
    require(opt('port', '22').isdigit() and 0 < int(opt('port', '22')) < 65536, 'invalid_port')
    identity = expand(opt('identityfile'), root)
    require(filename(identity.name), 'unsupported_identity_name')
    known = tuple(expand(v, root) for v in opts.get('userknownhostsfile', ['~/.ssh/known_hosts', '~/.ssh/known_hosts2']))
    alive = tuple((k, opt(k)) for k in ('serveraliveinterval', 'serveralivecountmax') if k in opts)
    require(all(re.fullmatch(r'[0-9]{1,7}', v) for _, v in alive), 'invalid_keepalive')
    return Route(aliases, host, user, int(opt('port', '22')), pin, identity, known, alive)


def first_options(blocks):
    """OpenSSH keeps the first scalar value. IdentityFile is additive."""
    result = {}
    for options in blocks:
        for key, fields in options.items():
            if key == 'identityfile':
                result.setdefault(key, []).extend(fields)
            else:
                result.setdefault(key, fields)
    return result


class Config:
    def __init__(self, root, *, local_includes=False):
        self.root = root
        self.routes, self.blocked, self.index = [], {}, {}
        self._trust = {}
        self.defaults = {}
        self.state = 'no_config'
        if root is None:  # in-memory projection of an export
            return
        config = root / 'config'
        if not config.exists():
            return
        self.state = 'empty_config'
        blocks = [((), {})]
        for key, fields in directives(config, root, set(), local_includes):
            require(key != 'match', 'match_needs_manual_review')
            if key == 'end_include' and not fields:
                blocks.append(((), {}))
            elif key == 'host':
                require(fields == ['*'] or all(token(a) for a in fields), 'pattern_host_needs_manual_review')
                blocks.append((() if fields == ['*'] else tuple(fields), {}))
            else:
                blocks[-1][1].setdefault(key, []).extend(fields)
        defaults = [(i, o) for i, (names, o) in enumerate(blocks) if not names and o]
        self.defaults = first_options(opts for _, opts in defaults)
        seen = set()
        for names, _ in blocks:
            for alias in names:
                name = alias.lower()
                if name in seen:
                    self.blocked[name] = 'overlapping_host_blocks'
                seen.add(name)
        if seen:
            self.state = 'configured'
        for i, (names, options) in enumerate(blocks):
            if not names:
                continue
            usable = tuple(a for a in names if a.lower() not in self.blocked)
            if not usable:
                continue
            opts = first_options(o for _, o in sorted(defaults + [(i, options)]))
            try:
                route = make_route(root, usable, opts)
            except Problem as exc:
                self.blocked.update(dict.fromkeys((n.lower() for n in usable), str(exc)))
                continue
            self.register(route)

    def register(self, route):
        self.routes.append(route)
        self.index.update(dict.fromkeys((n.lower() for n in route.aliases), route))
        self.state = 'configured'

    def resolve(self, selector, via='auto'):
        require(token(selector), 'invalid_alias')
        name = selector.lower()
        require(name not in self.blocked, self.blocked.get(name))
        hits = [self.index[x] for x in (name, name + '-ts', name + '-lan', name + '-win', name + '-windows') if x in self.index]
        require(hits, 'alias_not_registered')
        require(len({r.group for r in hits}) == 1, 'ambiguous_device')
        base = hits[0]
        # Different literal names can identify the same machine. Partial imports may
        # also have split equivalent aliases into separate blocks.
        grouped = {}
        for r in self.routes:
            if r.group != base.group or r.via == 'local' or (via != 'auto' and r.via != via):
                continue
            if r.via not in grouped:
                grouped[r.via] = r
                continue
            earlier = grouped[r.via]
            require((r.host, r.port, r.hostkeyalias, r.keepalive) ==
                    (earlier.host, earlier.port, earlier.hostkeyalias, earlier.keepalive), 'ambiguous_route')
            require(self.keys(earlier) == self.keys(r), 'host_trust_mismatch')
            grouped[r.via] = Route(earlier.aliases + r.aliases, earlier.host, earlier.user,
                                   earlier.port, earlier.hostkeyalias, earlier.identity, earlier.known,
                                   earlier.keepalive)
        routes = list(grouped.values())
        if via != 'auto':
            require(routes, 'route_not_registered')
            return routes[0], routes
        require(routes, 'no_portable_route')
        require(base.via in grouped, 'no_portable_route')
        return grouped[base.via], routes

    def select(self, selector, via='auto'):
        """A literal path selector never grants scope over sibling connections."""
        name = selector.lower()
        # A spoken OS suffix can name an existing alias, never a new address.
        spoken = re.fullmatch(r'([a-z0-9_][a-z0-9._-]*)(?: +|-)windows', name)
        if spoken and name not in self.index and name not in self.blocked:
            names = [spoken[1] + suffix for suffix in ('-win', '-windows')]
            hits = [n for n in names if n in self.index or n in self.blocked]
            require(hits, 'alias_not_registered')
            require(len(hits) == 1 or (all(n in self.index for n in hits) and
                    len({self.index[n].group for n in hits}) == 1), 'ambiguous_device')
            name = hits[0]
        if name.endswith(('-ts', '-lan', '-wan')) or is_ip(name):
            require(name in self.index, self.blocked.get(name, 'alias_not_registered'))
            route = self.index[name]
            require(route.via != 'local', 'no_portable_route')
            require(is_ip(name) or name.endswith('-' + route.via), 'route_label_mismatch')
            require(via in ('auto', route.via), 'conflicting_route_request')
            return route, [route]
        return self.resolve(name, via)

    def keys(self, route):
        k = route.lookup, route.known
        if k not in self._trust:
            self._trust[k] = public_records(*k)
        return self._trust[k]

    def check_group(self, routes):
        sets = [set(self.keys(r)) for r in routes]
        require(all(sets), 'missing_host_trust')
        require(set.intersection(*sets), 'host_trust_mismatch')
        reject_conflicts(set.union(*sets))


def reject_conflicts(records):
    require(len({key_type for key_type, _ in records}) == len(records), 'conflicting_host_keys')


def validate_key(key_type, blob):
    require(key_type in ('ssh-ed25519', 'ssh-rsa', 'ecdsa-sha2-nistp256', 'ecdsa-sha2-nistp384',
                         'ecdsa-sha2-nistp521') and isinstance(blob, str) and len(blob) < 16384,
            'unsupported_host_key')
    try:
        raw = base64.b64decode(blob, validate=True)
    except ValueError:
        raise Problem('invalid_public_host_key') from None
    header = len(key_type).to_bytes(4, 'big') + key_type.encode()
    require(raw.startswith(header) and len(raw) >= len(header) + 36, 'invalid_public_host_key')


def public_records(lookup, paths):
    result = set()
    for path in paths:
        if not path.is_file():
            continue
        # OpenSSH performs exact, hashed and non-standard-port lookups, including aliases.
        try:
            p = subprocess.run(['ssh-keygen', '-F', lookup, '-f', str(path)], capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=5)
        except FileNotFoundError:
            raise Problem('missing_ssh_keygen') from None
        except (OSError, subprocess.SubprocessError):
            raise Problem('trust_lookup_failed') from None
        require(p.returncode == 0 or (p.returncode == 1 and not p.stderr.strip()), 'trust_lookup_failed')
        for line in p.stdout.splitlines():
            if not line or line.startswith(b'#'):
                continue
            fields = line.split()
            require(len(fields) >= 3 and not fields[0].startswith(b'@'), 'trust_marker_needs_review')
            key_type, blob = [s.decode('ascii') for s in fields[1:3]]
            validate_key(key_type, blob)
            result.add((key_type, blob))
    reject_conflicts(result)
    return tuple(sorted(result))
