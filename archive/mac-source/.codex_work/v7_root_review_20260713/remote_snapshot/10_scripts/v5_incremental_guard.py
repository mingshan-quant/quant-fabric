#!/usr/bin/env python3
"""V5 incremental update / no-full-rescan guard."""
import argparse, json, hashlib
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path('/opt/quant-fabric'); LEDGERS=ROOT/'14_ledgers'; REPORTS=ROOT/'04_reports'
BASE=LEDGERS/'single_coin_baseline_registry.jsonl'; SCHED=LEDGERS/'incremental_update_scheduler.json'; MAN=LEDGERS/'incremental_update_guard_manifest.jsonl'
def now(): return datetime.now(timezone.utc).isoformat()
def append(path,obj): path.parent.mkdir(parents=True,exist_ok=True); path.open('a',encoding='utf-8').write(json.dumps(obj,ensure_ascii=False,sort_keys=True)+'\n')
def latest_baseline(asset):
    if not BASE.exists(): return {}
    out={}
    for line in BASE.read_text(errors='ignore').splitlines():
        try: o=json.loads(line)
        except Exception: continue
        if o.get('asset')==asset: out=o
    return out
def plan(asset, change_type):
    base=latest_baseline(asset); sched=json.loads(SCHED.read_text()) if SCHED.exists() else {}
    affected=[]; full=False
    if change_type in {'new_candles','data_append'}: affected=['latest_candle_window']
    elif change_type in {'exit_reason_parser'}: affected=['artifact_reparse_first','exit_reason_counts']
    elif change_type in {'leverage_handler'}: affected=['leverage_sensitive_1x_2x_3x']
    elif change_type in {'risk_ledger','funding','slippage','liquidation'}: affected=['risk_recompute_first']
    elif change_type in {'strategy_change','config_change','model_change','data_correction'}: affected=['changed_family_or_config_slice']
    elif change_type == 'new_family': affected=['new_family_gate']
    elif change_type == 'new_coin': affected=['new_coin_gate']; full=True
    else: affected=['no_action_without_evidence']
    rec={'event':'incremental_update_guard','timestamp':now(),'root_version':'V5.0','asset':asset,'change_type':change_type,'baseline_status':base.get('status'),'no_full_rescan_guard':not full,'affected_slices':affected,'scheduler_version':sched.get('version'),'live_forbidden':True}
    append(MAN,rec)
    out=REPORTS/(asset.replace('/','_').replace(':','_').lower()+'_incremental_guard_latest.json')
    out.write_text(json.dumps(rec,ensure_ascii=False,indent=2)+'\n')
    return rec
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--asset',default='BNB/USDT:USDT'); ap.add_argument('--change-type',default='status'); args=ap.parse_args(); print(json.dumps(plan(args.asset,args.change_type),ensure_ascii=False,indent=2))
