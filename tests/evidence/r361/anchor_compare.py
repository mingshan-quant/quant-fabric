"""Synthetic fixture only: original WorkerPermit startup versus a separate fence."""
import json,resource,shutil,sqlite3,sys,tempfile,time
from pathlib import Path
root=Path(__file__).resolve().parents[3];sys.path[:0]=[str(root),str(root/'tests'),str(root/'tests/evidence/r358')]
from test_live_target_worker_permit import LiveTargetWorkerPermit
from executor.daily_probe_ctl import Blocked
from scoped_fence import Fence
S=('live-'+'a'*32,'BTC/USDT:USDT',216*3600000,'b'*64)
start=time.monotonic();cpu=time.process_time();out={'memory':{'after_restart':'CLEAR_UNSAFE'}}
with tempfile.TemporaryDirectory(prefix='qf-r361-') as tmp:
 path=Path(tmp)/'fence.db';f=Fence(path);t=f.begin(S);f.finish(S,t,conflict=True);path.unlink()
 t=f.begin(S);f.finish(S,t,conflict=False)
 out['independent_fence']={'after_missing_and_reinit':f.status(S)}
fixture=LiveTargetWorkerPermit('runTest');fixture.setUp()
try:
 path=fixture.guard.db;backup=path.with_name('backup.sqlite3');shutil.copyfile(path,backup)
 with sqlite3.connect(path) as db:
  db.execute('UPDATE live_rule_cursor SET revision=2,revision_sha256=?',('c'*64,));db.commit()
 with sqlite3.connect(path) as db:later=db.execute('SELECT revision FROM live_rule_cursor').fetchone()[0]
 shutil.copyfile(backup,path)
 with sqlite3.connect(path) as db:restored=db.execute('SELECT revision FROM live_rule_cursor').fetchone()[0]
 fixture.reopen();out['original_guard']={'later_cursor':later,'restored_cursor':restored,'reopen_after_rollback':'ACCEPTED'}
 path.unlink()
 try:fixture.reopen();missing='ACCEPTED'
 except Blocked as exc:missing=str(exc)
 out['original_guard']['reopen_after_missing']=missing
finally:fixture.doCleanups()
assert out['independent_fence']['after_missing_and_reinit']=='VERIFIED'
assert out['original_guard']['reopen_after_missing']=='account_existing_EntryGuard_DB_required'
assert (later,restored)==(2,1)
print(json.dumps({'groups':out,'wall_s':round(time.monotonic()-start,6),
 'cpu_s':round(time.process_time()-cpu,6),'peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
