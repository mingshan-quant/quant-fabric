"""Bounded code-only wrapper. Local checks are default; no remote transport.

Only Main may separately stage and invoke this on Hub. The wrapper neither
registers an allocation nor grants production/economic/canonical acceptance.
"""
import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import time
import types

sys.dont_write_bytecode = True
import pins as P


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def physical(path, *, single=True):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'nonphysical:' + str(path))
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and (not single or info.st_nlink == 1), 'not_single_regular:' + str(path))
    return info


def read(path, pin=None, limit=2097152, *, single=True):
    info = physical(path, single=single)
    require(info.st_size <= limit, 'file_bound:' + str(path))
    raw = Path(path).read_bytes()
    require(len(raw) <= limit and (pin is None or digest(raw) == pin), 'hash_drift:' + str(path))
    return raw


def sha(path):
    return digest(read(path))


def load_release(path, pin=None, *, production=False):
    if production:
        require(re.fullmatch('[0-9a-f]{64}', pin or ''), 'explicit_manifest_sha256_required')
    raw = read(path, pin)
    value = json.loads(raw)
    require(value['schema_version'] == 'r9_deploy_code_manifest_v1', 'release_schema')
    require(set(value['replacements']) == set(P.BEFORE) and set(value['additions']) == P.ADDITION_NAMES,
            'release_exact_seven_only')
    require(value['additions']['10_scripts/research_material_contract.py'] == P.MATERIAL_SHA,
            'unchanged_R2_material_required')
    require(all(re.fullmatch('[0-9a-f]{64}', h) for h in
                [*value['replacements'].values(), *value['additions'].values(),
                 value['patch_sha256'], value['verification_sha256']]), 'release_full_hashes')
    if production:
        require(value['status'] == 'REVIEWED_FINAL_CANDIDATE', 'final_candidate_review_pending_no_deploy')
        review = value['review']
        require(isinstance(review, dict) and set(review) == {'path', 'sha256'}
                and re.fullmatch('[0-9a-f]{64}', review['sha256']), 'final_review_reference_required')
        read(Path(review['path']), review['sha256'])
    # Preserve the fixed exchange order, independent of JSON object ordering.
    P.REPLACEMENTS = {p: value['replacements'][p] for p in P.BEFORE}
    P.ADDITIONS = value['additions']
    P.NEW = P.REPLACEMENTS[P.SUPPLY]
    P.FINAL_PATCH, P.FINAL_VERIFICATION = value['patch_sha256'], value['verification_sha256']
    P.CONSUMER_VERSION = value['consumer_version']
    P.RELEASE = {'path': str(path), 'sha256': digest(raw), 'status': value['status'], 'review': value['review']}
    return value


def load(path, pin, name):
    raw = read(path, pin)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def create(path, raw, mode=0o600, owner=None):
    require(path.parent.resolve(strict=True) == path.parent, 'nonphysical_parent')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fchmod(stream.fileno(), mode)
        if owner is not None:
            os.fchown(stream.fileno(), *owner)
        os.fsync(stream.fileno())
    sync_dir(path.parent)
    return {'path': str(path), 'sha256': digest(raw), 'bytes': len(raw)}


def error(exc):
    return {'type': type(exc).__name__, 'reason': str(exc)}


class Journal:
    def __init__(self, directory):
        self.directory = directory
        self.errors = []

    def record(self, name, value):
        try:
            return create(self.directory / name, encoded(value))
        except BaseException as exc:
            record = {'receipt_write_failed': str(self.directory / name), 'error': error(exc), 'value': value}
            self.errors.append(record)
            print(json.dumps(record, sort_keys=True), file=sys.stderr, flush=True)
            raise

    def retain(self, name, value):
        try:
            self.record(name, value)
            return True
        except BaseException:
            return False


def healthy(services):
    return set(services) == set(P.UNITS) and all(
        row.get('ActiveState') == 'active' and row.get('SubState') == 'running'
        and str(row.get('MainPID', '')).isdigit() and int(row['MainPID']) > 1
        for row in services.values())


def transport_mux_proof(proc, argv, groups):
    path = P.ROOT / '06_services/cloud-hub-api/worker_transport_mux.py'
    if argv != [str(P.PYTHON).encode(), str(path).encode(), b'']:
        return None
    owner = '/system.slice/cloud-hub-worker-transport-mux.service'
    if not any(len(parts := line.split(':', 2)) == 3 and parts[2] == owner
               for line in groups.splitlines()):
        return None
    # Main reviewed this exact stdlib-only opaque relay; other API Python stays fenced.
    pin = '8c33cd0304d88151fe82326de683139a1f6cf3c0d5f986b67cbc7f97862fe7b8'
    try:
        raw = read(path, pin, limit=8064)
        source_mtime = path.stat().st_mtime_ns
    except FileNotFoundError as exc:
        raise RuntimeError('mux_source_missing_not_process_exit') from exc
    exe = os.readlink(proc / 'exe')
    require(exe == str(P.ROOT / '06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'),
            'mux_interpreter_drift')
    env = (proc / 'environ').read_bytes().split(b'\0')
    require(not any(item.partition(b'=')[0] in
                    {b'PYTHONPATH', b'PYTHONHOME', b'PYTHONSTARTUP', b'PYTHONINSPECT'} for item in env),
            'mux_python_startup_override')
    identity = pid_identity(proc.name)
    require(identity is not None, 'mux_identity_disappeared_retry_readonly')
    return {'pid': int(proc.name), 'start_ticks': identity, 'role': 'PINNED_OPAQUE_TRANSPORT_NOT_RESEARCH_LOADER',
            'argv': [arg.decode() for arg in argv[:-1]], 'cgroup': groups.splitlines(), 'exe': exe,
            'source': {'path': str(path), 'sha256': pin, 'bytes': len(raw), 'mtime_ns': source_mtime},
            'python_startup_overrides_absent': True, 'drain_excluded': True}


