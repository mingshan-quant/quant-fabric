
import ast,copy,hashlib,importlib.util,json,math,re,sys,types
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pandas as pd
E=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17")
G=E/'successor-intake-r34/grammar-propagation-r4'
D=G/'deployment'
P=E/'successor-intake-r34/remaining-review-r3/economic-loop-c01-finite-governed-successor-11'
sha=lambda b:hashlib.sha256(b).hexdigest()
canonical=lambda v:json.dumps(v,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
pins=json.loads((D/'review/manifest.json').read_bytes())['consumer_migration_scope']['replacement_source_pins']
def load(name,path):
    assert sha(path.read_bytes())==pins[name+'.py'],name
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module
qpath=G/'request002/request.json';epath=G/'worker-proposal002-evidence.json'
assert sha(qpath.read_bytes())=='d06569251e19a073f36018b4c66c65ea7bd2bba5a6894b4227e47417504097b1'
assert sha(epath.read_bytes())=='89ce7696d0439580ebfc297303b2ad2751c231aadfa2a46648260ee73c696f91'
q=json.loads(qpath.read_bytes());ev=json.loads(epath.read_bytes())
model=ev['model_response'];original=copy.deepcopy(model)
dslpath=G/'active-dsl-readback.py'
dsl=load('deterministic_hypothesis_dsl',dslpath)
projection=load('research_material_projection',E/'candidate/10_scripts/research_material_projection.py')
policy=json.loads((P/'policy.json').read_bytes())
ec=model['freqtrade_followup']['execution_contract']
expected=set('mechanism_class hypothesis directional_bias abstain evidence_used uncertainty falsifiers data_limitations freqtrade_followup challenge_nonce input_request_sha256 non_fixture_guard'.split())
assert set(model)==expected and len(model)==12 and model['abstain'] is False
assert model['challenge_nonce']==q['task']['params']['challenge_nonce']
transport=projection.request_transport_proof(q['task'])
assert transport['input_sha256']==model['input_request_sha256']==ev['input_request_sha256']
assert transport['prompt_sha256']==ev['research_artifact']['run']['profile_proof']['prompt_sha256']
assert ev['input_artifact']==q['task']['params']['input_artifact']
assert ev['usage']['total_tokens']==11174 and ev['research_artifact']['run']['returncode']==0
print('request/response12keys/nonce/exact artifact/transport hashes/recorded rc0+11174: PASS')
def require(ok,reason):
    if not ok:raise ValueError('EXPLICIT_LOCAL_PRIMITIVE:'+reason)
def functions(path,names,namespace):
    tree=ast.parse(path.read_bytes(),filename=str(path))
    body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in body}==set(names)
    exec(compile(ast.Module(body=body,type_ignores=[]),str(path),'exec'),namespace)
mpath=E/'candidate/10_scripts/research_development_materializer.py'
assert sha(mpath.read_bytes())==pins[mpath.name]
ns={'copy':copy,'math':math,'ast':ast,'re':re,'datetime':datetime,'timezone':timezone,'require':require}
functions(mpath,['keys','integer','number','_validate_dsl'],ns)
materializer=types.ModuleType('research_development_materializer')
materializer._validate_dsl=ns['_validate_dsl']
sys.modules['research_development_materializer']=materializer
iface=G/'candidate/10_scripts/research_proposal_interface.py'
assert sha(iface.read_bytes())==pins[iface.name]
scope={'require':require}
functions(iface,['strict_validate','validate_received'],scope)
# Authority/custody loader deliberately NOT invoked: only isolated pure rejection.
scope['verify_interface']=lambda *args:None
scope['validator_inputs']=lambda *args:(dsl,{}, {},policy['risk_limits'])
scope['FOLLOWUP_FIELDS']=set('execution_contract experiment_kind fresh_reason parent_lineage information_source mechanism_relation'.split())
errors={}
for label,call in [
    ('compiler',lambda:dsl.validate_execution_contract(ec)),
    ('original_strict_validate',lambda:scope['strict_validate'](ec,dsl,{}, {},policy['risk_limits'])),
    ('validate_received_auth_stub',lambda:scope['validate_received'](None,policy,q,model))]:
    try:
        call();raise AssertionError('unexpected acceptance:'+label)
    except dsl.ContractError as err:
        assert str(err)=='feature_basis.transform_0.feature_not_prior:m'
        errors[label]=str(err)
