"""Private synthetic inventory, real Ed25519; no network/live files/client adoption."""
import asyncio
import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
WORK=HERE
sys.path.insert(0,str(WORK))
import producer,executor
producer.__path__.insert(0,str(HERE/'producer'))
executor.__path__.insert(0,str(HERE/'executor'))
from producer import engineering_inventory_v1 as c
from executor import engineering_inventory_v1 as s
from executor import engineering_source_v1 as source
from producer.contract_v1 import ContractError,canonical,sha256,sign,strict_json
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
try:
    from fastapi import FastAPI
except ImportError:FastAPI=None

NOW=datetime(2026,10,23,6,tzinfo=timezone.utc)
PRODUCER='SYNTHETIC-only'


def metadata():
    return {'schema_version':1,'inventory_kind':'producer_core','source_version':'SYNTHETIC-1',
        'files':[{'path':'producer_core.py','role':'code','bytes':11,'sha256':'a'*64,'version':'SYNTHETIC'},
                 {'path':'requirements.txt','role':'dependency','bytes':10,'sha256':'b'*64,'version':'SYNTHETIC'},
                 {'path':'start.cmd','role':'startup','bytes':12,'sha256':'c'*64,'version':'SYNTHETIC'}],
        'entrypoints':[{'path':'start.cmd','requires':['producer_core.py','requirements.txt']}],
        'runtime_dependencies':[{'name':'python','version':'3.11.15'},{'name':'freqtrade','version':'2026.9'}]}