def qualify_receipts(directory):
    values = {name: read(directory / name, pin) for name, pin in P.RECEIPTS.items()}
    summary, restoration, execution, output, before, drained = (
        json.loads(values[name + '.json']) for name in
        ('summary', 'restoration', 'execution', 'stdout', 'before', 'drained'))
    require(summary['status'] == 'REPLAY_QUALIFIED_NOT_DEPLOYED' and summary['error'] is None
            and summary['restoration'] == restoration and summary['self_acceptance'] is False
            and summary['production_mutation_performed'] is False, 'unqualified_replay')
    require(restoration['status'] == 'BASELINE_RESTORED' and not restoration['restoration_errors']
            and restoration['production_bytes_unchanged'] is True and healthy(restoration['services']),
            'unqualified_restoration')
    require(summary['restoration_receipt']['error'] is None and
            summary['restoration_receipt']['receipt']['sha256'] == P.RECEIPTS['restoration.json'],
            'restoration_receipt_binding')
    require(execution['exit_code'] == 0 and output['status'] == 'READ_ONLY_HISTORICAL_REPLAY'
            and output['runtime_manifest_sha256'] == P.RECEIPTS['runtime.json'], 'replay_execution_binding')
    for name in ('stdout', 'stderr'):
        suffix = '.json' if name == 'stdout' else '.txt'
        require(execution[name]['sha256'] == P.RECEIPTS[name + suffix], 'execution_stream_binding')
    require(drained['active_tasks'] == [] and drained['consumer_processes'] == []
            and drained['locks'] == [str(p) for p in P.OUTER_LOCKS + P.INNER_LOCKS], 'historic_drain_binding')
    protected = before['protected']
    require(all(row['sha256'] == row['expected'] == protected[path]
                for path, row in restoration['protected_identities'].items())
            and set(protected) == set(restoration['protected_identities']), 'historic_protected_binding')
    return protected


def snapshot(snapshot_dir):
    spec = json.loads(read(snapshot_dir / 'snapshot.json', P.SNAPSHOT))
    require(spec['schema_version'] == 'research_supply_code_snapshot_v1' and len(spec['sources']) == 53,
            'exact_53_sources_required')
    refs = {}
    for row in spec['sources']:
        path = Path(row['path'])
        require(len(path.parts) == 2 and path.parts[0] == '10_scripts' and path.suffix == '.py'
                and path.stem.isidentifier() and row['path'] not in refs, 'snapshot_path')
        read(snapshot_dir / path, row['sha256'])
        refs[row['path']] = row['sha256']
    require({p.name for p in (snapshot_dir / '10_scripts').iterdir()} == {Path(p).name for p in refs},
            'snapshot_extra_files')
    require(refs[P.SUPPLY] == P.OLD, 'snapshot_old_supply')
    return refs


def candidate_source(path, target=None, final=None):
    target, final = target or P.TARGET, final or P.FINAL
    return (target if Path(path).name == 'research_material_contract.py' else final) / path


def candidate(target, final=None):
    final = final or target.parent / 'allocation-integration-r1'
    for path, pin in {P.SUPPLY: P.R2_NEW,
                      '10_scripts/research_supply_versions.py': P.R2_VERSIONS}.items():
        read(target / path, pin)
    refs = {**P.REPLACEMENTS, **P.ADDITIONS}
    for path, pin in refs.items():
        read(candidate_source(path, target, final), pin)
    read(final / 'production-from-actual53.patch', P.FINAL_PATCH)
    verification_path = Path(P.RELEASE['path']).parent / 'candidate-verification.json'
    verification = json.loads(read(verification_path, P.FINAL_VERIFICATION))
    require(verification['actual53_snapshot_sha256'] == P.SNAPSHOT
            and verification['patches']['production-from-actual53.patch'] == P.FINAL_PATCH
            and verification['protected_sources_unchanged'] is True
            and all(row['exit_code'] == 0 for row in verification['tests'] + verification['patch_checks']),
            'candidate_verification_not_complete')
    changes = {row['path']: row for row in verification['changes'] if row['basis'] == 'actual53'}
    require(set(changes) == set(refs) and all(changes[p]['candidate_sha256'] == h and
            changes[p]['original_sha256'] == P.BEFORE.get(p) for p, h in refs.items()), 'final_named_scope_drift')
    read(target / 'atomic_code_exchange.py', P.ATOMIC_SHA)
    read(target / 'replay_frozen07.py', P.REPLAY_SHA)
    for name, pin in P.DESCRIPTORS.items():
        read(target / 'fixtures' / name, pin)
    return refs


