"""One explicitly armed resident GET; all keys, replies, clocks and SQLite files are disposable."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT if (ROOT/'executor').is_dir() else Path(os.environ['QF_R55_TEST_BASE_SOURCE'])
sys.path[:0] = [str(ROOT/'core/producer'), str(BASE/'core/producer'), str(BASE), str(BASE/'tests')]
import refresh_hub_status as IO
import supply_core as S
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from executor.read_projection_v1 import ReadProjection
from producer.contract_v1 import ContractError
from test_r55_feedback_native_mini import Response


class CutPower(BaseException):
    pass


class Repair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.state = self.root/'state'
        self.control = self.state/'native_transport_io.json'
        self.record = self.state/'native_feedback_get_repair.json'
        self.feedback = self.state/'feedback_consumed.json'
        self.outbox = self.root/'outbox'
        self.outbox.mkdir()
        self.hold = {'state':'WAIT_NATIVE_TRANSPORT_REPAIR','error_signature':'401:HTTPError',
                     'error':'HTTPError','failures':2,'at':'2020-03-04T01:02:00Z','next_attempt_epoch':5}
        S.atomic(self.control,self.hold)
        self.set_cursor(7)
        for name,field in [('sample.result-queued','result_sha256'),('sample.queued','manifest_sha256')]:
            S.atomic(self.outbox/name, {field:'a'*64, 'status':'VERIFIED',
                     'receipt':{field:'a'*64,'status':'VERIFIED'}})
        self.scope = {'actor':'research-01','cursor':7,'results':1,'packages':1}
        self.token = S.digest(self.hold) + ':' + S.digest(self.scope)
        activation = patch.dict(os.environ,QF_FEEDBACK_GET_REPAIR=self.token)
        activation.start()
        self.addCleanup(activation.stop)
        self.key = Ed25519PrivateKey.generate()
        self.clock = datetime.now(timezone.utc) + timedelta(seconds=1)
        db = self.root/'fixture.sqlite'
        with sqlite3.connect(db) as conn:
            conn.execute('CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT NOT NULL)')
            conn.execute('INSERT INTO producers VALUES (?,?)',
                         ('research-01',self.key.public_key().public_bytes_raw().hex()))
        self.auth = ReadProjection(db,producer_id='research-01',clock=lambda:self.clock)
        self.calls = []
        self.page = {'schema_version':1,'producer_id':'research-01','after_cursor':7,'next_cursor':7,
                     'ack_cursor':7,'events':[],'has_more':False,'ack_allowed':True,'deletion_enabled':False,
                     'unacknowledged_retention_days_at_least':7}
        self.during = None
        self.error_body = b'{"detail":"feedback_read_auth"}'

    def set_cursor(self,n,pending=None):
        meta = {'schema_version':1,'actor':'research-01','fetch_cursor':n,'handled_cursor':n,
                'remote_ack_cursor':n,'pending_ack':pending}
        S.atomic(self.feedback, {'transport':{'signed_cursor_v1':meta}})

    def cycle(self):
        return IO.native_cycle(self.root,signer=self.key,opener_factory=lambda:self)['state']

    def open(self,request,timeout):
        self.assertEqual(request.get_method(),'GET')
        self.assertEqual(request.full_url,IO.HUB+'/api/research/feedback/7/64')
        self.assertIsNone(request.data)
        self.assertEqual(S.load(self.record)['phase'],'CLAIMED')
        raw = dict((k.lower(),v.encode()) for k,v in request.header_items())['x-qf-read-envelope']
        self.calls.append(raw)
        try:
            self.auth.authenticate(raw,'/api/research/feedback/7/64')
        except ContractError:
            raise urllib.error.HTTPError(request.full_url,401,'feedback_read_auth',{},io.BytesIO(self.error_body))
        if self.during:
            self.during()
        return Response(S.canonical(self.page))

    def test_valid_probe_rearms_only_and_preserves_originals(self):
        before = self.feedback.read_bytes()
        self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)
        rec = S.load(self.record)
        self.assertEqual(rec['hold'],self.hold)
        self.assertEqual(rec['request']['request_sha256'],S.digest(self.calls[0]))
        self.assertEqual(rec['response_sha256'],S.digest(S.canonical(self.page)))
        self.assertEqual(self.feedback.read_bytes(),before)
        self.assertEqual(S.load(self.control)['action'],self.token)

    def test_clock_edge_same_envelope_without_rearming_or_changing_policy(self):
        instant = datetime(2026,1,1,0,0,7,85000,tzinfo=timezone.utc)
        class MiniClock(datetime):
            @classmethod
            def now(cls,tz=None):
                return instant
        self.clock = instant.replace(microsecond=0)-timedelta(microseconds=10000)
        with patch.object(IO,'datetime',MiniClock):
            self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(S.load(self.record)['http_status'],401)
        self.assertEqual(S.load(self.record)['response_detail'],'feedback_read_auth')
        with self.assertRaisesRegex(ContractError,'read_auth_time_window'):
            self.auth.authenticate(self.calls[0],'/api/research/feedback/7/64')
        self.clock += timedelta(milliseconds=11)
        self.auth.authenticate(self.calls[0],'/api/research/feedback/7/64')
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(len(self.calls),1)
        self.assertEqual(S.load(self.control),self.hold)

    def test_send_wait_clears_fractional_clock_lead_with_one_signed_read(self):
        instant = datetime(2026,1,1,0,0,7,85000,tzinfo=timezone.utc)
        class MiniClock(datetime):
            @classmethod
            def now(cls,tz=None):
                return instant
        self.clock = instant.replace(microsecond=0)-timedelta(milliseconds=10)
        waits = []
        def advance_hub(seconds):
            waits.append(seconds)
            self.clock += timedelta(seconds=seconds)
        with patch.object(IO,'datetime',MiniClock), patch.object(IO.time,'sleep',advance_hub):
            self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)
        self.assertEqual(waits,[0.915])
        self.assertEqual(json.loads(self.calls[0])['generated_at'],'2026-01-01T00:00:07Z')
        self.assertEqual(S.load(self.record)['request']['request_sha256'],S.digest(self.calls[0]))
        self.assertEqual(S.load(self.record)['phase'],'PAGE_VERIFIED')
        self.assertEqual(S.load(self.control)['state'],'FEEDBACK_GET_REARMED')

    def test_same_Hub_ASGI_clock_minus_one_second_and_expiry_boundaries(self):
        import asyncio
        from fastapi import FastAPI
        from executor.feedback_v1 import Feedback
        from executor.intake_v1 import Intake
        from executor.read_delivery_v1 import attach_routes
        from test_read_projection_v1 import http
        store = Intake(self.root/'isolated-hub/14_ledgers/research_intake_v1')
        with store.connect() as conn:
            conn.execute('INSERT INTO producers VALUES(?,?,?)',
                    ('research-01',self.key.public_key().public_bytes_raw().hex(),'test-only'))
        self.clock = datetime(2026,1,1,0,0,6,990000,tzinfo=timezone.utc)
        service = Feedback(store,{'research-01':['research-01']},clock=lambda:self.clock)
        app = FastAPI()
        attach_routes(app,service)
        path = '/api/research/feedback/0/64'
        saved = []
        class LocalRoute:
            def open(_,request,timeout):
                raw = next(v.encode() for k,v in request.header_items() if k.lower()=='x-qf-read-envelope')
                status,body,_ = asyncio.run(http(app,path,envelope=raw))
                saved.append((status,raw))
                if status!=200:
                    raise urllib.error.HTTPError(request.full_url,status,'inert ASGI',{},io.BytesIO(body))
                return Response(body)
        # Simulate each candidate timestamp through the unmodified Mini signing path.
        for delta,expected in [(0,401),(-1,200),(-301,401),(1,401)]:
            instant = datetime(2026,1,1,0,0,7,85000,tzinfo=timezone.utc)+timedelta(seconds=delta)
            class MiniClock(datetime):
                @classmethod
                def now(cls,tz=None):
                    return instant
            with patch.object(IO,'datetime',MiniClock):
                if expected==401:
                    with self.assertRaises(urllib.error.HTTPError):
                        IO.native_signed_get(path,signer=self.key,opener_factory=LocalRoute)
                else:
                    raw = IO.native_signed_get(path,signer=self.key,opener_factory=LocalRoute)
                    self.assertEqual(json.loads(raw)['after_cursor'],0)
            self.assertEqual(saved[-1][0],expected)
        self.clock += timedelta(milliseconds=11)
        self.assertEqual(asyncio.run(http(app,path,envelope=saved[0][1]))[0],200)
        self.assertFalse(self.record.exists())
        self.set_cursor(0)
        token = S.digest(self.hold)+':'+S.digest(dict(self.scope,cursor=0))
        self.clock = datetime.now(timezone.utc)+timedelta(seconds=1)
        before = self.feedback.read_bytes()
        with patch.dict(os.environ,QF_FEEDBACK_GET_REPAIR=token):
            result = IO.native_cycle(self.root,signer=self.key,opener_factory=LocalRoute)
        self.assertEqual(result['state'],'FEEDBACK_GET_REARMED')
        self.assertEqual(saved[-1][0],200)
        self.assertEqual(self.feedback.read_bytes(),before)

    def test_unrecognized_401_payload_is_not_logged(self):
        for body in (b'{"detail":"private unexpected body"}', b'not json', b'X'*513):
            self.error_body = body
            self.clock = datetime.now(timezone.utc)-timedelta(seconds=20)
            self.assertEqual(self.cycle(),self.hold['state'])
            record = S.load(self.record)
            self.assertEqual(record['http_status'],401)
            self.assertNotIn('response_detail',record)
            self.assertNotIn(body,self.record.read_bytes())
            self.record.unlink()

    def test_default_other_pause_mismatched_action_no_claim(self):
        for token in ('','bad','0'*64+':'+S.digest(self.scope)):
            with patch.dict(os.environ,QF_FEEDBACK_GET_REPAIR=token):
                self.assertEqual(self.cycle(),self.hold['state'])
        other = dict(self.hold,error_signature='403:HTTPError')
        S.atomic(self.control,other)
        with patch.dict(os.environ,QF_FEEDBACK_GET_REPAIR=S.digest(other)+':'+S.digest(self.scope)):
            self.assertEqual(self.cycle(),self.hold['state'])
        self.assertFalse(self.record.exists())
        self.assertFalse(self.calls)

    def test_metadata_hold_retries_original_receipts_only_after_real_pin_restored(self):
        original=b'{"symbols":[]}'
        expected=S.digest(original)
        data=self.root/'data';(data/'public_metadata').mkdir(parents=True)
        source=data/'public_metadata/exchangeInfo.json'
        S.atomic(self.root/'freeze/public_egress.json',{'metadata_sha256':expected})
        hold=dict(self.hold,error='ValueError',error_signature='None:public_metadata_original_changed')
        S.atomic(self.control,hold)
        before=self.feedback.read_bytes()
        with patch.dict(os.environ,QF_PUBLIC_METADATA_SHA256=expected,QF_THIN_DATA_DIR=str(data)):
            with patch.object(IO,'native_reconcile_results',side_effect=RuntimeError('receipt-path-reached')) as receipts:
                for body in (None,b'changed'):
                    if body is not None:source.write_bytes(body)
                    self.assertEqual(self.cycle(),hold['state'])
                    self.assertEqual(S.load(self.control),hold)
                receipts.assert_not_called()
                source.write_bytes(original)
                with self.assertRaisesRegex(RuntimeError,'receipt-path-reached'):self.cycle()
                receipts.assert_called_once()
        self.assertEqual(self.feedback.read_bytes(),before)
        self.assertFalse(self.record.exists())

    def test_restored_metadata_keeps_existing_backoff_and_all_other_holds(self):
        from producer import runtime_context_v1 as R
        import time
        hold=dict(self.hold,error='ValueError',error_signature='None:public_metadata_original_changed',
                  next_attempt_epoch=int(time.time())+60)
        S.atomic(self.control,hold)
        with patch.object(R,'public_input_pin',return_value='a'*64),patch.object(IO,'native_reconcile_results') as receipts:
            self.assertEqual(self.cycle(),'NATIVE_TRANSPORT_BACKOFF')
            receipts.assert_not_called()
        self.assertEqual(S.load(self.control),hold)

    def test_pending_ack_changed_count_or_cursor_before_claim(self):
        for n,pending in [(7,{}),(8,None)]:
            self.set_cursor(n,pending)
            self.assertEqual(self.cycle(),self.hold['state'])
        self.set_cursor(7)
        (self.outbox/'sample.queued').unlink()
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertFalse(self.record.exists())
        self.assertFalse(self.calls)

    def test_unsettled_light_package_and_missing_authentic_receipt(self):
        for name in ('sample.queued','sample.result-queued'):
            path = self.outbox/name
            original = S.load(path)
            for changes in ({'status':'NEEDS_REPAIR'}, {'native_refresh_pending':{}}, {'receipt':{}}):
                S.atomic(path,dict(original,**changes))
                self.assertEqual(self.cycle(),self.hold['state'])
            S.atomic(path,original)
        self.assertFalse(self.record.exists())
        self.assertFalse(self.calls)

    def test_bad_page_bad_ack_or_loss_after_request(self):
        for injection in ('schema','ack','timeout'):
            def change():
                if injection=='schema':
                    self.page['after_cursor']=9
                elif injection=='ack':
                    self.page['ack_cursor']=6
                else:
                    raise TimeoutError('no reply')
            self.during = change
            self.assertEqual(self.cycle(),self.hold['state'])
            self.assertEqual(S.load(self.record)['phase'],'FAILED')
            self.assertEqual(self.cycle(),self.hold['state'])
            self.assertEqual(len(self.calls),1)
            self.assertEqual(S.load(self.control),self.hold)
            self.record.unlink()  # each subcase models an independent initial installation
            self.calls.clear()
            self.page.update(after_cursor=7,ack_cursor=7)

    def test_changed_local_cursor_during_read_blocks_rearm(self):
        self.during = lambda:self.set_cursor(8)
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(S.load(self.control),self.hold)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(S.load(self.record)['phase'],'PREIMAGE_CHANGED')
        self.set_cursor(7)
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(len(self.calls),1)

    def test_power_loss_before_intent_is_durable_can_run_once(self):
        with patch.object(S,'atomic',side_effect=CutPower):
            with self.assertRaises(CutPower):
                self.cycle()
        self.assertFalse(self.record.exists())
        self.assertFalse(self.calls)
        self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)

    def test_after_durable_claim_before_wire_never_retries(self):
        with patch.object(IO,'native_signed_get',side_effect=CutPower):
            with self.assertRaises(CutPower):
                self.cycle()
        self.assertEqual(S.load(self.record)['phase'],'CLAIMED')
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertFalse(self.calls)

    def test_power_after_wire_before_durable_response_stops(self):
        def die():
            raise CutPower
        self.during = die
        with self.assertRaises(CutPower):
            self.cycle()
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(len(self.calls),1)
        self.assertEqual(S.load(self.record)['phase'],'CLAIMED')

    def test_power_after_verified_before_clear_resumes_without_second_GET(self):
        orig = S.atomic
        def crash(path,doc):
            if path == self.control:
                raise CutPower
            orig(path,doc)
        with patch.object(S,'atomic',side_effect=crash):
            with self.assertRaises(CutPower):
                self.cycle()
        self.assertEqual(S.load(self.record)['phase'],'PAGE_VERIFIED')
        self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)

    def test_after_verified_crash_changed_preimage_is_final_even_if_restored(self):
        orig = S.atomic
        def crash(path,doc):
            if path == self.control:
                raise CutPower
            orig(path,doc)
        with patch.object(S,'atomic',side_effect=crash):
            with self.assertRaises(CutPower):
                self.cycle()
        self.set_cursor(8)
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(S.load(self.record)['phase'],'PREIMAGE_CHANGED')
        self.set_cursor(7)
        self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(len(self.calls),1)

    def test_overlapping_finishers_preserve_the_single_successful_read(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import contextmanager
        from threading import Event, current_thread
        orig = S.atomic
        def crash_before_clear(path,doc):
            if path==self.control:
                raise CutPower
            orig(path,doc)
        with patch.object(S,'atomic',side_effect=crash_before_clear):
            with self.assertRaises(CutPower):
                self.cycle()
        verified = self.record.read_bytes()
        self.assertEqual(json.loads(verified)['phase'],'PAGE_VERIFIED')
        first_read, winner_done = Event(), Event()
        fences = IO._feedback_repair_fences

        @contextmanager
        def pause_after_first_read(root):
            with fences(root):
                yield
            if current_thread().name.startswith('late-finisher') and not first_read.is_set():
                first_read.set()
                if not winner_done.wait(5):
                    raise AssertionError('other finisher did not finish')

        with patch.object(IO,'_feedback_repair_fences',pause_after_first_read):
            with ThreadPoolExecutor(max_workers=1,thread_name_prefix='late-finisher') as pool:
                late = pool.submit(self.cycle)
                try:
                    self.assertTrue(first_read.wait(5))
                    self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
                    released = self.control.read_bytes()
                finally:
                    winner_done.set()
                observed = late.result(timeout=5)
        self.assertEqual(self.record.read_bytes(),verified)
        self.assertEqual(self.control.read_bytes(),released)
        self.assertEqual(observed,'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)

    def test_second_caller_while_request_in_flight_cannot_send(self):
        self.during = lambda:self.assertEqual(self.cycle(),self.hold['state'])
        self.assertEqual(self.cycle(),'FEEDBACK_GET_REARMED')
        self.assertEqual(len(self.calls),1)

if __name__=='__main__':
    unittest.main()
