"""Freeze only this local R3 query delta and isolated tests."""
import ast
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import prepare_r3 as p


def write(name, raw):
    with (BASE/name).open('xb') as stream:
        stream.write(raw)


def main():
    p.verify_old()
    counts = {}
    for name, expected in (('test_once.py', 14), ('test_sql_delta.py', 6)):
        tree = ast.parse((BASE/name).read_bytes())
        assert sum(isinstance(node, ast.FunctionDef) and node.name.startswith('test_')
                   for node in ast.walk(tree)) == expected
        run = subprocess.run([sys.executable, '-I', '-B', str(BASE/name)],
                             capture_output=True, timeout=30)
        write(name+'.stdout', run.stdout)
        write(name+'.stderr', run.stderr)
        if run.returncode:
            raise SystemExit(run.returncode)
        counts[name] = expected
    p.verify_old()
    unchanged = ('collect.py', 'INPUT.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json',
                 'DEPENDENCIES.json', 'original_profile_once.py', 'REPAIR_LINEAGE.json')
    assert all((BASE/name).read_bytes() == (p.OLD/name).read_bytes() for name in unchanged)
    result = {'status': 'LOCAL_SQL_DELTA_WITH_MAIN_MEASUREMENT_PENDING_INDEPENDENT_REVIEW',
              'author_tests': 'PASS', 'tests': 20, 'test_counts': counts,
              'caller_sha256': p.sha((BASE/'d_once.py').read_bytes()),
              'R2_manifest_sha256': p.OLD_MANIFEST, 'R2_actual_query_receipt_sha256': p.ACTUAL_SHA,
              'exact_query_actual_receipt_sha256': p.EXACT_ACTUAL_SHA,
              'runtime_delta': 'Main measured exact ledger AND json_extract SQL; only matching payload return',
              'SQL_LIMIT': False, 'new_index': False, 'database_guard_seconds': 5,
              'deadline_extended_or_reset': False,
              'production_measurement_source': 'Main one actual read-only run',
              'one_observed_elapsed_seconds': 0.081940,
              'cold_read_or_permanent_latency_claim': False,
              'R2_preserved': True, 'unchanged_material': list(unchanged),
              'SSH_calls': 0, 'Hub_CLI_calls': 0, 'SDK_calls': 0, 'Provider_calls': 0,
              'production_writes': 0, 'dryrun_executed': False, 'ingest_executed': False,
              'independent_acceptance': False}
    write('RESULT.json', p.encode(result))
    files = []
    for path in sorted(BASE.rglob('*')):
        if path.is_file():
            assert not path.is_symlink() and '__pycache__' not in path.parts
            raw = path.read_bytes()
            files.append({'path': path.relative_to(BASE).as_posix(), 'bytes': len(raw), 'sha256': p.sha(raw)})
    raw = p.encode({'schema': 'worker165_caller_R3_sqlite_exact_task_precheck_v1',
                    'files': files, 'total_bytes': sum(row['bytes'] for row in files)})
    write('MANIFEST.json', raw)
    print(p.encode({'manifest_sha256': p.sha(raw), 'files': len(files),
                    'total_bytes': sum(row['bytes'] for row in files), 'tests': 20}).decode())


if __name__ == '__main__':
    main()