print('three unchanged contract validation entries:',json.dumps(errors,sort_keys=True))
# Copy ONLY exact original generated method ASTs; no contract reordering/render.
tree=ast.parse(dslpath.read_bytes())
render=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='render_strategy_source')
literal=next(n.value.value for n in render.body if isinstance(n,ast.Assign)
    and any(isinstance(t,ast.Name) and t.id=='source' for t in n.targets))
klass=next(n for n in ast.parse(literal.replace('__INFORMATIVE_METHODS__', '')).body if isinstance(n,ast.ClassDef))
methods=[copy.deepcopy(n) for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in {'_transform','_condition'}]
methodclass=ast.ClassDef(name='ReadOnlyOriginalMethods',bases=[],keywords=[],body=methods,decorator_list=[])
unit=ast.fix_missing_locations(ast.Module(body=[methodclass],type_ignores=[]))
gns={'np':np,'pd':pd,'DataFrame':pd.DataFrame}
exec(compile(unit,'<exact-pinned-renderer-method-AST>','exec'),gns)
obj=gns['ReadOnlyOriginalMethods']()
values=[-3.,-2.,-1.,0.,1.,2.,3.,float('nan'),float('inf'),float('-inf')]
frame=pd.DataFrame({'zbasis':values})
longfeature=next(f for f in ec['features'] if f['name']=='zbase_long')
shortfeature=next(f for f in ec['features'] if f['name']=='zbase_short')
assert longfeature['source']=={'feature':'zbasis','kind':'feature'}
assert longfeature['transforms']==[{'op':'multiply','value':-1}]
assert shortfeature['source']=={'feature':'zbasis','kind':'feature'} and shortfeature['transforms']==[]
frame['zbase_long']=obj._transform(frame,frame['zbasis'],longfeature['transforms'][0])
frame['zbase_short']=frame['zbasis']
longs=obj._condition(frame,ec['signals']['enter_long'])
shorts=obj._condition(frame,ec['signals']['enter_short'])
assert not longs.any()
assert shorts.tolist()==[False,False,False,False,False,True,True,False,False,False]
assert model==original
assert sha(epath.read_bytes())=='89ce7696d0439580ebfc297303b2ad2751c231aadfa2a46648260ee73c696f91'
result={'schema':'readonly_proposal002_local_validation_v1',
'inputs':{'request':sha(qpath.read_bytes()),'evidence':sha(epath.read_bytes()),'compiler':sha(dslpath.read_bytes()),
'materializer':sha(mpath.read_bytes()),'interface':sha(iface.read_bytes())},
'authority_stub':'verify_interface=noop;validator_inputs=(hash-verified DSL,empty params,empty manifest,original risk_limits);no authority or positive acceptance established; rejection occurs before params/manifest access',
'validation_errors':errors,'long_finite_constraints':'zbasis<=-2 AND zbasis>=1; empty intersection',
'synthetic_values':['-3','-2','-1','0','1','2','3','NaN','+Inf','-Inf'],
'long_flags':longs.tolist(),'short_flags':shorts.tolist(),
'model_contract_unchanged':True,'log_operator_present':any(t['op']=='log' for f in ec['features'] for t in f.get('transforms',[])),
'recorded_model_returncode':0,'recorded_total_tokens':11174,
'admission':'REJECT_BY_EXACT_CURRENT_COMPILER','economic_evidence':'NONE_FROM_THIS_REVIEW',
'production_observer_decision':'NOT_READ_PENDING'}
print('RAW_RESULT='+canonical(result).decode())
print('RAW_RESULT_CANONICAL_SHA256='+sha(canonical(result)))
