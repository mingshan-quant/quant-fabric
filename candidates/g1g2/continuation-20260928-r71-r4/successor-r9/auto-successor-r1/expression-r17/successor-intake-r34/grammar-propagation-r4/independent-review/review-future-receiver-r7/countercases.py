"""Reviewer-selected boundary tests; external authority remains explicitly mocked."""
import ast
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import review_driver as D

T = importlib.import_module('test_epoch_r7')
L = importlib.import_module('test_loader_paths_r7')


def tree(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode & 0o777)
            for p in root.rglob('*') if p.is_file()}


class IndependentCases(unittest.TestCase):
    def setUp(self):
        T.EpochTests.setUp(self)

    def tearDown(self):
        T.EpochTests.tearDown(self)

    def validate(self):
        return self.G.validate(self.root, self.f.revision_ref)

    def preparer(self):
        helper = T.load(self.root / self.f.prefix / 'freeze_receiver34_r2.py', 'independent_preparer')
        helper.ROOT, helper.HERE, helper.STATE = self.root, self.root / self.f.prefix, self.root / T.BASE_G.STATE
        actual_module = helper.module
        helper.module = lambda path, pin=None: self.G if path == helper.HERE / 'bounded_receiver_resource34_r2.py' else actual_module(path, pin)
        (self.root / self.f.revision_ref['path']).unlink()
        (self.root / self.f.revision['main_selected_upper']['path']).unlink()
        self.f.write(str(self.R.CONFIG), T.BASE_G.raw(self.root / self.f.inputs['receiver_config_preimage']['path']))
        return helper

    def qualification(self):
        helper = self.preparer()
        result = helper.prepare_epoch(self.f.main_input)
        q = T.load(helper.HERE / 'qualify_receiver34_r2.py', 'independent_qualifier')
        q.ROOT, q.HERE = self.root, helper.HERE
        actual_load = q.load
        q.load = lambda path, name: self.G if path == helper.HERE / 'bounded_receiver_resource34_r2.py' else actual_load(path, name)
        return q, self.root / result['proposed_config']['path'], result

    def test_01_foreign_fourth_cannot_be_laundered_as_history(self):
        self.f.write(str(T.BASE_G.STATE / ('e' * 64) / 'received.json'),
                     {'event_id': 'e' * 64, 'economic_allocation': False})
        with self.assertRaisesRegex(ValueError, 'epoch_event_upper'):
            self.validate()
        self.f.receipts_ref = self.f.write('04_reports/all-three-old-receipts.json', self.f.receipts + [
            self.f.ref(self.root / T.BASE_G.STATE / ('e' * 64) / 'received.json')])
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'main_exact_three_receipts'):
            self.validate()

    def test_02_fifth_does_not_reset_any_original_bytes(self):
        self.f.custody()
        old = {r['path']: (self.root / r['path']).read_bytes() for r in self.f.receipts + self.f.history}
        self.f.write(str(T.BASE_G.STATE / ('e' * 64) / 'received.json'),
                     {'event_id': 'e' * 64, 'economic_allocation': False})
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, 'epoch_event_upper'):
            self.R.epoch_pending(self.root, self.f.actual, subprocess.run)
        after = tree(self.root)
        # The single retained state lock may be created; no receipt/config/debit changes.
        self.assertEqual({k: v for k, v in after.items() if not k.endswith('/.lock')}, before)
        self.assertEqual(old, {k: (self.root / k).read_bytes() for k in old})

    def test_03_false_history_rejected_even_with_self_consistent_hashes(self):
        fake = self.f.write(str(T.BASE_G.STATE / ('a' * 64) / 'received.json'),
                            {'event_id': 'b' * 64, 'economic_allocation': False})
        self.f.receipts = [fake, *self.f.receipts[1:]]
        self.f.receipts_ref = self.f.write('04_reports/all-three-old-receipts.json',
                                         [fake, *self.f.receipts[1:]])
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'main_historical_logical_receipt'):
            self.validate()

    def test_04_sparse_n_cannot_drop_unknown_debit(self):
        old_bytes = [(self.root / r['path']).read_bytes() for r in self.f.history]
        self.f.history_ref = self.f.write('04_reports/history.json', self.f.history[:1])
        self.f.revision['historical_intents'] = self.f.history_ref
        self.f.revision['limits'].update(historical_debits=1, global_total=4)
        self.f.config['authorization']['native_max_calls'] = 4
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_monotonic_inventory'):
            self.validate()
        self.assertEqual(old_bytes, [(self.root / r['path']).read_bytes() for r in self.f.history])

    def test_05_zero_resource_and_false_n_reject_before_native(self):
        limits = dict(self.f.revision['limits'], additional_calls=0, global_total=2)
        with self.assertRaisesRegex(ValueError, 'epoch_exact_n_plus_three'):
            self.G.epoch_limits(limits)
        self.f.history_ref = self.f.write('04_reports/history.json', [])
        self.f.revision['historical_intents'] = self.f.history_ref
        self.f.revision['limits'].update(historical_debits=0, global_total=3)
        self.f.config['authorization']['native_max_calls'] = 3
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_monotonic_inventory'):
            self.validate()

    def test_06_maximum_n_boundary_not_default_58(self):
        self.G.epoch_limits(dict(historical_debits=125, additional_calls=3, global_total=128, parallel=1, paid_retries=0))
        for n in (126, -1, True):
            with self.assertRaisesRegex(ValueError, 'epoch_exact_n_plus_three'):
                self.G.epoch_limits(dict(historical_debits=n, additional_calls=3, global_total=n + 3, parallel=1, paid_retries=0))

    def test_07_expired_resource_preflight_cannot_create_control(self):
        q, path, result = self.qualification()
        real_datetime = self.G.datetime
        expired_at = datetime.fromisoformat(self.f.expires) + timedelta(microseconds=1)
        class ExpiredClock:
            fromisoformat = staticmethod(real_datetime.fromisoformat)
            now = staticmethod(lambda tz: expired_at)
        before = tree(self.root)
        with patch.object(self.G, 'datetime', ExpiredClock):
            with self.assertRaisesRegex(ValueError, 'epoch_absolute_window'):
                q.main(True, path, result['proposed_config']['sha256'])
        self.assertEqual(tree(self.root), before)

    def test_08_extended_deadline_and_foreign_owner_rejected(self):
        self.f.revision['owner_source'] = self.f.write('04_reports/forged-owner.txt', b'NOT_OWNER')
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_original_owner_upper'):
            self.validate()
        self.f.revision['owner_source'] = self.f.owner
        self.f.revision['expires_at'] = (self.f.now + timedelta(days=1)).isoformat()
        self.f.config['expires_at'] = self.f.revision['expires_at']
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_absolute_window'):
            self.validate()

    def test_09_preflight_entire_tree_unchanged_without_candidate_acceptance(self):
        q, path, result = self.qualification()
        self.G.actor = lambda *a: (_ for _ in ()).throw(ValueError('MOCK_NO_CANDIDATE_ACCEPTANCE'))
        before = tree(self.root)
        q.main(True, path, result['proposed_config']['sha256'])
        self.assertEqual(tree(self.root), before)

    def test_10_bad_config_pin_and_request_bytes_no_side_effects(self):
        q, path, result = self.qualification()
        before = tree(self.root)
        with self.assertRaises(ValueError):
            q.main(True, path, '0' * 64)
        self.assertEqual(tree(self.root), before)
        request = self.root / self.f.inputs['qualification_request']['path']
        request.write_bytes(b'CHANGED REQUEST NOT MODEL OUTPUT')
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            q.main(False, path, result['proposed_config']['sha256'])
        self.assertEqual(tree(self.root), before)

    def test_11_prepare_pending002_no_resource_or_active_changes(self):
        helper = self.preparer()
        (self.f.dirs[1] / 'decision.json').unlink()
        before = tree(self.root)
        with self.assertRaises(ValueError):
            helper.prepare_epoch(self.f.main_input)
        self.assertEqual(tree(self.root), before)

    def test_12_prepare_inventory_drift_on_last_recheck_rejects(self):
        helper = self.preparer()
        active_before = (self.root / self.R.CONFIG).read_bytes()
        def drift(*a):
            self.f.write(str(T.BASE_G.STATE / 'drift/native-attempts/governance/launch-intent.json'),
                         {'unit': 'qf-native-unknown', 'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'})
        with patch.object(self.f.factory, 'recheck', side_effect=drift):
            with self.assertRaisesRegex(ValueError, 'main_debits_changed'):
                helper.prepare_epoch(self.f.main_input)
        self.assertFalse((self.root / self.f.revision_ref['path']).exists())
        self.assertFalse((helper.HERE.parent / 'freeze' / self.f.epoch['epoch_id'] / 'manifest.json').exists())
        self.assertEqual((self.root / self.R.CONFIG).read_bytes(), active_before)

    def test_13_partial_prepare_retained_inert_and_reentry_rejected(self):
        helper = self.preparer()
        before = (self.root / self.R.CONFIG).read_bytes()
        real_freeze = helper.freeze
        def fail_proposed(path, value):
            if path.name == 'receiver-config.proposed.json':
                path.write_bytes(b'{"reviewer_injected_partial":')
                raise OSError('REVIEW_INJECTED_SHORT_WRITE_NOT_ACTUAL_IO_FAILURE')
            return real_freeze(path, value)
        with patch.object(helper, 'freeze', side_effect=fail_proposed):
            with self.assertRaises(OSError):
                helper.prepare_epoch(self.f.main_input)
        out = helper.HERE.parent / 'freeze' / self.f.epoch['epoch_id']
        outcome = json.loads((out / 'freeze-outcome.json').read_bytes())
        self.assertEqual(outcome['status'], 'INVALID_FREEZE_PRESERVED_NO_ACTIVATION')
        self.assertFalse(outcome['dispatch'])
        preserved = tree(self.root)
        with self.assertRaisesRegex(ValueError, 'epoch_unique_freeze_no_reentry'):
            helper.prepare_epoch(self.f.main_input)
        self.assertEqual(tree(self.root), preserved)
        self.assertEqual((self.root / self.R.CONFIG).read_bytes(), before)

    def test_14_backup_same_hash_foreign_path_and_changed_bytes_rejected(self):
        helper = self.preparer()
        self.f.inputs['receiver_config_preimage'] = self.f.write('04_reports/renamed-preimage.json',
            (self.root / self.R.CONFIG).read_bytes())
        self.f.main_input = self.f.write(self.f.main_input['path'], self.f.inputs)
        with self.assertRaisesRegex(ValueError, 'epoch_current_config_preimage'):
            helper.prepare_epoch(self.f.main_input)
        self.assertFalse((self.root / self.f.revision_ref['path']).exists())

    def test_15_template_appends_only_no_old_field_change(self):
        new = json.loads((self.root / self.f.template['path']).read_bytes())
        new['sample_class'] = 'INDEPENDENT_OOS'
        self.f.template = self.f.write('04_reports/new-template.json', new)
        self.f.update['new_template'] = self.f.template
        self.f.binding['policy_template'] = self.f.config['policy_template'] = self.f.template
        self.f.config['pinned_inputs'] = [self.f.template if r['path'] == self.f.template['path'] else r
                                        for r in self.f.config['pinned_inputs']]
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_genuine_template_delta'):
            self.validate()

    def test_16_foreign_a1_cannot_turn_source_acceptance_into_resource_grant(self):
        value = json.loads((self.root / self.f.a1['path']).read_bytes())
        value['resource_grant'] = True
        self.f.a1 = self.f.write('04_reports/a1.json', value)
        self.f.binding['a1_qualification'] = self.f.a1
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_exact_a1'):
            self.validate()

    def test_17_denied_native_preserves_debit_strict_readonly_and_no_retry(self):
        q, path, result = self.qualification()
        self.G.actor = lambda *a: (_ for _ in ()).throw(ValueError('MOCK_NO_CANDIDATE_ACCEPTANCE'))
        submitted = []
        def deny(args, **kwargs):
            submitted.append(args)
            raise subprocess.TimeoutExpired(args, 1)
        old = [(self.root / r['path']).read_bytes() for r in self.f.history + self.f.receipts]
        with patch.object(subprocess, 'run', side_effect=deny):
            q.main(False, path, result['proposed_config']['sha256'])
            self.assertEqual(len(submitted), 1)
            args = submitted[0]
            self.assertIn('--property=ProtectSystem=strict', args)
            self.assertIn('--property=ProtectHome=yes', args)
            self.assertIn('--property=ReadOnlyPaths=' + str(self.root / T.BASE_G.STATE), args)
            self.assertEqual(args[args.index('--max-turns') + 1], '24')
            self.assertEqual(args[args.index('--run-budget') + 1], '240')
            self.assertEqual(args[args.index('--timeout') + 1], '270')
            with self.assertRaisesRegex(ValueError, 'one_qualification_no_paid_retry'):
                q.main(False, path, result['proposed_config']['sha256'])
            self.assertEqual(len(submitted), 1)
        self.assertEqual(len(T.OLD.inventory(self.root)), len(self.f.history) + 1)
        self.assertEqual(old, [(self.root / r['path']).read_bytes() for r in self.f.history + self.f.receipts])
        outcome = json.loads((path.parent / 'qualification-native-outcome.json').read_bytes())
        self.assertFalse(outcome['automatic_paid_retry'])
        self.assertNotIn('native_final', outcome)

    def test_18_deploy_denied_acceptance_before_install_or_service_operation(self):
        q, path, result = self.qualification()
        deploy = T.load(q.HERE / 'deploy_receiver34_r2.py', 'independent_deployer')
        deploy.ROOT, deploy.HERE = self.root, q.HERE
        deploy.load = lambda p: self.G
        self.G.actor = lambda *a: (_ for _ in ()).throw(ValueError('MOCK_NO_CANDIDATE_ACCEPTANCE'))
        before = tree(self.root)
        with patch.object(os, 'geteuid', return_value=0):
            with self.assertRaisesRegex(ValueError, 'MOCK_NO_CANDIDATE_ACCEPTANCE'):
                deploy.main(path, result['proposed_config']['sha256'])
        self.assertEqual(tree(self.root), before)

    def test_19_exact_atomic_readback_and_later_writer_not_rolled_back(self):
        deploy = T.load(T.CANDIDATE / 'deploy_receiver34_r2.py', 'independent_atomic')
        p = self.root / '04_reports/install-config.json'
        q = self.root / '04_reports/install-relay.py'
        self.f.write(str(p.relative_to(self.root)), b'OLD CONFIG')
        self.f.write(str(q.relative_to(self.root)), b'OLD RELAY')
        before = {p: p.read_bytes(), q: q.read_bytes()}
        after = {p: b'NEW CONFIG', q: b'NEW RELAY'}
        modes = {p: 0o600, q: 0o644}
        deploy.atomic(q, after[q], modes[q])
        deploy.restore_owned(before, after, modes)
        self.assertEqual({p: p.read_bytes(), q: q.read_bytes()}, before)
        deploy.atomic(q, b'LATER WRITER', modes[q])
        with self.assertRaisesRegex(ValueError, 'rollback_no_later_writer'):
            deploy.restore_owned(before, after, modes)
        self.assertEqual(q.read_bytes(), b'LATER WRITER')

    def test_20_legacy_ast_and_operational_files_unchanged_from_r6(self):
        old = D.TARGET.parent / 'future-receiver-r6/candidate'
        for name in ('deploy_receiver34_r2.py', 'consume_receiver34_r2.py', 'observe_receiver34_r2.py'):
            self.assertEqual((old / name).read_bytes(), (T.CANDIDATE / name).read_bytes())
        for name, functions in (('research_settlement_relay_r37.py', ('legacy_event', 'legacy_reconcile')),
                                ('research_settlement_runner_r36.py', ('native', 'recover_native')),
                                ('qualify_receiver34_r2.py', ('legacy_main',))):
            trees = [ast.parse((root / name).read_bytes()) for root in (old, T.CANDIDATE)]
            for fn in functions:
                nodes = [next(n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == fn) for t in trees]
                self.assertEqual(ast.dump(nodes[0]), ast.dump(nodes[1]))

    def test_24_installed_single_relay_exact_bytes_not_renamed_foreign_code(self):
        installed_path = self.root / '10_scripts/research_settlement_relay.py'
        self.f.write(str(installed_path.relative_to(self.root)), (self.root / self.f.relay_ref['path']).read_bytes())
        installed = T.load(installed_path, 'independent_installed_relay')
        installed.ROOT = self.root
        installed.pinned_module = lambda *a: self.G
        installed.epoch_authority(self.root, self.f.actual)
        installed_path.write_bytes(installed_path.read_bytes() + b'\n# REVIEWER_DRIFT\n')
        with self.assertRaisesRegex(ValueError, 'epoch_actual_relay'):
            installed.epoch_authority(self.root, self.f.actual)

    def test_25_four_fences_and_strict_readonly_tampering_no_debit(self):
        deploy = ast.parse((T.CANDIDATE / 'deploy_receiver34_r2.py').read_bytes())
        literals = {n.value for n in ast.walk(deploy) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        for expected in ('/run/lock/quant-fabric-research-observer.lock',
                         '14_ledgers/.research_development_supply.lock',
                         '14_ledgers/.research_program_admission.lock',
                         '09_configs/research_settlement_receiver_state/.lock'):
            self.assertIn(expected, literals)
        directory, intent, value = self.f.native('qualification')
        invocation_path = intent.parent / 'invocation.json'
        invocation = json.loads(invocation_path.read_bytes())
        invocation['args'].remove('--property=ReadOnlyPaths=' + str(self.root / T.BASE_G.STATE))
        self.f.write(str(invocation_path.relative_to(self.root)), invocation)
        with self.assertRaisesRegex(ValueError, 'complete_original_argv'):
            self.G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(intent.exists())


class IndependentLoader(unittest.TestCase):
    def setUp(self):
        L.LoaderPathTests.setUp(self)

    def tearDown(self):
        L.LoaderPathTests.tearDown(self)

    def test_21_source_acceptance_denial_no_loader_install(self):
        def deny(*a):
            raise ValueError('MOCK_ORIGINAL_VERIFIER_DENIES_FORGED_SOURCE')
        self.f.verifier._accepted = deny
        with self.assertRaisesRegex(ValueError, 'MOCK_ORIGINAL_VERIFIER_DENIES_FORGED_SOURCE'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 0)
        self.assertEqual(self.f.calls['recheck'], 0)

    def test_22_source_byte_pin_drift_before_first_loader(self):
        (self.root / self.f.source['path']).write_bytes(b'{}\n')
        with self.assertRaises(ValueError):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 0)

    def test_23_unaccepted_root_and_source_succession_no_second_issuer(self):
        initial = self.f.run()
        self.f.source = self.f.write('04_reports/r8-owner-only-fixture/manifest.json', self.f.manifest)
        current = self.f.run()
        self.assertNotEqual(initial['source']['source_manifest'], current['source']['source_manifest'])
        self.assertEqual(self.f.calls['installed'], 1)
        self.assertEqual(self.f.calls['recheck'], 1)
        self.f.root_sha = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'epoch_source_active_root'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 1)


