"""Compare-and-swap runtime rollback only; all revision/attempt evidence survives."""
import argparse
import json
from pathlib import Path
import socket

B = Path(__file__).resolve().parent
REMOTE = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-pipeline-20260914'


def execute(code):
    if socket.gethostname() != 'cloud-hub-01':
        from context import run
        return run(code)
    import contextlib
    import io
    import urllib.request
    assert str(B) == REMOTE
    for key, expected in {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                          'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}.items():
        actual = urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3).read().decode().strip()
        assert actual == expected
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        exec(compile(code, '<guarded-runtime-rollback>', 'exec'), {})
    return json.loads(output.getvalue())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    receipt = json.loads((B / 'runtime/deployment.json').read_bytes())
    frontier_path = B / 'runtime/frontier-deployment.json'
    if frontier_path.exists():
        receipt['changed'].append(json.loads(frontier_path.read_bytes()))
    result = execute('ITEMS=' + repr(receipt['changed']) + '\nAPPLY=' + repr(args.apply) + r'''
from pathlib import Path
import contextlib,datetime,hashlib,json,os,sys
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
allowed=Path('/opt/quant-fabric/10_scripts')
assert sha(allowed.parent/'00_root_seed/current_root_package.json')=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
pending=[]
for row in ITEMS:
 p=Path(row['path']);pre=Path(row['preimage'])
 assert p.parent==allowed and p.name in ('operating_report.py','reporting_dimensions.py','v81_information_gain_controller.py')
 assert p.resolve()==p and pre.resolve()==pre
 assert sha(pre)==row['before_sha256'] and sha(p) in (row['before_sha256'],row['sha256'])
 compile(pre.read_bytes(),str(pre),'exec')
 if sha(p)!=row['before_sha256']:pending.append((p,pre))
if APPLY:
 for proc in Path('/proc').glob('[0-9]*/cmdline'):
  try: argv=proc.read_bytes().split(b'\0')
  except (FileNotFoundError,PermissionError):continue
  assert not any(a.rsplit(b'/',1)[-1] in (b'operating_report.py',b'daily_report.sh',b'daily_report_deliver_existing.sh')
                 or b'_native_report_child' in a for a in argv[1:4]),'ACTIVE_REPORT_PROCESS'
 sys.path.insert(0,str(allowed));import operating_report as current
 end=current.stamp(current.window_for(datetime.datetime.now(datetime.timezone.utc))['end'])
 locks=contextlib.ExitStack()
 for window in (end,end-datetime.timedelta(days=1)):
  folder=current.directory(allowed.parent,window);assert folder.is_dir()
  for name in ('generation.lock','delivery.lock'):locks.enter_context(current.locked(folder/name))
 locks.enter_context(current.locked(allowed.parent/'14_ledgers/v81_information_gain_state.lock'))
 for p,pre in pending:
  tmp=p.with_name(p.name+'.rollback-'+str(os.getpid()))
  with tmp.open('xb') as f:f.write(pre.read_bytes());f.flush();os.fsync(f.fileno())
  tmp.chmod(p.stat().st_mode & 0o777);os.replace(tmp,p)
  fd=os.open(str(p.parent),os.O_RDONLY);os.fsync(fd);os.close(fd)
 assert all(sha(Path(r['path']))==r['before_sha256'] for r in ITEMS)
 locks.close()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'status':'RESTORED' if APPLY else 'ROLLBACK_PREFLIGHT_ONLY','pending_source_files':len(pending),
 'receipt_history_deleted':False,'economic_or_canonical_mutation':False,
 'warning':'Historical report corrections retain SENT/UNKNOWN receipts; rollback never refunds or replays sends.'}))
''')
    path = B / ('runtime/rollback-all-applied.json' if args.apply else 'runtime/rollback-all-preflight.json')
    if not path.exists():
        with path.open('x') as stream:
            stream.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
