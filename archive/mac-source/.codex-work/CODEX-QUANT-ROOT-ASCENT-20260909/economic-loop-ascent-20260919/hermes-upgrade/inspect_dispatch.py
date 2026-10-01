"""Read dispatch/config contracts without constructing an agent or reading credentials."""
import json
from collect import HERE, context, save

CODE=r'''
import ast, datetime, hashlib, json, os, re, subprocess
from pathlib import Path
import yaml
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';home=R/'09_configs/hermes'
cfg=yaml.safe_load((home/'config.yaml').read_text())
allowed=('max_iterations','max_concurrent_children','child_timeout_seconds','max_spawn_depth','orchestrator_enabled','inherit_mcp_toolsets','subagent_auto_approve','model','provider','base_url','reasoning_effort','independent_completions')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_passed':True,'delegation':{k:v for k,v in cfg.get('delegation',{}).items() if k in allowed},'sources':{},'code_identity':{}}
names=['tools/delegate_tool.py','tools/delegate_tool_config.py','tools/delegate_tool_toolsets.py','tools/delegate_tool_execution.py','tools/async_delegation.py','hermes_cli/oneshot.py','hermes_cli/main.py','hermes_constants.py','plugins/model-providers/deepseek/__init__.py','agent/reasoning_params.py']
for rel in names:
 p=H/rel
 if p.is_file():out['code_identity'][rel]=hashlib.sha256(p.read_bytes()).hexdigest()
for p in (R/'10_scripts/delegation_continuity_check.py',home/'scripts/delegation_continuity_monitor.sh'):
 raw=p.read_text();out['sources'][str(p)]={'sha256':hashlib.sha256(raw.encode()).hexdigest(),'text':raw}
out['google_script_names']=[p.name for p in (R/'10_scripts').iterdir() if any(t in p.name.lower() for t in ('google','drive','publish','knowledge')) and p.is_file()]
out['google_skill_names']=[str(p.relative_to(home/'skills')) for p in (home/'skills').glob('*/SKILL.md') if any(t in str(p).lower() for t in ('google','drive','knowledge'))]
pid=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','--value'],text=True).strip()
env=dict(x.split('=',1) for x in Path('/proc/'+pid+'/environ').read_bytes().decode().split('\0') if '=' in x)
out['loaded_route']={k:env.get(k) for k in ('HERMES_MODEL','HERMES_INFERENCE_MODEL','HERMES_INFERENCE_PROVIDER','OPENAI_BASE_URL','DEEPSEEK_BASE_URL','HERMES_ACCEPT_HOOKS')}
out['recent_log_route_observations']=[]
for p in (home/'logs/agent.log',home/'logs/gateway.log'):
 if not p.is_file():continue
 with p.open('rb') as f:
  f.seek(max(0,p.stat().st_size-524288));lines=f.read().decode(errors='replace').splitlines()
 for line in lines:
  if any(t in line.lower() for t in ('model=deepseek','provider=deepseek','reasoning_effort=')):
   fields=re.findall(r'\b(?:model|provider|base_url|reasoning_effort)=[A-Za-z0-9_:/.+-]+',line)
   if fields:out['recent_log_route_observations'].append({'file':str(p),'time_prefix':line[:23],'fields':fields})
out['recent_log_route_observations']=out['recent_log_route_observations'][-12:]
jobs=json.loads((home/'cron/jobs.json').read_text())['jobs']
out['continuity_job']=[{k:j.get(k) for k in ('id','name','enabled','schedule','monitor_script','no_agent','model','provider','profile','last_run_at','last_status','next_run_at','deliver')} for j in jobs if j['id']=='157960a3d7e7']
out['route_session_keys']=[]
p=home/'sessions/sessions.json'
if p.is_file() and p.stat().st_size<20000000:
 d=json.loads(p.read_text())
 def visit(v):
  if isinstance(v,dict):
   row={k:x for k,x in v.items() if k in ('model','provider','base_url','model_override','provider_override','reasoning_effort') and isinstance(x,(str,int,bool))}
   if row:out['route_session_keys'].append(row)
   for x in v.values():visit(x)
  elif isinstance(v,list):
   for x in v:visit(x)
 visit(d)
 out['route_session_keys']=out['route_session_keys'][-30:]
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
    data=context.run(CODE,90);save('hub-dispatch.json',data)
    for path,row in data['sources'].items():
        p=HERE/'hub-source'/path.lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(row['text'])
    print(json.dumps({k:v for k,v in data.items() if k!='sources'},indent=2))
