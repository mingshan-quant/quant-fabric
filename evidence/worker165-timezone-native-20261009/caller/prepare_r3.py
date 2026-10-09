"""Create-only R3: keep canonical-task domain, move exact JSON match into SQLite."""
import difflib
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
OLD = BASE.parent/'worker165-d-once-bound-r2'
OLD_MANIFEST = 'acb363f48138bed25e5e2c2b4af6e222160e083c5da5b9ff9f2a97d7076f85ea'
ACTUAL_SHA = '7013e7cacb86bed3f1b7c424442819eb145fc115a70737b5a968980dae369679'
EXACT_ACTUAL_SHA = '5369844a30434ec5e13556f1a6f728d8bda6cde45c2f9408052fc5906b8cab73'
SQL = "SELECT payload_json FROM outbox WHERE ledger_path = ? AND json_extract(payload_json, '$.task_id') = ?"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()


def verify_old():
    raw = (OLD/'MANIFEST.json').read_bytes()
    assert sha(raw) == OLD_MANIFEST
    for row in json.loads(raw)['files']:
        path = Path(row['path'])
        assert not path.is_absolute() and '..' not in path.parts
        body = (OLD/path).read_bytes()
        assert len(body) == row['bytes'] and sha(body) == row['sha256'], row['path']


def exclusive(name, raw):
    path = BASE/name
    path.parent.mkdir(parents=True, exist_ok=True)
    assert not path.is_symlink()
    if path.exists():
        assert path.read_bytes() == raw, name
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def replace_once(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new, 1)


