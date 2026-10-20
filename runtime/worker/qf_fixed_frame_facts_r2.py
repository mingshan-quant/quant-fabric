"""Fixed diagnostic only; facts compiled at build. No runtime Source execution.

Original qualified release must pin this module, fingerprint helper and facts.
No task, RPC, grant, retry, model call, ledger write or adoption is introduced.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import CodeType, ModuleType, TracebackType
import qf_r19_code_fingerprint as fp

ROOT = Path(__file__).absolute().parent
FACTS_SHA = '2a7b0dc1c3449759ae5550585f1ed242cd0f7befb9d2b061b7e045be9a5ed607'
FP_SHA = 'b8ad83b50819d44b07b551f85c367ef41f1ecedae96afbb40695a480a048df58'
_FP, _FN, _CI = fp, fp.code_fingerprint, fp.compiler_identity
_FN_CODE, _CI_CODE = _FN.__code__, _CI.__code__
MAX_TRACE, MAX_OUTPUT = 64, 8
CLASSES = {kind: kind.__name__ for kind in (ValueError, OSError, PermissionError,
           FileNotFoundError, ImportError, AttributeError, TypeError)}


def _bound():
    if not (type(fp) is ModuleType and fp is _FP
            and sys.modules.get('qf_r19_code_fingerprint') is fp
            and fp.code_fingerprint is _FN and fp.compiler_identity is _CI
            and _FN.__globals__ is vars(fp) and _CI.__globals__ is vars(fp)
            and _FN.__code__ is _FN_CODE and _CI.__code__ is _CI_CODE):
        raise ValueError('FIXED_CALLBACK_BINDING')
    fp.dependencies()


def _hash_file(path, size, expected):
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('FIXED_PHYSICAL_SOURCE')
    before = path.stat()
    if not (stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and before.st_size == size):
        raise ValueError('FIXED_SOURCE_SIZE')
    digest = hashlib.sha256()
    seen = 0
    with path.open('rb') as stream:
        while True:
            raw = stream.read(min(65536, size - seen + 1))
            if not raw:
                break
            seen += len(raw)
            if seen > size:
                raise ValueError('FIXED_SOURCE_GROWTH')
            digest.update(raw)
    after = path.stat()
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                              value.st_mtime_ns, value.st_ctime_ns)
    if identity(before) != identity(after) or seen != size or digest.hexdigest() != expected:
        raise ValueError('FIXED_SOURCE_HASH_OR_CAS')


def _pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError('FIXED_DUPLICATE_FACT')
        result[key] = value
    return result


def _facts(root):
    _bound()
    _hash_file(root / 'qf_r19_code_fingerprint.py', 7797, FP_SHA)
    path = root / 'fixed_frame_facts.json'
    raw = _read_facts(path)
    value = json.loads(raw, object_pairs_hook=_pairs)
    if not (value['schema'] == 'r19_build_fixed_frame_facts_v2'
            and value['compiler'] == _CI()
            and 1 <= len(value['sources']) <= 32):
        raise ValueError('FIXED_FACT_SCHEMA_OR_COMPILER')
    return value


def _read_facts(path):
    # One original handle, bounded allocation, exact body hash. An atomic
    # replacement between lstat/open or read/path recheck is a held diagnostic.
    for parent in (path, *path.parents):
        value = parent.lstat()
        if stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & 0x400:
            raise ValueError('FIXED_FACT_PHYSICAL')
    before = path.lstat()
    if not (stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= 1024 * 1024):
        raise ValueError('FIXED_FACT_BYTE_BOUND')
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                              value.st_mtime_ns, value.st_ctime_ns)
    flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        if identity(before) != identity(os.fstat(stream.fileno())):
            raise ValueError('FIXED_FACT_OPEN_CAS')
        raw = stream.read(before.st_size + 1)
        if (len(raw) != before.st_size
                or identity(before) != identity(os.fstat(stream.fileno()))
                or identity(before) != identity(path.lstat())
                or hashlib.sha256(raw).hexdigest() != FACTS_SHA):
            raise ValueError('FIXED_FACT_READ_CAS')
    return raw


def _normal(code, virtual, depth=0, count=None):
    if count is None:
        count = [0]
    count[0] += 1
    if depth > 64 or count[0] > 2048:
        raise ValueError('FIXED_CODE_NODE_BOUND')
    constants = tuple(_normal(item, virtual, depth + 1, count)
                      if type(item) is CodeType else item for item in code.co_consts)
    return code.replace(co_filename=virtual, co_consts=constants)


def _digest(code, module_name):
    _bound()
    # Existing V2 full-graph budget precedes even bounded CodeType clones.
    # It hashes once too; this measurable cost avoids a new fingerprint API.
    _FN(code)
    return _FN(_normal(code, '<qf-fixed:' + module_name + '>'))


def _snapshot(error, root):
    kind = CLASSES.get(type(error), 'UNCLASSIFIED')
    output = {'schema': 'r19_fixed_Source_frames_v2', 'status': 'HELD', 'frames': [],
              'exception_class': kind, 'raw_error_exported': False,
              'locals_or_args_read': False, 'runtime_Source_compile_or_execute': False,
              'permission_or_retry_issued': False}
    try:
        facts, checked, frames, walked, gaps = _facts(root), set(), [], 0, 0
        trace = BaseException.__traceback__.__get__(error)
        while type(trace) is TracebackType:
            walked += 1
            if walked > MAX_TRACE:
                raise ValueError('FIXED_TRACE_BOUND')
            frame, line = trace.tb_frame, trace.tb_lineno
            namespace = frame.f_globals
            actual_name = namespace.get('__name__')
            source_name = actual_name
            if actual_name == '__main__':
                source_name = ('local_worker_client' if namespace.get('__file__')
                               == str(root / 'local_worker_client.py') else None)
            module = sys.modules.get(actual_name) if type(actual_name) is str else None
            row = facts['sources'].get(source_name) if type(source_name) is str else None
            if row is not None and type(module) is ModuleType and namespace is vars(module):
                path = root / row['path']
                if namespace.get('__file__') != str(path) or frame.f_code.co_filename != str(path):
                    raise ValueError('FIXED_ACTUAL_SOURCE_PATH')
                if source_name not in checked:
                    _hash_file(path, row['bytes'], row['sha256'])
                    checked.add(source_name)
                digest = _digest(frame.f_code, source_name)
                member = row['frames'].get(digest)
                if member is not None and member['first'] <= line <= member['last']:
                    frames.append({'Source': row['path'], 'function': member['function'],
                                   'line': line, 'type': kind})
                    if len(frames) > MAX_OUTPUT:
                        del frames[0]
                else:
                    gaps += 1
            else:
                gaps += 1
            trace = trace.tb_next
        output.update(status='MATCHED' if frames else 'NO_FIXED_SOURCE_FRAME', frames=frames,
                      omitted_or_unmatched_frames=gaps, complete_trace_walk=True)
    except BaseException:
        output.update(frames=[], complete_trace_walk=False)
    return output


def project(error):
    return _snapshot(error, ROOT)
