"""Existing non-secret authorization metadata; never resolves credential values."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
fields={'event','timestamp','created_at','activated_at','scope_id','status','mode','capital_limit','daily_loss_limit','per_trade_limit','max_open_trades','leverage_range','allowed_pairs','allowed_strategies','expires_at','authorization_evidence','authorization_source','source','approved_by','evidence','approval','owner','reason','activation_evidence','account_binding','product','schema_version','max_leverage','trading_mode','margin_mode','exchange','config_file','stop_rules_active','rollback_rules_active','activation_request','activated_by','can_revoke','boundary','canary_tier'}
for n in ['authorization_scopes.jsonl','authorization_pool.jsonl']:
 p=R/'14_ledgers'/n;raw=p.read_bytes();records=[]
 for line in raw.splitlines():
  try:v=json.loads(line)
  except ValueError:continue
  records.append({'keys':sorted(v),'record':{k:x for k,x in v.items() if k in fields}})
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'records':records}
p=R/'04_reports/daily_control_plane_latest.json';v=json.loads(p.read_bytes())
out['current_gate']={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'timestamp':v.get('timestamp'),'hard_gates':v.get('hard_gates')}
out['legacy_restart_consumers']={'jobs':[],'references':[],'scope':'direct references in 10_scripts,09_configs/hermes/scripts,etc/cron.d,etc/systemd/system and current Hermes jobs; not proof of absence of all dynamic invocation'}
names=['freqtrade_emergency_restart.sh','freqtrade_bot_restart.sh']
v=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())
out['legacy_restart_consumers']['jobs']=[{k:j.get(k) for k in ['id','name','enabled','state']} for j in v.get('jobs',[]) if any(n in str(j) for n in names)]
for d in [R/'10_scripts',R/'09_configs/hermes/scripts',Path('/etc/cron.d'),Path('/etc/systemd/system')]:
 for p in d.glob('*'):
  if not p.is_file() or p.stat().st_size>400000:continue
  try:s=p.read_text()
  except Exception:continue
  hits=[n for n in names if n in s]
  if hits:out['legacy_restart_consumers']['references'].append({'path':str(p),'names':hits})
print(json.dumps(out))
'''

if __name__ == '__main__':
    value = run(CODE, 90)
    with (HERE / 'scope-and-gates-r2.json').open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(json.dumps(value, ensure_ascii=False, indent=2))
