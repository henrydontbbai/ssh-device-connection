"""Portable client profiles. Archive members are data, never commands or private keys."""

import hashlib
import io
import json
import os
import stat
import subprocess
import tempfile
import time
import zipfile
import zlib
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from ssh_profiles import (Config, Problem, Route, address, filename, is_ip, normalized, public_records,
                          reject_conflicts, require, token, validate_key)

PREFIX = 'ssh-device-migration/'
MANIFEST = PREFIX + 'manifest.json'
DATA = PREFIX + 'profiles.json'
FORMAT = 'ssh-device-migration/v2'
LEGACY = 'ssh-device-migration/v1'
LIMIT = 8 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def decode(data):
    def pairs(items):
        require(len(items) == len(dict(items)), 'duplicate_json_key')
        return dict(items)
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=pairs)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise Problem('invalid_json') from None


def new_file(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600), 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def profile(route, keys):
    return dict(aliases=list(route.aliases), host=route.host, user=route.user, port=route.port,
                pin=route.hostkeyalias, identity=route.identity.name, alive=dict(route.keepalive),
                trust=[list(pair) for pair in keys])


def export_profiles(config, names, output, via='auto'):
    selected, identities, requested = defaultdict(dict), {}, []
    for name in names:
        base, routes = config.select(name, via)
        requested.append((name, base))
        for route in routes:
            previous = selected[base.group].get(route.via)
            if previous:
                require((route.host, route.port, route.hostkeyalias, route.keepalive) ==
                        (previous.host, previous.port, previous.hostkeyalias, previous.keepalive)
                        and config.keys(route) == config.keys(previous), 'ambiguous_route')
                route = replace(route, aliases=tuple(dict.fromkeys(previous.aliases + route.aliases)))
            selected[base.group][route.via] = route
            key = route.identity.name.casefold()
            require(identities.setdefault(key, route.identity) == route.identity, 'identity_name_collision')
    for group in selected.values():
        config.check_group(group.values())
    routes = [r for group in selected.values() for r in group.values()]
    # Preview and write must agree, including when separate trust files contain
    # partially overlapping key sets for the same lookup name.
    raw_profiles = [profile(r, config.keys(r)) for r in routes]
    check_profiles(raw_profiles)
    projection = Config(None)
    for route in routes:
        projection.register(route)
        projection._trust[route.lookup, route.known] = config.keys(route)
    selectors = []
    for name, base in requested:
        try:
            resolved, _ = projection.select(name)
            preserved = resolved.group == base.group
        except Problem:
            preserved = False
        selectors.append(dict(requested='<address>' if is_ip(name) else name, name_preserved=preserved,
                              usable_alias=base.name if not is_ip(base.name) else '<address>'))
    report = dict(ok=True, format=FORMAT, devices=len(selected), routes=len(routes),
                  aliases=sum(len(r.aliases) for r in routes), contains_private_key=False,
                  selectors=selectors,
                  scope=[dict(via=r.via, aliases=[a for a in r.aliases if not is_ip(a)],
                              address_aliases=sum(is_ip(a) for a in r.aliases)) for r in routes],
                  requires_local_identity=True, written=False)
    if output is None:
        return report
    require(output.suffix.lower() == '.zip', 'expected_zip_path')
    data = encode(raw_profiles)
    manifest = encode(dict(format=FORMAT, profiles_sha256=digest(data), routes=len(routes)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, manifest)
        z.writestr(DATA, data)
    archive = buffer.getvalue()
    load_bytes(archive)  # Run the destination's checks before creating any output.
    new_file(output, archive)
    return dict(report, written=True, sha256=digest(archive))


def parse_profile(obj):
    fields = {'host', 'port', 'aliases', 'user', 'identity', 'pin', 'trust', 'alive'}
    require(isinstance(obj, dict) and set(obj) == fields, 'invalid_profile_fields')
    aliases = obj['aliases']
    require(isinstance(aliases, list) and 0 < len(aliases) <= 64 and
            all(token(a) for a in aliases), 'invalid_alias')
    require(address(obj['host']) and token(obj['user']) and filename(obj['identity']) and
            (obj['pin'] == '' or address(obj['pin'])) and type(obj['port']) is int and
            0 < obj['port'] < 65536, 'invalid_endpoint')
    alive = obj['alive']
    require(isinstance(alive, dict) and set(alive) <= {'serveraliveinterval', 'serveralivecountmax'} and
            all(isinstance(v, str) and v.isascii() and v.isdigit() and len(v) <= 7 for v in alive.values()),
            'invalid_keepalive')
    route = Route(tuple(aliases), obj['host'], obj['user'], obj['port'], obj['pin'],
                  Path(obj['identity']), (), tuple(sorted(alive.items(), reverse=True)))
    require(route.via != 'local', 'local_endpoint')
    require(isinstance(obj['trust'], list) and 0 < len(obj['trust']) <= 16, 'invalid_trust')
    keys = set()
    for pair in obj['trust']:
        require(isinstance(pair, list) and len(pair) == 2, 'invalid_host_key')
        validate_key(*pair)
        keys.add(tuple(pair))
    reject_conflicts(keys)
    return route, keys


def load_bytes(raw):
    require(len(raw) <= LIMIT, 'archive_too_large')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries = z.infolist()
            require(0 < len(entries) <= 256 and sum(x.file_size for x in entries) <= LIMIT, 'archive_limits')
            names = set()
            for item in entries:
                name = item.filename
                parts = name.rstrip('/').split('/')
                mode = stat.S_IFMT(item.external_attr >> 16)
                require(name == item.orig_filename and name.startswith(PREFIX) and
                        all(p not in ('', '.', '..') and ':' not in p and '\\' not in p for p in parts)
                        and mode in (0, stat.S_IFREG, stat.S_IFDIR) and not item.flag_bits & 1
                        and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), 'invalid_member')
                require(name.casefold() not in names, 'duplicate_member')
                names.add(name.casefold())
            require(MANIFEST in z.namelist(), 'missing_manifest')
            manifest = decode(z.read(MANIFEST))
            require(isinstance(manifest, dict), 'invalid_manifest')
            if manifest.get('format') == LEGACY:
                require(PREFIX + 'client/config' in z.namelist(), 'missing_legacy_config')
                # Never extract legacy contents or pass imported OpenSSH directives to ssh -G.
                return LEGACY, []
            require(set(z.namelist()) == {MANIFEST, DATA} and manifest.get('format') == FORMAT
                    and set(manifest) == {'format', 'routes', 'profiles_sha256'}, 'unexpected_package')
            body = z.read(DATA)
            require(digest(body) == manifest['profiles_sha256'], 'digest_mismatch')
            profiles = decode(body)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, RuntimeError, zlib.error):
        raise Problem('invalid_archive') from None
    require(isinstance(profiles, list) and type(manifest['routes']) is int and
            len(profiles) == manifest['routes'], 'invalid_route_count')
    return FORMAT, check_profiles(profiles)


