"""Bind only an extracted old release at its original path, in a child namespace."""
import json
import os
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
from common import EXPECTED, ROOT

name = sys.argv[1]
assert name in EXPECTED
case = B / name
scratch = case / 'scratch'
source = ROOT / name
restored = scratch / 'restore' / name
parent_mnt, parent_net = sys.argv[2:4]
assert os.readlink('/proc/self/ns/mnt') != parent_mnt
assert os.readlink('/proc/self/ns/net') != parent_net


def mount(*args):
    subprocess.run(['/usr/bin/mount', *args], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=15)


mount('--make-rprivate', '/')
mount('--bind', str(restored), str(source))
mount('-o', 'remount,bind,ro', str(source))
home = '/opt/quant-fabric/09_configs/hermes'
mount('--bind', str(scratch / 'empty-home'), home)
mount('-o', 'remount,bind,ro', home)
assert source.stat().st_ino == restored.stat().st_ino
assert os.statvfs(source).f_flag & os.ST_RDONLY
assert Path(home).stat().st_ino == (scratch / 'empty-home').stat().st_ino
assert not any(Path(home).iterdir())
proof = {'original_path_bound_to_restored_inode': True, 'restored_source_readonly': True,
         'live_home_replaced_with_empty_readonly_directory': True,
         'mount_namespace': os.readlink('/proc/self/ns/mnt'), 'net_namespace': os.readlink('/proc/self/ns/net'),
         'pid_namespace': os.readlink('/proc/self/ns/pid')}
(case / 'native-isolation.json').write_text(json.dumps(proof, indent=2) + '\n')
env = {'PATH': '/usr/bin:/bin', 'HOME': str(scratch / 'fixture-home'),
       'HERMES_HOME': str(scratch / 'fixture-home'), 'PYTHONDONTWRITEBYTECODE': '1',
       'HERMES_DISABLE_LAZY_INSTALLS': '1', 'GIT_OPTIONAL_LOCKS': '0',
       'QF_ARCHIVE_PRIVATE_NAMESPACE': '1', 'QF_HOST_MOUNT_NS': parent_mnt,
       'QF_HOST_NET_NS': parent_net, 'TMPDIR': str(scratch / 'tmp')}
python = str(source / 'venv/bin/python')
os.execve(python, [python, '-I', '-B', str(B / 'restore_smoke.py'), str(source)], env)
