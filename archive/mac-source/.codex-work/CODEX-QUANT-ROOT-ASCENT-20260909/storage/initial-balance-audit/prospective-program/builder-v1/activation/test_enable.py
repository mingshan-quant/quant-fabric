import copy
from contextlib import contextmanager
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

import enable_v7 as e

HERE=Path(__file__).resolve().parent


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=HERE,prefix="activation-test-")
        self.root=Path(self.tmp.name)
        for directory in ("09_configs","14_ledgers","11_packages/research_programs/"+e.OLD,"11_packages/research_programs/"+e.NEW):
            (self.root/directory).mkdir(parents=True,exist_ok=True)
        (self.root/e.OLD_PATH).write_bytes((HERE.parent/"fixture_root"/e.OLD_PATH).read_bytes())
        old={"schema_version":"governed_research_program_registry_v1","retained":"yes",
             "programs":[{"enabled":True,"path":e.OLD_PATH,"sha256":e.OLD_SHA}]}
        self.original=e.encoded(old)
        (self.root/e.REGISTRY).write_bytes(self.original)
        self.program={"program_id":e.NEW,"budget":{"max_executions":1},"trials":[{"trial_id":"baseline","depends_on":[],"research_identity":{"synthetic":"baseline"}}]}
        (self.root/e.NEW_PATH).write_bytes(e.encoded(self.program))
        self.rows=[{"id":tid,"type":"freqtrade_min_backtest","status":"failed","seq":i,"claim":None,"program":e.OLD,"semantic":"carry"} for i,tid in enumerate(sorted(e.ORIGINALS))]
        self.worker={"version":"1.1.23.108","package_hash":"a"*64,"source_hash":"b"*64,"manifest_identity_hash":"c"*64}
        self.task={"task_id":"new-v7-task","task_type":"freqtrade_min_backtest","require_worker_version":"V1.1.23.108","required_capabilities":[e.CAP],
            "params":{"research_program_id":e.NEW,"research_semantic_sha256":"baseline","require_cashflow_worker_identity":self.worker,"require_native_execution_contract_v1":True}}
        self.identity={"worker_version":"V1.1.23.108","package_hash":"a"*64,"runtime_source_hash":"b"*64,"manifest_identity_hash":"c"*64,"runtime_instance_id":"generation-108"}
        self.gate={"dispatch_eligible":True,"decision":"ALLOW","blockers":[],"canonical_runtime_age_seconds":1,"canonical_identity":self.identity}
        self.held=False
        @contextmanager
        def guard(tasks,root):
            assert not self.held,"recursive_admission_deadlock"
            self.held=True
            try: yield
            finally: self.held=False
        c=SimpleNamespace(load=lambda path:json.loads(path.read_text()),digest=lambda obj:"baseline",
            validate_program=lambda program,now:program,build_task=lambda *args:copy.deepcopy(self.task),admission_guard=guard)
        def validate(task,root):
            active=[r for r in c.load(root/e.REGISTRY)["programs"] if r.get("enabled")]
            if active[0]["path"]!=e.NEW_PATH: raise ValueError("program_admission_identity")
        c.validate_registered_task=validate
        def ingest(tasks,**kwargs):
            assert kwargs["dry_run"] is True and kwargs["write_evidence"] is False
            with guard(tasks,self.root): validate(tasks[0],self.root)
            assert (self.root/e.REGISTRY).read_bytes()==self.original
            return {"manifest":{"ingested":[{"task_id":self.task["task_id"]}],"errors":[],"skipped":[],"canonical_transaction":None}}
        self.api=SimpleNamespace(controller=c,rows=lambda root:copy.deepcopy(self.rows),now=lambda:datetime.now(timezone.utc),
            dispatch=SimpleNamespace(evaluate_worker_dispatch=lambda *args,**kwargs:copy.deepcopy(self.gate),classify_task_risk=lambda kind,p:"RESEARCH_EXECUTION" if kind=="freqtrade_min_backtest" else "RECOVERY_SAFE"),
            annotate=lambda task:{"status":"PASS"},capacity=lambda tasks:{"requested_bytes":132*1024*1024},ingest=ingest)

    def tearDown(self): self.tmp.cleanup()

    def run_helper(self,enable=False):
        return e.run(self.root,e.sha(self.original),e.sha((self.root/e.NEW_PATH).read_bytes()),self.api,self.root/"report",self.root/"observer.lock",enable)

    def test_preview_no_enable_no_recursive_lock(self):
        out=self.run_helper()
        self.assertEqual(out["status"],"PREVIEW_PASS_NOT_ENABLED")
        self.assertEqual((self.root/e.REGISTRY).read_bytes(),self.original)

    def test_enable_and_behavioral_restore(self):
        self.run_helper(True)
        registry=json.loads((self.root/e.REGISTRY).read_text())
        self.assertFalse(registry["programs"][0]["enabled"])
        self.assertTrue(registry["programs"][1]["enabled"])
        self.assertEqual(registry["retained"],"yes")
        proof=e.restore(self.root,self.root/"report/receipt.json",self.api,self.root/"observer.lock")
        self.assertEqual(proof["v7_admission_refused"],"program_admission_identity")
        self.assertEqual((self.root/e.REGISTRY).read_bytes(),self.original)

    def test_competing_attempt_rejected(self):
        self.rows.append(dict(self.rows[0],id="another-research",status="pending"))
        with self.assertRaisesRegex(ValueError,"competing_economic_attempt"): self.run_helper()

    def test_six_spent_rejected(self):
        self.rows.extend(dict(self.rows[0],id="root-ascent-extra-"+str(i)) for i in range(3))
        with self.assertRaisesRegex(ValueError,"six_attempt_ceiling"): self.run_helper()

    def test_projection_duplicates_not_double_charged(self):
        self.rows+=copy.deepcopy(self.rows)
        self.assertEqual(self.run_helper()["canonical_recount"]["consumed_attempts"],3)

    def test_second_claim_charged(self):
        self.rows[0]["claim"]="claim1"
        self.rows.append(dict(self.rows[0],claim="claim2"))
        self.assertEqual(self.run_helper()["canonical_recount"]["consumed_attempts"],4)

    def test_baseline_semantic_any_prior_admission_blocks(self):
        self.rows.append(dict(self.rows[0],id="old-baseline",semantic="baseline"))
        with self.assertRaisesRegex(ValueError,"baseline_semantic"): self.run_helper()

    def test_old_missing_is_not_refunded(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError,"original_three_missing"): self.run_helper()

    def test_exact_worker_hash_required(self):
        self.identity["package_hash"]="d"*64
        with self.assertRaisesRegex(ValueError,"worker_exact_identity"): self.run_helper()

    def test_future_heartbeat_rejected(self):
        self.gate["canonical_runtime_age_seconds"]=-1
        with self.assertRaisesRegex(ValueError,"stale_or_future"): self.run_helper()

    def test_native_flag_required(self):
        self.task["params"]["require_native_execution_contract_v1"]=1
        with self.assertRaisesRegex(ValueError,"native_flag"): self.run_helper()

    def test_registry_cas_refuses_external_edit(self):
        (self.root/e.REGISTRY).write_bytes(self.original+b" ")
        with self.assertRaisesRegex(ValueError,"CAS"): self.run_helper(True)

    def test_post_enable_validation_failure_restores_behavior(self):
        old=self.api.controller.validate_registered_task
        def validate(task,root):
            if self.held and (root/e.REGISTRY).read_bytes()!=self.original:
                raise ValueError("synthetic_postwrite_failure")
            return old(task,root)
        self.api.controller.validate_registered_task=validate
        with self.assertRaisesRegex(ValueError,"synthetic_postwrite_failure"): self.run_helper(True)
        self.assertEqual((self.root/e.REGISTRY).read_bytes(),self.original)
        self.assertEqual(json.loads((self.root/"report/receipt.json").read_text())["status"],"ROLLED_BACK")

    def test_restore_refuses_existing_v7_task(self):
        self.run_helper(True)
        self.rows.append(dict(self.rows[0],id=self.task["task_id"]))
        with self.assertRaisesRegex(ValueError,"cannot_cancel"): e.restore(self.root,self.root/"report/receipt.json",self.api,self.root/"observer.lock")

    def test_sqlite_projection_reads_only_task_metadata(self):
        connection=sqlite3.connect(self.root/"14_ledgers/v8_canonical_core.sqlite3")
        connection.execute("CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_json TEXT)")
        connection.execute("INSERT INTO outbox VALUES(1,0,?,?)",(str(self.root/"14_ledgers/tasks.jsonl"),json.dumps({"task_id":"t","task_type":"freqtrade_min_backtest","status":"failed","params":{"research_semantic_sha256":"s"}})))
        connection.commit(); connection.close()
        self.assertEqual(e.canonical_rows(self.root)[0]["semantic"],"s")

    def test_canonical_change_after_preview_blocks_commit(self):
        old=self.api.ingest
        def ingest(*args,**kwargs):
            result=old(*args,**kwargs)
            self.rows.append(dict(self.rows[0],id="root-ascent-new-attempt"))
            return result
        self.api.ingest=ingest
        with self.assertRaisesRegex(ValueError,"canonical_task_state_changed"): self.run_helper(True)
        self.assertEqual((self.root/e.REGISTRY).read_bytes(),self.original)

    def test_restore_requires_operator_preimage_pin(self):
        self.run_helper(True)
        with self.assertRaisesRegex(ValueError,"rollback_operator_preimage_pin"):
            e.restore(self.root,self.root/"report/receipt.json",self.api,self.root/"observer.lock","f"*64)


if __name__=="__main__":
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    print(stream.getvalue())
    (HERE/"TEST_RESULTS.json").write_bytes(e.encoded({"status":"PASS" if result.wasSuccessful() else "FAIL","tests":result.testsRun,"output":stream.getvalue(),"scope":"local synthetic APIs/locks/registry plus real SQLite read-only projection; no Hub activation"}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
