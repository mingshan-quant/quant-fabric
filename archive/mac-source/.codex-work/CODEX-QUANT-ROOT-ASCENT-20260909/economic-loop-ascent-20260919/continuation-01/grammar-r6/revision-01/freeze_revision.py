"""Local revision custody and model-free bounded-future evidence."""
import difflib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from snapshot import enc,freeze,sha
import test_future_transport as t


def main():
    first=HERE.parent
    old_delivery=first/'DELIVERY.json'
    assert sha(old_delivery.read_bytes())=='a38887885f52561ff3121b78eb349e9038105c232664cd69b39da8d88b3dde93'
    first_manifest=json.loads((first/'MANIFEST.json').read_bytes())
    for row in first_manifest['files']:assert sha((first/row['path']).read_bytes())==row['sha256']
    runs=[]
    for mode,flags in [('normal',[]),('optimized',['-O'])]:
        p=subprocess.run([sys.executable,'-B',*flags,'test_future_transport.py'],cwd=HERE,capture_output=True,timeout=60,
                         env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        freeze(HERE/'tests'/(mode+'.stdout.txt'),p.stdout);freeze(HERE/'tests'/(mode+'.stderr.txt'),p.stderr)
        if p.returncode or b'Ran 22 tests' not in p.stderr or not p.stderr.rstrip().endswith(b'OK'):
            raise ValueError(p.stderr.decode())
        runs.append({'mode':mode,'tests':22,'exit_code':0,'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)})
    policy,observations,contexts=t.contexts()
    freeze(HERE/'tests/INPUTS.json',enc({'scope':'STRUCTURAL_TRANSPORT_FIXTURES_NOT_AUTHORITY_OR_ECONOMIC_RESULTS',
                                      'policy_fixture':policy,'observations':observations,'contexts':contexts}))
    measurements={}
    for name,ctx in contexts.items():
        a,b=t.observe(t.first,ctx),t.observe(t.revised,ctx)
        task=t.revised.model_request(policy,2,ctx,observations)
        freeze(HERE/'tests'/('prompt-'+name+'.txt'),task['params']['research_request'].encode())
        lo,hi=0,6200
        while lo<hi:
            mid=(lo+hi)//2
            try:t.revised.feedback_for_transport(ctx,mid)
            except ValueError:lo=mid+1
            else:hi=mid
        minimum=t.revised.feedback_for_transport(ctx,lo)
        actual_projection=json.dumps(b['projection'],sort_keys=True,ensure_ascii=True,separators=(',',':'))
        b['minimum_legal_projected_combined_characters']=b['combined_characters']-len(actual_projection)+len(minimum)
        measurements[name]={'first':a,'revision':b}
    old=(first/'candidate/research_development_supply_contract.py').read_bytes()
    new=(HERE/'candidate/research_development_supply_contract.py').read_bytes()
    assert sha(old)=='04775e0a7db0ba272a3971caeeb7b5ea1ced385f7611832d3a8a1199f4c6f217'
    freeze(HERE/'preimage/research_development_supply_contract.py',old)
    diff=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile='frozen-r6/module.py',tofile='revision01/module.py'))
    freeze(HERE/'candidate.diff',diff.encode())
    result={'schema':'grammar_r6_bounded_successor_transport_qualification_v1','status':'PASS',
            'unique_tests':22,'optimized_repeats':22,'reason_length_subcases':503,'runs':runs,
            'baseline_failure':'worker_prompt_transport_budget_nonprose',
            'characters_removed':len(t.first.typed_dsl_guidance_v2())-len(t.revised.typed_dsl_guidance_v2()),
            'measurements':measurements,'normalizer_compiler_projection_unchanged':True,
            'first_frozen_files_unchanged':True,'paid_model_calls':0,'production_writes':0,'independent_acceptance':False}
    freeze(HERE/'tests/RESULT.json',enc(result))
    def ref(path):
        raw=path.read_bytes();return {'path':str(path.relative_to(HERE)),'sha256':sha(raw),'bytes':len(raw)}
    manifest={'schema':'grammar_r6_revision01_manifest_v1','first_delivery':{'path':'../DELIVERY.json','sha256':sha(old_delivery.read_bytes())},
              'first_manifest':{'path':'../MANIFEST.json','sha256':sha((first/'MANIFEST.json').read_bytes())},
              'files':[ref(p) for p in sorted(HERE.rglob('*')) if p.is_file() and p.name not in {'MANIFEST.json','DELIVERY.json'} and '__pycache__' not in p.parts]}
    freeze(HERE/'MANIFEST.json',enc(manifest))
    delivery={'schema':'grammar_r6_revision01_delivery_v1','status':'LOCAL_CANDIDATE_READY_FOR_MAIN_REVIEW',
              'candidate':ref(HERE/'candidate/research_development_supply_contract.py'),
              'preimage':ref(HERE/'preimage/research_development_supply_contract.py'),
              'expected_deployed_preimage_sha256':'2d7a0c2500c534f63d58b2dc15aa8756fd279076c14fd7fce2d743cc39cb14af',
              'tests':ref(HERE/'tests/RESULT.json'),'manifest':ref(HERE/'MANIFEST.json'),
              'handoff':ref(HERE/'HANDOFF.md'),'first_delivery':manifest['first_delivery'],
              'budget_characters':{name:row['revision']['combined_characters'] for name,row in measurements.items()},
              'unique_tests':22,'optimized_repeats':22,'characters_removed':result['characters_removed'],
              'no_model_no_deploy_no_budget_change':True,'production_writes':0,'independent_acceptance':False}
    freeze(HERE/'DELIVERY.json',enc(delivery))
    for row in first_manifest['files']:assert sha((first/row['path']).read_bytes())==row['sha256']
    for row in manifest['files']:assert sha((HERE/row['path']).read_bytes())==row['sha256']
    print(json.dumps({'delivery':str(HERE/'DELIVERY.json'),'delivery_sha256':sha(enc(delivery)),
                      'candidate_sha256':sha(new),'manifest_sha256':sha(enc(manifest)),
                      'budgets':delivery['budget_characters'],
                      'minimum_projected_budgets':{name:row['revision']['minimum_legal_projected_combined_characters'] for name,row in measurements.items()},
                      'tests':22,'optimized_repeats':22}))


if __name__=='__main__':main()
