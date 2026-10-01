"""Read only observed entrypoint source and exact W117 governance references."""
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE = r'''
import datetime,hashlib,json,re,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');C=R/'09_configs/hermes';H=R/'06_services/hermes/hermes-agent'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'sources':[]}
def h(b):return hashlib.sha256(b).hexdigest()
def cap(p):
 p=Path(p);p.relative_to(R);assert p.is_file() and not p.is_symlink() and p.stat().st_size<500000
 raw=p.read_bytes();o={'path':str(p),'sha256':h(raw),'bytes':len(raw),'text':raw.decode()};out['files'].append(o);return raw
p=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w117/program.json';obj=json.loads(p.read_bytes())
for ref in [obj['owner_allocation'],obj['paired_governance']['allocation'],obj['paired_governance']['reopen']]:
 path=ref.get('path',ref.get('source'));raw=cap(path);assert h(raw)==ref['sha256']
cap(C/'cache/documents/doc_e869fbf31688_Hermes_Worker117自主验收与经济接续_只发送这一份.txt')
conn=sqlite3.connect((C/'state.db').as_uri()+'?mode=ro',uri=True,timeout=5);conn.execute('PRAGMA query_only=ON')
out['permission_observations']=[]
for mid,role,content,calls in conn.execute('select id,role,content,tool_calls from messages where id in (92946,92947,92950,92951,92966,92967,92968,92969,92970,92971) order by id'):
 rec={'id':mid,'role':role,'content_sha256':h((content or '').encode())}
 if mid==92947:rec['native_block_result']=json.loads(content)
 if calls:
  rec['calls']=[]
  for tc in json.loads(calls):
   f=tc.get('function',tc);a=f['arguments'];a=json.loads(a) if isinstance(a,str) else a
   text=a.get('code',a.get('command',''))
   rec['calls'].append({'function':f.get('name'),'code_sha256':h(text.encode()),'bytes':len(text.encode()),'lexical_primitives':sorted(set(re.findall(r'(?:await\s+)?(?:tools\.[A-Za-z_]+|subprocess\.[A-Za-z_]+|[A-Za-z_]+\.read_bytes|[A-Za-z_]+\.write_bytes|[A-Za-z_]+\.write_text|hmac\.new|exec|eval|__import__)\b',text))), 'module_import_lines':[l.strip() for l in text.splitlines() if re.match(r'^\s*(?:from [A-Za-z_.]+ import|import [A-Za-z_])',l)][:12], 'safe_control_strings':sorted(set(re.findall(r'(?:10_scripts|14_ledgers|15_hub_acceptance|04_reports)/[A-Za-z0-9_./-]+',text)))[:30]})
 out['permission_observations'].append(rec)
conn.close()
paths=[H/'gateway/run_inbound.py',H/'gateway/control_socket.py',H/'gateway/platforms/api_server.py',C/'scripts/canonical_delivery_notification_dispatch.py']
paths += [p for p in (H/'tools').iterdir() if p.is_file() and p.suffix=='.py' and any(t in p.name for t in ['code','approval','terminal'])]
patterns=r'_handle_message|_is_user_authorized_for_source|_hm_admit_event|_claim_active_session_slot|_handle_message_with_agent|/v1/runs|/api/sessions|add_route|pause-for-update|identify|send|execute_code|check_approval|approval|subprocess|register_tool|def .*execute|def .*run|ALLOW|DENY'
for p in paths:
 if not p.is_file():continue
 raw=p.read_bytes();assert len(raw)<1500000;lines=raw.decode().splitlines();hits=[]
 for n,l in enumerate(lines,1):
  if re.search(patterns,l):hits.append({'line':n,'text':l[:300]})
 out['sources'].append({'path':str(p),'sha256':h(raw),'bytes':len(raw),'matching_lines':hits[:160],'truncated':len(hits)>160})
config=C/'config.yaml'
if config.is_file():
 import yaml
 cfg=yaml.safe_load(config.read_text()) or {};ap=cfg.get('approvals',{})
 out['approval_config_observed']={'path':str(config),'values':{k:ap[k] for k in ['mode','timeout','cron_mode','smart_model','smart_timeout'] if k in ap},'other_approval_keys':sorted(k for k in ap if k not in ['command_allowlist','smart_policy'])}
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out,ensure_ascii=False))
'''
if __name__ == '__main__':
    result = run(CODE, 55)
    save('governance-sidecar/source-and-scope.json', result)
    print(json.dumps({'at':result['at'],'files':[{'path':f['path'],'sha256':f['sha256']} for f in result['files']], 'permission_observations':result['permission_observations'], 'approval_config_observed':result.get('approval_config_observed'), 'sources':[{'path':f['path'],'sha256':f['sha256']} for f in result['sources']]},ensure_ascii=False))
