"""Main-owned stage/qualification/migration only. No renderer deploy or send mode."""
import argparse,datetime,hashlib,importlib.util,json,uuid
from pathlib import Path
D=Path(__file__).resolve().parent
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['verify','stage','qualify','preview','append'],default='verify')
    args=parser.parse_args();manifest=json.loads((D/'MANIFEST.json').read_bytes())
    for row in manifest['files']:
        assert hashlib.sha256((D/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
    if args.mode=='verify':
        print(json.dumps({'status':'LOCAL_VERIFIED_NO_REMOTE_ACTION','files':len(manifest['files'])}));return
    s=importlib.util.spec_from_file_location('_r2_context',D.parent/'context.py')
    c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
    stage=c.stage_files([D/row['path'] for row in manifest['files']]+[D/'MANIFEST.json'])
    remote=c.REMOTE+'/report-boundary-r2'
    label=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]
    if args.mode=='stage':result=stage
    elif args.mode=='qualify':
        code='BUNDLE='+repr(remote)+'\nLABEL='+repr(label)+'\n'+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(BUNDLE);out=B/'native-tests'/(LABEL+'.json')
p=subprocess.run([sys.executable,'-B',str(B/'test_r2.py'),'--output',str(out)],capture_output=True,text=True,timeout=120)
report=json.loads(out.read_bytes()) if out.is_file() else None
print(json.dumps({'status':'NATIVE_TEST_PASS' if p.returncode==0 else 'NATIVE_TEST_FAILURE',
 'returncode':p.returncode,'test_report':report,'test_report_path':str(out),
 'stdout':p.stdout[-12000:],'stderr':p.stderr[-4000:],'production_writes':False,'sends':0}))
'''
        result=c.run(code,150)
    else:
        code='import runpy,sys\nsys.argv='+repr(['migrate_0003.py','--bundle',remote,'--mode',args.mode])+'\n'
        code+='runpy.run_path('+repr(remote+'/migrate_0003.py')+',run_name="__main__")\n'
        result=c.run(code,240)
    path=c.save('report-boundary-r2/main-receipts/'+label+'.json',result)
    print(json.dumps({'local_receipt':str(path),**result},indent=2))
    if result.get('status') in {'FAILED_RECONCILE_NO_AUTOMATIC_RETRY','NATIVE_TEST_FAILURE'}:raise SystemExit(1)
if __name__=='__main__':main()
