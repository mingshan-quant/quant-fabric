"""Carver narrow read-only arithmetic review; no engine/import/experiment rerun.
Run on Hub with Python -I -B; prints JSON only. 512 MiB / 60 seconds.
PASS means exported cashflow arithmetic agrees, NOT frozen-trial conformance.
"""
import datetime
from decimal import Decimal as D, getcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import resource
import signal
import zipfile

ROOT = Path('/opt/quant-fabric')
HERE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/existing-execution-cashflow-recovery'
RECEIPT_SHA = '686d2d196676e0a8f7a46e9798ac6f4c21a0d1ee31d7d685b84416c2d0a29ad7'
resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
signal.alarm(60)
getcontext().prec = 256

def require(ok, message):
    if not ok:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read(path, limit=8 * 1024**2):
    require(path.resolve() == path and path.is_relative_to(ROOT), 'physical_ROOT_input_required')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'read_bound')
    return data

def pinned(ref):
    data = read(ROOT / ref['path'])
    require(len(data) == ref['bytes'] and digest(data) == ref['sha256'], 'input_pin:' + ref['path'])
    return data

def main():
    data = read(HERE / 'receipt.json')
    require(digest(data) == RECEIPT_SHA, 'fixed_receipt_pin')
    rc = json.loads(data)
    code = pinned(rc['arithmetic_engine'])
    capsule = pinned(rc['original_source_capsule'])
    worker = json.loads(pinned(rc['original_worker_evidence']))
    report = gzip.GzipFile(fileobj=io.BytesIO(pinned(rc['report']))).read(8 * 1024**2 + 1)
    require(len(report) == rc['report_uncompressed_bytes'] and digest(report) == rc['uncompressed_report_sha256'], 'witness_uncompressed_pin')
    w = json.loads(report)
    z = zipfile.ZipFile(io.BytesIO(capsule))
    require(len(z.infolist()) == 5 and sum(x.file_size for x in z.infolist()) <= 8 * 1024**2, 'capsule_member_bound')
    stats_bytes = z.read('stats.json')
    require(digest(stats_bytes) == rc['native_stats_sha256'], 'native_stats_pin')
    stats = json.loads(stats_bytes, parse_float=D)['strategy'][rc['native_strategy']]
    original = worker['structured_backtest_result']['trade_cashflow_evidence']
    body = {k:v for k,v in original.items() if k != 'canonical_sha256'}
    old_sha = digest(json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode())
    require(old_sha == original['canonical_sha256'] == rc['original_invalid_witness_sha256'], 'original_INVALID_hash')
    require(original['status'] == 'INVALID' and original['errors'] == [{'code':'trade_limit_exceeded', 'field':'trades'}], 'original_rejection_not_retained')
    contract = original['contract']
    require(contract == rc['original_processing_contract'] and contract['max_trades'] == 1000, 'original_contract')
    revised = dict(contract, max_trades=10000)
    require(w['contract'] == revised, 'more_than_capacity_changed')
    trades = stats['trades']
    require(len(trades) == stats['total_trades'] == len(w['trades']) == 4240, 'trade_count')
    require(worker['backtest_command']['returncode'] == rc['execution_returncode'] == 0, 'native_exit')
    require('--max-trades' not in worker['backtest_command']['command'], 'unexpected_execution_cap')
    totals = {}
    maximum_delta = D(0)
    for i, (t, witness) in enumerate(zip(trades, w['trades'])):
        amount, opening, closing = D(str(t['amount'])), D(str(t['open_rate'])), D(str(t['close_rate']))
        require(t['is_open'] is False and type(t['is_short']) is bool and D(str(t['leverage'])) == 1, 'trade_shape')
        require(D(str(t['fee_open'])) == D(str(t['fee_close'])) == D(contract['fee_rate_per_leg']), 'native_fee_rates')
        require(witness['trade_index'] == i and D(witness['amount_base']) == amount, 'trade_identity')
        on, cn = amount * opening, amount * closing
        gross = on - cn if t['is_short'] else cn - on
        fo, fc, funding, native = on * D(str(t['fee_open'])), cn * D(str(t['fee_close'])), D(str(t['funding_fees'])), D(str(t['profit_abs']))
        so, sc = on * D(contract['slippage']['open_rate']), cn * D(contract['slippage']['close_rate'])
        stress = contract['preregistered_stress']
        xo, xc = on * D(stress['open_slippage_rate']), cn * D(stress['close_slippage_rate'])
        xf, xfund = (on + cn) * D(stress['additional_fee_rate']), on * D(stress['adverse_funding_rate_once'])
        values = dict(open_notional=on, close_notional=cn, gross_price_pnl=gross, fee_open=fo, fee_close=fc, funding_cashflow=funding, reconstructed_net_profit=gross + funding - fo - fc, native_profit_abs=native, slippage_open=so, slippage_close=sc, net_after_slippage=native-so-sc, stress_slippage_open=xo, stress_slippage_close=xc, stress_additional_fee=xf, stress_adverse_funding=xfund, stress_net=native-xo-xc-xf-xfund)
        delta = values['reconstructed_net_profit'] - native
        maximum_delta = max(maximum_delta, abs(delta))
        require(abs(delta) <= D('0.0000001'), 'native_per_trade_reconciliation:' + str(i))
        for key, value in values.items():
            require(D(witness[key]) == value, 'witness_per_trade:' + str(i) + ':' + key)
            totals[key] = totals.get(key, D(0)) + value
    totals['price_pnl'] = totals.pop('gross_price_pnl')
    totals['funding_pnl'] = totals.pop('funding_cashflow')
    totals.update(fees=totals['fee_open'] + totals['fee_close'], slippage_cost=totals['slippage_open'] + totals['slippage_close'], native_reconciliation_delta=totals['reconstructed_net_profit'] - totals['native_profit_abs'])
    for key, value in totals.items():
        require(D(w['totals'][key]) == D(rc['processing_result']['totals'][key]) == value, 'independent_total:' + key)
    aggregate_delta = D(str(stats['profit_total_abs'])) - totals['native_profit_abs']
    require(abs(aggregate_delta) <= D('0.0000001'), 'native_aggregate_tolerance')
    return {'status':'PASS_EXPORTED_ARITHMETIC_ONLY', 'author':'Carver independent review context', 'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(), 'receipt_sha256':RECEIPT_SHA, 'capsule':rc['original_source_capsule'], 'witness':rc['report'], 'engine':rc['arithmetic_engine'], 'verified_trades':len(trades), 'totals':{k:str(v) for k,v in totals.items()}, 'max_per_trade_reconciliation_delta':str(maximum_delta), 'native_aggregate_delta':str(aggregate_delta), 'original_INVALID_sha256':old_sha, 'contract_only_delta':'max_trades 1000 -> 10000 POST_EXECUTION', 'original_frozen_conformance':False, 'economic_promotion':False, 'source_bound_classification':'qf_research_cashflow.py:468 post-export processing rejection; not proof of every upstream economic stop policy', 'limits':['No experiment/model/DB/OOS/credentials/Windows access or Runtime verification.', 'No native funding history completeness or actual slippage verification.', 'No settlement/refund authority; no new paid generation or retry authorization.', 'Receipt replay_same is builder evidence; this program independently recomputes once without running builder engine.']}

if __name__ == '__main__':
    try:
        print(json.dumps(main(), sort_keys=True, indent=2))
    except Exception as exc:
        print(json.dumps({'status':'FAIL', 'error':type(exc).__name__ + ':' + str(exc)}))
        raise SystemExit(1)
