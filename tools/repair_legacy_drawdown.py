"""One-time correction of a proved legacy transfer latch; no order operations."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import sys
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from executor.account_gate_v1 import (
    AccountGate, EXTERNAL_FLOW_TYPES, FLOW_LATE_MS, FLOW_SETTLE_MS, HELD, digest, encoded, need, number, sha, stamp, utc,
)
from executor.account_native_client import _protected_document, read_fixed_bytes
from executor.position_policy import policy_for
from tools import account_report_source as account
from tools import rebuild_drawdown_peak as replay

MANIFEST_FIELDS = {
    'schema_version', 'run_id', 'package_sha256', 'policy_sha256', 'scope_sha256',
    'replay_sha256', 'opening_evidence_sha256', 'opening_drawdown_upper',
}
RECEIPT_TABLE = 'account_gate_legacy_transfer_repair'


class Preview(Exception):
    def __init__(self, result):
        self.result = result


def milliseconds(at):
    return int(at.timestamp() * 1000)


def at_milliseconds(ms):
    return stamp(datetime.fromtimestamp(ms / 1000, timezone.utc))


def fixed_json(path, pin=None):
    raw = read_fixed_bytes(Path(path), 0, 4_000_000)
    if pin is not None:
        need(sha(pin) and sha256(raw).hexdigest() == pin, 'legacy_repair_proof_digest')
    return _protected_document(raw)


def writer(connection, manifest):
    rows = connection.execute("""SELECT digest, run_id, record FROM runs
        WHERE status='RUNNING' AND json_extract(record,'$.mode')='LIVE'""").fetchall()
    need(len(rows) == 1, 'legacy_repair_single_writer')
    package, run, raw = rows[0]
    need(package == manifest['package_sha256'] and run == manifest['run_id'], 'legacy_repair_writer_changed')
    record = json.loads(raw)
    config = record['account_gate_scope']
    scope = encoded([config[name] for name in ('environment', 'exchange', 'account_id')])
    need(config['environment'] == 'LIVE' and config['exchange'] == 'binance'
         and config['run_id'] == record['run_id'] == run and config['package_sha256'] == package
         and sha256(scope.encode()).hexdigest() == manifest['scope_sha256']
         and digest(policy_for(config)) == manifest['policy_sha256'], 'legacy_repair_account_or_policy')
    return config, scope


def reviewed_history(config, manifest, opening, document):
    policy = policy_for(config)
    fraction = number(policy['drawdown_fraction'])
    opening_drawdown = number(opening['early_max_drawdown_upper'])
    need(0 <= opening_drawdown < fraction and opening_drawdown == number(manifest['opening_drawdown_upper'])
         and opening['flat_ms'] == document['start_ms']
         and number(opening['early_equity_upper']) == number(document['start_peak']), 'legacy_repair_opening_drawdown')
    result = replay.rebuild(document, fraction)
    need(result['verdict'] == 'transfers' and number(result['max_drawdown']) < fraction,
         'legacy_repair_historical_loss')
    expected = opening['unchanged_tool_suffix']
    need(number(expected['line']) == fraction and {**expected, 'line': result['line']} == result,
         'legacy_repair_replay_mismatch')
    rows = replay.covered(document['income_pages'], result['start_ms'], result['end_ms'],
                          lambda row: (str(row['tranId']), row['incomeType'], row.get('symbol', '')), 'income')
    transfers = [r for r in rows if r['incomeType'] in EXTERNAL_FLOW_TYPES]
    need(len(transfers) == result['transfers'] > 0, 'legacy_repair_missing_transfers')
    return result, rows, transfers


def fresh_account(config, source, result, rows):
    venue, checked = source['venue'], source['reconciliation']
    need(checked['reconciled'] is True and checked['unknown_orders'] == 0
         and venue['modes_ok'] is True and not venue['positions'] and not venue['open_orders']
         and not venue['quantities'] and not venue['pair_notionals']
         and number(venue['position_margin']) == 0, 'legacy_repair_account_not_flat')
    asset, = [asset for asset in venue['account']['assets'] if asset['asset'] == 'USDT']
    need(all(asset['asset'] == 'USDT' or number(asset['walletBalance']) == 0
             for asset in venue['account']['assets']), 'legacy_repair_account_assets')
    equity = number(venue['equity'])
    need(equity == number(asset['walletBalance']) == number(result['wallet_now']), 'legacy_repair_balance_changed')
    observed = milliseconds(utc(venue['observed_at']))
    wallet_clock = asset['updateTime']
    now = milliseconds(datetime.now(timezone.utc))
    need(type(wallet_clock) is int and 0 < wallet_clock <= observed <= now <= observed + 20_000
         and result['end_ms'] < observed, 'legacy_repair_wallet_clock')
    reader, captured, binding, original = account._reader_for(config['package_sha256'])
    identity = ('environment', 'exchange', 'account_id', 'credentials_file', 'credentials_identity', 'run_id')
    need(all(captured[key] == config[key] for key in identity), 'legacy_repair_live_reader_changed')
    need(reader.read('/fapi/v1/openOrders') == [], 'legacy_repair_live_orders_present')
    reader.require_no_conditional_orders()
    end = milliseconds(datetime.now(timezone.utc)) + 1
    start = max(result['start_ms'] + 1, result['end_ms'] - FLOW_LATE_MS)
    tail = account.read_window(reader, at_milliseconds(start), at_milliseconds(end))
    expected = {(row['incomeType'], row['asset'], row['time'], str(int(row['tranId'])), number(row['income']))
                for row in rows if row['time'] >= start}
    actual = {(row['type'], row['asset'], row['time_ms'], row['transaction'], number(row['amount']))
              for row in tail['rows']}
    need(actual == expected and binding(account.ROOT)[2] == original, 'legacy_repair_income_tail_changed')
    return {'source_sha256': digest(source), 'observed_at_ms': observed, 'wallet_clock_ms': wallet_clock,
            'equity': str(equity), 'tail_end_ms': end,
            'tail_sha256': digest([pin['sha256'] for pin in reader.sources]),
            'protected_sources': {'wallet': source, 'tail': reader.sources}}


def transfer_key(row):
    return (str(row['tranId']), row['incomeType'], row['time'], number(row['income']))


def correct(gate, manifest, manifest_sha, result, transfers, current, *, apply=False):
    """Commit the old and new risk bases together, or return an identical rollback preview."""
    need(gate.mode == 'LIVE' and sha(manifest_sha), 'legacy_repair_live_scope_required')
    need(result['verdict'] == 'transfers' and number(result['line']) == gate.caps['drawdown_fraction']
         and 0 <= number(result['max_drawdown']) < gate.caps['drawdown_fraction'], 'legacy_repair_historical_loss')
    try:
        with gate.tx() as connection:
            _, scope = writer(connection, manifest)
            need(scope == gate.scope and manifest['policy_sha256'] == gate.policy_hash, 'legacy_repair_gate_changed')
            connection.execute(f'CREATE TABLE IF NOT EXISTS {RECEIPT_TABLE}(scope TEXT PRIMARY KEY, body TEXT NOT NULL)')
            previous = connection.execute(f'SELECT body FROM {RECEIPT_TABLE} WHERE scope=?', (scope,)).fetchone()
            if previous:
                receipt = json.loads(previous[0])
                need(receipt['manifest_sha256'] == manifest_sha, 'legacy_repair_other_receipt_exists')
                return {'state': 'ALREADY_RECORDED', 'receipt_sha256': digest(receipt)}
            state = gate._state(connection)
            observed = state['observation']
            now = milliseconds(gate.clock())
            need(state['drawdown_halt'] is True and observed and observed['reconciled'] is True
                 and observed['unknown_orders'] == 0 and not observed['pair_notionals']
                 and number(observed['position_margin']) == 0, 'legacy_repair_risk_state_changed')
            observed_ms = milliseconds(utc(observed['observed_at']))
            need(observed['source_sha256'] == current['source_sha256']
                 and number(observed['equity']) == number(current['equity']) == number(result['wallet_now'])
                 and observed_ms == current['observed_at_ms'] <= now <= observed_ms + 20_000
                 and observed_ms < current['tail_end_ms'] <= now + 1, 'legacy_repair_observation_changed')
            held = connection.execute('SELECT state FROM account_gate_intents WHERE scope=? AND state IN (?,?,?,?) LIMIT 1',
                                      (scope, *HELD)).fetchone()
            need(held is None and not gate._blocked(connection), 'legacy_repair_unresolved_account')
            cursor = connection.execute('SELECT through_ms FROM account_gate_flow_cursor WHERE scope=?', (scope,)).fetchone()
            need(cursor is not None and cursor[0] == observed_ms - FLOW_SETTLE_MS
                 and result['end_ms'] <= cursor[0], 'legacy_repair_cursor_not_current')
            clock_ms = current['wallet_clock_ms']
            expected = {transfer_key(row) for row in transfers}
            need(len(expected) == len(transfers) == result['transfers'] > 0 and all(row['asset'] == 'USDT' for row in transfers)
                 and max(row[2] for row in expected) <= clock_ms <= observed_ms, 'legacy_repair_wallet_clock')
            position = connection.execute('SELECT equity,pos_ms FROM account_gate_equity WHERE scope=? AND at_ms=?',
                                          (scope, observed_ms)).fetchone()
            need(position is not None and position[1] == clock_ms and number(position[0]) == number(observed['equity']),
                 'legacy_repair_wallet_clock_unbound')
            # Historical evidence was independently reviewed; seed those exact ids without
            # applying their amounts again to a peak already expressed in current units.
            gate._flows(connection, transfers, result['start_ms'], result['end_ms'])
            recorded = connection.execute('''SELECT tran_id,income_type,time_ms,amount FROM account_gate_flows
                   WHERE scope=? AND time_ms>?''', (scope, result['start_ms'])).fetchall()
            need({(key, kind, at, number(amount)) for key, kind, at, amount in recorded} == expected,
                 'legacy_repair_flow_rows_changed')
            peak = number(result['rebuilt_peak_equity'])
            peaks = connection.execute('SELECT value FROM account_gate_peaks WHERE scope=?', (scope,)).fetchall()
            need(peak >= number(state['peak_equity']) and all(peak >= number(row[0]) for row in peaks)
                 and not gate._drawdown_hit(number(observed['equity']), peak), 'legacy_repair_current_drawdown')
            before = digest(state)
            after = dict(state, peak_equity=str(peak), drawdown_halt=False)
            # at_ms records this correction. The position of the value in the cash-flow
            # series comes from the signed wallet clock, not the receipt time.
            connection.execute('INSERT INTO account_gate_peaks(scope,at_ms,value,pos_ms) VALUES(?,?,?,?)',
                               (scope, now, str(peak), clock_ms))
            gate._mark(connection, 'peak_ms', clock_ms)
            gate._save(connection, after)
            receipt = {'manifest_sha256': manifest_sha, 'run_id': manifest['run_id'], 'at_ms': now,
                       'before_sha256': before, 'after_sha256': digest(after),
                       'observation': {k: v for k, v in current.items() if k != 'protected_sources'},
                       'history_end_ms': result['end_ms'], 'peak_equity': str(peak), 'transfer_count': len(expected)}
            stored = dict(receipt, protected_sources=current.get('protected_sources'))
            connection.execute(f'INSERT INTO {RECEIPT_TABLE} VALUES(?,?)', (scope, encoded(stored)))
            if not apply:
                raise Preview({'state': 'PREVIEW_ROLLED_BACK', 'receipt': receipt})
            return {'state': 'APPLIED', 'receipt_sha256': digest(stored), 'receipt': receipt}
    except Preview as preview:
        return preview.result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('manifest', help='protected file fixed by independent review')
    ap.add_argument('reviewed_sha256', help='SHA256 of the reviewed manifest bytes')
    ap.add_argument('opening', help='protected opening-basis evidence pinned by the manifest')
    ap.add_argument('replay', help='protected replay input pinned by the manifest')
    ap.add_argument('--apply', action='store_true', help='commit the correction instead of rolling back the preview')
    args = ap.parse_args(argv)
    need(os.geteuid() == 0, 'legacy_repair_protected_root_required')
    manifest = fixed_json(args.manifest, args.reviewed_sha256)
    need(type(manifest) is dict and set(manifest) == MANIFEST_FIELDS and manifest['schema_version'] == 1
         and all(sha(manifest[field]) for field in ('package_sha256', 'policy_sha256', 'scope_sha256',
                                                    'replay_sha256', 'opening_evidence_sha256')), 'legacy_repair_manifest')
    directory = account.ROOT / '14_ledgers/research_live_consumer_v1'
    db = directory / 'consumer.sqlite3'
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as connection:
        connection.execute('PRAGMA query_only=ON')
        config, scope = writer(connection, manifest)
        table = connection.execute('SELECT 1 FROM sqlite_schema WHERE name=?', (RECEIPT_TABLE,)).fetchone()
        if table:
            old = connection.execute(f'SELECT body FROM {RECEIPT_TABLE} WHERE scope=?', (scope,)).fetchone()
            if old:
                receipt = json.loads(old[0])
                need(receipt['manifest_sha256'] == args.reviewed_sha256, 'legacy_repair_other_receipt_exists')
                print(encoded({'state': 'ALREADY_RECORDED', 'receipt_sha256': digest(receipt)}))
                return 0
        # Do not use the AccountGate constructor to add schema on a legacy live release.
        migrated = connection.execute("SELECT 1 FROM sqlite_schema WHERE name='account_gate_flow_cursor'").fetchone()
        need(migrated and connection.execute('SELECT 1 FROM account_gate_flow_cursor WHERE scope=?', (scope,)).fetchone(),
             'legacy_repair_migrate_first')
    opening = fixed_json(args.opening, manifest['opening_evidence_sha256'])
    document = fixed_json(args.replay, manifest['replay_sha256'])
    result, rows, transfers = reviewed_history(config, manifest, opening, document)
    current = fresh_account(config, fixed_json(directory / 'live_sources/LATEST.json'), result, rows)
    with TemporaryDirectory() as tmp:
        target = db if args.apply else Path(tmp).resolve() / 'consumer.sqlite3'
        if not args.apply:
            with (closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as original,
                  closing(sqlite3.connect(target)) as copy):
                original.execute('PRAGMA query_only=ON')
                original.backup(copy)
        gate = AccountGate(target, environment='LIVE', exchange=config['exchange'], account_id=config['account_id'],
                           policy=policy_for(config))
        print(encoded(correct(gate, manifest, args.reviewed_sha256, result, transfers, current, apply=args.apply)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
