"""Bounded branch test/readback; never a production apply or service restart."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess

B=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913/capacity')
test=subprocess.run(['/usr/bin/python3','-B','-m','unittest','-q','test_dnf_cleanup'],cwd=str(B),text=True,capture_output=True,timeout=15)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'tests':{'command':'/usr/bin/python3 -B -m unittest -q test_dnf_cleanup','returncode':test.returncode,'stdout':test.stdout,'stderr':test.stderr},
     'files':[],'services':subprocess.run(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','crond.service','-p','Id','-p','ActiveState','-p','MainPID'],capture_output=True,text=True,timeout=5).stdout}
for p in sorted(B.rglob('*')):
    if p.is_file() and not p.is_symlink():
        s=p.stat()
        row={'path':str(p),'bytes':s.st_size,'allocated':s.st_blocks*512,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
        if p.name=='purge-plan.json' or p.name.startswith('failed-scratch-'):
            row['content']=json.loads(p.read_bytes())
        out['files'].append(row)
out['remaining_trial_dirs']=[str(p) for p in B.glob('isolated-recovery-*')]
s=os.statvfs(B)
out['capacity']={'total':s.f_blocks*s.f_frsize,'free':s.f_bfree*s.f_frsize,'available':s.f_bavail*s.f_frsize,'free_inodes':s.f_favail,'inodes':s.f_files}
out['production_apply_receipt_exists']=(B/'apply-receipt.json').exists()
out['production_delete_intent_exists']=(B/'delete-intent.json').exists()
out['logrotate_segments']=[]
for name in ('canonical_delivery_registry','research_observer','fast_fail_precheck'):
    for p in Path('/opt/quant-fabric/05_logs/cron').glob(name+'.log*'):
        s=p.lstat()
        out['logrotate_segments'].append({'path':str(p),'bytes':s.st_size,'allocated':s.st_blocks*512,'mtime_ns':s.st_mtime_ns})
print(json.dumps(out))
