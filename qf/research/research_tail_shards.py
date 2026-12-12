"""Content-addressed queue shards; unintegrated source-reader candidate.

This module performs no scheduling, child creation, signing, or cursor writes.
Callers must hold the original input lock while appending.
"""
import json
from pathlib import Path
import re
import continuing_plan as C
import supply_core as S

PREFIX='state/research_tail_shards/'
HEX=re.compile(r'^[0-9a-f]{64}$')
SCHEMA='research_tail_shard_v1'

def _raw(value):return S.canonical(value)+b'\n'

def _path(root,pin):
    if type(pin) is not str or not HEX.fullmatch(pin):raise ValueError('tail_shard_identity')
    return C._safe(root,PREFIX+pin+'.json')

def _read(root,pin):
    path=_path(root,pin)
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink!=1 or not 0<path.stat().st_size<=S.MAX_STATE:
        raise ValueError('tail_shard_missing_or_bound')
    before=path.stat();raw=path.read_bytes();after=path.stat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) or S.digest(raw)!=pin:
        raise ValueError('tail_shard_changed')
    value=json.loads(raw)
    if _raw(value)!=raw or value.get('schema')!=SCHEMA:raise ValueError('tail_shard_schema')
    return value

def create_root(root,static_raw):
    static=json.loads(static_raw);C._profile_queue(static)
    node={'schema':SCHEMA,'kind':'ROOT','static_sha256':S.digest(static_raw),'static_raw':static_raw.decode('utf-8')}
    raw=_raw(node);pin=S.digest(raw);S.exclusive(_path(root,pin),raw,single_link=True)
    return pin

def append(root,parent,entry,seed=None):
    _read(root,parent)
    if seed is not None and (type(seed) is not str or not HEX.fullmatch(seed)):
        raise ValueError('tail_shard_seed_identity')
    if type(entry) is not dict or set(entry)!={'sha256','value'}:raise ValueError('tail_shard_entry')
    profile=C.research_configuration(entry['value'])
    if S.digest(_raw(profile))!=entry['sha256']:raise ValueError('tail_shard_entry')
    node={'schema':SCHEMA,'kind':'ENTRY','parent':parent,'entry':entry,'seed':seed}
    raw=_raw(node);pin=S.digest(raw);S.exclusive(_path(root,pin),raw,single_link=True)
    return pin

def restore(root,static_raw,head):
    supplied=static_raw
    seen=set();items=[];cursor=head
    while True:
        if cursor in seen:raise ValueError('tail_shard_cycle')
        seen.add(cursor);node=_read(root,cursor)
        if node.get('kind')=='ROOT':
            if set(node)!={'schema','kind','static_sha256','static_raw'} or type(node['static_raw']) is not str:
                raise ValueError('tail_shard_root_changed')
            frozen=node['static_raw'].encode('utf-8')
            if S.digest(frozen)!=node['static_sha256'] or supplied is not None and supplied!=frozen:
                raise ValueError('tail_shard_root_changed')
            static=json.loads(frozen);base=C._profile_queue(static)
            if static.get('schema')!='fixed_development_queue_v1':raise ValueError('tail_shard_base_schema')
            break
        if node.get('kind')!='ENTRY' or set(node)!={'schema','kind','parent','entry','seed'}:
            raise ValueError('tail_shard_schema')
        items.append((node['entry'],node['seed']));cursor=node['parent']
    result=json.loads(S.canonical(static));seeds=result.setdefault('archive_seeds',{})
    for entry,seed in reversed(items):
        result['profiles'].append(entry)
        if seed is not None:
            if type(seed) is not str or not HEX.fullmatch(seed):raise ValueError('tail_shard_seed_identity')
            seeds[entry['sha256']]=seed
    profiles=C._profile_queue(result)
    if profiles[:len(base)]!=base:raise ValueError('tail_shard_prefix')
    return result
