"""Bounded destination observations, with no publishing or credential loading."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys

sys.dont_write_bytecode = True
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
LABEL = 'com.dengmingshan.quant-root-ascent-20260909.knowledge-pull'
SOURCE_FILES = ('delivery-checkpoint.json', 'publication.json', 'latest_handoff.md')
RECEIPT_FILES = ('native-publication/consumer-state.json',
                 'native-publication/publication-last-verified.json')
LIMIT = 262144


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    """No symlink traversal, bounded reads, no raw error text."""
    path = Path(path).absolute()
    if path.resolve() != path:
        raise ValueError('NONPLAIN_PATH')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            raise ValueError('FILE_BOUNDARY')
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('FILE_BOUNDARY')
    return raw


def observation(path):
    try:
        raw = read(path)
        return {'status': 'READ', 'sha256': sha(raw), 'bytes': len(raw)}, raw
    except FileNotFoundError:
        return {'status': 'MISSING'}, None
    except Exception as exc:
        return {'status': 'UNREADABLE', 'error_class': type(exc).__name__}, None


def anchors(directory, names=SOURCE_FILES):
    return {name: observation(Path(directory) / name)[0] for name in names}


def parsed(raw):
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def public_fields(value, names):
    # Unknown nested structures and free-form diagnostics are never exported.
    return {k: v for k in names if (v := value.get(k)) is not None
            and (type(v) in (bool, int, float)
                 or isinstance(v, str) and len(v) <= 160
                 and re.fullmatch(r'[A-Za-z0-9_.:+/ -]+', v))}


def document_rows(value):
    rows = value.get('documents', [])
    if not isinstance(rows, list) or len(rows) > 4:
        return []
    return [public_fields(row, ('key', 'file_id', 'sha256', 'revision',
                               'readback_verified', 'outcome', 'write_attempts'))
            for row in rows if isinstance(row, dict)]


def receipt_binding(proof, bound):
    if not bound:
        return 'NO_COHERENT_SOURCE_BINDING'
    if (proof.get('mission') != MISSION or proof.get('canonical') is not False
            or proof.get('readback_verified') is not True):
        return 'NO_VERIFIED_RECEIPT'
    rows = proof.get('documents', [])
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return 'RECEIPT_DOCUMENT_SCOPE_MISMATCH'
    row = rows[0]
    if row.get('key') != bound['key'] or row.get('file_id') != bound['drive_file_id']:
        return 'RECEIPT_DESTINATION_MISMATCH'
    if proof.get('projection_revision') != bound['revision'] or row.get('revision') != bound['revision']:
        return 'RECORDED_OTHER_REVISION'
    if row.get('readback_verified') is not True or row.get('sha256') != bound['sha256']:
        return 'STABLE_RECEIPT_HASH_MISMATCH'
    return 'RECORDED_NATIVE_READBACK_MATCHES_BOUND_REVISION'


def source_refs(mission, checkpoint):
    result = []
    rows = checkpoint.get('entries', [])
    if checkpoint.get('mission') != MISSION or checkpoint.get('schema') != 'mission-knowledge-index/v1' or not isinstance(rows, list) or len(rows) > 8:
        return [{'status': 'INDEX_SCHEMA_GAP'}]
    for row in rows:
        if not isinstance(row, dict):
            result.append({'status': 'REFERENCE_SCHEMA_GAP'})
            continue
        role, rel = row.get('role'), row.get('path')
        if (role not in {'source_record', 'coordination', 'google_upload', 'mac_mirror', 'native_approval'}
                or not isinstance(rel, str) or not re.fullmatch(r'[A-Za-z0-9_./-]{1,240}', rel)
                or Path(rel).is_absolute() or '..' in Path(rel).parts
                or not rel.startswith(('knowledge-closure-', 'approval-'))
                or re.search(r'secret|credential|token', rel, re.I)):
            result.append({'status': 'REFERENCE_SCOPE_REJECTED'})
            continue
        meta, _ = observation(Path(mission) / rel)
        expected = row.get('sha256')
        result.append({'role': role, 'path': rel, 'recorded_at': public_fields(row, ('recorded_at',)).get('recorded_at'),
                       'declared_sha256': expected if isinstance(expected, str) and re.fullmatch('[0-9a-f]{64}', expected) else None,
                       'observed': meta, 'matches_declared': meta.get('sha256') == expected and meta['status'] == 'READ'})
    return result


def hub_snapshot(mission, validate_document, metadata_valid):
    mission = Path(mission)
    directory = mission / 'knowledge'
    started = now()
    files = {name: observation(directory / name) for name in SOURCE_FILES + RECEIPT_FILES}
    manifest = parsed(files['publication.json'][1])
    payload = files['latest_handoff.md'][1]
    bound, error = None, None
    try:
        metadata_valid(manifest)
        meta = validate_document(payload)
        refs = manifest.get('documents')
        if not isinstance(refs, list) or len(refs) != 1:
            raise ValueError('DOCUMENT_SCOPE')
        doc = refs[0]
        if (doc.get('path') != 'latest_handoff.md' or doc.get('key') != 'latest_handoff'
                or doc.get('sha256') != sha(payload) or meta['revision'] != manifest['revision']
                or not re.fullmatch(r'[A-Za-z0-9_-]{10,128}', doc.get('drive_file_id', ''))):
            raise ValueError('BINDING')
        bound = {'revision': manifest['revision'], 'sha256': sha(payload), 'bytes': len(payload),
                 'key': doc['key'], 'drive_file_id': doc['drive_file_id']}
    except Exception as exc:
        error = type(exc).__name__
    consumer = parsed(files[RECEIPT_FILES[0]][1])
    proof = parsed(files[RECEIPT_FILES[1]][1])
    before = {k: files[k][0] for k in SOURCE_FILES}
    receipt_before = {k: files[k][0] for k in RECEIPT_FILES}
    refs = source_refs(mission, parsed(files['delivery-checkpoint.json'][1]))
    after = anchors(directory)
    receipt_after = anchors(directory, RECEIPT_FILES)
    readback = receipt_binding(proof, bound)
    return {'started_at': started, 'finished_at': now(), 'source_before': before, 'source_after': after,
            'source_scope_stable': before == after, 'bound': bound, 'binding_error_class': error,
            'source_references': refs, 'receipt_before': receipt_before, 'receipt_after': receipt_after,
            'cloud_native_readback': {
                'kind': 'EXISTING_NATIVE_CONSUMER_RECEIPT', 'new_google_get_performed': False,
                'binding_observation': readback,
                'status': readback if receipt_before == receipt_after else 'RECEIPT_CHANGED_DURING_READ',
                'proof': dict(public_fields(proof, ('mission', 'projection_revision', 'canonical', 'readback_verified')),
                              documents=document_rows(proof)),
                'consumer': dict(public_fields(consumer, ('schema', 'mission', 'status', 'revision', 'observed_at',
                    'attempts', 'failures', 'next_check_at', 'retry_after', 'published', 'readback_verified')),
                                 documents=document_rows(consumer)),
                'continuous_autonomy_proven': False},
            # Transport only the validated sanitized payload; collector removes it before persistence.
            '_payload_b64': base64.b64encode(payload).decode() if bound else None}


def mirror_status(state, mirror, payload, bound, stable):
    if not stable:
        return 'MIRROR_CHANGED_DURING_READ'
    if not state or mirror is None:
        return 'MIRROR_OR_STATE_UNAVAILABLE'
    if state.get('entry_sha256') != sha(mirror):
        return 'MANAGED_ENTRY_HASH_MISMATCH'
    if not bound or not payload:
        return 'NO_COHERENT_SOURCE_BINDING'
    if state.get('remote_revision') != bound['revision']:
        return 'MIRROR_OTHER_REVISION'
    if state.get('remote_sha256') != bound['sha256'] or mirror.count(payload) != 1:
        return 'BOUND_PAYLOAD_MISMATCH'
    return 'BOUND_PAYLOAD_MATCHES_ONCE'


def mac_snapshot(mission, entry, home, payload, bound, launch_runner=subprocess.run):
    started = now()
    directory = Path(mission) / 'knowledge/runtime'
    names = ('pull-state.json', 'last-run.json', 'return-summary.json')
    files = {name: observation(directory / name) for name in names}
    entry_meta, mirror = observation(entry)
    state, last = parsed(files[names[0]][1]), parsed(files[names[1]][1])
    plist = Path(home) / 'Library/LaunchAgents' / (LABEL + '.plist')
    plist_meta, plist_raw = observation(plist)
    launch = {'plist': plist_meta, 'loaded': False, 'trigger_origin': 'NOT_PROVEN'}
    try:
        config = plistlib.loads(plist_raw)
        launch['config'] = public_fields(config, ('Label', 'RunAtLoad', 'StartInterval'))
        launch['label_matches'] = config.get('Label') == LABEL
        args = config.get('ProgramArguments', [])
        script = str(Path(mission) / 'knowledge/mac_handoff_pull.py')
        launch['references_owned_pull_script'] = isinstance(args, list) and script in args
        launch['owned_script'] = observation(script)[0]
        process = launch_runner(['/bin/launchctl', 'print', 'gui/%d/%s' % (os.getuid(), LABEL)],
                                capture_output=True, text=True, timeout=10)
        launch['returncode'] = process.returncode
        launch['loaded'] = process.returncode == 0
        launch['fields'] = {}
        for field in ('active count', 'state', 'runs', 'last exit code', 'run interval', 'job state', 'pid'):
            match = re.search(r'^\s*' + re.escape(field) + r' = ([A-Za-z0-9 ._/-]{1,80})$', process.stdout, re.M)
            if match:
                launch['fields'][field] = match.group(1)
    except Exception as exc:
        launch['error_class'] = type(exc).__name__
    before = {k: v[0] for k, v in files.items()}
    before['entry'] = entry_meta
    after = anchors(directory, names)
    after['entry'] = observation(entry)[0]
    launch['plist_stable'] = plist_meta == observation(plist)[0]
    stable = before == after
    return {'started_at': started, 'finished_at': now(), 'before': before, 'after': after,
            'stable': stable, 'payload_parity': mirror_status(state, mirror, payload, bound, stable),
            'managed_state': public_fields(state, ('remote_revision', 'remote_sha256', 'entry_sha256',
                                                  'last_verified_check', 'last_content_received')),
            'last_run': public_fields(last, ('status', 'remote_revision', 'remote_sha256', 'entry_sha256',
                                            'started_at', 'finished_at', 'observed_at')),
            'launchagent': launch, 'manual_pull_performed': False,
            'continuous_unattended_sync_proven': False}


def assemble(hub, mac, final_source):
    stable = hub['source_before'] == hub['source_after'] == final_source
    return {'schema': 'qf-destination-readback/v1', 'mission': MISSION, 'observed_at': now(),
            'source_scope': 'STABLE_BOUND_OBSERVATION' if stable else 'SOURCE_ADVANCED_OR_CHANGED_DURING_COLLECTION',
            'final_source': final_source, 'hub': {k: v for k, v in hub.items() if k != '_payload_b64'}, 'mac': mac,
            'recorded_cloud_and_current_mirror_match_bound_revision': bool(stable and hub.get('bound')
                and hub['cloud_native_readback']['status'] == 'RECORDED_NATIVE_READBACK_MATCHES_BOUND_REVISION'
                and mac['payload_parity'] == 'BOUND_PAYLOAD_MATCHES_ONCE'),
            'verification_scope': 'Recorded native receipt and current local mirror bound to bracketed Hub bytes; not a new Google GET or final acceptance.',
            'production_mutations': False, 'model_calls': 0}
