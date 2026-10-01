#!/usr/bin/env python3
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
LEDGER = ROOT / '14_ledgers'
STRUCTURED = LEDGER / 'structured_backtest_results.jsonl'
EVIDENCE = ROOT / '03_evidence/inbox/2026-08-19T05-23-00_cloud-hub-01_bnb_semivariance_oos_evidence_001.json'
TASK_ID = 'hub-oos-bnb-semivariance-continuity-20260819-001'


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+', encoding='utf-8') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_rows(path):
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            value = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def main():
    evidence = json.loads(EVIDENCE.read_text(encoding='utf-8'))
    existing = read_rows(STRUCTURED)
    required = {
        'candidate_id': evidence['candidate_id'],
        'candidate_stage': 'oos_validation',
        'strategy_artifact_sha256': evidence['strategy_artifact_sha256'],
        'strategy_contract_sha256': evidence['strategy_contract_sha256'],
        'timerange': evidence['timerange'],
    }
    already = any(
        row.get('task_id') == TASK_ID
        and all(row.get(key) == value for key, value in required.items())
        and isinstance(row.get('data_continuity_gate'), dict)
        and row.get('net_pnl') is not None
        and row.get('exit_reason_unknown_ratio') is not None
        for row in existing
    )
    if already:
        print(json.dumps({'status': 'already_present', 'task_id': TASK_ID}, sort_keys=True))
        return
    continuity = evidence['continuity_proof']
    identity = continuity['identity']
    row = {
        'event': 'structured_backtest_result',
        'task_id': TASK_ID,
        'source_task_id': TASK_ID,
        'candidate_id': evidence['candidate_id'],
        'candidate_stage': 'oos_validation',
        'strategy': 'BNBSemivarianceShockReversalV1',
        'strategy_class': 'BNBSemivarianceShockReversalV1',
        'strategy_artifact_sha256': evidence['strategy_artifact_sha256'],
        'strategy_contract_sha256': evidence['strategy_contract_sha256'],
        'baseline_lineage_sha256': evidence['baseline_lineage_sha256'],
        'mechanism_experiment_sha256': evidence['mechanism_experiment_sha256'],
        'pair': identity['pair'],
        'hot_asset': identity['pair'],
        'timeframe': identity['timeframe'],
        'timerange': identity['timerange'],
        'startup_candle_count': identity['startup_candle_count'],
        'data_fingerprint': continuity['continuity_fingerprint'],
        'data_continuity_gate': {
            'passed': True,
            'continuity_fingerprint': continuity['continuity_fingerprint'],
            'components': continuity['components'],
            'evidence_ref': str(EVIDENCE),
            'evidence_sha256': sha256_file(EVIDENCE),
        },
        'metrics': evidence['metrics'],
        'total_trades': evidence['metrics']['trade_count'],
        'trade_count': evidence['metrics']['trade_count'],
        'net_pnl': evidence['metrics']['net_after_fee_and_funding_usdt'],
        'profit_total_abs': evidence['metrics']['net_after_fee_and_funding_usdt'],
        'net_after_fee': evidence['metrics']['net_after_fee_and_funding_usdt'],
        'profit_factor': evidence['metrics']['profit_factor'],
        'slippage_stress_net': evidence['metrics']['slippage_stress_net_usdt'],
        'max_drawdown': evidence['metrics']['max_drawdown_usdt_from_trade_equity'],
        'exit_reason_unknown_ratio': evidence['metrics']['unknown_exit_ratio'],
        'unknown_exit_ratio': evidence['metrics']['unknown_exit_ratio'],
        'verdict': evidence['economic_verdict'],
        'failure_classification': 'ECONOMIC_REJECT',
        'economic_execution_eligible': True,
        'evidence_ref': str(EVIDENCE),
        'evidence_sha256': sha256_file(EVIDENCE),
        'canonical_source': 'hub_frozen_oos_evidence_v1',
        'correction_reason': 'complete_oos_identity_and_continuity_projection_v1',
        'supersedes_task_id': TASK_ID,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'result_timestamp': evidence['timestamp'],
    }
    append_jsonl(STRUCTURED, row)
    print(json.dumps({
        'status': 'corrected_projection_appended',
        'task_id': TASK_ID,
        'structured_sha256': sha256_file(STRUCTURED),
        'evidence_sha256': row['evidence_sha256'],
    }, sort_keys=True))


if __name__ == '__main__':
    main()
