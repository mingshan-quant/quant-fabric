"""Read existing natural-cycle output and delivery source, never invoke delivery."""
import hashlib
import json
from inspect_natural_delivery import B, c

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
paths=sorted((R/'09_configs/hermes/cron/output/fa3182fe5911').glob('*'))[-4:]
paths += [R/'09_configs/hermes/scripts/daily_report_deliver_existing.sh',R/'10_scripts/operating_report.py']
for p in paths:
 if p.is_file():
  raw=p.read_bytes();out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode(errors='replace')})
log=R/'09_configs/hermes/logs/gateway.log';lines=log.read_text(errors='replace').splitlines()
out['gateway_lines']=[line for line in lines if ('2026-09-20 06:0' in line or '2026-09-19 22:0' in line) and any(t in line.lower() for t in ('fa3182','daily-report','script','cron','delivery','error','qqbot'))][-80:]
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
    result=c.run(CODE,60)
    raw=(json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode()
    p=B/'natural-delivery-failure-source.json'
    with p.open('xb') as f:f.write(raw)
    print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),
                     'files':[{k:v for k,v in row.items() if k!='text'} for row in result['files']],
                     'gateway_lines':result['gateway_lines']},ensure_ascii=False))
