"""Focused actual CL0 hook tests; synthetic temp data only, no field proof.
Only old native calibration/original authority availability and helper's full
315-result selection are explicit stubs; policy loading/freezing/options real.
"""
import ast,copy,hashlib,importlib.util,json,os,shutil,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
W=Path(__file__).resolve().parents[1]
RUNTIME=(W / ("core" if (W / "core").is_dir() else "producer/windows_runtime")) / 'producer'
sys.path[:0]=[str(RUNTIME),str(W/'producer'),str(W)]
import contract_v1
import supply_core as S
import historical_research_v1 as H
import l0_vectorized_v1 as L
import l0_refinement_v1 as R
import l0_run_files_v1 as F
import continuing_plan as C
import input_versions as I
path=RUNTIME/'continuing_l0.py'
spec=importlib.util.spec_from_file_location('audit_actual_pair_hook',path)
CL=importlib.util.module_from_spec(spec);spec.loader.exec_module(CL)

def stable_function_ast(node):
 # ast.dump changes its empty-field defaults between Python3.12 and3.13.
 # Serialize semantic fields explicitly; never discard actual type parameters.
 def tree(value):
  if isinstance(value,ast.AST):
   if getattr(value,'type_params',[]):
    raise ValueError('new_generic_source_contract')
   return [type(value).__name__,[[key,tree(item)]for key,item in ast.iter_fields(value)
    if key!='type_params' and item is not None and item!=[]]]
  if isinstance(value,list):return [tree(item)for item in value]
  if isinstance(value,bytes):return ['BYTES_LITERAL',value.hex()]
  return value
 return json.dumps(tree(node),ensure_ascii=False,separators=(',',':'))

