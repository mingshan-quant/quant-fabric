"""Frozen R3 SQL delta only; no network, entry invocation or production reads."""
import contextlib
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
FIXED = ROOT/'fixed/run/b100/worker165-d-once-bound-r3'
WORK = ROOT/'test-work'
WORK.mkdir(exist_ok=True)
tempfile.tempdir = str(WORK)
sys.dont_write_bytecode = True
BLOCKED = []


def resolved(path, fd=None):
    value = Path(os.fsdecode(path))
    if not value.is_absolute() and fd is not None and fd != -1:
        base = fcntl.fcntl(fd, 50, b'\0'*1024).split(b'\0', 1)[0]
        value = Path(os.fsdecode(base))/value
    return value.resolve()


def audit(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.exec'}:
        BLOCKED.append(event)
        raise AssertionError('external_activity_forbidden')
    if event == 'sqlite3.connect' and args[0] != ':memory:':
        value = str(args[0]).removeprefix('file:').split('?', 1)[0]
        if not resolved(value).is_relative_to(WORK):
            BLOCKED.append(event)
            raise AssertionError('sqlite_outside_fixture')
    targets = []
    if event == 'open' and not isinstance(args[0], int):
        path = resolved(args[0])
        if path.is_relative_to('/opt/quant-fabric') or path.is_relative_to('/run/lock'):
            BLOCKED.append(event)
            raise AssertionError('production_read_forbidden')
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            targets.append((args[0], None))
    elif event in {'os.mkdir', 'os.chmod', 'os.utime'}:
        targets.append((args[0], args[-1]))
    elif event in {'os.remove', 'os.rmdir'}:
        targets.append((args[0], args[1]))
    elif event in {'os.rename', 'os.link'}:
        targets.append((args[1], args[3]))
        if event == 'os.rename':
            targets.append((args[0], args[2]))
    elif event == 'os.symlink':
        targets.append((args[1], args[2]))
    for target, fd in targets:
        if not isinstance(target, int) and not resolved(target, fd).is_relative_to(ROOT):
            BLOCKED.append(event)
            raise AssertionError('outside_review_write_forbidden')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    with (ROOT/'TEST_OUTPUT.txt').open('x') as log, (ROOT/'TEST_RESULTS.json').open('x') as output:
        sys.addaudithook(audit)
        author = load('frozen_r3_sql_tests', FIXED/'test_sql_delta.py')
        d = author.d
        common = load('pinned_common', FIXED.parents[1]/'worker163-candidate/maintenance010_common.py')
        actual = json.loads((FIXED/'D165_EXACT_TASK_DOMAIN_ACTUAL.json').read_bytes())['observation']
        cases = []

        class Independent(unittest.TestCase):
            def test_exact_observed_query_and_no_status_or_projected_exclusion(self):
                captured = []
                for status in ('pending', 'running', 'failed', 'completed', None):
                    for projected in (None, '2026-10-09T16:00:00Z'):
                        db = author.database()
                        author.insert(db, 999999, 'tasks.jsonl',
                                      {'task_id': d.TASK, 'status': status, 'task_type': 'conflicting-type'}, projected)

                        class Capture:
                            def execute(self, query, parameters):
                                captured.append((query, parameters))
                                return db.execute(query, parameters)

                        self.assertTrue(d.existing_task(Capture()))
                        db.close()
                self.assertTrue(all(query == actual['query'] and parameters == (
                    actual['ledger_path'], actual['task_id']) for query, parameters in captured))
                cases.append({'case': 'same_measured_SQL_and_parameters', 'status_projected_permutations': 10,
                              'task_type_conflict_and_future_commit_not_excluded': True})

            def test_canonical_mapping_exact_string_and_escape_equivalence(self):
                values = [d.TASK, d.TASK.upper(), d.TASK+'suffix', ' '+d.TASK,
                          d.TASK+'\u0000suffix', d.TASK+'\u200b', True, False, 0, None, [d.TASK], {}]
                for value in values:
                    db = author.database()
                    author.insert(db, 1, 'tasks.jsonl', {'task_id': value, 'params': {'task_id': d.TASK}})
                    self.assertEqual(d.existing_task(db), value == d.TASK, repr(value))
                    db.close()
                db = author.database()
                raw = json.dumps({'task_id': d.TASK}).replace('readonly', '\\u0072eadonly')
                author.insert(db, 1, 'tasks.jsonl', raw)
                self.assertTrue(d.existing_task(db)); db.close()
                cases.append({'case': 'canonical_mapping_exact_ID', 'values': len(values),
                              'escaped_value_matches': True, 'NUL_and_zero_width_suffix_do_not_match': True})

            def test_bad_json_or_unavailable_json_function_fail_before_intent(self):
                for fault in ('malformed', 'unavailable'):
                    with tempfile.TemporaryDirectory() as temporary:
                        base = Path(temporary); db = author.database()
                        author.insert(db, 1, 'tasks.jsonl', '{bad' if fault == 'malformed' else {'task_id': 'other'})
                        if fault == 'unavailable':
                            db.create_function('json_extract', 2, None)
                        with patch.object(d, 'BASE', base), patch.object(common, 'database', return_value=db), \
                             patch.object(common, 'ceiling', return_value=6843), \
                             patch.object(d, 'snapshot', return_value={}), patch.object(d.subprocess, 'run') as call:
                            with self.assertRaises(sqlite3.OperationalError):
                                d.invoke(common, {}, 'dryrun', 'a'*64)
                            self.assertEqual(list(base.iterdir()), [])
                            call.assert_not_called()
                cases.append({'case': 'bad_JSON_or_JSON_function_unavailable', 'intent_files': 0, 'entry_calls': 0})

        original = unittest.defaultTestLoader.loadTestsFromTestCase(author.SqlDeltaTests)
        extra = unittest.defaultTestLoader.loadTestsFromTestCase(Independent)
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.TestSuite([original, extra]))
        report = {'author_SQL_tests': 6, 'independent_tests': 3, 'tests_run': result.testsRun,
                  'success': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
                  'cases': cases, 'blocked_attempts': BLOCKED, 'sqlite_version': sqlite3.sqlite_version,
                  'Provider_calls': 0, 'network_calls': 0, 'production_reads': 0, 'production_writes': 0,
                  'actual_CLI_invocations': 0, 'fixture_only': True,
                  'Hub_performance_source': 'Main fixed receipt; no new remote query',
                  'full_caller_and_binding_tests_rerun': False}
        json.dump(report, output, indent=2); output.write('\n')
        print(json.dumps(report))
        return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
