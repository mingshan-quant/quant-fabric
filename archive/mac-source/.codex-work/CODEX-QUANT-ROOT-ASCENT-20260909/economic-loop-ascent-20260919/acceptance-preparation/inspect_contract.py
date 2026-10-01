"""Identity-gated READ-ONLY acceptance contract capture. No tool execution."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('batch_context', BASE.parent/'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)


def save(name, result):
    path = BASE/'evidence'/name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')


def sources(paths, name):
    result = context.run('PATHS='+repr(paths)+r'''
import base64,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 if p.stat().st_size>2*1024*1024:out['files'][rel]={'oversize':p.stat().st_size};continue
 raw=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
  'mode':oct(p.stat().st_mode&0o777),'raw_base64':base64.b64encode(raw).decode()}
print(json.dumps(out))
''', 90)
    for rel, entry in result['files'].items():
        if 'raw_base64' not in entry:
            continue
        raw = base64.b64decode(entry.pop('raw_base64'))
        assert hashlib.sha256(raw).hexdigest() == entry['sha256']
        path = BASE/'preimage'/rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            assert path.read_bytes() == raw, rel
        else:
            path.write_bytes(raw)
    save(name, result)
    print(json.dumps(result, indent=2))


def inventory():
    result = context.run(r'''
import datetime,hashlib,json,tomllib,yaml
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
p=R/'14_ledgers/canonical_delivery_registry_state.json';raw=p.read_bytes();state=json.loads(raw)
out['registry_source']={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'generated_at':state.get('generated_at')}
fields=('delivery_id','delivery_identity','manifest_path','manifest_sha256','active_root_sha256','status',
 'canonical_accepted','canonical_decision','reviewed_at','reviewed_by','acceptance_evidence_path',
 'acceptance_evidence_sha256','engineering_value_assessment_path','engineering_value_assessment_sha256',
 'p0_snapshot_sha256','p1_snapshot_sha256','p2_snapshot_sha256')
rows=state.get('deliveries',[])
accepted=sorted((d for d in rows if d.get('canonical_accepted') is True), key=lambda d:str(d.get('reviewed_at') or ''), reverse=True)
out['recent_accepted']=[{k:d.get(k) for k in fields} for d in accepted[:8]]
out['batch_rows']=[{k:d.get(k) for k in fields} for d in rows if '20260919' in str(d.get('delivery_id',''))]
out['counts']={'deliveries':len(rows),'canonical_accepted':len(accepted)}
h=R/'06_services/hermes/hermes-agent';out['active_runtime_path']=str(h.resolve())
out['active_package_version']=tomllib.loads((h/'pyproject.toml').read_text()).get('project',{}).get('version')
c=yaml.safe_load((R/'09_configs/hermes/config.yaml').read_text())
out['approvals']={k:c.get('approvals',{}).get(k) for k in ('mode','cron_mode','single_query_mode','subagent_mode')}
out['delegation']={k:c.get('delegation',{}).get(k) for k in ('subagent_auto_approve','max_iterations','timeout','max_depth')}
model=c.get('model',{})
out['model']=({k:model.get(k) for k in ('default','provider','reasoning_effort')}
 if isinstance(model,dict) else {'model_name':model})
out['tool_entry_names']={}
for rel in ['10_scripts','09_configs/hermes/tools','09_configs/hermes/plugins','09_configs/hermes/scripts']:
 p=R/rel
 if p.is_dir():out['tool_entry_names'][rel]=[x.name for x in p.iterdir() if any(s in x.name.lower() for s in ('accept','review','canonical','approval'))]
out['schema_names']=[x.name for x in (R/'09_configs/schemas').iterdir() if any(s in x.name for s in ('delivery','acceptance','manifest'))]
print(json.dumps(out))
''', 90)
    save('current-inventory.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    if sys.argv[1] == 'inventory':
        inventory()
    else:
        sources(sys.argv[2:], sys.argv[1])
