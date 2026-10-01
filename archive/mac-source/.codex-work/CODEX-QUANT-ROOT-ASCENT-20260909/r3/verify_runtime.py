"""Same-Mission Builder smoke: fresh read-only facts plus a non-sending shadow report."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric');D=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path[:0]=[str(ROOT/'10_scripts'),str(H.parent)]
from deploy_api_pin_guard import host_identity,sha,record,services,health
import operating_report as report
import observer_knowledge_projection as knowledge
from owner_attention_gate import read_owner_delivery_failures

host=host_identity();now=datetime.now(timezone.utc)
legacy=ROOT/'04_reports/daily_report_20260910.md';before=sha(legacy.read_bytes()) if legacy.exists() else None
end=report.stamp('2026-09-09T22:00:00Z')
shadow=report.generate(ROOT,end=end)
ready=report.read_ready(report.directory(ROOT,end),end);assert ready
assert shadow==report.generate(ROOT,end=end)
assert before==(sha(legacy.read_bytes()) if legacy.exists() else None)
assert not (report.directory(ROOT,end)/'delivery.json').exists()
# Construct, but never call, the real configured transport to check the active target.
sender=report.native_sender(ROOT)
assert len(sender.destination_identity)==64
projection=knowledge.project_status(ROOT);knowledge.render(projection,100)
publication=knowledge.run(ROOT,D/'knowledge',apply=True)
for name in ('attention-10895fd53868fef7.json','reporting-a5e33f84f44f6def.json'):
    path=D/'r3/deployment-plans'/name
    plan=json.loads(path.read_bytes())
    for row in plan['files']:assert sha((ROOT/row['target']).read_bytes())==row['after_sha256']
r2=D/'closure_R2_manifest.json';assert sha(r2.read_bytes())=='96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
manifest=json.loads(r2.read_bytes());failures=[]
for item in manifest['files']:
    try:valid=sha(Path(item['path']).read_bytes())==item['sha256']
    except OSError:valid=False
    if not valid:failures.append(item['path'])
assert not failures
record(D/'r3'/('runtime-smoke-'+now.strftime('%Y%m%dT%H%M%SZ')+'.json'),{
    'observed_at':now.isoformat(),'host':host,'builder_only':True,'independent_acceptance':False,
    'shadow_report_id':shadow['report_id'],'shadow_pointer':ready[2],
    'legacy_report_unchanged_sha256':before,'shadow_pair_and_replay':'PASS','qq_sent':False,
    'real_transport_configuration_resolved_not_sent':sender.destination_identity,
    'natural_0600_0605':'NOT_YET_OBSERVED_FIRST_ACTIVE_20260911',
    'knowledge_publication':publication,'runtime_facts':projection['payload']['runtime_facts'],
    'owner_delivery':read_owner_delivery_failures(ROOT,row_limit=20),
    'r2_files_match':len(manifest['files']),'services':services(),'health':health(),
    'research_executions_created':0,'canonical_write':False})
print(json.dumps({'status':'BUILDER_SMOKE_PASS','report_id':shadow['report_id'],'knowledge':publication,'r2_files_match':len(manifest['files']),'qq_sent':False}))
