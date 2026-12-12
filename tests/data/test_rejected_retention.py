"""Synthetic-only tests: true Ed25519, real SQLite/ZIP, no network or orders."""
from pathlib import Path
import importlib.util
import json, sqlite3, sys, tempfile, unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from executor.intake_v1 import Intake, unpack
from executor import rejected_retention_v1 as R
from producer.contract_v1 import ContractError, canonical, identity_hash, sha256
from producer.package_v1 import build
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

class Retention(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name).resolve()
        self.store=Intake(self.root/"intake")
        self.consumer=self.root/"consumer";self.consumer.mkdir(mode=0o700)
        with sqlite3.connect(self.consumer/"consumer.sqlite3") as c:
            c.execute("CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,prepared_at TEXT,record BLOB)")
        self.key=Ed25519PrivateKey.generate()
        self.pub=self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        self.raw=self.make("rejected", rejected=True)
        self.m,_=unpack(self.raw);self.digest=identity_hash(self.m)
        self.store.register(R.PRODUCER,self.pub,self.m,trusted_receipt_sha256="a"*64,receiver="Main")
        self.initial=self.store.package(self.raw)
        self.allow=patch.object(R,"ALLOWED_REJECTED",frozenset({self.digest}));self.allow.start()
        self.args=dict(expected_archive_sha256=sha256(self.raw),consumer_directory=self.consumer,
                       evidence_sha256="b"*64,actor="Main")
    def tearDown(self):
        self.allow.stop();self.tmp.cleanup()
    def make(self,label,rejected=False):
        src=self.root/("src-"+label);src.mkdir()
        now=datetime.now(timezone.utc)
        meta={"schema_version":1,"producer_id":R.PRODUCER,"package_version":label,"test":True,
              "strategy_class":"SyntheticRetention","generated_at":now.isoformat(timespec="seconds").replace("+00:00","Z"),
              "expires_at":(now+timedelta(days=1)).isoformat(timespec="seconds").replace("+00:00","Z")}
        config={"pairs":["BTC/USDT:USDT"],"timeframe":"1h","trading_mode":"futures",
                "margin_mode":"isolated","leverage_max":1}
        if rejected:config["unaccepted"]=True
        evidence={"data_interval":"SYNTHETIC","data_sha256":"0"*64,"freqtrade_version":"2026.9",
            "fee_basis":"SYNTHETIC","funding_basis":"SYNTHETIC","trade_count":0,"profit":0,
            "max_drawdown":0,"walk_forward":"UNKNOWN","double_cost":"UNKNOWN","lookahead":"UNKNOWN",
            "recursive":"UNKNOWN","decision":"TEST","generated_at":meta["generated_at"]}
        files={"strategy.py":b"# Synthetic; never loaded\nclass SyntheticRetention: pass\n",
            "params.json":b"{}","config_fragment.json":canonical(config),"evidence.json":canonical(evidence)}
        for n,b in files.items():(src/n).write_bytes(b)
        return build(src,meta,self.key)
    def retire(self,**kwargs):
        return R.retire_rejected(self.store,self.digest,**(self.args|kwargs))
    def rows(self):
        with self.store.connect() as c:
            return c.execute("SELECT * FROM packages ORDER BY digest").fetchall(),c.execute("SELECT * FROM events ORDER BY id").fetchall(),c.execute("SELECT * FROM payload_retirements").fetchall()
    def test_exact_scope_has_only_two_production_rejected_identities(self):
        self.allow.stop()
        self.assertEqual(len(R.ALLOWED_REJECTED),2)
        with self.assertRaisesRegex(ContractError,"authority_or_scope"):self.retire()
        self.allow.start()
    def test_preserves_receipt_status_checks_manifest_and_business_times(self):
        before=self.rows();r=self.retire();after=self.rows()
        self.assertEqual(before[0][0][:-1],after[0][0][:-1])
        self.assertEqual(after[0][0][-1],b"")
        self.assertEqual(before[1],after[1]);self.assertEqual(len(after[2]),1)
        self.assertEqual(Path(r["recovery_path"]).read_bytes(),self.raw)
        self.assertEqual(r["physical_bytes_reclaimed_claimed"],0)
        self.assertEqual(r["usage"]["active_packages"],0)
        self.assertEqual(r["usage"]["recovery_archive_bytes"],len(self.raw))
        self.assertEqual(r["usage"]["total_package_identities"],1)
        self.assertGreaterEqual(datetime.fromisoformat(r["delete_not_before"])-datetime.fromisoformat(r["retired_at"]),timedelta(days=14))
    def test_same_package_retransmit_keeps_old_rejected_response(self):
        old=self.store.package(self.raw);self.retire()
        with patch("executor.intake_v1.MAX_STORED_PACKAGES",0):
            self.assertEqual(self.store.package(self.raw),old)
        self.assertEqual(len(self.rows()[0]),1)
    def test_repeated_retirement_and_process_restart_are_idempotent(self):
        one=self.retire();self.store=Intake(self.root/"intake");two=self.retire()
        self.assertFalse(one["duplicate"]);self.assertTrue(two["duplicate"])
        self.assertEqual({k:v for k,v in one.items() if k!="duplicate"},
                         {k:v for k,v in two.items() if k!="duplicate"})
        self.assertEqual(len(self.rows()[2]),1)
    def test_wrong_original_hash_keeps_all_payload(self):
        before=self.rows()
        with self.assertRaisesRegex(ContractError,"original_hash"):self.retire(expected_archive_sha256="0"*64)
        self.assertEqual(self.rows(),before)
    def test_wrong_backup_hash_keeps_all_payload(self):
        root=self.store.directory/R.RECOVERY_DIR;root.mkdir(mode=0o700)
        (root/(self.digest+".zip")).write_bytes(b"x"*len(self.raw))
        before=self.rows()
        with self.assertRaisesRegex(ContractError,"backup_hash"):self.retire()
        self.assertEqual(self.rows(),before)
    def test_known_consumer_reference_rejects_even_if_status_rejected(self):
        with sqlite3.connect(self.consumer/"consumer.sqlite3") as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?)",(self.digest,"existing","PREPARED","t",b"{}"))
        with self.assertRaisesRegex(ContractError,"consumer_reference"):self.retire()
        self.assertEqual(self.rows()[0][0][-1],self.raw)
    def test_orphan_consumer_directory_is_not_no_reference(self):
        (self.consumer/self.digest).mkdir()
        with self.assertRaisesRegex(ContractError,"directory_reference"):self.retire()
    def test_missing_unknown_consumer_database_is_not_absence(self):
        (self.consumer/"consumer.sqlite3").unlink()
        with self.assertRaisesRegex(ContractError,"path_unavailable"):self.retire()
    def test_verified_unknown_or_live_status_never_retires(self):
        for state in ("VERIFIED","DRYRUN","LIVE","UNKNOWN"):
            with self.store.connect() as c:c.execute("UPDATE packages SET status=?",(state,))
            with self.subTest(state=state),self.assertRaisesRegex(ContractError,"rejected_terminal"):self.retire()
        self.assertFalse((self.store.directory/R.RECOVERY_DIR).exists())
    def test_backup_symlink_rejected(self):
        root=self.store.directory/R.RECOVERY_DIR;root.mkdir(mode=0o700)
        outside=self.root/"else.zip";outside.write_bytes(self.raw)
        (root/(self.digest+".zip")).symlink_to(outside)
        with self.assertRaisesRegex(ContractError,"symlink"):self.retire()
    def test_crash_after_durable_copy_before_sql_keeps_original_then_resumes(self):
        original=R._write_recovery
        def crash(*a,**kw):
            original(*a,**kw);raise RuntimeError("synthetic power loss after fsync")
        before=self.rows()
        with patch.object(R,"_write_recovery",crash),self.assertRaises(RuntimeError):self.retire()
        self.assertEqual(self.rows(),before)
        self.assertTrue((self.store.directory/R.RECOVERY_DIR/(self.digest+".zip")).exists())
        self.assertFalse(self.retire()["duplicate"])
    def test_crash_after_sql_before_commit_rolls_back_whole_disposition(self):
        original=R._commit_retirement
        def crash(*a,**kw):
            original(*a,**kw);raise RuntimeError("synthetic precommit crash")
        before=self.rows()
        with patch.object(R,"_commit_retirement",crash),self.assertRaises(RuntimeError):self.retire()
        self.assertEqual(self.rows(),before)
        self.assertFalse(self.retire()["duplicate"])
    def test_uncommitted_backup_counts_against_total_cap_after_restart(self):
        original=R._write_recovery
        def crash(*a,**kw):
            original(*a,**kw);raise RuntimeError("synthetic postcopy crash")
        with patch.object(R,"_write_recovery",crash),self.assertRaises(RuntimeError):self.retire()
        self.store=Intake(self.root/"intake")
        with self.store.connect() as c:
            usage=R.retention_usage(c)
        self.assertEqual(usage["total_retained_archive_bytes"],2*len(self.raw))
        self.assertEqual(usage["uncommitted_or_extra_recovery_bytes"],len(self.raw))
        new=self.make("postcrash-next")
        with patch("executor.intake_v1.MAX_STORED_ARCHIVE_BYTES",len(self.raw)+len(new)):
            with self.assertRaisesRegex(ContractError,"capacity_reached"):self.store.package(new)
        before=self.rows()
        recovery=self.store.directory/R.RECOVERY_DIR/(self.digest+".zip")
        inode=recovery.stat().st_ino
        with patch("executor.intake_v1.MAX_STORED_ARCHIVE_BYTES",2*len(self.raw)):
            with self.assertRaisesRegex(ContractError,"capacity_reached"):self.retire()
        self.assertEqual(self.rows(),before)
        self.assertEqual(recovery.stat().st_ino,inode)
        self.assertEqual(recovery.read_bytes(),self.raw)
        # SQL original, unregistered recovery and the fresh replacement coexist.
        with patch("executor.intake_v1.MAX_STORED_ARCHIVE_BYTES",3*len(self.raw)):
            self.assertFalse(self.retire()["duplicate"])
    def test_capacity_stays_32_and_only_retired_payload_frees_one_slot(self):
        for i in range(31):self.store.package(self.make("accepted-"+str(i)))
        new=self.make("next")
        with self.assertRaisesRegex(ContractError,"capacity_reached"):self.store.package(new)
        self.retire()
        self.assertEqual(self.store.package(new)["status"],"VERIFIED")
        with self.store.connect() as c:
            u=R.retention_usage(c)
            self.assertEqual(u["active_packages"],32)
            self.assertEqual(u["total_package_identities"],33)
        with self.assertRaisesRegex(ContractError,"capacity_reached"):self.store.package(self.make("full-again"))
    def test_64MB_gate_still_counts_recovery_bytes(self):
        self.retire();new=self.make("new")
        # Without counting recovery this cap would allow the new package.
        with patch("executor.intake_v1.MAX_STORED_ARCHIVE_BYTES",len(new)):
            with self.assertRaisesRegex(ContractError,"capacity_reached"):self.store.package(new)
    def test_copy_peak_reserved_before_any_archive_mutation(self):
        before=self.rows()
        with patch("executor.intake_v1.MAX_STORED_ARCHIVE_BYTES",len(self.raw)):
            with self.assertRaisesRegex(ContractError,"capacity_reached"):self.retire()
        self.assertEqual(self.rows(),before)
    def test_zero_payload_without_valid_tombstone_fails_closed(self):
        with self.store.connect() as c:c.execute("UPDATE packages SET archive=?",(b"",))
        with self.assertRaisesRegex(ContractError,"ledger_inconsistent"):
            self.store.package(self.make("next"))
    def test_recovery_copy_can_rebuild_exact_original_without_touching_live_ledger(self):
        r=self.retire()
        recovered=Path(r["recovery_path"]).read_bytes()
        m,files=unpack(recovered)
        self.assertEqual(recovered,self.raw)
        self.assertEqual(identity_hash(m),self.digest)
        self.assertEqual(set(files),{"strategy.py","params.json","config_fragment.json","evidence.json"})
        self.assertEqual(self.rows()[0][0][-1],b"")

if __name__=="__main__":unittest.main(verbosity=2)
