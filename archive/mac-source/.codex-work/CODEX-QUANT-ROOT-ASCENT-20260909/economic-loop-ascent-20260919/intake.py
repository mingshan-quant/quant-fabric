"""Exact content receipts for the current explicitly approved batch."""
import datetime,hashlib,json
from context import B,save,stage_files
items=[('MISSION.received.md','1p_LCvgsiCl6IqunuH8y5F06ir8klUxxH','c3eb40a6a8452eea62fb87507e001421c424622fb952a30bf847d2b971663a41'),
       ('SOP.received.md','1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m','067e966bf96025b2debe684da378d47ea2ce18e06181309c08869ddee6fa5456'),
       ('OWNER_APPROVAL.received.md','1bw-3kgIlJ4WF8MShsSHUrenu5rXhVSM4','4d77ecfcf0585e2d3cc686504b8dd8e655235a36df6fdcb21839e2dd478c2fce')]
refs=[]
for name,file_id,sha in items:
 raw=(B/name).read_bytes();assert hashlib.sha256(raw).hexdigest()==sha
 refs.append({'name':name,'drive_id':file_id,'sha256':sha,'bytes':len(raw),'read_mode':'connected_google_drive_fetch_exact_utf8','full_read':True})
r={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
   'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','documents':refs,'adopted_sop':'SOP-2.14.6',
   'model_config':{'source':'current turn_context 2026-09-19T15:52:29.962Z','model':'gpt-6-astra','effort':'ultra','changed_by_builder':False},
   'authority':'Current batch permits bounded project-resource development research and engineering; no old-grant revival or general agent trading/fund/credential authority',
   'prior_probe_failure':{'kind':'PROBE_ERROR_DANGLING_REPORT_SYMLINK','path':'/opt/quant-fabric/04_reports/latest_hub_slim_audit','fix':'read link metadata without following; not a subject execution failure'}}
p=save('intake-receipt.json',r)
st=stage_files([B/n for n,_,_ in items]+[p]);save('intake-hub-receipt.json',st)
print(json.dumps({'batch':r['batch'],'mission_sha256':refs[0]['sha256'],'staged_files':len(st['files'])}))
