"""Select the qualified material edge, never directly enqueue a task."""
import argparse
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

parser=argparse.ArgumentParser()
parser.add_argument('--action',choices=('preview','apply','replay','rollback-preview','rollback'),required=True)
args=parser.parse_args()
scope=B/'material-reopen-r7'
delivery=json.loads((scope/'DELIVERY.json').read_bytes())
manifest=json.loads((scope/'MANIFEST.json').read_bytes())
paths=[scope/name for name in ('main_adapter.py','transaction.py','MANIFEST.json','DELIVERY.json')]
pins_path=B/'material-r7-main-pins.json'
pin_sha=hashlib.sha256(pins_path.read_bytes()).hexdigest()
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
save('material-r7-observations/stage-'+stamp+'.json',stage_files(paths+[B/'activate_material_r7.py']))
if args.action=='apply':
    previous=json.loads((B/'material-r7-preview.json').read_bytes())
    if previous['exit_code']!=0 or previous['runtime_pin_sha256']!=pin_sha:raise ValueError('qualified_preview_required')
    proof=previous['result']['proof']
    if (proof['proposals_remaining'],proof['economic_remaining'],proof['worker_reserved_seconds_remaining'])!=(1,4,7500):
        raise ValueError('allocation_changed')
result=run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nPIN_SHA='+repr(pin_sha)+'\n'+r'''
import datetime,json,subprocess,sys
from pathlib import Path
B=Path(BASE);S=B/'material-reopen-r7'
command=[sys.executable,'-B',str(S/'main_adapter.py'),'--action',ACTION,
 '--runtime-pins',str(B/'material-r7-main-pins.json'),'--expected-runtime-pins-sha256',PIN_SHA,
 '--transaction-dir',str(B/'material-r7-transaction')]
if ACTION in ('apply','replay','rollback'):command.append('--execute')
p=subprocess.run(command,cwd=S,capture_output=True,text=True,timeout=100)
value=json.loads(p.stdout) if p.returncode==0 else {'stderr':p.stderr[-6000:],'stdout':p.stdout[-1000:]}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'action':ACTION,
 'runtime_pin_sha256':PIN_SHA,'exit_code':p.returncode,'result':value,'model_calls':0,'direct_dispatch':False}))
''', 140)
save('material-r7-observations/'+args.action+'-'+stamp+'.json',result)
if result['exit_code']==0 and args.action in ('preview','apply'):
    save('material-r7-'+('preview' if args.action=='preview' else 'activation')+'.json',result)
print(json.dumps(result,indent=2))
if result['exit_code']:raise SystemExit(1)
