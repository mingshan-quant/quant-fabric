"""Offline exact-source config construction; no job, activation, issuer or imports.

References are supplied by Main from the actual material assembly. The output
is a candidate, not a delegation or qualification. No future grant is an input.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
SHA=re.compile('[0-9a-f]{64}')

def need(ok,code):
    if not ok:raise ValueError('finite_epoch_config:'+code)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def raw_file(path,maximum=1048576):
    need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1
         and 0<before.st_size<=maximum,'bounded_regular')
    identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
    blocks=[];count=0
    try:
        need(identity(os.fstat(fd))==identity(before),'opened_drift')
        while True:
            block=os.read(fd,min(1048576,maximum+1-count))
            if not block:break
            blocks.append(block);count+=len(block)
            need(count<=maximum and count<=before.st_size,'read_bound_or_drift')
        need(identity(os.fstat(fd))==identity(before),'read_drift')
    finally:os.close(fd)
    need(identity(path.lstat())==identity(before) and count==before.st_size,'path_drift')
    return b''.join(blocks)

def read(root,ref,maximum=1048576):
    need(type(ref) is dict and set(ref)=={'path','sha256'} and type(ref['path']) is str
         and type(ref['sha256']) is str and SHA.fullmatch(ref['sha256']),'reference')
    relative=Path(ref['path'])
    need(not relative.is_absolute() and '..' not in relative.parts,'relative_reference')
    path=root/relative
    raw=raw_file(path,maximum);need(sha(raw)==ref['sha256'],'source_drift')
    return raw

def build(root,request,adapter):
    fields={'home','python','bootstrap','profile','owner_scope','issuer_entry','manifest','delegation','epoch','wait_seconds'}
    need(type(request) is dict and set(request)==fields,'request_fields')
    need(type(request['epoch']) is int and 1<=request['epoch']<=32
         and type(request['wait_seconds']) is int and 1<=request['wait_seconds']<=3600,'finite_limits')
    home=Path(request['home']);need(home.is_absolute() and '..' not in home.parts,'HOME_path')
    read(root,request['python'],128*1024*1024)
    for key in ('bootstrap','profile','owner_scope','issuer_entry','manifest','delegation'):
        read(root,request[key])
    # Requires the actual original intake receipt. It does not require a future
    # epoch grant, D deployment or a future execution receipt. Authentication
    # remains in the original issuer at invocation.
    profile=json.loads(read(root,request['profile']))
    directory=profile['source_directory'];control=profile['profiles']['control']
    need(request['bootstrap']['path']==directory+'/research_run_bootstrap.py'
         and control['research_run_bootstrap.py']==request['bootstrap']['sha256']
         and request['issuer_entry']['path']==directory+'/research_deterministic_grant.py'
         and control['research_deterministic_grant.py']==request['issuer_entry']['sha256'],'RUN_control_binding')
    manifest=json.loads(read(root,request['manifest']));scope=manifest['deterministic_issuer_delegation']
    need(scope['schema_version']=='hermes_deterministic_RUN_role_delegation_v3'
         and scope['consumer_load_profile']==request['profile'] and scope['issuer_entry']==request['issuer_entry']
         and scope['issuer_python']==request['python'] and scope['issuer_uid']==0,'scope_binding')
    plan=json.loads(read(root,scope['epoch_plan']))
    need(plan['schema_version']=='deterministic_finite_epoch_plan_v2'
         and request['epoch']<=len(plan['epochs'])
         and plan['epochs'][request['epoch']-1]['epoch']==request['epoch'],'epoch_binding')
    return dict(request,schema_version='hermes_native_finite_epoch_once_v1',mission=MISSION,
                script_sha256=sha(raw_file(adapter)))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--request',type=Path,required=True)
    p.add_argument('--adapter',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    value=build(a.root.resolve(strict=True),json.loads(raw_file(a.request.absolute())),a.adapter.absolute())
    raw=(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    with a.output.open('xb') as f:f.write(raw)
    print(json.dumps({'path':str(a.output),'bytes':len(raw),'sha256':sha(raw),
                      'qualification':'OFFLINE_CONFIG_ONLY_NO_JOB_NO_ACTIVATION_NO_GRANT'}))

if __name__=='__main__':main()
