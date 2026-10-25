"""Main local finite Root entry candidate. No CLI/server, bot, orders or mounts.
Only READ_RETIRED and PRIVATE_PREPARE, under the original supplied Root guards.
"""
from contextlib import closing as _fr_closing
from datetime import datetime as _fr_datetime, timezone as _fr_timezone
import hashlib as _fr_hashlib
import importlib as _fr_importlib
import json as _fr_json
import os as _fr_os
from pathlib import Path as _fr_Path
import re as _fr_re
import sqlite3 as _fr_sqlite3
import stat as _fr_stat
import sys as _fr_sys

PROJECT_ROOT = _fr_Path('/opt/quant-fabric')
EVENT_ROOT = _fr_Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
SOURCE_COMMIT = 'f5830a8455138c43fc872052f38e6af210b17ec0'
SUPPORT_ROOT = EVENT_ROOT / ('r41-future-reader-support-' + SOURCE_COMMIT)
SUPPORT_MANIFEST_SHA256 = '92ad049da7167b79e52f0e22e6b4ffe187fa5d7fd8d304a8c9045961a4db1b0c'
PRIVATE_ROOT = EVENT_ROOT / 'r41-future-reader-private'
PRODUCER = 'local-01-qfthin'
FILES = frozenset(('executor/__init__.py', 'producer/__init__.py',
    'executor/freqtrade_consumer.py', 'executor/intake_v1.py',
    'executor/native_prepare_profile.py', 'executor/rejected_retention_v1.py',
    'executor/research_result_v1.py', 'executor/source_frozen_parameters.py',
    'producer/contract_v1.py', 'producer/summary_v2.py'))


def _fr_need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def _fr_hash(raw):
    return _fr_hashlib.sha256(raw).hexdigest()


def _fr_require_root():
    _fr_need(_fr_os.geteuid() == 0, 'root_context_required')


def _fr_directory(path):
    row = path.lstat()
    _fr_need(path.is_absolute() and path.resolve(strict=True) == path
        and _fr_stat.S_ISDIR(row.st_mode) and row.st_uid == _fr_os.geteuid()
        and not row.st_mode & 0o022, 'protected_directory_required')
    return path


def _fr_file(path, maximum=None):
    row = path.lstat()
    _fr_need(path.is_absolute() and path.resolve(strict=True) == path
        and _fr_stat.S_ISREG(row.st_mode) and row.st_uid == _fr_os.geteuid()
        and row.st_nlink == 1 and not row.st_mode & 0o022
        and (maximum is None or 0 < row.st_size <= maximum), 'protected_file_required')
    return row


def _fr_read(path, maximum):
    row = _fr_file(path, maximum)
    fd = _fr_os.open(path, _fr_os.O_RDONLY | _fr_os.O_NOFOLLOW)
    try:
        before = _fr_os.fstat(fd)
        _fr_need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)
            == (row.st_dev,row.st_ino,row.st_size,row.st_mtime_ns), 'file_changed_before_read')
        with _fr_os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(maximum+1)
        after = _fr_os.fstat(fd)
        _fr_need(len(raw) == before.st_size and len(raw) <= maximum
            and (before.st_size,before.st_mtime_ns) == (after.st_size,after.st_mtime_ns), 'file_changed')
        return raw
    finally:
        _fr_os.close(fd)


def _fr_pairs(values):
    result = {}
    for key,value in values:
        _fr_need(key not in result, 'duplicate_json_key');result[key] = value
    return result