def main():
    verify_old()
    actual = (BASE.parent/'D165_TASK_DOMAIN_ACTUAL.json').read_bytes()
    assert sha(actual) == ACTUAL_SHA
    exclusive('D165_TASK_DOMAIN_ACTUAL.json', actual)
    exact_actual = (BASE.parent/'D165_EXACT_TASK_DOMAIN_ACTUAL.json').read_bytes()
    assert sha(exact_actual) == EXACT_ACTUAL_SHA
    observation = json.loads(exact_actual)['observation']
    assert observation['query'] == SQL and observation['deadline_seconds'] == 5
    assert observation['rows_are_matches_not_scan_count'] is True
    assert observation['canonical_ceiling'] == 6843 and observation['matches'] == []
    exclusive('D165_EXACT_TASK_DOMAIN_ACTUAL.json', exact_actual)
    exclusive('preimage/MANIFEST.json', (OLD/'MANIFEST.json').read_bytes())
    original = (OLD/'d_once.py').read_text()
    exclusive('preimage/d_once.py', original.encode())
    old = '''    # Match the original CLI's tasks-ledger identity domain, including committed
    # rows not yet projected. Filter metadata before reading large other payloads.
    rows = db.execute('SELECT payload_json FROM outbox WHERE ledger_path = ?',
                      (str(ROOT/'14_ledgers/tasks.jsonl'),))
    for row in rows:
        if json.loads(row['payload_json']).get('task_id') == TASK:
            return True
    return False
'''
    new = '''    # Use Main's measured query: canonical tasks path, exact SQLite task ID.
    # Only matching payloads return; no status/projected filter or LIMIT.
    rows = db.execute(
        'SELECT payload_json FROM outbox WHERE ledger_path = ? '
        "AND json_extract(payload_json, '$.task_id') = ?",
        (str(ROOT/'14_ledgers/tasks.jsonl'), TASK))
    return rows.fetchone() is not None
'''
    caller = replace_once(original, old, new)
    exclusive('d_once.py', caller.encode())
    for name in ('collect.py', 'INPUT.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json',
                 'original_profile_once.py', 'DEPENDENCIES.json', 'REPAIR_LINEAGE.json',
                 'ACTIVATION_ORIGINAL.json', 'BINDING.json', 'build_binding.py', 'test_once.py',
                 'CONTRACT_REFERENCE.json', 'ACTUAL_COUNTER_REFERENCE.json',
                 'D165_DRYRUN_PRE_INTENT_FAILURE.json', 'sources/safe_task_ingestion.py'):
        exclusive(name, (OLD/name).read_bytes())
    measurement = (OLD/'measure_query.py').read_text()
    measurement = replace_once(measurement,
        '341b2610fc403fc69fbaf4cee68deb2590d37d1888ecec0fc41467dac6843dff', sha(caller.encode()))
    measurement = measurement.replace('R2', 'R3').replace('worker165_r2_', 'worker165_r3_')
    exclusive('measure_query.py', measurement.encode())
    tests = (OLD/'test_sql_delta.py').read_text()
    tests = replace_once(tests, 'with self.assertRaises(json.JSONDecodeError):',
                         'with self.assertRaisesRegex(sqlite3.OperationalError, "malformed JSON"):')
    tests = replace_once(tests, 'self.assertEqual(len(seen), 1)', 'self.assertEqual(len(seen), 0)')
    tests = replace_once(tests, "sql = 'SELECT payload_json FROM outbox WHERE ledger_path = ?'", 'sql = '+repr(SQL))
    tests = tests.replace("(str(d.ROOT/'14_ledgers/tasks.jsonl'),))]",
                          "(str(d.ROOT/'14_ledgers/tasks.jsonl'), d.TASK))]")
    marker = "            raw = json.dumps({'task_id': d.TASK}).replace('qf-', '\\\\u0071f-', 1)"
    added = '''            for seq, value in enumerate((None, 123, {}, [d.TASK], 'qf-worker165-D-readonly-20261009-00?'), 4):
                insert(db, seq, 'tasks.jsonl', {'task_id': value, 'note': '\\u4e2d\\u6587\\ufffd'})
            self.assertFalse(d.existing_task(db))
'''
    tests = replace_once(tests, marker, added + marker)
    tests = replace_once(tests, "insert(db, 4, 'tasks.jsonl', raw)", "insert(db, 9, 'tasks.jsonl', raw)")
    tests = replace_once(tests,
        "            self.assertFalse(d.existing_task(db))\n            insert(db, 2, 'tasks.jsonl', '{bad-authoritative-task')",
        "            self.assertFalse(d.existing_task(db))\n"
        "            for invalid in ('{bad-authoritative-task', '{\\\"task_id\\\":\\\"\\u4e71\\u7801', '{\\\"x\\\":}'):\n"
        "                insert(db, 2, 'tasks.jsonl', invalid)\n"
        "                with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):\n"
        "                    d.existing_task(db)\n"
        "                db.execute('DELETE FROM outbox WHERE commit_seq=2')\n"
        "            insert(db, 2, 'tasks.jsonl', '{bad-authoritative-task')")
    exclusive('test_sql_delta.py', tests.encode())
    delta = ''.join(difflib.unified_diff(original.splitlines(True), caller.splitlines(True),
        fromfile='frozen-R2/d_once.py', tofile='R3/d_once.py'))
    exclusive('SQL_DELTA.patch', delta.encode())
    exclusive('QUERY.json', encode({'query': SQL, 'parameters': [
        '/opt/quant-fabric/14_ledgers/tasks.jsonl', 'qf-worker165-D-readonly-20261009-001'],
        'no_LIMIT': True, 'returns': 'payload_json for exact matching row only',
        'deadline_seconds': 5, 'resets_or_extends_deadline': False,
        'committed_but_unprojected_included': True, 'new_index': False,
        'R2_actual_receipt_sha256': ACTUAL_SHA, 'exact_query_actual_receipt_sha256': EXACT_ACTUAL_SHA,
        'production_measurement_source': 'Main one actual same5s read-only run',
        'one_observed_elapsed_seconds': observation['elapsed_seconds'], 'matching_rows': 0,
        'cold_read_or_permanent_latency_claim': False, 'scan_count_is_zero': False}))
    verify_old()
    print(encode({'prepared': True, 'caller_sha256': sha(caller.encode()), 'production_calls': 0}).decode())


if __name__ == '__main__':
    main()
