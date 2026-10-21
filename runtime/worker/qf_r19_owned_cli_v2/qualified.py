"""Build-facts qualification only: no runtime AST, compile or Source execution."""
import builtins
import hashlib
import json
from pathlib import Path
import stat
import sys
import types
import qf_r19_code_fingerprint as fp
from .contract import need

FACTS_REF = {'basename': 'OWNED_V2_MODULE_BUILD_FACTS.json', 'bytes': 127069, 'sha256': 'a2e08fd256ea2fef16d8c27e06512aaccb61b8294c74c494ea965d45d524e3aa'}
_FP, _FN, _CI = fp, fp.code_fingerprint, fp.compiler_identity
_FN_CODE, _CI_CODE = _FN.__code__, _CI.__code__


def _normal(code, name, depth=0):
    need(type(code) is types.CodeType and depth <= 64, 'BUILD_CODE_GRAPH_BOUND')
    constants = tuple(_normal(v, name, depth+1) if type(v) is types.CodeType else v
                      for v in code.co_consts)
    return code.replace(co_filename='<qf-owned-v2:'+name+'>', co_consts=constants)


def _code(code, name):
    _FN(code)  # Existing finite preflight bounds the graph before cloning it.
    return _FN(_normal(code, name))


def _read(path, size, expected):
    need(path.is_absolute() and path.resolve(strict=True) == path, 'PHYSICAL_BUILD_FACTS')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and
         before.st_size == size and 0 < size <= 1048576, 'BUILD_FACT_SIZE')
    for parent in (path, *path.parents):
        value = parent.lstat()
        need(not stat.S_ISLNK(value.st_mode) and
             not getattr(value, 'st_file_attributes', 0) & 0x400, 'BUILD_FACT_ALIAS')
    identity = lambda v: (v.st_dev, v.st_ino, v.st_mode, v.st_nlink,
                           v.st_size, v.st_mtime_ns, v.st_ctime_ns)
    with path.open('rb') as stream:
        opened = stream.fileno()
        import os
        need(identity(os.fstat(opened)) == identity(before), 'BUILD_FACT_OPEN_CHANGED')
        raw = stream.read(size+1)
        need(identity(os.fstat(opened)) == identity(before) and
             identity(path.lstat()) == identity(before),
             'BUILD_FACT_READ_CHANGED')
    need(len(raw) == size and hashlib.sha256(raw).hexdigest() == expected,
         'BUILD_FACT_HASH')
    return raw


def facts():
    need(type(FACTS_REF) is dict, 'ACTUAL31115_BUILD_FACTS_MISSING')
    need(fp is _FP and fp.code_fingerprint is _FN and fp.compiler_identity is _CI and
         _FN.__code__ is _FN_CODE and _CI.__code__ is _CI_CODE,
         'ORIGINAL_FINGERPRINT_BINDING')
    fp.dependencies()
    ref = FACTS_REF
    value = json.loads(_read(Path(__file__).absolute().parent/ref['basename'],
                            ref['bytes'], ref['sha256']))
    need(value['schema'] == 'r19_owned_leaf_build_facts_v1' and
         value['compiler'] == _CI() and value['compiler']['version'] == [3, 11, 15],
         'ACTUAL_COMPILER_BUILD_FACTS')
    return value


def module(actual):
    """Package/startup is the trust anchor; compare actual bodies to build facts."""
    value = facts()
    need(type(actual) is types.ModuleType and sys.modules.get(actual.__name__) is actual,
         'ACTUAL_MODULE_BINDING')
    module_name = actual.__name__
    if module_name == '__main__' and Path(actual.__file__).name == 'local_worker_client.py':
        module_name = 'local_worker_client'
    row = value['modules'].get(module_name)
    need(type(row) is dict, 'MODULE_NOT_IN_FINITE_BUILD_FACTS')
    _read(Path(actual.__file__).absolute(), row['bytes'], row['sha256'])
    for name, expected in row['functions'].items():
        owner = actual
        parts = name.split('.')
        for part in parts[:-1]:
            owner = vars(owner).get(part)
            need(type(owner) is type, 'ACTUAL_CLASS_BINDING')
        fn = vars(owner).get(parts[-1])
        need(type(fn) is types.FunctionType and fn.__globals__ is vars(actual) and
             fn.__builtins__ is vars(builtins) and fn.__closure__ is None and
             not hasattr(fn, '__wrapped__') and
             _code(fn.__code__, module_name) == expected['code_sha256'] and
             repr(fn.__defaults__) == expected['defaults_repr'] and
             repr(fn.__kwdefaults__) == expected['kwdefaults_repr'], 'ACTUAL_LOADED_CODE')
    return True
