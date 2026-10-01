"""Bounded read-only update probe; stdout is redacted before leaving Hub."""
import datetime
import hashlib
import json
import pathlib
import re
import sqlite3
import subprocess

ROOT = pathlib.Path('/opt/quant-fabric')
CLAIM = '52bd545eb4924b3f9a1bae7b0f4fe7ec'
SECRET = ('token', 'secret', 'password', 'credential', 'private_key', 'api_key')


def clean(value):
    if isinstance(value, dict):
        return {k: ('[REDACTED_PRESENT]' if v else None) if k != 'credential_scope' and any(x in k.lower() for x in SECRET)
                else clean(v) for k, v in value.items() if k not in ('capabilities', 'supported_task_types')}
    if isinstance(value, list):
        return [clean(v) for v in value[:30]]
    if isinstance(value, str):
        if '://' in value:
            return '[URL_REDACTED]'
        return value[:1800]
    return value


def tail_rows(path, size=2 * 1024 * 1024):
    if not path.is_file():
        return []
    with path.open('rb') as f:
        f.seek(max(0, path.stat().st_size - size))
        if f.tell():
            f.readline()
        lines = f.read(size).splitlines()
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except (ValueError, UnicodeError):
            pass
    return rows


def main():
    result = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'read_only': True, 'read_bounds': {'canonical_rows': 400, 'tail_bytes_each': 2097152}}
    c = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=3)
    c.execute('PRAGMA query_only=ON')
    rows = c.execute('SELECT o.ledger_path,o.payload_json,o.commit_seq,c.created_at,c.commit_sha256 '
                     'FROM outbox o JOIN commits c USING(commit_seq) WHERE o.commit_seq>=2604 '
                     'ORDER BY o.commit_seq,o.ordinal LIMIT 400').fetchall()
    decoded = [(p, json.loads(s), n, t, h) for p, s, n, t, h in rows]
    tids = {v.get('task_id') for p,v,n,t,h in decoded if v.get('claim_id') == CLAIM}
    tids.update(v.get('task_id') for p,v,n,t,h in decoded if n == 2604 and v.get('task_id'))
    tids.discard(None)
    result['task_ids'] = sorted(tids)
    result['latest_commit'] = c.execute('SELECT max(commit_seq) FROM commits').fetchone()[0]
    result['canonical_rows'] = [dict(ledger=p, row=v, commit_seq=n, committed_at=t, commit_sha256=h)
        for p,v,n,t,h in decoded if v.get('task_id') in tids]
    result['canonical_authorization'] = [dict(ledger=p, row=v, commit_seq=n, committed_at=t, commit_sha256=h)
        for p,v,n,t,h in decoded if n == 2605 or (p.endswith('/authorization_pool.jsonl') and n == 2604)]
    authids = {v.get('authorization_id') or v.get('auth_id') for p,v,n,t,h in decoded if v.get('task_id') in tids}
    authids.discard(None)
    result['ledgers'] = {}
    for name in ('tasks.jsonl', 'authorization_pool.jsonl', 'heartbeats.jsonl', 'nodes.jsonl', 'worker_state.jsonl',
                 'api_errors.jsonl', 'worker_security_cutover_events.jsonl', 'failure_patterns.jsonl'):
        records = tail_rows(ROOT/'14_ledgers'/name)
        if name in ('heartbeats.jsonl', 'nodes.jsonl'):
            records = [r for r in records if r.get('node_id') == 'local-01'][-8:]
        else:
            records = [r for r in records if r.get('task_id') in tids or r.get('claim_id') == CLAIM
                       or (r.get('authorization_id') or r.get('auth_id')) in authids
                       or any(tid in json.dumps(r) for tid in tids)
                       or (r.get('node_id') == 'local-01' and str(r.get('timestamp') or r.get('created_at') or '') >= '2026-09-09T09:58')][-30:]
        result['ledgers'][name] = records
    statepath = ROOT/'14_ledgers/latest_node_state.json'
    if statepath.is_file() and statepath.stat().st_size < 4 * 1024 * 1024:
        state = json.loads(statepath.read_text())
        result['node_state_structure'] = list(state)[:20] if isinstance(state, dict) else type(state).__name__
        if isinstance(state, dict):
            workers = state.get('workers') or {}
            result['node_state'] = workers.get('local-01') if isinstance(workers, dict) else [r for r in workers if r.get('node_id') == 'local-01']
    result['update_evidence'] = []
    for p,v,n,t,h in decoded:
        if p.endswith('/evidence_index.jsonl') and v.get('task_id') in tids:
            basename = v.get('stored_as') or ''
            if pathlib.Path(basename).name != basename:
                continue
            path = ROOT/'03_evidence/inbox'/basename
            if path.is_file() and path.stat().st_size <= 1024 * 1024:
                raw = path.read_bytes()
                result['update_evidence'].append({'basename': basename, 'sha256': hashlib.sha256(raw).hexdigest(),
                    'index_hash_matches': hashlib.sha256(raw).hexdigest() == v.get('content_sha256'),
                    'document': json.loads(raw)})
    source = ROOT/'06_services/cloud-hub-api/main.py'
    rawsource = source.read_bytes()
    lines = rawsource.decode().splitlines()
    result['hub_source_sha256'] = hashlib.sha256(rawsource).hexdigest()
    result['hub_source_excerpts'] = {str(start)+'-'+str(end): [str(i+1)+': '+lines[i] for i in range(start-1,end)]
        for start,end in ((2043,2066),(2230,2259),(2440,2469),(2470,2499),(2500,2529),(2557,2578),(2641,2669),(2670,2693),(3274,3300),(3620,3649))}
    result['journal'] = {}
    for unit in ('cloud-hub-api-tls.service', 'cloud-hub-api.service', 'cloud-hub-worker-transport-mux.service'):
        output = subprocess.run(['journalctl','-u',unit,'--since','2026-09-09 09:58:00 UTC',
            '-n','1200','--no-pager','-o','json'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10).stdout
        events = []
        for raw in output.splitlines():
            entry = json.loads(raw)
            message = str(entry.get('MESSAGE') or '')
            access = re.search(r'"(GET|POST) (/api/(?:package/[^ ?"]+|node/[^ ?"]+|task/[^ ?"]+|evidence/upload))[^\"]*" (\d{3})', message)
            if access:
                events.append({'unix_us': entry.get('__REALTIME_TIMESTAMP'), 'method': access[1], 'path': access[2], 'status': int(access[3])})
            elif re.search(r'Exception|Error|Traceback',message):
                events.append({'unix_us': entry.get('__REALTIME_TIMESTAMP'), 'error_classes': sorted(set(re.findall(r'\b[A-Za-z]*(?:Error|Exception)\b',message))), 'traceback_header': 'Traceback' in message})
        result['journal'][unit] = events[-30:]
    c.close()
    print(json.dumps(clean(result), indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
