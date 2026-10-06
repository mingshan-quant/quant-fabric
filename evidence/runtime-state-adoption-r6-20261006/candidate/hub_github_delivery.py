#!/usr/bin/env python3
"""Stage pinned GitHub engineering bytes; never execute, deploy or accept them."""
import argparse
import configparser
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import signal
import shutil
import stat
import subprocess
import tempfile
import time

REPO = 'aba415319ming/quant-fabric'
REPO_ID = 1400728485
REMOTE = 'ssh://git@ssh.github.com:443/' + REPO + '.git'
FEEDBACK = 'codex/hub-receipts'
ANCHOR = '01de4660b52055b09d09fef0092e0bde714401f0'
MAX_FILE = 2_000_000
MAX_TOTAL = 8_000_000
MAX_FILES = 32
CACHE_LIMIT = 256_000_000
PREFIXES = ('tools/', 'tests/', 'docs/', 'deploy/', 'runtime/', 'evidence/',
            'candidates/g1g2/')
MAX_PATH = 250
SCHEMAS = ('quant-fabric/cloud-engineering-packet/1', 'quant-fabric/hub-engineering-manifest/1')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(doc):
    return (json.dumps(doc, sort_keys=True, ensure_ascii=True, indent=2) + '\n').encode()


def parse(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'DUPLICATE_JSON_KEY')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique)


def pin(value, n):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{'+str(n)+'}', value), 'INVALID_PIN')
    return value


