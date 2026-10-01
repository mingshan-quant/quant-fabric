"""Isolated source retention; all uploads are local test doubles, never HTTP."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
import zipfile
from unittest.mock import patch

sys.dont_write_bytecode = True
from test_export_diagnostics import HERE, STAGE, BASELINE, STRATEGY, sha, parse_segment
import qf_research_cashflow as cashflow

CANDIDATE = HERE / 'source-capture-candidate'


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def methods(path):
    names = {'_native_execution_conformance', '_native_export_error_observation', '_original_export_recovery_upload_ok'}
    tree = ast.parse(path.read_bytes())
    nodes = [x for x in ast.walk(tree) if isinstance(x, ast.FunctionDef) and x.name in names]
    cls = ast.ClassDef(name='IsolatedWorker', bases=[], keywords=[], body=nodes, decorator_list=[])
    scope = dict(os=os, uuid=uuid)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), 'exec'), scope)
    return scope['IsolatedWorker']()


def native_ok(result):
    tree = ast.parse((CANDIDATE / 'local_worker_client.py').read_bytes())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_run_structured_backtest')
    assignments = [x for x in ast.walk(fn) if isinstance(x, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id in {'native_checks', 'native_ok'} for t in x.targets)]
    scope = {'native_result': result}
    exec(compile(ast.Module(body=assignments, type_ignores=[]), '<actual-native-success-predicate>', 'exec'), scope)
    return scope['native_ok']


def main():
    paths = [Path(__file__), HERE / 'test_export_diagnostics.py', BASELINE,
             CANDIDATE / 'local_worker_client.py', CANDIDATE / 'qf_native_execution_artifact.py',
             STAGE / 'qf_native_execution_artifact.py', STAGE / 'qf_research_cashflow.py',
             STAGE / 'qf_native_execution_contract.py']
    pins = {str(p): sha(p.read_bytes()) for p in paths}
    old = load_module(STAGE / 'qf_native_execution_artifact.py', 'preimage_native_artifact')
    new = load_module(CANDIDATE / 'qf_native_execution_artifact.py', 'candidate_native_artifact')
    records = []
    def check(condition, name):
        if not condition:
            raise AssertionError(name)
        records.append({'case': name, 'passed': True})
    def fails(call, exception, prefix, name):
        try:
            call()
        except exception as exc:
            check(str(exc).startswith(prefix), name)
        else:
            raise AssertionError(name + ': unexpected pass')
    old_tree = ast.parse((STAGE / 'qf_native_execution_artifact.py').read_bytes())
    new_tree = ast.parse((CANDIDATE / 'qf_native_execution_artifact.py').read_bytes())
    for name in ('read_bounded', 'archive_parts', 'make_capsule', 'read_capsule', 'recompute_native_execution'):
        a = next(x for x in old_tree.body if isinstance(x, ast.FunctionDef) and x.name == name)
        b = next(x for x in new_tree.body if isinstance(x, ast.FunctionDef) and x.name == name)
        check(ast.dump(a) == ast.dump(b), 'strict_source_or_semantic_function_unchanged_' + name)
    with tempfile.TemporaryDirectory(prefix='source-test-', dir=HERE) as temporary:
        root = Path(temporary)
        path = root / 'backtest-result-2026-09-20_05-26-30.zip'
        metadata = path.with_suffix('.meta.json')
        stats = b'{"diagnostic":1e-40}'
        embedded = b'# synthetic inert strategy fixture\n'
        def archive(raw=stats, extras=()):
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr(path.stem + '.json', raw)
                z.writestr(path.stem + '_' + STRATEGY + '.py', embedded)
                for name, body in extras:
                    z.writestr(name, body)
            metadata.write_bytes(b'{}')
        archive()
        fails(lambda: old.capture_export(path, root, STRATEGY), cashflow.CashflowError,
              'numeric_bound_exceeded:', 'baseline_capture_loses_snapshot_on_semantic_failure')
        snapshot = new.capture_export_sources(path, root, STRATEGY)
        check(snapshot['stats'] == stats and snapshot['embedded'] == embedded and snapshot['metadata'] == b'{}'
              and snapshot['archive'] == path.read_bytes() and 'export' not in snapshot,
              'candidate_captures_exact_bounded_sources_without_semantic_decode')
        fails(lambda: new.capture_export(path, root, STRATEGY), cashflow.CashflowError,
              'numeric_bound_exceeded:', 'legacy_capture_export_api_remains_strict')
        worker = methods(CANDIDATE / 'local_worker_client.py')
        task_id = 'synthetic-source-retention-only'
        worker._current_claim_context = dict(task_id=task_id, claim_id='fixture-claim',
                                              worker_generation='fixture-generation', lease_token='fixture-lease')
        worker._runtime_instance_id = 'fixture-generation'
        worker.config = {'current_task': task_id}
        worker.evidence_dir = root / 'evidence'
        worker.evidence_dir.mkdir()
        uploads = []
        receipt = {'status': 'stored', 'evidence_id': 'synthetic:local-only'}
        def upload(tid, filename, evidence_type):
            uploads.append({'task_id': tid, 'type': evidence_type, 'body': Path(filename).read_bytes()})
            return dict(receipt)
        worker.upload_evidence = upload
        audit = json.dumps({'schema_version': 'freqtrade_offline_metadata_runtime_audit_v1'}).encode()
        backtest = {'started_at': '2026-09-20T05:26:22+00:00', 'finished_at': '2026-09-20T05:26:31+00:00'}
        with patch.dict(sys.modules, {'qf_native_execution_artifact': new}):
            parsed = parse_segment(CANDIDATE / 'local_worker_client.py', worker, path, root)
            check(parsed['native_snapshot']['stats'] == stats
                  and parsed['native_parse_diagnostic']['stage'] == 'parse_export_json'
                  and parsed['native_parse_diagnostic']['code'] == 'numeric_bound_exceeded'
                  and not parsed['structured']['trade_cashflow_evidence']['complete'],
                  'real_worker_parse_segment_keeps_snapshot_and_failed_cashflow')
            result = worker._native_execution_conformance(task_id, {}, snapshot, audit, {}, backtest)
            check(len(uploads) == 1 and result['source_capsule_receipt_present'] is True
                  and result['parse_diagnostic']['code'] == 'numeric_bound_exceeded'
                  and result['parse_diagnostic']['stage'] == 'recompute_native_execution'
                  and not result.get('report') and not native_ok(result),
                  'full_worker_method_test_upload_precedes_strict_recompute_and_cannot_succeed')
            source, parts = new.read_capsule(uploads[-1]['body'])
            check(parts['stats.json'] == stats and parts['strategy.py'] == embedded
                  and parts['export_metadata.json'] == b'{}' and parts['runtime_audit.json'] == audit
                  and source['worker_observed_native_zip_sha256'] == sha(path.read_bytes()),
                  'uploaded_filtered_capsule_preserves_exact_parts_and_original_zip_digest')
            check(set(parts) == {'stats.json', 'strategy.py', 'export_metadata.json', 'runtime_audit.json'}
                  and uploads[-1]['type'] == old.ARCHIVE_TYPE, 'unchanged_filtered_capsule_type_and_members')
            for key in ('task_id', 'claim_id', 'worker_generation', 'lease_token'):
                original = worker._current_claim_context[key]
                worker._current_claim_context[key] = ''
                before = len(uploads)
                fails(lambda: worker._native_execution_conformance(task_id, {}, snapshot, audit, {}, backtest),
                      new.SourceError, 'native_export_active_claim_required', 'claim_guard_' + key)
                check(len(uploads) == before, 'claim_failure_no_upload_' + key)
                worker._current_claim_context[key] = original
            before = len(uploads)
            fails(lambda: worker._native_execution_conformance(task_id, {}, None, audit, {}, backtest),
                  new.SourceError, 'native_export_source_unavailable', 'missing_snapshot_still_blocks')
            check(len(uploads) == before, 'missing_snapshot_no_upload')
            fails(lambda: worker._native_execution_conformance(task_id, {}, snapshot, b'{"secret":"x"}', {}, backtest),
                  new.SourceError, 'native_runtime_audit_field_scope', 'audit_scope_still_blocks')
            check(len(uploads) == before, 'invalid_audit_no_upload')
            report = {'checks': {str(i): {'quality': 'MATCH'} for i in range(8)}, 'conformant': True}
            def recompute(*args):
                if not uploads:
                    raise AssertionError('recompute_before_upload')
                return report
            with patch.object(new, 'recompute_native_execution', recompute):
                for value in ({}, {'status': 'skipped_duplicate', 'evidence_id': 'duplicate_local'}):
                    receipt.clear(); receipt.update(value)
                    result = worker._native_execution_conformance(task_id, {}, snapshot, audit, {}, backtest)
                    check(result['source_capsule_receipt_present'] is False and not native_ok(result),
                          'no_success_with_missing_or_duplicate_receipt_' + str(len(value)))
                receipt.clear(); receipt.update(status='stored', evidence_id='synthetic:local-only')
                result = worker._native_execution_conformance(task_id, {}, snapshot, audit, {}, backtest)
                check(result['report'] == report and native_ok(result), 'success_predicate_unchanged_with_synthetic_match_and_receipt')
        metadata.unlink()
        fails(lambda: new.capture_export_sources(path, root, STRATEGY), new.SourceError,
              'native_export_metadata_missing', 'missing_metadata_not_bypassed')
        archive(extras=[('../escape.json', b'{}')])
        fails(lambda: new.capture_export_sources(path, root, STRATEGY), new.SourceError,
              'native_archive_member_path', 'archive_path_traversal_not_bypassed')
        archive(extras=[('unrelated.json', b'{}')])
        fails(lambda: new.capture_export_sources(path, root, STRATEGY), new.SourceError,
              'native_archive_stats_member', 'ambiguous_stats_not_bypassed')
        archive()
        other = root / 'other'; other.mkdir()
        fails(lambda: new.capture_export_sources(path, other, STRATEGY), new.SourceError,
              'native_archive_not_current_run_directory', 'other_run_not_bypassed')
    check(all(sha(Path(p).read_bytes()) == h for p, h in pins.items()), 'all_original_inputs_unchanged')
    result = {'classification': 'ISOLATED_SOURCE_RETENTION_CANDIDATE_NOT_ACTUAL_ARCHIVE_REPLAY',
              'passed': True, 'test_count': len(records), 'testresults': records,
              'input_pins': [{'path': p, 'sha256': h} for p, h in sorted(pins.items())],
              'uploads': 'test doubles only; bytes remained inside temporary sidecar directory',
              'actual_raw_archive_available': False, 'strict_parser_limits_changed': False,
              'economic_runs': 0, 'model_calls': 0, 'production_changes': 0, 'acceptance': False,
              'caveat': 'Same filtered capsule protocol: original ZIP hash is Worker-observed, not recomputed from capsule. Not full ZIP archival.'}
    target = HERE / 'source-capture-results.json'
    if target.is_symlink():
        raise ValueError('output_symlink')
    target.write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'passed': True, 'test_count': len(records), 'results_sha256': sha(target.read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
