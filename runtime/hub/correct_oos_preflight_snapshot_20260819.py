#!/usr/bin/env python3
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
LEDGER = ROOT / '14_ledgers'
INBOX = ROOT / '03_evidence/inbox'
RESULTS = LEDGER / 'results.jsonl'
INDEX = LEDGER / 'evidence_index.jsonl'
STRUCTURED = LEDGER / 'structured_backtest_results.jsonl'
OLD_EVIDENCE = INBOX / '2026-08-19T05-23-00_cloud-hub-01_bnb_semivariance_oos_evidence_001.json'
PREFLIGHT = ROOT / '04_reports/binance_signed_readonly_preflight_20260819.json'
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


def rows(path):
    if not path.exists():
        return []
    result = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            value = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def main():
    old = json.loads(OLD_EVIDENCE.read_text(encoding='utf-8'))
    preflight = json.loads(PREFLIGHT.read_text(encoding='utf-8'))
    old_sha = sha256_file(OLD_EVIDENCE)
    preflight_sha = sha256_file(PREFLIGHT)
    timestamp = datetime.now(timezone.utc)
    new_name = timestamp.strftime('%Y-%m-%dT%H-%M-%S') + '_cloud-hub-01_bnb_semivariance_oos_evidence_002.json'
    new_path = INBOX / new_name
    if new_path.exists():
        print(json.dumps({'status': 'already_present', 'evidence_path': str(new_path)}, sort_keys=True))
        return
    evidence = dict(old)
    evidence['timestamp'] = timestamp.isoformat()
    evidence['supersedes_evidence_path'] = str(OLD_EVIDENCE)
    evidence['supersedes_evidence_sha256'] = old_sha
    evidence['correction_reason'] = 'refresh_readonly_preflight_snapshot_v1'
    evidence['account_preflight'] = dict(evidence.get('account_preflight') or {})
    evidence['account_preflight']['report_sha256'] = preflight_sha
    evidence['account_preflight']['report_path'] = str(PREFLIGHT)
    tmp = new_path.with_suffix('.tmp')
    tmp.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(new_path)
    new_sha = sha256_file(new_path)
    details = {
        'task_family': 'hub_frozen_oos_data_continuity_v1',
        'continuity_proof': evidence['continuity_proof'],
        'evidence_path': str(new_path),
        'evidence_sha256': new_sha,
        'failure_reason': '',
        'economic_verdict': evidence['economic_verdict'],
        'metrics': evidence['metrics'],
        'correction_reason': 'refresh_readonly_preflight_snapshot_v1',
        'supersedes_evidence_path': str(OLD_EVIDENCE),
        'supersedes_evidence_sha256': old_sha,
    }
    append_jsonl(RESULTS, {
        'event': 'result',
        'task_id': TASK_ID,
        'task_type': 'hub_frozen_oos_data_continuity',
        'status': 'completed',
        'result_status': 'success',
        'node_id': 'cloud-hub-01',
        'executor': 'cloud-hub-01',
        'claim_id': TASK_ID + ':claim',
        'timestamp': timestamp.isoformat(),
        'correction_reason': 'refresh_readonly_preflight_snapshot_v1',
        'supersedes_evidence_sha256': old_sha,
        'details': details,
    })
    for evidence_type in ('freqtrade_futures_data_continuity', 'strategy_family_validation'):
        append_jsonl(INDEX, {
            'event': 'evidence_upload',
            'task_id': TASK_ID,
            'node_id': 'cloud-hub-01',
            'evidence_type': evidence_type,
            'filename': new_path.name,
            'stored_as': str(new_path),
            'content_sha256': new_sha,
            'supersedes_content_sha256': old_sha,
            'correction_reason': 'refresh_readonly_preflight_snapshot_v1',
            'size_bytes': new_path.stat().st_size,
            'timestamp': timestamp.isoformat(),
        })
    proof = evidence['continuity_proof']
    identity = proof['identity']
    metrics = evidence['metrics']
    append_jsonl(STRUCTURED, {
        'event': 'structured_backtest_result',
        'task_id': TASK_ID,
        'source_task_id': TASK_ID,
        'candidate_id': evidence['candidate_id'],
        'candidate_stage': 'oos_validation',
        'strategy': 'BNBSemivarianceShockReversalV1',
        'strategy_artifact_sha256': evidence['strategy_artifact_sha256'],
        'strategy_contract_sha256': evidence['strategy_contract_sha256'],
        'baseline_lineage_sha256': evidence['baseline_lineage_sha256'],
        'mechanism_experiment_sha256': evidence['mechanism_experiment_sha256'],
        'pair': identity['pair'],
        'hot_asset': identity['pair'],
        'timeframe': identity['timeframe'],
        'timerange': identity['timerange'],
        'startup_candle_count': identity['startup_candle_count'],
        'data_fingerprint': proof['continuity_fingerprint'],
        'data_continuity_gate': {
            'passed': True,
            'continuity_fingerprint': proof['continuity_fingerprint'],
            'components': proof['components'],
            'evidence_ref': str(new_path),
            'evidence_sha256': new_sha,
        },
        'metrics': metrics,
        'total_trades': metrics['trade_count'],
        'net_pnl': metrics['net_after_fee_and_funding_usdt'],
        'profit_total_abs': metrics['net_after_fee_and_funding_usdt'],
        'profit_factor': metrics['profit_factor'],
        'exit_reason_unknown_ratio': metrics['unknown_exit_ratio'],
        'max_drawdown': metrics['max_drawdown_usdt_from_trade_equity'],
        'verdict': evidence['economic_verdict'],
        'failure_classification': 'ECONOMIC_REJECT',
        'economic_execution_eligible': True,
        'evidence_ref': str(new_path),
        'evidence_sha256': new_sha,
        'canonical_source': 'hub_frozen_oos_evidence_v1',
        'correction_reason': 'refresh_readonly_preflight_snapshot_v1',
        'supersedes_evidence_sha256': old_sha,
        'timestamp': timestamp.isoformat(),
        'result_timestamp': timestamp.isoformat(),
    })
    print(json.dumps({
        'status': 'preflight_snapshot_corrected',
        'evidence_path': str(new_path),
        'evidence_sha256': new_sha,
        'preflight_sha256': preflight_sha,
        'supersedes_evidence_sha256': old_sha,
        'task_id': TASK_ID,
    }, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
