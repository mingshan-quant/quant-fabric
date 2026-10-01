"""Native state initialization only; no gateway, transcript query, or network."""
import contextlib
import json
import logging
import os
from pathlib import Path
import socket
import sqlite3
import sys
import time

CODE=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909')
DB=Path('/opt/quant-fabric/09_configs/hermes/state.db')
assert Path(sys.prefix).resolve()==CODE/'venv'
assert os.environ['HERMES_HOME']==str(DB.parent)
assert [n for _,n in socket.if_nameindex()]==['lo']
assert DB.exists()
sys.path.insert(0,str(CODE));logging.disable(logging.CRITICAL)
start=time.monotonic()
try:
    with open(os.devnull,'w') as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
        from hermes_state import SessionDB
        db=SessionDB(db_path=DB);db.close()
        with sqlite3.connect(DB) as c:
            assert c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]==0
            version=c.execute('SELECT version FROM schema_version').fetchone()[0]
            assert version==30
            assert c.execute('PRAGMA quick_check').fetchone()==('ok',)
    print(json.dumps(dict(result='NATIVE_LIVE_STATE_INIT_PASS',schema_version=version,
                         elapsed_seconds=round(time.monotonic()-start,3))))
except Exception as e:
    print(json.dumps(dict(result='STOPPED',error_type=type(e).__name__)))
    raise SystemExit(1)
