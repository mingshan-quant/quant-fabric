"""Actual receiver function, synthetic canonical cut and temporary received bytes.

Original SQL, issuer, reviewed termination and trial selection are explicit read/
selection boundaries, NOT executed or certified. Actual native/cost replay runs.
"""
import ast
from copy import deepcopy
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
import sys,tempfile,types
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True
fixture={'__file__':str(HERE/'verification/test_received.py')}
exec(compile((HERE/'verification/test_received.py').read_text().split('cases=[]',1)[0],'own_fixture','exec'),fixture)
h,t,ev,doc_raw,raw,task,params,program=(fixture[k] for k in ('h','t','ev','doc_raw','raw','task','params','program'))
spec=importlib.util.spec_from_file_location('_own_received_economic',HERE/'forward_run/development_economic_interpretation.py');economic=importlib.util.module_from_spec(spec);spec.loader.exec_module(economic)
source=(HERE/'forward_run/research_program_controller.py').read_bytes();tree=ast.parse(source)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {'_program_runtime','evidence_outcome','source_candidate_evidence_outcome'}]
module=ast.Module(body=nodes,type_ignores=[]);ast.fix_missing_locations(module)
review=types.ModuleType('research_program_review');review.reviewed_termination=lambda *a,**k:None;sys.modules['research_program_review']=review
cases=[]
def check(name,ok):assert ok,name;cases.append({'name':name,'status':'PASS'})
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory);inbox=root/'03_evidence/inbox';inbox.mkdir(parents=True)
 (inbox/'capsule.zip').write_bytes(raw);(inbox/'result.json').write_bytes(doc_raw)
 src=fixture['index']('capsule.zip',raw,h.TYPE,11);row=fixture['index']('result.json',doc_raw,'freqtrade_min_backtest',12)
 selected={}
 def select(prog,tasks,outcomes,now,failures):selected.update(outcomes);return {'status':'SYNTHETIC_SELECTION_BOUNDARY_NO_AUTHORITY'}
 env={'ROOT':root,'canonical_program_rows':lambda *a,**kw:([task],[src,row]),'compatibility_parent':lambda *a:None,
      'development_scope':economic.development_scope,'Path':Path,'resolve':lambda path,root:root/path,
      'file_sha':lambda p:h.sha(p.read_bytes()),'load':lambda p:json.loads(p.read_bytes()),'digest':h.digest,
      'pre_execution_transport_failure':lambda ev:False,'pre_execution_local_materialization_failure':lambda ev:False,
      'legacy_indicator_failure':lambda raw:False,'validated_cashflow':economic.validated_cashflow,
      'branch_class':economic.cashflow_branch,'interpretation':economic.interpretation,'select_trial':select,
      'datetime':datetime,'timezone':timezone}
 exec(compile(module,'actual_forward_controller_receiver','exec'),env)
 result,refs=env['_program_runtime'](program,root)
 check('actual_receiver_calls_bound_capsule_then_outcome',selected['t1']['schema']=='cashflow_evidence_v2' and selected['t1']['valid'] is True)
 check('actual_receiver_custody_reference_retained',refs['t1']['native_execution_conformance']['hub_recomputed'] is True)
 check('large_cash_not_duplicated_in_native_reference','cashflow' not in refs['t1']['native_execution_conformance']['report'] and 'structured' not in refs['t1']['native_execution_conformance'])
 check('formal_economic_and_OOS_gates_not_self_signed',refs['t1']['development_interpretation']['formal_acceptance'] is False and refs['t1']['development_interpretation']['oos_promotion_eligible'] is False)
 check('received_document_never_rewritten',(inbox/'result.json').read_bytes()==doc_raw and 'trade_cashflow_evidence' not in json.loads(doc_raw)['structured_backtest_result'])
 check('schema_only_candidate_remains_closed',env['evidence_outcome'](ev,params) is None)
 # Remove canonical binary receipt: a producer body/digest is insufficient.
 env['canonical_program_rows']=lambda *a,**kw:([task],[row]);selected.clear()
 try:env['_program_runtime'](program,root)
 except ValueError as error:check('missing_capsule_fails_before_select',str(error)=='ft9_received_r1:SOURCE_RECEIPT_MISSING' and not selected)
 else:raise AssertionError('missing source unexpectedly consumed')
 # No initial or later FT9 read may route through legacy unbounded hash.
 env['canonical_program_rows']=lambda *a,**kw:([task],[row]);selected.clear()
 large=b' '* (h.MAX_DOCUMENT+1);(inbox/'result.json').write_bytes(large)
 old_size,old_hash=row['size_bytes'],row['content_sha256'];row['size_bytes']=len(large);row['content_sha256']=h.sha(large)
 env['file_sha']=lambda p:(_ for _ in ()).throw(AssertionError('unbounded original hash reached'))
 try:env['_program_runtime'](program,root)
 except ValueError as error:check('FT9_document_bound_precedes_first_legacy_hash',str(error)=='ft9_received_r1:FILE_BOUND' and not selected)
 else:raise AssertionError('oversized result accepted')
 (inbox/'result.json').write_bytes(doc_raw);row['size_bytes'],row['content_sha256']=old_size,old_hash
 recovery=types.ModuleType('normal_run_recovered_consumer');recovery.eligible=lambda *a:False;recovery.recovered_outcome=lambda *a:None;sys.modules[recovery.__name__]=recovery
 legacy_task=deepcopy(task);legacy_task['params']['freqtrade_version']='2026.8';hash_calls=[]
 env['file_sha']=lambda p:(hash_calls.append(str(p)),h.sha(p.read_bytes()))[1]
 env['canonical_program_rows']=lambda *a,**kw:([legacy_task],[row]);selected.clear()
 env['_program_runtime'](program,root)
 check('legacy_path_still_uses_original_hash_and_no_v2_outcome',bool(hash_calls) and not selected)
print(json.dumps({'schema':'FT9_original_controller_received_path_fixture_r1','tests':len(cases),'cases':cases,'canonical_SQL_and_trial_selection':'explicit boundary doubles','production_calls':0,'grant_or_economic_acceptance':False},sort_keys=True))
