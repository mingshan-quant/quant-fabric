"""Bounded read-only allocation capture; no model, dispatch or state writes."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

ORIGINAL = 'economic-loop-supply-c01-20260919'
OLD = ORIGINAL+'-repair3'
TASK = OLD+'-idea-01'


def capture(root, base):
    root, base = Path(root), Path(base)
    files = {}
    def read(path):
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 16777216:
            raise ValueError('BOUNDED_PLAIN_FILE_REQUIRED')
        raw = path.read_bytes()
        files[str(path.relative_to(root))] = {
            'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
            'base64': base64.b64encode(raw).decode()}
        return raw
    registry = root/'09_configs/research_programs_v1.json'
    state = root/'14_ledgers/research_development_supply_state.json'
    before, state_before = read(registry), read(state)
    hold = json.loads(before).get('development_supply', {}).get('engineering_hold_reference')
    if hold is not None:
        expected = base/'supply-grammar-hold/intent.json'
        if hold != str(expected.relative_to(root)):
            raise ValueError('UNREVIEWED_ENGINEERING_HOLD_REFERENCE')
        for name in ('intent.json', 'registry.preimage.json', 'receipt.json'):
            read(expected.parent/name)
    read(root/'00_root_seed/current_root_package.json')
    read(root/'14_ledgers/latest_node_state.json')
    inventory = {}
    for suffix in ('', '-repair1', '-repair2', '-repair3'):
        pid = ORIGINAL+suffix
        directory = root/'11_packages/research_supply'/pid
        read(directory/'policy.json')
        requests = directory/'requests'
        inventory[pid] = {}
        for d in sorted(requests.iterdir()):
            if d.is_symlink() or not d.is_dir() or not d.name.isdigit():
                raise ValueError('UNREVIEWED_REQUEST_ENTRY')
            inventory[pid][d.name] = sorted(p.name for p in d.iterdir())
            for p in sorted(d.iterdir()):
                if p.name in ('request.json', 'decision.json'):
                    read(p)
    for name in ('same-allocation-repair1-v128', 'same-allocation-repair2-v129',
                 'same-allocation-repair3-v130'):
        read(base/name/'receipt.json')
    old = json.loads(read(root/'11_packages/research_supply'/OLD/'policy.json'))
    db = sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
    db.execute('PRAGMA query_only=ON'); db.execute('BEGIN')
    history = {}
    for name in ('tasks', 'results', 'evidence_index'):
        rows = db.execute("SELECT commit_seq,ordinal,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001",
                          (old['canonical_floor'], str(root/'14_ledgers'/f'{name}.jsonl'))).fetchall()
        if len(rows) > 20000:
            raise ValueError('CANONICAL_HISTORY_BOUND')
        history[name] = [dict(json.loads(raw), _v8_commit_seq=seq, _v8_projection_ordinal=ordinal)
                         for seq, ordinal, raw in rows if str(json.loads(raw).get('task_id', '')).startswith(ORIGINAL)]
    head = db.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
    db.close()
    for row in history['evidence_index']:
        if row.get('task_id') == TASK and row.get('evidence_type') == 'deepseek_harness_real_research':
            name = row['stored_as']
            if Path(name).name != name:
                raise ValueError('RAW_PATH_SCOPE')
            raw = read(root/'03_evidence/inbox'/name)
            if hashlib.sha256(raw).hexdigest() != row['content_sha256']:
                raise ValueError('RAW_CONTENT_BINDING')
    programs = sorted(str(p.relative_to(root)) for p in (root/'11_packages/research_programs').glob(ORIGINAL+'*'))
    if registry.read_bytes() != before or state.read_bytes() != state_before:
        raise ValueError('CAPTURE_SCOPE_CHANGED_RETRY_READ_ONLY')
    return {'schema_version': 'repair4_readonly_capture_v1',
            'observed_at': datetime.now(timezone.utc).isoformat(), 'canonical_head': head,
            'root': str(root), 'base': str(base.relative_to(root)), 'files': files,
            'inventory': inventory, 'history': history, 'allocation_program_paths': programs,
            'repair4_exists': (root/'11_packages/research_supply'/(ORIGINAL+'-repair4')).exists()}


if __name__ == '__main__':
    # The source is executed via the existing identity-gated, read-only SSH helper.
    import sys
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from context import run, REMOTE
    code = Path(__file__).read_text().split("if __name__ == '__main__':")[0]
    result = run(code+f"\nprint(json.dumps(capture('/opt/quant-fabric', {REMOTE!r})))", 35)
    out = Path(__file__).resolve().parent/'captures'
    out.mkdir(exist_ok=True)
    target = out/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    raw = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    with target.open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'capture': str(target), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'head': result['canonical_head'], 'inventory': result['inventory']}))