class PairHook(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix="qf-pair-hook-");self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name).resolve();(self.root/'producer').mkdir()
  for n in ['l0_pair_selector_v1.py','l0_downstream_selector_v2.py']:
   (self.root/'producer'/n).write_bytes((W/'producer'/n).read_bytes())
  self.cached={n:sys.modules.pop(n,None)for n in ['l0_pair_selector_v1','l0_downstream_selector_v2']}
  self.addCleanup(self.restore)
  self.selector=R.freeze_selector(S.digest(C.RULE))
  self.pair=CL._pair_selector_module(self.root)
  self.policy=self.pair.freeze_policy(self.selector,sys.modules['l0_downstream_selector_v2'].freeze_policy(self.selector))
  self.policy_path=self.root/('freeze/l0/selectors/pairs-v1/'+self.policy['policy_sha256']+'.json')
  self.basis={'pair':H.PAIRS[0],'timeframe':'1h','timerange':H.IS_RANGE,'engine_version':'2026.9',
   'data_sha256':{'SYNTHETIC_BTC':'a'*64},'config_sha256':'b'*64,'evaluation_sha256':'c'*64,'costs_sha256':'d'*64}
  semantic='e'*64;self.key=H.candidate_identity_key(H.PAIRS[0],semantic)
  body={'kind':'L0_PAIR_SELECTOR_V1_PROPOSAL','basis_by_pair':{H.PAIRS[0]:self.pair._basis(H.PAIRS[0],self.basis,H)},
   'l0_run_id':F.LEGACY_71_RUN,'policy_sha256':self.policy['policy_sha256'],
   'candidates':[{'pair':H.PAIRS[0],'native_mechanism_semantic_sha256':semantic,'native_mechanism_pair_key':self.key}]}
  self.last=L._hash(body);self.proposal={'proposal':body,'proposal_sha256':self.last}
  p=self.root/('freeze/l0/plans/'+self.last+'.json');p.parent.mkdir(parents=True);p.write_bytes(L._raw(self.proposal)+b'\n')
  self.state={'continuing_research':{'plan_id':'9'*64},'l0_refinement':{'run_id':F.LEGACY_71_RUN,'active_proposal':self.last,'state':'NATIVE_PLAN_ACTIVE'},
   'supply':{'jobs':[{'continuing_plan_id':self.last,'status':'PACKAGED','mechanism_semantic_sha256':semantic}]}}
 def restore(self):
  for n,value in self.cached.items():
   sys.modules.pop(n,None)
   if value is not None:sys.modules[n]=value
 def freeze(self):CL._pair_policy(self.root,self.selector)
 def options(self):
  with patch.object(R,'check_parent_terminal'),patch.object(F,'load_native'),patch.object(L,'freeze_plan',return_value={}),\
   patch.object(CL,'_inputs',return_value={}),patch.object(CL,'_calibrate',return_value=F.LEGACY_71_RUN),\
   patch.object(CL,'_put'),patch.object(C,'_authorized',return_value=True),\
   patch.object(I,'freeze_pair_context_locked',side_effect=FileNotFoundError('SYNTHETIC_PAIR_NOT_PRESENT')),\
   patch.object(self.pair,'propose',return_value={'state':'INSUFFICIENT_UNTRIED_PAIR_L0_SIGNALS'}):
    with S.lock(self.root/'state/.core-write.lock'):
     return CL.options(self.root,self.state,basis=self.basis,rules={},sources={},seen={self.key})
 def test_original_BTC_helpers_and_unknown_exit_calibration_AST_unchanged(self):
  # Frozen from main df86fbca; CI need not fetch historical git objects.
  expected={'_downstream_module': 'f78fd2bd0965b56a878613ac3085e60080b95b3261a74a4455891c68df9db634', '_downstream': '90dedc13f0d0a8c5d755b0b18c378eb8a32ad742838775ac83ccbe800bda5cc1', '_calibrate': 'add23b6e402f0eaf89fdea571f621dd26cc5f366edc4457ca85214df07f82c9d', '_settled_blocks': 'f797ca4b594c64a0c9266cbb5f3ccd083ca64aebfd0a1c71789796ea2d6a26f3', '_archive_safe_wait': '0c5527813ca462685c60676f0ad7a0baf62a7308c3d34568c92526e491ebb016', '_wait_status': '75fa26cb565701b91c0c7be47def5e2f9958d01ca20494b5948463d9f11be12d'}
  funcs={n.name:stable_function_ast(n)for n in ast.parse(path.read_bytes()).body
   if isinstance(n,ast.FunctionDef)and n.name in expected}
  actual={k:hashlib.sha256(funcs[k].encode()).hexdigest()for k in expected}
  self.assertEqual(actual,expected)
 def test_generic_source_is_not_ignored_by_AST_compatibility(self):
  node=ast.parse('def bounded():\n return 1\n').body[0]
  node.type_params=[ast.Name(id='T',ctx=ast.Load())]
  with self.assertRaisesRegex(ValueError,'new_generic_source_contract'):
   stable_function_ast(node)
 def test_pair_and_V2_sys_path_shadow_never_executes(self):
  for n in self.cached:sys.modules.pop(n,None)
  shadow=self.root/'shadow';shadow.mkdir();marker=self.root/'NEVER'
  for n in self.cached:(shadow/(n+'.py')).write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("BAD")\n')
  with patch.object(sys,'path',[str(shadow),*sys.path]):
   m=CL._pair_selector_module(self.root)
  self.assertEqual(Path(m.__file__),self.root/'producer/l0_pair_selector_v1.py')
  self.assertEqual(Path(sys.modules['l0_downstream_selector_v2'].__file__),self.root/'producer/l0_downstream_selector_v2.py')
  self.assertFalse(marker.exists())
 def test_cached_pair_wrong_spec_origin_rejects_before_use(self):
  fake=types.ModuleType('l0_pair_selector_v1');fake.__file__=str(self.root/'producer/l0_pair_selector_v1.py')
  fake.__spec__=types.SimpleNamespace(origin=str(self.root/'shadow.py'));sys.modules['l0_pair_selector_v1']=fake
  with self.assertRaisesRegex(ValueError,'installed_origin'):CL._pair_selector_module(self.root)
  self.assertIs(sys.modules['l0_pair_selector_v1'],fake)
 def test_wrong_pair_source_rejects_before_compile(self):
  marker=self.root/'NEVER';(self.root/'producer/l0_pair_selector_v1.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("BAD")\n')
  with self.assertRaisesRegex(ValueError,'source_pin'):CL._pair_selector_module(self.root)
  self.assertFalse(marker.exists())
 def test_missing_extension_preserves_old_branch_without_new_authority(self):
  (self.root/'producer/l0_pair_selector_v1.py').unlink()
  with patch.object(C,'_authorized',side_effect=AssertionError('NEW_AUTH_ON_OLD_BRANCH')):
   self.assertEqual(CL._pair_next(self.root,self.state,self.selector,parent=self.last,basis=self.basis,seen=set()),(None,None))
 def test_original_authority_false_precedes_policy_freeze(self):
  with patch.object(C,'_authorized',return_value=False),patch.object(CL,'_pair_policy',side_effect=AssertionError('EARLY_FREEZE')):
   with self.assertRaisesRegex(ValueError,'original_authority'):CL._pair_next(self.root,self.state,self.selector,parent=self.last,basis=self.basis,seen=set())
 def test_missing_active_policy_all_terminal_does_not_recreate(self):
  self.assertFalse(self.policy_path.exists())
  with self.assertRaises((FileNotFoundError,ValueError)):self.options()
  self.assertFalse(self.policy_path.exists(),'LOST_ACTIVE_POLICY_RECREATED')
 def test_tampered_active_policy_rejects_before_any_next_plan(self):
  self.freeze();self.policy_path.write_bytes(b'CORRUPT')
  with patch.object(CL,'_pair_next',side_effect=AssertionError('NEXT_BEFORE_OLD_POLICY_CHECK')):
   with self.assertRaisesRegex(ValueError,'active_pair_policy_identity'):self.options()
  self.assertEqual(self.policy_path.read_bytes(),b'CORRUPT')
 def test_nonterminal_prior_blocks_before_next_plan(self):
  self.freeze();self.state['supply']['jobs'][0]['status']='RUNNING'
  with patch.object(CL,'_pair_next',side_effect=AssertionError('EARLY_NEXT')):
   with self.assertRaisesRegex(ValueError,'current_plan_not_terminal'):self.options()
 def test_missing_ETH_only_waits_ETH_and_BNB_keeps_its_own_context(self):
  ctx={'pair':H.PAIRS[2],'pair_context_id':'1'*64,'pair_context_manifest_sha256':'2'*64,
   'rules':{'engine':{'version_expected':'2026.9'},'costs':{'tag':'SYNTHETIC_BNB'}},
   'data_sha256':{'SYNTHETIC_BNB':'3'*64},'manifest':{'config_sha256':'4'*64}}
  seen={}
  def context(root,state,pair,lineage):
   if pair==H.PAIRS[1]:raise FileNotFoundError('ETH_ONLY_MISSING')
   self.assertEqual(pair,H.PAIRS[2]);return ctx
  def propose(*args,**kw):seen.update(kw);return {'state':'SYNTHETIC_CAPTURE_ONLY'}
  with S.lock(self.root/'state/.core-write.lock'),patch.object(C,'_authorized',return_value=True),\
   patch.object(I,'freeze_pair_context_locked',side_effect=context),patch.object(self.pair,'propose',side_effect=propose):
    CL._pair_next(self.root,self.state,self.selector,parent=self.last,basis=self.basis,seen=set())
  self.assertEqual(set(seen['basis_by_pair']),{H.PAIRS[0],H.PAIRS[2]})
  self.assertEqual(seen['basis_by_pair'][H.PAIRS[0]],self.basis)
  self.assertEqual(seen['basis_by_pair'][H.PAIRS[2]]['data_sha256'],ctx['data_sha256'])
  self.assertEqual(set(seen['pair_context_refs']),{H.PAIRS[2]})
  self.assertEqual(self.state['pair_context_wait'],{H.PAIRS[1]:'ETH_ONLY_MISSING'})
if __name__=='__main__':unittest.main(verbosity=2)

