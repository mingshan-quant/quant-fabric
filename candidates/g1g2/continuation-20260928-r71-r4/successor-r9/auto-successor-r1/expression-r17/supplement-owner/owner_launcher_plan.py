"""Pure owner/launcher CAS planning. No service control, native call or Root writes."""
import hashlib
import json
from pathlib import Path
import shlex

ROOT = Path('/opt/quant-fabric')
BASE = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OLD = BASE/'finite-migration-r13/review-r13'
NEW = BASE/'expression-r17/review'
SUPPLEMENT = BASE/'expression-r17/supplement-owner'
EVIDENCE_SHA = '5512734d234b6cb2eea369059023ff7f9d3edcf4fc4a969235b1b247d89aaf31'
LAUNCHERS = (
    ROOT/'06_services/cloud-hub-api/run.sh', ROOT/'06_services/cloud-hub-api/run-tls.sh',
    Path('/etc/cron.d/quant-fabric-research-observer'),
    Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'),
)
ENTRIES = (
    ROOT/'06_services/cloud-hub-api/main.py', ROOT/'06_services/cloud-hub-api/venv/bin/uvicorn',
    ROOT/'10_scripts/observer_candidate_bridge.py', ROOT/'10_scripts/self_operating_daemon.py',
)
SERVICES = ('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service')


def require(ok, reason):
    if not ok: raise ValueError('owner_supplement:' + reason)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def load_capture(path):
    raw=Path(path).read_bytes()
    require(len(raw)<=4194304 and sha(raw)==EVIDENCE_SHA,'explicit_capture_identity')
    result=json.loads(raw)
    require(result['Root_writes'] is False and result['service_stops'] is False
            and result['native_calls']==0,'readonly_capture')
    return result


def reference(entry):
    path=Path(entry['path'])
    require(path.is_relative_to(ROOT),'Root_reference')
    return dict(path=str(path.relative_to(ROOT)),sha256=entry['sha256'])


def prefix(scope, owner):
    return ' '.join(map(str,(ROOT/'06_services/cloud-hub-api/venv/bin/python','-B',
        ROOT/'10_scripts/research_consumer_bootstrap.py','--root',ROOT,'--scope',scope['path'],
        '--scope-sha256',scope['sha256'],'--owner-scope',owner['path'],
        '--owner-scope-sha256',owner['sha256'])))


def replace_prefix(raw, before, after, entry):
    old,new=before.encode(),after.encode()
    require(raw.count(old)==1 and new not in raw,'exact_single_old_prefix')
    require(raw.count(old+b' --entry '+str(entry).encode())==1,'unchanged_owner_entry')
    result=raw.replace(old,new,1)
    require(result.count(new)==1 and old not in result,'single_new_prefix')
    # Every byte outside this ONE literal prefix remains untouched.
    start=raw.index(old)
    require(raw[:start]==result[:start] and raw[start+len(old):]==result[start+len(new):],
            'launcher_suffix_preserved')
    require(shlex.split(after)[0:5]==shlex.split(before)[0:5],'transport_unchanged')
    return result


