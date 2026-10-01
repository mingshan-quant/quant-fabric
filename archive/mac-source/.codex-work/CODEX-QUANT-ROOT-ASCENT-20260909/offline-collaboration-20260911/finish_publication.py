"""Bind post-freeze knowledge consumption without changing the frozen target."""
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import os
import subprocess

HERE=Path(__file__).resolve().parent
LIVE=HERE.parent/'knowledge'
sys.path.insert(0,str(LIVE))
import mac_handoff_pull as m
from publication_contract import digest,write_json

with m.lock(LIVE/'runtime'):
    state=json.loads((LIVE/'runtime/pull-state.json').read_text())
    run=json.loads((LIVE/'runtime/last-run.json').read_text())
    summary=json.loads((LIVE/'runtime/return-summary.json').read_text())
    note=m.ENTRY.read_bytes()
    if digest(note)!=state['entry_sha256']:raise RuntimeError('POST_PUBLICATION_NOTE_CONFLICT')
    for name in ('mac_handoff_pull.py','remote_handoff_reader.py','offline_reconcile.py'):
        if (LIVE/name).read_bytes()!=(HERE/'frozen/stage'/name).read_bytes():raise RuntimeError('FROZEN_RUNTIME_MISMATCH')
    expected=json.loads((HERE/'frozen-receipt.json').read_text())
    p=subprocess.run(['launchctl','print','gui/'+str(os.getuid())+'/'+m.LABEL],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=10)
    agent=[line.strip() for line in p.stdout.splitlines() if any(key in line for key in
           ('runs =','last exit code =','run interval =','state ='))]
    record={'mission':HERE.parent.name,'at':datetime.now(timezone.utc).isoformat(),
        'frozen_manifest_sha256':expected['frozen_manifest_sha256'],
        'delivery_entry':'https://drive.google.com/file/d/160AM1Z3m4vUS5iqVSjjwcknqIrAknCnE/view',
        'session_zip_raw_readback_sha256':expected['zip_sha256'],
        'session_readme_and_stable_latest_text_readback':'MATCH_VERIFIED_BY_CONNECTOR',
        'hub_publication':{'revision':180,'sha256':'9734c87be08cb86481cb6985c6f07dba051ef7c4e5f5bcb066e432eef5975a6d',
            'readback_verified':True,'trigger':'EXISTING_PUBLISHER_APPLY_AFTER_INDEX_RECEIPT'},
        'index_after_sha256':'1347278350395c19eeb4de84fd086c750680fb22914900967f255ec6fc29227c',
        'mac_readback':{'state':state,'last_run':run,'note_sha256':digest(note),'launchagent_observation':agent,
            'natural_corrected_delta_after_install':run.get('checked_at','')>'2026-09-11T04:47:00',
            'scope':'RECEIVED_RECORDS_NOT_OWNER_READ_OR_CANONICAL_ACCEPTANCE'},
        'worker_at_read':summary['current']['worker'],
        'model_receiving':'NOT_ENABLED','hub_unattended_google':'DEFAULT_GRANT_GAP',
        'hermes_acceptance':'STOPPED_PENDING_OWNER_NATIVE_APPROVAL_AVAILABILITY',
        'canonical_acceptance_receipt':None,'new_economic_evidence':0,'new_economic_attempts':0,
        'frozen_target_modified':False}
    write_json(HERE/'post-publication-receipt.json',record)
    print(json.dumps({'path':str(HERE/'post-publication-receipt.json'),
        'sha256':digest((HERE/'post-publication-receipt.json').read_bytes()),
        'mac_revision':state.get('remote_revision'),'last_run':run,
        'worker':record['worker_at_read']}))
