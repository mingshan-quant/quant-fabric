"""Explicit-path, bounded Hub budget/source read. Fed to python -B over SSH."""
import hashlib
import json
from pathlib import Path
import re
import signal
import socket
import sqlite3
import time
from datetime import datetime, timezone
from urllib.request import urlopen

signal.alarm(45)
ROOT = Path('/opt/quant-fabric')
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
BASE = ROOT / '04_reports' / MISSION
assert socket.gethostname() == 'cloud-hub-01'
identity = {'hostname': socket.gethostname()}
for key, expected in [('instance-id', 'i-j6c5p1lit9c8w4oq4wlr'),
                      ('region-id', 'cn-hongkong'), ('eipv4', '47.239.19.85')]:
    with urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
        identity[key] = response.read(256).decode().strip()
    assert identity[key] == expected, 'HOST_IDENTITY_MISMATCH'
out = {'observed_at': datetime.now(timezone.utc).isoformat(), 'identity': identity,
       'read_only': True, 'files': {}, 'programs': [], 'source_excerpts': {}}


def raw(path, limit=2*1024*1024):
    path = Path(path)
    assert ROOT in path.parents and path.resolve() == path
    if not path.exists():
        out['files'][str(path)] = {'exists': False}
        return None
    assert path.is_file() and path.stat().st_size <= limit
    data = path.read_bytes()
    out['files'][str(path)] = {'exists': True, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
    return data


def read(path):
    data = raw(path)
    return json.loads(data) if data is not None else None


instruction = raw(BASE / 'continuation-20260910-045339/OWNER_CONTINUATION.txt')
assert hashlib.sha256(instruction).hexdigest() == '76ba494de1d01d9165853792d454bce5e1468c6203ea2479d5fe5425603cbf65'
out['root_pointer'] = read(ROOT / '00_root_seed/current_root_package.json')
registry = read(ROOT / '09_configs/research_programs_v1.json')
out['registry'] = registry
assert len(registry['programs']) <= 12
for binding in registry['programs']:
    name = binding['path']
    assert re.fullmatch(r'11_packages/research_programs/carry-cashflow-development-20260909-v[0-9]+/program.json', name)
    doc = read(ROOT / name)
    assert doc['owner_contract'] == MISSION
    assert out['files'][str(ROOT/name)]['sha256'] == binding['sha256']
    out['programs'].append({'path': name, 'document': doc})
state = read(ROOT / '14_ledgers/research_program_state.json')
out['program_state'] = {'generated_at': state.get('generated_at'), 'task_owner': state.get('task_owner'),
                        'programs': [p for p in state.get('programs', [])
                                     if p.get('program_id', '').startswith('carry-cashflow-development-20260909-')]}
for name in ['09_configs/research_governance_consumer_v1.json', '09_configs/autonomous_development_v1.json',
             '14_ledgers/research_governance_state.json', '14_ledgers/autonomous_development_state.json']:
    doc = read(ROOT/name)
    if doc is not None:
        out[name] = {k: doc.get(k) for k in ('schema_version', 'enabled', 'budget', 'authority',
                     'authority_receipt', 'program_bindings', 'status', 'generated_at')}
for name in ['10_scripts/research_governance_consumer.py', '10_scripts/hermes_review_once.py',
             '10_scripts/governance_observer_receiver.py', '09_configs/hermes/scripts/research_governance_tick.sh']:
    out['files'][str(ROOT/name)] = {'exists': (ROOT/name).is_file()}
for name in ['10_scripts/research_program_controller.py', '10_scripts/observer_candidate_bridge.py',
             '10_scripts/development_economic_interpretation.py', '10_scripts/research_evidence_absorber.py']:
    data = raw(ROOT/name)
    if data is None:
        continue
    lines = data.decode().splitlines()
    pattern = r'budget|max_executions|continuation_lineage|BUDGET_COMPLETE|review_consumer|slippage|COST_PROJECTION_VERSION|research_program_controller|research_governance'
    selected = set()
    for i, line in enumerate(lines):
        if re.search(pattern, line, re.I):
            selected.update(range(max(0, i-2), min(len(lines), i+4)))
    out['source_excerpts'][name] = [{'line': i+1, 'text': lines[i]} for i in sorted(selected)[:220]]
for version in ('v7', 'v9'):
    for suffix in ('-result.json', '-native.zip'):
        raw(BASE / 'research' / (version+suffix))
db = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=2)
db.execute('PRAGMA query_only=ON')
db.execute('BEGIN')
deadline = time.monotonic()+12
db.set_progress_handler(lambda: int(time.monotonic()>deadline), 10000)
fields = ('task_id','status','created_at','claimed_at','completed_at','params.research_program_id',
          'params.research_trial_id','params.retry_of_task_id','params.task_family')
cols = ','.join("json_extract(payload_json,'$."+key+"')" for key in fields)
rows = db.execute('SELECT commit_seq,ordinal,payload_sha256,'+cols+
                  ' FROM outbox WHERE ledger_path=? AND json_extract(payload_json,\'$.task_id\') LIKE ?'
                  ' ORDER BY commit_seq,ordinal LIMIT 150',
                  (str(ROOT/'14_ledgers/tasks.jsonl'), 'root-ascent-20260909-%')).fetchall()
out['canonical_task_events'] = [{'commit_seq': r[0], 'ordinal': r[1], 'payload_sha256': r[2],
                               **dict(zip(fields,r[3:]))} for r in rows]
out['canonical_query_truncated'] = len(rows) == 150
db.close()
print(json.dumps(out, ensure_ascii=True, indent=2))
