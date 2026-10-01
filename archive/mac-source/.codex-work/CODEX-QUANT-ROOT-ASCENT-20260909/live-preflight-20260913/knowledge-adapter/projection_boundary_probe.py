"""Read only the active registry-bound program and failing selector predicates."""
import json
import sys

sys.dont_write_bytecode = True
import publish_knowledge as p


def main():
    code = r'''
from pathlib import Path
import datetime,hashlib,json,re
R=Path('/opt/quant-fabric');M='CODEX-QUANT-ROOT-ASCENT-20260909'
registry=R/'09_configs/research_programs_v1.json'
assert registry.stat().st_size<=65536
raw=registry.read_bytes();reg=json.loads(raw)
rows=[r for r in reg['programs'] if r['enabled']]
assert len(rows)==1
ref=rows[0];name=ref['path']
match=re.fullmatch(r'11_packages/research_programs/([a-z0-9][a-z0-9_-]{0,95})/program\.json',name)
assert match
path=R/name
assert path.resolve()==path and path.is_file() and path.stat().st_size<=1048576
body=path.read_bytes();obj=json.loads(body);digest=hashlib.sha256(body).hexdigest()
assert digest==ref['sha256']
fields={k:obj.get(k) for k in ('program_id','owner_contract','schema_version','sample_class','research_only','no_real_funds','no_automatic_promotion','expires_at')}
checks={'program_id_equals_directory_basename':obj.get('program_id')==match.group(1),
 'program_id_is_bounded_identifier':isinstance(obj.get('program_id'),str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,95}',obj['program_id']) is not None,
 'owner_contract':obj.get('owner_contract')==M,
 'schema_version':obj.get('schema_version')=='governed_research_program_v1',
 'sample_class':obj.get('sample_class')=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
 **{k:obj.get(k) is True for k in ('research_only','no_real_funds','no_automatic_promotion')}}
controller=R/'10_scripts/research_program_controller.py'
assert controller.stat().st_size<=131072
source=controller.read_bytes();lines=source.decode().splitlines()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'registry':{'path':str(registry),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'record':reg},
 'program':{'path':str(path),'sha256':digest,'bytes':len(body),'fields':fields,'directory_id':match.group(1)},
 'observer_line268_predicates':checks,
 'controller':{'path':str(controller),'sha256':hashlib.sha256(source).hexdigest(),
               'identity_validation_lines':[{'line':i+1,'text':line} for i,line in enumerate(lines) if 49<=i<=100]},
 'registry_unchanged':hashlib.sha256(registry.read_bytes()).hexdigest()==hashlib.sha256(raw).hexdigest(),
 'program_unchanged':hashlib.sha256(path.read_bytes()).hexdigest()==digest,
 'Hub_writes':0,'economic_operations':0}
print(json.dumps(out))
'''
    result = p.transport().run(code, 35)
    name = "projection-boundary-" + p.k.sha(p.k.encode(result)) + ".json"
    dest = p.save(name, result)
    print(json.dumps(dict(result, receipt=str(dest))))


if __name__ == "__main__":
    main()
