"""Bounded remote source/status inspection; never opens credential references."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[1]))
from context import run

CODE = r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'target_identity_guard':'hostname/instance/region/IP verified by context.run','sources':{},'configs':[],'exchange_requests':0,'credential_contents_read':False}
for name in ['binance_readonly_preflight_20260819.py','binance_rate_limit_guard.py','live_canary_monitor.py']:
 p=R/'10_scripts'/name
 raw=p.read_bytes();out['sources'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
for p in (R/'09_configs/freqtrade').glob('*.json'):
 v=json.loads(p.read_bytes());x=v.get('exchange',{})
 out['configs'].append({'path':str(p),'settings':{k:v.get(k) for k in ['dry_run','trading_mode','margin_mode','stake_amount','max_open_trades','cancel_open_orders_on_exit','strategy','stoploss','protections','max_entry_position_adjustment','db_url']},'exchange':{k:x.get(k) for k in ['name','sandbox','pair_whitelist']}})
p=R/'14_ledgers/binance_futures_rate_limit_state.json';v=json.loads(p.read_bytes());h=v.get('hosts',{}).get('fapi.binance.com',{})
out['guard']={'path':str(p),'circuit':h.get('circuit'),'throttle_until_ms':h.get('throttle_until_ms'),'routes':{k:val for k,val in h.get('routes',{}).items() if k in ['/fapi/v1/time','/fapi/v1/accountConfig']},'old_probe_producer_seen':any(e.get('producer')=='root_ascent_20260909_authorized_readonly_once' for e in v.get('events',[]))}
terms=['daily_loss_limit','max_drawdown','stop_rules_active','unexpected_position']
out['stop_rule_references']=[]
for p in (R/'10_scripts').glob('*.py'):
 if p.stat().st_size>400000:continue
 s=p.read_text(errors='replace');hits=[{'line':i,'text':line.strip()} for i,line in enumerate(s.splitlines(),1) if any(t in line for t in terms)]
 if hits:out['stop_rule_references'].append({'path':str(p),'hits':hits[:20]})
out['clock']=subprocess.check_output(['timedatectl','show','-p','NTPSynchronized'],text=True).strip()
out['freqtrade_processes']=[]
for p in Path('/proc').glob('[0-9]*/cmdline'):
 try:args=p.read_bytes().split(b'\0')
 except OSError:continue
 if any(a.endswith(b'/freqtrade') or a==b'freqtrade' for a in args):out['freqtrade_processes'].append({'pid':int(p.parent.name),'trade_command':b'trade' in args})
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 70)
    with (HERE / 'fresh-inspection.json').open('x') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    print(json.dumps({'at':result['at'],'source_hashes':{p:v['sha256'] for p,v in result['sources'].items()},'guard':result['guard'],'stop_rule_references':result['stop_rule_references'],'clock':result['clock'],'freqtrade_processes':result['freqtrade_processes']}))
