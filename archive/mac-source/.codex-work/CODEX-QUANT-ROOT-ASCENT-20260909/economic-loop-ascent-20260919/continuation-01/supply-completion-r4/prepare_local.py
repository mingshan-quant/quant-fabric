"""Read-only Hub custody and exact local test dependency copying; no deployment."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
C = B.parent


def frozen(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('local_custody_conflict:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


if __name__ == '__main__':
    spec = importlib.util.spec_from_file_location('r4_guarded_context', C / 'context.py')
    context = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(context)
    facts = context.run(r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3
root=Path('/opt/quant-fabric')
files={}
for name in ('research_development_supply.py','research_development_supply_contract.py','research_development_publication.py'):
 p=root/'10_scripts'/name;raw=p.read_bytes()
 files[name]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
registry=json.loads((root/'09_configs/research_programs_v1.json').read_bytes())
ref=registry.get('development_supply');policy={}
if ref:
 p=root/ref['path'];p.resolve().relative_to(root.resolve());raw=p.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=ref['sha256']:raise ValueError('registry_policy_identity')
 obj=json.loads(raw);policy={k:obj.get(k) for k in ('policy_id','worker_version','worker_identity','research_profile','expires_at')}
c=sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
rows=c.execute("SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.evidence_type')='deepseek_harness_attestation' ORDER BY commit_seq DESC LIMIT 4",(str(root/'14_ledgers/evidence_index.jsonl'),)).fetchall()
attest=[]
for seq,body in rows:
 idx=json.loads(body);name=idx.get('stored_as','')
 if not name or Path(name).name!=name:continue
 p=root/'03_evidence/inbox'/name;raw=p.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=idx.get('content_sha256'):raise ValueError('canonical_evidence_identity')
 obj=json.loads(raw);obj=obj.get('evidence',obj);a=obj.get('attestation') or {}
 attest.append({'commit_seq':seq,'task_id':idx.get('task_id'),'sha256':idx['content_sha256'],
  'scope':obj.get('attestation_scope'),'status_ok':obj.get('status_ok'),
  'profile_identity':a.get('profile_identity'),'effective_routing':{k:a.get(k) for k in ('selected_provider','selected_model','loaded_model','requested_model','returned_model')}})
c.close()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'registry_supply_ref':ref,'current_policy':policy,'latest_attestations':attest,'production_writes':0}))
''', 60)
    for name, ref in facts['files'].items():
        raw = ref.pop('text').encode()
        baseline = C / 'supply-repair-r3/candidate' / name
        if raw != baseline.read_bytes():
            raise ValueError('deployed_r3_changed:' + name)
        frozen(B / 'preimage' / name, raw)
        if name == 'research_development_supply.py':
            frozen(B / 'candidate' / name, raw)
    frozen(B / 'fresh-custody.json', encoded(facts))
    refs = []
    source = C / 'supply-repair-r3'
    for folder in ('candidate', 'preimage', 'dependencies', 'existing-tests', 'fixtures', 'tests'):
        for path in sorted((source / folder).rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts:
                continue
            rel = path.relative_to(source)
            frozen(B / 'baseline/r3' / rel, path.read_bytes())
            refs.append({'source': str(path), 'path': str(Path('baseline/r3') / rel),
                         'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    for name in ('qualify.py', 'fixture_inputs.py', 'postdeploy_readonly.py'):
        p = source / name
        frozen(B / 'baseline/r3' / name, p.read_bytes())
        refs.append({'source': str(p), 'path': 'baseline/r3/' + name,
                     'sha256': hashlib.sha256(p.read_bytes()).hexdigest()})
    frozen(B / 'dependency-custody.json', encoded(refs))
    extension = C / 'runtime-pin-review/isolated-runtime/node_modules/@deepseek-ai/dsh-deepseek-llm-api-extensions'
    pins = json.loads((C / 'model-completion-repair/candidate/qf_research_profile_pins.json').read_bytes())
    review = {'package': json.loads((extension / 'package.json').read_bytes()),
              'local_reviewed_files': {}, 'pinned_packages': len(pins['packages']),
              'pinned_files': sum(len(p['files']) for p in pins['packages']),
              'extension_in_runtime_pins': any(p['name'] == '@deepseek-ai/dsh-deepseek-llm-api-extensions' for p in pins['packages']),
              'windows_extension_bytes': 'NOT_OBSERVED',
              'scope': 'Local offline fixture dependency identity; not Windows parity proof',
              'worker130_required': 'NOT_ESTABLISHED'}
    for rel in ('package.json', 'lib/index.js'):
        raw = (extension / rel).read_bytes()
        frozen(B / 'evidence/extension' / rel, raw)
        review['local_reviewed_files'][rel] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    frozen(B / 'extension-pin-scope.json', encoded(review))
    print(json.dumps({'fresh_at': facts['at'], 'preimage': facts['files'], 'local_dependencies': len(refs)}))
