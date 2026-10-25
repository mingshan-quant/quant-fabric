"""File/intent recovery fixtures, not D inputs or native research acceptance."""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
import json
import ntpath
from pathlib import Path
from types import SimpleNamespace
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from producer import l0_vectorized_v1 as L
from producer import l0_refinement_v1 as R
from producer import l0_run_files_v1 as F
from test_r41_l0_vectorized import prices
from test_r41_l0_refinement import Native


class LocalSupply(Native):
    locks = 0
    @staticmethod
    def load(path, default=None):
        path = Path(path)
        if not path.exists(): return default
        if path.stat().st_size > R.MAX_STATE: raise ValueError("control_file_boundary")
        return json.loads(path.read_bytes())
    @classmethod
    @contextmanager
    def lock(cls, path, wait=True):
        cls.locks += 1
        yield
    @staticmethod
    def exclusive(path, raw):
        path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != raw: raise ValueError("exclusive_output_conflict")
        else: path.write_bytes(raw)
    @staticmethod
    def save_state(root, state):
        R.check_state_bound(state)
        path = Path(root)/"state/continuation.json"; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(L._raw(state)+b"\n")
    @staticmethod
    def control(root):
        return LocalSupply.load(Path(root)/"state/research_control.json", {"pause_new": False})
    @staticmethod
    def process_alive(pid, born): return True


