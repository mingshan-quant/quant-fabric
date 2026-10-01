"""Only isolated prepare; no native DNF live locks, no production cleanup."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import time

B=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913/capacity')
code='''import json,resource,signal,sys,time
resource.setrlimit(resource.RLIMIT_CPU,(65,65))
resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
signal.alarm(85)
sys.path.insert(0,PATH)
import dnf_cleanup as c
started=time.time()
result=c.prepare(c.BASE)
result['elapsed_seconds']=time.time()-started
result['max_rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(result))
'''.replace('PATH',repr(str(B)))
# Outer context.run already checked the actual host. Disable ALL networking for
# the native package-set proof, including possible unexpected libdnf fallback.
p=subprocess.run(['unshare','--net','/usr/bin/python3','-B','-c',code],text=True,capture_output=True,timeout=95)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':p.returncode,
     'network_namespace':'unshare --net, no external interfaces','stdout':p.stdout,'stderr':p.stderr[-4000:],
     'files':[],'production_purge_invoked':False}
for name in ['purge-plan.json']:
    path=B/name
    if path.is_file():
        raw=path.read_bytes();out['files'].append({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'content':json.loads(raw)})
print(json.dumps(out))
