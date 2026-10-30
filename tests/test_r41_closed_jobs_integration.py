"""Original S/H/C/D/feedback readers with new storage hooks, private fixtures."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(ROOT/"producer"),str(ROOT)]
import supply_core as S
import historical_research_v1 as H
import history_runtime as HR
import input_versions as I
import continuing_plan as C
import result_delivery as D
import contract_v1 as CV
import feedback_state as FS
from producer import l0_refinement_v1 as R


def digest(value):return hashlib.sha256(str(value).encode()).hexdigest()


class Integration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.store=S._job_store();self.producer="synthetic-producer"
        S.atomic(self.root/"handoff/HANDOFF.json",{"producer_id":self.producer})
        rows=[self.closed(1),self.closed(2),self.closed(3),self.closed(4,padding=200000)]
        rows[0].update(status="FAILED",historical_version="a"*64,research_exit=1,
            history_stage_charges={"main":{"cpu_seconds":7200,"wall_seconds":3600}})
        rows[1].update(status="RECONCILE_REQUIRED",history_stage_reservation={"unknown":True})
        rows[2].update(status="RESERVED")
        self.original={"supply":{"version":S.VERSION,"jobs":rows,"last_batch":"B21"},
            "historical_research":{"enabled":True,"version":"a"*64},"unknown_root":{"kept":True}}
        S.atomic(self.root/"state/continuation.json",self.original)
    def closed(self,number,padding=0):
        row={"item":str(number),"candidate_hash":digest("candidate"+str(number)),"param_id":"R41L0T"+str(number),
            "stage":"IS","timerange":H.IS_RANGE,"batch_id":"B21","parent_feedback":None,
            "status":"PACKAGED","delivery_kind":"RESEARCH_RESULT","research_purpose":"DEVELOPMENT_ONLY",
            "continuing_plan_id":"c"*64,"research_exit":0,"pid":10000+number,"born":1000.0+number,
            "opaque_original_metadata":"x"*padding}
        text=S.render(H.frozen_row("trend"),row["param_id"]).encode();row["strategy_sha256"]=S.digest(text)
        S.exclusive(self.root/("strategies/qfthin_"+row["param_id"].lower()+".py"),text)
        result={k:row[k] for k in ("item","param_id","candidate_hash","stage","timerange")}
        result["research_status"]="COMPLETE";S.atomic(self.root/("items/"+str(number)+"/result.json"),result)
        document={"candidate_sha256":row["candidate_hash"],"input_sha256":"a"*64,"evaluation_sha256":"b"*64,
            "original_decision":"TEST","result_file_sha256":S.file_hash(self.root/("items/"+str(number)+"/result.json")),
            "completed_at":"2026-10-25T08:00:00Z","original_ref":"items/"+str(number)+"/result.json"}
        identity=S.digest(CV.canonical_bytes(document));row["result_sha256"]=identity
        receipt={"schema_version":1,"receipt_id":"research-result-"+S.digest(CV.canonical_bytes([self.producer,identity])),
            "status":"VERIFIED","purpose":"RESEARCH_RESULT_ONLY","result_sha256":identity,"candidate_sha256":row["candidate_hash"],
            "original_decision":"TEST","first_received_at":"2026-10-25T08:01:00Z","duplicate":False,
            "execution_qualification":"NOT_GRANTED","live":False}
        raw=S.canonical(receipt);sha=S.digest(raw);ref="outbox/result_receipts/"+sha+".json"
        S.exclusive(self.root/ref,raw)
        outbox={"schema_version":1,"delivery_kind":"RESEARCH_RESULT","producer_id":self.producer,"item":str(number),
            "param_id":row["param_id"],"result":document,"result_sha256":identity,"status":"VERIFIED",
            "receipt":receipt,"receipt_ref":ref.replace("/","\\"),"receipt_sha256":sha}
        S.atomic(self.root/("outbox/result-"+identity+".result-queued"),outbox)
        return row
    def save(self,state=None):
        with S.lock(self.root/"state/.core-write.lock"):
            state=S.state_locked(self.root) if state is None else state
            with patch.object(S,"process_alive",return_value=False):
                return S.save_state(self.root,state)
    def read(self):return S.load(self.root/"state/continuation.json")
    def test_actual_S_full_plain_list_H_7200_and_C_seen_are_preserved(self):
        before=C._seen(self.root,self.original["supply"]["jobs"]);self.save();jobs=S.jobs(self.root)
        self.assertIs(type(jobs),list);self.assertEqual(jobs,self.original["supply"]["jobs"])
        self.assertEqual(C._seen(self.root,jobs),before)
        state=self.read();manifest={"identity":{"request":{"budget":{"cpu_seconds":7200,"wall_seconds":3600}}},"candidates":[]}
        with patch.object(I,"make_plan",return_value={"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"}), \
            patch.object(HR,"manifest",return_value=manifest),patch.object(HR,"authority_error",return_value=None):
            options,_=HR.available(self.root,state)
        self.assertEqual(options,[]);self.assertEqual(state["historical_wait"]["reason"],"HISTORY_BUDGET_EXHAUSTED")
        wire=self.store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertEqual(len(wire["supply"]["jobs"]),3)
        self.assertEqual(wire["supply"][self.store.KEY]["archived_count"],1)
    def test_existing_feedback_reader_and_original_D_receipt_accept_archived_job(self):
        self.save();target=self.original["supply"]["jobs"][-1]
        followup={"successor_candidates":[target["candidate_hash"]],"successor_batches":["B21"],"parent":None}
        evidence=FS.successor_observation(self.root,followup,S.jobs(self.root))
        self.assertEqual(evidence["state"],"ALL_HUB_VERIFIED");self.assertFalse(evidence["G2_improvement"])
    def test_old_author_duplicate_shards_only_with_the_original_finite_receipt_scope(self):
        target=self.original["supply"]["jobs"][-1]
        outbox=self.root/("outbox/result-"+target["result_sha256"]+".result-queued")
        row=S.load(outbox)
        receipt=dict(row["receipt"],duplicate=True,origin_producer_id="old-author",
            receipt_id="research-result-"+S.digest(CV.canonical_bytes(["old-author",row["result_sha256"]])))
        raw=S.canonical(receipt)+b"\n";receipt_hash=S.digest(raw)
        ref="outbox/result_receipts/"+receipt_hash+".json";S.exclusive(self.root/ref,raw)
        row.update(receipt=receipt,receipt_ref=ref,receipt_sha256=receipt_hash);S.atomic(outbox,row)
        self.save()
        self.assertEqual(self.read()["supply"]["jobs"],self.original["supply"]["jobs"])
        wire=self.store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertNotIn(self.store.KEY,wire["supply"])
        self.assertEqual(wire["supply"][self.store.STATUS]["protected_evidence_unknown_count"],1)
        S.atomic(self.root/"freeze/result_delivery.json",{"allowed_receipt_producers":["unlisted-author"]})
        self.save(self.read())
        wire=self.store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertNotIn(self.store.KEY,wire["supply"])
        S.atomic(self.root/"freeze/result_delivery.json",{"allowed_receipt_producers":["old-author"]})
        self.save(self.read())
        wire=self.store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertEqual(wire["supply"][self.store.KEY]["archived_count"],1)
        self.assertEqual(self.read()["supply"]["jobs"],self.original["supply"]["jobs"])
        self.assertEqual(S.load(outbox)["receipt"]["receipt_id"],receipt["receipt_id"])
        self.assertEqual(S.load(outbox)["receipt"]["first_received_at"],receipt["first_received_at"])
    def test_S_update_job_can_reactivate_old_record_without_deleting_original(self):
        self.save();target=self.original["supply"]["jobs"][-1]
        originals=list((self.root/"state/closed_jobs_v1/chunks").iterdir())
        S.update_job(self.root,target["candidate_hash"],status="RECONCILE_REQUIRED",reason="SYNTHETIC_RECOVERY")
        self.assertEqual(S.jobs(self.root)[-1]["status"],"RECONCILE_REQUIRED")
        self.assertTrue(all(path.exists() for path in originals))
        self.assertEqual(self.read()["supply"][self.store.KEY]["archived_count"],0)
    def test_R_check_uses_committed_physical_projection_not_large_logical_list(self):
        self.save();state=self.read()
        state["supply"]["jobs"].extend(self.closed(i,padding=40000) for i in range(5,21))
        self.save(state);restored=self.read()
        self.assertGreater(len(S.canonical(restored)),S.MAX_STATE)
        physical=R.check_state_bound(restored,root=self.root)
        self.assertLess(physical["bytes"],S.MAX_STATE)
        self.assertEqual(physical["bytes"],(self.root/"state/continuation.json").stat().st_size)
        with self.assertRaisesRegex(ValueError,"root_required"):R.check_state_bound(restored)
    def test_upload_try_lock_busy_keeps_live_journal_and_prior_records_without_new_compaction(self):
        self.save();state=self.read();state["supply"]["jobs"].append(self.closed(5,padding=100))
        original=S.lock;calls=[]
        @contextmanager
        def lock(path,wait=True):
            calls.append((Path(path).name,wait))
            if Path(path).name==".core-result-upload.lock":raise BlockingIOError("fixture_upload_busy")
            with original(path,wait=wait):yield
        with patch.object(S,"lock",lock):self.save(state)
        self.assertIn((".core-result-upload.lock",False),calls)
        self.assertEqual(len(S.jobs(self.root)),5)
        wire=self.store.decoded((self.root/"state/continuation.json").read_bytes())
        self.assertEqual(wire["supply"][self.store.KEY]["archived_count"],1)
        self.assertEqual(wire["supply"]["jobs"][-1]["item"],"5")
    def test_atomic_io_BlockingIO_is_not_misclassified_as_lock_busy_or_retried(self):
        self.save();state=self.read();before=(self.root/"state/continuation.json").read_bytes()
        with patch.object(S,"atomic",side_effect=BlockingIOError("fixture_disk_error")) as write:
            with self.assertRaisesRegex(BlockingIOError,"disk_error"):self.save(state)
        self.assertEqual(write.call_count,1)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)


if __name__=="__main__":unittest.main()