def task(value):
    require(isinstance(value, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', value), 'INVALID_TASK')
    return value


def branch(value):
    require(isinstance(value, str) and re.fullmatch('codex/[A-Za-z0-9][A-Za-z0-9_/-]{0,100}', value)
            and '..' not in value and '//' not in value and not value.endswith('/'), 'INVALID_BRANCH')
    return value


def safe_path(value):
    require(isinstance(value, str) and len(value) <= MAX_PATH and '\\' not in value and '\x00' not in value
            and all(32 < ord(c) < 127 for c in value), 'INVALID_PATH')
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value and '..' not in path.parts
            and value.startswith(PREFIXES), 'PATH_OUTSIDE_ENGINEERING_SCOPE')
    require(all(len(part) <= 255 for part in path.parts), 'PATH_COMPONENT_LIMIT')
    require(not any(part.startswith('.') or part.lower() in {'credentials', 'secrets', 'private_keys'}
                    for part in path.parts), 'SECRET_PATH')
    require(not value.lower().endswith(('.pem', '.key', '.env', '.sqlite', '.db', '.log')), 'EXCLUDED_FILE_CLASS')
    return value


def delivery_refspec(source_branch):
    # This disposable cache ref tracks different branches; fixed packet identities remain immutable.
    return '+refs/heads/'+branch(source_branch)+':refs/remotes/delivery'


def no_links(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'SYMLINK_PATH')


def read_file(path, limit=MAX_FILE):
    no_links(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode), 'NOT_REGULAR')
        raw = stream.read(limit+1)
        after = os.fstat(stream.fileno())
        require(len(raw) <= limit, 'FILE_LIMIT')
        require((before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'FILE_CHANGED')
        return raw


def atomic(path, raw):
    no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    sync_directory(path.parent)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def clean_git_env(environment):
    return {k: v for k, v in environment.items() if not k.startswith('GIT_') and
            k not in ('SSH_ASKPASS', 'SSH_ASKPASS_REQUIRE')}


def cache_bytes(path):
    size, count = 0, 0
    if not path.exists():
        return size
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in dirs+files:
            target = Path(root)/name
            require(not target.is_symlink(), 'CACHE_SYMLINK')
            count += 1
            require(count <= 50000, 'CACHE_OBJECT_LIMIT')
            size += target.stat().st_size
            require(size <= CACHE_LIMIT, 'CACHE_SIZE_LIMIT')
    return size


def bounded_process(command, env, timeout, limit, cache=None, data=None, private_group=True):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as incoming:
        if data:
            incoming.write(data)
            incoming.seek(0)
        proc = subprocess.Popen(command, stdin=incoming, stdout=out, stderr=err,
                                env=env, start_new_session=private_group)
        end = time.monotonic()+timeout
        try:
            while True:
                require(os.fstat(out.fileno()).st_size <= limit and
                        os.fstat(err.fileno()).st_size <= MAX_FILE, 'GIT_OUTPUT_LIMIT')
                if cache is not None:
                    cache_bytes(cache)
                    require(shutil.disk_usage(cache.parent).free >= 256_000_000, 'RECOVERY_SPACE_LOW')
                if proc.poll() is not None:
                    break
                require(time.monotonic() < end, 'CYCLE_TIMEOUT')
                time.sleep(0.05)
            out.seek(0)
            return proc.returncode, out.read(limit+1)
        finally:
            # SSH helpers share this private session, not the observer's group.
            if private_group:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    # macOS may return EPERM for an already reaped empty group.
                    if proc.poll() is None:
                        raise
            elif proc.poll() is None:
                # The outer observer supervisor owns and cleans the whole group.
                proc.kill()
            proc.wait(timeout=2)


def cache_config_guard(cache):
    config = cache/'config'
    if not config.exists():
        return
    parser = configparser.ConfigParser()
    parser.read_string(read_file(config).decode())
    require(set(parser.sections()) <= {'core'}, 'CACHE_CONFIG_NOT_CONTROLLED')
    allowed = {'repositoryformatversion': '0', 'filemode': 'true', 'bare': 'true'}
    require(all(k in allowed and v == allowed[k] for k, v in parser.items('core')), 'CACHE_CONFIG_NOT_CONTROLLED')


def request(doc, allowed, prefixes=()):
    require(isinstance(doc, dict) and doc.get('schema') == 'quant-fabric/github-delivery-request/1', 'REQUEST_SCHEMA')
    require(doc.get('repository') == REPO and type(doc.get('repository_id')) is int and doc['repository_id'] == REPO_ID,
            'REPOSITORY_MISMATCH')
    require(doc.get('scope') == 'engineering_custody_only' and doc.get('production_execution') is False, 'SCOPE_MISMATCH')
    task(doc.get('task_id'))
    source_branch = branch(doc.get('branch'))
    require(all(prefix == 'codex/' for prefix in prefixes), 'INVALID_BRANCH_PREFIX_POLICY')
    require(source_branch in allowed or any(source_branch.startswith(prefix) for prefix in prefixes), 'BRANCH_NOT_ALLOWED')
    pin(doc.get('commit'), 40)
    pin(doc.get('manifest_sha256'), 64)
    safe_path(doc.get('manifest_path'))
    return doc


class Git:
    def __init__(self, cache, env=None, deadline=None, private_group=True):
        self.cache = Path(cache)
        self.env = env or {**clean_git_env(os.environ), 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
                           'GIT_TERMINAL_PROMPT': '0'}
        self.deadline = deadline or time.monotonic()+45
        self.private_group = private_group

    def run(self, *args, data=None, limit=MAX_TOTAL, check=True, extra_env=None):
        remaining = min(20, self.deadline-time.monotonic())
        require(remaining > 0, 'CYCLE_TIMEOUT')
        if self.cache.name.endswith('.git') and not (self.cache.parent/'.git').exists():
            cache_config_guard(self.cache)
        code, raw = bounded_process(
            ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'protocol.file.allow=never',
             '--git-dir='+str(self.cache), *args], {**self.env, **(extra_env or {})}, remaining, limit,
            cache=self.cache if args[0] in ('fetch', 'init') else None, data=data, private_group=self.private_group)
        if check:
            require(code == 0, 'GIT_OPERATION_FAILED')
        return code, raw

    def blob(self, commit, name):
        safe_path(name)
        _, meta = self.run('ls-tree', '-z', commit, '--', name, limit=1024)
        parts = meta.rstrip(b'\x00').split(b'\t')
        require(len(parts) == 2 and parts[1].decode() == name, 'BLOB_MISSING')
        mode, kind, oid = parts[0].decode().split()
        require(mode in ('100644', '100755') and kind == 'blob', 'UNSAFE_GIT_MODE')
        _, size = self.run('cat-file', '-s', oid, limit=100)
        require(int(size) <= MAX_FILE, 'FILE_LIMIT')
        return self.run('cat-file', 'blob', oid, limit=MAX_FILE)[1]

    def ancestor(self, older, newer):
        return self.run('merge-base', '--is-ancestor', older, newer, check=False)[0] == 0


