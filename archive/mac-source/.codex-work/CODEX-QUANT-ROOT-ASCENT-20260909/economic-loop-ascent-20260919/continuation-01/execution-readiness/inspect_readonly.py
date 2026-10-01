"""Bounded inventory; no exchange requests or credential values read/emitted."""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

CODE = r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exchange_requests':0,'production_writes':0,'credential_values_read':False,'files':{},'configs':[]}
sources=['10_scripts/start_live_config_dryrun.sh','10_scripts/live_canary_monitor.py','09_configs/authorization_scope/authorization_scope_default_draft.json','09_configs/dry_run_lifecycle/dry_run_lifecycle_mvp_spec.json','14_ledgers/capital_pool.jsonl','14_ledgers/execution_boundary_ledger.jsonl','14_ledgers/live_small_ledger.jsonl']
for s in sources:
 p=R/s
 if p.is_file():
  raw=p.read_bytes();out['files'][s]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode() if len(raw)<30000 else None}
for p in sorted((R/'09_configs/freqtrade').glob('*.json')):
 try:v=json.loads(p.read_bytes())
 except Exception:continue
 x=v.get('exchange',{});entry={'path':str(p),'mtime_ns':p.stat().st_mtime_ns}
 for k in ['dry_run','trading_mode','margin_mode','stake_currency','stake_amount','max_open_trades','tradable_balance_ratio','dry_run_wallet','stoploss','trailing_stop','minimal_roi','initial_state','strategy','timeframe','unfilledtimeout','order_types','order_time_in_force','force_entry_enable','cancel_open_orders_on_exit']:
  entry[k]=v.get(k)
 entry['exchange']={k:x.get(k) for k in ['name','sandbox','pair_whitelist','pair_blacklist']}
 entry['credential_fields_present']={k:bool(x.get(k)) for k in ['key','secret','password']}
 entry['custom_urls_declared']=bool(x.get('ccxt_config',{}).get('urls'))
 entry['ccxt_risk_settings']={k:x.get('ccxt_config',{}).get(k) for k in ['enableRateLimit','timeout','rateLimit']}
 entry['rpc_enabled']={k:bool(v.get(k,{}).get('enabled')) for k in ['api_server','telegram']}
 out['configs'].append(entry)
out['freqtrade_paths']=[{'name':p.name,'resolved':str(p.resolve()),'symlink':p.is_symlink()} for p in (R/'06_services/freqtrade').iterdir()]
out['processes']=subprocess.check_output(['ps','-eo','pid,comm'],text=True).splitlines()
out['processes']=[x for x in out['processes'] if 'freqtrade' in x.lower()]
out['service_units']=subprocess.check_output(['systemctl','list-unit-files','--no-pager','--no-legend'],text=True).splitlines()
out['service_units']=[x for x in out['service_units'] if any(y in x.lower() for y in ['freqtrade','live','canary','execution'])]
out['clock']=subprocess.check_output(['timedatectl','show','-p','NTPSynchronized','-p','Timezone'],text=True)
out['nearby_metadata']=[]
for d in ['09_configs/authorization_scope','09_configs/dry_run_lifecycle','06_services/freqtrade']:
 p=R/d
 if p.exists():out['nearby_metadata'].append({'path':str(p),'children':[{'name':x.name,'is_dir':x.is_dir(),'mode':oct(x.stat().st_mode&0o777),'uid':x.stat().st_uid} for x in p.iterdir()]})
print(json.dumps(out))
'''

def main():
    result = run(CODE, 90)
    raw = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode()
    target = HERE / 'readonly-inventory.json'
    with target.open('xb') as f:
        f.write(raw)
    print(json.dumps({'path':str(target),'sha256':hashlib.sha256(raw).hexdigest(),'at':result['at']}))

if __name__ == '__main__':
    main()
