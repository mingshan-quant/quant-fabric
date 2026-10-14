"""Main-only control-path support and exact bounded stop submission. No start or DB."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import time
import uuid
import importlib.util

PREFIX = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
OLD_ROOT = Path(PREFIX + '/r10-r2-business-continuation-20261010/continuation-20261014/hermes-linux-support-r5/candidate-linux-r1')
NEW_ROOT = Path(PREFIX + '/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/prepare-linux-v1-r3/candidate-linux-r1')
HERE = Path(PREFIX + '/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep/repair-r4')
SERVICE = 'hermes-gateway-cloud-hub.service'
PROPERTIES = ('Id', 'MainPID', 'ActiveState', 'SubState', 'ControlGroup', 'Result',
              'ExecMainStatus', 'TimeoutStopUSec', 'KillMode', 'KillSignal', 'Restart', 'RestartUSec')
WRAPPER_SHA = '9996862d0e9098318ba988aa9bc1f7c988af13217f66fc8fb5b044b4c7cb87e3'
OLD_FACTS_SHA = '5fc076d5e7ffe2d25e8007b71161686273900bae8daf6f943918f559b5319e04'
NEW_FACTS_SHA = '3e16214d385a02b58d503c49b8839a58eb19d54c9e4adc42a4ab87e0f5ccd593'
NEW_LAUNCHER_SHA = '3622bb6c2dcea69b5fb1ea5bde39f9a8510d451f0e72ba739165fb23de8221a5'


def need(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(rows):
        value = {}
        for key, item in rows:
            need(key not in value, 'duplicate_json_key')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: need(False, 'nonfinite_json'))


def signature(s):
    return [s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid, s.st_nlink,
            s.st_size, s.st_mtime_ns, s.st_ctime_ns]


@contextmanager
def directory(path, uid=0):
    """Walk with directory FDs; no lexical traversal or symlink ancestors."""
    path = Path(path)
    need(path.is_absolute() and '..' not in path.parts, 'absolute_plain_path_required')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            s = os.fstat(fd)
            need(s.st_uid in (0, uid) and not s.st_mode & 0o022, 'unsafe_directory_owner_or_mode')
        yield fd
    finally:
        os.close(fd)


def identity(path, uid=0, bound=65536, content=False):
    path = Path(path)
    with directory(path.parent, uid) as parent:
        try:
            before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return {'exists': False}
        need(before.st_uid == uid, 'foreign_leaf_owner')
        result = {'exists': True, 'signature': signature(before)}
        if stat.S_ISLNK(before.st_mode):
            need(not content, 'content_alias_refused')
            result['target'] = os.readlink(path.name, dir_fd=parent)
        else:
            need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                 and not before.st_mode & 0o022 and before.st_size <= bound, 'regular_leaf_bound_or_mode')
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
            try:
                need(signature(os.fstat(fd)) == signature(before), 'open_object_changed')
                raw = os.read(fd, bound + 1)
                need(len(raw) == before.st_size <= bound, 'read_bound_or_size_changed')
                need(signature(os.fstat(fd)) == signature(before), 'read_object_changed')
            finally:
                os.close(fd)
            result['sha256'] = sha(raw)
            if content:
                result['content'] = raw
        need(signature(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
             == signature(before), 'leaf_replaced_during_read')
        return result


def pinned(path, digest, uid=0, bound=1048576):
    row = identity(path, uid, bound)
    need(row.get('sha256') == digest, 'fixed_source_pin_changed:' + Path(path).name)
    return row


def create(path, raw, uid=0, before_effect=None):
    need(len(raw) <= 16384, 'small_control_bound')
    with directory(Path(path).parent, uid) as parent:
        if before_effect is not None:
            before_effect()
        fd = os.open(Path(path).name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            os.fsync(parent)
    return identity(path, uid)


def remove_owned(path, expected, uid=0, before_effect=None):
    need(identity(path, uid) == expected and expected.get('exists'), 'owned_object_changed')
    with directory(Path(path).parent, uid) as parent:
        need(signature(os.stat(Path(path).name, dir_fd=parent, follow_symlinks=False))
             == expected['signature'], 'owned_object_changed_before_unlink')
        if before_effect is not None:
            before_effect()
        os.unlink(Path(path).name, dir_fd=parent)
        os.fsync(parent)


def link_create(path, target, uid=0):
    with directory(Path(path).parent, uid) as parent:
        os.symlink(str(target), Path(path).name, dir_fd=parent)
        os.fsync(parent)
    return identity(path, uid)


def pointer_cas(path, expected, target, token, uid=0):
    """Original atomic-link pattern plus object preimage under its original writer lock.

    Cooperative CAS, not a kernel CAS against an unrelated root writer.
    """
    need(expected.get('target') and identity(path, uid) == expected, 'pointer_preimage_changed')
    temporary = Path(path).name + '.h217-' + token
    with directory(Path(path).parent, uid) as parent:
        os.symlink(str(target), temporary, dir_fd=parent)
        created = os.stat(temporary, dir_fd=parent, follow_symlinks=False)
        try:
            need(identity(path, uid) == expected, 'pointer_changed_before_replace')
            os.replace(temporary, Path(path).name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        finally:
            try:
                os.unlink(temporary, dir_fd=parent)
            except FileNotFoundError:
                pass
    result = identity(path, uid)
    need(result.get('target') == str(target)
         and result['signature'][:2] == signature(created)[:2], 'pointer_postimage_changed')
    return result


def unit_command(stop=False, before_effect=None):
    argv = (['/usr/bin/systemctl', 'stop', '--no-block', SERVICE] if stop else
            ['/usr/bin/systemctl', 'show', SERVICE, '--no-pager', '--property=' + ','.join(PROPERTIES)])
    deadline = time.monotonic() + 4
    if before_effect is not None:
        before_effect()
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}, start_new_session=True)
    streams = [bytearray(), bytearray()]
    try:
        with selectors.DefaultSelector() as selector:
            for index, stream in enumerate((proc.stdout, proc.stderr)):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ, index)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                need(remaining > 0, 'systemctl_deadline')
                for key, _ in selector.select(min(0.1, remaining)):
                    need(time.monotonic() < deadline, 'systemctl_select_deadline')
                    raw = os.read(key.fileobj.fileno(), 4096)
                    need(time.monotonic() < deadline, 'systemctl_read_deadline')
                    if not raw:
                        selector.unregister(key.fileobj)
                    else:
                        streams[key.data].extend(raw)
                        need(len(streams[key.data]) <= 8192, 'systemctl_output_bound')
        remaining = deadline - time.monotonic()
        need(remaining > 0, 'systemctl_wait_deadline')
        proc.wait(timeout=remaining)
        need(time.monotonic() < deadline and proc.returncode == 0, 'systemctl_terminal_failure')
        if stop:
            return {'unit': SERVICE, 'returncode': 0, 'stop_job_submitted': True,
                    'Gateway_exit_or_drain_proven': False, 'owned_systemctl_child_exit': True,
                    'stdout_bytes': len(streams[0]), 'stdout_sha256': sha(streams[0]),
                    'stderr_bytes': len(streams[1]), 'stderr_sha256': sha(streams[1])}
        rows = streams[0].decode().splitlines()
        value = dict(row.split('=', 1) for row in rows)
        need(len(value) == len(rows) and set(value) == set(PROPERTIES)
             and value['Id'] == SERVICE, 'systemctl_exact_property_binding')
        return value
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
        proc.stdout.close()
        proc.stderr.close()


def system_show():
    return unit_command()


def unit_stop_submit(before_effect=None):
    return unit_command(stop=True, before_effect=before_effect)


@dataclass(frozen=True)
class Layout:
    home: Path = Path('/opt/quant-fabric/09_configs/hermes')
    pointer: Path = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
    old: Path = OLD_ROOT / 'source'
    new: Path = NEW_ROOT / 'source'
    old_selection: Path = OLD_ROOT / 'synthetic-home/installs/738dd0a0dec02206'
    new_selection: Path = NEW_ROOT / 'synthetic-home/installs/27c9158dc9ed6c2a'
    wrapper: Path = Path('/opt/quant-fabric/10_scripts/hermes_gateway_cloud_hub_run.sh')
    writer_lock: Path = Path(PREFIX + '/factory-governance-sop219-20261009/hermes-upgrade-candidate/production-transaction-R2/transaction.lock')
    uid: int = 0

    @property
    def pm_link(self):
        return self.home / 'installs/27c9158dc9ed6c2a'

    @property
    def hold(self):
        return self.home / '.drain_request.json'


def control_pins(layout):
    pinned(layout.wrapper, WRAPPER_SHA, layout.uid, 4096)
    pinned(layout.old_selection / 'facts.json', OLD_FACTS_SHA, layout.uid, 16384)
    pinned(layout.new_selection / 'facts.json', NEW_FACTS_SHA, layout.uid, 16384)
    installed = decode(identity(layout.new.parent / 'INSTALLATION.json', layout.uid, 16384, content=True)['content'])
    need(installed['source'] == str(layout.new) and installed['source_commit'] == 'e06df9c2eae6901f4c88f464e0ae6e753c0428b8'
         and installed['owner_home'] == str(layout.new.parent / 'synthetic-home')
         and installed['selection_file'] == str(layout.new_selection / 'facts.json')
         and installed['selection_sha256'] == NEW_FACTS_SHA and installed['extras'] == ['messaging', 'google'],
         'actual_existing220_PM_install_contract_changed')
    pinned(layout.new / '.hermes/bin/hermes', NEW_LAUNCHER_SHA, layout.uid, 16384)
    need(sha(str(layout.new).encode())[:16] == layout.new_selection.name, 'source_install_key_changed')
    old_binding = identity(layout.home / 'installs/738dd0a0dec02206', layout.uid)
    need(old_binding.get('target') == str(layout.old_selection), 'old_PM_binding_changed')
    physical216 = Path(PREFIX + '/factory-governance-sop219-20261009/hermes-upgrade-candidate/final')
    pinned(physical216 / 'installs/f6f3f8b09786d752/facts.json',
           'e8ad368c212a2a0121cba4393b40634d5a16c53c2eb962dd1c7114382d183a2b', layout.uid, 16384)
    need(identity(layout.home / 'installs/f6f3f8b09786d752', layout.uid).get('target') ==
         str(physical216 / 'installs/f6f3f8b09786d752'), 'physical216_PM_consumer_binding_must_remain')
    with directory(physical216 / 'tools/python-3.14.7+20260901-linux-x64/bin', layout.uid):pass
    need((physical216 / 'tools/python-3.14.7+20260901-linux-x64/bin/python3.14').exists(),
         'physical216_interpreter_must_not_be_retired')
    source_pins = decode(identity(Path(__file__).parent / 'SOURCE_PINS.json', layout.uid,
                                  16384, content=True)['content'])
    for label, root in (('old', layout.old), ('new', layout.new)):
        for relative, digest in source_pins[label].items():
            pinned(root / relative, digest, layout.uid)
    for selected in (layout.old_selection, layout.new_selection):
        need(not identity(selected / 'publication.json', layout.uid).get('exists'), 'pending_PM_publication')


@contextmanager
def locks(layout):
    paths = (layout.writer_lock, layout.old_selection / '.install.lock',
             layout.new_selection / '.install.lock')
    fds = []
    acquired = []
    try:
        for path in paths:
            expected = identity(path, layout.uid, 4096)
            need(expected.get('exists') and 'target' not in expected, 'existing_original_lock_required')
            with directory(path.parent, layout.uid) as parent:
                fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
            fds.append(fd)
            need(signature(os.fstat(fd)) == expected['signature'], 'lock_object_changed')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired.append((path, expected, fd))
        yield
        for path, expected, fd in acquired:
            need(identity(path, layout.uid, 4096) == expected
                 and signature(os.fstat(fd)) == expected['signature'], 'original_lock_replaced')
    finally:
        for fd in reversed(fds):
            os.close(fd)


def stopped(row):
    need(row['Id'] == SERVICE and row['MainPID'] == '0'
         and row['ActiveState'] == 'inactive' and row['SubState'] == 'dead', 'Gateway_not_cleanly_inactive')
    need(row['Result'] == 'success', 'Gateway_stop_not_success')
    group = row['ControlGroup'] or '/system.slice/' + SERVICE
    need(group == '/system.slice/' + SERVICE, 'unbound_cgroup_path')
    cg_path = Path(__file__).parent / 'cgroup_v1.py'
    pins = decode(identity(Path(__file__).parent / 'RUNTIME_PINS.json', content=True)['content'])
    raw = identity(cg_path, content=True, bound=32768)['content']
    need(sha(raw) == pins['runtime_files']['cgroup_v1.py']['sha256'], 'v1_empty_membership_helper_pin_changed')
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location('stopped_v1', cg_path))
    exec(compile(raw, str(cg_path), 'exec'), module.__dict__)
    topology = Path('/proc/self/mountinfo').read_text()
    bindings = module.mount_bindings(topology, {key: group for key in ('memory', 'cpu', 'pids')})
    need(system_show() == row, 'Gateway_unit_changed_before_v1_empty_check')
    for binding in bindings.values():
        # ENOENT is accepted only for the exact unit leaf under a verified cgroup parent.
        parent = module.open_directory(binding['path'].parent)
        try:
            parent_identity = module.fd_identity(parent, binding, True)
            try: leaf = os.open(binding['path'].name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            except FileNotFoundError as exc:
                need(exc.errno == 2, 'unit_leaf_absence_unproven')
                need(module.fd_identity(parent, binding, True) == parent_identity, 'unit_parent_FD_changed')
                try: os.stat(binding['path'].name, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError as absent: need(absent.errno == 2, 'unit_leaf_absence_unproven')
                else: raise ValueError('unit_leaf_appeared_after_absence')
                continue
            try:
                leaf_identity = module.fd_identity(leaf, binding, True)
                leaf_signature = signature(os.fstat(leaf))
                def leaf_bound():
                    need(module.fd_identity(parent, binding, True) == parent_identity, 'unit_parent_FD_changed')
                    need(module.fd_identity(leaf, binding, True) == leaf_identity, 'unit_leaf_FD_changed')
                    need(signature(os.fstat(leaf)) == leaf_signature and
                         signature(os.stat(binding['path'].name, dir_fd=parent, follow_symlinks=False)) == leaf_signature,
                         'unit_leaf_path_or_directory_changed')
                    need(Path('/proc/self/mountinfo').read_text() == topology, 'Gateway_v1_mount_topology_changed')
                scan_deadline = time.monotonic() + 1
                def no_children():
                    need(time.monotonic() < scan_deadline, 'unit_leaf_enumeration_deadline')
                    with os.scandir(leaf) as entries:
                        count = 0
                        for entry in entries:
                            count += 1
                            need(count <= 256, 'unit_leaf_enumeration_bound')
                            need(time.monotonic() < scan_deadline, 'unit_leaf_enumeration_deadline')
                            item = entry.stat(follow_symlinks=False)
                            need(not stat.S_ISDIR(item.st_mode), 'Gateway_v1_child_cgroup_refused')
                            need(stat.S_ISREG(item.st_mode) and item.st_dev == leaf_identity[0],
                                 'unit_leaf_entry_alias_or_identity_unproven')
                    need(time.monotonic() < scan_deadline, 'unit_leaf_enumeration_deadline')
                leaf_bound()
                no_children()
                leaf_bound()
                node = os.open('cgroup.procs', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=leaf)
                try:
                    module.fd_identity(node, binding)
                    members = os.read(node, 4097)
                    need(len(members) <= 4096 and not members.strip(), 'Gateway_v1_cgroup_not_empty')
                finally: os.close(node)
                need(system_show() == row, 'Gateway_unit_changed_during_leaf_empty_check')
                leaf_bound()
                no_children()
                leaf_bound()
                need(time.monotonic() < scan_deadline, 'unit_leaf_enumeration_deadline')
            finally: os.close(leaf)
        finally: os.close(parent)
    need(Path('/proc/self/mountinfo').read_text() == topology, 'Gateway_v1_mount_topology_changed')
    need(system_show() == row, 'Gateway_unit_changed_during_v1_empty_check')


def epoch():
    def proc_text(path, bound):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            raw = os.read(fd, bound + 1)
            need(len(raw) <= bound, 'epoch_read_bound')
            return raw.decode()
        finally:
            os.close(fd)
    boot = proc_text('/proc/sys/kernel/random/boot_id', 64).strip()
    pid1 = proc_text('/proc/1/stat', 8192).rsplit(')', 1)[1].split()[19]
    need(re.fullmatch(r'[0-9a-f-]{36}', boot) and pid1.isdigit(), 'instantiation_epoch_unproven')
    return boot + ':' + pid1


def process_binding(pid, source, python):
    """Fixed PID only. No cmdline, environment, process scan, or secret data."""
    need(type(pid) is int and pid > 0, 'live_Gateway_PID_required')
    root = Path('/proc') / str(pid)
    def start():
        fd = os.open(root / 'stat', os.O_RDONLY | os.O_NOFOLLOW)
        try:
            raw = os.read(fd, 8193)
        finally:
            os.close(fd)
        need(len(raw) <= 8192, 'process_stat_bound')
        need(raw.split(b' ', 1)[0] == str(pid).encode(), 'process_stat_PID_changed')
        robust = int(raw.rsplit(b')', 1)[1].split()[19])
        # Preserve the original status.py consumer's exact Linux start-time interpretation.
        need(robust == int(raw.split()[21]), 'original_start_time_parser_not_equivalent')
        return robust
    before = start()
    exe, cwd = os.readlink(root / 'exe'), os.readlink(root / 'cwd')
    need(exe == str(python) and cwd == str(source), 'held_PID_source_or_executable_changed')
    need(start() == before and os.readlink(root / 'exe') == exe and os.readlink(root / 'cwd') == cwd,
         'held_process_replaced_during_read')
    return {'pid': pid, 'start_time': before, 'exe': exe, 'cwd': cwd}


def observed(layout):
    control_pins(layout)
    contract = decode(identity(Path(__file__).parent / 'SOURCE_PINS.json', layout.uid, 16384, content=True)['content'])
    for path, digest in contract['retained_contract_files'].items():
        pinned(Path(path), digest, layout.uid)
    pointer = identity(layout.pointer, layout.uid)
    need(pointer.get('target') in (str(layout.old), str(layout.new)), 'foreign_source_pointer')
    binding = identity(layout.pm_link, layout.uid)
    need(not binding['exists'] or binding.get('target') == str(layout.new_selection), 'foreign_new_PM_binding')
    hold = identity(layout.hold, layout.uid)
    need('target' not in hold, 'hold_alias_preserved_not_followed')
    return {'pointer': pointer, 'new_PM_link': binding,
            'hold': hold, 'unit': system_show(),
            'DB_opened': False, 'drained': 'NOT_PROVEN_BY_THIS_COLLECTOR'}


def read_kernel_locks():
    """One bounded kernel metadata pass. Never scan descriptors or DB payloads."""
    deadline = time.monotonic() + 2
    fd = os.open('/proc/locks', os.O_RDONLY | os.O_NOFOLLOW)
    chunks, size = [], 0
    try:
        while True:
            need(time.monotonic() < deadline, 'kernel_lock_read_deadline')
            part = os.read(fd, min(65536, 524289 - size))
            need(time.monotonic() < deadline, 'kernel_lock_read_deadline')
            if not part:
                break
            chunks.append(part)
            size += len(part)
            need(size <= 524288, 'kernel_lock_read_bound')
    finally:
        os.close(fd)
    raw = b''.join(chunks)
    need(not raw or raw.endswith(b'\n'), 'kernel_lock_incomplete_line')
    return raw.decode('ascii')


def kernel_lock_owners(text, exact):
    """Only exact per-home/host singleton lock inodes; unrelated entries never exported."""
    found = {name: set() for name in exact.values()}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 8 or fields[1] == '->':
            continue
        try:
            major, minor, inode = fields[5].split(':')
            key = (os.makedev(int(major, 16), int(minor, 16)), int(inode))
        except ValueError:
            continue
        label = exact.get(key)
        if label is None:
            continue
        need(fields[1:4] == ['FLOCK', 'ADVISORY', 'WRITE']
             and fields[6:8] == ['0', 'EOF'], 'singleton_kernel_lock_shape_unproven')
        need(re.fullmatch(r'-?\d+', fields[4]) is not None, 'singleton_holder_PID_unproven')
        found[label].add(int(fields[4]))
    return {name: sorted(pids) for name, pids in found.items()}


def home_binding(layout, process):
    """HOME belongs to live PID via original pid records AND live singleton flock owners."""
    pid_path, lock_path = layout.home / 'gateway.pid', layout.home / 'gateway.lock'
    host_root = Path('/root/.local/state/hermes/gateway-locks')
    # This exact native root was bound by Main's02:46 receipt. No environment/secret reads,
    # alias search or fallback to a guessed root. Tests replace it with an own fixture.
    host_root = getattr(layout, 'host_root', host_root)
    host_path, host_lock = host_root / 'host-gateway.json', host_root / 'host-gateway.lock'
    rows = {}
    for name, path in [('gateway_pid', pid_path), ('gateway_lock', lock_path),
                       ('host_record', host_path), ('host_lock', host_lock)]:
        rows[name] = identity(path, layout.uid, 4096, content=True)
        need(rows[name].get('exists'), 'HOME_binding_object_absent:' + name)
    pid = decode(rows['gateway_pid'].pop('content'))
    lock = decode(rows['gateway_lock'].pop('content'))
    host = decode(rows['host_record'].pop('content'))
    rows['host_lock'].pop('content')
    for value in (pid, lock):
        need(value.get('kind') == 'hermes-gateway' and value.get('pid') == process['pid']
             and value.get('start_time') == process['start_time']
             and value.get('hermes_home') == str(layout.home), 'HOME_pid_lock_record_mismatch')
    need(host.get('role') == 'gateway' and host.get('pid') == process['pid']
         and host.get('startTime') == process['start_time'] and host.get('home') == str(layout.home),
         'HOME_host_record_mismatch')
    exact = {(rows['gateway_lock']['signature'][0], rows['gateway_lock']['signature'][1]): 'gateway',
             (rows['host_lock']['signature'][0], rows['host_lock']['signature'][1]): 'host'}
    owners = kernel_lock_owners(read_kernel_locks(), exact)
    need(owners == {'gateway': [process['pid']], 'host': [process['pid']]},
         'HOME_live_singleton_holder_unproven')
    for name, path in [('gateway_pid', pid_path), ('gateway_lock', lock_path),
                       ('host_record', host_path), ('host_lock', host_lock)]:
        need(identity(path, layout.uid, 4096) == rows[name], 'HOME_record_or_lock_object_changed')
    return {'qualification': 'BOUND_ORIGINAL_HOME_RECORDS_AND_LIVE_KERNEL_SINGLETON_LOCKS',
            'home': str(layout.home), 'pid': process['pid'], 'start_time': process['start_time'],
            'record_identities': rows, 'exact_kernel_holder_pids': owners,
            'argv_token_profiles_or_environment_exported': False}


def status_projection(layout, unit):
    """Normal heartbeat observation is distinct from owned-marker fresh drain."""
    need(unit['ActiveState'] == 'active' and unit['SubState'] == 'running', 'running_Gateway_status_required')
    source = Path(identity(layout.pointer, layout.uid)['target'])
    need(source in (layout.old, layout.new), 'status_known_source_required')
    old = source == layout.old
    owner = (layout.old.parent if old else layout.new.parent) / 'synthetic-home'
    binding = process_binding(int(unit['MainPID']), source,
                              owner / 'tools/python-3.14.7+20260901-linux-x64/bin/python3.14')
    home = home_binding(layout, binding)
    row = identity(layout.home / 'gateway_state.json', layout.uid, 65536, content=True)
    need(row.get('exists'), 'runtime_status_absent')
    body = decode(row.pop('content'))
    need(body.get('pid') == binding['pid'] and body.get('start_time') == binding['start_time']
         and body.get('kind') == 'hermes-gateway', 'runtime_status_process_mismatch')
    # The real status updater copies only kind/pid/argv/start_time, NOT hermes_home.
    # If a retained legacy field is present it must agree; absence is not a HOME fault.
    if 'hermes_home' in body:
        need(body['hermes_home'] == str(layout.home), 'runtime_status_retained_HOME_field_conflict')
    commit = '71d34bad1045610252eda02ee79549436896e784' if old else 'e06df9c2eae6901f4c88f464e0ae6e753c0428b8'
    need(body.get('code_sha') == commit, 'runtime_loaded_source_unproven')
    count = body.get('active_agents')
    need(type(count) is int and count >= 0, 'runtime_count_missing_or_invalid')
    need(isinstance(body.get('updated_at'), str) and re.fullmatch(
         r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', body['updated_at']),
         'runtime_timestamp_shape_invalid')
    updated = datetime.fromisoformat(body['updated_at'])
    need(updated.tzinfo is not None, 'runtime_timestamp_not_timezone_bound')
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    # Original producer's60s housekeeping and both old/new readers'120s stale TTL.
    # This applies only to normal status/liveness, NEVER stop/release admission.
    need(-2 <= age <= 120, 'normal_runtime_heartbeat_stale_120s')
    state = body.get('gateway_state')
    need(state in ('running', 'degraded', 'draining'), 'runtime_state_unproven')
    work = body.get('active_work')
    platform = (body.get('platforms') or {}).get('qqbot')
    qq = {'qualification': 'UNKNOWN_NOT_MESSAGING_PROOF'}
    if isinstance(platform, dict):
        qq = {key: platform.get(key) for key in
              ('state', 'writer_pid', 'writer_start_time', 'updated_at', 'needs_attention')}
        qq['same_gateway_writer'] = (platform.get('writer_pid') == binding['pid'] and
                                     platform.get('writer_start_time') == binding['start_time'])
        qq['qualification'] = 'NATIVE_STATE_METADATA_NOT_MESSAGE_DELIVERY'
    kinds = None
    if work is not None:
        need(type(work) is list and len(work) <= 1024, 'active_work_shape_or_count_bound')
        kinds = {'chat': 0, 'cron': 0, 'api': 0, 'deferred': 0}
        for item in work:
            need(type(item) is dict and item.get('kind') in kinds, 'unknown_active_work_kind')
            kinds[item['kind']] += 1
    need(system_show() == unit and process_binding(binding['pid'], source,
         owner / 'tools/python-3.14.7+20260901-linux-x64/bin/python3.14') == binding, 'Gateway_changed_during_status_read')
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    need(-2 <= age <= 120, 'normal_runtime_heartbeat_stale_120s')
    return {'source_identity': row, 'process': binding, 'HOME_binding': home, 'code_sha': commit,
            'gateway_state': state, 'active_agents_observed': count, 'active_work_kind_counts': kinds,
            'active_work_key_present': 'active_work' in body,
            'active_work_serialization': 'NATIVE_NULL' if 'active_work' in body and work is None else
                                         ('ABSENT' if 'active_work' not in body else 'NATIVE_LIST'),
            'active_work_currentness': 'TRANSITION_SNAPSHOT_NOT_REFRESHED_BY_1S_COUNT_UPDATE',
            'per_counter_refresh_timestamp': 'NOT_PUBLISHED_GENERIC_UPDATED_AT_IS_NOT_COUNTER_PROVENANCE',
            'updated_at': body['updated_at'], 'age_seconds': age,
            'freshness_rule': 'NORMAL_60S_HEARTBEAT_ORIGINAL_READER_120S_TTL_NOT_DRAIN_ADMISSION',
            'zero_counter': count == 0,
            'QQ_native_state_projection': qq,
            'qualification': 'STATUS_COUNTERS_ONLY_NOT_ALL_INFLIGHT_OR_DRAIN_PROOF',
            'argv_events_session_ids_models_or_content_exported': False}


def drain_clock_check(result):
    """No I/O: the last clock check must directly precede return or an effect syscall."""
    updated = datetime.fromisoformat(result['updated_at'])
    requested = datetime.fromisoformat(result['owned_marker_requested_at'])
    now = datetime.now(timezone.utc)
    age = (now - updated).total_seconds()
    marker_age = (now - requested).total_seconds()
    need(-2 <= age <= 5, 'fresh_drain_counter_not_within_5s')
    need(0 <= marker_age < 3600, 'owned_drain_marker_not_active')
    need(updated >= requested, 'runtime_update_predates_owned_hold')
    result['age_seconds'] = age
    result['owned_marker_age_seconds'] = marker_age
    result['clock_checked_at'] = now.isoformat()


def drain_effect_check(layout, result, owned):
    need(identity(layout.hold, layout.uid, 16384) == owned,
         'owned_drain_marker_changed_during_observation')
    need(epoch() == result['owned_marker_epoch'], 'owned_drain_marker_identity_or_epoch_changed')
    drain_clock_check(result)


def fresh_drain_projection(layout, unit, owned):
    """No new fields in producer: bind actual update to owned original marker and5s counter age."""
    hold_row = identity(layout.hold, layout.uid, 16384, content=True)
    need(hold_row.get('exists'), 'owned_drain_marker_absent')
    body = decode(hold_row.pop('content'))
    need(hold_row == owned and body.get('action') == 'drain' and body.get('epoch') == epoch(),
         'owned_drain_marker_identity_or_epoch_changed')
    stamp = body.get('requested_at')
    need(isinstance(stamp, str) and re.fullmatch(
         r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', stamp),
         'owned_drain_marker_timestamp_unproven')
    requested = datetime.fromisoformat(stamp)
    need(requested.tzinfo is not None and 0 <=
         (datetime.now(timezone.utc) - requested).total_seconds() < 3600, 'owned_drain_marker_not_active')
    result = status_projection(layout, unit)
    need(result['gateway_state'] == 'draining' and result['zero_counter'],
         'drain_watcher_zero_status_not_observed')
    result['freshness_rule'] = 'OWNED_HOLD_AFTER_REQUEST_DRAINING_STATUS_5S_NOT_WORK_COMPLETENESS'
    result['owned_marker_identity'] = owned
    result['owned_marker_requested_at'] = stamp
    result['owned_marker_epoch'] = body['epoch']
    drain_effect_check(layout, result, owned)
    return result


def phase(action, layout, transaction, main_drained=False, main_native=False):
    """Explicit small changes; only supervised-stop submits the exact original stop job."""
    need(re.fullmatch(r'[a-z0-9-]{1,64}', transaction.name), 'transaction_name_bound')
    with directory(transaction, layout.uid):
        pass
    with locks(layout):
        before = observed(layout)
        if action == 'hold':
            need(before['pointer'].get('target') == str(layout.old), 'old_pointer_required')
            need(not before['hold']['exists'], 'preexisting_hold_preserved')
            body = {'action': 'drain', 'requested_at': datetime.now(timezone.utc).isoformat(),
                    'principal': 'Main-hermes220-' + transaction.name, 'epoch': epoch(),
                    'suppress_notification': True}
            raw = json.dumps(body, sort_keys=True).encode() + b'\n'
            intent = {'action': action, 'before': before, 'planned_sha256': sha(raw)}
            create(transaction / (action + '.intent.json'), json.dumps(intent).encode(), layout.uid)
            result = {'hold': create(layout.hold, raw, layout.uid), 'drained': False}
        elif action == 'bind-pm':
            need(before['pointer'].get('target') == str(layout.old), 'old_pointer_required')
            need(not before['new_PM_link']['exists'], 'preexisting_PM_link_preserved')
            create(transaction / (action + '.intent.json'), json.dumps({'before': before}).encode(), layout.uid)
            result = {'new_PM_link': link_create(layout.pm_link, layout.new_selection, layout.uid)}
        elif action in ('planned-stop-old', 'planned-stop-new', 'supervised-stop-old', 'supervised-stop-new'):
            need(main_drained, 'Main_actual_drained_ack_required_not_a_machine_proof')
            old = action.endswith('-old')
            source = layout.old if old else layout.new
            owner = (layout.old.parent if old else layout.new.parent) / 'synthetic-home'
            python = owner / 'tools/python-3.14.7+20260901-linux-x64/bin/python3.14'
            need(before['pointer'].get('target') == str(source), 'planned_stop_source_pointer_changed')
            need(before['unit']['ActiveState'] == 'active' and before['unit']['SubState'] == 'running',
                 'planned_stop_running_Gateway_required')
            # The watcher can consume the marker before Main submits systemctl stop. Do not permit
            # a clean exit to auto-respawn under an always/on-success policy.
            supervised = action.startswith('supervised-stop-')
            if supervised:
                need(before['unit']['Restart'] == 'always' and before['unit']['RestartUSec'] == '10s'
                     and before['unit']['TimeoutStopUSec'] == '4min' and before['unit']['KillMode'] == 'process'
                     and before['unit']['KillSignal'] == '15', 'fresh_exact_supervisor_policy_changed')
            else:
                need(before['unit']['Restart'] in ('no', 'on-failure', 'on-abnormal', 'on-abort', 'on-watchdog'),
                     'planned_stop_clean_exit_may_auto_respawn_use_original_supervised_stop_protocol')
            owned = decode(identity(transaction / 'hold.result.json', layout.uid, content=True)['content'])['hold']
            need(before['hold'] == owned, 'owned_hold_drift')
            drain_status = fresh_drain_projection(layout, before['unit'], owned)
            process = process_binding(int(before['unit']['MainPID']), source, python)
            marker = layout.home / '.gateway-planned-stop.json'
            need(not identity(marker, layout.uid).get('exists'), 'preexisting_planned_stop_preserved')
            body = {'target_pid': process['pid'], 'target_start_time': process['start_time'],
                    'stopper_pid': os.getpid(), 'written_at': datetime.now(timezone.utc).isoformat()}
            raw = json.dumps(body, sort_keys=True).encode() + b'\n'
            create(transaction / (action + '.intent.json'), json.dumps({'before': before,
                   'process': process, 'planned_sha256': sha(raw)}).encode(), layout.uid)
            need(system_show() == before['unit'] and process_binding(process['pid'], source, python) == process,
                 'planned_stop_Gateway_changed_before_create')
            submitted_at = time.monotonic()
            request = create(marker, raw, layout.uid,
                             before_effect=lambda: drain_effect_check(layout, drain_status, owned))
            result = {'request': request, 'bound_process': process,
                      'drain_status_observation': drain_status,
                      'Gateway_watcher_may_begin_graceful_exit': True, 'service_stop_invoked': False}
            if supervised:
                # Stop submission follows immediately; no network/app call or await between the
                # marker and this exact original-unit command. Cancellation is allowed to leave
                # old code held, NEVER advance the pointer. The observed restart delay is 10s;
                # bound the submission interval strictly below it, then verify actual stop later.
                need(time.monotonic() - submitted_at < 5, 'planned_marker_to_stop_submission_deadline')
                result['submission'] = unit_stop_submit(before_effect=lambda: drain_clock_check(drain_status))
                need(time.monotonic() - submitted_at < 9, 'stop_submission_exceeded_actual_restart_interval')
                result['service_stop_invoked'] = True
                result['service_stopped_or_children_reaped'] = 'NOT_PROVEN_BY_SUBMISSION'
        elif action in ('forward', 'restore'):
            need(main_drained, 'Main_actual_drained_ack_required_not_a_machine_proof')
            stopped(before['unit'])
            owned = decode(identity(transaction / 'hold.result.json', layout.uid, content=True)['content'])['hold']
            need(before['hold'] == owned, 'owned_hold_drift')
            bound = decode(identity(transaction / 'bind-pm.result.json', layout.uid, content=True)['content'])['new_PM_link']
            need(before['new_PM_link'] == bound and bound.get('target') == str(layout.new_selection), 'owned_PM_link_drift')
            if action == 'forward':
                baseline = decode(identity(transaction / 'hold.intent.json', layout.uid, content=True)['content'])['before']['pointer']
                target = layout.new
            else:
                baseline = decode(identity(transaction / 'forward.result.json', layout.uid, content=True)['content'])['pointer']
                target = layout.old
            need(before['pointer'] == baseline, 'exact_pointer_preimage_required')
            create(transaction / (action + '.intent.json'), json.dumps({'before': before, 'target': str(target)}).encode(), layout.uid)
            stopped(system_show())
            result = {'pointer': pointer_cas(layout.pointer, baseline, target, uuid.uuid4().hex, layout.uid),
                      'service_started': False, 'live_DB_rewound': False}
        elif action == 'release-hold':
            need(main_native, 'Main_native_and_current_state_ack_required_not_a_machine_proof')
            need(before['pointer'].get('target') in (str(layout.old), str(layout.new)), 'known_pointer_required')
            need(before['unit']['ActiveState'] == 'active' and before['unit']['SubState'] == 'running'
                 and int(before['unit']['MainPID']) > 0, 'Gateway_running_required')
            owned = decode(identity(transaction / 'hold.result.json', layout.uid, content=True)['content'])['hold']
            need(before['hold'] == owned, 'owned_hold_drift')
            native_status = fresh_drain_projection(layout, before['unit'], owned)
            create(transaction / (action + '.intent.json'), json.dumps({'before': before}).encode(), layout.uid)
            remove_owned(layout.hold, owned, layout.uid,
                         before_effect=lambda: drain_effect_check(layout, native_status, owned))
            result = {'owned_hold_removed': True, 'foreign_ESTOP_or_other_holds_removed': False,
                      'runtime_identity_observed': native_status,
                      'native_qualification': 'MAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED_BY_THIS_TOOL'}
        else:
            raise ValueError('unsupported_phase')
        create(transaction / (action + '.result.json'), json.dumps(result).encode(), layout.uid)
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('observe', 'hold', 'bind-pm', 'planned-stop-old', 'planned-stop-new',
                                         'supervised-stop-old', 'supervised-stop-new', 'forward', 'restore', 'release-hold'))
    parser.add_argument('--transaction')
    parser.add_argument('--main-execute', action='store_true')
    parser.add_argument('--main-actual-drained', action='store_true')
    parser.add_argument('--main-native-and-current-state-accepted', action='store_true')
    args = parser.parse_args()
    need(os.geteuid() == 0 and Path(__file__).resolve().parent == HERE, 'exact_Main_Hub_entry_required')
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('whole_20s_bound')))
    signal.alarm(20)
    try:
        layout = Layout()
        if args.action == 'observe':
            result = observed(layout)
            if result['unit']['ActiveState'] == 'active' and result['unit']['SubState'] == 'running':
                result['runtime_status_projection'] = status_projection(layout, result['unit'])
        else:
            need(args.main_execute and args.transaction, 'explicit_Main_execute_required')
            need(re.fullmatch(r'[a-z0-9-]{1,64}', args.transaction), 'transaction_name_bound')
            result = phase(args.action, layout, HERE / 'runs' / args.transaction,
                           args.main_actual_drained, args.main_native_and_current_state_accepted)
        output = json.dumps({'action': args.action, 'result': result, 'production_qualification_not_issued_by_tool': True})
        need(len(output.encode()) <= 16384, 'stdout_16KiB_bound')
        print(output)
    except (OSError, ValueError, TimeoutError, KeyError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'HELD_KEEP_CONTROLS', 'error_class': type(error).__name__,
                          'code': str(error) if isinstance(error, (ValueError, TimeoutError)) else 'native_object_or_contract_unavailable',
                          'automatic_retry_or_rollback': False}))
        raise SystemExit(2)
    finally:
        signal.alarm(0)


if __name__ == '__main__':
    main()

