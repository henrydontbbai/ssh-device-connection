#!/usr/bin/env python3
"""One entry point for named devices. Plan offline, verify explicitly, migrate without secrets."""

import argparse
import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

from ssh_profiles import Config, Problem, is_ip, normalized, require, token


def candidates(config, name, task, via):
    base, routes = config.select(name, via)
    if len(routes) == 1:
        return routes
    options = {r.via: r for r in routes}
    order = ('lan', 'ts') if task == 'transfer' else ('ts', 'lan')
    # Never introduce a public fallback. A standalone existing route still works.
    preferred = [options[t] for t in order if t in options]
    return preferred or [base]


def failure(message):
    text = message.lower()
    if 'identification has changed' in text or 'revoked host key' in text:
        return 'host_key_changed'
    if 'host key verification failed' in text or 'strict checking' in text:
        return 'host_key_unverified'
    if 'permission denied' in text or 'authentication failed' in text or 'load key' in text:
        return 'authentication_failed'
    # A stale LAN endpoint may accept TCP and immediately close before sending
    # even the SSH banner. Only OpenSSH's local trace can establish this phase.
    lines = text.splitlines()
    if (any(line.startswith('debug1: local version string ssh-') for line in lines)
            and 'kex_exchange_identification: connection closed by remote host' in lines
            and not any(marker in text for marker in ('remote protocol version', 'authenticating to',
                        'server host key', 'authenticated to', 'sending command', 'banner line'))):
        return 'closed_before_banner'
    # Only OpenSSH's own pre-connect diagnostics allow another route. No retry after
    # banner exchange, an overall timeout, remote output, login, or ambiguous failure.
    if 'local version string' not in text and 'connection established' not in text:
        for line in lines:
            if line.startswith('ssh: connect to host ') and any(x in line for x in (
                    'connection refused', 'connection timed out', 'network is unreachable',
                    'no route to host', 'host is down', 'host is unreachable')):
                return 'unreachable'
            if line.startswith('ssh: could not resolve hostname '):
                return 'unreachable'
    return 'unconfirmed'


def strict_options(timeout):
    opts = ['BatchMode=yes', 'StrictHostKeyChecking=yes', 'UpdateHostKeys=no',
            'ClearAllForwardings=yes', 'ForwardAgent=no', 'PermitLocalCommand=no',
            'ControlMaster=no', 'ControlPath=none', 'ConnectionAttempts=1',
            'PreferredAuthentications=publickey', f'ConnectTimeout={timeout}']
    return ['-o' + opt for opt in opts]


def probe(route, timeout):
    opts = strict_options(timeout)
    # Keep diagnostics in memory only. The JSON report contains a status code.
    if route.via == 'lan':
        opts.append('-oLogLevel=DEBUG1')
    cmd = ['ssh', '-nT', *opts, route.name, 'hostname']
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout + 8)
    except subprocess.TimeoutExpired:
        return 'timeout_unconfirmed'
    except FileNotFoundError:
        return 'missing_ssh'
    except OSError:
        return 'ssh_start_failed'
    if p.returncode == 0 and p.stdout.strip():
        return 'verified'
    if p.returncode != 255 or p.stdout.strip():
        return 'remote_result_unconfirmed'
    return failure(p.stderr.decode('utf-8', errors='replace').strip())


