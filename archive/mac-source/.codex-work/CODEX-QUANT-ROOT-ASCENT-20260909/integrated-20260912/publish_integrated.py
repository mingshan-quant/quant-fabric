"""Advance only the existing knowledge index; no canonical or new scheduler."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

B=Path(__file__).resolve().parent;D=B.parent
K=D/'knowledge-closure-20260912-received-publication'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def save(p,obj):
    with p.open('x') as f:json.dump(obj,f,ensure_ascii=False,indent=2)


def main():
    for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
    receipt=json.loads((B/'frozen-receipt.json').read_bytes())
    assert sha(Path(receipt['manifest']['path']))==receipt['manifest']['sha256']
    at=datetime.now(timezone.utc).isoformat()
    coord={'mission':D.name,'at':at,'status':'ACTUAL_DEPLOYMENT_PARTIAL_INDEPENDENT_ACCEPTANCE_OPEN',
        'same_mission':True,'supersedes_coordination':str(K/'coordination-r2.json'),
        'frozen_manifest':receipt['manifest'],'frozen_delivery':receipt['delivery'],
        'registry_discovery':receipt['registry_discovery'],'qualified_review_claimed':False,
        'next_receiver':'Existing Hermes qualified acceptance intake; discovery/notification is not claim',
        'next_research_receiver':'Hermes research governance after Owner budget decision and fresh identity/VOI',
        'economic_evidence_delta':0,'calendar_remaining_budget':0,'settlement_commit':2865,
        'research_budget_candidate':str(B/'frozen/budget-candidate.json'),'budget_granted':False,
        'Hub_Hermes':'0.21.2 actual running, QQ connected, natural no-agent jobs completed',
        'Hub_model':'deepseek-flash routing deployed; two-request non-economic canary passed',
        'worker':'1.1.23.111 / actual DSH CLI0.1.5-rc.1 / effective model UNKNOWN',
        'worker_diagnostic_result_commit':3101,'obsolete_upgrade_supersede_commits':[3102,3103],
        'report_scope_fix':'Discovery + readonly diagnostics scoped separately; historical stale metrics labelled',
        'morning_schedule':'06:00 BJT seal / 06:05 same artifact delivery; unchanged',
        'cleanup_scoped_net_bytes':111677440,'whole_mission_net_disk_reduction_claimed':False,
        'old_approval_sessions':'remain stopped; no new native approval attempted',
        'google_session_originals':'UPLOADED_AND_FULL_UTF8_HASH_READBACK_MATCHED',
        'google_unattended':'NOT_PROVEN / long-lived client authorization and compatible source publisher gap',
        'final_publication_receipt_location':str(B/'final-publication-receipt.json'),
        'whole_mission_complete':False,'canonical_acceptance':False,
        'remaining_obligations':json.loads((B/'frozen/delivery.json').read_bytes())['open_obligations']}
    save(K/'coordination-integrated-r1.json',coord)
    source=json.loads((B/'google-originals-verified.json').read_bytes())
    cloud={'mission':D.name,'at':at,'supersedes':str(K/'cloud-reference.json'),
        'session_source_upload_and_readback':source,'unattended_publisher_authorized':False,
        'cloud_latest_summary_receipt':str(B/'final-publication-receipt.json'),
        'original_private_folder_id':'1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn',
        'prior_subagent_tool_unavailability':'scope-specific historical observation; main connector succeeded',
        'original_history_preserved':True}
    save(K/'cloud-reference-integrated-r1.json',cloud)
    spec=importlib.util.spec_from_file_location('existing_writer',D/'offline-collaboration-20260911/existing_index_writer.py')
    w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    with w.LOCK.open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=w.INDEX.read_bytes(); index=json.loads(before)
        existing={x['role']:x for x in index['entries']}
        assert existing['coordination']['path']==K.name+'/coordination-r2.json','OTHER_WRITER_ADVANCED'
        for role,name in [('coordination','coordination-integrated-r1.json'),('google_upload','cloud-reference-integrated-r1.json')]:
            existing[role]={'role':role,'path':K.name+'/'+name,'sha256':sha(K/name),'recorded_at':at}
        index['entries']=[existing[x['role']] for x in index['entries']]
        for entry in index['entries']:w.validate_entry(entry)
        with (K/'index-preimage-integrated-r1.json').open('xb') as f:f.write(before)
        w.atomic_json(w.INDEX,index)
    p=subprocess.run([sys.executable,'-B','/opt/quant-fabric/10_scripts/observer_knowledge_projection.py','--apply'],capture_output=True,text=True,timeout=25)
    assert p.returncode==0,p.stderr
    result={'at':at,'index_before_sha256':hashlib.sha256(before).hexdigest(),
        'index_after_sha256':sha(w.INDEX),'projection':json.loads(p.stdout),
        'coordination_path':str(K/'coordination-integrated-r1.json'),
        'coordination_sha256':sha(K/'coordination-integrated-r1.json'),
        'google_sources_sha256':sha(K/'cloud-reference-integrated-r1.json'),
        'canonical_acceptance':False,'new_scheduler':False}
    save(B/'knowledge-index-receipt.json',result)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
