"""Against git a5159ffea4c8; python repro.py /path/to/checkout. No live writes or market orders."""
import argparse, hashlib, json, os, resource, sys, time
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

parser = argparse.ArgumentParser()
parser.add_argument("checkout", type=Path)
args = parser.parse_args()
src = args.checkout.resolve()
sys.path[:0] = [str(src), str(src / "core/producer"), str(src/"core/runner"), str(src / "producer"), str(src/"tools"), str(src / "tests")]
from test_generated_history_supply import NativeGeneratedSupply, supply, research
from producer import runtime_context_v1

def blob(name):
    content = (src/name).read_bytes()
    return hashlib.sha1(f"blob {len(content)}\0".encode()+content).hexdigest()
assert blob("producer/generated_history_supply.py") == "6aef8fbe5c3aa416a452c751483d0310d237d0e6"
assert blob("tests/test_generated_history_supply.py") == "30c18a7ca3fe287a1190017385f2489fcd24027d"
assert blob("producer/node_research_v1.json") == "896ecf2c9aa8f2db4b52583b18c66f613bd91ca2"

def run(case):
    f = NativeGeneratedSupply()
    f.setUp()
    try:
        space = f.automatic_fixture(starts=("01",))
        original = supply._automatic_request(f.root,space,0)
        del original["automatic_space"], original["range_index"]
        common = supply._read(f.root,original["campaign"])
        def source(label, value):
            campaign = deepcopy(common)
            campaign["families"][0]["parameter_grid"]["threshold"] = [value]
            req = dict(original, campaign=f.pin(f.root/f"source-campaign-{label}.json",campaign))
            arm = f.pin(f.root/f"arm-{label}.json", req)
            return f.pin(f.root/f"pool-{label}.json",dict(schema="native_pilot_pool/v1",as_of=campaign["source_cutoff"],criterion_id="fixture",work_unit="one_page",seed=0,pilot_budget=dict(max_candidates=1,max_scanned=1),arms={label:arm},total_scan_budget=1))
        a,b = source("A",.01), source("B",.03)
        f.pin(f.root/supply.REQUEST,{"allocation_source":a})
        edges = {} if case == "none" else {a["sha256"]:{"allocation_source":b}}
        if case == "cycle":
            edges[b["sha256"]] = {"allocation_source":a}
        p=json.loads((src/"producer/node_research_v1.json").read_bytes())
        p.update(schema_version=2,training_clock="FIXED_CLOSED_UTC_WINDOW")
        f.pin(f.root/supply.paths.NODE_RESEARCH_PATH,dict(schema="fixed_development_queue_tail_v1",profiles=[dict(value=p,sha256=supply.core.digest(supply.core.canonical(p)+b"\n"))],generated_space_continuations=edges))
        result, observations, pointers, errors, handoffs = [], [], [], [], []
        with patch.object(research,"_joint_once_loopback"),patch.object(runtime_context_v1,"execution_guard",return_value={"ok":True}),patch.object(supply,"_coarse_result",side_effect=lambda *args: f.complete_automatic_block(*args,verdict="REJECT")):
            for tick in range(10):
                try:
                    result.append(supply.refill(f.root))
                except ValueError as err:
                    errors.append(str(err))
                    if str(err)!="coarse_continuation_cycle": raise
                observer = supply.core.state_locked(f.root).get("nr_evaluation",{})
                observations.append(observer.get("state"))
                if observer.get("state") == "COARSE_FINE_HANDOFF" and not errors:
                    handoffs.append({k: observer[k] for k in ("selected", "registered", "settled_blocks")})
                current=supply.core.load(f.root/supply.REQUEST)["allocation_source"]
                pointers.append("A" if current==a else "B" if current==b else "?")
        journal=f.root/"records/qfthin_research.jsonl"
        chain=[json.loads(line) for line in journal.read_bytes().splitlines()]
        rows=[r["result"] for r in chain]
        ready_ids=[trial for r in rows if r.get("state")=="READY" for trial in r["members"]]
        decided = sum(r.get("state")=="DECIDED" for r in rows)
        pshift = next((i+1 for i,p in enumerate(pointers) if p=="B"),None)
        assert len(ready_ids) == len(set(ready_ids)) == decided == (2 if case=="valid" else 1)
        assert (pshift is not None) == (case=="valid")
        assert bool(errors) == (case=="cycle")
        assert all(r["state"]==s for r,s in zip(rows,["READY","RUNNING","RESULT","DECIDED"]*decided))
        fine_ready=sum(r.get("kind")==research.OFFLINE_BATCH_KIND and r.get("state")=="READY" for r in rows)
        runnable=research.next_registered_evaluation(f.root)
        assert fine_ready == 0 and runnable is None
        assert all(row["selected"] == row["registered"] == 0 for row in handoffs) and len(handoffs)==decided
        return dict(case=case,ticks=len(pointers),observations=observations,pointers=pointers,switch_tick=pshift,global_unique_members=len(set(ready_ids)),terminal_blocks=decided,coarse_rows=len(rows),cycle_errors=len(errors),fine_READY_in_all_raw_journal_rows=fine_ready, next_registered_evaluation_at_end=runnable, handoff_receipts=handoffs)
    finally: f.doCleanups()

start=time.monotonic()
cpu=time.process_time()
rows=[run(case) for case in ("none","valid","cycle")]
print(json.dumps(dict(main="a5159ffea4c849c2e398cb6f2b0c155563e81fc3",synthetic_coarse_evaluator="all REJECT, deterministic fixture",rows=rows,cpu_seconds=time.process_time()-cpu,elapsed_seconds=time.monotonic()-start,process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),indent=2))
