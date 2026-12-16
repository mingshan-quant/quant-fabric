"""Synthetic readonly ledgers; real Ed25519, no network/listener/production DB.

Missing installed dependencies are explicit UNVERIFIED skips, never mocked
signature successes. All times, keys, packages, orders and commits here are
test fixtures and do not claim any actual simulation or delivery receipt.
"""
import asyncio
import ast
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from producer.contract_v1 import ContractError, canonical, sha256, sign
from executor.read_projection_v1 import (ARTIFACT_PATH, DOMAIN, HEADER, STATUS_PATH,
    ARTIFACT_NAMES, ReadProjection, _file_snapshot, _readonly, attach_read_routes)

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None
try:
    from fastapi import FastAPI
except ImportError:
    FastAPI = None

NOW = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
PRODUCER = "SYNTHETIC-read-producer"
COMMIT = "1" * 40
DIGEST = "a" * 64
OTHER = "b" * 64


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


class Fixtures:
    def setup_fixture(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.db = self.root / "intake.sqlite3"
        self.consumer = self.root / "consumer.sqlite3"
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.Raw,
            serialization.PublicFormat.Raw).hex()
        with sqlite3.connect(self.db) as c:
            c.executescript("""CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT);
                CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,
                    reason TEXT,checks TEXT,manifest BLOB,archive BLOB);
                CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);""")
            c.execute("INSERT INTO producers VALUES(?,?,?)", (PRODUCER, self.pub, "SYNTHETIC"))
        self.projection = ReadProjection(self.db, producer_id=PRODUCER,
            consumer_db=self.consumer, clock=lambda: NOW)

    def envelope(self, path=STATUS_PATH, *, signing_key=None, **changes):
        value = {"schema_version": 1, "domain": DOMAIN, "method": "GET", "path": path,
            "query": "", "producer_id": PRODUCER, "generated_at": "2026-10-23T12:00:00Z",
            "nonce": "c" * 32}
        value.update(changes)
        return canonical(sign(value, signing_key or self.key))

    def add_package(self, digest=DIGEST, producer=PRODUCER):
        receipt = "package-" + digest
        manifest = {"strategy_class": "SYNTHETICDiagnosticStrategy", "test": True,
            "generated_at": "2026-10-23T11:00:00Z", "expires_at": "2026-10-24T11:00:00Z",
            "signature": "d" * 128, "private_key": "SYNTHETIC-MUST-NOT-LEAK"}
        checks = {"signature": "PASS", "code_isolation": "NOT_LOADED",
            "qualification": "UNKNOWN", "private_key": "SYNTHETIC-MUST-NOT-LEAK"}
        with sqlite3.connect(self.db) as c:
            c.execute("INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)", (digest, producer, receipt,
                "VERIFIED", "awaiting_isolated_dryrun", encoded(checks), encoded(manifest), b"NEVER-RETURN-ARCHIVE"))
            for state, at in (("RECEIVED", "2026-10-23T11:01:00+00:00"),
                              ("VERIFIED", "2026-10-23T11:02:00+00:00")):
                c.execute("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)", (receipt,state,at,"SYNTHETIC"))

    def add_consumer(self):
        record = {"schema_version": 1, "producer_id": PRODUCER, "package_sha256": DIGEST,
            "run_id": "SYNTHETIC-run", "strategy_class": "SYNTHETICDiagnosticStrategy",
            "mode": "DRYRUN", "isolation": "NOT_RUN", "loaded_runtime": "UNKNOWN",
            "risk_guardian": "NOT_IMPLEMENTED", "local_secret": "SYNTHETIC-MUST-NOT-LEAK"}
        order = {"package_sha256": DIGEST, "run_id": "SYNTHETIC-run",
            "strategy_class": "SYNTHETICDiagnosticStrategy", "pair": "BNB/USDT:USDT",
            "order_id": "SYNTHETIC-order", "trade_id": 1, "status": "closed", "signal_at": "UNKNOWN",
            "order_at": "2026-10-23T11:05:00Z", "snapshot_sha256": "e" * 64,
            "mode": "DRYRUN", "account_key": "SYNTHETIC-MUST-NOT-LEAK"}
        with sqlite3.connect(self.consumer) as c:
            c.executescript("""CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB);
                CREATE TABLE order_events(event_id TEXT PRIMARY KEY,run_id TEXT,body BLOB);""")
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (DIGEST, "SYNTHETIC-run", "PREPARED",
                "2026-10-23T11:03:00Z", encoded(record)))
            c.execute("INSERT INTO order_events VALUES(?,?,?)", ("e" * 64, "SYNTHETIC-run", encoded(order)))
            c.execute("INSERT INTO order_events VALUES(?,?,?)", ("f" * 64, "SYNTHETIC-other-run", encoded(order)))