def validate_packet(git, doc):
    raw = git.blob(doc['commit'], doc['manifest_path'])
    require(digest(raw) == doc['manifest_sha256'], 'MANIFEST_HASH_MISMATCH')
    manifest = parse(raw)
    require(isinstance(manifest, dict) and manifest.get('schema') in SCHEMAS, 'MANIFEST_SCHEMA')
    require(manifest.get('repository') == REPO and type(manifest.get('repository_id')) is int
            and manifest['repository_id'] == REPO_ID, 'REPOSITORY_MISMATCH')
    require(manifest.get('task_id') == doc['task_id'], 'TASK_MISMATCH')
    require(manifest.get('scope') == 'engineering_custody_only' and manifest.get('production_execution') is False,
            'SCOPE_MISMATCH')
    source = pin(manifest.get('commit'), 40)
    require(git.ancestor(source, doc['commit']), 'MANIFEST_COMMIT_NOT_ANCESTOR')
    tree = pin(manifest.get('tree'), 40)
    require(git.run('rev-parse', source+'^{tree}', limit=100)[1].decode().strip() == tree, 'TREE_MISMATCH')
    entries = manifest.get('files')
    require(isinstance(entries, list) and 0 < len(entries) <= MAX_FILES, 'FILE_SET_LIMIT')
    files = {}
    total = 0
    for entry in entries:
        require(isinstance(entry, dict), 'INVALID_ENTRY')
        name = safe_path(entry.get('path'))
        require(name not in files and name != doc['manifest_path'], 'DUPLICATE_PATH')
        require(type(entry.get('size_bytes')) is int and 0 <= entry['size_bytes'] <= MAX_FILE, 'SIZE_MISMATCH')
        pin(entry.get('sha256'), 64)
        body = git.blob(doc['commit'], name)
        require(len(body) == entry['size_bytes'] and digest(body) == entry['sha256'], 'FILE_HASH_MISMATCH')
        # Final evidence commits can contain an older packet; both versions must agree.
        require(body == git.blob(source, name), 'NESTED_PACKET_CHANGED')
        total += len(body)
        require(total <= MAX_TOTAL, 'PACKET_LIMIT')
        files[name] = body
    return raw, files, source


def verify_stage(path, doc, manifest_raw, files):
    require(read_file(path/'request.json') == encode(doc), 'STAGED_REQUEST_CHANGED')
    require(read_file(path/'manifest.json') == manifest_raw, 'STAGED_MANIFEST_CHANGED')
    expected = {'request.json', 'manifest.json', *('payload/'+name for name in files)}
    actual = set()
    for root, dirs, names in os.walk(path, followlinks=False):
        for name in dirs+names:
            no_links(Path(root)/name)
        actual.update((Path(root)/name).relative_to(path).as_posix() for name in names)
    require(actual == expected, 'STAGED_FILE_SET_CHANGED')
    for name, raw in files.items():
        require(read_file(path/'payload'/name) == raw, 'STAGED_BYTES_CHANGED')


def verify_receipt(receipt, doc, source, file_count):
    identity = digest(encode(doc))
    expected = {'schema': 'quant-fabric/hub-github-custody-receipt/1', 'delivery_identity': identity,
                'task_id': doc['task_id'], 'repository': REPO, 'repository_id': REPO_ID,
                'branch': doc['branch'], 'commit': doc['commit'], 'packet_commit': source,
                'manifest_sha256': doc['manifest_sha256'], 'producer': 'cloud-hub-01',
                'status': 'STAGED_VERIFIED_NOT_ACCEPTED', 'verified_files': file_count,
                'production_execution': False, 'independent_acceptance': False,
                'economic_evidence_created': False}
    require(isinstance(receipt, dict) and set(receipt) == set(expected)|{'received_at_utc'}
            and all(type(receipt.get(k)) is type(v) and receipt[k] == v for k, v in expected.items()),
            'RECEIPT_CONFLICT')
    observed = datetime.fromisoformat(receipt['received_at_utc'])
    require(observed.tzinfo is not None and observed <= datetime.now(timezone.utc), 'RECEIPT_TIME_INVALID')


def feedback_tip(git):
    """Read one stable snapshot of the original feedback branch."""
    _, refs = git.run('ls-remote', '--heads', REMOTE, 'refs/heads/'+FEEDBACK, limit=1024)
    if not refs.strip():
        return None
    fields = refs.decode().split()
    require(len(fields) == 2 and fields[1] == 'refs/heads/'+FEEDBACK, 'FEEDBACK_REF_CONFLICT')
    tip = pin(fields[0], 40)
    git.run('fetch', '--no-tags', REMOTE, 'refs/heads/'+FEEDBACK+':refs/remotes/feedback', limit=1024)
    fetched = git.run('rev-parse', 'refs/remotes/feedback', limit=100)[1].decode().strip()
    require(fetched == tip, 'FEEDBACK_HEAD_CHANGED')
    return tip


