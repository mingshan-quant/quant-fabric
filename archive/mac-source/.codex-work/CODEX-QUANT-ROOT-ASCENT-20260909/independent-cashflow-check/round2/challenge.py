"""Bounded synthetic round2 probes, never read or execute a real economic result."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import logging
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SNAP = HERE / "snapshot"
sys.dont_write_bytecode = True
os.environ["QF_ROOT"] = str(HERE / "sandbox/hub")
sys.path[:0] = [str(SNAP / "worker-v105"), str(SNAP / "candidate"), str(HERE.parent / "snapshot/source")]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod
cash = load("qf_research_cashflow", SNAP / "worker-v105/qf_research_cashflow.py")
rec = load("qf_original_export_recovery", SNAP / "worker-v105/qf_original_export_recovery.py")
audit = load("qf_original_export_audit", SNAP / "worker-v105/qf_original_export_audit.py")
worker = load("r2_worker", SNAP / "worker-v105/local_worker_client.py")
consumer = load("development_economic_interpretation", SNAP / "candidate/development_economic_interpretation.py")
absorber = load("r2_absorber", SNAP / "candidate/evidence_index_bnb_min_backtest_absorber.py")
old_worker = load("original_v104_worker", HERE.parent / "snapshot/worker-transport/local_worker_client.py")
baseline = json.loads((HERE.parent / "synthetic_inputs.json").read_text())
PARAMS = baseline["params"]
RESULTS = []
def sha(raw):
    return hashlib.sha256(raw).hexdigest()
def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path
def probe(name, fn):
    try:
        result = fn()
        RESULTS.append({"name": name, "result": result})
    except Exception as exc:
        RESULTS.append({"name": name, "exception": type(exc).__name__, "message": str(exc)})

def serialization(which):
    w = worker.LocalWorker.__new__(worker.LocalWorker)
    path = write(HERE / "sandbox" / (which + ".json"), encoded(baseline[which]))
    value = w._load_backtest_export_json(path, require_trade_cashflows=True)
    out = w._extract_backtest_metrics(value, "SyntheticAccounting", "BNB/USDT:USDT", "5m", "synthetic", path, {}, PARAMS)
    target = HERE / "sandbox" / (which + "-serialized.json")
    w._safe_write_json(target, out)
    restored = json.loads(target.read_text())
    assert restored["trade_cashflow_evidence"]["status"] == "VALID"
    for k, v in value["strategy"]["SyntheticAccounting"].items():
        if k in out["native_profit_fields"]:
            assert D(str(restored["native_profit_fields"][k])) == D(str(v))
    return {"serialization": "OK", "status": restored["trade_cashflow_evidence"]["status"], "native_fields": restored["native_profit_fields"]}
for kind in ("long", "short", "zero"):
    probe("F1_json_roundtrip_" + kind, lambda kind=kind: serialization(kind))

def stake_case(leverage, shift="0", pnl_shift="0"):
    data = copy.deepcopy(baseline["long"])
    t = data["strategy"]["SyntheticAccounting"]["trades"][0]
    amount, opening, closing = D(".123"), D("67890.1"), D("67891")
    pnl = (amount * (closing-opening) - amount * (opening+closing)*D(".001")).quantize(D(".00000001"))
    t.update(amount=str(amount), open_rate=str(opening), close_rate=str(closing), leverage=leverage,
             stake_amount=str((amount*opening/D(leverage)).quantize(D(".00000001"))+D(shift)), funding_fees=0, profit_abs=str(pnl+D(pnl_shift)))
    for o, p in zip(t["orders"], (opening, closing)):
        o.update(amount=str(amount), safe_price=str(p))
    data["strategy"]["SyntheticAccounting"]["profit_total_abs"] = t["profit_abs"]
    report = cash.build_cashflow_evidence(data, "SyntheticAccounting", PARAMS)
    return {"status": report["status"], "errors": report["errors"], "tolerance": report["trades"][0].get("stake_notional_tolerance") if report["trades"] else None}
for lev in (3,7,31,97,1000):
    probe("F4_native_rounding_"+str(lev), lambda lev=lev: stake_case(lev))
probe("F4_one_quantum_corruption_rejected", lambda: stake_case(31,".00000001"))
probe("F4_profit_tolerance_not_widened", lambda: stake_case(31,"0",".000001"))

class Fixture:
    def __init__(self, name):
        self.base = HERE / "sandbox" / name
        if self.base.exists():
            assert self.base.is_relative_to(HERE / "sandbox")
            shutil.rmtree(self.base)
        self.results = self.base / "results"
        self.work = self.base / "work"
        self.task_dir = self.results / "quant_fabric_structured" / rec.ORIGINAL_TASK
        self.task_dir.mkdir(parents=True, exist_ok=True)
        self.export_path = self.task_dir / "backtest-result-2026-09-09_08-15-30.zip"
        self.strategy = "SyntheticAccounting"
        self.params = copy.deepcopy(PARAMS)
        self.params.update(pair="BNB/USDT:USDT", pairs=["BNB/USDT:USDT"], timeframe="5m", timerange="synthetic", market_type="futures",
                           strategy_artifact_sha256=sha(b"# SYNTHETIC INERT SOURCE; NEVER EXECUTE\n"), strategy_contract_sha256="1"*64)
        body = b"SYNTHETIC COMPONENT; NO MARKET DATA"
        transport = b"SYNTHETIC TRANSPORT BYTES; NOT AN ENGINE INPUT"
        manifest = {"artifact_id":"synthetic", "artifact_version":"v1", "research_identity":{"pair":self.params["pair"]},
                    "components":[{"artifact_path":"data/synthetic.bin", "sha256":sha(body)}]}
        artifact = {"artifact_id":"synthetic", "artifact_version":"v1", "source_mode":"hub_prepared_offline", "research_identity":manifest["research_identity"],
                    "bundle_sha256":sha(transport), "manifest_sha256":sha(encoded(manifest))}
        self.params["research_input_artifact"] = artifact
        self.artifact_root = self.work / "research_input_artifacts" / rec.ORIGINAL_TASK / "synthetic-v1"
        write(self.artifact_root / "manifest.json", encoded(manifest))
        write(self.artifact_root / ".materialization.json", encoded(dict(artifact, task_id=rec.ORIGINAL_TASK, consumer_node="local-01")))
        write(self.artifact_root / "transport.zip", transport)
        write(self.artifact_root / "data/synthetic.bin", body)
        bundle = {"exchange":{"freqtrade_version_expected":"2026.8"}}
        contract = {"bundle_sha256":sha(encoded(bundle)), "freqtrade_version_expected":"2026.8"}
        contract["execution_contract_sha256"] = rec.fingerprint(contract)
        self.params["deterministic_validator_metadata"] = contract
        self.params["execution_contract_sha256"] = contract["execution_contract_sha256"]
        # Use the original v104 function as the path oracle, not the v105 helper.
        self.compact, bp, ap = old_worker.LocalWorker._metadata_compact_workspace({"backtest_results_path":self.results}, self.task_dir, contract["bundle_sha256"], contract["execution_contract_sha256"])
        write(bp, encoded(bundle))
        self.audit_path = ap
        write(ap, encoded({"schema_version":"freqtrade_offline_metadata_runtime_audit_v1", "status":"installed", "installed_at":"2026-09-09T08:15:24Z",
                          "bundle_sha256":contract["bundle_sha256"], "contract_sha256":contract["execution_contract_sha256"],
                          "network_block":"ccxt_sync_and_async_fetch_for_binanceusdm", "freqtrade_version":"2026.8"}))
        self.error_path = self.work / "error_archive" / ("error_2026-09-09T08-15-43_" + rec.ORIGINAL_TASK + ".json")
        write(self.error_path, encoded({"task_id":rec.ORIGINAL_TASK,"timestamp":"2026-09-09T08:15:43Z","error":"Object of type Decimal is not JSON serializable",
                                      "traceback":"_execute_freqtrade_min_backtest _finalize_light_evidence _safe_write_json"}))
        self.native = copy.deepcopy(baseline["short"])
        self.native["strategy"][self.strategy].update(strategy_name=self.strategy,timeframe="5m",timerange="synthetic",backtest_run_start_ts=rec.START+2,backtest_run_end_ts=rec.START+8)
        self.config = {"trading_mode":"futures", "stake_currency":"USDT", "stake_amount":50,"exchange":{"pair_whitelist":["BNB/USDT:USDT"]}}
        self.make_zip()
        write(self.export_path.with_suffix(".meta.json"), encoded({self.strategy:{"run_id":"a"*40,"backtest_start_time":rec.START+2,"timeframe":"5m"}}))
        self.request = {"schema_version":rec.SCHEMA, "operation":"inventory", "original_custody":dict(rec.ORIGINAL,runtime_instance_id="synthetic-original104-runtime"),
                        "original_params":self.params,"original_params_sha256":rec.fingerprint(self.params),"strategy":self.strategy,
                        "original_identity":{k:self.params[k] for k in ("strategy_artifact_sha256","strategy_contract_sha256","execution_contract_sha256")}}
        self.request["original_identity"].update(input_bundle_sha256=artifact["bundle_sha256"], input_manifest_sha256=artifact["manifest_sha256"])
    def make_zip(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream,"w") as z:
            z.writestr(self.export_path.stem+".json",encoded(self.native))
            z.writestr(self.export_path.stem+"_config.json",encoded(self.config))
            z.writestr(self.export_path.stem+"_"+self.strategy+".py",b"# SYNTHETIC INERT SOURCE; NEVER EXECUTE\n")
        write(self.export_path,stream.getvalue())
        os.utime(self.export_path,(rec.START+8,rec.START+8))
    def inventory(self):
        return rec.recover_original_export(self.request,self.results,"local-01",self.work)
    def recover_request(self):
        item = self.inventory()["original_exports"][0]
        return dict(self.request,operation="recover",export_basename=item["basename"],export_sha256=item["sha256"],local_audit_pins=item["local_audit_pins"])

# The production implementation enforces a 200-character Windows path budget.
# For synthetic paths under this long audit directory, substitute only the
# ORIGINAL method's length check; the seed and return values remain unchanged.
old_method = old_worker.LocalWorker._metadata_compact_workspace
tree = ast.parse((HERE.parent / "snapshot/worker-transport/local_worker_client.py").read_text())
cls = next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="LocalWorker")
method = copy.deepcopy(next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="_metadata_compact_workspace"))
method.body = [n for n in method.body if not isinstance(n,ast.If)]
method.decorator_list=[]
ns={"Path":Path,"hashlib":hashlib}
exec(compile(ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[])),"v104-path-oracle-budget-only-isolated","exec"),ns)
old_worker.LocalWorker._metadata_compact_workspace=staticmethod(ns["_metadata_compact_workspace"])

def inventory_positive():
    f=Fixture("inventory")
    before={str(p.relative_to(f.base)):sha(p.read_bytes()) for p in f.base.rglob("*") if p.is_file()}
    out=f.inventory()
    after={str(p.relative_to(f.base)):sha(p.read_bytes()) for p in f.base.rglob("*") if p.is_file()}
    assert before==after
    assert out["structured_backtest_result"]=={} and "export_data" not in out
    item=out["original_exports"][0]
    assert "source_bodies_base64" not in item["original_execution_audit"]
    return {"files_unchanged":True,"inventory_count":len(out["original_exports"]),"custody_status":out["custody_status"],"audit_version":item["original_execution_audit"]["freqtrade_version"]}
probe("recovery_inventory_no_metrics_read_only",inventory_positive)

def recovery_negative(name, mutate, request_only=False):
    f=Fixture(name)
    req=f.recover_request()
    mutate(f,req)
    if request_only:
        rec.validate_request(req,"local-01")
        return "ACCEPTED_REQUEST_ONLY"
    out=rec.recover_original_export(req,f.results,"local-01",f.work)
    return {"returned_export": "export_data" in out,"custody_status":out["custody_status"]}
for name,mutate in [
    ("wrong_original_task",lambda f,r:r["original_custody"].update(task_id="other-task")),
    ("wrong_original_claim",lambda f,r:r["original_custody"].update(claim_id="other-claim")),
    ("current105_as_original_source",lambda f,r:r["original_custody"].update(worker_source_sha256="6695121dbbab8c003b65863cf743468df88bfbf8da758a642f0b731942e8ab61")),
    ("null_original_runtime",lambda f,r:r["original_custody"].update(runtime_instance_id=None)),
    ("export_traversal",lambda f,r:r.update(export_basename="../backtest-result-2026-09-09_08-15-30.zip")),
    ("caller_path_extra",lambda f,r:r.update(path="arbitrary")),
    ("export_hash_changed",lambda f,r:r.update(export_sha256="0"*64)),
    ("audit_pins_changed",lambda f,r:r["local_audit_pins"].update(metadata_runtime_audit="0"*64)),
    ("audit_missing",lambda f,r:f.audit_path.unlink()),
    ("audit_version_current_wrong",lambda f,r:write(f.audit_path,encoded(dict(json.loads(f.audit_path.read_bytes()),freqtrade_version="2099.1")))),
    ("cross_task_error",lambda f,r:write(f.error_path,encoded(dict(json.loads(f.error_path.read_bytes()),task_id="other-task")))),
    ("changed_input_component",lambda f,r:write(f.artifact_root/"data/synthetic.bin",b"changed")),
    ("current_mtime_export",lambda f,r:os.utime(f.export_path,None)),
]:
    probe(name,lambda name=name,mutate=mutate:recovery_negative(name,mutate))

def symlink(f,r):
    target=f.base/"outside.zip"
    f.export_path.rename(target)
    f.export_path.symlink_to(target)
probe("export_symlink_rejected",lambda:recovery_negative("symlink",symlink))
def hardlink(f,r):
    os.link(f.export_path,f.base/"another-link.zip")
probe("export_hardlink_rejected",lambda:recovery_negative("hardlink",hardlink))

def envelope(task_id, duplicate=False):
    f=Fixture("envelope-"+task_id)
    req=f.recover_request()
    params_before=copy.deepcopy(req["original_params"])
    w=worker.LocalWorker.__new__(worker.LocalWorker)
    w.work_dir,w.node_id,w.evidence_dir=f.work,"local-01",f.base/"emitted"
    w.evidence_dir.mkdir()
    w._freqtrade_layout=lambda params:{"backtest_results_path":f.results}
    w._local_package_identity=lambda:{"worker_version":"1.1.23.105","synthetic":True}
    w._runtime_source_hash="6695121dbbab8c003b65863cf743468df88bfbf8da758a642f0b731942e8ab61"
    w._runtime_instance_id="synthetic-new105-runtime"
    uploads=[]
    w.upload_evidence=lambda tid,path,kind:(uploads.append({"task_id":tid,"type":kind,"sha256":sha(Path(path).read_bytes())}) or {"status":"stored","file_id":"synthetic"})
    if duplicate:
        w.logger=logging.getLogger("independent-r2")
        w.immunity=worker.SelfImmunity(w.work_dir,w.logger)
        w.immunity.submitted_evidence_hashes.add(sha(f.export_path.read_bytes()))
        # Execute the real duplicate branch; no client, token or auth exists.
        w.upload_evidence=worker.LocalWorker.upload_evidence.__get__(w)
    w._finalize_light_evidence=lambda tid,typ,ev:dict(ev,task_id=tid,task_type=typ)
    def forbidden(*a,**kw):
        raise AssertionError("engine_or_network_called")
    with patch("subprocess.Popen",forbidden),patch("socket.socket",forbidden):
        out=w._execute_freqtrade_original_export_recovery(task_id,req)
    assert out["engine_started"] is False and out["economic_rerun"] is False
    return {"status":out["result_status"],"task_id":out["task_id"],"archive_uploads":uploads,"old_identity":out.get("original_custody"),
            "archive_receipt":out.get("original_archive_upload"),
            "parser":out.get("accounting_recomputation"),"old_request_params_unchanged":params_before==req["original_params"],
            "returned_params_body_present":"original_params" in out}
probe("new_recovery_envelope_no_engine",lambda:envelope("synthetic-new-maintenance"))
probe("old_task_id_must_not_receive_v105_upload",lambda:envelope(rec.ORIGINAL_TASK))
probe("cross_task_duplicate_archive_false_success",lambda:envelope("synthetic-new-maintenance-after-previous-upload",True))

def recovery_scope_boundary():
    f=Fixture("scope-request")
    req=f.recover_request()
    req["original_params"].update(research_only=False,candidate_stage="oos",oos_timerange="SYNTHETIC-NOT-A-REAL-WINDOW")
    req["original_params_sha256"]=rec.fingerprint(req["original_params"])
    rec.validate_request(req,"local-01")
    return "REQUEST_ACCEPTED_WORKER_RELIES_ON_HUB_CANONICAL_SCOPE"
probe("worker_scope_reliance_boundary",recovery_scope_boundary)

def f3(threshold):
    report=cash.build_cashflow_evidence(baseline["short"],"SyntheticAccounting",PARAMS)
    structured={"trade_cashflow_evidence":report,"total_trades":1,"profit_total_abs":"19.82"}
    gate={"checks":{"slippage_stress_net":True,"sample_thickness":True},"gates":{"minimum_slippage_stress_net":threshold},"passed":True,"failed_checks":[]}
    out=consumer.actual_notional_projection(structured,PARAMS,gate)
    assert out["slippage_stress_net"]=="19.44" and out["preregistered_stress_net"]=="18.85" and out["fees"]=="0.38"
    return {"gate":out["candidate_gate"]["checks"]["slippage_stress_net"],"baseline":out["slippage_stress_net"],"alternative":out["preregistered_stress_net"]}
for threshold in ("19.5","19.0","19.44","19.4399999999999999999999999999"):
    probe("F3_threshold_"+threshold,lambda threshold=threshold:f3(threshold))

def custody(mutate=None):
    body={"task_id":"synthetic-task","node_id":"local-01","structured_backtest_result":{}}
    runtime={"version":"1.1.23.105","source_hash":"a"*64,"package_hash":"b"*64,"manifest_identity_hash":"c"*64}
    task={"task_id":"synthetic-task","target_node":"local-01","claim_id":"synthetic-claim","_v8_commit_seq":10,
          "params":dict(PARAMS,require_cashflow_worker_identity=runtime)}
    row={"task_id":"synthetic-task","node_id":"local-01","evidence_type":"freqtrade_min_backtest","kernel_commit_seq":11,
         "producer_attestation":{"attestation_status":"VERIFIED","runtime_identity_match":True,"authenticated_scope":"node_bound",
         "lineage":{"task_id":"synthetic-task","claim_id":"synthetic-claim"},"runtime_identity":dict(runtime,worker_version=runtime["version"])}}
    if mutate:mutate(body,row,task)
    raw=encoded(body)
    row.setdefault("content_sha256",sha(raw))
    return consumer.received_body_custody(raw,row,task)[1]
probe("F2_positive_custody_control",custody)
probe("F2_wrong_hash",lambda:custody(lambda b,r,t:r.update(content_sha256="0"*64)))
probe("F2_wrong_task",lambda:custody(lambda b,r,t:b.update(task_id="other")))
probe("F2_wrong_node",lambda:custody(lambda b,r,t:b.update(node_id="other")))
probe("F2_wrong_claim",lambda:custody(lambda b,r,t:r["producer_attestation"]["lineage"].update(claim_id="other")))
probe("F2_preclaim_replay",lambda:custody(lambda b,r,t:r.update(kernel_commit_seq=10)))
probe("F2_wrong_worker",lambda:custody(lambda b,r,t:r["producer_attestation"]["runtime_identity"].update(source_hash="0"*64)))
probe("F2_commit_unavailable_honest",lambda:custody(lambda b,r,t:r.pop("kernel_commit_seq")))

def package_identity():
    receipt=json.loads((SNAP/"worker-v105/CAS_RECEIPT.json").read_text())
    names=[]
    with zipfile.ZipFile(SNAP/"worker-v105/local-worker-client_windows_v1_v105.zip") as z:
        assert len(z.namelist())==len(set(z.namelist()))
        for name,expected in receipt["changed_source_sha256"].items():
            matches=[x for x in z.namelist() if x.rsplit("/",1)[-1]==name]
            assert len(matches)==1
            assert sha(z.read(matches[0]))==expected
            names.append(name)
    return {"archived_sources_match_receipt":names,"package":receipt["package_sha256"]}
probe("package_archived_code_identity",package_identity)

def recovery_replay():
    f=Fixture("replay")
    req=f.recover_request()
    before={str(p.relative_to(f.base)):sha(p.read_bytes()) for p in f.base.rglob("*") if p.is_file()}
    one=rec.recover_original_export(req,f.results,"local-01",f.work)
    two=rec.recover_original_export(req,f.results,"local-01",f.work)
    after={str(p.relative_to(f.base)):sha(p.read_bytes()) for p in f.base.rglob("*") if p.is_file()}
    assert one==two and before==after and one["original_export_raw"]==f.export_path.read_bytes()
    assert all(one[k] is False for k in ("original_engine_rerun","independent_acceptance","oos_promotion_eligible"))
    return {"same_replay":True,"original_files_unchanged":True,"archive_bytes_identical":True,"source_body_count":len(one["original_execution_audit"]["source_bodies_base64"])}
probe("original_recovery_exact_replay_and_bytes",recovery_replay)

def f2_loader_bad_path(stored,symlink=False):
    inbox=HERE/"sandbox/f2-inbox"
    inbox.mkdir(parents=True,exist_ok=True)
    absorber.INBOX=inbox
    if symlink:
        target=write(HERE/"sandbox/f2-outside.json",b"{}")
        link=inbox/stored
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    return absorber.load_evidence({"stored_as":stored},{})
probe("F2_loader_traversal_rejected",lambda:f2_loader_bad_path("../outside.json"))
probe("F2_loader_symlink_rejected",lambda:f2_loader_bad_path("link.json",True))

def f3_records():
    w=worker.LocalWorker.__new__(worker.LocalWorker)
    s=w._extract_backtest_metrics(baseline["short"],"SyntheticAccounting","BNB/USDT:USDT","5m","synthetic",None,{},PARAMS)
    params=dict(PARAMS,candidate_id="synthetic",task_family="asset_strategy_family_artifact_v1",success_gates={"minimum_trades":1,"minimum_slippage_stress_net":"19.5"})
    with patch.object(absorber,"data_continuity_evaluation",lambda *a:{"passed":True}),patch.object(absorber,"research_identity",lambda *a:{}):
        a,b=absorber.build_records({"task_id":"synthetic","stored_as":"synthetic.json","content_sha256":"a"*64},{},s,"synthetic",{"params":params})
    assert b["slippage_stress_net"]=="19.44" and b["candidate_gate"]["checks"]["slippage_stress_net"] is False
    assert b["legacy_cost_diagnostics"]["slippage_stress_net"]==19.72
    return {"current_gate":b["candidate_gate"],"current_net":b["slippage_stress_net"],"legacy_net":b["legacy_cost_diagnostics"]["slippage_stress_net"],"verdict":b["verdict"]}
probe("F3_actual_absorber_records",f3_records)

def expected_negative_summary():
    by={r["name"]:r for r in RESULTS}
    negatives=["wrong_original_task","wrong_original_claim","current105_as_original_source","null_original_runtime","export_traversal","caller_path_extra","export_hash_changed","audit_pins_changed","audit_missing","audit_version_current_wrong","cross_task_error","changed_input_component","current_mtime_export","export_symlink_rejected","export_hardlink_rejected","F2_wrong_hash","F2_wrong_task","F2_wrong_node","F2_wrong_claim","F2_preclaim_replay","F2_wrong_worker","F2_loader_traversal_rejected","F2_loader_symlink_rejected"]
    assert all(by[n].get("exception") in ("RecoveryError","ValueError") for n in negatives)
    positives=["F1_json_roundtrip_long","F1_json_roundtrip_short","F1_json_roundtrip_zero","F4_native_rounding_31","F4_native_rounding_97","recovery_inventory_no_metrics_read_only","new_recovery_envelope_no_engine","package_archived_code_identity","original_recovery_exact_replay_and_bytes","F3_actual_absorber_records"]
    assert all("result" in by[n] for n in positives)
    duplicate=by["cross_task_duplicate_archive_false_success"]["result"]
    assert duplicate["status"]=="success" and duplicate["archive_uploads"]==[]
    assert duplicate["archive_receipt"]=={"status":"skipped_duplicate","evidence_id":"duplicate_local"}
    return {"negative_controls":len(negatives),"positive_controls":len(positives),"old_task_envelope_gap_reproduced":by["old_task_id_must_not_receive_v105_upload"].get("result",{}).get("status")=="success","not_product_acceptance":True}
probe("assertion_summary",expected_negative_summary)

(HERE/"results.json").write_text(json.dumps({"time":datetime.now(timezone.utc).isoformat(),"results":RESULTS},indent=2,default=str)+"\n")
print(json.dumps(RESULTS,indent=2,default=str))
