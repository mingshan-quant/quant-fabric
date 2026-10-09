"""Hub-local read-only collection/reconciliation. No SSH, dispatch or retry."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import d_once as d


def collect(common, intent_sha, reconcile):
    d.require_generation()
    intent = json.loads(common.pinned(d.BASE/'ingest.intent.json', intent_sha))
    d.need(intent.get('task_id') == d.TASK and intent.get('mode') == 'ingest'
           and intent['worker']['generation'] == d.GENERATION, 'exact_ingest_intent_required')
    payload = d.exact_payload(common.pinned(d.BASE/d.INPUT, intent['input_sha256']),
                              common.read(d.BASE/'DIAGNOSTIC_TASK.NOT_ISSUED.json'))
    result_path = d.BASE/'ingest.result.json'
    result = json.loads(common.read(result_path)) if result_path.exists() else None
    if result:
        d.need(result.get('intent_sha256') == intent_sha, 'result_intent_mismatch')
    confirmed = bool(result and result.get('state') == 'RETURNED_CONFIRMED')
    d.need(confirmed or reconcile, 'unknown_requires_explicit_readonly_reconcile')
    raw = common.pinned(d.OLD/'collect_maintenance010_r2.py', d.COLLECTOR_SHA)
    readers = d.functions(raw, ('selected_rows', 'read_small_report', 'evidence'),
        {'c': common, 'Path': Path, 'json': json, 'os': os, 'stat': stat}, 'original_collector')
    db = common.database()
    try:
        floor, end = intent['pre_call_canonical_ceiling']+1, common.ceiling(db)
        rows = readers['selected_rows'](db, floor, end) if end >= floor else []
        ingestions = []
        for row in rows:
            p = row['payload']
            if row['ledger_path'] != str(d.ROOT/'14_ledgers/tasks.jsonl') or p.get('status') != 'pending':
                continue
            d.need(all(p.get(key) == value for key, value in payload.items()), 'task_id_payload_conflict')
            commit = db.execute('SELECT commit_seq,command_id,commit_sha256 FROM commits WHERE commit_seq=?',
                                (row['commit_seq'],)).fetchone()
            d.need(commit and commit['command_id'].startswith('task_ingestion:'), 'ingestion_commit_required')
            ingestions.append(dict(commit))
        if confirmed:
            d.need(any(c['commit_seq'] == result['commit_seq'] for c in ingestions), 'confirmed_commit_not_found')
    finally:
        db.close()
    reports = readers['evidence'](rows)
    return {'schema': 'qf_worker168_D_once_readonly_collect_v1', 'task_id': d.TASK,
        'observed_utc': common.utc(), 'intent_sha256': intent_sha, 'canonical_floor': floor,
        'canonical_ceiling': end, 'rows': rows, 'reports': reports, 'ingestions': ingestions,
        'reconciliation': 'EXACT_INGEST_FOUND' if ingestions else 'NOT_FOUND_NOT_PROOF_OF_NO_EFFECT',
        'read_only': True, 'new_tasks': 0, 'Provider_calls': 0, 'no_redispatch_authorized': True,
        'diagnostic_success_is_not_2GB_window_qualification': True}


MAX_COMPLETE_CAPTURE_BYTES = 32 * 1024 * 1024

def encode_complete(value):
    raw = d.encode(value)
    d.need(len(raw) <= MAX_COMPLETE_CAPTURE_BYTES, 'complete_capture_bound_no_field_truncation')
    return raw


def main():
    d.require_generation()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--intent-sha256', required=True)
    p.add_argument('--reconcile-unknown', action='store_true')
    args = p.parse_args()
    d.need(Path(__file__).resolve().parent == d.BASE, 'fixed_hub_location_required')
    common = d.original_common()
    value = collect(common, args.intent_sha256, args.reconcile_unknown)
    raw = encode_complete(value)
    target = d.BASE/('COLLECT_'+d.sha(raw)+'.json')
    common.exclusive(target, raw)
    print(json.dumps({'file': str(target), 'sha256': d.sha(raw), 'rows': len(value['rows']),
                      'reports': len(value['reports']), 'reconciliation': value['reconciliation']}))


if __name__ == '__main__':
    main()