def feedback_blob(git, commit, name):
    # The receipt name is locally derived, never a packet-supplied Git path.
    require(re.fullmatch(r'receipts/[0-9a-f]{64}\.json', name), 'INVALID_FEEDBACK_PATH')
    _, meta = git.run('ls-tree', '-z', commit, '--', name, limit=1024)
    if not meta:
        return None
    parts = meta.rstrip(b'\x00').split(b'\t')
    require(len(parts) == 2 and parts[1].decode() == name, 'FEEDBACK_BLOB_CONFLICT')
    mode, kind, oid = parts[0].decode().split()
    require(mode == '100644' and kind == 'blob', 'FEEDBACK_BLOB_MODE')
    pin(oid, 40)
    return git.run('show', commit+':'+name, limit=MAX_FILE)[1]


def immutable_feedback_receipt(git, tip, identity):
    """Bind receipt bytes to their unique creation commit on the real branch."""
    if tip is None:
        return None
    name = 'receipts/'+pin(identity, 64)+'.json'
    raw = feedback_blob(git, tip, name)
    if raw is None:
        return None
    history = git.run('log', '-2', '--full-history', '--format=%H', tip, '--', name, limit=100)[1].decode().split()
    require(len(history) == 1, 'FEEDBACK_RECEIPT_NOT_IMMUTABLE')
    origin = pin(history[0], 40)
    require(git.ancestor(origin, tip), 'FEEDBACK_ORIGIN_OUTSIDE_BRANCH')
    require(feedback_blob(git, origin, name) == raw, 'FEEDBACK_RECEIPT_CHANGED')
    parents = git.run('rev-list', '--parents', '-n', '1', origin, limit=256)[1].decode().split()
    require(len(parents) in (1, 2) and parents[0] == origin, 'FEEDBACK_ORIGIN_SHAPE')
    if len(parents) == 2:
        pin(parents[1], 40)
        require(feedback_blob(git, parents[1], name) is None, 'FEEDBACK_RECEIPT_NOT_IMMUTABLE')
    return origin, raw


def completed_delivery(doc, state, git, snapshot):
    """Trust only the original completed custody evidence, never queue position."""
    identity = digest(encode(doc))
    receipt_path = state/'receipts'/(identity+'.json')
    published_path = state/'published'/(identity+'.json')
    destination = state/'staged'/identity
    # Missing evidence is pending recovery through the existing stage/publish path.
    if not (receipt_path.exists() and published_path.exists() and destination.exists()):
        return None
    published = parse(read_file(published_path, 4096))
    require(isinstance(published, dict) and set(published) == {'feedback_commit'}, 'PUBLISHED_MARKER_CONFLICT')
    feedback = pin(published['feedback_commit'], 40)
    raw = read_file(destination/'manifest.json')
    require(digest(raw) == doc['manifest_sha256'], 'MANIFEST_HASH_MISMATCH')
    manifest = parse(raw)
    require(isinstance(manifest, dict) and manifest.get('schema') in SCHEMAS, 'MANIFEST_SCHEMA')
    require(manifest.get('repository') == REPO and type(manifest.get('repository_id')) is int
            and manifest['repository_id'] == REPO_ID, 'REPOSITORY_MISMATCH')
    require(manifest.get('task_id') == doc['task_id'], 'TASK_MISMATCH')
    require(manifest.get('scope') == 'engineering_custody_only' and manifest.get('production_execution') is False,
            'SCOPE_MISMATCH')
    source = pin(manifest.get('commit'), 40)
    pin(manifest.get('tree'), 40)
    entries = manifest.get('files')
    require(isinstance(entries, list) and 0 < len(entries) <= MAX_FILES, 'FILE_SET_LIMIT')
    files, total = {}, 0
    for entry in entries:
        require(isinstance(entry, dict), 'INVALID_ENTRY')
        name = safe_path(entry.get('path'))
        require(name not in files and name != doc['manifest_path'], 'DUPLICATE_PATH')
        require(type(entry.get('size_bytes')) is int and 0 <= entry['size_bytes'] <= MAX_FILE, 'SIZE_MISMATCH')
        pin(entry.get('sha256'), 64)
        body = read_file(destination/'payload'/name)
        require(len(body) == entry['size_bytes'] and digest(body) == entry['sha256'], 'FILE_HASH_MISMATCH')
        total += len(body)
        require(total <= MAX_TOTAL, 'PACKET_LIMIT')
        files[name] = body
    verify_stage(destination, doc, raw, files)
    receipt_raw = read_file(receipt_path)
    verify_receipt(parse(receipt_raw), doc, source, len(files))
    witness = immutable_feedback_receipt(git, snapshot(), identity)
    require(witness is not None, 'FEEDBACK_RECEIPT_UNCONFIRMED')
    origin, remote_raw = witness
    require(feedback == origin, 'FEEDBACK_COMMIT_BINDING_CONFLICT')
    require(receipt_raw == remote_raw, 'FEEDBACK_RECEIPT_BYTES_CONFLICT')
    return {'delivery_identity': identity, 'feedback_commit': feedback,
            'status': 'STAGED_VERIFIED_NOT_ACCEPTED'}


