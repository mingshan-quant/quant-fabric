"""Opt-in pure inventory serializers; no files/env/network/execution/approval.

This is an engineering domain, independent of the four research contracts.
Callers supply metadata and an in-memory signer. No source bodies are accepted.
"""
from pathlib import PurePosixPath
import re
import unicodedata
from producer.contract_v1 import ContractError, IDENTIFIER, canonical, sha256, sign, strict_json, utc

PATH = '/api/research/source/inventory'
DOMAIN = 'qf.engineering.inventory.v1'
HEADER = 'x-qf-engineering-envelope'
MAX_DOCUMENT = 50_000
MAX_FILE = 256_000
MAX_SOURCE_BYTES = 2_000_000
MAX_FILES = 63
ROLES = frozenset({'code','template','dependency','startup','test','test_fixture'})
EXTENSIONS = frozenset({'.py','.ps1','.cmd','.bat','.sh','.json','.toml','.yml','.yaml',
    '.ini','.cfg','.md','.txt','.lock','.sql','.js','.html','.css'})
FORBIDDEN = frozenset({'venv','.venv','site-packages','data','logs','log','cache','.cache','__pycache__','.git'})
SENSITIVE_PATH = re.compile(r'(?i)(?:^|[._ -])(?:env|secrets?|credentials?|accounts?|tokens?|private[_-]?keys?|keys?)(?:$|[._ -])')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.+!-]{0,95}\Z')
HASH = re.compile(r'[0-9a-f]{64}\Z')
DOCUMENT_KEYS = frozenset({'schema_version','inventory_kind','source_version','files','entrypoints','runtime_dependencies'})
ENVELOPE_KEYS = frozenset({'schema_version','domain','method','path','producer_id','generated_at','nonce',
                          'inventory_sha256','inventory_bytes','signature'})


def need(ok, reason):
    if not ok: raise ContractError(reason)


def path_name(value):
    need(type(value) is str and 0 < len(value.encode('utf-8')) <= 240 and '\\' not in value
         and not any(ord(c)<32 or c in ':\x7f' for c in value), 'inventory_path')
    p = PurePosixPath(value)
    need(not p.is_absolute() and str(p)==value and all(x not in ('','.','..') for x in value.split('/')),
         'inventory_path')
    need(p.suffix.casefold() in EXTENSIONS and not any(x.casefold() in FORBIDDEN or SENSITIVE_PATH.search(x)
         or x.casefold().endswith(('.pem','.key','.pfx','.db','.sqlite','.sqlite3','.log','.pyc')) for x in p.parts),
         'inventory_forbidden_path')
    reserved = {'CON','PRN','AUX','NUL',*['COM'+str(i) for i in range(1,10)],*['LPT'+str(i) for i in range(1,10)]}
    need(not any(x.endswith(('.',' ')) or x.split('.')[0].upper() in reserved for x in p.parts), 'inventory_path')
    return value


def validate_document(raw):
    value = strict_json(raw,limit=MAX_DOCUMENT)
    need(type(value) is dict and set(value)==DOCUMENT_KEYS and canonical(value)==raw
         and type(value['schema_version']) is int and value['schema_version']==1
         and value['inventory_kind']=='producer_core', 'inventory_document_schema')
    need(type(value['source_version']) is str and VERSION.fullmatch(value['source_version']), 'inventory_version')
    files=value['files']; need(type(files) is list and 0<len(files)<=MAX_FILES,'inventory_file_limit')
    names={}; folded=set(); total=0
    for row in files:
        need(type(row) is dict and set(row)=={'path','role','bytes','sha256','version'},'inventory_file_schema')
        name=path_name(row['path']); norm=unicodedata.normalize('NFC',name).casefold()
        need(name not in names and norm not in folded,'inventory_duplicate_path')
        need(type(row['role']) is str and row['role'] in ROLES and type(row['bytes']) is int
             and 0<=row['bytes']<=MAX_FILE and type(row['sha256']) is str and HASH.fullmatch(row['sha256'])
             and type(row['version']) is str and VERSION.fullmatch(row['version']), 'inventory_file_metadata')
        names[name]=row['role'];folded.add(norm);total+=row['bytes']
    need(total<=MAX_SOURCE_BYTES,'inventory_source_byte_limit')
    entries=value['entrypoints'];need(type(entries) is list and 0<len(entries)<=16,'inventory_entrypoint_limit')
    seen=set();edges=0
    for entry in entries:
        need(type(entry) is dict and set(entry)=={'path','requires'},'inventory_entrypoint_schema')
        name=entry['path'];requires=entry['requires']
        need(type(name) is str and name in names and names[name] in ('code','startup','test') and name not in seen,
             'inventory_entrypoint_binding')
        need(type(requires) is list and len(requires)<=32 and all(type(p) is str and p in names and p!=name for p in requires)
             and len(set(requires))==len(requires),'inventory_dependency_binding')
        seen.add(name);edges+=len(requires)
    need(edges<=128,'inventory_dependency_limit')
    runtime=value['runtime_dependencies'];need(type(runtime) is list and len(runtime)<=16,'inventory_runtime_limit')
    seen=set()
    for item in runtime:
        need(type(item) is dict and set(item)=={'name','version'} and type(item['name']) is str
             and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',item['name'])
             and item['name'].casefold() not in seen and type(item['version']) is str and VERSION.fullmatch(item['version']),
             'inventory_runtime_dependency')
        seen.add(item['name'].casefold())
    return value


def inventory_document(*,source_version,files,entrypoints,runtime_dependencies):
    """Serialize caller-supplied metadata only. Does not inspect the filesystem."""
    raw=canonical({'schema_version':1,'inventory_kind':'producer_core','source_version':source_version,
        'files':files,'entrypoints':entrypoints,'runtime_dependencies':runtime_dependencies})
    validate_document(raw)
    return raw


def inventory_request(raw_document,*,producer_id,generated_at,nonce,signer):
    """Return transport arguments only; does not post/register/read a key file."""
    validate_document(raw_document)
    need(type(producer_id) is str and IDENTIFIER.fullmatch(producer_id),'inventory_producer')
    utc(generated_at)
    need(type(nonce) is str and re.fullmatch(r'[0-9a-f]{32}',nonce),'inventory_nonce')
    envelope=sign({'schema_version':1,'domain':DOMAIN,'method':'POST','path':PATH,
        'producer_id':producer_id,'generated_at':generated_at,'nonce':nonce,
        'inventory_sha256':sha256(raw_document),'inventory_bytes':len(raw_document)},signer)
    need(type(envelope['signature']) is str and re.fullmatch(r'[0-9a-f]{128}',envelope['signature']),
         'inventory_signature_format')
    return {'method':'POST','path':PATH,'headers':{'content-type':'application/json',HEADER:canonical(envelope).decode('utf-8')},
            'body':raw_document}
