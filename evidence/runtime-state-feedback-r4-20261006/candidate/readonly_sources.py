"""Fixed project metadata readers; no writer, immutable URI or checkpoint."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

import canonical_headers
import runtime_visibility as v

VERSION='readonly_sources_r4'
JSON_SOURCES={'workers':'14_ledgers/latest_node_state.json',
              'programs':'14_ledgers/research_program_state.json',
              'supply':'14_ledgers/research_development_supply_state.json'}
WORKER_FIELDS=('last_seen','current_task','current_claim_id','current_mode','runtime_pid',
               'canonical_runtime_observed_at','canonical_runtime_freshness_proven','canonical_authoritative')
PUBLIC_STATE_FIELDS=('generated_at','timestamp','status','declared_status','blocker_code','reason',
                     'next_consumer','policy_id','policy_sha256')

def utc_now():return datetime.now(timezone.utc).isoformat()

def trusted_root(root):
    p=Path(root)
    v.require(p.is_absolute() and str(p)==os.path.normpath(str(p)) and p.resolve(strict=True)==p,'ROOT_BINDING')
    return p

def fixed_path(root,relative):
    p=root/relative
    # Roles/relative names are constants, never supplied by a request.
    for part in [p,*p.parents]:
        v.require(not part.is_symlink(),'SOURCE_SYMLINK')
    return p

def unknown(slot,reason,clock=utc_now,diagnostic=None):
    now=clock();data={'reason':reason}
    if diagnostic is not None:data['diagnostic']=diagnostic
    return v.observation(data,source_version=VERSION,source_hash=v.digest(data),source_hash_kind='OBSERVATION',
        observed_at=now,collected_at=now,status='UNKNOWN',reason=reason)

def parse_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:v.require(key not in result,'DUPLICATE_KEY');result[key]=value
        return result
    out=json.loads(raw,object_pairs_hook=unique);v.bounded(out)
    return out

def public_json(slot,raw):
    v.require(type(raw) is dict,'SOURCE_OBJECT')
    if slot=='workers':
        nodes=raw.get('workers',raw);node=nodes.get('local-01') if type(nodes) is dict else None
        v.require(type(node) is dict,'LOCAL_01_MISSING')
        return {'workers':{'local-01':{key:node[key] for key in WORKER_FIELDS if key in node}}}
    out={key:raw[key] for key in PUBLIC_STATE_FIELDS if key in raw}
    if slot=='programs':
        programs=raw.get('programs',[])
        if type(programs) is dict:
            v.require(len(programs)<=32,'PROGRAM_BOUND')
            keyed=[]
            for program_id,entry in programs.items():
                v.require(v.identifier(program_id)==program_id and type(entry) is dict,'PROGRAM_KEY_OR_ENTRY_INVALID')
                v.require('program_id' not in entry or entry['program_id']==program_id,'PROGRAM_KEY_ID_CONFLICT')
                keyed.append({**entry,'program_id':program_id})
            programs=keyed
        v.require(type(programs) is list and len(programs)<=32,'PROGRAM_BOUND')
        out['programs']=[{key:entry[key] for key in ('program_id','status','blocker_code','reason','next_consumer') if key in entry}
                         for entry in programs if type(entry) is dict]
    return out

def read_json_source(root,slot,clock=utc_now):
    v.require(slot in JSON_SOURCES,'SOURCE_ROLE')
    try:
        p=fixed_path(trusted_root(root),JSON_SOURCES[slot])
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as stream:
            before=os.fstat(stream.fileno())
            v.require(stat.S_ISREG(before.st_mode) and before.st_size<=65536,'SOURCE_FILE_BOUND')
            raw=stream.read(65537);after=os.fstat(stream.fileno())
        v.require(len(raw)<=65536 and (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
                  (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'SOURCE_CHANGED')
        data=public_json(slot,parse_json(raw));now=clock()
        return v.observation(data,source_version=VERSION,source_hash=hashlib.sha256(raw).hexdigest(),source_hash_kind='RAW_FILE',
            observed_at=now,collected_at=now,event_at=data.get('generated_at') or data.get('timestamp'))
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        return unknown(slot,'FIXED_JSON_SOURCE_UNAVAILABLE_OR_INVALID',clock)

def file_identity(path):
    s=path.lstat()
    v.require(stat.S_ISREG(s.st_mode) and not path.is_symlink(),'CANONICAL_REGULAR_FILES_REQUIRED')
    return {'device':s.st_dev,'inode':s.st_ino,'size_bytes':s.st_size,'mtime_ns':s.st_mtime_ns,
            'readable':os.access(path,os.R_OK),'writable':os.access(path,os.W_OK)}

def readonly_connection(root):
    """Supported live-WAL mode=ro route only; caller closes dedicated connection.

    Reject writable DB/sidecars/directory for this strict profile, missing sidecars,
    links or unsupported SQLite before any SQL. No permission/chmod/recovery changes.
    OS protection still required: metadata checks cannot prevent a hostile path race
    or prove that the native VFS never attempted O_RDWR before readonly fallback.
    """
    root=trusted_root(root);db=fixed_path(root,'14_ledgers/v8_canonical_core.sqlite3')
    metadata={'database':file_identity(db)}
    v.require(metadata['database']['readable'] and not metadata['database']['writable'] and not os.access(db.parent,os.W_OK),
              'STRICT_READONLY_PROFILE_NOT_PRESENT')
    with db.open('rb') as stream:header=stream.read(100)
    v.require(len(header)==100 and header[:16]==b'SQLite format 3\x00','SQLITE_HEADER_UNKNOWN')
    wal_mode=header[18:20]==b'\x02\x02'
    v.require(wal_mode or header[18:20]==b'\x01\x01','SQLITE_HEADER_MODE_UNKNOWN')
    if wal_mode:
        v.require(sqlite3.sqlite_version_info>=(3,22,0),'READONLY_WAL_VERSION_UNSUPPORTED')
        for role,suffix in [('wal','-wal'),('shm','-shm')]:
            p=Path(str(db)+suffix);metadata[role]=file_identity(p)
            v.require(metadata[role]['readable'] and not metadata[role]['writable'],'READONLY_WAL_SIDECAR_UNAVAILABLE')
    else:
        v.require(not Path(str(db)+'-journal').exists() and not Path(str(db)+'-wal').exists(), 'JOURNAL_RECOVERY_NOT_AUTHORIZED')
    conn=sqlite3.connect(db.as_uri()+'?mode=ro&cache=private',uri=True,timeout=0.2)
    try:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('PRAGMA temp_store=MEMORY')
        v.require(conn.execute('PRAGMA query_only').fetchone()==(1,),'QUERY_ONLY_NOT_OBSERVED')
        return conn,db,metadata,wal_mode
    except BaseException:
        conn.close();raise

def read_canonical_source(root,clock=utc_now):
    conn=None
    try:
        conn,db,before,wal_mode=readonly_connection(root)
        observed=clock()
        out=canonical_headers.read_headers(conn,database_path=str(db),task_ledger=str(db.parent/'tasks.jsonl'),
            result_ledger=str(db.parent/'results.jsonl'),observed_at=observed,collected_at=observed)
        for role,meta in before.items():
            p=db if role=='database' else Path(str(db)+('-wal' if role=='wal' else '-shm'))
            after=file_identity(p)
            v.require((meta['device'],meta['inode'])==(after['device'],after['inode']) and
                      after['readable'] and not after['writable'],'CANONICAL_FILE_IDENTITY_CHANGED')
        now=clock();data=out['data']
        data['readonly_binding']={'uri_policy':'mode_ro_cache_private','sqlite_version':sqlite3.sqlite_version,
            'wal_mode':wal_mode,'file_roles':sorted(before),'source_path_binding_sha256':v.digest({'database_path':str(db)}),
            'consistency':'ONE_SQLITE_READ_TRANSACTION_WITH_COMMIT_WATERMARK','temp_store':'MEMORY',
            'no_immutable_or_nolock_or_copy':True}
        return v.observation(data,source_version=VERSION,source_hash=v.digest(data),source_hash_kind='PROJECTED_HEADERS',
            observed_at=now,collected_at=now,event_at=out['source']['event_at'],coverage_complete=out['source']['coverage_complete'],
            status=out['source']['status'],reason=out['source']['reason'])
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,OverflowError) as exc:
        diagnostic={'error_class':type(exc).__name__}
        if isinstance(exc,ValueError):diagnostic['validation_reason']=v.code(str(exc))
        if isinstance(exc,sqlite3.Error):
            diagnostic.update(sqlite_error_code=getattr(exc,'sqlite_errorcode',None),sqlite_error_name=v.code(getattr(exc,'sqlite_errorname',None)))
        # No raw error string, SQL, private path or database content.
        return unknown('canonical','CANONICAL_READONLY_OPEN_OR_QUERY_UNAVAILABLE',clock,diagnostic)
    finally:
        if conn is not None:conn.close()

def collect(root,*,service_probe=None,report_observation=None,clock=utc_now):
    """Only fixed sources. service_probe is ORIGINAL trusted is-active callback,
    never request data. Optional report DTO must be produced by the original
    qualified getter; absence is explicit, never a regeneration or source guess.
    """
    sources={slot:read_json_source(root,slot,clock) for slot in JSON_SOURCES}
    sources['canonical']=read_canonical_source(root,clock)
    if service_probe is not None:
        states={}
        for unit in v.SERVICES:
            try:states[unit]=service_probe(unit)
            except Exception:states[unit]='UNKNOWN'
        now=clock();sources['services']=v.observation(states,source_version=VERSION,source_hash=v.digest(states),
            source_hash_kind='OBSERVATION',observed_at=now,collected_at=now,event_at=now)
    if report_observation is not None:sources['report_summary']=report_observation
    return sources
