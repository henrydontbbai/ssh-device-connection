"""Synthetic OpenSSH configurations. Never connect to a real host or read a client key."""

import base64
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import ssh_bundle as bundle
import ssh_devices as cli
from ssh_profiles import Config, Problem, kind


def public_key(byte=1):
    # Structurally valid SSH public host record made entirely of fixture bytes.
    payload = b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20' + bytes([byte]) * 32
    return 'ssh-ed25519 ' + base64.b64encode(payload).decode()


def block(names, host, pin='', identity='lab_key', port=22, extra='', known='~/.ssh/known_hosts'):
    text = (f'Host {names}\n  HostName {host}\n  Port {port}\n  User demo\n'
            f'  IdentityFile "~/.ssh/{identity}"\n  IdentitiesOnly yes\n  UserKnownHostsFile {known}\n')
    if pin:
        text += f'  HostKeyAlias {pin}\n'
    return text + extra


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}


class Lab(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='ssh-fixture-')
        self.addCleanup(temp.cleanup)
        self.lab = Path(temp.name)
        self.src = self.lab / 'source' / '.ssh'
        self.dst = self.lab / 'new user' / '.ssh'
        self.src.mkdir(parents=True)
        self.dst.parent.mkdir()
        self.archive = self.lab / 'profiles.zip'
        self.conf = self.src / 'config'
        self.ts = block('alpha-ts', 'alpha.example.ts.net', '192.0.2.10',
                        known='~/.ssh/known_hosts ~/.ssh/other_hosts')
        self.lan = block('alpha alpha-lan', '192.0.2.10', known='~/.ssh/other_hosts')
        self.other = block('beta beta-ts', 'beta.example.ts.net', identity='second', port=2222)
        self.conf.write_text(self.lan + self.ts + self.other)
        (self.src / 'other_hosts').write_text('192.0.2.10 ' + public_key() + ' omitted-comment\n')
        (self.src / 'known_hosts').write_text('[beta.example.ts.net]:2222 ' + public_key(2) + '\n')
        (self.src / 'lab_key').write_text('opaque fixture must never be exported')
        self.cfg = Config(self.src)

    def command(self, *args, root=None, expected=0):
        p = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'ssh_devices.py'),
                            '--ssh-dir', str(root or self.src), *map(str, args)], capture_output=True)
        self.assertEqual(p.returncode, expected, (p.stdout, p.stderr))
        return json.loads(p.stdout)

    def export(self):
        return bundle.export_profiles(self.cfg, ['alpha'], self.archive)['sha256']

    def test_seven_devices_offline_cli_roundtrip(self):
        config, records, names = [], [], []
        for i in range(1, 8):
            name, addr = 'node' + str(i), f'192.0.2.{i}'
            names.append(name)
            config.append(block(name + '-ts', name + '.example.ts.net', addr, identity='lab' + str(i)))
            if i < 7:
                config.append(block(name + ' ' + name + '-lan', addr, identity='lab' + str(i)))
            records.append(addr + ' ' + public_key(i))
        self.conf.write_text(''.join(config))
        (self.src / 'known_hosts').write_text('\n'.join(records) + '\n')
        saved = self.command('export', *names, '--output', self.archive)
        self.assertEqual((saved['devices'], saved['routes']), (7, 13))
        self.assertTrue(self.command('validate', self.archive)['can_import'])
        before = snapshot(self.lab)
        preview = self.command('import', self.archive, root=self.dst)
        self.assertFalse(preview['applied'])
        self.assertFalse(self.dst.exists())
        self.assertEqual(before, snapshot(self.lab))
        applied = self.command('import', self.archive, '--apply', '--sha256', saved['sha256'], root=self.dst)
        self.assertTrue(applied['applied'])
        self.assertEqual(len(applied['missing_local_identities']), 7)
        self.assertIsNone(applied['login_verified'])
        planned = self.command('plan', *names, root=self.dst)
        self.assertEqual([row['selected'] for row in planned['results']], [n + '-ts' for n in names])
        before = snapshot(self.dst)
        repeat = self.command('import', self.archive, '--apply', '--sha256', saved['sha256'], root=self.dst)
        self.assertFalse(repeat['applied'])
        self.assertEqual(len(repeat['unchanged']), saved['aliases'])
        self.assertEqual(before, snapshot(self.dst))

    def test_transfer_and_explicit_selection(self):
        self.assertEqual([r.via for r in cli.candidates(self.cfg, 'alpha', 'transfer', 'auto')], ['lan', 'ts'])
        self.assertEqual([r.via for r in cli.candidates(self.cfg, 'beta', 'transfer', 'auto')], ['ts'])
        self.assertEqual([r.via for r in cli.candidates(self.cfg, 'alpha-ts', 'transfer', 'auto')], ['ts'])
        self.assertEqual([r.via for r in cli.candidates(self.cfg, 'alpha', 'shell', 'lan')], ['lan'])
        self.assertRaises(Problem, cli.candidates, self.cfg, 'alpha-ts', 'shell', 'lan')
        self.assertRaises(Problem, cli.candidates, self.cfg, 'beta', 'shell', 'lan')
        self.assertEqual(kind('fd7a:115c:a1e0::1'), 'ts')

    def test_doctor_distinguishes_absent_empty_and_unregistered(self):
        for text, reason in [(None, 'no_config'), ('# no hosts\n', 'empty_config'),
                             (self.other, 'alias_not_registered')]:
            if text is not None:
                self.dst.mkdir(exist_ok=True)
                (self.dst / 'config').write_text(text)
            before = snapshot(self.lab)
            result = self.command('doctor', 'alpha', root=self.dst, expected=1)
            self.assertFalse(result['network_checked'])
            row = result['results'][0]
            self.assertEqual((row['error'], row['routes']), (reason, []))
            self.assertTrue(row['next_step'])
            self.assertEqual(snapshot(self.lab), before)
            with patch('subprocess.run') as run:
                self.assertFalse(cli.inspect(Config(self.dst), ['alpha'], 'shell', 'auto', True, 5)['ok'])
                run.assert_not_called()

    def test_doctor_needs_identity_plan_does_not(self):
        self.assertTrue(self.command('plan', 'beta')['ok'])
        rows = self.command('doctor', 'beta', 'alpha', expected=1)['results']
        self.assertEqual(rows[0]['error'], 'missing_identity')
        self.assertTrue(rows[1]['ok'])
        self.assertIsNone(rows[1]['login_verified'])
        with patch('shutil.which', return_value=None):
            self.assertEqual(cli.doctor(self.cfg, [], 'shell', 'auto')['error'], 'missing_openssh_tools')

    def test_tailnet_exact_names_never_register_or_authorize_devices(self):
        peers = {'x': {'HostName': 'Workshop-42', 'DNSName': 'workshop-42.example.ts.net.', 'Online': True},
                 'y': {'HostName': 'unrequested', 'Online': False}}
        data = json.dumps({'BackendState': 'Running', 'Peer': peers}).encode()
        cfg = Config(self.dst)
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, data)) as run:
            report = cli.doctor(cfg, ['WORKSHOP-42', '42'], 'shell', 'auto', True)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ['tailscale', 'status', '--json'])
        self.assertFalse(report['ok'])
        self.assertEqual(report['error'], 'no_config')
        self.assertEqual(report['results'][0]['tailscale'], dict(match='exact_name', online=True))
        self.assertEqual(report['results'][1]['tailscale'], dict(match='not_listed', online=None))
        self.assertIsNone(report['results'][0]['login_verified'])
        self.assertNotIn('unrequested', json.dumps(report))
        self.assertFalse(self.dst.exists())

    def test_tailnet_matches_registered_endpoint_and_rejects_ambiguity(self):
        peers = [{'DNSName': 'Alpha.example.ts.net.', 'Online': False}, {'HostName': 'alpha', 'Online': True}]
        self.assertEqual(cli.peer_status(self.cfg, 'alpha', peers), dict(match='registered_endpoint', online=False))
        self.assertEqual(cli.peer_status(Config(self.dst), 'alpha', peers), dict(match='ambiguous', online=None))
        with patch('subprocess.run', side_effect=FileNotFoundError()):
            self.assertEqual(cli.tailnet_status(), ('missing_cli', []))
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, b'bad json')):
            self.assertEqual(cli.tailnet_status(), ('status_unavailable', []))
        with patch.object(cli, 'tailnet_status') as run:
            self.assertTrue(cli.doctor(self.cfg, ['alpha'], 'shell', 'auto')['ok'])
            run.assert_not_called()

    def test_roundtrip_verifies_payload_and_cleanup_in_one_batch(self):
        def exchange(cmd, cwd, input, **kwargs):
            self.assertEqual((cmd[0], cmd[-1]), ('sftp', 'alpha-lan'))
            self.assertIn('-oStrictHostKeyChecking=yes', cmd)
            self.assertIn('-oForwardAgent=no', cmd)
            self.assertIn('-oClearAllForwardings=yes', cmd)
            lines = input.decode().splitlines()
            directory = lines[0].split()[1]
            self.assertRegex(directory, r'^ssh-check-[0-9a-f]{32}$')
            self.assertEqual(lines, [f'mkdir {directory}', f'-put send.bin {directory}/payload.bin',
                                     f'-get {directory}/payload.bin received.bin',
                                     f'-rm {directory}/payload.bin', f'rmdir {directory}'])
            data = (Path(cwd) / 'send.bin').read_bytes()
            (Path(cwd) / 'received.bin').write_bytes(data if same else data[::-1])
            return subprocess.CompletedProcess(cmd, code)
        for same, code in [(True, 0), (False, 0), (True, 1)]:
            with patch('subprocess.run', side_effect=exchange) as run:
                outcome = cli.roundtrip(self.cfg.index['alpha'], 3)
            self.assertEqual(outcome['sha256_match'], same)
            self.assertEqual(outcome['roundtrip_bytes'], 65536 if same else 0)
            self.assertEqual(outcome['cleanup_verified'], True if code == 0 else None)
            self.assertEqual('error' not in outcome, same and code == 0)
            self.assertEqual('check_directory' in outcome, code != 0)
            self.assertFalse(Path(run.call_args.kwargs['cwd']).exists())
            run.assert_called_once()

    def test_sftp_timeout_never_replays_or_changes_route(self):
        self.cfg.check_group(self.cfg.routes[:2])
        login = Mock(return_value='verified')
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired(['sftp'], 12)) as run:
            row = cli.inspect(self.cfg, ['alpha'], 'transfer', 'auto', True, 4, login,
                              transfer=True)['results'][0]
        self.assertTrue(row['login_verified'])
        self.assertFalse(row['ok'])
        self.assertIsNone(row['cleanup_verified'])
        self.assertIsNone(row['write_verified'])
        self.assertEqual(row['error'], 'roundtrip_timeout_unconfirmed')
        self.assertEqual(row['routes'][1]['status'], 'not_attempted')
        login.assert_called_once()
        run.assert_called_once()

    def test_verify_never_writes_by_default_or_after_failed_login(self):
        with patch.object(cli, 'roundtrip') as upload:
            for transfer, status in [(False, 'verified'), (True, 'authentication_failed')]:
                cli.inspect(self.cfg, ['alpha'], 'shell', 'auto', True, 3,
                            Mock(return_value=status), transfer=transfer)
            upload.assert_not_called()

    def test_batch_aliases_never_repeat_an_unconfirmed_write(self):
        (self.src / 'second').touch()
        for error in ('roundtrip_timeout_unconfirmed', 'roundtrip_incomplete'):
            login = Mock(return_value='verified')
            with patch.object(cli, 'roundtrip', side_effect=[{'error': error}, {'roundtrip_bytes': 65536}]) as run:
                rows = cli.inspect(self.cfg, ['alpha', 'alpha-lan', 'alpha-ts', 'beta'], 'transfer', 'auto',
                                   True, 3, login, transfer=True)['results']
            self.assertEqual(run.call_count, 2)
            self.assertEqual(login.call_count, 2)
            self.assertEqual(rows[0]['error'], error)
            for row in rows[1:3]:
                self.assertEqual(row['error'], 'previous_roundtrip_incomplete')
                self.assertEqual(row['previous_device'], 'alpha')
                self.assertIsNone(row['login_verified'])
            self.assertTrue(rows[3]['ok'])

    def test_duplicate_success_is_reused_only_for_the_verified_path(self):
        login = Mock(return_value='verified')
        with patch.object(cli, 'roundtrip', return_value={'roundtrip_bytes': 65536}) as run:
            rows = cli.inspect(self.cfg, ['alpha', 'alpha-lan', 'alpha-ts'], 'transfer', 'auto',
                               True, 3, login, transfer=True)['results']
        self.assertEqual(run.call_count, 2)
        self.assertEqual(login.call_count, 2)
        self.assertEqual(rows[1]['reused_result_from'], 'alpha')
        self.assertEqual(rows[2]['selected'], 'alpha-ts')

    def test_batch_survives_local_failure_for_one_device(self):
        (self.src / 'second').touch()
        run = Mock(side_effect=[OSError('local failure'), 'verified'])
        data = cli.inspect(self.cfg, ['alpha', 'beta'], 'shell', 'auto', True, 4, run)
        self.assertFalse(data['ok'])
        self.assertFalse(data['results'][0]['ok'])
        self.assertTrue(data['results'][1]['login_verified'])
        self.assertNotIn('local failure', json.dumps(data))

    def test_explicit_route_ignores_ambiguity_on_unselected_route(self):
        self.conf.write_text(self.lan + self.ts + block('spare', '192.0.2.11', '192.0.2.10'))
        cfg = Config(self.src)
        self.assertRaisesRegex(Problem, 'ambiguous_route', cfg.select, 'alpha')
        self.assertEqual(cfg.select('alpha', 'ts')[0].name, 'alpha-ts')
        self.assertEqual(bundle.export_profiles(cfg, ['alpha'], None, 'ts')['routes'], 1)

    def test_subset_preview_reports_lost_name_without_relabeling(self):
        self.conf.write_text(self.lan.replace('alpha alpha-lan', 'office') + self.ts)
        preview = self.command('export', 'office', '--via', 'ts')
        self.assertEqual(preview['selectors'], [dict(requested='office', name_preserved=False,
                                                     usable_alias='alpha-ts')])
        self.assertTrue(self.command('export', 'office')['selectors'][0]['name_preserved'])

    def test_spoken_name_cannot_silently_change_on_import(self):
        self.dst.mkdir()
        for old, new in [('studio-win', 'studio-windows'), ('studio-windows', 'studio-win')]:
            (self.dst / 'config').write_text(block(old, 'old.example.ts.net'))
            (self.dst / 'known_hosts').write_text('old.example.ts.net ' + public_key(3) + '\n')
            self.conf.write_text(self.other.replace('beta beta-ts', new))
            archive = self.lab / (new + '.zip')
            sha = bundle.export_profiles(Config(self.src), [new], archive)['sha256']
            before = snapshot(self.dst)
            for apply in (False, True):
                report = bundle.import_profiles(self.dst, archive, [], apply, sha)
                self.assertFalse(report['ok'])
                self.assertIn('studio windows', report['conflicts'])
                self.assertFalse(report['applied'])
                self.assertEqual(snapshot(self.dst), before)

    def test_preserve_case_and_normalize_dns_pin_and_ipv6(self):
        host6 = 'fd7a:115c:a1e0:0000:0000:0000:0000:0001'
        self.conf.write_text(block('Studio Studio-TS', 'Studio.Example.TS.NET', 'Studio-Host') +
                             block('Office Office-TS', host6))
        (self.src / 'known_hosts').write_text('studio-host ' + public_key() + '\n' +
                                             'fd7a:115c:a1e0::1 ' + public_key(2) + '\n')
        cfg = Config(self.src)
        self.assertEqual(cfg.select('STUDIO')[0].name, 'Studio-TS')
        saved = bundle.export_profiles(cfg, ['studio', 'office'], self.archive)
        outcome = bundle.import_profiles(self.dst, self.archive, [], True, saved['sha256'])
        self.assertTrue(outcome['applied'])
        self.assertIn('Host Studio Studio-TS\n', (self.dst / 'config').read_text())
        self.assertEqual(Config(self.dst).select('Studio')[0].name, 'Studio-TS')
        again = bundle.import_profiles(self.dst, self.archive, [], True, saved['sha256'])
        self.assertTrue(again['ok'])
        self.assertFalse(again['applied'])

    def test_conflicting_alias_case_is_never_merged(self):
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'config').write_text(self.lan.replace('alpha alpha-lan', 'Alpha'))
        self.assertIn('alpha', bundle.import_profiles(self.dst, self.archive, [], True, sha)['conflicts'])
        obj = bundle.profile(self.cfg.index['alpha'], self.cfg.keys(self.cfg.index['alpha']))
        obj['aliases'] = ['Home', 'home']
        self.assertRaisesRegex(Problem, 'duplicate_alias', bundle.check_profiles, [obj])

    def test_global_defaults_are_first_value_wins_and_identity_is_additive(self):
        self.conf.write_text('User first\nHost *\n  Port 2222\n' + self.lan +
                             'Host *\n  Port 2323\n  User last\n')
        route = Config(self.src).index['alpha']
        self.assertEqual((route.user, route.port), ('first', 2222))
        self.conf.write_text(self.lan + 'Host *\n  IdentityFile ~/.ssh/second\n')
        self.assertRaisesRegex(Problem, 'multiple_values', Config(self.src).select, 'alpha')

    def test_unrelated_duplicate_does_not_break_valid_alias(self):
        self.conf.write_text(self.other + self.other + self.lan + self.ts)
        cfg = Config(self.src)
        self.assertEqual(len(cfg.select('alpha')[1]), 2)
        self.assertRaisesRegex(Problem, 'overlapping_host_blocks', cfg.select, 'beta')

    def test_import_refuses_defaults_that_would_override_append(self):
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'config').write_text('Host *\n  User other\n')
        before = snapshot(self.dst)
        for apply in (False, True):
            self.assertRaisesRegex(Problem, 'destination_defaults_need_review', bundle.import_profiles,
                                   self.dst, self.archive, [], apply, sha)
            self.assertEqual(snapshot(self.dst), before)
        (self.dst / 'config').write_text('Host *\n  StrictHostKeyChecking yes\n  IdentitiesOnly yes\n')
        self.assertTrue(bundle.import_profiles(self.dst, self.archive, [], True, sha)['applied'])

    def test_external_include_remains_outside_migration_scope(self):
        other = self.lab / 'other.conf'
        other.write_text(self.other)
        self.conf.write_text(f'Include "{other.as_posix()}"\n' + self.lan)
        self.assertRaisesRegex(Problem, 'external_include_needs_review', Config, self.src)
        self.assertRaisesRegex(Problem, 'external_include_needs_review', Config, self.src, local_includes=True)

    def test_public_path_is_never_implicit_fallback(self):
        self.conf.write_text(block('lab', 'public.example.org') + block('lab-ts', 'lab.example.ts.net', 'public.example.org'))
        self.assertEqual([r.via for r in cli.candidates(Config(self.src), 'lab', 'shell', 'auto')], ['ts'])

    def test_only_network_failure_can_fall_back(self):
        for status in ['host_key_changed', 'authentication_failed', 'timeout_unconfirmed',
                       'host_key_unverified', 'remote_result_unconfirmed', 'unconfirmed', 'verified', 'unreachable']:
            run = Mock(side_effect=[status, 'verified'])
            report = cli.inspect(self.cfg, ['alpha'], 'shell', 'auto', True, 4, run)
            self.assertEqual(report['ok'], status in ('verified', 'unreachable'))
            self.assertEqual(run.call_count, 2 if status == 'unreachable' else 1)
        self.assertEqual(cli.failure('ssh: connect to host a port 22: Connection refused'), 'unreachable')
        self.assertEqual(cli.failure('Connection timed out during banner exchange'), 'unconfirmed')
        self.assertEqual(cli.failure('Permission denied (publickey).'), 'authentication_failed')
        self.assertEqual(cli.failure('Host key verification failed.'), 'host_key_unverified')

    def test_missing_identity_never_claims_login(self):
        run = Mock()
        report = cli.inspect(self.cfg, ['beta'], 'shell', 'auto', True, 4, run)
        self.assertEqual(report['results'][0]['error'], 'missing_identity')
        run.assert_not_called()
        self.assertFalse(self.command('verify', 'alpha', expected=1)['ok'])

    def test_transfer_can_recover_only_from_proven_pre_banner_lan_close(self):
        trace = ('debug1: Connection established.\r\ndebug1: Local version string SSH-2.0-OpenSSH\r\n'
                 'kex_exchange_identification: Connection closed by remote host\r\nConnection closed by host port 22')
        self.assertEqual(cli.failure(trace), 'closed_before_banner')
        self.assertEqual(cli.failure('Connection closed by host port 22'), 'unconfirmed')
        self.assertEqual(cli.failure('debug1: Remote protocol version 2.0\n' + trace), 'unconfirmed')
        self.assertEqual(cli.failure(trace + '\nHost key verification failed.'), 'host_key_unverified')
        self.assertEqual(cli.failure(trace + '\nPermission denied'), 'authentication_failed')
        self.assertEqual(cli.failure('debug1: Reading configuration\nssh: connect to host a port 22: Connection refused'),
                         'unreachable')
        for task, via, count in [('transfer', 'auto', 2), ('transfer', 'lan', 1), ('shell', 'auto', 1)]:
            run = Mock(side_effect=['closed_before_banner', 'verified'])
            report = cli.inspect(self.cfg, ['alpha'], task, via, True, 4, run)
            self.assertEqual(run.call_count, count)
            self.assertEqual(report['ok'], count == 2)
            self.assertEqual(report['results'][0]['selected'], 'alpha-ts' if count == 2 else None)

    def test_names_cannot_join_different_devices(self):
        self.conf.write_text(self.lan + block('alpha-ts', 'other.example.ts.net'))
        self.assertRaisesRegex(Problem, 'ambiguous_device', Config(self.src).resolve, 'alpha')
        self.assertRaises(Problem, self.cfg.resolve, '13')
        self.assertRaises(Problem, self.cfg.resolve, '-oExample')

    def test_no_identity_or_business_data_in_bundle(self):
        before = snapshot(self.lab)
        self.assertFalse(self.command('export', 'alpha')['written'])
        self.assertEqual(before, snapshot(self.lab))
        self.export()
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), {bundle.DATA, bundle.MANIFEST})
            data = z.read(bundle.DATA)
        for excluded in (b'omitted-comment', b'opaque fixture', b'beta', str(self.src).encode(), b'other_hosts'):
            self.assertNotIn(excluded, data)
        self.assertIn(public_key().split()[1].encode(), data)
        self.assertRaises(FileExistsError, self.export)

    def test_existing_config_preserved_and_local_binding(self):
        sha = self.export()
        self.dst.mkdir()
        old = self.other.rstrip().encode()
        (self.dst / 'config').write_bytes(old)
        (self.dst / 'local-key').touch()
        result = bundle.import_profiles(self.dst, self.archive, ['lab_key=local-key'], True, sha)
        self.assertEqual((self.dst / result['backup']).read_bytes(), old)
        self.assertTrue((self.dst / 'config').read_bytes().startswith(old))
        self.assertEqual(Config(self.dst).index['alpha'].identity, self.dst / 'local-key')
        self.assertEqual(result['missing_local_identities'], [])
        self.assertEqual(Config(self.dst).index['beta'].port, 2222)

    def test_export_single_path_respects_scope(self):
        out = self.command('export', 'alpha-ts', '--output', self.archive)
        self.assertEqual(out['scope'], [dict(via='ts', aliases=['alpha-ts'], address_aliases=0)])
        _, profiles, _ = bundle.read_bundle(self.archive)
        self.assertEqual([r.host for r, keys in profiles], ['alpha.example.ts.net'])
        self.assertEqual(self.command('export', 'alpha-lan')['routes'], 1)
        self.assertEqual(self.command('export', 'alpha', 'alpha-ts')['routes'], 2)

    def test_tailscale_first_then_add_lan_without_replacing_aliases(self):
        before = snapshot(self.lab)
        preview = self.command('export', 'alpha', 'beta', '--via', 'ts')
        self.assertEqual([r['via'] for r in preview['scope']], ['ts', 'ts'])
        self.assertEqual(self.command('export', 'alpha-lan', '--via', 'ts', expected=1)['error'],
                         'conflicting_route_request')
        self.assertEqual(self.command('export', 'alpha', 'beta', '--via', 'lan', '--output',
                                      self.archive, expected=1)['error'], 'route_not_registered')
        self.assertEqual(before, snapshot(self.lab))
        saved = self.command('export', 'alpha', 'beta', '--via', 'ts', '--output', self.archive)
        self.assertEqual(preview['scope'], saved['scope'])
        self.command('import', self.archive, '--apply', '--sha256', saved['sha256'], root=self.dst)
        self.assertEqual(self.command('plan', 'alpha', '--task', 'transfer', root=self.dst)['results'][0]['selected'], 'alpha-ts')
        lan = self.lab / 'add-lan.zip'
        saved = self.command('export', 'alpha', '--via', 'lan', '--output', lan)
        self.command('import', lan, '--apply', '--sha256', saved['sha256'], root=self.dst)
        self.assertEqual(self.command('plan', 'alpha', '--task', 'transfer', root=self.dst)['results'][0]['selected'], 'alpha-lan')
        self.assertEqual(self.command('plan', 'alpha', root=self.dst)['results'][0]['selected'], 'alpha-ts')

    def test_windows_display_name_requires_an_unambiguous_registered_alias(self):
        self.conf.write_text(self.other.replace('beta beta-ts', 'beta-win'))
        result = self.command('plan', 'Beta Windows', 'Beta', 'beta-windows', 'beta-win')
        self.assertEqual([r['selected'] for r in result['results']], ['beta-win'] * 4)
        self.assertEqual(result['results'][0]['device'], 'Beta Windows')
        self.assertEqual(self.command('export', 'Beta Windows', '--via', 'ts')['routes'], 1)
        self.conf.write_text(self.conf.read_text() + block('beta-windows', 'other.example.ts.net'))
        self.assertEqual(self.command('plan', 'Beta Windows', expected=1)['results'][0]['error'], 'ambiguous_device')

    def test_preview_rejects_partial_trust_sets_as_write_would(self):
        other = 'ssh-rsa'
        # Substitute two sets to isolate the export consistency check from OpenSSH.
        common = tuple(public_key().split())
        header = len(other).to_bytes(4, 'big') + other.encode()
        extra = (other, base64.b64encode(header + bytes(40)).decode())
        with patch.object(self.cfg, 'keys', side_effect=lambda r: (common, extra) if r.via == 'lan' else (common,)):
            for output in (None, self.archive):
                self.assertRaisesRegex(Problem, 'inconsistent_route_trust', bundle.export_profiles,
                                       self.cfg, ['alpha'], output)
        self.assertFalse(self.archive.exists())

    def test_partial_alias_overlap_keeps_both_selectors(self):
        self.conf.write_text(self.ts.replace('Host alpha-ts', 'Host alpha-ts alpha-main') + self.lan)
        self.cfg = Config(self.src)
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'config').write_text(self.ts)
        (self.dst / 'other_hosts').write_bytes((self.src / 'other_hosts').read_bytes())
        outcome = bundle.import_profiles(self.dst, self.archive, [], True, sha)
        self.assertTrue(outcome['applied'])
        dest = Config(self.dst)
        for name in ('alpha-main', 'alpha', 'alpha-ts', 'alpha-lan'):
            self.assertTrue(cli.inspect(dest, [name], 'shell', 'auto', False, 3)['ok'])
        self.assertEqual(bundle.export_profiles(dest, ['alpha'], None)['aliases'], 4)
        self.assertFalse(bundle.import_profiles(self.dst, self.archive, [], True, sha)['applied'])

    def test_nonoverlapping_existing_alias_must_still_resolve(self):
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'config').write_text(block('independent', 'different.example.ts.net', '192.0.2.10'))
        (self.dst / 'known_hosts').write_bytes((self.src / 'other_hosts').read_bytes())
        before = snapshot(self.dst)
        outcome = bundle.import_profiles(self.dst, self.archive, [], True, sha)
        self.assertFalse(outcome['ok'])
        self.assertTrue(outcome['conflicts'])
        self.assertEqual(before, snapshot(self.dst))
        self.assertTrue(Config(self.dst).resolve('independent'))

    def test_unrelated_route_names_with_pinned_identity(self):
        self.conf.write_text(self.lan.replace('alpha alpha-lan', 'archive nas-storage') + self.ts)
        cfg = Config(self.src)
        self.assertEqual(cli.candidates(cfg, 'alpha', 'transfer', 'auto')[0].name, 'archive')
        self.assertEqual(cli.candidates(cfg, 'archive', 'shell', 'auto')[0].name, 'alpha-ts')
        self.assertEqual(bundle.export_profiles(cfg, ['alpha'], None)['routes'], 2)

    def test_conflict_or_digest_mismatch_cannot_partially_apply(self):
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'config').write_text(block('alpha', 'different.example.org'))
        before = snapshot(self.dst)
        self.assertRaises(Problem, bundle.import_profiles, self.dst, self.archive, [], True, None)
        self.assertRaises(Problem, bundle.import_profiles, self.dst, self.archive, [], True, 'wrong')
        outcome = bundle.import_profiles(self.dst, self.archive, [], True, sha)
        self.assertEqual(outcome['conflicts'], ['alpha'])
        self.assertFalse(outcome['applied'])
        self.assertEqual(before, snapshot(self.dst))

    def test_conflicting_existing_trust(self):
        sha = self.export()
        self.dst.mkdir()
        (self.dst / 'known_hosts').write_text('192.0.2.10 ' + public_key(2) + '\n')
        self.assertRaisesRegex(Problem, 'trust_conflict', bundle.import_profiles, self.dst, self.archive, [], True, sha)
        self.assertFalse((self.dst / 'config').exists())

    def test_simple_include_and_unrelated_unsupported_block(self):
        self.conf.write_text('Include hosts.conf\n' + self.other + '  ProxyJump elsewhere\n')
        (self.src / 'hosts.conf').write_text(self.lan + self.ts)
        cfg = Config(self.src)
        self.assertEqual(len(cfg.resolve('alpha')[1]), 2)
        self.assertRaisesRegex(Problem, 'unsupported_directive', cfg.resolve, 'beta')
        self.conf.write_text(self.other + '  Include hosts.conf\n')
        self.assertRaisesRegex(Problem, 'conditional_include', Config, self.src)

    def test_invalid_manifests_and_members_refused_in_memory(self):
        def archive(data, extra=None, sha=None):
            result = io.BytesIO()
            with zipfile.ZipFile(result, 'w') as z:
                z.writestr(bundle.MANIFEST, bundle.encode(dict(format=bundle.FORMAT, routes=1,
                           profiles_sha256=sha or bundle.digest(data))))
                z.writestr(bundle.DATA, data)
                if extra:
                    z.writestr(extra, b'unexpected')
            return result.getvalue()
        route = self.cfg.index['alpha']
        obj = bundle.profile(route, self.cfg.keys(route))
        good = bundle.encode([obj])
        self.assertEqual(bundle.load_bytes(archive(good))[0], bundle.FORMAT)
        for name in ('../bad', bundle.PREFIX + 'extra', bundle.PREFIX + 'nested/../file'):
            self.assertRaises(Problem, bundle.load_bytes, archive(good, name))
        self.assertRaises(Problem, bundle.load_bytes, archive(good, sha='wrong'))
        for bad in (dict(obj, port=True), dict(obj, aliases=['bad\nname']), dict(obj, pin='../x'),
                    dict(obj, identity='../../outside'), dict(obj, host='bad\nvalue'), dict(obj, other='x')):
            self.assertRaises(Problem, bundle.load_bytes, archive(bundle.encode([bad])))

    def test_legacy_layout_is_identified_but_never_applied(self):
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr(bundle.MANIFEST, bundle.encode(dict(format=bundle.LEGACY)))
            z.writestr(bundle.PREFIX + 'client/config', self.lan)
        with patch('subprocess.run') as run:
            self.assertFalse(bundle.validate_bundle(self.archive)['can_import'])
            self.assertRaisesRegex(Problem, 'legacy_bundle', bundle.import_profiles, self.dst, self.archive, [], False, None)
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
