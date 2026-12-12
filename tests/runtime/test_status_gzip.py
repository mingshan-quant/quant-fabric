"""Signed real-ASGI/SQLite + bounded standard-gzip transport; synthetic only.

No listener, production key or ledger. Main may run with the existing Root
venv. QF_STATUS_RUNTIME_REPO selects its already-fixed atomic_bytes helper for
this private slice; clean integrated checkouts need no private handoff files.
"""
import asyncio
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
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
_RUNTIME_REPO=Path(os.environ.get('QF_STATUS_RUNTIME_REPO',ROOT))
RUNTIME=(_RUNTIME_REPO/'core'if(_RUNTIME_REPO/'core').is_dir()else _RUNTIME_REPO/'producer/windows_runtime')/'producer'
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from executor import read_projection_v1 as server
import test_projection_byte_budget as F
from test_read_projection_v1 import Fixtures,NOW,PRODUCER,COMMIT,Ed25519PrivateKey,FastAPI,http

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

S=module('gzip_actual_supply',RUNTIME/'supply_core.py')
C=module('gzip_actual_contract',RUNTIME/'contract_v1.py')
with patch.dict(sys.modules,{'supply_core':S,'contract_v1':C}):
    client=module('gzip_actual_refresh',(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/refresh_hub_status.py')


class Bounds(unittest.TestCase):
    def test_matching_fixed_wire_logical_and_ratio_limits(self):
        self.assertEqual(client.MAX_RESPONSE,server.MAX_BYTES)
        self.assertEqual(client.MAX_GZIP_LOGICAL_BYTES,server.MAX_GZIP_LOGICAL_BYTES)
        self.assertEqual(client.MAX_GZIP_RATIO,server.MAX_GZIP_RATIO)
        self.assertEqual(client.MAX_RESPONSE,50000)
        self.assertEqual(client.MAX_GZIP_LOGICAL_BYTES,256*1024)

    def test_exact_logical_bound_then_plus_one_rejected(self):
        seed=hashlib.shake_256(b'synthetic-gzip-bound').digest(4096)
        source=seed*64
        compressed=gzip.compress(source,mtime=0)
        self.assertLess(len(compressed),50000)
        self.assertEqual(client._decode_gzip(compressed),source)
        with self.assertRaisesRegex(ValueError,'expansion_limit'):
            client._decode_gzip(gzip.compress(source+b'x',mtime=0))

    def test_wire_limit_ratio_bomb_crc_and_truncation(self):
        with self.assertRaisesRegex(ValueError,'wire_size'):client._decode_gzip(b'x'*50001)
        with self.assertRaisesRegex(ValueError,'expansion_limit'):
            client._decode_gzip(gzip.compress(b'a'*10000,mtime=0))
        original=gzip.compress(b'{"simulation":{}}\n',mtime=0)
        for cut in (1,9,len(original)-1):
            with self.subTest(cut=cut),self.assertRaises(ValueError):client._decode_gzip(original[:cut])
        corrupt=bytearray(original);corrupt[-8]^=1
        with self.assertRaisesRegex(ValueError,'gzip_invalid'):client._decode_gzip(bytes(corrupt))

    def test_multiple_members_and_all_trailing_garbage_refused(self):
        original=gzip.compress(b'{"simulation":{}}\n',mtime=0)
        for suffix in (gzip.compress(b'{}',mtime=0),b'x',b'\x00',b'\x00'*8192):
            with self.subTest(suffix=len(suffix)),self.assertRaisesRegex(ValueError,'multiple_or_trailing'):
                client._decode_gzip(original+suffix)

    def test_response_encoding_duplicate_list_and_unsolicited_forms(self):
        class Response:pass
        for values in (['gzip','gzip'],['gzip, identity'],['br'],['gzip, gzip']):
            response=Response();response.headers=Message()
            for value in values:response.headers.add_header('Content-Encoding',value)
            with self.subTest(values=values),self.assertRaises(ValueError):client._content_encoding(response)
        response=Response();response.headers=Message();response.headers['Content-Encoding']='GZip'
        self.assertEqual(client._content_encoding(response),'gzip')

    def test_negotiation_explicit_only_no_star_qzero_or_ambiguous_gzip(self):
        self.assertFalse(server._explicit_gzip([]))
        self.assertFalse(server._explicit_gzip([(b'accept-encoding',b'*')]))
        self.assertFalse(server._explicit_gzip([(b'accept-encoding',b'gzip;q=0')]))
        self.assertTrue(server._explicit_gzip([(b'accept-encoding',b'br, GZIP;q=0.5')]))
        for value in (b'gzip;q=2',b'gzip;q=0,gzip;q=1',b'gzip;q=wat',b'gzip;q=1;extra=yes'):
            with self.subTest(value=value),self.assertRaises(ValueError):server._explicit_gzip([(b'accept-encoding',value)])


class FullVolume(F.Volume):
    def __init__(self,runs=4,rounds=32):
        super().__init__()
        with sqlite3.connect(self.consumer)as db:
            original=json.loads(db.execute('SELECT record FROM runs LIMIT 1').fetchone()[0])
            for i in range(3,runs):
                digest=f'{1000+i:064x}';rid='dry-'+f'{i:032x}'
                self.f.add_package(digest)
                record={**original,'package_sha256':digest,'run_id':rid}
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(digest,rid,'STOPPED','2026-10-23T11:03:00Z',F.encoded(record)))
        self.expand_rounds(rounds)

    def expand_rounds(self,total):
        path=self.root/F.DIGEST/'state/trades.dryrun.sqlite'
        # Two existing historical one-round runs remain distinct; no synthetic
        # continuity between trade IDs in different runs is inferred.
        with sqlite3.connect(path)as db:
            for tid in range(9,total-1):
                db.execute('INSERT INTO trades VALUES(?,?,?,?,?,?)',(tid,'SYNTHETICDiagnosticStrategy','ETH/USDT:USDT',0,0,'2026-10-23 11:42:00'))
                for side in ('buy','sell'):
                    oid=f'dry_run_{side}_ETH/USDT:USDT_{tid:08x}-0000-0000-0000-000000000000'
                    db.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',(tid,'ETH/USDT:USDT',oid,side,.008,'closed',0,'2026-10-23 11:40:00'))
            db.row_factory=sqlite3.Row
            tables={name:[dict(row)for row in db.execute('SELECT * FROM '+name)]for name in ('trades','orders')}
        raw=json.dumps(tables,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        control=self.root/F.DIGEST/'control/entry_gate.json'
        gate=json.loads(control.read_bytes());gate['snapshot_sha256']=hashlib.sha256(raw).hexdigest()
        control.write_bytes(F.encoded(gate))


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,'existing ASGI/crypto unavailable; Root integration gate remains')
class GzipASGI(unittest.TestCase):
    def setUp(self):self.v=FullVolume();self.addCleanup(self.v.close)
    def app(self,volume=None):
        v=volume or self.v;artifact=v.root/'PIPELINE.md';artifact.write_bytes(b'SYNTHETIC frozen pipeline')
        app=FastAPI();server.attach_read_routes(app,v.db,producer_id=PRODUCER,consumer_db=v.consumer,
            artifact_files={'PIPELINE.md':artifact},source_commit=COMMIT,engineering_root=v.engineering,clock=lambda:NOW)
        return app
    def get(self,encoding=b'gzip',volume=None,app=None):
        v=volume or self.v
        headers=[]if encoding is None else [(b'accept-encoding',encoding)]
        return asyncio.run(http(app or self.app(v),envelope=v.signature(),extra_headers=headers))
    def reply(self,raw,coding='gzip',extra_encodings=()):
        class Reply:
            status=200
            def __init__(self):
                self.headers=Message()
                if coding:self.headers.add_header('Content-Encoding',coding)
                for value in extra_encodings:self.headers.add_header('Content-Encoding',value)
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,limit):return raw[:limit]
        return Reply()
    def refresh(self,raw,coding='gzip',accept=True,extra_encodings=()):
        v=self.v;root=v.root/'producer-client'
        keys=root/'handoff/keys';keys.mkdir(parents=True,exist_ok=True)
        from cryptography.hazmat.primitives import serialization
        (keys/'producer_ed25519.pem').write_bytes(v.f.key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        (root/'handoff/HANDOFF.json').write_text(json.dumps({'producer_id':PRODUCER}))
        owner=self
        class Opener:
            def open(self,request,timeout):
                owner.assertEqual(request.get_header('Accept-encoding'),'gzip'if accept else None)
                value=json.loads(request.get_header('X-qf-read-envelope'));signature=bytes.fromhex(value.pop('signature'))
                v.f.key.public_key().verify(signature,C.canonical_bytes(value))
                owner.assertEqual((request.method,request.full_url,timeout),('GET',client.HUB+server.STATUS_PATH,20))
                return owner.reply(raw,coding,extra_encodings)
        class Clock:
            @staticmethod
            def now(tz):return NOW
        with patch.object(client,'opener',return_value=Opener()),patch.object(client,'datetime',Clock):
            result=client.refresh(root,accept_gzip=accept)
        return root,result

    def test_current_four_runs_full_32_rounds_real_signed_asgi_and_refresh(self):
        app=self.app();before=self.v.file_hashes();status,wire,headers=self.get(app=app)
        self.assertEqual(status,200);self.assertEqual(headers[b'content-encoding'],b'gzip')
        self.assertEqual(headers[b'vary'],b'Accept-Encoding');self.assertLessEqual(len(wire),50000)
        logical=client._decode_gzip(wire);self.assertGreater(len(logical),50000)
        value=json.loads(logical);rows=value['simulation']['result_events']
        self.assertEqual(len(rows),32);self.assertFalse(value['simulation']['result_truncated'])
        for row in rows:
            identity={'run_id':row['run_id'],'event_type':'ROUND_CLOSED','sequence':row['trade_id']}
            self.assertEqual(row['event_id'],'round-'+S.digest(identity))
            self.assertEqual(row['sequence'],row['trade_id'])
            self.assertEqual(S.digest([row['run_id'],'ROUND_CLOSED',row['trade_id']]),
                             S.digest([row['run_id'],row['result_type'],row['sequence']]))
        self.assertEqual(len(value['simulation']['prepared_runs']),4)
        self.assertEqual(len(value['intake']['packages']),32)
        self.assertEqual(len(value['intake']['events']),32)
        self.assertEqual(len(value['orders']['events']),16)
        self.assertTrue(value['intake']['truncated']);self.assertTrue(value['orders']['truncated'])
        expected=self.v.new.snapshot(self.v.signature(),gzip_transport=True)
        for field in ('api_source_commit','engineering_receipts'):value.pop(field)
        self.assertEqual(value,expected)
        self.assertEqual(self.v.file_hashes(),before)  # no original ledger/source mutations
        root,got=self.refresh(wire)
        self.assertEqual((root/'inbox/hub_status.http_body.gz').read_bytes(),wire)
        self.assertEqual((root/'inbox/hub_status.json').read_bytes(),logical)
        feedback=json.loads((root/'state/hub_feedback.json').read_bytes())
        self.assertEqual(got,json.loads(logical))
        self.assertEqual(feedback['source_sha256'],hashlib.sha256(logical).hexdigest())
        self.assertEqual(feedback['http_wire_sha256'],hashlib.sha256(wire).hexdigest())
        self.assertNotEqual(feedback['http_wire_sha256'],feedback['logical_sha256'])
        self.assertEqual(feedback['source_representation'],'HTTP_CONTENT_DECODED_JSON')
        self.assertEqual(feedback['http_content_encoding'],'gzip')

    def test_32_runs_32_rounds_remain_bounded_and_unknowns_not_green(self):
        v=FullVolume(runs=32);self.addCleanup(v.close)
        status,wire,_=self.get(volume=v);self.assertEqual(status,200)
        value=json.loads(client._decode_gzip(wire))
        self.assertEqual(len(value['simulation']['prepared_runs']),32)
        self.assertEqual(len(value['simulation']['result_events']),32)
        # Rows tie on prepared_at and are ordered by digest, so position says
        # nothing; check every run without native state by its run_id instead.
        states={row['run_id']:row['state'] for row in value['simulation']['result_sources']}
        for i in range(3,32):self.assertEqual(states['dry-'+f'{i:032x}'],'UNKNOWN')
        self.assertLessEqual(len(wire),50000)

    def test_old_client_identity_star_and_qzero_still_503_without_truncation(self):
        for encoding in (None,b'*',b'gzip;q=0',b'identity'):
            code,raw,headers=self.get(encoding)
            self.assertEqual(code,503);self.assertNotIn(b'content-encoding',headers)
            self.assertIn(b'read_projection_byte_limit',raw)
        code,_,_=asyncio.run(http(self.app(),extra_headers=[(b'accept-encoding',b'gzip')]))
        self.assertEqual(code,401)

    def test_final_logical_wire_and_ratio_guards_do_not_shrink_rows(self):
        with patch.object(server,'MAX_GZIP_LOGICAL_BYTES',50000):self.assertEqual(self.get()[0],503)
        with patch.object(server,'MAX_BYTES',100):self.assertEqual(self.get()[0],503)
        with patch.object(server,'MAX_GZIP_RATIO',1):self.assertEqual(self.get()[0],503)

    def test_plain_small_bytes_preserved_and_opt_in_unsolicited_or_noncanonical_refused(self):
        raw=server._status_response_bytes({'simulation':{},'generated_at':'2026-10-23T11:00:00Z'})
        root,_=self.refresh(raw,coding='identity',accept=False)
        self.assertEqual((root/'inbox/hub_status.json').read_bytes(),raw)
        feedback=json.loads((root/'state/hub_feedback.json').read_bytes())
        self.assertEqual(feedback['source_representation'],'HTTP_BODY_AS_RECEIVED')
        self.assertEqual(feedback['http_wire_sha256'],feedback['logical_sha256'])
        with self.assertRaisesRegex(ValueError,'unrequested_gzip'):self.refresh(gzip.compress(raw,mtime=0),accept=False)
        noncanonical=json.dumps(json.loads(raw),indent=2).encode()
        with self.assertRaisesRegex(ValueError,'not_canonical'):self.refresh(gzip.compress(noncanonical,mtime=0))

    def test_bad_transport_never_replaces_last_valid_three_cache_files(self):
        code,wire,_=self.get();self.assertEqual(code,200)
        root,_=self.refresh(wire)
        names=('inbox/hub_status.json','inbox/hub_status.http_body.gz','state/hub_feedback.json')
        before={name:(root/name).read_bytes()for name in names}
        for bad in (wire+gzip.compress(b'{}',mtime=0),wire+b'x',wire[:-1],
                    gzip.compress(b'a'*10000,mtime=0),b'x'*50001):
            with self.subTest(bytes=len(bad)),self.assertRaises(ValueError):self.refresh(bad)
            self.assertEqual({name:(root/name).read_bytes()for name in names},before)
        with self.assertRaisesRegex(ValueError,'duplicate_content_encoding'):
            self.refresh(wire,extra_encodings=('gzip',))
        self.assertEqual({name:(root/name).read_bytes()for name in names},before)

    def test_stale_fault_and_missing_source_semantics_and_times_survive_exactly(self):
        control=self.v.root/F.DIGEST/'control/entry_gate.json'
        original=json.loads(control.read_bytes())
        for fault,state in ((False,'STALE'),(True,'FAULT_RECORDED')):
            gate={**original,'observed_at':'2026-10-23T11:58:00Z',
                'valid_until':'2026-10-23T11:58:15Z','new_entries_allowed':False,
                'reconciliation':'UNKNOWN_OR_FAILED'if fault else'PASS'}
            control.write_bytes(F.encoded(gate))
            code,wire,_=self.get();self.assertEqual(code,200)
            doc=json.loads(client._decode_gzip(wire))
            self.assertEqual(doc['simulation']['state'],state)
            self.assertEqual(doc['simulation']['source_at'],'2026-10-23T11:58:00Z')
            self.assertFalse(doc['simulation']['native_observations'][0]['fresh'])
            expected=self.v.new.snapshot(self.v.signature(),gzip_transport=True)
            for field in ('api_source_commit','engineering_receipts'):doc.pop(field)
            self.assertEqual(doc,expected)
        control.unlink()
        code,wire,_=self.get();self.assertEqual(code,200)
        doc=json.loads(client._decode_gzip(wire))
        self.assertEqual(doc['simulation']['state'],'UNKNOWN')
        self.assertIsNone(doc['simulation']['source_at'])


if os.environ.get('QF_REQUIRE_ASGI')=='1'and(FastAPI is None or Ed25519PrivateKey is None):
    raise RuntimeError('required_ASGI_runtime_unavailable')
if __name__=='__main__':unittest.main(verbosity=2)