def check_profiles(profiles):
    require(0 < len(profiles) <= 256, 'invalid_route_count')
    parsed = [parse_profile(p) for p in profiles]
    aliases, trust = set(), defaultdict(set)
    for route, keys in parsed:
        for a in route.aliases:
            require(a.lower() not in aliases, 'duplicate_alias')
            aliases.add(a.lower())
        lookup = route.lookup.lower()
        require(not trust[lookup] or trust[lookup] == keys, 'inconsistent_route_trust')
        trust[lookup].update(keys)
    require(len(aliases) <= 1024, 'too_many_aliases')
    return parsed


def read_bundle(path):
    require(path.is_file() and path.stat().st_size <= LIMIT, 'archive_missing_or_too_large')
    with path.open('rb') as file:
        raw = file.read(LIMIT + 1)
    version, profiles = load_bytes(raw)
    return version, profiles, digest(raw)


def validate_bundle(path):
    version, profiles, sha = read_bundle(path)
    return dict(ok=True, format=version, sha256=sha, routes=len(profiles),
                validation='profiles' if profiles else 'legacy_layout_only', can_import=bool(profiles))


def render(route):
    lines = ['Host ' + ' '.join(route.aliases), '  HostName ' + route.host, '  User ' + route.user,
             '  Port ' + str(route.port), '  IdentityFile ~/.ssh/' + route.identity.name,
             '  IdentitiesOnly yes', '  StrictHostKeyChecking yes',
             '  UserKnownHostsFile ~/.ssh/' + route.known[0].name + ' ~/.ssh/known_hosts']
    if route.hostkeyalias:
        lines.append('  HostKeyAlias ' + route.hostkeyalias)
    lines.extend(f'  {key} {value}' for key, value in route.keepalive)
    return '\n'.join(lines) + '\n'


