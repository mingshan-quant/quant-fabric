"""Freqtrade consumer first entry publication: how a holdout, development or probe first entry receipt is built,
bound to an existing run and published once.  The package, profile, originals, decision, proof and receipt readers and
writers are in-memory stand-ins over a temporary run table; no account, venue, order, credential or real control file
is touched."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from unittest import mock
import unittest

from executor import engineering_source_v1
from executor import freqtrade_consumer as C
from executor import native_prepare_profile
from producer.contract_v1 import ContractError, canonical, sha256

DIGEST = 'a' * 64
PIN = 'b' * 64
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
EXPIRES = '2026-12-08T00:00:00Z'
EVIDENCE = json.dumps({'freqtrade_version': '2026.11', 'score': 0.5}).encode()


class PublishFirstEntry(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.consumer = object.__new__(C.Consumer)
        self.consumer.directory = Path(folder.name)
        self.consumer.db = Path(folder.name) / 'consumer.sqlite3'
        with closing_connection(self.consumer.db) as c:
            c.execute('CREATE TABLE runs (digest TEXT, record TEXT)')
        self.owner = os.stat(self.consumer.db).st_uid
        self.target = Path(folder.name) / 'live_entry_receipts' / (DIGEST + '.json')
        self.manifest = {'expires_at': EXPIRES, 'strategy_class': 'Minimum'}
        self.files = {'evidence.json': EVIDENCE}
        self.profile = {'native_profile_sha256': 'c' * 64, 'account_gate_scope': {'scope': 'gate'}}
        self.originals = ('freeze', 'evaluation', 'native', 'registration', 'model', 'diagnostics')
        self.exposure = None
        self.plan = {'experiment_id': 'probe-1', 'end': '2026-12-05T00:00:00Z'}
        self.probe = (self.plan, b'prereg', {'binding': 1})
        self.proof = {'receipt_sha256': 'd' * 64, 'admission': 1}
        self.saved = None
        self.publish_error = None
        self.log = []
        stand_ins = (
            (self.consumer, '_verified_package', self.verified_package),
            (self.consumer, '_candidate_profile', self.candidate_profile),
            (self.consumer, '_receipt_directory', lambda owner: self.log.append(('directory', owner))),
            (self.consumer, '_holdout_originals', self.holdout_originals),
            (self.consumer, '_bind_development_request', self.bind_development),
            (self.consumer, '_probe_originals', self.probe_originals),
            (self.consumer, '_bind_return_probe_drawdown', self.bind_probe),
            (self.consumer, '_probe_package_time', self.probe_time),
            (C, '_current_commission_policy', self.commission),
            (C, 'verified_holdout_decision', self.decision),
            (C, 'protected_first_entry', self.first_entry),
            (native_prepare_profile, 'execution_run_id', self.run_id),
            (native_prepare_profile, 'protected', self.protected),
            (engineering_source_v1, 'publish_nonce', self.publish))
        for target, name, value in stand_ins:
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def verified_package(self, digest, now):
        self.log.append(('package', digest, now))
        return self.manifest, self.files

    def run_id(self, digest, version, mode):
        self.log.append(('run_id', digest, version, mode))
        return 'run-' + version

    def candidate_profile(self, *args):
        self.log.append(('profile',) + args)
        return dict(self.profile), ['artifact']

    def commission(self, manifest, files, scope):
        self.log.append(('commission', manifest, files, scope))

    def holdout_originals(self, target, owner, pin, *, kind):
        self.log.append(('originals', target, owner, pin, kind))
        return self.originals, self.exposure

    def bind_development(self, *args):
        self.log.append(('development',) + args)

    def probe_originals(self, pin, now):
        self.log.append(('probe', pin, now))
        return self.probe

    def bind_probe(self, record, files, probe):
        self.log.append(('bind_probe', dict(record), files, probe))

    def probe_time(self, manifest):
        self.log.append(('signed_at', manifest))
        return 'signed-time'

    def decision(self, *args, **kwargs):
        self.log.append(('decision', args, kwargs))
        return {'decided': kwargs['kind']}

    def first_entry(self, raw, record, files, now, **inputs):
        self.log.append(('proof', raw, record, files, now, inputs))
        return self.proof

    def protected(self, path, *, owner, maximum):
        self.log.append(('read', Path(path), owner, maximum))
        if self.saved is None:
            raise FileNotFoundError(path)
        return self.saved

    def publish(self, path, raw):
        self.log.append(('publish', Path(path), raw))
        if self.publish_error is not None:
            raise self.publish_error
        self.saved = raw

    def publish_first(self, kind=C.HOLDOUT, digest=DIGEST, pin=PIN):
        return self.consumer._publish_live_first(digest, 'native-profile', NOW, kind, pin)

    def raw(self, kind=C.HOLDOUT, decision=None, valid_until=EXPIRES):
        return canonical(dict(schema_version=1, kind=kind, package_sha256=DIGEST, profile_sha256='c' * 64,
                              evidence_sha256=sha256(EVIDENCE), original_sha256=PIN, valid_until=valid_until,
                              decision={'decided': kind} if decision is None else decision))

    def names(self):
        return [entry[0] for entry in self.log]

    def existing_run(self, admission):
        with closing_connection(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES (?, ?)', (DIGEST, json.dumps({'live_entry_admission': admission})))

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.publish_first(**kwargs)

    def test_a_holdout_receipt_is_built_published_and_read_back(self):
        self.assertEqual(self.publish_first(), 'd' * 64)
        self.assertEqual(self.names(), ['package', 'run_id', 'profile', 'commission', 'directory', 'originals',
                                        'decision', 'proof', 'read', 'publish', 'read'])
        self.assertEqual(self.log[0], ('package', DIGEST, NOW))
        self.assertEqual(self.log[1], ('run_id', DIGEST, '2026.11', 'LIVE'))
        self.assertEqual(self.log[2], ('profile', DIGEST, self.manifest, self.files, 'native-profile', 'run-2026.11',
                                       'LIVE', '2026.11', NOW, None))
        self.assertEqual(self.log[3], ('commission', self.manifest, self.files, {'scope': 'gate'}))
        self.assertEqual(self.log[4], ('directory', self.owner))
        self.assertEqual(self.log[5], ('originals', self.target, self.owner, PIN, C.HOLDOUT))
        self.assertEqual(self.log[6], ('decision', self.originals + (self.files, NOW),
                                       {'strategy': 'Minimum', 'exposure_raw': None, 'kind': C.HOLDOUT}))
        raw = self.raw()
        self.assertEqual(self.log[7], ('proof', raw, dict(self.profile, package_sha256=DIGEST, expires_at=EXPIRES,
                                                          freqtrade_version_required='2026.11',
                                                          strategy_class='Minimum'),
                                       self.files, NOW, {'holdout': (self.originals, None)}))
        self.assertEqual(self.log[8:], [('read', self.target, self.owner, 8192), ('publish', self.target, raw),
                                        ('read', self.target, self.owner, 8192)])

    def test_the_default_receipt_path_is_used(self):
        self.publish_first()
        self.assertEqual(self.consumer.live_entry_receipt_path(DIGEST), self.target)

    def test_the_package_hash_is_checked_first(self):
        class Text(str):
            pass
        for digest in ('A' * 64, 'a' * 63, 'a' * 65, 'g' * 64, None, b'a' * 64, 'a' * 64 + '\n', Text('a' * 64),
                       int('1' * 64)):
            with self.subTest(digest=digest):
                self.refused('consumer_package_hash', digest=digest)
        self.assertEqual(self.log, [])

    def test_the_receipt_directory_must_belong_to_this_process(self):
        with mock.patch.object(C.os, 'geteuid', lambda: self.owner + 1):
            self.refused('live_entry_receipt_directory')
        self.assertNotIn('directory', self.names())
        self.assertNotIn('originals', self.names())

    def test_a_development_receipt_binds_its_request(self):
        self.exposure = b'exposure'
        self.publish_first(kind=C.DEVELOPMENT)
        self.assertEqual(self.log[self.names().index('originals')], ('originals', self.target, self.owner, PIN,
                                                                      C.DEVELOPMENT))
        self.assertIn(('development', self.target, self.owner, self.manifest, self.files, self.originals), self.log)
        self.assertLess(self.names().index('development'), self.names().index('decision'))
        self.assertEqual(self.log[self.names().index('decision')][2]['exposure_raw'], b'exposure')
        self.assertEqual(self.log[self.names().index('proof')][1], self.raw(kind=C.DEVELOPMENT))
        self.assertEqual(self.log[self.names().index('proof')][5], {'holdout': (self.originals, b'exposure')})

    def test_a_holdout_receipt_does_not_bind_a_development_request(self):
        self.publish_first()
        self.assertNotIn('development', self.names())
        self.assertNotIn('probe', self.names())

    def test_a_probe_receipt_reads_the_probe_and_ends_with_its_plan(self):
        self.publish_first(kind=C.PROBE)
        self.assertNotIn('originals', self.names())
        self.assertNotIn('decision', self.names())
        self.assertEqual(self.log[5], ('probe', PIN, NOW))
        record = dict(self.profile, package_sha256=DIGEST, expires_at=EXPIRES, freqtrade_version_required='2026.11',
                      strategy_class='Minimum')
        self.assertEqual(self.log[6], ('bind_probe', record, self.files, self.probe))
        proof = self.log[self.names().index('proof')]
        self.assertEqual(proof[1], self.raw(kind=C.PROBE, decision={'experiment_id': 'probe-1'},
                                            valid_until='2026-12-05T00:00:00Z'))
        self.assertEqual(proof[5], {'probe': self.probe, 'signed_at': 'signed-time'})
        self.assertIn(('signed_at', self.manifest), self.log)

    def test_a_probe_plan_ending_later_keeps_the_package_expiry(self):
        for end in ('2026-12-08T00:00:00Z', '2026-12-09T00:00:00Z'):
            with self.subTest(end=end):
                self.plan['end'] = end
                self.saved = None
                self.log.clear()
                self.publish_first(kind=C.PROBE)
                proof = self.log[self.names().index('proof')]
                self.assertEqual(json.loads(proof[1])['valid_until'], EXPIRES)

    def test_a_probe_plan_ending_at_the_package_expiry_keeps_the_package_text(self):
        self.plan['end'] = '2026-12-08T00:00:00.0Z'
        self.publish_first(kind=C.PROBE)
        proof = self.log[self.names().index('proof')]
        self.assertEqual(json.loads(proof[1])['valid_until'], EXPIRES)

    def test_a_bad_probe_end_is_refused(self):
        self.plan['end'] = '2026-12-05 00:00:00'
        self.refused('utc_z_required', kind=C.PROBE)

    def test_an_existing_receipt_is_not_published_again(self):
        self.saved = self.raw()
        self.assertEqual(self.publish_first(), 'd' * 64)
        self.assertNotIn('publish', self.names())
        self.assertEqual(self.names().count('read'), 1)

    def test_a_different_existing_receipt_conflicts(self):
        for kind, prefix in ((C.HOLDOUT, 'live_holdout'), (C.DEVELOPMENT, 'live_development'),
                             (C.PROBE, 'live_probe')):
            with self.subTest(kind=kind):
                self.saved = b'{"other": 1}'
                self.log.clear()
                self.refused(prefix + '_protected_receipt_conflict', kind=kind)
                self.assertNotIn('publish', self.names())

    def test_a_receipt_published_by_another_writer_is_read_back(self):
        self.publish_error = FileExistsError(self.target)
        self.saved = None

        def publish(path, raw):
            self.log.append(('publish', Path(path), raw))
            self.saved = raw
            raise FileExistsError(path)
        with mock.patch.object(engineering_source_v1, 'publish_nonce', publish):
            self.assertEqual(self.publish_first(), 'd' * 64)
        self.assertEqual(self.names()[-3:], ['read', 'publish', 'read'])

    def test_a_concurrent_different_receipt_conflicts(self):
        def publish(path, raw):
            self.log.append(('publish', Path(path), raw))
            self.saved = b'{"other": 1}'
            raise FileExistsError(path)
        with mock.patch.object(engineering_source_v1, 'publish_nonce', publish):
            self.refused('live_holdout_protected_receipt_conflict')

    def test_a_vanished_receipt_after_publishing_is_not_hidden(self):
        def publish(path, raw):
            self.log.append(('publish', Path(path), raw))
        with mock.patch.object(engineering_source_v1, 'publish_nonce', publish):
            with self.assertRaises(FileNotFoundError):
                self.publish_first()

    def test_other_publish_errors_are_not_hidden(self):
        self.publish_error = PermissionError(self.target)
        with self.assertRaises(PermissionError):
            self.publish_first()

    def test_an_existing_run_must_carry_the_same_admission(self):
        for kind, prefix in ((C.HOLDOUT, 'live_holdout'), (C.DEVELOPMENT, 'live_development'),
                             (C.PROBE, 'live_probe')):
            with self.subTest(kind=kind):
                with closing_connection(self.consumer.db) as c:
                    c.execute('DELETE FROM runs')
                self.existing_run({'receipt_sha256': 'e' * 64} if kind != C.PROBE else dict(self.proof, admission=2))
                self.log.clear()
                self.refused(prefix + '_receipt_existing_run', kind=kind)
                self.assertNotIn('read', self.names())

    def test_an_existing_run_without_its_receipt_is_refused(self):
        for kind, prefix in ((C.HOLDOUT, 'live_holdout'), (C.PROBE, 'live_probe')):
            with self.subTest(kind=kind):
                with closing_connection(self.consumer.db) as c:
                    c.execute('DELETE FROM runs')
                self.existing_run(self.proof)
                self.saved = None
                self.log.clear()
                with self.assertRaisesRegex(ContractError, '^' + prefix + '_receipt_existing_run$') as caught:
                    self.publish_first(kind=kind)
                self.assertIsNone(caught.exception.__cause__)
                self.assertTrue(caught.exception.__suppress_context__)
                self.assertNotIn('publish', self.names())

    def test_an_existing_run_with_its_receipt_is_accepted(self):
        self.existing_run(self.proof)
        self.saved = self.raw()
        self.assertEqual(self.publish_first(), 'd' * 64)

    def test_another_package_run_is_not_this_run(self):
        with closing_connection(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES (?, ?)', ('f' * 64, json.dumps({'live_entry_admission': None})))
        self.assertEqual(self.publish_first(), 'd' * 64)

    def test_the_freqtrade_version_comes_from_the_evidence(self):
        self.files['evidence.json'] = json.dumps({'freqtrade_version': '2027.01', 'score': 0.5}).encode()
        self.publish_first()
        self.assertEqual(self.log[1], ('run_id', DIGEST, '2027.01', 'LIVE'))
        record = self.log[self.names().index('proof')][2]
        self.assertEqual(record['freqtrade_version_required'], '2027.01')
        self.files['evidence.json'] = b'{"freqtrade_version": "x", "freqtrade_version": "y"}'
        self.saved = None
        self.refused('duplicate_data_key')

    def test_the_record_keeps_package_fields_over_the_profile(self):
        self.profile = dict(self.profile, package_sha256='f' * 64, expires_at='x', strategy_class='Other',
                            freqtrade_version_required='0')
        self.publish_first()
        record = self.log[self.names().index('proof')][2]
        self.assertEqual((record['package_sha256'], record['expires_at'], record['strategy_class'],
                          record['freqtrade_version_required']), (DIGEST, EXPIRES, 'Minimum', '2026.11'))

    def test_proof_and_decision_refusals_are_not_hidden(self):
        def refuse(*args, **kwargs):
            raise ContractError('stand_in_refusal')
        for target, name in ((C, 'verified_holdout_decision'), (C, 'protected_first_entry'),
                             (C, '_current_commission_policy')):
            with self.subTest(name=name), mock.patch.object(target, name, refuse):
                self.log.clear()
                self.refused('stand_in_refusal')
                self.assertNotIn('publish', self.names())


class closing_connection:
    def __init__(self, path):
        self.connection = sqlite3.connect(path)

    def __enter__(self):
        return self.connection

    def __exit__(self, *exc):
        self.connection.commit()
        self.connection.close()


if __name__ == '__main__':
    unittest.main()
