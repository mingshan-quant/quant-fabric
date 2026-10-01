"""Restore the synthetic fixture, never a production database; no overwrite."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import socket
import urllib.request

B=Path(__file__).resolve().parent
F=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade/cold-store-tests1')
ARCHIVE=F/'stream-snapshot/files/large.db.gz'
EXPECTED='e728de05afdae53db3fe6be2e49deea9f9ca5731cc07d1593f138292cd672f76'
parser=argparse.ArgumentParser()
parser.add_argument('--original',action='store_true',help='Restore only the absent original synthetic fixture path')
args=parser.parse_args()
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
    assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()==v
assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()=='4ea049639e6fdc754a46d4203b219afd7de8fbec286e7b6713cb8b3b677bdb4b'
target=F/'stream-home/large.db' if args.original else B/'recovered-synthetic-fixture.db'
assert target.resolve()==target and not target.exists() and not target.is_symlink()
temporary=target.with_name('.'+target.name+'.capacity-restore')
h=hashlib.sha256()
with gzip.open(ARCHIVE,'rb') as source,temporary.open('xb') as dest:
    for b in iter(lambda:source.read(1024**2),b''):h.update(b);dest.write(b)
    dest.flush();os.fsync(dest.fileno())
assert h.hexdigest()==EXPECTED
preimage=json.loads((B/'reclaim-preimage.json').read_text())['source']
assert preimage['sha256']==EXPECTED
os.chmod(temporary,preimage['mode'])
os.utime(temporary,ns=(preimage['mtime_ns'],preimage['mtime_ns']))
assert not target.exists()
os.link(temporary,target);temporary.unlink()
print(str(target)+' sha256='+EXPECTED)
