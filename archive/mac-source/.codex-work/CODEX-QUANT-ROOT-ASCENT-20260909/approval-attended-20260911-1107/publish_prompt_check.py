"""Append a same-session diagnostic, then use the existing knowledge writer."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
from verify_prompt import SSH

B=Path(__file__).resolve().parent
D='/opt/quant-fabric/04_reports/'+B.parent.name
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def run(program):
    p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],
                     input=program,text=True,capture_output=True,check=True,timeout=40)
    return json.loads(p.stdout)

gate=run('''import json,socket,urllib.request
base='http://100.100.100.200/latest/meta-data/'
r={k:urllib.request.urlopen(base+k,timeout=3).read().decode().strip() for k in ['instance-id','region-id','eipv4']}
r['hostname']=socket.gethostname();print(json.dumps(r))''')
assert gate=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85','hostname':'cloud-hub-01'},gate
e=json.loads((B/'prompt-verification.json').read_text())
assert e['all_input_tests_pass'] and e['all_render_tests_pass']
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt={
 'mission':B.parent.name,'at':now,'status':'SAME_SESSION_PROMPT_CHECK_DONE_HISTORICAL_UI_UNKNOWN',
 'source_url':'https://drive.google.com/file/d/1Sylk50EETzqv90wrEooCIae4wrtypann/view',
 'source_content_received':False,'source_content_sha256':None,
 'source_gap':'Connected fetch tool unavailable; selected browser requires Google sign-in',
 'direct_owner_instruction_received':True,'incident_key':'20260911_190947_477fda',
 'dedup':'No second incident, task, model session, or native retry created',
 'same_mission_search':'Exact source id absent in local mission text/json and Hub mission/ledger search',
 'session_id':e['session']['id'],'request_sha256':e['request_sha256'],
 'command_sha256':e['command_sha256'],'tool_call_id':e['call_id'],
 'evidence_path':'approval-attended-20260911-1107/prompt-verification.json',
 'evidence_sha256':sha(B/'prompt-verification.json'),
 'builder_tests':{'passed':12,'scope':'Installed overlay renderer and native navigation; no model/tool execution',
                  'historical_screen_proven':False,'complete_cli_startup_proven':False},
 'actual_prompt':'Terminal TUI Dangerous Command; numbered choices including Allow once / Deny / Show full command',
 'input_semantics':'Up/down + Enter or displayed choice number. Number selects immediately. No separate approval popup.',
 'finding':'Historical screen/key delivery not captured. Tests did not reproduce a renderer/key binding defect.',
 'hermes_stopped':True,'formal_acceptance':False,'canonical_receipt':None,'economic_delta':0,
 'production_code_changes':False,'builder_custody_not_acceptance':True,
 'google_new_publication':'BLOCKED_CONNECTOR_UNAVAILABLE','owner_approval_scope_unchanged':True,
 'next_receiver':'Codex same-incident observation reconciliation; Hermes remains stopped',
 'next_condition':'Original window screenshot if retained; no duplicate double-click. Full Drive instruction pending readable connector.'}
coord={'mission':B.parent.name,'at':now,'status':receipt['status'],'receipt_sha256':None,
       'session_id':receipt['session_id'],'formal_acceptance':False,'new_task':False,
       'next_condition':receipt['next_condition'],'next_receiver':receipt['next_receiver']}
for name,data in [('prompt-check-receipt.json',receipt),('target-identity.json',gate)]:
 with (B/name).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
coord['receipt_sha256']=sha(B/'prompt-check-receipt.json')
with (B/'prompt-check-coordination.json').open('x') as f:json.dump(coord,f,ensure_ascii=False,indent=2)
note=f'''# Same-session prompt verification

Mission: {B.parent.name}
Cutoff: {e['at']}
Session: {receipt['session_id']}

This is additional diagnosis of the stopped 19:09 session, not a new failure, authorization, task, or Hermes launch.
The forwarded Drive file has NOT been read: connector unavailable and browser signed out. Its URL is registered once as pending content, not as a verified source hash.

## Findings
The exact request and command remain bound to the same native call. The session ended with a native approval timeout, not successful protected execution. No Hermes verdict file was found.
Installed native UI displays Dangerous Command inside the terminal, with numbered Allow once, Deny and Show full command choices as applicable. Arrow keys plus Enter select; a displayed number selects immediately. Desktop double-click is launcher activation, not the native command approval itself.
Twelve inert renderer/navigation cases passed at 80x24, 120x40 and 80x12. They executed no protected command, made no model call, and did not answer a production prompt. This is NOT proof of the historical Mac screen or the complete native CLI startup path.
The historical screen and raw input delivery were not captured. It is not justified to blame the Owner or declare a new software defect from the timeout alone. Old sessions remain stopped; no code, policy, model, or economic job was changed.

## Evidence
Raw evidence: prompt-verification.json
SHA256: {sha(B/'prompt-verification.json')}
Recomputable probe: verify_prompt.py
Request SHA256: {e['request_sha256']}
Command SHA256: {e['command_sha256']}
Original immutable history and prior publication: ENTRY.md, receipt.json, launch_end.json, publication-receipt.json in this same directory.

## Remaining Conditions
If the original 19:09 terminal window is retained, a screenshot covering the Dangerous Command section and final timeout would distinguish display, focus and input-route failures without rerunning it. No repeat double-click is requested. Without retained visual evidence, historical visibility remains UNKNOWN.
Google current upload/readback is NOT verified. Prior Google readback remains dated historical evidence. The existing Hub projection and Mac mirror will carry this correction, with separate receipts.
Qualified independent verdict and canonical consumption remain outstanding. Economic evidence increment: 0.
'''
with (B/'PROMPT_CHECK.md').open('x') as f:f.write(note)
names=['verify_prompt.py','prompt-verification.json','prompt-check-receipt.json','prompt-check-coordination.json','target-identity.json','PROMPT_CHECK.md','publish_prompt_check.py']
manifest={'mission':B.parent.name,'role':'same_incident_diagnostic_attachment_not_new_delivery','session_id':e['session']['id'],
          'files':[{'path':n,'sha256':sha(B/n),'bytes':(B/n).stat().st_size} for n in names]}
with (B/'prompt-check-manifest.json').open('x') as f:json.dump(manifest,f,indent=2)
names.append('prompt-check-manifest.json')
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for n in names:t.add(B/n,arcname=B.name+'/'+n,recursive=False)
subprocess.run(SSH+['test ! -e '+D+'/'+B.name+'/prompt-check-receipt.json && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=30)
remote=r'''
import datetime,fcntl,hashlib,importlib.util,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');B=D/'approval-attended-20260911-1107'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
m=json.loads((B/'prompt-check-manifest.json').read_text())
assert all(sha(B/x['path'])==x['sha256'] for x in m['files'])
assert not Path('/proc/611461').exists()
spec=importlib.util.spec_from_file_location('existing',D/'offline-collaboration-20260911/existing_index_writer.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX);old=w.INDEX.read_bytes();current=json.loads(old)
 with (B/'prompt-check-index-preimage.json').open('xb') as f:f.write(old)
 for entry in current['entries']:
  if entry['role'] in ('source_record','coordination'):
   name={'source_record':'prompt-check-receipt.json','coordination':'prompt-check-coordination.json'}[entry['role']]
   entry.update(path=str((B/name).relative_to(D)),sha256=sha(B/name),recorded_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
  w.validate_entry(entry)
 w.atomic_json(w.INDEX,current)
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_bytes_verified':True,
   'before_index_sha256':hashlib.sha256(old).hexdigest(),'index_sha256':sha(w.INDEX),
   'manifest_sha256':sha(B/'prompt-check-manifest.json'),'session_stopped':True,'canonical_write':False}
 with (B/'prompt-check-hub-receipt.json').open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result))
'''
result=run(remote)
with (B/'prompt-check-hub-receipt.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps(result))