def select_pending(entries, allowed, prefixes, state, deadline, git):
    """Validate every identity before dispatch; retain all queue entries."""
    identities, pending, completed = {}, [], []
    observed = []
    def snapshot():
        if not observed:
            observed.append(feedback_tip(git))
        return observed[0]
    for entry in entries:
        require(time.monotonic() < deadline, 'CYCLE_TIMEOUT')
        doc = request(entry, allowed, prefixes)
        identity = digest(encode(doc))
        prior = identities.get(doc['task_id'])
        require(prior is None or prior == identity, 'TASK_IDENTITY_CONFLICT')
        identities[doc['task_id']] = identity
        binding = state/'bindings'/(doc['task_id']+'.json')
        if binding.exists():
            require(parse(read_file(binding))['delivery_identity'] == identity, 'TASK_IDENTITY_CONFLICT')
        if prior is not None:
            continue
        done = completed_delivery(doc, state, git, snapshot)
        if done is None:
            pending.append(doc)
        else:
            require(binding.exists(), 'COMPLETED_BINDING_MISSING')
            completed.append(done)
    require(time.monotonic() < deadline, 'CYCLE_TIMEOUT')
    return (pending[0] if pending else None), completed


def stage(git, doc, state, reports):
    raw, files, source = validate_packet(git, doc)
    identity = digest(encode(doc))
    binding = state/'bindings'/ (doc['task_id']+'.json')
    if binding.exists():
        require(parse(read_file(binding))['delivery_identity'] == identity, 'TASK_IDENTITY_CONFLICT')
    else:
        atomic(binding, encode({'delivery_identity': identity}))
    destination = state/'staged'/identity
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix='.partial-', dir=destination.parent))
        try:
            atomic(tmp/'request.json', encode(doc))
            atomic(tmp/'manifest.json', raw)
            for name, body in files.items():
                atomic(tmp/'payload'/name, body)
            verify_stage(tmp, doc, raw, files)
            os.rename(tmp, destination)
            sync_directory(destination.parent)
        finally:
            if tmp.exists():
                shutil.rmtree(tmp)
    verify_stage(destination, doc, raw, files)
    receipt_path = state/'receipts'/(identity+'.json')
    if receipt_path.exists():
        receipt = parse(read_file(receipt_path))
        verify_receipt(receipt, doc, source, len(files))
    else:
        receipt = {'schema': 'quant-fabric/hub-github-custody-receipt/1', 'delivery_identity': identity,
                   'task_id': doc['task_id'], 'repository': REPO, 'repository_id': REPO_ID,
                   'branch': doc['branch'], 'commit': doc['commit'], 'packet_commit': source,
                   'manifest_sha256': doc['manifest_sha256'], 'producer': 'cloud-hub-01',
                   'received_at_utc': datetime.now(timezone.utc).isoformat(),
                   'status': 'STAGED_VERIFIED_NOT_ACCEPTED', 'verified_files': len(files),
                   'production_execution': False, 'independent_acceptance': False,
                   'economic_evidence_created': False}
        atomic(receipt_path, encode(receipt))
    # Registry discovery is a dependency, never a new release or economic decision.
    attachment = {**receipt, 'registry_role': 'PACKAGE_MANIFEST_DEPENDENCY',
                  'staged_path': str(destination), 'files': [
                      {'path': str(destination/'payload'/name), 'sha256': digest(body), 'bytes': len(body)}
                      for name, body in files.items()]}
    atomic(reports/identity/'manifest.json', encode(attachment))
    atomic(reports/identity/'receipt.json', encode(receipt))
    return receipt


