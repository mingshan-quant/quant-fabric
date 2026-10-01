"""Bounded passive socket observations; no packets, credentials, or requests."""
from context import B, run, save, stage_files
import json

CODE = r'''
import datetime,json,subprocess,time
start=time.monotonic();rows=[]
while time.monotonic()-start<145:
 p=subprocess.run(['ss','-tinp','sport = :18080'],capture_output=True,text=True,timeout=5)
 lines=p.stdout.splitlines();kept=[]
 for i,line in enumerate(lines):
  if line.startswith(('ESTAB','CLOSE-WAIT','FIN-WAIT-1','LAST-ACK')):
   kept.extend(lines[i:i+2])
 rows.append({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sockets':kept,'rc':p.returncode})
 time.sleep(2)
print(json.dumps({'samples':rows,'duration_seconds':round(time.monotonic()-start,3),'probe_requests':0}))
'''
if __name__ == '__main__':
    result = run(CODE, 170)
    p = save('probe117/passive-sockets.json', result)
    stage_files([p, B / 'observe117.py'])
    print(json.dumps(result))