def roundtrip(route, timeout):
    """One SFTP batch, no user-provided paths. A failed mkdir aborts before put.

    Continue through transfer errors to clean up. A successful final rmdir
    proves the directory is gone. Only matching bytes prove both operations.
    """
    directory = 'ssh-check-' + secrets.token_hex(16)
    remote = directory + '/payload.bin'
    batch = (f'mkdir {directory}\n-put send.bin {remote}\n-get {remote} received.bin\n'
             f'-rm {remote}\nrmdir {directory}\n').encode('ascii')
    outcome = dict(read_verified=None, write_verified=None, cleanup_verified=None,
                   sha256_match=None, roundtrip_bytes=0)
    with tempfile.TemporaryDirectory(prefix='ssh-check-') as tmp:
        payload = secrets.token_bytes(65536)
        (Path(tmp) / 'send.bin').write_bytes(payload)
        cmd = ['sftp', '-b', '-', *strict_options(timeout), route.name]
        try:
            p = subprocess.run(cmd, cwd=tmp, input=batch, capture_output=True, timeout=timeout + 30)
        except FileNotFoundError:
            return dict(outcome, error='missing_sftp')
        except subprocess.TimeoutExpired:
            return dict(outcome, error='roundtrip_timeout_unconfirmed', check_directory=directory)
        except OSError:
            return dict(outcome, error='sftp_start_failed', check_directory=directory)
        received = Path(tmp) / 'received.bin'
        if received.is_file():
            with received.open('rb') as stream:
                data = stream.read(len(payload) + 1)
            outcome['sha256_match'] = hashlib.sha256(data).digest() == hashlib.sha256(payload).digest()
            if outcome['sha256_match']:
                outcome.update(read_verified=True, write_verified=True, roundtrip_bytes=len(payload))
        if p.returncode:
            return dict(outcome, error='roundtrip_incomplete', check_directory=directory)
        outcome['cleanup_verified'] = True
        if not outcome['sha256_match']:
            outcome['error'] = 'roundtrip_content_unverified'
        return outcome


NEXT = {
    'no_config': 'preview_profile_import_or_register_device',
    'empty_config': 'preview_profile_import_or_register_device',
    'alias_not_registered': 'check_registered_alias_or_import_profile',
    'missing_identity': 'check_local_identity_and_independent_authorization',
    'missing_host_trust': 'confirm_host_identity_from_trusted_source',
    'authentication_failed': 'check_account_and_authorization',
    'host_key_changed': 'stop_and_verify_host_identity',
    'host_key_unverified': 'confirm_host_identity_from_trusted_source',
    'roundtrip_incomplete': 'inspect_test_directory_before_retry',
    'roundtrip_timeout_unconfirmed': 'inspect_test_directory_before_retry',
    'previous_roundtrip_incomplete': 'review_previous_device_before_retry',
}


def inspect(config, selectors, task, via, live, timeout, run=probe, *, ready=False, transfer=False):
    results = []
    uncertain_writes, completed = {}, {}
    for name in selectors:
        row = {'device': name if token(name.replace(' ', '-')) and not is_ip(name) else '<target>', 'ok': False,
               'selected': None, 'routes': [], 'login_verified': None, 'write_verified': None}
        results.append(row)
        try:
            require(config.state == 'configured', config.state)
            routes = candidates(config, name, task, via)
            group = routes[0].group
            if live and transfer and group in uncertain_writes:
                row['previous_device'] = uncertain_writes[group]
                raise Problem('previous_roundtrip_incomplete')
            checked = []
            for route in routes:
                item = {'via': route.via, 'alias': route.name if not is_ip(route.name) else '<address>',
                        'identity_present': route.identity.is_file(), 'status': 'not_attempted'}
                row['routes'].append(item)
                if live and (row['ok'] or row.get('error')):
                    continue
                endpoint = (group, route.via, route.host, route.port, route.known)
                checked.append(route)
                try:
                    config.check_group(checked)
                    if live or ready:
                        require(item['identity_present'], 'missing_identity')
                    if live and transfer and endpoint in completed:
                        earlier = completed[endpoint]
                        item['status'] = 'already_verified'
                        row.update(ok=True, selected=earlier['selected'], reused_result_from=earlier['device'],
                                   login_verified=True, write_verified=True, read_verified=True,
                                   cleanup_verified=True, sha256_match=True, roundtrip_bytes=earlier['roundtrip_bytes'])
                        continue
                    item['status'] = run(route, timeout) if live else 'configured'
                except Problem as exc:
                    item['status'] = str(exc)
                if item['status'] in ('configured', 'verified'):
                    if not row['ok']:
                        row.update(ok=True, selected=item['alias'], login_verified=True if live else None)
                        if live and transfer:
                            uncertain_writes[group] = row['device']
                            row.update(roundtrip(route, timeout))
                            row['ok'] = 'error' not in row
                            if row['ok']:
                                del uncertain_writes[group]
                                completed[endpoint] = row
                elif (item['status'] == 'closed_before_banner' and task == 'transfer'
                      and route.via == 'lan' and len(routes) > 1 and routes[1].via == 'ts'):
                    continue
                elif item['status'] != 'unreachable' and not row['ok']:
                    row['error'] = item['status']
                    if not live:
                        break
                elif not live and item['status'] != 'configured':
                    row['fallback_ready'] = False
            if not row['ok']:
                row.setdefault('error', 'unreachable')
        except Problem as exc:
            row.update(ok=False, error=str(exc))
        except (OSError, UnicodeError, subprocess.SubprocessError, ValueError) as exc:
            row.update(ok=False, error=type(exc).__name__)
        if 'error' in row:
            row['next_step'] = NEXT.get(row['error'], 'review_device_status')
    return {'ok': all(r['ok'] for r in results), 'results': results}


