"""Pure metadata/source analysis; never opens Provider reasoning or constructs SDK."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
BOUND = B100/'cost-r6-mature-controls/bound-main-actual-r1'
RUNTIME = B100/'cloud-cost-review-r6/runtime'
RECEIPT_SHA = '73c48c1ca44d47b100c795b0b213e4aff8cd7e1329566385b7f4172c9dd7140d'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def literal(source, name):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id==name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def main():
    receipt_path = B100/'cost-r6-mature-controls/MAIN_NATIVE_RESULT_20261010.json'
    raw = receipt_path.read_bytes()
    assert len(raw)==9087 and digest(raw)==RECEIPT_SHA
    receipt = json.loads(raw)
    usage = receipt['provider']['usage']
    assert usage['prompt_tokens']==usage['prompt_cache_hit_tokens']+usage['prompt_cache_miss_tokens']
    assert usage['total_tokens']==usage['prompt_tokens']+usage['completion_tokens']
    assert usage['completion_tokens']==usage['completion_tokens_details']['reasoning_tokens']==16384
    assert receipt['provider']['choices'][0]['content_bytes']==0
    scope = json.loads((BOUND/'r6-mature-review-scope.json').read_bytes())
    rows = []
    for name, ref in scope['modules'].items():
        body = (BOUND/ref['file']).read_bytes()
        assert digest(body)==ref['sha256']
        imports = sorted({n.module for n in ast.walk(ast.parse(body))
                          if isinstance(n, ast.ImportFrom) and n.module
                          and n.module.startswith(('research_', 'qf_'))})
        rows.append(dict(name=name, bytes=len(body), sha256=digest(body), local_imports=imports))
    sizes = {row['name']:row['bytes'] for row in rows}
    parent = ['research_development_supply.parent-r4.py','research_development_publication.py']
    cashflow = ['qf_research_cashflow.py','qf_native_execution_contract.py']
    first = ['research_development_supply.py','research_material_projection.py','research_supply_migration.py']
    request = (BOUND/'r6-mature-request.PREVIEW.md').read_bytes()
    prefix = len(request)-sum(sizes.values())
    # These are byte-accounting comparisons, NOT newly prepared valid requests.
    comparisons = {name:{'direct_sources':names,'direct_source_bytes':sum(sizes[n] for n in names),
        'same_old_non_source_bytes_counterfactual':prefix+sum(sizes[n] for n in names),
        'not_a_request_or_complete_dependency_closure':True}
        for name,names in [('parent',parent),('cashflow',cashflow),('mature_union',parent+cashflow),('first_only',first)]}
    rt = []
    for name in ('cost_review_scope.py','native_governance_shared.py','shared_peak_send.py',
                 'sdk_once_policy.py','task_authority.py','task_ledger.py'):
        body = (RUNTIME/name).read_bytes()
        rt.append(dict(name=name,sha256=digest(body),bytes=len(body)))
    report = {'status':'DIAGNOSIS_NOT_AUTHORIZATION','receipt_sha256':RECEIPT_SHA,
        'provider_usage':usage,'finish_reason':receipt['provider']['choices'][0]['finish_reason'],
        'provider_final_bytes':0,'sdk_final_response_bytes':receipt['sdk']['final_response_bytes'],
        'sdk_final_is_not_a_decision':True,'wire':receipt['wire'],
        'request_preview_bytes':len(request),'request_preview_sha256':digest(request),
        'seven_source_bytes':sum(sizes.values()),'other_request_bytes':prefix,
        'source_rows':rows,'comparisons':comparisons,'runtime_pins':rt,
        'retained_new_risk_micro_cny':2228224,'retained_total_risk_micro_cny':6619136,
        'read_private_reasoning':False,'Provider_calls':0,'Hub_calls':0,'signed':False,
        'old_stage_not_reusable':True,'usage_is_not_a_bill':True}
    with (HERE/'ANALYSIS.json').open('x') as out:
        json.dump(report,out,indent=2);out.write('\n')
    print(json.dumps({'bytes':len(request),'source_bytes':sum(sizes.values()),
        'comparisons':comparisons,'usage_checks':'PASS'}))


if __name__=='__main__':
    main()
