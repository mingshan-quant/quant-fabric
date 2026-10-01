"""Isolated local regression of the independently reproduced audit gaps."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import nullcontext

HERE = Path(__file__).resolve().parent


def child():
    with nullcontext(sys.argv[2]) as directory:
        root = Path(directory).resolve()
        path = root / 'fixture.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE proof (n INTEGER)')
            db.execute('INSERT INTO proof VALUES (7)')
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        spec = importlib.util.spec_from_file_location('replay_r2', HERE / 'replay_frozen07.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.READONLY_URI = path.as_uri() + '?mode=ro'
        blocked = []
        for event in ('os.posix_spawn', 'os.forkpty', 'os.chown', 'os.utime', 'os.setxattr', 'os.removexattr'):
            try:
                module.readonly_audit(event, ())
            except RuntimeError:
                blocked.append(event)
            else:
                raise AssertionError(event)
        # Limit the permanent hook to the child; no cleanup writes after installing it.
        sqlite3.connect = module.readonly_connect
        sys.addaudithook(module.readonly_audit)
        for database, options in ((str(root / 'bad.sqlite?mode=ro'), {'uri': False}),
                                  (module.READONLY_URI, {'uri': False}),
                                  (module.READONLY_URI, {}),
                                  (module.READONLY_URI + '&mode=rw', {'uri': True})):
            try:
                sqlite3.connect(database, **options)
            except RuntimeError:
                blocked.append('connection:' + repr(options))
            else:
                raise AssertionError('unsafe connection accepted')
        with sqlite3.connect(module.READONLY_URI, uri=True, timeout=2) as db:
            assert db.execute('SELECT n FROM proof').fetchone() == (7,)
            for sql in ('INSERT INTO proof VALUES (8)', 'PRAGMA query_only=OFF',
                        "ATTACH DATABASE ':memory:' AS other", 'DROP TABLE proof'):
                try:
                    db.execute(sql)
                except sqlite3.DatabaseError:
                    blocked.append(sql)
                else:
                    raise AssertionError('write accepted')
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before
        assert not (root / 'bad.sqlite?mode=ro').exists()
        print(json.dumps({'status': 'PASS', 'blocked': blocked, 'checks': len(blocked) + 3,
                          'unchanged': before, 'linux_namespace': 'NOT_TESTED'}), flush=True)


if __name__ == '__main__':
    if '--child' in sys.argv:
        child()
    else:
        with tempfile.TemporaryDirectory(prefix='qf-audit-r2-') as directory:
            result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--child', directory],
                                    capture_output=True, text=True, timeout=20)
        print(result.stdout, end='')
        print(result.stderr, end='', file=sys.stderr)
        raise SystemExit(result.returncode)
