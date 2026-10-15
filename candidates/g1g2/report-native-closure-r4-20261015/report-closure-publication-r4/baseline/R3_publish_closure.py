"""Finite original report entry CAS. No report imports, SDK or delivery actions."""
import argparse
import ast
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import sys
import time

FILES = ('operating_report.py', 'reporting_dimensions.py', 'reporting_evidence.py',
         'reporting_front.py', 'reporting_snapshot.py')
OLD_ID = 'fa09574692c404713f2b02489fa8d25f3aa9bdea10d12c8c941299dc09684bb5'
NEW_ID = 'a4b3267987bb5653a4e72ec3264a8985706673d3156fa7df57997ee58f809223'
OLD_ENTRY = '539fa85efdfb85273acb9aad73ab3a0df2353bcfbf49ca81a74e0c88477d45e4'
NEW_ENTRY = '314294ca2cd682e51308834fcc80ee9e929796df703e23e274f30fc496a3707f'
INPUT_SHA = '54bad0b4ac7f6ad57b04c8ba9385f85b78cf4cbd05b73cbe0b085694bd9d5e18'
BASE = Path(__file__).absolute().parent
SCOPE = ('CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
         'r10-r2-business-continuation-20261010/continuation-20261015/'
         'mandate-1qsr-actual-continuation-r1')
HUB_SCOPE = Path('/opt/quant-fabric/04_reports') / SCOPE
PREFLIGHT_NAME = 'REPORT_R3_CURRENT_FA095_PRODUCTION_PREFLIGHT.json'


class Refusal(Exception):
    pass


def need(ok, code):
    if not ok:
        raise Refusal(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def pairs(rows):
    result = {}
    for key, value in rows:
        need(key not in result, 'DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def parsed(raw):
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: need(False, 'NONFINITE_JSON'))


def shape(st):
    return {k: getattr(st, 'st_' + k) for k in
            ('dev', 'ino', 'mode', 'uid', 'gid', 'nlink', 'size', 'mtime_ns', 'ctime_ns')}


def identity(st):
    return [st.st_dev, st.st_ino]


class IO:
    """Fixture injection stays Python-only; production CLI has no target override."""
    def __init__(self, live, records, uid=0):
        self.live, self.records, self.uid = Path(live), Path(records), uid
        self.control = self.live / '.qf-report-closure'
        self.lock = self.control / 'entry.lock'
        self.entry = self.live / 'operating_report.py'

    def protected(self, path, directory=False):
        path = Path(path)
        need(path.is_absolute() and path.resolve(strict=True) == path, 'PHYSICAL_PATH')
        for parent in (path, *path.parents):
            st = parent.lstat()
            need(not stat.S_ISLNK(st.st_mode), 'SYMLINK')
            # Fixture trees may have an OS-owned /tmp ancestor. Never used by CLI.
            if self.uid == 0 or parent == path or parent.is_relative_to(self.live.parent):
                need(st.st_uid == self.uid and not st.st_mode & 0o022, 'PROTECTED_CUSTODY')
        st = path.lstat()
        need(stat.S_ISDIR(st.st_mode) if directory else
             stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'FILE_TYPE_OR_LINKS')
        return st

    def read(self, path, maximum=1048576):
        before = self.protected(path)
        need(0 <= before.st_size <= maximum, 'READ_BOUND')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            need(shape(os.fstat(stream.fileno())) == shape(before), 'OPEN_CHANGED')
            raw = stream.read(maximum + 1)
            need(len(raw) == before.st_size and
                 shape(os.fstat(stream.fileno())) == shape(before), 'READ_CHANGED')
        need(shape(Path(path).lstat()) == shape(before), 'NAME_CHANGED')
        return raw, shape(before)

    def syncdir(self, path):
        self.protected(path, True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def write(self, path, raw, mode=0o600, owner=None):
        self.protected(path.parent, True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, 'wb') as stream:
            if owner is not None:
                os.fchown(stream.fileno(), *owner)
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        self.syncdir(path.parent)

    def mkdir(self, path):
        self.protected(path.parent, True)
        path.mkdir(mode=0o700)
        self.syncdir(path.parent)


def literal(raw, key):
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign)
             and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
             and n.targets[0].id == key]
    need(len(nodes) == 1, 'LOADER_LITERAL')
    return ast.literal_eval(nodes[0].value)


