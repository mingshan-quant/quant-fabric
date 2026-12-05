"""Synthetic fixtures. The optional native test uses the original runner commit path."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import family_attempts as F
import operating_counts as O


def t(day, second=0):
    return f"2026-01-{day:02d}T00:00:{second:02d}Z"


def event(kind, eid, case, day, ref=None, **fields):
    row = dict(kind=kind, id=eid, case=case, version="v1", scope="fixture", at=t(day),
               source_locator="synthetic/" + eid, source_sha256=O.digest(eid.encode()))
    if ref is not None:
        row["ref"] = ref
    return dict(row, **fields)


class Operations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        all_kinds = {k for kinds in O.METRICS.values() for k in kinds}
        self.rows = {k: [] for k in all_kinds}
        for k in range(1, 6):
            a = str(k)
            self.add(event("PRODUCED", "p"+a, a, 1))
        self.add(event("ADOPTED","a1","1",2,"p1"), event("ADOPTED","a2","2",4,"p2"),
                 event("ADOPTED","a3","3",9,"p3"), event("ROLLED_BACK","b1","1",4,"a1"),
                 event("ROLLED_BACK","b2","2",7,"a2"), event("CLOSED","c4","4",3,"p4"))
        self.add(event("EVIDENCE","e1","1",2), event("EVIDENCE","e2","1",3),
                 event("DECIDED","d1","1",4,"e2"), event("EVIDENCE","e3","2",5))
        for idx in range(1,6):
            key = str(idx)
            self.add(event("RULE","r"+key,key,2,due_at=t(6)))
            if idx != 4:
                self.add(event("TRIGGERED","tr"+key,key,7 if idx==5 else 4,"r"+key))
        self.add(event("ELIMINATED","k1","1",6,"tr1"),
                 event("ELIMINATED","k2","2",6,"tr2",at=t(6,1)))
        self.add(self.rows["ADOPTED"][0].copy())

    def add(self, *rows):
        for row in rows:
            self.rows[row["kind"]].append(row)

    def run_fixture(self, excluded=(), broken=()):
        config = dict(schema="qf_offline_operating_counts_v1",scope="fixture",start_exclusive=t(1),
                      as_of=t(10),followup_hours=48,streams={})
        for kind, rows in self.rows.items():
            if kind in excluded:
                continue
            originals = [{**r,"native_kind":r["kind"]} for r in rows]
            src = "original_" + kind + ".json"
            (self.root/src).write_text(json.dumps(originals))
            source_hash=O.digest((self.root/src).read_bytes())
            projections=[]
            locs={}
            for i,row in enumerate(rows):
                locs.setdefault(json.dumps(row,sort_keys=True), i)
                idx=locs[json.dumps(row,sort_keys=True)]
                cols={"id","case","version","at"} | ({"ref"} if kind in O.PARENT else set())
                if kind=="RULE":
                    cols.add("due_at")
                projections.append(dict(row,original_file=src,source_sha256=source_hash,source_locator="/"+str(idx),
                                        field_pointers={k:"/"+k for k in cols},match={"/native_kind":kind}))
            raw = "".join(json.dumps(r)+"\n" for r in projections).encode()
            (self.root/kind).write_bytes(raw)
            pin=O.digest(raw)
            cert=dict(scope="fixture",kind=kind,through=t(10),stream_sha256=pin,native_inventory_locator="fixture",
                      inventory_file=src,native_inventory_sha256=source_hash,exported_rows=len(rows),
                      coverage_basis={"from_origin":True},accepted_matches=[{"/native_kind":kind}])
            cert_name="cert_" + kind
            (self.root/cert_name).write_text(json.dumps(cert))
            config["streams"][kind] = {"from_origin":True, "through":t(10),"file":kind,
                                       "sha256":"0"*64 if kind in broken else pin,
                                       "accepted_matches":[{"/native_kind":kind}],
                                       "coverage_file":cert_name,"coverage_sha256":O.digest((self.root/cert_name).read_bytes())}
        path=self.root/"manifest.json"
        path.write_text(json.dumps(config))
        return O.audit(path, O.digest(path.read_bytes()))["metrics"]

    def test_full_counts(self):
        got=self.run_fixture()
        self.assertEqual({v["status"] for v in got.values()}, {"CONDITIONAL_ON_EXPORT_COVERAGE"})
        rollback, lat, kill, stock = (got[k] for k in O.METRICS)
        self.assertEqual((rollback["numerator"],rollback["denominator"],rollback["immature_adoptions"]), (1,2,1))
        self.assertEqual((lat["completed"],lat["p50_seconds"],lat["pending"],lat["pending_oldest_seconds"]),
                         (1,172800,1,432000))
        self.assertEqual((kill["numerator"],kill["denominator"],kill["late"],kill["overdue_open"],
                          kill["untriggered"],kill["first_trigger_after_due"]), (1,3,1,1,1,1))
        self.assertEqual((stock["produced_versions"],stock["ever_adopted"],stock["never_adopted"],
                          stock["closed_without_adoption"],stock["pending"]), (5,3,2,1,1))
    def test_missing_stream_and_bad_hash_stay_scoped(self):
        got=self.run_fixture(excluded=["CLOSED"],broken=["DECIDED"])
        self.assertEqual([k for k,v in got.items() if v["status"]=="UNKNOWN"],
                         ["decision_latency","unadopted_inventory"])
    def test_wrong_version(self):
        self.rows["ROLLED_BACK"][0]["version"]="v2"
        got=self.run_fixture()
        self.assertEqual(got["rollback"]["status"], "UNKNOWN")
        self.assertEqual(got["unadopted_inventory"]["pending"], 1)
    def test_conflicting_retransmission_and_orphan(self):
        self.add(dict(self.rows["EVIDENCE"][0],at=t(4)))
        self.rows["ADOPTED"][0]["ref"]="absent"
        got=self.run_fixture()
        self.assertEqual(got["decision_latency"]["status"], "UNKNOWN")
        self.assertEqual(got["rollback"]["status"], "UNKNOWN")
    def test_changed_coverage_cannot_reuse_certificate(self):
        self.run_fixture()
        path = self.root/"manifest.json"
        cfg=json.loads(path.read_bytes())
        stream=cfg["streams"]["PRODUCED"]
        stream.update(from_origin=False,opening_state="complete_product_version_state",opening_at=t(1))
        path.write_text(json.dumps(cfg))
        got=O.audit(path,O.digest(path.read_bytes()))["metrics"]
        self.assertEqual(got["unadopted_inventory"]["status"],"UNKNOWN")
        self.assertIn("coverage_certificate",str(got["unadopted_inventory"]))

    def test_zero_denominator(self):
        self.rows["ROLLED_BACK"]=[]; self.rows["ADOPTED"]=[]
        got=self.run_fixture()
        self.assertIsNone(got["rollback"]["rate"])
        self.assertEqual(got["rollback"]["rate_status"], "UNDEFINED_EMPTY_COHORT")


@unittest.skipUnless(os.environ.get("QF_COUNTER_SOURCE_ROOT"), "requires native quant-fabric checkout")
class Native(unittest.TestCase):
    def test_real_writer_retry_and_overwritten_receipt(self):
        root = Path(os.environ["QF_COUNTER_SOURCE_ROOT"]).resolve()
        sys.path.insert(0,str(root/"tools"))
        import run_research_block as R
        with tempfile.TemporaryDirectory() as folder:
            state=Path(folder)
            (state/"receipts").mkdir()
            spec={"generator":"alpha:momentum", "window":[t(1),t(8)],"pool":["A","B"]}
            block={"block_id":R._sha(spec),"spec":spec}
            lines=[]
            def write(terminal, reason, err, output):
                before = R.read_log_bytes(state/"blocks.jsonl")
                att=dict(schema=R.SCHEMA+"_ATTEMPT", **block,input_fingerprint="3"*64,
                         started_utc=t(1),pid=1148,log_prefix_bytes=len(before),log_prefix_sha256=O.digest(before))
                att["attempt_id"]=R._sha(att)
                payload=dict(tool=output,coordinates=2,effective_ids=[],clusters=0,verdict="NOT",p=.7,
                             p_exact=True,best=None)
                line,_=R.commit(state,block,("3"*64,terminal,reason,err,payload),1,lines,attempt_start=att)
                lines.append(line)
                return line
            def replay():
                return F.audit(state,O.digest((state/"blocks.jsonl").read_bytes()),
                               "2000-01-01T00:00:00Z","2099-01-01T00:00:00Z")
            rows=[dict(id=R._sha("a"),family="momentum",status="INCOMPLETE",redundancy="REDUNDANT"),
                  dict(id=R._sha("b"),family="momentum",status="NO_REBALANCE",redundancy="NEW")]
            out=dict(schema="QF_ALPHA_FACTORY_V1",counts={"coordinates":2},rows=rows)
            wait=write("WAIT","VERDICT_UNKNOWN",None,out)
            old=(state/"receipts"/(block["block_id"]+".json")).read_bytes()
            write("ERROR",None,"test failure",dict(status="ERROR"))
            write("DONE",None,None,out)
            got=replay()
            self.assertEqual(got["terminal_attempts"],3)
            b=got["block_attempts_by_generator"]["alpha:momentum"]
            self.assertEqual((b["DONE"],b["WAIT"],b["ERROR"],b["repeat_block_attempts"]), (1,1,1,2))
            # Select expectations from the frozen upstream source, never from the
            # observed output. An unrecognised/new writer must emit the new contract.
            legacy = O.digest(Path(R.__file__).read_bytes()) == "b114ef83534a4115bdfbbe60b5a96ee404a60a5ff871ea47f7d38024cbe10c2d"
            coverage = [line.get("coordinate_appearances", {}).get("coverage") for line in lines]
            self.assertEqual(coverage, [None, None, None] if legacy else ["COMPLETE", "UNKNOWN", "COMPLETE"])
            observed = got["terminal_coordinate_records_by_family"]["momentum"]
            self.assertEqual((got["terminals_without_coordinate_breakdown"],
                              got["terminal_summaries_used_without_rows"],got["terminal_summaries_cross_checked"],
                              observed["coordinate_occurrences"],observed["unscored"],observed["redundant_occurrences"]),
                             (2,0,0,2,2,1) if legacy else (1,1,1,4,4,2))
            self.assertEqual((observed["occurrences_with_question_ids"],observed["distinct_questions_in_observed_rows"],
                              observed["repeat_question_occurrences_in_id_bearing_rows"]), (2,2,0))
            (state/"receipts_by_sha").mkdir()
            (state/"receipts_by_sha"/(wait["receipt_sha256"]+".json")).write_bytes(old)
            got=replay()
            f=got["terminal_coordinate_records_by_family"]["momentum"]
            self.assertEqual((f["coordinate_occurrences"],f["distinct_questions_in_observed_rows"],
                              f["repeat_question_occurrences_in_id_bearing_rows"],f["redundant_occurrences"]), (4,2,2,2))
            self.assertEqual((got["terminals_without_coordinate_breakdown"],got["terminal_summaries_used_without_rows"],
                              got["terminal_summaries_cross_checked"],f["occurrences_with_question_ids"]),
                             (1,0,0,4) if legacy else (1,0,2,4))
            with self.assertRaisesRegex(ValueError,"source_sha256_mismatch"):
                F.audit(state,"f"*64,t(1),t(9))
            log=state/"blocks.jsonl"
            log.write_bytes(log.read_bytes()+log.read_bytes().splitlines(keepends=True)[0])
            with self.assertRaisesRegex(ValueError,"attempt_prefix_or_identity"):
                replay()
    def test_native_xs_layout_and_coordinate_coverage(self):
        def row(i,kind):
            return {"question_id":O.digest(str(i).encode()),"kind":kind,"status":"COMPLETE"}
        rec={"output":{"schema":"QF_RESEARCH_BATCH_V2","counts":{"coordinates":2},
                       "families":[{"rows":[row(1,"mom"),row(2,"rev")]}]}}
        self.assertEqual([r[0] for r in F.original_coordinate_rows(rec)],["xs:mom","xs:rev"])
        rec["output"]["counts"]["coordinates"]=3
        with self.assertRaisesRegex(ValueError,"coordinate_count_mismatch"):
            F.original_coordinate_rows(rec)


class FeedbackAndCoverage(unittest.TestCase):
    def test_native_feedback_clock_and_identity(self):
        import feedback_latency as L
        row={"run_id":"run","result_type":"ROUND_CLOSED","trade_id":12,"sequence":12,"package_sha256":"8"*64}
        row["event_id"]="round-"+L.native({"run_id":"run","event_type":"ROUND_CLOSED","sequence":12})
        key=L.native(["run","ROUND_CLOSED",12])
        rec=dict(schema_version=1,result_key=key,receptions=dict(origin="CURRENT_GET",status="SUCCESSOR_RESERVED",
                 received_at=t(2),first_event_sha256=L.native(row), event=row,identity=dict(row),
                 source_ref={"sha256":"7"*64}),successor_followups=dict(**row,status="SUCCESSOR_RESERVED",
                 result="SUCCESSOR_RESERVED",parent=dict(row,result_key=key),consumed_at=t(3),
                 successor_candidates=["c"],successor_batches=["b"]))
        filename="key-"+O.digest(key.encode())+".json"
        def replay():
            return L.outcome(rec,filename,O.stamp(t(1)),O.stamp(t(6)))
        self.assertEqual(replay(), ("finished_SUCCESSOR_RESERVED",86400))
        rec["successor_followups"]["run_id"]="other"
        with self.assertRaisesRegex(ValueError,"reservation_event_identity"):
            replay()
        rec["successor_followups"]=None
        rec["receptions"]["status"]="DISPOSED_NO_ACTION"
        with self.assertRaisesRegex(ValueError,"prior_or_missing_disposition"):
            replay()
        rec["receptions"]["origin"]="SIGNED_CURSOR_TRANSPORT_V1"
        self.assertEqual(replay(), ("outside_current_get",None))
        del rec["receptions"]["origin"]
        with self.assertRaisesRegex(ValueError,"reception_origin_unproven"):
            replay()
    def test_compact_summary_no_scientific_ids(self):
        s=dict(coverage="COMPLETE",by_family={"momentum":{"INCOMPLETE":2,"COMPLETE":1}},
               unscored_by_family={"momentum":2},scored_negative_by_family={"momentum":1},
               redundant_by_family={"momentum":1})
        scope,raw=F.terminal_summary(s,False)
        self.assertEqual((scope,raw["momentum"]["coordinate_occurrences"]),("COMPLETE",3))
        s["scored_negative_by_family"]={"momentum":2}
        with self.assertRaisesRegex(ValueError,"summary_consistency"):
            F.terminal_summary(s,False)


if __name__ == "__main__":
    unittest.main()
