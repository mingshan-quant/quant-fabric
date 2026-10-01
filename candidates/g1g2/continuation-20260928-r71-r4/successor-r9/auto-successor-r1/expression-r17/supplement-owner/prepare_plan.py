"""Main-called R18 owner/launcher freezer; never invokes services or a native actor."""
import base64
import hashlib
import json
from pathlib import Path

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OLD=BASE/'finite-migration-r13/review-r13'
LAUNCHERS=(ROOT/'06_services/cloud-hub-api/run.sh',ROOT/'06_services/cloud-hub-api/run-tls.sh',
    Path('/etc/cron.d/quant-fabric-research-observer'),
    Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'))
ENTRIES=(ROOT/'06_services/cloud-hub-api/main.py',ROOT/'06_services/cloud-hub-api/venv/bin/uvicorn',
    ROOT/'10_scripts/observer_candidate_bridge.py',ROOT/'10_scripts/self_operating_daemon.py')

def require(ok,reason):
    if not ok:raise ValueError('r18_owner_plan:'+reason)
def raw(path):
    require(path.is_absolute() and path.resolve()==path and path.is_file() and path.stat().st_size<=1048576,'physical_file')
    return path.read_bytes()
def sha(data):return hashlib.sha256(data).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()
def freeze(path,data):
    data=data if isinstance(data,bytes) else encoded(data)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():require(raw(path)==data,'frozen_conflict:'+str(path))
    else:
        with path.open('xb') as stream:stream.write(data)
def prefix(scope,owner):
    return f'{ROOT}/06_services/cloud-hub-api/venv/bin/python -B {ROOT}/10_scripts/research_consumer_bootstrap.py --root {ROOT} --scope {scope["path"]} --scope-sha256 {scope["sha256"]} --owner-scope {owner["path"]} --owner-scope-sha256 {owner["sha256"]}'

def prepare(HERE):
    HERE=Path(HERE);out=HERE/'review'
    require(HERE==BASE/'expression-r17/rollout-r18','exact_rollout_directory')
    old_owner_path=OLD/'consumer_owner_scope.json';old_scope_path=OLD/'consumer_migration_scope.json'
    owners=json.loads(raw(old_owner_path));original=json.loads(raw(OLD/'manifest.json'))
    require(original['consumer_owner_scope']==owners,'original_signed_owner_binding')
    owner_before=encoded(owners)
    require(owner_before==raw(old_owner_path),'original_owner_encoding')
    checked_owner_pins=dict(owners['entrypoints'])
    for ref in owners['import_modules'].values():checked_owner_pins[ref['path']]=ref['sha256']
    for path,pin in checked_owner_pins.items():require(sha(raw(Path(path)))==pin,'unchanged_owner:'+path)
    # Production owners are byte-identical; only the required R18 read-only probe
    # is a new checked entry. That addition is explicitly qualified in the supplement.
    probe=HERE/'runtime_probe.py';owners['entrypoints'][str(probe)]=sha(raw(probe))
    owner_path=out/'consumer_owner_scope.json';freeze(owner_path,owners)
    new_scope_path=out/'consumer_migration_scope.json';scope=json.loads(raw(new_scope_path))
    require(scope['schema_version']=='research_supply_consumer_migration_v2_expression','v2_scope')
    old_scope=dict(path=str(old_scope_path),sha256=sha(raw(old_scope_path)))
    old_owner=dict(path=str(old_owner_path),sha256=sha(owner_before))
    new_scope=dict(path=str(new_scope_path),sha256=sha(raw(new_scope_path)))
    new_owner=dict(path=str(owner_path),sha256=sha(raw(owner_path)))
    before=prefix(old_scope,old_owner);after=prefix(new_scope,new_owner)
    rows=[];preimages={}
    for target,entry in zip(LAUNCHERS,ENTRIES):
        data=raw(target);old=before.encode();new=after.encode()
        require(data.count(old)==1 and new not in data,'exact_old_prefix:'+str(target))
        require(data.count(old+b' --entry '+str(entry).encode())==1,'same_entry:'+str(target))
        replacement=data.replace(old,new,1)
        staged=HERE/'launcher-after'/str(target).lstrip('/')
        freeze(staged,replacement)
        rows.append(dict(target=str(target),entry=str(entry),mode=target.stat().st_mode&0o777,
            before_sha256=sha(data),after_sha256=sha(replacement),
            staged_path=str(staged.relative_to(ROOT))))
        preimages[str(target)]=dict(sha256=sha(data),mode=target.stat().st_mode&0o777,
                                  base64=base64.b64encode(data).decode())
    freeze(out/'launcher-preimages.json',preimages)
    plan=dict(schema_version='qualified_r18_owner_launcher_plan_v1',old_prefix=before,new_prefix=after,
        old_scope=old_scope,new_scope=new_scope,old_owner_scope=old_owner,new_owner_scope=new_owner,
        unchanged_production_owner_pins=checked_owner_pins,new_probe_entry={str(probe):sha(raw(probe))},
        launchers=rows,before_sha256={r['target']:r['before_sha256'] for r in rows},
        after_sha256={r['target']:r['after_sha256'] for r in rows},
        preimages=dict(path=str((out/'launcher-preimages.json').relative_to(ROOT)),
                      sha256=sha(raw(out/'launcher-preimages.json'))),
        receiver_config_unchanged=dict(path='09_configs/research_settlement_receiver.json',
            sha256=sha(raw(ROOT/'09_configs/research_settlement_receiver.json'))),
        history_capture_requirement=19,independent_acceptance=False,Root_switch=False,
        original_owners_recovery_required=True,no_database_restore=True)
    freeze(out/'launcher-plan.json',plan)
    return plan
