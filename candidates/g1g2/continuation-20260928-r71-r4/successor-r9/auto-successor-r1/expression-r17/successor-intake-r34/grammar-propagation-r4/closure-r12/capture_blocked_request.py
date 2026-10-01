"""Capture exact prospective builder inputs, never return or dispatch a task."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34'
HERE=Path(__file__).resolve().parent
EXPECTED=BASE/'grammar-propagation-r4/closure-r12'

def module(path,pin):
    body=path.read_bytes()
    if path.resolve()!=path or len(body)>2097152 or hashlib.sha256(body).hexdigest()!=pin:
        raise ValueError('capture:module_identity')
    m=types.ModuleType('_capture_'+path.stem)
    m.__file__=str(path)
    exec(compile(body,str(path),'exec',dont_inherit=True),m.__dict__)
    return m

def save(name,value):
    body=(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()
    path=HERE/name
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(),0o600)
        stream.write(body);stream.flush();os.fsync(stream.fileno())
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(body).hexdigest(),bytes=len(body))

def main():
    if HERE!=EXPECTED or HERE.resolve()!=HERE:raise ValueError('capture:owned_actual_only')
    factory=module(BASE/'installed_sources34.py',
        'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    manifest=BASE/'grammar-propagation-r4/deployment/runtime-review/manifest.json'
    _,proof=factory.installed(ROOT,manifest,
        '62b92e9e0ec56404b1e99e8e24bc158d2ea84eec76bb30d061351c08221df644')
    adapter=module(BASE/'grammar-propagation-r4/independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py',
        '84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10')
    import research_development_supply as supply
    function=adapter.derive_observer(supply)
    original=function.__globals__['_proposal_interface']
    registry=ROOT/'09_configs/research_programs_v1.json'
    before=registry.read_bytes()
    capture=[]
    class Captured(Exception):pass
    def build(root,policy,sequence,context,observations):
        if root!=ROOT or policy['policy_id']!='economic-loop-c01-finite-governed-successor-12' or sequence!=2:
            raise ValueError('capture:exact_pending12_only')
        capture.append(save('blocked-request-inputs.actual.json',dict(
            schema_version='exact_prepaid_builder_capture_v1',root=str(root),policy=policy,
            sequence=sequence,context=context,observations=observations,source_proof=proof,
            not_task_reservation=True,not_dispatch=True)))
        try:original(policy,root).build_request(root,policy,sequence,context,observations)
        except ValueError as error:
            if str(error)!='material_projection:prompt_resource_or_utf16_bound:utf8=27140/27000:argv_utf16=30381/30000':
                raise
            capture.append(save('blocked-request-failure.actual.json',dict(
                error=str(error),stage='BEFORE_REQUEST_RESERVATION',paid_calls=0,
                manual_dispatch=False,captured_inputs=capture[0])))
        else:raise ValueError('capture:original_failure_changed')
        raise Captured()
    # Only an owned observer copy is instrumented. The installed interface and
    # verified supply module remain untouched; no returned task can be reserved.
    tree=ast.parse((ROOT/'10_scripts/research_development_supply.py').read_bytes())
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='observer_candidate']
    if len(functions)!=1:raise ValueError('capture:unique_original_observer')
    derived=copy.deepcopy(functions[0])
    assignments=[n for n in ast.walk(derived) if isinstance(n,ast.Assign)
        and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
        and n.targets[0].id=='build_request']
    expected=ast.parse('_proposal_interface(policy, root).build_request',mode='eval').body
    if len(assignments)!=1 or ast.dump(assignments[0].value)!=ast.dump(expected):
        raise ValueError('capture:exact_original_builder_assignment')
    assignments[0].value=ast.copy_location(ast.Name(id='_capture_build_request',ctx=ast.Load()),assignments[0].value)
    negatives=[n for n in ast.walk(derived) if isinstance(n,ast.Assign)
        and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='format_negative']
    if len(negatives)!=1:raise ValueError('capture:negative_assignment')
    negatives[0].value=ast.copy_location(ast.parse(
        "bool(planning) and planning[-1].get('decision',{}).get('status')=='ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'",
        mode='eval').body,negatives[0].value)
    derived.name='capture_observer'
    namespace=dict(function.__globals__,_capture_build_request=build)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[derived],type_ignores=[])),
        str(Path(__file__).resolve()),'exec',dont_inherit=True),namespace)
    function=namespace['capture_observer']
    try:function(ROOT)
    except Captured:pass
    else:raise ValueError('capture:no_exact_builder_call')
    factory.recheck(ROOT,proof)
    if registry.read_bytes()!=before:raise ValueError('capture:registry_changed')
    if (ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/requests/002/request.json').exists():
        raise ValueError('capture:unexpected_request_reserved')
    print(json.dumps(dict(capture=capture,source_rechecked=True,production_mutation=False,paid_calls=0)))

if __name__=='__main__':main()
