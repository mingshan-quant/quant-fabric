"""Local-only candidate preparation; deployment must use the existing checkpoint lock/CAS."""
import copy
import hashlib
import json
from pathlib import Path


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def prepare(index_raw, record_raw, spec, successor_path, recorded_at):
    index = json.loads(index_raw)
    record = json.loads(record_raw)
    rows = [r for r in index['entries'] if r['role']=='source_record']
    if len(rows)!=1 or rows[0]['sha256']!=sha(record_raw):
        raise ValueError('SOURCE_PREIMAGE_MISMATCH')
    path = Path(successor_path)
    if path.is_absolute() or '..' in path.parts or not path.parts[0].startswith('knowledge-closure-'):
        raise ValueError('SOURCE_SUCCESSOR_PATH')
    if successor_path==rows[0]['path']:
        raise ValueError('HISTORY_OVERWRITE_FORBIDDEN')
    new_record = copy.deepcopy(record)
    new_record['frozen_capacity'] = copy.deepcopy(spec)
    # Preserve the prior record's truth cutoff; capacity is older, not a new operating claim.
    new_record_raw = encoded(new_record)
    new_index = copy.deepcopy(index)
    for row in new_index['entries']:
        if row['role']=='source_record':
            row.update(path=successor_path, sha256=sha(new_record_raw), recorded_at=recorded_at)
    new_index_raw = encoded(new_index)
    plan = {'mode':'CANDIDATE_ONLY_NOT_DEPLOYED', 'expected_checkpoint_sha256':sha(index_raw),
        'expected_source_sha256':sha(record_raw), 'prior_source_path':rows[0]['path'],
        'new_source_path':successor_path, 'new_source_sha256':sha(new_record_raw),
        'new_checkpoint_sha256':sha(new_index_raw),
        'lock':'knowledge/runtime/delivery-checkpoint.lock',
        'procedure':'Acquire existing writer lock; re-read both expected hashes; fail on mismatch; preserve checkpoint preimage; create immutable successor; CAS checkpoint source_record only; read back. Retain old source. No report/QQ delivery.'}
    return new_record_raw, new_index_raw, plan