def tailnet_status():
    """Read the local daemon once. Never persist the peer list or use it to log in."""
    try:
        p = subprocess.run(['tailscale', 'status', '--json'], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=8)
        data = json.loads(p.stdout) if not p.returncode else None
    except FileNotFoundError:
        return 'missing_cli', []
    except (OSError, subprocess.SubprocessError, ValueError):
        return 'status_unavailable', []
    if not isinstance(data, dict) or not isinstance(data.get('BackendState'), str):
        return 'status_unavailable', []
    if data['BackendState'] != 'Running':
        return 'not_running', []
    peers = data.get('Peer') or {}
    if not isinstance(peers, dict):
        return 'status_unavailable', []
    return 'running', [p for p in peers.values() if isinstance(p, dict)]


def peer_status(config, selector, peers):
    # Match an existing endpoint first. On a fresh machine allow only an exact
    # device name, never a numeric suffix or an inferred address.
    try:
        route, _ = config.select(selector, 'ts')
        target, match = normalized(route.host).rstrip('.'), 'registered_endpoint'
    except Problem as exc:
        if str(exc) not in ('alias_not_registered', 'route_not_registered') or not token(selector) or is_ip(selector):
            return dict(match='not_resolved', online=None)
        target, match = selector.lower().rstrip('.'), 'exact_name'
    hits = []
    for peer in peers:
        dns = str(peer.get('DNSName') or '').lower().rstrip('.')
        if match == 'registered_endpoint':
            addresses = peer.get('TailscaleIPs') or []
            values = {normalized(ip) for ip in addresses if isinstance(ip, str)} if isinstance(addresses, list) else set()
            values.add(dns)
        else:
            values = {dns, dns.split('.')[0], str(peer.get('HostName') or '').lower()}
        if target in values:
            hits.append(peer)
    if len(hits) != 1:
        return dict(match='ambiguous' if hits else 'not_listed', online=None)
    online = hits[0].get('Online')
    return dict(match=match, online=online if isinstance(online, bool) else None)


