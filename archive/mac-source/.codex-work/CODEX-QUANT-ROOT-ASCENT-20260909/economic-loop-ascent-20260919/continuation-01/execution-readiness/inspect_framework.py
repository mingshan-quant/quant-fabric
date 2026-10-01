"""Capture only installed public code and redacted config/secret-file metadata."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

CODE = r'''
import ast,datetime,json,hashlib,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
for relative in ['06_services/freqtrade/freqtrade/freqtrade/exchange/exchange.py','06_services/freqtrade/freqtrade/freqtrade/freqtradebot.py','06_services/freqtrade/freqtrade/freqtrade/persistence/trade_model.py']:
 p=R/relative;s=p.read_text();lines=s.splitlines();tree=ast.parse(s)
 names={'create_dry_run_order','fetch_dry_run_order','cancel_dry_run_order','check_dry_limit_order_filled','create_order','fetch_order','cancel_order','fetch_order_or_stoploss_order','handle_insufficient_funds','manage_open_orders','update_trade_state','handle_cancel_enter','handle_cancel_exit','startup_update_open_orders','update_open_orders','get_open_orders','parse_from_ccxt_object','update_from_ccxt_object'}
 out[relative]={'path':str(p.resolve()),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'functions':{n.name:{'line':n.lineno,'text':'\n'.join(lines[n.lineno-1:n.end_lineno])} for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names}}
out['versions']=json.loads(subprocess.check_output([str(R/'06_services/freqtrade/venv/bin/python'),'-B','-c','import importlib.metadata,json; print(json.dumps({x:importlib.metadata.version(x) for x in ["freqtrade","ccxt"]}))'],text=True))
p=R/'09_configs/freqtrade/.env.freqtrade';st=p.stat();out['credential_metadata']={'path':str(p),'mode':oct(st.st_mode&0o777),'uid':st.st_uid,'value_read':False}
out['matching_upstream_tests']=[]
for relative in ['tests/exchange/test_exchange.py','tests/freqtradebot/test_freqtradebot.py','tests/test_persistence.py']:
 p=R/'06_services/freqtrade/freqtrade'/relative
 if p.exists():
  s=p.read_text();names=[n.name for n in ast.walk(ast.parse(s)) if isinstance(n,ast.FunctionDef) and any(w in n.name for w in ['dry_run_order','open_orders','cancel','update_trade_state','update_from_ccxt'])]
  out['matching_upstream_tests'].append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'names':names})
out['consumers']=[]
needles=['start_live_config_dryrun','config_live_small.json','config_live_canary_L_futures.json','live_canary_monitor.py']
for directory in [R/'10_scripts',R/'09_configs/hermes/scripts',Path('/etc/systemd/system'),Path('/etc/cron.d')]:
 for p in directory.glob('*'):
  if not p.is_file() or p.is_symlink() or p.stat().st_size>400000 or p.suffix not in ['.py','.sh','.service','.timer','']:continue
  try:s=p.read_text()
  except Exception:continue
  hits=[{'line':i+1,'needle':n} for i,line in enumerate(s.splitlines()) for n in needles if n in line]
  if hits:out['consumers'].append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'references':hits})
jobs=R/'09_configs/hermes/cron/jobs.json'
if jobs.exists():
 v=json.loads(jobs.read_bytes())
 out['relevant_jobs']=[{k:j.get(k) for k in ['id','name','enabled','status','schedule','state']} for j in v.get('jobs',[]) if any(n in str(j) for n in needles)]
print(json.dumps(out))
'''

if __name__ == '__main__':
    data = run(CODE, 90)
    with (HERE / 'framework-source-scope.json').open('x') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(json.dumps({'at':data['at'],'versions':data['versions'],'consumers':data['consumers'],'relevant_jobs':data.get('relevant_jobs')}))
