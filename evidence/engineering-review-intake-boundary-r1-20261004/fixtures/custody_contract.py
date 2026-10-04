"""Exact pure interface extraction; synthetic offline tests only."""
import hashlib,json,re
from pathlib import Path,PurePosixPath

REPO = 'aba415319ming/quant-fabric'

REPO_ID = 1400728485

PREFIXES = ('tools/', 'tests/', 'docs/', 'deploy/', 'runtime/', 'evidence/',
            'candidates/g1g2/')

MAX_PATH = 250

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def pin(value, n):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{'+str(n)+'}', value), 'INVALID_PIN')
    return value

def task(value):
    require(isinstance(value, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', value), 'INVALID_TASK')
    return value

def branch(value):
    require(isinstance(value, str) and re.fullmatch('codex/[A-Za-z0-9][A-Za-z0-9_/-]{0,100}', value)
            and '..' not in value and '//' not in value and not value.endswith('/'), 'INVALID_BRANCH')
    return value

def safe_path(value):
    require(isinstance(value, str) and len(value) <= MAX_PATH and '\\' not in value and '\x00' not in value
            and all(32 < ord(c) < 127 for c in value), 'INVALID_PATH')
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value and '..' not in path.parts
            and value.startswith(PREFIXES), 'PATH_OUTSIDE_ENGINEERING_SCOPE')
    require(all(len(part) <= 255 for part in path.parts), 'PATH_COMPONENT_LIMIT')
    require(not any(part.startswith('.') or part.lower() in {'credentials', 'secrets', 'private_keys'}
                    for part in path.parts), 'SECRET_PATH')
    require(not value.lower().endswith(('.pem', '.key', '.env', '.sqlite', '.db', '.log')), 'EXCLUDED_FILE_CLASS')
    return value

def request(doc, allowed, prefixes=()):
    require(isinstance(doc, dict) and doc.get('schema') == 'quant-fabric/github-delivery-request/1', 'REQUEST_SCHEMA')
    require(doc.get('repository') == REPO and type(doc.get('repository_id')) is int and doc['repository_id'] == REPO_ID,
            'REPOSITORY_MISMATCH')
    require(doc.get('scope') == 'engineering_custody_only' and doc.get('production_execution') is False, 'SCOPE_MISMATCH')
    task(doc.get('task_id'))
    source_branch = branch(doc.get('branch'))
    require(all(prefix == 'codex/' for prefix in prefixes), 'INVALID_BRANCH_PREFIX_POLICY')
    require(source_branch in allowed or any(source_branch.startswith(prefix) for prefix in prefixes), 'BRANCH_NOT_ALLOWED')
    pin(doc.get('commit'), 40)
    pin(doc.get('manifest_sha256'), 64)
    safe_path(doc.get('manifest_path'))
    return doc
