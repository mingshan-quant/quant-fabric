"""Pure parser/error-observation tests; never instantiate or run a Worker."""
import argparse
import ast
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
STAGE = C / 'worker-publication/targets/v130/stage-v130'
BASELINE = STAGE / 'local_worker_client.py'
CANDIDATE = HERE / 'candidate/local_worker_client.py'
STRATEGY = 'QFDevelopmenta11ce911476eeeb2f814f86e'
sys.path.insert(0, str(STAGE))
import qf_research_cashflow as cashflow
import qf_native_execution_artifact as native


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def worker_methods(path):
    tree = ast.parse(path.read_bytes())
    names = {'_native_export_error_observation', '_classify_backtest_failure', '_classify_process_failure_text'}
    methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    cls = ast.ClassDef(name='WorkerMethods', bases=[], keywords=[], body=methods, decorator_list=[])
    scope = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), 'exec'), scope)
    return scope['WorkerMethods']()


def parse_segment(path, worker, result_file, run_dir, metric_error=None):
    tree = ast.parse(path.read_bytes())
    function = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_run_structured_backtest')
    start = next(i for i, n in enumerate(function.body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'structured' for t in n.targets))
    end = next(i for i in range(start, len(function.body)) if isinstance(function.body[i], ast.If)
               and ast.unparse(function.body[i].test) == "params.get('require_trade_cashflows') and (not structured)")
    def metrics(*args):
        if metric_error is not None:
            raise metric_error
        return {'test_only_not_economic_evidence': True}
    worker._extract_backtest_metrics = metrics
    scope = dict(self=worker, result_file=result_file, run_dir=run_dir, native_required=True,
                 strategy_name=STRATEGY, pair='BTC/USDT:USDT', timeframe='1h', timerange='20250601-20260712',
                 backtest={}, params={'require_trade_cashflows': True})
    selected = ast.Module(body=function.body[start:end + 1], type_ignores=[])
    exec(compile(ast.fix_missing_locations(selected), str(path), 'exec'), scope)
    return scope