def _fr_load_support(expected_manifest_sha256):
    _fr_need(expected_manifest_sha256 == SUPPORT_MANIFEST_SHA256, 'manifest_pin_not_authorized')
    root = _fr_directory(SUPPORT_ROOT)
    raw = _fr_read(root/'SUPPORT_MANIFEST.json', 16000)
    _fr_need(_fr_hash(raw) == expected_manifest_sha256, 'manifest_hash_changed')
    manifest = _fr_json.loads(raw, object_pairs_hook=_fr_pairs)
    _fr_need(type(manifest) is dict and type(manifest.get('schema_version')) is int
        and manifest['schema_version'] == 1 and manifest.get('source_commit') == SOURCE_COMMIT
        and manifest.get('kind') == 'ROOT_FUTURE_READER_LIBRARY_SUPPORT_ONLY'
        and type(manifest.get('files')) is dict and set(manifest['files']) == FILES,
        'support_manifest_schema')
    expected_files = FILES | {'SUPPORT_MANIFEST.json'}
    actual_files = set()
    for directory,dirs,files in _fr_os.walk(root, followlinks=False):
        for name in dirs:
            relative = (_fr_Path(directory)/name).relative_to(root).as_posix()
            _fr_need(relative in ('executor','producer'), 'unexpected_support_directory')
            _fr_directory(_fr_Path(directory)/name)
        for name in files:
            relative = (_fr_Path(directory)/name).relative_to(root).as_posix()
            _fr_need(relative in expected_files and relative not in actual_files, 'unexpected_support_file')
            actual_files.add(relative)
    _fr_need(actual_files == expected_files, 'support_files_missing')
    for name,pin in manifest['files'].items():
        _fr_need(type(pin) is dict and set(pin) == {'bytes','sha256'}
            and type(pin['bytes']) is int and 0 < pin['bytes'] <= 256000
            and type(pin['sha256']) is str and _fr_re.fullmatch('[0-9a-f]{64}',pin['sha256']),
            'support_file_pin_schema')
        data = _fr_read(root/name,256000)
        _fr_need(len(data) == pin['bytes'] and _fr_hash(data) == pin['sha256'], 'support_source_hash')
    # Never delete/replace sys.modules. A previously imported old project root
    # is a rejection, not an opportunity to mix or hot-upgrade code.
    def check_modules():
        count = 0
        for name,module in tuple(_fr_sys.modules.items()):
            if name not in ('executor','producer') and not name.startswith(('executor.','producer.')):
                continue
            path = getattr(module,'__file__',None)
            _fr_need(type(path) is str, 'project_module_origin_unknown')
            physical = _fr_Path(path)
            _fr_need(physical.is_relative_to(root), 'old_project_module_already_loaded')
            relative = physical.relative_to(root).as_posix()
            _fr_need(relative in FILES and physical.resolve(strict=True) == physical,
                     'project_module_origin_not_fixed')
            _fr_need(_fr_hash(_fr_read(physical,256000)) == manifest['files'][relative]['sha256'],
                     'loaded_module_source_changed')
            count += 1
        return count
    check_modules()
    old_bytecode = _fr_sys.dont_write_bytecode
    _fr_sys.dont_write_bytecode = True
    inserted = str(root) not in _fr_sys.path
    if inserted:_fr_sys.path.insert(0,str(root))
    try:
        for name in sorted(FILES):
            module = name[:-3].replace('/','.')
            if module.endswith('.__init__'):module = module[:-9]
            _fr_importlib.import_module(module)
        _fr_need(check_modules() == len(FILES), 'module_closure_incomplete')
    finally:
        if inserted:_fr_sys.path.remove(str(root))
        _fr_sys.dont_write_bytecode = old_bytecode
    return {'C':_fr_sys.modules['producer.contract_v1'],
            'I':_fr_sys.modules['executor.intake_v1'],
            'R':_fr_sys.modules['executor.rejected_retention_v1'],
            'Consumer':_fr_sys.modules['executor.freqtrade_consumer'].Consumer}


def _fr_ro(path):
    _fr_file(path)
    connection = _fr_sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=0)
    connection.execute('PRAGMA query_only=ON');connection.execute('PRAGMA trusted_schema=OFF')
    return connection