def route_equivalent(left, right):
    def values(r):
        return normalized(r.host), r.user, r.port, r.hostkeyalias.lower(), r.identity, r.keepalive
    return values(left) == values(right)


def route_conflicts(current, planned):
    """Keep literal, abbreviated and spoken selectors stable across a merge."""
    names = set()
    for route, _ in planned:
        for alias in route.aliases:
            name = alias.lower()
            names.add(name)
            if name.endswith(('-ts', '-lan', '-win', '-windows')):
                stem = name.rsplit('-', 1)[0]
                names.add(stem)
                if name.endswith(('-win', '-windows')):
                    names.update((stem + ' windows', stem + '-windows'))
    previous = {}
    for name in names:
        try:
            previous[name] = current.select(name)[0].group
        except Problem:
            pass
    for route, keys in planned:
        current.register(route)
        current._trust[route.lookup, route.known] = tuple(sorted(keys))
    conflicts = []
    for name in sorted(names):
        try:
            base, routes = current.select(name)
            require(previous.get(name, base.group) == base.group, 'changed_device')
            current.check_group(routes)
        except Problem:
            conflicts.append(name)
    return conflicts


def effective_check(candidate, additions):
    # Only evaluate directives built by render(), never arbitrary archived or existing commands.
    for r in additions:
        for alias in r.aliases:
            p = subprocess.run(['ssh', '-G', '-F', str(candidate), alias], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5)
            fields = dict(line.split(' ', 1) for line in p.stdout.decode('utf-8', 'replace').splitlines() if ' ' in line)
            require(p.returncode == 0 and normalized(fields.get('hostname', '')) == normalized(r.host) and
                    fields.get('user') == r.user and fields.get('port') == str(r.port) and
                    fields.get('hostkeyalias', '').lower() == r.hostkeyalias.lower() and
                    fields.get('identityfile') == '~/.ssh/' + r.identity.name and
                    fields.get('identitiesonly') in ('true', 'yes') and
                    fields.get('stricthostkeychecking') in ('true', 'yes'), 'openssh_config_mismatch')


