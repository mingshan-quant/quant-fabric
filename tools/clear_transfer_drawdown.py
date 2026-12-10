#!/usr/bin/env python3
"""One-off: clear a drawdown latch that transfers alone set, before flows were netted.

Run on the Hub by the executor owner after the netting change is deployed and
has run one cycle (which starts the transfer cursor). Dry run by default, on a
read-only snapshot of the ledger; the ledger itself is not opened for writing.

  python3 tools/clear_transfer_drawdown.py --db CONSUMER.sqlite3 --run-id RUN \
      --since-source live_sources/<sha256>.json [--apply --receipt PATH]
  python3 tools/clear_transfer_drawdown.py --db CONSUMER.sqlite3 --run-id RUN --export-receipt PATH

--since-source is a retained live source from before the latch, with no open
position. The ledger must hold a PASS of the same run and account after it and
before the last observation (the gate was open in the window); a read above the
line is not that proof. This tool proves the rest from the exchange's income history: no
trading or funding income since then, still flat, and equity now equals equity
then plus net transfers; replaying those transfers (netted per millisecond) under the old un-netted rule
from the ledger's own peak sets the latch, and the source was not already 20%
below that peak (so a latch from an earlier real loss stays); the gate's last
observation has not moved since the income read. Otherwise the latch stays.
There is no peak argument: the peak is the ledger's. If a deposit inside the
window raised that peak, the tool refuses; run it before transferring back.

On apply the receipt (run, scope, both sources, income hash, operator) is
committed with the unlock. If writing the file fails, --export-receipt reads it
back from the ledger without changing anything.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from executor.account_gate_v1 import AccountGate, digest, encoded, utc  # noqa: E402
from executor.live_account_v1 import FLOW_MAX_PAGES, FLOW_WINDOW_MS  # noqa: E402
from executor.live_venue_v1 import BinanceReads, ReadError  # noqa: E402
from executor.position_policy import policy_for  # noqa: E402


def ms(stamp):
    return int(utc(stamp).timestamp() * 1000)


def income(reader, start_ms, end_ms):
    records, low = [], start_ms
    while low < end_ms:
        high = min(low + FLOW_WINDOW_MS, end_ms)
        for page in range(1, FLOW_MAX_PAGES + 1):
            data = reader.read('/fapi/v1/income', {'startTime': low + 1, 'endTime': high, 'limit': 1000, 'page': page})
            if type(data) is not list:
                raise ReadError('live_flow_binding')
            records += data
            if len(data) < 1000:
                break
        else:
            raise ReadError('live_flow_binding')
        low = high
    return records


def ledger_ready(db, run_id):
    """Read-only checks; never creates a table. Returns the run's gate scope config."""
    with sqlite3.connect(Path(db).absolute().as_uri() + '?mode=ro', uri=True) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'runs' not in tables:
            raise SystemExit('run_not_found')
        row = c.execute('SELECT record FROM runs WHERE run_id=?', (run_id,)).fetchone()
        if row is None:
            raise SystemExit('run_not_found')
        cfg = json.loads(row[0])['account_gate_scope']
        scope = encoded(['LIVE', cfg['exchange'], cfg['account_id']])
        if not {'account_gate_scope', 'account_gate_flows', 'account_gate_flow_cursor'} <= tables or c.execute(
                'SELECT 1 FROM account_gate_flow_cursor WHERE scope=?', (scope,)).fetchone() is None:
            raise SystemExit('ledger_unmigrated')
    return cfg, scope


def export_receipt(db, scope, run_id, path, receipt_sha256=None, echo=True):
    """Write this run's stored receipt (the newest, or the named one) to path; read-only on the ledger."""
    with sqlite3.connect(Path(db).absolute().as_uri() + '?mode=ro', uri=True) as c:
        try:
            rows = c.execute('SELECT receipt_sha256,body FROM account_gate_repairs WHERE scope=? ORDER BY at_ms DESC',
                             (scope,)).fetchall()
        except sqlite3.OperationalError:
            rows = []
    rows = [b for h, b in rows if json.loads(b).get('run_id') == run_id and receipt_sha256 in (None, h)]
    if not rows:
        raise SystemExit('receipt_not_found')
    row = rows[:1]
    Path(path).write_text(row[0] + '\n')
    if echo:
        print(row[0])
    return 0


def main(argv=None, reader_factory=BinanceReads):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', required=True)
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--since-source')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--receipt')
    ap.add_argument('--export-receipt')
    a = ap.parse_args(argv)
    cfg, scope = ledger_ready(a.db, a.run_id)
    if a.export_receipt:
        return export_receipt(a.db, scope, a.run_id, a.export_receipt)
    if not a.since_source:
        ap.error('--since-source is required')
    if a.apply and not (a.receipt and Path(a.receipt).absolute().parent.is_dir()):
        ap.error('--apply needs --receipt in an existing directory')
    path = Path(a.since_source)
    source = json.loads(path.read_text())
    venue = source['venue']
    if path.stem != digest(source):
        raise SystemExit('since_source_digest')
    if venue['pair_notionals'] or venue['position_margin'] not in ('0', '0.0', '0.00000000'):
        raise SystemExit('since_source_not_flat')
    since = ms(venue['observed_at'])
    with tempfile.TemporaryDirectory() as tmp:
        db = a.db
        if not a.apply:
            # The gate's constructor migrates its tables; a dry run works on a copy.
            db = str(Path(tmp) / 'ledger.sqlite3')
            with sqlite3.connect(Path(a.db).absolute().as_uri() + '?mode=ro', uri=True) as src, \
                    sqlite3.connect(db) as dst:
                src.backup(dst)
        gate = AccountGate(db, environment='LIVE', exchange=cfg['exchange'], account_id=cfg['account_id'],
                           policy=policy_for(cfg))
        observed = gate.snapshot()['account']['observation']
        if observed is None:
            raise SystemExit('no_observation')
        reader = reader_factory(cfg['credentials_file'], credential_identity=cfg['credentials_identity'])
        records = income(reader, since, ms(observed['observed_at']))
        receipt = dict(since_source_sha256=path.stem, income_records=len(records),
                       income_sha256=digest(records), operator=dict(user=getpass.getuser(), uid=os.geteuid()))
        result = gate.clear_transfer_drawdown(since_ms=since, since_equity=venue['equity'], records=records, run_id=a.run_id,
                                              end_source_sha256=observed['source_sha256'], apply=a.apply,
                                              receipt=receipt)
    result = {**receipt, **result, 'applied': a.apply and result['cleared']}
    out = encoded(result)
    print(out)
    if result['applied']:
        try:
            export_receipt(a.db, scope, a.run_id, a.receipt, result['receipt_sha256'], echo=False)
        except OSError as error:
            print(f'receipt_file_failed: {type(error).__name__}; the receipt is in the ledger, '
                  f'rerun with --export-receipt', file=sys.stderr)
            return 3
    return 0 if result['cleared'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
