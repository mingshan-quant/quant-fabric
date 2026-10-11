import ast
import builtins
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PosixPath
import subprocess
import tempfile
import unittest
from unittest.mock import patch


BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE.parent / 'source'
CANDIDATE = BASE / 'candidate/reporting_snapshot.py'
ROOT = '/opt/quant-fabric'
CRON = '/etc/cron.d/quant-fabric-research-observer'
DIRECT = ROOT + '/10_scripts/observer_candidate_bridge.py'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, sort_keys=True) + '\n').encode()
spec = importlib.util.spec_from_file_location('isolated_reporting_snapshot', CANDIDATE)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

LEGACY = b'''def main():
    from research_development_supply import observer_candidate as supply
    return_value = supply()
    return return_value
if __name__ == '__main__':
    main()
'''


class StandingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='standing-', dir=BASE / 'tests')
        self.disk = Path(self.temp.name)
        disk = self.disk

        class VirtualPath(PosixPath):
            def __fspath__(self):
                value = str(self)
                if not value.startswith('/'):
                    raise AssertionError('relative virtual path')
                return str(disk) + value

            def resolve(self, strict=False):
                physical = Path(self.__fspath__()).resolve(strict=strict)
                return VirtualPath('/' + str(physical.relative_to(disk)))

        self.Path = VirtualPath
        self.files = {}
        for filename in ('active-binding.json', 'owner-entry-bindings.json'):
            for ref in json.loads((SOURCE / filename).read_bytes()):
                name = Path(ref['path']).name
                if name == 'reporting_snapshot.py':
                    name = 'active-reporting_snapshot.py'
                raw = (SOURCE / name).read_bytes()
                self.assertEqual((len(raw), sha(raw)), (ref['bytes'], ref['sha256']))
                self.files[ref['path']] = raw
        self.cron = json.loads((SOURCE / 'fresh-read.json').read_bytes())['cron_and_inputs']['files'][0]['text']
        self.tokens = self.cron.split()
        self.bootstrap = self.tokens[14]
        self.profile = self.arg('--profile')
        self.owners = self.arg('--owner-scope')
        self.entry = self.arg('--entry')
        self.files[CRON] = self.cron.encode()
        for path, raw in self.files.items():
            self.put(path, raw)
        self.reads = []
        self.run = unittest.mock.Mock(return_value=subprocess.CompletedProcess([], 0, 'active\n', ''))

    def tearDown(self):
        self.temp.cleanup()

    def arg(self, key):
        return self.tokens[self.tokens.index(key) + 1]

    def put(self, virtual, raw):
        target = self.disk / virtual.lstrip('/')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def setarg(self, key, value):
        self.tokens[self.tokens.index(key) + 1] = value
        self.put(CRON, (' '.join(self.tokens) + '\n').encode())

    def json_change(self, path, flag, change):
        value = json.loads((self.disk / path.lstrip('/')).read_bytes())
        change(value)
        raw = encode(value)
        self.put(path, raw)
        self.setarg(flag, sha(raw))

    def check(self, expected='UNKNOWN'):
        real_open = os.open
        real_import = builtins.__import__

        def readonly(path, flags, *args, **kwargs):
            physical = Path(os.fspath(path))
            self.assertTrue(physical.is_relative_to(self.disk))
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            self.reads.append(str(physical.relative_to(self.disk)))
            return real_open(path, flags, *args, **kwargs)

        def imports(name, *args, **kwargs):
            self.assertFalse(name.startswith(('research_', 'observer_', 'safe_task_', 'worker_')))
            return real_import(name, *args, **kwargs)

        with patch.object(report, 'Path', self.Path), patch.object(report.subprocess, 'run', self.run), \
                patch.object(report.os, 'open', readonly), patch.object(builtins, '__import__', imports):
            result = report._standing_supply_recheck(self.Path(ROOT))
        self.assertEqual(result['status'], expected, result)
        self.assertIs(result['execution_receipt'], False)
        self.assertNotIn('freshness', result)
        if self.run.called:
            self.run.assert_called_once_with(['systemctl', 'is-active', 'crond'],
                                            capture_output=True, text=True, timeout=1)
        if expected == 'UNKNOWN':
            self.assertIsNone(result['hook_sha256'])
        return result

    def legacy(self, raw=LEGACY):
        row = self.tokens[:14] + [DIRECT] + self.tokens[-3:]
        self.put(CRON, (' '.join(row) + '\n').encode())
        self.put(DIRECT, raw)

    def test_fresh_new_exact_bytes_success(self):
        result = self.check('CONFIGURED_DAEMON_ACTIVE')
        self.assertEqual(result['hook_sha256'], sha(self.files[self.entry]))
        self.assertEqual(result['entry_mode'], 'HASH_BOUND_BOOTSTRAP')
        self.assertEqual(result['supply_hook'], 'research_deterministic_grant.observe')
        self.assertEqual(set(self.reads), {p.lstrip('/') for p in
                         (CRON, self.bootstrap, self.profile, self.owners, self.entry)})

    def test_legacy_direct_success(self):
        self.legacy()
        self.assertEqual(self.check('CONFIGURED_DAEMON_ACTIVE')['entry_mode'], 'DIRECT')

    def test_legacy_direct_without_bytecode_flag(self):
        self.legacy()
        path = self.disk / CRON.lstrip('/')
        self.put(CRON, path.read_bytes().replace(b' -B ', b' '))
        self.check('CONFIGURED_DAEMON_ACTIVE')

    def test_legacy_cli_wrapped_main(self):
        self.legacy(LEGACY.replace(b'    main()', b'    print(json.dumps(main()))'))
        self.check('CONFIGURED_DAEMON_ACTIVE')

    def test_bootstrap_requires_bytecode_flag(self):
        self.put(CRON, self.cron.replace(' -B ', ' ').encode())
        self.check()

    def test_duplicate_cron(self):
        self.put(CRON, (self.cron * 2).encode())
        self.check()
        self.assertEqual(self.reads, [CRON.lstrip('/')])

    def test_other_cron_command(self):
        self.put(CRON, (self.cron + '* * * * * root true\n').encode())
        self.check()

    def test_extra_shell_commands(self):
        for tail in ('; true', '&& true', '| true', '&', '%id', '$(id)', '`id`'):
            with self.subTest(tail=tail):
                self.put(CRON, (self.cron.rstrip() + ' ' + tail + '\n').encode())
                self.check()

    def test_env_or_schedule_change(self):
        for text in ('PATH=/tmp\n' + self.cron, self.cron.replace('4-59/10', '*/10'),
                     self.cron.replace(' root ', ' nobody ')):
            with self.subTest(text=text[:40]):
                self.put(CRON, text.encode())
                self.check()

    def test_extra_bootstrap_argument(self):
        self.put(CRON, self.cron.replace(' >> ', ' -- --dry-run >> ').encode())
        self.check()

    def test_duplicate_flag(self):
        self.put(CRON, self.cron.replace(' >> ', ' --root /opt/quant-fabric >> ').encode())
        self.check()

    def test_shell_interpolation_in_path(self):
        self.setarg('--entry', self.entry.replace('observer_candidate_bridge.py', '$(id).py'))
        self.check()

    def test_bad_cli_pins(self):
        for key in ('--profile-sha256', '--owner-scope-sha256', '--entry-sha256'):
            with self.subTest(key=key):
                old = self.arg(key)
                self.setarg(key, '0' * 64)
                self.check()
                self.setarg(key, old)

    def test_bootstrap_bytes_changed(self):
        self.put(self.bootstrap, self.files[self.bootstrap] + b'\n# changed\n')
        self.check()

    def test_profile_bytes_changed(self):
        self.put(self.profile, self.files[self.profile] + b' ')
        self.check()

    def test_owner_bytes_changed(self):
        self.put(self.owners, self.files[self.owners] + b' ')
        self.check()

    def test_entry_bytes_changed(self):
        self.put(self.entry, self.files[self.entry] + b'\n# changed\n')
        self.check()

    def test_wrong_profile_mission_with_rehash(self):
        self.json_change(self.profile, '--profile-sha256', lambda v: v.update(mission='other'))
        self.check()

    def test_wrong_profile_source_directory_with_rehash(self):
        self.json_change(self.profile, '--profile-sha256', lambda v: v.update(source_directory='/tmp'))
        self.check()

    def test_profile_loader_pin_mismatch(self):
        self.json_change(self.profile, '--profile-sha256',
                         lambda v: v['profiles']['control'].update({'research_run_bootstrap.py': '0' * 64}))
        self.check()

    def test_profile_entry_pin_mismatch(self):
        self.json_change(self.profile, '--profile-sha256',
                         lambda v: v['profiles']['result'].update({'observer_candidate_bridge.py': '0' * 64}))
        self.check()

    def test_owner_entry_not_bound(self):
        self.json_change(self.owners, '--owner-scope-sha256', lambda v: v['entrypoints'].pop(self.entry))
        self.check()

    def test_owner_extra_outside_scope_not_read(self):
        self.json_change(self.owners, '--owner-scope-sha256',
                         lambda v: v['entrypoints'].update({'/etc/passwd': '0' * 64}))
        self.check()
        self.assertNotIn('etc/passwd', self.reads)

    def test_owner_import_escape(self):
        self.json_change(self.owners, '--owner-scope-sha256',
                         lambda v: v['import_modules']['main'].update(path='/tmp/main.py'))
        self.check()

    def test_paths_escape_before_read(self):
        for flag, value in (('--profile', '/etc/passwd'), ('--owner-scope', '/etc/passwd'),
                            ('--entry', self.entry.replace('/04_reports/', '/../04_reports/')),
                            ('--entry', self.entry.replace('/opt/quant-fabric/', '/opt/quant-fabric-evil/'))):
            with self.subTest(flag=flag, value=value):
                old = self.arg(flag)
                self.reads.clear()
                self.setarg(flag, value)
                self.check()
                self.assertEqual(self.reads, [CRON.lstrip('/')])
                self.setarg(flag, old)

    def test_symlink_entry(self):
        target = self.disk / self.entry.lstrip('/')
        other = target.with_name('other.py')
        other.write_bytes(target.read_bytes())
        target.unlink()
        target.symlink_to(other)
        self.check()

    def test_symlink_parent(self):
        target = self.disk / self.entry.lstrip('/')
        parent = target.parent
        other = parent.with_name('other-run')
        parent.rename(other)
        parent.symlink_to(other, target_is_directory=True)
        self.check()

    def test_non_regular_fifo(self):
        target = self.disk / self.entry.lstrip('/')
        target.unlink()
        os.mkfifo(target)
        self.check()

    def test_oversize_inputs(self):
        for path, limit in ((CRON, 8192), (self.bootstrap, 16384),
                            (self.profile, 131072), (self.owners, 131072), (self.entry, 524288)):
            with self.subTest(path=path):
                self.put(path, b'x' * (limit + 1))
                self.check()
                self.put(path, self.files[path])

    def test_daemon_inactive(self):
        self.run.return_value = subprocess.CompletedProcess([], 3, 'inactive\n', '')
        self.assertEqual(self.check()['reason'], 'CRON_DAEMON_NOT_ACTIVE')

    def test_daemon_timeout(self):
        self.run.side_effect = subprocess.TimeoutExpired('systemctl', 1)
        self.check()

    def test_duplicate_json_keys(self):
        raw = self.files[self.profile].replace(b'{', b'{"mission":"other",', 1)
        self.put(self.profile, raw)
        self.setarg('--profile-sha256', sha(raw))
        self.assertEqual(self.check()['reason'], 'STANDING_DUPLICATE_JSON_KEY')

    def test_malformed_json_shape(self):
        self.put(self.profile, b'[]')
        self.setarg('--profile-sha256', sha(b'[]'))
        self.check()

    def test_legacy_hook_failures(self):
        for raw in (b'# from research_development_supply import observer_candidate\n',
                    LEGACY.replace(b'return_value = supply()', b'supply = lambda: None\n    return_value = supply()'),
                    LEGACY.replace(b'return_value = supply()', b'if False:\n        return_value = supply()'),
                    LEGACY.replace(b'return_value = supply()', b'def unused():\n        return_value = supply()'),
                    LEGACY.replace(b'return_value = supply()', b'return\n    return_value = supply()'),
                    LEGACY.replace(b'    main()', b'    pass'),
                    LEGACY.replace(b'    main()', b'    main = lambda: None\n    main()')):
            with self.subTest(raw=raw):
                self.legacy(raw)
                self.check()

    def test_new_hook_ast_failures(self):
        raw = self.files[self.entry]
        for bad in (raw.replace(b'from pathlib import Path', b'from pathlib import Path as WrongPath'),
                    raw.replace(b'deterministic_supply(Path', b'not_supply(Path'),
                    raw.replace(b'if is_current(Path', b'if not_current(Path'),
                    raw.replace(b'if not hot_lane:\n        if not dry_run:', b'if False:\n        if not dry_run:'),
                    raw.replace(b'result = main()', b'result = {}'),
                    raw.replace(b'deterministic_supply(Path', b'deterministic_supply = lambda root: None\n                    deterministic_supply(Path')):
            with self.subTest(digest=sha(bad)):
                with self.assertRaises(ValueError):
                    report._standing_hook(bad, 'bootstrap')

    def test_dormant_lambda_is_not_execution(self):
        self.legacy(LEGACY.replace(b'return_value = supply()', b'return_value = lambda: supply()'))
        self.check()

    def test_dormant_main_lambda_is_not_entry(self):
        self.legacy(LEGACY.replace(b'    main()', b'    result = lambda: main()'))
        self.check()

    def test_unconditional_return_before_hook(self):
        self.legacy(LEGACY.replace(b'def main():', b'def main():\n    if True:\n        return'))
        self.check()

    def test_rehashed_new_entry_without_hook(self):
        bad = self.files[self.entry].replace(b'deterministic_supply(Path', b'not_supply(Path')
        old_entry = self.entry
        new_entry = old_entry.replace(self.arg('--entry-sha256'), sha(bad))
        new_owners = str(Path(new_entry).with_name('consumer_owner_scope.json'))
        owners = json.loads(self.files[self.owners])
        owners['entrypoints'].pop(old_entry)
        owners['entrypoints'][new_entry] = sha(bad)
        owners_raw = encode(owners)
        self.put(new_entry, bad)
        self.put(new_owners, owners_raw)
        self.setarg('--entry', new_entry)
        self.setarg('--entry-sha256', sha(bad))
        self.setarg('--owner-scope', new_owners)
        self.setarg('--owner-scope-sha256', sha(owners_raw))
        self.json_change(self.profile, '--profile-sha256',
                         lambda v: v['profiles']['result'].update({'observer_candidate_bridge.py': sha(bad)}))
        self.assertEqual(self.check()['reason'], 'SUPPLY_HOOK_NOT_DEPLOYED')

    def test_file_changes_during_read(self):
        fstat = os.fstat
        def changing(fd):
            value = fstat(fd)
            if self.reads and self.reads[-1] == CRON.lstrip('/'):
                target = self.disk / CRON.lstrip('/')
                target.write_bytes(target.read_bytes() + b' ')
            return value
        with patch.object(report.os, 'fstat', changing):
            self.check()

    def test_original_checker_reproduces_native_failure(self):
        tree = ast.parse((SOURCE / 'active-reporting_snapshot.py').read_bytes())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == '_standing_supply_recheck')
        namespace = {'Path': self.Path, 'UNKNOWN': 'UNKNOWN', 'ast': ast,
                     'hashlib': hashlib, 'subprocess': subprocess}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<exact-original-checker>', 'exec'), namespace)
        with patch.object(subprocess, 'run', self.run):
            result = namespace['_standing_supply_recheck'](self.Path(ROOT))
        native = json.loads((SOURCE / 'NATIVE_EXACT_CHECKER_REPRO.json').read_bytes())
        self.assertEqual(result, native['result'])
        self.run.assert_not_called()

    def test_standing_does_not_refresh_stale_supply(self):
        policy = {'schema_version': 'research_development_supply_v1', 'policy_id': 'test',
                  'research_only': True, 'no_real_funds': True, 'no_automatic_promotion': True,
                  'enabled': True}
        raw = encode(policy)
        relative = '11_packages/research_supply/test/policy.json'
        self.put(ROOT + '/' + relative, raw)
        self.put(ROOT + '/09_configs/research_programs_v1.json', encode({'development_supply': {
            'path': relative, 'sha256': sha(raw), 'enabled': True}}))
        self.put(ROOT + '/14_ledgers/research_development_supply_state.json', encode({
            'schema_version': 'research_development_supply_v1', 'status': 'IDEA_REQUEST_READY',
            'economic_acceptance': False, 'task_owner': 'observer_candidate_bridge',
            'generated_at': '2026-10-10T00:00:00+00:00', 'policy_id': 'test',
            'policy_sha256': report._program_digest(policy)}))
        with patch.object(report, 'Path', self.Path), patch.object(report.subprocess, 'run', self.run):
            view, source = report.read_research_supply(self.Path(ROOT), '2026-10-11T00:00:00+00:00')
        self.assertEqual(source['status'], 'READ')
        self.assertEqual(view['standing_recheck']['status'], 'CONFIGURED_DAEMON_ACTIVE')
        self.assertEqual(view['freshness'], 'STALE_OR_DISABLED')
        self.assertEqual(view['status'], 'UNKNOWN')
        self.assertFalse(view['consumer_execution_proven'])
        self.assertFalse(view['economic_acceptance'])

    def test_target_python311_syntax(self):
        ast.parse(CANDIDATE.read_bytes(), feature_version=(3, 11))

    def test_no_unrelated_code_changes(self):
        before = ast.parse((SOURCE / 'active-reporting_snapshot.py').read_bytes())
        after = ast.parse(CANDIDATE.read_bytes())
        def keep(tree):
            return [ast.dump(n) for n in tree.body
                    if not (isinstance(n, ast.FunctionDef) and n.name.startswith('_standing_'))
                    and not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                             t.id == '_STANDING_BOOTSTRAP_SHA256' for t in n.targets))
                    and not (isinstance(n, ast.Import) and n.names[0].name == 'stat')]
        self.assertEqual(keep(before), keep(after))


if __name__ == '__main__':
    unittest.main(verbosity=2)
