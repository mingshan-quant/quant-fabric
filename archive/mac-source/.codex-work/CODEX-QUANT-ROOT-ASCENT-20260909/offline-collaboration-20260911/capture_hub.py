"""Run read-only lifecycle probe and retain its full bounded result."""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
args=['ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
      '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
      '-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85','/usr/bin/python3','-']
p=subprocess.run(args,input=(HERE/'hub_verify.py').read_text(),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=35)
if p.returncode:raise SystemExit('READ_ONLY_PROBE_FAILED:'+p.stderr[:300])
data=json.loads(p.stdout)
name='hub-lifecycle-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
(HERE/'evidence'/name).write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps({'evidence':name,'facts':data}))
