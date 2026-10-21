"""Original ReaderR2 regression; repository paths and nonpersistent output adapted."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,json,sqlite3,sys,tempfile,threading
D=Path(__file__).resolve().parents[1];C=D
sys.path.insert(0,str(C/'runtime/hub'))
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
R=D
kernel=load('actual_original_kernel_sidecar',R/'runtime/hub/v8_canonical_kernel.py')
reader=load('frozen_frontier_reader_sidecar',C/'runtime/hub/qf_current_reader_r8_r2.py')
query=load('frozen_frontier_query_sidecar',C/'runtime/hub/deterministic_snapshot_query.py')
assert hashlib.sha256((R/'runtime/hub/v8_canonical_kernel.py').read_bytes()).hexdigest()=='20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
with tempfile.TemporaryDirectory(prefix='actual-kernel-sidecar-lifecycle-')as tmp:
 root=Path(tmp).resolve();(root/'14_ledgers').mkdir();task=root/'14_ledgers/tasks.jsonl'
 kernel.submit_command('seed','task_create',[(task,{'task_id':'seed','status':'pending','params':{}})],root=root)
 dbfile=root/'14_ledgers/v8_canonical_core.sqlite3'
 keeper=sqlite3.connect(dbfile);keeper.execute('SELECT 1 FROM commits').fetchone()
 initial_task=task.read_bytes();initial_db_inode=dbfile.stat().st_ino
 old_pending=reader.pending_query;old_fold=reader.fold_current_stream;old_project=kernel.project_pending
 observed=[];committed=threading.Event();writer_done=[];worker=[];keepers=[]
 def direct(root,*,include_legacy=False,task_frontier=None):
  value=query.query(root,[task],task_frontier=task_frontier);observed.append(value);return value
 def commit_then_real_project(**kwargs):
  committed.set()
  return old_project(**kwargs)
 def writer():
  writer_done.append(kernel.submit_command('unrelated-after-first-query','fixture_root_data',[(root/'14_ledgers/root_package_events.jsonl',{'event':'unrelated'})],root=root))
 def fold(*args,**kwargs):
  proof=old_fold(*args,**kwargs)
  # Legitimate connection close/checkpoint, then the original Kernel commits
  # an unrelated row and waits at its original EX projection fence.
  keeper.close();kernel.project_pending=commit_then_real_project
  thread=threading.Thread(target=writer);worker.append(thread);thread.start()
  assert committed.wait(3)
  ro=sqlite3.connect(dbfile.as_uri()+'?mode=ro',uri=True)
  ro.execute('SELECT 1 FROM commits').fetchone();keepers.append(ro)
  return proof
 reader.pending_query=direct;reader.fold_current_stream=fold
 try:reader._task_snapshot(root);outcome='RETURNED'
 except (ValueError,OSError)as e:outcome=getattr(e,'predicate',str(e))
 finally:
  reader.pending_query=old_pending;reader.fold_current_stream=old_fold;kernel.project_pending=old_project
  for thread in worker:thread.join(3);assert not thread.is_alive()
  for ro in keepers:ro.close()
 assert len(observed)==2 and all(v['pending']is False for v in observed)
 assert observed[1]['task_delta_present']is False
 assert observed[1]['task_frontier_anchor']==observed[0]['task_frontier_anchor']
 assert observed[1]['canonical_head']['head_seq']==observed[0]['canonical_head']['head_seq']+1
 assert task.read_bytes()==initial_task and dbfile.stat().st_ino==initial_db_inode
 changed=[i for i,(a,b)in enumerate(zip(observed[0]['source_files'],observed[1]['source_files']))if a!=b]
 assert changed and outcome=='RETURNED',(changed,outcome)
 record=dict(schema='actual_original_Kernel_legal_sidecar_lifecycle_frontier_fix_r2',utc=datetime.now(timezone.utc).isoformat(),
  outcome=outcome,task_ledger_whole_unchanged=True,main_DB_same_inode=True,
  initial_query=observed[0],terminal_query=observed[1],changed_source_slots=changed,
  all_pending_false=True,task_delta_false=True,old_anchor_same=True,new_commit_is_non_task=True,
  actual_original_Kernel_commit_and_project=True,manual_SQL_or_OS_sidecar_deletion=False,
  boundary='Actual original Kernel submit/project and sqlite3 close/reopen readonly connection on temporary SQLite. Only macOS Linux child transport and test fold timing are substituted; not a Root incident cause determination.',
  Root_or_Windows_action=False,reader_Source_unchanged=True,backend='UNKNOWN',fees='UNKNOWN')
 raw=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode()
 # CI leaves the repository untouched; the complete fixture record is held in raw.
 print(json.dumps({'outcome':outcome,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'changed_slots':changed}))
