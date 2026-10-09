"""Verify and freeze builder artifacts. Does not issue independent qualification."""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import zipfile
import build_worker163 as b

O=b.OUT; B=b.BASE
def load(path): return json.loads(path.read_bytes())
def record(path):
    raw=path.read_bytes()
    return {'path':str(path.relative_to(O)), 'bytes':len(raw), 'sha256':b.sha(raw)}
def main():
    assert not (O/'DELIVERY_INDEX.json').exists(), 'already_frozen'
    build=load(O/'build.json')
    manifest=load(O/'local-worker-client_windows_v1.1.23.163_manifest.json')
    with zipfile.ZipFile(O/'local-worker-client_windows_v1.1.23.163.zip') as z:
        infos=z.infolist(); files={i.filename:z.read(i.filename) for i in infos}
    with zipfile.ZipFile(B/'local-worker-client_windows_v1.1.23.162.zip') as z:
        prior={i.filename:z.read(i.filename) for i in z.infolist()}
    assert len(files)==72 and len([n for n in files if files[n]==prior[n]])==69
    for e in manifest['files']: assert b.sha(files[e['path']])==e['sha256'] and len(files[e['path']])==e['size_bytes']
    for n,h in build['source_pins'].items(): assert b.sha(files[n])==h and files[n]==(O/'runtime/worker'/n).read_bytes()
    assert (O/'runtime/worker/local_worker_client.py').stat().st_mode&0o777==0o755
    with zipfile.ZipFile(B/'local-worker-client_windows_v1.1.23.162.zip') as oldzip:
        assert next(i.external_attr for i in infos if i.filename=='local_worker_client.py')==oldzip.getinfo('local_worker_client.py').external_attr
    source=load(O/'SOURCE_REVIEW_REFERENCE.json')
    sr=O.parent/source['path_relative_to_run']; assert b.sha(sr.read_bytes())==b.SOURCE_REVIEW
    assert load(sr)['source_scope_qualified'] and load(sr)['blocking_findings']==[]
    assert files['qf_system_executable_custody.py']==(O/'payload/runtime/worker/qf_system_executable_custody.py').read_bytes()
    # Normalize only identity changes and compare the entire inherited control flow.
    for old,new in [('pool009.py','pool010.py'),('collect_maintenance009_r2.py','collect_maintenance010_r2.py'),
                    ('caller-r2/run_maintenance009.py','caller-r2/run_maintenance010.py')]:
        assert (O/new).read_bytes()==b.generation((B/old).read_bytes()), ('nonidentity_delta',new)
    import maintenance010_common as c
    old_constants={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse((B/'maintenance009_common.py').read_bytes()).body
                   if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Dict)}
    assert c.PINS==old_constants['PINS']
    assert c.INPUT_SHA==build['payload']['sha256']
    assert c.PACKAGE_SHA==build['package_sha256'] and c.MANIFEST_SHA==build['manifest_sha256']
    assert c.SOURCE_SHA==build['source_hash'] and c.PUBLISHER_SHA==build['publisher_sha256']
    tests={n:load(O/n) for n in ('caller-r2/test-results/results.json','collector-r2-tests/summary.json','tests-evidence/test-summary.json')}
    assert tests['caller-r2/test-results/results.json']['passed']
    assert tests['collector-r2-tests/summary.json']['passed']
    assert tests['tests-evidence/test-summary.json']['all_assertions_pass']
    assert tests['collector-r2-tests/summary.json']['cases']['17_unique_256KiB_reports']['bytes']==4194304
    assert tests['collector-r2-tests/summary.json']['cases']['17_unique_256KiB_reports']['reads']==16
    assert not (O/'review/results.json').exists() and not (O/'publication.json').exists()
    assert not list(O.glob('*intent*')) and not list(O.glob('NATIVE*.json'))
    assert len(list(O.glob('*preflight-010.json')))==1
    assert not list(O.glob('*preflight-009.json')) and not list(O.glob('*preflight-008.json'))
    package_fields={'verdict':'QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE',
      'package_sha256':c.PACKAGE_SHA,'manifest_sha256':c.MANIFEST_SHA,'source_hash':c.SOURCE_SHA,
      'publisher_sha256':c.PUBLISHER_SHA,'native_qualification_only':True,'formal_research_activation_authorized':False,
      'source_scope_qualified':True,'blocking_findings':[]}
    caller_files={'run_maintenance010.py':'caller-r2/run_maintenance010.py','maintenance010_common.py':'maintenance010_common.py',
      'collect_maintenance010_r2.py':'collect_maintenance010_r2.py','pool010.py':'pool010.py'}
    invocation={'verdict':c.VERDICT,'root':str(c.ROOT),'entry':str(c.CLI),'pins':c.PINS,
      'approved_input_sha256':{c.INPUT:c.INPUT_SHA},'worker_package_sha256':c.PACKAGE_SHA,
      'worker_manifest_sha256':c.MANIFEST_SHA,'worker_source_sha256':c.SOURCE_SHA,
      'caller_sha256':{k:b.sha((O/v).read_bytes()) for k,v in caller_files.items()},
      'sole_issuer_thread_id':'019e40ff-ce83-7791-9a83-5768cfa08586',
      'Hermes_signature':False,'Registry_signature':False,'resource_grant':False,'research_or_trading_authorized':False,'blocking_findings':[]}
    b.save('REVIEW_REQUIREMENTS.json',b.enc({'document_kind':'REQUIREMENTS_ONLY_NOT_ISSUED_REVIEW',
      'package_review_destination':'review/results.json','package_required_fields':package_fields,
      'invocation_review_destination':'review/maintenance-ingestion-163.json','invocation_required_fields':invocation,
      'independent_reviewer_must_supply':['reviewer_thread_id','actual package_review_sha256','scope/findings/qualification'],
      'schema_lineage':'161/162 fields; actual009 caller-r2 guards retained','native_windows_pass':False}))
    deps=[]
    for path in [B/'local-worker-client_windows_v1.1.23.162.zip',B/'local-worker-client_windows_v1.1.23.162_manifest.json',
                 B/'publish_worker162.py',B/'NATIVE009-6696-6703.json',B/'caller-r2/run_maintenance009.py',
                 B/'tests-evidence/reused162-simulate.py',O.parent/'worker156/review/run_review.py',sr]:
        raw=path.read_bytes(); deps.append({'path_relative_to_run':str(path.relative_to(O.parent)), 'bytes':len(raw),'sha256':b.sha(raw)})
    b.save('DEPENDENCIES.json',b.enc({'external_fixed_sources':deps,'no_production_dependency_read_during_tests':True,
      'runtime_members':manifest['files'],'runtime_closure':'Exact72 package members,69 actual162 unchanged; not Cloud historical17/25 bundle replacement'}))
    b.save('ADAPTATION_SCOPE.json',b.enc({'runtime_delta':build['changed'],'unchanged_members':69,
      'custody_source_sha256':b.CUSTODY,'actual162_helper_sha256':b.OLD_PINS['private'],
      'private_delta':'v9/009 to v10/010 only','client_delta':'162 to163 version and v9 to v10 dispatcher only',
      'caller_delta':'actual009 caller-r2 identity-only generation; full control flow equivalence verified',
      'snapshot003_unchanged_no_new_input':True,'008_009_terminals_and_intents_untouched':True,
      'qualification':'Source limited GO; package/caller pending independent review; native NOT_RUN',
      'issuer':'Main only; review is not governance grant or financial authorization'}))
    b.save('BUILD_RETURN.md',('''# Worker163 / 010 fixed candidate

Builder scope only. Source limited GO is bound separately; package/caller independent qualification and native Windows results remain pending. Main alone publishes and issues calls.

## Exact baseline and changes

72 package members: 69 byte-identical to actual162; client163/v10, Cloud R8 exact custody, and actual162 private helper93363... adapted only v9/009 to v10/010. Historical Cloud003 helper5ce13... is not deployed. ZIP attributes preserved (client archive0600 as actual162); extracted source client0755. MEMBER_DELTA.json lists every member and digest.

Source metadata686b1d2ca390468c8def696d9d54223b873f24de, payload deddd3ee2ad741523b83f7d01754f191c19ee4a2, final definition210d3d2bfddc06fe1ecefb541cd20dae066edefdbc3bdadd70020d2ad4b5718a: 25 files213507B plus2metadata verified. First two Cloud fixture failures remain in payload/evidence. Existing16 source tests reused; not counted as new independent tests.

## Caller and collector

caller-r2/run_maintenance010.py inherits the actual009R2 runner, not rejected009R1. Before any intent: exact qualification/source/bootstrap/owner/scope/CLI pins, idle fresh163 generation, same-generation canonical pool with no blockers and stable sample. Refusal is WAIT with no call/intent. Shared invocation010 lock and single Main issuer; not a claim of global atomic deduplication.

Dryrun requires canonical_transaction explicitly null and empty post_write_confirmations. Ingest rechecks original dryrun stdout and stderr hashes, reparses raw manifest, matches intent/result/bindings and generation. Existing intent/result, UNKNOWN, skipped/old task, or different error means stop and read-only reconciliation, no retry or claim reuse. 008/009 never reissued.

Collector retains raw UTF-8/LONG fields and declared vs projection digests separately. Per-read count and cumulative raw-byte reservation precede open/read; 16reports/4MiB, read(size) without extra-byte probing. Unknown outcome supports only bounded read reconciliation.

## Builder verification

29 caller/pool/unknown/wire negative and positive tests;13 collector boundary tests;15 typed dispatcher/identity cases;10 isolated publisher/CAS/lock/crash/replay cases passed. The17x256KiB case reads only16reports and4194304B. All bootstrap, Windows and publisher operations are isolated fixtures, not native or production acceptance. No network/model/SSH/publishing/dispatch performed.

## Main-only commands after independent qualification

Use the original Hub directory matching maintenance010_common.BASE. Copy actual independent reviews into review/results.json and review/maintenance-ingestion-163.json with full hashes. No template is a signature.

`python3 -B publish_worker163.py --review-sha256 <actual-package-review-fullsha>`

After natural163 activation and pool convergence:

`python3 -B caller-r2/run_maintenance010.py --review-sha256 <actual-010-review-fullsha>`

Only after RETURNED_CONFIRMED dryrun:

`python3 -B caller-r2/run_maintenance010.py --review-sha256 <same-fullsha> --ingest`

Read back using `python3 -B collect_maintenance010_r2.py --intent-sha256 <actual-ingest-intent-fullsha>`; only unknown reconciliation adds `--reconcile-unknown`, never dispatches. Do not supply future hashes or run while qualification/pool is pending.

Recovery remains original journal/CAS with actual162 preimages, preserving later writes; RECOVERY_INDEX.json provides fixed sources, not an automatic rollback instruction. Runtime policy, package qualification, native maintenance outcome, research resource and financial eligibility remain distinct. No new economic result or grant.
''').encode())
    violations=[]; checked=0
    patterns=[rb'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----',rb'gh[pousr]_[A-Za-z0-9]{30,}',rb'apikey_[A-Za-z0-9_]{40,}',rb'(?i)Bearer\s+[A-Za-z0-9._-]{32,}']
    syntax=[]
    for path in sorted(O.rglob('*')):
        if not path.is_file():continue
        assert not path.is_symlink() and path.stat().st_nlink==1
        assert '__pycache__' not in path.parts
        raw=path.read_bytes()
        if path.suffix=='.py':ast.parse(raw);syntax.append(str(path.relative_to(O)))
        if path.suffix!='.zip':
            checked+=1
            for pattern in patterns:
                if re.search(pattern,raw): violations.append(str(path.relative_to(O)))
    assert not violations, violations
    b.save('CHECKS.json',b.enc({'syntax_files':syntax,'secret_pattern_files':checked,'secret_pattern_hits':violations,
      'not_comprehensive_secret_audit':True,'network_or_native_execution':False,
      'caller_control_flow_identity_only':True,'tests':tests,'existing_source_tests_reference':'PRELIMINARY_TEST_RESULTS.json'}))
    entries=[record(p) for p in sorted(O.rglob('*')) if p.is_file()]
    index={'schema':'worker163_fixed_candidate_v1','frozen_utc':datetime.now(timezone.utc).isoformat(),
      'files':entries,'count':len(entries),'bytes':sum(e['bytes'] for e in entries),
      'package_sha256':c.PACKAGE_SHA,'manifest_sha256':c.MANIFEST_SHA,'publisher_sha256':c.PUBLISHER_SHA,
      'source_hash':c.SOURCE_SHA,'010_input_sha256':c.INPUT_SHA,'source_review_sha256':b.SOURCE_REVIEW,
      'package_and_caller_qualification':'PENDING_INDEPENDENT_REVIEW','native':'NOT_RUN','builder_does_not_sign':True}
    b.save('DELIVERY_INDEX.json',b.enc(index))
    for e in entries:
        raw=(O/e['path']).read_bytes();assert len(raw)==e['bytes'] and b.sha(raw)==e['sha256']
    print(json.dumps({'index_sha256':b.sha((O/'DELIVERY_INDEX.json').read_bytes()),'files':len(entries),
      'bytes':index['bytes'],'package_sha256':c.PACKAGE_SHA,'manifest_sha256':c.MANIFEST_SHA,'input_sha256':c.INPUT_SHA}))

if __name__=='__main__':main()