def pointer(sid):
    return {'schema': 'quant-fabric/report-closure-pointer/1',
            'spec_id': sid, 'generation': 'new'}


def target(facts):
    return {'entry': 'operating_report.py',
            'live_directory_device': facts['live_identity'][0],
            'live_directory_inode': facts['live_identity'][1],
            'lock_device': facts['lock_identity'][0], 'lock_inode': facts['lock_identity'][1]}


def normalize_preflight(raw, io, oldloader):
    """Adapt Main's actual read-only SSH receipt, without synthesizing file bytes.

    Descriptor/pointer bytes are captured from protected originals and checked
    against Main's complete byte hashes/stat, then rechecked inside the lock.
    Main's five-module receipt pins bytes, not stat; capture and retain both now.
    """
    outer = parsed(raw)
    need(outer['rc'] == 0 and type(outer['stdout']) is str, 'MAIN_PREFLIGHT_FAILED')
    source = parsed(outer['stdout'].encode())
    need(source['schema'] == 'report_R2_exact_production_preimage_v1' and
         source['read_only'] is True and source['no_import_or_send'] is True, 'MAIN_PREFLIGHT_ABI')
    live = Path('/opt/quant-fabric/10_scripts')
    old = live / '.qf-report-closure' / OLD_ID
    def statrow(row, expected):
        need(row['path'] == str(expected), 'PREFLIGHT_FIXED_PATH')
        keys = {'dev': 'device', 'ino': 'inode', 'size': 'bytes'}
        return {k: row[keys.get(k, k)] for k in shape(os.stat(__file__))}
    need(source['live_directory']['path'] == str(live) and
         source['lock']['path'] == str(live / '.qf-report-closure/entry.lock'), 'FIXED_LIVE_LOCK')
    facts = {'schema': 'report_closure_publication_preflight_v1',
             'release_directory': str(HUB_SCOPE / 'report-native-binding-state-link-r3/release'),
             'live_identity': [source['live_directory']['device'], source['live_directory']['inode']],
             'lock_identity': [source['lock']['device'], source['lock']['inode']], 'modules': {}}
    need(facts['live_identity'] == [64771, 654101] and
         facts['lock_identity'] == [64771, 834571], 'FIXED_TARGET_IDENTITIES')
    for key, expected, actual in (('entry', live / 'operating_report.py', io.entry),
                                  ('descriptor', old / 'descriptor.json', io.control / OLD_ID / 'descriptor.json'),
                                  ('active', old / 'active.json', io.control / OLD_ID / 'active.json')):
        row = source[key]
        st = statrow(row, expected)
        body = oldloader if key == 'entry' else io.read(actual)[0]
        need(sha(body) == row['sha256'] and len(body) == row['bytes'], 'WHOLE_PREIMAGE_HASH')
        if key != 'entry':
            need(io.read(actual)[1] == st and parsed(body) == row['value'], 'WHOLE_PREIMAGE_STAT_VALUE')
        facts[key] = {'sha256': row['sha256'], 'stat': st,
                      'bytes_b64': base64.b64encode(body).decode()}
    rows = source['files']
    need(type(rows) is list and len(rows) == 5 and
         {r['path'] for r in rows} == {str(old / 'generations/new' / n) for n in FILES}, 'EXACT_FIVE_PATHS')
    for row in rows:
        name = Path(row['path']).name
        body, st = io.read(io.control / OLD_ID / 'generations/new' / name)
        need(len(body) == row['bytes'] and sha(body) == row['sha256'], 'MAIN_FIVE_BYTE_PIN')
        facts['modules'][name] = {'sha256': row['sha256'], 'size_bytes': row['bytes'], 'stat': st}
    return facts


