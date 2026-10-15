_SPEC_ID = 'a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223'
_SPEC = {'schema': 'quant-fabric/report-closure-first-migration/1', 'scope': 'REPORT_NATIVE_STATE_LINK_REPAIR_ONLY', 'task_id': 'report-native-binding-state-link-20261015-r3', 'old': {'operating_report.py': {'sha256': '9a45180d7c0cb4467eaae57fd35a717167eb044f1e147802637a456d52b07ee7', 'size_bytes': 135732}, 'reporting_dimensions.py': {'sha256': '819d62f64c5fb29bc0b483135bd725e6f60282cbdff9db3e8aec52e2300f91d4', 'size_bytes': 42065}, 'reporting_evidence.py': {'sha256': '38635bd3b4bc2e57379c2dcece1e68e2972c6072eb9da094473a6d157a8b6a71', 'size_bytes': 33709}, 'reporting_front.py': {'sha256': '59c50a22cb76da3a04112d192effcc985018e63a70a4becc1f25f60d84568b4b', 'size_bytes': 14283}, 'reporting_snapshot.py': {'sha256': '4e919fb084ae3d1c410a02c45121c0f0f33ed6cc584674c1725a542fba1da130', 'size_bytes': 85019}}, 'new': {'operating_report.py': {'sha256': '735f1f1b365d33374b8eb8e919a5dc400a9d8e37d9e78a44f2c8d641b1cc46fc', 'size_bytes': 146493}, 'reporting_dimensions.py': {'sha256': '819d62f64c5fb29bc0b483135bd725e6f60282cbdff9db3e8aec52e2300f91d4', 'size_bytes': 42065}, 'reporting_evidence.py': {'sha256': '38635bd3b4bc2e57379c2dcece1e68e2972c6072eb9da094473a6d157a8b6a71', 'size_bytes': 33709}, 'reporting_front.py': {'sha256': '59c50a22cb76da3a04112d192effcc985018e63a70a4becc1f25f60d84568b4b', 'size_bytes': 14283}, 'reporting_snapshot.py': {'sha256': '4e919fb084ae3d1c410a02c45121c0f0f33ed6cc584674c1725a542fba1da130', 'size_bytes': 85019}}}
"""Embedded at the original operating_report.py entry; stdlib only before pinning."""
import fcntl as _fcntl
import hashlib as _hashlib
import json as _json
import os as _os
from pathlib import Path as _Path
import stat as _stat
import sys as _sys
import types as _types
import time as _time


def _checked_read(path, pin):
    if path.resolve(strict=True) != path or not _stat.S_ISREG(path.lstat().st_mode):
        raise RuntimeError('REPORT_CLOSURE_FILE_IDENTITY')
    with path.open('rb') as stream:
        raw = stream.read(1024*1024+1)
    if len(raw) != pin['size_bytes'] or _hashlib.sha256(raw).hexdigest() != pin['sha256']:
        raise RuntimeError('REPORT_CLOSURE_PIN_DRIFT')
    return raw


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            raise RuntimeError('REPORT_CLOSURE_DUPLICATE_KEY')
        result[key] = value
    return result