def publish(git, receipt, state):
    name = 'receipts/'+receipt['delivery_identity']+'.json'
    raw = encode(receipt)
    parent = feedback_tip(git)
    if parent:
        witness = immutable_feedback_receipt(git, parent, receipt['delivery_identity'])
        if witness is not None:
            origin, previous = witness
            if previous != raw:
                remote_receipt = parse(previous)
                require(isinstance(remote_receipt, dict) and set(remote_receipt) == set(receipt)
                        and all(type(remote_receipt[k]) is type(v) and remote_receipt[k] == v
                                for k, v in receipt.items() if k != 'received_at_utc'), 'FEEDBACK_IDENTITY_CONFLICT')
                observed = datetime.fromisoformat(remote_receipt['received_at_utc'])
                require(observed.tzinfo is not None and observed <= datetime.now(timezone.utc), 'RECEIPT_TIME_INVALID')
                # Recover a local receipt lost after an already successful remote push.
                receipt.clear()
                receipt.update(remote_receipt)
                atomic(state/'receipts'/(receipt['delivery_identity']+'.json'), previous)
            atomic(state/'published'/(receipt['delivery_identity']+'.json'), encode({'feedback_commit': origin}))
            return origin
    index = state/'feedback.index'
    if index.exists():
        index.unlink()
    env = {'GIT_INDEX_FILE': str(index), 'GIT_AUTHOR_NAME': 'cloud-hub-01 custody',
           'GIT_AUTHOR_EMAIL': 'custody@quant-fabric.invalid', 'GIT_COMMITTER_NAME': 'cloud-hub-01 custody',
           'GIT_COMMITTER_EMAIL': 'custody@quant-fabric.invalid'}
    git.run('read-tree', parent if parent else '--empty', extra_env=env)
    blob = git.run('hash-object', '-w', '--stdin', data=raw, limit=100)[1].decode().strip()
    git.run('update-index', '--add', '--cacheinfo', '100644,'+blob+','+name, extra_env=env)
    tree = git.run('write-tree', extra_env=env, limit=100)[1].decode().strip()
    args = ['commit-tree', tree]+(['-p', parent] if parent else [])
    commit = git.run(*args, data=b'Hub verified engineering custody receipt\n', extra_env=env, limit=100)[1].decode().strip()
    git.run('push', REMOTE, commit+':refs/heads/'+FEEDBACK, limit=1024)
    # A push timeout may have committed; retry discovers same immutable receipt.
    atomic(state/'published'/(receipt['delivery_identity']+'.json'), encode({'feedback_commit': commit}))
    return commit