def local_check(r9):
    if P.RELEASE is None:
        load_release(Path(__file__).parent / 'candidate-manifest.pending.json')
    if P.RELEASE['status'] == 'REVIEWED_FINAL_CANDIDATE':
        candidate(r9 / 'versioned-integration-r2')
    refs = snapshot(r9 / 'hub-versioned-source/snapshot')
    protected = qualify_receipts(r9 / 'hub-qualified-replay-r3/versioned-integration-r2/qualification-01')
    require(all(protected[str(P.ROOT / path)] == pin for path, pin in refs.items()), 'snapshot_receipt_mismatch')
    read(r9 / 'hub-versioned-source/api-main.py', P.API_SHA)
    read(r9 / 'hub-versioned-source/consumer-source-trace.json', P.TRACE_SHA)
    read(r9.parent / 'site_window_checked.py', P.H_SHA)
    read(r9.parent / 'governance-final-r4/governance_window.py', P.G_SHA)
    return {'status': 'LOCAL_BASELINE_VERIFIED_FINAL_CANDIDATE_PENDING' if P.RELEASE['status'] !=
            'REVIEWED_FINAL_CANDIDATE' else 'LOCAL_INPUTS_VERIFIED_NOT_DEPLOYED', 'source_count': len(refs),
            'historical_replay_rerun': False, 'hub_calls': 0, 'production_acceptance': False,
            'final_replacements': P.REPLACEMENTS, 'final_additions': P.ADDITIONS}


def install_additive(source, destination, temporary, pin, metadata):
    raw = read(source, pin)
    if os.path.lexists(destination):
        read(destination, pin)
        return 'EXACT_ALREADY_PRESENT'
    create(temporary, raw, stat.S_IMODE(metadata.st_mode), (metadata.st_uid, metadata.st_gid))
    try:
        os.link(temporary, destination, follow_symlinks=False)
        sync_dir(destination.parent)
    finally:
        # Only remove the temporary name we created; never unlink a live helper.
        if temporary.exists():
            temporary.unlink()
            sync_dir(temporary.parent)
    read(destination, pin)
    return 'ADDED_NO_OVERWRITE'


def code_pair(root, staged):
    return sha(root / P.SUPPLY), sha(staged) if os.path.lexists(staged) else None


def change_code(root, staged, atomic, state, registry_pin):
    expected = (P.OLD, P.NEW) if state == 'new' else (P.NEW, P.OLD)
    require(code_pair(root, staged) == expected, 'exchange_pair_drift')
    atomic.exchange(root, staged, live_sha256=expected[0], staged_sha256=expected[1],
                    registry_sha256=registry_pin)
    require(code_pair(root, staged) == expected[::-1], 'exchange_postimage_drift')


def recover_code(root, staged, atomic, registry_pin):
    live = sha(root / P.SUPPLY)
    require(live in (P.OLD, P.NEW), 'unknown_live_no_blind_recovery')
    if live == P.NEW:
        require(code_pair(root, staged) == (P.NEW, P.OLD), 'unknown_pair_no_blind_recovery')
        try:
            change_code(root, staged, atomic, 'old', registry_pin)
        except BaseException:
            # renameat2 may have succeeded before directory fsync failed.
            require(code_pair(root, staged) == (P.OLD, P.NEW), 'rollback_not_completed')
    # An interrupted stage creation cannot justify modifying a known old live
    # inode. Leave any partial stage as evidence and restore services on old.
    sync_dir((root / P.SUPPLY).parent)
    sync_dir(staged.parent)
    require(code_pair(root, staged)[0] == P.OLD, 'old_not_restored')


def stage_path(run, path):
    return run / ('supply.exchange.py' if path == P.SUPPLY else Path(path).name + '.exchange')


def exchange_named(root, run, path, atomic, state, registry_pin):
    require(path in P.REPLACEMENTS and state in ('old', 'new'), 'unnamed_exchange_forbidden')
    staged, live = stage_path(run, path), root / path
    expected = (P.BEFORE[path], P.REPLACEMENTS[path])
    if state == 'old':
        expected = expected[::-1]
    read(live, expected[0]); read(staged, expected[1])
    if path == P.SUPPLY:
        atomic.exchange(root, staged, live_sha256=expected[0], staged_sha256=expected[1], registry_sha256=registry_pin)
    else:
        registry = json.loads(read(root / P.REGISTRY, registry_pin))['development_supply']
        require(registry.get('enabled') is True and registry.get('path') == atomic.OLD_POLICY
                and registry.get('sha256') == atomic.OLD_POLICY_SHA, 'old_policy_exchange_fence')
        read(root / atomic.OLD_POLICY, atomic.OLD_POLICY_SHA)
        require(sys.platform == 'linux' and live.stat().st_dev == staged.stat().st_dev
                and live.stat().st_ino != staged.stat().st_ino, 'linux_distinct_same_filesystem')
        # Same reviewed syscall as atomic_code_exchange, restricted to the three
        # additional named files. The supply file still uses that helper itself.
        libc = atomic.ctypes.CDLL(None, use_errno=True)
        rename = getattr(libc, 'renameat2', None)
        require(rename is not None, 'atomic_exchange_unavailable_no_fallback')
        rename.argtypes = [atomic.ctypes.c_int, atomic.ctypes.c_char_p, atomic.ctypes.c_int,
                           atomic.ctypes.c_char_p, atomic.ctypes.c_uint]
        rename.restype = atomic.ctypes.c_int
        if rename(-100, os.fsencode(live), -100, os.fsencode(staged), 2) != 0:
            raise OSError(atomic.ctypes.get_errno(), 'atomic named exchange:' + path)
        sync_dir(live.parent)
        sync_dir(staged.parent)
    require((sha(live), sha(staged)) == expected[::-1], 'named_exchange_postimage:' + path)


