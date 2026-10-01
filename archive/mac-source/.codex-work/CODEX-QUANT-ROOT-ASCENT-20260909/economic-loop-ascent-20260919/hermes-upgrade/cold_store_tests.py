"""Exercise cold WAL recovery and bounded streaming on generated fixtures only."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import retained_cutover_store as store

B = Path(__file__).resolve().parent
out = B/sys.argv[1]
assert out.is_relative_to(B) and not out.exists()
out.mkdir(mode=0o700)
home = out/'home'
home.mkdir()
checks = []


def passed(name, **values):
    checks.append(dict(name=name, passed=True, **values))
    (out/'results.json').write_text(json.dumps(checks, indent=2)+'\n')
    print('PASS '+name, flush=True)


# A terminated writer leaves committed WAL bytes which must not be discarded.
script = """import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1]);c.execute('PRAGMA journal_mode=WAL');c.execute('PRAGMA wal_autocheckpoint=0')
c.execute('CREATE TABLE sample(id INTEGER PRIMARY KEY, value TEXT)');c.commit()
c.execute('INSERT INTO sample(value) VALUES (?)',('committed-only-in-wal',));c.commit()
os._exit(0)
"""
db = home/'fixture.db'
subprocess.run([sys.executable, '-I', '-c', script, str(db)], check=True, timeout=20)
assert Path(str(db)+'-wal').stat().st_size > 0
before = store.inventory(home)
manifest = store.snapshot(home, out/'wal-snapshot', quiesced=True)
assert store.inventory(home) == before
assert any(row['path']=='fixture.db-wal' for row in manifest['rows'])
passed('committed_wal_included_without_source_mutation')
with sqlite3.connect(db) as c:
    c.execute('INSERT INTO sample(value) VALUES (?)', ('later-fixture-only',))
    c.commit()
c.close()
store.restore(home, out/'wal-snapshot', out/'wal-quarantine')
with sqlite3.connect(db) as c:
    assert c.execute('SELECT value FROM sample').fetchall()==[('committed-only-in-wal',)]
c.close()
passed('cold_db_and_wal_restore_committed_data')

big = out/'stream-home';big.mkdir()
db = big/'large.db'
with sqlite3.connect(db) as c:
    c.execute('CREATE TABLE payload(value BLOB)')
    c.execute('INSERT INTO payload VALUES (zeroblob(?))', (96*1024*1024,))
c.close()
size = db.stat().st_size
start = time.monotonic()
manifest = store.snapshot(big, out/'stream-snapshot', quiesced=True)
archives = list((out/'stream-snapshot').rglob('*'))
assert not any(p.suffix in ('.db', '.sqlite', '.sqlite3') for p in archives if p.is_file())
bytes_stored = sum(p.stat().st_size for p in archives if p.is_file())
assert bytes_stored < size//10
passed('no_full_size_working_database', raw_bytes=size, stored_bytes=bytes_stored, seconds=round(time.monotonic()-start,3))

try:
    store.snapshot(big, out/'not-quiesced')
except AssertionError:
    assert not (out/'not-quiesced').exists()
else:
    raise AssertionError('Unquiesced snapshot accepted')
passed('unquiesced_snapshot_rejected')

print(json.dumps(dict(status='COLD_STREAMING_FIXTURE_PASS', checks=len(checks), production_reads=0)))