def build(capture):
    files={row['path']:row for row in capture['files']}
    require(len(files)==len(capture['files']),'duplicate_capture_paths')
    for row in files.values():
        raw=row['text'].encode()
        require(len(raw)==row['bytes'] and sha(raw)==row['sha256'],'capture_file_identity')
    old_scope_entry=files[str(OLD/'consumer_migration_scope.json')]
    new_scope_entry=files[str(NEW/'consumer_migration_scope.json')]
    owner_entry=files[str(OLD/'consumer_owner_scope.json')]
    owners=json.loads(owner_entry['text'])
    old_manifest=json.loads(files[str(OLD/'manifest.json')]['text'])
    new_manifest=json.loads(files[str(NEW/'manifest.json')]['text'])
    old_scope=json.loads(old_scope_entry['text']);new_scope=json.loads(new_scope_entry['text'])
    require(old_manifest['consumer_owner_scope']==owners and old_manifest['consumer_migration_scope']==old_scope,
            'original_signed_owner_scope')
    require(new_manifest['consumer_migration_scope']==new_scope
            and new_scope['schema_version']=='research_supply_consumer_migration_v2_expression',
            'accepted_v2_scope')
    require(capture['root_source21_pins']==old_scope['replacement_source_pins']
            ==new_scope['original_source_pins'],'current_original_source21_CAS')
    require(set(new_scope['replacement_source_pins'])==set(capture['root_source21_pins']),'same_21_closure')
    require(new_scope['replacement_source_pins']['research_consumer_bootstrap.py']
            ==capture['root_source21_pins']['research_consumer_bootstrap.py'],'unchanged_bootstrap')
    expected=dict(owners['entrypoints'])
    for row in owners['import_modules'].values():
        require(expected.get(row['path'],row['sha256'])==row['sha256'],'overlapping_owner_pin')
        expected[row['path']]=row['sha256']
    require(expected==capture['owner_pins'],'same_original_owners_observed')
    require(set(owners['import_modules'])=={'main','uvicorn'}
            and all(str(e) in owners['entrypoints'] for e in ENTRIES),'same_launch_owner_set')
    owner_ref=dict(path=owner_entry['path'],sha256=owner_entry['sha256'])
    old_ref=dict(path=old_scope_entry['path'],sha256=old_scope_entry['sha256'])
    new_ref=dict(path=new_scope_entry['path'],sha256=new_scope_entry['sha256'])
    before_prefix=prefix(old_ref,owner_ref);after_prefix=prefix(new_ref,owner_ref)
    artifacts={};rows=[]
    for path,entry in zip(LAUNCHERS,ENTRIES):
        source=files[str(path)];before=source['text'].encode()
        after=replace_prefix(before,before_prefix,after_prefix,entry)
        relative='launchers/'+str(path).lstrip('/')
        artifacts[relative]=after
        rows.append(dict(target=str(path),entry=str(entry),mode=source['mode'],
            expected_before_sha256=sha(before),expected_after_sha256=sha(after),
            preimage_file='preimage/'+str(path).lstrip('/'),
            staged_file=str((SUPPLEMENT/relative).relative_to(ROOT)),bytes_after=len(after)))
    registry=files[str(ROOT/'09_configs/research_programs_v1.json')]
    pointer=json.loads(registry['text'])['development_supply']
    require(pointer.get('enabled') is True and {k:pointer[k] for k in ('path','sha256')}==new_scope['policy']
            and 'consumer_migration' not in pointer,'current_policy10_not_yet_migrated')
    receiver=files[str(ROOT/'09_configs/research_settlement_receiver.json')]
    helper=files[str(BASE/'finite-migration-r13/deploy_accepted.py')]
    resource=new_manifest['scoped_review_resource']
    plan=dict(schema_version='accepted_v2_owner_launcher_transition_candidate_v1',
        status='CANDIDATE_NOT_SUPPLEMENT_QUALIFIED_NOT_DEPLOYED',capture_sha256=EVIDENCE_SHA,
        captured_at_utc=capture['at_utc'],old_prefix=before_prefix,new_prefix=after_prefix,
        old_scope=old_ref,new_scope=new_ref,owner_scope=owner_ref,owner_scope_reuse='EXACT_ORIGINAL_BYTES_AND_PATH',
        owner_pins=expected,launchers=rows,services=list(SERVICES),
        current_CAS=dict(source21_before=capture['root_source21_pins'],source21_after=new_scope['replacement_source_pins'],
            registry_before=reference(registry),receiver_config_before=reference(receiver),
            launchers_before={str(path):files[str(path)]['sha256'] for path in LAUNCHERS}),
        original_helpers=dict(module=reference(helper),
            reuse=['atomic','restore_files','stop_owners','owner_readiness_budget','start_owners_serialized','recover_after_failure'],
            not_reusable_unchanged=['launchers','trusted_acceptance','require_receiver_quiescence','main']),
        original_signed_owner_manifest=reference(files[str(OLD/'manifest.json')]),
        original_r17_manifest=reference(files[str(NEW/'manifest.json')]),
        observed_acceptance=capture['acceptance_verified'],
        receiver_expression_compatibility=new_manifest['receiver_expression_compatibility'],
        existing_scoped_resource=dict(runtime=resource['runtime'],limits=resource['limits'],
            purposes=resource['purposes'],expires_at=resource['expires_at'],authority_for_supplement=False),
        restore_contract=dict(fenced=True,registry_must_equal_exact_before_or_after=True,
            touched_paths_must_equal_known_before_or_after=True,restore_modes=True,database_restore=False,
            restart_order='HTTP_READY_THEN_TLS_AND_SCHEDULER',restart_budget_seconds=90,stop_budget_seconds=105),
        required_Main_gates=['genuine_supplement_owner_launcher_acceptance',
            'current_CAS_recheck_inside_original_locks_after_quiesce',
            'Main_current_native_terminal_inventory_and_no_queued_jobs',
            'all_21_staged_replacement_pins_and_same_owner_pins_verified',
            'code_scope_pointer_and_all_four_launchers_switched_as_one_fenced_transition',
            'authenticated_receiver_binding_and_Main_resource_runtime_not_old_R16_identity',
            'native_migration_material_renderer_and_unchanged_owner_startup_preflight',
            'read_only_runtime_probe_then_HTTP_TLS_scheduler_readiness'],
        Root_writes=False,service_stops=False,new_resource=False,new_policy=False,quota_reset=False)
    return plan,artifacts,owner_entry['text'].encode(),files


def check_cas(plan,read):
    """Read callable is Main's bounded physical reader. No write or process control."""
    checks=dict(plan['current_CAS']['launchers_before'])
    checks.update(plan['owner_pins'])
    checks.update({str(ROOT/'10_scripts'/name):pin for name,pin in plan['current_CAS']['source21_before'].items()})
    for key in ('registry_before','receiver_config_before'):
        ref=plan['current_CAS'][key];checks[str(ROOT/ref['path'])]=ref['sha256']
    for ref in (plan['old_scope'],plan['new_scope'],plan['owner_scope']):checks[ref['path']]=ref['sha256']
    for path,pin in checks.items():require(sha(read(Path(path)))==pin,'CAS_changed:'+path)
    return checks


def checked_restore(original,old,registry,before,after,known_after):
    """Additional touched-file CAS before calling unchanged R13 restore_files."""
    require(original.raw(registry) in (before,after),'restore_registry_conflict')
    require(set(old)==set(known_after),'restore_target_set')
    for path,item in old.items():
        before_raw=None if item is None else item[0]
        current=original.raw(path) if path.exists() else None
        require(current in (before_raw,known_after[path]),'restore_touched_file_conflict:'+str(path))
    original.restore_files(old,registry,before,after)
