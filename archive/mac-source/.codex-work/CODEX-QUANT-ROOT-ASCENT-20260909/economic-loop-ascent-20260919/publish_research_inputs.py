"""Publish new immutable research inputs only, without enabling or dispatching."""
import json
from pathlib import Path
from context import B,REMOTE,run,save,stage_files

inventory=json.loads((B/'research-publication-inventory.json').read_bytes())
files=[B/'integrated-package'/r['path'] for r in inventory]
files.extend([B/'program_activation.py',B/'research-publication-inventory.json',B/'research-activation-plan.json'])
save('research-stage-receipt.json',stage_files(files))
code='BASE='+repr(REMOTE)+r'''
import datetime,hashlib,importlib.util,json,os
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE)
spec=importlib.util.spec_from_file_location('io',BASE/'program_activation.py');io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
inventory=json.loads((BASE/'research-publication-inventory.json').read_bytes());out=[]
for entry in inventory:
 rel=Path(entry['path']);assert not rel.is_absolute() and '..' not in rel.parts
 assert str(rel).startswith(('11_packages/research_programs/economic-loop-btc-turnover-20260919/','11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-','11_packages/validator_metadata_bundle_v1_'))
 raw=(BASE/'integrated-package'/rel).read_bytes()
 assert len(raw)==entry['bytes'] and io.sha(raw)==entry['sha256']
 destination=R/rel
 assert not destination.is_symlink()
 existed=destination.exists()
 io.frozen(destination,raw)
 out.append(dict(entry,existed=existed,readback_sha256=io.sha(destination.read_bytes())))
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'IMMUTABLE_INPUTS_PUBLISHED_NOT_ADMITTED',
         'files':out,'registry_changed':False,'tasks_created':False,'old_artifacts_changed':False}
io.frozen(BASE/'research-input-publication.json',io.encoded(receipt))
print(json.dumps(receipt))
'''
v=run(code,120);save('research-input-publication-receipt.json',v)
print(json.dumps({'at':v['at'],'status':v['status'],'files':len(v['files']),'bytes':sum(x['bytes'] for x in v['files']),'tasks_created':False}))
