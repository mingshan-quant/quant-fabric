"""Append the main Builder's newer partial status; preserve this branch's freeze."""
import json
from run_remote import HERE, remote

code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code += r'''
import fcntl, importlib.util
identity()
spec=importlib.util.spec_from_file_location('existing', BASE/'offline-collaboration-20260911/existing_index_writer.py')
w=importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
deployment_paths=[BASE/'integrated-20260912/research-deployment.json', BASE/'integrated-20260912/research-deployment-r2.json']
deployments=[{'path':str(p),'sha256':digest(p),'at':json.loads(p.read_bytes())['at'],
              'status':json.loads(p.read_bytes())['status']} for p in deployment_paths]
latest=json.loads(deployment_paths[-1].read_bytes())
assert latest['status']=='BUILDER_DEPLOYED_NOT_ACCEPTED' and latest['new_economic_attempts']==0
for name, hashes in latest['files'].items():
    assert digest(Path('/opt/quant-fabric/10_scripts')/name)==hashes['after'], 'NEWER_RUNTIME_SOURCE_DRIFT'
audit=json.loads((OUT/'morning-watchdog-audit.json').read_bytes())
coord={'mission':BASE.name,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'status':'SOURCE_AVAILABLE_ENGINEERING_PARTIAL_NOT_INDEPENDENT_ACCEPTED',
       'same_mission':True,'source_receipt':'knowledge-closure-20260912-received/receipt.json',
       'source_receipt_sha256':digest(BASE/'knowledge-closure-20260912-received/receipt.json'),
       'supersedes_coordination':str(OUT/'coordination.json'),'preserves_frozen_sidecar_manifest_sha256':digest(OUT/'delivery-manifest.json'),
       'main_research_deployments':deployments,'latest_deployment_matches_current_sources':True,
       'economic_attempts_delta':0,'economic_evidence_delta':0,
       'calendar_remaining_budget':0,'calendar_settlement_commit':2865,
       'budget_claim_provenance':'main Builder fresh verified ledger report, received in this same sidecar; no new budget authority asserted',
       'bounded_research_frontier':'v81 three terminal mechanisms exhausted; not a claim of global opportunity exhaustion',
       'whole_mission_complete':False,'versions':'main integration pending; this branch does not assert version work complete',
       'morning_report':{'audit_path':str(OUT/'morning-watchdog-audit.json'), 'sha256':digest(OUT/'morning-watchdog-audit.json'),
                         'seal_and_delivery_same_hash':audit['same_sealed_md_delivered'],
                         'schedule_unchanged':'06:00 seal / 06:05 delivery Asia/Shanghai',
                         'scope_finding':audit['current_scope_finding'],
                         'watchdog_finding':audit['watchdog_migration_gap']},
       'google_source_upload':'PENDING_NOT_SENT; auth and compatible original-file receiver required',
       'next_receiver':'same-Mission main Builder integrates versions and precise morning/watchdog findings; qualified Hermes independent acceptance remains required',
       'new_tasks_or_approvals':0,'canonical_acceptance':False}
save('coordination-r2.json',coord)
with w.LOCK.open('a+') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    before=w.INDEX.read_bytes(); current=json.loads(before)
    entry=next(e for e in current['entries'] if e['role']=='coordination')
    assert entry['path'] in (OUT.name+'/coordination.json', OUT.name+'/coordination-r2.json'), 'OTHER_COORDINATION_WRITER_ADVANCED'
    if entry['path'].endswith('/coordination-r2.json'):
        assert entry['sha256']==digest(OUT/'coordination-r2.json')
    else:
        with (OUT/'index-preimage-r2.json').open('xb') as f:
            f.write(before); f.flush(); os.fsync(f.fileno())
        entry.update(path=OUT.name+'/coordination-r2.json',sha256=digest(OUT/'coordination-r2.json'),recorded_at=coord['at'])
        for e in current['entries']:w.validate_entry(e)
        w.atomic_json(w.INDEX,current)
    receipt={'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':digest(w.INDEX),
             'coordination_sha256':digest(OUT/'coordination-r2.json'),'main_research_deployment_r2_sha256':deployments[-1]['sha256'],
             'whole_mission_complete':False,'canonical_write':False}
    save('index-update-receipt-r2.json',receipt)
projection=subprocess.run(['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python','-B',
                          '/opt/quant-fabric/10_scripts/observer_knowledge_projection.py','--apply'],
                          capture_output=True,text=True,timeout=15)
assert projection.returncode==0,projection.stdout
receipt['projection']=json.loads(projection.stdout)
save('delta-hub-publication-receipt.json',receipt)
print(json.dumps(receipt))
'''
r=remote(code,'delta-hub-readback.json')
assert r.returncode==0
print(json.dumps({'status':'PARTIAL_MAIN_INCREMENT_PROPAGATED_NOT_TASK_COMPLETE'}))
