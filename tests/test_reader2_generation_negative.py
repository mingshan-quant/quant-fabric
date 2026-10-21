"""Original ReaderR2 regression; repository paths and nonpersistent output adapted."""
from pathlib import Path
import hashlib,importlib.util,json,os,sqlite3,sys,tempfile
D=Path(__file__).resolve().parents[1];R=D
sys.path.insert(0,str(D/'runtime/hub'))
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
kernel=load('kernel_durable_generation_negative',R/'runtime/hub/v8_canonical_kernel.py')
reader=load('Reader_durable_generation_negative',D/'runtime/hub/qf_current_reader_r8_r2.py')
query=load('Query_durable_generation_negative',D/'runtime/hub/deterministic_snapshot_query.py')
rows=[]
for target in ('v8_canonical_core.sqlite3','v8_canonical_core.project.lock'):
 with tempfile.TemporaryDirectory(prefix='qreader-durable-generation-')as tmp:
  root=Path(tmp).resolve();(root/'14_ledgers').mkdir();task=root/'14_ledgers/tasks.jsonl'
  kernel.submit_command('seed','task_create',[(task,{'task_id':'seed','status':'pending'})],root=root)
  database=root/'14_ledgers/v8_canonical_core.sqlite3';keeper=sqlite3.connect(database);keeper.execute('SELECT 1 FROM commits').fetchone()
  path=root/'14_ledgers'/target;before=path.stat().st_ino;old=path.read_bytes()
  original_pending=reader.pending_query;original_fold=reader.fold_current_stream
  observed=[]
  def direct(root,*,include_legacy=False,task_frontier=None):
   value=query.query(root,[task],task_frontier=task_frontier);observed.append(value);return value
  def fold(*args,**kwargs):
   value=original_fold(*args,**kwargs)
   replacement=path.with_name(path.name+'.explicit_fixture_replacement');replacement.write_bytes(old);os.replace(replacement,path)
   return value
  reader.pending_query=direct;reader.fold_current_stream=fold
  try:reader._task_snapshot(root);outcome='RETURNED'
  except(ValueError,OSError)as e:outcome=getattr(e,'predicate',str(e))
  finally:reader.pending_query=original_pending;reader.fold_current_stream=original_fold;keeper.close()
  assert outcome=='preengine_snapshot_database_changed',(target,outcome)
  assert path.stat().st_ino!=before
  rows.append(dict(replaced=target,outcome=outcome,bytes_preserved=True,inode_changed=True,
                   queries_completed=len(observed),pending_false=all(v['pending']is False for v in observed)))
report=dict(schema='qreader_task_frontier_durable_generation_negative_checks_r2',passed=len(rows),cases=rows,
 boundary='Explicit temporary filesystem replacement is a negative fixture. Actual original Kernel/query/Reader functions; macOS Linux child transport substituted only. No Root or Windows action.',backend='UNKNOWN',fees='UNKNOWN')
raw=(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
# CI leaves the repository untouched; the complete fixture record is held in raw.
print(json.dumps({'passed':len(rows),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}))
