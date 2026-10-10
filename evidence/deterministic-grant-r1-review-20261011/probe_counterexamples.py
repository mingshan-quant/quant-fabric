"""Independent bounded counterexamples. Exact candidate functions; synthetic custody only."""
import ast,hashlib,json,os,socket,sys,tempfile,time,types
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
C=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/deterministic-grant-intake-20261011/cloud-r1/unpacked/closure")
OUT=HERE/"counterexamples"
OUT.mkdir(exist_ok=False)
tempfile.tempdir=str(OUT)
blocked=[]
def audit(event,args):
 if event.startswith("socket.") or event in {"subprocess.Popen","os.system","os.posix_spawn","os.fork","os.exec","sqlite3.connect"}:
  blocked.append(event);raise RuntimeError("offline_forbidden:"+event)
 if event=="import" and str(args[0]).split(".")[0] in {"run_agent","openai","httpx","httpcore"}:raise RuntimeError("SDK_forbidden")
 if event=="open" and isinstance(args[0],(str,bytes,os.PathLike)):
  p=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
  write=isinstance(mode,str) and any(c in mode for c in "wax+") or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)
  if write and not p.is_relative_to(OUT):raise RuntimeError("write_outside_output")
  if str(p).startswith("/opt/quant-fabric/") or p.name==".env":raise RuntimeError("production_read")
sys.addaudithook(audit)
sys.path.insert(0,str(C/"candidate/tests"))
import test_api_grant_boundaries as a
import v8_canonical_kernel as kernel
g=a.g
findings=[]
case=a.API("test_claim_uses_original_kernel_precommit_and_bounded_lease")
case.setUp()
try:
 claim=a.load("claim_task_atomically",case.ns)(case.task["task_id"],"local-01","generation-test")
 assert "lease_token" in claim
 task=claim["task"]
 # The original reply was lost: the Worker has not learned the task ID.
 assert case.node["deterministic_resources"]["outstanding_task_ids"]==[]
 cache_ok=a.qf_claim_reply_cache.recover(case.root/"api/.claim_reply_cache",task)==claim["lease_token"]
 body=types.SimpleNamespace(node_id="local-01",worker_generation="generation-test")
 before=deepcopy(case.tasks)
 err=None
 try:g.admission(case.root,task,states=case.tasks,generation="generation-test")
 except Exception as e:err=type(e).__name__+":"+str(e)
 replay=a.load("replay_active_claim_reply",case.ns)(body)
 # Positive control: making the Worker know the very task it never received unblocks replay.
 case.resource(outstanding_task_ids=[task["task_id"]])
 control=a.load("replay_active_claim_reply",case.ns)(body)
 finding={"id":"CE_DG_R1_01","priority":"P1","name":"lost_initial_claim_reply_cannot_be_replayed",
   "original_reply_lost":True,"original_cache_valid":cache_ok,"canonical_status":task["status"],
   "lease_unexpired":g.timestamp(task["lease_expires_at"])>a.Clock.at,
   "worker_outstanding_before_receiving":[],"direct_guard_exception":err,
   "replay_result":replay,"control_worker_already_knows_id":{"status":control.get("status"),"replayed":control.get("claim_reply_replayed"),"new_claim_created":control.get("new_claim_created")},
   "no_new_task_or_claim_side_effect":before==case.tasks,
   "reproduced":cache_ok and replay.get("reason")=="deterministic_grant_denied" and control.get("claim_reply_replayed") is True,
   "fixture_limits":"Canonical tasks, resources, clock, issuer process/delegation are stated author doubles; original API helper, grant guard and private reply cache are executed."}
 findings.append(finding)
finally:case.tearDown()

case=a.API("test_claim_uses_original_kernel_precommit_and_bounded_lease")
case.setUp()
try:
 task=case.claimed()
 target=case.root/"14_ledgers/unrelated_projection.jsonl"
 command="synthetic-pending-before-preengine"
 payload=json.dumps({"event":"synthetic_unrelated_projection","_v8_command_id":command,"_v8_projection_ordinal":0,"_v8_payload_sha256":"a"*64})
 dbfile=kernel._db_path(case.root);dbfile.touch()
 sql=[]
 class Cursor:
  def __init__(self,rows=None,one=None):self.rows=rows or [];self.one=one
  def fetchall(self):return self.rows
  def fetchone(self):return self.one
 class FakeConn:
  in_transaction=False
  def execute(self,q,params=()):
   sql.append(q.strip().splitlines()[0])
   if "SELECT o.*" in q:return Cursor([{"ledger_path":str(target),"command_id":command,"ordinal":0,"payload_sha256":"a"*64,"payload_json":payload,"outbox_id":"1:0","commit_seq":1}])
   if "SELECT COUNT(*) AS count" in q:return Cursor(one={"count":0})
   return Cursor()
  def close(self):pass
 case.ns["v8_project_pending"]=kernel.project_pending
 with patch.object(kernel,"_connect",return_value=FakeConn()):
  reply=a.load("deterministic_preengine_check",case.ns)(case.body(task))
 data=target.read_bytes()
 finding={"id":"CE_DG_R1_02","priority":"P2","name":"preengine_readonly_reply_follows_projection_writes",
   "reply":reply,"scratch_ledger_bytes_written":len(data),"scratch_ledger_sha256":hashlib.sha256(data).hexdigest(),
   "sql_operations_requested_from_fake_connection":sql,
   "reproduced":reply.get("canonical_write") is False and len(data)>0 and any(x.startswith("UPDATE outbox") for x in sql),
   "fixture_limits":"Original project_pending and _append_projection execute under OS sandbox on scratch files. _connect alone returns an in-memory fake; no SQLite connection or real DB exists. Initial grant/claim uses author fixture."}
 findings.append(finding)
finally:case.tearDown()
value={"candidate_manifest_sha256":"f930719576080db2a6789b1068020514fb741e10e78036cfbdfa8406f40a4fc1","findings":findings,
 "all_reproduced":all(f["reproduced"] for f in findings),"blocked_actual_operations":blocked,"real_DB_connections":0,"SDK_calls":0,"network_calls":0,"production_writes":0}
(OUT/"RESULTS.json").write_text(json.dumps(value,indent=2)+"\n")
print(json.dumps(value,indent=2))