def _load_closure():
    # __file__ is captured before dispatch; no reporting module has been imported here.
    entry = _Path(__file__).absolute()
    if entry.resolve(strict=True) != entry:
        raise RuntimeError('REPORT_CLOSURE_ENTRY_ALIAS')
    control = entry.parent / '.qf-report-closure' / _SPEC_ID
    lock = control.parent / 'entry.lock'
    if lock.resolve(strict=True) != lock or not _stat.S_ISREG(lock.lstat().st_mode):
        raise RuntimeError('REPORT_CLOSURE_LOCK_IDENTITY')
    live_identity = (entry.parent.stat().st_dev, entry.parent.stat().st_ino)
    descriptor = _os.open(lock, _os.O_RDONLY | _os.O_NOFOLLOW)
    with _os.fdopen(descriptor, 'rb') as guard:
        def check_lock_inode():
            opened, named = _os.fstat(guard.fileno()), lock.lstat()
            current = entry.parent.stat()
            if (not _stat.S_ISREG(named.st_mode) or lock.resolve(strict=True) != lock or
                (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino) or
                opened.st_nlink != 1 or (current.st_dev,current.st_ino) != live_identity):
                raise RuntimeError('REPORT_CLOSURE_TARGET_LOCK_CHANGED')
        check_lock_inode()
        deadline = _time.monotonic() + 5.0
        while True:
            try:
                _fcntl.flock(guard, _fcntl.LOCK_SH | _fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if _time.monotonic() >= deadline:
                    raise RuntimeError('REPORT_CLOSURE_LOAD_LOCK_TIMEOUT')
                _time.sleep(.02)
        check_lock_inode()
        descriptor_path = control / 'descriptor.json'
        if descriptor_path.resolve(strict=True) != descriptor_path or descriptor_path.stat().st_size > 16384:
            raise RuntimeError('REPORT_CLOSURE_DESCRIPTOR_BOUND')
        descriptor_record = _json.loads(descriptor_path.read_bytes(), object_pairs_hook=_pairs)
        opened = _os.fstat(guard.fileno())
        expected_target = {'entry':'operating_report.py','live_directory_device':live_identity[0],
            'live_directory_inode':live_identity[1],'lock_device':opened.st_dev,'lock_inode':opened.st_ino}
        if (descriptor_record.get('spec_id') != _SPEC_ID or descriptor_record.get('spec') != _SPEC or
            descriptor_record.get('target_lock_identity') != expected_target):
            raise RuntimeError('REPORT_CLOSURE_TARGET_LOCK_BINDING')
        pointer = control / 'active.json'
        if pointer.resolve(strict=True) != pointer or pointer.stat().st_size > 4096:
            raise RuntimeError('REPORT_CLOSURE_POINTER_BOUND')
        active = _json.loads(pointer.read_bytes(), object_pairs_hook=_pairs)
        if (set(active) != {'schema','spec_id','generation'} or
            active['schema'] != 'quant-fabric/report-closure-pointer/1' or
            active['spec_id'] != _SPEC_ID or active['generation'] not in ('old','new')):
            raise RuntimeError('REPORT_CLOSURE_POINTER_IDENTITY')
        generation = active['generation']
        slot = control / 'generations' / generation
        pins = {name:pin for name,pin in _SPEC[generation].items() if pin is not None}
        # Read and verify the entire closure before executing even the snapshot module.
        bodies = {name:_checked_read(slot/name,pin) for name,pin in pins.items()}
        check_lock_inode()
        ordered = ('reporting_snapshot.py','reporting_dimensions.py','reporting_evidence.py','reporting_front.py','operating_report.py')
        for name in ordered:
            if name not in bodies:
                continue
            key = name[:-3]
            old = _sys.modules.get(key)
            # Import-as-module placeholder is replaced once. Any previously loaded
            # reporting dependency must have been captured by this exact closure.
            if old is not None and not (key == 'operating_report' and old is _sys.modules.get(__name__)):
                if (getattr(old,'__file__',None) != str(slot/name) or
                    getattr(old,'_QF_CLOSURE_CAPTURED_SHA',None) != pins[name]['sha256']):
                    raise RuntimeError('REPORT_CLOSURE_CACHED_MODULE_CONFLICT')
                continue
            module = _types.ModuleType(key)
            module.__file__ = str(slot/name)
            module.__package__ = ''
            _sys.modules[key] = module
            try:
                exec(compile(bodies[name],str(slot/name),'exec'),module.__dict__)
            except BaseException:
                _sys.modules.pop(key,None)
                raise
            module._QF_CLOSURE_CAPTURED_SHA = pins[name]['sha256']
        loaded = _sys.modules['operating_report']
        identity = {'spec_id':_SPEC_ID,'generation':generation,
            'files':pins,'source_paths':{name:str(slot/name) for name in pins},
            'semantics':'VERIFIED_BYTES_CAPTURED_BEFORE_EXECUTION_NOT_NEW_ACCEPTANCE'}
        loaded._QF_REPORT_CLOSURE_IDENTITY = identity
        return loaded, identity


_run_as_main = __name__ == '__main__'
_loaded, _identity = _load_closure()
if _run_as_main:
    if _sys.argv[1:] == ['--closure-identity']:
        print(_json.dumps(_identity,sort_keys=True))
    else:
        # Preserve the original argparse API and exit semantics. The module set
        # stays captured after the shared load lock is released; business code runs
        # outside this lock, so publishing never waits for a delivery transport.
        _sys.exit(_loaded.main())
else:
    globals().update(_loaded.__dict__)
