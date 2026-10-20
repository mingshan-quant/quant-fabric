"""V2 bounded CodeType facts, with full preflight and streaming unordered hashes.

No AST, compile, code loading, user callbacks or nested payload-key buffers.
The caller must still qualify this Source in the original release closure.
"""
import hashlib
import importlib.util
import struct
import sys
import types

_FIELDS = ('co_argcount', 'co_posonlyargcount', 'co_kwonlyargcount', 'co_nlocals',
           'co_stacksize', 'co_flags', 'co_code', 'co_consts', 'co_names',
           'co_varnames', 'co_filename', 'co_name', 'co_qualname', 'co_firstlineno',
           'co_linetable', 'co_exceptiontable', 'co_freevars', 'co_cellvars')
_SYS = sys
_TYPES = types
_HASHLIB = hashlib
_STRUCT = struct
_UTIL = importlib.util
_SHA256 = hashlib.sha256
_PACK = struct.pack


def dependencies():
    # Bind the actual callback providers, not merely a source-equal caller.
    if not (sys is _SYS and types is _TYPES and hashlib is _HASHLIB
            and struct is _STRUCT and importlib.util is _UTIL
            and type(sys) is types.ModuleType and sys.modules.get('sys') is sys
            and sys.modules.get('types') is types
            and sys.modules.get('hashlib') is hashlib
            and sys.modules.get('struct') is struct
            and sys.modules.get('importlib.util') is importlib.util
            and hashlib.sha256 is _SHA256 and struct.pack is _PACK
            and type(_SHA256) is types.BuiltinFunctionType
            and _SHA256.__module__ == '_hashlib' and _SHA256.__name__ == 'openssl_sha256'
            and sys.modules.get('_hashlib') is _SHA256.__self__
            and vars(_SHA256.__self__).get('openssl_sha256') is _SHA256
            and type(_PACK) is types.BuiltinFunctionType
            and _PACK.__module__ == '_struct' and _PACK.__name__ == 'pack'
            and sys.modules.get('_struct') is _PACK.__self__
            and vars(_PACK.__self__).get('pack') is _PACK
            and _FIELDS == ('co_argcount', 'co_posonlyargcount', 'co_kwonlyargcount', 'co_nlocals',
                            'co_stacksize', 'co_flags', 'co_code', 'co_consts', 'co_names',
                            'co_varnames', 'co_filename', 'co_name', 'co_qualname', 'co_firstlineno',
                            'co_linetable', 'co_exceptiontable', 'co_freevars', 'co_cellvars')
            and all(type(fn) is types.FunctionType and fn.__globals__ is globals()
                    and globals().get(name) is fn and fn.__code__ is code
                    for name, fn, code in _HELPERS)):
        raise ValueError('r19_fingerprint_dependency_binding_changed')


def compiler_identity():
    dependencies()
    return {'implementation': sys.implementation.name,
            'version': list(sys.version_info[:3]),
            'cache_tag': sys.implementation.cache_tag,
            'magic_number': importlib.util.MAGIC_NUMBER.hex(),
            'optimize': sys.flags.optimize,
            'fingerprint_schema': 'cpython311_finite_exact_code_graph_v2'}


def _finite(value):
    if not (-1.7976931348623157e308 <= value <= 1.7976931348623157e308):
        raise ValueError('r19_nonfinite_code_constant_refused')


