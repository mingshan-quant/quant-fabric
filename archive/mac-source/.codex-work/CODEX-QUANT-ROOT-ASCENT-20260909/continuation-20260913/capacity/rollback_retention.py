"""CAS removal of only this include; preserve live logs, segments and shared state."""
import argparse
import hashlib
from pathlib import Path
import socket
import urllib.request

parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
    assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()==v
p=Path('/etc/logrotate.d/quant-fabric-integrated-diagnostics')
assert p.resolve()==p and p.is_file()
assert hashlib.sha256(p.read_bytes()).hexdigest()=='b68c2a032809180bf8054d740dc594f47c176849777e34b645632eed21f4aa0e'
if args.apply:p.unlink()
print('ABSENT_PREIMAGE_RESTORED' if args.apply else 'DRY_RUN_CAS_MATCH_NO_CHANGES')
print('All logs, archives, runtime support and global logrotate status preserved.')
