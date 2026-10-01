#!/usr/bin/env python3
"""Bounded cache manifest and approval-bound regular-file cleanup, dry-run first.

Never manages directories, logs, evidence, backups, runtime releases, or VPNs.
Producer quiescence is a separate owner attestation, not inferred from lsof.
"""
import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time
import urllib.request

MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
MAC_ROOT=Path('/Users/dengmingshan/Documents/阿里云分布式量化项目组')
HUB_ROOT=Path('/var/cache/dnf')
DENY=('preimage','rollback','evidence','fixture','frozen','archive','delivery','protected','promotionraw')
MAX_HASH_BYTES=384*1024*1024

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def run(a):
    p=subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,timeout=40)
    if p.returncode not in (0,1): raise RuntimeError('consumer command failed: '+a[0])
    return p.stdout

def identity():
    if platform.system()=='Darwin':
        return {'host':platform.node(),'platform':'Darwin','root':str(MAC_ROOT)}
    result={'host':platform.node(),'platform':platform.system(),'root':str(HUB_ROOT)}
    for k in ('instance-id','region-id','eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3) as r:
            result[k]=r.read(256).decode().strip()
    expected={'host':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    if any(result[k]!=v for k,v in expected.items()): raise RuntimeError('identity mismatch')
    return result

def source_for(p):
    try: return Path(importlib.util.source_from_cache(str(p)))
    except (ValueError,NotImplementedError): return None

def allowed(p,hub):
    root=HUB_ROOT if hub else MAC_ROOT
    try: rel=p.relative_to(root)
    except ValueError: return False
    if p.resolve()!=p or not rel.parts: return False
    if hub:
        return p.suffix in ('.solv','.solvx','.xml','.gz','.xz','.zck','.sqlite','.bz2') and len(rel.parts)<=4
    if rel.parts[0].startswith('.') or rel.parts[0].startswith('v8_'): return False
    if any(any(k in part.lower() for k in DENY) for part in rel.parts): return False
    return p.parent.name=='__pycache__' and p.suffix=='.pyc' and source_for(p) is not None and source_for(p).is_file()

def snapshot(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1: raise RuntimeError('not single-link regular file')
    before=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    h=digest(p)
    t=p.lstat()
    if before!=(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns): raise RuntimeError('changed while hashing')
    return {'path':str(p),'device':s.st_dev,'inode':s.st_ino,'size_bytes':s.st_size,'allocated_bytes':s.st_blocks*512,
            'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'nlink':s.st_nlink,'sha256':h}

def consumers(hub):
    opened=set(); blocked=[]; unknown=[]
    if hub:
        for p in Path('/proc').glob('[0-9]*'):
            try:
                comm=(p/'comm').read_text().strip()
                if comm in ('dnf','yum','rpm','packagekitd','uv','pip','pip3'): blocked.append({'pid':p.name,'comm':comm})
                for fd in (p/'fd').iterdir():
                    try: opened.add(os.readlink(fd).removesuffix(' (deleted)'))
                    except FileNotFoundError: pass
            except FileNotFoundError: pass
            except OSError: unknown.append('unreadable_pid:'+p.name)
    else:
        data=run(['lsof','-nP','-Fpn'])
        opened={l[1:] for l in data.splitlines() if l.startswith('n')}
        procs=run(['ps','-axo','pid=,comm='])
        blocked=[l.strip() for l in procs.splitlines() if re.search(r'/(?:python[0-9.]*|Python|pip[0-9.]*)$',l) and not l.lstrip().startswith(str(os.getpid())+' ')]
        # User-only lsof is not machine-wide proof; execution requires owner quiescence.
        unknown.append('mac_unprivileged_process_coverage_requires_owner_attestation')
    return {'opened':opened,'producers':blocked,'unknowns':unknown}

def generate():
    ident=identity(); hub=ident['platform']=='Linux'; root=HUB_ROOT if hub else MAC_ROOT
    scan=consumers(hub); result=[]; total=0; skipped={}; n=0
    tracked=set() if hub else {str(root/p) for p in run(['git','-C',str(root),'ls-files']).splitlines()}
    started=time.time()
    for parent,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if not (Path(parent)/d).is_symlink() and (hub or (not d.startswith('.') and not any(k in d.lower() for k in DENY)))]
        for name in files:
            n+=1
            if n>30000 or time.time()-started>60: raise RuntimeError('bounded scan exceeded')
            p=Path(parent)/name
            if not allowed(p,hub) or str(p) in tracked: continue
            s=p.lstat()
            if s.st_nlink!=1 or s.st_size>64*1024*1024: continue
            if time.time()-s.st_mtime<7*86400: continue
            if total+s.st_size>MAX_HASH_BYTES: raise RuntimeError('hash budget exceeded')
            item=snapshot(p); total+=s.st_size
            item.update({'id':hashlib.sha256(str(p).encode()).hexdigest()[:16], 'classification':'REGENERABLE_DNF_METADATA' if hub else 'SOURCE_BACKED_PYTHON_BYTECODE',
                         'audit_classification':'NON_ECONOMIC_CACHE_ONLY','decision':'REVIEW_REQUIRED',
                         'consumer_snapshot':{'open_now':str(p) in scan['opened'],'producers':scan['producers'],'unknowns':scan['unknowns']},
                         'recovery':'dnf makecache --refresh (network/repository reachability required)' if hub else 'Recompile retained source with the original Python cache-tag version',
                         'recovery_test':'metadata refresh succeeds and dnf repolist remains unchanged' if hub else 'source hash unchanged; compile source in isolated mission fixture; original pyc cache tag recorded'})
            if not hub:
                src=source_for(p)
                item['source']={'path':str(src),'sha256':digest(src)}
            result.append(item)
    return {'schema':'bounded-cleanup-candidates-v1','mission':MISSION,'created_unix':time.time(),'identity':ident,
            'authorization':'NOT_AUTHORIZED_FOR_DELETE','items':result,'hash_bytes':total,'scan_files':n,
            'allocated_candidate_bytes':sum(i['allocated_bytes'] for i in result),
            'immediately_executable_without_owner_review_bytes':0,
            'exclusions':['all logs, backups, current/pending deliveries, economic history, raw evidence, runtimes, dashboards, proxies, VPNs, hardlinks, symlinks, tracked files'],
            'tests':['identity','manifest SHA binding','approval expiry <=15m','producer quiescence','source hashes','lsof/proc refresh','per-file identity/hash before unlink','receipt fsync before unlink','post-delete absence']}

def validate_approval(manifest_bytes, approval, now):
    if approval.get('manifest_sha256')!=hashlib.sha256(manifest_bytes).hexdigest(): raise RuntimeError('approval digest mismatch')
    expires=approval.get('expires_unix',0)
    if not now<expires<=now+900: raise RuntimeError('approval missing, expired, or unbounded')
    for k in ('producer_quiescence_confirmed','consumer_scan_complete','audit_release_confirmed'):
        if approval.get(k) is not True: raise RuntimeError('missing '+k)
    if not approval.get('approved_ids'): raise RuntimeError('no approved items')

def check_item(item,hub,scan):
    p=Path(item['path'])
    if not allowed(p,hub): raise RuntimeError('outside immutable cache allowlist')
    if str(p) in scan['opened'] or scan['producers']: raise RuntimeError('active consumer/producer')
    unknown=[x for x in scan['unknowns'] if not x.startswith('mac_unprivileged')]
    if unknown: raise RuntimeError('incomplete consumer scan')
    current=snapshot(p)
    if any(current[k]!=item[k] for k in current): raise RuntimeError('candidate drift')
    if item.get('source'):
        source=source_for(p)
        if str(source)!=item['source']['path'] or digest(source)!=item['source']['sha256']: raise RuntimeError('source drift')
    return current

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--generate',action='store_true');ap.add_argument('--manifest',type=Path)
    ap.add_argument('--approval',type=Path);ap.add_argument('--execute',action='store_true');ap.add_argument('--receipt',type=Path)
    a=ap.parse_args()
    if a.generate:
        if a.execute: raise RuntimeError('generate cannot execute')
        print(json.dumps(generate(),indent=2,sort_keys=True));return
    raw=a.manifest.read_bytes();m=json.loads(raw)
    if m['mission']!=MISSION or m['identity']!=identity(): raise RuntimeError('host/mission mismatch')
    if not a.execute:
        print(json.dumps({'status':'REVIEW_ONLY','items':len(m['items']),'bytes':m['allocated_candidate_bytes']}));return
    approval=json.loads(a.approval.read_text());validate_approval(raw,approval,time.time())
    if time.time()-m['created_unix']>86400: raise RuntimeError('manifest older than 24h; regenerate')
    hub=m['identity']['platform']=='Linux'
    own=(Path('/opt/quant-fabric') if hub else MAC_ROOT)/'.codex-work'/MISSION/'storage'
    if not a.receipt or a.receipt.parent.resolve()!=own.resolve(): raise RuntimeError('receipt must be directly inside own mission storage')
    selected=[i for i in m['items'] if i['id'] in approval['approved_ids']]
    if {i['id'] for i in selected}!=set(approval['approved_ids']): raise RuntimeError('unknown approved IDs')
    scan=consumers(hub)
    for item in selected: check_item(item,hub,scan)
    with a.receipt.open('x') as log:
        for item in selected:
            validate_approval(raw,approval,time.time())
            current=check_item(item,hub,consumers(hub))
            log.write(json.dumps({'event':'PRE_DELETE','item':current})+'\n');log.flush();os.fsync(log.fileno())
            p=Path(item['path']);s=p.lstat()
            if (s.st_ino,s.st_dev,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)!=(item['inode'],item['device'],item['size_bytes'],item['mtime_ns'],item['ctime_ns'],1): raise RuntimeError('last-moment drift')
            p.unlink()
            log.write(json.dumps({'event':'DELETED','id':item['id'],'absent':not p.exists()})+'\n');log.flush();os.fsync(log.fileno())
    print(json.dumps({'status':'COMPLETE','files':len(selected),'receipt':str(a.receipt)}))

if __name__=='__main__': main()