class RemoveDiagnostics(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        if node.name == '_native_export_error_observation':
            return None
        return self.generic_visit(node)

    def visit_Assign(self, node):
        if any(isinstance(t, ast.Name) and t.id in {'native_parse_diagnostic', 'native_parse_stage'} for t in node.targets):
            return None
        return self.generic_visit(node)

    def visit_Dict(self, node):
        keep = [(k, v) for k, v in zip(node.keys, node.values)
                if not isinstance(k, ast.Constant) or k.value != 'native_export_parse_diagnostic']
        node.keys, node.values = [x[0] for x in keep], [x[1] for x in keep]
        return self.generic_visit(node)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', type=Path, default=CANDIDATE)
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    inputs = [BASELINE, candidate, Path(__file__).resolve(), HERE / 'CURRENT_IDENTITY.json',
              HERE.parent / 'first-economic-raw.json', STAGE / 'qf_native_execution_artifact.py',
              STAGE / 'qf_research_cashflow.py', STAGE / 'qf_native_execution_contract.py']
    pins = {str(p): sha(p.read_bytes()) for p in inputs}
    identity = json.loads((HERE / 'CURRENT_IDENTITY.json').read_bytes())
    for item in identity['members']:
        if sha(Path(item['local_path']).read_bytes()) != item['sha256']:
            raise ValueError('current_package_source_mismatch')
    original_tree, candidate_tree = ast.parse(BASELINE.read_bytes()), ast.parse(candidate.read_bytes())
    results = []
    def check(ok, name):
        if not ok:
            raise AssertionError(name)
        results.append({'case': name, 'passed': True})
    check(ast.dump(RemoveDiagnostics().visit(candidate_tree)) == ast.dump(original_tree),
          'candidate_AST_is_original_except_additive_diagnostics')
    worker = worker_methods(candidate)
    raw = json.loads((HERE.parent / 'first-economic-raw.json').read_bytes())['value']
    check(worker._classify_backtest_failure(raw['backtest_command'], raw['parse_error'], raw['export_diagnostics'])
          == 'config_error', 'actual_success_logs_reproduce_misleading_config_error_not_fixed_here')
    check(raw['backtest_command']['returncode'] == 0 and raw['parse_error'] == 'native_export_parse_failed'
          and raw['structured_backtest_result']['native_execution_conformance']['source_error'] == 'native_export_source_unavailable',
          'actual_failure_is_before_snapshot_assignment')
    cases = [
        ('duplicate_json_key', b'{"strategy":{},"strategy":{}}'),
        ('invalid_json', b'{'),
        ('nonfinite_number', b'{"diagnostic":NaN}'),
        ('nonfinite_number', b'{"diagnostic":Infinity}'),
        ('numeric_bound_exceeded', b'{"diagnostic":1e-40}'),
        ('numeric_bound_exceeded', b'{"diagnostic":1e25}'),
        ('object_limit', json.dumps({str(i): i for i in range(513)}).encode()),
        ('collection_limit', json.dumps({'diagnostic': [0] * 10001}).encode()),
        ('value_limit', json.dumps({'diagnostic': 'x' * 4097}).encode()),
        ('invalid_text', b'{"bad\\nkey":0}'),
        ('structure_limit', b'{"diagnostic":' + b'[' * 26 + b'0' + b']' * 26 + b'}'),
    ]
    with tempfile.TemporaryDirectory(dir=HERE, prefix='isolated-') as temporary:
        directory = Path(temporary)
        path = directory / 'backtest-result-2026-09-20_05-26-30.zip'
        meta = path.with_suffix('.meta.json')
        def archive(stats, with_metadata=True):
            with zipfile.ZipFile(path, 'w') as output:
                output.writestr(path.stem + '.json', stats)
                output.writestr(path.stem + '_' + STRATEGY + '.py', b'# synthetic parser fixture, never executed\n')
            if with_metadata:
                meta.write_bytes(b'{}')
            elif meta.exists():
                meta.unlink()
        for index, (expected, stats) in enumerate(cases):
            archive(stats)
            before = sha(path.read_bytes())
            old = parse_segment(BASELINE, worker, path, directory)
            new = parse_segment(candidate, worker, path, directory)
            check(old['parse_error'] == new['parse_error'] == 'native_export_parse_failed'
                  and old['native_snapshot'] is None and new['native_snapshot'] is None,
                  'unchanged_legacy_failure_and_no_snapshot_' + str(index))
            check(new['native_parse_diagnostic'] == {
                'schema_version': 'native_export_parse_failure_v1', 'stage': 'capture_export',
                'exception_family': 'CashflowError', 'code': expected, 'evidence_validated': False},
                'safe_exact_cashflow_code_' + str(index))
            check(old['structured'] == new['structured'] and not new['structured']['trade_cashflow_evidence']['complete']
                  and new['structured']['trade_cashflow_evidence']['status'] == 'INVALID'
                  and sha(path.read_bytes()) == before, 'no_evidence_upgrade_or_source_mutation_' + str(index))
        archive(b'{"strategy":{}}', with_metadata=False)
        new = parse_segment(candidate, worker, path, directory)
        check(new['parse_error'] == 'native_export_metadata_missing'
              and new['native_parse_diagnostic']['exception_family'] == 'SourceError', 'missing_metadata_stays_explicit_SourceError')
        archive(b'{"strategy":{}}')
        old = parse_segment(BASELINE, worker, path, directory)
        new = parse_segment(candidate, worker, path, directory)
        check(old['parse_error'] == new['parse_error'] == '' and new['native_parse_diagnostic'] == {}
              and old['structured'] == new['structured'], 'successful_capture_unchanged_not_validation_or_economics')
        new = parse_segment(candidate, worker, path, directory, TypeError('do not expose /private/path'))
        check(new['native_parse_diagnostic']['stage'] == 'extract_metrics' and new['native_snapshot'] is not None
              and new['native_parse_diagnostic']['exception_family'] == 'Exception', 'metrics_stage_distinct_from_capture')
        for code in ('SECRET_must_not_escape', '', ['bad'], None, 'a' * 10000):
            exc = cashflow.CashflowError('unknown', '/private/SECRET_payload')
            exc.code = code
            observation = worker._native_export_error_observation(exc, 'capture_export')
            check(observation['code'] == 'unrecognized_cashflow_error' and 'SECRET' not in json.dumps(observation),
                  'unknown_cashflow_code_and_field_redacted_' + repr(type(code)))
        for stage in ('private/path', ['capture_export'], None):
            check(worker._native_export_error_observation(ValueError('SECRET'), stage)['stage'] == 'unknown',
                  'stage_allowlist_' + repr(type(stage)))
        for exc in (RuntimeError('SECRET'), ValueError('SECRET'), KeyError('SECRET'),
                    cashflow.CashflowError('duplicate_json_key', 'SECRET')):
            observation = worker._native_export_error_observation(exc, 'hash_export')
            check('SECRET' not in json.dumps(observation) and observation['evidence_validated'] is False,
                  'exception_payload_not_emitted_' + type(exc).__name__)
    check(all(sha(Path(p).read_bytes()) == h for p, h in pins.items()), 'all_read_inputs_unchanged')
    value = {'classification': 'LOCAL_DIAGNOSTIC_CANDIDATE_NOT_PARSER_REPAIR_OR_ACCEPTANCE',
        'passed': True, 'test_count': len(results), 'testresults': results,
        'candidate_sha256': pins[str(candidate)], 'baseline_sha256': pins[str(BASELINE)],
        'input_pins': [{'path': p, 'sha256': h} for p, h in sorted(pins.items())],
        'actual_archive_replayed': False,
        'scope': ['Synthetic malformed native archives exercise real capture_export and strict load_export_bytes.',
                  'Actual Worker parse/catch/fallback AST segment used; metric producer isolated to a marker or failure.',
                  'No strict reader, cashflow formula, source authentication or success predicate changed.',
                  'No Worker startup, engine/model call, publication, allocation, protected data or acceptance.'],
        'candidate_release_status': 'UNVERSIONED_LOCAL_SOURCE_CANDIDATE_DO_NOT_PUBLISH_AS_V130',
        'blocked_on': 'Main formal recovery of the original native ZIP and companion metadata for exact failing-value reproduction.'}
    output = HERE / 'results.json'
    if output.is_symlink():
        raise ValueError('output_symlink')
    output.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'passed': True, 'test_count': len(results), 'candidate_sha256': value['candidate_sha256'],
                      'results_sha256': sha(output.read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
