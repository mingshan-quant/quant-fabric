"""Finite physical-source and loaded-code checks for this private adapter."""
import hashlib
import os
from pathlib import Path
import stat
import types

MAX_SOURCE = 128 * 1024

class SourceRefusal(ValueError):
    pass

def need(condition, code):
    if not condition:
        raise SourceRefusal('typed_engine_r1:' + code)

def read_source(path, expected):
    path = Path(path)
    need(path.is_absolute() and path.resolve(strict=True) == path, 'physical_source')
    for ancestor in (path, *path.parents):
        info = ancestor.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
             'source_reparse')
    shape = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= MAX_SOURCE,
         'source_shape')
    with path.open('rb') as stream:
        need(shape(os.fstat(stream.fileno())) == shape(before), 'source_open_changed')
        raw = stream.read(MAX_SOURCE + 1)
        need(shape(os.fstat(stream.fileno())) == shape(before), 'source_read_changed')
    need(len(raw) == before.st_size and shape(path.lstat()) == shape(before) and
         hashlib.sha256(raw).hexdigest() == expected, 'source_identity')
    return raw

def nested(code, *names):
    for name in names:
        found = [c for c in code.co_consts if isinstance(c, types.CodeType) and c.co_name == name]
        need(len(found) == 1, 'source_member_' + name)
        code = found[0]
    return code

def checked_function(module, expected, name):
    raw = read_source(module.__file__, expected)
    declared = nested(compile(raw, module.__file__, 'exec', dont_inherit=True), name)
    function = getattr(module, name, None)
    need(type(function) is types.FunctionType and function.__globals__ is vars(module) and
         function.__code__ == declared and not function.__closure__, 'loaded_body_' + name)
    return function

def checked_class(module, expected, name):
    raw = read_source(module.__file__, expected)
    declared = nested(compile(raw, module.__file__, 'exec', dont_inherit=True), name)
    klass = getattr(module, name, None)
    need(type(klass) is type and klass.__bases__ == (object,), 'loaded_class_' + name)
    methods = {c.co_name:c for c in declared.co_consts if isinstance(c, types.CodeType)}
    need(set(vars(klass)) == set(methods) | {'__module__','__doc__','__dict__','__weakref__'},
         'loaded_class_members_' + name)
    for key, code in methods.items():
        fn = vars(klass)[key]
        need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and
             fn.__code__ == code and not fn.__closure__, 'loaded_class_body_' + key)
    return klass

def checked_method(module, expected, klass_name, name, *, decorated=False):
    raw = read_source(module.__file__, expected)
    code = nested(compile(raw, module.__file__, 'exec', dont_inherit=True), klass_name, name)
    fn = getattr(getattr(module, klass_name), name)
    if decorated:
        fn = getattr(fn, '__wrapped__', None)
    need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and
         fn.__code__ == code and not fn.__closure__, 'loaded_method_' + name)
    return fn
