"""Actual740 cap assertion and record-derived new scope; no Root/network."""
import ast,copy,hashlib,json,sqlite3,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1];S=HERE.parent.parent
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'source'));sys.path.insert(0,str(HERE));sys.path.insert(0,str(S.parent/'local-producer-hub-executor-worktree'))
import ordinary_context as P,ordinary_stages as M,generate_fixed as G,driver as D
raw=(S/'r44-isolated-af5-next-stages/tests/test_next_stages.py').read_text().replace('AF5','AF6').replace("'memory_bytes':672*1024**2","'memory_bytes':768*1024**2")
raw=raw.replace('HERE=Path(__file__).resolve().parents[1]','HERE=Path('+repr(str(HERE))+')')
F=types.ModuleType('r2_phase_fixture');F.__file__=str(HERE/'tests/r2_phase_fixture.py');exec(compile(raw,F.__file__,'exec'),F.__dict__)
class R2Contract(unittest.TestCase):
 def setUp(self):
  self.b=F.BundleTests();self.b.setUp();self.addCleanup(self.b.doCleanups)
 def test_actual740_768_existing_cold_passes(self):
  fact=json.loads((HERE/'evidence/ROOT740.stdout.json').read_bytes());self.assertEqual(fact['cold_limits']['memory_bytes'],805306368);self.assertEqual(fact['old_limits']['memory_bytes'],805306368)
  self.b.bundle()
 def test_all_other_child_caps_reject_before_original_native(self):
  for cap in (0,672*1024**2,768*1024**2-1,768*1024**2+1,1024*1024**2):
   with self.subTest(cap=cap):
    self.b.values['NEW_NATIVE_CONFIG.json']['limits']['memory_bytes']=cap;self.b.write()
    with self.assertRaisesRegex(ValueError,'ORIGINAL_CHILD_IDENTITY_AND_CAP'):self.b.bundle()
 def test_child_cap_fix_does_not_raise_main_or_parent_caps(self):
  tree=ast.parse((HERE/'source/driver.py').read_bytes());self.assertIn('672 * 1024 ** 2',ast.unparse(tree))
  argv=P.parent_argv(P.RELEASE);self.assertIn('--property=MemoryMax=134217728',argv);self.assertIn('--property=MemorySwapMax=0',argv)
 def test_r2_driver_directory_and_only_postcold_phases(self):
  self.assertEqual(D.STAGE.name,'R44_AF6_EXEC62_FIXED_NEXT_STAGES_R2')
  for phase in('prepare','cold'):
   with self.assertRaisesRegex(ValueError,'POST_COLD'):G.generate(phase)
  with patch.object(D,'MODE','cold'),patch.object(D,'SEAL',{}),patch.object(D,'read',side_effect=AssertionError('IO')):
   with self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):D.main()
 def test_minimum_stage_delta_exact_three_literals_and_scope_expression(self):
  old=(HERE/'original/AF6_R1_ordinary_stages.py').read_text();new=(HERE/'source/ordinary_stages.py').read_text()
  expected=old.replace("cfg['limits']['memory_bytes']==672*1024**2","cfg['limits']['memory_bytes']==768*1024**2")
  expected=expected.replace("scope=x.A.encoded(['TEST','binance','qfthin-isolated-20261027'])","scope=x.A.encoded([r['account_gate_scope'][k]for k in('environment','exchange','account_id')])")
  expected=expected.replace('native_runtime.r44-af5-once.tmp','native_runtime.r44-af6-r2-once.tmp')
  self.assertEqual(new,expected)
 def test_context_prepare_helpers_exact_r1_bytes(self):
  old=HERE.parent/'af6-fixed-stage-candidate/source'
  for name in('ordinary_context.py','prepare_once.py','probe_adapter.py','original_prepare_483c.py','original_adopt.py','original_cold.py'):
   self.assertEqual((HERE/'source'/name).read_bytes(),(old/name).read_bytes(),name)
class NewScope(unittest.TestCase):
 def setUp(self):
  self.f=F.ZeroTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
  self.r={'account_gate_scope':{'environment':'TEST','exchange':'binance','account_id':'qfthin-isolated-20261027-r2'}}
 def test_new_r2_scope_empty_real_sqlite_passes(self):self.assertEqual(len(M.zero_target(self.f.P,self.f.x,self.r)),2)
 def test_r2_initialized_real_sqlite_refuses(self):
  scope=self.f.x.A.encoded(['TEST','binance','qfthin-isolated-20261027-r2'])
  with sqlite3.connect(self.f.P.DB)as c:c.execute('INSERT INTO account_gate_scope VALUES(?)',(scope,))
  with self.assertRaisesRegex(ValueError,'TARGET_SCOPE_ALREADY_INITIALIZED'):M.zero_target(self.f.P,self.f.x,self.r)
 def test_missing_verified_scope_field_refuses(self):
  del self.r['account_gate_scope']['account_id']
  with self.assertRaises(KeyError):M.zero_target(self.f.P,self.f.x,self.r)
 def test_old_other_scope_not_mistaken_for_this_target(self):
  scope=self.f.x.A.encoded(['TEST','binance','qfthin-isolated-20261027'])
  with sqlite3.connect(self.f.P.DB)as c:c.execute('INSERT INTO account_gate_scope VALUES(?)',(scope,))
  self.assertEqual(len(M.zero_target(self.f.P,self.f.x,self.r)),2)
  # Full original history/account guards still run separately in the driver.
if __name__=='__main__':unittest.main(verbosity=2)