def validate_facts(facts):
    need(set(facts) == {'schema', 'release_directory', 'live_identity', 'lock_identity',
                       'entry', 'descriptor', 'active', 'modules'}, 'PREFLIGHT_SCHEMA')
    need(facts['schema'] == 'report_closure_publication_preflight_v1', 'PREFLIGHT_SCHEMA')
    for key in ('live_identity', 'lock_identity'):
        need(type(facts[key]) is list and len(facts[key]) == 2 and
             all(type(x) is int and x >= 0 for x in facts[key]), 'IDENTITY_FACTS')
    for key in ('entry', 'descriptor', 'active'):
        need(set(facts[key]) == {'sha256', 'bytes_b64', 'stat'}, 'EXACT_PREIMAGE_REQUIRED')
        raw = base64.b64decode(facts[key]['bytes_b64'], validate=True)
        need(sha(raw) == facts[key]['sha256'], 'PREIMAGE_DIGEST')
        need(set(facts[key]['stat']) == set(shape(os.stat(__file__))), 'STAT_SCHEMA')
        need(all(type(v) is int for v in facts[key]['stat'].values()), 'STAT_VALUES')
    need(facts['entry']['sha256'] == OLD_ENTRY, 'OLD_ENTRY_PIN')
    need(set(facts['modules']) == set(FILES), 'FIVE_MODULE_PREIMAGES')
    for row in facts['modules'].values():
        need(set(row) == {'sha256', 'size_bytes', 'stat'} and
             set(row['stat']) == set(shape(os.stat(__file__))) and
             all(type(v) is int for v in row['stat'].values()), 'MODULE_PREIMAGE_SCHEMA')


def bundle(io, facts, release, oldloader):
    validate_facts(facts)
    spec_raw, _ = io.read(release / 'SPEC.json')
    spec = parsed(spec_raw)
    need(sha(json.dumps(spec, sort_keys=True, separators=(',', ':')).encode()) == NEW_ID,
         'SPEC_ID')
    newloader, _ = io.read(release / 'loader/operating_report.py')
    need(sha(newloader) == NEW_ENTRY and sha(oldloader) == OLD_ENTRY, 'ENTRY_PINS')
    oldspec = literal(oldloader, '_SPEC')
    need(literal(oldloader, '_SPEC_ID') == OLD_ID and
         literal(newloader, '_SPEC_ID') == NEW_ID and
         literal(newloader, '_SPEC') == spec and oldspec['new'] == spec['old'], 'SPEC_LINK')
    olddesc = parsed(base64.b64decode(facts['descriptor']['bytes_b64']))
    need(all(olddesc.get(k) == v for k, v in
             {'spec_id': OLD_ID, 'spec': oldspec, 'target_lock_identity': target(facts)}.items()),
         'OLD_DESCRIPTOR_SCHEMA')
    need(parsed(base64.b64decode(facts['active']['bytes_b64'])) == pointer(OLD_ID),
         'OLD_POINTER_SCHEMA')
    need(base64.b64decode(facts['entry']['bytes_b64']) == oldloader, 'OLD_ENTRY_BYTES')
    objects = {}
    for generation in ('old', 'new'):
        need(set(spec[generation]) == set(FILES), 'CLOSED_FIVE')
        for name in FILES:
            raw, _ = io.read(release / 'generations' / generation / name)
            need(spec[generation][name] == {'sha256': sha(raw), 'size_bytes': len(raw)},
                 'RELEASE_OBJECT_PIN')
            objects[generation + '/' + name] = raw
    for name in FILES:
        row = facts['modules'][name]
        need({k: row[k] for k in ('sha256', 'size_bytes')} == spec['old'][name],
             'CURRENT_MODULE_PIN')
    return {'spec': spec, 'oldspec': oldspec, 'objects': objects,
            'oldloader': oldloader, 'newloader': newloader,
            'descriptor': encoded({'spec_id': NEW_ID, 'spec': spec,
                                   'target_lock_identity': target(facts)}),
            'active': encoded(pointer(NEW_ID))}


