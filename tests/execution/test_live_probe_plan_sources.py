"""Freqtrade consumer probe plan sources: the custodied plan, its separately provisioned authority record, the owner
original, the preregistration and, for a v2 plan, the parent paper engine originals.  The custody reader, protected
reader, plan parser and paper engine check are in-memory stand-ins; no account, venue, order, credential or real
control file is touched."""
import copy
import json
import os
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from producer.contract_v1 import ContractError, sha256

RECEIPTS = Path('/srv/qf-receipts')
ROOT = RECEIPTS / 'originals'
LOCATOR = 'owner-notes/probe-authority-2026-12.txt'
PINS = {name: ch * 64 for name, ch in (('plan', 'a'), ('source', 'b'), ('prereg', 'c'), ('freeze', 'd'),
                                      ('config', 'e'))}
AUTHORITY_PATH = ROOT / (sha256(LOCATOR.encode()) + '.probe-authority.json')


class ProbePlanSources(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.db = Path(folder.name) / 'consumer.sqlite3'
        self.consumer.db.write_bytes(b'')
        self.owner = os.stat(self.consumer.db).st_uid
        self.plan = {'schema': 'qf.live.cost-probe-plan.v1', 'authorization_source': LOCATOR,
                     'prereg_sha256': PINS['prereg']}
        self.scope = {'schema': 'qf.live.probe-authority.v1', 'source': LOCATOR, 'source_sha256': PINS['source'],
                      'purpose': C.PROBE, 'entry_sizing': 'VENUE_MINIMUM'}
        self.row = {'result': {'parent_paper': {'freeze_sha256': PINS['freeze'], 'config_sha256': PINS['config']}}}
        self.store = {(PINS['plan'], '.json'): b'plan-bytes', (PINS['source'], '.owner.txt'): b'owner approves\n',
                      (PINS['freeze'], '.json'): b'{"freeze": 0.5}', (PINS['config'], '.json'): b'{"config": 1}'}
        self.authority = None
        self.prereg = None
        self.log = []
        for target, name, value in ((self.consumer, '_receipt_directory', self.directory),
                                    (self.consumer, '_custodied_original', self.original),
                                    (native_prepare_profile, 'protected', self.protected),
                                    (C, 'probe_plan', self.parse),
                                    (C, 'verify_probe_paper_engine', self.engine)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def directory(self, owner):
        self.log.append(('directory', owner))
        return RECEIPTS

    def original(self, root, owner, pin, maximum, kind, suffix='.json'):
        self.log.append(('original', root, owner, pin, maximum, kind, suffix))
        if pin == PINS['prereg']:
            return json.dumps(self.row).encode() if self.prereg is None else self.prereg
        if (pin, suffix) not in self.store:
            raise FileNotFoundError(pin)
        return self.store[(pin, suffix)]

    def protected(self, path, *, owner, maximum):
        self.log.append(('protected', Path(path), owner, maximum))
        if Path(path) != AUTHORITY_PATH:
            raise FileNotFoundError(path)
        return self.authority if self.authority is not None else json.dumps(self.scope).encode()

    def parse(self, raw):
        # A fresh copy each time, so a change the code makes to the parsed plan cannot also change the expectation.
        self.log.append(('parse', raw))
        return copy.deepcopy(self.plan)

    def engine(self, plan, row, freeze, config):
        self.log.append(('engine', copy.deepcopy(plan), copy.deepcopy(row), copy.deepcopy(freeze), copy.deepcopy(config)))

    def sources(self):
        return self.consumer._probe_plan_sources(PINS['plan'])

    def refused(self, reason):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.sources()

    def test_a_v1_plan_reads_plan_authority_owner_and_prereg(self):
        result = self.sources()
        authority = json.dumps(self.scope).encode()
        self.assertEqual(result, (ROOT, self.owner, self.plan, json.dumps(self.row).encode(), sha256(authority)))
        self.assertEqual(self.log, [
            ('directory', self.owner),
            ('original', ROOT, self.owner, PINS['plan'], 50000, 'live_probe', '.json'),
            ('parse', b'plan-bytes'),
            ('protected', AUTHORITY_PATH, self.owner, 8192),
            ('original', ROOT, self.owner, PINS['source'], 200000, 'live_probe', '.owner.txt'),
            ('original', ROOT, self.owner, PINS['prereg'], 50000, 'live_probe', '.json')])

    def test_the_owner_is_the_database_owner(self):
        with mock.patch.object(Path, 'stat', lambda path: os.stat_result((0o100600, 0, 0, 1, 7321, 0, 0, 0, 0, 0))):
            root, owner, *_ = self.sources()
        self.assertEqual((root, owner), (ROOT, 7321))
        self.assertTrue(all(entry[2] == 7321 for entry in self.log if entry[0] in ('original', 'protected')))

    def test_the_authority_is_named_by_the_hash_of_its_locator(self):
        self.plan['authorization_source'] = 'other/locator.txt'
        with self.assertRaises(FileNotFoundError):
            self.sources()
        self.assertEqual(self.log[-1][1], ROOT / (sha256(b'other/locator.txt') + '.probe-authority.json'))

    def test_the_authority_must_be_exactly_scoped(self):
        cases = [('extra', dict(self.scope, note='x')), ('missing', {k: v for k, v in self.scope.items()
                                                                     if k != 'entry_sizing'}),
                 ('schema', dict(self.scope, schema='qf.live.probe-authority.v2')),
                 ('source', dict(self.scope, source='other/locator.txt')),
                 ('purpose', dict(self.scope, purpose=C.HOLDOUT)),
                 ('sizing', dict(self.scope, entry_sizing='FIXED_NOTIONAL'))]
        for name, scope in cases:
            with self.subTest(name=name):
                self.authority = json.dumps(scope).encode()
                self.log.clear()
                self.refused('live_probe_authority_scope')
                self.assertEqual(self.log[-1][0], 'protected')
        for raw in (b'[]', b'"scope"', b'1'):
            with self.subTest(raw=raw):
                self.authority = raw
                self.refused('live_probe_authority_scope')

    def test_the_authority_must_be_strict_json(self):
        for raw in (json.dumps(dict(self.scope, purpose=0.5)).encode(),
                    json.dumps(self.scope).encode()[:-1] + b', "purpose": "x"}'):
            with self.subTest(raw=raw):
                self.authority = raw
                self.log.clear()
                with self.assertRaises(ContractError) as caught:
                    self.sources()
                self.assertNotEqual(str(caught.exception), 'live_probe_authority_scope')

    def test_a_missing_authority_or_plan_is_not_hidden(self):
        del self.store[(PINS['plan'], '.json')]
        with self.assertRaises(FileNotFoundError):
            self.sources()
        self.assertEqual([entry[0] for entry in self.log], ['directory', 'original'])

    def test_a_blank_owner_original_is_missing(self):
        for raw in (b'', b'  \n\t '):
            with self.subTest(raw=raw):
                self.store[(PINS['source'], '.owner.txt')] = raw
                self.log.clear()
                self.refused('live_probe_authority_missing')
                self.assertNotIn(PINS['prereg'], [entry[3] for entry in self.log if entry[0] == 'original'])
        self.store[(PINS['source'], '.owner.txt')] = b'x'
        self.assertEqual(len(self.sources()), 5)

    def test_the_owner_original_is_read_as_text(self):
        self.store[(PINS['source'], '.json')] = b'owner approves\n'
        del self.store[(PINS['source'], '.owner.txt')]
        with self.assertRaises(FileNotFoundError):
            self.sources()

    def test_a_v2_plan_checks_the_parent_paper_engine(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        result = self.sources()
        self.assertEqual(result[3], json.dumps(self.row).encode())
        self.assertEqual(self.log[-3:], [
            ('original', ROOT, self.owner, PINS['freeze'], 50000, 'live_probe', '.json'),
            ('original', ROOT, self.owner, PINS['config'], 50000, 'live_probe', '.json'),
            ('engine', self.plan, self.row, {'freeze': 0.5}, {'config': 1})])

    def test_only_a_v2_plan_reads_the_paper(self):
        for schema in ('qf.live.cost-probe-plan.v1', 'qf.live.cost-probe-plan.v3', 'qf.live.cost-probe-plan.V2'):
            with self.subTest(schema=schema):
                self.plan['schema'] = schema
                self.log.clear()
                self.sources()
                self.assertNotIn('engine', [entry[0] for entry in self.log])
                self.assertNotIn(PINS['freeze'], [entry[3] for entry in self.log if entry[0] == 'original'])

    def test_a_v2_prereg_must_not_repeat_a_key(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        self.prereg = json.dumps(self.row).encode()[:-1] + b', "result": {}}'
        self.refused('duplicate_data_key')
        self.assertNotIn('engine', [entry[0] for entry in self.log])

    def test_a_malformed_v2_prereg_is_a_paper_engine_refusal(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        for row in ({}, {'result': {}}, {'result': []}, {'result': {'parent_paper': 'x'}},
                    {'result': {'parent_paper': {'config_sha256': PINS['config']}}},
                    {'result': {'parent_paper': {'freeze_sha256': PINS['freeze']}}}, []):
            with self.subTest(row=row):
                self.row = row
                self.log.clear()
                self.refused('live_probe_paper_engine_original')
                self.assertNotIn('engine', [entry[0] for entry in self.log])

    def test_paper_engine_errors_are_wrapped_only_when_structural(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        for error in (KeyError('k'), TypeError('t'), AttributeError('a')):
            with self.subTest(error=error), mock.patch.object(C, 'verify_probe_paper_engine',
                                                              mock.Mock(side_effect=error)):
                with self.assertRaises(ContractError) as caught:
                    self.sources()
                self.assertEqual(str(caught.exception), 'live_probe_paper_engine_original')
                self.assertIs(caught.exception.__cause__, error)
        for error in (ContractError('engine_mismatch'), ValueError('v'), FileNotFoundError('f')):
            with self.subTest(error=error), mock.patch.object(C, 'verify_probe_paper_engine',
                                                              mock.Mock(side_effect=error)):
                with self.assertRaises(type(error)) as caught:
                    self.sources()
                self.assertIs(caught.exception, error)

    def test_a_missing_paper_original_is_not_hidden(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        del self.store[(PINS['config'], '.json')]
        with self.assertRaises(FileNotFoundError):
            self.sources()

    def test_the_paper_originals_may_hold_real_numbers_but_no_duplicates(self):
        self.plan['schema'] = 'qf.live.cost-probe-plan.v2'
        self.store[(PINS['freeze'], '.json')] = b'{"a": 1, "a": 2}'
        self.refused('duplicate_data_key')
        self.store[(PINS['freeze'], '.json')] = b'{"freeze": 0.5}'
        self.row = {'result': {'parent_paper': {'freeze_sha256': PINS['freeze'], 'config_sha256': PINS['config']},
                               'score': 0.25}}
        self.assertEqual(self.sources()[3], json.dumps(self.row).encode())


if __name__ == '__main__':
    unittest.main()
