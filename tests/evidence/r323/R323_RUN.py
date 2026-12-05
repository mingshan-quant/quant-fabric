import hashlib,json,os,resource,shutil,subprocess,sys,tempfile,time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
import test_live_rule_exit_evaluation as f
from executor.daily_probe_ctl import Blocked
from executor import account_native_ordinary as m

def instance():
 f.LiveRuleExitEvaluation.setUpClass()
 test=f.LiveRuleExitEvaluation('test_extended_history_cannot_change_a_short_rule_signal');test.setUp()
 candidate=test.member('d'*64,'LongRule',False,f.BOUNDARY+timedelta(seconds=30),strategy=f.STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
 test.revision['rules']=[test.active,candidate];test.publish(None)
 rows=[(f.BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
 history=tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
 return test,candidate,history

def worker(mode,store):
 t0=time.monotonic();c0=time.process_time(); test,candidate,history=instance(); state=test.state
 backup=state/'live_rule_history_recovery.json'; receipt=test.receipt
 def snap(_,pin): return {f.PAIR:history} if mode in ('create','crash','intact') else {}
 snap.conflicts=lambda _,pin: frozenset({f.PAIR}) if mode=='conflict' else frozenset()
 test.bot._qf_closed_history_snapshot=snap
 if mode in ('create','crash'):
  if mode=='crash':
   original=m.atomic_bytes
   def kill_before_receipt(path,raw,**kwargs):
    if str(path).endswith('live_rule_decision.json'):
     shutil.copy2(backup,store/'backup.json');os.kill(os.getpid(),9)
    return original(path,raw,**kwargs)
   with patch.object(m,'atomic_bytes',side_effect=kill_before_receipt):test.evaluate([test.active,candidate])
   raise AssertionError('crash point not reached')
  result=test.evaluate([test.active,candidate]);shutil.copy2(receipt,store/'decision.json');shutil.copy2(backup,store/'backup.json')
 else:
  if mode!='orphan':shutil.copy2(store/'decision.json',receipt)
  if mode!='missing':shutil.copy2(store/'backup.json',backup)
  if mode=='tampered':
   x=json.loads(backup.read_bytes());x['pages'][f.PAIR][-1][4]+=1;backup.write_text(json.dumps(x))
  if mode=='changed':
   previous=test.bot._qf_closed_candle_snapshot
   def changed(boundary):
    x=previous(boundary);x[f.PAIR][-1][4]+=1;return x
   test.bot._qf_closed_candle_snapshot=changed
  prior=receipt.read_bytes() if receipt.exists() else None
  try:
   result=test.evaluate([test.active,candidate]);result={'state':result['state'],'decision_sha256':result['decision_sha256'],
    'receipt_unchanged':receipt.read_bytes()==prior if prior else None,
    'unavailable':json.loads(receipt.read_bytes())['rules'][1].get('data_unavailable')}
  except Blocked as e:result={'blocked':str(e),'receipt_unchanged':receipt.read_bytes()==prior if prior else None}
 print(json.dumps({'mode':mode,'result':result,'wall':time.monotonic()-t0,'cpu':time.process_time()-c0,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
 test.doCleanups()

if __name__=='__main__':
 if len(sys.argv)>1:worker(sys.argv[1],Path(sys.argv[2]));sys.exit(0)
 output={}; started=time.monotonic()
 with tempfile.TemporaryDirectory() as name:
  root=Path(name);saved=root/'saved';orphan=root/'orphan';saved.mkdir();orphan.mkdir()
  def run(mode,directory,expected=0):
   p=subprocess.run([sys.executable,__file__,mode,str(directory)],capture_output=True,text=True)
   assert p.returncode==expected,(mode,p.returncode,p.stdout,p.stderr)
   return json.loads(p.stdout.splitlines()[-1]) if expected==0 else {'returncode':p.returncode}
  output['create']=run('create',saved); pin=output['create']['result']['decision_sha256']
  for mode in ('intact','fallback','missing','tampered','conflict','changed'):output[mode]=run(mode,saved)
  for mode in ('intact','fallback'):
   assert output[mode]['result']['decision_sha256']==pin and output[mode]['result']['receipt_unchanged']
  for mode in ('missing','tampered','conflict','changed'):
   assert 'blocked' in output[mode]['result'] and output[mode]['result']['receipt_unchanged']
  output['crash']=run('crash',orphan,-9)
  assert (orphan/'backup.json').exists() and not (orphan/'decision.json').exists()
  output['orphan']=run('orphan',orphan)
  assert output['orphan']['result']['unavailable']=='CANDLE_HISTORY_UNAVAILABLE'
 output['total_wall_seconds']=time.monotonic()-started
 print(json.dumps(output,sort_keys=True))