@unittest.skipIf(Ed25519PrivateKey is None, "cryptography unavailable; real signed reads UNVERIFIED")
class SignedReads(Fixtures, unittest.TestCase):
    def setUp(self): self.setup_fixture()
    def tearDown(self): self.tmp.cleanup()

    def test_order_must_match_its_own_run_package_and_class(self):
        self.add_package(); self.add_package(OTHER); self.add_consumer()
        with sqlite3.connect(self.consumer) as c:
            original = json.loads(c.execute('SELECT body FROM order_events WHERE event_id=?', ('e'*64,)).fetchone()[0])
        for changes in ({'package_sha256':OTHER}, {'strategy_class':'OtherReceivedClass'}):
            with self.subTest(changes=changes), sqlite3.connect(self.consumer) as c:
                c.execute('UPDATE order_events SET body=? WHERE event_id=?', (encoded({**original, **changes}), 'e'*64))
            value = self.projection.snapshot(self.envelope())
            self.assertEqual(value['simulation']['consumer_source'], 'UNKNOWN')
            self.assertEqual(value['orders']['events'], [])

    def test_prepared_class_must_match_received_manifest(self):
        self.add_package(); self.add_consumer()
        with sqlite3.connect(self.consumer) as c:
            record = json.loads(c.execute('SELECT record FROM runs').fetchone()[0])
            record['strategy_class'] = 'WrongPreparedClass'
            c.execute('UPDATE runs SET record=?', (encoded(record),))
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(value['simulation']['consumer_source'], 'UNKNOWN')
        self.assertEqual(value['simulation']['prepared_runs'], [])

    def test_empty_sources_unknown_and_no_database_created(self):
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(value["intake"]["state"], "UNKNOWN")
        for name in ("simulation", "orders", "reconcile"):
            self.assertEqual(value[name]["state"], "UNKNOWN")
        self.assertTrue(all(x["source_at"] is None for x in value["source_list"]))
        self.assertFalse(self.consumer.exists())

    def test_real_signature_scope_source_times_and_no_secrets(self):
        self.add_package(); self.add_package(OTHER, "SYNTHETIC-other")
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(len(value["intake"]["packages"]), 1)
        self.assertEqual(value["intake"]["packages"][0]["package_sha256"], DIGEST)
        self.assertEqual(value["intake"]["source_at"], "2026-10-23T11:02:00Z")
        self.assertEqual(value["simulation"]["state"], "UNKNOWN")
        raw = encoded(value)
        for forbidden in (b"MUST-NOT-LEAK", b"NEVER-RETURN-ARCHIVE", self.pub.encode(), b'"signature":"dddd'):
            self.assertNotIn(forbidden, raw)

    def test_request_replay_is_readonly_does_not_refresh_evidence(self):
        self.add_package()
        before = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        signed = self.envelope()
        first = self.projection.snapshot(signed)
        second = self.projection.snapshot(signed)
        self.assertEqual(first, second)
        after = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        self.assertEqual(before, after)
        self.projection.clock = lambda: NOW + timedelta(seconds=100)
        refreshed = self.projection.snapshot(signed)
        self.assertNotEqual(refreshed["generated_at"], first["generated_at"])
        self.assertEqual(refreshed["source_list"], first["source_list"])

    def test_missing_registration_pending_and_never_registers(self):
        with sqlite3.connect(self.db) as c: c.execute("DELETE FROM producers")
        with self.assertRaisesRegex(ContractError, "registration_pending"):
            self.projection.snapshot(self.envelope())
        missing = ReadProjection(self.root / "absent.sqlite3", producer_id=PRODUCER, clock=lambda: NOW)
        with self.assertRaisesRegex(ContractError, "registration_pending"): missing.snapshot(self.envelope())
        self.assertFalse(missing.intake_db.exists())

    def test_forgery_and_all_bound_fields_rejected(self):
        other = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        bad = [self.envelope(signing_key=other), self.envelope(producer_id="SYNTHETIC-other"),
            self.envelope(domain="other.domain"), self.envelope(path="/api/research/other"),
            self.envelope(query="x=1"), self.envelope(method="POST"), self.envelope(nonce="old-pairing-nonce"),
            self.envelope(schema_version=True), self.envelope(extra="unbound")]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ContractError): self.projection.snapshot(raw)
        for kw in ({"query":b"x=1"}, {"method":"POST"}, {"path":"/other"}):
            with self.subTest(kw=kw), self.assertRaises(ContractError): self.projection.snapshot(self.envelope(), **kw)

    def test_expired_and_future_windows_rejected_including_bad_time(self):
        for stamp in ("2026-10-23T11:54:59Z", "2026-10-23T12:00:01Z", "2026-10-23T12:05:01Z", "2026-10-23T12:00:00+00:00", "invalid"):
            with self.subTest(stamp=stamp), self.assertRaises(ContractError):
                self.projection.snapshot(self.envelope(generated_at=stamp))
        for stamp in ("2026-10-23T11:55:00Z", "2026-10-23T12:00:00Z"):
            self.projection.snapshot(self.envelope(generated_at=stamp))

    def test_only_exact_canonical_envelope_no_duplicate_keys(self):
        raw = self.envelope()
        bad = [b" " + raw, json.dumps(json.loads(raw), indent=2).encode(),
            raw.replace(b'{', b'{"nonce":"'+b"c"*32+b'",', 1), b"x" * 4097]
        for item in bad:
            with self.subTest(raw=item), self.assertRaises(ContractError): self.projection.snapshot(item)

    def test_preparation_never_claims_actual_simulation_and_orders_separate(self):
        self.add_package(); self.add_consumer()
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(value["simulation"]["state"], "UNKNOWN")
        self.assertEqual(value["simulation"]["prepared_runs"][0]["status"], "PREPARED")
        self.assertIsNone(value["simulation"]["source_at"])
        self.assertEqual(len(value["orders"]["events"]), 1)
        self.assertEqual(value["orders"]["source_at"], "2026-10-23T11:05:00Z")
        self.assertEqual(value["reconcile"]["state"], "UNKNOWN")
        self.assertNotIn(b"MUST-NOT-LEAK", encoded(value))

    def test_dryrun_event_keeps_real_receipt_hash_no_reconcile_inference(self):
        self.add_package()
        with sqlite3.connect(self.db) as c:
            c.execute("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)",
                ("package-"+DIGEST, "DRYRUN", "2026-10-23T11:06:00Z", "f" * 64))
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(value["simulation"]["execution_events"][0]["evidence"], "f" * 64)
        self.assertEqual(value["simulation"]["source_at"], "2026-10-23T11:06:00Z")
        self.assertEqual(value["reconcile"]["state"], "UNKNOWN")

    def test_corrupt_optional_source_isolated_and_intake_still_readable(self):
        self.add_package(); self.consumer.write_bytes(b"SYNTHETIC-corrupt")
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(value["intake"]["state"], "RECORDED")
        self.assertEqual(value["simulation"]["consumer_source"], "UNKNOWN")

    def test_sql_connection_cannot_write_and_symlink_sources_rejected(self):
        with _readonly(self.db) as conn:
            with self.assertRaises(sqlite3.OperationalError): conn.execute("DELETE FROM producers")
        link = self.root / "linked.sqlite3"; link.symlink_to(self.db)
        projection = ReadProjection(link, producer_id=PRODUCER, clock=lambda: NOW)
        with self.assertRaisesRegex(ContractError, "file_boundary"): projection.snapshot(self.envelope())

    def test_row_limits_are_explicit(self):
        self.add_package()
        with sqlite3.connect(self.db) as c:
            c.executemany("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)", [
                ("package-" + DIGEST, "VERIFIED", "2026-10-23T11:02:00Z", "SYNTHETIC") for _ in range(40)])
        value = self.projection.snapshot(self.envelope())
        self.assertEqual(len(value["intake"]["events"]), 32)
        self.assertTrue(value["intake"]["truncated"])


class FileBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name).resolve()
    def tearDown(self): self.tmp.cleanup()

    def test_API_fixed_artifact_names_remain_within_receiver_allowlist(self):
        source=Path(__file__).resolve().parents[1]/'executor/api_v1.py'
        tree=ast.parse(source.read_bytes());names=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.Assign):
                for target in node.targets:
                    if isinstance(target,ast.Name) and target.id=='artifacts' and isinstance(node.value,ast.Dict):
                        names.update(ast.literal_eval(k) for k in node.value.keys)
                    elif isinstance(target,ast.Subscript) and isinstance(target.value,ast.Name) and target.value.id=='artifacts':
                        names.add(ast.literal_eval(target.slice))
            elif isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='artifacts' and node.func.attr=='update':
                names.update(ast.literal_eval(k) for k in node.args[0].keys)
        self.assertTrue(names <= ARTIFACT_NAMES)

    def test_finite_regular_file_exact_bytes(self):
        path = self.root / "PIPELINE.md"; path.write_bytes(b"SYNTHETIC" * 100)
        self.assertEqual(_file_snapshot(path), path.read_bytes())
        path.write_bytes(b"x" * 50_000); self.assertEqual(len(_file_snapshot(path)), 50_000)
        for value in (b"", b"x" * 50_001):
            path.write_bytes(value)
            with self.assertRaisesRegex(ContractError, "file_boundary"): _file_snapshot(path)

    def test_symlink_parent_directory_hardlink_and_fifo_rejected(self):
        target = self.root / "target"; target.mkdir()
        file = target / "PIPELINE.md"; file.write_bytes(b"SYNTHETIC")
        link = self.root / "linked"; link.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(ContractError, "symlink"): _file_snapshot(link / file.name)
        direct = self.root / "direct"; direct.symlink_to(file)
        with self.assertRaisesRegex(ContractError, "symlink"): _file_snapshot(direct)
        hard = self.root / "hard"; os.link(file, hard)
        with self.assertRaisesRegex(ContractError, "file_boundary"): _file_snapshot(hard)
        fifo = self.root / "fifo"; os.mkfifo(fifo)
        with self.assertRaisesRegex(ContractError, "file_boundary"): _file_snapshot(fifo)


async def http(app, path=STATUS_PATH, *, envelope=None, scheme="https", query=b"", raw=b"", method="GET", extra_headers=(), more_body=False):
    sent = []; delivered = False
    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type":"http.request", "body":raw, "more_body":more_body}
        return {"type":"http.disconnect"}
    async def send(message): sent.append(message)
    headers = list(extra_headers)
    if envelope is not None: headers.append((HEADER.encode(), envelope))
    scope = {"type":"http", "asgi":{"version":"3.0"}, "http_version":"1.1", "method":method,
        "scheme":scheme, "path":path, "raw_path":path.encode(), "query_string":query,
        "headers":headers, "client":("127.0.0.1",1234), "server":("synthetic",443)}
    await app(scope, receive, send)
    start = next(x for x in sent if x["type"] == "http.response.start")
    body = b"".join(x.get("body",b"") for x in sent if x["type"] == "http.response.body")
    return start["status"], body, dict(start["headers"])


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,
                 "FastAPI/cryptography unavailable; real signed HTTP reads UNVERIFIED")
