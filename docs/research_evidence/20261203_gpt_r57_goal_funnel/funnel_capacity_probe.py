"""Isolated frozen-source probe; synthetic inputs, no machine observation or writes."""
import ast, json, math
from pathlib import Path
from types import SimpleNamespace
BASE = Path(__file__).parent / "funnel_source"
def load_defs(path, names, env):
    tree = ast.parse(path.read_text())
    nodes = [node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.Assign)) and (
        isinstance(node,ast.FunctionDef) and node.name in names or
        isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in node.targets))]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),"exec"),env)
    return env
env = {"math":math,"S":SimpleNamespace(now=lambda:"SYNTHETIC_PROBE")}
load_defs(BASE/"core/producer/throughput.py",{"LEVELS","DEFAULT","decide"},env)
calls=[]
share={"_host_mode":lambda:True,"_has_host_request":lambda root,name:calls.append(name) or True}
load_defs(BASE/"producer/freqai_historical_run.py",{"can_share"},share)
gib=1024**3
sample=dict(cpu_pct=50,memory_available_fraction=.6,disk_free_bytes=50*gib,disk_total_bytes=100*gib,
    cpu_capacity=2,resource_sources=dict(cpu=dict(visible_cores=18),system_cpu_pct=70,
    system_memory_available_bytes=40*gib,container=dict(state="OBSERVED",cpu_pct=50,memory_headroom_bytes=2*gib)))
unit=dict(maximum=2,memory_bytes=8*gib,nano_cpus=4_000_000_000)
decision=env["decide"](sample,level="满",max_history_children=2,child_resources=unit)
free_cores=18*(1-.70)-2*(1-.50)
free_memory=40*gib-2*gib
out={
 "schema":"r57.funnel.capacity-probe.v1",
 "source_ref":"58f0998ba4594731c9d840a39555badee8ec766a",
 "method":"AST compile exact decide and can_share functions; source namespace only supplies clock/host identity helpers",
 "source_files":["core/producer/throughput.py","producer/freqai_historical_run.py"],
 "input_scope":"SYNTHETIC, not Mini telemetry. Existing peer assumed at full frozen CPU/RAM budget; no unconsumed peer reservation.",
 "sample":sample,"child_resources":unit,"existing_peers":["existing-full-budget-child"],
 "remaining_cpu_cores_after_parent_unused":free_cores,
 "remaining_memory_bytes_after_parent_unused":free_memory,
 "one_additional_child_fits_cpu_and_ram":free_cores>=4 and free_memory>=8*gib,
 "decision":decision,
 "actual_can_share":share["can_share"](Path("/unused"),["existing-full-budget-child"],decision),
 "peer_custody_checks_reached":calls,
 "logical_findings":["safe_concurrency is derived from currently free resources but compared with current peer count as a total limit",
   "A full-budget existing peer plus room for one additional child is rejected before peer custody verification"],
 "does_not_establish":"This probe does not establish that Main2326 slot2=0 was caused by this branch."
}
assert decision["ok"] is True
assert decision["safe_concurrency"] == 1
assert out["one_additional_child_fits_cpu_and_ram"] is True
assert out["actual_can_share"] is False
print(json.dumps(out,indent=2,ensure_ascii=False))

