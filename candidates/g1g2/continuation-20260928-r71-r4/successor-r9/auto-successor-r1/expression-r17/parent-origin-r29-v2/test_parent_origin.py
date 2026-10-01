"""Narrow publication-parent contract counterexamples; no network or writes."""
import ast, copy, hashlib, json, unittest
from pathlib import Path
SOURCE=Path(__file__).with_name('research_development_publication.py')
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
class ParentOriginTests(unittest.TestCase):
 def setUp(self):
  tree=ast.parse(SOURCE.read_text())
  node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='parent_context')
  self.task={'params':{'semantic_lineage_sha256':'a'*64,'mechanism_lineage_id':'mechanism_'+'a'*20,
   'mechanism_family_lineage_sha256':'a'*64,'parent_lineage':None,'candidate_id':'source-candidate',
   'research_input_artifact':{'bundle_sha256':'d'*64}}}
  self.parent=copy.deepcopy(self.task)
  self.previous={'trials':[{'trial_id':'parent-trial','task_payload_path':'trial.json','task_payload_sha256':'f'*64}]}
  def load(path):return self.previous if str(path).endswith('program.json') else self.parent
  def checked(root,ref):return root/ref['path']
  env={'load':load,'checked':checked,'Path':Path,'digest':digest,
   'sha':lambda b:hashlib.sha256(b).hexdigest(),'encoded':lambda v:(json.dumps(v,sort_keys=True)+'\n').encode(),
   'ProposalInputError':type('ProposalInputError',(ValueError,),{})}
  exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),'exec'),env)
  self.run_parent=env['parent_context'];self.env=env
  self.request={'task':{'task_id':'idea-02'},'predecessor_program':{'path':'program.json'},
   'context':{'parent_trial':'parent-trial','parent_lineage':None,'parent_evidence_refs':[{'path':'evidence.json','sha256':'e'*64}]}}
  self.proposal={'experiment_kind':'MECHANISM','parent_lineage':None,'execution_key':'c'*64}
  self.template={'task':{'path':'/root/request/task.json','sha256':'b'*64}}
 def context_parent(self):return self.run_parent(Path('/root'),self.request,self.proposal,self.template)
 def test_parentless_referenced_task_binds_its_own_lineage(self):
  p=self.context_parent();self.assertEqual(p['parent_lineage'],'a'*64)
  self.assertEqual(p['parent_candidate_ids'],['source-candidate'])
  self.assertNotIn('research_origin',p)
 def test_grandparent_is_not_misidentified_as_current_parent(self):
  self.parent['params']['parent_lineage']='9'*64
  self.assertEqual(self.run_parent(Path('/root'),self.request,self.proposal,self.template)['parent_lineage'],'a'*64)
 def test_formula_and_source_unchanged(self):
  before=copy.deepcopy((self.proposal,self.request,self.parent))
  p=self.run_parent(Path('/root'),self.request,self.proposal,self.template)
  self.assertEqual((self.proposal,self.request,self.parent),before)
  self.assertEqual(p['semantic_lineage_sha256'],digest({'execution_semantics':'c'*64,'information_source':'d'*64,'kind':'unaccepted_development_relation'}))
 def test_nonmechanism_preserves_mechanism_and_binds_referenced_parent(self):
  self.proposal['experiment_kind']='MECHANISM_IMPROVEMENT'
  p=self.run_parent(Path('/root'),self.request,self.proposal,self.template)
  self.assertEqual(p['parent_lineage'],'a'*64);self.assertEqual(p['semantic_lineage_sha256'],'a'*64)
 def test_all_explicit_parent_kinds_agree_with_new_context(self):
  for kind in ('MECHANISM','MECHANISM_IMPROVEMENT','REPLICATION','BASELINE','EVALUATOR_CALIBRATION'):
   self.proposal['experiment_kind']=kind;self.proposal['parent_lineage']='a'*64
   self.parent['params']['parent_lineage']='9'*64
   p=self.context_parent();self.assertEqual(p['parent_lineage'],self.proposal['parent_lineage'])
 def test_supply_context_names_referenced_task_not_grandparent(self):
  source=SOURCE.with_name('research_development_supply.py').read_text()
  node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='compact_context')
  assignments=[n for n in ast.walk(node)if isinstance(n,ast.Dict)]
  values=[v for n in assignments for k,v in zip(n.keys,n.values)if isinstance(k,ast.Constant)and k.value=='parent_lineage']
  self.assertCountEqual([ast.unparse(v)for v in values],['None',"parent_params['semantic_lineage_sha256']"])
 def test_parentless_declared_request_path_still_has_origin(self):
  self.request['context']['parent_trial']=None
  self.env['load']=lambda p:self.task
  p=self.run_parent(Path('/root'),self.request,self.proposal,self.template)
  self.assertIsNone(p['parent_lineage']);self.assertEqual(p['parent_candidate_ids'],[])
  self.assertEqual(p['research_origin']['kind'],'DECLARED_PARENTLESS_MECHANISM')
 def test_nonmechanism_requires_parent_when_context_empty(self):
  self.request['context']['parent_trial']=None;self.proposal['experiment_kind']='REPLICATION'
  self.env['load']=lambda p:self.task
  with self.assertRaisesRegex(ValueError,'supply_parent_required'):self.run_parent(Path('/root'),self.request,self.proposal,self.template)
 def test_ambiguous_trial_fails_closed(self):
  self.previous['trials']*=2
  with self.assertRaisesRegex(ValueError,'missing_or_ambiguous'):self.run_parent(Path('/root'),self.request,self.proposal,self.template)
 def test_missing_evidence_fails_closed(self):
  self.request['context']['parent_evidence_refs']=[]
  with self.assertRaisesRegex(ValueError,'parent_evidence_missing'):self.run_parent(Path('/root'),self.request,self.proposal,self.template)
if __name__=='__main__':unittest.main()
