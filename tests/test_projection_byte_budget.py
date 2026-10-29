"""Real SQLite volume + signed ASGI status: original ledgers are untouched."""
import asyncio
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("QF_BOARD_REPO", ROOT))
BASE = Path(os.environ.get("QF_BOARD_BASE", ROOT))
sys.path[:0] = [str(REPO), str(REPO / "tests")]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value
new = module("projection_byte_candidate", BASE / "executor/read_projection_v1.py")
# Historical contrast is opt-in, separate from all current-candidate tests.
# A new checkout must never silently become its own old evaluation baseline.
OLD_BASELINE_SHA256 = "49fe5035b9efd9298a24d449285488f0533e3959c9525ab687e7001334ca0210"
old_baseline_path = os.environ.get("QF_PROJECTION_BASELINE")
old_baseline_present = bool(old_baseline_path and Path(old_baseline_path).is_file())
# Published no-consumer registered/empty fixture, fixed NOW/PRODUCER. Derived
# from 5759cbc9 / OLD_BASELINE_SHA256, no historical source mirror is required.
NO_CONSUMER_VECTOR_BYTES = 876
NO_CONSUMER_VECTOR_SHA256 = "e30d03f2a8ffe27ab5e8d1165670dc58aa5cddb7e56b8d80e8b76e604c56f7e3"
import test_r40_account_projection as account_fixture
import test_read_projection_v1 as read_fixture
from test_read_projection_v1 import NOW, DIGEST, PRODUCER, COMMIT, encoded, Ed25519PrivateKey, FastAPI, http
from producer.contract_v1 import ContractError


