"""Fixed current-LIVE account GET; only aggregate counts leave this process."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path('/opt/quant-fabric')
FIELDS = ('positions_count', 'open_orders_count', 'modes_ok')


def _binding(root):
    # These are the existing Root-controlled runtime and consumer, never CLI inputs.
    cfg = json.loads((root/'09_configs/research_executor_v1/native_live_runtime.json').read_bytes())
    selected = cfg['selected_package_sha256']
    db = root/'14_ledgers/research_live_consumer_v1/consumer.sqlite3'
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=3)) as c:
        c.execute('PRAGMA query_only=ON')
        rows = c.execute('SELECT record FROM runs WHERE digest=?', (selected,)).fetchall()
    if len(rows) != 1:
        raise ValueError('selected_live_record')
    record = json.loads(rows[0][0])
    scope = record['account_gate_scope']
    if (record['mode'] != 'LIVE' or record['package_sha256'] != selected
            or scope['environment'] != 'LIVE' or scope['exchange'] != 'binance'
            or scope['package_sha256'] != selected or scope['run_id'] != record['run_id']
            or type(scope['credentials_identity']) is not dict):
        raise ValueError('selected_live_binding')
    release = Path(cfg['limits']['release_root'])
    if (release.parent != root/'06_services/research-executor-v1/releases'
            or release.resolve() != release or not release.is_dir()):
        raise ValueError('selected_live_release')
    binding = json.dumps([selected, str(release), *[record[k] for k in
        ('mode', 'run_id', 'package_sha256', 'account_gate_scope')]], sort_keys=True)
    return release, scope, binding


def read_counts(root=ROOT, *, reader_factory=None):
    release, scope, binding = _binding(root)
    if reader_factory is None:
        sys.path.insert(0, str(release))
        from executor.live_venue_v1 import BinanceReads
        reader_factory = BinanceReads
    reader = reader_factory(scope['credentials_file'], credential_identity=scope['credentials_identity'])
    snapshot = reader.snapshot()
    if _binding(root)[2] != binding:
        raise ValueError('selected_live_changed_during_get')
    if (type(snapshot['positions']) is not list or type(snapshot['open_orders']) is not list
            or type(snapshot['modes_ok']) is not bool):
        raise ValueError('account_counts_schema')
    return dict(positions_count=len(snapshot['positions']),
                open_orders_count=len(snapshot['open_orders']), modes_ok=snapshot['modes_ok'])


def main(argv=None, *, get_counts=read_counts, stdout=None, stderr=None):
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    try:
        if (sys.argv[1:] if argv is None else argv):
            raise ValueError('no_arguments')
        result = get_counts()
        status = 0
    except (Exception, KeyboardInterrupt):
        result = dict.fromkeys(FIELDS, 'UNKNOWN')
        print('CURRENT_EXCHANGE_READ_UNKNOWN', file=stderr)
        status = 2
    print(json.dumps(result, sort_keys=True), file=stdout)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
