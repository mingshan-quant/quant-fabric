"""Signed TEST prepare -> original Root/worker SQLite; no venue or engine proof.

The supervisor/strategy activation consumer is still separate unfinished work.
These tests never start Freqtrade, alter production, or claim a real order.
"""
from datetime import timedelta
import copy
import json
import os
import sqlite3
import unittest
from executor.account_native_client import WorkerPermit, atomic,entry_publication_path
from executor.account_native_root import NativeAccountRoot
from executor.daily_probe_ctl import Blocked
from executor.freqtrade_bootstrap import EntryGuard
from executor.freqtrade_supervisor import collect_native, risk_control
from executor.native_entry_version import publish_entry_data
from tests import test_native_entry_version as fixture

NOW, stamp = fixture.NOW, fixture.stamp


class EntryPermit(unittest.TestCase):
    def setUp(self):
        self.f = fixture.EntryVersion('runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(self.f.tearDown)
        self.record, self.consumer = self.f.writer, self.f.consumer
        self.now = NOW + timedelta(seconds=660)
        self.candidate = self.f.prepare(self.f.package('permit'))
        self.base = self.consumer.directory/self.record['package_sha256']
        self.state, self.control = self.base/'state', self.base/'control'
        self.state.mkdir(mode=0o700,exist_ok=True)
        self.control.mkdir(mode=0o700)
        self.material = publish_entry_data(self.consumer,self.record,self.candidate['package_sha256'],
                                           now=NOW+timedelta(seconds=601))
        self.identity = self.material['identity']
        with sqlite3.connect(self.state/'trades.dryrun.sqlite') as c:
            c.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY,strategy TEXT,pair TEXT,is_open INTEGER)')
            c.execute('CREATE TABLE orders(order_id TEXT PRIMARY KEY,ft_trade_id INTEGER,ft_pair TEXT)')
        self.guard = EntryGuard(self.record,self.control/'entry_gate.json',self.state)
        self.worker = WorkerPermit(self.record,self.guard,control_owner=os.getuid(),clock=lambda:self.now)
        self.root = NativeAccountRoot(self.consumer,self.record,worker_uid=os.getuid(),clock=lambda:self.now)
        self.pair = self.identity['pairs'][0]
        self.plan = dict(policy=self.record['account_gate_scope']['account_policy'],
            leverage='2',notional='20',margin='10',price='100',stop_price='90',
            liquidation_price='50',side='long',amount='0.2')
        self.args = dict(client_id='qf-entry-version',slot=stamp(self.now),pair=self.pair,
            notional='20',fee_rate='0.0005',position_plan=self.plan,
            order_plan=dict(amount='0.2',price='100',notional='20',fee_rate='0.0005',ordertype='limit'),
            entry_version=self.identity)

    def request(self, **changes):
        args=dict(self.args,**changes)
        with sqlite3.connect(self.worker.db) as c:
            return self.worker.predispatch(c,**args)

    def poll(self):
        snapshot = collect_native(self.state,self.record)
        quotes = lambda pairs:{p:dict(mark='100',observed_at=stamp(self.now)) for p in pairs}
        self.view = risk_control(snapshot,quotes(self.record['pairs']),self.record,
                                 now=self.now,entry_version=self.identity)
        self.assertTrue(self.view['new_entries_allowed'])
        account=self.root.update(snapshot,self.view,quotes)
        atomic(self.control/'entry_gate.json',dict(self.view,account_gate=account),mode=0o444)
        return account

    def row(self):
        with sqlite3.connect(self.worker.db) as c:return self.worker.row(c,self.args['client_id'])

    def test_original_root_and_worker_grant_binds_candidate_and_preserves_writer(self):
        with self.consumer.connect() as c:
            before = c.execute('SELECT digest,status,record FROM runs ORDER BY digest').fetchall()
        self.assertLess(self.record['expires_at'],stamp(self.now))
        self.assertFalse(self.request())
        self.assertEqual(self.row()['phase'],'REQUESTED')
        self.assertEqual(self.poll()['permit_state'],'AUTHORIZED')
        self.assertTrue(self.request())
        self.worker.before_create(self.args['client_id'],dict(pair=self.pair,side='buy',
            amount='0.2',rate='100',leverage='2',ordertype='limit',initial_order=True))
        self.assertEqual(self.row()['phase'],'CREATE_ATTEMPTED')
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT digest,status,record FROM runs ORDER BY digest').fetchall(),before)
            body=json.loads(c.execute('SELECT body FROM account_gate_intents').fetchone()[0])
        self.assertEqual(body['run_id'],self.record['run_id'])
        self.assertEqual(body['package_sha256'],self.record['package_sha256'])
        self.assertEqual(body['entry_version'],self.identity)
        self.assertNotEqual(body['package_sha256'],body['entry_version']['candidate_package_sha256'])
        self.assertEqual(self.row()['body']['entry_version'],body['entry_version'])

    def test_pre_activation_signal_cannot_borrow_new_fees(self):
        with self.assertRaisesRegex(Blocked,'entry_version_clock'):
            self.request(slot=stamp(self.now-timedelta(seconds=1)))
        with sqlite3.connect(self.worker.db) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone()[0],0)

    def test_root_rechecks_candidate_and_rejects_changed_prepared_identity(self):
        self.assertFalse(self.request())
        with self.consumer.connect() as c:
            changed=dict(self.candidate,receipt_id='changed-prepared-receipt')
            c.execute('UPDATE runs SET record=? WHERE digest=?',
                      (json.dumps(changed),self.candidate['package_sha256']))
        self.assertEqual(self.poll()['permit_state'],'REJECTED')
        self.assertEqual(self.row()['phase'],'REQUESTED')
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT reason FROM account_gate_intents').fetchone()[0],'ENTRY_VERSION_INVALID')

    def test_worker_rechecks_published_identity_before_create_and_unknown_is_not_rearmed(self):
        self.assertFalse(self.request());self.poll();self.assertTrue(self.request())
        path=entry_publication_path(self.control,self.identity)
        changed=copy.deepcopy(self.material);changed['data']['COMMISSION_OBSERVATIONS'][self.pair]['60']['source_ref']='TAMPER'
        atomic(path,changed,mode=0o444)
        kwargs=dict(pair=self.pair,side='buy',amount='0.2',rate='100',leverage='2',ordertype='limit')
        with self.assertRaisesRegex(Blocked,'entry_version_data'):
            self.worker.before_create(self.args['client_id'],kwargs)
        self.assertEqual(self.row()['phase'],'ARMED')
        atomic(path,self.material,mode=0o444)
        self.worker.before_create(self.args['client_id'],kwargs)
        self.worker.unknown(self.args['client_id'])
        with self.assertRaisesRegex(Blocked,'single_native_create'):
            self.worker.before_create(self.args['client_id'],kwargs)
        self.assertEqual(self.row()['phase'],'UNKNOWN')

    def test_republication_preserves_activation_and_permit_cannot_drop_candidate(self):
        same=publish_entry_data(self.consumer,self.record,self.candidate['package_sha256'],now=self.now)
        self.assertEqual(same,self.material)
        self.assertFalse(self.request());self.poll()
        path=self.control/'account_permit.json';permit=json.loads(path.read_bytes());permit.pop('entry_version')
        atomic(path,permit,mode=0o444)
        with self.assertRaisesRegex(Blocked,'permit_entry_version'):self.request()
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_original_root_without_material_reader_still_denies_expired_writer(self):
        self.assertFalse(self.request())
        self.root.gate.entry_version_check=None
        self.assertEqual(self.poll()['permit_state'],'REJECTED')
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT reason FROM account_gate_intents').fetchone()[0],
                             'ENTRY_VERSION_READER_NOT_INSTALLED')
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_candidate_does_not_extend_short_permit_or_signal_deadline(self):
        self.now=NOW+timedelta(seconds=1195)
        self.args['slot']=stamp(NOW+timedelta(seconds=1140))
        self.assertFalse(self.request());self.poll()
        permit=json.loads((self.control/'account_permit.json').read_bytes())
        self.assertEqual(permit['valid_until'],stamp(NOW+timedelta(seconds=1200)))
        self.assertTrue(self.request())
        self.now=NOW+timedelta(seconds=1200)
        with self.assertRaises(Blocked):
            self.worker.before_create(self.args['client_id'],dict(pair=self.pair,side='buy',
                amount='0.2',rate='100',leverage='2',ordertype='limit'))
        self.assertEqual(self.row()['phase'],'ARMED')

    def test_protected_candidate_read_crossing_short_permit_boundary_denies_create(self):
        self.assertFalse(self.request());self.poll();self.assertTrue(self.request())
        permit=json.loads((self.control/'account_permit.json').read_bytes())
        from executor.daily_probe_ctl import utc
        end=utc(permit['valid_until'])
        # Original control may refresh while a short permit remains old. Keep
        # that control valid to isolate the permit deadline itself.
        control=json.loads((self.control/'entry_gate.json').read_bytes())
        control.update(observed_at=stamp(end-timedelta(seconds=1)),
                       valid_until=stamp(end+timedelta(seconds=14)))
        atomic(self.control/'entry_gate.json',control,mode=0o444)
        ticks=iter((end-timedelta(microseconds=1),end))
        self.worker.clock=lambda:next(ticks)
        with self.assertRaisesRegex(Blocked,'permit_stale_or_expired'):
            self.worker.before_create(self.args['client_id'],dict(pair=self.pair,side='buy',
                amount='0.2',rate='100',leverage='2',ordertype='limit'))
        self.assertEqual(self.row()['phase'],'ARMED')

    def test_real_root_reverification_crossing_candidate_and_signal_deadline_denies(self):
        self.now=NOW+timedelta(seconds=1199,microseconds=999999)
        self.args['slot']=stamp(NOW+timedelta(seconds=1140))
        self.assertFalse(self.request());self.poll()
        original=self.root.gate.entry_version_check
        def crosses(connection,record,body,now):
            result=original(connection,record,body,now)
            self.now=NOW+timedelta(seconds=1200)
            return result
        self.root.gate.entry_version_check=crosses
        result=self.root.gate.revalidate_unconsumed_permit(self.args['client_id'])
        self.assertFalse(result['allowed'])
        self.assertEqual(result['reason'],'ENTRY_VERSION_INVALID')
        self.assertEqual(self.row()['phase'],'REQUESTED')

    def test_incomplete_version_in_original_worker_journal_is_local_rejection(self):
        self.assertFalse(self.request())
        body=self.row()['body'];body['entry_version']={'kind':'BROKEN'}
        with sqlite3.connect(self.worker.db) as c:
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?',
                      (json.dumps(body),self.args['client_id']))
        atomic(self.state/'account_request.json',{'schema_version':1,'intent':body})
        self.assertEqual(self.poll()['permit_state'],'REJECTED')
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',
                             (self.record['package_sha256'],)).fetchone()[0],'RUNNING')

    def test_same_publication_retransmission_in_last_five_seconds_is_identical(self):
        self.now=NOW+timedelta(seconds=1195)
        self.assertEqual(publish_entry_data(self.consumer,self.record,
            self.candidate['package_sha256'],now=self.now),self.material)


if __name__=='__main__':unittest.main()
