"""Freeze model-free local behavioral results and bounded review; never release pins."""
import datetime
import json
import subprocess
import tarfile
from pathlib import Path
from verify_official_npm import B, freeze, sha


if __name__=='__main__':
    command=['node','--import','./fixture/deny_network.mjs','./fixture/test_official_runtime.mjs','./isolated-runtime/package.json']
    run=subprocess.run(command,cwd=B,capture_output=True,timeout=45)
    freeze(B/'behavior.stdout.txt',run.stdout);freeze(B/'behavior.stderr.txt',run.stderr)
    lines=[line for line in run.stderr.decode().splitlines() if line.startswith('QF_NATIVE_TEST_RESULT ')]
    if run.returncode or len(lines)!=1:raise ValueError('behavioral fixture failed')
    result=json.loads(lines[0].split(' ',1)[1])
    if result['status']!='PASS' or len(result['summary'])!=7 or result['paid_model_calls']!=0:raise ValueError('behavior gate')
    fixture=json.loads((B/'fixture-preparation.json').read_bytes())
    official=json.loads((B/'actual-official-verification.json').read_bytes())
    dependency=json.loads((B/'dependency-ranges.json').read_bytes())
    if dependency['failed']:raise ValueError('dependency compatibility unresolved')
    comparisons=[]
    for change in fixture['changes']:
        name=change['name'].split('/')[1]
        versions={}
        for version in ('0.1.5-rc.1','0.1.5-rc.2'):
            with tarfile.open(B/'official'/name/version/'package.tgz','r:gz') as tar:
                versions[version]={m.name:sha(tar.extractfile(m).read()) for m in tar.getmembers() if m.isfile()}
        old,new=versions.values()
        changed=sorted(n for n in set(old)|set(new) if old.get(n)!=new.get(n))
        if changed!=['package/package.json']:raise ValueError('more than metadata differs')
        comparisons.append({'name':change['name'],'file_hashes_by_version':versions,'changed':changed})
    freeze(B/'tarball-comparison.json',(json.dumps(comparisons,indent=2)+'\n').encode())
    original_pins=B.parent/'worker127-diagnostic/qf_research_profile_pins.json'
    if sha(original_pins.read_bytes())!=fixture['original_pins_sha256']:raise ValueError('deployed candidate pins changed')
    received=json.loads((B/'actual127-audit.received.json').read_bytes())
    evidence=[r for r in received['rows'] if r['index'].get('evidence_type')=='deepseek_harness_attestation'
              and r['index'].get('task_id')=='economic-loop-supply-c01-preflight-v127-001']
    if len(evidence)!=1:raise ValueError('actual evidence count')
    row=evidence[0];a=row['index']['producer_attestation'];runtime=a['runtime_identity']
    if (a['attestation_status']!='VERIFIED' or a['authenticated_scope']!='node_bound'
        or not a['runtime_identity_match'] or a.get('conflicts')
        or a['lineage']['task_id']!='economic-loop-supply-c01-preflight-v127-001'
        or runtime['worker_version']!='1.1.23.127'
        or runtime['source_hash']!='68a69138905689e2f034240d20336f24e3be31e204b0bde2d7790d052d00d2fe'):
        raise ValueError('actual evidence binding')
    def ref(name):
        p=B/name;return {'path':name,'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
    review={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'status':'OFFICIAL_BYTE_VERIFIED_BEHAVIOR_TESTED_PIN_SUCCESSOR_CANDIDATE_NOT_ACTIVATED',
      'fresh_cause':'Four public package.json metadata pins bind rc.1 cached reference while actual Windows resolves official rc.2; executable bytes in those four official archives are identical.',
      'dependency_semantics':'dsh CLI rc.1 uses caret prerelease dependencies; its version is not a full resolved-tree lock.',
      'audit_packages':len(official['results']),'audited_files':sum(len(x['files']) for x in official['results']),
      'all_audited_files_match_official_tarballs':official['all_official_matches'],
      'tarball_integrity':'npm dist sha512 plus sha1 independently recomputed',
      'changed_pins':fixture['changes'],'candidate_pins':ref('guard/qf_research_profile_pins.json'),
      'guard_unchanged':ref('guard/qf_research_profile_guard.mjs'),
      'behavior':result,'dependency_edges_checked':len(dependency['edges']),
      'actual_worker_evidence':{'commit_seq':row['index']['_v8_commit_seq'],'content_sha256':row['index']['content_sha256'],'task_id':a['lineage']['task_id']},
      'sources':['https://registry.npmjs.org/@deepseek-ai%2Fdsh/0.1.5-rc.1',
                 'https://docs.npmjs.com/cli/v6/using-npm/semver/',
                 'https://docs.npmjs.com/files/package-lock.json/'],
      'artifacts':[ref(n) for n in ('actual127-audit.received.json','actual-official-verification.json',
        'cached-runtime.json','cached-official-verification.json','official-cli-rc1.json',
        'fixture-preparation.json','dependency-ranges.json','tarball-comparison.json','behavior.stdout.txt','behavior.stderr.txt',
        'fixture/test_official_runtime.mjs','fixture/deny_network.mjs')],
      'paid_model_calls':0,'production_writes':0,'allocation_activation':False,'production_pins_modified':False,
      'remaining_gaps':['Local fixture is not actual Windows profile execution.',
                        'Only the 16 reviewed public package file surfaces were observed on Windows; full transitive dependency and OS identity parity is not claimed.'],
      'next_consumer':'Main may package this exact candidate via existing publisher, then require real model-free preflight before any allocation activation.',
      'independent_acceptance':False}
    raw=(json.dumps(review,indent=2)+'\n').encode();freeze(B/'REVIEW.json',raw)
    print(json.dumps({'path':str(B/'REVIEW.json'),'sha256':sha(raw),'candidate_pins':review['candidate_pins'],
                      'packages':review['audit_packages'],'files':review['audited_files'],'cases':len(result['summary'])}))
