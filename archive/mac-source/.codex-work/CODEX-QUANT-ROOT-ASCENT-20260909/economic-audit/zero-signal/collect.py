"""Read only the explicitly exposed development archive and frozen input bundle.

Run with Hub Python -B over stdin. No extraction, engine, network, or writes.
Output is a bounded local audit snapshot, not new economic evidence.
"""
import ast
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import zipfile

ROOT = Path('/opt/quant-fabric')
PROGRAM = '11_packages/research_programs/carry-cashflow-development-20260909-v6'
ARCHIVE = '03_evidence/inbox/2026-09-09T10-59-38_local-01_8142430759b1_original_export_26e29d2c6d8fb13defe018c6167b348904002df27aa3a5d5fc87d95365a411e4.zip'
RECOVERY = '03_evidence/inbox/2026-09-09T10-59-41_local-01_6d61d6535658_freqtrade_original_export_recovery_local-01_20260909T105940Z.json'
PINS = {
    ARCHIVE: '26e29d2c6d8fb13defe018c6167b348904002df27aa3a5d5fc87d95365a411e4',
    RECOVERY: '7f58fac8b2bd0954ea86e3bb0d4672db5ba1957ebaf191d2788ff65decca4e28',
    PROGRAM + '/program.json': '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    refs = {}

    def read(rel, pin=None):
        path = ROOT / rel
        assert path.is_file() and path.stat().st_size <= 2_000_000
        raw = path.read_bytes()
        expected = pin or PINS.get(rel)
        assert expected is None or sha(raw) == expected, ('hash_mismatch', rel)
        refs[rel] = {'sha256': sha(raw), 'bytes': len(raw)}
        return raw

    program = json.loads(read(PROGRAM + '/program.json'))
    trial = next(t for t in program['trials'] if t['trial_id'] == 'carry')
    task = json.loads(read(trial['task_payload_path'], trial['task_payload_sha256']))
    p = task['params']
    assert p['research_only'] is True and p['timerange'] == '20260401-20260701'
    assert p['pairs'] == ['BNB/USDT:USDT'] and p['timeframe'] == '1h'
    contract = json.loads(read(trial['strategy_contract_path'], p['strategy_contract_sha256']))
    recovery = json.loads(read(RECOVERY))
    audit = recovery['original_execution_audit']
    local_bodies = {}
    for key, b64 in audit['source_bodies_base64'].items():
        raw = base64.b64decode(b64, validate=True)
        assert len(raw) < 150_000 and sha(raw) == audit['source_sha256'][key]
        if key in ('input_manifest', 'input_materialization', 'metadata_runtime_audit'):
            local_bodies[key] = json.loads(raw)
    archive = read(ARCHIVE)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        members = z.infolist()
        assert len(members) == 5 and sum(i.file_size for i in members) < 150_000
        prefix = 'backtest-result-2026-09-09_08-15-34'
        source = z.read(prefix + '_QFCarryDevelopmentCarry.py')
        assert source == p['strategy_file_content'].encode()
        assert sha(source) == p['strategy_artifact_sha256']
        native = json.loads(z.read(prefix + '.json'))['strategy'][p['strategy']]
        config = json.loads(z.read(prefix + '_config.json'))
        refs['archive_members'] = {i.filename: {'sha256': sha(z.read(i)), 'bytes': i.file_size} for i in members}
    spec = p['research_input_artifact']
    manifest_raw = read('11_packages/research_artifacts/' + spec['manifest_filename'], spec['manifest_sha256'])
    manifest = json.loads(manifest_raw)
    assert manifest == local_bodies['input_manifest']
    bundle = read('11_packages/research_artifacts/' + spec['bundle_filename'], spec['bundle_sha256'])
    rows = {}
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        assert len(z.infolist()) == 4 and sum(i.file_size for i in z.infolist()) < 400_000
        assert z.read('manifest.json') == manifest_raw
        for component in manifest['components']:
            member = component['artifact_path']
            raw = z.read(member)
            assert sha(raw) == component['sha256'] == audit['input_component_sha256'][member]
            data = json.loads(raw)
            assert len(data) == component['row_count'] <= 2592
            rows[component['component']] = data

    ft = Path(importlib.util.find_spec('freqtrade').origin).parent
    source_selection = {
        'data/dataprovider.py': ['historic_ohlcv', 'get_pair_dataframe', 'get_required_startup', '__fix_funding_rate_timeframe', 'get_funding_rate_timeframe'],
        'data/history/history_utils.py': ['load_pair_history'],
        'data/history/datahandlers/idatahandler.py': ['ohlcv_load', '_pair_data_filename', '_normalize_columns_positional'],
        'data/history/datahandlers/jsondatahandler.py': ['_ohlcv_load', '_normalize_columns'],
        'data/converter/converter.py': ['clean_ohlcv_dataframe', 'ohlcv_fill_up_missing_data'],
    }
    loader_sources = {}
    for rel, names in source_selection.items():
        path = ft / rel
        raw = read(str(path.relative_to(ROOT)))
        lines = raw.decode().splitlines()
        loader_sources[rel] = [
            {'name': n.name, 'line': n.lineno, 'source': '\n'.join(lines[n.lineno-1:n.end_lineno])}
            for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.FunctionDef) and n.name in names
        ]
    result_keys = ('total_trades', 'trades', 'rejected_signals', 'timedout_entry_orders',
                   'canceled_trade_entries', 'starting_balance', 'dry_run_wallet', 'final_balance',
                   'stake_amount', 'max_open_trades', 'max_open_trades_setting', 'timeframe', 'timerange',
                   'backtest_start', 'backtest_end', 'backtest_start_ts', 'backtest_end_ts',
                   'trading_mode', 'margin_mode', 'strategy_name')
    report = {
        'schema': 'bounded_zero_signal_inputs_v1', 'hostname': socket.gethostname(),
        'scope': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'hub_writes': False,
        'engine_executed': False, 'references': refs, 'task': task, 'contract': contract,
        'executed_strategy_source': source.decode(), 'manifest': manifest, 'rows': rows,
        'recovery_custody': recovery['original_custody'], 'recovery_identity': recovery['original_identity'],
        'original_execution_audit': {k: v for k, v in audit.items() if k != 'source_bodies_base64'},
        'original_local_bodies': local_bodies,
        'native_summary': {k: native[k] for k in result_keys if k in native},
        'native_config_pre_cli': {k: config.get(k) for k in ('stake_amount', 'dry_run_wallet', 'max_open_trades', 'dataformat_ohlcv')},
        'cashflow_count': recovery['structured_backtest_result']['trade_cashflow_evidence']['count'],
        'hub_installed_loader_sources_not_worker_memory_proof': loader_sources,
    }
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
