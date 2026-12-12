"""Runtime-only credential loading. Returned values must never enter receipts."""
import json
import os
from pathlib import Path
import re
import shlex
import stat

NAMES = {
    'key': ('FREQTRADE__EXCHANGE__KEY', 'BINANCE_API_KEY', 'BINANCE_KEY'),
    'secret': ('FREQTRADE__EXCHANGE__SECRET', 'BINANCE_API_SECRET', 'BINANCE_SECRET'),
}


def parse(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 16384:
        raise ValueError('live_credential_size')
    text = raw.decode('utf-8')
    values = {}
    if text.lstrip().startswith('{'):
        def unique(rows):
            d = {}
            for k,v in rows:
                if k in d:
                    raise ValueError('live_credential_duplicate')
                d[k] = v
            return d
        obj = json.loads(text, object_pairs_hook=unique)
        if set(obj) == {'exchange'} and type(obj['exchange']) is dict:
            obj = obj['exchange']
        if set(obj) == {'api_key','secret'}:
            obj = {'key':obj['api_key'],'secret':obj['secret']}
        if set(obj) != {'key','secret'}:
            raise ValueError('live_credential_fields')
        values = obj
    else:
        assignments = {}
        allowed = {n for names in NAMES.values() for n in names}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:].lstrip()
            name, sep, value = line.partition('=')
            name = name.strip()
            if not sep or not re.fullmatch(r'[A-Z_][A-Z0-9_]*',name):
                raise ValueError('live_credential_assignment')
            if name not in allowed:
                continue
            tokens = shlex.split(value, comments=True, posix=True)
            if len(tokens) != 1 or name in assignments:
                raise ValueError('live_credential_duplicate_or_nonliteral')
            assignments[name] = tokens[0]
        for field,names in NAMES.items():
            matches = [assignments[n] for n in names if n in assignments]
            if not matches or any(v != matches[0] for v in matches):
                raise ValueError('live_credential_missing_or_conflicting')
            values[field] = matches[0]
    if any(type(v) is not str or not 1 <= len(v) <= 4096 or not v.isascii()
           or any(c.isspace() for c in v) or '$' in v or '\x00' in v for v in values.values()):
        raise ValueError('live_credential_literal_required')
    return values


def identity(info):
    # Preserve exact nanoseconds without exceeding RFC8785's safe integers.
    return {k:(str(getattr(info,'st_'+k))if k.endswith('_ns')else getattr(info,'st_'+k))
            for k in('dev','ino','size','mtime_ns','ctime_ns')}


def open_protected(path,expected_identity=None):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError('live_credential_physical_path')
    for parent in path.parents:
        s = parent.stat()
        if s.st_uid != 0 or s.st_mode & 0o022:
            raise ValueError('live_credential_parent_permissions')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        if (not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or stat.S_IMODE(s.st_mode) != 0o600
                or s.st_nlink != 1 or not 0 < s.st_size <= 16384):
            raise ValueError('live_credential_permissions')
        if expected_identity is not None and identity(s)!=expected_identity:
            raise ValueError('live_credential_changed_requires_rebind')
        return fd
    except BaseException:
        os.close(fd)
        raise


def load_protected(path,expected_identity=None):
    fd = open_protected(path,expected_identity)
    try:
        before = os.fstat(fd)
        raw = os.read(fd,16385)
        after = os.fstat(fd)
        fields = ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns')
        if len(raw) != before.st_size or any(getattr(before,k) != getattr(after,k) for k in fields):
            raise ValueError('live_credential_changed')
        return parse(raw)
    finally:
        os.close(fd)


def metadata(path):
    """No secret, prefix, length or secret-derived hash is returned."""
    fd = open_protected(path)
    try:
        value = parse(os.read(fd,16385))
        return {'protected_path':str(path), 'key_present':bool(value['key']),
                'secret_present':bool(value['secret']), 'values_returned':False}
    finally:
        os.close(fd)


def protect_logging(values):
    """Apply only inside the funded Freqtrade process before loading its config."""
    import logging
    originals=tuple(values.values())
    def clean(text):
        text=str(text)
        for secret in originals:text=text.replace(secret,'[REDACTED]')
        return re.sub(r'https?://[^\s\"\']*[?&](?:signature|apiKey)=[^\s\"\']*','[SIGNED_REQUEST_REDACTED]',text,flags=re.I)
    factory=logging.getLogRecordFactory()
    def record(*args,**kwargs):
        item=factory(*args,**kwargs)
        item.msg=clean(item.getMessage());item.args=()
        if item.exc_info:
            # Rich/custom handlers may render exc_info without Formatter.
            error=RuntimeError(clean(type(item.exc_info[1]).__name__+': '+str(item.exc_info[1])))
            item.exc_info=(type(error),error,None);item.exc_text=None
        return item
    logging.setLogRecordFactory(record)
    original=logging.Formatter.formatException
    logging.Formatter.formatException=lambda self,info:clean(original(self,info))
    import sys
    sys.excepthook=lambda kind,error,tb:sys.stderr.write(clean(kind.__name__+': '+str(error))+'\n')
