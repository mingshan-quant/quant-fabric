"""Main only: stage/preview or append via guarded context. No delivery mode exists."""
import argparse,hashlib,importlib.util,json
from pathlib import Path

D=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['verify','preview','append'],default='verify')
    args=parser.parse_args()
    manifest=json.loads((D/'MANIFEST.json').read_bytes())
    for row in manifest['files']:
        assert hashlib.sha256((D/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
    if args.mode=='verify':
        print(json.dumps({'status':'LOCAL_VERIFIED_NO_REMOTE_ACTION','files':len(manifest['files'])}));return
    s=importlib.util.spec_from_file_location('_migration_context',D.parent.parent/'context.py')
    c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
    c.stage_files([D/'package'/name for name in ['plan.json','frozen-old-operating-report.py','migrate_report.py']])
    remote=c.REMOTE+'/terminal-release-integrity/report-migration/package'
    code='import runpy,sys\nsys.argv='+repr(['migrate_report.py','--package',remote,'--mode',args.mode])+'\n'
    code+='runpy.run_path('+repr(remote+'/migrate_report.py')+',run_name="__main__")\n'
    result=c.run(code,240)
    import datetime,uuid
    name='terminal-release-integrity/report-migration/main-receipts/'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json'
    p=c.save(name,result)
    print(json.dumps({'local_receipt':str(p),**result},indent=2))
    if result.get('status') == 'MIGRATION_FAILED_RECONCILE_BEFORE_RETRY':
        raise SystemExit(1)

if __name__=='__main__':main()