def _fr_snapshot(package_sha256, modules):
    intake = _fr_directory(PROJECT_ROOT/'14_ledgers/research_intake_v1')
    consumer = _fr_directory(PROJECT_ROOT/'14_ledgers/research_consumer_v1')
    db = consumer/'consumer.sqlite3';_fr_file(db)
    C,R = modules['C'],modules['R']
    # This adapter's directory is required by the reviewed archive reader.
    class ReadonlyIntake:
        directory = intake
        def connect(self):return _fr_ro(intake/'intake.sqlite3')
    with _fr_closing(_fr_sqlite3.connect(db.as_uri()+'?mode=rw',uri=True,timeout=0,
                                       isolation_level=None)) as lock:
        lock.execute('PRAGMA trusted_schema=OFF');lock.execute('BEGIN IMMEDIATE')
        try:
            total = lock.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
            _fr_need(type(total) is int and 0 <= total <= 4096,'run_inventory_bound')
            references = []
            for digest,run,state,prepared,record in lock.execute(
                    'SELECT digest,run_id,status,prepared_at,record FROM runs ORDER BY digest'):
                data = record.encode() if type(record) is str else record
                _fr_need(type(digest) is str and _fr_re.fullmatch('[0-9a-f]{64}',digest)
                    and type(run) is str and _fr_re.fullmatch('dry-[0-9a-f]{32}',run)
                    and type(state) is str and 0 < len(state) <= 64
                    and type(data) is bytes and 0 < len(data) <= 50000, 'run_reference_unknown')
                C.utc(prepared)
                record_value = _fr_json.loads(data, object_pairs_hook=_fr_pairs)
                _fr_need(type(record_value) is dict and record_value.get('run_id') == run
                    and record_value.get('package_sha256') == digest, 'run_record_identity_unknown')
                references.append({'digest':digest,'run_id':run,'status':state,
                    'prepared_at':prepared,'record_sha256':_fr_hash(data)})
            _fr_need(len(references) == total,'run_inventory_changed')
            original_prepared = lock.execute('SELECT prepared_at FROM runs WHERE digest=?',
                                             (package_sha256,)).fetchone()
            with _fr_closing(ReadonlyIntake().connect()) as connection:
                connection.execute('BEGIN')
                row = connection.execute('SELECT * FROM packages WHERE digest=?',(package_sha256,)).fetchone()
                _fr_need(row and row[1] == PRODUCER and row[2] == 'package-'+package_sha256
                    and row[3] in ('VERIFIED','DRYRUN','REJECTED') and row[7] == b''
                    and type(row[4]) is str and len(row[4]) <= 512
                    and type(row[5]) is str and len(row[5]) <= 50000
                    and type(row[6]) is bytes and 0 < len(row[6]) <= 50000,
                    'retired_signed_package_required')
                key = connection.execute('SELECT producer,pubkey,evidence FROM producers WHERE producer=?',
                                         (PRODUCER,)).fetchone()
                _fr_need(key and type(key[1]) is str and _fr_re.fullmatch('[0-9a-f]{64}',key[1])
                    and type(key[2]) is str and _fr_re.fullmatch('[0-9a-f]{64}',key[2]),
                         'registered_producer_required')
                raw = R.read_retired_payload(ReadonlyIntake(),connection,package_sha256)
                event = connection.execute('SELECT event FROM payload_retirements WHERE digest=?',
                                           (package_sha256,)).fetchone()
                _fr_need(event and type(event[0]) is bytes, 'retirement_event_required')
            return {'row':row,'key':key,'raw':raw,'retirement_event_sha256':_fr_hash(event[0]),
                    'original_prepared_at':original_prepared[0] if original_prepared else None,
                    'protected_run_count':total,'protected_set_sha256':_fr_hash(C.canonical(references))}
        finally:lock.rollback()


def _fr_validate(snapshot, modules):
    C,I = modules['C'],modules['I']
    manifest,files = I.unpack(snapshot['raw'])
    _fr_need(C.identity_hash(manifest) == snapshot['row'][0]
        and C.canonical(manifest) == snapshot['row'][6], 'original_manifest_identity')
    # Custody validation at the ORIGINAL generation instant grants no fresh
    # execution eligibility. Current-time admission is checked independently.
    C.validate_manifest(manifest,now=C.utc(manifest['generated_at']))
    C.verify(manifest,snapshot['key'][1]);I.validate_file_bindings(manifest,files)
    # Preserve original verdicts: custody of a signed rejected original is not
    # a new content/strategy acceptance. PRIVATE Consumer rechecks its contract.
    return manifest


def _fr_error(exc):
    value = str(exc)
    return value if _fr_re.fullmatch('[A-Za-z0-9_]{1,100}',value) else type(exc).__name__


def _fr_private_one(path, snapshot, modules, at=None):
    path.mkdir(mode=0o700)
    intake = modules['I'].Intake(path/'intake')
    # Private custody copy only: no new producer authorization or signatures.
    with intake.connect() as connection:
        connection.execute('INSERT INTO producers VALUES(?,?,?)',snapshot['key'])
        connection.execute('INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)',
                           (*snapshot['row'][:7],snapshot['raw']))
    consumer = modules['Consumer'](intake,path/'consumer')
    try:
        record = consumer.prepare(snapshot['row'][0],**({'now':at} if at is not None else {}))
        return {'status':'PREPARED_PRIVATE_ONLY','run_id':record['run_id'],
                'new_entries_allowed_in_private_test':record['new_entries_allowed']}
    except modules['C'].ContractError as exc:
        return {'status':'REJECTED_PRIVATE_ONLY','reason':_fr_error(exc)}