def doctor(config, selectors, task, via, tailscale=False):
    tools = {tool: shutil.which(tool) is not None for tool in ('ssh', 'ssh-keygen', 'sftp')}
    report = inspect(config, selectors, task, via, False, 0, ready=True)
    report.update(config=config.state, tools=tools, registered_routes=len(config.routes),
                  blocked_aliases=len(config.blocked), network_checked=False,
                  python='.'.join(map(str, sys.version_info[:3])))
    if not tools['ssh'] or not tools['ssh-keygen']:
        report.update(ok=False, error='missing_openssh_tools', next_step='check_openssh_client')
    elif config.state != 'configured':
        report.update(ok=False, error=config.state, next_step=NEXT[config.state])
    elif not config.routes:
        report.update(ok=False, error='no_supported_routes', next_step='review_device_status')
    elif report['ok']:
        report['next_step'] = 'verify_selected_devices' if selectors else 'run_doctor_with_device_names'
    if tailscale:
        state, peers = tailnet_status()
        report['tailscale_state'] = state
        if state == 'running':
            for name, row in zip(selectors, report['results']):
                row['tailscale'] = peer_status(config, name, peers)
        elif report['ok']:
            report.update(ok=False, error='tailscale_status_unavailable', next_step='check_local_tailscale_client')
    return report


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ssh-dir', type=Path, default=Path.home() / '.ssh', help='offline operations only')
    commands = p.add_subparsers(dest='action', required=True)
    for action, help_text in [('doctor', 'offline client readiness'), ('plan', 'offline route order'),
                              ('verify', 'strict hostname check, optional temporary SFTP round trip')]:
        sub = commands.add_parser(action, help=help_text)
        sub.add_argument('devices', nargs='*' if action == 'doctor' else '+')
        sub.add_argument('--task', choices=('shell', 'transfer'), default=None if action == 'verify' else 'shell')
        sub.add_argument('--via', choices=('auto', 'ts', 'lan', 'wan'), default='auto')
        if action != 'doctor':
            sub.add_argument('--timeout', choices=range(1, 31), type=int, default=6, metavar='SECONDS')
        else:
            sub.add_argument('--tailscale', action='store_true', help='also check the local Tailscale status for these names')
        if action == 'verify':
            sub.add_argument('--roundtrip', action='store_true', help='write, read and remove a 64 KiB SFTP test file')
    out = commands.add_parser('export', help='preview selected profiles, write only with --output')
    out.add_argument('devices', nargs='+')
    out.add_argument('--via', choices=('ts', 'lan', 'wan'), default='auto',
                     help='include only this route for every device; missing routes stop the export')
    out.add_argument('--output', type=Path)
    check = commands.add_parser('validate', help='check a package without extracting it')
    check.add_argument('bundle', type=Path)
    load = commands.add_parser('import', help='offline merge preview, explicit apply with trusted digest')
    load.add_argument('bundle', type=Path)
    load.add_argument('--bind', action='append', default=[], metavar='SOURCE_NAME=LOCAL_NAME')
    load.add_argument('--apply', action='store_true')
    load.add_argument('--sha256', help='digest obtained independently from the exporting computer')
    return p


def main():
    args = parser().parse_args()
    root = args.ssh_dir.expanduser().absolute()
    try:
        if args.action in ('doctor', 'plan', 'verify'):
            live = args.action == 'verify'
            require(not live or root == Path.home() / '.ssh', 'verify_requires_current_user_config')
            config = Config(root, local_includes=True)
            if args.action == 'doctor':
                require(not args.tailscale or root == Path.home() / '.ssh', 'tailscale_requires_current_user_config')
                report = doctor(config, args.devices, args.task, args.via, args.tailscale)
            else:
                transfer = live and args.roundtrip
                require(not transfer or args.task != 'shell', 'conflicting_task_request')
                task = 'transfer' if transfer else args.task or 'shell'
                report = inspect(config, args.devices, task, args.via, live, args.timeout,
                                 transfer=transfer)
        else:
            from ssh_bundle import export_profiles, import_profiles, validate_bundle
            if args.action == 'export':
                report = export_profiles(Config(root), args.devices, args.output, args.via)
            elif args.action == 'validate':
                report = validate_bundle(args.bundle)
            else:
                report = import_profiles(root, args.bundle, args.bind, args.apply, args.sha256)
    except Problem as exc:
        report = {'ok': False, 'error': str(exc)}
    except (OSError, UnicodeError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        report = {'ok': False, 'error': type(exc).__name__}
    print(json.dumps(dict(action=args.action, **report), ensure_ascii=True, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