class Volume:
    def __init__(self):
        # Reuse the actual account-schema fixture and original real Ed25519 key.
        self.f = account_fixture.AccountProjection("test_wait_without_unknown_is_not_a_fault")
        self.f.setUp()
        f = self.f
        self.root, self.db, self.consumer = f.root, f.db, f.consumer
        self.runs = [(DIGEST, "SYNTHETIC-run", "RUNNING", 8),
                     ("b"*64, "SYNTHETIC-old-1", "STOPPED", 1),
                     ("c"*64, "SYNTHETIC-old-2", "STOPPED", 1)]
        for digest, _, _, _ in self.runs[1:]: f.add_package(digest)
        for i in range(46): f.add_package(f"{i+1:064x}")
        checks = {"config": "PASS", "file_hashes": "PASS", "signature": "PASS",
                  "qualification": "TEST_ONLY_UNKNOWN", "code_isolation": "NOT_LOADED",
                  "profitability_accepted": False}
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE packages SET checks=?,reason='awaiting_isolated_dryrun'", (encoded(checks),))
            conn.execute("DELETE FROM events")
            for digest, in conn.execute("SELECT digest FROM packages").fetchall():
                conn.execute("INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)",
                    ("package-"+digest, "VERIFIED", "2026-10-23T11:59:00Z", ""))
        with sqlite3.connect(self.consumer) as conn:
            original = json.loads(conn.execute("SELECT record FROM runs").fetchone()[0])
            conn.execute("DELETE FROM runs"); conn.execute("DELETE FROM order_events")
            for digest, rid, status, rounds in self.runs:
                record = {**original, "package_sha256": digest, "run_id": rid,
                    "freqtrade_version_required": "2026.9", "expires_at": "2026-10-25T00:00:00Z",
                    "loaded_runtime": "FREQTRADE_2026_9_NATIVE", "risk_guardian": "INDEPENDENT_ACCOUNT_GUARD"}
                conn.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (digest, rid, status,
                    "2026-10-23T11:03:00Z", encoded(record)))
        self.order_identities = []
        for digest, rid, status, rounds in self.runs:
            path = self.root / digest / "state/trades.dryrun.sqlite"
            path.parent.mkdir(parents=True)
            with sqlite3.connect(path) as conn:
                conn.executescript("""CREATE TABLE trades(id INTEGER,strategy TEXT,pair TEXT,is_open INTEGER,is_short INTEGER,close_date TEXT);
                    CREATE TABLE orders(ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,ft_order_side TEXT,filled REAL,status TEXT,ft_is_open INTEGER,order_date TEXT);""")
                for trade in range(1, rounds+1):
                    conn.execute("INSERT INTO trades VALUES(?,?,?,?,?,?)", (trade,
                        "SYNTHETICDiagnosticStrategy", "ETH/USDT:USDT", 0, 0, "2026-10-23 11:42:00"))
                    for side in ("buy", "sell"):
                        oid = "dry_run_" + rid + "_" + str(trade) + "_" + side
                        self.order_identities.append((digest,rid,oid,trade))
                        conn.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)", (trade,
                            "ETH/USDT:USDT", oid, side, .008, "closed", 0, "2026-10-23 11:40:00"))
                conn.row_factory = sqlite3.Row
                tables = {name:[dict(r) for r in conn.execute("SELECT * FROM "+name)] for name in ("trades","orders")}
            raw = json.dumps(tables, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False).encode()
            control = self.root / digest / "control/entry_gate.json"
            control.parent.mkdir(parents=True, exist_ok=True)
            gate = {**f.gate, "package_sha256": digest, "run_id": rid,
                "snapshot_sha256": hashlib.sha256(raw).hexdigest(), "market_sha256": "4"*64}
            control.write_bytes(encoded(gate)); control.chmod(0o600)
        with sqlite3.connect(self.consumer) as conn:
            for i in range(160):
                digest,rid,oid,trade = self.order_identities[i % len(self.order_identities)]
                row = {"package_sha256":digest,"run_id":rid,"strategy_class":"SYNTHETICDiagnosticStrategy",
                    "pair":"ETH/USDT:USDT","order_id":oid,"trade_id":trade,"status":"closed",
                    "signal_at":"2026-10-23T11:39:55Z","order_at":"2026-10-23T11:40:00Z",
                    "snapshot_sha256":"5"*64,"mode":"DRYRUN"}
                conn.execute("INSERT INTO order_events VALUES(?,?,?)", (f"{i+1:064x}",rid,encoded(row)))
        self.engineering = self.root / "engineering"
        for i in range(2):
            for kind in ("inventories","sources"):
                h = hashlib.sha256((kind+str(i)).encode()).hexdigest()
                parent = self.engineering / PRODUCER / kind / h; parent.mkdir(parents=True)
                row = {"receipt_id":("inventory-" if kind=="inventories" else "source-")+h,
                    "status":"RECEIVED_FOR_REVIEW"}
                if kind=="inventories": row["inventory_sha256"] = h
                else: row.update(archive_sha256=h,manifest_sha256="6"*64)
                (parent/"receipt.json").write_bytes(encoded(row))
        self.new = new.ReadProjection(self.db,producer_id=PRODUCER,consumer_db=self.consumer,clock=lambda:NOW)

    def close(self): self.f.tearDown()
    def signature(self): return self.f.envelope()
    def read(self): return self.new.snapshot(self.signature())
    def file_hashes(self):
        return {str(p.relative_to(self.root)):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob("*") if p.is_file()}