def inspect_code_set(root, run):
    result = {}
    for path, new in P.REPLACEMENTS.items():
        live, staged = root / path, stage_path(run, path)
        actual = sha(live)
        require(actual in (P.BEFORE[path], new), 'unknown_live_no_set_recovery:' + path)
        if actual == new:
            read(staged, P.BEFORE[path])
        result[path] = 'new' if actual == new else 'old'
    return result


def recover_set(root, run, atomic, registry_pin):
    states = inspect_code_set(root, run)  # Validate EVERY pair before changing any.
    for path in reversed(P.REPLACEMENTS):
        if states[path] == 'new':
            try:
                exchange_named(root, run, path, atomic, 'old', registry_pin)
            except BaseException:
                require((sha(root / path), sha(stage_path(run, path))) ==
                        (P.BEFORE[path], P.REPLACEMENTS[path]), 'named_rollback_incomplete:' + path)
        sync_dir((root / path).parent)
        sync_dir(run)
    require(all(state == 'old' for state in inspect_code_set(root, run).values()), 'incomplete_set_recovery')


def transact(ops, recovering=False):
    """Keep all acquired locks through recovery, readback and final receipts."""
    with ExitStack() as stack:
        inner = False
        try:
            ops.stop()
            stack.enter_context(ops.inner_fence())
            inner = True
            ops.drained()
            if recovering:
                ops.rollback()
                ops.probe('old', 'explicit-recovery')
                state = 'old'
            else:
                ops.probe('old', 'old-before')
                ops.prepare()
                for state, label in (('new', 'new-drill'), ('old', 'old-rollback'), ('new', 'new-final')):
                    ops.exchange(state, label)
                    ops.probe(state, label)
            ops.verify(state)
            resumed = ops.resume()
            ops.verify(state)
            ops.journal.record('restoration.json', {'status': 'SERVICES_RESTORED', 'code': state, **resumed})
            result = {'status': 'RECOVERED_OLD_NOT_ACCEPTED' if recovering else 'CODE_MIGRATED_NOT_ACCEPTED',
                      'code': state, 'services_restored': True, 'production_acceptance': False,
                      'allocation': False, 'dispatch': False, 'canonical_write': False, 'signature': False,
                      'database_backup_or_restore': False, 'economic_result': None}
            ops.journal.record('summary.json', result)
            return result, 0
        except BaseException as exc:
            ops.journal.retain('failure.json', {'error': error(exc), 'facts': ops.facts()})
            restored = False
            recovery_error = None
            recovery_probe_error = None
            try:
                if inner:
                    ops.stop()
                    ops.drained()
                    ops.rollback()
                    try:
                        ops.probe('old', 'failure-recovery')
                    except BaseException as probe_error:
                        # Diagnostics/receipt failure must not strand services
                        # on a fully hash-restored original baseline. This path
                        # stays failed and never grants behavioral qualification.
                        recovery_probe_error = error(probe_error)
                # No inner fence means no prepare/exchange was entered.
                ops.verify('old')
                resumed = ops.resume()
                ops.verify('old')
                restored = True
            except BaseException as recovery:
                recovery_error = error(recovery)
                resumed = {'facts': ops.facts()}
            receipt_ok = ops.journal.retain('failure-restoration.json', {
                'status': 'BASELINE_RESTORED' if restored else 'RECOVERY_REQUIRED',
                'error': recovery_error, 'recovery_probe_error': recovery_probe_error,
                'behavior_qualified': False, **resumed})
            result = {'status': 'FAILED_BASELINE_RESTORED' if restored and receipt_ok else 'RECOVERY_REQUIRED',
                      'error': error(exc), 'recovery_error': recovery_error, 'services_restored': restored,
                      'recovery_probe_error': recovery_probe_error,
                      'receipt_errors': list(ops.journal.errors), 'production_acceptance': False,
                      'next_action': 'MAIN_INSPECT_RECEIPTS_NO_BLIND_RETRY', 'facts': ops.facts()}
            if not ops.journal.retain('failure-summary.json', result):
                result['status'] = 'RECEIPT_FAILED_RECOVERY_REQUIRED'
            return result, 1


def pid_identity(pid):
    try:
        raw = (Path('/proc') / str(pid) / 'stat').read_text()
        return raw.rsplit(')', 1)[1].split()[19]
    except FileNotFoundError:
        return None


