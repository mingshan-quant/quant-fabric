"""Freeze one offline delta; later publication receipts stay outside this target."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

HERE=Path(__file__).resolve().parent
LIVE=HERE.parent/'knowledge'
sys.path.insert(0,str(LIVE))
import mac_handoff_pull as pull
from publication_contract import digest,write_json,MISSION

def frozen(path,raw):
    if path.exists():
        if path.read_bytes()!=raw:raise RuntimeError('FROZEN_CONFLICT:'+str(path))
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(raw)

def encode(data):return (json.dumps(data,indent=2,ensure_ascii=True,sort_keys=True)+'\n').encode()

def main():
    target=HERE/'frozen'
    if (target/'manifest.json').exists():
        print('ALREADY_FROZEN '+digest((target/'manifest.json').read_bytes()));return
    now=datetime.now(timezone.utc).isoformat()
    with pull.lock(LIVE/'runtime'):
        for name in ('last-run.json','return-summary.json','pull-state.json'):
            frozen(HERE/'evidence'/('mac-final-'+name),(LIVE/'runtime'/name).read_bytes())
        frozen(HERE/'evidence/mac-final-note.md',pull.ENTRY.read_bytes())
        status=json.loads((LIVE/'runtime/last-run.json').read_text())
        state=json.loads((LIVE/'runtime/pull-state.json').read_text())
        if status.get('reconciliation')!='RECEIVED_RECONCILED_READ_BACK' or digest(pull.ENTRY.read_bytes())!=state['entry_sha256']:
            raise RuntimeError('FINAL_MAC_READBACK_UNPROVEN')
    proc=subprocess.run(['launchctl','print','gui/'+str(__import__('os').getuid())+'/'+pull.LABEL],
                        text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
    safe=[l.strip() for l in proc.stdout.splitlines() if any(x in l for x in ('state =','runs =','last exit code =','run interval =','path ='))]
    frozen(HERE/'evidence/mac-launchagent.json',encode({'at':now,'returncode':proc.returncode,'facts':safe,
           'known_natural_delta_receipt':'2026-09-11T04:33:21.912221+00:00',
           'latest_receipt_mode':'CONTROLLED_VALIDATION_AFTER_SEMANTIC_CORRECTION',
           'no_kickstart_no_new_scheduler':True}))
    tests=sorted((HERE/'evidence').glob('tests-*.json'))[-1]
    test_result=json.loads(tests.read_text())
    hub=sorted((HERE/'evidence').glob('hub-lifecycle-*.json'))[-1]
    h=json.loads(hub.read_text())
    old=h['frozen_files']
    if old['monitor-daily-20260911/manifest.json'].get('sha256')!='eee54e6e79435fafffc68aebe3220778678e6efa37c2d11590bc23c2c11485ea':
        raise RuntimeError('MATURE_TARGET_CONFLICT')
    delivery={'mission':MISSION,'delta':'offline-collaboration-20260911','frozen_at':now,
       'builder':'OpenAI Codex','status':'PARTIAL_DELIVERY_WITH_EXPLICIT_INTERFACE_AND_APPROVAL_GAPS',
       'receipt':'reception-receipt.json','new_root':False,
       'implemented':['bounded existing-record reconciliation in the existing 900-second Mac mirror',
           'one merged return note with first/latest/count/evidence and current readiness',
           'explicit recovery closes historical failures; legacy positive labels are not economic evidence',
           'readback and crash journal reuse; persisted stop; no replay or model execution',
           'hash-bound current approval index, not permanently pinned historical approval'],
       'mature_delivery':{'path':'monitor-daily-20260911','manifest_sha256':old['monitor-daily-20260911/manifest.json']['sha256'],
           'unchanged_standards':True,'independent_acceptance':'NOT_RUN_STOPPED_NATIVE_APPROVAL'},
       'tests':test_result,'recovery':'REAL_HUB_READ_WITH_RESTORED_PREIMAGE_IN_ISOLATED_MAC_NOTE_PASS',
       'runtime':{'hub_services_parent_pid_1':True,'hub_projection_advances_without_persistent_mac_session':True,
           'mac_natural_receive_result':True,'latest_mac_receipt':status,
           'mac_real_poweroff_test':False,'ten_days_natural_observation':False,
           'worker_current':json.loads((LIVE/'runtime/return-summary.json').read_text())['current']['worker']},
       'capability_gap':{'official_cli':'codex-cli 0.153.4',
           'official_default_control_socket':'ABSENT_DAEMON_VERSION_CANNOT_CONNECT',
           'named_control_socket_in_running_codex_processes':'NOT_OBSERVED_LSOF_UNIX',
           'exact_session':'019e40ff-ce83-7791-9a83-5768cfa08586',
           'account_device_quota_pause_binding':'NOT_PROVED_NO_AUTOMATIC_MODEL_START_ENABLED',
           'new_daemon_or_background_model_session':False},
       'economic_evidence_delta':0,'new_economic_attempts':0,'gates':h['gates'],
       'source_status':'SAVED_ON_MAC_AND_HUB_WITH_RECEPTION_HASH',
       'google_session_publication':'RECEIPT_FOLLOWS_OUTSIDE_FROZEN_TARGET',
       'hub_unattended_google':'EXISTING_DEFAULT_GRANT_GAP_NO_CREDENTIAL_MOVEMENT',
       'independent_acceptance':'NOT_PERFORMED_BY_BUILDER',
       'remaining':['qualified Hermes acceptance when Owner confirms native approval availability',
           'supported exact-session automatic model control with observable identity/quota/stop',
           'natural multi-day observation; future Worker recovery verified by existing dispatch owner',
           'Google unattended authorization remains separately unmet'],
       'owner_action_now':'NONE_REQUIRED_FOR_READ_ONLY_SYNC_OR_EXISTING_HUB_WORK',
       'owner_action_later':'Confirm Mac availability for the existing native approval when convenient; no automatic restart',
       'no_new_scheduler_no_economic_trial_no_daily_time_change':True}
    package={'mission':MISSION,'scope':'OFFLINE_DELTA_ONLY_NOT_ADDED_TO_MATURE_STANDARD',
       'acceptor':'cloud-hub-01/Hermes independent context','status':'NOT_RUN',
       'entrypoint':'approval-20260910-055218/launch_attended_review.py',
       'entrypoint_state':'STOPPED_DO_NOT_EXECUTE_UNTIL_OWNER_CONFIRMS_AVAILABILITY',
       'mature_separate_package':'monitor-daily-20260911/independent_acceptance_package.json',
       'mature_package_sha256':old['monitor-daily-20260911/independent_acceptance_package.json']['sha256'],
       'required_checks':['verify manifest and actual local mirror module identities',
           'independently recompute merged counts and recovery from the referenced raw Hub ledgers',
           'exercise ten-day/cross-date/recovery/cancel/expiry cases in isolation',
           'crash after note replace then reconcile without duplicate write effects',
           'verify STOPPED survives process restart and no transport/model is invoked',
           'verify historical recovery/positive labels are not open failures or new economic evidence',
           'verify changed approval references fail closed and do not revive stopped sessions',
           'run the preimage read/update/readback recovery procedure in an isolated note',
           'inspect actual natural mirror receipt; do not call it model delegation or final acceptance',
           'leave automatic-model entry and natural multi-day observation explicitly unproved'],
       'economic_synthetic_fixtures':'FORBIDDEN_FROM_ECONOMIC_LEDGER',
       'no_mac_access':'Inspect code and isolated portable tests; do not invent Mac execution evidence',
       'canonical_consumption_receipt':'MUST_BE_NEW_ACCEPTOR_OWNED_NOT_BUILDER_WRITTEN'}
    frozen(target/'builder_delivery.json',encode(delivery));frozen(target/'independent_acceptance_package.json',encode(package))
    for name in ('README.md','received-contract.txt','owner-source-excerpt.md','received-sop.md','reception-receipt.json',
                 'test_offline_reconcile.py','run_tests.py','restore_probe.py','install_delta.py','hub_verify.py','capture_hub.py','runtime_probe.py'):
        frozen(target/name,(HERE/name).read_bytes())
    for directory in ('stage','preimage','evidence'):
        for path in sorted((HERE/directory).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                frozen(target/directory/path.relative_to(HERE/directory),path.read_bytes())
    manifest={'schema':'quant-fabric-frozen-delivery/v1','mission':MISSION,'delta':delivery['delta'],'frozen_at':now,
        'files':[{'path':str(p.relative_to(target)),'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size}
                 for p in sorted(target.rglob('*')) if p.is_file()],
        'hash_scope':'EXACT_FROZEN_FILE_BYTES_NOT_CURRENT_RUNTIME_OR_ACCEPTANCE',
        'independent_acceptance':False}
    frozen(target/'manifest.json',encode(manifest))
    zip_path=HERE/'offline-collaboration-frozen.zip'
    with zipfile.ZipFile(zip_path,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(target.rglob('*')):
            if p.is_file():z.write(p,str(p.relative_to(target)))
    result={'frozen_manifest_sha256':digest((target/'manifest.json').read_bytes()),
            'builder_delivery_sha256':digest((target/'builder_delivery.json').read_bytes()),
            'zip_sha256':digest(zip_path.read_bytes()),'bytes':zip_path.stat().st_size}
    frozen(HERE/'frozen-receipt.json',encode(result));print(json.dumps(result))

if __name__=='__main__':main()
