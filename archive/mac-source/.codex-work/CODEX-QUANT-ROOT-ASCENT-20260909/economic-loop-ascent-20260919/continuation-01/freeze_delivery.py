"""Freeze one current continuation target, with scoped runtime evidence."""
import datetime
import base64
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def stage_custody(paths):
    payload={str(p.relative_to(B)):base64.b64encode(p.read_bytes()).decode() for p in paths}
    return run('BASE='+repr(REMOTE)+'\nPAYLOAD='+repr(payload)+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from research_development_supply import frozen
B=Path(BASE);out=[]
for name,value in PAYLOAD.items():
 p=B/name;assert p.is_relative_to(B) and '..' not in Path(name).parts and not p.is_symlink()
 raw=base64.b64decode(value);h=hashlib.sha256(raw).hexdigest();extra={}
 if p.exists() and p.read_bytes()!=raw:
  previous=p.read_bytes()
  extra={'logical_path':str(p),'existing_original':{'path':str(p),'sha256':hashlib.sha256(previous).hexdigest(),'bytes':len(previous)},'custody_reason':'Distinct existing Hub original and Mac received bytes; neither overwritten'}
  try:extra['json_semantically_equal']=json.loads(previous)==json.loads(raw)
  except (ValueError,UnicodeDecodeError):extra['json_semantically_equal']=None
  p=B/'frozen/input-custody'/h/name
 frozen(p,raw)
 out.append({'path':str(p),'sha256':h,'bytes':len(raw),**extra})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''',180)

def main():
    assert not (B/'frozen/identity.json').exists(), 'do_not_rewrite_frozen_delivery'
    chain=sorted((B/'chain-evidence').glob('*.json'))[-1]
    names=['MISSION.received.md','SOP.received.md','intake-receipt.json','intake-hub-receipt.json',
      'initial-p0.json','DELIVERY.md','operations-deployment.json','execution-readiness-deployment.json',
      'installed-readiness-behavior-r3.json','native-tests-f7f7bf0bede36f56.json',
      'native-tests-f7f7bf0bede36f56.zip','supply-install.json','supply-activate.json',
      'supply-policy-path-correction.json','base-source-reconciliation.json',
      'worker122-dry-run.json','worker122-dry-run-r2.json','worker122-publish-r2.json',
      'worker-proposal-parity/revision122/DELIVERY.json',
      'worker-proposal-parity/revision122/release122/RECEIPT.json',
      'worker-proposal-parity/revision122/tests-python-linux-final.json',
      'worker-proposal-parity/revision122/tests-python-mac-final.json',
      'worker-proposal-parity/revision122/tests-official-runtime-mac-final.json',
      'worker-proposal-parity/revision122/test_parity.py',
      'worker-proposal-parity/revision122/test_official_runtime.mjs',
      'worker-publication/delivery-v122.json',
      'operations/README.md','operations/delivery-manifest.json','operations/native-validation-final.json',
      'operations/optional-cleanup-audit.json','operations/observer-cron-proof.json',
      'operations/test_operations.py','execution-readiness/HANDOFF.md',
      'execution-readiness/test_native_startup.py','execution-readiness/test_durable_existing_fixture.py',
      'execution-readiness/durable-existing-fixture-tests.json',
      'verify_installed_readiness.py','review.instructions.md','collect_chain.py',
      'preflight124-raw-inspection.json','worker123-publish.json','worker124-publish.json',
      'worker125-publish.json','worker125-dry-run.json','preflight125-admission.json',
      'worker125-closure-proof.json','worker125-repair/release125/RECEIPT.json',
      'worker-publication/targets/v125/delivery-staged-v125.json',
      'worker-publication/targets/v125/publish_worker_v125.py',
      'repair_allocation125.py','test_repair_allocation125.py']
    names += ['worker126-publish.json','worker127-publish.json','worker128-publish.json',
      'preflight126-raw-inspection.json','preflight127-raw-inspection.json',
      'preflight128-raw-inspection.json','same-allocation-repair1-v128.json',
      'repair_allocation128.py','test_repair_allocation128.py','activate_repaired_supply128.py',
      'runtime-pin-review/REVIEW.json','worker128-diagnostic/release128/RECEIPT.json',
      'worker-publication/targets/v128/delivery-staged-v128.json',
      'report-boundary-deployment.json','report-boundary-r2-deployment.json',
      'report-late-initial-delivery.json','report-native-sent-replay.json',
      'knowledge-interim-connector-readback.json','repair128-optimized-tests.json',
      'worker128-activation-observation-01.json','repair1-final-settlement-observation.json',
      'supply-r3-qualify.json','supply-r3-install.json','deploy_supply_r3.py',
      'worker129-stage.json','worker129-dry-run.json','worker129-publish.json',
      'deploy_worker129.py','preflight129-admission.json','preflight129-raw-inspection.json',
      'admit_preflight129.py','collect_preflight129.py','model-completion-repair/DELIVERY.json']
    names += ['deploy_supply_r4.py','supply-r4-qualify.json','supply-r4-install.json',
      'activate_repaired_supply129.py','repair2-native-tests.json',
      'repair2-transaction-native-tests.json','same-allocation-repair2-v129.json',
      'repair2-idempotent-native-reconciliation.json']
    paths=[B/n for n in names]+[chain]
    for folder in ('supply-frozen-r2','supply-inputs','supply-tests','recovery-package',
                   'execution-readiness/read-only-followup','worker125-integration-tests',
                   'worker-publication/targets/v125/exact-tests',
                   'worker126-integration-tests','worker127-integration-tests',
                   'worker128-integration-tests','worker-publication/targets/v128/exact-tests',
                   'terminal-release-integrity/revision2',
                   'terminal-release-integrity/deployment/main-receipts',
                   'terminal-release-integrity/report-migration',
                   'report-boundary','report-boundary-r2','natural-delivery-audit','runtime-pin-review/guard',
                   'terminal-release-integrity/report-migration-diagnosis',
                   'runtime-pin-review/fixture','supply-preflight-review'):
        paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and
                     '__pycache__' not in p.parts and p.suffix in ('.json','.md','.py','.mjs','.txt'))
    paths.extend(p for p in (B/'runtime-pin-review').glob('*') if p.is_file())
    paths.extend(p for p in (B/'runtime-pin-review/official').rglob('*') if p.is_file())
    paths.extend(p for p in (B/'supply-repair-r3').rglob('*') if p.is_file() and
                 '__pycache__' not in p.parts)
    for folder in ('supply-completion-r4','repair2-preparation','repair2-transaction-control'):
        paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and
                     '__pycache__' not in p.parts)
    model_delivery=json.loads((B/'model-completion-repair/DELIVERY.json').read_bytes())
    for row in model_delivery['evidence']+[model_delivery['publisher'],model_delivery['publisher_delivery'],model_delivery['baseline_readonly']]:
        path=B/row['path']
        if sha(path.read_bytes())!=row['sha256']:
            raise RuntimeError('model_delivery_reference_changed:'+row['path'])
        paths.append(path)
    worker_delivery=json.loads((B/'worker-publication/targets/v129/delivery-staged-v129.json').read_bytes())
    for row in worker_delivery['support']+worker_delivery['stage']:
        path=B/row['path']
        if sha(path.read_bytes())!=row['sha256']:
            raise RuntimeError('worker_delivery_reference_changed:'+row['path'])
        paths.append(path)
    assert (B/'recovery-package/RECOVERY.md').is_file(), 'recovery_package_pending'
    paths=sorted(set(paths));assert all(p.is_file() for p in paths)
    staged=stage_custody(paths);save('freeze-input-stage.json',staged)
    expected={x['target']:x['candidate']['sha256'] for x in json.loads((B/'operations-deployment.json').read_bytes())['changes']}
    for x in json.loads((B/'supply-install.json').read_bytes())['changes']:
        expected['/opt/quant-fabric/10_scripts/'+x['name']]=x['sha256']
    for x in json.loads((B/'supply-r3-install.json').read_bytes())['changes']:
        expected['/opt/quant-fabric/'+x['target']]=x['candidate_sha256']
    r4=json.loads((B/'supply-r4-install.json').read_bytes())
    expected[r4['target']]=r4['candidate_sha256']
    expected['/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.8-20260902T001001+0800/freqtrade/freqtradebot.py']='ee277a89483d6c6f8e5d95e94ced71531973e51bd4aa242675fb92ec88246321'
    expected['/opt/quant-fabric/06_services/cloud-hub-api/main.py']='a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167'
    expected['/opt/quant-fabric/10_scripts/reporting_snapshot.py']='08bcb6963aa0103136356927d093247ba5fb58fc045761d9611f64c6971e5c76'
    expected['/opt/quant-fabric/10_scripts/operating_report.py']='51fc2291b0c75417113c12905b15487542f5aa255a6f27676e86a34ececaec75'
    inventory=run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(expected)+r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
files=[]
for name,digest in EXPECTED.items():
 item=ref(Path(name));assert item['sha256']==digest,('deployment_changed',name)
 files.append(item)
assert ref(R/'00_root_seed/current_root_package.json')['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
preimages=[]
for folder in ('supply-deployment','operations/preimage','execution-readiness-deployment','base-source-reconciliation/preimage',
               'terminal-release-integrity/deployment/transactions','report-boundary/deployment',
               'report-boundary-r2/deployment','supply-repair-r3/deployment',
               'supply-completion-r4/deployment','same-allocation-repair2-v129',
               'worker-publication/targets/v129/transaction-128-to-129'):
 for p in (B/folder).rglob('*'):
  if p.is_file() and ('preimage' in str(p) or p.suffix=='.json'):preimages.append(ref(p))
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
manifest=ref(R/'11_packages/local-worker-client_windows_v1_manifest.json')
assert manifest['sha256']=='c66a4b66f5d96e9ca545531d1419397d7e1e164a554a22aca1465e17822f5ee9','formal_worker_changed'
assert str(node.get('worker_version','')).lstrip('Vv')=='1.1.23.129','actual_worker_changed'
assert node.get('runtime_source_hash')=='4783f62e86b59d5c6d6300e41d7caff5392458a9524afe6661706332ae2749d3'
assert node.get('package_hash')=='f4a8042b804b54763fd67f84d6f728888835cd3e5ceec1641fa20ec9e5677ebc'
assert node.get('manifest_identity_hash')=='a9d1a279301096f11ba26921330ae0c8e251279c53a9b47b9f386a11f973cbe1'
fs=os.statvfs(R)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'preimages':preimages,
 'root_pointer':ref(R/'00_root_seed/current_root_package.json'),
 'formal_worker_manifest':manifest,
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','worker_generation','current_task')},
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail},
 'services':subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID'],text=True),
 'scope':'identity/state observation; service-active is not business proof'}
print(json.dumps(out))
''',60)
    save('frozen/runtime-inventory.json',inventory)
    staged['files']+=stage_files([B/'frozen/runtime-inventory.json'])['files']
    prior=json.loads((B.parent/'successor-frozen/identity.json').read_bytes())
    refs={p.get('logical_path',p['path']):p for p in staged['files']}
    manifest={'manifest_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01',
      'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909','batch_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
      'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder':'OpenAI Codex',
      'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
      'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,
      'whole_mission_complete':False,'active_root_sha256':prior['active_root_sha256'],
      'active_root_pointer_sha256':inventory['root_pointer']['sha256'],
      'criteria_authority':[refs[REMOTE+'/'+p] for p in ('MISSION.received.md','SOP.received.md')],
      'scope':['bounded_cross_program_development_supply','restricted_worker129_proposal_profile',
        'formal_worker_publication_and_native_update','scoped_report_knowledge_truth',
        'immutable_recovery_evidence_publication','bound_nonterminal_receipt_projection',
        'report_body_limit_and_append_only_correction',
        'inactive_freqtrade_startup_reconciliation','read_only_execution_readiness',
        'scoped_recovery_and_resource_proof'],
      'files':staged['files'],'deployed_runtime':inventory['files'],'preimages':inventory['preimages'],
      'runtime_chain_reference':refs[REMOTE+'/'+str(chain.relative_to(B))],
      'prior_valid_acceptance_reused':{**prior,'decision':'ACCEPTED_WITH_NOTES','history_unchanged':True},
      'limits':{'builder_never_accepts_self':True,'exposed_development_not_independent_economic_evidence':True,
        'no_real_orders_or_account_changes':True,'no_automatic_budget_refill':True,
        'actual_account_config_risk_binding_incomplete':True,'postactivation_windows_rollback_not_yet_proven':True,
        'future_natural_report_cycle_separate':'06:00 seal and06:05 delivery unchanged'},
      'supersede_semantics':'Continuation delta only. Prior valid acceptance, economic results, failed probes and package custody remain immutable. No Root, economic or historical acceptance supersession.'}
    save('frozen/delivery-manifest.json',manifest)
    raw=(B/'frozen/delivery-manifest.json').read_bytes()
    identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha(raw),
      'active_root_sha256':manifest['active_root_sha256']}
    identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
    identity['manifest_path']=REMOTE+'/frozen/delivery-manifest.json'
    save('frozen/identity.json',identity)
    save('freeze-receipt.json',stage_files([B/'frozen/delivery-manifest.json',B/'frozen/identity.json']))
    print(json.dumps(identity,indent=2))

if __name__=='__main__':main()
