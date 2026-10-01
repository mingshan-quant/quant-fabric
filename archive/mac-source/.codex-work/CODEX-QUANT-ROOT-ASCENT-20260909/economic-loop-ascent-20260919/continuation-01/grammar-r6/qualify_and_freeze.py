"""Run pure local tests, freeze candidate custody and explicit test dependencies."""
import difflib
import json
import os
from pathlib import Path
import subprocess
import sys
from snapshot import HERE,sha,enc,freeze


def main():
    runs=[]
    for mode,args in [('normal',[]),('optimized',['-O'])]:
        p=subprocess.run([sys.executable,'-B',*args,'test_grammar.py'],cwd=HERE,capture_output=True,timeout=60,
                         env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        freeze(HERE/'tests'/(mode+'.stdout.txt'),p.stdout);freeze(HERE/'tests'/(mode+'.stderr.txt'),p.stderr)
        if p.returncode:raise RuntimeError(p.stderr.decode())
        if b'Ran 15 tests' not in p.stderr or not p.stderr.rstrip().endswith(b'OK'):raise ValueError('test_count')
        runs.append({'mode':mode,'test_count':15,'returncode':0,'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)})
    import test_grammar as t
    proposal,template,policy,parent=t.setup_inputs()
    refs=[]
    for ref in template.values():
        raw=Path(ref['path']).read_bytes();assert sha(raw)==ref['sha256']
        refs.append({**ref,'bytes':len(raw),'role':'READ_ONLY_RETAINED_REAL_TEMPLATE_OR_INPUT'})
    fp=HERE.parent/'supply-materializer/fixture_inputs.py'
    refs.append({'path':str(fp),'sha256':sha(fp.read_bytes()),'bytes':fp.stat().st_size,'role':'INERT_LOCAL_FIXTURE_NOT_AUTHORITY'})
    freeze(HERE/'TEST_INPUTS.json',enc({'inputs':refs,'fixture_policy':policy,'parent':parent,'production_authority':False}))
    p,q=t.case();p['prompt_contract']='typed_dsl_guidance_v2'
    task=t.new.model_request(p,1,q['context'],q['task']['params']['input_artifact']['observations'])
    # This is only a reconstruction fixture, not a new frozen production request.
    freeze(HERE/'tests/prompt-v2.txt',task['params']['research_request'].encode())
    combined=len(task['params']['research_request'])+len(json.dumps(task['params']['input_artifact'],separators=(',',':')))
    old=(HERE/'preimage/research_development_supply_contract.py').read_bytes()
    new=(HERE/'candidate/research_development_supply_contract.py').read_bytes()
    diff=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),
                                   fromfile='deployed/research_development_supply_contract.py',tofile='candidate/research_development_supply_contract.py'))
    freeze(HERE/'candidate.diff',diff.encode())
    result={'schema':'typed_dsl_guidance_v2_local_qualification_v1','status':'PASS','unique_tests':15,
            'optimized_repeat_tests':15,'runs':runs,'actual_context_combined_characters':combined,
            'cap':6200,'legacy_exact_requests':3,'current_deployed_preimage_sha256':sha(old),'candidate_sha256':sha(new),
            'actual130_rejected_by_unchanged_compiler':'signals_missing',
            'production_writes':0,'model_calls':0,'dispatch':False,'independent_acceptance':False}
    freeze(HERE/'tests/RESULT.json',enc(result))
    def ref(path):
        raw=path.read_bytes();return {'path':str(path.relative_to(HERE)),'sha256':sha(raw),'bytes':len(raw)}
    manifest={'schema':'grammar_r6_custody_manifest_v1','files':[ref(p) for p in sorted(HERE.rglob('*')) if p.is_file()
             and p.name not in {'MANIFEST.json','DELIVERY.json'} and '__pycache__' not in p.parts],
             'dependencies':'TEST_INPUTS.json','scope':'OPTIONAL_PROMPT_ONLY_LOCAL_CANDIDATE'}
    freeze(HERE/'MANIFEST.json',enc(manifest))
    delivery={'schema':'grammar_r6_builder_delivery_v1','status':'LOCAL_CANDIDATE_TESTED_READY_FOR_MAIN_REVIEW',
              'candidate':ref(HERE/'candidate/research_development_supply_contract.py'),
              'preimage':ref(HERE/'preimage/research_development_supply_contract.py'),
              'tests':ref(HERE/'tests/RESULT.json'),'manifest':ref(HERE/'MANIFEST.json'),
              'handoff':ref(HERE/'HANDOFF.md'),'switch':{'prompt_contract':'typed_dsl_guidance_v2'},
              'legacy':'ABSENT_SWITCH_EXACT_BYTES','actual_context_combined_characters':combined,
              'safety_functions_unchanged':True,'model_calls':0,'production_writes':0,
              'no_allocation_no_publication':True,'independent_acceptance':False,
              'remaining':'Main reviewer/deployment and explicit new immutable policy; no claim future model obedience or economic result'}
    freeze(HERE/'DELIVERY.json',enc(delivery))
    for row in manifest['files']:assert sha((HERE/row['path']).read_bytes())==row['sha256']
    print(json.dumps({'delivery':str(HERE/'DELIVERY.json'),'delivery_sha256':sha(enc(delivery)),
                      'candidate_sha256':sha(new),'manifest_sha256':sha(enc(manifest)),
                      'tests':15,'optimized_repeat':15,'combined_characters':combined}))


if __name__=='__main__':main()