def put_config(root, old, additions, trust_path, trust_data):
    root.mkdir(exist_ok=True, mode=0o700)
    target = root / 'config'
    text = '\n'.join(render(r) for r in additions)
    nl = '\r\n' if b'\r\n' in (old or b'') else '\n'
    chunk = text.replace('\n', nl).encode()
    full = (old or b'') + (nl.encode() if old else b'') + chunk
    backup = None
    # OpenSSH resolves Include globs even while staging. Keep temporary files outside .ssh.
    with tempfile.TemporaryDirectory(prefix='ssh-profiles-') as temp:
        probe = Path(temp) / 'config'
        new_file(probe, chunk)
        effective_check(probe, additions)
    require(not target.is_symlink() and (target.read_bytes() if target.exists() else None) == old,
            'config_changed_during_preview')
    if old is not None:
        backup = root / f'config.bak-devices-{time.time_ns()}'
        new_file(backup, old)
    if not trust_path.exists():
        new_file(trust_path, trust_data)
    require(not trust_path.is_symlink() and trust_path.read_bytes() == trust_data, 'trust_file_conflict')
    fd, tmp = tempfile.mkstemp(prefix='.device-config-', dir=root)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(full)
            f.flush()
            os.fsync(f.fileno())
        require(not target.is_symlink() and (target.read_bytes() if target.exists() else None) == old,
                'config_changed_during_apply')
        if old is not None and os.name == 'nt':
            # ReplaceFileW keeps the existing Windows ACL. Fail if metadata cannot be preserved.
            import ctypes
            replace_file = ctypes.WinDLL('kernel32', use_last_error=True).ReplaceFileW
            if not replace_file(str(target), tmp, None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return backup.name if backup else None


def import_profiles(root, path, bindings, apply, expected):
    version, profiles, sha = read_bundle(path)
    require(version == FORMAT, 'legacy_bundle_review_required')
    require(not (apply or expected) or expected == sha, 'trusted_sha256_required_or_mismatched')
    require(root.name == '.ssh' and not root.is_symlink(), 'expected_ssh_directory')
    local = {}
    for binding in bindings:
        src, _, dest = binding.partition('=')
        require(filename(src) and filename(dest) and src not in local and
                any(r.identity.name == src for r, _ in profiles), 'invalid_identity_binding')
        local[src] = dest
    target = root / 'config'
    require(not target.is_symlink(), 'symlink_config_needs_review')
    old = target.read_bytes() if target.exists() else None
    current = Config(root)
    trust_path = root / ('known_hosts.devices-' + sha[:20])
    default = root / 'known_hosts'
    planned, conflicts, unchanged, missing = [], [], [], set()
    records = set()
    for source, keys in profiles:
        identity = root / local.get(source.identity.name, source.identity.name)
        route = replace(source, identity=identity, known=(trust_path, default))
        if not identity.is_file():
            missing.add(identity.name)
        for alg, blob in keys:
            records.add(f'{route.lookup} {alg} {blob}\n')
        known = public_records(route.lookup, [default, root / 'known_hosts2'])
        require(not known or set(known) <= keys, 'destination_host_trust_conflict')
        fresh = []
        for name in route.aliases:
            existing = current.index.get(name.lower())
            if name.lower() in current.blocked:
                conflicts.append(name)
            elif existing is None:
                fresh.append(name)
            elif (name in existing.aliases and route_equivalent(existing, route)
                  and set(current.keys(existing)) == keys):
                unchanged.append(name)
            else:
                conflicts.append(name)
        if fresh:
            planned.append((replace(route, aliases=tuple(fresh)), keys))
    additions = [r for r, _ in planned]
    if additions:
        # Earlier defaults would win over an appended Host block. Only admit
        # defaults that provably have the same effect as our generated options.
        require(all(k in ('identitiesonly', 'stricthostkeychecking') and len(v) == 1
                    and v[0].lower() in ('true', 'yes') for k, v in current.defaults.items()),
                'destination_defaults_need_review')
    if not conflicts:
        conflicts.extend(route_conflicts(current, planned))
    trust_data = ''.join(sorted(records)).encode()
    require(not trust_path.is_symlink() and (not trust_path.exists() or trust_path.read_bytes() == trust_data),
            'trust_file_conflict')
    result = dict(ok=not conflicts, sha256=sha, applied=False, backup=None, login_verified=None,
                  add=[a for r in additions for a in r.aliases], unchanged=unchanged,
                  conflicts=conflicts, missing_local_identities=sorted(missing))
    if apply and additions and not conflicts:
        result['backup'] = put_config(root, old, additions, trust_path, trust_data)
        result['applied'] = True
    return result
