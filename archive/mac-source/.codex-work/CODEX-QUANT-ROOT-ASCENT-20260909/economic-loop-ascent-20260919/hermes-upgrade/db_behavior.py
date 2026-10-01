"""Actual native state-store behavior on synthetic fixture inputs only."""
import json
import os
from pathlib import Path
import sqlite3
import sys

B=Path(__file__).resolve().parent
home=Path(os.environ['HERMES_HOME']).resolve()
assert home.is_relative_to(B) and home!=B
sys.path.insert(0,sys.argv[2])
def audit(event,args):
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        p=Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to('/opt/quant-fabric/09_configs') or p.is_relative_to('/root'):
            raise PermissionError('No production/config/credential reads in fixture')
sys.addaudithook(audit)
home.mkdir(parents=True,exist_ok=True)
from hermes_state import SessionDB
from hermes_state_common import SCHEMA_VERSION
db=SessionDB(db_path=home/'state.db')
if sys.argv[1]=='create':
    db.create_session(session_id='upgrade-fixture',source='cli')
    db.append_message('upgrade-fixture',role='user',content='Synthetic test input, not economic evidence')
assert db.get_session('upgrade-fixture')['id']=='upgrade-fixture'
assert db.get_messages('upgrade-fixture')[0]['content']=='Synthetic test input, not economic evidence'
if sys.argv[1]=='append':
    db.append_message('upgrade-fixture',role='assistant',content='Candidate fixture append')
count=len(db.get_messages('upgrade-fixture'))
db.close()
with sqlite3.connect((home/'state.db').as_uri()+'?mode=ro',uri=True) as c:
    assert c.execute('PRAGMA quick_check').fetchone()==('ok',)
    version=c.execute('SELECT version FROM schema_version').fetchone()[0]
assert version==SCHEMA_VERSION
print(json.dumps(dict(mode=sys.argv[1],schema_version=version,messages=count,source=sys.argv[2],native_store_read_write=True)))

