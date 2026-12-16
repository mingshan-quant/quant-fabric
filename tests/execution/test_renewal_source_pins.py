"""Native renewal source pins: the retained-originals store is read only from a private physical directory, and its
source_pins.json must be a strict JSON object with exactly schema_version 1 and two lowercase SHA-256 pins.  A caller
may also require one observer pin.  A bundle path is the store root joined with the export's own lowercase SHA-256, and
only for an export built by the pinned trainer source.  Real files in a temporary folder only; no process, account,
venue or order is touched."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from executor import native_renewal_custody as N
from producer.contract_v1 import ContractError

TRAINER = 'freqai/QFMultiTargetRegressor.py'
PINS = dict(schema_version=1, observer_source_sha256='1' * 64, trainer_source_sha256='2' * 64)


class Store(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name).resolve()
        self.owner = os.geteuid()
        self.root = self.directory / 'native_fit_originals'
        self.root.mkdir(mode=0o700)
        os.chmod(self.root, 0o700)
        self.write(PINS)

    def write(self, value=None, raw=None):
        path = self.root / 'source_pins.json'
        if path.exists():
            os.chmod(path, 0o600)
            path.unlink()
        path.write_bytes(raw if raw is not None else json.dumps(value).encode())
        os.chmod(path, 0o600)

    def store(self, observer_pin=None, directory=None):
        return N._store(self.directory if directory is None else directory, self.owner, observer_pin)

    def refused(self, reason='live_renewal_training_source_pins', **kw):
        with self.assertRaises(ContractError) as caught:
            self.store(**kw)
        self.assertEqual(str(caught.exception), reason)

    def test_valid_pins_return_the_store_root_and_the_pins(self):
        root, pins = self.store()
        self.assertEqual(root, self.directory / 'native_fit_originals')
        self.assertEqual(pins, PINS)
        self.assertIs(type(pins['schema_version']), int)

    def test_a_string_directory_is_accepted(self):
        root, pins = self.store(directory=str(self.directory))
        self.assertEqual((root, pins), (self.directory / 'native_fit_originals', PINS))

    def test_a_matching_observer_pin_is_accepted(self):
        self.assertEqual(self.store(observer_pin='1' * 64)[1], PINS)

    def test_a_different_observer_pin_is_refused(self):
        for pin in ('3' * 64, '2' * 64, '1' * 63, '', 'A' * 64):
            with self.subTest(pin=pin):
                self.refused(observer_pin=pin)

    def test_no_observer_pin_accepts_any_well_formed_observer(self):
        self.write(dict(PINS, observer_source_sha256='f' * 64))
        self.assertEqual(self.store()[1]['observer_source_sha256'], 'f' * 64)
        self.refused(observer_pin='1' * 64)

    def test_the_observer_pin_never_stands_for_the_trainer_pin(self):
        self.write(dict(PINS, trainer_source_sha256='1' * 64))
        self.assertEqual(self.store(observer_pin='1' * 64)[1]['trainer_source_sha256'], '1' * 64)
        self.write(dict(PINS, observer_source_sha256='2' * 64))
        self.refused(observer_pin='1' * 64)

    def test_pins_must_be_an_object_with_exactly_the_three_keys(self):
        for value in ([], ['schema_version'], 'pins', 1,
                      {k: v for k, v in PINS.items() if k != 'trainer_source_sha256'},
                      {k: v for k, v in PINS.items() if k != 'observer_source_sha256'},
                      {k: v for k, v in PINS.items() if k != 'schema_version'},
                      dict(PINS, extra='x'), dict(PINS, strategy_source_sha256='3' * 64), {}):
            with self.subTest(value=value):
                self.write(value)
                self.refused()

    def test_schema_version_must_be_the_integer_one(self):
        for version in (2, 0, -1, True, False, '1', [1]):
            with self.subTest(version=version):
                self.write(dict(PINS, schema_version=version))
                self.refused()

    def test_each_source_pin_must_be_64_lowercase_hex(self):
        for key in ('observer_source_sha256', 'trainer_source_sha256'):
            for value in ('A' * 64, 'a' * 63, 'a' * 65, 'g' * 64, '', 1, ['a' * 64], 'a' * 63 + ' ',
                          ' ' + 'a' * 63, 'a' * 64 + '\n'):
                with self.subTest(key=key, value=value):
                    self.write(dict(PINS, **{key: value}))
                    self.refused()

    def test_pins_reject_duplicate_keys_and_numbers_outside_the_strict_subset(self):
        body = '{"schema_version":1,"observer_source_sha256":"%s","trainer_source_sha256":"%s"' % ('1' * 64, '2' * 64)
        self.write(raw=(body + ',"schema_version":1}').encode())
        self.refused('duplicate_key')
        self.write(raw=body.replace('"schema_version":1', '"schema_version":1.0').encode() + b'}')
        self.refused('float_or_constant_forbidden')

    def test_a_null_anywhere_is_refused_by_the_strict_reader(self):
        for value in (None, dict(PINS, schema_version=None), dict(PINS, trainer_source_sha256=None)):
            with self.subTest(value=value):
                self.write(value)
                self.refused('unsupported_json_value')

    def test_the_pins_file_is_bound_to_2048_bytes(self):
        body = json.dumps(PINS, separators=(',', ':'))
        exact = body[:-1] + ' ' * (2048 - len(body)) + '}'
        self.assertEqual(len(exact), 2048)
        self.write(raw=exact.encode())
        self.assertEqual(self.store()[1], PINS)
        self.write(raw=(body[:-1] + ' ' * (2049 - len(body)) + '}').encode())
        self.refused('native_profile_protected_source')

    def test_the_pins_file_must_be_a_private_file(self):
        os.chmod(self.root / 'source_pins.json', 0o620)
        self.refused('native_profile_protected_source')
        os.chmod(self.root / 'source_pins.json', 0o600)
        with self.assertRaises(ContractError) as caught:
            N._store(self.directory, self.owner + 1)
        self.assertEqual(str(caught.exception), 'live_renewal_original_custody')

    def test_the_store_directory_must_be_private(self):
        os.chmod(self.root, 0o720)
        self.refused('live_renewal_original_custody')
        os.chmod(self.root, 0o700)
        self.assertEqual(self.store()[1], PINS)

    def test_a_missing_store_or_pins_file_stays_file_not_found(self):
        (self.root / 'source_pins.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.store()
        empty = self.directory / 'other'
        empty.mkdir(mode=0o700)
        with self.assertRaises(FileNotFoundError):
            self.store(directory=empty)


class Bundle(unittest.TestCase):
    root = Path('/store/native_fit_originals')

    def export(self, pin='e' * 64, trainer='2' * 64):
        return {'export_sha256': pin, 'sources': {TRAINER: trainer}}

    def test_the_bundle_is_the_root_joined_with_the_export_pin(self):
        for pin in ('e' * 64, '0123456789abcdef' * 4):
            with self.subTest(pin=pin):
                self.assertEqual(N._bundle(self.root, self.export(pin), PINS), self.root / pin)

    def test_the_export_pin_must_be_64_lowercase_hex(self):
        for pin in ('E' * 64, 'e' * 63, 'e' * 65, 'g' * 64, '', '../' + 'e' * 61, 'e' * 64 + '\n', 'e' * 63 + '/'):
            with self.subTest(pin=pin):
                with self.assertRaises(ContractError) as caught:
                    N._bundle(self.root, self.export(pin), PINS)
                self.assertEqual(str(caught.exception), 'live_renewal_training_source_pins')

    def test_the_export_must_come_from_the_pinned_trainer_source(self):
        for trainer in ('1' * 64, '2' * 63, '2' * 64 + ' ', None, 'b' * 64):
            with self.subTest(trainer=trainer):
                with self.assertRaises(ContractError) as caught:
                    N._bundle(self.root, self.export(trainer=trainer), PINS)
                self.assertEqual(str(caught.exception), 'live_renewal_training_source_pins')

    def test_the_trainer_check_uses_the_trainer_pin_not_the_observer_pin(self):
        pins = dict(PINS, observer_source_sha256='3' * 64)
        self.assertEqual(N._bundle(self.root, self.export(trainer='2' * 64), pins), self.root / ('e' * 64))
        with self.assertRaises(ContractError):
            N._bundle(self.root, self.export(trainer='3' * 64), pins)

    def test_the_trainer_pin_under_another_source_name_is_not_enough(self):
        export = self.export(trainer='1' * 64)
        export['sources']['freqai/other.py'] = '2' * 64
        with self.assertRaises(ContractError):
            N._bundle(self.root, export, PINS)

    def test_other_sources_in_the_export_do_not_matter(self):
        export = self.export()
        export['sources'].update({'freqai/other.py': '9' * 64, 'strategy.py': 'x'})
        self.assertEqual(N._bundle(self.root, export, PINS), self.root / ('e' * 64))


if __name__ == '__main__':
    unittest.main()
