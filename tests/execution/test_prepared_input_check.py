"""Consumer prepared input check: the bytes a prepared run will execute (strategy, config, the official parameter
sidecar or the source frozen parameters and their validator) must still be the bytes the run record pins, and a run
record handed in must match the stored record exactly.  The native profile check and the frozen parameter projection
are stand-ins; everything else is a real Consumer over a temporary folder.  No container, venue or account is used."""
import hashlib
import json
import os
from pathlib import Path
from unittest import mock
import tempfile
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from executor.source_frozen_parameters import FrozenMetadataError

DIGEST = 'd' * 64


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Prepared(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = C.Consumer(None, Path(folder.name).resolve() / 'consumer')
        self.inp = self.consumer.directory / DIGEST / 'input'
        (self.inp / 'strategies').mkdir(parents=True)
        self.profiles = []
        self.projections = []
        self.frozen = {'param_id': 'p-1', 'fields': ['buy_rsi']}
        patcher = mock.patch.object(native_prepare_profile, 'check_profile', self.profile)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(C, 'projection', self.projection)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.files = {}
        self.put('strategies/strategy.py', b'class Probe:\n    pass\n')
        self.put('config.json', b'{"dry_run": true}')
        self.record = {'package_sha256': DIGEST, 'run_id': 'dry-' + 'a' * 32, 'strategy_class': 'Probe',
                       'strategy_sha256': self.files['strategies/strategy.py'],
                       'config_sha256': self.files['config.json'], 'params_mode': 'DEFAULTS',
                       'params_sha256': sha(b'{}')}

    def put(self, name, raw):
        path = self.inp / name
        if path.is_symlink() or path.exists():
            path.unlink()
        path.write_bytes(raw)
        self.files[name] = sha(raw)

    def profile(self, inp, record, *, owner):
        self.profiles.append((inp, record, owner))

    def projection(self, params, source, cls):
        self.projections.append((params, source, cls))
        if params == b'broken':
            raise FrozenMetadataError('stand_in_reason')
        return dict(self.frozen, source=source.decode(), cls=cls)

    def sidecar(self):
        self.put('strategies/strategy.json', b'{"strategy_name":"Probe","params":{"buy":{}}}')
        self.record.update(params_mode='OFFICIAL_SIDECAR', params_sha256=self.files['strategies/strategy.json'])

    def frozen_mode(self):
        self.put('params.json', b'{"param_id":"p-1"}')
        self.put('qf_source_frozen_params.py', b'# validator\n')
        self.record.update(params_mode=C.FROZEN_MODE, params_sha256=self.files['params.json'],
                           source_frozen_validator_sha256=self.files['qf_source_frozen_params.py'],
                           source_frozen_metadata=dict(self.frozen, source='class Probe:\n    pass\n', cls='Probe'))

    def check(self, record=None):
        return self.consumer._check_prepared(self.record if record is None else record)

    def refused(self, code, record=None):
        with self.assertRaises(C.ContractError) as caught:
            self.check(record)
        self.assertEqual(str(caught.exception), code)

    def store(self, record=None):
        record = self.record if record is None else record
        with self.consumer.connect() as c:
            c.execute('INSERT INTO runs VALUES (?,?,?,?,?)', (record['package_sha256'], record['run_id'], 'PREPARED',
                                                              '2026-12-16T00:00:00Z', json.dumps(record)))

    def test_unchanged_defaults_run_passes_and_profile_sees_the_input_and_owner(self):
        self.assertIsNone(self.check())
        self.assertEqual(self.profiles, [(self.inp, self.record, self.consumer.db.stat().st_uid)])
        self.assertIs(self.profiles[0][1], self.record)
        self.assertEqual(self.projections, [])

    def test_owner_is_the_consumer_database_owner(self):
        real = Path.stat

        def stat(path, *args, **kwargs):
            result = real(path, *args, **kwargs)
            if path == self.consumer.db:
                return os.stat_result((result.st_mode, result.st_ino, result.st_dev, result.st_nlink, 4321,
                                       result.st_gid, result.st_size, 0, 0, 0))
            return result
        with mock.patch.object(Path, 'stat', stat):
            self.check()
        self.assertEqual(self.profiles[0][2], 4321)

    def test_a_profile_refusal_stops_the_check(self):
        def refuse(inp, record, *, owner):
            raise C.ContractError('stand_in_profile')
        with mock.patch.object(native_prepare_profile, 'check_profile', refuse):
            self.refused('stand_in_profile')

    def test_profile_is_checked_before_the_input_bytes(self):
        def refuse(inp, record, *, owner):
            raise C.ContractError('stand_in_profile')
        self.put('config.json', b'changed')
        with mock.patch.object(native_prepare_profile, 'check_profile', refuse):
            self.refused('stand_in_profile')

    def test_strategy_and_config_bytes_must_match(self):
        for name in ('strategies/strategy.py', 'config.json'):
            with self.subTest(name=name):
                original = (self.inp / name).read_bytes()
                (self.inp / name).write_bytes(original + b' ')
                self.refused('prepared_input_changed')
                (self.inp / name).write_bytes(original)
                self.check()

    def test_strategy_and_config_must_be_plain_files(self):
        for name in ('strategies/strategy.py', 'config.json'):
            with self.subTest(name=name, kind='link'):
                path = self.inp / name
                original = path.read_bytes()
                path.unlink()
                (self.inp / 'copy').write_bytes(original)
                path.symlink_to(self.inp / 'copy')
                self.refused('prepared_input_changed')
                path.unlink()
                path.write_bytes(original)
            with self.subTest(name=name, kind='missing'):
                path.unlink()
                self.refused('prepared_input_changed')
                path.write_bytes(original)
            with self.subTest(name=name, kind='folder'):
                path.unlink()
                path.mkdir()
                self.refused('prepared_input_changed')
                path.rmdir()
                path.write_bytes(original)
        self.check()

    def test_defaults_run_must_not_have_a_sidecar(self):
        self.put('strategies/strategy.json', b'{}')
        self.refused('unexpected_parameter_sidecar')
        (self.inp / 'strategies/strategy.json').unlink()
        (self.inp / 'side').write_bytes(b'{}')
        (self.inp / 'strategies/strategy.json').symlink_to(self.inp / 'side')
        self.refused('unexpected_parameter_sidecar')
        (self.inp / 'strategies/strategy.json').unlink()
        (self.inp / 'strategies/strategy.json').mkdir()
        self.refused('unexpected_parameter_sidecar')
        (self.inp / 'strategies/strategy.json').rmdir()
        (self.inp / 'strategies/strategy.json').symlink_to(self.inp / 'nowhere')
        self.check()

    def test_frozen_run_must_not_have_a_sidecar(self):
        self.frozen_mode()
        self.put('strategies/strategy.json', b'{}')
        self.refused('unexpected_parameter_sidecar')

    def test_official_sidecar_bytes_must_match(self):
        self.sidecar()
        self.assertIsNone(self.check())
        self.put('strategies/strategy.json', b'{"strategy_name":"Probe","params":{"sell":{}}}')
        self.refused('prepared_parameters_changed')

    def test_official_sidecar_must_not_be_a_link(self):
        self.sidecar()
        raw = (self.inp / 'strategies/strategy.json').read_bytes()
        (self.inp / 'strategies/strategy.json').unlink()
        (self.inp / 'side').write_bytes(raw)
        (self.inp / 'strategies/strategy.json').symlink_to(self.inp / 'side')
        self.refused('prepared_parameters_changed')

    def test_official_sidecar_does_not_use_frozen_files(self):
        self.sidecar()
        self.put('params.json', b'other')
        self.check()
        self.assertEqual(self.projections, [])

    def test_frozen_run_passes_with_its_files_and_projection(self):
        self.frozen_mode()
        self.assertIsNone(self.check())
        self.assertEqual(self.projections, [(b'{"param_id":"p-1"}', b'class Probe:\n    pass\n', 'Probe')])

    def test_frozen_files_must_match_and_be_plain_files(self):
        for name in ('params.json', 'qf_source_frozen_params.py'):
            self.frozen_mode()
            path = self.inp / name
            original = path.read_bytes()
            with self.subTest(name=name, kind='changed'):
                path.write_bytes(original + b' ')
                self.refused('source_frozen_input_changed')
            with self.subTest(name=name, kind='missing'):
                path.unlink()
                self.refused('source_frozen_input_changed')
            with self.subTest(name=name, kind='link'):
                (self.inp / 'copy').write_bytes(original)
                path.symlink_to(self.inp / 'copy')
                self.refused('source_frozen_input_changed')
                path.unlink()
            with self.subTest(name=name, kind='folder'):
                path.mkdir()
                self.refused('source_frozen_input_changed')
                path.rmdir()
            path.write_bytes(original)
            self.check()
        self.assertEqual(len(self.projections), 2)

    def test_frozen_files_are_checked_before_projection(self):
        self.frozen_mode()
        self.put('qf_source_frozen_params.py', b'changed')
        self.refused('source_frozen_input_changed')
        self.assertEqual(self.projections, [])

    def test_projection_error_names_its_reason(self):
        self.frozen_mode()
        self.put('params.json', b'broken')
        self.record['params_sha256'] = self.files['params.json']
        with self.assertRaises(C.ContractError) as caught:
            self.check()
        self.assertEqual(str(caught.exception), 'source_frozen_stand_in_reason')
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)

    def test_projection_must_equal_the_bound_metadata(self):
        self.frozen_mode()
        self.record['source_frozen_metadata'] = dict(self.record['source_frozen_metadata'], fields=['other'])
        self.refused('source_frozen_binding_changed')
        self.frozen_mode()
        self.record['source_frozen_metadata'] = dict(self.record['source_frozen_metadata'], cls='Other')
        self.refused('source_frozen_binding_changed')

    def test_non_frozen_runs_skip_the_frozen_files(self):
        for mode in ('DEFAULTS', 'OTHER'):
            with self.subTest(mode=mode):
                self.record['params_mode'] = mode
                self.check()
        self.assertEqual(self.projections, [])

    def test_authoritative_returns_the_stored_record_after_checking_it(self):
        self.store()
        given = dict(self.record)
        found = self.consumer._authoritative(given)
        self.assertEqual(found, self.record)
        self.assertIsNot(found, given)
        self.assertEqual(self.profiles, [(self.inp, self.record, self.consumer.db.stat().st_uid)])
        self.assertIs(self.profiles[0][1], found)

    def test_authoritative_allows_only_resume_flags_beyond_the_stored_record(self):
        self.store()
        given = dict(self.record, resumed=True, new_entries_allowed=False)
        self.assertEqual(self.consumer._authoritative(given), self.record)
        for extra in ({'other': 1}, {'resumed': True, 'mode': 'LIVE'}):
            with self.subTest(extra=extra), self.assertRaises(C.ContractError) as caught:
                self.consumer._authoritative(dict(self.record, **extra))
            self.assertEqual(str(caught.exception), 'run_binding_changed')

    def test_authoritative_refuses_any_changed_or_missing_field(self):
        self.store()
        for key in sorted(self.record):
            if key == 'package_sha256':
                continue
            for given in (dict(self.record, **{key: 'other'}), {k: v for k, v in self.record.items() if k != key}):
                with self.subTest(key=key, missing=key not in given), self.assertRaises(C.ContractError) as caught:
                    self.consumer._authoritative(given)
                self.assertEqual(str(caught.exception), 'run_binding_changed')
        self.assertEqual(self.profiles, [])

    def test_authoritative_needs_a_stored_run(self):
        for given in (self.record, {k: v for k, v in self.record.items() if k != 'package_sha256'}):
            with self.subTest(keys=len(given)), self.assertRaises(C.ContractError) as caught:
                self.consumer._authoritative(given)
            self.assertEqual(str(caught.exception), 'run_not_prepared')
        self.store()
        with self.assertRaises(C.ContractError) as caught:
            self.consumer._authoritative(dict(self.record, package_sha256='e' * 64))
        self.assertEqual(str(caught.exception), 'run_not_prepared')

    def test_authoritative_checks_the_stored_files(self):
        self.store()
        self.put('config.json', b'changed')
        with self.assertRaises(C.ContractError) as caught:
            self.consumer._authoritative(dict(self.record))
        self.assertEqual(str(caught.exception), 'prepared_input_changed')


if __name__ == '__main__':
    unittest.main()
