#!/usr/bin/env python3
"""Restore selected historical source layout locally, never deploy it."""
import argparse
import hashlib
import json
from pathlib import Path

def materialize(repo, source_prefix, destination):
    repo=Path(repo).resolve(); raw_destination=Path(destination).absolute()
    workspace=repo.parent/'.work'
    if workspace.is_symlink(): raise ValueError('workspace cannot be symlinked')
    destination=raw_destination.resolve()
    if not destination.is_relative_to(workspace.resolve()):
        raise ValueError('destination must be inside clone-external .work')
    for parent in (raw_destination,*raw_destination.parents):
        if parent.is_symlink(): raise ValueError('destination cannot traverse symlinks')
        if parent.resolve()==workspace.resolve(): break
    if destination.exists(): raise ValueError('destination must be new')
    prefix=source_prefix.rstrip('/')+'/'
    m=json.loads((repo/'evidence/source-manifest.json').read_text())
    records=[(e['source'],e['path'],e['sha256']) for e in m['entries']]
    records += [(e['source'],e['repository_path'],e['sha256']) for e in m['aliases']]
    chosen={}
    for source,path,expected in records:
        if not source.startswith(prefix): continue
        target=destination/source[len(prefix):]
        resolved=target.resolve()
        if not resolved.is_relative_to(destination): raise ValueError('unsafe output path')
        origin=(repo/path).resolve()
        if (repo/path).is_symlink(): raise ValueError('source symlink not allowed')
        if not origin.is_relative_to(repo) or not origin.is_file(): raise ValueError('unsafe/missing source')
        body=origin.read_bytes()
        if hashlib.sha256(body).hexdigest()!=expected: raise ValueError('source hash mismatch')
        if resolved in chosen and chosen[resolved]!=body: raise ValueError('source alias conflict')
        chosen[resolved]=body
    if not chosen: raise ValueError('no matching source prefix')
    for target,body in chosen.items():
        target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(body)
    return {'files':len(chosen),'destination':str(destination),'deployed':False}

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--repo',default='.'); ap.add_argument('--source-prefix',required=True); ap.add_argument('--out',required=True)
    a=ap.parse_args(); print(json.dumps(materialize(a.repo,a.source_prefix,a.out)))
