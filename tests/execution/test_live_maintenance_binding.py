"""The sandbox's read of the Root-mounted live maintenance and retirement identity:
each protected input, each binding field, and the exit-only or retirement switch.
Throwaway files stand in for the read-only mounts; no engine, account or order.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_bootstrap as B


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def raw(value):
    return json.dumps(value, sort_keys=True).encode()


PROFILE = {'schema_version': 1, 'engine': {'freqtrade_version': '2026.11', 'platform': 'linux/amd64'},
           'readonly_runtime_mounts': []}
PROFILE_SHA = sha(json.dumps(PROFILE, sort_keys=True, separators=(',', ':')).encode())


class Fixture(unittest.TestCase):
    retirement = False

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.inputs, self.control = self.root / 'input', self.root / 'control'
        self.inputs.mkdir()
        self.control.mkdir()
        self.boot = self.root / 'bootstrap.py'
        self.write(self.boot, b'# fixed bootstrap bytes\n')
        self.binding = dict(mode='LIVE', run_id='live-' + 'a' * 32, package_sha256='b' * 64,
                            freqtrade_version_required='2026.11' if self.retirement else '2026.10',
                            account_execution_role='ORIGINAL_STRATEGY',
                            account_gate_scope={'source_commit': 'c' * 40})
        if self.retirement:
            self.binding.update(execution_profile=PROFILE, execution_profile_sha256=PROFILE_SHA)
        self.write(self.inputs / 'binding.json', raw(self.binding))
        self.switch = dict(schema_version=1, source_commit='c' * 40, run_id=self.binding['run_id'],
                           package_sha256=self.binding['package_sha256'], enabled=not self.retirement)
        if not self.retirement:
            self.switch.update(enabled=False, manage_existing=True)
        self.write(self.control / 'owner_live_switch.json', raw(self.switch))
        self.wire = self.inputs / 'qf_daily_support/executor/live_orders_v1.py'
        self.wire.parent.mkdir(parents=True)
        self.write(self.wire, b'# frozen order journal\n')
        self.identity_path = self.root / 'runtime.json'
        self.identity = self.expected_identity()
        self.write(self.identity_path, raw(self.identity))
        self.owner = os.getuid()
        self.writable = set()
        self.owner_mock = Mock(side_effect=lambda: self.owner)
        for target in (patch.object(B, '__file__', str(self.boot)),
                       patch.object(B, 'native_control_owner', self.owner_mock),
                       patch.object(B.os, 'statvfs', side_effect=lambda p: types.SimpleNamespace(
                           f_flag=0 if Path(p) in self.writable else os.ST_RDONLY))):
            target.start()
            self.addCleanup(target.stop)

    def write(self, path, data):
        if path.exists():
            path.chmod(0o644)
        path.write_bytes(data)
        path.chmod(0o444)

    def expected_identity(self):
        value = dict(schema=B.LIVE_RETIREMENT_RUNTIME_SCHEMA if self.retirement else B.LIVE_MAINTENANCE_SCHEMA,
                     original_binding_sha256=sha((self.inputs / 'binding.json').read_bytes()),
                     profile=PROFILE, profile_sha256=PROFILE_SHA, bootstrap_sha256=sha(self.boot.read_bytes()))
        if self.retirement:
            value['wire_sha256'] = sha(self.wire.read_bytes())
        else:
            value['entry_switch_sha256'] = sha((self.control / 'owner_live_switch.json').read_bytes())
        return value

    def read(self, binding=None):
        return B.live_maintenance_binding(binding or self.binding, self.inputs, self.control, self.identity_path)

    def refused(self, reason, binding=None):
        with self.assertRaises(RuntimeError) as caught:
            self.read(binding)
        self.assertEqual(str(caught.exception), reason)

    def with_identity(self, **changes):
        value = dict(self.identity, **changes)
        self.write(self.identity_path, raw(value))
        return value

    def with_switch(self, **changes):
        value = dict(self.switch, **changes)
        data = raw(value)
        self.write(self.control / 'owner_live_switch.json', data)
        if not self.retirement:
            self.with_identity(entry_switch_sha256=sha(data))
        return value


class Maintenance(Fixture):
    def test_absent_identity_means_no_maintenance_and_reads_nothing(self):
        self.identity_path.unlink()
        self.assertIsNone(self.read())
        self.owner_mock.assert_not_called()

    def test_accepts_the_bound_exit_only_identity(self):
        observed = self.read()
        self.assertEqual(observed, dict(self.identity, identity_sha256=sha(self.identity_path.read_bytes())))

    def test_identity_is_bound_to_the_original_live_writer(self):
        for binding in (dict(self.binding, mode='PAPER'), dict(self.binding, freqtrade_version_required='2026.11'),
                        dict(self.binding, account_execution_role='SHADOW'),
                        dict(self.binding, account_execution_role=None),
                        dict(self.binding, daily_config_sha256=None),
                        dict(self.binding, account_gate_scope={'source_commit': 'c' * 40,
                                                               'terminal_model_delete_v2': True})):
            with self.subTest(binding={k: v for k, v in binding.items() if self.binding.get(k) != v}):
                self.refused('native_live_maintenance_original_binding', binding)
        self.assertTrue(self.read(dict(self.binding, account_gate_scope={'source_commit': 'c' * 40,
                                                                         'terminal_model_delete_v2': False})))

    def test_identity_fields_and_hashes(self):
        cases = [dict(schema='native_live_maintenance_ft10_v1'), dict(bootstrap_sha256='0' * 64),
                 dict(original_binding_sha256='0' * 64), dict(extra=1)]
        for change in cases:
            with self.subTest(change=change):
                self.with_identity(**change)
                self.refused('native_live_maintenance_original_binding')
        missing = {k: v for k, v in self.identity.items() if k != 'bootstrap_sha256'}
        self.write(self.identity_path, raw(missing))
        self.refused('native_live_maintenance_original_binding')
        retired_key = {k: v for k, v in self.identity.items() if k != 'entry_switch_sha256'}
        self.write(self.identity_path, raw(dict(retired_key, wire_sha256='0' * 64)))
        self.refused('native_live_maintenance_original_binding')
        self.write(self.identity_path, b'[]')
        self.refused('native_live_maintenance_original_binding')

    def test_profile_pins_the_2026_11_amd64_engine(self):
        cases = [[], dict(PROFILE, extra=1), dict(PROFILE, schema_version=2), dict(PROFILE, engine='2026.11'),
                 dict(PROFILE, engine=dict(PROFILE['engine'], freqtrade_version='2026.10')),
                 dict(PROFILE, engine=dict(PROFILE['engine'], platform='linux/arm64'))]
        for profile in cases:
            with self.subTest(profile=profile):
                # The hash matches each changed profile, so only the field rule can refuse it.
                self.with_identity(profile=profile, profile_sha256=sha(
                    json.dumps(profile, sort_keys=True, separators=(',', ':')).encode()))
                self.refused('native_live_maintenance_profile_binding')
        self.with_identity(profile_sha256='0' * 64)
        self.refused('native_live_maintenance_profile_binding')

    def test_switch_is_this_runs_exit_only_switch(self):
        for change in (dict(schema_version=2), dict(source_commit='d' * 40), dict(run_id='live-' + 'e' * 32),
                       dict(package_sha256='f' * 64), dict(enabled=True), dict(enabled=None), dict(enabled=0),
                       dict(manage_existing=False), dict(manage_existing=1)):
            with self.subTest(change=change):
                self.with_switch(**change)
                self.refused('native_live_maintenance_exit_only_switch')
        self.with_switch()
        self.with_identity(entry_switch_sha256='0' * 64)
        self.refused('native_live_maintenance_exit_only_switch')


class ProtectedInputs(Fixture):
    def paths(self):
        return (self.identity_path, self.inputs / 'binding.json', self.control / 'owner_live_switch.json', self.boot)

    def test_each_input_must_be_a_root_owned_single_read_only_regular_file(self):
        for path in self.paths():
            original = path.read_bytes()
            for name, damage, undo in (
                    ('group writable', lambda: path.chmod(0o464), lambda: path.chmod(0o444)),
                    ('world writable', lambda: path.chmod(0o446), lambda: path.chmod(0o444)),
                    ('hard link', lambda: os.link(path, self.root / 'second'), lambda: (self.root / 'second').unlink()),
                    ('writable mount', lambda: self.writable.add(path), self.writable.clear),
                    ('empty', lambda: self.write(path, b''), lambda: self.write(path, original))):
                damage()
                with self.subTest(path=path.name, damage=name):
                    self.refused('native_live_maintenance_protected_input')
                undo()
            self.assertTrue(self.read())
            self.owner = os.getuid() + 1
            with self.subTest(path=path.name, damage='other owner'):
                self.refused('native_live_maintenance_protected_input')
            self.owner = os.getuid()

    def test_a_regular_file_reached_through_a_linked_directory_is_refused(self):
        (self.root / 'via').symlink_to(self.root, target_is_directory=True)
        self.identity_path = self.root / 'via' / 'runtime.json'
        self.refused('native_live_maintenance_protected_input')

    def test_symlink_and_directory_are_refused(self):
        real = self.root / 'real.json'
        self.write(real, self.identity_path.read_bytes())
        self.identity_path.chmod(0o644)
        self.identity_path.unlink()
        self.identity_path.symlink_to(real)
        self.refused('native_live_maintenance_protected_input')
        self.identity_path.unlink()
        self.identity_path.mkdir()
        self.refused('native_live_maintenance_protected_input')

    def test_size_limits(self):
        padded = raw(self.identity) + b' ' * (50000 - len(raw(self.identity)))
        self.write(self.identity_path, padded)
        self.assertTrue(self.read())
        self.write(self.identity_path, padded + b' ')
        self.refused('native_live_maintenance_protected_input')
        self.write(self.boot, b'#' * B.NATIVE_BOOTSTRAP_BYTES)
        self.with_identity(bootstrap_sha256=sha(self.boot.read_bytes()))
        self.assertTrue(self.read())
        self.write(self.boot, b'#' * (B.NATIVE_BOOTSTRAP_BYTES + 1))
        self.with_identity(bootstrap_sha256=sha(self.boot.read_bytes()))
        self.refused('native_live_maintenance_protected_input')


class Retirement(Fixture):
    retirement = True

    def test_accepts_either_switch_state_for_the_bound_wire(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                self.with_switch(enabled=enabled)
                self.assertEqual(self.read()['wire_sha256'], sha(self.wire.read_bytes()))
        self.assertTrue(self.read(dict(self.binding, account_gate_scope={'source_commit': 'c' * 40,
                                                                         'terminal_model_delete_v2': True})))

    def test_retirement_needs_the_2026_11_writer(self):
        self.refused('native_live_maintenance_original_binding', dict(self.binding, freqtrade_version_required='2026.10'))

    def test_retirement_binds_profile_and_wire(self):
        for binding in (dict(self.binding, execution_profile=dict(PROFILE, readonly_runtime_mounts=[['a', 'b']])),
                        dict(self.binding, execution_profile_sha256='0' * 64)):
            with self.subTest(binding=binding):
                self.refused('native_live_retirement_runtime_binding', binding)
        for enabled in (None, 1, 'true'):
            with self.subTest(enabled=enabled):
                self.with_switch(enabled=enabled)
                self.refused('native_live_retirement_runtime_binding')
        self.with_switch(enabled=True)
        self.with_identity(wire_sha256='0' * 64)
        self.refused('native_live_retirement_runtime_binding')

    def test_retirement_wire_is_a_protected_input(self):
        self.wire.chmod(0o664)
        self.refused('native_live_maintenance_protected_input')
        self.wire.chmod(0o444)
        self.wire.unlink()
        with self.assertRaises(FileNotFoundError):
            self.read()

    def test_switch_binding_applies_to_retirement_too(self):
        for change in (dict(schema_version=2), dict(run_id='live-' + 'e' * 32)):
            with self.subTest(change=change):
                self.with_switch(**change)
                self.refused('native_live_maintenance_exit_only_switch')


if __name__ == '__main__':
    unittest.main()
