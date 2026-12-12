"""Existing LIVE maintenance generation to a regular successor. No actuator or venue."""
import json
import os
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest

from executor import account_native_client as account
from executor import freqtrade_native_supervisor as native
from tests.test_native_supervisor import Fixture, limits
from tests.test_r187_component_cutover import operator
from tests.test_r55_ft10_execution import profile as execution_profile


@unittest.skipUnless(os.geteuid() == 0, 'root-owned original artifacts')
class MaintenancePredecessor(Fixture):
    def setUp(self):
        super().setUp()
        self.op = operator()
        self.enterContext(patch.object(native, 'EXECUTION_ENVIRONMENT', 'LIVE'))
        financial = self.root / 'financial'
        prior_release = self.root / 'retained'
        release = self.root / 'maintenance'
        financial.mkdir()
        prior_release.mkdir()
        (release / 'executor').mkdir(parents=True)
        self.financial_profile = financial / 'live-profile.json'
        source = 'a' * 40
        self.financial_profile.write_bytes(native._json({'source_commit': source}))
        base_source = 'b' * 40
        old_member = prior_release / 'native.py'
        old_member.write_bytes(b'# preserved release\n')
        prior_manifest = native._json({'source_commit': base_source,
                                       'files': {old_member.name: native.sha256(old_member.read_bytes())}})
        (prior_release / 'SOURCE_MANIFEST.json').write_bytes(prior_manifest)
        self.manifest = {'scope': 'REVIEWED_LIVE_FT11_EXISTING_RUN_MAINTENANCE_SOURCE',
                         'source_commit': 'c' * 40, 'base_source': base_source,
                         'base_manifest_sha256': native.sha256(prior_manifest)}
        self.record.update(mode='LIVE', run_id='live-'+'2'*32, freqtrade_version_required='2026.10',
                           account_execution_role='ORIGINAL_STRATEGY', account_gate_scope={'source_commit': source},
                           native_profile_sha256=native.sha256(self.financial_profile.read_bytes()))
        digest, run = self.record['package_sha256'], self.record['run_id']
        self.deployment = {'source_commit': source, 'release_root': str(financial)}
        self.switch = {'schema_version': 1, 'phase': 'ON', 'enabled': True, 'manage_existing': True,
                       'source_commit': source, 'run_id': run, 'package_sha256': digest}
        binding = native._json(self.record)
        (self.base / 'input/binding.json').write_bytes(binding)
        policy = execution_profile(account.OFFICIAL_FT11_ENGINE)
        boot = release/'executor/freqtrade_bootstrap.py'
        boot.write_bytes(b'# frozen bootstrap\n')
        boot_hash = native.sha256(boot.read_bytes())
        (release/'SOURCE_MANIFEST.json').write_bytes(native._json({'files': {'executor/freqtrade_bootstrap.py': boot_hash}}))
        closed = native._json({k: v for k, v in dict(self.switch, enabled=False).items() if k != 'phase'})
        identity = native._json({'schema': native.LIVE_MAINTENANCE_SCHEMA, 'profile': policy,
                                 'profile_sha256': native.sha256(native.canonical(policy)),
                                 'original_binding_sha256': native.sha256(binding),
                                 'entry_switch_sha256': native.sha256(closed), 'bootstrap_sha256': boot_hash})
        self.pin = native.sha256(identity)
        self.slot = self.base/'control'/('live-maintenance-'+self.pin)
        self.slot.mkdir()
        (self.slot/'runtime.json').write_bytes(identity)
        (self.slot/'owner_live_switch.json').write_bytes(closed)
        self.prior_proof = dict(schema='native_current_LIVE_runtime_v1', run_id=run, plan_sha256='d'*64)
        self.prior = native._json(dict(selected_package_sha256=digest, preflight=self.prior_proof,
                                       limits=asdict(limits(release_root=str(prior_release)))))
        (self.slot/'previous_runtime.json').write_bytes(self.prior)
        self.original_attempt = self.base/'control/native_current_start_attempt.json'
        self.original_attempt.write_bytes(native._json(dict(schema_version=1, reason='CURRENT_TEST_PACKAGE',
                run_id=run, package_sha256=digest, plan_sha256=self.prior_proof['plan_sha256'],
                preflight_sha256=native.sha256(native._json(self.prior_proof)))))
        proof = dict(schema=native.LIVE_MAINTENANCE_SCHEMA, live=True, uid=65532, plan_sha256='e'*64,
                     run_id=run, package_sha256=digest, generation_sha256=self.pin,
                     previous_config_sha256=native.sha256(self.prior),
                     previous_start_attempt_sha256=native.sha256(self.original_attempt.read_bytes()))
        bounded = limits(release_root=str(release), execution_profile=policy,
                         local_preflight_sha256=native.sha256(native._json(proof)))
        self.cfg = dict(selected_package_sha256=digest, preflight=proof, limits=asdict(bounded))
        def isolated_plan(supervisor, record):
            # The release read and generation pins are real. systemd and host mounts are absent here.
            supervisor._maintenance_artifacts(record)
            return {'plan_sha256': 'e'*64}
        self.enterContext(patch.object(native.NativeSupervisor, 'plan', autospec=True, side_effect=isolated_plan))

    def resolve(self):
        return self.op.predecessor_runtime(native, self.consumer, self.cfg, self.record,
                                           self.manifest, None, self.deployment, self.switch)

    def test_retained_generation_is_distinct_from_original_financial_binding(self):
        sup, engine, old = self.resolve()
        self.assertEqual((sup.maintenance, engine, old), (self.pin, '2026.11', self.prior))
        self.assertEqual(self.record['freqtrade_version_required'], '2026.10')
        self.assertFalse(json.loads((self.slot/'owner_live_switch.json').read_bytes())['enabled'])

    def test_selected_preflight_cannot_describe_a_different_plan(self):
        changed = dict(self.cfg['preflight'], plan_sha256='9'*64)
        self.cfg['preflight'] = changed
        self.cfg['limits']['local_preflight_sha256'] = native.sha256(native._json(changed))
        with self.assertRaisesRegex(ValueError, 'native_live_maintenance_preflight'):
            self.resolve()

    def test_ordinary_predecessor_retains_original_engine_and_release(self):
        self.cfg = json.loads(self.prior)
        self.manifest = {'source_commit': self.deployment['source_commit']}
        sup, engine, old = self.resolve()
        self.assertEqual((sup.maintenance, engine, old), (None, '2026.10', None))
        with patch.dict(self.record):
            del self.record['freqtrade_version_required']
            with self.assertRaisesRegex(KeyError, 'freqtrade_version_required'):
                self.resolve()
        self.deployment['source_commit'] = '0'*40
        with self.assertRaisesRegex(RuntimeError, 'OLD_RELEASE_SOURCE_CHANGED'):
            self.resolve()

    def test_changed_attempt_or_closed_switch_is_rejected(self):
        before = self.original_attempt.read_bytes()
        self.original_attempt.write_bytes(before+b' ')
        with self.assertRaisesRegex(ValueError, 'previous_start_identity'):
            self.resolve()
        self.original_attempt.write_bytes(before)
        (self.slot/'owner_live_switch.json').write_bytes(native._json(self.switch))
        with self.assertRaisesRegex(ValueError, 'artifact_pin|entries_closed'):
            self.resolve()

    def test_wrong_financial_profile_or_release_cannot_substitute_for_original(self):
        self.financial_profile.write_bytes(native._json({'source_commit': self.deployment['source_commit'], 'modified': True}))
        with self.assertRaisesRegex(RuntimeError, 'FINANCIAL_PROFILE_CHANGED'):
            self.resolve()
        self.manifest['base_manifest_sha256'] = '0'*64
        with self.assertRaisesRegex(RuntimeError, 'SOURCE_MANIFEST_CHANGED'):
            self.resolve()

    def test_selector_must_match_previous_config_even_if_digest_is_unchanged(self):
        import base64
        def event(raw):
            return native._json(dict(phase='SELECTED', next=self.record['package_sha256'],
                                     after=base64.b64encode(raw).decode()))
        self.op.check_prior_selection(event(self.prior), self.record['package_sha256'], self.prior)
        with self.assertRaisesRegex(RuntimeError, 'PRIOR_SELECTED_CONFIGURATION_CHANGED'):
            self.op.check_prior_selection(event(native._json(self.cfg)), self.record['package_sha256'], self.prior)


