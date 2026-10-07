"""Offline R4-r2 maintenance successor. Explicit --build; no imports of API/deployer."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent
REMOTE = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007'
SCOPE_DIR = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1/review-v2'
MAIN = '/opt/quant-fabric/06_services/cloud-hub-api/main.py'
OLD_MAIN = '41702f5c628ea7e0a83c9a26ed2d0662a454952c99b7e59959c96028e4ff7a94'
NEW_MAIN = '3d7b30de943a0dcc6971aec8752bcc764712c15ecda153ba1e1488be8dd4e407'
OLD_OWNER = 'e52f802b83a40fc79d4a254ef6ae79405d1cc5d3214c2370bc1773da2135580e'
LOADED_OWNER = '5fb6bdd6ea78514ef66a401c0b3359156cdbcfc56095d69663f51a15a785b187'
SCOPE_SHA = 'f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3'
R3_MANIFEST = '11251cd972d47cbb1cb331aabd11626912e0883f065182a082feb78c95a9257c'
SOURCE_REVIEW_SHA = '0a203638a03da7fb39e8c2c529401e5f7d127f813a3df416b473052c6fecc45a'
FILES = (
    ('api-run-candidate.sh','/opt/quant-fabric/06_services/cloud-hub-api/run.sh',
     '3891128354c1ad1ddb04f649a27e5fca4e47030a9b312a5e4cfea12cdf8b9b9a'),
    ('api-run-tls-candidate.sh','/opt/quant-fabric/06_services/cloud-hub-api/run-tls.sh',
     '35bdab531798fbe21c383b8023793dd08453a6d2a74270a548660a48be9d308e'),
    ('observer-launcher-candidate','/etc/cron.d/quant-fabric-research-observer',
     '67ad8347c512e66048b7c7b8696df064e0697f481daa6cf708ae1547d0a52fa9'),
    ('daemon-launcher-candidate.conf','/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf',
     '387e676d40a02f616e63b52cab7fefe4858131a962756ceacf46ddd4b45afcdc'),
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(path, expected):
    need(path.is_absolute() and path.resolve() == path and path.is_file()
         and path.stat().st_size < 1048576, 'bounded_physical_input_required')
    raw = path.read_bytes()
    need(sha(raw) == expected, 'input_hash_mismatch:' + path.name)
    return raw


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def render(base):
    review_raw = checked(base/'api-pending-review-r1/r2/review.json', SOURCE_REVIEW_SHA)
    review = json.loads(review_raw)
    need(review.get('schema') == 'qf_independent_pending_activation_review_v1'
         and review.get('verdict') == 'QUALIFIED_SOURCE_ONLY_AFFECTED_SCOPE'
         and review.get('source_sha256') == NEW_MAIN
         and review.get('baseline_sha256') == OLD_MAIN
         and review.get('blocking_findings') == [], 'source_review_not_qualified')
    prior = json.loads(checked(base/'api-guard-binding-r3/manifest.json',R3_MANIFEST))
    old_raw = checked(base/'api-guard-binding-r3/consumer_owner_scope.json',OLD_OWNER)
    old = json.loads(old_raw)
    loaded_raw = checked(base/'consumer-owner-scope-preimage.json',LOADED_OWNER)
    loaded = json.loads(loaded_raw)
    need(len(old['entrypoints']) == 10 and len(old['import_modules']) == 2, 'owner_count')
    expected_old = copy.deepcopy(loaded)
    expected_old['entrypoints'][MAIN] = expected_old['import_modules']['main']['sha256'] = OLD_MAIN
    need(old == expected_old, 'unexpected_loaded_to_disk_owner_delta')
    new = copy.deepcopy(old)
    need(old['entrypoints'][MAIN] == old['import_modules']['main']['sha256'] == OLD_MAIN, 'old_main_pin')
    new['entrypoints'][MAIN] = new['import_modules']['main']['sha256'] = NEW_MAIN
    new_raw = encoded(new)
    before = '--owner-scope ' + REMOTE + '/api-guard-binding-r3/consumer_owner_scope.json --owner-scope-sha256 ' + OLD_OWNER
    after = '--owner-scope ' + REMOTE + '/api-guard-binding-r4-r2/consumer_owner_scope.json --owner-scope-sha256 ' + sha(new_raw)
    outputs = {
        'consumer_owner_scope.json':new_raw,
        'source-review.json':review_raw,
        'preimages/consumer_owner_scope.json':old_raw,
        'preimages/daemon-loaded-owner.json':loaded_raw,
        'preimages/main.py':checked(base/'pending-activation-r1/main.41702.preimage.py',OLD_MAIN),
        'main.py':checked(base/'pending-activation-r1/main.pending-activation-r2.py',NEW_MAIN),
    }
    rows = []
    for name,target,pin in FILES:
        row = next((r for r in prior['launchers'] if r['target']==target),{})
        need(row.get('candidate')==name and row.get('candidate_sha256')==pin,'r3_launcher_pin')
        raw = checked(base/'api-guard-binding-r3'/name,pin)
        need(raw.count(before.encode())==1 and
             ('--scope '+SCOPE_DIR+'/consumer_migration_scope.json --scope-sha256 '+SCOPE_SHA).encode() in raw,
             'original_scope_or_owner_argument')
        candidate = raw.replace(before.encode(),after.encode())
        need(candidate.replace(after.encode(),before.encode())==raw,'launcher_delta')
        outputs[name] = candidate
        outputs['preimages/'+name] = raw
        rows.append(dict(target=target,candidate=name,
                         preimage='api-guard-binding-r4-r2/preimages/'+name,
                         preimage_sha256=pin,candidate_sha256=sha(candidate)))
    manifest = dict(
        schema='qf_api_installer_guard_binding_candidate_v1',
        status='CANDIDATE_NOT_ACCEPTED_NOT_DEPLOYED',
        old_main_sha256=OLD_MAIN,new_main_sha256=NEW_MAIN,
        old_owner_scope_sha256=OLD_OWNER,new_owner_scope_sha256=sha(new_raw),
        old_owner_scope_path=REMOTE+'/api-guard-binding-r3/consumer_owner_scope.json',
        new_owner_scope_path=REMOTE+'/api-guard-binding-r4-r2/consumer_owner_scope.json',
        unchanged_research_migration_scope_path=SCOPE_DIR+'/consumer_migration_scope.json',
        unchanged_research_migration_scope_sha256=SCOPE_SHA,
        daemon_loaded_owner_scope_path=SCOPE_DIR+'/consumer_owner_scope.json',
        daemon_loaded_owner_scope_sha256=LOADED_OWNER,
        daemon_restart_authorized=False,
        source_review_sha256=SOURCE_REVIEW_SHA,
        daemon_dependencies_unchanged=True,
        owner_scope_change=['entrypoints:'+MAIN,'import_modules:main:sha256'],
        launchers=rows,other_entrypoints_and_modules_unchanged=True,
        frozen_acceptance_rewritten=False,funding_or_research_authority_granted=False,
        owner_authority_statement='Successor binding for this existing Owner-authorized zero-paid maintenance batch only; no Root, research permission or formal acceptance change.',
        production_action='NONE_BUILD_ONLY',
        required_before_deploy='independent API3d7, binding and exact deployer review; fresh live CAS/exclusion; inherited R3 recovery and stable observation')
    outputs['manifest.json'] = encoded(manifest)
    return outputs


def build(base):
    outputs = render(base)
    out = base/'api-guard-binding-r4-r2'
    need(out.resolve()==out,'physical_output_directory_required')
    # Validate every existing output before writing anything; never replace drift.
    for name,raw in outputs.items():
        path = out/name
        if os.path.lexists(path):
            need(checked(path,sha(raw))==raw,'immutable_output_drift')
    for name,raw in outputs.items():
        path = out/name
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            with path.open('xb') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
            fd = os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
    return {name:sha(raw) for name,raw in outputs.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',action='store_true')
    args = parser.parse_args()
    need(args.build,'explicit_offline_build_required')
    print(json.dumps(build(BASE),indent=2))