class Window:
    def __init__(self, run, recovery_id=None):
        self.run = run
        self.output = run / ('recovery-' + recovery_id) if recovery_id else run
        self.staged = run / 'supply.exchange.py'
        self.H = load(P.H_PATH, P.H_SHA, 'site')
        self.G = load(P.G_PATH, P.G_SHA, 'governance')
        self.atomic = load(P.TARGET / 'atomic_code_exchange.py', P.ATOMIC_SHA, 'exchange')
        require(self.H.UNITS == P.UNITS and self.H.LOCKS == P.OUTER_LOCKS, 'helper_scope_drift')
        self.journal = Journal(self.output)
        self.check_outer = self.check_inner = None
        self.recovering = recovery_id is not None
        self.receipt_dir = P.TARGET / 'qualification-01'
        self.protected = qualify_receipts(self.receipt_dir)
        self.sources = snapshot(P.HB / 'versioned-source-r9/snapshot')
        require(snapshot(P.ROOT / P.CUSTODY) == self.sources, 'custody_capture_mismatch')
        require(all(self.protected[str(P.ROOT / p)] == h for p, h in self.sources.items()), 'receipt_source_mismatch')
        candidate(P.TARGET)
        self.trace_path = P.HB / 'material-site-r4/consumer-source-trace.json'
        self.trace = json.loads(read(self.trace_path, P.TRACE_SHA))
        require(not self.trace['parse_errors'] and self.trace['api_main_reaches_material'], 'consumer_trace_invalid')
        self.protected[str(P.ROOT / P.API)] = P.API_SHA
        # The qualified 53-source snapshot supersedes only overlapping old trace pins.
        for row in self.trace['records'].values():
            path = Path(row['path'])
            rel = str(path.relative_to(P.ROOT))
            self.protected[str(path)] = self.sources.get(rel, row['sha256'])
        self.names = set(self.trace['records']) | {Path(p).stem for p in self.sources}
        self.old_pids = {}
        self.before = None
        self.behaviors = {}

    def consumers(self):
        self.consumer_exclusions = []
        found = {row['pid']: row for row in self.H.consumers(self.names)}
        # Catch API workers with module-style/cached entrypoints and same-venv -c jobs.
        for proc in Path('/proc').iterdir():
            if not proc.name.isdigit() or int(proc.name) == os.getpid():
                continue
            try:
                argv = (proc / 'cmdline').read_bytes().split(b'\0')
                groups = (proc / 'cgroup').read_text()
                linked = any(unit in groups for unit in P.UNITS)
                python = bool(argv and b'python' in argv[0])
                scoped = any(str(P.ROOT / part).encode() in arg for arg in argv
                             for part in ('10_scripts', '06_services/cloud-hub-api'))
                if linked or (python and scoped):
                    if not linked and int(proc.name) not in found:
                        proof = transport_mux_proof(proc, argv, groups)
                        if proof:
                            self.consumer_exclusions.append(proof)
                            continue
                    found.setdefault(int(proc.name), {'pid': int(proc.name), 'scope': 'service_or_api_python'})
            except FileNotFoundError:
                continue
        return list(found.values())

    def verify(self, state):
        self.check_outer()
        if self.check_inner:
            self.check_inner()
        read(P.H_PATH, P.H_SHA)
        read(P.G_PATH, P.G_SHA)
        read(Path(P.RELEASE['path']), P.RELEASE['sha256'])
        if P.RELEASE['review']:
            read(Path(P.RELEASE['review']['path']), P.RELEASE['review']['sha256'])
        for path, pin in self.protected.items():
            rel = str(Path(path).relative_to(P.ROOT))
            if rel in P.REPLACEMENTS:
                if state == 'mixed':
                    require(sha(Path(path)) in (P.BEFORE[rel], P.REPLACEMENTS[rel]), 'unknown_live_baseline:' + rel)
                    continue
                pin = P.REPLACEMENTS[rel] if state == 'new' else P.BEFORE[rel]
            read(Path(path), pin)
        snapshot(P.ROOT / P.CUSTODY)
        snapshot(P.HB / 'versioned-source-r9/snapshot')
        candidate(P.TARGET)
        for path, pin in P.ADDITIONS.items():
            if state == 'new' or os.path.lexists(P.ROOT / path):
                self.check_addition(path, pin)
        if state == 'new':
            require(all(s == 'new' for s in inspect_code_set(P.ROOT, self.run).values()), 'staged_preimage_drift')
        if self.before:
            require(self.before['release'] == P.RELEASE, 'recovery_release_manifest_changed')
            for path, pin in self.before['tool_pins'].items():
                read(Path(path), pin)
            for path, pin in self.before['history'].items():
                read(Path(path), pin)
            require(self.history_names() == self.before['history_names'], 'old07_history_directory_drift')

    def history_names(self):
        base = P.ROOT / P.POLICY_DIR
        paths = sorted(base.rglob('*'))
        require(len(paths) <= 64 and all(p.resolve() == p for p in paths), 'old07_history_scope')
        return [str(p.relative_to(base)) + ('/' if p.is_dir() else '') for p in paths]

    def check_addition(self, path, pin):
        destination = P.ROOT / path
        info = physical(destination, single=False)
        temporary = self.run / (Path(path).name + '.install')
        if info.st_nlink != 1:
            require(self.recovering and info.st_nlink == 2 and temporary.exists()
                    and temporary.resolve() == temporary
                    and (temporary.stat().st_dev, temporary.stat().st_ino) == (info.st_dev, info.st_ino),
                    'unowned_helper_hardlink')
        read(destination, pin, single=False)

    def precheck(self):
        self.verify('mixed' if self.recovering else 'old')
        if self.recovering:
            inspect_code_set(P.ROOT, self.run)
        require(not os.path.lexists(P.ROOT / P.PROBE_DIR), 'probe_namespace_already_exists')
        registry = json.loads(read(P.ROOT / P.REGISTRY))['development_supply']
        require(registry.get('enabled') is True and registry.get('path') == P.POLICY
                and registry.get('sha256') == self.protected[str(P.ROOT / P.POLICY)], 'old07_pointer_required')
        services = self.H.services()
        require(self.recovering or healthy(services), 'unexpected_service_baseline')
        for unit in P.UNITS:
            pid = services[unit].get('MainPID', '0')
            require(str(pid).isdigit(), 'malformed_service_pid')
            if int(pid) > 1:
                self.old_pids[pid] = pid_identity(pid)
                env = (Path('/proc') / pid / 'environ').read_bytes().split(b'\0')
                require(b'CLOUD_HUB_READ_LEGACY_TASKS=1' not in env, 'legacy_task_domain_not_drained')
        require(not self.H.active_tasks(), 'active_work_no_window')
        for row in self.consumers():
            pid = str(row['pid'])
            groups = (Path('/proc') / pid / 'cgroup').read_text()
            require(any(unit in groups for unit in P.UNITS), 'unowned_cached_consumer:' + pid)
            self.old_pids[pid] = pid_identity(pid)
        require(all(self.old_pids.values()), 'consumer_exited_during_precheck_retry_readonly')
        if self.recovering:
            self.before = json.loads(read(self.run / 'before.json'))
            require(self.before['run'] == str(self.run) and self.before['protected'] == self.protected,
                    'recovery_receipt_binding')
            require(healthy(self.before['services']), 'invalid_original_service_baseline')
            self.verify('mixed')
        else:
            base = P.ROOT / P.POLICY_DIR
            history = {str(p): sha(p) for p in base.rglob('*') if p.is_file()}
            self.before = {'run': str(self.run), 'protected': self.protected, 'history': history,
                           'release': P.RELEASE,
                           'consumer_exclusions': self.consumer_exclusions,
                           'history_names': self.history_names(), 'services': services,
                           'old_pids': self.old_pids, 'tool_pins': {
                               str(Path(__file__).parent / name): sha(Path(__file__).parent / name)
                               for name in ('deploy_versioned.py', 'probe_current.py', 'pins.py')},
                           'at_ns': time.time_ns(), 'database_copied': False}
        self.output.mkdir(mode=0o700)
        sync_dir(self.output.parent)
        self.journal.record('recovery-before.json' if self.recovering else 'before.json', self.before)

    def stop(self):
        self.check_outer()
        self.H.systemctl('stop', *P.UNITS, timeout=90)

    @contextmanager
    def inner_fence(self):
        with self.G.existing_locks(P.INNER_LOCKS) as check:
            self.check_inner = check
            try:
                yield
            finally:
                self.check_inner = None

    def drained(self):
        self.check_outer()
        require(self.check_inner is not None, 'inner_locks_required')
        self.check_inner()
        state = self.H.services()
        require(set(state) == set(P.UNITS) and all(v['ActiveState'] == 'inactive' and v['MainPID'] == '0'
                                                 for v in state.values()), 'four_services_not_drained')
        require(not self.H.active_tasks(), 'inflight_during_window')
        require(not self.consumers(), 'cached_consumers_not_drained')
        require(all(pid_identity(pid) != identity for pid, identity in self.old_pids.items()), 'old_pid_still_alive')
        return {'services': state, 'active_tasks': [], 'cached_consumers': [],
                'consumer_exclusions': self.consumer_exclusions,
                'exited_process_identities': self.old_pids,
                'locks': [str(p) for p in P.OUTER_LOCKS + P.INNER_LOCKS],
                'task_reader': self.H.TASK_READBACK.copy()}

    def prepare(self):
        self.verify('old')
        self.journal.record('drained.json', self.drained())
        self.journal.record('prepare-intent.json', {'replacements': P.REPLACEMENTS,
                            'before': P.BEFORE, 'additions': P.ADDITIONS})
        for path, pin in P.REPLACEMENTS.items():
            metadata = physical(P.ROOT / path)
            staged = stage_path(self.run, path)
            create(staged, read(candidate_source(path), pin), stat.S_IMODE(metadata.st_mode),
                   (metadata.st_uid, metadata.st_gid))
            require(staged.stat().st_dev == metadata.st_dev, 'exchange_cross_device:' + path)
        metadata = physical(P.ROOT / P.SUPPLY)
        for path, pin in P.ADDITIONS.items():
            result = install_additive(candidate_source(path), P.ROOT / path,
                                      self.run / (Path(path).name + '.install'), pin, metadata)
            self.journal.record(Path(path).stem + '.json', {'status': result, 'sha256': pin})
        self.prepare_fixture()

    def prepare_fixture(self):
        fixture = self.run / 'request-fixture'
        fixture.mkdir(mode=0o700)
        policy = json.loads(read(P.ROOT / P.POLICY))
        policy['policy_id'] = P.PROBE_ID
        policy.pop('operational_allocation', None)
        for key, name in (('proposal_interface', 'interface.json'), ('material_contract', 'material.json'),
                          ('consumer_version', 'consumer.json')):
            raw = read(P.TARGET / 'fixtures' / name, P.DESCRIPTORS[name])
            descriptor = json.loads(raw)
            for row in descriptor['sources']:
                row['sha256'] = {**P.REPLACEMENTS, **P.ADDITIONS}.get(row['path'], row['sha256'])
            if key == 'consumer_version':
                descriptor['version'] = P.CONSUMER_VERSION
                finite = '10_scripts/research_development_finite_allocation.py'
                descriptor['sources'].append({'path': finite, 'sha256': P.ADDITIONS[finite]})
                descriptor['sources'].sort(key=lambda row: row['path'])
            raw = encoded(descriptor)
            create(fixture / name, raw)
            policy[key] = {'path': P.PROBE_DIR + '/' + name, 'sha256': digest(raw)}
        raw = encoded(policy)
        create(fixture / 'policy.json', raw)
        descriptor = json.loads(read(P.ROOT / P.POLICY_DIR / 'initial-material.json'))
        descriptor['policy_sha256'] = digest(raw.rstrip(b'\n'))
        descriptor['policy_reference'] = {'path': P.PROBE_DIR + '/policy.json', 'sha256': digest(raw)}
        create(fixture / 'initial-material.json', encoded(descriptor))
        context = json.loads(read(P.ROOT / P.POLICY_DIR / 'requests/001/request.json'))['context']
        context['material_initial']['descriptor_reference'] = {
            'path': P.PROBE_DIR + '/initial-material.json', 'sha256': sha(fixture / 'initial-material.json')}
        create(fixture / 'context.json', encoded(context))
        sync_dir(fixture)
        self.journal.record('fixture.json', {'scope': 'SANDBOX_ONLY_NOT_ALLOCATION_OR_ADMISSION',
                            'files': {p.name: sha(p) for p in fixture.iterdir()}})

    def exchange(self, state, label):
        self.drained()
        self.verify('old' if state == 'new' else 'new')
        self.journal.record(label + '-intent.json', {'desired': state, 'files': inspect_code_set(P.ROOT, self.run)})
        order = list(P.REPLACEMENTS) if state == 'new' else list(reversed(P.REPLACEMENTS))
        for path in order:
            self.drained()
            exchange_named(P.ROOT, self.run, path, self.atomic, state, self.protected[str(P.ROOT / P.REGISTRY)])
            self.journal.record(label + '-' + Path(path).stem + '.json', {'desired': state, 'path': path})
        self.verify(state)
        self.journal.record(label + '-exchange.json', {'files': inspect_code_set(P.ROOT, self.run)})

    def rollback(self):
        self.drained()
        self.verify('mixed')
        recover_set(P.ROOT, self.run, self.atomic, self.protected[str(P.ROOT / P.REGISTRY)])
        for path, pin in P.ADDITIONS.items():
            temporary = self.run / (Path(path).name + '.install')
            destination = P.ROOT / path
            if destination.exists():
                self.check_addition(path, pin)
                if temporary.exists() and temporary.stat().st_ino == destination.stat().st_ino:
                    temporary.unlink()
                    sync_dir(temporary.parent)
                    sync_dir(destination.parent)
        self.verify('old')

    def probe(self, state, label):
        self.drained()
        self.verify(state)
        command = sandbox_command(self, state)
        start = time.monotonic()
        with self.G.canonical_read_anchor(P.ROOT):
            try:
                result = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=45,
                                        env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1'})
            except subprocess.TimeoutExpired as exc:
                self.journal.retain(label + '-timeout.json', {'stdout': (exc.stdout or b'').decode(errors='replace'),
                                    'stderr': (exc.stderr or b'').decode(errors='replace')})
                raise
        report = {'exit_code': result.returncode, 'seconds': time.monotonic() - start,
                  'stdout': result.stdout.decode(errors='replace'), 'stderr': result.stderr.decode(errors='replace')}
        self.journal.record(label + '-probe.json', report)
        require(result.returncode == 0, 'current_behavior_failed:' + label)
        value = json.loads(result.stdout)
        require(value['status'] == 'CURRENT_READ_ONLY_BEHAVIOR' and value['code'] == state
                and value['live_supply_sha256'] == (P.NEW if state == 'new' else P.OLD)
                and value['historical_replay_rerun'] is False, 'behavior_receipt_mismatch')
        behavior_pin = digest(encoded(value['facts']))
        require(self.behaviors.get(state, behavior_pin) == behavior_pin, 'rollback_behavior_drift:' + state)
        self.behaviors[state] = behavior_pin
        self.verify(state)

    def resume(self):
        errors = []
        for unit in reversed(P.UNITS):
            try:
                self.H.systemctl('start', unit, timeout=90)
            except BaseException as exc:
                errors.append({'unit': unit, **error(exc)})
        services = self.service_facts()
        require(healthy(services), 'service_restoration_failed:' + json.dumps({'services': services, 'errors': errors}))
        require(all(pid_identity(pid) != identity for pid, identity in self.old_pids.items()), 'cached_pid_after_restart')
        return {'services': services, 'start_errors': errors, 'at_ns': time.time_ns()}

    def service_facts(self):
        rows = {}
        for unit in P.UNITS:
            try:
                text = self.H.systemctl('show', unit, '-p', 'ActiveState', '-p', 'SubState', '-p', 'MainPID', timeout=15)
                rows[unit] = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
            except BaseException as exc:
                rows[unit] = {'ActiveState': 'UNKNOWN', 'error': error(exc)}
        return rows

    def facts(self):
        result = {'services': self.service_facts(), 'run': str(self.run), 'staged': str(self.staged)}
        try:
            result['code_set'] = inspect_code_set(P.ROOT, self.run)
        except BaseException as exc:
            result['code_pair_error'] = error(exc)
        return result