class Inventory(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=HERE);self.root=Path(self.tmp.name).resolve()
        self.key=Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.pub=self.key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
        self.receiver=s.InventoryReviewReceiver(self.root/'review',lambda p:self.pub,producer_id=PRODUCER,clock=lambda:NOW)
    def tearDown(self):self.tmp.cleanup()
    def request(self,value=None,nonce='1'*32,**changes):
        raw=canonical(metadata() if value is None else value)
        request=c.inventory_request(raw,producer_id=PRODUCER,generated_at='2026-10-23T06:00:00Z',nonce=nonce,signer=self.key)
        envelope=strict_json(request['headers'][c.HEADER].encode());envelope.update(changes)
        return canonical(sign(envelope,self.key)),raw
    def receive(self,**kw):
        head,raw=self.request(**kw);return self.receiver.receive(head,raw)

    def test_pure_constructor_fixed_vector_and_no_source_body(self):
        value=metadata()
        raw=c.inventory_document(source_version=value['source_version'],files=value['files'],
            entrypoints=value['entrypoints'],runtime_dependencies=value['runtime_dependencies'])
        head,expected=self.request()
        self.assertEqual(raw,expected)
        self.assertEqual(strict_json(head)['inventory_sha256'],sha256(raw))
        self.assertNotIn('source_body',strict_json(raw))
        tree=ast.parse((HERE/'producer/engineering_inventory_v1.py').read_bytes())
        forbidden={'open','exec','eval','compile','__import__'}
        self.assertFalse(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in forbidden for n in ast.walk(tree)))
        self.assertFalse(any(isinstance(n,(ast.Import,ast.ImportFrom)) and
            any(x in (getattr(n,'module','') or '') for x in ('os','subprocess','socket','urllib')) for n in ast.walk(tree)))

    def test_committed_real_ed25519_vectors(self):
        vectors=json.loads((HERE/'producer/engineering_inventory_vectors_v1.json').read_bytes())
        accepted=vectors['accepted']
        receipt=self.receiver.receive(accepted['envelope_utf8'].encode(),accepted['body_utf8'].encode())
        self.assertEqual(receipt['receipt_id'],accepted['receipt_id'])
        for row in vectors['rejected']:
            with self.subTest(vector=row['name']),self.assertRaisesRegex(ContractError,row['expected_contract_error']):
                self.receiver.receive(row['envelope_utf8'].encode(),row['body_utf8'].encode())

    def test_signed_inventory_does_not_freeze_or_create_source_policy(self):
        receipt=self.receive()
        self.assertEqual(receipt['status'],'RECEIVED_FOR_REVIEW')
        self.assertFalse(hasattr(self.receiver,'files'))
        with self.assertRaisesRegex(ContractError,'not_frozen'):
            source.SourceReviewReceiver(self.root/'review',lambda p:self.pub,producer_id=PRODUCER)
        self.assertFalse((self.receiver.directory/'sources').exists())

    def test_registered_key_is_required_and_no_registration_by_payload(self):
        head,raw=self.request()
        with patch.object(self.receiver,'key_lookup',side_effect=ContractError('producer_not_registered')):
            with self.assertRaisesRegex(ContractError,'auth'):self.receiver.receive(head,raw)
        for field in ('public_key','approval','freeze_policy'):
            with self.subTest(field=field),self.assertRaises(ContractError):self.receiver.receive(self.request(**{field:'SYNTHETIC'})[0],raw)
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_domain_method_path_producer_signature_and_time_bind(self):
        for changes in ({'domain':source.DOMAIN},{'path':source.PATH},{'method':'GET'},{'producer_id':'other'},
                        {'schema_version':True},{'inventory_bytes':True},{'nonce':'not-a-nonce'},
                        {'generated_at':'2026-10-23T06:00:01Z'},{'generated_at':'2026-10-23T05:54:59Z'}):
            with self.subTest(changes=changes),self.assertRaisesRegex(ContractError,'auth'):
                head,raw=self.request();envelope=strict_json(head);envelope.update(changes)
                self.receiver.receive(canonical(sign(envelope,self.key)),raw)
        head,raw=self.request();e=strict_json(head)
        other=Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        with self.assertRaisesRegex(ContractError,'auth'):self.receiver.receive(canonical(sign(e,other)),raw)
        head,raw=self.request(generated_at='2026-10-23T05:55:00Z')
        self.receiver.receive(head,raw)

    def test_exact_body_hash_size_and_canonical_json_no_float_null_or_duplicate(self):
        head,raw=self.request()
        with self.assertRaisesRegex(ContractError,'binding'):self.receiver.receive(head,raw+b' ')
        for bad in (raw+b' ',raw.replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1'),
                    raw.replace(b'"bytes":11',b'"bytes":11.0'),raw.replace(b'"bytes":11',b'"bytes":null'),b'\xef\xbb\xbf'+raw):
            e=strict_json(head);e.update(inventory_sha256=sha256(bad),inventory_bytes=len(bad))
            with self.subTest(bad=bad[:30]),self.assertRaises(ContractError):self.receiver.receive(canonical(sign(e,self.key)),bad)
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_reject_body_command_environment_and_unknown_fields(self):
        for key in ('source_body','source_base64','script','command','env','account','approved'):
            v=metadata();v[key]='SYNTHETIC'
            with self.subTest(key=key),self.assertRaises(ContractError):self.request(v)
        v=metadata();v['files'][0]['content']='print(1)'
        with self.assertRaises(ContractError):self.request(v)

    def test_relative_portable_metadata_paths_exclude_secrets_env_accounts_and_bulk(self):
        for path in ('D:/qf_thin/a.py','../a.py','a\\b.py','/a.py','./a.py','a/../b.py','NUL.py',
                     '.env','env.py','a/.env.json','keys/thing.py','api_key.json','credentials.py','accounts/a.py',
                     'data/a.py','logs/a.txt','cache/a.py','.venv/setup.py','private_key.py','x.sqlite3'):
            with self.subTest(path=path),self.assertRaises(ContractError):c.path_name(path)

    def test_duplicate_case_and_nfc_paths_rejected(self):
        for a,b in (('producer_core.py','PRODUCER_CORE.py'),('é.py','e\u0301.py')):
            v=metadata();v['files'][0]['path']=a;v['files'][1]['path']=b
            with self.subTest(a=a,b=b),self.assertRaisesRegex(ContractError,'duplicate'):self.request(v)

    def test_counts_sizes_safe_int_bool_and_aggregate_bounds(self):
        for amount in (True,-1,c.MAX_FILE+1,2**53):
            v=metadata();v['files'][0]['bytes']=amount
            with self.subTest(amount=amount),self.assertRaises(ContractError):self.request(v)
        v=metadata();row=v['files'][0]
        for count in (8,64):
            v['files']=[{**row,'path':f'p{i}.py','bytes':c.MAX_FILE} for i in range(count)]
            with self.subTest(count=count),self.assertRaises(ContractError):self.request(v)

    def test_entry_and_runtime_declarations_are_closed_references_not_argv(self):
        for change in (lambda v:v['entrypoints'][0].update(command='python x.py'),
                       lambda v:v['entrypoints'][0].update(path='missing.py'),
                       lambda v:v['entrypoints'][0].update(requires=['missing.py']),
                       lambda v:v['entrypoints'][0].update(requires=['start.cmd']),
                       lambda v:v['runtime_dependencies'][0].update(version='3.11;cmd'),
                       lambda v:v['runtime_dependencies'][0].update(name='https://example.test/x'),
                       lambda v:v['runtime_dependencies'].append({'name':'PYTHON','version':'3.11'})):
            v=metadata();change(v)
            with self.subTest(change=change),self.assertRaises(ContractError):self.request(v)

    def test_same_inventory_same_and_fresh_nonce_return_one_receipt(self):
        a=self.receive();b=self.receive();d=self.receive(nonce='2'*32)
        self.assertFalse(a['duplicate']);self.assertTrue(b['duplicate'] and d['duplicate'])
        self.assertEqual(a['receipt_id'],b['receipt_id']);self.assertEqual(a['receipt_id'],d['receipt_id'])
        self.assertEqual(len(list(self.receiver.inventories.iterdir())),1)

    def test_same_nonce_different_inventory_is_replay(self):
        self.receive();v=metadata();v['source_version']='SYNTHETIC-2'
        with self.assertRaisesRegex(ContractError,'nonce_replay'):self.receive(value=v)

    def test_inventory_source_and_nonce_disk_caps(self):
        self.receive();v=metadata();v['source_version']='SYNTHETIC-2'
        for target,name,value in ((s,'MAX_INVENTORIES',1),(s,'MAX_STORE',1),(s,'MAX_NONCES',1)):
            with patch.object(target,name,value),self.assertRaisesRegex(ContractError,'capacity'):self.receive(value=v,nonce='2'*32)
        with patch.object(self.receiver,'free_bytes',return_value=0),self.assertRaisesRegex(ContractError,'disk_reserve'):
            self.receive(nonce='2'*32)
        self.assertEqual(len(list(self.receiver.inventories.iterdir())),1)

    def test_prelink_nonce_failure_no_partial_binding_and_retry(self):
        head,raw=self.request();nonce=self.receiver.nonces/('1'*32+'.json')
        def fail(stage,target,**kw):
            self.assertEqual(strict_json(Path(stage).read_bytes()),{'inventory_sha256':sha256(raw)})
            self.assertFalse(nonce.exists());raise OSError('SYNTHETIC')
        with patch.object(source.os,'link',side_effect=fail),self.assertRaises(OSError):self.receiver.receive(head,raw)
        self.assertFalse(list(self.receiver.nonces.iterdir()));self.receiver.receive(head,raw)

    def test_storage_failure_cleans_only_own_stage_and_same_nonce_recovers(self):
        head,raw=self.request()
        with patch.object(s,'write_once',side_effect=OSError('SYNTHETIC')),self.assertRaises(OSError):self.receiver.receive(head,raw)
        self.assertFalse(list(self.receiver.inventories.iterdir()))
        self.assertFalse(any(p.name.startswith('.inventory-stage-') for p in self.receiver.directory.iterdir()))
        with patch.object(self.receiver,'free_bytes',return_value=0),self.assertRaisesRegex(ContractError,'disk_reserve'):
            self.receiver.receive(head,raw)
        self.assertFalse(list(self.receiver.inventories.iterdir()))
        self.receiver.receive(head,raw)

    def test_partial_nonce_stale_stage_and_corrupt_existing_are_never_overwritten(self):
        head,raw=self.request();nonce=self.receiver.nonces/('1'*32+'.json')
        source.write_once(nonce,b'')
        with self.assertRaises(ContractError):self.receiver.receive(head,raw)
        self.assertEqual(nonce.read_bytes(),b'');nonce.unlink()
        stage=self.receiver.directory/'.inventory-stage-SYNTHETIC';stage.mkdir()
        with self.assertRaisesRegex(ContractError,'reconcile'):self.receiver.receive(head,raw)
        stage.rmdir();self.receiver.receive(head,raw)
        stored=self.receiver.inventories/sha256(raw)/'inventory.json';stored.write_bytes(b'SYNTHETIC-CORRUPT')
        with self.assertRaisesRegex(ContractError,'existing_binding'):self.receiver.receive(head,raw)
        self.assertEqual(stored.read_bytes(),b'SYNTHETIC-CORRUPT')

    def test_concurrent_identical_inventory_has_one_publication(self):
        head,raw=self.request()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.receiver.receive(head,raw),range(4)))
        self.assertEqual(sum(not r['duplicate'] for r in results),1)

    def test_stream_is_capped_to_inventory_budget_and_total_deadline(self):
        class Request:
            async def stream(self):yield b'x'*(c.MAX_DOCUMENT+1)
        with self.assertRaisesRegex(ContractError,'limit'):asyncio.run(source.bounded_body(Request(),maximum=c.MAX_DOCUMENT))
        class Slow:
            async def stream(self):
                yield b'x';await asyncio.sleep(10)
        with patch.object(source,'BODY_TIMEOUT',.005),self.assertRaisesRegex(ContractError,'timeout'):
            asyncio.run(source.bounded_body(Slow(),maximum=c.MAX_DOCUMENT))

    def test_producer_namespaces_and_symlinked_parents(self):
        other=s.InventoryReviewReceiver(self.root/'review',lambda p:self.pub,producer_id='SYNTHETIC-other')
        self.assertNotEqual(self.receiver.directory,other.directory)
        alias=self.root/'alias';alias.symlink_to(self.root/'review',target_is_directory=True)
        with self.assertRaises(ContractError):s.InventoryReviewReceiver(alias/'child',lambda p:self.pub,producer_id=PRODUCER)