@contextlib.contextmanager
def locked(io, facts):
    io.protected(io.live, True)
    io.protected(io.control, True)
    io.protected(io.lock)
    fd = os.open(io.lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        live_fd = os.open(io.live, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except BaseException:
        os.close(fd)
        raise
    def check():
        opened, named = os.fstat(fd), io.protected(io.lock)
        need(identity(opened) == identity(named) == facts['lock_identity'] and
             opened.st_nlink == 1 and identity(io.protected(io.live, True)) ==
             identity(os.fstat(live_fd)) == facts['live_identity'], 'NAMED_OPENED_LIVE_IDENTITY')
    def alarm(_signum, _frame):
        raise Refusal('EXCLUSIVE_BUDGET_EXCEEDED_STATE_REQUIRES_RECONCILIATION')
    acquired = False
    previous = None
    try:
        check()
        deadline = time.monotonic() + 4.5
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                need(time.monotonic() < deadline, 'LOCK_TIMEOUT')
                time.sleep(min(.01, max(0, deadline - time.monotonic())))
        previous = signal.signal(signal.SIGALRM, alarm)
        signal.setitimer(signal.ITIMER_REAL, 4.5)
        held_until = time.monotonic() + 4.4
        def guard():
            need(time.monotonic() < held_until, 'EXCLUSIVE_BUDGET')
            check()
        guard()
        yield guard
    finally:
        if acquired:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        os.close(live_fd)
        if previous is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)


def exact(io, path, row, check_stat=True):
    raw, st = io.read(path)
    need(sha(raw) == row['sha256'] and
         (not check_stat or st == row['stat']), 'PREIMAGE_CAS:' + path.name)
    if 'bytes_b64' in row:
        need(raw == base64.b64decode(row['bytes_b64']), 'PREIMAGE_BYTES')
    return raw, st


def old_state(io, facts, b, entry=True, entry_stat=True):
    if entry:
        exact(io, io.entry, facts['entry'], entry_stat)
    old = io.control / OLD_ID
    exact(io, old / 'descriptor.json', facts['descriptor'])
    exact(io, old / 'active.json', facts['active'])
    for name in FILES:
        raw, _ = exact(io, old / 'generations/new' / name, facts['modules'][name])
        need(raw == b['objects']['old/' + name], 'CURRENT_FIVE_BYTES')


def new_state(io, b):
    current = io.control / NEW_ID
    for rel, raw in {'descriptor.json': b['descriptor'], 'active.json': b['active'],
                     **{'generations/' + k: v for k, v in b['objects'].items()}}.items():
        need(io.read(current / rel)[0] == raw, 'NEW_CLOSURE_DRIFT:' + rel)
    need(parsed(io.read(current / 'descriptor.json')[0]) == parsed(b['descriptor']) and
         parsed(io.read(current / 'active.json')[0]) == pointer(NEW_ID), 'NEW_SCHEMA')


def snapshot(io, b):
    raw, st = io.read(io.entry)
    sid = OLD_ID if raw == b['oldloader'] else NEW_ID if raw == b['newloader'] else None
    need(sid is not None, 'ENTRY_UNKNOWN')
    control = io.control / sid
    return {'entry': {'sha256': sha(raw), 'stat': st},
            'descriptor': {'sha256': sha(io.read(control / 'descriptor.json')[0]),
                           'stat': io.read(control / 'descriptor.json')[1]},
            'active': {'sha256': sha(io.read(control / 'active.json')[0]),
                       'stat': io.read(control / 'active.json')[1]}, 'spec_id': sid}


def reconcile(io, facts, b, action):
    """Replay is strictly read-only, including when intent/result is incomplete."""
    with locked(io, facts) as guard:
        old_state(io, facts, b, entry=False)
        current = snapshot(io, b)
        current['new_control_present'] = os.path.lexists(io.control / NEW_ID)
        if current['new_control_present']:
            new_state(io, b)
        need(current['spec_id'] != NEW_ID or current['new_control_present'], 'NEW_CONTROL_MISSING')
        guard()
    return {'status': 'READ_ONLY_RECONCILED_NO_EXECUTION', 'action': action,
            'current': current, 'reservation_released': False,
            'delivery_UNKNOWN_unchanged': True}


def source_intent(action, input_sha):
    return {'schema': 'report_closure_source_intent_v1', 'action': action,
            'input_sha256': input_sha, 'old_spec': OLD_ID, 'new_spec': NEW_ID,
            'old_entry_sha256': OLD_ENTRY, 'new_entry_sha256': NEW_ENTRY,
            'delivery_action': False, 'blind_retry_permitted': False}


def restore_qualification(io, facts, b, input_sha):
    """Called only under entry.lock. Publication ACK is evidence, not authority."""
    old_state(io, facts, b, entry=False)
    new_state(io, b)
    pub = io.records / 'publish'
    intent_raw, _ = io.read(pub / 'intent.json')
    need(intent_raw == encoded(source_intent('publish', input_sha)), 'PUBLICATION_INTENT_MISMATCH')
    intent_sha = sha(intent_raw)
    saved_facts = io.read(pub / 'preflight.json')[0]
    need(saved_facts == encoded(facts), 'PUBLICATION_PREFLIGHT_MISMATCH')
    receipt = pub / 'MAIN_PREFLIGHT.raw.json'
    if os.path.lexists(receipt):
        need(sha(io.read(receipt)[0]) == input_sha, 'PUBLICATION_INPUT_HASH')
    else:
        # Pure fixtures hash canonical facts; the fixed production input cannot
        # pass this fallback if its mandatory raw SSH receipt is missing.
        need(sha(saved_facts) == input_sha, 'PUBLICATION_INPUT_RECEIPT_MISSING')
    saved = {'original-entry.py': b['oldloader'],
             'original-descriptor.json': base64.b64decode(facts['descriptor']['bytes_b64']),
             'original-active.json': base64.b64decode(facts['active']['bytes_b64'])}
    saved.update({'original-' + n: b['objects']['old/' + n] for n in FILES})
    for name, raw in saved.items():
        need(io.read(pub / name)[0] == raw, 'PRESERVED_PREIMAGE_MISMATCH:' + name)
    expected_before = {'spec_id': OLD_ID, **{k: {'sha256': facts[k]['sha256'], 'stat': facts[k]['stat']}
                                           for k in ('entry', 'descriptor', 'active')}}
    need(io.read(pub / 'before.json')[0] == encoded(expected_before), 'PUBLICATION_BEFORE_MISMATCH')
    current = snapshot(io, b)
    need(current['spec_id'] == NEW_ID, 'RESTORE_REQUIRES_CURRENT_NEW_SOURCE')
    entry = current['entry']['stat']
    need(all(entry[k] == facts['entry']['stat'][k] for k in ('dev', 'mode', 'uid', 'gid', 'nlink')),
         'NEW_ENTRY_CUSTODY_DRIFT')
    ack = {'state': 'ABSENT'}
    result_path = pub / 'result.json'
    if os.path.lexists(result_path):
        raw, st = io.read(result_path)
        result = parsed(raw)
        need(result['intent_sha256'] == intent_sha and
             result['status'] in ('SOURCE_PUBLISHED_NOT_SENT', 'FAILED_OR_UNKNOWN_NO_RETRY') and
             result['reservation_released'] is False and result['delivery_UNKNOWN_unchanged'] is True,
             'PUBLICATION_RESULT_INTENT_MISMATCH')
        if result['status'] == 'SOURCE_PUBLISHED_NOT_SENT':
            need(result['before'] == expected_before, 'PUBLICATION_RESULT_BEFORE')
            exact(io, io.entry, result['after']['entry'])
        ack = {'state': 'PRESENT', 'sha256': sha(raw), 'stat': st, 'status': result['status']}
    legacy = io.records / 'restore-source'
    if os.path.lexists(legacy):
        io.protected(legacy, True)
        path = legacy / 'intent.json'
        if os.path.lexists(path):
            need(io.read(path)[0] == encoded(source_intent('restore-source', input_sha)),
                 'LEGACY_RESTORE_INTENT_MISMATCH')
        path = legacy / 'result.json'
        if os.path.lexists(path):
            need(parsed(io.read(path)[0])['intent_sha256'] ==
                 sha(encoded(source_intent('restore-source', input_sha))), 'LEGACY_RESTORE_RESULT_INTENT')
    return {'publication_intent_sha256': intent_sha, 'publication_ack': ack, 'current': current}


def restore_source(io, facts, b, input_sha):
    """One explicit r2 source-only decision; never repair or upgrade publish ACK."""
    parent = io.records / 'restore-source'
    record = parent / 'source-only-r2'
    io.protected(io.records, True)
    if os.path.lexists(record):
        return reconcile(io, facts, b, 'restore-source')
    result = {'status': 'FAILED_OR_UNKNOWN_NO_RETRY', 'reservation_released': False,
              'delivery_UNKNOWN_unchanged': True, 'publication_confirmation_upgraded': False,
              'restore_decision_created': False}
    # No restore directory/intent/fence is created until qualification succeeds.
    try:
        with locked(io, facts) as guard:
            qualification = restore_qualification(io, facts, b, input_sha)
            guard()
    except (Exception, KeyboardInterrupt) as exc:
        result['predicate'] = str(exc) if isinstance(exc, Refusal) else type(exc).__name__
        return result
    if not os.path.lexists(parent):
        try:
            io.mkdir(parent)
        except FileExistsError:
            io.protected(parent, True)
    try:
        io.mkdir(record)
    except FileExistsError:
        return reconcile(io, facts, b, 'restore-source')
    result['restore_decision_created'] = True
    intent = {'schema': 'report_closure_source_restore_decision_v2',
              'action': 'restore-source', 'input_sha256': input_sha,
              'old_spec': OLD_ID, 'new_spec': NEW_ID, 'source_only': True,
              'delivery_action': False, 'blind_retry_permitted': False, **qualification}
    result['intent_sha256'] = sha(encoded(intent))
    try:
        io.write(record / 'intent.json', encoded(intent))
        entry_meta = facts['entry']['stat']
        staged_entry = record / 'entry.pending'
        io.write(staged_entry, b['oldloader'], stat.S_IMODE(entry_meta['mode']),
                 (entry_meta['uid'], entry_meta['gid']))
        need(record.stat().st_dev == io.live.stat().st_dev, 'SAME_FILESYSTEM_REQUIRED')
        with locked(io, facts) as guard:
            # Full evidence, absence/UNKNOWN ACK, and all three current source
            # identities must still equal this explicit decision's qualification.
            need(restore_qualification(io, facts, b, input_sha) == qualification, 'RESTORE_DECISION_CAS')
            guard()
            os.replace(staged_entry, io.entry)
            io.syncdir(io.live)
            after = snapshot(io, b)
            need(io.read(io.entry)[0] == b['oldloader'], 'AFTER_ENTRY_BYTES')
            guard()
        result.update(status='SOURCE_RESTORED_NOT_SENT', before=qualification['current'], after=after,
                      publication_ack_preserved=qualification['publication_ack'])
    except (Exception, KeyboardInterrupt) as exc:
        result['predicate'] = str(exc) if isinstance(exc, Refusal) else type(exc).__name__
    io.write(record / 'result.json', encoded(result))
    return result


def execute(io, facts, b, action, input_sha, observe=False, input_raw=None):
    need(action in ('publish', 'restore-source'), 'ACTION')
    if observe:
        return reconcile(io, facts, b, action)
    if action == 'restore-source':
        return restore_source(io, facts, b, input_sha)
    io.protected(io.records, True)
    record = io.records / action
    # Directory existence is the finite fence, even if a crash preceded intent.json.
    try:
        io.mkdir(record)
    except FileExistsError:
        return reconcile(io, facts, b, action)
    intent = source_intent(action, input_sha)
    result = {'status': 'FAILED_OR_UNKNOWN_NO_RETRY', 'intent_sha256': sha(encoded(intent)),
              'reservation_released': False, 'delivery_UNKNOWN_unchanged': True}
    try:
        io.write(record / 'intent.json', encoded(intent))
        if input_raw is not None:
            need(sha(input_raw) == input_sha, 'EXACT_INPUT_RECEIPT')
            io.write(record / 'MAIN_PREFLIGHT.raw.json', input_raw)
        io.write(record / 'preflight.json', encoded(facts))
        io.write(record / 'original-entry.py', b['oldloader'])
        io.write(record / 'original-descriptor.json', base64.b64decode(facts['descriptor']['bytes_b64']))
        io.write(record / 'original-active.json', base64.b64decode(facts['active']['bytes_b64']))
        for name in FILES:
            io.write(record / ('original-' + name), b['objects']['old/' + name])
        desired = b['newloader'] if action == 'publish' else b['oldloader']
        entry_meta = facts['entry']['stat']
        staged_entry = record / 'entry.pending'
        io.write(staged_entry, desired, stat.S_IMODE(entry_meta['mode']),
                 (entry_meta['uid'], entry_meta['gid']))
        need(record.stat().st_dev == io.live.stat().st_dev, 'SAME_FILESYSTEM_REQUIRED')
        stage = record / 'control.pending'
        if action == 'publish':
            io.mkdir(stage)
            for rel in ('generations', 'generations/old', 'generations/new'):
                io.mkdir(stage / rel)
            for key, raw in b['objects'].items():
                io.write(stage / 'generations' / key, raw)
            io.write(stage / 'descriptor.json', b['descriptor'])
            io.write(stage / 'active.json', b['active'])
            io.syncdir(stage)
        with locked(io, facts) as guard:
            old_state(io, facts, b)
            need(not os.path.lexists(io.control / NEW_ID), 'NEW_CONTROL_ALREADY_PRESENT')
            before = snapshot(io, b)
            io.write(record / 'before.json', encoded(before))
            guard()
            if action == 'publish':
                os.rename(stage, io.control / NEW_ID)
                io.syncdir(io.control)
                new_state(io, b)
            guard()
            # Last exact CAS immediately before the only live entry replacement.
            old_state(io, facts, b)
            guard()
            os.replace(staged_entry, io.entry)
            io.syncdir(io.live)
            after = snapshot(io, b)
            need(io.read(io.entry)[0] == desired, 'AFTER_ENTRY_BYTES')
            guard()
        result.update(status='SOURCE_PUBLISHED_NOT_SENT' if action == 'publish'
                      else 'SOURCE_RESTORED_NOT_SENT', before=before, after=after)
    except (Exception, KeyboardInterrupt) as exc:
        result['predicate'] = str(exc) if isinstance(exc, Refusal) else type(exc).__name__
    # This acknowledgement is outside the exclusive section. A missing/failed
    # acknowledgement never permits another execution of this finite intent.
    io.write(record / 'result.json', encoded(result))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--publish', action='store_true')
    group.add_argument('--restore-source', action='store_true')
    args = p.parse_args()
    need(BASE == HUB_SCOPE / 'report-closure-publication-r3', 'FIXED_HUB_PACKAGE_PATH')
    io = IO(Path('/opt/quant-fabric/10_scripts'), BASE)
    io.protected(BASE, True)
    raw, _ = io.read(BASE.parent / PREFLIGHT_NAME)
    need(sha(raw) == INPUT_SHA, 'FIXED_INPUT_HASH')
    oldloader, _ = io.read(BASE.parent / 'report-native-binding-state-link-r3/originals/operating_report_loader.py')
    facts = normalize_preflight(raw, io, oldloader)
    validate_facts(facts)
    release = Path(facts['release_directory'])
    need(release.is_absolute() and release.parent == HUB_SCOPE / 'report-native-binding-state-link-r3' and
         release.name == 'release', 'FIXED_RELEASE_PATH')
    b = bundle(io, facts, release, oldloader)
    if not args.publish and not args.restore_source:
        return execute(io, facts, b, 'publish', sha(raw), observe=True)
    # Existing package is the per-intent evidence home, not a global ledger.
    return execute(io, facts, b, 'publish' if args.publish else 'restore-source', sha(raw), input_raw=raw)


if __name__ == '__main__':
    try:
        output = main()
        print(json.dumps(output, sort_keys=True))
        sys.exit(0 if output['status'] != 'FAILED_OR_UNKNOWN_NO_RETRY' else 2)
    except (Exception, KeyboardInterrupt) as exc:
        print(json.dumps({'status': 'REFUSED_OR_UNKNOWN_NO_RETRY',
                          'predicate': str(exc) if isinstance(exc, Refusal) else type(exc).__name__,
                          'reservation_released': False, 'delivery_UNKNOWN_unchanged': True}))
        sys.exit(2)
