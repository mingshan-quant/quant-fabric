"""Mechanical local161 evidence import; no git writes, subprocess business or network.

Run only in the named original PR9 checkout. Frozen sources are read-only.
"""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
RUN=REPO.parents[1]/'factory-governance-sop219-20261009'
CANDIDATE=RUN/'worker161-candidate'
REVIEW=RUN/'worker161-independent-review'
R2=RUN/'worker161-repo-delivery/dryrun008-recovery-r2'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
BRANCH='codex/freqtrade-runtime-20261007'
BASE='37eda60dc717f59d624596c56ec39f68fd7225f6'
OLD={
 'local_worker_client.py':'8b1b5f38abbbc0fe08bb10bc625413a1c2ccbd40cb3e959ce6299636d3316180',
 'qf_system_executable_custody.py':'fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd',
 'qf_windows_private_maintenance.py':'5cb8c70a5f651a69f56027ffaec30a015fecc7744426339ccae191a9d0d867a9'}
NEW={
 'local_worker_client.py':'b506ef7ec975306e1fa44c6445478e7ca0b8d68368acd85fb312b29ba877ff0a',
 'qf_system_executable_custody.py':'916d8245541c3f430faa6138c15a449dbb308153da370caeb82effc159c8b1ef',
 'qf_windows_private_maintenance.py':'ad4bc7d845ed06d65d5b7824c901c0e917fa386b985a3b5e9891ac24a846f094'}

def git(*args):
    return subprocess.check_output(['git',*args],cwd=REPO,text=True).strip()

def need(ok,why):
    if not ok:raise ValueError(why)

