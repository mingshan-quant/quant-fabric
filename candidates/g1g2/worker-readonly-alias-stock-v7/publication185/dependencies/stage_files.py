"""Create-only transfer into this increment's Hub report directory with hash readback."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

BASE = Path(__file__).resolve().parent
REMOTE = '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009'
SCRIPT = r'''
import base64,hashlib,json,os,pathlib,sys
os.umask(0o077)
root=pathlib.Path(sys.argv[1]);root.mkdir(exist_ok=True,mode=0o700)
assert root.resolve()==root and not root.stat().st_mode&0o077
out=[]
for row in json.load(sys.stdin):
 rel=pathlib.PurePosixPath(row['name']);assert not rel.is_absolute() and '..' not in rel.parts
 p=root/rel;p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 assert all(not part.is_symlink() for part in (p,*p.parents))
 raw=base64.b64decode(row['base64'],validate=True)
 assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)<=4*1024*1024
 if p.exists():
  assert p.is_file() and p.stat().st_nlink==1 and p.read_bytes()==raw
 else:
  with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
   f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(str(p.parent),os.O_RDONLY);os.fsync(fd);os.close(fd)
 out.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size})
print(json.dumps(out))
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--destination', required=True, choices=('adoption-handoff-20261010','worker169-publication','worker169-publication-r3','worker169-handoff-once','cost-r9-installed'))
    p.add_argument('--from-dir', type=Path, default=BASE)
    p.add_argument('--receipt', required=True, type=Path)
    p.add_argument('files', nargs='+')
    args = p.parse_args()
    rows = []
    for name in args.files:
        rel = Path(name)
        assert not rel.is_absolute() and '..' not in rel.parts
        f = args.from_dir / rel
        assert f.is_file() and not f.is_symlink() and f.stat().st_size <= 4*1024*1024
        raw = f.read_bytes()
        rows.append({'name': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'base64': base64.b64encode(raw).decode()})
    command = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c ' + shlex.quote(SCRIPT) + ' ' + shlex.quote(REMOTE+'/'+args.destination)
    run = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',command],
        input=json.dumps(rows).encode(),capture_output=True,timeout=60)
    if run.returncode:
        raise RuntimeError('create_only_transfer_failed:' + str(run.returncode))
    received = json.loads(run.stdout)
    assert len(received) == len(rows)
    for expected, observed in zip(rows, received):
        assert expected['sha256'] == observed['sha256']
        assert observed['path'] == REMOTE+'/'+args.destination+'/'+expected['name']
    value = {'files':received,'full_readback_equal':True,'deployment':False,'research_permission':False}
    with args.receipt.open('x') as f:
        json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps(value,ensure_ascii=False))


if __name__ == '__main__':
    main()
