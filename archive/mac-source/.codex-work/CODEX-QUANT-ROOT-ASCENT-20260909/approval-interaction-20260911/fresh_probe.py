"""Scoped read-only approval-path probe. Never invokes blocked review commands."""
import datetime, hashlib, json, os, pathlib, socket, urllib.request
R=pathlib.Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
H=(R/'06_services/hermes/hermes-agent').resolve()
assert socket.gethostname()=='cloud-hub-01'
host={}
for k,expected in [('instance-id','i-j6c5p1lit9c8w4oq4wlr'),('region-id','cn-hongkong'),('eipv4','47.239.19.85')]:
    host[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()
    assert host[k]==expected
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host':host,'runtime':str(H),'source':{}}
for n in ['cli.py','hermes_cli/cli_modal_mixin.py','hermes_cli/cli_tui_mixin.py','hermes_cli/cli_terminal_mixin.py','hermes_cli/cli_chat_turn_mixin.py','tools/approval.py','tools/approval_prompt.py','tools/approval_context.py','hermes_cli/approval_transport.py']:
    p=H/n;o['source'][n]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
import yaml
config=yaml.safe_load((R/'09_configs/hermes/config.yaml').read_text())
o['approval_config']={k:config.get('approvals',{}).get(k) for k in ['mode','timeout','cron_mode','single_query_mode','exec_ask','transport']}
o['terminal_config']={k:config.get('terminal',{}).get(k) for k in ['env_type','backend','exec_ask']}
from dotenv import dotenv_values
allow=['HERMES_EXEC_ASK','HERMES_APPROVAL_MODE','HERMES_APPROVAL_TRANSPORT','HERMES_INTERACTIVE','HERMES_SINGLE_QUERY_SESSION','HERMES_YOLO_MODE','TERM']
o['named_nonsecret_env']={str(p):{k:v for k,v in dotenv_values(p).items() if k in allow} for p in [R/'09_configs/hermes/.env',H/'.env'] if p.exists()}
o['shell_nonsecret_env']={k:os.environ[k] for k in allow if k in os.environ}
o['logs']=[]
for name in ['agent.log','errors.log']:
    p=R/'09_configs/hermes/logs'/name
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-2500000));lines=f.read().decode(errors='replace').splitlines()
    o['logs'] += [s for s in lines if '2026-09-11 14:2' in s and any(w in s.lower() for w in ['approval','danger','terminal','seed','signal','session','timeout','mode'])][:80]
o['mission_sha256']=hashlib.sha256((B/'MISSION.md').read_bytes()).hexdigest()
o['current_index']=json.loads((B/'knowledge/delivery-checkpoint.json').read_text())
o['native_end']=json.loads((B/'approval-visible-20260911-061405/launch_end.json').read_text())
o['root_pointer_sha256']=hashlib.sha256((R/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()
print(json.dumps(o,indent=2))
