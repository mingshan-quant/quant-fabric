#!/usr/bin/env python3
"""Attended governance code window. Main owns execution, bindings and acceptance."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import types

sys.dont_write_bytecode = True
SITE_SHA = '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
PRIMITIVES_SHA = 'a44355da1b4e573d9d09beadff3b195288e1bd2b9692b7c1438215b7ca26cb96'
GOVERNANCE_SHA = '89801eb6bdf87c97720299b3cff276b4cad37f8a1d46189128b8c03de3d4d1fb'
PROBE_SHA = 'a8a42287a26a69e956ac63d539d5c5ef4b1980c593ce960055aca590693d7459'
NAMES = {'research_development_governance.py', 'research_development_supply.py',
         'research_development_operational_allocation.py'}
NEW = 'research_development_operational_allocation.py'
ADMISSION_LOCK = '14_ledgers/.research_program_admission.lock'
MAX_OVERLAY_FILES = 256


@contextmanager
def canonical_read_anchor(root):
    """Keep WAL sidecars available to the read-only mount without copying the DB."""
    path = root / '14_ledgers/v8_canonical_core.sqlite3'
    require(path.resolve(strict=True) == path, 'nonphysical_canonical_database')
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=3)
    try:
        connection.execute('BEGIN')
        connection.execute('SELECT count(*) FROM sqlite_master').fetchone()
        yield
    finally:
        connection.close()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(path, digest):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'physical_absolute_path:' + str(path))
    require(re.fullmatch('[0-9a-f]{64}', digest) is not None, 'full_sha256_required')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, 'source_or_reference_changed:' + str(path))
    return raw


def load(path, digest, name):
    raw = pinned(path, digest)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


@contextmanager
def existing_locks(paths):
    held = []
    try:
        for path in paths:
            require(path.resolve(strict=True) == path, 'nonphysical_lock')
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            held.append((path, fd, os.fstat(fd)))
            info = held[-1][2]
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'invalid_existing_lock')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def check():
            for path, fd, info in held:
                current = path.lstat()
                require(stat.S_ISREG(current.st_mode) and current.st_nlink == 1
                        and (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino),
                        'existing_lock_replaced:' + str(path))
        check()
        yield check
    finally:
        for _, fd, _ in reversed(held):
            os.close(fd)


@contextmanager
def main_owned_locks(paths, supplied):
    """Borrow inherited open descriptions; Main retains its copies after child exit."""
    refs = {Path(path): int(fd) for path, fd in supplied}
    require(len(supplied) == len(refs) == len(paths) and set(refs) == set(paths),
            'apply_requires_Main_owned_existing_lock_fds')
    parent = os.getppid()
    held = []
    try:
        for path in paths:
            fd = refs[path]
            require(fd > 2 and path.resolve(strict=True) == path, 'invalid_Main_lock_fd')
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'invalid_Main_lock_inode')
            require((path.stat().st_dev, path.stat().st_ino) == (info.st_dev, info.st_ino), 'Main_lock_binding')
            held.append((path, fd, info))
            # This operates on the inherited open description, not a competing open.
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def check():
            require(os.getppid() == parent and parent > 1, 'Main_parent_lost')
            for path, fd, info in held:
                current = path.lstat()
                owner = (Path('/proc') / str(parent) / 'fd' / str(fd)).stat()
                require(stat.S_ISREG(current.st_mode) and current.st_nlink == 1
                        and (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino)
                        and (owner.st_dev, owner.st_ino) == (info.st_dev, info.st_ino),
                        'Main_parent_lock_fd_not_retained')
        check()
        yield check
    finally:
        # Never LOCK_UN: it would unlock Main's shared open description as well.
        # The inherited descriptors close on child exit; Main owns their lifetime.
        pass


def supplemental_records(path, digest, scripts, trace_ref, candidates):
    value = json.loads(pinned(path, digest))
    require(value['schema_version'] == 'governance_candidate_import_closure_v1'
            and value['scripts_prefix'] == str(scripts)
            and value['original_trace'] == trace_ref and value['candidate_hashes'] == candidates
            and value['governance_tool_sha256'] == GOVERNANCE_SHA, 'supplemental_manifest_binding')
    require(0 < len(value['files']) <= 128, 'supplemental_file_bound')
    result = {}
    for name, row in value['files'].items():
        require(Path(name).name == name and name.endswith('.py') and name not in candidates
                and row['path'] == str(scripts / name), 'supplemental_prefix_or_scope')
        pinned(scripts / name, row['sha256'])
        result['supplemental:' + Path(name).stem] = dict(path=row['path'],
            original_sha256=row['sha256'], current_sha256=row['sha256'])
    return result


def new_paths(site, tool, output):
    require(output.is_absolute() and output.parent.resolve(strict=True) == site
            and output.parent == site and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{7,95}', output.name),
            'unique_window_directly_under_governance_site_required')
    require(not os.path.lexists(output), 'output_must_be_absent')
    txns = {phase: tool.parent / (output.name + '-' + phase) for phase in ('drill', 'production')}
    require(all(not os.path.lexists(path) for path in txns.values()), 'transaction_must_be_absent')
    return txns


def trace_readback(trace, scripts, material, governance, mutated=False):
    require(not trace['parse_errors'] and trace['api_main_reaches_material'], 'invalid_original_trace')
    result = {}
    for name, row in trace['records'].items():
        path = Path(row['path'])
        require(path.is_absolute() and path.resolve(strict=True) == path, 'trace_path_changed')
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        permitted = {row['sha256']}
        if path.parent == scripts and path.name in material:
            # Material was deployed before this window; the old trace remains immutable.
            permitted = {material[path.name]}
        if mutated and path.parent == scripts and path.name in governance['after']:
            permitted = {governance['before'][path.name], governance['after'][path.name]}
        require(current in permitted, 'unqualified_consumer_source_change:' + str(path))
        result[name] = dict(path=str(path), original_sha256=row['sha256'], current_sha256=current)
    return result


def candidate_overlay(scripts, records, baseline, candidates, candidate_dir):
    """Describe mounts only; never create a target in the production scripts tree."""
    expected = {}
    for row in records.values():
        path = Path(row['path'])
        if path.parent == scripts:
            require(path.suffix == '.py', 'overlay_requires_traced_python_files')
            expected[path.name] = row['current_sha256']
    for name, digest in baseline.items():
        if digest is not None:
            if name in expected:
                require(expected[name] == digest, 'overlay_baseline_trace_mismatch:' + name)
            expected[name] = digest
    require(0 < len(set(expected) | set(candidates)) <= MAX_OVERLAY_FILES,
            'bounded_overlay_file_count_exceeded')
    for name, digest in expected.items():
        require(Path(name).name == name and name.endswith('.py'), 'invalid_overlay_filename')
        pinned(scripts / name, digest)
    mounted = {name: {'source': str(scripts / name), 'sha256': digest}
               for name, digest in expected.items()}
    for name, digest in candidates.items():
        require(Path(name).name == name and name.endswith('.py'), 'invalid_candidate_filename')
        source = candidate_dir / name
        pinned(source, digest)
        mounted[name] = {'source': str(source), 'sha256': digest}
    return {'scripts_dir': str(scripts), 'files': mounted,
            'baseline_hashes': expected, 'production_writes': False}


def overlay_arguments(manifest):
    scripts = Path(manifest['scripts_dir'])
    argv = ['--tmpfs', str(scripts)]
    for name, row in sorted(manifest['files'].items()):
        argv.extend(['--ro-bind', row['source'], str(scripts / name)])
    argv.extend(['--remount-ro', str(scripts)])
    return argv


def attended(ops):
    """Explicit state transitions; only an owned, completed rollback permits recovery restart."""
    stopped = False
    dirty = None
    rollback_failed = False
    try:
        ops.stop()
        ops.drained()
        stopped = True
        ops.baseline('before-deploy')
        dirty = 'drill'  # Set before any tool invocation, including a failing prepare.
        ops.delta('deploy', dirty)
        ops.native('drill')
        rollback_failed = True
        ops.delta('rollback', dirty)
        rollback_failed = False
        ops.baseline('after-drill')
        dirty = None
        dirty = 'production'
        ops.delta('deploy', dirty)
        ops.native('production')
        ops.qualified()
    except BaseException as exc:
        # A failed stop/drain or rollback is never a baseline auto-release path.
        ops.failure(exc, dirty, stopped, rollback_failed)
        if stopped and not rollback_failed:
            try:
                if dirty is not None:
                    ops.delta('rollback', dirty)
                ops.baseline('failure-restored')
                ops.restart()
            except BaseException as recovery:
                ops.recovery_failure(recovery)
                raise
        raise
    # Restart failure must refence, not enter code rollback with live consumers.
    ops.restart()


class Window:
    def __init__(self, args):
        self.a = args
        self.H = load(Path(args.site_helper), SITE_SHA, 'reviewed_site_window')
        self.D = load(Path(args.primitives), PRIMITIVES_SHA, 'reviewed_material_primitives')
        require(args.governance_sha256 == GOVERNANCE_SHA, 'governance_tool_not_reviewed_revision')
        self.G = load(Path(args.governance_tool), args.governance_sha256, 'reviewed_governance_delta')
        self.root, self.scripts = self.H.ROOT, self.H.ROOT / '10_scripts'
        self.output = Path(args.output)
        self.req = self.G.requirements()
        require(self.G.PRIMITIVES_SHA == PRIMITIVES_SHA, 'governance_primitives_not_reviewed_D74')
        require(set(self.req['after']) == NAMES and self.req['before'][NEW] is None,
                'unexpected_governance_delta_scope')
        require(self.req['protected_material_files'] == {
            n: h for n, h in self.D.SOURCE.items() if n != 'research_development_supply.py'},
            'material_baseline_mismatch')
        require(self.req['before']['research_development_supply.py'] == self.D.SOURCE['research_development_supply.py'],
                'material_supply_baseline_mismatch')
        self.probe = Path(args.primitives).parent / 'probe_material.py'
        self.inputs = [(Path(args.site_helper), SITE_SHA), (Path(args.primitives), PRIMITIVES_SHA),
                       (Path(args.governance_tool), args.governance_sha256), (self.probe, PROBE_SHA),
                       (Path(args.bindings), args.bindings_sha256),
                       (Path(args.trace), args.trace_sha256),
                       (Path(args.qualification), args.qualification_sha256)]
        self.inputs.extend((Path(p), h) for p, h in args.qualification_log)
        require(bool(args.supplemental_manifest) == bool(args.supplemental_sha256), 'supplemental_reference_pair')
        if args.supplemental_manifest:
            self.inputs.append((Path(args.supplemental_manifest), args.supplemental_sha256))
        self.refs = {'qualification': {'path': args.qualification, 'sha256': args.qualification_sha256}}
        self.refs.update({'qualification_log_' + str(i): {'path': p, 'sha256': h}
                          for i, (p, h) in enumerate(args.qualification_log)})
        self.trace = json.loads(pinned(Path(args.trace), args.trace_sha256))
        self.names = set(self.trace['records']) | {Path(n).stem for n in NAMES}
        self.count = 0
        self.mutated = False
        self.check_locks = None

    def unchanged(self):
        for path, digest in self.inputs:
            pinned(path, digest)
        records = trace_readback(self.trace, self.scripts, self.D.SOURCE, self.req, self.mutated)
        if self.a.supplemental_manifest:
            extra = supplemental_records(Path(self.a.supplemental_manifest), self.a.supplemental_sha256,
                self.scripts, {'path': self.a.trace, 'sha256': self.a.trace_sha256}, self.req['after'])
            records.update(extra)
            self.names.update(Path(row['path']).stem for row in extra.values())
        return records

    def exact(self, final=False):
        hashes = self.D.SOURCE | self.D.DEPS | self.req['before']
        if final:
            hashes.update(self.req['after'])
        for name, digest in hashes.items():
            path = self.scripts / name
            if digest is None:
                require(not os.path.lexists(path), 'new_filename_must_be_absent')
            else:
                self.D.read(path, digest)

    def precheck(self):
        require(socket.gethostname() == 'cloud-hub-01', 'wrong_host')
        require(sys.platform.startswith('linux') and shutil.which('bwrap'), 'Linux_bwrap_required')
        bundle = Path(self.a.bundle_root)
        require(bundle.resolve(strict=True) == bundle
                and (bundle / 'fresh-source/10_scripts').is_dir()
                and (bundle / 'research/test_feature_scope.py').is_file(),
                'qualified_material_bundle_missing_before_service_stop')
        self.txns = new_paths(self.H.HB / 'governance-site-r4', Path(self.a.governance_tool), self.output)
        require(Path(self.a.governance_tool).parent.stat().st_dev == self.scripts.stat().st_dev,
                'cross_filesystem_transaction_forbidden')
        self.unchanged()
        self.exact()
        for name, digest in self.req['after'].items():
            self.D.read(Path(self.a.candidate_dir) / name, digest)
        self.before = self.H.services()
        require(all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1
                    for v in self.before.values()), 'unexpected_service_baseline')
        self.old_pids = sorted({int(v['MainPID']) for v in self.before.values()})
        for unit in ('cloud-hub-api.service', 'cloud-hub-api-tls.service'):
            env = (Path('/proc') / self.before[unit]['MainPID'] / 'environ').read_bytes().split(b'\0')
            require(b'CLOUD_HUB_READ_LEGACY_TASKS=1' not in env, 'legacy_task_domain_requires_separate_drain')
        require(not self.H.active_tasks(), 'active_work_requires_separate_drain')
        for consumer in self.H.consumers(self.names):
            if consumer['pid'] in self.old_pids:
                continue
            cgroups = (Path('/proc') / str(consumer['pid']) / 'cgroup').read_text().splitlines()
            require(any(unit in line.split(':', 2)[-1].split('/')
                        for line in cgroups for unit in self.H.UNITS),
                    'other_consumer_requires_separate_drain')
            self.old_pids.append(consumer['pid'])
        self.old_pids = sorted(set(self.old_pids))

    def save(self, name, data):
        return self.H.save(self.output / name, data)

    def stop(self):
        self.H.systemctl('stop', *self.H.UNITS, timeout=90)

    def drained(self):
        self.check_locks()
        records = self.unchanged()
        state = self.H.services()
        require(all(v['ActiveState'] == 'inactive' and v['MainPID'] == '0' for v in state.values()),
                'service_not_drained')
        consumers = self.H.consumers(self.names)
        require(not consumers, 'consumer_still_running:' + repr(consumers))
        require(not self.H.active_tasks(), 'active_work_during_window')
        for pid in self.old_pids:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            raise ValueError('old_consumer_still_present:' + str(pid))
        return state, records

    def proof(self, operation, phase):
        state, records = self.drained()
        self.count += 1
        prefix = f'{self.count:02d}-{operation}-{phase}'
        trace_ref = self.save(prefix + '-trace.json', {
            'original_trace': {'path': self.a.trace, 'sha256': self.a.trace_sha256},
            'supplemental_manifest': {'path': self.a.supplemental_manifest,
                                      'sha256': self.a.supplemental_sha256},
            'records': records, 'permitted_governance_after': self.req['after']})
        paused = self.save(prefix + '-paused.json', {'services': state, 'processes': [],
            'held_locks': [str(p) for p in self.H.LOCKS], 'utc_ns': time.time_ns()})
        tasks = self.save(prefix + '-tasks.json', {'active_latest_task_identities': [],
            'reader': dict(self.H.TASK_READBACK)})
        path = self.root / self.D.LOCK
        info = self.D.physical(path).stat()
        names = self.req['after'] | self.req['protected_material_files']
        paths = {n: str(self.scripts / n) for n in names}
        hashes = {n: self.D.read(Path(p))[1]['sha256'] if os.path.lexists(p) else None
                  for n, p in paths.items()}
        for name, value in hashes.items():
            allowed = {self.req['before'].get(name), self.req['after'].get(name)} if name in NAMES else {names[name]}
            require(value in allowed, 'unknown_source_for_proof:' + name)
        now = time.time_ns()
        receipt = dict(schema_version=self.req['receipt']['schema_version'], root=str(self.root),
            transaction_dir=str(self.txns[phase]), operation=operation, maintenance_id=self.output.name,
            observed_at_ns=now, valid_until_ns=now + 120_000_000_000,
            lock={'path': str(path), 'dev': info.st_dev, 'ino': info.st_ino}, source_paths=paths,
            source_hashes=hashes, qualification_refs=self.refs,
            consumer_scope=self.H.UNITS + [str(p) for p in self.H.LOCKS],
            entrypoints_paused=True, cached_consumers_drained=True,
            pause_release='EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE', inflight=[], exited_pids=self.old_pids,
            evidence={'consumer_source_trace': trace_ref, 'paused_consumer_readback': paused,
                      'inflight_readback': tasks})
        require(set(receipt) == set(self.req['receipt']), 'requirements_receipt_fields_changed')
        return self.save(prefix + '-drain.json', receipt)

    def command(self, label, argv):
        self.unchanged()
        result = subprocess.run(argv, capture_output=True)
        self.D.write_new(self.output / (label + '.stdout'), result.stdout)
        self.D.write_new(self.output / (label + '.stderr'), result.stderr)
        self.save(label + '-execution.json', {'argv': argv, 'returncode': result.returncode,
            'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
            'stderr_sha256': hashlib.sha256(result.stderr).hexdigest()})
        require(result.returncode == 0, 'command_failed:' + label)
        return self.D.decode(result.stdout)

    def delta(self, operation, phase):
        ref = self.proof(operation, phase)
        argv = [self.H.PYTHON, '-I', '-B', self.a.governance_tool, operation,
            '--primitives', self.a.primitives, '--candidate-dir', self.a.candidate_dir,
            '--root', str(self.root), '--transaction-dir', str(self.txns[phase]),
            '--maintenance-id', self.output.name, '--quiescence-proof', ref['path'],
            '--proof-sha256', ref['sha256'], '--qualification', self.a.qualification,
            '--qualification-sha256', self.a.qualification_sha256]
        for path, digest in self.a.qualification_log:
            argv.extend(['--qualification-log', path, digest])
        self.mutated = True
        result = self.command(f'{self.count:02d}-{operation}-{phase}', argv)
        expected = 'CODE_INSTALLED_NOT_QUALIFIED_NOT_REGISTERED' if operation == 'deploy' else 'CODE_ROLLED_BACK_ONLY'
        require(result['status'] == expected and result['registration_performed'] is False
                and result['acceptance'] is False, 'unexpected_delta_result')

    def baseline(self, label):
        self.drained()
        self.exact()
        # The governance baseline is the installed MATERIAL CANDIDATE, not D73 material BASE.
        result = self.command(label + '-material', [self.H.PYTHON, '-I', '-B', str(self.probe),
            '--bundle-root', self.a.bundle_root, '--scripts-dir', str(self.scripts), '--expect', 'candidate'])
        require(result['status'] == 'FROZEN_FIXTURE_BEHAVIOR_OK', 'material_baseline_behavior_failed')

    def native(self, phase):
        self.drained()
        self.exact(final=True)
        with self.D.held_lock(self.root) as (_, check_supply):
            with existing_locks([self.root / ADMISSION_LOCK]) as check_admission:
                argv = [shutil.which('bwrap'), '--die-with-parent', '--unshare-net', '--ro-bind', '/', '/',
                    '--proc', '/proc', '--dev', '/dev', '--setenv', 'QF_GOV_PARENT_NETNS',
                    os.readlink('/proc/self/ns/net'), '--', self.H.PYTHON, '-I', '-B',
                    str(Path(__file__).resolve()), '--_prepare', '--root', str(self.root),
                    '--bindings', self.a.bindings, '--bindings-sha256', self.a.bindings_sha256,
                    '--allocation-sha256', self.req['after'][NEW]]
                with canonical_read_anchor(self.root):
                    result = self.command(phase + '-native-prepare', argv)
                check_supply()
                check_admission()
        require(result['status'] == 'READ_ONLY_PREPARE_REGISTRATION_OK'
                and result['registration_performed'] is False, 'native_prepare_failed')
        self.drained()

    def candidate_preflight(self):
        with self.D.held_lock(self.root) as (_, check_supply):
            with existing_locks([self.root / ADMISSION_LOCK]) as check_admission:
                records = self.unchanged()
                self.exact()
                manifest = candidate_overlay(self.scripts, records,
                    self.D.SOURCE | self.D.DEPS | self.req['before'], self.req['after'],
                    Path(self.a.candidate_dir))
                ref = self.save('candidate-overlay.json', manifest)
                argv = [shutil.which('bwrap'), '--die-with-parent', '--unshare-net', '--ro-bind', '/', '/',
                    '--proc', '/proc', '--dev', '/dev', *overlay_arguments(manifest),
                    '--setenv', 'QF_GOV_PARENT_NETNS', os.readlink('/proc/self/ns/net'),
                    '--', self.H.PYTHON, '-I', '-B', str(Path(__file__).resolve()), '--_prepare',
                    '--root', str(self.root), '--bindings', self.a.bindings,
                    '--bindings-sha256', self.a.bindings_sha256,
                    '--allocation-sha256', self.req['after'][NEW],
                    '--overlay-manifest', ref['path'], '--overlay-sha256', ref['sha256']]
                with canonical_read_anchor(self.root):
                    result = self.command('candidate-native-prepare', argv)
                check_supply()
                check_admission()
                # Live source/bindings rechecks are outside the private mount namespace.
                self.unchanged()
                self.exact()
                for row in manifest['files'].values():
                    pinned(Path(row['source']), row['sha256'])
                require(result['status'] == 'READ_ONLY_PREPARE_REGISTRATION_OK'
                        and result['registration_performed'] is False
                        and result['overlay_manifest_sha256'] == ref['sha256'],
                        'candidate_native_prepare_failed')
        self.save('candidate-preflight.json', {'status': 'CANDIDATE_READONLY_NATIVE_PREFLIGHT_OK',
            'overlay': ref, 'bindings': {'path': self.a.bindings, 'sha256': self.a.bindings_sha256},
            'services_paused': False, 'production_code_changed': False,
            'registration_performed': False, 'acceptance': False})

    def qualified(self):
        self.drained()
        self.exact(final=True)
        self.save('code-qualification.json', {'status': 'ACTUAL_READ_ONLY_PREFLIGHT_QUALIFIED',
            'bindings': {'path': self.a.bindings, 'sha256': self.a.bindings_sha256},
            'material_qualification_refs': self.refs, 'registration_performed': False,
            'research_dispatched': False, 'canonical_mutated': False, 'acceptance': False})

    def restart(self):
        self.drained()
        try:
            self.H.systemctl('start', *reversed(self.H.UNITS), timeout=90)
            after = self.H.services()
            require(all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1
                        and int(v['MainPID']) not in self.old_pids for v in after.values()),
                    'fresh_service_restart_failed')
            self.save('resumed.json', {'services': after, 'old_pids': self.old_pids,
                'utc_ns': time.time_ns(), 'cron_pause_is_reported_maintenance': True})
        except BaseException as start_error:
            self.restart_errors = {'start': {'type': type(start_error).__name__, 'error': str(start_error)}}
            try:
                self.stop()
                self.drained()
            except BaseException as stop_error:
                self.restart_errors['refence_stop'] = {'type': type(stop_error).__name__, 'error': str(stop_error)}
                raise RuntimeError('restart_and_refence_failed:' + repr(stop_error)) from start_error
            raise

    def failure_handback(self, exc):
        def observe():
            state, errors = {}, {}
            for unit in self.H.UNITS:
                try:
                    raw = self.H.systemctl('show', unit, '-p', 'ActiveState', '-p', 'SubState',
                        '-p', 'MainPID', '-p', 'ControlPID', '-p', 'Job', timeout=5)
                    state[unit] = dict(row.split('=', 1) for row in raw.splitlines() if '=' in row)
                except BaseException as error:
                    errors[unit] = repr(error)
            consumers, tasks = None, None
            try:
                consumers = self.H.consumers(self.names)
                tasks = self.H.active_tasks()
                self.check_locks()
            except BaseException as error:
                errors['consumer_tasks_or_Main_lock_readback'] = repr(error)
            stopped = not errors and len(state) == len(self.H.UNITS) and all(
                v.get('ActiveState') == 'inactive' and v.get('MainPID') == '0'
                and v.get('ControlPID') == '0' and v.get('Job') in ('', '0') for v in state.values())
            if stopped and consumers == [] and tasks == []:
                try:
                    self.drained()  # Retain the original source, task and exited-PID conditions.
                except BaseException as error:
                    errors['original_full_drain_check'] = repr(error)
                    stopped = False
            return {'services': state, 'consumers': consumers, 'active_tasks': tasks, 'errors': errors,
                    'verified_stopped': bool(stopped and consumers == [] and tasks == [])}

        chain, seen, current = [], set(), exc
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            chain.append({'type': type(current).__name__, 'error': str(current)})
            current = current.__cause__ or current.__context__
        initial = observe()
        stop_error = None
        if not initial['verified_stopped']:
            # One bounded compensation, never a hold loop or a new daemon.
            try:
                self.stop()
            except BaseException as error:
                stop_error = {'type': type(error).__name__, 'error': str(error)}
        final = observe()
        baseline_restored, restoration_error = False, None
        if not final['verified_stopped'] and not self.mutated:
            try:
                self.unchanged()
                self.exact()
                probe = self.command('failure-live-baseline-material', [self.H.PYTHON, '-I', '-B', str(self.probe),
                    '--bundle-root', self.a.bundle_root, '--scripts-dir', str(self.scripts), '--expect', 'candidate'])
                require(probe['status'] == 'FROZEN_FIXTURE_BEHAVIOR_OK', 'baseline_not_qualified')
                self.H.systemctl('start', *reversed(self.H.UNITS), timeout=90)
                self.unchanged()
                self.exact()
                final = observe()
                baseline_restored = not final['errors'] and all(
                    v.get('ActiveState') == 'active' and int(v.get('MainPID', '0')) > 1
                    and v.get('ControlPID') == '0' and v.get('Job') in ('', '0')
                    for v in final['services'].values())
                require(baseline_restored, 'coherent_baseline_services_not_restored')
            except BaseException as error:
                restoration_error = {'type': type(error).__name__, 'error': str(error)}
                final = observe()
        release = final['verified_stopped'] or baseline_restored
        receipt = {'status': 'COHERENT_PREMUTATION_BASELINE_RESTORED' if baseline_restored else
                   ('DURABLE_EXISTING_STOP_VERIFIED' if final['verified_stopped']
                    else 'UNKNOWN_OR_PARTIAL_MAIN_RETAINS_CONTROL'),
            'error_chain': chain, 'additional_stop_error': stop_error, 'initial': initial, 'final': final,
            'restart_errors': getattr(self, 'restart_errors', None), 'restoration_error': restoration_error,
            'baseline_restored': baseline_restored, 'mutation_attempted': self.mutated,
            'parent_pid': os.getppid(), 'outer_lock_lifetime': 'MAIN_PARENT_OWNED_NOT_CHILD_EXIT',
            'parent_release_permitted': release, 'acceptance': False}
        try:
            self.save('failure-handback.json', receipt)
        except BaseException as error:
            receipt['parent_release_permitted'] = False
            receipt['failure_receipt_error'] = repr(error)
        print(json.dumps(receipt, sort_keys=True), file=sys.stderr, flush=True)
        return receipt

    def failure(self, exc, dirty, stopped, rollback_failed):
        self.save('failure.json', {'error': str(exc), 'type': type(exc).__name__,
            'dirty_transaction': str(self.txns[dirty]) if dirty else None,
            'stop_verified': stopped, 'rollback_failed': rollback_failed,
            'automatic_release': False, 'acceptance': False})

    def recovery_failure(self, exc):
        self.save('recovery-failure.json', {'error': str(exc), 'automatic_release': False,
                                          'main_owned_recovery_required': True})

    def run(self):
        self.precheck()
        if not self.a.apply and not self.a.candidate_preflight:
            return {'status': 'READ_ONLY_PRECHECK', 'active_tasks': [], 'acceptance': False}
        self.output.mkdir(mode=0o700)
        self.save('before.json', {'services': self.before, 'exited_pid_candidates': self.old_pids,
            'requirements': self.req, 'input_hashes': {str(p): h for p, h in self.inputs},
            'transaction_paths': {k: str(v) for k, v in self.txns.items()}})
        self.candidate_preflight()
        if self.a.candidate_preflight:
            return {'status': 'CANDIDATE_READONLY_NATIVE_PREFLIGHT_OK', 'output': str(self.output),
                    'services_paused': False, 'production_code_changed': False,
                    'registration_performed': False, 'acceptance': False}
        with main_owned_locks(self.H.LOCKS, self.a.outer_lock_fd or []) as self.check_locks:
            try:
                attended(self)
            except BaseException as exc:
                self.failure_handback(exc)
                raise
        return {'status': 'GOVERNANCE_CODE_DEPLOYED_READONLY_QUALIFIED_NOT_REGISTERED',
                'output': str(self.output), 'registration_performed': False, 'acceptance': False,
                'parent_release_permitted': True}


def deny_native_side_effects(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        require(not (isinstance(mode, str) and any(c in mode for c in 'wax+'))
                and not (isinstance(flags, int) and flags &
                         (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)),
                'native_preflight_write_denied')
    if event.startswith(('socket.', 'subprocess.', 'ctypes.')) or event in {
            'os.system', 'os.fork', 'os.forkpty', 'os.posix_spawn', 'os.exec', 'os.spawn',
            'os.remove', 'os.rename', 'os.link', 'os.symlink', 'os.mkdir', 'os.rmdir',
            'os.chmod', 'os.chown', 'os.utime', 'os.truncate', 'os.setxattr', 'os.removexattr'}:
        raise PermissionError('native_preflight_side_effect_denied:' + event)


def prepare_child(argv):
    p = argparse.ArgumentParser()
    for name in ('root', 'bindings', 'bindings-sha256', 'allocation-sha256'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--overlay-manifest')
    p.add_argument('--overlay-sha256')
    args = p.parse_args(argv)
    require(sys.platform.startswith('linux') and os.environ.get('QF_GOV_PARENT_NETNS')
            and os.readlink('/proc/self/ns/net') != os.environ['QF_GOV_PARENT_NETNS'],
            'OS_network_namespace_required')
    mounts = Path('/proc/self/mountinfo').read_text().splitlines()
    require(any(row.split()[4] == '/' and 'ro' in row.split()[5].split(',') for row in mounts),
            'OS_readonly_root_required')
    sys.pycache_prefix = '/nonexistent/governance-window-source-only'
    sys.addaudithook(deny_native_side_effects)
    root = Path(args.root)
    require(root.is_absolute() and root.resolve(strict=True) == root, 'physical_root')
    require(bool(args.overlay_manifest) == bool(args.overlay_sha256), 'overlay_reference_pair_required')
    if args.overlay_manifest:
        overlay = json.loads(pinned(Path(args.overlay_manifest), args.overlay_sha256))
        scripts = root / '10_scripts'
        require(overlay['scripts_dir'] == str(scripts)
                and 0 < len(overlay['files']) <= MAX_OVERLAY_FILES, 'overlay_binding')
        require(any(row.split()[4] == str(scripts) and 'ro' in row.split()[5].split(',') for row in mounts),
                'OS_readonly_scripts_overlay_required')
        for name, row in overlay['files'].items():
            require(Path(name).name == name and name.endswith('.py'), 'invalid_overlay_filename')
            pinned(scripts / name, row['sha256'])
    raw = pinned(Path(args.bindings), args.bindings_sha256)
    allocation = root / '10_scripts' / NEW
    pinned(allocation, args.allocation_sha256)
    # The unused pycache prefix plus -B forces fresh source without pyc writes.
    sys.path.insert(0, str(root / '10_scripts'))
    from datetime import datetime, timezone
    module = load(allocation, args.allocation_sha256, 'actual_operational_allocation')
    plan = module.prepare_registration(root, json.loads(raw), datetime.now(timezone.utc))
    require(plan['status'] == 'REGISTRATION_INTENT_NOT_ACCEPTANCE', 'unexpected_native_plan')
    encoded = json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()
    print(json.dumps({'status': 'READ_ONLY_PREPARE_REGISTRATION_OK',
        'bindings_sha256': args.bindings_sha256, 'allocation_sha256': args.allocation_sha256,
        'overlay_manifest_sha256': args.overlay_sha256,
        'plan_sha256': hashlib.sha256(encoded).hexdigest(), 'plan': plan,
        'registration_performed': False, 'acceptance': False}))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['--_prepare']:
        prepare_child(argv[1:])
        return
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('site-helper', 'primitives', 'governance-tool', 'governance-sha256', 'candidate-dir',
                 'trace', 'trace-sha256', 'bindings', 'bindings-sha256', 'qualification',
                 'qualification-sha256', 'bundle-root', 'output'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--qualification-log', nargs=2, action='append', required=True, metavar=('PATH', 'SHA256'))
    p.add_argument('--supplemental-manifest')
    p.add_argument('--supplemental-sha256')
    p.add_argument('--outer-lock-fd', nargs=2, action='append', metavar=('EXISTING_PATH', 'INHERITED_FD'))
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--candidate-preflight', action='store_true',
                      help='actual bindings and candidate mount overlay; no stop/deploy/registration')
    args = p.parse_args(argv)
    print(json.dumps(Window(args).run(), sort_keys=True))


if __name__ == '__main__':
    main()
