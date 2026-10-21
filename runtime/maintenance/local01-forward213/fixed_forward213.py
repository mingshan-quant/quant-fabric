"""One approved local-01 forward213; Source candidate, not a remote executor.

Fixed final213 tuple; a real signed Main scope is required. No Task, service, key, credential,
research state, lease, outbox, rollback, arbitrary argv or general path actions.
"""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import stat
import sys
import zipfile

FINAL_TARGET = {
    'version':'1.1.23.213',
    'zip_name':'local-worker-client_windows_v1.1.23.213.zip',
    'zip_bytes':3293886,
    'zip_sha256':'426293c741dab66a5615186ad222075edc4fae9882553a1a9939ccf2519263b8',
    'manifest_bytes':111957,
    'manifest_sha256':'a45897e718b064b0f4f3e4fc62e331e6d602c95e946c216008685f3fc7a10e2d',
    'source_sha256':'1bf0c33fcbca1e3503efcaff168e115078689a64dc0a66227a908c3e4b2b35ae',
    'manifest_identity_sha256':'8f76ab6eb4250c420ba95d9677004177db115ef90c6fefee87f18e2d61ba6ce5',
    'members':378,
}
MAIN_REF_PATH = 'MAIN_LOCAL01_FORWARD213_MAINTENANCE_APPROVAL_R1.json'
SCHEMA = 'local01_fixed_forward213_signed_file_maintenance_v1'
NAMESPACE = 'qf-local01-pointer-forward213-v1'
PRINCIPAL = 'cloud-hub-01'
ROOT_PUBLIC_KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINoPyEoXohhNIsQVET1jfZssCfM75j5PrUSD90Tk9DdT'
ROOT_KEY_FINGERPRINT = 'SHA256:76NCOFuOPqyu/5wpdmao9AIbGXVwtTr1qk3WFI5x5HQ'
PROGRAMS = frozenset(('fixed_forward213.py','windows_io.py','lifecycle.original.py'))
LIFECYCLE_SHA = '2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe'
TARGET_FIELDS = frozenset(('version','zip_name','zip_bytes','zip_sha256',
    'manifest_bytes','manifest_sha256','source_sha256','manifest_identity_sha256','members'))
FIELDS = frozenset(('schema','node','action','action_id','issued_utc','expires_utc',
    'nonce','Main_ref','current_pointer','target','program_pins','known_worker_pid',
    'known_worker_observed_utc','source_bundle','bootstrap_sha256'))


class Held(ValueError):
    pass


