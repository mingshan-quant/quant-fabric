"""Freeze verified Builder facts once; register discovery, never self-accept."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import urllib.request

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric'); D=B.parent; F=B/'frozen'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, value):
    with p.open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2); f.write('\n')


def ref(p, role):
    assert p.is_file(), str(p)
    return {'path':str(p), 'sha256':sha(p), 'bytes':p.stat().st_size, 'role':role}


def main():
    for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
    assert not F.exists()
    root_pointer=R/'00_root_seed/current_root_package.json'
    assert sha(root_pointer)=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    F.mkdir(mode=0o755); (F/'sources').mkdir()
    root_sha='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
    pins={
      '10_scripts/blind_hypothesis_admission.py':'b76979fc6b6b471e455254949fa56edf396f967c176de7fcd1f6a2f02ff54281',
      '10_scripts/safe_task_ingestion.py':'ed3301cab6483a3c11385afd250348cbdc10f7deee958953b6606f6d31211513',
      '10_scripts/v81_information_gain_controller.py':'e23e4cc183c49f6842f45d6b08ca58752913800c49c7cd73b9b43f3099afeb9b',
      '10_scripts/reporting_snapshot.py':'0f83e165b7cc0c81f140a004cd2a413f7c71ccd05d9f9f03f51de0862d75aad5',
      '10_scripts/operating_report.py':'485634c06caca0bdc351ca417be1a654b59200e5c6e725205075ebddddd996ca',
      '10_scripts/daily_control_plane.py':'bdbbafc4a3772861f39296e44274997e12001d7d4dfda2021da261784b2fae57',
      '09_configs/hermes/scripts/manifest_version_check.py':'8c0ab2fa4c14e3c0387bc73cfd202e072df1e937a1dac8a3c215164baf4328c3'}
    deployed=[]
    for rel, pin in pins.items():
        p=R/rel; assert sha(p)==pin, rel
        compile(p.read_bytes(), str(p), 'exec')
        target=F/'sources'/p.name; shutil.copyfile(p,target)
        deployed.append({**ref(p,'DEPLOYED_RUNTIME_SOURCE_SHA256'),'frozen_path':str(target)})
    for name in ('DELIVERY.md','ACCEPTANCE.md','google-originals-verified.json','contract-tests-r2.json'):
        shutil.copyfile(B/name,F/name)
    sys.path.insert(0,str(D/'research'))
    from deploy_api_pin_guard import services,health
    readout={'at':datetime.now(timezone.utc).isoformat(),'api':services(),'health':health(),
             'source_pins':deployed,'root_pointer_sha256':sha(root_pointer)}
    raw=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True)
    service=dict(line.split('=',1) for line in raw.splitlines()); pid=service['MainPID']
    readout['hermes']={'service':service,'cwd':str((Path('/proc')/pid/'cwd').resolve()),
                      'gateway_state':json.loads((R/'09_configs/hermes/gateway_state.json').read_bytes())}
    assert service['ActiveState']=='active' and 'v0.21.2-939e45c91d75' in readout['hermes']['cwd']
    node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
    readout['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','runtime_source_hash','package_hash','manifest_identity_hash','worker_generation','startup_owner')}
    fs=R.stat(); import os
    disk=os.statvfs(R); readout['disk']={'total_bytes':disk.f_blocks*disk.f_frsize,'available_bytes':disk.f_bavail*disk.f_frsize,'free_inodes':disk.f_favail}
    settled=json.loads((D/'research/calendar-control-20260911/settlement.json').read_bytes())
    readout['economic_remaining']=settled['remaining']; assert readout['economic_remaining']==0
    c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
    selected=[]
    for seq,ledger,raw in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq IN (3081,3097,3099,3100,3101,3102,3103) ORDER BY commit_seq,ordinal'):
        obj=json.loads(raw)
        selected.append({'commit':seq,'ledger':ledger,'identity':{k:obj.get(k) for k in ('event','task_id','task_type','status','result_id','evidence_id','details_hash','_v8_commit_sha256','timestamp','claim_id')}})
    c.close();readout['canonical_bindings']=selected
    save(F/'final-runtime.json',readout)
    budget={'kind':'CANDIDATE_ONLY_NOT_GRANTED','same_mission':D.name,'remaining_current':0,
      'preserved_settlement_commit':2865,'automatic_retry':False,
      'proposed_upper_bounds':{'new_development_trials':2,'seconds_each':1800,'concurrency':1,
          'research_proposal_model_calls':1,'max_input_tokens':8192,'max_output_tokens':2048,
          'maximum_additional_existing_account_spend_CNY':1,'new_external_subscription_or_topup':False},
      'preconditions':['Owner explicit approval of this finite allocation; no execution before it',
          'Hermes lawful fresh research identity/VOI/admission and frozen public input',
          'declared full costs and stop rules; no old outcome or protected OOS reuse',
          'actual model price/usage observable within cap; unknown metering fails closed',
          'second trial only after first result informs a materially different preregistered question'],
      'receiver':'existing Hermes research governance; Owner retains budget decision',
      'creates_task':False,'renews_settled_attempt':False}
    save(F/'budget-candidate.json',budget)
    names=['research-deployment.json','research-deployment-r2.json','research-install-plan.json','research-install-plan-r2.json',
      'rollback_research_remote.py','report-deployment.json','deploy_reports_remote.py','monitor-fix/deployment.json',
      'monitor-fix/test_monitor.py','monitor-fix/deploy_monitor.py','monitor-fix/preimage.py',
      'hermes-upgrade/candidate-receipt.json','hermes-upgrade/candidate-manifest.json',
      'hermes-upgrade/finalupstream1.log','hermes-upgrade/finalfunctional1.log','hermes-upgrade/coldstore1.log',
      'hermes-upgrade/transaction.py','hermes-upgrade/retained_cutover_store.py',
      'hermes-upgrade/main-cutover-attempt1/receipt.json','hermes-upgrade/main-upgrade-attempt1/state.json',
      'flash-migration/main-model-attempt1/journal.json','flash-migration/authorized-compatibility-once/receipt.json',
      'post-runtime.json','google-session-originals.json','google-originals-verified.json']
    # The canary uses its own result filename; discover only this bounded once fence.
    canary=B/'flash-migration/authorized-compatibility-once'
    names.remove('flash-migration/authorized-compatibility-once/receipt.json')
    external=[ref(B/n,'BUILDER_EVIDENCE_OR_RECOVERY_HELPER') for n in names]
    for p in sorted(canary.iterdir()):
        if p.is_file() and p.suffix=='.json':external.append(ref(p,'BOUNDED_NON_ECONOMIC_CANARY_RECEIPT'))
    for n in ('research-preimage','report-preimage'):
        external.extend(ref(p,'ORIGINAL_SOURCE_PREIMAGE') for p in sorted((B/n).iterdir()) if p.is_file() and p.suffix=='.py')
    K=D/'knowledge-closure-20260912-received-publication'
    for name in ('sidecar-delta-delivery.json','delta-manifest.json','capacity-result.json','purge-manifest.json','morning-watchdog-audit.json'):
        external.append(ref(K/name,'PRIOR_FROZEN_SCOPE_EVIDENCE'))
    for name in ('owner-offline-source.txt','MISSION_R1.md','SOP_2.11.md','receipt.json'):
        external.append(ref(D/'knowledge-closure-20260912-received'/name,'OWNER_SOURCE_CUSTODY'))
    private=[ref(B/'hermes-upgrade/main-upgrade-attempt1/preimage/manifest.private.json','CONTROLLED_RECOVERY_REFERENCE_DO_NOT_PUBLISH_CONTENT')]
    delivery={'task_id':D.name,'continuation_id':'QF-20260912-INTEGRATED-ASCENT-R1','fact_cutoff':readout['at'],
       'builder':'OpenAI Codex','status':'PARTIAL_BUILDER_DELIVERY_WITH_OPEN_OBLIGATIONS',
       'independent_acceptance':False,'whole_mission_complete':False,'active_root':'V9-R1','root_sha256':root_sha,
       'deployed_sources':deployed,'economic':{'new_attempts':0,'new_development_results':0,'new_independent_positive':0,'new_independent_negative':0,'remaining':0,'settlement_commit':2865},
       'canonical_engineering_only_commits':[3097,3099,3100,3101,3102,3103],
       'versions':{'Hermes':'0.21.2 / v2026.9.11 / 939e45c91d751fadd94dcd1b873ac3cb44846213',
                   'worker':'1.1.23.111','DSH_actual_CLI':'0.1.5-rc.1','Freqtrade_last_execution':'2026.8',
                   'Hub_model':'deepseek-flash','Windows_effective_model':'UNKNOWN'},
       'capacity':{'scoped_net_reclaimed_bytes':111677440,'whole_mission_net_reduction_claimed':False,**readout['disk']},
       'source_google_session':json.loads((B/'google-originals-verified.json').read_bytes()),
       'unattended_google_publication_proven':False,'hub_mac_final_projection':'receipt follows freeze; not presumed complete',
       'maintenance_seconds_approx':348,'API_restarted':False,'new_scheduler':False,
       'old_approval_sessions_restarted':False,'new_economic_budget_granted':False,
       'open_obligations':['qualified independent review intake/decision/canonical consumption',
          'Windows effective SYSTEM DSH model/profile attestation and Flash migration if needed',
          'next research authority/allocation and qualified fresh supply',
          'Hub persistent Google authorization and unattended original-file publisher',
          'five-dimension watchdog producer migration ownership; stale display is corrected',
          'next natural report and all relevant model-bearing route observations',
          'full independent production-state functional restore acceptance'],
       'private_recovery_refs':private,'evidence_refs':external,
       'history_preserved':True,'Owner_action':'No repeated desktop launcher request. Budget candidate and genuine reviewer/Google permission gaps remain distinct; no implicit grants.'}
    save(F/'delivery.json',delivery)
    files=[ref(p,'FROZEN_BUILDER_ARTIFACT') for p in sorted(F.rglob('*')) if p.is_file()]
    manifest={'manifest_id':'QF-20260912-INTEGRATED-ASCENT-R1','task_id':D.name,
       'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
       'active_root_sha256':root_sha,'status':delivery['status'],'independent_acceptance':False,
       'files':files,'deployed_runtime':deployed,'evidence_references':external,
       'prior_R2_R3_preserved':True,'criteria_authority':'Owner supplied Mission/SOP; ACCEPTANCE.md is navigation only',
       'created_at':readout['at']}
    save(F/'delivery-manifest.json',manifest)
    for item in files:assert sha(Path(item['path']))==item['sha256']
    for p in F.rglob('*'):
        if p.is_file():p.chmod(0o444)
    # Existing discovery function, one locked registry. Do not invoke signing/key/acceptance helpers.
    sys.path.insert(0,str(R/'10_scripts'));import canonical_delivery_registry as registry
    with registry.LOCK.open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        rows=registry.read_jsonl(registry.LEDGER);known={str(x.get('event_id') or '') for x in rows}
        changes=registry.discover_new(known,rows)
        rows=registry.read_jsonl(registry.LEDGER)
        state=registry.project(rows,changes)
        registry.atomic_json(registry.STATE,state);registry.atomic_json(registry.REPORT,state)
    matches=[x for x in state['deliveries'] if x.get('manifest_path')==str(F/'delivery-manifest.json')]
    assert len(matches)==1 and matches[0]['canonical_accepted'] is False
    receipt={'at':datetime.now(timezone.utc).isoformat(),'manifest':ref(F/'delivery-manifest.json','FROZEN_DELIVERY_MANIFEST'),
             'delivery':ref(F/'delivery.json','BUILDER_RETURN'),'registry_discovery':matches[0],
             'qualified_review_claimed':False,'acceptance_consumed':False,'acceptance_key_accessed':False}
    save(B/'frozen-receipt.json',receipt)
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=='__main__':main()