@contextmanager
def locked(state):
    no_links(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (state/'receiver.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('RECEIVER_BUSY')
        yield


def state_poll_deadline():
    deadline=time.monotonic()+45
    # Set only by fixed parent launcher; includes earlier observer/startup time.
    outer=globals().get('_state_outer_deadline')
    if outer is not None:
        require(type(outer) is float and outer>time.monotonic(),'ORIGINAL_OUTER_DEADLINE_EXPIRED')
        deadline=min(deadline,outer-2)
    require(deadline>time.monotonic(),'ORIGINAL_POLL_BUDGET_EXHAUSTED')
    return deadline


def run(config):
    require(config.get('schema') == 'quant-fabric/hub-github-receiver-config/1', 'CONFIG_SCHEMA')
    require(config.get('enabled') is True and config.get('production_execution') is False, 'RECEIVER_DISABLED')
    state = Path(config['state_dir']).absolute()
    reports = Path(config['reports_dir']).absolute()
    no_links(reports)
    with locked(state):
        status_path = state/'latest.json'
        prior = parse(read_file(status_path)) if status_path.exists() else {}
        interval = config.get('minimum_poll_seconds', 300)
        require(type(interval) is int and 300 <= interval <= 86400, 'INVALID_INTERVAL')
        if time.time()-prior.get('attempt_epoch', 0) < interval:
            return {'status': 'POLL_INTERVAL_NOT_DUE', 'production_execution': False, 'economic_evidence_created': False}
        status = {'attempt_epoch': time.time(), 'status': 'RUNNING', 'trigger': os.environ.get('QF_DELIVERY_TRIGGER', 'manual'),
                  'production_execution': False, 'economic_evidence_created': False}
        atomic(status_path, encode(status))
        try:
            key = Path(config['identity_file']).absolute()
            hosts = Path(config['known_hosts_file']).absolute()
            no_links(key)
            no_links(hosts)
            require(key.is_file() and stat.S_IMODE(key.stat().st_mode) & 0o077 == 0, 'PRIVATE_KEY_PERMISSIONS')
            # Paths are config, not request content; prohibit shell characters in SSH command.
            require(all(re.fullmatch(r'/[A-Za-z0-9_./-]+', str(p)) for p in (key, hosts)), 'INVALID_AUTH_PATH')
            ssh = ('ssh -F /dev/null -p 443 -i '+str(key)+' -o IdentitiesOnly=yes -o BatchMode=yes'
                   ' -o StrictHostKeyChecking=yes -o CheckHostIP=no -o UserKnownHostsFile='+str(hosts)
                   +' -o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=1')
            env = {**clean_git_env(os.environ), 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
                   'GIT_TERMINAL_PROMPT': '0', 'GIT_SSH_COMMAND': ssh}
            supervised = (os.environ.get('QF_RECEIVER_SUPERVISED_GROUP') == '1' and
                          os.environ.get('QF_RECEIVER_SUPERVISOR_PID') == str(os.getppid()) and
                          os.getpgrp() == os.getpid())
            git = Git(state/'cache.git', env=env, deadline=state_poll_deadline(), private_group=not supervised)
            require(shutil.disk_usage(state).free >= 256_000_000, 'RECOVERY_SPACE_LOW')
            if not git.cache.exists():
                git.run('init', '--bare', str(git.cache), limit=1024)
            control = branch(config['request_branch'])
            git.run('fetch', '--no-tags', REMOTE, 'refs/heads/'+control+':refs/remotes/control', limit=1024)
            control_commit = git.run('rev-parse', 'refs/remotes/control', limit=100)[1].decode().strip()
            queue = parse(git.blob(control_commit, config['request_path']))
            require(isinstance(queue, dict) and queue.get('schema') == 'quant-fabric/github-delivery-queue/1' and
                    isinstance(queue.get('requests'), list) and len(queue['requests']) <= 8, 'INVALID_QUEUE')
            allowed = [branch(b) for b in config['allowed_source_branches']]
            selected, completed = select_pending(queue['requests'], allowed,
                config.get('allowed_source_branch_prefixes', []), state, git.deadline, git)
            results = []
            for doc in (() if selected is None else (selected,)):
                git.run('fetch', '--no-tags', REMOTE, delivery_refspec(doc['branch']), limit=1024)
                head = git.run('rev-parse', 'refs/remotes/delivery', limit=100)[1].decode().strip()
                require(git.ancestor(doc['commit'], head) and git.ancestor(ANCHOR, doc['commit']), 'COMMIT_OUTSIDE_VERIFIED_LINEAGE')
                require(shutil.disk_usage(state).free >= 256_000_000, 'RECOVERY_SPACE_LOW')
                receipt = stage(git, doc, state, reports)
                feedback = publish(git, receipt, state)
                stage(git, doc, state, reports)
                results.append({'delivery_identity': receipt['delivery_identity'], 'feedback_commit': feedback,
                                'status': receipt['status']})
            status.update(status='COMPLETED', control_commit=control_commit, deliveries=results,
                          already_completed=completed)
            if 'state_request' in queue:
                try:
                    import sys
                    from state_gateway import handle
                    status['readonly_state'] = handle(sys.modules[__name__], git, config, queue, control_commit)
                except Exception as exc:
                    status['readonly_state'] = {'status':'FAILED_CLOSED_OR_UNKNOWN',
                        'reason':'STATE_COMPANION_UNAVAILABLE', 'error_class':type(exc).__name__}
        except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
            status.update(status='FAILED_CLOSED', reason=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        atomic(status_path, encode(status))
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        result = run(parse(read_file(Path(args.config))))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        result = {'status': 'FAILED_CLOSED', 'reason': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}
    print(json.dumps(result, sort_keys=True))
    return 1 if result['status'] == 'FAILED_CLOSED' else 0


if __name__ == '__main__':
    raise SystemExit(main())
