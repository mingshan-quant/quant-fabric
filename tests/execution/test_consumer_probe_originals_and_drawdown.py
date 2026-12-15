"""Consumer original-file custody, the return-probe drawdown binding, the probe package intake time and the
holdout cost-model lookup.  Every file read goes through a stand-in for the protected reader or real files in a
private temporary directory owned by the test user; nothing here reaches an account, venue, order or credential."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from executor import freqtrade_consumer as FC
from executor.freqtrade_consumer import Consumer
from producer.contract_v1 import ContractError, canonical, identity_hash

OWNER = os.getuid()


def hexpin(raw):
    return hashlib.sha256(raw).hexdigest()


def bare():
    return Consumer.__new__(Consumer)


class Reader:
    """Stand-in for the protected reader: returns fixed bytes per file name and records each call."""

    def __init__(self, files=None, error=None):
        self.files, self.error, self.calls = files or {}, error, []

    def __call__(self, path, *, owner, maximum):
        self.calls.append((Path(path), owner, maximum))
        if self.error is not None:
            raise self.error
        return self.files[Path(path).name]


class CustodiedOriginal(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = self.base / 'originals'
        self.root.mkdir(mode=0o700)
        os.chmod(self.root, 0o700)
        self.raw = b'{"original":"one"}'
        self.pin = hexpin(self.raw)

    def read(self, reader, *args, **kwargs):
        with mock.patch('executor.native_prepare_profile.protected', reader):
            return bare()._custodied_original(*args, **kwargs)

    def test_matching_original_is_returned_from_the_pinned_name_with_owner_and_limit(self):
        reader = Reader({self.pin + '.json': self.raw})
        got = self.read(reader, self.root, OWNER, self.pin, 1234, 'live_probe')
        self.assertIs(got, self.raw)
        self.assertEqual(reader.calls, [(self.root / (self.pin + '.json'), OWNER, 1234)])

    def test_suffix_names_the_file(self):
        reader = Reader({self.pin + '.owner.txt': self.raw})
        self.assertIs(self.read(reader, self.root, OWNER, self.pin, 9, 'live_probe', '.owner.txt'), self.raw)
        self.assertEqual(reader.calls[0][0].name, self.pin + '.owner.txt')

    def test_changed_bytes_are_refused_with_the_kind(self):
        reader = Reader({self.pin + '.json': self.raw + b' '})
        with self.assertRaisesRegex(ContractError, r'^live_probe_original_changed$'):
            self.read(reader, self.root, OWNER, self.pin, 1234, 'live_probe')

    def test_pin_must_be_a_lowercase_64_hex_string(self):
        for pin in (None, self.pin.encode(), self.pin.upper(), self.pin[:-1], self.pin + '0', self.pin + '\n',
                    ' ' + self.pin[1:], 'g' + self.pin[1:]):
            with self.subTest(pin=pin):
                reader = Reader({})
                with self.assertRaisesRegex(ContractError, r'^live_holdout_original_binding$'):
                    self.read(reader, self.root, OWNER, pin, 1234, 'live_holdout')
                self.assertEqual(reader.calls, [])

    def test_a_string_subclass_pin_is_refused(self):
        class Pin(str):
            pass
        reader = Reader({self.pin + '.json': self.raw})
        with self.assertRaisesRegex(ContractError, r'^k_original_binding$'):
            self.read(reader, self.root, OWNER, Pin(self.pin), 1, 'k')
        self.assertEqual(reader.calls, [])

    def test_owner_given_by_the_caller_is_passed_to_the_reader(self):
        class Root:
            def lstat(self):
                return SimpleNamespace(st_mode=0o040700, st_uid=4242)

            def resolve(self):
                return self

            def __truediv__(self, name):
                return Path('/custody') / name
        reader = Reader({self.pin + '.json': self.raw})
        self.assertIs(self.read(reader, Root(), 4242, self.pin, 3, 'k'), self.raw)
        self.assertEqual(reader.calls, [(Path('/custody') / (self.pin + '.json'), 4242, 3)])
        with self.assertRaisesRegex(ContractError, r'^k_original_directory$'):
            self.read(reader, Root(), OWNER, self.pin, 3, 'k')

    def test_pin_is_checked_before_the_directory(self):
        with self.assertRaisesRegex(ContractError, r'^k_original_binding$'):
            self.read(Reader({}), self.base / 'missing', OWNER, 'x', 1, 'k')

    def test_directory_must_be_a_private_directory_of_the_owner(self):
        cases = []
        plain = self.base / 'plain'
        plain.write_bytes(b'')
        cases.append(('file', plain, OWNER))
        cases.append(('other owner', self.root, OWNER + 1))
        group = self.base / 'group'
        group.mkdir()
        os.chmod(group, 0o720)
        cases.append(('group write', group, OWNER))
        world = self.base / 'world'
        world.mkdir()
        os.chmod(world, 0o702)
        cases.append(('world write', world, OWNER))
        link = self.base / 'link'
        link.symlink_to(self.root)
        cases.append(('symlink', link, OWNER))
        via = self.base / 'via'
        via.symlink_to(self.base)
        cases.append(('symlinked parent', via / 'originals', OWNER))
        cases.append(('relative', Path(os.path.relpath(self.root)), OWNER))
        for name, root, owner in cases:
            with self.subTest(name):
                reader = Reader({self.pin + '.json': self.raw})
                with self.assertRaisesRegex(ContractError, r'^k_original_directory$'):
                    self.read(reader, root, owner, self.pin, 1, 'k')
                self.assertEqual(reader.calls, [])

    def test_read_and_execute_bits_for_others_are_allowed(self):
        os.chmod(self.root, 0o755)
        reader = Reader({self.pin + '.json': self.raw})
        self.assertIs(self.read(reader, self.root, OWNER, self.pin, 5, 'k'), self.raw)

    def test_a_missing_directory_or_file_is_not_renamed(self):
        with self.assertRaises(FileNotFoundError):
            self.read(Reader({}), self.base / 'missing', OWNER, self.pin, 1, 'k')
        with self.assertRaises(FileNotFoundError):
            self.read(Reader(error=FileNotFoundError()), self.root, OWNER, self.pin, 1, 'k')

    def test_holdout_original_uses_the_holdout_kind_and_json_suffix(self):
        reader = Reader({self.pin + '.json': self.raw})
        with mock.patch('executor.native_prepare_profile.protected', reader):
            self.assertIs(bare()._holdout_original(self.root, OWNER, self.pin, 777), self.raw)
            self.assertEqual(reader.calls, [(self.root / (self.pin + '.json'), OWNER, 777)])
            with self.assertRaisesRegex(ContractError, r'^live_holdout_original_binding$'):
                bare()._holdout_original(self.root, OWNER, 'bad', 777)


class HoldoutModelOriginal(unittest.TestCase):
    def consumer(self, result=b'model', error=None):
        c = bare()
        c.calls = []

        def holdout(root, owner, pin, maximum):
            c.calls.append((root, owner, pin, maximum))
            if error is not None:
                raise error
            return result
        c._holdout_original = holdout
        return c

    def test_cost_model_pin_is_read_from_the_freeze(self):
        c = self.consumer()
        got = c._holdout_model_original('R', 7, json.dumps({'cost_model_sha256': 'abc'}).encode())
        self.assertEqual(got, b'model')
        self.assertEqual(c.calls, [('R', 7, 'abc', 50000)])

    def test_missing_pin_is_passed_on_as_none(self):
        c = self.consumer()
        c._holdout_model_original('R', 7, b'{}')
        self.assertEqual(c.calls, [('R', 7, None, 50000)])

    def test_freeze_must_be_an_object(self):
        for raw in (b'[]', b'"x"', b'1'):
            with self.subTest(raw=raw):
                c = self.consumer()
                with self.assertRaisesRegex(ContractError, r'^live_holdout_freeze_binding$'):
                    c._holdout_model_original('R', 7, raw)
                self.assertEqual(c.calls, [])

    def test_missing_cost_model_is_named(self):
        missing = FileNotFoundError('gone')
        c = self.consumer(error=missing)
        with self.assertRaisesRegex(ContractError, r'^live_holdout_cost_model_missing$') as caught:
            c._holdout_model_original('R', 7, b'{"cost_model_sha256":"abc"}')
        self.assertIs(caught.exception.__cause__, missing)

    def test_other_errors_pass_through(self):
        c = self.consumer(error=ContractError('live_holdout_original_changed'))
        with self.assertRaisesRegex(ContractError, r'^live_holdout_original_changed$'):
            c._holdout_model_original('R', 7, b'{"cost_model_sha256":"abc"}')
        with self.assertRaises(PermissionError):
            self.consumer(error=PermissionError())._holdout_model_original('R', 7, b'{"cost_model_sha256":"abc"}')


SCOPE = {'environment': 'testnet', 'exchange': 'venue', 'account_id': 'acct-1',
         'account_policy': {'drawdown_fraction': '0.2'}}
ACCOUNT = ['testnet', 'venue', 'acct-1']
SOURCE = '14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy'
PIN = 'a' * 64


def policy(**changes):
    value = {'schema_version': 2, 'capital_source': 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE',
             'drawdown_fraction': '0.25'}
    value.update(changes)
    return {k: v for k, v in value.items() if v is not None}


def bound_original(prior=None, **changes):
    prior = policy() if prior is None else prior
    value = {'source': SOURCE, 'account_scope_sha256': hashlib.sha256(canonical(ACCOUNT)).hexdigest(),
             'account_policy': prior, 'account_policy_sha256': hashlib.sha256(canonical(prior)).hexdigest()}
    value.update(changes)
    return value


def registered_original(**changes):
    value = {'account_scope': ACCOUNT, 'maximum_drawdown_source': 'existing_account_drawdown_fraction',
             'policy': policy()}
    value.update(changes)
    return value


def prereg(registered=None, promotion=True):
    result = {'promotion': {} if registered is None else {'drawdown_policy_sha256': registered}}
    if not promotion:
        result = {}
    return json.dumps({'result': result}).encode()


class ReturnProbeDrawdown(unittest.TestCase):
    def consumer(self, original=None, error=None, raw=None):
        c = bare()
        c.calls, c.owners = [], []
        c.db = SimpleNamespace(stat=lambda: SimpleNamespace(st_uid=4242))
        c._receipt_directory = lambda owner: c.owners.append(owner) or Path('/receipts')

        def custodied(root, owner, pin, maximum, kind):
            c.calls.append((root, owner, pin, maximum, kind))
            if error is not None:
                raise error
            return raw if raw is not None else json.dumps(original).encode()
        c._custodied_original = custodied
        return c

    def check(self, original, scope=SCOPE, pin=PIN, registered=None, **kwargs):
        c = self.consumer(original, **kwargs)
        return c, c._check_return_probe_drawdown(scope, pin, prereg(registered))

    def refused(self, reason, original, **kwargs):
        with self.assertRaisesRegex(ContractError, '^live_rule_probe_' + reason + '$'):
            self.check(original, **kwargs)

    def test_bound_account_policy_is_accepted_and_read_from_the_owner_originals(self):
        c, result = self.check(bound_original())
        self.assertIsNone(result)
        self.assertEqual(c.owners, [4242])
        self.assertEqual(c.calls, [(Path('/receipts/originals'), 4242, PIN, 50000, 'live_rule_probe_risk')])

    def test_missing_original_is_named_and_other_errors_pass(self):
        missing = FileNotFoundError('gone')
        with self.assertRaisesRegex(ContractError, '^live_rule_probe_risk_original_missing$') as caught:
            self.check(None, error=missing)
        self.assertIs(caught.exception.__cause__, missing)
        with self.assertRaises(PermissionError):
            self.check(None, error=PermissionError())
        with self.assertRaisesRegex(ContractError, '^live_probe_original_changed$'):
            self.check(None, error=ContractError('live_probe_original_changed'))

    def test_registration_must_name_this_pin_when_it_names_one(self):
        self.check(bound_original(), registered=PIN)
        self.refused('risk_registration', bound_original(), registered='b' * 64)
        with self.assertRaises(KeyError):
            c = self.consumer(bound_original())
            c._check_return_probe_drawdown(SCOPE, PIN, prereg(promotion=False))

    def test_original_must_be_an_object(self):
        for raw in (b'[]', b'"x"', b'["account_policy"]'):
            for registered in (None, PIN):
                with self.subTest(raw=raw, registered=registered):
                    self.refused('risk_account_binding', None, raw=raw, registered=registered)

    def test_bound_policy_must_name_the_consumer_source_scope_and_policy_digest(self):
        prior = policy()
        cases = {
            'source': bound_original(source=SOURCE + 'x'),
            'no source': {k: v for k, v in bound_original().items() if k != 'source'},
            'scope digest': bound_original(account_scope_sha256=hashlib.sha256(
                canonical(['testnet', 'acct-1', 'venue'])).hexdigest()),
            'policy digest': bound_original(account_policy_sha256=hashlib.sha256(
                canonical(policy(drawdown_fraction='0.3'))).hexdigest()),
            'policy not object': bound_original(prior=['x'], account_policy_sha256=hashlib.sha256(
                canonical(['x'])).hexdigest()),
        }
        self.assertEqual(bound_original(prior)['account_policy'], prior)
        for name, original in cases.items():
            with self.subTest(name):
                self.refused('risk_account_binding', original)

    def test_bound_policy_needs_no_registration(self):
        self.check(bound_original(), registered=None)

    def test_registered_threshold_must_match_the_pin_scope_and_purpose(self):
        self.check(registered_original(), registered=PIN)
        cases = {
            'not registered': (registered_original(), None),
            'scope order': (registered_original(account_scope=['venue', 'testnet', 'acct-1']), PIN),
            'scope tuple text': (registered_original(account_scope='testnet,venue,acct-1'), PIN),
            'purpose': (registered_original(maximum_drawdown_source='other'), PIN),
            'no purpose': ({k: v for k, v in registered_original().items()
                            if k != 'maximum_drawdown_source'}, PIN),
        }
        for name, (original, registered) in cases.items():
            with self.subTest(name):
                self.refused('risk_account_binding', original, registered=registered)

    def test_registered_threshold_may_be_the_policy_itself(self):
        original = dict(policy(), account_scope=ACCOUNT,
                        maximum_drawdown_source='existing_account_drawdown_fraction')
        self.check(original, registered=PIN)
        self.refused('drawdown_limit', dict(original, drawdown_fraction='0.1'), registered=PIN)

    def test_policy_schema_and_capital_source_are_required_on_both_paths(self):
        for prior in (policy(schema_version=1), policy(schema_version='2'), policy(schema_version=None),
                      policy(capital_source='ACCOUNT_EQUITY'), policy(capital_source=None)):
            with self.subTest(prior=prior):
                self.refused('risk_account_binding', bound_original(prior))
                self.refused('risk_account_binding', registered_original(policy=prior), registered=PIN)

    def test_fractions_must_be_decimal_strings(self):
        for prior in (policy(drawdown_fraction=None), policy(drawdown_fraction=1), policy(drawdown_fraction='x'),
                      policy(drawdown_fraction='NaN'), policy(drawdown_fraction='')):
            with self.subTest(prior=prior):
                self.refused('risk_fraction', bound_original(prior))
        for scope in ({k: v for k, v in SCOPE.items() if k != 'account_policy'},
                      dict(SCOPE, account_policy={}), dict(SCOPE, account_policy={'drawdown_fraction': 0})):
            with self.subTest(scope=scope):
                self.refused('risk_fraction', bound_original(), scope=scope)

    def test_admitted_fraction_must_be_positive_and_within_a_bound_below_one(self):
        cases = [('0.25', '0.25', True), ('0.25', '0.2500000001', False), ('0.25', '0.0000001', True),
                 ('0.25', '0', False), ('0.25', '-0.1', False), ('0.9999999', '0.5', True),
                 ('1', '0.5', False), ('1.5', '0.5', False), ('0', '0', False)]
        for bound, admitted, ok in cases:
            with self.subTest(bound=bound, admitted=admitted):
                scope = dict(SCOPE, account_policy={'drawdown_fraction': admitted})
                original = bound_original(policy(drawdown_fraction=bound))
                if ok:
                    self.check(original, scope=scope)
                else:
                    self.refused('drawdown_limit', original, scope=scope)


class _Intake:
    def __init__(self, path):
        self.path = path

    def connect(self):
        c = sqlite3.connect(self.path, factory=FC._ClosingConnection)
        return c


class ProbePackageTime(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, True)
        self.db = self.base / 'intake.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE packages(digest TEXT, receipt TEXT)')
            c.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, receipt TEXT, status TEXT, at TEXT)')
        self.manifest = {'generated_at': '2026-12-01T10:00:00Z', 'name': 'p'}
        self.consumer = bare()
        self.consumer.intake = _Intake(self.db)

    def add(self, *rows, digest=None):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO packages VALUES (?,?)', (digest or identity_hash(self.manifest), 'r1'))
            for row in rows:
                c.execute('INSERT INTO events(id, receipt, status, at) VALUES (?,?,?,?)', row)

    def at(self, manifest=None):
        return self.consumer._probe_package_time(manifest or self.manifest)

    def test_earlier_of_producer_clock_and_first_receipt(self):
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T11:00:00+00:00'))
        self.assertEqual(self.at().isoformat(), '2026-12-01T10:00:00+00:00')
        self.setUp()
        self.manifest['generated_at'] = '2026-12-01T11:00:01Z'
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T11:00:00+00:00'))
        self.assertEqual(self.at().isoformat(), '2026-12-01T11:00:00+00:00')

    def test_first_received_event_by_id_wins_even_if_a_later_one_is_earlier(self):
        self.manifest['generated_at'] = '2026-12-02T00:00:00Z'
        self.add((5, 'r1', 'RECEIVED', '2026-12-01T09:00:00+00:00'),
                 (3, 'r1', 'RECEIVED', '2026-12-01T09:30:00+00:00'),
                 (9, 'r1', 'RECEIVED', '2026-12-01T08:00:00+00:00'))
        self.assertEqual(self.at().isoformat(), '2026-12-01T09:30:00+00:00')

    def test_other_statuses_receipts_and_packages_are_ignored(self):
        self.manifest['generated_at'] = '2026-12-02T00:00:00Z'
        self.add((1, 'r1', 'REJECTED', '2026-12-01T01:00:00+00:00'),
                 (2, 'r2', 'RECEIVED', '2026-12-01T02:00:00+00:00'),
                 (3, 'r1', 'received', '2026-12-01T03:00:00+00:00'),
                 (4, 'r1', 'RECEIVED', '2026-12-01T04:00:00+00:00'))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO packages VALUES (?,?)', ('0' * 64, 'r2'))
        self.assertEqual(self.at().isoformat(), '2026-12-01T04:00:00+00:00')

    def test_offset_time_is_compared_as_an_instant(self):
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T18:30:00+09:00'))
        got = self.at()
        self.assertEqual(got.isoformat(), '2026-12-01T18:30:00+09:00')
        self.assertEqual(got.timestamp(), 1796117400)

    def test_signature_is_not_part_of_the_package_digest(self):
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T08:00:00+00:00'))
        signed = dict(self.manifest, signature='00')
        self.assertEqual(self.at(signed).isoformat(), '2026-12-01T08:00:00+00:00')

    def test_package_never_received_is_refused(self):
        for rows in ((), ((1, 'r1', 'REJECTED', '2026-12-01T08:00:00+00:00'),)):
            with self.subTest(rows=rows):
                self.setUp()
                self.add(*rows)
                with self.assertRaisesRegex(ContractError, '^live_probe_original_intake_time$'):
                    self.at()
        self.setUp()
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T08:00:00+00:00'), digest='f' * 64)
        with self.assertRaisesRegex(ContractError, '^live_probe_original_intake_time$'):
            self.at()

    def test_receipt_time_without_offset_is_refused(self):
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T08:00:00'))
        with self.assertRaisesRegex(ContractError, '^live_probe_original_intake_time$'):
            self.at()

    def test_producer_clock_must_be_utc_z(self):
        self.manifest['generated_at'] = '2026-12-01T07:00:00+00:00'
        self.add((1, 'r1', 'RECEIVED', '2026-12-01T08:00:00+00:00'))
        with self.assertRaisesRegex(ContractError, '^utc_z_required$'):
            self.at()


if __name__ == '__main__':
    unittest.main()
