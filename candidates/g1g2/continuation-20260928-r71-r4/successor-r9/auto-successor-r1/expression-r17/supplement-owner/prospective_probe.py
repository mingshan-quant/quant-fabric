"""Qualified R18 read-only mount-namespace preview; no database copy or native call."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import deploy_accepted as D

def mount(*args):subprocess.run(['mount',*args],check=True,capture_output=True,timeout=10)

def child(namespace,registry,material,material_sha):
    if os.readlink('/proc/self/ns/mnt')==namespace:raise ValueError('private_namespace_required')
    root=D.ROOT
    mount('--bind',str(root),str(root));mount('-o','remount,bind,ro',str(root))
    ledger=root/'14_ledgers'
    for suffix in ('-wal','-shm'):
        path=ledger/('v8_canonical_core.sqlite3'+suffix)
        if path.resolve()!=path or not path.is_file():raise ValueError('existing_SQLite_coordination_required')
        mount('--bind',str(path),str(path))
        mount('-o','remount,bind,'+('rw' if suffix=='-shm' else 'ro'),str(path))
        if bool(os.statvfs(path).f_flag&os.ST_RDONLY)!=(suffix=='-wal'):raise ValueError('SQLite_mount_mode')
    for path in (ledger,ledger/'v8_canonical_core.sqlite3',ledger/'tasks.jsonl',ledger/'evidence_index.jsonl'):
        if not os.statvfs(path).f_flag&os.ST_RDONLY:raise ValueError('production_ledger_readonly_required')
    mount('-t','overlay','overlay','-o','ro,lowerdir='+str(D.HERE/'candidate/10_scripts')+':'+str(root/'10_scripts'),str(root/'10_scripts'))
    target=root/'09_configs/research_programs_v1.json'
    mount('--bind',str(registry),str(target));mount('-o','remount,bind,ro',str(target))
    args=D.runtime_command({'material_reopen':{'path':str(material.relative_to(root)),'sha256':material_sha}})
    os.execve(args[0],args,dict(os.environ,PYTHONPATH=str(root/'10_scripts')))

def main():
    p=argparse.ArgumentParser();p.add_argument('--acceptance',type=Path);p.add_argument('--acceptance-sha256')
    p.add_argument('--child-namespace');p.add_argument('--registry',type=Path)
    p.add_argument('--material',type=Path);p.add_argument('--material-sha256');a=p.parse_args()
    if a.child_namespace:
        child(a.child_namespace,a.registry,a.material,a.material_sha256);return
    if a.acceptance is None or a.acceptance_sha256 is None:raise ValueError('THIS_supplement_acceptance_required')
    manifest,_,_,after,derived=D.prepare_transition(a.acceptance,a.acceptance_sha256)
    directory=D.HERE/('safe-prospective-'+str(time.time_ns()));directory.mkdir()
    registry=directory/'registry.json';registry.write_bytes(after)
    material=derived['material_reopen']
    command=['unshare','--mount','--net','--propagation','private',sys.executable,'-B',str(Path(__file__).resolve()),
        '--child-namespace',os.readlink('/proc/self/ns/mnt'),'--registry',str(registry),
        '--material',str(D.ROOT/material['path']),'--material-sha256',material['sha256']]
    result=subprocess.run(command,capture_output=True,text=True,timeout=80)
    observation=dict(exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr,
        production_data_writes=False,network_isolated=True,database_copy=False,
        database_and_WAL_readonly=True,only_existing_SQLite_SHM_coordination_writable=True,
        consumer_source_overlay='candidate/10_scripts',owner_scope='THIS_signed_R18',native_calls=0)
    (directory/'observation.json').write_bytes(D.encoded(observation))
    print(json.dumps(observation));raise SystemExit(result.returncode)

if __name__=='__main__':main()
