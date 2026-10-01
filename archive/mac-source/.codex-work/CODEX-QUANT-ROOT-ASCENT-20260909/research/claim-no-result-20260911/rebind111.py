"""Preserve 110; rebind its tested release transaction to the formatter repair."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib
import json

H=Path(__file__).resolve().parent
t=H/'build111-time.json'
if not t.exists():t.write_text(json.dumps({'at':datetime.now(timezone.utc).isoformat()}))
at=json.loads(t.read_text())['at']
source=(H/'build_custody_release.py').read_text()
source=source.replace('110','111').replace('109','110')
source=source.replace("replace('108','110')", "replace('109','110')")
source=source.replace("(H/(NAME+'_manifest.json'))", "(H/'worker-v110'/(NAME+'_v110_manifest.json'))")
source=source.replace("(H/(NAME+'.zip'))", "(H/'worker-v110'/(NAME+'_v110.zip'))")
source=source.replace('21a86ce4800f5414a60d05ab41be0149ceceae909d29ed938af53f706a10368f',
                      '2825aa648677b59f0a57e35c55929f3f5be9ed5969d6b5def6f3e1c1261c52dc')
source=source.replace('2026-09-10T17:25:41Z',at)
source=source.replace("(D/'research/worker-v110-publication/test_publication.py')", "(H/'test_publication110.py')")
source=source.replace("freeze(H/'build-receipt.json'", "freeze(H/'build111-receipt.json'")
source=source.replace("    freeze(H/'test_publication111.py',tests.encode())", "    tests=tests.replace('BASE = D / \\\"worker-v110\\\"', 'BASE = HERE / \\\"worker-v110\\\"')\n    freeze(H/'test_publication111.py',tests.encode())")
p=H/'build_custody_release111.py'
if p.exists():assert p.read_text()==source
else:p.write_text(source)
exec(compile(source,str(p),'exec'),{'__file__':str(p),'__name__':'__main__'})
