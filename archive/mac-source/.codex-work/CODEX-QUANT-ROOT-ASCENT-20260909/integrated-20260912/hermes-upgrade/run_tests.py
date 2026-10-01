"""Serial network-isolated native tests; preserve every attempt, no live provider."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from paths import FINAL

B=Path(__file__).resolve().parent
C=FINAL
TESTS=[
    'tests/gateway/test_qqbot.py',
    'tests/cron/test_cron_profile_isolation.py',
    'tests/cron/test_upgrade_module_skew.py',
    'tests/test_hermes_state_compression_locks.py',
    'tests/test_hermes_state_compression_busy_retry.py',
    'tests/test_hermes_state_readonly_preflight.py',
    'tests/test_hermes_state_wal_fallback.py',
    'tests/test_session_db_profile_stamp.py',
    'tests/tools/test_approval.py',
]
def main():
    name=sys.argv[1]
    assert name.replace('-','').isalnum()
    out=B/name
    out.mkdir(mode=0o700)
    env=dict(HOME=str(out/'home'),HERMES_HOME=str(out/'hermes'),PATH=str(C/'venv/bin')+':/usr/bin:/bin',
             TMPDIR=str(out/'tmp'),PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',
             HERMES_DISABLE_LAZY_INSTALLS='1',AWS_EC2_METADATA_DISABLED='true',TZ='UTC',LANG='C.UTF-8',PYTHONHASHSEED='0')
    for p in ['home','hermes','tmp']:(out/p).mkdir()
    results=[]
    for i,test in enumerate(TESTS):
        t=C/test; start=time.monotonic()
        if not t.is_file():
            results.append(dict(test=test,status='MISSING_UPSTREAM_TEST'));continue
        log=out/(str(i)+'.log');xml=out/(str(i)+'.xml')
        cmd=['unshare','--net','--fork',str(C/'venv/bin/python'),'-B',str(B/'guarded_pytest.py'),'-q','--disable-warnings','--tb=short','--basetemp',str(out/('tmp'+str(i))),
             '--junitxml',str(xml),test]
        with log.open('xb') as f:
            p=subprocess.run(cmd,cwd=C,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=100)
        counts={}
        if xml.exists():
            suites=ET.parse(xml).getroot().findall('testsuite')
            counts={k:sum(int(s.attrib.get(k,0)) for s in suites) for k in ['tests','failures','errors','skipped']}
        row=dict(test=test,rc=p.returncode,seconds=round(time.monotonic()-start,3),counts=counts,
                 source_sha256=hashlib.sha256(t.read_bytes()).hexdigest(),log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())
        results.append(row);print(json.dumps(row),flush=True)
        (out/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    assert all(x.get('rc')==0 for x in results), 'Read individual failure records; do not reinterpret as passes'
if __name__=='__main__':main()