@unittest.skipIf(Ed25519PrivateKey is None,"existing crypto unavailable")
class ByteBudget(unittest.TestCase):
    def setUp(self): self.v=Volume(); self.addCleanup(self.v.close)

    def test_real_49_package_3_run_160_revisions_10_round_volume(self):
        v=self.v; before=v.file_hashes()
        result=v.read(); body=new._status_response_bytes(result)
        self.assertLessEqual(len(body),50_000)
        self.assertEqual(len(result["intake"]["packages"]),32)
        self.assertTrue(result["intake"]["truncated"])
        self.assertEqual(len(result["simulation"]["prepared_runs"]),3)
        self.assertEqual(len(result["simulation"]["result_events"]),10)
        self.assertFalse(result["simulation"]["result_truncated"])
        self.assertEqual(result["orders"]["total_state_revisions"],160)
        self.assertEqual(result["orders"]["unique_order_count"],20)
        self.assertEqual(result["orders"]["returned"],16)
        self.assertTrue(result["orders"]["truncated"])
        self.assertEqual(result["orders"]["count_state"],"AVAILABLE")
        self.assertEqual(v.file_hashes(),before)

    def test_uses_wire_bytes_at_exact_budget_not_default_json_spaces(self):
        v=self.v; result=v.read(); compact=len(new._status_response_bytes(result))
        self.assertGreater(len(json.dumps(result,ensure_ascii=False).encode()),compact)
        with patch.object(new,"MAX_BYTES",compact): v.read()
        with patch.object(new,"MAX_BYTES",compact-1):
            with self.assertRaisesRegex(ContractError,"read_projection_byte_limit"): v.read()

    def test_current_original_unknown_stays_red_and_results_untouched(self):
        v=self.v; v.f.reserve(state="UNKNOWN")
        result=v.read()
        self.assertEqual(result["simulation"]["native_observations"][0]["account_reconciliation"]["state"],"UNKNOWN_HELD")
        view=module("byte_budget_board",(REPO / ("core" if (REPO / "core").is_dir() else "producer/windows_runtime")) / 'dashboard/view_contract.py')
        self.assertEqual(view.current_execution(result,NOW)["color"],"red")
        self.assertEqual(len(result["simulation"]["result_events"]),10)

    def test_no_consumer_contract_keeps_original_bytes_and_missing_counts_are_unknown(self):
        v=self.v
        b=new.ReadProjection(v.db,producer_id=PRODUCER,clock=lambda:NOW).snapshot(v.signature())
        self.assertNotIn("api_source_commit",b)
        self.assertNotIn("view_kind",b["orders"])
        small=read_fixture.Fixtures();small.setup_fixture()
        try:
            original_shape=new.ReadProjection(small.db,producer_id=PRODUCER,clock=lambda:NOW).snapshot(small.envelope())
            raw=new._status_response_bytes(original_shape)
            self.assertEqual(len(raw),NO_CONSUMER_VECTOR_BYTES)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),NO_CONSUMER_VECTOR_SHA256)
        finally:small.tmp.cleanup()
        with sqlite3.connect(v.consumer) as conn: conn.execute("UPDATE order_events SET body='{}' WHERE rowid=1")
        summary=v.read()["orders"]
        self.assertEqual(summary["total_state_revisions"],160)
        self.assertIsNone(summary["unique_order_count"])
        self.assertEqual(summary["count_state"],"UNKNOWN")

    def test_over_50kb_still_fails_without_dynamic_business_truncation(self):
        with sqlite3.connect(self.v.db) as conn: conn.execute("UPDATE packages SET reason=?",("x"*512,))
        with self.assertRaisesRegex(ContractError,"read_projection_byte_limit"): self.v.read()
        with sqlite3.connect(self.v.consumer) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM order_events").fetchone()[0],160)

    def test_count_scan_bound_or_foreign_run_never_invents_global_counts(self):
        v=self.v
        with sqlite3.connect(v.consumer) as conn:
            conn.execute("INSERT INTO order_events VALUES(?,?,?)",("f"*64,"OTHER-PRODUCER-RUN",b'{"private_key":"SYNTHETIC-HIDDEN"}'))
        result=v.read();self.assertEqual(result["orders"]["total_state_revisions"],160)
        self.assertNotIn(b"SYNTHETIC-HIDDEN",new._status_response_bytes(result))
        with patch.object(new,"MAX_ORDER_COUNT_ROWS",1):
            summary=v.read()["orders"]
        self.assertEqual(summary["total_state_revisions"],160)
        self.assertIsNone(summary["unique_order_count"])
        self.assertEqual(summary["count_state"],"UNKNOWN")

    def test_order_id_json_integer_and_string_are_one_scoped_order(self):
        v=self.v
        with sqlite3.connect(v.consumer) as conn:
            row=json.loads(conn.execute("SELECT body FROM order_events WHERE run_id='SYNTHETIC-run' LIMIT 1").fetchone()[0])
            for i,oid in enumerate((7,"7")):
                conn.execute("INSERT INTO order_events VALUES(?,?,?)",(f"{900+i:064x}","SYNTHETIC-run",encoded({**row,"order_id":oid})))
        summary=v.read()["orders"]
        self.assertEqual(summary["total_state_revisions"],162)
        self.assertEqual(summary["unique_order_count"],21)


