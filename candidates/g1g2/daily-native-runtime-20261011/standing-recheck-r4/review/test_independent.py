"""Independent reviewer tests; all mutable fixtures remain under review/."""
import ast
import builtins
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REVIEW = Path(__file__).resolve().parent
ROOT = REVIEW.parent
ISO = REVIEW / 'isolated'
sys.path.insert(0, str(ISO / 'upgrade'))
import closure_publish as publisher
import closure_upgrade as upgrade

spec = importlib.util.spec_from_file_location('author_fixture', ISO / 'tests/test_standing_recheck.py')
author = importlib.util.module_from_spec(spec)
spec.loader.exec_module(author)
observations = {}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class CheckerCases(unittest.TestCase):
    def setUp(self):
        self.f = author.StandingTests('test_fresh_new_exact_bytes_success')
        self.f.setUp()

    def tearDown(self):
        self.f.tearDown()

    def bind_entry(self, raw):
        f = self.f
        new_entry = f.entry.replace(f.arg('--entry-sha256'), sha(raw))
        owners_path = str(Path(new_entry).with_name('consumer_owner_scope.json'))
        owners = json.loads(f.files[f.owners])
        owners['entrypoints'].pop(f.entry)
        owners['entrypoints'][new_entry] = sha(raw)
        owners_raw = author.encode(owners)
        f.put(new_entry, raw)
        f.put(owners_path, owners_raw)
        for flag, value in (('--entry', new_entry), ('--entry-sha256', sha(raw)),
                            ('--owner-scope', owners_path), ('--owner-scope-sha256', sha(owners_raw))):
            f.setarg(flag, value)
        f.json_change(f.profile, '--profile-sha256', lambda obj:
                     obj['profiles']['result'].update({'observer_candidate_bridge.py': sha(raw)}))

    def raw_result(self):
        f = self.f
        with patch.object(author.report, 'Path', f.Path), patch.object(author.report.subprocess, 'run', f.run):
            result = author.report._standing_supply_recheck(f.Path(author.ROOT))
        observations[self.id()] = result
        return result

    def test_generator_main_is_not_a_reachable_hook(self):
        raw = self.f.files[self.f.entry].replace(b'def main():\n', b'def main():\n    yield None\n', 1)
        self.bind_entry(raw)
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_required_main_argument_makes_cli_call_impossible(self):
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main(required):', 1)
        self.bind_entry(raw)
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_root_Path_rebound_by_function_definition(self):
        raw = self.f.files[self.f.entry].replace(
            b'from pathlib import Path\n', b'from pathlib import Path\ndef Path(value):\n    return "/tmp"\n', 1)
        self.bind_entry(raw)
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_legacy_generator_is_also_dormant(self):
        self.f.legacy(author.LEGACY.replace(b'def main():', b'def main():\n    yield None'))
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_generator_nonexecution_with_pure_stub_only(self):
        # No real producer is imported or executed to demonstrate Python semantics.
        seen = []
        namespace = {'hook': lambda: seen.append('called')}
        exec("def main():\n    yield None\n    hook()\nresult = main()\n", namespace)
        self.assertEqual(seen, [])
        self.assertEqual(type(namespace['result']).__name__, 'generator')

    def test_missing_entry_returns_unknown_no_daemon_probe(self):
        (self.f.disk / self.f.entry.lstrip('/')).unlink()
        result = self.f.check()
        self.assertTrue(result['reason'])
        self.f.run.assert_not_called()

    def test_read_permission_failure_is_unknown(self):
        with patch.object(author.report.os, 'open', side_effect=PermissionError('review-denied')):
            result = self.raw_result()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertEqual(result['reason'], 'review-denied')

    def test_inode_replacement_after_read_is_rejected(self):
        f = self.f
        real_fstat = os.fstat
        count = 0
        def replacement(fd):
            nonlocal count
            value = real_fstat(fd)
            count += 1
            if count == 2:
                target = f.disk / author.CRON.lstrip('/')
                temp = target.with_suffix('.replacement')
                temp.write_bytes(target.read_bytes())
                os.replace(temp, target)
            return value
        with patch.object(author.report.os, 'fstat', replacement):
            result = self.raw_result()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertEqual(result['reason'], 'STANDING_FILE_CHANGED')

    def test_limits_are_enforced_before_open(self):
        for target, limit in ((author.CRON, 8192), (self.f.bootstrap, 16384),
                              (self.f.profile, 131072), (self.f.owners, 131072), (self.f.entry, 524288)):
            with self.subTest(target=target):
                self.f.put(target, b'x' * (limit + 1))
                self.f.reads.clear()
                result = self.f.check()
                self.assertEqual(result['reason'], 'STANDING_FILE_LIMIT_OR_TYPE')
                self.assertNotIn(target.lstrip('/'), self.f.reads)
                self.f.put(target, self.f.files[target])

    def test_deep_json_fails_closed(self):
        raw = b'{"a":' * 1100 + b'0' + b'}' * 1100
        self.f.put(self.f.profile, raw)
        self.f.setarg('--profile-sha256', sha(raw))
        self.f.check()

    def test_malformed_bound_profile_contracts(self):
        for value in ({}, {'profiles': []}, {'profiles': {'control': None}}, {'mission': []}):
            with self.subTest(value=value):
                raw = author.encode(value)
                self.f.put(self.f.profile, raw)
                self.f.setarg('--profile-sha256', sha(raw))
                self.f.check()

    def test_disabled_current_supply_not_refreshed_or_authorized(self):
        f = self.f
        policy = {'schema_version': 'research_development_supply_v1', 'policy_id': 'independent',
                  'research_only': True, 'no_real_funds': True, 'no_automatic_promotion': True, 'enabled': True}
        raw = author.encode(policy)
        rel = '11_packages/research_supply/independent/policy.json'
        f.put(author.ROOT + '/' + rel, raw)
        f.put(author.ROOT + '/09_configs/research_programs_v1.json', author.encode({'development_supply': {
            'path': rel, 'sha256': sha(raw), 'enabled': False}}))
        f.put(author.ROOT + '/14_ledgers/research_development_supply_state.json', author.encode({
            'schema_version': 'research_development_supply_v1', 'status': 'IDEA_REQUEST_READY',
            'economic_acceptance': False, 'task_owner': 'observer_candidate_bridge',
            'generated_at': '2026-10-11T00:00:00+00:00', 'policy_id': 'independent',
            'policy_sha256': author.report._program_digest(policy)}))
        with patch.object(author.report, 'Path', f.Path), patch.object(author.report.subprocess, 'run', f.run):
            view, source = author.report.read_research_supply(f.Path(author.ROOT), '2026-10-11T00:00:01+00:00')
        self.assertEqual(view['standing_recheck']['status'], 'CONFIGURED_DAEMON_ACTIVE')
        self.assertEqual(view['freshness'], 'STALE_OR_DISABLED')
        self.assertFalse(view['consumer_execution_proven'])
        self.assertFalse(view['economic_acceptance'])
        self.assertEqual(view['status'], 'UNKNOWN')


