"""Replay only the installed Worker's pre-I/O guard, never its model or task path."""
import ast
import copy
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
source=B.parent/'research/claim-no-result-20260911/worker-v111/local_worker_client.py'
expected='c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51'
assert hashlib.sha256(source.read_bytes()).hexdigest()==expected
tree=ast.parse(source.read_text())
function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_blind_hypothesis')
body=[]
for statement in function.body:
    if isinstance(statement,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='request' for t in statement.targets):
        break
    body.append(statement)
else:
    raise AssertionError('IO_BOUNDARY_NOT_FOUND')
function.body=body+[ast.Return(value=ast.Constant(value='PRE_IO_GUARD_CROSSED_NOT_EXECUTED'))]
module=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
context={}
exec(compile(module,str(source)+'#pre-io-only','exec'),context)
class Sink:
    def _finalize_light_evidence(self,task,kind,payload,evidence_type):
        return payload

d=json.loads((B/'discovery-003.json').read_text())
tid='hermes-cross-asset-blind-hypothesis-20260912-003'
actual=d['tasks'][tid]['tasks.jsonl'][0]['record']['params']
expected_missing=d['tasks'][tid]['results.jsonl'][0]['record']['details']['missing']
cases=[]
for label,params in [('unaltered_original',actual),('empty_summary_is_not_a_fix',copy.deepcopy(actual)),('empty_operator_summary',copy.deepcopy(actual))]:
    if label=='empty_summary_is_not_a_fix':params['input_artifact']['visible_summary']={}
    if label=='empty_operator_summary':params['input_artifact']['visible_summary']={'window_event_count':1,'operators':{}}
    result=context[function.name](Sink(),tid,params)
    cases.append({'case':label,'result':result})
assert cases[0]['result']['missing']==expected_missing
assert 'input_artifact.visible_summary.window_event_count' in cases[1]['result']['missing']
assert 'input_artifact.visible_summary.operators' in cases[2]['result']['missing']
helper=B.parent/'research/claim-no-result-20260911/worker-v111/deepseek_harness_canary.py'
assert hashlib.sha256(helper.read_bytes()).hexdigest()=='90376094ea1fd09127d80dff3f6b2926730ad01a651afe2cf0e0997b1518f175'
out={'task_id':tid,'worker_source_sha256':expected,'source_scope':'Hub publication and authenticated Worker result identity; no direct Windows filesystem access',
     'tests':cases,'all_pass':True,'model_calls':0,'network_calls':0,'task_dispatches':0,
     'production_code_changed':False,'economic_evidence_delta':0,
     'direct_root_cause':'v2 market packet has no visible_summary; Worker rejects before creating the model input file',
     'adjacent_findings':{
       'allowed_operators_are_strings':all(isinstance(x,str) for x in actual['allowed_operators']),
       'helper_operator_id_set':[str(x.get('operator_id') or '') for x in actual['allowed_operators'] if isinstance(x,dict)],
       'allowed_operator_blacklist_intersection':sorted(set(actual['allowed_operators']) & set(actual['input_artifact']['observed_lineage_blacklist_mechanism_level'])),
       'interpretation':'Adding a placeholder summary alone does not establish an executable high-value research packet. Real market summary, typed operator records and legal novelty/reopen semantics require the original producer/governance contract.'}}
with (B/'contract-reproduction.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out,ensure_ascii=False,indent=2))