def _preflight(value, depth, budget, unordered=False):
    """Charge the complete graph before any encoded payload or child hash list.

    Shared references are charged at every logical occurrence. A deeply shared
    graph therefore cannot reuse a small byte allowance at each nesting level.
    """
    budget[0] -= 1
    budget[1] -= 9
    if depth > 64 or budget[0] < 0 or budget[1] < 0:
        raise ValueError('r19_code_item_depth_or_byte_bound')
    kind = type(value)
    if value is None or value is Ellipsis:
        return
    if kind is bool:
        budget[1] -= 1
    elif kind is int:
        bits = value.bit_length()
        if bits > 65536:
            raise ValueError('r19_integer_bound')
        budget[1] -= (bits * 30103) // 100000 + 3
    elif kind is float:
        _finite(value)
        budget[1] -= 8
    elif kind is complex:
        _finite(value.real)
        _finite(value.imag)
        budget[1] -= 16
    elif kind is str:
        # len() first rejects giant ASCII without allocating UTF-8. Counting
        # codepoints also bounds non-ASCII/surrogatepass before encode occurs.
        if len(value) > budget[1]:
            raise ValueError('r19_code_byte_bound')
        size = 0
        for character in value:
            ordinal = ord(character)
            size += 1 if ordinal < 128 else 2 if ordinal < 2048 else 3 if ordinal < 65536 else 4
            if size > budget[1]:
                raise ValueError('r19_code_byte_bound')
        budget[1] -= size
    elif kind is bytes:
        budget[1] -= len(value)
    elif kind is tuple or kind is frozenset:
        if len(value) > (256 if kind is frozenset else 65536):
            raise ValueError('r19_unordered_member_or_tuple_bound')
        budget[1] -= len(str(len(value)))
        for child in value:
            _preflight(child, depth + 1, budget, unordered or kind is frozenset)
            if kind is frozenset:
                budget[1] -= 41  # framed 32-byte child digest
    elif kind is types.CodeType and not unordered:
        budget[1] -= 2
        for name in _FIELDS:
            budget[1] -= 9 + len(name)
            _preflight(getattr(value, name), depth + 1, budget)
    else:
        raise ValueError('r19_unsupported_code_constant')
    if budget[1] < 0:
        raise ValueError('r19_code_byte_bound')


def _emit(value, digest):
    """Stream into a hash; no encoded tuple/frozenset payload is retained."""
    def blob(tag, raw):
        digest.update(tag)
        digest.update(len(raw).to_bytes(8, 'big'))
        digest.update(raw)

    kind = type(value)
    if value is None:
        blob(b'N', b'')
    elif value is Ellipsis:
        blob(b'E', b'')
    elif kind is bool:
        blob(b'B', b'1' if value else b'0')
    elif kind is int:
        blob(b'I', str(value).encode('ascii'))
    elif kind is float:
        blob(b'F', _PACK('>d', value))
    elif kind is complex:
        blob(b'J', _PACK('>dd', value.real, value.imag))
    elif kind is str:
        blob(b'S', value.encode('utf-8', 'surrogatepass'))
    elif kind is bytes:
        blob(b'Y', value)
    elif kind is tuple:
        blob(b'T', str(len(value)).encode('ascii'))
        for child in value:
            _emit(child, digest)
    elif kind is frozenset:
        # At most 256 fixed-size child digests; nesting never copies strings.
        children = []
        for child in value:
            child_hash = _SHA256()
            _emit(child, child_hash)
            children.append(child_hash.digest())
        blob(b'R', str(len(children)).encode('ascii'))
        for child_hash in sorted(children):
            blob(b'r', child_hash)
    elif kind is types.CodeType:
        blob(b'C', str(len(_FIELDS)).encode('ascii'))
        for name in _FIELDS:
            blob(b'K', name.encode('ascii'))
            _emit(getattr(value, name), digest)
    else:
        raise ValueError('r19_unsupported_code_constant')


def code_fingerprint(code):
    dependencies()
    if type(code) is not types.CodeType:
        raise ValueError('r19_exact_CodeType_required')
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 11):
        raise ValueError('r19_cpython311_required')
    _preflight(code, 0, [65536, 2097152])
    digest = _SHA256()
    _emit(code, digest)
    return digest.hexdigest()


# Only references created by this qualified module at load, checked on every
# use. The original release loader still checks every named function's body.
_HELPERS = tuple((name, globals()[name], globals()[name].__code__)
                 for name in ('compiler_identity', '_finite', '_preflight',
                              '_emit', 'code_fingerprint'))
