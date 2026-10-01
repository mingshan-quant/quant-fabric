"""Isolated replay and byte-exact recovery of the existing reference writer."""
import hashlib
import json
from pathlib import Path
import tempfile
import types
from context import B, save

def main():
    p=B/'pending/reference-integration'; plan=json.loads((p/'REFERENCE_PLAN.json').read_bytes())
    captured=json.loads((p/'current-cas-inputs.json').read_bytes())
    writer=captured['writer']; raw=writer['text'].encode()
    assert hashlib.sha256(raw).hexdigest()==plan['writer_sha256']
    mod=types.ModuleType('retained_index_writer_fixture')
    exec(compile(raw,'<exact-retained-index-writer>','exec'),mod.__dict__)
    before=(p/'index-before.json').read_bytes(); after=(p/'index-after.json').read_bytes()
    a,b=json.loads(before),json.loads(after)
    assert [r for r in a['entries'] if r['role']!='google_upload']==[r for r in b['entries'] if r['role']!='google_upload']
    tests=['only_google_reference_changes_C1_preserved']
    with tempfile.TemporaryDirectory(prefix='qf-index-fixture-') as directory:
        root=Path(directory); index=root/'index.json'; index.write_bytes(before)
        mod.atomic_json(index,b); assert index.read_bytes()==after;tests.append('new_reference_exact_serialization')
        mod.atomic_json(index,b);assert index.read_bytes()==after;tests.append('identical_replay_no_content_change')
        mod.atomic_json(index,a);assert index.read_bytes()==before;tests.append('restore_exact_preimage_behavior')
        assert not list(root.glob('*.tmp-*'));tests.append('no_partial_write_residue')
    result={'status':'PASS','scope':'BUILDER_ISOLATED_REFERENCE_WRITER_NOT_ACCEPTANCE',
            'tests':tests,'count':len(tests),'production_mutations':0,'google_calls':0,
            'source_sha256':plan['writer_sha256'],'before_sha256':hashlib.sha256(before).hexdigest(),
            'after_sha256':hashlib.sha256(after).hexdigest()}
    save('pending/index-behavior-tests.json',result);print(json.dumps(result))

if __name__=='__main__':main()
