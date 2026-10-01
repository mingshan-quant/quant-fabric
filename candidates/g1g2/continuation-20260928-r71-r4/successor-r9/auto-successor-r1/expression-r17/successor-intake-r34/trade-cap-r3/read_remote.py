"""Fixed-input read-only sidecar; emits bounded raw-file observations only."""
import datetime
import ast
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import resource
import signal
import sys
import zipfile

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02'
EVIDENCE = ROOT / '03_evidence/inbox/2026-09-30T20-07-00_local-01_67eafc266bce_freqtrade_min_backtest_local-01_20260930T200658Z.json'
resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
signal.alarm(25)

def read(path, limit=2097152):
    assert path.resolve() == path and path.is_relative_to(ROOT)
    assert path.is_file() and path.stat().st_size <= limit
    with path.open('rb') as stream:
        data = stream.read(min(limit + 1, path.stat().st_size + 1))
    assert len(data) <= limit
    return data, {'path': str(path), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

def main(mode):
    out = {'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'mode': mode}
    if mode == 'original':
        data, ref = read(BASE / 'active-program.json')
        program = json.loads(data)
        out['program'] = {'reference': ref, 'value': {k: program[k] for k in ('program_id', 'budget', 'cost_model', 'package_manifest_sha256', 'sample_class', 'materialization')}}
        out['trial_references'] = [{k: v for k, v in t.items() if k.endswith('_path') or k.endswith('_sha256') or k == 'trial_id'} for t in program['trials']]
        out['falsifiers'] = program['trials'][0]['research_identity']['intervention']['falsifiers']
        out['original_files'] = []
        for name in ('trial.task.json', 'economic-loop-c01-finite-governed-successor-10-run-02-trial.contract.json', 'materialization-policy.json'):
            data, ref = read(BASE / name)
            value = json.loads(data)
            if name == 'trial.task.json':
                out['task_keys'] = sorted(value)
                params = value.get('params', value)
                value = {k: v for k, v in params.items() if k in ('cashflow_evidence_contract', 'max_open_trades', 'fee', 'stake_amount', 'timerange', 'timeframe', 'native_execution_contract')}
            out['original_files'].append({'reference': ref, 'value': value})
        data, ref = read(EVIDENCE)
        worker = json.loads(data)
        wanted = ('task_id', 'claim_id', 'worker_generation', 'worker_version', 'backtest_command', 'result_status', 'status_ok', 'reason', 'error', 'research_error', 'blocker', 'validation', 'runtime_validation')
        out['worker'] = {'reference': ref, 'keys': sorted(worker), 'value': {k: worker[k] for k in wanted if k in worker}}
        if 'backtest_command' in out['worker']['value']:
            out['worker']['value']['backtest_command'] = {k: v for k, v in worker['backtest_command'].items() if k in ('command', 'returncode', 'started_at', 'ended_at', 'duration_seconds')}
        structured = worker['structured_backtest_result']
        out['structured_keys'] = sorted(structured)
        out['structured'] = {k: structured[k] for k in ('trade_cashflow_evidence', 'native_execution_conformance', 'profit_total_abs', 'total_trades', 'trades', 'trade_count') if k in structured}
        out['program_directory_names'] = sorted(x.name for x in BASE.iterdir())[:80]
        out['package_directory_names'] = sorted(x.name for x in (ROOT / '11_packages').iterdir())[:80]
    elif mode == 'source':
        out['sources'] = []
        for name in ('qf_research_cashflow.py', 'research_program_controller.py', 'research_development_materializer.py', 'research_program_review.py'):
            data, ref = read(ROOT / '10_scripts' / name)
            lines = data.decode().splitlines()
            needles = ('max_trades', 'MAX_TRADES', 'cashflow_evidence_contract', 'trade_limit_exceeded', 'trade_cashflow_evidence', 'cashflow_valid', 'execution_failure', 'INVALID', 'witness')
            keep = set()
            for i, line in enumerate(lines):
                if any(n in line for n in needles):
                    keep.update(range(max(0, i-10), min(len(lines), i+16)))
            out['sources'].append({'reference': ref, 'line_count': len(lines), 'excerpts': [{'line': i+1, 'text': lines[i]} for i in sorted(keep)]})
    elif mode == 'package':
        package = ROOT / '11_packages/local-worker-client_windows_v1'
        data, ref = read(ROOT / '11_packages/local-worker-client_windows_v1_manifest.json')
        manifest = json.loads(data)
        out['manifest'] = {'reference': ref, 'keys': sorted(manifest), 'identity_fields': {k: v for k, v in manifest.items() if 'version' in k or 'hash' in k or 'sha256' in k or 'package' in k or 'file' in k}}
        out['package_files'] = sorted(x.name for x in package.iterdir())
        data, ref = read(EVIDENCE)
        worker = json.loads(data)
        wanted = ('failure_reason', 'parse_error', 'parser_stage', 'promotion_decision', 'lesson_learned', 'next_action', 'native_export_parse_diagnostic', 'deterministic_validator_metadata', 'five_dimension_score')
        out['original_worker_terminal'] = {k: worker[k] for k in wanted if k in worker}
    elif mode == 'cashflow-source':
        data, ref = read(ROOT / '11_packages/local-worker-client_windows_v1/qf_research_cashflow.py')
        out['reference'] = ref
        out['raw_text'] = data.decode()
    elif mode == 'worker-source':
        package = ROOT / '11_packages/local-worker-client_windows_v1'
        data, mref = read(ROOT / '11_packages/local-worker-client_windows_v1_manifest.json')
        manifest = json.loads(data)
        canonical = json.dumps(manifest, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
        out['manifest_canonical_sha256'] = hashlib.sha256(canonical).hexdigest()
        out['manifest_reference'] = mref
        out['protection_notes'] = {k: manifest[k] for k in ('cashflow_evidence_patch', 'cashflow_serialization_patch', 'export_statistic_numeric_bound_patch_v102', 'immutable_release_manifest')}
        data, zref = read(ROOT / '11_packages/local-worker-client_windows_v1.zip', 16 * 1024**2)
        out['zip_reference'] = zref
        assert zref['sha256'] == manifest['package_hash'] == manifest['zip_sha256']
        out['sources'] = []
        with zipfile.ZipFile(ROOT / '11_packages/local-worker-client_windows_v1.zip') as archive:
            assert len(archive.infolist()) < 100
            out['zip_member_names'] = archive.namelist()
            for name in ('local_worker_client.py', 'qf_research_cashflow.py', 'qf_freqtrade_offline_launcher.py'):
                data, ref = read(package / name)
                expected = next(x['sha256'] for x in manifest['files'] if x['path'] == name)
                assert ref['sha256'] == expected
                matches = [n for n in archive.namelist() if n == name or n.endswith('/' + name)]
                assert len(matches) == 1 and archive.getinfo(matches[0]).file_size <= 2097152
                assert archive.read(matches[0]) == data
                lines = data.decode().splitlines()
                needles = ('validate_request(', 'cashflow_evidence_contract', 'require_trade_cashflows', 'trade_cashflow_evidence', 'required_trade_cashflow_evidence_invalid', 'cashflow_contract_invalid', 'trade_limit_exceeded', 'max_trades', 'max-open-trades', 'cashflow_', 'MAX_TRADES')
                keep = set()
                for i, line in enumerate(lines):
                    if any(n in line for n in needles):
                        keep.update(range(max(0, i-8), min(len(lines), i+13)))
                out['sources'].append({'reference': ref, 'line_count': len(lines), 'zip_member': matches[0], 'excerpts': [{'line': i+1, 'text': lines[i]} for i in sorted(keep)]})
    elif mode == 'details':
        out['sources'] = []
        names = ('11_packages/local-worker-client_windows_v1/local_worker_client.py', '11_packages/local-worker-client_windows_v1/qf_native_execution_contract.py', '10_scripts/research_program_controller.py', '10_scripts/research_development_materializer.py')
        for name in names:
            data, ref = read(ROOT / name)
            lines = data.decode().splitlines()
            keep = set()
            if name.endswith('local_worker_client.py'):
                for node in ast.walk(ast.parse(data)):
                    if isinstance(node, ast.FunctionDef) and node.name in ('_classify_backtest_failure', '_classify_process_failure_text'):
                        keep.update(range(node.lineno-1, node.end_lineno))
                for low, high in ((9160, 9195), (9250, 9305), (9450, 9495)):
                    keep.update(range(low-1, min(high, len(lines))))
            elif name.endswith('qf_native_execution_contract.py'):
                for i, line in enumerate(lines):
                    if any(s in line for s in ('require_trade_cashflows', 'max_trades', 'cashflow_evidence_contract', 'def validate_request', 'cashflow_status')):
                        keep.update(range(max(0, i-6), min(len(lines), i+20)))
            elif name.endswith('research_program_controller.py'):
                keep.update(range(267, 360))
            else:
                keep.update(range(397, 420))
            out['sources'].append({'reference': ref, 'excerpts': [{'line': i+1, 'text': lines[i]} for i in sorted(keep)]})
    elif mode == 'result':
        receipt_path = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/existing-execution-cashflow-recovery/receipt.json'
        data, ref = read(receipt_path)
        assert ref['sha256'] == '686d2d196676e0a8f7a46e9798ac6f4c21a0d1ee31d7d685b84416c2d0a29ad7'
        rc = json.loads(data)
        out['posthoc_receipt'] = {'reference': ref, 'value': rc}
        capsule_path = ROOT / rc['original_source_capsule']['path']
        data, cref = read(capsule_path, 8 * 1024**2)
        assert cref['sha256'] == rc['original_source_capsule']['sha256']
        with zipfile.ZipFile(capsule_path) as archive:
            assert len(archive.infolist()) == 5 and sum(i.file_size for i in archive.infolist()) <= 8 * 1024**2
            info = archive.getinfo('stats.json')
            stats_data = archive.read(info)
        assert hashlib.sha256(stats_data).hexdigest() == rc['native_stats_sha256']
        stats = json.loads(stats_data, parse_float=Decimal)['strategy'][rc['native_strategy']]
        trades = stats['trades']
        with localcontext() as context:
            context.prec = 256
            price = fees = funding = native = Decimal(0)
            for t in trades:
                a, o, c = (Decimal(str(t[k])) for k in ('amount', 'open_rate', 'close_rate'))
                price += a * (o-c if t['is_short'] else c-o)
                fees += a * o * Decimal(str(t['fee_open'])) + a * c * Decimal(str(t['fee_close']))
                funding += Decimal(str(t['funding_fees']))
                native += Decimal(str(t['profit_abs']))
            out['native_aggregate_readback'] = {'capsule': cref, 'stats_member_bytes': len(stats_data), 'stats_member_sha256': hashlib.sha256(stats_data).hexdigest(), 'count': len(trades), 'declared': stats['total_trades'], 'price_pnl': str(price), 'funding': str(funding), 'fees': str(fees), 'native_profit_sum': str(native), 'price_plus_funding_before_fees': str(price+funding), 'reconstruction_delta': str(price+funding-fees-native), 'classification': 'development_aggregate_diagnostic_only_not_acceptance'}
        data, ref = read(EVIDENCE)
        worker = json.loads(data)
        cash = worker['structured_backtest_result']['trade_cashflow_evidence']
        canonical = json.dumps({k: v for k, v in cash.items() if k != 'canonical_sha256'}, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()
        assert hashlib.sha256(canonical).hexdigest() == cash['canonical_sha256'] == rc['original_invalid_witness_sha256']
        out['original_invalid_canonical_recomputed'] = cash['canonical_sha256']
        command = worker['backtest_command']
        out['process_text_classifier_trigger_lines'] = {k: [s for s in command.get(k, '').splitlines() if 'config' in s.lower()][-15:] for k in ('stdout', 'stderr')}
    else:
        raise ValueError('fixed_mode_required')
    print(json.dumps(out, indent=2, sort_keys=True))

if __name__ == '__main__':
    main(sys.argv[1])
