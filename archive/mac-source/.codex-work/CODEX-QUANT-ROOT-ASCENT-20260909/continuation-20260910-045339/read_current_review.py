"""Read the exact independent CLI receipt and bounded diagnostics, never UI or secrets."""
import hashlib
import argparse
import json
import re
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

H = Path('/opt/quant-fabric/09_configs/hermes')
parser=argparse.ArgumentParser()
parser.add_argument('--session',required=True)
sid=parser.parse_args().session
assert re.fullmatch(r'[0-9]{8}_[0-9]{6}_[a-z0-9]+',sid)
c = sqlite3.connect((H/'state.db').as_uri()+'?mode=ro', uri=True)
c.row_factory = sqlite3.Row
c.execute('PRAGMA query_only=ON')
out = {'observed_at':datetime.now(timezone.utc).isoformat(),'session_id':sid,'messages':[]}
for row in c.execute('SELECT id,role,tool_name,content,tool_calls FROM messages WHERE session_id=? ORDER BY id LIMIT 150',(sid,)):
    d = dict(row)
    for key in ('content','tool_calls'):
        raw = d.pop(key) or ''
        d[key+'_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
        if len(raw)<50000 and not any(s in raw.lower() for s in ('bearer ','access_token','refresh_token','api_key','client_secret','password=')):
            d[key] = raw
        else: d[key] = 'WITHHELD'
    out['messages'].append(d)
out['logs'] = {}
for name in ('agent.log','errors.log'):
    p = H/'logs'/name
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-40000))
        lines=f.read().decode(errors='replace').splitlines()[-55:]
    out['logs'][name] = [re.sub(r'https?://\S+','[URL]',line[:600]) for line in lines
        if not any(s in line.lower() for s in ('bearer ','api_key','access_token','refresh_token','client_secret','password='))]
print(json.dumps(out,ensure_ascii=False,indent=2))