def read(path,limit=1024*1024):
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and not path.is_symlink(),'plain_source_required:'+str(path))
    need(before.st_size<=limit,'source_size_bound:'+path.name)
    raw=path.read_bytes();after=path.stat()
    need(len(raw)==before.st_size and (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
         (after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'source_changed:'+path.name)
    return raw

def main():
    need(git('branch','--show-current')==BRANCH,'wrong_branch')
    need(git('rev-parse','HEAD')==BASE,'base_changed_reconcile')
    harness={n:sha(read(REPO/n)) for n in ('runtime/worker/qf_harness_candidate_install.py',
                                         'tests/test_harness_candidate_install.py')}
    mapping=[]
    def add(source,target):
        need(source.is_file(),'missing_source:'+str(source))
        mapping.append((source,target))
    for name in NEW:
        add(CANDIDATE/'runtime/worker'/name,REPO/'runtime/worker'/name)
    roots='ADAPTATION_SCOPE.json BUILDER_PRECHECK_CORRECTION.json BUILD_RETURN.md DELIVERY_INDEX.json DEPENDENCIES.json HUB_READBACK.json PREDECESSOR007_TO008.json PUBLISHER_ADAPTATION.json READBACK.json ROLLBACK.md build.json build_worker161.py collect_maintenance008_r2.py local-worker-client_windows_v1.1.23.161_manifest.json maintenance008_common.py publication.json publish_worker161.py qf-ft-upgrade-capacity-20261007-windows-private-preflight-008.json run_maintenance008.py test_collector008_r2.py test_maintenance008.py test_worker161.py verify_and_freeze.py ACTIVATION_READBACK.json POOL_OBSERVATION_POST_DRYRUN.json dryrun-008.intent.json dryrun-008.result.json dryrun-008.stdout dryrun-008.stderr'.split()
    for name in roots:add(CANDIDATE/name,HERE/'candidate'/name)
    for directory in ('diff','collector-r2-tests','invocation-tests','tests-evidence'):
        for source in sorted((CANDIDATE/directory).iterdir()):
            if source.is_file():add(source,HERE/'candidate'/directory/source.name)
    cloud='README.md RECEIVED.json SOURCE_INDEX.json delivery-definition.json evidence/FINAL_TEST_RESULT.json evidence/R5_TO_R6.patch evidence/final-tests.stderr.txt fixtures/catalog_helpers_r3.py fixtures/native_acl_doubles.py fixtures/unchanged_pins.json tests/test_acl_observation.py'.split()
    for name in cloud:add(CANDIDATE/'cloud'/name,HERE/'cloud-source'/name)
    independent='AUTHOR_REPLAY_LOG.txt AUTHOR_REPLAY_RESULTS.json EVIDENCE_INDEX.json INDEPENDENT_LOG.txt INDEPENDENT_RESULTS.json INPUT_VERIFICATION.json PACKAGE_INPUT_VERIFICATION.json PACKAGE_SUITE_PROVENANCE.json RETURN.md REVIEW.md SCHEMA_READBACK.json SOURCE_INDEX.json SOURCE_REVIEW.md actual160-to-r6.diff independent008_adapted.py independent_acl_review.py maintenance-ingestion-161.json maintenance008_common.py.normalized.diff results.json verify_package008.py'.split()
    for name in independent:add(REVIEW/name,HERE/'independent-review'/name)
    for name in ('independent-output.txt','independent-results.json'):
        add(REVIEW/'package008-inputs/invocation-tests'/name,HERE/'independent-review/invocation-tests'/name)
    for source in sorted(R2.iterdir()):
        if source.is_file():add(source,HERE/'recovery-r2'/source.name)
    # Old failed proposal is indexed, not copied as another full code/evidence set.
    add(R2/'superseded-baseline-dependent-v1/PREIMAGE_INDEX.json',HERE/'recovery-r2/history/PREIMAGE_INDEX.json')
    r2review='EVIDENCE_INDEX.json PREDECESSOR_READBACK.json RETURN.md INDEPENDENT_FLOW_RESULTS.json INDEPENDENT_FLOW_LOG.txt MINIMUM_SCOPE.md REVIEW.md recovery-review.json independent_flow.py'.split()
    for name in r2review:add(REVIEW/'dryrun-r2'/name,HERE/'independent-review/recovery-r2'/name)
    need(len({str(t) for _,t in mapping})==len(mapping),'duplicate_destination')
    frozen=json.loads(read(CANDIDATE/'DELIVERY_INDEX.json'))
    pinmap={e['path']:e['sha256'] for e in frozen['files']}
    entries=[];contents={};findings=[];classified=[];syntax=[]
    patterns={'private_key':rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
              'provider_key':rb'\b(?:sk-proj-|apikey_)[A-Za-z0-9_-]{20,}',
              'bearer_literal':rb'Bearer\s+[A-Za-z0-9._-]{24,}',
              'credential_literal':rb'(?i)(?:password|api_key|secret|token)\s*[:=]\s*[\x22\x27]([^\x22\x27\r\n]{16,})[\x22\x27]'}
    for source,target in mapping:
        raw=read(source);digest=sha(raw);rel=target.relative_to(REPO).as_posix()
        if source.is_relative_to(CANDIDATE):
            key=source.relative_to(CANDIDATE).as_posix()
            if key in pinmap:need(digest==pinmap[key],'frozen_identity_changed:'+key)
        for rule,pattern in patterns.items():
            for match in re.finditer(pattern,raw):
                item={'path':rel,'rule':rule,'line':raw[:match.start()].count(b'\n')+1,
                      'matched_value_sha256':sha(match.group(0))}
                placeholders={
                    '0b395056da7fe9708894e202e94384674779be08533e3a1428470b488d3bc7d2',
                    'e96c31796d80605b2b705eb8e126b730d3591887b6df0f7410892c0284eedea8',
                    '24cbee2c325c6b152e675079f3c6c47171791f700c58e6e1b6ccc7ecd62bfddc'}
                if rule=='credential_literal' and rel=='runtime/worker/local_worker_client.py' and item['matched_value_sha256'] in placeholders:
                    item['classification']='existing_nonsecret_dryrun_placeholder';classified.append(item)
                else:findings.append(item)
        if target.suffix=='.py':ast.parse(raw,filename=rel);syntax.append(rel)
        mode=stat.S_IMODE(source.stat().st_mode)
        before=None
        if target.exists():
            before=sha(read(target))
            if target.parent==REPO/'runtime/worker':
                need(before in (OLD[target.name],NEW[target.name]),'runtime_preimage_conflict:'+target.name)
                need(digest==NEW[target.name],'runtime_source_mismatch')
                if target.name=='local_worker_client.py':mode=0o755
            else:need(before==digest,'existing_destination_conflict:'+rel)
        entries.append({'source':str(source),'target':rel,'bytes':len(raw),'sha256':digest,
                        'mode':oct(mode),'destination_preimage_sha256':before})
        contents[rel]=raw
    scan={'findings':findings,'classified_nonsecret':classified,'files_scanned':len(entries),
          'limitations':'heuristic literal scan, not proof of absence of every possible secret'}
    (HERE/'IMPORT_SECRET_SCAN.json').write_text(json.dumps(scan,ensure_ascii=False,indent=2)+'\n')
    need(not findings,'unclassified_secret_scan_findings_review_before_copy')
    # Finish every preflight before the first runtime replacement.
    for entry in entries:
        target=REPO/entry['target'];raw=contents[entry['target']]
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists() or sha(read(target))!=entry['sha256']:
            if target.exists():
                need(sha(read(target))==entry['destination_preimage_sha256'],'concurrent_destination_change')
                target.write_bytes(raw)
            else:
                with target.open('xb') as output:output.write(raw)
        os.chmod(target,int(entry['mode'],8))
        need(sha(read(target))==entry['sha256'],'copy_readback_mismatch')
    for name,digest in harness.items():need(sha(read(REPO/name))==digest,'harness_changed')
    document={'schema':'worker161_r2_mechanical_import_v1','observed_utc':datetime.now(timezone.utc).isoformat(),
      'branch':BRANCH,'base_commit':BASE,'files':entries,'file_count':len(entries),
      'total_bytes':sum(e['bytes'] for e in entries),'harness_preserved':harness,
      'excluded':['ZIP','unchanged69 package files','duplicate Cloud runtime including historical private helper',
                  'full160/R4 packages','live databases','secrets','duplicate reviewer inputs',
                  'historical r2 preimage bodies retained externally','008 native result pending Main'],
      'source_pins':NEW,'builder_is_not_reviewer':True,'new_tasks':0,'paid_calls':0,'economic_results':0,
      'r2_concurrency_scope':'Main sole008 issuer plus shared invocation008.lock, not global atomic dedup',
      'main_report_only_at_intake':{'r2_dryrun':'RETURNED_CONFIRMED','ingest_pid':98782,'ingest_state':'IN_FLIGHT_NOT_LOCALLY_VERIFIED'},
      'no_commit_push':True}
    (HERE/'SOURCE_INDEX.json').write_text(json.dumps(document,ensure_ascii=False,indent=2)+'\n')
    (HERE/'FILELIST.txt').write_text(''.join(f"{e['sha256']} {e['bytes']:8d} {e['target']}\n" for e in entries))
    check={'sha_readback_files':len(entries),'syntax_checked_count':len(syntax),'syntax_checked':syntax,
           'harness_preserved':True,'native_test_run':False,'whole_repo_tests_run':False,
           'source_index_sha256':sha((HERE/'SOURCE_INDEX.json').read_bytes())}
    (HERE/'IMPORT_CHECKS.json').write_text(json.dumps(check,indent=2)+'\n')
    print(json.dumps({'files':len(entries),'bytes':document['total_bytes'],'syntax':len(syntax),
                      'secret_findings':len(findings),'index_sha256':check['source_index_sha256']}))

if __name__=='__main__':main()
