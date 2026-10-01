"""Collect a genuine existing signature and Registry event; never sign."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent

def raw(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('acceptance:bounded_physical_file')
    return path.read_bytes()

def ref(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(raw(path)).hexdigest()}

def freeze(path, value):
    data = (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2)+'\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if raw(path) != data: raise ValueError('acceptance:immutable_conflict')
    else:
        with path.open('xb') as stream: stream.write(data)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--signature', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args=parser.parse_args()
    sig=json.loads(raw(args.signature)); sig_ref=ref(args.signature)
    rows=[]
    with (ROOT/'14_ledgers/canonical_delivery_registry.jsonl').open('rb') as stream:
        while True:
            line=stream.readline(262145)
            if not line: break
            if len(line)>262144 or stream.tell()>268435456:
                raise ValueError('acceptance:registry_lookup_bound')
            if not line.strip(): continue
            event=json.loads(line)
            if (event.get('acceptance_evidence_path')==str(args.signature)
                    and event.get('acceptance_evidence_sha256')==sig_ref['sha256']):
                rows.append(event)
    if not rows: raise ValueError('acceptance:no_actual_registry_consumption')
    row=rows[-1]
    import types
    identity_path=HERE.parent/'finite-migration-r13/receiver-compat/receiver_identity21.py'
    code=raw(identity_path)
    if hashlib.sha256(code).hexdigest()!='f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70':
        raise ValueError('acceptance:retained_identity_changed')
    identity=types.ModuleType('retained_acceptance_identity21');identity.__file__=str(identity_path)
    exec(compile(code,str(identity_path),'exec',dont_inherit=True),identity.__dict__)
    release=identity.release(ROOT,ROOT/identity.RELEASE,identity.RELEASE_SHA)
    registry=identity.authority_registry(ROOT,release)
    h,Q=identity.original(ROOT)
    signature,encoded_event=Q._accepted(h,registry,ROOT,Path(sig['manifest_path']),args.signature,row['event_id'])
    if signature!=sig_ref or json.loads(encoded_event)!=row:
        raise ValueError('acceptance:original_verifier_mismatch')
    freeze(args.output/'registry-readback.json',row)
    accepted={'schema_version':'research_supply_migration_acceptance_v1',
              'signature':sig_ref,'registry_readback':ref(args.output/'registry-readback.json')}
    freeze(args.output/'actor-receipt.json',accepted)
    print(json.dumps({'accepted':ref(args.output/'actor-receipt.json'),
                      'event_id':row['event_id'],'decision':sig['decision'],
                      'independent_actor':sig['reviewed_by']},ensure_ascii=False))

if __name__=='__main__':main()
