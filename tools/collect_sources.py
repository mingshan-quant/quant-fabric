#!/usr/bin/env python3
"""Read-only source export; leaves all original runtime and evidence untouched."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone

CODE = {'.py', '.sh', '.ps1', '.mjs', '.js', '.ts', '.patch', '.diff'}
PRUNE = {'.git', '.venv', 'venv', 'node_modules', 'site-packages', '__pycache__', '.pytest_cache'}

REMOTE = r'''
import pathlib,json,hashlib
r=pathlib.Path('/opt/quant-fabric'); out=[]
groups=[('10_scripts','runtime/hub'),('06_services/cloud-hub-api','runtime/api'),('11_packages/local-worker-client_windows_v1','runtime/worker'),('15_schemas','schemas'),('09_configs/schemas','schemas/config')]
for src,dst in groups:
 p=r/src
 for f in sorted(p.rglob('*')):
  if not f.is_file() or f.is_symlink(): continue
  rel=f.relative_to(p)
  if any(x in ('venv','__pycache__','.claim_reply_cache','.git') for x in rel.parts): continue
  ok=f.suffix in ('.py','.sh','.ps1','.mjs') or (f.suffix=='.json' and ('schemas' in src or '.example.' in f.name or 'synthetic' in f.name)) or f.name in ('README_WINDOWS.md','README_LOCAL_WINDOWS.txt','requirements.txt','pyproject.toml','uv.lock')
  if not ok or f.stat().st_size>3000000: continue
  b=f.read_bytes(); out.append({'source':str(f.relative_to(r)),'path':dst+'/'+str(rel),'sha256':hashlib.sha256(b).hexdigest(),'size_bytes':len(b),'host':'cloud-hub-01','status':'SOURCE_SNAPSHOT_NOT_NEW_ACCEPTANCE'})
print(json.dumps(out))
'''

def digest(b):
    return hashlib.sha256(b).hexdigest()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--workspace',required=True); ap.add_argument('--out',required=True)
    a=ap.parse_args(); workspace=Path(a.workspace).resolve(); out=Path(a.out).resolve(); out.mkdir(parents=True,exist_ok=True)
    entries=[]; aliases=[]; exclusions=[]; hashes={}; vendors=[]
    def add(src,dst,host,status,b=None):
        b=Path(src).read_bytes() if b is None else b; h=digest(b)
        target=out/dst; target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(b)
        entries.append(dict(path=dst,sha256=h,size_bytes=len(b),source=str(src),host=host,status=status))
        hashes.setdefault(h,dst)
    remote=json.loads(subprocess.check_output(['ssh','cloud-hub-01','python3','-c',__import__('shlex').quote(REMOTE)]))
    names=''.join(x['source']+'\n' for x in remote).encode()
    with tempfile.TemporaryFile() as stream:
        proc=subprocess.run(['ssh','cloud-hub-01','tar','-C','/opt/quant-fabric','-czf','-','-T','-'],input=names,stdout=stream,check=True)
        stream.seek(0); archive=tarfile.open(fileobj=stream,mode='r:gz')
        for e in remote:
            m=archive.getmember(e['source'])
            if not m.isfile(): raise RuntimeError('non-regular source')
            b=archive.extractfile(m).read()
            if digest(b)!=e['sha256']: raise RuntimeError('source changed during export: '+e['source'])
            add('/opt/quant-fabric/'+e['source'],e['path'],e['host'],e['status'],b)
    # Preserve unique self-authored code, including old failed/undeployed variants.
    for root,dirs,files in os.walk(workspace):
        rel=Path(root).relative_to(workspace)
        if 'pyproject.toml' in files and ((Path(root)/'hermes_cli').is_dir() or (Path(root)/'freqtrade').is_dir()):
            vendor=Path(root); dirs[:]=[]
            record={'source':str(vendor),'reason':'third-party-installation-not-owned-source','patch_status':'EXTERNAL_ORIGINAL_RETAINED'}
            if (vendor/'.git').exists():
                try:
                    record['commit']=subprocess.check_output(['git','-C',str(vendor),'rev-parse','HEAD'],stderr=subprocess.DEVNULL).decode().strip()
                    diff=subprocess.check_output(['git','-C',str(vendor),'diff','HEAD','--'],stderr=subprocess.DEVNULL)
                    if diff:
                        name='third_party/patches/local-'+digest(str(vendor).encode())[:16]+'.patch'
                        add(vendor,name,'MacBook','THIRD_PARTY_SELF_DELTA_NOT_ACCEPTANCE',diff); record['patch']=name
                    record['untracked']=subprocess.check_output(['git','-C',str(vendor),'ls-files','--others','--exclude-standard'],stderr=subprocess.DEVNULL).decode().splitlines()
                    record['patch_status']='TRACKED_DELTA_PRESERVED'
                except subprocess.CalledProcessError: record['patch_status']='GIT_REFERENCE_UNREADABLE_ORIGINAL_RETAINED'
            else:
                record['patch_status']='NO_GIT_BASELINE_UNPROVEN_VENDOR_DELTA_EXTERNAL'
            vendors.append(record); continue
        dirs[:]=[d for d in dirs if d not in PRUNE and 'hermes-agent' not in d and not d.startswith('freqtrade-2026') and not d.startswith('fixture') and not d.startswith('snapshot') and d!='github-baseline-20261002']
        for name in sorted(files):
            f=Path(root)/name
            if f.is_symlink() or f.suffix not in CODE: continue
            if f.stat().st_size>3000000:
                exclusions.append(dict(source=str(f),reason='oversize-source-needs-separate-review',size_bytes=f.stat().st_size)); continue
            b=f.read_bytes(); h=digest(b); original=str(f.relative_to(workspace))
            if h in hashes:
                aliases.append(dict(source=str(f),sha256=h,repository_path=hashes[h],reason='byte-identical-source-alias')); continue
            category='candidates/g1g2' if original.startswith('.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/') else 'archive/mac-source'
            suffix=original.split('g1g2-ascent-20260926/',1)[-1] if category.endswith('g1g2') else original
            add(f,category+'/'+suffix,'MacBook','UNDEPLOYED_OR_HISTORICAL_SELF_SOURCE_NOT_ACCEPTANCE',b)
    stamp=datetime.now(timezone.utc).isoformat()
    (out/'evidence').mkdir(exist_ok=True)
    manifest=dict(schema_version='quant-fabric-source-baseline/1',fact_cutoff_utc=stamp,entries=entries,aliases=aliases,exclusions=exclusions,vendor_installations=vendors,originals_deleted=False,authority_effect='NONE')
    (out/'evidence/source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(dict(files=len(entries),aliases=len(aliases),bytes=sum(e['size_bytes'] for e in entries),exclusions=len(exclusions))))

if __name__=='__main__': main()