def main():
    before = D.hashes()
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(IndependentCases),
                              unittest.defaultTestLoader.loadTestsFromTestCase(IndependentLoader)])
    output = io.StringIO()
    with patch.object(tempfile, 'TemporaryDirectory', side_effect=D.confined_temp), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    raw_path = D.HERE / 'countercases.raw.txt'
    initial = D.HERE / 'countercases.initial.raw.txt'
    if raw_path.exists() and not initial.exists():
        initial.write_bytes(raw_path.read_bytes())
    raw_path.write_text(output.getvalue())
    after = D.hashes()
    assert before == after, 'CANDIDATE_DRIFT'
    report = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        success=result.wasSuccessful(), runtime=sys.version, original_factory_loader_real_methods=True,
        source_domain_fixtures_and_quiet_service_mocked=True,
        authority='MOCK_ROOT_API_SIGNATURE_REGISTRY_NOT_REAL_ACCEPTANCE',
        native_subprocess_real_executions=0, native_timeout_injected=True,
        installation='LOCAL_ATOMIC_AND_DENIED_ACTOR_ONLY_NO_SERVICE_OR_PRIVILEGED_INSTALL',
        actual_main_integration=False, no_candidate_changes=before == after)
    (D.HERE / 'countercases.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2))
    return int(not result.wasSuccessful())


if __name__ == '__main__':
    raise SystemExit(main())
