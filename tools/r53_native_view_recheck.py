"""Fixed one-file native controller forward candidate. Root CLI is NOT adopted.

No SSH, arbitrary path, account/firewall, bot stop or database writer interface.
Every uncertain service operation keeps its durable pending receipt. No retry or
rollback is automatic. --inspect is read only. Tests inject a Host, never Root.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import sqlite3
import stat
import subprocess
import sys
import time
import socket
import signal
import urllib.request

DELIVERY_SHA256 = '280c80d4076f12694b6027ec106468e54f48944bf23305c99f7349268a784de8'
SPEC_SHA256 = '0d80a306ee2cc35eb6dc8162409ddce4fbabdc55029aa2a7216eddca969ce75f'
STAGE = Path('/root/qf-r53-native-view-recheck-eof-b80fc02b')
PARENT = 'qf-native-supervisor.service'
CHILD = 'qf-native-dry-fa4f2ad1abc175d95d5e1c42e05223d7.service'
CONFIG = Path('/opt/quant-fabric/09_configs/research_executor_v1/native_runtime.json')
DB = Path('/opt/quant-fabric/14_ledgers/research_consumer_v1/consumer.sqlite3')
PYTHON = '/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
CLEAN = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
IMDS_SECONDS = 9.0
PARENT_SETTLE_SECONDS = 4.0
PROC_READ_SECONDS = 1.0
CAS_SHA256 = '18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38'
CAS_SOURCE = Path('/usr/local/libexec/quant-fabric/r51/main-cas-' + CAS_SHA256 + '.py')
MAIN_TASK = 'r51-mini-main-20261029'
MAIN_RECEIPT = '33dcf78d9d08d687aeba7a480e6a3898613376a26652f9d4d724380474f23499'
LEDGER_ANCHOR = {'bytes':442485, 'sha256':'e8f72470ef888f9ba2fc2ab670c7dc55d30659c8f2af647638771d60db39816b', 'revision':232}


class Unknown(RuntimeError):
    pass


def need(ok, why):
    if not ok:
        raise Unknown(why)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            need(k not in out, 'duplicate_json_key')
            out[k] = v
        return out
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                      parse_constant=lambda _: need(False, 'nonfinite_json'))


def parse_parent_bind_paths(raw):
    """Only the fixed two-bind v239 terse a(ssbt) contract, no C-escape fallback.

    Frozen paths are plain ASCII. All four tuple fields are checked: absence
    cannot be ignored and each bind must retain the recursive MS_REC flag.
    """
    need(type(raw) is bytes and 0 < len(raw) <= 8192, 'parent_bind_query_shape')
    row = rb'"(/[A-Za-z0-9._/-]+)" "(/[A-Za-z0-9._/-]+)" false 16384'
    match = re.fullmatch(rb'a\(ssbt\) 2 ' + row + b' ' + row + b'\n', raw)
    need(match is not None, 'parent_bind_query_shape')
    source1, target1, source2, target2 = (value.decode('ascii') for value in match.groups())
    binds = [(source1, target1, False, 16384), (source2, target2, False, 16384)]
    need(len(set(binds)) == 2, 'parent_bind_query_duplicate')
    return binds


def parse_parent_tmpfs(raw):
    """Only the original empty property or one explicit readonly /root mask."""
    need(type(raw) is bytes and raw in (b'a(ss) 0\n', b'a(ss) 1 "/root" "ro"\n'),
         'parent_tmpfs_query_shape')
    return [] if raw == b'a(ss) 0\n' else [('/root', 'ro')]


class Files:
    def __init__(self, root=Path('/'), owner_uid=0):
        self.root, self.owner = Path(root), owner_uid  # Fixture-only, CLI never exposes either.

    def path(self, absolute):
        absolute = Path(absolute)
        need(absolute.is_absolute() and '..' not in absolute.parts, 'fixed_absolute_path')
        return self.root / str(absolute).lstrip('/')

    def directory(self, absolute):
        target = self.path(absolute)
        p = self.root
        for part in ('',) + target.relative_to(self.root).parts:
            if part:
                p = p / part
            s = p.lstat()
            need(stat.S_ISDIR(s.st_mode) and s.st_uid == self.owner
                 and not stat.S_IMODE(s.st_mode) & 0o022, 'untrusted_directory')
        return target

    def read(self, absolute, pin=None, cap=100000, private=False):
        path = self.path(absolute)
        self.directory(Path(absolute).parent)
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            s = os.fstat(fd)
            need(stat.S_ISREG(s.st_mode) and s.st_uid == self.owner and s.st_nlink == 1
                 and not s.st_mode & 0o022 and 0 < s.st_size <= cap
                 and (not private or stat.S_IMODE(s.st_mode) == 0o600), 'untrusted_file')
            raw = bytearray()
            while True:
                b = os.read(fd, min(65536, cap + 1 - len(raw)))
                if not b:
                    break
                raw.extend(b)
                need(len(raw) <= cap, 'file_growth')
            end = os.fstat(fd)
            at = path.lstat()
            identity = lambda x: (x.st_dev, x.st_ino, x.st_mode, x.st_uid, x.st_gid,
                                  x.st_nlink, x.st_size, x.st_mtime_ns, x.st_ctime_ns)
            need(identity(s) == identity(end) == identity(at) and len(raw) == s.st_size,
                 'file_changed')
            raw = bytes(raw)
            if pin is not None:
                need(len(raw) == pin['bytes'] and sha(raw) == pin['sha256'], 'file_pin_changed')
            return raw
        finally:
            os.close(fd)

    def mkdir(self, absolute):
        self.directory(Path(absolute).parent)
        path = self.path(absolute)
        os.mkdir(str(path), 0o700)
        os.chmod(str(path), 0o700)
        self.directory(absolute)
        self.sync(Path(absolute).parent)

    def sync(self, absolute):
        fd = os.open(str(self.directory(absolute)), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def create(self, absolute, raw):
        self.directory(Path(absolute).parent)
        fd = os.open(str(self.path(absolute)), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(raw)
            while view:
                n = os.write(fd, view)
                need(n > 0, 'short_write')
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        self.sync(Path(absolute).parent)
        return self.read(absolute, {'bytes': len(raw), 'sha256': sha(raw)}, private=True)

    def state(self, value):
        path = STAGE / 'STATE.json'
        raw = canonical(value) + b'\n'
        if self.path(path).exists():
            self.read(path, private=True)
            temporary = STAGE / 'STATE.next.json'
            self.create(temporary, raw)
            os.replace(str(self.path(temporary)), str(self.path(path)))
            self.sync(STAGE)
        else:
            self.create(path, raw)


def bounded(argv, timeout=6):
    """Bound both streams while reading; timeout does not establish D-Bus outcome."""
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=CLEAN, close_fds=True)
    deadline = time.monotonic() + timeout
    outputs = {p.stdout.fileno(): bytearray(), p.stderr.fileno(): bytearray()}
    streams = list(outputs)
    try:
        while streams:
            left = deadline - time.monotonic()
            need(left > 0, 'command_timeout_UNKNOWN')
            ready, _, _ = select.select(streams, [], [], min(left, .2))
            for fd in ready:
                b = os.read(fd, 8192)
                if not b:
                    streams.remove(fd)
                else:
                    outputs[fd].extend(b)
                    need(len(outputs[fd]) <= 65536, 'command_output_UNKNOWN')
        p.wait(timeout=max(.01, deadline - time.monotonic()))
        return p.returncode, bytes(outputs[p.stdout.fileno()]), bytes(outputs[p.stderr.fileno()])
    except BaseException:
        # Only this local client is reaped. A sent service action stays UNKNOWN.
        p.kill()
        p.wait(timeout=2)
        raise
    finally:
        p.stdout.close()
        p.stderr.close()


class Host:
    def __init__(self, spec, files, cgroup_root=Path('/sys/fs/cgroup')):
        self.spec, self.files, self.cgroup_root = spec, files, Path(cgroup_root)
        self.ledger_floor = 232
        self.ledger_seen = dict(LEDGER_ANCHOR)
        self._legacy_parent_preimage = None

    def ledger(self, exact=False):
        # Reuse the installed R51 authority's *status* branch, not its CLI main:
        # no audit, claim, restore, persist, pending repair or new lock creation.
        raw = self.files.read(CAS_SOURCE, {'bytes':25400, 'sha256':CAS_SHA256}, cap=50000, private=True)
        namespace = {'__name__':'r53_fixed_cas_readonly_dependency', '__file__':str(CAS_SOURCE)}
        exec(compile(raw, str(CAS_SOURCE), 'exec'), namespace)
        try:
            body, _ = namespace['respond']('engineering ledger-status ' + MAIN_TASK,
                state=self.files.path('/var/lib/quant-fabric-r51-engineering'), owner_uid=self.files.owner)
        except namespace['Denied'] as exc:
            raise Unknown('Main_status_' + str(exc)) from exc
        status = decode(body)
        expected_writer = {'principal':'qfmain', 'node':'mac-mini', 'task_id':MAIN_TASK,
                           'claim_receipt_id':MAIN_RECEIPT, 'claim_revision':232}
        need(status['state'] == 'COMMITTED' and status['task_id'] == MAIN_TASK
             and status['pending_write_present'] is False
             and status['receipt']['receipt_id'] == MAIN_RECEIPT
             and status['current_engineering_writer'] == expected_writer
             and type(status['ledger']['revision']) is int
             and status['ledger']['revision'] >= self.ledger_floor, 'Main_authority_CHANGED_OR_PENDING')
        if exact:
            need(status['ledger'] == LEDGER_ANCHOR, 'Main_initial_ledger_preimage_CHANGED')
        seen = getattr(self, 'ledger_seen', LEDGER_ANCHOR)
        need(status['ledger']['revision'] != seen['revision'] or status['ledger'] == seen,
             'Main_same_revision_bytes_CHANGED')
        self.ledger_floor = status['ledger']['revision']
        self.ledger_seen = status['ledger']
        return status['ledger']

    def identity(self):
        # Same frozen IMDS identity/read bounds as original_daemon adoption:93-99.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                raise Unknown('IMDS_redirect_UNKNOWN')
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        base = 'http://100.100.100.200/latest/meta-data/'
        values = {}
        # A socket timeout alone restarts for every received byte/header. The
        # CLI's main thread uses a real interval timer across all three requests.
        need(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), 'IMDS_timer_busy_UNKNOWN')
        def expired(*_):
            raise Unknown('IMDS_total_deadline_UNKNOWN')
        previous = signal.signal(signal.SIGALRM, expired)
        end = time.monotonic() + IMDS_SECONDS
        signal.setitimer(signal.ITIMER_REAL, IMDS_SECONDS)
        try:
            for name in ('instance-id', 'region-id', 'eipv4'):
                left = end - time.monotonic()
                need(left > 0, 'IMDS_total_deadline_UNKNOWN')
                with op.open(base + name, timeout=min(3, left)) as response:
                    need(response.status == 200 and response.geturl() == base + name, 'IMDS_response_UNKNOWN')
                    raw = response.read(257)
                    need(time.monotonic() < end, 'IMDS_total_deadline_UNKNOWN')
                    need(0 < len(raw) <= 256, 'IMDS_bound')
                    values[name] = raw.decode('ascii').strip()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        values['hostname'] = socket.gethostname()
        need(values == {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong',
                        'eipv4':'47.239.19.85','hostname':'cloud-hub-01'}, 'fixed_ECS_identity_CHANGED')
        return values

    def unit(self, name):
        # v239 show renders a(ssbt) as [unprintable]; do not treat that display
        # as authority. The fixed typed getter below reads the actual property.
        keys = 'LoadState,ActiveState,SubState,MainPID,ControlPID,ControlGroup,Restart,FragmentPath,DropInPaths,ProtectHome,BindReadOnlyPaths,UMask,LimitCORE'
        rc, out, err = bounded(['/usr/bin/systemctl', 'show', name, '--property=' + keys, '--no-pager'])
        need(rc == 0 and not err, 'unit_query_UNKNOWN')
        rows = out.decode('ascii').splitlines()
        need(all('=' in row for row in rows), 'unit_query_shape')
        d = dict(row.split('=', 1) for row in rows)
        need(len(d) == len(rows), 'unit_query_duplicate')
        return d

    def parent_bind_paths(self):
        # No caller-controlled unit/object/interface or write method. v239's
        # CLI --timeout does not bound this getter: retain our outer deadline.
        rc, out, err = bounded(['/usr/bin/busctl', '--system', 'get-property', 'org.freedesktop.systemd1',
            '/org/freedesktop/systemd1/unit/qf_2dnative_2dsupervisor_2eservice',
            'org.freedesktop.systemd1.Service', 'BindReadOnlyPaths'], timeout=6)
        need(rc == 0 and not err, 'parent_bind_query_UNKNOWN')
        return parse_parent_bind_paths(out)

    def parent_tmpfs(self):
        rc, out, err = bounded(['/usr/bin/busctl', '--system', 'get-property', 'org.freedesktop.systemd1',
            '/org/freedesktop/systemd1/unit/qf_2dnative_2dsupervisor_2eservice',
            'org.freedesktop.systemd1.Service', 'TemporaryFileSystem'], timeout=6)
        need(rc == 0 and not err, 'parent_tmpfs_query_UNKNOWN')
        return parse_parent_tmpfs(out)

    def mount_namespace(self, pid):
        need(pid == 'self' or (type(pid) is int and pid > 1), 'parent_namespace_query_shape')
        value = os.readlink(str(Path('/proc') / str(pid) / 'ns/mnt'))
        need(re.fullmatch(r'mnt:\[[0-9]+\]', value) is not None, 'parent_namespace_query_shape')
        return value

    def proc_raw(self, path, cap=65536):
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            deadline = time.monotonic() + PROC_READ_SECONDS
            raw = bytearray()
            while True:
                need(time.monotonic() < deadline, 'proc_read_deadline')
                block = os.read(fd, cap + 1 - len(raw))
                need(time.monotonic() < deadline, 'proc_read_deadline')
                if not block:
                    return bytes(raw)
                raw.extend(block)
                need(len(raw) <= cap, 'proc_read_bound')
        finally:
            os.close(fd)

    def birth(self, pid):
        raw = self.proc_raw(Path('/proc') / str(pid) / 'stat', 4096).decode('ascii')
        return int(raw[raw.rfind(')') + 2:].split()[19])

    def members(self, name):
        result = {}
        for controller in ('memory', 'cpu,cpuacct', 'pids'):
            raw = self.proc_raw(self.cgroup_root / controller / 'system.slice' / name / 'cgroup.procs')
            values = raw.split()
            need(len(values) <= 128 and all(x.isdigit() for x in values), 'cgroup_members_UNKNOWN')
            result[controller] = sorted(int(x) for x in values)
        return result

    def running(self, name, pid, birth, members):
        unit = self.unit(name)
        need(unit.get('ActiveState') == 'active' and unit.get('SubState') == 'running'
             and unit.get('MainPID') == str(pid) and unit.get('ControlPID') == '0'
             and unit.get('ControlGroup') == '/system.slice/' + name
             and unit.get('Restart') == 'no' and not unit.get('DropInPaths'), 'unit_identity_CHANGED')
        need(self.birth(pid) == birth, 'process_identity_CHANGED')
        actual = self.members(name)
        if name == PARENT:
            need(all(pid in group and len(group) <= 32 and len(set(group)) == len(group)
                     for group in actual.values()), 'parent_member_identity_CHANGED')
            extra = set().union(*(set(group) - {pid} for group in actual.values()))
            for child in sorted(extra):
                try:
                    raw = self.proc_raw(Path('/proc') / str(child) / 'stat', 4096).decode('ascii')
                    fields = raw[raw.rfind(')') + 2:].split()
                    child_birth = self.birth(child)
                    command = self.proc_raw(Path('/proc') / str(child) / 'cmdline')
                    need(int(fields[1]) == pid and child_birth >= birth
                         and int(fields[19]) == child_birth == self.birth(child), 'parent_member_identity_CHANGED')
                    allowed = command.split(b'\0', 1)[0] in (
                        b'/usr/bin/systemctl', b'/usr/sbin/iptables', b'/usr/sbin/ip6tables')
                    # fork-before-exec can still expose the parent's full argv;
                    # exit_mm can empty it before cgroup_exit removes the PID.
                    # These direct, birth-bound children are never accepted as
                    # steady state: all extras still have to disappear below.
                    need(allowed or not command or command == self.proc_raw(
                        Path('/proc') / str(pid) / 'cmdline'), 'parent_member_identity_CHANGED')
                except FileNotFoundError:
                    # A child that exited mid-read is never accepted as stable.
                    need(self.birth(pid) == birth, 'process_identity_CHANGED')
                    raise Unknown('parent_transient_children_YET')
            need(self.birth(pid) == birth, 'process_identity_CHANGED')
            need(not extra and actual == members, 'parent_transient_children_YET')
        else:
            need(actual == members and self.birth(pid) == birth, 'process_identity_CHANGED')
        return unit

    def wait_parent(self, identity, release=None):
        end = time.monotonic() + PARENT_SETTLE_SECONDS
        while True:
            try:
                return self.new_parent(identity, release=release)
            except Unknown as exc:
                if str(exc) != 'parent_transient_children_YET':
                    raise
                need(self.birth(identity['pid']) == identity['birth'], 'parent_replaced_during_wait_UNKNOWN')
                need(time.monotonic() < end, 'parent_transient_children_timeout_UNKNOWN')
                time.sleep(min(.05, max(0, end - time.monotonic())))

    def stopped_slot_empty(self, pid, birth):
        def absent(unit):
            return (unit.get('LoadState') == 'not-found' and unit.get('MainPID') == '0'
                    and unit.get('ControlPID') == '0' and unit.get('ActiveState') == 'inactive')
        need(absent(self.unit(PARENT)), 'stopped_unit_not_absent')
        try:
            need(self.birth(pid) != birth, 'old_parent_still_alive')
        except FileNotFoundError:
            pass
        present, missing = [], []
        for controller in ('memory', 'cpu,cpuacct', 'pids'):
            base = self.cgroup_root / controller / 'system.slice'
            need(base.is_dir(), 'cgroup_controller_visibility_UNKNOWN')
            group = base / PARENT
            try:
                info = group.lstat()
            except FileNotFoundError:
                missing.append(controller)
                continue
            need(stat.S_ISDIR(info.st_mode), 'cgroup_directory_UNKNOWN')
            raw = self.proc_raw(group / 'cgroup.procs')
            need(not raw.split(), 'stopped_cgroup_nonempty')
            present.append(controller)
        # All visible-empty, or all absent after systemd removed them. Mixed
        # visibility is not evidence of an empty slot; bounded caller keeps waiting.
        if present and missing:
            return False
        need(absent(self.unit(PARENT)), 'stopped_unit_changed_at_tail')
        try:
            need(self.birth(pid) != birth, 'old_parent_reappeared')
        except FileNotFoundError:
            pass
        return True

    def parent_caps(self, pid):
        base = self.cgroup_root
        mem = base / 'memory/system.slice' / PARENT
        cpu = base / 'cpu,cpuacct/system.slice' / PARENT
        pids = base / 'pids/system.slice' / PARENT
        number = lambda path: int(self.proc_raw(path, 256).strip())
        quota, period = number(cpu/'cpu.cfs_quota_us'), number(cpu/'cpu.cfs_period_us')
        status = self.proc_raw(Path('/proc')/str(pid)/'status').decode('ascii')
        fields = dict(x.split(':',1)for x in status.splitlines()if ':'in x)
        need(number(mem/'memory.limit_in_bytes') == 134217728
             and number(mem/'memory.memsw.limit_in_bytes') == 134217728
             and quota > 0 and period > 0 and quota * 4 == period
             and number(pids/'pids.max') == 32 and fields.get('NoNewPrivs','').strip() == '1'
             and fields.get('Uid','').split() == ['0'] * 4,
             'parent_caps_not_exact_YET_OR_UNKNOWN')

    def parent_access(self, pid, unit):
        born = self.birth(pid)
        namespace = self.mount_namespace(pid)
        need(namespace != self.mount_namespace('self'), 'parent_namespace_not_distinct')
        original = self.spec['units'][PARENT]
        legacy = (self._legacy_parent_preimage == (pid, born)
                  and pid == int(original['MainPID']) and born == original['birth'])
        binds = [x.split('=', 1)[1] for x in self.spec['properties'] if x.startswith('BindReadOnlyPaths=')]
        need(unit.get('ProtectHome') == 'tmpfs' and unit.get('UMask') == '0077'
             and unit.get('LimitCORE') == '0' and unit.get('MainPID') == str(pid)
             and len(binds) == 2, 'parent_access_properties_CHANGED')
        expected = []
        for bind in binds:
            parts = bind.split(':')
            need(len(parts) == 3 and parts[2] == 'rbind', 'parent_access_properties_CHANGED')
            expected.append((parts[0], parts[1], False, 16384))
        need(len(set(expected)) == 2 and sorted(self.parent_bind_paths()) == sorted(expected),
             'parent_access_properties_CHANGED')
        need(self.parent_tmpfs() == ([] if legacy else [('/root', 'ro')]),
             'parent_tmpfs_properties_CHANGED')
        mounts = {}
        for row in self.proc_raw(Path('/proc') / str(pid) / 'mountinfo').decode('ascii').splitlines():
            before, after = row.split(' - ', 1)
            fields, detail = before.split(), after.split()
            mounts[fields[4]] = (set(fields[5].split(',')), detail[0], set(detail[2].split(',')), fields[3], detail[1])
        mode, other = ('rw', 'ro') if legacy else ('ro', 'rw')
        need('/root' in mounts and mounts['/root'][1] == 'tmpfs'
             and mounts['/root'][3:] == ('/', 'tmpfs')
             and mode in mounts['/root'][0] and other not in mounts['/root'][0]
             and mode in mounts['/root'][2] and other not in mounts['/root'][2], 'parent_home_mount_CHANGED')
        for source, target, ignore, flags in expected:
            need(target in mounts and 'ro' in mounts[target][0]
                 and all('ro' in value[0] for path, value in mounts.items() if path.startswith(target + '/')),
                 'parent_readonly_bind_CHANGED')
        need(self.unit(PARENT) == unit and self.mount_namespace(pid) == namespace
             and self.birth(pid) == born, 'parent_access_identity_CHANGED')

    def immutable(self):
        s, f = self.spec, self.files
        self.ledger()
        raw = f.read(CONFIG, s['config'], private=True)
        cfg = decode(raw)
        need(cfg['selected_package_sha256'] == s['config']['selected_package_sha256']
             and cfg['limits']['release_root'] == s['execution_release']
             and sha(canonical(cfg['preflight'])) == s['config']['preflight_sha256'], 'config_semantic_CHANGED')
        control = Path('/opt/quant-fabric/14_ledgers/research_consumer_v1/11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/control')
        raw = f.read(control / 'keyless_test_incident_r3.json', s['incident'], private=True)
        need(f.read(control / 'keyless_test_incident_r3.sha256', cap=65, private=True)
             == (sha(raw) + '\n').encode(), 'incident_activation_CHANGED')
        doc = decode(raw)
        need(doc['target_record']['run_id'] == s['incident']['target_run_id']
             and doc['target_record']['run_id'] != s['record']['run_id']
             and doc['effective_source_commit'] == s['incident']['effective_source_commit'], 'incident_target_CHANGED')
        path = f.path(DB)
        f.directory(DB.parent)
        st = path.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid == f.owner and st.st_nlink == 1
             and stat.S_IMODE(st.st_mode) == 0o600, 'consumer_DB_identity')
        with path.open('rb') as stream:
            header = stream.read(20)
        if header[18:20] == b'\2\2':
            need(Path(str(path) + '-wal').is_file() and Path(str(path) + '-shm').is_file(), 'live_WAL_sidecar_unknown')
        c = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            c.execute('PRAGMA query_only=ON')
            c.set_progress_handler(lambda: 1, 100000)
            c.execute('BEGIN')
            rows = c.execute('SELECT record,status FROM runs WHERE digest=? OR run_id=? LIMIT 2',
                             (s['config']['selected_package_sha256'], s['record']['run_id'])).fetchall()
            need(len(rows) == 1 and type(rows[0][0]) is bytes
                 and len(rows[0][0]) == s['record']['bytes'] and sha(rows[0][0]) == s['record']['sha256'], 'record_CHANGED')
            need(rows[0][1] in ('UNVERIFIED', 'RUNNING'), 'record_status_unknown')
            return rows[0][1]
        finally:
            c.close()

    def child(self):
        p = self.spec['units'][CHILD]
        return self.running(CHILD, int(p['MainPID']), p['birth'], p['cgroup_members'])

    def original_sources(self):
        s, f = self.spec, self.files
        for label, root in (('old', s['old_controller_release']), ('execution', s['execution_release'])):
            m = decode(f.read(Path(root) / 'SOURCE_MANIFEST.json', s[label + '_manifest']))
            f.read(Path(root) / 'SOURCE_CUSTODY_RECEIPT.json', s[label + '_custody'])
            need(set(m['files']) == set(s['actual_files']), 'original_manifest_members_CHANGED')
            for rel, pin in m['files'].items():
                f.read(Path(root) / rel, pin)
                if label == 'old':
                    need({k: pin[k] for k in ('bytes', 'sha256')} == s['actual_files'][rel], 'actual27_CHANGED')
        f.read(s['old_parent_script'], {'bytes': s['parent_script_bytes'], 'sha256': s['parent_script_sha256']})

    def old_preimage(self, exact_ledger=False):
        self.identity()
        self.ledger(exact=exact_ledger)
        self.original_sources()
        need(self.immutable() == 'UNVERIFIED', 'old_status_preimage_CHANGED')
        self.child()
        p = self.spec['units'][PARENT]
        need(self._legacy_parent_preimage is None, 'legacy_parent_preimage_reentry_UNKNOWN')
        # Before allowing the original writable namespace mask, verify its
        # original unit bytes and fixed process birth. Source
        # custody was already read above. No persistent or CLI mode exists.
        self.files.read('/run/systemd/transient/' + PARENT,
                        {'bytes': self.spec['old_unit_bytes'], 'sha256': self.spec['old_unit_sha256']})
        pid, born = int(p['MainPID']), p['birth']
        need(self.birth(pid) == born, 'old_parent_preimage_birth_CHANGED')
        self._legacy_parent_preimage = (pid, born)
        try:
            self.wait_parent({'pid': pid, 'birth': born}, release=self.spec['old_controller_release'])
            self.parent_caps(pid)
            self.files.read('/run/systemd/transient/' + PARENT,
                            {'bytes': self.spec['old_unit_bytes'], 'sha256': self.spec['old_unit_sha256']})
        finally:
            self._legacy_parent_preimage = None

    def stop_once(self, pid, birth):
        need(self.birth(pid) == birth, 'parent_before_stop_CHANGED')
        rc, out, err = bounded(['/usr/bin/systemctl', '--no-block', 'stop', PARENT])
        need(rc == 0 and not out and not err, 'stop_result_UNKNOWN')
        end = time.monotonic() + 20
        while time.monotonic() < end:
            self.child()
            u = self.unit(PARENT)
            if u.get('MainPID') == '0' and u.get('ControlPID') == '0' and u.get('ActiveState') in ('inactive', 'failed'):
                try:
                    old = self.birth(pid)
                except FileNotFoundError:
                    old = None
                need(old != birth, 'old_parent_still_alive')
                if u.get('LoadState') == 'not-found' and self.stopped_slot_empty(pid, birth):
                    self.stopped_parent = (pid, birth)
                    return
            time.sleep(.2)
        raise Unknown('parent_stop_timeout_UNKNOWN')

    def start_once(self, script):
        need(hasattr(self, 'stopped_parent') and self.stopped_slot_empty(*self.stopped_parent),
             'parent_stop_not_fully_confirmed')
        empty = self.unit(PARENT)
        need(empty.get('LoadState') == 'not-found' and empty.get('MainPID') == '0'
             and empty.get('ControlPID') == '0', 'parent_slot_not_absent_UNKNOWN')
        args = ['/usr/bin/systemd-run', '--quiet', '--unit=' + PARENT]
        args += ['--property=' + x for x in self.spec['properties']]
        args += ['--', '/usr/bin/env', '-i', 'PATH=/usr/bin:/bin', 'LANG=C.UTF-8',
                 'PYTHONDONTWRITEBYTECODE=1', PYTHON, '-I', '-B', script]
        rc, out, err = bounded(args, 10)
        need(rc == 0 and not out and not err, 'parent_start_result_UNKNOWN')
        end = time.monotonic() + 12
        identity = None
        while time.monotonic() < end:
            self.child()
            unit = self.unit(PARENT)
            pid = int(unit.get('MainPID', '0'))
            if unit.get('ActiveState') == 'active' and unit.get('SubState') == 'running' and pid > 1:
                birth = self.birth(pid)
                observed = {'pid': pid, 'birth': birth}
                need(identity is None or identity == observed, 'parent_replaced_during_start_UNKNOWN')
                identity = observed
                release = self.spec['old_controller_release'] if script == self.spec['old_parent_script'] else self.spec['new_release']
                try:
                    self.new_parent(identity, release=release)
                    return identity
                except Unknown as exc:
                    if str(exc) not in ('new_parent_argv_UNKNOWN', 'new_parent_env_UNKNOWN', 'parent_caps_not_exact_YET_OR_UNKNOWN', 'parent_transient_children_YET'):
                        raise
                    # The same one launch can still be in the fixed hash-checking wrapper.
                    # This polls identity only; it never sends another start.
                    need(self.birth(pid) == birth, 'parent_replaced_during_start_UNKNOWN')
            time.sleep(.2)
        raise Unknown('parent_start_timeout_UNKNOWN')

    def new_parent(self, identity, release=None):
        release = release or self.spec['new_release']
        need(release in (self.spec['new_release'], self.spec['old_controller_release']), 'fixed_parent_release')
        pid, birth = identity['pid'], identity['birth']
        members = {k: [pid] for k in ('memory', 'cpu,cpuacct', 'pids')}
        unit = self.running(PARENT, pid, birth, members)
        need(self.proc_raw(Path('/proc') / str(pid) / 'cmdline') == b'\0'.join(
            x.encode() for x in (PYTHON, '-B', '-m', 'executor.freqtrade_native_supervisor', '--supervise-fixed')) + b'\0', 'new_parent_argv_UNKNOWN')
        env = dict(x.split(b'=', 1) for x in self.proc_raw(Path('/proc') / str(pid) / 'environ').split(b'\0') if x)
        expected = {k.encode(): v.encode() for k, v in dict(CLEAN, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=release).items()}
        need(env == expected, 'new_parent_env_UNKNOWN')
        self.parent_caps(pid)
        self.parent_access(pid, unit)
        need(self.birth(pid) == birth, 'new_parent_birth_CHANGED')


class Operation:
    def __init__(self, spec, files, host):
        self.s, self.f, self.h = spec, files, host
        self.state = None

    def load(self):
        p = self.f.path(STAGE / 'STATE.json')
        if p.exists():
            self.state = decode(self.f.read(STAGE / 'STATE.json', private=True))
            need(self.state.get('spec_sha256') == SPEC_SHA256, 'receipt_spec_CHANGED')
            floor = self.state.get('ledger_revision')
            metadata = self.state.get('ledger_metadata')
            need(type(floor) is int and floor >= 232 and type(metadata) is dict
                 and set(metadata) == {'revision','bytes','sha256'} and metadata['revision'] == floor
                 and type(metadata['revision']) is int and type(metadata['bytes']) is int and metadata['bytes'] > 0
                 and type(metadata['sha256']) is str and len(metadata['sha256']) == 64
                 and all(x in '0123456789abcdef' for x in metadata['sha256']), 'receipt_ledger_revision_CHANGED')
            if floor >= getattr(self.h, 'ledger_floor', 232):
                self.h.ledger_seen = metadata
            self.h.ledger_floor = max(getattr(self.h, 'ledger_floor', 232), floor)
        return self.state

    def mark(self, phase, **extra):
        self.state = dict(self.state or {}, spec_sha256=SPEC_SHA256, phase=phase,
                          ledger_revision=getattr(self.h, 'ledger_floor', 232), **extra)
        self.state['ledger_metadata'] = getattr(self.h, 'ledger_seen', LEDGER_ANCHOR)
        self.f.state(self.state)

    def delivery(self):
        raw = self.f.read(STAGE / 'DELIVERY.json', private=True)
        need(sha(raw) == DELIVERY_SHA256, 'fixed_delivery_pin')
        return decode(raw)

    def installed(self):
        manifest = self.delivery()
        need(set(manifest) == {'files'} and len(manifest['files']) == 30, 'delivery_members')
        expected = set(self.s['candidate_files']) | {'SOURCE_MANIFEST.json', 'SOURCE_CUSTODY_RECEIPT.json', 'PARENT.py'}
        need(set(manifest['files']) == expected, 'delivery_names')
        for rel, pin in manifest['files'].items():
            target = self.s['new_parent_script'] if rel == 'PARENT.py' else str(Path(self.s['new_release']) / rel)
            self.f.read(target, pin, private=True)
        actual = set()
        root = self.f.path(self.s['new_release'])
        for p in root.rglob('*'):
            if p.is_dir():
                self.f.directory(Path(self.s['new_release']) / p.relative_to(root))
            else:
                actual.add(str(p.relative_to(root)))
        need(actual == expected - {'PARENT.py'}, 'installed_extra_or_missing_object')
        return manifest

    def stage(self):
        need(self.load() is None, 'existing_receipt_inspect_only')
        need(not os.path.lexists(self.f.path(self.s['new_release']))
             and not os.path.lexists(self.f.path(self.s['new_parent_script'])), 'existing_install_inspect_only')
        self.h.old_preimage(exact_ledger=True)
        delivery = self.delivery()
        expected = set(self.s['candidate_files']) | {'SOURCE_MANIFEST.json', 'SOURCE_CUSTODY_RECEIPT.json', 'PARENT.py'}
        need(set(delivery) == {'files'} and set(delivery['files']) == expected, 'delivery_names')
        # Verify every source before writing a single install object.
        for rel, pin in delivery['files'].items():
            raw = self.f.read(STAGE / 'payload' / rel, pin, private=True)
            if rel in self.s['candidate_files']:
                need(pin == self.s['candidate_files'][rel], 'candidate_pin_changed')
        self.mark('STAGE_PENDING')
        try:
            self.f.mkdir(self.s['new_release'])
            for part in ('executor', 'producer', 'tools'):
                self.f.mkdir(Path(self.s['new_release']) / part)
            for rel, pin in delivery['files'].items():
                raw = self.f.read(STAGE / 'payload' / rel, pin, private=True)
                target = self.s['new_parent_script'] if rel == 'PARENT.py' else str(Path(self.s['new_release']) / rel)
                self.f.create(target, raw)
            self.installed()
            self.h.old_preimage()
            self.mark('STAGED_NO_SERVICE_ACTION')
        except BaseException:
            self.mark('UNKNOWN_INSPECT_ONLY', interrupted_from=self.state['phase'])
            raise

    def adopt(self):
        need(self.load() is not None and self.state['phase'] == 'STAGED_NO_SERVICE_ACTION', 'adopt_receipt_not_staged')
        self.installed()
        self.h.old_preimage()
        parent = self.s['units'][PARENT]
        try:
            self.mark('STOP_PENDING')  # Durable before any possible fork/D-Bus send.
            self.h.stop_once(int(parent['MainPID']), parent['birth'])
            self.h.immutable()
            self.h.child()
            self.mark('OLD_PARENT_STOPPED')
            self.mark('START_PENDING')
            identity = self.h.start_once(self.s['new_parent_script'])
            self.h.wait_parent(identity)
            self.h.immutable()
            self.h.child()
            self.installed()
            self.mark('ADOPTED_NOT_HEALTH_ASSERTED', new_parent=identity)
        except BaseException:
            self.mark('UNKNOWN_INSPECT_ONLY', interrupted_from=self.state['phase'])
            raise

    def rollback_code(self):
        need(self.load() is not None and self.state['phase'] == 'ADOPTED_NOT_HEALTH_ASSERTED', 'rollback_requires_known_adopted_parent')
        self.installed()
        self.h.identity()
        self.h.original_sources()
        self.h.immutable()
        self.h.child()
        identity = self.state['new_parent']
        self.h.wait_parent(identity)
        try:
            self.mark('ROLLBACK_STOP_PENDING')
            self.h.stop_once(identity['pid'], identity['birth'])
            self.h.immutable()
            self.h.child()
            self.mark('ROLLBACK_START_PENDING')
            old = self.h.start_once(self.s['old_parent_script'])
            self.h.wait_parent(old, release=self.s['old_controller_release'])
            self.h.immutable()
            self.h.child()
            self.mark('ROLLED_BACK_CODE_ONLY_NOT_STATE', rollback_parent=old)
        except BaseException:
            self.mark('UNKNOWN_INSPECT_ONLY', interrupted_from=self.state['phase'])
            raise

    def inspect(self):
        self.load()
        result = {'receipt': self.state, 'health_or_reconciliation_asserted': False, 'retry_authorized': False}
        result['state_next_present_inspect_only'] = os.path.lexists(self.f.path(STAGE / 'STATE.next.json'))
        for key, call in (('ECS_identity',self.h.identity),('parent_unit',lambda:self.h.unit(PARENT)),('child_unit',self.h.child),('selected_status',self.h.immutable)):
            try:
                result[key] = call()
            except Exception as exc:
                result[key] = {'status':'UNKNOWN','error_type':type(exc).__name__}
        return result


def main(argv):
    need(argv in (['--inspect'], ['--stage'], ['--adopt'], ['--rollback-code']), 'fixed_cli_only')
    need(os.geteuid() == 0, 'root_only')
    f = Files()
    raw = f.read(STAGE / 'SPEC.json', cap=20000, private=True)
    need(sha(raw) == SPEC_SHA256, 'fixed_spec_pin')
    spec = decode(raw)
    need(spec['stage'] == str(STAGE), 'fixed_stage')
    f.directory(STAGE)
    # Keep pending receipt semantics after process death. No override/unlock CLI.
    lock = f.path(STAGE / 'operation.lock')
    fd = os.open(str(lock), os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
             and stat.S_IMODE(st.st_mode) == 0o600, 'operation_lock_identity')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        op = Operation(spec, f, Host(spec, f))
        if argv == ['--inspect']:
            result = op.inspect()
        else:
            if argv == ['--stage']:
                op.stage()
            elif argv == ['--adopt']:
                op.adopt()
            else:
                op.rollback_code()
            result = {'receipt': op.state, 'health_or_reconciliation_asserted': False}
        sys.stdout.write(json.dumps(result, sort_keys=True, allow_nan=False) + '\n')
    finally:
        os.close(fd)


if __name__ == '__main__':
    main(sys.argv[1:])
