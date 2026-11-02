"""Owner B production triggers; real temporary Git, no model or deployment."""
import importlib.util,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gate',ROOT/'tools/r53_review_receipt_gate.py')
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
class OwnerBTriggers(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.repo=Path(self.tmp.name);self.git('init','-q');self.git('config','user.email','fixture@example.invalid');self.git('config','user.name','Synthetic')
  self.put('README.md','base\n');self.base=self.commit();self.pin=g.sha(Path(g.__file__).read_bytes())
 def git(self,*a):return subprocess.check_output(['git','-C',str(self.repo),*a],stderr=subprocess.DEVNULL).decode().strip()
 def put(self,n,b):
  p=self.repo/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(b)
 def commit(self):self.git('add','-A');self.git('commit','-qm','Inert fixture');return self.git('rev-parse','HEAD')
 def checked(self):
  with patch.dict(os.environ,{'R55_TEST_AUTHORIZED_HEAD':''}):return g.verify_tiers(self.repo,self.pin,'HEAD',self.base)
 def test_ordinary_research_rules_tests_and_verified_retirements_do_not_trigger(self):
  for p in ('SOP.md','ROLES_SCOREBOARD.md','AGENTS.md','core/producer/continuing_plan.py','producer/node_research_v1.json','core/dashboard/board.py','tests/fixtures/run.py','tools/check_repository_budget.py','.github/workflows/entry-contract.yml','requirements.txt'):
   with self.subTest(path=p):self.assertEqual(g.path_tier(p),'ci_only')
  self.put('core/producer/continuing_plan.py','inert=1\n');self.put('SOP.md','rules\n');self.commit()
  result=self.checked();self.assertEqual(result['state'],'CI_ONLY_VERIFIED');self.assertIsNone(result['model']);self.assertFalse(result['native_review_required'])
 def test_hub_execution_account_keys_and_mixed_candidate_keep_highest_trigger(self):
  for p in ('executor/intake_v1.py','executor/account_gate.py','runtime/hub/api.py','deploy/release.json','producer/contract_v1.py','core/producer/pair_context_v1.py','tools/pairing_key_rotate.py','tools/account_restore.py'):
   with self.subTest(path=p):self.assertEqual(g.path_tier(p),'high')
  self.put('SOP.md','inert rules\n');self.put('executor/intake_v1.py','inert=1\n');h=self.commit()
  self.assertEqual(g.classify_changes(self.repo,self.base,h)['risk'],'high')
  with self.assertRaises(FileNotFoundError):self.checked()
 def test_actual_ci_only_cli_needs_no_receipt_but_fixed_checker_and_clean_source(self):
  self.put('core/producer/continuing_plan.py','inert=1\n');h=self.commit()
  argv=[sys.executable,'-I','-B','-S',g.__file__,'verify-tiers','--repo',str(self.repo),'--head',h,'--expected-base',self.base,'--trusted-checker-sha256',self.pin]
  env=dict(os.environ,R55_TEST_AUTHORIZED_HEAD='')
  r=subprocess.run(argv,capture_output=True,env=env);self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertEqual(json.loads(r.stdout)['state'],'CI_ONLY_VERIFIED')
  r=subprocess.run(argv[:-1]+['0'*64],capture_output=True,env=env);self.assertNotEqual(r.returncode,0)
  self.put('README.md','dirty\n')
  with self.assertRaisesRegex(g.Refused,'DIRTY_TRACKED'):self.checked()
  self.put('README.md','base\n');self.git('update-index','--assume-unchanged','README.md')
  with self.assertRaisesRegex(g.Refused,'HIDDEN_INDEX'):self.checked()
  self.git('update-index','--no-assume-unchanged','README.md');self.put('new.txt','untracked\n')
  with self.assertRaisesRegex(g.Refused,'UNTRACKED'):self.checked()
 def test_manual_second_opinion_and_explicit_high_keep_actual_model_constraints(self):
  self.put('app.py','inert=1\n');h=self.commit();directory='docs/reviews/r53/synthetic-owner-b'
  ordinary=g.snapshot(self.repo,self.base,h,directory,'ordinary',render_format='v2',review_tiers=True)
  high=g.snapshot(self.repo,self.base,h,directory,'high',render_format='v2',review_tiers=True)
  self.assertEqual(ordinary['risk'],'ordinary');self.assertEqual(g.MODELS[ordinary['risk']],('claude-sonnet-5-5','medium'))
  self.assertEqual(high['risk'],'high');self.assertEqual(g.MODELS[high['risk']],('claude-opus-5-5','high'))
 def test_deletion_does_not_create_review_debt_or_new_archive(self):
  self.put('runtime/worker/retired.py','inert=1\n');self.put('docs/VERSION_RELATIONSHIP.md','obsolete\n');self.base=self.commit()
  (self.repo/'runtime/worker/retired.py').unlink();(self.repo/'docs/VERSION_RELATIONSHIP.md').unlink();self.commit()
  self.assertEqual(self.checked()['state'],'CI_ONLY_VERIFIED');self.assertFalse((self.repo/'docs/archive').exists())
 def test_casefold_head_collisions_still_refuse_before_scope_decision(self):
  self.put('docs/Report.md','original\n');self.base=self.commit()
  oid=subprocess.check_output(['git','-C',str(self.repo),'hash-object','-w','--stdin'],input=b'inert\n').decode().strip()
  self.git('-c','core.ignorecase=false','update-index','--add','--cacheinfo','100644',oid,'docs/report.md')
  tree=self.git('write-tree');head=self.git('commit-tree',tree,'-p',self.base,'-m','Inert collision')
  with self.assertRaisesRegex(g.Refused,'CASEFOLD_HEAD_PATH_COLLISION'):g.classify_changes(self.repo,self.base,head)
 def test_new_marker_not_a_fake_native_receipt(self):
  self.put('executor/intake_v1.py','inert=1\n');h=self.commit()
  m=g.snapshot(self.repo,self.base,h,'docs/reviews/r53/synthetic-owner-b','ordinary',render_format='v2',review_tiers=True)
  self.assertEqual(m['risk'],'high');self.assertEqual(m['tier_policy'],g.TIER_POLICY)
  with self.assertRaises(g.Refused):g.subject_format(dict(m,tier_policy='unknown'))
if __name__=='__main__':unittest.main()