class HeldChildCustody(unittest.TestCase):
    def test_recent_heartbeat_with_failed_process_is_not_a_healthy_held_child(self):
        op = operator()
        run, package, pin = 'live-'+'2'*32, '1'*64, '4'*64
        old = Mock(maintenance=pin)
        old.consumer.directory = Path('/fixture')
        old._inspect.return_value = {'MainPID': '201'}
        old._maintenance_reservation.return_value = '2026-11-01T00:00:00Z'
        loaded = native._json(dict(live_maintenance_sha256=pin, process_start_ticks=5001))
        healthy = dict(new_entries_allowed=False, reason='native_live_maintenance_entries_closed',
                       analysis_cursor={'state':'CACHED_AFTER_PROCESS'})
        with patch.object(op, 'read', return_value=loaded), patch.object(op, 'command', return_value=b'3'*32):
            old.check_loaded_process.return_value = healthy
            record = dict(run_id=run, package_sha256=package)
            self.assertEqual(op.maintenance_child(old,record)['process_start_ticks'],5001)
            for change in ({'analysis_cursor':{'state':'PROCESS_FAILED'}},
                           {'reason':'live_order_recovery_unknown'}, {'new_entries_allowed':True}):
                with self.subTest(change=change):
                    old.check_loaded_process.return_value = dict(healthy, **change)
                    with self.assertRaisesRegex(RuntimeError, 'OLD_MAINTENANCE_CHILD_OPEN_OR_CHANGED'):
                        op.maintenance_child(old,record)

    def test_matching_child_can_continue_beyond_original_root_gate_deadline(self):
        op = operator()
        now = datetime.now(timezone.utc)
        m = {'old_run_id': 'live-'+'2'*32, 'old_package_sha256': '1'*64}
        identity = dict(invocation='3'*32, main_pid=201, process_start_ticks=5001,
                        generation='4'*64, reserved_at='2026-11-01T00:00:00Z')
        receipt = native._json({'maintenance_child': identity})
        old = SimpleNamespace(_inspect=lambda unit: None if unit == op.PARENT else {'ActiveState':'active','MainPID':'201'})
        work = Path('/fixture/operation')
        gate = dict(run_id=m['old_run_id'], package_sha256=m['old_package_sha256'], new_entries_allowed=False,
                    valid_until=(now-timedelta(seconds=45)).isoformat())
        held = dict(m=m, old=old, oldrec={'run_id':m['old_run_id']}, before_post=True, previous_selection=b'original',
                    work=work, oldbase=Path('/fixture/old'), entry_closed_at=(now-timedelta(minutes=1)).isoformat(),
                    before_post_hold_receipt=receipt)
        read = lambda path, **kw: receipt if path.name == 'BEFORE_POST_PARENT_HELD.json' else native._json(gate)
        with patch.object(op,'read',side_effect=read), patch.object(op,'maintenance_child',return_value=identity) as child, \
                patch.object(op,'wait_gate_pause'), patch.object(op,'old_flat') as flat, patch.object(op,'venue_flat') as venue:
            op.held_old_management(held)
            flat.assert_called_once()
            venue.assert_called_once()
            for field, changed in [('invocation','5'*32), ('main_pid',202), ('process_start_ticks',5002), ('generation','6'*64)]:
                with self.subTest(field=field):
                    child.return_value = dict(identity, **{field:changed})
                    with self.assertRaisesRegex(RuntimeError,'HELD_MAINTENANCE_CHILD_CHANGED'):
                        op.held_old_management(held)
            self.assertEqual((flat.call_count,venue.call_count),(1,1))