def need(value, code):
    if not value:
        raise Held(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()


def decode(raw, cap):
    need(type(raw) is bytes and 0 < len(raw) <= cap,'PUBLIC_OBJECT_BOUND')
    def unique(rows):
        out = {}
        for key,value in rows:
            need(key not in out,'DUPLICATE_KEY');out[key] = value
        return out
    return json.loads(raw,object_pairs_hook=unique,
        parse_constant=lambda _:need(False,'NONFINITE'))


def stamp(value):
    need(type(value) is str and value.endswith('Z'),'ACTUAL_UTC_REQUIRED')
    dt = datetime.fromisoformat(value[:-1]+'+00:00')
    need(dt.utcoffset().total_seconds() == 0,'ACTUAL_UTC_REQUIRED')
    return dt


def authority(raw, now, main_raw=None):
    need(type(main_raw) is bytes,'SIGNED_MAIN_SCOPE_MISSING')
    p = decode(raw,8192)
    need(type(p) is dict and set(p) == FIELDS,'FIXED_PAYLOAD_FIELDS')
    need((p['schema'],p['node'],p['action']) ==
         (SCHEMA,'local-01','forward213'),'FIXED_ONE_ACTION')
    need(type(p['action_id']) is str and re.fullmatch('local01-forward213-[a-z0-9-]{1,64}',p['action_id']),
         'FIXED_ACTION_ID')
    need(type(p['nonce']) is str and re.fullmatch('[0-9a-f]{32}',p['nonce']),'SINGLE_NONCE')
    start,end = stamp(p['issued_utc']),stamp(p['expires_utc'])
    need(start <= now < end and 0 < (end-start).total_seconds() <= 600,'EXPIRED_OR_FUTURE')
    ref = p['Main_ref']
    need(type(ref) is dict and set(ref) == {'path','bytes','sha256'} and
         ref['path'] == MAIN_REF_PATH and type(ref['bytes']) is int and
         0 < ref['bytes'] <= 8192 and len(main_raw) == ref['bytes'] and
         digest(main_raw) == ref['sha256'],'SIGNED_MAIN_SCOPE_WHOLE_REF')
    need(type(p['bootstrap_sha256']) is str and re.fullmatch('[0-9a-f]{64}',p['bootstrap_sha256']),
         'SIGNED_BOOTSTRAP_SOURCE_PIN')
    need(type(p['target']) is dict and set(p['target']) == TARGET_FIELDS and
         p['target'] == FINAL_TARGET and p['target']['version'] == '1.1.23.213',
         'ONLY_FINAL_APPROVED213')
    need(p['target']['zip_name'] == 'local-worker-client_windows_v1.1.23.213.zip' and
         all(type(p['target'][k]) is int and p['target'][k] > 0 for k in
             ('zip_bytes','manifest_bytes','members')),'STRICT_TARGET_TYPES')
    pointer = p['current_pointer']
    need(type(pointer) is dict and set(pointer) == {'bytes','sha256'} and
         type(pointer['bytes']) is int and pointer['bytes'] == 1065 and
         re.fullmatch('[0-9a-f]{64}',str(pointer['sha256'])) and
         pointer['sha256'].startswith('833cb'),'EXACT_BAD212_PREIMAGE')
    scope = decode(main_raw,8192)
    need(type(scope) is dict and set(scope) == {'schema','node','action','namespace','target','current_pointer'} and
         scope == {'schema':'local01_fixed_forward213_Main_scope_v1','node':'local-01',
                   'action':'forward213','namespace':NAMESPACE,'target':FINAL_TARGET,
                   'current_pointer':pointer},'MAIN_EXACT_FORWARD213_SCOPE')
    need(type(p['known_worker_pid']) is int and p['known_worker_pid'] > 0,'KNOWN_WORKER_PID')
    need(stamp(p['known_worker_observed_utc']) <= start,'CANONICAL_KNOWN_PID_OBSERVATION')
    need(type(p['program_pins']) is dict and set(p['program_pins']) == PROGRAMS,'FIXED_PROGRAM_SET')
    for name,ref in p['program_pins'].items():
        need(type(ref) is dict and set(ref) == {'bytes','sha256'} and
             type(ref['bytes']) is int and 0 < ref['bytes'] <= 65536 and
             re.fullmatch('[0-9a-f]{64}',str(ref['sha256'])),'PROGRAM_WHOLE_PIN')
    need(p['program_pins']['lifecycle.original.py']['sha256'] == LIFECYCLE_SHA,
         'ORIGINAL_POINTER_ALGORITHM')
    bundle = p['source_bundle']
    need(type(bundle) is dict and set(bundle) == {'name','bytes','sha256'} and
         bundle['name'] == 'local01-fixed-forward213-source-r1.zip' and
         type(bundle['bytes']) is int and 0 < bundle['bytes'] <= 131072 and
         re.fullmatch('[0-9a-f]{64}',str(bundle['sha256'])),'FIXED_SIGNED_SOURCE_BUNDLE')
    return p


def checked_package(manifest_raw, blob, target):
    need(len(manifest_raw) == target['manifest_bytes'] and
         digest(manifest_raw) == target['manifest_sha256'],'MANIFEST_WHOLE_PIN')
    need(len(blob) == target['zip_bytes'] and len(blob) <= 4*1024**2 and
         digest(blob) == target['zip_sha256'],'ZIP_WHOLE_PIN')
    manifest = decode(manifest_raw,1024**2)
    need(manifest.get('worker_version') == 'V1.1.23.213' and
         manifest.get('package_hash') == manifest.get('zip_sha256') == target['zip_sha256'] and
         manifest.get('source_hash') == target['source_sha256'] and
         manifest.get('download_url') == 'https://47.239.19.85:18080/api/package/'+target['zip_name'],
         'MANIFEST213_TUPLE')
    files = manifest.get('files')
    need(type(files) is list and len(files) == target['members'] <= 512,'FINITE_MEMBERS')
    expected = {}
    for row in files:
        name = row['path'];parts = PurePosixPath(name).parts
        need(type(name) is str and name and not name.startswith('/') and
             '\\' not in name and ':' not in name and all(v not in ('..','.','') for v in name.split('/'))
             and name not in expected and (not name.startswith('worker_config.') or
                 name == 'worker_config.local-01.example.json'),'FINITE_SAFE_MEMBER')
        expected[name] = row
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members = z.infolist()
        need(len(members) == len(expected) and len({v.filename for v in members}) == len(members),
             'EXACT_ZIP_MEMBER_SET')
        out = {};total = 0
        for item in members:
            need(item.filename in expected and not item.is_dir() and not item.flag_bits&1
                 and not stat.S_ISLNK(item.external_attr>>16) and
                 0 <= item.file_size <= 1048576,'SAFE_REGULAR_MEMBER')
            raw = z.read(item);row = expected[item.filename];total += len(raw)
            need(total <= 32*1024**2 and len(raw) == item.file_size and
                 type(row['size_bytes']) is int and len(raw) == row['size_bytes'] and
                 digest(raw) == row['sha256'],'ALL_MEMBER_PINS')
            out[item.filename] = raw
    need(digest(out['local_worker_client.py']) == target['source_sha256'],'SOURCE_TUPLE')
    need(digest(json.dumps(manifest,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()) ==
         target['manifest_identity_sha256'],'SEMANTIC_IDENTITY')
    return manifest,out


def run(osio):
    """Actual transaction order; IO/native/SSH boundaries are explicit adapters."""
    raw = osio.read_payload()
    osio.verify_signature(raw)  # Real ssh-keygen -Y verify, not find-principals.
    p = authority(raw,osio.now(),osio.read_main_scope())
    osio.protected_programs(p['program_pins'])
    osio.source_protocol_pins()
    osio.pointer_preimage(p['current_pointer'])
    osio.begin_once(p,raw)
    marker = lock = None
    try:
        manifest_raw,blob = osio.download(p['target'])
        manifest,members = checked_package(manifest_raw,blob,p['target'])
        release = osio.stage_create_only(p['target'],manifest_raw,members)
        marker = osio.own_marker(p['nonce'])
        quiescence = osio.quiesce(marker,p['known_worker_pid'],stamp(p['known_worker_observed_utc']))
        need(quiescence['fresh_host_stopped'] is True and
             quiescence['known_processes_exited'] is True and
             quiescence['no_later_worker_start'] is True,'REAL_PROTOCOL_QUIESCENCE_REQUIRED')
        lock = osio.byte_lock()
        osio.recheck_quiescence(quiescence)
        osio.pointer_preimage(p['current_pointer'])
        osio.verify_staged(p['target'],members,manifest_raw)
        need(osio.now() < stamp(p['expires_utc']),'EXPIRED_BEFORE_POINTER')
        pending = dict(node_id='local-01',task_id=p['action_id'],
            worker_version='1.1.23.213',release_dir=str(release),activation_nonce=p['nonce'],
            package_hash=p['target']['zip_sha256'],source_hash=p['target']['source_sha256'],
            manifest_identity_hash=p['target']['manifest_identity_sha256'],
            task_pinned_manifest_identity_hash=p['target']['manifest_identity_sha256'])
        result = osio.activate_original(pending,p['current_pointer'])
        osio.verify_commit(result,p,quiescence)
        osio.remove_own_marker(marker);marker = None
        return {'status':'POINTER_FORWARD213_COMMITTED_NOT_HB_VERIFIED',
                'action_id':p['action_id'],'task_lease_outbox_modified':False}
    except BaseException as error:
        try:osio.hold(p,type(error).__name__)  # Never log raw config/network errors.
        except BaseException as held_error:
            error.add_note('HELD receipt failure:'+type(held_error).__name__)
        raise
    finally:
        primary = sys.exc_info()[1];failures = []
        callbacks = [(osio.release_byte_lock,lock)] if lock is not None else []
        if marker is not None:callbacks.append((osio.close_marker_retaining_file,marker))
        callbacks.append((lambda _:osio.close_process_handles(),None))
        for function,value in callbacks:
            try:function(value)
            except BaseException as error:failures.append(error)
        if failures and primary is None:raise failures[0]
        if failures and primary is not None:
            primary.add_note('Cleanup UNKNOWN:'+','.join(type(v).__name__ for v in failures))