async def http(app,request,*,headers=None,scheme='https',path=None):
    sent=[];delivered=False
    async def receive():
        nonlocal delivered
        if delivered:return {'type':'http.disconnect'}
        delivered=True;return {'type':'http.request','body':request['body'],'more_body':False}
    async def send(message):sent.append(message)
    scope={'type':'http','asgi':{'version':'3.0'},'http_version':'1.1','method':'POST','scheme':scheme,
        'path':path or request['path'],'raw_path':(path or request['path']).encode(),'query_string':b'',
        'headers':[(k.encode(),v.encode()) for k,v in (request['headers'] if headers is None else headers).items()],
        'client':('127.0.0.1',1),'server':('SYNTHETIC',443)}
    await app(scope,receive,send)
    return next(m['status'] for m in sent if m['type']=='http.response.start'),b''.join(m.get('body',b'') for m in sent if m['type']=='http.response.body')


class Routes(unittest.TestCase):
    @unittest.skipIf(FastAPI is None,'FastAPI unavailable; same-router ASGI inventory remains UNVERIFIED')
    def test_inventory_only_router_source_zip_absent_and_unsigned_unauthorized(self):
        fixture=Inventory();fixture.setUp()
        try:
            app=FastAPI();app.include_router(source.source_router(inventory_receiver=fixture.receiver))
            req=c.inventory_request(canonical(metadata()),producer_id=PRODUCER,generated_at='2026-10-23T06:00:00Z',nonce='1'*32,signer=fixture.key)
            self.assertEqual(asyncio.run(http(app,req))[0],200)
            self.assertEqual(asyncio.run(http(app,req,headers={'content-type':'application/json'}))[0],401)
            self.assertEqual(asyncio.run(http(app,req,path=source.PATH))[0],404)
            self.assertNotIn(source.PATH,app.openapi()['paths'])
        finally:fixture.tearDown()


if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Inventory),
                             unittest.defaultTestLoader.loadTestsFromTestCase(Routes)])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