@unittest.skipUnless(old_baseline_present,
    "N/A: explicit fixed old QF_PROJECTION_BASELINE file not supplied; current tests still run")
class HistoricalByteBudget(unittest.TestCase):
    def setUp(self):self.v=Volume();self.addCleanup(self.v.close)
    def old_module(self):
        path=Path(old_baseline_path)
        raw=path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),OLD_BASELINE_SHA256,
            "explicit historical baseline is not the fixed 5759/49fe source")
        spec=importlib.util.spec_from_file_location("fixed_historical_projection",path)
        value=importlib.util.module_from_spec(spec)
        exec(compile(raw,str(path),"exec"),value.__dict__)
        return value

    def test_explicit_pinned_old_source_rejects_the_same_full_volume(self):
        old=self.old_module();v=self.v
        projection=old.ReadProjection(v.db,producer_id=PRODUCER,consumer_db=v.consumer,clock=lambda:NOW)
        with self.assertRaisesRegex(ContractError,"read_projection_byte_limit"):
            projection.snapshot(v.signature())

    def test_explicit_pinned_no_consumer_bytes_equal_current(self):
        old=self.old_module();v=self.v
        before=old.ReadProjection(v.db,producer_id=PRODUCER,clock=lambda:NOW).snapshot(v.signature())
        current=new.ReadProjection(v.db,producer_id=PRODUCER,clock=lambda:NOW).snapshot(v.signature())
        self.assertEqual(old._status_response_bytes(before),new._status_response_bytes(current))


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,"UNVERIFIED: existing FastAPI/crypto unavailable")
class ByteBudgetASGI(unittest.TestCase):
    def setUp(self): self.v=Volume(); self.addCleanup(self.v.close)
    def app(self,bound=True):
        v=self.v; artifact=v.root/"PIPELINE.md";artifact.write_bytes(b"SYNTHETIC definition")
        app=FastAPI()
        new.attach_read_routes(app,v.db,producer_id=PRODUCER,artifact_files={"PIPELINE.md":artifact},
            source_commit=COMMIT,consumer_db=v.consumer if bound else None,
            engineering_root=v.engineering,clock=lambda:NOW)
        return app

    def test_large_signed_http_includes_fixed_source_same_as_index_and_engineering(self):
        v=self.v; app=self.app();before=v.file_hashes()
        code,raw,_=asyncio.run(http(app,envelope=v.signature()))
        self.assertEqual(code,200); self.assertLessEqual(len(raw),50_000)
        result=json.loads(raw)
        self.assertEqual(result["api_source_commit"],COMMIT)
        code,index,_=asyncio.run(http(app,"/api/research/artifacts"))
        self.assertEqual(result["api_source_commit"],json.loads(index)["source_commit"])
        self.assertEqual(result["engineering_receipts"]["state"],"AVAILABLE")
        self.assertEqual(len(result["simulation"]["result_events"]),10)
        self.assertEqual(raw,new._status_response_bytes(result))
        self.assertEqual(v.file_hashes(),before)
        self.assertEqual(asyncio.run(http(app))[0],401)
        self.assertEqual(asyncio.run(http(app,envelope=v.f.envelope(producer_id="other")))[0],401)

    def test_no_consumer_source_commit_field_not_added_and_overflow_http_503(self):
        v=self.v; app=self.app(False)
        code,raw,_=asyncio.run(http(app,envelope=v.signature()))
        self.assertEqual(code,200);self.assertNotIn("api_source_commit",json.loads(raw))
        with sqlite3.connect(v.db) as conn: conn.execute("UPDATE packages SET reason=?",("x"*512,))
        code,raw,_=asyncio.run(http(self.app(),envelope=v.signature()))
        self.assertEqual(code,503);self.assertIn(b"read_projection_byte_limit",raw)


if os.environ.get("QF_REQUIRE_ASGI")=="1" and (FastAPI is None or Ed25519PrivateKey is None):
    raise RuntimeError("required_ASGI_runtime_unavailable")
if __name__=="__main__":unittest.main()
