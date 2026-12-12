"""Shard/CAS/receipt regressions in private temporary states, no live migration."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import closed_jobs_v1 as J


def sha(value):return hashlib.sha256(str(value).encode()).hexdigest()


def job(number):
    return {"item":str(number),"candidate_hash":sha("candidate"+str(number)),"param_id":"R41L0T"+str(number),
        "status":"PACKAGED","delivery_kind":"RESEARCH_RESULT","research_purpose":"DEVELOPMENT_ONLY",
        "continuing_plan_id":"c"*64,"result_sha256":sha("result"+str(number)),
        "research_exit":0,"pid":number+10000,"born":1000.0+number,"packaged_at":"2026-10-25T08:00:00Z",
        "strategy_sha256":sha("strategy"+str(number)),"unknown_original_field":{"preserved":True}}


def proof(value):return {"policy":"ACCEPTED_DEVELOPMENT_LIGHT_RESULT_V1","test_fixture_sha256":sha(value["candidate_hash"])}


class Files:
    def __init__(self,root):self.root=root;self.fail_atomic=False
    def atomic(self,path,value):
        if self.fail_atomic:raise RuntimeError("injected_before_control_commit")
        raw=J.encoded(value)
        if len(raw)>J.MAX_FILE:raise ValueError("original_atomic_boundary")
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as output:
            temporary=Path(output.name);output.write(raw);output.flush();os.fsync(output.fileno())
        os.replace(temporary,path)
    def exclusive(self,path,raw):
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists():
            if path.read_bytes()!=raw:raise ValueError("original_exclusive_conflict")
        else:path.write_bytes(raw)


class ClosedJobs(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.files=Files(self.root)
        legacy=job(1);legacy.update(status="FAILED",historical_version="a"*64,
            history_stage_charges={"main":{"cpu_seconds":7200,"wall_seconds":3600}},research_exit=1)
        unknown=job(2);unknown.update(status="RECONCILE_REQUIRED",history_stage_reservation={"cpu_seconds":120,"UNKNOWN":True})
        ready=job(3);ready.update(status="RESERVED")
        self.original={"unknown_root":{"kept":True},"supply":{"jobs":[legacy,unknown,ready]+[job(i) for i in range(4,30)],
            "version":"original","last_batch":"B20"},"historical_research":{"version":"a"*64}}
        self.files.atomic(self.root/"state/continuation.json",self.original)
        self.legacy_raw=(self.root/"state/continuation.json").read_bytes()
    def load(self):return J.load(self.root,(self.root/"state/continuation.json").read_bytes())
    def save(self,state=None,**kwargs):
        return J.save(self.root,state if state is not None else self.load(),atomic=self.files.atomic,
            exclusive=self.files.exclusive,compact_at=1,**kwargs)
    def wire(self):return json.loads((self.root/"state/continuation.json").read_bytes())
    def manifest(self):return J.decoded(J._reference(self.root,self.wire()["supply"][J.KEY]["manifest"],"manifests"))
    def clean(self,state):return {k:v for k,v in state.items() if k!=J.CONTEXT}

    def test_plain_list_roundtrip_keeps_all_fields_order_unknown_and_old_7200(self):
        state=self.load();self.assertIs(type(state["supply"]["jobs"]),list)
        summary=self.save(state,eligible=proof)
        self.assertEqual((summary["inline_jobs"],summary["archived_jobs"]),(3,26))
        restored=self.load();self.assertEqual(restored["supply"]["jobs"],self.original["supply"]["jobs"])
        self.assertEqual(restored["unknown_root"],self.original["unknown_root"])
        self.assertEqual(sum(x["cpu_seconds"] for j in restored["supply"]["jobs"] for x in j.get("history_stage_charges",{}).values()),7200)
        self.assertEqual([j["status"] for j in self.wire()["supply"]["jobs"]],["FAILED","RECONCILE_REQUIRED","RESERVED"])
        self.assertEqual(J._reference(self.root,self.manifest()["legacy"],"legacy"),self.legacy_raw)
        self.assertEqual(len(list((self.root/"state/closed_jobs_v1/legacy").iterdir())),1)

    def test_seen_numbering_and_reservation_state_still_exact(self):
        state=self.load();before=deepcopy(state["supply"]["jobs"]);self.save(state,eligible=proof)
        view=self.load()["supply"]["jobs"]
        self.assertEqual({j["candidate_hash"] for j in before},{j["candidate_hash"] for j in view})
        self.assertEqual(max(int(j["item"]) for j in view),29)
        self.assertEqual(view[1]["history_stage_reservation"],before[1]["history_stage_reservation"])

    def test_root_observation_save_does_not_copy_legacy_each_checkpoint(self):
        self.save(eligible=proof);before=list((self.root/"state/closed_jobs_v1/legacy").iterdir())
        for i in range(3):
            state=self.load();state["checked_at"]=str(i);self.save(state,eligible=None)
        self.assertEqual(list((self.root/"state/closed_jobs_v1/legacy").iterdir()),before)
        self.assertEqual(self.load()["supply"]["jobs"],self.original["supply"]["jobs"])

    def test_observation_reuses_committed_archive_without_publishing_it_again(self):
        self.save(eligible=proof)
        pointer = self.wire()["supply"][J.KEY]
        state = self.load()
        state["checked_at"] = "after archive"
        with patch.object(self.files, "exclusive", side_effect=AssertionError("unexpected archive publication")):
            self.save(state, eligible=proof)
        self.assertEqual(self.wire()["supply"][J.KEY], pointer)
        self.assertEqual(self.load()["supply"]["jobs"], self.original["supply"]["jobs"])

    def closed_reads(self, operation):
        reads=[];read=J._read
        def counted(path,*args,**kwargs):
            raw=read(path,*args,**kwargs)
            if "closed_jobs_v1" in path.parts:reads.append((str(path),len(raw)))
            return raw
        with patch.object(J,"_read",side_effect=counted):result=operation()
        return result,reads

    def test_projection_and_observation_validate_each_closed_original_once(self):
        self.save(eligible=proof);state=self.load();manifest=self.manifest()
        pointer=self.wire()["supply"][J.KEY]["manifest"]
        refs=[("manifests",pointer),("legacy",manifest["legacy"])]
        refs.extend(("chunks",entry["reference"]) for entry in manifest["chunks"])
        expected=sorted((str(self.root/"state/closed_jobs_v1"/kind/ref["filename"]),ref["bytes"])
                        for kind,ref in refs)
        projected,reads=self.closed_reads(lambda:J.projected(self.root,state))
        self.assertEqual(projected["document"],self.wire())
        self.assertEqual(sorted(reads),expected)
        state["checked_at"]="new observation"
        _,reads=self.closed_reads(lambda:self.save(state,eligible=None))
        self.assertEqual(sorted(reads),expected)
        self.assertEqual(self.load()["supply"]["jobs"],self.original["supply"]["jobs"])

    def test_reuse_is_only_within_operation_and_does_not_hide_corruption(self):
        self.save(eligible=proof);first=self.load();second=self.load()
        first["supply"]["jobs"][3]["unknown_original_field"]["preserved"]=False
        self.assertTrue(second["supply"]["jobs"][3]["unknown_original_field"]["preserved"])
        J.projected(self.root,second)
        manifest=self.manifest()
        refs=[("legacy",manifest["legacy"]),("chunks",manifest["chunks"][0]["reference"])]
        for kind,ref in refs:
            path=self.root/"state/closed_jobs_v1"/kind/ref["filename"];raw=path.read_bytes()
            path.write_bytes(raw+b" ")
            try:
                for operation in (lambda:J.projected(self.root,second),lambda:self.save(second,eligible=None)):
                    with self.assertRaisesRegex(ValueError,"reference_identity"):operation()
            finally:path.write_bytes(raw)
        self.assertEqual(self.load()["supply"]["jobs"],self.original["supply"]["jobs"])

    def test_active_plan_view_revalidates_files_and_changed_control(self):
        state = self.load()
        state["native_test"] = {"active_plan": {"plan_id": "a" * 64}}
        self.save(state, eligible=proof)
        view = J.ActivePlanView(self.root)
        expected = state["native_test"]["active_plan"]
        with patch.object(J, "_loaded", wraps=J._loaded) as expand:
            first = view.read(self.root, "original")
            self.assertEqual(first, expected)
            first["plan_id"] = "changed in caller"
            self.assertEqual(view.read(self.root, "original"), expected)
            self.assertEqual(expand.call_count, 1)

        shard = self.root / "state/closed_jobs_v1/chunks" / self.manifest()["chunks"][0]["reference"]["filename"]
        raw = shard.read_bytes()
        shard.write_bytes(b" " + raw[1:])
        with self.assertRaisesRegex(ValueError, "closed_jobs_reference_identity"):
            view.read(self.root, "original")
        shard.write_bytes(raw)

        state = self.load()
        state["native_test"]["active_plan"] = None
        self.save(state)
        self.assertIsNone(view.read(self.root, "original"))
        control = self.wire()
        control["supply"][J.KEY]["full_jobs_sha256"] = "0" * 64
        self.files.atomic(self.root / "state/continuation.json", control)
        with self.assertRaisesRegex(ValueError, "closed_jobs_full_identity"):
            view.read(self.root, "original")

    def test_busy_upload_lock_mode_adds_no_new_shards_or_loses_jobs(self):
        self.save(eligible=proof);state=self.load();state["supply"]["jobs"].append(job(30))
        result=self.save(state,eligible=None)
        self.assertEqual((result["inline_jobs"],result["archived_jobs"]),(4,26))
        self.assertEqual(len(self.load()["supply"]["jobs"]),30)
        self.assertEqual(self.wire()["supply"]["jobs"][-1]["item"],"30")

    def test_changed_archived_job_reactivates_inline_old_original_immutable(self):
        self.save(eligible=proof);old_chunks=list((self.root/"state/closed_jobs_v1/chunks").iterdir())
        state=self.load();state["supply"]["jobs"][3]["status"]="RECONCILE_REQUIRED"
        with self.assertRaisesRegex(ValueError,"changed_archive_requires_save"):J.projected(self.root,state)
        result=self.save(state,eligible=proof)
        self.assertEqual((result["inline_jobs"],result["archived_jobs"]),(4,25))
        self.assertEqual(self.load()["supply"]["jobs"][3]["status"],"RECONCILE_REQUIRED")
        self.assertTrue(all(path.exists() for path in old_chunks))

    def test_all_archives_reactivated_keep_one_legacy_anchor_and_modern_cas_layout(self):
        self.save(eligible=proof);before=self.manifest()["legacy"]
        state=self.load()
        for value in state["supply"]["jobs"]:
            if value["status"]=="PACKAGED":value["status"]="RECONCILE_REQUIRED"
        self.save(state,eligible=None)
        wire=self.wire();self.assertEqual(wire["supply"][J.KEY]["archived_count"],0)
        self.assertEqual(self.manifest()["legacy"],before)
        self.assertEqual(J.projected(self.root,self.load())["document"],wire)
        restored=self.load()
        for value in restored["supply"]["jobs"]:
            if value["item"] not in ("1","2","3"):value["status"]="PACKAGED"
        self.save(restored,eligible=proof)
        self.assertEqual(self.manifest()["legacy"],before)
        self.assertEqual(len(list((self.root/"state/closed_jobs_v1/legacy").iterdir())),1)

    def test_no_failed_unknown_full_package_parent_or_pending_intent_is_archived(self):
        state=self.load();jobs=state["supply"]["jobs"]
        jobs[3].update(status="PACK_ERROR");jobs[4].update(parent_feedback={"unknown":True})
        jobs[5].update(delivery_kind="FULL_PACKAGE");jobs[6].update(history_stage_charges={"old":{"cpu_seconds":7200}})
        state["supply"]["pending_batch"]={"jobs":[{"candidate_hash":jobs[7]["candidate_hash"]}]}
        self.save(state,eligible=proof)
        self.assertEqual([j["item"] for j in self.wire()["supply"]["jobs"]],list(map(str,range(1,9))))

    def test_stale_control_and_caller_history_removal_rejected(self):
        a=self.load();b=self.load();a["new_fact"]=True;self.save(a,eligible=proof)
        before=(self.root/"state/continuation.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"stale_or_unbound"):self.save(b,eligible=proof)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        for action in (lambda rows:rows.pop(),lambda rows:rows.reverse(),lambda rows:rows.append(deepcopy(rows[0]))):
            state=self.load();action(state["supply"]["jobs"])
            with self.assertRaises(ValueError):self.save(state,eligible=proof)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_crash_before_pointer_publish_preserves_legacy_and_resumes_without_loss(self):
        state=self.load();self.files.fail_atomic=True
        with self.assertRaisesRegex(RuntimeError,"before_control_commit"):self.save(state,eligible=proof)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),self.legacy_raw)
        self.assertEqual(self.load()["supply"]["jobs"],self.original["supply"]["jobs"])
        self.files.fail_atomic=False;self.save(state,eligible=proof)
        self.assertEqual(self.load()["supply"]["jobs"],self.original["supply"]["jobs"])

    def test_missing_corrupt_symlink_or_wrong_root_hash_is_unknown_never_empty(self):
        self.save(eligible=proof);entry=self.manifest()["chunks"][0]["reference"]
        path=self.root/"state/closed_jobs_v1/chunks"/entry["filename"];raw=path.read_bytes()
        path.unlink()
        with self.assertRaises(FileNotFoundError):self.load()
        path.write_bytes(raw+b"x")
        with self.assertRaisesRegex(ValueError,"reference_identity"):self.load()
        path.unlink();other=self.root/"original";other.write_bytes(raw);path.symlink_to(other)
        with self.assertRaisesRegex(ValueError,"path_symlink"):self.load()
        path.unlink();path.write_bytes(raw)
        wire=self.wire();wire["supply"][J.KEY]["full_jobs_sha256"]="0"*64
        self.files.atomic(self.root/"state/continuation.json",wire)
        with self.assertRaisesRegex(ValueError,"full_identity"):self.load()

    def test_nonjob_state_overflow_does_not_truncate_or_change_control(self):
        self.save(eligible=proof);before=(self.root/"state/continuation.json").read_bytes()
        state=self.load();state["unknown_large_namespace"]="x"*J.MAX_FILE
        with self.assertRaisesRegex(ValueError,"no_truncation"):self.save(state,eligible=proof)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_physical_projection_separates_large_plain_view_from_control_bound(self):
        self.save(eligible=proof);state=self.load()
        state["supply"]["jobs"].extend(job(i) for i in range(30,6001))
        result=self.save(state,eligible=proof)
        view=self.load();project=J.projected(self.root,view)
        self.assertEqual(len(view["supply"]["jobs"]),6000)
        self.assertGreater(len(J.encoded(self.clean(view))),J.MAX_FILE)
        self.assertLess(project["bytes"],J.MAX_FILE)
        self.assertEqual(result["control_bytes"],project["bytes"])
        self.assertEqual(project["document"],self.wire())
        self.assertEqual(sum(x["cpu_seconds"] for j in view["supply"]["jobs"] for x in j.get("history_stage_charges",{}).values()),7200)
        self.assertIs(type(view["supply"]["jobs"]),list)

    def test_64_records_each_8192_bytes_include_container_overhead_without_global_failure(self):
        jobs=[]
        for position in range(64):
            value=job(position+1);value["boundary_padding"]=""
            record={"position":position,"job":value,"closure":proof(value)}
            value["boundary_padding"]="x"*(8192-len(J.encoded(record)))
            self.assertEqual(len(J.encoded(record)),8192)
            jobs.append(value)
        original={"supply":{"jobs":jobs,"version":"original","last_batch":"B20"}}
        self.files.atomic(self.root/"state/continuation.json",original)
        before=(self.root/"state/continuation.json").read_bytes()
        self.assertLessEqual(len(before),J.MAX_FILE)
        result=self.save(eligible=proof)
        self.assertEqual((result["archived_jobs"],result["inline_jobs"]),(63,1))
        self.assertEqual(self.load()["supply"]["jobs"],jobs)
        wire=self.wire();status=wire["supply"][J.STATUS]
        self.assertEqual(status["protected_chunk_capacity_count"],1)
        self.assertEqual(status["protected_chunk_capacity"][0]["reason"],"closed_jobs_full_chunk_capacity")
        self.assertEqual(wire["supply"]["jobs"][0]["candidate_hash"],jobs[-1]["candidate_hash"])
        for descriptor in self.manifest()["chunks"]:
            self.assertLessEqual(descriptor["reference"]["bytes"],J.MAX_FILE)
        self.assertEqual(J._reference(self.root,self.manifest()["legacy"],"legacy"),before)


class Acceptance(unittest.TestCase):
    def setUp(self):
        ClosedJobs.setUp(self);self.target=job(50);self.calls=[]
        result={"item":"50","candidate_hash":self.target["candidate_hash"],"untouched_metrics":"UNKNOWN"}
        self.files.atomic(self.root/"items/50/result.json",result);raw=(self.root/"items/50/result.json").read_bytes()
        self.receipt={"status":"VERIFIED","receipt_id":"synthetic-no-signature-claim"}
        data=J.encoded(self.receipt);ref="outbox/result_receipts/"+J.digest(data)+".json"
        self.files.exclusive(self.root/ref,data)
        self.row={"status":"VERIFIED","delivery_kind":"RESEARCH_RESULT","item":"50","param_id":self.target["param_id"],
            "result_sha256":self.target["result_sha256"],"receipt":self.receipt,"receipt_ref":ref,"receipt_sha256":J.digest(data),
            "result":{"candidate_sha256":self.target["candidate_hash"],"result_file_sha256":J.digest(raw)}}
        self.row.update(schema_version=1,producer_id="synthetic-producer")
        self.row["result"]["original_ref"]="items/50/result.json"
        identity=J.digest(J.encoded(self.row["result"])[:-1]);self.target["result_sha256"]=identity
        self.row["result_sha256"]=identity
        self.files.atomic(self.root/"handoff/HANDOFF.json",{"producer_id":"synthetic-producer"})
        self.path=self.root/("outbox/result-"+self.target["result_sha256"]+".result-queued")
        self.files.atomic(self.path,self.row)
    def validator(self,receipt,row):
        self.calls.append((receipt,row))
        if receipt["status"]!="VERIFIED":raise ValueError("strict_original_validator_rejected")
    def accepted(self,alive=False):
        return J.accepted_light_result(self.root,self.target,process_alive=lambda *args:alive,
            receipt_validator=self.validator,canonical_bytes=lambda value:J.encoded(value)[:-1])
    def test_receipt_full_result_bytes_and_original_validator_bound(self):
        result=self.accepted();self.assertEqual(result["policy"],"ACCEPTED_DEVELOPMENT_LIGHT_RESULT_V1")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(result["receipt_sha256"],self.row["receipt_sha256"])
        self.assertEqual(self.path.read_bytes(),J.encoded(self.row))
    def test_unaccepted_outbox_or_alive_unknown_process_stays_inline(self):
        for status in ("QUEUED","RETRY","NEEDS_REPAIR","RECEIVED","UNKNOWN"):
            row=deepcopy(self.row);row["status"]=status;self.files.atomic(self.path,row)
            self.assertIsNone(self.accepted())
        self.files.atomic(self.path,self.row)
        for alive in (True,None):self.assertIsNone(self.accepted(alive))
    def test_missing_or_corrupt_receipt_and_result_cannot_certify_closed(self):
        receipt=self.root/self.row["receipt_ref"];raw=receipt.read_bytes();receipt.unlink()
        self.assertIsNone(self.accepted());receipt.write_bytes(raw+b"x")
        with self.assertRaisesRegex(ValueError,"accepted_receipt_identity"):self.accepted()
        receipt.write_bytes(raw);(self.root/"items/50/result.json").write_bytes(b"{}\n")
        with self.assertRaisesRegex(ValueError,"original_result_identity"):self.accepted()

    def test_bad_first_closure_is_protected_while_later_valid_job_can_shard(self):
        state=J.load(self.root,(self.root/"state/continuation.json").read_bytes())
        bad=state["supply"]["jobs"][3]["candidate_hash"]
        def eligible(value):
            if value["candidate_hash"]==bad:raise J.ClosureUnavailable("receipt_identity")
            return proof(value)
        result=J.save(self.root,state,atomic=self.files.atomic,exclusive=self.files.exclusive,
            eligible=eligible,compact_at=1)
        wire=json.loads((self.root/"state/continuation.json").read_bytes())
        self.assertEqual(result["archived_jobs"],25)
        self.assertIn(bad,{row["candidate_hash"] for row in wire["supply"]["jobs"]})
        self.assertEqual(wire["supply"][J.STATUS]["protected_evidence_unknown_count"],1)
        self.assertEqual(J.load(self.root,(self.root/"state/continuation.json").read_bytes())["supply"]["jobs"],self.original["supply"]["jobs"])

    def test_windows_receipt_separator_kept_in_original_but_fixed_lookup_is_compatible(self):
        self.row["receipt_ref"]=self.row["receipt_ref"].replace("/","\\")
        self.files.atomic(self.path,self.row)
        result=self.accepted()
        self.assertNotIn("\\",result["receipt_ref"])
        self.assertEqual(json.loads(self.path.read_bytes())["receipt_ref"],self.row["receipt_ref"])

    def test_producer_or_canonical_body_identity_mismatch_is_not_accepted(self):
        for mutation in (lambda row:row.update(producer_id="other-device"),
            lambda row:row["result"].update(candidate_sha256="f"*64),
            lambda row:row["result"].update(original_ref="items/other/result.json"),
            lambda row:row["result"].update(extra_unbound="changed")):
            row=deepcopy(self.row);mutation(row);self.files.atomic(self.path,row)
            self.assertIsNone(self.accepted())


if __name__=="__main__":unittest.main()
