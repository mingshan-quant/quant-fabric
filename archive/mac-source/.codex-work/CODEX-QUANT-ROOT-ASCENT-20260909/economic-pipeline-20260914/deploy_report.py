"""Guarded two-file report deployment; no service restart or report generation."""
import hashlib
import json
from context import B, REMOTE, run, save, stage_files


def main():
    components = [
        ('report-candidate/candidate/10_scripts/operating_report.py', 'operating_report.py',
         '54f2b7ff2c480dff45d7b4beef67d19d1b1eda03d428a31cbdd81a0d90efd303'),
        ('formatter-candidate/reporting_dimensions.py', 'reporting_dimensions.py',
         'c66b91050642e22bc98a7c15eba93c5efb0649f40a9814560aac1e82992d6a93')]
    payload = [{'relative': rel, 'name': name, 'before': old,
                'after': hashlib.sha256((B / rel).read_bytes()).hexdigest()}
               for rel, name, old in components]
    save('runtime/candidate-stage.json', stage_files([B / r['relative'] for r in payload]))
    result = run('BASE=' + repr(REMOTE) + '\nPARTS=' + repr(payload) + r'''
from pathlib import Path
import ast,contextlib,datetime,fcntl,hashlib,json,os,subprocess,sys
R=Path('/opt/quant-fabric'); B=Path(BASE); S=R/'10_scripts'; P=B/'runtime/preimage'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(R/'00_root_seed/current_root_package.json')=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
for proc in Path('/proc').glob('[0-9]*/cmdline'):
 try: args=proc.read_bytes().split(b'\0')
 except (FileNotFoundError,PermissionError):continue
 assert not any(a.rsplit(b'/',1)[-1] in (b'operating_report.py',b'daily_report.sh',b'daily_report_deliver_existing.sh')
                or b'_native_report_child' in a for a in args[1:4]),'ACTIVE_REPORT_PROCESS'
sys.path.insert(0,str(S))
import operating_report as current_report
end=current_report.stamp(current_report.window_for(datetime.datetime.now(datetime.timezone.utc))['end'])
locks=contextlib.ExitStack()
for window in (end,end-datetime.timedelta(days=1)):
 folder=current_report.directory(R,window)
 assert folder.is_dir()
 for name in ('generation.lock','delivery.lock'):locks.enter_context(current_report.locked(folder/name))
P.mkdir(parents=True,exist_ok=True)
def once(p,body):
 if p.exists(): assert p.read_bytes()==body
 else:
  with p.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
def replace(p,body,mode):
 tmp=p.with_name(p.name+'.economic-pipeline-'+str(os.getpid()))
 with tmp.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
 tmp.chmod(mode);os.replace(tmp,p)
 fd=os.open(str(p.parent),os.O_RDONLY);os.fsync(fd);os.close(fd)
before={}; modes={}; changed=[]
for item in PARTS:
 src=B/item['relative'];target=S/item['name']
 assert not src.is_symlink() and src.resolve()==src and target.resolve()==target
 assert sha(src)==item['after'] and sha(target)==item['before'],'PREIMAGE_OR_CANDIDATE_CHANGED'
 compile(src.read_bytes(),str(src),'exec')
 before[target]=target.read_bytes();modes[target]=target.stat().st_mode & 0o777
 once(P/target.name,before[target])
try:
 for item in PARTS:
  p=S/item['name'];replace(p,(B/item['relative']).read_bytes(),modes[p]);changed.append(p)
 for item in PARTS:assert sha(S/item['name'])==item['after']
 probe=subprocess.run([str(R/'06_services/hermes/hermes-agent/venv/bin/python'),'-B','-c',
  "import sys;sys.path.insert(0,'/opt/quant-fabric/10_scripts');import operating_report,reporting_dimensions;print('IMPORT_OK')"],capture_output=True,text=True,timeout=20)
 assert probe.returncode==0 and probe.stdout.strip()=='IMPORT_OK',probe.stderr[-1000:]
except BaseException:
 for p in reversed(changed):replace(p,before[p],modes[p])
 assert all(sha(p)==hashlib.sha256(raw).hexdigest() for p,raw in before.items())
 raise
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'DEPLOYED_NO_RESTART',
 'changed':[{'path':str(S/i['name']),'preimage':str(P/i['name']),'before_sha256':i['before'],
 'sha256':sha(S/i['name'])} for i in PARTS], 'import_probe':probe.stdout.strip(),
 'economic_dispatches':0,'source_ledgers_changed':False,'reports_regenerated':False,
 'old_delivery_receipts_changed':False,'independent_acceptance':False,
 'existing_generation_delivery_locks_held':True}
locks.close()
print(json.dumps(out))
''')
    save('runtime/deployment.json', result)
    stage_files([B / 'runtime/deployment.json'])
    print(json.dumps(result))


if __name__ == '__main__':
    main()
