"""Run offline tests and create an immutable local successor-delta receipt."""
from datetime import datetime, timezone
import difflib
import io
import json
from pathlib import Path
import sys
import time
import unittest

import test_dedup as t

HERE=Path(__file__).resolve().parent

def save(name,raw):
    p=HERE/name
    if p.exists():
        assert p.read_bytes()==raw,'Existing package bytes differ: '+name
    else:
        with p.open('xb') as f:f.write(raw)

def json_save(name,value):
    save(name,(json.dumps(value,indent=2,ensure_ascii=True)+'\n').encode())

def identity(path):
    p=HERE/path;raw=p.read_bytes()
    return {'path':path,'sha256':t.projector.digest(raw),'bytes':len(raw)}

def main():
    for name in ('verification.json','package-manifest.json'):
        if (HERE/name).exists():
            raise SystemExit('Frozen evidence already exists; rerun test_dedup.py without repackaging')
    pre=(HERE/'preimage/mission_live_facts.py').read_text()
    post=(HERE/'candidate/mission_live_facts.py').read_text()
    assert post==pre.replace("for k,v in c['claims'].items():","for k,v in sorted(c['claims'].items()):",1)
    patch=''.join(difflib.unified_diff(pre.splitlines(True),post.splitlines(True),
                    fromfile='a/10_scripts/mission_live_facts.py',tofile='b/10_scripts/mission_live_facts.py'))
    save('mission_live_facts.patch',patch.encode())
    frozen=t.projector.preserve_published_provenance(t.LIVE,t.META)
    with t.facts(t.old):bad=t.projector.render(frozen,569)
    with t.facts():good=t.projector.render(frozen,569)
    assert bad!=t.DOCUMENT and good==t.DOCUMENT
    diff=''.join(difflib.unified_diff(t.DOCUMENT.decode().splitlines(True),bad.decode().splitlines(True),
                        fromfile='actual-revision569',tofile='unpatched-live-refresh-after-full-provenance-restore'))
    save('reproduction.diff',diff.encode())
    json_save('reproduction.json',{
        'schema':'knowledge-dedup-causal-reproduction/v1','observed_projection_at':t.CAPTURE['observed_at'],
        'published_document':identity('fixtures/latest_handoff.md'),
        'live_projection':identity('live-projection.json'),
        'semantic_sha256':t.LIVE['semantic_sha256'],
        'same_semantic_as569':True,'live_program_state_provenance':t.CAPTURE['program_state_provenance'],
        'published_program_state_provenance':t.META['program_state_provenance'],
        'restored_program_state_provenance':t.projector.state_provenance(frozen['payload']),
        'old_restore_is_complete':True,
        'live_claim_key_order':list(t.LIVE['payload']['runtime_facts']['current_coordination']['claims']),
        'journal_claim_key_order':sorted(t.LIVE['payload']['runtime_facts']['current_coordination']['claims']),
        'preimage_render_sha256':t.projector.digest(bad),
        'candidate_render_sha256':t.projector.digest(good),
        'only_difference':'Ordering of the six coordination claim lines; every other line including full header and body source provenance is identical',
        'causal_chain':['semantic_sha uses sort_keys=True so mapping insertion order is not semantic',
            'Initial commit persists projection in a sort_keys=True journal then reparses it in reconcile',
            'Journal-based rendering emits alphabetically ordered claims into actual569',
            'Later coordination_view constructs claims in COORDINATION_FIELDS insertion order',
            'Existing provenance restore preserves this insertion order',
            'Unsorted claims.items rendering produces different bytes and exact managed-content guard correctly rejects them'],
        'fix':'Sort only coordination claim mapping items during rendering; do not sort lists or weaken byte/identity checks',
        'classification':'Local replay of captured real publication/projection plus separately labeled synthetic tests; not deployed or independently accepted'})
    stream=io.StringIO();start=time.monotonic()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(t.DedupTests)
    names=unittest.defaultTestLoader.getTestCaseNames(t.DedupTests)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    elapsed=time.monotonic()-start
    save('test-output.txt',stream.getvalue().encode())
    print(stream.getvalue())
    verification={'schema':'builder-local-test-receipt/v1','at':datetime.now(timezone.utc).isoformat(),
        'python':sys.version,'tests_run':result.testsRun,'passed':result.wasSuccessful(),
        'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),
        'elapsed_seconds':elapsed,'test_names':names,'mapping_order_subcases':720,
        'synthetic_same_hour_refreshes':12,'synthetic_apply_entrypoint_replays':3,
        'real_fixture_scope':'Exact569 bytes + genuine17:37 read-only projection with17:35 program-state source identity',
        'not_claimed':['27 new natural Hub cycles','live deployment','independent review','economic or acceptance authority'],
        'remote_capture':'One guarded read-only projection capture; no apply/consumer/dispatch invoked remotely',
        'local_write_scope':str(HERE),'source_preimage':identity('preimage/mission_live_facts.py'),
        'candidate':identity('candidate/mission_live_facts.py'),'test_source':identity('test_dedup.py')}
    json_save('verification.json',verification)
    if not result.wasSuccessful():raise SystemExit(1)
    paths=['preimage/mission_live_facts.py','preimage/observer_knowledge_projection.py',
           'preimage/qf_knowledge_publication/contract.py','candidate/mission_live_facts.py',
           'fixtures/latest_handoff.md','fixtures/publication.json','live-projection.json',
           'capture.py','test_dedup.py','verify_and_package.py','mission_live_facts.patch',
           'reproduction.diff','reproduction.json','test-output.txt','verification.json']
    manifest={'schema':'knowledge-dedup-successor-delta/v1','mission':t.old.MISSION,
        'status':'FROZEN_LOCAL_CANDIDATE_NOT_DEPLOYED_NOT_INDEPENDENTLY_ACCEPTED',
        'deploy_files':[{'target':'/opt/quant-fabric/10_scripts/mission_live_facts.py',
            'source':'candidate/mission_live_facts.py',
            'preimage_sha256':identity('preimage/mission_live_facts.py')['sha256'],
            'postimage_sha256':identity('candidate/mission_live_facts.py')['sha256']}],
        'unchanged_dependency':{'path':'/opt/quant-fabric/10_scripts/observer_knowledge_projection.py',
            'sha256':identity('preimage/observer_knowledge_projection.py')['sha256']},
        'do_not_modify':['existing frozen Target','observer_knowledge_projection.py','publisher or consumer',
                         'publication.json','latest_handoff.md','knowledge index','research/controller/budget configuration'],
        'activation_owner':'Main only; no automatic installation code in this package',
        'main_verification_requirements':[
            'Independent review this single-file successor delta, not an amendment of the frozen Target',
            'Compare live preimage SHA and unchanged dependency SHA before any Main-owned apply; stop on drift',
            'Use existing Main deployment path for only mission_live_facts.py; retain exact preimage for rollback',
            'No new scheduler or service restart is required by this one-shot observer import; do not invoke research observer just to test publishing',
            'Observe two actual natural observer periods: same-semantic cycles must report DEDUP_NOOP with unchanged document/manifest bytes',
            'If Main updates index in parallel, first real semantic revision may be UPDATED; require a later same-semantic natural cycle to dedup',
            'Observe genuine semantic change still produces a new revision and normal Google/Mac propagation; local fixture coverage is not live proof'],
        'rollback':'Main may restore only the recorded source preimage through its existing controlled path; never rewrite published content/index as rollback',
        'files':[identity(p) for p in paths]}
    json_save('package-manifest.json',manifest)
    print(json.dumps({'package_manifest':identity('package-manifest.json'),'deploy_files':manifest['deploy_files']},indent=2))

if __name__=='__main__':main()
