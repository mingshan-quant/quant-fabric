"""Freqtrade consumer live holdout originals: the custodied evaluation, freeze, native evaluation, diagnostics,
registration, cost model and historical exposure that an evaluated minimum receipt is checked against.  The custody
reader and protected reader are in-memory stand-ins; no account, venue, order, credential or real control file is
touched."""
import json
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from producer.contract_v1 import ContractError

RECEIPT = Path('/srv/qf-receipts/receipt.json')
ROOT = Path('/srv/qf-receipts/originals')
OWNER = 4321
PINS = {name: ch * 64 for name, ch in (('evaluation', 'a'), ('freeze', 'b'), ('native', 'c'), ('diagnostics', 'd'),
                                      ('model', 'e'), ('exposure', 'f'))}


class Originals(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = Path(folder.name)
        self.description = {'freeze_sha256': PINS['freeze'], 'raw_evaluation_sha256': PINS['native'],
                            'diagnostics_sha256': PINS['diagnostics'], 'exposure_sha256': PINS['exposure']}
        self.freeze = {'schema': 'qf.live.holdout-freeze.v1', 'cost_model_sha256': PINS['model']}
        self.store = {}
        self.registered = {ROOT / (PINS['freeze'] + '.registered.json'): b'registered'}
        self.log = []
        self.fill()
        for target, name, value in ((self.consumer, '_holdout_original', self.original),
                                    (native_prepare_profile, 'protected', self.protected)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fill(self):
        self.store.update({PINS['evaluation']: json.dumps(self.description).encode(),
                           PINS['freeze']: json.dumps(self.freeze).encode(), PINS['native']: b'native',
                           PINS['diagnostics']: b'diagnostics', PINS['model']: b'model', PINS['exposure']: b'exposure'})

    def original(self, root, owner, pin, maximum):
        # Same first check as the real custody reader: an absent or malformed digest is a binding error, and only a
        # well formed digest whose file is absent is a missing original.
        self.log.append(('original', root, owner, pin, maximum))
        if type(pin) is not str or not C.HEX.fullmatch(pin):
            raise ContractError('live_holdout_original_binding')
        if pin not in self.store:
            raise FileNotFoundError(pin)
        return self.store[pin]

    def protected(self, path, *, owner, maximum):
        self.log.append(('protected', Path(path), owner, maximum))
        if Path(path) not in self.registered:
            raise FileNotFoundError(path)
        return self.registered[Path(path)]

    def originals(self, kind=C.HOLDOUT, path=RECEIPT):
        return self.consumer._holdout_originals(path, OWNER, PINS['evaluation'], kind=kind)

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.originals(**kwargs)

    def test_the_originals_are_read_in_order_with_their_limits(self):
        originals, exposure = self.originals()
        self.assertEqual(originals, (self.store[PINS['freeze']], self.store[PINS['evaluation']], b'native',
                                     b'registered', b'model', b'diagnostics'))
        self.assertIsNone(exposure)
        self.assertEqual(self.log, [
            ('original', ROOT, OWNER, PINS['evaluation'], 50000), ('original', ROOT, OWNER, PINS['freeze'], 50000),
            ('original', ROOT, OWNER, PINS['native'], 1_000_000),
            ('original', ROOT, OWNER, PINS['diagnostics'], 1_000_000),
            ('protected', ROOT / (PINS['freeze'] + '.registered.json'), OWNER, 8192),
            ('original', ROOT, OWNER, PINS['model'], 50000)])

    def test_the_default_kind_is_the_holdout(self):
        self.consumer._holdout_originals(RECEIPT, OWNER, PINS['evaluation'])
        self.assertEqual(self.log[3][4], 1_000_000)

    def test_the_originals_sit_beside_the_receipt(self):
        other = Path('/srv/elsewhere/receipt.json')
        self.registered = {Path('/srv/elsewhere/originals') / (PINS['freeze'] + '.registered.json'): b'registered'}
        self.originals(path=other)
        self.assertEqual({event[1] for event in self.log if event[0] == 'original'}, {Path('/srv/elsewhere/originals')})

    def test_development_diagnostics_have_their_own_limit(self):
        self.originals(kind=C.DEVELOPMENT)
        self.assertEqual(self.log[3], ('original', ROOT, OWNER, PINS['diagnostics'], 6_000_000))
        self.assertEqual(C.DEVELOPMENT_DIAGNOSTIC_MAX, 6_000_000)

    def test_a_missing_evaluation_freeze_or_native_original(self):
        for name in ('evaluation', 'freeze', 'native'):
            with self.subTest(name=name):
                self.fill()
                del self.store[PINS[name]]
                self.refused('live_holdout_original_missing')

    def test_an_unnamed_freeze_or_native_original_is_a_binding_error_not_a_missing_file(self):
        base = dict(self.description)
        for key in ('freeze_sha256', 'raw_evaluation_sha256'):
            for value in (DELETE, 7, 'A' * 64, 'a' * 63):
                with self.subTest(key=key, value=value):
                    self.description = dict(base)
                    if value is DELETE:
                        del self.description[key]
                    else:
                        self.description[key] = value
                    self.fill()
                    self.refused('live_holdout_original_binding')
        self.description = base
        for key, name in (('freeze_sha256', 'freeze'), ('raw_evaluation_sha256', 'native')):
            with self.subTest(named_but_absent=key):
                self.fill()
                del self.store[PINS[name]]
                self.refused('live_holdout_original_missing')

    def test_the_evaluation_must_be_a_strict_json_object(self):
        for raw in (b'[]', b'"text"', b'1'):
            with self.subTest(raw=raw):
                self.store[PINS['evaluation']] = raw
                self.refused('live_holdout_original_binding')
                self.assertEqual(len(self.log), 1)
                self.log.clear()
        pin = json.dumps(PINS['freeze'])
        for raw in (('{"freeze_sha256": %s, "freeze_sha256": %s}' % (pin, pin)).encode(),
                    b'{"freeze_sha256": NaN}', b'{"freeze_sha256": null}'):
            with self.subTest(raw=raw):
                self.store[PINS['evaluation']] = raw
                with self.assertRaises(ContractError) as caught:
                    self.originals()
                self.assertNotRegex(str(caught.exception), '^live_holdout_')
                self.assertEqual(len(self.log), 1)
                self.log.clear()

    def test_custody_errors_are_not_hidden(self):
        def refuse(root, owner, pin, maximum):
            raise ContractError('live_holdout_custody')
        with mock.patch.object(self.consumer, '_holdout_original', refuse):
            self.refused('live_holdout_custody')

    def test_missing_diagnostics_have_their_own_reason(self):
        del self.store[PINS['diagnostics']]
        self.refused('live_holdout_diagnostic_original_missing')

    def test_unnamed_diagnostics_are_a_binding_error(self):
        del self.description['diagnostics_sha256']
        self.fill()
        self.refused('live_holdout_original_binding')
        self.assertNotIn(('protected', ROOT / (PINS['freeze'] + '.registered.json'), OWNER, 8192), self.log)

    def test_the_registration_is_required(self):
        self.registered = {}
        self.refused('live_holdout_registration_missing')
        self.assertNotIn(PINS['model'], [event[3] for event in self.log if event[0] == 'original'])

    def test_the_cost_model_is_named_by_the_freeze(self):
        del self.store[PINS['model']]
        self.refused('live_holdout_cost_model_missing')

    def test_a_freeze_without_a_cost_model_digest_is_a_binding_error(self):
        self.freeze = {'schema': 'qf.live.holdout-freeze.v1'}
        self.fill()
        self.refused('live_holdout_original_binding')

    def test_a_freeze_that_is_not_an_object_is_refused(self):
        self.store[PINS['freeze']] = b'["cost"]'
        self.refused('live_holdout_freeze_binding')

    def test_a_historical_freeze_reads_its_exposure(self):
        self.freeze['schema'] = 'qf.live.historical-holdout-freeze.v1'
        self.fill()
        originals, exposure = self.originals()
        self.assertEqual(exposure, b'exposure')
        self.assertEqual(self.log[-1], ('original', ROOT, OWNER, PINS['exposure'], 8192))
        self.assertEqual(originals[4], b'model')
        self.assertEqual(C.HISTORICAL_FREEZE, 'qf.live.historical-holdout-freeze.v1')

    def test_a_historical_freeze_needs_its_exposure(self):
        self.freeze['schema'] = 'qf.live.historical-holdout-freeze.v1'
        self.fill()
        del self.store[PINS['exposure']]
        self.refused('live_holdout_exposure_missing')
        del self.description['exposure_sha256']
        self.fill()
        self.log.clear()
        self.refused('live_holdout_exposure_missing')
        self.assertNotIn(None, [event[3] for event in self.log if event[0] == 'original'])

    def test_other_freezes_ignore_an_exposure_pin(self):
        for schema in ('qf.live.holdout-freeze.v1', 'qf.live.historical-holdout-freeze.v2'):
            with self.subTest(schema=schema):
                self.freeze['schema'] = schema
                self.fill()
                self.log.clear()
                self.assertIsNone(self.originals()[1])
                self.assertNotIn(PINS['exposure'], [event[3] for event in self.log])


class _Delete:
    def __repr__(self):
        return 'DELETE'


DELETE = _Delete()


if __name__ == '__main__':
    unittest.main()
