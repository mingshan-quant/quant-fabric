"""Bounded read-only original consumer/native account probe. No keys or mutations."""
import argparse, hashlib, json, os, re, sqlite3, stat
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

def fixed_json(path, maximum=50000):
    before=path.lstat()
    if path.resolve()!=path or not stat.S_ISREG(before.st_mode) or before.st_size>maximum:
        raise ValueError('physical_bounded_file_required')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        raw=os.read(fd,maximum+1);after=os.fstat(fd)
        if len(raw)>maximum or (before.st_ino,before.st_mtime_ns,before.st_size)!=(after.st_ino,after.st_mtime_ns,len(raw)):
            raise ValueError('file_changed')
        return json.loads(raw),hashlib.sha256(raw).hexdigest(),{'uid':after.st_uid,'mode':oct(stat.S_IMODE(after.st_mode)),'bytes':len(raw)}
    finally:os.close(fd)

def ro(path):
    st=path.lstat()
    if path.resolve()!=path or not stat.S_ISREG(st.st_mode):raise ValueError('physical_SQLite_required')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)
    c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF')
    return c

def probe(root):
    from executor.freqtrade_supervisor import collect_native
    result={'observed_at':datetime.now(timezone.utc).isoformat(),'mode':'READ_ONLY','root':str(root),'runs':[]}
    with closing(ro(root/'consumer.sqlite3')) as c:
        rows=c.execute('SELECT run_id,status,record FROM runs ORDER BY run_id LIMIT 129').fetchall()
        if len(rows)>128:raise ValueError('scope_more_than_128_runs')
        result['root_order_event_counts']=[list(r) for r in c.execute('SELECT run_id,count(*) FROM order_events GROUP BY run_id LIMIT 129')]
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        result['account_gate_tables_present']=sorted(t for t in tables if t.startswith('account_gate_'))
    for rid,status,raw in rows:
        if type(raw) not in (str,bytes):raise ValueError('original_record_TEXT_or_BLOB_required')
        original=raw.encode('utf-8') if type(raw) is str else raw
        rec=json.loads(original);digest=rec.get('package_sha256')
        if not re.fullmatch('[0-9a-f]{64}',str(digest)):raise ValueError('invalid_original_package_path')
        base=root/digest;state=base/'state';entry={'run_id':rid,'status':status,'package_sha256':digest,
            'record_sha256':hashlib.sha256(original).hexdigest()}
        for key in ('mode','strategy_class','pairs','expires_at','params_mode','account_gate_scope','daily_execution_role'):
            entry[key]=rec.get(key,'UNKNOWN')
        db=state/'trades.dryrun.sqlite'
        if db.exists():
            st=db.lstat();entry['native_db']={'uid':st.st_uid,'mode':oct(stat.S_IMODE(st.st_mode)),'bytes':st.st_size}
            try:
                snap=collect_native(state,rec)
                entry['snapshot_sha256']=snap['snapshot_sha256']
                entry['trade_count']=len(snap['trades']);entry['order_count']=len(snap['orders'])
                entry['open_trades']=[{k:t.get(k) for k in ('id','pair','strategy','enter_tag','is_open','amount','stake_amount','open_date','close_date','leverage')} for t in snap['trades'] if t.get('is_open')][:32]
                entry['orders_tail']=[{k:o.get(k) for k in ('order_id','ft_trade_id','ft_order_side','status','ft_is_open','amount','filled','order_date','order_filled_date')} for o in snap['orders'][-12:]]
            except Exception as exc:entry['collector_error']=str(exc)[:180]
        else:entry['native_db']='MISSING'
        for filename,keys in [('control/entry_gate.json',('run_id','package_sha256','observed_at','snapshot_sha256','risk_date','equity','day_start_equity','peak_equity','day_halt','drawdown_halt','reconciliation','new_entries_allowed','account_gate')),
                              ('state/loaded_runtime.json',('run_id','package_sha256','loaded_version','freqtrade_version','pid','process_start_ticks','source_commit'))]:
            path=base/filename
            if not path.exists():entry[filename]='MISSING';continue
            try:
                data,dig,identity=fixed_json(path)
                entry[filename]={'sha256':dig,**identity,'values':{k:data.get(k,'UNKNOWN') for k in keys}}
                if filename.startswith('control/'):
                    entry['risk_basis_snapshot_matches']=data.get('snapshot_sha256')==entry.get('snapshot_sha256') and 'snapshot_sha256' in entry
            except Exception as exc:entry[filename]={'error':str(exc)[:180]}
        result['runs'].append(entry)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--consumer-root',type=Path,default=Path('/opt/quant-fabric/14_ledgers/research_consumer_v1'))
    args=p.parse_args()
    try:out=probe(args.consumer_root.resolve(strict=True))
    except Exception as exc:out={'mode':'READ_ONLY','error':str(exc)[:240]}
    print(json.dumps(out,ensure_ascii=False,sort_keys=True,default=str))
