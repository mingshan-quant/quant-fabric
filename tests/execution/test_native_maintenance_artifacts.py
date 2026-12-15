"""Native supervisor _maintenance_artifacts without root: the original binding scope, the generation identity, the
closed entry switch, the retirement wire overlay, world-read bits and the release pins of both generation schemas."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError, canonical

PACKAGE = 'b' * 64
BOOT = 'executor/freqtrade_bootstrap.py'
WIRE = 'executor/live_orders_v1.py'
PROFILE = {'schema_version': 1, 'engine': {'freqtrade_version': '2026.11', 'name': 'fixture'}, 'readonly_runtime_mounts': []}


class Generation(unittest.TestCase):
    retirement = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = self.root / 'release'
        (self.release / 'executor').mkdir(parents=True)
        self.boot = b'bootstrap reviewed\n'
        self.write(self.release / BOOT, self.boot)
        self.new_wire = b'new wire reviewed\n'
        self.write(self.release / WIRE, self.new_wire)
        self.base = self.root / 'consumer' / PACKAGE
        (self.base / 'control').mkdir(parents=True)
        (self.base / 'input/qf_daily_support/executor').mkdir(parents=True)
        self.old_wire = b'original wire\n'
        self.write(self.base / 'input/qf_daily_support' / WIRE, self.old_wire)
        self.record = dict(run_id='live-' + 'a' * 32, package_sha256=PACKAGE, mode='LIVE',
                           freqtrade_version_required='2026.11' if self.retirement else '2026.10',
                           account_execution_role='ORIGINAL_STRATEGY', execution_profile=PROFILE,
                           account_gate_scope={'source_commit': 'c' * 40, 'live_enabled': True},
                           daily_support_sha256={WIRE: N.sha256(self.old_wire)})
        self.binding = N._json(self.record)
        self.write(self.base / 'input/binding.json', self.binding)
        self.manifest({'files': {BOOT: N.sha256(self.boot), WIRE: N.sha256(self.new_wire)}})
        schema = N.LIVE_RETIREMENT_RUNTIME_SCHEMA if self.retirement else N.LIVE_MAINTENANCE_SCHEMA
        self.s = SimpleNamespace(maintenance=None, maintenance_schema=schema,
                                 consumer=SimpleNamespace(directory=self.root / 'consumer'),
                                 limits=SimpleNamespace(release_root=str(self.release), execution_profile={'given': 1}))
        self.switch = {'schema_version': 1, 'enabled': False, 'manage_existing': True, 'source_commit': 'c' * 40,
                       'run_id': self.record['run_id'], 'package_sha256': PACKAGE}
        self.reads, self.physical, self.profiles = [], [], []
        for name, fake in (('_read', self.fake_read), ('_physical', self.fake_physical)):
            p = patch.object(N, name, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)
        p = patch('executor.native_prepare_profile.validate_execution_profile', side_effect=self.fake_profile)
        p.start()
        self.addCleanup(p.stop)

    def write(self, path, raw, mode=0o644):
        Path(path).write_bytes(raw)
        os.chmod(path, mode)

    def manifest(self, value):
        self.write(self.release / 'SOURCE_MANIFEST.json', json.dumps(value).encode())

    def fake_read(self, path, maximum=50000, **kwargs):
        raw = Path(path).read_bytes()
        self.reads.append((Path(path), maximum))
        if len(raw) > maximum:
            raise ContractError('native_read_changed_or_large')
        return raw

    def fake_physical(self, path, **kwargs):
        self.physical.append((Path(path), kwargs))
        return Path(path)

    def fake_profile(self, profile, **kwargs):
        self.profiles.append((profile, kwargs))
        return PROFILE

    def identity(self, **change):
        value = {'schema': self.s.maintenance_schema, 'profile': PROFILE, 'profile_sha256': N.sha256(canonical(PROFILE)),
                 'original_binding_sha256': N.sha256(self.binding), 'bootstrap_sha256': N.sha256(self.boot)}
        if self.retirement:
            value['wire_sha256'] = N.sha256(self.new_wire)
        else:
            value['entry_switch_sha256'] = N.sha256(N._json(self.switch))
        return dict(value, **change)

    def install(self, identity=None, raw=None, switch=None):
        raw = N._json(self.identity() if identity is None else identity) if raw is None else raw
        self.s.maintenance = N.sha256(raw)
        generation = self.base / 'control' / ('live-maintenance-' + self.s.maintenance)
        generation.mkdir(exist_ok=True)
        self.write(generation / 'runtime.json', raw)
        if not self.retirement:
            self.write(generation / 'owner_live_switch.json', N._json(self.switch if switch is None else switch))
        return generation

    def artifacts(self, record=None):
        return N.NativeSupervisor._maintenance_artifacts(self.s, self.record if record is None else record)

    def refused(self, reason, record=None):
        with self.assertRaises(ContractError) as caught:
            self.artifacts(record)
        self.assertEqual(str(caught.exception), reason)

    def worker(self, generation):
        return self.release / WIRE if self.retirement else generation / 'owner_live_switch.json'


class Maintenance(Generation):
    def test_the_reviewed_generation_returns_identity_worker_and_bootstrap(self):
        generation = self.install()
        self.assertEqual(self.artifacts(), (generation / 'runtime.json', self.worker(generation), self.release / BOOT))
        self.assertEqual(self.physical, [(generation, dict(directory=True))])
        self.assertEqual(self.profiles, [({'given': 1}, dict(version='2026.11'))])
        limits = dict(self.reads)
        self.assertEqual(limits[self.release / BOOT], N.NATIVE_BOOTSTRAP_BYTES)
        self.assertEqual(limits[generation / 'runtime.json'], 50000)
        if self.retirement:
            self.assertEqual(limits[self.base / 'input/qf_daily_support' / WIRE], 50000)
            self.assertEqual(limits[self.release / WIRE], 50000)
        else:
            self.assertEqual(limits[generation / 'owner_live_switch.json'], 50000)

    def test_the_original_binding_scope(self):
        self.install()
        version = '2026.11' if self.retirement else '2026.10'
        other = '2026.10' if self.retirement else '2026.11'
        reason = 'native_live_maintenance_original_binding'
        for change in (dict(mode='DRYRUN'), dict(freqtrade_version_required=other), dict(account_execution_role='SHADOW'),
                       dict(daily_config_sha256='d' * 64)):
            with self.subTest(change=change):
                self.refused(reason, dict(self.record, **change))
        for key in ('mode', 'freqtrade_version_required', 'account_execution_role'):
            with self.subTest(missing=key):
                self.refused(reason, {k: v for k, v in self.record.items() if k != key})
        self.assertEqual(self.record['freqtrade_version_required'], version)
        pin = self.s.maintenance
        for value in (None, pin.upper(), pin[:63], 1):
            with self.subTest(pin=value):
                self.s.maintenance = value
                self.refused(reason)
        self.s.maintenance = pin
        self.s.maintenance_schema = 'native_live_other_v1'
        self.refused(reason)
        self.assertEqual(self.reads, [])

    def test_the_terminal_delete_scope_closes_only_maintenance(self):
        record = dict(self.record, account_gate_scope=dict(self.record['account_gate_scope'], terminal_model_delete_v2=True))
        self.binding = N._json(record)
        self.write(self.base / 'input/binding.json', self.binding)
        generation = self.install()
        if self.retirement:
            self.assertEqual(self.artifacts(record)[0], generation / 'runtime.json')
        else:
            self.refused('native_live_maintenance_original_binding', record)
        record = {k: v for k, v in self.record.items() if k != 'account_gate_scope'}
        if not self.retirement:
            self.binding = N._json(record)
            self.write(self.base / 'input/binding.json', self.binding)
            self.install()
            with self.assertRaises(KeyError):
                self.artifacts(record)

    def test_every_identity_field_is_bound(self):
        changes = [dict(schema='native_live_other_v1'), dict(profile={}), dict(profile_sha256='9' * 64),
                   dict(original_binding_sha256='9' * 64), dict(bootstrap_sha256='9' * 64), dict(extra=1),
                   dict(wire_sha256='9' * 64) if self.retirement else dict(entry_switch_sha256='9' * 64)]
        changes.append(dict(entry_switch_sha256=N.sha256(N._json(self.switch))) if self.retirement
                       else dict(wire_sha256=N.sha256(self.new_wire)))
        for change in changes:
            with self.subTest(change=change):
                self.install(self.identity(**change))
                self.refused('native_live_maintenance_artifact_pin')
        self.install(raw=b'[]')
        self.refused('native_live_maintenance_artifact_pin')

    def test_the_identity_bytes_and_the_binding_must_be_unchanged(self):
        generation = self.install()
        self.write(generation / 'runtime.json', N._json(self.identity()) + b'\n')
        self.refused('native_live_maintenance_artifact_pin')
        self.install()
        self.write(self.base / 'input/binding.json', N._json(dict(self.record, run_id='live-' + '9' * 32)))
        self.refused('native_live_maintenance_artifact_pin')
        self.write(self.base / 'input/binding.json', json.dumps(self.record, indent=1).encode())
        self.refused('native_live_maintenance_artifact_pin')

    def test_a_generation_built_for_another_binding_is_refused(self):
        self.binding = N._json(dict(self.record, run_id='live-' + '9' * 32))
        self.write(self.base / 'input/binding.json', self.binding)
        self.install()
        self.refused('native_live_maintenance_artifact_pin')

    def test_each_returned_artifact_must_be_world_readable(self):
        generation = self.install()
        for path in (generation / 'runtime.json', self.worker(generation), self.release / BOOT):
            with self.subTest(path=path.name):
                os.chmod(path, 0o640)
                self.refused('native_live_maintenance_worker_read_required')
                os.chmod(path, 0o644)
        self.assertIsNotNone(self.artifacts())

    def test_the_bootstrap_release_pin(self):
        self.install()
        pins = {BOOT: N.sha256(self.boot), WIRE: N.sha256(self.new_wire)}
        self.manifest({'files': dict(pins, **{BOOT: {'sha256': pins[BOOT], 'bytes': len(self.boot)}})})
        self.assertIsNotNone(self.artifacts())
        self.manifest({'file_sha256': pins})
        self.assertIsNotNone(self.artifacts())
        for manifest in ({'files': dict(pins, **{BOOT: '9' * 64})},
                         {'files': dict(pins, **{BOOT: {'sha256': pins[BOOT], 'bytes': len(self.boot) + 1}})},
                         {'files': {WIRE: pins[WIRE]}}, {'files': list(pins)}, {}, {'files': {}, 'file_sha256': pins}):
            with self.subTest(manifest=manifest):
                self.manifest(manifest)
                self.refused('native_live_maintenance_bootstrap_pin')


class EntrySwitch(Generation):
    def test_the_switch_must_stay_closed_and_manage_existing(self):
        for change in (dict(enabled=True), dict(manage_existing=False), dict(schema_version=2), dict(source_commit='d' * 40),
                       dict(run_id='live-' + '9' * 32), dict(package_sha256='9' * 64), dict(extra=1)):
            with self.subTest(change=change):
                saved, self.switch = self.switch, dict(self.switch, **change)
                self.install()
                self.switch = saved
                self.refused('native_live_maintenance_entries_closed')

    def test_the_switch_bytes_are_pinned_by_the_identity(self):
        generation = self.install()
        self.write(generation / 'owner_live_switch.json', json.dumps(self.switch, indent=1).encode())
        self.refused('native_live_maintenance_artifact_pin')


class Retirement(Maintenance):
    retirement = True

    def test_the_original_wire_and_profile_must_match_the_prepared_run(self):
        self.install()
        self.write(self.base / 'input/qf_daily_support' / WIRE, b'changed original wire\n')
        self.refused('native_live_retirement_original_wire')
        self.write(self.base / 'input/qf_daily_support' / WIRE, self.old_wire)
        self.refused('native_live_retirement_original_wire', dict(self.record, execution_profile={}))
        self.refused('native_live_retirement_original_wire', dict(self.record, daily_support_sha256={}))
        self.refused('native_live_retirement_original_wire',
                     {k: v for k, v in self.record.items() if k != 'daily_support_sha256'})

    def test_the_new_wire_must_match_its_release_pin(self):
        self.install()
        pins = {BOOT: N.sha256(self.boot), WIRE: N.sha256(self.new_wire)}
        self.manifest({'files': dict(pins, **{WIRE: {'sha256': pins[WIRE], 'bytes': len(self.new_wire)}})})
        self.assertIsNotNone(self.artifacts())
        for manifest in ({'files': dict(pins, **{WIRE: '9' * 64})},
                         {'files': dict(pins, **{WIRE: {'sha256': pins[WIRE], 'bytes': len(self.new_wire) - 1}})},
                         {'files': {BOOT: pins[BOOT]}}):
            with self.subTest(manifest=manifest):
                self.manifest(manifest)
                self.refused('native_live_retirement_wire_release_pin')

    def test_the_wire_reads_are_limited(self):
        self.write(self.release / WIRE, b'w' * 50001)
        self.new_wire = b'w' * 50001
        self.install()
        self.refused('native_read_changed_or_large')


if __name__ == '__main__':
    unittest.main()
