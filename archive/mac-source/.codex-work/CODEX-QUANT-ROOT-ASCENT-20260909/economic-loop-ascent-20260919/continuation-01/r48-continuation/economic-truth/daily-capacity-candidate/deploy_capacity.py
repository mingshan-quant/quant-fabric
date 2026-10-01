"""One-shot guarded CAS of the existing optional report consumer; no dispatch."""
import json
from pathlib import Path
from datetime import datetime, timezone

MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'


def apply(root, bundle, io, fault=lambda stage: None):
    root=Path(root);bundle=Path(bundle)
    base=root/'04_reports'/MISSION
    code=root/'10_scripts/reporting_dimensions.py'
    index=base/'knowledge/delivery-checkpoint.json'
    plan=json.loads((bundle/'source-cas-plan.json').read_bytes())
    oldcode=(bundle/'preimage/reporting_dimensions.py').read_bytes()
    newcode=(bundle/'candidate/reporting_dimensions.py').read_bytes()
    oldindex=(bundle/'preimage/delivery-checkpoint.json').read_bytes()
    newindex=(bundle/'candidate/delivery-checkpoint.json').read_bytes()
    oldsource=(bundle/'preimage/source-reference.json').read_bytes()
    newsource=(bundle/'candidate/source-reference.json').read_bytes()
    assert io.sha(oldindex)==plan['expected_checkpoint_sha256']
    assert io.sha(oldsource)==plan['expected_source_sha256']
    assert io.sha(newindex)==plan['new_checkpoint_sha256']
    assert io.sha(newsource)==plan['new_source_sha256']
    compile(newcode,str(code),'exec')
    old=json.loads(oldindex);new=json.loads(newindex)
    assert old['schema']==new['schema']=='mission-knowledge-index/v1'
    assert old['mission']==new['mission']==MISSION
    other=lambda v:[e for e in v['entries'] if e['role']!='source_record']
    assert other(old)==other(new)
    assert [e['path'] for e in old['entries'] if e['role']=='source_record']==[plan['prior_source_path']]
    assert [e['path'] for e in new['entries'] if e['role']=='source_record']==[plan['new_source_path']]
    source_before=json.loads(oldsource);source_after=json.loads(newsource)
    spec=source_after.pop('frozen_capacity')
    assert source_after==source_before,'source_claims_or_timestamp_changed'
    assert spec['schema']=='frozen_capacity_reference_v1'
    for selector in spec['fields'].values():io.checked(root,selector['source'])
    dest=base/plan['new_source_path'];prior=base/plan['prior_source_path']
    for path in (dest,prior):
        assert path.resolve().is_relative_to(base.resolve()) and not path.is_symlink()
    with io.lock(base/'knowledge/runtime/delivery-checkpoint.lock'):
        assert prior.read_bytes()==oldsource,'source_CAS_conflict'
        assert code.read_bytes() in (oldcode,newcode),'code_CAS_conflict'
        assert index.read_bytes() in (oldindex,newindex),'index_CAS_conflict'
        io.frozen(bundle/'deployment-preimage/reporting_dimensions.py',oldcode)
        io.frozen(bundle/'deployment-preimage/delivery-checkpoint.json',oldindex)
        io.frozen(bundle/'deployment-preimage/source-reference.json',oldsource)
        io.frozen(dest,newsource)
        try:
            if code.read_bytes()==oldcode:io.replace_checked(code,oldcode,newcode)
            fault('code')
            if index.read_bytes()==oldindex:io.replace_checked(index,oldindex,newindex)
            fault('index')
            assert code.read_bytes()==newcode and index.read_bytes()==newindex
            assert prior.read_bytes()==oldsource and dest.read_bytes()==newsource
        except Exception:
            if index.read_bytes()==newindex:io.replace_checked(index,newindex,oldindex)
            if code.read_bytes()==newcode:io.replace_checked(code,newcode,oldcode)
            raise
        result={'at':datetime.now(timezone.utc).isoformat(),'status':'DEPLOYED_NOT_INDEPENDENTLY_ACCEPTED',
            'code':{'path':str(code),'before_sha256':io.sha(oldcode),'sha256':io.sha(newcode)},
            'checkpoint':{'path':str(index),'before_sha256':io.sha(oldindex),'sha256':io.sha(newindex)},
            'source':{'path':str(dest),'sha256':io.sha(newsource),'claims_at':source_before['at']},
            'other_roles_unchanged':True,'old_source_retained':True,'registry_writes':False,'research_writes':False,
            'frozen_daily_writes':False,'qq_sent':False}
        path=bundle/'deployment-receipt.json'
        if path.exists():return dict(json.loads(path.read_bytes()),replay=True)
        io.frozen(path,io.encoded(result))
        return result
