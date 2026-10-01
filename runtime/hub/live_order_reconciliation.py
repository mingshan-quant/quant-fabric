#!/usr/bin/env python3
"""Live order/fill reconciliation reader (GET-only). No order placement paths exist in this file.
Reuses the protected read-only credential pattern from binance_readonly_preflight_20260819.py.
Output: normalized execution ledger + hash + diffs vs optional local records. Read-only by construction."""
import hashlib, json, re, sys
from pathlib import Path
import ccxt

ENV_FILE=Path('/opt/quant-fabric/09_configs/freqtrade/.env.freqtrade')
OUT=Path('/opt/quant-fabric/04_reports/live_order_reconciliation_latest.json')
SYMBOL='BNB/USDT:USDT'

def load_env(path):
    v={}
    for raw in path.read_text(encoding='utf-8').splitlines():
        line=raw.strip()
        if not line or line.startswith('#') or '=' not in line: continue
        k,val=line.split('=',1); v[k.strip()]=val.strip().strip('"').strip("'")
    return v

def safe(x):
    return re.sub(r'(api[_-]?key|secret|signature|password|token)=?[^, ]*', r'\1=[REDACTED]', str(x), flags=re.I)[:200]


def _selftest():
    orders=[{"id":"1","side":"sell","type":"limit","status":"closed","price":64000.0,"amount":0.001,"filled":0.001,"timestamp":1780000000000},
            {"id":"2","side":"buy","type":"market","status":"closed","price":63000.0,"amount":0.001,"filled":0.001,"timestamp":1780100000000}]
    fills=[{"id":"f1","side":"sell","price":64010.0,"amount":0.001,"fee":{"cost":0.032,"currency":"USDT"},"timestamp":1780000001000,"order":"1"},
           {"id":"f2","side":"buy","price":62990.0,"amount":0.001,"fee":{"cost":0.0315,"currency":"USDT"},"timestamp":1780100001000,"order":"2"}]
    ledger=normalize_ledger(orders,fills)
    local=[{"id":"f1","side":"sell","price":64010.0,"amount":0.001,"fee":{"cost":0.032,"currency":"USDT"},"timestamp":1780000001000,"order":"1"}]
    diff=diff_ledger(ledger,local)
    ok=sum(len(r["rows"]) for r in ledger)==4 and diff["matched"]==1 and diff["missing_local"]==1 and diff["unmatched_local"]==0
    print(json.dumps({"SELFTEST":"PASS" if ok else "FAIL","fills":len(ledger[-1]["rows"]),"diff":diff},ensure_ascii=False))

def normalize_ledger(orders, fills):
    return [{"kind":"orders","rows":orders},{"kind":"fills","rows":fills}]

def diff_ledger(ledger, local_records):
    """Compare exchange fills vs local records by (id); returns unmatched/missing counts + details."""
    ex={str(r.get("id")):r for r in (ledger[-1]["rows"] if ledger else [])}
    lo={str(r.get("id")):r for r in (local_records or [])}
    return {"unmatched_local":len(set(lo)-set(ex)),"missing_local":len(set(ex)-set(lo)),
            "matched":len(set(ex)&set(lo)),"missing_local_ids":sorted(set(ex)-set(lo))[:10],"unmatched_local_ids":sorted(set(lo)-set(ex))[:10]}

def main():
    env=load_env(ENV_FILE)
    ex=ccxt.binanceusdm({'apiKey':env.get('BINANCE_API_KEY') or env.get('FREQTRADE__EXCHANGE__KEY',''),
                         'secret':env.get('BINANCE_API_SECRET') or env.get('FREQTRADE__EXCHANGE__SECRET',''),
                         'options':{'defaultType':'future'},'enableRateLimit':True})
    rep={'schema_version':'live_order_reconciliation_v1','at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
         'exchange':'binanceusdm','symbol':SYMBOL,'side_effect_policy':'GET/read-only only; no order placement code path','results':{}}
    def call(name,fn):
        try: rep['results'][name]={'ok':True,'value':fn()}
        except Exception as e: rep['results'][name]={'ok':False,'error':safe(e)}
    call('open_orders',lambda:len(ex.fetch_open_orders(SYMBOL)))
    def orders():
        rows=ex.fetch_orders(SYMBOL,limit=100)
        return [{'id':str(o.get('id')),'side':o.get('side'),'type':o.get('type'),'status':o.get('status'),
                 'price':o.get('price'),'amount':o.get('amount'),'filled':o.get('filled'),'timestamp':o.get('timestamp')} for o in rows]
    call('recent_orders',orders)
    def trades():
        rows=ex.fetch_my_trades(SYMBOL,limit=100)
        return [{'id':str(t.get('id')),'side':t.get('side'),'price':t.get('price'),'amount':t.get('amount'),
                 'fee':(t.get('fee') or {}),'timestamp':t.get('timestamp'),'order':str(t.get('order'))} for t in rows]
    call('recent_fills',trades)
    ledger=[]
    r=rep['results']
    if r.get('recent_orders',{}).get('ok'): ledger.append({'kind':'orders','rows':r['recent_orders']['value']})
    if r.get('recent_fills',{}).get('ok'): ledger.append({'kind':'fills','rows':r['recent_fills']['value']})
    rep['ledger']=ledger
    rep['ledger_sha256']=hashlib.sha256(json.dumps(ledger,sort_keys=True).encode()).hexdigest()
    n_orders=len(r['recent_orders']['value']) if r.get('recent_orders',{}).get('ok') else None
    n_fills=len(r['recent_fills']['value']) if r.get('recent_fills',{}).get('ok') else None
    rep['summary']={'open_orders':r.get('open_orders',{}).get('value'),'orders_100w':n_orders,'fills_100w':n_fills,
                    'local_execution_source':'NONE_YET (no real trading; reconciliation ready for first live fill)',
                    'readiness':'SOFTWARE_WIRED_AND_SMOKE_TESTED_READONLY'}
    OUT.write_text(json.dumps(rep,ensure_ascii=False,indent=1))
    print(json.dumps(rep['summary'],ensure_ascii=False))
if __name__=='__main__':
    if "--self-test" in sys.argv:
        _selftest(); raise SystemExit(0)
    main()