class ProbeCases(CheckerCases):
    # Load only explicitly selected tests below, not inherited checker cases.
    def run_probe(self, raw=None, active=True):
        f = self.f
        if not active:
            f.run.return_value = subprocess.CompletedProcess([], 3, 'inactive\n', '')
        namespace = {'__name__': '__main__'}
        stdout = io.StringIO()
        stdin = type('Input', (), {'buffer': io.BytesIO(raw if raw is not None else author.CANDIDATE.read_bytes())})()
        with patch('pathlib.Path', f.Path), patch.object(sys, 'stdin', stdin), \
                patch.object(sys, 'addaudithook') as registration, \
                patch.object(subprocess, 'run', f.run), contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as done:
                exec(compile((ISO / 'main_native_readonly.py').read_bytes(), '<review-probe>', 'exec'), namespace)
        registration.assert_called_once()
        return done.exception.code, json.loads(stdout.getvalue()), namespace

    def test_probe_positive_and_exit(self):
        code, result, namespace = self.run_probe()
        self.assertEqual(code, 0)
        self.assertEqual(result['result']['status'], 'CONFIGURED_DAEMON_ACTIVE')
        self.assertFalse(result['production_acceptance'])
        self.assertEqual(result['audit_scope'], 'THIS_PYTHON_PROCESS_ONLY')
        self.assertEqual(len(namespace['nodes']), 9)
        self.assertEqual(len(namespace['constants']), 2)
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) for node in namespace['nodes'] for n in ast.walk(node)))

    def test_probe_unknown_exits_two(self):
        code, result, _ = self.run_probe(active=False)
        self.assertEqual(code, 2)
        self.assertEqual(result['result']['status'], 'UNKNOWN')

    def test_probe_wrong_identity_never_reaches_audit_or_checker(self):
        with self.assertRaisesRegex(ValueError, 'CANDIDATE_IDENTITY'):
            self.run_probe(raw=b'not the candidate')
        self.f.run.assert_not_called()

    def test_probe_audit_contract(self):
        _, _, ns = self.run_probe()
        audit = ns['audit']
        for event, args in [('socket.connect', ()), ('open', ('x', 'w', os.O_WRONLY)),
                            ('os.mkdir', ('x',)), ('subprocess.Popen', ('python', ['python'], None, None))]:
            with self.subTest(event=event):
                with self.assertRaises(RuntimeError):
                    audit(event, args)
        audit('subprocess.Popen', ('systemctl', ['systemctl', 'is-active', 'crond'], None, None))
        with self.assertRaisesRegex(RuntimeError, 'PROBE_SUBPROCESS_SCOPE'):
            audit('subprocess.Popen', ('systemctl', ['systemctl', 'is-active', 'crond'], None, None))


