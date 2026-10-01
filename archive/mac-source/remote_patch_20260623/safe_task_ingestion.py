#!/usr/bin/env python3
"""Safe task ingestion for Quant Fabric V5.

Staging -> validate JSON -> normalize task schema -> append canonical and legacy
ledgers.  No live/deploy authorization is created here.
"""
import argparse, fcntl, hashlib, json, os, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
LEDGERS = ROOT/'14_ledgers'
TASKS = LEDGERS/'tasks.jsonl'
LEGACY = ROOT/'02_tasks'/'tasks.jsonl'
MANIFEST = LEDGERS/'safe_task_ingestion_manifest.jsonl'
QUAR = ROOT/'02_tasks'/'quarantine'
EVID = ROOT/'03_evidence'/'inbox'
HOT = LEDGERS/'asset_hot_lane_state.json'

TERMINAL = {'completed','failed','partial','archived','superseded','cancelled','skipped'}
PRIO = {'urgent': 100, 'hot': 100, 'high': 90, 'medium': 50, 'normal': 30, 'low': 10}

def now(): return datetime.now(timezone.utc).isoformat()

def sha_obj(obj): return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open('a+', encoding='utf-8') as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        f.write(line + '\n')
        f.flush(); os.fsync(f.fileno())
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)

def iter_jsonl(path):
    if not path.exists(): return
    with path.open(encoding='utf-8', errors='ignore') as f:
        for line in f:
            line=line.strip()
            if not line: continue
            try: yield json.loads(line)
            except Exception: continue

def latest_status_by_id():
    latest={}
    for path in [LEGACY, TASKS]:
        for rec in iter_jsonl(path) or []:
            tid=rec.get('task_id')
            if tid: latest[tid]=rec.get('status') or latest.get(tid)
    return latest

def latest_record_by_id(path, task_id):
    latest=None
    line_no=0
    for idx, rec in enumerate(iter_jsonl(path) or [], 1):
        if rec.get('task_id') == task_id:
            latest=rec
            line_no=idx
    return latest, line_no

def post_write_confirm(task_ids):
    confirmations=[]
    for tid in task_ids:
        canonical, canonical_line = latest_record_by_id(TASKS, tid)
        legacy, legacy_line = latest_record_by_id(LEGACY, tid)
        confirmations.append({
            'task_id': tid,
            'canonical_found': bool(canonical),
            'canonical_line': canonical_line,
            'canonical_status': (canonical or {}).get('status'),
            'legacy_found': bool(legacy),
            'legacy_line': legacy_line,
            'legacy_status': (legacy or {}).get('status'),
            'ok': bool(canonical and legacy),
        })
    return confirmations

def active_hot_lane():
    try: st=json.loads(HOT.read_text())
    except Exception: return {}
    if not st.get('active'): return {}
    exp=st.get('expires_at')
    if exp:
        try:
            dt=datetime.fromisoformat(str(exp).replace('Z','+00:00')).astimezone(timezone.utc)
            if dt < datetime.now(timezone.utc): return {}
        except Exception: pass
    return st

def norm_asset(v): return str(v or '').replace(':USDT','').upper()

def task_asset(task):
    p=task.get('params') or {}
    return p.get('pair') or task.get('pair') or p.get('asset') or task.get('asset') or ''

def normalize_priority(v, protected=False):
    if protected: return 100
    if isinstance(v, (int,float)): return int(v)
    return PRIO.get(str(v or '').lower(), 30)

def normalize_task(raw, source, protect_hot=False):
    if not isinstance(raw, dict): raise ValueError('task_not_object')
    p=dict(raw.get('params') or {})
    tid=raw.get('task_id') or p.get('task_id')
    typ=raw.get('task_type') or p.get('task_type')
    if not tid or not typ: raise ValueError('missing_task_id_or_task_type')
    hot=active_hot_lane()
    matches_hot = bool(hot and norm_asset(task_asset({'params':p, **raw})) == norm_asset(hot.get('asset') or hot.get('asset_normalized')))
    protected = bool(raw.get('protected') or p.get('protected') or (protect_hot and matches_hot))
    lease = raw.get('protected_lease_until') or p.get('protected_lease_until')
    if protected and not lease:
        lease = (datetime.now(timezone.utc)+timedelta(minutes=45)).isoformat()
    target = raw.get('target_node') or raw.get('target') or p.get('worker_target') or p.get('target')
    rec=dict(raw)
    rec.update({
        'event':'task_lifecycle',
        'task_id':tid,
        'task_type':typ,
        'status':'pending',
        'timestamp':now(),
        'created_at':raw.get('created_at') or now(),
        'target_node': target,
        'priority': normalize_priority(raw.get('priority') or p.get('priority'), protected),
        'ingested_by':'safe_task_ingestion_v5',
        'ingestion_source':source,
        'live_forbidden': True,
        'deploy_forbidden': True,
    })
    if protected:
        rec['protected']=True; rec['hot_lane']=True; rec['protected_lease_until']=lease
        rec['hot_lane_asset']=hot.get('asset') or task_asset({'params':p, **raw})
        rec['campaign_id']=hot.get('campaign_id') or raw.get('campaign_id') or p.get('campaign_id')
        p.update({'protected':True,'hot_lane':True,'protected_lease_until':lease,'hot_lane_asset':rec['hot_lane_asset'],'campaign_id':rec.get('campaign_id'),'priority':100,'task_source':'hot_lane_validation'})
    p.setdefault('live_forbidden', True); p.setdefault('deploy_forbidden', True)
    rec['params']=p
    return rec

def load_payload(path):
    data=json.loads(Path(path).read_text())
    if isinstance(data, dict) and isinstance(data.get('tasks'), list): return data['tasks']
    if isinstance(data, list): return data
    if isinstance(data, dict): return [data]
    raise ValueError('payload_must_be_object_or_list')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--source', default='manual')
    ap.add_argument('--protect-hot', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args=ap.parse_args()
    raw_tasks=load_payload(args.payload)
    latest=latest_status_by_id()
    ingested=[]; skipped=[]; errors=[]
    for raw in raw_tasks:
        try:
            rec=normalize_task(raw, args.source, args.protect_hot)
            tid=rec['task_id']
            if tid in latest:
                skipped.append({'task_id':tid,'reason':'task_id_seen','latest_status':latest[tid]})
                continue
            if not args.dry_run:
                append_jsonl(TASKS, rec); append_jsonl(LEGACY, rec)
            ingested.append({'task_id':tid,'priority':rec.get('priority'),'protected':rec.get('protected',False),'target_node':rec.get('target_node')})
        except Exception as e:
            errors.append({'error':str(e),'raw_sha256':sha_obj(raw) if isinstance(raw,dict) else ''})
    confirmations = [] if args.dry_run else post_write_confirm([x['task_id'] for x in ingested])
    confirmation_errors = [x for x in confirmations if not x.get('ok')]
    manifest={'event':'safe_task_ingestion','timestamp':now(),'source':args.source,'payload':args.payload,'dry_run':args.dry_run,'ingested':ingested,'skipped':skipped,'errors':errors,'post_write_confirmations':confirmations,'post_write_confirmation_errors':confirmation_errors,'live_forbidden':True}
    if not args.dry_run: append_jsonl(MANIFEST, manifest)
    EVID.mkdir(parents=True, exist_ok=True)
    ev=EVID/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_cloud-hub-01_safe_task_ingestion_v5.json')
    if not args.dry_run: ev.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'manifest':manifest,'evidence_path':str(ev) if not args.dry_run else None}, ensure_ascii=False, indent=2))
    if errors: sys.exit(2)
if __name__=='__main__': main()
