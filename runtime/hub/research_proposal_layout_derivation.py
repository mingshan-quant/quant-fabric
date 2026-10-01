"""Opt-in, bounded DAG layout derivation; never replace the original proposal."""
import copy
import hashlib
import json

SCHEMA='proposal_feature_layout_derivation_v1'
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def derive(contract):
    if not isinstance(contract,dict) or contract.get('schema_version')!='deterministic_hypothesis_dsl_v3':
        raise ValueError('layout:explicit_v3_only')
    original=copy.deepcopy(contract);digest(original)
    rows=original.get('features')
    if not isinstance(rows,list) or not 1<=len(rows)<=16:
        raise ValueError('layout:bounded_features')
    by_name={}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('name'),str) or row['name'] in by_name:
            raise ValueError('layout:duplicate_or_invalid_feature')
        by_name[row['name']]=row
    dependencies={}
    for name,row in by_name.items():
        source=row.get('source')
        transforms=row.get('transforms')
        if not isinstance(source,dict) or not isinstance(transforms,list) or len(transforms)>16:
            raise ValueError('layout:malformed_feature')
        deps=set()
        if source.get('kind')=='feature':
            if not isinstance(source.get('feature'),str):raise ValueError('layout:invalid_dependency')
            deps.add(source['feature'])
        for item in transforms:
            if not isinstance(item,dict):raise ValueError('layout:invalid_transform')
            if 'feature' in item:
                if not isinstance(item['feature'],str):raise ValueError('layout:invalid_operand')
                deps.add(item['feature'])
        if not deps<=by_name.keys():raise ValueError('layout:unknown_dependency')
        dependencies[name]=deps
    pending=list(by_name);order=[]
    while pending:
        ready=[name for name in pending if dependencies[name]<=set(order)]
        if not ready:raise ValueError('layout:cyclic_dependency')
        # Preserve the producer's ordering whenever no dependency requires movement.
        name=ready[0];order.append(name);pending.remove(name)
    result=copy.deepcopy(original);result['features']=[copy.deepcopy(by_name[name])for name in order]
    original_rest={k:v for k,v in original.items()if k!='features'}
    result_rest={k:v for k,v in result.items()if k!='features'}
    if original_rest!=result_rest or {r['name']:r for r in original['features']}!={r['name']:r for r in result['features']}:
        raise ValueError('layout:semantic_mutation')
    receipt=dict(schema_version=SCHEMA,raw_contract_sha256=digest(original),derived_contract_sha256=digest(result),
        original_order=list(by_name),derived_order=order,changed=order!=list(by_name),
        permitted_change='FEATURE_DECLARATION_ORDER_ONLY',formula_changed=False,
        data_time_or_lag_changed=False,costs_or_risk_changed=False,automatic_dispatch=False,
        original_rejection_superseded=False,production_adapter_enabled=False)
    return result,receipt