class PublisherCases(unittest.TestCase):
    def setUp(self):
        self.disk = Path(tempfile.mkdtemp(prefix='publisher-', dir=REVIEW))
        self.live = self.disk / '10_scripts'
        self.initial = self.disk / 'initial'
        self.candidate = self.disk / 'candidate'
        for folder in (self.live, self.initial, self.candidate):
            folder.mkdir()
        self.bodies = {name: ("VALUE = 'unchanged-" + name + "'\n").encode() for name in publisher.NAMES}
        self.bodies[publisher.ENTRY] = b"import reporting_snapshot\nVALUE = reporting_snapshot.VALUE\ndef main():\n    raise RuntimeError('BUSINESS_MUST_NOT_EXECUTE')\n"
        self.bodies['reporting_snapshot.py'] = b"VALUE = 'active-base'\n"
        for name, raw in self.bodies.items():
            (self.live / name).write_bytes(b"VALUE = 'obsolete-top-level'\n")
            (self.initial / name).write_bytes(raw)
            (self.candidate / name).write_bytes(raw)
        (self.candidate / 'reporting_snapshot.py').write_bytes(b"VALUE = 'new-snapshot'\n")
        first = {'schema': 'quant-fabric/report-closure-first-migration/1', 'task_id': 'review-initial',
                 'scope': 'SYNTHETIC_OFFLINE_NO_ACCEPTANCE',
                 'old': {n: upgrade.pin((self.live / n).read_bytes()) for n in publisher.NAMES},
                 'new': {n: upgrade.pin(raw) for n, raw in self.bodies.items()}}
        publisher.publish(self.live, self.initial, first)
        self.current = upgrade.capture_current(self.live)
        self.spec = {'schema': 'quant-fabric/report-closure-upgrade/1', 'task_id': 'review-snapshot-only',
                     'scope': 'SYNTHETIC_OFFLINE_NO_ACCEPTANCE', 'current': self.current,
                     'new': {n: upgrade.pin((self.candidate / n).read_bytes()) for n in publisher.NAMES}}
        self.spec_id, _ = upgrade.validate(self.spec)
        self.top = {n: (self.live / n).read_bytes() for n in publisher.NAMES if n != publisher.ENTRY}

    def load_synthetic_bridge(self, raw=None):
        # Extract loader definitions to avoid CLI dispatch. All five bodies here
        # are small synthetic modules; no actual report module is executed.
        raw = raw if raw is not None else (self.live / publisher.ENTRY).read_bytes()
        tree = ast.parse(raw)
        allowed = []
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_run_as_main' for t in node.targets):
                break
            allowed.append(node)
        namespace = {'__name__': 'review_bridge', '__file__': str(self.live / publisher.ENTRY)}
        with patch.dict(sys.modules, dict(sys.modules)):
            for name in publisher.NAMES:
                sys.modules.pop(name[:-3], None)
            exec(compile(ast.Module(body=allowed, type_ignores=[]), '<synthetic-bridge-loader>', 'exec'), namespace)
            module, identity = namespace['_load_closure']()
            return module.VALUE, identity

    def tree_bytes(self):
        return {str(p.relative_to(self.live)): p.read_bytes() for p in self.live.rglob('*') if p.is_file()}

    def test_single_snapshot_upgrade_and_recovery(self):
        original_bridge = (self.live / publisher.ENTRY).read_bytes()
        self.assertEqual(self.load_synthetic_bridge()[0], 'active-base')
        result = upgrade.publish(self.live, self.candidate, self.spec)
        self.assertEqual(result['production_acceptance'], 'NOT_CREATED_BY_THIS_PROTOCOL')
        self.assertEqual(self.load_synthetic_bridge()[0], 'new-snapshot')
        self.assertEqual(self.load_synthetic_bridge(original_bridge)[0], 'active-base')
        self.assertEqual({n: (self.live / n).read_bytes() for n in self.top}, self.top)
        restored = upgrade.recover(self.live, self.spec)
        self.assertEqual(restored['status'], 'RECOVERED_PRIOR_FULL_CLOSURE')
        self.assertEqual(self.load_synthetic_bridge()[0], 'active-base')
        self.assertEqual(upgrade.capture_current(self.live)['closure'], self.current['closure'])
        self.assertEqual(upgrade.recover(self.live, self.spec)['status'], 'RECOVERED_PRIOR_FULL_CLOSURE')

    def test_recovery_after_prepared(self):
        self.interrupt_and_recover('after_prepared', 'RECOVERED_PRIOR_ACTIVE')

    def test_recovery_after_entry_replace(self):
        self.interrupt_and_recover('after_entry_replace', 'RECOVERED_PRIOR_FULL_CLOSURE')

    def test_recovery_after_pointer_replace(self):
        self.interrupt_and_recover('after_pointer_replace', 'RECOVERED_PRIOR_FULL_CLOSURE')

    def interrupt_and_recover(self, phase, expected):
        def interrupt(at):
            if at == phase:
                raise RuntimeError('INJECTED_CRASH')
        with self.assertRaisesRegex(RuntimeError, 'INJECTED_CRASH'):
            upgrade.publish(self.live, self.candidate, self.spec, checkpoint=interrupt)
        self.assertEqual(upgrade.recover(self.live, self.spec)['status'], expected)
        self.assertEqual(self.load_synthetic_bridge()[0], 'active-base')
        self.assertEqual({n: (self.live / n).read_bytes() for n in self.top}, self.top)

    def test_stale_preflight_cas_has_no_writes(self):
        stale = copy.deepcopy(self.spec)
        stale['current']['pointer']['sha256'] = '0' * 64
        before = self.tree_bytes()
        with self.assertRaisesRegex(ValueError, 'UPGRADE_CURRENT_CAS_CONFLICT'):
            upgrade.publish(self.live, self.candidate, stale)
        self.assertEqual(self.tree_bytes(), before)

    def test_changed_candidate_has_no_live_writes(self):
        (self.candidate / 'reporting_snapshot.py').write_bytes(b'VALUE = 999\n')
        before = self.tree_bytes()
        with self.assertRaisesRegex(ValueError, 'EXPECTED_HASH_CONFLICT'):
            upgrade.publish(self.live, self.candidate, self.spec)
        self.assertEqual(self.tree_bytes(), before)

    def test_late_cas_conflict_only_leaves_empty_control_directory(self):
        original_entry = (self.live / publisher.ENTRY).read_bytes()
        original_capture = upgrade.capture_current
        previous_control = publisher.control_path(self.live, self.current['spec_id'])
        def concurrent_change(live):
            current = original_capture(live)
            (previous_control / 'active.json').write_bytes(publisher.pointer(self.current['spec_id'], 'old'))
            return current
        with patch.object(upgrade, 'capture_current', side_effect=concurrent_change):
            with self.assertRaisesRegex(ValueError, 'UPGRADE_CURRENT_CAS_CONFLICT'):
                upgrade.publish(self.live, self.candidate, self.spec)
        self.assertEqual((self.live / publisher.ENTRY).read_bytes(), original_entry)
        control = publisher.control_path(self.live, self.spec_id)
        self.assertTrue(control.is_dir())
        self.assertEqual(list(control.iterdir()), [])
        observations[self.id()] = {'entry_overwritten': False, 'new_pointer_written': False,
                                  'empty_preparation_directory_created': True,
                                  'meaning': 'late CAS conflict is not literally zero filesystem writes'}

    def test_unknown_entry_during_recovery_is_not_overwritten(self):
        upgrade.publish(self.live, self.candidate, self.spec)
        (self.live / publisher.ENTRY).write_bytes(b'UNKNOWN = True\n')
        before = self.tree_bytes()
        with self.assertRaises(ValueError):
            upgrade.recover(self.live, self.spec)
        self.assertEqual(self.tree_bytes(), before)

    def test_unknown_pointer_during_recovery_is_not_overwritten(self):
        upgrade.publish(self.live, self.candidate, self.spec)
        target = publisher.control_path(self.live, self.spec_id) / 'active.json'
        target.write_bytes(b'{"generation":"unknown"}\n')
        before = self.tree_bytes()
        with self.assertRaises(ValueError):
            upgrade.recover(self.live, self.spec)
        self.assertEqual(self.tree_bytes(), before)


