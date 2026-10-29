"""Bounded cached HTTP gzip -> immutable wire/row evidence; synthetic only.

QF_GZIP_REFERENCE_REPO selects the frozen parallel refresh/server for a private
slice. Integrated CI uses this checkout. Existing optional ASGI dependencies
are not installed by these tests; QF_REQUIRE_ASGI=1 makes absence a failure.
"""
import asyncio
import copy
from datetime import datetime
from email.message import Message
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
REF=Path(os.environ.get('QF_GZIP_REFERENCE_REPO',ROOT))
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from test_windows_supply_core import fixture,result_event,S,F,put
from test_r41_feedback_reception import document
import feedback_state as J
import contract_v1 as C
from test_read_projection_v1 import NOW,PRODUCER,COMMIT,http,FastAPI,Ed25519PrivateKey
import test_r40_native_projection as native


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


server=module('gzip_bridge_real_server',REF/'executor/read_projection_v1.py')
with patch.dict(sys.modules,{'supply_core':S,'contract_v1':C}):
    refresh=module('gzip_bridge_real_refresh',(REF / ("core" if (REF / "core").is_dir() else "producer/windows_runtime")) / 'producer/refresh_hub_status.py')


class Bridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=fixture(Path(self.tmp.name));self.calls=[]
    def tearDown(self):self.tmp.cleanup()
    def wait(self,root,**kw):self.calls.append(kw['parent_feedback']['event_id']);return []
    def state(self):return S.load(self.root/'state/feedback_consumed.json')
    def cache(self,doc,wire=None):
        logical=S.canonical(doc)+b'\n';wire=gzip.compress(logical,mtime=0) if wire is None else wire
        S.atomic_bytes(self.root/J.LOGICAL_REF,logical,J.MAX_LOGICAL)
        S.atomic_bytes(self.root/J.WIRE_REF,wire,J.MAX_WIRE)
        meta={'collected_at':S.now(),'state':'RECEIVED','source_sha256':S.digest(logical),
            'source_generated_at':doc.get('generated_at','UNKNOWN'),
            'source_representation':'HTTP_CONTENT_DECODED_JSON','http_content_encoding':'gzip',
            'http_wire_bytes':len(wire),'http_wire_sha256':S.digest(wire),'logical_bytes':len(logical),
            'logical_sha256':S.digest(logical),'http_wire_ref':J.WIRE_REF}
        S.atomic(self.root/'state/hub_feedback.json',meta)
        return wire,logical,meta
    def run_get(self,doc=None):return F.consume(self.root,doc,self.wait)

    def test_seven_wire_once_repeat_then_typed_new_row_binds_wire_and_logical(self):
        doc=document([result_event(n) for n in range(1,8)])
        wire,logical,meta=self.cache(doc);r=self.run_get(doc)
        self.assertEqual(r['durably_received'],7);self.assertIsNone(r['source_fault'])
        state=self.state();first=copy.deepcopy(state['first_full_get'])
        self.assertEqual(first['representation'],J.GZIP_REP)
        self.assertEqual(first['sha256'],S.digest(wire));self.assertNotEqual(first['sha256'],S.digest(logical))
        self.assertEqual(F.read_source(self.root,first),wire)
        self.assertEqual(J.original_document(wire,first),doc)
        self.assertEqual({r['source_ref']['sha256'] for r in state['receptions'].values()},{S.digest(wire)})
        self.assertEqual(self.run_get(doc)['durably_received'],0)
        doc=document([result_event(n) for n in range(1,9)]);doc['generated_at']='2026-10-24T16:01:00Z'
        wire2,logical2,_=self.cache(doc);r=self.run_get(doc);self.assertEqual(r['durably_received'],1)
        state=self.state();self.assertEqual(state['first_full_get'],first)
        ref=state['receptions'][F.result_key(result_event(8))]['source_ref']
        witness=json.loads(F.read_source(self.root,ref));got=witness['source_get']
        self.assertEqual(got['body_sha256'],S.digest(wire2))
        self.assertEqual(got['http_wire_sha256'],S.digest(wire2));self.assertEqual(got['logical_sha256'],S.digest(logical2))
        self.assertEqual(got['body_representation'],J.GZIP_REP)
        self.assertEqual(got['source_representation'],'HTTP_CONTENT_DECODED_JSON')
        self.assertEqual(witness['event'],result_event(8))
        self.assertEqual(len(F._source_inventory(self.root)[0]),2)
        self.assertEqual(state['transport']['global_coverage'],'UNKNOWN_NO_FULL_STREAM_PAGINATION_V1')

    def test_plain_metadata_free_and_old_metadata_keep_identity_bytes_only(self):
        doc=document([result_event()]);raw=json.dumps(doc,indent=2).encode()+b'\r\n'
        S.atomic_bytes(self.root/J.LOGICAL_REF,raw,50000)
        self.assertEqual(self.run_get(doc)['durably_received'],1)
        put(self.root/'state/hub_feedback.json',{'state':'RECEIVED','source_sha256':S.digest(raw),
            'source_generated_at':doc['generated_at']})
        self.assertIsNone(self.run_get(doc)['source_fault'])
        old=S.load(self.root/'state/hub_feedback.json');old['source_sha256']='f'*64
        put(self.root/'state/hub_feedback.json',old)
        self.assertEqual(self.run_get()['source_fault'],'feedback_source_legacy_metadata_identity')

    def test_modern_metadata_all_binding_fields_types_and_state_required_no_fallback(self):
        doc=document([result_event()]);wire,logical,meta=self.cache(doc)
        variants=[dict(meta,**{k:v}) for k,v in (
            ('logical_bytes',True),('http_wire_bytes',True),('logical_sha256','0'*64),
            ('source_sha256','0'*64),('http_wire_sha256','0'*64),('http_content_encoding','br'),
            ('source_representation','HTTP_BODY_AS_RECEIVED'),('http_wire_ref','../other.gz'),
            ('source_generated_at','2026-01-01T00:00:00Z'),('state','UNKNOWN'))]
        for key in ('http_wire_ref','logical_sha256','http_content_encoding'):
            changed=dict(meta);changed.pop(key);variants.append(changed)
        for value in variants:
            with self.subTest(value=value):
                put(self.root/'state/hub_feedback.json',value)
                r=self.run_get(doc);self.assertIsNotNone(r['source_fault']);self.assertEqual(r['durably_received'],0)
        put(self.root/'state/hub_feedback.json',meta)
        self.assertEqual(self.run_get(doc)['durably_received'],1)

    def test_missing_wire_symlink_and_stale_hub_parameter_fail_before_new_ack(self):
        doc=document([result_event()]);wire,logical,meta=self.cache(doc)
        path=self.root/J.WIRE_REF;path.unlink()
        self.assertIsNotNone(self.run_get()['source_fault'])
        outside=self.root/'outside.gz';outside.write_bytes(wire);path.symlink_to(outside)
        self.assertIsNotNone(self.run_get()['source_fault']);path.unlink();path.write_bytes(wire)
        self.assertEqual(self.run_get(document([result_event(2)]))['source_fault'],
                         'feedback_source_changed_retry_full_get')
        self.assertEqual(self.run_get(doc)['durably_received'],1)

    def test_crc_truncation_multimember_trailing_and_expansion_refuse_but_phase2_continues(self):
        doc=document([result_event(n) for n in range(1,8)]);self.cache(doc);self.run_get(doc)
        next_doc=document([result_event(8)]);wire,_,_=self.cache(next_doc)
        corrupt=bytearray(wire);corrupt[-8]^=1
        invalid=[wire[:-1],bytes(corrupt),wire+gzip.compress(b'{}',mtime=0),wire+b'x',
                 wire+b'\x00',gzip.compress(b'a'*10000,mtime=0)]
        for raw in invalid:
            with self.subTest(rawlen=len(raw)):
                self.cache(next_doc,raw);self.calls=[];r=self.run_get(next_doc)
                self.assertIsNotNone(r['source_fault']);self.assertEqual(r['durably_received'],0)
                self.assertEqual(len(self.calls),7)

    def test_decoder_hard_bounds_exact_logical_limit_and_ratio(self):
        seed=hashlib.shake_256(b'bounded-feedback-gzip').digest(4096)
        raw=seed*64;self.assertEqual(J.decode_status_gzip(gzip.compress(raw,mtime=0)),raw)
        for wire in (b'x'*50001,gzip.compress(raw+b'x',mtime=0),gzip.compress(b'a'*10000,mtime=0)):
            with self.subTest(bytes=len(wire)),self.assertRaises(ValueError):J.decode_status_gzip(wire)

    def test_logical_and_wire_and_caller_all_equal_not_only_matching_metadata_hashes(self):
        doc=document([result_event()]);wire,logical,meta=self.cache(doc)
        other=copy.deepcopy(doc);other['generated_at']='2026-10-24T17:00:00Z'
        changed=S.canonical(other)+b'\n'
        (self.root/J.LOGICAL_REF).write_bytes(changed)
        meta.update(source_sha256=S.digest(changed),logical_sha256=S.digest(changed),
                    logical_bytes=len(changed),source_generated_at=other['generated_at'])
        put(self.root/'state/hub_feedback.json',meta)
        self.assertEqual(self.run_get(other)['source_fault'],'feedback_source_decoded_mismatch')

    def test_old_gzip_rejection_index_decodes_explicitly_and_bad_crc_remains_visible(self):
        invalid=dict(result_event(),reconcile='UNKNOWN');doc=document([invalid])
        wire,logical,meta=self.cache(doc)
        ref={**F._save_source(self.root,wire,J.GZIP_REP),**{k:meta[k] for k in (
            'source_representation','http_content_encoding','http_wire_bytes','http_wire_sha256',
            'logical_bytes','logical_sha256','http_wire_ref')},'logical_ref':J.LOGICAL_REF}
        oldkey=S.digest(invalid)
        put(self.root/'state/feedback_consumed.json',{'rejected_results':{oldkey:{
            'reason':'result_reconcile','raw_sha256':S.digest(invalid),'source_ref':ref,'attempts':1}}})
        r=self.run_get(doc);state=self.state();stable,_=F.rejection_key(invalid,'result_reconcile')
        self.assertEqual(state['rejection_identity_index'][stable],oldkey)
        self.assertEqual(len(state['rejected_results']),1);self.assertEqual(F.read_source(self.root,ref),wire)
        self.assertNotIn('rejection_migration_errors',state)
        # Separate old source with valid archive hash but invalid gzip CRC: no
        # overwrite/deletion and no guessed identity from the current GET.
        with tempfile.TemporaryDirectory() as t:
            root=fixture(Path(t));bad=bytearray(wire);bad[-8]^=1;bad=bytes(bad)
            badref={**ref,**F._save_source(root,bad,J.GZIP_REP),'http_wire_sha256':S.digest(bad)}
            put(root/'state/feedback_consumed.json',{'rejected_results':{oldkey:{
                'reason':'result_reconcile','raw_sha256':S.digest(invalid),'source_ref':badref}}})
            F.consume(root,document([result_event(2)]),lambda *a,**kw:[])
            state=S.load(root/'state/feedback_consumed.json')
            self.assertTrue(state['rejection_migration_unresolved'])
            self.assertEqual(state['rejection_migration_errors'][oldkey],'feedback_source_gzip_invalid')
            self.assertIn(oldkey,state['rejected_results']);self.assertEqual(F.read_source(root,badref),bad)

    def test_metadata_generation_change_during_read_is_retry_not_acceptance(self):
        doc=document([result_event()]);self.cache(doc);original=J._cache;count=0
        def mutate(root,name,limit):
            nonlocal count
            raw=original(root,name,limit)
            if name=='state/hub_feedback.json':
                count+=1
                if count==2:return raw+b' '
            return raw
        with patch.object(J,'_cache',mutate):r=self.run_get(doc)
        self.assertEqual(r['source_fault'],'feedback_source_metadata_changed');self.assertEqual(r['durably_received'],0)

    def test_control_budget_full_blocks_only_new_gzip_ack_not187_old_dispositions(self):
        from test_r41_feedback_record_budget import RecordBudget
        seed=RecordBudget();seed.root=self.root;seed.seed187()
        store=J.Store(self.root);used=store.usage()['reserved_bytes']
        self.cache(document([result_event(188)]));before=F._source_inventory(self.root)[0]
        with patch.object(J,'MAX_TOTAL',used):r=self.run_get()
        self.assertEqual(r['durably_received'],0);self.assertEqual(len(self.calls),187)
        self.assertGreater(r['record_capacity_waits'],0)
        self.assertEqual(F._source_inventory(self.root)[0],before)


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,'existing ASGI/crypto absent; not field adoption')
class RealASGI(Bridge):
    # Do not rerun Bridge cases by inheritance: only the two real route tests.
    for _name in tuple(k for k in Bridge.__dict__ if k.startswith('test_')):locals()[_name]=None

    def setUp(self):
        super().setUp();self.native=native.NativeRoundResults();self.native.setUp();self.addCleanup(self.native.tearDown)
        with sqlite3.connect(self.native.native) as db:
            db.execute('DELETE FROM trades');db.execute('DELETE FROM orders')
            for n in range(1,8):
                db.execute('INSERT INTO trades VALUES(?,?,?,?,?,?)',
                    (n,'SYNTHETICDiagnosticStrategy','ETH/USDT:USDT',0,0,'2026-10-23 11:42:00'))
                for side in ('buy','sell'):
                    db.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                        (n,'ETH/USDT:USDT','dry_run_SYNTHETIC_'+str(n)+side,side,.008,'closed',0,'2026-10-23 11:40:00'))
        self.native.pin()
        for n in range(48):self.native.add_package(f'{1000+n:064x}')
        with sqlite3.connect(self.native.consumer) as db:
            original=json.loads(db.execute('SELECT record FROM runs LIMIT 1').fetchone()[0])
            for n in range(31):
                digest=f'{1000+n:064x}';run='dry-'+f'{n:032x}'
                record={**original,'package_sha256':digest,'run_id':run}
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                    (digest,run,'STOPPED','2026-10-23T11:02:00Z',json.dumps(record)))
        artifact=self.native.root/'PIPELINE.md';artifact.write_bytes(b'SYNTHETIC fixed pipeline')
        app=FastAPI();server.attach_read_routes(app,self.native.db,producer_id=PRODUCER,
            consumer_db=self.native.consumer,artifact_files={'PIPELINE.md':artifact},source_commit=COMMIT,clock=lambda:NOW)
        self.app=app
        keys=self.root/'handoff/keys';keys.mkdir(parents=True)
        from cryptography.hazmat.primitives import serialization
        (keys/'producer_ed25519.pem').write_bytes(self.native.key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        put(self.root/'handoff/HANDOFF.json',{'producer_id':PRODUCER})

    def refresh_actual(self, action=None):
        owner=self
        class Reply:
            def __init__(self,status,wire,headers):
                self.status=status;self.wire=wire;self.headers=Message()
                for key,value in headers.items():self.headers.add_header(key.decode(),value.decode())
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,limit):return self.wire[:limit]
        class Opener:
            def open(self,request,timeout):
                envelope=request.get_header('X-qf-read-envelope').encode()
                status,wire,headers=asyncio.run(http(owner.app,envelope=envelope,
                    extra_headers=[(b'accept-encoding',request.get_header('Accept-encoding').encode())]))
                owner.assertEqual(status,200);return Reply(status,wire,headers)
        class Clock:
            @staticmethod
            def now(tz):return NOW
        with patch.object(refresh,'opener',return_value=Opener()),patch.object(refresh,'datetime',Clock):
            return action() if action is not None else refresh.refresh(self.root,accept_gzip=True)

    def test_actual_sidework_opts_in_and_consumes_original_gzip_wire(self):
        from types import SimpleNamespace
        actual_consume=F.consume
        with patch.dict(sys.modules,{'supply_core':S,'refresh_hub_status':refresh,'consume_feedback':F,
                'pack_new':SimpleNamespace(upload_once=lambda root: {'state':'TEST_NO_UPLOAD'}),
                'result_delivery':SimpleNamespace(upload_once=lambda root: {'state':'TEST_NO_UPLOAD'})}):
            loop=module('gzip_bridge_actual_loop',(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/loop.py')
            with patch.object(F,'consume',side_effect=lambda root,hub:actual_consume(root,hub,self.wait)):
                self.refresh_actual(lambda:loop.SideWork(self.root).tick())
        self.assertEqual(len(self.state()['receptions']),7)
        original=self.state()['first_full_get']
        self.assertEqual(original['representation'],J.GZIP_REP)
        self.assertEqual(F.read_source(self.root,original),(self.root/J.WIRE_REF).read_bytes())

    def test_signed_real_asgi_refresh_consume_seven_and_exact_wire_source(self):
        doc=self.refresh_actual();wire=(self.root/J.WIRE_REF).read_bytes();logical=(self.root/J.LOGICAL_REF).read_bytes()
        self.assertEqual(J.decode_status_gzip(wire),logical)
        self.assertGreater(len(logical),50000)
        r=self.run_get(doc);self.assertEqual(r['received_from_current_get'],7);self.assertEqual(r['invalid_results'],0)
        ref=self.state()['first_full_get'];self.assertEqual(F.read_source(self.root,ref),wire)
        self.assertEqual(J.original_document(wire,ref),doc)
        self.assertEqual(self.run_get(doc)['durably_received'],0)
        print(json.dumps({'real_ASGI_refresh_consume':7,'wire_bytes':len(wire),'logical_bytes':len(logical),
            'wire_sha256':S.digest(wire),'logical_sha256':S.digest(logical),'production_effect':False}))

    def test_actual_refresh_cache_three_write_crash_points_never_mix_generations(self):
        old=document([result_event(n) for n in range(1,8)]);self.cache(old);self.run_get(old)
        names=(J.WIRE_REF,J.LOGICAL_REF,'state/hub_feedback.json')
        before={n:(self.root/n).read_bytes() for n in names}
        for boundary in names:
            with self.subTest(boundary=boundary):
                for n,raw in before.items():(self.root/n).write_bytes(raw)
                original_bytes=S.atomic_bytes;original_json=S.atomic
                def writing(path,raw,limit=50000):
                    if path==self.root/boundary:raise OSError('synthetic cache crash before '+boundary)
                    return original_bytes(path,raw,limit)
                def metadata(path,value):
                    if path==self.root/boundary:raise OSError('synthetic cache crash before metadata')
                    return original_json(path,value)
                with patch.object(S,'atomic_bytes',writing),patch.object(S,'atomic',metadata),self.assertRaises(OSError):
                    self.refresh_actual()
                self.calls=[];r=self.run_get()
                self.assertEqual(r['durably_received'],0);self.assertEqual(len(self.calls),7)
                if boundary!=J.WIRE_REF:self.assertIsNotNone(r['source_fault'])
        self.refresh_actual();self.assertEqual(self.run_get()['received_from_current_get'],7)


if os.environ.get('QF_REQUIRE_ASGI')=='1' and (FastAPI is None or Ed25519PrivateKey is None):
    raise RuntimeError('required_ASGI_runtime_unavailable')
if __name__=='__main__':unittest.main(verbosity=2)
