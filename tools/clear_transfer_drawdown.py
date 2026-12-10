#!/usr/bin/env python3
"""One-off: clear a drawdown latch that transfers alone set, before flows were netted.

Run on the Hub by the executor owner after the netting change is deployed and
has run one cycle (which starts the transfer cursor). Dry run by default.

  python3 tools/clear_transfer_drawdown.py --db CONSUMER.sqlite3 --run-id RUN \
      --since-source live_sources/<sha256>.json [--since-peak USDT] [--apply --receipt PATH]

--since-source is a retained live source from before the latch, with no open
position, while new entries were still allowed. The reviewer checks that
evidence; this tool proves the rest from the exchange's income history: no
trading or funding income since then, still flat, and equity now equals equity
then plus net transfers; the source was not already 20% below its peak, and
replaying those transfers under the old un-netted rule sets the latch (so a
latch from an earlier real loss stays); the gate's last observation has not
moved since the income read. Otherwise the latch stays. --since-peak is the gate's
peak at that source (defaults to its equity, right for a source at a new peak);
the cleared peak is since-peak x equity now / equity then.
"""
import argparse
import json
from pathlib import Path
import sys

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


def main(argv=None, reader_factory=BinanceReads):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', required=True)
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--since-source', required=True)
    ap.add_argument('--since-peak')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--receipt')
    a = ap.parse_args(argv)
    if a.apply and not a.receipt:
        ap.error('--apply needs --receipt')
    import sqlite3
    with sqlite3.connect(Path(a.db).absolute().as_uri() + '?mode=ro', uri=True) as c:
        row = c.execute('SELECT record FROM runs WHERE run_id=?', (a.run_id,)).fetchone()
    if row is None:
        raise SystemExit('run_not_found')
    cfg = json.loads(row[0])['account_gate_scope']
    gate = AccountGate(a.db, environment='LIVE', exchange=cfg['exchange'], account_id=cfg['account_id'],
                       policy=policy_for(cfg))
    path = Path(a.since_source)
    source = json.loads(path.read_text())
    venue = source['venue']
    if path.stem != digest(source):
        raise SystemExit('since_source_digest')
    if venue['pair_notionals'] or venue['position_margin'] not in ('0', '0.0', '0.00000000'):
        raise SystemExit('since_source_not_flat')
    since = ms(venue['observed_at'])
    observed = gate.snapshot()['account']['observation']
    if observed is None:
        raise SystemExit('no_observation')
    reader = reader_factory(cfg['credentials_file'], credential_identity=cfg['credentials_identity'])
    records = income(reader, since, ms(observed['observed_at']))
    result = gate.clear_transfer_drawdown(since_ms=since, since_equity=venue['equity'], records=records,
                                          since_peak=a.since_peak,
                                          end_source_sha256=observed['source_sha256'], apply=a.apply)
    result.update(since_source_sha256=path.stem, income_records=len(records), applied=a.apply and result['cleared'],
                  income_sha256=digest(records))
    out = encoded(result)
    if a.receipt and result['applied']:
        Path(a.receipt).write_text(out + '\n')
    print(out)
    return 0 if result['cleared'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