def run(mode, package_sha256, *, expected_manifest_sha256, parent_check,
        identity_check, original_prepared_at=None):
    """Only original Main-supplied Root guards authorize this local entry."""
    _fr_need(mode in ('READ_RETIRED','PRIVATE_PREPARE') and type(mode) is str, 'finite_mode_required')
    _fr_need(type(package_sha256) is str and _fr_re.fullmatch('[0-9a-f]{64}',package_sha256),
             'package_identity_required')
    _fr_need(original_prepared_at is None or (mode == 'PRIVATE_PREPARE'
        and type(original_prepared_at) is str), 'historical_time_scope')
    _fr_require_root()
    _fr_need(callable(parent_check) and callable(identity_check), 'original_root_guards_required')
    parent_result=parent_check();identity_result=identity_check()
    _fr_need(parent_result is True and identity_result is True,'original_root_guard_rejected')
    modules = _fr_load_support(expected_manifest_sha256)
    # No imports/constructors of production Intake/Consumer, no production DDL.
    try:
        snapshot = _fr_snapshot(package_sha256,modules)
    except _fr_sqlite3.OperationalError as error:
        code = getattr(error,'sqlite_errorcode',None)
        if (type(code) is int and code & 0xff in (_fr_sqlite3.SQLITE_BUSY,_fr_sqlite3.SQLITE_LOCKED)):
            raise RuntimeError('future_reader_busy_retry') from None
        raise
    manifest = _fr_validate(snapshot,modules)
    C = modules['C'];capture = _fr_datetime.now(_fr_timezone.utc)
    current_expired = C.utc(manifest['expires_at']) <= capture
    if original_prepared_at is not None:
        _fr_need(snapshot['original_prepared_at'] == original_prepared_at,
                 'historical_time_not_original_production_prepared_at')
        historical = C.utc(original_prepared_at)
        C.validate_manifest(manifest,now=historical)
    else:historical = None
    result = {'schema_version':1,'mode':mode,'at':capture.isoformat(),
        'purpose':'CUSTODY_OR_PRIVATE_CONSUMER_TEST_NOT_FRESH_EXECUTION_QUALIFICATION',
        'source_commit':SOURCE_COMMIT,'source_manifest_sha256':expected_manifest_sha256,
        'single_fixed_source_root':str(SUPPORT_ROOT),'package_sha256':package_sha256,
        'original_receipt_id':snapshot['row'][2],'archive_sha256':_fr_hash(snapshot['raw']),
        'original_status':snapshot['row'][3],
        'archive_bytes':len(snapshot['raw']),'retirement_event_sha256':snapshot['retirement_event_sha256'],
        'producer_public_key_sha256':_fr_hash(bytes.fromhex(snapshot['key'][1])),
        'original_signature_and_files':'VERIFIED','current_expired':current_expired,
        'all_historical_runs_protected':True,'protected_run_count':snapshot['protected_run_count'],
        'protected_set_sha256':snapshot['protected_set_sha256'],
        'production_run_order_selector_service_mutations':0,'live':False}
    if mode == 'READ_RETIRED':return result
    _fr_need(snapshot['row'][3] in ('VERIFIED','DRYRUN'), 'private_prepare_requires_original_verified')
    root = _fr_directory(PRIVATE_ROOT)
    entries = list(root.iterdir())
    _fr_need(len(entries) < 4 and all(p.is_dir() and not p.is_symlink() for p in entries),
             'private_case_budget_or_unknown_entry')
    case = root/package_sha256
    _fr_need(not case.exists() and not case.is_symlink(), 'private_case_exists_reconcile_no_retry')
    space = _fr_os.statvfs(root)
    copies = 2 if historical is not None else 1
    per_copy=len(snapshot['raw'])+sum(pin['bytes']for pin in manifest['files'].values())+500000
    _fr_need(space.f_bavail*space.f_frsize-2*copies*per_copy >= 512*1024**2,
             'private_disk_reserve')
    case.mkdir(mode=0o700)
    result['private_case_path'] = str(case)
    result['current_prepare'] = _fr_private_one(case/'current',snapshot,modules)
    if current_expired:
        _fr_need(result['current_prepare']['status'] == 'REJECTED_PRIVATE_ONLY'
            and result['current_prepare']['reason'] == 'manifest_expired_or_future',
            'expired_original_wrongly_admitted')
    if historical is not None:
        result['historical_prepare'] = _fr_private_one(case/'historical',snapshot,modules,historical)
        result['historical_prepare']['original_production_prepared_at'] = original_prepared_at
        result['historical_prepare']['current_admission_granted'] = False
    else:
        result['historical_prepare'] = {'status':'NOT_REQUESTED_NO_HISTORICAL_TIME_SUBSTITUTION'}
    raw = (C.canonical(result)+b'\n')
    _fr_need(len(raw) <= 12000, 'private_receipt_bound')
    fd = _fr_os.open(case/'RESULT.json',_fr_os.O_WRONLY|_fr_os.O_CREAT|_fr_os.O_EXCL|_fr_os.O_NOFOLLOW,0o600)
    with _fr_os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();_fr_os.fsync(stream.fileno())
    return result