class Files(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); LocalSupply.locks = 0
        self.plan = L.freeze_plan(limit=99, mode="REAL_HISTORY_FIXTURE",
            start_at="2026-09-05T00:00:00Z", end_at="2026-09-10T00:00:00Z")
        self.policy = R.freeze_selector("1"*64)
        start = L._ms("2026-09-01T00:00:00Z")
        raw = L._raw(prices(start, 216))
        self.inputs = {"schema_version": 1, "plan_sha256": self.plan["plan_sha256"],
            "source_kind": "REAL_HISTORY_FIXTURE", "as_of_ms": start+216*L.HOUR_MS, "data": {}}
        for pair in L.PAIRS:
            relative = "futures/"+pair.split("/")[0]+"_USDT_USDT-1h-futures.json"
            path = self.root/"data"/relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
            self.inputs["data"][pair] = {"storage": "QF_THIN_DATA", "path": relative,
                "format": "JSON", "bytes": len(raw), "sha256": L._hash(raw)}
        self.old = {"unknown_account": {"unchanged": True}, "supply": {"jobs": [
            {"status": "FAILED", "history_stage_charges": {"old": {"cpu_seconds": 7200}}},
            {"status": "RESERVED", "candidate_hash": "2"*64}]}}
        LocalSupply.save_state(self.root, self.old)
    def state(self): return LocalSupply.load(self.root/"state/continuation.json")
    def run_file(self, **changes):
        args = dict(supply=LocalSupply, history=Native, admit=lambda: True)
        return F.run_files(self.root, self.plan, self.inputs, self.policy, **{**args, **changes})
    def directory(self): return self.root/"items/l0"/F.experiment(self.plan,self.inputs,self.policy)["run_id"]

    def parent_fixture(self,wrapper=False):
        run_id=F.experiment(self.plan,self.inputs,self.policy)["run_id"]
        pid=234 if wrapper else 321
        paths={"owner_executable":r"C:\uv\loop-python.exe","launcher_executable":F.FT_LAUNCHER,
            "base_executable":r"C:\uv\ft-python.exe"}
        receipt={"status":"RUNNING","binding":"b"*64,"pid":pid,"born":101.0,
            "started_at":"1970-01-01T00:01:40.500000+00:00"}
        relative="items/l0/"+run_id+"/l0.execution.json"
        LocalSupply.exclusive(self.root/relative,L._raw(receipt)+b"\n")
        state=self.state();state["l0_refinement"]={"run_id":run_id,"parent_pid":123,
            "parent_born":100.0,"state":"CHILD_STARTING","runtime_identity":paths,
            "execution_receipt":{"relative":relative,"binding":"b"*64,
                "sha256":L._hash((self.root/relative).read_bytes())}}
        LocalSupply.save_state(self.root,state)
        records={123:{"pid":123,"ppid":1,"born":100.0,"exe":paths["owner_executable"]},
            pid:{"pid":pid,"ppid":123,"born":101.0,"exe":paths["launcher_executable"]}}
        if wrapper:records[321]={"pid":321,"ppid":234,"born":101.1,"exe":paths["base_executable"]}
        return state,records

    @contextmanager
    def parent_context(self,records):
        same=lambda a,b:ntpath.normcase(ntpath.normpath(a))==ntpath.normcase(ntpath.normpath(b))
        with ExitStack() as stack:
            stack.enter_context(patch.object(F.os,"getpid",return_value=321))
            stack.enter_context(patch.object(F.sys,"executable",F.FT_LAUNCHER))
            stack.enter_context(patch.object(F,"_same_executable",side_effect=same))
            stack.enter_context(patch.object(F,"_process_snapshot",side_effect=lambda pid:deepcopy(records[pid])))
            yield

    def test_bounded_blocks_native_identity_and_only_small_pointer(self):
        result = self.run_file(); rows = list(F.result_rows(self.root, result["run_id"]))
        self.assertEqual((result["candidate_count"],result["block_count"],len(rows)), (99,6,99))
        self.assertEqual(result["native_research_runs"], 0)
        for row in rows:
            expected = R.native_identity(row, supply=LocalSupply, history=Native)
            self.assertEqual({key:row[key] for key in expected}, expected)
        state = self.state()
        self.assertEqual(state["supply"], self.old["supply"])
        self.assertEqual(state["unknown_account"], self.old["unknown_account"])
        self.assertLess(len(L._raw(state["l0_refinement"])), 2048)
        self.assertFalse("results" in state["l0_refinement"])
        self.assertTrue(all(p.stat().st_size <= 50000 for p in self.directory().glob("*.json")))

    def test_completed_replay_never_recalculates(self):
        result = self.run_file()
        with patch.object(L, "_features", side_effect=AssertionError("recalculated")), \
                patch.object(L, "_block", side_effect=AssertionError("recalculated")):
            self.assertEqual(self.run_file(), result)

    def test_intent_without_result_is_unknown_and_never_recomputed(self):
        original = LocalSupply.exclusive
        def crash(path, raw):
            if str(path).endswith("result.json"): raise RuntimeError("injected_unknown_exit")
            return original(path, raw)
        with patch.object(LocalSupply, "exclusive", side_effect=crash):
            with self.assertRaisesRegex(RuntimeError,"injected_unknown_exit"): self.run_file()
        with patch.object(L, "_block", side_effect=AssertionError("recomputed")):
            with self.assertRaisesRegex(ValueError,"unknown_block_exit_no_recompute"): self.run_file()
        self.assertEqual(self.state()["l0_refinement"]["state"], "RECONCILE_REQUIRED")
        self.assertEqual(self.state()["supply"], self.old["supply"])

    def test_crash_after_result_recovers_committed_block(self):
        original = LocalSupply.save_state
        def crash(root, value):
            if value.get("l0_refinement",{}).get("state") == "BLOCK_COMMITTED":
                raise RuntimeError("injected_after_result")
            original(root,value)
        with patch.object(LocalSupply,"save_state",side_effect=crash):
            with self.assertRaisesRegex(RuntimeError,"injected_after_result"): self.run_file()
        self.assertTrue((self.directory()/"block-00000.result.json").exists())
        original_block = L._block
        indices = []
        def trace(*args,**kwargs):
            indices.append(args[7]); return original_block(*args,**kwargs)
        with patch.object(L,"_block",side_effect=trace): result = self.run_file()
        self.assertNotIn(0, indices)
        self.assertEqual(result["candidate_count"],99)

    def test_parent_owner_takes_no_core_write_lock_or_state_write(self):
        state,records=self.parent_fixture()
        before = (self.root/"state/continuation.json").read_bytes()
        with self.parent_context(records), \
                patch.object(LocalSupply,"lock",side_effect=AssertionError("child_reentered_lock")), \
                patch.object(LocalSupply,"save_state",side_effect=AssertionError("child_wrote_state")):
            result = self.run_file(state_owner="PARENT")
        self.assertEqual(result["candidate_count"],99)
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)

    def test_wrong_parent_or_dead_parent_refuses_before_output(self):
        with self.assertRaisesRegex(ValueError,"parent_delegation_unknown"):
            self.run_file(state_owner="PARENT")
        self.assertFalse((self.root/"items").exists())

    def test_guard_wait_before_block_does_not_create_intent(self):
        checks = iter((True,True,True,False))
        result = self.run_file(admit=lambda: next(checks))
        self.assertEqual(result["state"],"WAIT_RESOURCE")
        self.assertFalse(list(self.directory().glob("block-*")))

    def test_guard_wait_before_input_is_safe_typed_wait_without_intent(self):
        result = self.run_file(admit=lambda:False)
        self.assertEqual((result["state"],result["phase"],result["processed"]),("WAIT_RESOURCE","INPUT",0))
        self.assertFalse(list(self.directory().glob("block-*")))

    def test_summary_cannot_claim_fewer_rows_or_unbounded_blocks(self):
        result=self.run_file(); path=self.directory()/"SUMMARY.json"; original=path.read_bytes()
        for key,value in (("candidate_count",1),("block_count",10**12),("source_kind","PRODUCTION_HISTORY")):
            body=json.loads(original); body[key]=value; path.write_bytes(L._raw(body))
            with self.assertRaisesRegex(ValueError,"summary_identity"):
                list(F.result_rows(self.root,result["run_id"]))
        path.write_bytes(original)

    def test_parent_birth_proof_not_just_pid_is_required(self):
        state,records=self.parent_fixture();run_id=state["l0_refinement"]["run_id"]
        for live in (False,None):
            with self.parent_context(records),patch.object(LocalSupply,"process_alive",return_value=live):
                with self.assertRaisesRegex(ValueError,"birth_unconfirmed"):
                    self.run_file(state_owner="PARENT")
        self.assertFalse((self.directory()/"RUN.json").exists())

    def test_existing_unknown_active_or_input_pending_refuses_without_clearing(self):
        for status in ("STARTING","RESEARCHING","RECONCILE_REQUIRED","UNKNOWN"):
            state=deepcopy(self.old); state["supply"]["jobs"][0]["status"]=status
            LocalSupply.save_state(self.root,state)
            with self.assertRaisesRegex(BlockingIOError,"work_unresolved"): self.run_file()
            self.assertEqual(self.state(),state)
        for status in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
            state=deepcopy(self.old); state["input_update"]={"state":status}
            LocalSupply.save_state(self.root,state)
            with self.assertRaisesRegex(BlockingIOError,"input_unresolved"): self.run_file()
            self.assertEqual(self.state(),state)

    def test_pause_and_history_reservation_refuse(self):
        LocalSupply.exclusive(self.root/"state/research_control.json",b'{"pause_new":true}')
        with self.assertRaisesRegex(BlockingIOError,"pause_new"): self.run_file()
        (self.root/"state/research_control.json").unlink()
        state=self.state(); state["supply"]["jobs"][0]["history_stage_reservation"]={"unknown":True}
        LocalSupply.save_state(self.root,state)
        with self.assertRaisesRegex(BlockingIOError,"work_unresolved"): self.run_file()

    def test_actual_state_bound_blocks_pointer_before_output_preserves_original(self):
        state=deepcopy(self.old); state["large_old_account"]="x"*(524288-len(L._raw(state))-40)
        LocalSupply.save_state(self.root,state); before=(self.root/"state/continuation.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"COMPATIBLE_CLOSED_RECORD_READER"): self.run_file()
        self.assertEqual((self.root/"state/continuation.json").read_bytes(),before)
        self.assertFalse((self.root/"items").exists())

    def test_full_file_hash_separate_from_frozen_selection_and_old_oos_not_used(self):
        plan=L.freeze_plan(limit=3,mode="PRODUCTION_HISTORY"); data=deepcopy(self.inputs)
        start=L.IS_START-240*L.HOUR_MS; count=(L.IS_END-start)//L.HOUR_MS
        raw=L._raw(prices(start,count)+prices(L.OLD_OOS_START,3))
        data.update(plan_sha256=plan["plan_sha256"],source_kind="PRODUCTION_HISTORY",as_of_ms=L.OLD_OOS_END)
        for entry in data["data"].values():
            (self.root/"data"/entry["path"]).write_bytes(raw)
            entry.update(bytes=len(raw),sha256=L._hash(raw))
        sources,receipts=F.read_inputs(self.root,plan,data,admit=lambda:True)
        for pair in L.PAIRS:
            self.assertEqual(len(sources[pair].timestamps),6768)
            self.assertEqual(sources[pair].timestamps[-1]+L.HOUR_MS,L.IS_END)
            self.assertEqual(receipts[pair]["original_file_sha256"],L._hash(raw))
            self.assertNotEqual(receipts[pair]["original_file_sha256"],receipts[pair]["selected_json_sha256"])

    def test_wrong_full_hash_invalid_path_symlink_and_duplicate_json(self):
        bad=deepcopy(self.inputs); bad["data"][L.PAIRS[0]]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"original_data_pin"):
            F.read_inputs(self.root,self.plan,bad,admit=lambda:True)
        for path in ("../x","/x","","a//b","a/./b","C:/x","a\\b"):
            with self.assertRaises(ValueError): F._path(self.root,path)
        target=self.root/"target"; target.write_bytes(b"x"); (self.root/"alias").symlink_to(target)
        with self.assertRaisesRegex(ValueError,"symlink"):F._path(self.root,"alias")
        target.write_bytes(b'{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError,"duplicate_json_key"): F._json(target)

    def test_modified_result_chain_refuses(self):
        result=self.run_file(); path=self.directory()/"block-00000.result.json"
        body=json.loads(path.read_bytes()); body["result"]["results"][0]["entry_signal_bars"]+=1
        path.write_bytes(L._raw(body))
        with self.assertRaisesRegex(ValueError,"chain_identity"): list(F.result_rows(self.root,result["run_id"]))
        with self.assertRaisesRegex(ValueError,"committed_block_binding"): self.run_file()

    def test_missing_feather_dependency_refuses_without_install(self):
        bad=deepcopy(self.inputs); entry=bad["data"][L.PAIRS[0]]
        old=self.root/"data"/entry["path"]; entry["path"]=entry["path"].replace(".json",".feather")
        old.rename(self.root/"data"/entry["path"]); entry["format"]="FEATHER"
        import builtins
        original=builtins.__import__
        def missing(name,*args,**kwargs):
            if name=="pandas": raise ImportError("fixture_missing")
            return original(name,*args,**kwargs)
        with patch("builtins.__import__",side_effect=missing):
            with self.assertRaisesRegex(RuntimeError,"dependency_missing_no_install"):
                F.read_inputs(self.root,self.plan,bad,admit=lambda:True)

    def test_unknown_native_source_refuses_before_import(self):
        directory=self.root/"producer"; directory.mkdir()
        for name in F.PINS: (directory/name).write_bytes(b"untrusted")
        with self.assertRaisesRegex(ValueError,"runtime_source_pin"): F.load_native(self.root)

    def test_actual_cli_and_parent_import_have_identical_run_identity(self):
        for name,value in (("plan.json",self.plan),("inputs.json",self.inputs),("selector.json",self.policy)):
            (self.root/name).write_bytes(L._raw(value))
        child=subprocess.run([sys.executable,"-I","-B",str(Path(F.__file__).resolve()),
            "--root",str(self.root),"--plan","plan.json","--inputs","inputs.json",
            "--selector","selector.json","--identity-only"],capture_output=True,check=True,text=True)
        receipt=json.loads(child.stdout)
        self.assertEqual(receipt,{"state":"L0_IDENTITY_ONLY_NOT_RUN",
            "run_id":F.experiment(self.plan,self.inputs,self.policy)["run_id"]})
        self.assertFalse((self.root/"items").exists())

    def test_fresh_venv_wrapper_two_hops_is_accepted_without_ancestor_search(self):
        state,records=self.parent_fixture(wrapper=True)
        with self.parent_context(records),patch.object(LocalSupply,"lock",side_effect=AssertionError("child_lock")):
            result=self.run_file(state_owner="PARENT")
        self.assertEqual(result["candidate_count"],99)
        self.assertEqual(self.state(),state)

    def test_wrapper_chain_does_not_allow_extra_hop_wrong_path_or_reused_pid(self):
        state,records=self.parent_fixture(wrapper=True)
        changes=((321,"ppid",999),(234,"ppid",999),(321,"exe",r"C:\other\python.exe"),
            (234,"exe",r"C:\other\python.exe"),(123,"exe",r"C:\other\owner.exe"),
            (234,"born",101.5),(123,"born",100.5))
        for pid,key,value in changes:
            altered=deepcopy(records);altered[pid][key]=value
            with self.subTest(pid=pid,key=key),self.parent_context(altered):
                with self.assertRaises(ValueError):self.run_file(state_owner="PARENT")
        self.assertFalse((self.directory()/"RUN.json").exists())

    def test_wrong_receipt_hash_binding_status_and_birth_order_are_rejected(self):
        state,records=self.parent_fixture(wrapper=True);pointer=state["l0_refinement"]
        path=self.root/pointer["execution_receipt"]["relative"];receipt=json.loads(path.read_bytes())
        for key,value in (("binding","f"*64),("status","EXITED"),("born",99.0),
            ("started_at","UNKNOWN")):
            changed=deepcopy(receipt);changed[key]=value;path.write_bytes(L._raw(changed)+b"\n")
            current=deepcopy(state);current["l0_refinement"]["execution_receipt"]["sha256"]=L._hash(path.read_bytes())
            LocalSupply.save_state(self.root,current)
            with self.subTest(key=key),self.parent_context(records):
                with self.assertRaises(ValueError):self.run_file(state_owner="PARENT")
        path.write_bytes(L._raw(receipt)+b"\n");LocalSupply.save_state(self.root,state)
        changed=deepcopy(state);changed["l0_refinement"]["execution_receipt"]["sha256"]="e"*64
        LocalSupply.save_state(self.root,changed)
        with self.parent_context(records):
            with self.assertRaisesRegex(ValueError,"receipt_hash"):self.run_file(state_owner="PARENT")

    def test_spawn_receipt_race_waits_finitely_for_parent_hash_then_passes(self):
        state,records=self.parent_fixture(wrapper=True);waiting=deepcopy(state)
        waiting["l0_refinement"]["execution_receipt"]["sha256"]=None
        LocalSupply.save_state(self.root,waiting);sleeps=[]
        def publish(_):sleeps.append(1);LocalSupply.save_state(self.root,state)
        with self.parent_context(records),patch.object(F.time,"sleep",side_effect=publish):
            self.assertTrue(F.verify_parent(self.root,LocalSupply,state["l0_refinement"]["run_id"]))
        self.assertEqual(len(sleeps),1)

    def test_missing_spawn_receipt_has_bounded_wait_and_no_compute(self):
        state,records=self.parent_fixture(wrapper=True);state["l0_refinement"]["execution_receipt"]["sha256"]=None
        LocalSupply.save_state(self.root,state);sleeps=[]
        with self.parent_context(records),patch.object(F.time,"monotonic",return_value=0), \
                patch.object(F.time,"sleep",side_effect=lambda _:sleeps.append(1)):
            with self.assertRaisesRegex(ValueError,"spawn_receipt_not_ready"):
                self.run_file(state_owner="PARENT")
        self.assertEqual(len(sleeps),41)
        self.assertFalse((self.directory()/"RUN.json").exists())

    def test_changed_chain_or_parent_permit_during_verification_is_rejected(self):
        state,records=self.parent_fixture(wrapper=True);calls={}
        def changed(pid):
            calls[pid]=calls.get(pid,0)+1;record=deepcopy(records[pid])
            if pid==234 and calls[pid]>1:record["ppid"]=999
            return record
        with self.parent_context(records),patch.object(F,"_process_snapshot",side_effect=changed):
            with self.assertRaisesRegex(ValueError,"chain_changed"):self.run_file(state_owner="PARENT")
        def permit_changed(pid):
            altered=deepcopy(state);altered["l0_refinement"]["parent_born"]=90.0
            LocalSupply.save_state(self.root,altered);return deepcopy(records[pid])
        with self.parent_context(records),patch.object(F,"_process_snapshot",side_effect=permit_changed):
            with self.assertRaisesRegex(ValueError,"permit_changed"):self.run_file(state_owner="PARENT")

    def test_receipt_path_is_fixed_under_actual_run(self):
        state,records=self.parent_fixture();state["l0_refinement"]["execution_receipt"]["relative"]="items/other.execution.json"
        LocalSupply.save_state(self.root,state)
        with self.parent_context(records):
            with self.assertRaisesRegex(ValueError,"receipt_binding"):self.run_file(state_owner="PARENT")

    def test_feather_decodes_exact_hashed_bytes_even_if_path_has_aba_change(self):
        data=deepcopy(self.inputs);entry=data["data"][L.PAIRS[0]]
        source=self.root/"data"/entry["path"];raw=source.read_bytes()
        entry["path"]=entry["path"].replace(".json",".feather");path=self.root/"data"/entry["path"]
        source.rename(path);entry["format"]="FEATHER";rows=json.loads(raw)
        class Frame:
            iloc=None
            def __init__(self):self.iloc=self
            def __getitem__(self,key):
                if key=="date":return [SimpleNamespace(value=row[0]*1_000_000) for row in rows]
                return dict(zip(("open","high","low","close","volume"),rows[key][1:]))
        def read(value,columns):
            self.assertIsInstance(value,F.io.BytesIO);self.assertEqual(value.getvalue(),raw)
            path.write_bytes(b"different file B");path.write_bytes(raw)
            return Frame()
        pandas=SimpleNamespace(read_feather=read,to_datetime=lambda value,**kw:value)
        with patch.dict(sys.modules,{"pandas":pandas}):
            sources,receipts=F.read_inputs(self.root,self.plan,data,admit=lambda:True)
        self.assertEqual(sources[L.PAIRS[0]].values[0],tuple(rows[0][1:]))
        self.assertEqual(receipts[L.PAIRS[0]]["original_file_sha256"],L._hash(raw))


class Guard(unittest.TestCase):
    def test_full_guard_cache_bounded_and_pressure_immediately_blocks(self):
        calls=[]; now=[0.0]; available=[.5]
        sample={"ok":True,"requested_level":"中","memory_available_fraction":.5,
            "cpu_pct":10,"disk_free_bytes":30*1024**3,"disk_total_bytes":100*1024**3}
        throughput=SimpleNamespace(guard=lambda root:(calls.append(1) or sample),
            decide=lambda s,p,l:{"ok":s["memory_available_fraction"]>=.25})
        fake=SimpleNamespace(virtual_memory=lambda:SimpleNamespace(available=available[0]*100,total=100),
            disk_usage=lambda root:SimpleNamespace(free=30*1024**3,total=100*1024**3),
            cpu_freq=lambda:None,cpu_percent=lambda interval:10)
        guard=F.ResourceGuard("TEMP_FIXTURE",throughput,clock=lambda:now[0])
        with patch.dict(sys.modules,{"psutil":fake}):
            self.assertTrue(guard()); now[0]=4.9; self.assertTrue(guard()); self.assertEqual(len(calls),1)
            available[0]=.2; self.assertFalse(guard()); self.assertEqual(len(calls),1)
            now[0]=5; self.assertFalse(guard()); self.assertEqual(len(calls),2)


if __name__ == "__main__": unittest.main()