def sandbox_command(window, state):
    sources = dict(window.sources)
    sources.update(P.ADDITIONS)
    # No pycache or snapshot substitution: all source binds read CURRENT disk bytes.
    command = ['/usr/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
               '--unshare-net', '--unshare-pid', '--unshare-ipc', '--die-with-parent', '--new-session',
               '--cap-drop', 'ALL', '--tmpfs', str(P.ROOT / '10_scripts')]
    for path in sorted(sources):
        if os.path.lexists(P.ROOT / path):
            command += ['--ro-bind', str(P.ROOT / path), str(P.ROOT / path)]
    command += ['--remount-ro', str(P.ROOT / '10_scripts')]
    if state == 'new':
        package_dir = P.ROOT / '11_packages/research_supply'
        command += ['--tmpfs', str(package_dir)]
        for path in sorted(package_dir.iterdir()):
            require(path.resolve() == path, 'nonphysical_supply_package')
            command += ['--ro-bind', str(path), str(path)]
        command += ['--ro-bind', str(window.run / 'request-fixture'), str(P.ROOT / P.PROBE_DIR),
                    '--remount-ro', str(package_dir)]
    command += ['--chdir', '/', str(P.PYTHON), '-B', str(Path(__file__).parent / 'probe_current.py'),
                '--state', state, '--host-mount', os.readlink('/proc/self/ns/mnt'),
                '--host-network', os.readlink('/proc/self/ns/net'), '--manifest', P.RELEASE['path'],
                '--manifest-sha256', P.RELEASE['sha256']]
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--recover', action='store_true')
    parser.add_argument('--run-id')
    parser.add_argument('--recovery-id')
    parser.add_argument('--manifest', type=Path, default=Path(__file__).absolute().parent / 'candidate-manifest.pending.json')
    parser.add_argument('--manifest-sha256')
    args = parser.parse_args()
    load_release(args.manifest, args.manifest_sha256, production=args.apply or args.recover)
    if not args.apply and not args.recover:
        print(json.dumps(local_check(Path(__file__).resolve().parent.parent), sort_keys=True))
        return 0
    require(sys.platform == 'linux' and socket.gethostname() == 'cloud-hub-01' and os.geteuid() == 0,
            'exact_Hub_linux_root_required')
    require(sys.executable == str(P.PYTHON) and Path('/usr/bin/bwrap').is_file(), 'exact_API_python_and_bwrap_required')
    here = Path(__file__).absolute().parent
    require(here == P.HB / 'deploy-versioned-r1' and here.resolve(strict=True) == here, 'fixed_deployment_directory')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{7,80}', args.run_id or ''), 'unique_run_id_required')
    require(not args.recover or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{7,80}', args.recovery_id or ''),
            'unique_recovery_id_required')
    require(not args.apply or args.recovery_id is None, 'recovery_id_only_for_recover')
    run = here / args.run_id
    require(args.recover or not os.path.lexists(run), 'run_exists_inspect_then_explicit_recovery')
    if args.recover:
        require(run.resolve(strict=True) == run and run.is_dir(), 'physical_original_run_required')
        require(not os.path.lexists(run / ('recovery-' + args.recovery_id)), 'recovery_receipt_exists')
    require(here.stat().st_dev == (P.ROOT / P.SUPPLY).stat().st_dev, 'same_filesystem_required')
    window = Window(run, args.recovery_id if args.recover else None)
    def interrupted(signum, frame):
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        raise InterruptedError('signal:' + str(signum))
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, interrupted)
    with window.G.existing_locks(P.OUTER_LOCKS) as check:
        window.check_outer = check
        window.precheck()
        result, code = transact(window, args.recover)
        print(json.dumps(result, sort_keys=True), flush=True)
        return code


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({'status': 'ABORTED_NOT_ACCEPTED', 'error': error(exc)}), flush=True)
        raise SystemExit(1)