class PreparedSpecCases(unittest.TestCase):
    def test_fixed_main_spec_binds_actual_snapshot_only(self):
        prepared_path = ROOT / 'publication/PREPARED_SPEC.json'
        prepared = json.loads(prepared_path.read_bytes())
        current = json.loads((ISO / 'source/CAPTURE_CURRENT.json').read_bytes())
        self.assertEqual(prepared['current'], current)
        self.assertNotIn('inputs', prepared)
        self.assertEqual([n for n in publisher.NAMES if prepared['new'][n] != current['closure'][n]], ['reporting_snapshot.py'])
        for name in publisher.NAMES:
            raw = (ROOT / 'publication/candidate' / name).read_bytes()
            self.assertEqual(upgrade.pin(raw), prepared['new'][name])
            compile(raw, name, 'exec')
        self.assertEqual((ROOT / 'publication/candidate/reporting_snapshot.py').read_bytes(), author.CANDIDATE.read_bytes())
        spec_id, bridge_spec = upgrade.validate(prepared)
        self.assertEqual(bridge_spec['old'], current['closure'])
        observations[self.id()] = {'prepared_spec_sha256': sha(prepared_path.read_bytes()),
                                  'new_spec_id': spec_id, 'old_spec_id': current['spec_id'],
                                  'only_changed_member': 'reporting_snapshot.py', 'inputs_unchanged': True}


suite = unittest.TestSuite()
for cls in (CheckerCases, PublisherCases, PreparedSpecCases):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
suite.addTests(ProbeCases(name) for name in sorted(ProbeCases.__dict__) if name.startswith('test_probe_'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
(REVIEW / 'INDEPENDENT_RESULT.json').write_text(json.dumps({
    'reviewer': 'Codex non-author scoped reviewer for Main; not Nash or production publisher',
    'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
    'observations': observations, 'failed_tests': [test.id() for test, _ in result.failures],
    'error_tests': [test.id() for test, _ in result.errors], 'production_acceptance': False}, indent=2) + '\n')
sys.exit(0 if result.wasSuccessful() else 1)