class ReadRoutes(Fixtures, unittest.TestCase):
    def setUp(self):
        self.setup_fixture()
        self.file = self.root / "PIPELINE.md"; self.file.write_bytes(b"SYNTHETIC pipeline")
        self.app = FastAPI()
        self.app.get("/original-health")(lambda: {"preserved":True})
        attach_read_routes(self.app, self.db, producer_id=PRODUCER, artifact_files={"PIPELINE.md":self.file},
            source_commit=COMMIT, clock=lambda: NOW)
        self.file_url = f"{ARTIFACT_PATH}/{COMMIT}/PIPELINE.md"
    def tearDown(self): self.tmp.cleanup()

    def commission_packet(self,producer=PRODUCER,rate='.0005',observed='2026-10-23T11:59:00Z'):
        import base64
        body=canonical({'symbol':'ETHUSDT','makerCommissionRate':'.0002','takerCommissionRate':rate})
        return canonical({'schema_version':1,'producer_id':producer,'account_scope':['LIVE','binance','SYNTHETIC'],
            'reader_source_commit':'5'*40,'valid_until':'2026-10-23T12:05:00Z','original_sources':[
                {'endpoint':'/fapi/v1/commissionRate','received_at':observed,
                 'bytes':len(body),'sha256':sha256(body),'body_base64':base64.b64encode(body).decode()}]})

    def test_current_commission_uses_same_actor_signed_read_and_retains_unknown(self):
        import base64,copy
        source=self.root/'COMMISSION_CURRENT.json'
        original=self.commission_packet();packet=json.loads(original);source.write_bytes(original)
        app=FastAPI();attach_read_routes(app,self.db,producer_id=PRODUCER,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        self.assertEqual(asyncio.run(http(app))[0],401)
        code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(code,200);quote=json.loads(raw)['execution_commission']
        self.assertEqual(quote['state'],'AVAILABLE')
        self.assertEqual(base64.b64decode(quote['body_base64']),original)
        self.assertEqual(quote['sha256'],sha256(original));self.assertEqual(source.read_bytes(),original)
        bad=[]
        for key,value in [('producer_id','SYNTHETIC-other'),('schema_version',True),
                          ('valid_until','2026-10-23T12:00:00Z'),('reader_source_commit','unknown')]:
            doc=copy.deepcopy(packet);doc[key]=value;bad.append(doc)
        for key,value in [('received_at','2026-10-23T12:00:01Z'),('endpoint','/fapi/v1/account'),
                          ('headers',{'key':'SYNTHETIC-MUST-NOT-LEAK'}),('sha256','0'*64)]:
            doc=copy.deepcopy(packet);doc['original_sources'][0][key]=value;bad.append(doc)
        secret=canonical({'symbol':'ETHUSDT','makerCommissionRate':'SYNTHETIC-MUST-NOT-LEAK','takerCommissionRate':'.0005'})
        doc=copy.deepcopy(packet);doc['original_sources'][0].update(bytes=len(secret),sha256=sha256(secret),body_base64=base64.b64encode(secret).decode());bad.append(doc)
        secret=canonical({'symbol':'ETHUSDT','makerCommissionRate':'.0002','takerCommissionRate':'.0005','rpiCommissionRate':'SYNTHETIC-MUST-NOT-LEAK'})
        doc=copy.deepcopy(packet);doc['original_sources'][0].update(bytes=len(secret),sha256=sha256(secret),body_base64=base64.b64encode(secret).decode());bad.append(doc)
        for doc in bad:
            with self.subTest(doc=doc):
                source.write_bytes(canonical(doc));code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
                self.assertEqual(code,200);self.assertEqual(json.loads(raw)['execution_commission'],{'state':'UNKNOWN'})
                self.assertNotIn(b'SYNTHETIC-MUST-NOT-LEAK',raw)
        source.unlink();code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(code,200);self.assertEqual(json.loads(raw)['execution_commission'],{'state':'UNKNOWN'})
        self.assertFalse(self.consumer.exists())

    def test_candidate_commission_is_separate_and_requires_signed_status(self):
        import base64
        source=self.root/'COMMISSION_CURRENT.json'
        candidate=self.root/'COMMISSION_CANDIDATE.json'
        old=self.commission_packet()
        new=canonical(dict(json.loads(old),reader_source_commit='6'*40))
        source.write_bytes(old)
        candidate.write_bytes(new)
        app=FastAPI()
        attach_read_routes(app,self.db,producer_id=PRODUCER,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        self.assertEqual(asyncio.run(http(app))[0],401)
        code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(code,200)
        doc=json.loads(raw)
        self.assertEqual(base64.b64decode(doc['execution_commission']['body_base64']),old)
        self.assertEqual(base64.b64decode(doc['execution_commission_candidate']['body_base64']),new)
        candidate.write_bytes(b'broken')
        code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(code,200)
        doc=json.loads(raw)
        self.assertEqual(doc['execution_commission_candidate'],{'state':'UNKNOWN'})
        self.assertEqual(base64.b64decode(doc['execution_commission']['body_base64']),old)

    def test_paper_incumbent_commission_is_optional_after_both_live_offers(self):
        from executor import read_projection_v1 as projection

        source=self.root/'COMMISSION_CURRENT.json'
        candidate=self.root/'COMMISSION_CANDIDATE.json'
        incumbent=self.root/'COMMISSION_PAPER_INCUMBENT.json'
        old=self.commission_packet()
        current=canonical(dict(json.loads(old),reader_source_commit='6'*40))
        for path,raw in ((source,current),(candidate,current),(incumbent,old)):
            path.write_bytes(raw)
        app=FastAPI()
        attach_read_routes(app,self.db,producer_id=PRODUCER,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        self.assertEqual(asyncio.run(http(app))[0],401)
        status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        paired=json.loads(raw)
        field='execution_commission_paper_incumbent'
        self.assertEqual(paired[field]['sha256'],sha256(old))
        self.assertEqual(paired['execution_commission']['sha256'],sha256(current))
        self.assertEqual(paired['execution_commission_candidate']['sha256'],sha256(current))

        fits=projection._fits
        with patch.object(projection,'_fits',side_effect=lambda result,gzip:field not in result and fits(result,gzip)):
            status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        limited=json.loads(raw)
        self.assertNotIn(field,limited)
        self.assertEqual(limited['execution_commission'],paired['execution_commission'])
        self.assertEqual(limited['execution_commission_candidate'],paired['execution_commission_candidate'])

        candidate.unlink()
        status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['execution_commission_candidate'],paired['execution_commission'])
        with patch.object(projection,'_fits',side_effect=lambda result,gzip:
            'execution_commission_candidate' not in result and fits(result,gzip)):
            status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        self.assertNotIn('execution_commission_candidate',json.loads(raw))
        self.assertEqual(json.loads(raw)['execution_commission'],paired['execution_commission'])

        for bad_old in (
            current,
            canonical(dict(json.loads(old),account_scope=['LIVE','binance','FOREIGN'])),
            canonical(dict(json.loads(old),valid_until='2026-10-23T11:59:00Z')),
            b'broken',
        ):
            incumbent.write_bytes(bad_old)
            status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
            self.assertEqual(status,200)
            self.assertNotIn('execution_commission_candidate',json.loads(raw))
        incumbent.write_bytes(old)
        source.write_bytes(canonical(dict(json.loads(current),valid_until='2026-10-23T11:59:00Z')))
        status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['execution_commission'],{'state':'UNKNOWN'})
        self.assertNotIn('execution_commission_candidate',json.loads(raw))
        source.write_bytes(current)
        candidate.write_bytes(b'broken')
        status,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['execution_commission_candidate'],{'state':'UNKNOWN'})

    def test_candidate_fee_signed_hub_to_mini_preserves_current_cache(self):
        from io import BytesIO
        import refresh_hub_status as H
        import supply_core as S
        from generated_return_package import original_status_read, status_original

        actor='research-01'
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO producers VALUES(?,?,?)',(actor,self.pub,'SYNTHETIC'))
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=actor))
        source=self.root/'COMMISSION_CURRENT.json'
        candidate=self.root/'COMMISSION_CANDIDATE.json'
        old=self.commission_packet(producer=actor)
        new=canonical(dict(json.loads(old),reader_source_commit='6'*40))
        source.write_bytes(old)
        candidate.write_bytes(new)
        app=FastAPI()
        attach_read_routes(app,self.db,producer_id=actor,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        class Adapter:
            def open(self,request,timeout):
                envelope=request.get_header('X-qf-read-envelope').encode()
                code,raw,_=asyncio.run(http(app,envelope=envelope))
                if code!=200:raise ValueError('fixture_signed_status_rejected')
                response=BytesIO(raw)
                response.status=code
                return response
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return NOW
        scope=dict(account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='6'*40)
        pairs=['ETH/USDT:USDT']
        with patch.object(H,'datetime',Clock),patch.object(H.time,'sleep'), \
             patch.object(S,'now',return_value=NOW.isoformat()):
            H._native_execution_commission_inputs(self.root,dict(execution_commission_read=scope),
                signer=self.key,opener_factory=lambda:Adapter(),rule_pairs=pairs,candidate_fee_stage=True)
        proof=original_status_read(self.root,new,scope,pairs,candidate_fee_stage=True)
        self.assertEqual(status_original(self.root,proof,new,actor)['producer_id'],actor)
        self.assertEqual((self.root/'state/candidate_execution_commission/CURRENT.json').read_bytes(),new)
        self.assertFalse((self.root/'state/paper_execution_commission/CURRENT.json').exists())
        self.assertEqual(source.read_bytes(),old)

    def test_policy_recheck_commits_rotated_quote_only_with_its_own_authenticated_response(self):
        from io import BytesIO
        import refresh_hub_status as H
        import supply_core as S
        from generated_return_package import _signing_fee_original, original_status_read, status_original

        actor='research-01'
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO producers VALUES(?,?,?)',(actor,self.pub,'SYNTHETIC'))
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':actor})
        source=self.root/'COMMISSION_CURRENT.json'
        old=self.commission_packet(producer=actor)
        new=canonical(dict(json.loads(old),valid_until='2026-10-23T12:06:00Z'))
        source.write_bytes(old)
        app=FastAPI()
        attach_read_routes(app,self.db,producer_id=actor,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)

        class Adapter:
            def open(self, request, timeout):
                envelope=request.get_header('X-qf-read-envelope').encode()
                code,raw,_=asyncio.run(http(app,envelope=envelope))
                if code!=200:
                    raise ValueError('fixture_signed_status_rejected')
                response=BytesIO(raw)
                response.status=code
                return response

        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return NOW

        scope={'account_scope':['LIVE','binance','SYNTHETIC'],'reader_source_commit':'5'*40}
        pairs=['ETH/USDT:USDT']
        saved=self.root/'state/paper_execution_commission/CURRENT.json'

        def read(recheck=None):
            return H._native_execution_commission_inputs(self.root,{'execution_commission_read':scope},
                signer=self.key,opener_factory=Adapter,rule_pairs=pairs,policy_recheck=recheck)

        accepted=[]
        def validate(document, at):
            self.assertEqual(at,NOW)
            accepted.append(document['execution_commission']['sha256'])

        with patch.object(H,'datetime',Clock),patch.object(H.time,'sleep'),patch.object(S,'now',return_value=NOW.isoformat()):
            read()
            prior=original_status_read(self.root,old,scope,pairs)
            source.write_bytes(new)
            read((S.digest(old),prior['sha256'],validate))
            paired=original_status_read(self.root,new,scope,pairs)
            self.assertEqual(saved.read_bytes(),new)
            self.assertEqual(accepted,[S.digest(new)])
            self.assertEqual(status_original(self.root,prior,old,actor)['producer_id'],actor)
            with self.assertRaisesRegex(ValueError,'authenticated_fee_transport_changed'):
                status_original(self.root,paired,old,actor)
            def receipt(packet):
                pin=S.digest(packet)
                return dict(sha256=pin,source_ref='inbox/execution_commission/'+pin+'.json',
                            valid_until=json.loads(packet)['valid_until'])

            def original(ref):
                raw=(self.root/ref['path']).read_bytes()
                self.assertEqual(S.digest(raw),ref['sha256'])
                return raw

            policy=dict(scope,mode='ROOT_REGISTERED_PROBE_V1',schema_version=2,producer_id=actor,
                        pairs=pairs,plan_sha256='b'*64,plan_valid_until='2026-10-24T12:00:00Z')
            frozen=receipt(old)
            deploy=dict(execution_fee_quote=frozen,execution_commission_read=policy,producer_id=actor,
                        signing_fee_valid_until=frozen['valid_until'])
            inputs=dict(execution_fee_quote=receipt(new),policy_status_ref=paired,pairs=pairs)
            self.assertEqual(_signing_fee_original(self.root,deploy,inputs,original,NOW),new)
            with self.assertRaisesRegex(ValueError,'return_prepare_signing_quote_changed'):
                _signing_fee_original(self.root,deploy,inputs,original,NOW+timedelta(minutes=5))
            altered=canonical(dict(json.loads(self.commission_packet(producer=actor,rate='.0008')),
                                   valid_until='2026-10-23T12:06:00Z'))
            changed=receipt(altered)
            (self.root/changed['source_ref']).write_bytes(altered)
            with self.assertRaisesRegex(ValueError,'return_prepare_signing_quote_changed'):
                _signing_fee_original(self.root,deploy,dict(inputs,execution_fee_quote=changed),original,NOW)
            with self.assertRaisesRegex(ValueError,'native_return_policy_read_source_changed'):
                read((S.digest(old),prior['sha256'],validate))
            source.write_bytes(old)
            with self.assertRaisesRegex(ValueError,'native_return_policy_read_fee_regressed'):
                read((S.digest(new),paired['sha256'],validate))
            self.assertEqual(saved.read_bytes(),new)
            self.assertEqual(original_status_read(self.root,new,scope,pairs),paired)

    def test_current_commission_cannot_displace_existing_status_at_either_byte_boundary(self):
        import base64,gzip,random
        from executor.read_projection_v1 import MAX_BYTES,MAX_GZIP_LOGICAL_BYTES,_status_response_bytes
        from executor.cost_status_v1 import _fits
        source=self.root/'COMMISSION_CURRENT.json'
        source.write_bytes(self.commission_packet());app=FastAPI()
        attach_read_routes(app,self.db,producer_id=PRODUCER,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        seed=base64.b64encode(random.Random(0).randbytes(16000)).decode()
        for compressed in(False,True):
            for reserve in(80,2):
                with self.subTest(compressed=compressed,reserve=reserve):
                    base={'producer_id':PRODUCER,'generated_at':'2026-10-23T12:00:00Z',
                          'original_business_rows':[{'id':'SYNTHETIC-PRESERVE','payload':''}]}
                    limit=MAX_GZIP_LOGICAL_BYTES if compressed else MAX_BYTES
                    size=limit-reserve-len(_status_response_bytes(base))
                    base['original_business_rows'][0]['payload']=(seed*((size//len(seed))+1))[:size]
                    self.assertTrue(_fits(base,compressed))
                    headers=((b'accept-encoding',b'gzip'),)if compressed else()
                    with patch.object(ReadProjection,'snapshot',return_value=base):
                        code,raw,_=asyncio.run(http(app,envelope=self.envelope(),extra_headers=headers))
                    self.assertEqual(code,200)
                    result=json.loads(gzip.decompress(raw)if compressed else raw)
                    self.assertEqual(result['original_business_rows'],base['original_business_rows'])
                    self.assertEqual({k:v for k,v in result.items()if k!='execution_commission'},
                                     {k:v for k,v in base.items()if k!='execution_commission'})
                    if reserve==80:self.assertEqual(result['execution_commission'],{'state':'WAIT_STATUS_RESPONSE_CAPACITY'})
                    else:self.assertNotIn('execution_commission',result)

    def test_original_api_fees_follow_effective_consumer_across_selection_changes(self):
        import base64,copy
        from executor.api_v1 import attach
        self.add_package();self.add_consumer();actor='local-01-qfthin'
        ledger=self.root/'14_ledgers/research_intake_v1';ledger.mkdir(parents=True)
        self.db.rename(ledger/'intake.sqlite3')
        test=self.root/'14_ledgers/research_consumer_v1/consumer.sqlite3';test.parent.mkdir()
        self.consumer.rename(test)
        with sqlite3.connect(ledger/'intake.sqlite3')as db:
            db.execute('UPDATE producers SET producer=?',(actor,));db.execute('UPDATE packages SET producer=?',(actor,))
        with sqlite3.connect(test)as db:
            record=json.loads(db.execute('SELECT record FROM runs').fetchone()[0]);record['producer_id']=actor
            db.execute('UPDATE runs SET record=?',(encoded(record),))
        live=self.root/'14_ledgers/research_live_consumer_v1/consumer.sqlite3';live.parent.mkdir()
        with sqlite3.connect(test)as src,sqlite3.connect(live)as dst:src.backup(dst)
        with sqlite3.connect(live)as db:
            record=copy.deepcopy(record);record['run_id']='SYNTHETIC-live-selected'
            db.execute('UPDATE runs SET run_id=?,record=?',(record['run_id'],encoded(record)))
            event=json.loads(db.execute('SELECT body FROM order_events WHERE event_id=?',('e'*64,)).fetchone()[0])
            event['run_id']=record['run_id'];db.execute('UPDATE order_events SET run_id=?,body=? WHERE event_id=?',(record['run_id'],encoded(event),'e'*64))
        sources={}
        for mode,path,rate in(('TEST',test,'.0005'),('LIVE',live,'.0008')):
            source=path.parent/'live_sources/COMMISSION_CURRENT.json';source.parent.mkdir()
            sources[mode]=self.commission_packet(producer=actor,rate=rate);source.write_bytes(sources[mode])
        selected=['TEST'];original_snapshot=_file_snapshot;app=FastAPI()
        def snapshot(path):
            return original_snapshot(path)if Path(path).name=='COMMISSION_CURRENT.json'else b'SYNTHETIC fixed artifact'
        with patch.dict(os.environ,{'QF_RESEARCH_READ_V1':'1','QF_RESEARCH_READ_SOURCE_COMMIT':COMMIT,
                'QF_RESEARCH_CONSUMER_DB':str(test)}),patch('executor.read_projection_v1._file_snapshot',side_effect=snapshot),patch(
                'executor.live_selection_v1.environment',side_effect=lambda root:selected[0]),patch('executor.read_projection_v1.datetime')as clock:
            clock.now.return_value=NOW;clock.fromisoformat=datetime.fromisoformat;attach(app,self.root)
            for mode in('TEST','LIVE','TEST'):
                selected[0]=mode;code,raw,_=asyncio.run(http(app,envelope=self.envelope(producer_id=actor)))
                self.assertEqual(code,200);doc=json.loads(raw)
                self.assertEqual(doc['simulation']['prepared_runs'][0]['run_id'],
                    'SYNTHETIC-run'if mode=='TEST'else'SYNTHETIC-live-selected')
                self.assertEqual(base64.b64decode(doc['execution_commission']['body_base64']),sources[mode])

    def test_fee_uses_own_observation_time_not_earlier_status_generation(self):
        source=self.root/'COMMISSION_CURRENT.json'
        source.write_bytes(self.commission_packet(observed='2026-10-23T12:00:00Z'))
        app=FastAPI();attach_read_routes(app,self.db,producer_id=PRODUCER,artifact_files={'PIPELINE.md':self.file},
            source_commit=COMMIT,clock=lambda:NOW,execution_commission_path=source)
        earlier={'producer_id':PRODUCER,'generated_at':'2026-10-23T11:59:58Z'}
        with patch.object(ReadProjection,'snapshot',return_value=earlier):
            code,raw,_=asyncio.run(http(app,envelope=self.envelope()))
        self.assertEqual(code,200);doc=json.loads(raw)
        self.assertEqual(doc['generated_at'],earlier['generated_at'])
        self.assertEqual(doc['execution_commission']['state'],'AVAILABLE')

    def test_core_release_uses_existing_signed_get_and_immutable_byte_limit(self):
        for name in ("producer_core_v1.zip", "feedback_state_component_v1.zip",
                     "outbox_fairness_v1.zip", "outbox_fairness_v1.json"):
            bundle = self.root / name
            bundle.write_bytes(b"SYNTHETIC-NOT-AN-INSTALLER")
            app = FastAPI()
            attach_read_routes(app, self.db, producer_id=PRODUCER,
                artifact_files={name: bundle}, source_commit=COMMIT, clock=lambda: NOW)
            url = f"{ARTIFACT_PATH}/{COMMIT}/{name}"
            self.assertEqual(asyncio.run(http(app, url))[0], 401)
            envelope = self.envelope(path=url)
            code, raw, _ = asyncio.run(http(app, url, envelope=envelope))
            self.assertEqual((code, raw), (200, b"SYNTHETIC-NOT-AN-INSTALLER"))
            bundle.write_bytes(b"CHANGED-AFTER-ATTACH")
            self.assertEqual(asyncio.run(http(app, url, envelope=envelope))[1], raw)
            bundle.write_bytes(b"x" * 50_001)
            with self.assertRaisesRegex(ContractError, "file_boundary"):
                attach_read_routes(FastAPI(), self.db, producer_id=PRODUCER,
                    artifact_files={name: bundle}, source_commit=COMMIT, clock=lambda: NOW)

    def test_outbox_patch_preserves_old_cost_bytes_and_signed_path_scope(self):
        payloads = {"cost_runtime_v1.zip": b"SYNTHETIC-OLD-PAIRED22",
                    "outbox_fairness_v1.zip": b"SYNTHETIC-ONE-FILE-CAS",
                    "outbox_fairness_v1.json": b'{"synthetic":true}'}
        files = {}
        for name, raw in payloads.items():
            path = self.root / name; path.write_bytes(raw); files[name] = path
        app = FastAPI()
        attach_read_routes(app, self.db, producer_id=PRODUCER, artifact_files=files,
                           source_commit=COMMIT, clock=lambda: NOW)
        code, raw, _ = asyncio.run(http(app, ARTIFACT_PATH))
        self.assertEqual(code, 200)
        index = json.loads(raw)
        self.assertEqual(set(index["files"]), set(payloads))
        for name, expected in payloads.items():
            row = index["files"][name]
            self.assertEqual((row["bytes"], row["sha256"]), (len(expected), sha256(expected)))
            self.assertEqual(asyncio.run(http(app, row["url"]))[0], 401)
            self.assertEqual(asyncio.run(http(app, row["url"],
                envelope=self.envelope(path=row["url"])))[1], expected)
        target = index["files"]["outbox_fairness_v1.zip"]["url"]
        wrong_path = self.envelope(path=index["files"]["cost_runtime_v1.zip"]["url"])
        self.assertEqual(asyncio.run(http(app, target, envelope=wrong_path))[0], 401)
        wrong_key = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        self.assertEqual(asyncio.run(http(app, target,
            envelope=self.envelope(path=target, signing_key=wrong_key)))[0], 401)
        self.assertEqual(asyncio.run(http(app, target,
            envelope=self.envelope(path=target), scheme="http"))[0], 400)

    def test_api_mounts_patch_pair_only_when_complete(self):
        from executor.api_v1 import attach
        from executor.intake_v1 import Intake, unpack
        from producer.package_v1 import build
        from test_research_contract_v1 import metadata, sample_files
        from test_research_api_v1 import request
        names = ("outbox_fairness_v1.zip", "outbox_fairness_v1.json")
        is_file = Path.is_file
        for index, present in enumerate((set(), {names[0]}, {names[1]}, set(names))):
            with self.subTest(present=present):
                root = self.root / ("patch-case-" + str(index)); root.mkdir()
                app = FastAPI()
                app.get("/original-health")(lambda: {"preserved": True})
                def presence(path):
                    return path.name in present if path.name in names else is_file(path)
                with patch.dict(os.environ, {"QF_RESEARCH_READ_V1": "1",
                        "QF_PRODUCER_CORE_DELIVERY_V1": "1",
                        "QF_RESEARCH_READ_SOURCE_COMMIT": COMMIT}, clear=True), patch(
                        "executor.read_projection_v1._file_snapshot", return_value=b"SYNTHETIC"), patch.object(
                        Path, "is_file", presence):
                    attach(app, root)
                expected = "READY" if not present or present == set(names) else "UNAVAILABLE_CHECK_FIXED_RELEASE"
                self.assertEqual(app.state.research_read_status, expected)
                self.assertEqual(asyncio.run(http(app, "/original-health"))[0], 200)
                if expected == "READY":
                    code, raw, _ = asyncio.run(http(app, ARTIFACT_PATH))
                    self.assertEqual(code, 200)
                    self.assertEqual(set(json.loads(raw)["files"]) & set(names), present)
                else:
                    paths = app.openapi()["paths"]
                    self.assertNotIn(STATUS_PATH, paths)
                    self.assertNotIn(ARTIFACT_PATH, paths)
                    self.assertEqual(asyncio.run(http(app, STATUS_PATH))[0], 404)
                # Exercise the original registered-producer intake, not only
                # an unrelated health endpoint. These keys/data are synthetic.
                source = root / "synthetic-source"; source.mkdir()
                sample_files(source)
                meta = metadata(); meta["producer_id"] = PRODUCER
                # This particular test exercises attachment, not old expiry.
                # The original intake uses its real clock, not projection NOW.
                sent_at=datetime.now(timezone.utc)
                meta.update(generated_at=sent_at.isoformat().replace('+00:00','Z'),
                            expires_at=(sent_at+timedelta(days=1)).isoformat().replace('+00:00','Z'))
                archive = build(source, meta, self.key)
                manifest, _ = unpack(archive)
                store = Intake(root / "14_ledgers/research_intake_v1")
                store.register(PRODUCER, self.pub, manifest,
                    trusted_receipt_sha256="a" * 64, receiver="Main")
                code, receipt = asyncio.run(request(app, "/api/research/package", archive))
                self.assertEqual(code,200,receipt)
                self.assertEqual(receipt['status'],'VERIFIED')

    def test_status_real_signed_get_and_original_routes(self):
        code, raw, headers = asyncio.run(http(self.app, envelope=self.envelope()))
        self.assertEqual(code, 200); self.assertEqual(json.loads(raw)["orders"]["state"], "UNKNOWN")
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertIn("/original-health", self.app.openapi()["paths"])

    def test_original_api_attachment_passes_existing_consumer_source(self):
        from executor.api_v1 import attach
        self.add_package(); self.add_consumer()
        # Real fixture tables, signing key and HTTP path; only artifact snapshot
        # IO is replaced because this tests the original API's DB wiring.
        fixed_producer = 'local-01-qfthin'
        ledger = self.root / '14_ledgers/research_intake_v1'
        ledger.mkdir(parents=True)
        db = ledger / 'intake.sqlite3'
        self.db.rename(db)
        consumer = self.root / '14_ledgers/adopted-consumer/consumer.sqlite3'
        consumer.parent.mkdir()
        self.consumer.rename(consumer)
        with sqlite3.connect(db) as c:
            c.execute('UPDATE producers SET producer=?', (fixed_producer,))
            c.execute('UPDATE packages SET producer=?', (fixed_producer,))
        with sqlite3.connect(consumer) as c:
            record = json.loads(c.execute('SELECT record FROM runs').fetchone()[0])
            record['producer_id'] = fixed_producer
            c.execute('UPDATE runs SET record=?', (encoded(record),))
        # This is the original Intake initialization path, not a second store.
        original = FastAPI()
        with patch.dict(os.environ, {'QF_RESEARCH_READ_V1':'1',
                'QF_PRODUCER_CORE_DELIVERY_V1':'1',
                'QF_RESEARCH_READ_SOURCE_COMMIT':COMMIT,
                'QF_RESEARCH_CONSUMER_DB':str(consumer)}), patch(
                'executor.read_projection_v1._file_snapshot', return_value=b'SYNTHETIC fixed artifact'), patch(
                'executor.read_projection_v1.datetime') as dt:
            dt.now.return_value = NOW
            # _source_time still needs the actual datetime parser.
            dt.fromisoformat = datetime.fromisoformat
            attach(original, self.root)
            code, raw, _ = asyncio.run(http(original, envelope=self.envelope(producer_id=fixed_producer)))
        self.assertEqual(original.state.research_read_status, 'READY')
        self.assertEqual(code, 200)
        result = json.loads(raw)
        self.assertEqual(result['simulation']['prepared_runs'][0]['run_id'], 'SYNTHETIC-run')
        self.assertEqual(len(result['orders']['events']), 1)
        self.assertEqual(result['simulation']['state'], 'UNKNOWN')

    def test_http_query_body_missing_or_duplicate_header_rejected(self):
        cases = [(400,{"scheme":"http"}), (400,{"query":b"x=1"}), (400,{"raw":b"x"}),
            (400,{"more_body":True}), (400,{"extra_headers":[(b"content-length",b"1")]}),
            (400,{"extra_headers":[(b"transfer-encoding",b"chunked")]}),
            (401,{"envelope":None}), (401,{"extra_headers":[(HEADER.encode(),self.envelope())]})]
        for code, changes in cases:
            kw = {"envelope":self.envelope()}; kw.update(changes)
            self.assertEqual(asyncio.run(http(self.app, **kw))[0], code)
        self.assertEqual(asyncio.run(http(self.app, envelope=self.envelope(), method="POST"))[0],405)

    def test_public_index_does_not_publish_module_content_and_files_require_signature(self):
        code, raw, _ = asyncio.run(http(self.app, ARTIFACT_PATH))
        self.assertEqual(code, 200); value = json.loads(raw)
        self.assertEqual(value["files"]["PIPELINE.md"]["sha256"], sha256(self.file.read_bytes()))
        self.assertNotIn(b"SYNTHETIC pipeline", raw)
        self.assertEqual(asyncio.run(http(self.app, self.file_url))[0], 401)
        self.assertEqual(asyncio.run(http(self.app, self.file_url, envelope=self.envelope()))[0], 401)
        self.file.write_bytes(b"SYNTHETIC changed after attach")
        code, raw, _ = asyncio.run(http(self.app, self.file_url, envelope=self.envelope(self.file_url)))
        self.assertEqual((code, raw), (200, b"SYNTHETIC pipeline"))

    def test_relocated_pipeline_keeps_the_original_artifact_name(self):
        root = next(p for p in Path(__file__).resolve().parents if (p / 'AGENTS.md').is_file())
        source = root / 'docs/operations/PIPELINE.md'
        self.assertFalse((root / 'PIPELINE.md').exists())
        app = FastAPI()
        index = attach_read_routes(app, self.db, producer_id=PRODUCER,
            artifact_files={'PIPELINE.md': source}, source_commit=COMMIT, clock=lambda: NOW)
        self.assertEqual(set(index['files']), {'PIPELINE.md'})
        self.assertEqual(index['files']['PIPELINE.md']['url'], self.file_url)
        self.assertEqual(asyncio.run(http(app, self.file_url))[0], 401)
        code, raw, _ = asyncio.run(http(app, self.file_url, envelope=self.envelope(self.file_url)))
        self.assertEqual((code, raw), (200, source.read_bytes()))

    def test_registration_pending_allows_metadata_only(self):
        with sqlite3.connect(self.db) as conn: conn.execute("DELETE FROM producers")
        self.assertEqual(asyncio.run(http(self.app, ARTIFACT_PATH))[0],200)
        for path in (STATUS_PATH, self.file_url):
            code, body, _ = asyncio.run(http(self.app, path, envelope=self.envelope(path)))
            self.assertEqual(code,401); self.assertIn(b"producer_registration_pending",body)

    def test_exact_allowlist_no_arbitrary_filename_route_or_second_attachment(self):
        for path in (f"{ARTIFACT_PATH}/{COMMIT}/.env", f"{ARTIFACT_PATH}/{COMMIT}/strategy.py",
                     f"{ARTIFACT_PATH}/{COMMIT}/../intake.sqlite3", f"{ARTIFACT_PATH}/"+"2"*40+"/PIPELINE.md"):
            self.assertEqual(asyncio.run(http(self.app, path, envelope=self.envelope(path)))[0],404)
        with self.assertRaises(RuntimeError):
            attach_read_routes(self.app, self.db, artifact_files={"PIPELINE.md":self.file}, source_commit=COMMIT)
        for name in (".env", "../PIPELINE.md", "strategy.py", "/PIPELINE.md"):
            with self.assertRaisesRegex(ContractError,"allowlist"):
                attach_read_routes(FastAPI(), self.db, artifact_files={name:self.file}, source_commit=COMMIT)


if __name__ == "__main__": unittest.main()
