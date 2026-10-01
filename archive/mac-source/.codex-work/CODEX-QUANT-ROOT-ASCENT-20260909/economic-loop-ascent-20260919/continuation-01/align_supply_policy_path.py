"""Publish identical policy bytes at the existing reader's contract location."""
import json
from context import REMOTE,run,save
result=run('BASE='+repr(REMOTE)+r'''
import datetime,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE)
s=importlib.util.spec_from_file_location('io',BASE.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
sys.path.insert(0,str(R/'10_scripts'))
import reporting_snapshot as report
from research_development_supply_contract import digest
reg=R/'09_configs/research_programs_v1.json';source=BASE/'supply-inputs/policy.json'
raw=source.read_bytes();policy=json.loads(raw)
target=R/'11_packages/research_supply'/policy['policy_id']/'policy.json'
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
    before=reg.read_bytes();value=json.loads(before);ref=value['development_supply']
    assert ref=={'enabled':True,'path':str(source.relative_to(R)),'sha256':io.sha(raw)}
    observed=datetime.datetime.now(datetime.timezone.utc);prior=report.read_research_supply(R,observed)
    io.frozen(target,raw)
    value['development_supply']={**ref,'path':str(target.relative_to(R))};after=io.encoded(value)
    outdir=BASE/'supply-policy-path-correction';outdir.mkdir(exist_ok=True)
    io.frozen(outdir/'registry.preimage.json',before);io.frozen(outdir/'registry.successor.json',after)
    io.replace_checked(reg,before,after)
    try:
        current=report.read_research_supply(R,observed)
        assert current[1]['status']=='READ',current
        assert current[0]['policy_sha256']==digest(policy)
        result={'at':observed.isoformat(),'old_view':prior,'new_view':current,
                'policy_file_sha256':io.sha(raw),'policy_canonical_identity_sha256':digest(policy),
                'policy_semantics_changed':False,'task_identity_changed':False,
                'registry_before_sha256':io.sha(before),'registry_after_sha256':io.sha(after),
                'custody_source':str(source),'authoritative_policy':str(target),'new_task_write':False}
        io.frozen(outdir/'receipt.json',io.encoded(result))
    except BaseException:io.replace_checked(reg,after,before);raise
print(json.dumps(result))
''',90)
save('supply-policy-path-correction.json',result);print(json.dumps(result))
