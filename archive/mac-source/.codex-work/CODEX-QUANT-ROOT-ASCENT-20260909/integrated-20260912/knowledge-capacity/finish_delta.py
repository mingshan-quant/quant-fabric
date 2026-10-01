"""Append fresh report-scope findings and main partial-state readback to the frozen sidecar."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
from run_remote import HERE, SSH, remote
from publish import D, K, LOCAL, VAULT

sha=lambda raw: hashlib.sha256(raw).hexdigest()
state=json.loads((LOCAL/'knowledge/runtime/pull-state.json').read_bytes())
note=VAULT/(LOCAL.name+'.md')
assert sha(note.read_bytes())==state['entry_sha256']
assert state['remote_revision']>=354
mac={'at':state['last_verified_check'],'current_note':str(note),'current_note_sha256':sha(note.read_bytes()),
     'hub_handoff_sha256':state['remote_sha256'],'hub_revision':state['remote_revision'],
     'last_run':json.loads((LOCAL/'knowledge/runtime/last-run.json').read_bytes()),
     'google_readback':False,'canonical_acceptance':False}
with (HERE/'delta-mac-readback.json').open('x') as f:json.dump(mac,f,ensure_ascii=False,indent=2)
names=['morning_watchdog_audit.py','morning-watchdog-readback.json','watchdog_lineage_check.py',
       'watchdog-lineage-readback.json','propagate_delta.py','delta-hub-readback.json','delta-mac-readback.json','finish_delta.py']
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as tar:
    for name in names:tar.add(HERE/name,arcname=K+'/delta-support/'+name,recursive=False)
gate=('test "$(hostname)" = cloud-hub-01 && '
      'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr && '
      'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong && '
      'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/eipv4)" = 47.239.19.85 && '
      'test ! -e '+D+'/'+K+'/delta-support && tar -xf - --no-same-owner -C '+D)
subprocess.run(SSH+[gate],input=buf.getvalue(),check=True,timeout=40)
code=(HERE/'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code+=r'''
identity()
R=Path('/opt/quant-fabric')
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
mini=[{k:j.get(k) for k in ('id','name','enabled','script','schedule','last_run_at','last_status','next_run_at')}
      for j in jobs if j.get('script')=='6h_mini_report.sh']
save('watchdog-6h-consumer-readback.json',{'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'jobs':mini})
publication=json.loads((BASE/'knowledge/publication.json').read_bytes())
handoff=(BASE/'knowledge/latest_handoff.md').read_bytes()
mac=json.loads((OUT/'delta-support/delta-mac-readback.json').read_bytes())
assert mac['hub_revision']==publication['revision'] and mac['hub_handoff_sha256']==hashlib.sha256(handoff).hexdigest(), 'PROJECTION_ADVANCED_RECONCILE_REQUIRED'
assert 'coordination-r2.json' in handoff.decode()
old_manifest=json.loads((OUT/'delivery-manifest.json').read_bytes())
assert all(digest(OUT/e['path'])==e['sha256'] for e in old_manifest['files'])
audit=json.loads((OUT/'morning-watchdog-audit.json').read_bytes())
findings={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'scope':'same Mission bounded knowledge/capacity sidecar and requested morning/watchdog read-only adjunct',
          'whole_mission_complete':False,'independent_acceptance':False,
          'current_coordination':str(OUT/'coordination-r2.json'),'current_coordination_sha256':digest(OUT/'coordination-r2.json'),
          'source_gap_resolved':True,'main_research_status':'BUILDER_DEPLOYED_NOT_ACCEPTED; latest verified deployment R2 at 14:14:14 UTC',
          'new_economic_attempts':0,'calendar_remaining':0,'settlement_commit_main_reported':2865,
          'v81_frontier':'three terminal mechanisms only; no global opportunity-exhaustion inference',
          'knowledge':{'hub_revision':publication['revision'],'hub_handoff_sha256':hashlib.sha256(handoff).hexdigest(),
                       'mac_readback_matches':True,'google_originals_uploaded':False,'google_originals_readback':False,
                       'google_queue':str(OUT/'publication-manifest.json'),
                       'google_requirements':'qualified auth plus compatible original-file receiver; current daemon only fixed latest_handoff'},
          'morning':{'read_only_audit':str(OUT/'morning-watchdog-audit.json'),
                     'generated_at':audit['report']['generated_at'],'sent_at':audit['delivery']['sent_at'],
                     'same_sealed_md':audit['same_sealed_md_delivered'],'md_sha256':audit['report_pointer']['md']['sha256'],
                     'schedule':'06:00 seal / 06:05 delivery BJT unchanged',
                     'precise_finding':audit['current_scope_finding'],
                     'integration_owner':'main Builder; reporting_snapshot.py DEVELOPMENT_TASKS and operating_report.py implementation_gaps'},
          'five_dimension':{'read_only_audits':[str(OUT/'watchdog-lineage-check.json'),str(OUT/'watchdog-6h-consumer-readback.json')],
                            'sentinel':'enabled at 09:00/21:00 BJT, real completed executions; expected five ledgers last 2026-09-10',
                            'alternate_producer':'daily_control_plane.py via active 6h-mini-report; newer dated output still derives from metrics-v2 last 2026-09-10',
                            'migration_status':'formal replacement/retirement not proven in bounded current surface',
                            'no_blind_fix':'No generator reactivation, fabricated rows, watchdog retirement, cron or report code changes'},
          'capacity':json.loads((OUT/'capacity-result.json').read_bytes()),
          'immutable_previous_delivery_manifest_sha256':digest(OUT/'delivery-manifest.json'),
          'next_receiver':'same Mission main Builder integrates explicit findings and versions, then qualified Hermes acceptance; existing observer and Mac pull continue',
          'new_owner_request':None}
save('sidecar-delta-delivery.json',findings)
listed=[{'path':str(p.relative_to(OUT)),'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(OUT.rglob('*')) if p.is_file()]
manifest={'mission':BASE.name,'status':'BUILDER_SIDECAR_DELTA_NOT_TASK_COMPLETION','entrypoint':'sidecar-delta-delivery.json',
          'files':listed,'preserved_previous_manifest_sha256':digest(OUT/'delivery-manifest.json')}
msha=save('delta-manifest.json',manifest)
assert all(digest(OUT/e['path'])==e['sha256'] for e in listed)
allocated=sum(p.stat().st_blocks*512 for p in OUT.rglob('*'))+OUT.stat().st_blocks*512
receipt={'status':'SIDECAR_DELTA_FROZEN_READBACK_MATCH','entrypoint':str(OUT/'sidecar-delta-delivery.json'),
         'entrypoint_sha256':digest(OUT/'sidecar-delta-delivery.json'),
         'manifest':str(OUT/'delta-manifest.json'),'manifest_sha256':msha,
         'index_sha256':digest(BASE/'knowledge/delivery-checkpoint.json'),
         'hub_handoff_revision':publication['revision'],'hub_handoff_sha256':hashlib.sha256(handoff).hexdigest(),
         'mac_readback_verified':True,'google_original_upload_verified':False,
         'deleted_cache_allocated_bytes':findings['capacity']['deleted_allocated_bytes'],
         'scoped_hub_files_and_directories_allocated_bytes_including_receipt':allocated+4096,
         'net_cache_reclaimed_less_all_sidecar_hub_storage_bytes':findings['capacity']['deleted_allocated_bytes']-allocated-4096,
         'full_mission_complete':False,'independent_acceptance':False}
assert len((json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode())<4096
save('delta-final-receipt.json',receipt)
assert (OUT/'delta-final-receipt.json').stat().st_blocks*512==4096
assert sum(p.stat().st_blocks*512 for p in OUT.rglob('*'))+OUT.stat().st_blocks*512==allocated+4096
print(json.dumps(receipt))
'''
r=remote(code,'final-sidecar-return.json')
assert r.returncode==0
