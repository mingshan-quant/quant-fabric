"""Run only against a small synthetic Hermes state database under this directory."""
import json
import os
from pathlib import Path
import sqlite3
import sys

BASE = Path(__file__).resolve().parent
home = Path(os.environ['HERMES_HOME']).resolve()
assert home.is_relative_to(BASE) and home != BASE
def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        p = Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to('/opt/quant-fabric/09_configs') or p.is_relative_to('/root/.ssh'):
            raise PermissionError('Fixture attempted to read protected contents')
sys.addaudithook(guard)
home.mkdir(parents=True, exist_ok=True)
from hermes_state import SessionDB
from hermes_state_common import SCHEMA_VERSION
db = SessionDB(db_path=home / 'state.db')
if sys.argv[1] == 'create':
    db.create_session(session_id='upgrade-fixture', source='cli')
assert db.get_session('upgrade-fixture')['id'] == 'upgrade-fixture'
db.close()
with sqlite3.connect((home / 'state.db').as_uri() + '?mode=ro', uri=True) as sql:
    version = sql.execute('SELECT version FROM schema_version').fetchone()[0]
    assert sql.execute('PRAGMA quick_check').fetchone() == ('ok',)
assert version == SCHEMA_VERSION
print(json.dumps({'mode': sys.argv[1], 'schema_version': version,
                  'interpreter': sys.executable, 'fixture_session_preserved': True}))
