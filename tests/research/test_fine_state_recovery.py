import errno,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from qf.research.fine import fine_analysis_bridge as b
from core.producer import supply_core as S

class Cases(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  for n in ('state','records','freeze'):(self.root/n).mkdir()
  self.hdir=self.root/'state/fine-analysis-candidate-holds-30';self.hdir.mkdir()
  self.target=self.hdir/(b.F.digest('bad')+'.json')
  self.ok={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
 def go(self):
  with patch.object(b.F,'_core_supply',return_value=S),patch.object(b,'discover_candidates',return_value=['bad','good']),patch.object(b,'persist_request',return_value=self.ok):
   return b.advance_one(self.root,minimum_trades=30)
 def legacy(self):
  S.atomic(self.root/'state/fine-analysis-holds-30.json',{'schema':'qf.fine-analysis-holds.v1','entries':{b.F.digest('bad'):{'signature':b._failure_signature(self.root,'bad',None),'attempts':3,'retry_after':9999999999}}})
 def test_hold_read_failure_never_uses_legacy(self):
  for n in (errno.EIO,errno.EACCES):
   self.legacy();self.target.write_text('{"schema":"qf.fine-analysis-candidate-hold.v1","hold":null}')
   raw=self.target.read_bytes();real=b._small_regular_file
   def read(path,maxi):
    if path==self.target:raise OSError(n,'simulated')
    return real(path,maxi)
   with patch.object(b,'_small_regular_file',side_effect=read):
    self.assertEqual(self.go()['experiment_id'],'good')
   self.assertEqual(self.target.read_bytes(),raw)
 def test_hold_null_tombstone_prevents_legacy_return(self):
  self.legacy();self.target.write_text('{"schema":"qf.fine-analysis-candidate-hold.v1","hold":null}')
  self.assertEqual(self.go()['experiment_id'],'bad')
 def test_hold_symlink_fifo_null_is_isolated(self):
  for mode in ('symlink','fifo','null'):
   if self.target.is_symlink() or self.target.exists():self.target.unlink()
   if mode=='symlink':self.target.symlink_to(self.root/'missing')
   elif mode=='fifo':os.mkfifo(self.target)
   else:self.target.write_text('null')
   self.assertEqual(self.go()['experiment_id'],'good')
 def test_limit_json_null_is_isolated(self):
  p=self.root/'state/fine-analysis-rolling-limits-30';p.mkdir()
  target=p/(b.F.digest('bad')+'.json');target.write_text('null')
  self.assertEqual(self.go()['experiment_id'],'good');self.assertEqual(target.read_text(),'null')
 def test_disappears_after_read_fails_not_missing(self):
  import contextlib,io
  p=self.root/'state/fine-analysis-rolling-limits-30';p.mkdir()
  target=p/(b.F.digest('bad')+'.json');target.write_text('{"schema":"qf.fine-analysis-rolling-limit.v1","times":[1000]}')
  raw=target.read_bytes();real=os.stat
  def stat(path,*args,**kwargs):
   if Path(path)==target and kwargs.get('follow_symlinks') is False:raise FileNotFoundError(errno.ENOENT,'simulated post read disappearance')
   return real(path,*args,**kwargs)
  errors=io.StringIO()
  with patch('os.stat',side_effect=stat),contextlib.redirect_stderr(errors):
   self.assertEqual(self.go()['experiment_id'],'good')
  self.assertIn('fine_bridge_state_changed',errors.getvalue())
  self.assertEqual(target.read_bytes(),raw)
if __name__=='__main__':unittest.main()
