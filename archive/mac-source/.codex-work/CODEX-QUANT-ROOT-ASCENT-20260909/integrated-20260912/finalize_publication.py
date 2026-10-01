"""Read back each destination separately; preserve the already frozen target."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
from context import B, D, SSH, PY

sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    handoff=json.loads((B/'google-handoff-tool-receipt.json').read_bytes())
    entry=json.loads((B/'google-entry-tool-receipt.json').read_bytes())
    h=(B/'latest_handoff-published.md').read_bytes(); e=(B/'完整交付入口.md').read_bytes()
    assert handoff['readback']['structuredContent']['content'].encode()==h
    assert entry['readback']['structuredContent']['content'].encode()==e
    mirror=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
    assert h in mirror.read_bytes()
    manifest=json.loads((B/'frozen-receipt.json').read_bytes())
    assert sha(B/'frozen/delivery-manifest.json')==manifest['manifest']['sha256']
    receipt={'at':datetime.now(timezone.utc).isoformat(),'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
        'frozen_manifest':manifest['manifest'],'registry_discovery':manifest['registry_discovery'],
        'sources':json.loads((B/'google-originals-verified.json').read_bytes()),
        'google_session_handoff':{'id':handoff['update']['structuredContent']['id'],
            'revision':356,'sha256':hashlib.sha256(h).hexdigest(),'full_utf8_readback_match':True,
            'uploaded_at':handoff['update']['structuredContent']['modified_time']},
        'google_entry':{'id':entry['upload']['structuredContent']['id'],
            'url':entry['upload']['structuredContent']['url'],'sha256':hashlib.sha256(e).hexdigest(),
            'full_utf8_readback_match':True},
        'google_zip':{'id':handoff['zip_upload']['structuredContent']['id'],
            'source_sha256':sha(B/'integrated-frozen-public.zip'),'source_bytes':(B/'integrated-frozen-public.zip').stat().st_size,
            'upload_success':True,'metadata_size_verified':True,'remote_zip_bytes_sha_verified':False},
        'mac_mirror':{'path':str(mirror),'actual_note_sha256':sha(mirror),'contains_exact_published_revision':356,
            'readback_verified':True,'existing_receiver_last_run':json.loads((B.parent/'knowledge/runtime/last-run.json').read_bytes())},
        'hub_unattended_google_authorization_proven':False,'session_is_not_unattended':True,
        'independent_acceptance':False,'economic_evidence_delta':0,'same_mission':True}
    with (B/'final-publication-receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
    names=['final-publication-receipt.json','google-entry-tool-receipt.json','google-handoff-tool-receipt.json',
        '完整交付入口.md','latest_handoff-published.md','integrated-frozen-public.zip','publish_integrated.py']
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for n in names:tar.add(B/n,arcname=n,recursive=False)
    subprocess.run(SSH+['tar -xf - --no-same-owner -C '+D+'/integrated-20260912'],input=buf.getvalue(),check=True,timeout=25)
    code=r'''
from pathlib import Path
import hashlib,json,subprocess,datetime,sqlite3
R=Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
d=json.loads((B/'final-publication-receipt.json').read_bytes())
for name,expected in [('frozen/delivery-manifest.json',d['frozen_manifest']['sha256']),
 ('完整交付入口.md',d['google_entry']['sha256']),('latest_handoff-published.md',d['google_session_handoff']['sha256'])]:
 assert sha(B/name)==expected
f=json.loads((B/'frozen/delivery-manifest.json').read_bytes())
for item in f['files']+f['deployed_runtime']:assert sha(Path(item['path']))==item['sha256']
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
rows=[x for x in reg['deliveries'] if x.get('manifest_path')==d['frozen_manifest']['path']]
job=next(x for x in json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs'] if x['id']=='1b652f87ede0')
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'all_frozen_and_runtime_hashes_match':True,
 'hub_final_publication_receipt_sha256':sha(B/'final-publication-receipt.json'),
 'registry_state':rows,'notified':d['registry_discovery']['delivery_identity'] in reg.get('notified_delivery_identities',[]),
 'monitor_natural_job':{k:job.get(k) for k in ('id','name','last_run_at','last_status','last_error')},
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','startup_owner','current_task')},
 'hermes_service':subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True),
 'root_pointer_sha256':sha(R/'00_root_seed/current_root_package.json'),
 'new_economic_attempts':0,'formal_acceptance_claimed':False}
with (B/'final-readback.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out,ensure_ascii=False))
'''
    p=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,check=True,timeout=35)
    out=json.loads(p.stdout)
    with (B/'final-readback.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print(json.dumps(out,ensure_ascii=False))


if __name__=='__main__':main()
