"""Finite R51 root bootstrap candidate. Not exposed through qfmain sudoers.

CLI is Linux/root/isolated-Python only. It installs the fixed seven-object
reader and bounded CAS entry, never seeds or writes an operating ledger, and
never restarts a service. The
new account stays expired until both existing SSH masters were reloaded.
"""
import argparse
import contextlib
import datetime
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import stat
import subprocess
import sys
import time


READER_SHA = '0c586c1e479cb17d20e001b61d5d985b1a1a97142b46ad41b1886ab9ac9a87b0'
ORIGINAL_CONFIG_SHA = '686956c9991dfa84896d15a4515cb6272745225411ed79f94729eabf53e32fc0'
PACKAGE_HASHES = {
    'r51_custody_reader.py': READER_SHA,
    'r51_main_cas.py': '18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38',
    'r51_access_dispatcher.py': '0e4e857d3239a6c2a5b57e57d9bb5b96181471586c35b5fda8098d9e3d92269a',
    'sshd-qfmain.conf.candidate': '8de8847dfa6670cc6a729e04e3d346f7b9fdd271fc8caa4a061960bd1044bbf0',
    'sudoers-qfmain.candidate': '99983ac6ea4199b537e7cec1a4e282a9517bf616e1b3ea8098438d4b3374dc94',
    'qfmain_authorized_keys.candidate': '0a0025fa0a1d4465eae39ff1c001c51196882f949c03cc345cfc320c17b33d27',
}
PYTHON = '/usr/libexec/platform-python3.6'
SSHD = '/usr/sbin/sshd'
CONFIG = '/etc/ssh/sshd_config'
STATE = '/var/lib/quant-fabric-r51-access'
HOME = '/var/lib/quant-fabric-r51-qfmain'
AUDIT_DIR = '/var/log/quant-fabric-r51'
READER = '/usr/local/libexec/quant-fabric/r51/custody-reader-' + READER_SHA + '.py'
CAS = '/usr/local/libexec/quant-fabric/r51/main-cas-' + PACKAGE_HASHES['r51_main_cas.py'] + '.py'
DISPATCHER = '/usr/local/libexec/quant-fabric/r51/dispatcher-' + PACKAGE_HASHES['r51_access_dispatcher.py'] + '.py'
ENGINEERING = '/var/lib/quant-fabric-r51-engineering'
KEYS = '/etc/ssh/qf-r51/qfmain_authorized_keys'
SUDOERS = '/etc/sudoers.d/qf-r51-qfmain'
RECEIPT = STATE + '/install-receipt.json'
BACKUP = STATE + '/sshd-config-original.raw'
UNITS = ('sshd.service', 'quant-fabric-sshd-443.service')  # 22 first, 443 second.
ROOT_COMMAND = PYTHON + ' -I ' + DISPATCHER + ' --serve'
SOURCES = ((READER, 'r51_custody_reader.py', 0o600),
           (CAS, 'r51_main_cas.py', 0o600), (DISPATCHER, 'r51_access_dispatcher.py', 0o600),
           (KEYS, 'qfmain_authorized_keys.candidate', 0o644),
           (SUDOERS, 'sudoers-qfmain.candidate', 0o440))
BEGIN = b'\n# BEGIN R51_QFMAIN_CUSTODY_READONLY\n'
END = b'# END R51_QFMAIN_CUSTODY_READONLY\n'
SYSTEM_BINARIES = (PYTHON, SSHD, '/usr/sbin/useradd', '/usr/sbin/visudo', '/usr/bin/sudo',
                   '/usr/bin/systemctl', '/usr/bin/chage', '/usr/bin/passwd')
RECOVERABLE_PHASES = {'PREPARED', 'CANDIDATES_VALIDATED_ACCOUNT_DISABLED',
    'NEW_ACCOUNT_IDENTITY_RECORDED', 'EXPIRED_ACCOUNT_CREATED',
    'CONFIG_VALIDATED_ACCOUNT_STILL_EXPIRED', 'ACCOUNT_ENABLE_PENDING', 'ROLLBACK_PENDING'} | {
    'SIGNAL_PENDING:' + unit for unit in UNITS}
COMMAND_GUARD = '''import json,os,subprocess,sys
# Keep the install-lock FD open in this independent bounded supervisor.
# The actual system tool may close its own descriptors without releasing it.
os.fstat(int(sys.argv[1]))
try:
    result=subprocess.run(json.loads(sys.argv[2]),stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,timeout=20)
except subprocess.TimeoutExpired:
    sys.stderr.write('fixed_host_command_timeout\\n');sys.exit(124)
sys.stdout.buffer.write(result.stdout);sys.stdout.buffer.flush()
sys.stderr.buffer.write(result.stderr);sys.stderr.buffer.flush()
sys.exit(result.returncode)
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class Files:
    """Real nofollow filesystem operations; root/uid overrides are fixture-only."""
    def __init__(self, root=Path('/'), owner_uid=0):
        self.root = Path(root)
        self.owner_uid = owner_uid

    def path(self, absolute):
        p = Path(absolute)
        require(p.is_absolute() and '..' not in p.parts, 'bad_fixed_path')
        return self.root.joinpath(*p.parts[1:])

    def check(self, info, directory=False):
        require(info.st_uid in (0, self.owner_uid) and not info.st_mode & 0o022,
                'unsafe_owner_or_permissions')
        require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
                'unsafe_file_type')

    def parent(self, absolute, create=False):
        actual = self.path(absolute)
        fds = [os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
        try:
            self.check(os.fstat(fds[-1]), directory=True)
            for part in actual.parts[1:-1]:
                created = False
                if create:
                    try:
                        os.mkdir(part, 0o755, dir_fd=fds[-1])
                        created = True
                    except FileExistsError:
                        pass
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fds[-1])
                fds.append(fd)
                if created:
                    os.fchmod(fd, 0o755)
                self.check(os.fstat(fd), directory=True)
            result = fds.pop()
            return result, actual.name
        finally:
            for fd in reversed(fds):
                os.close(fd)

    def read(self, absolute, optional=False, limit=8000000, system_binary=False):
        require(not system_binary or absolute in SYSTEM_BINARIES, 'not_a_fixed_system_binary')
        parent = fd = None
        try:
            parent, name = self.parent(absolute)
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            before = os.fstat(fd)
            self.check(before)
            require((before.st_nlink >= 1 if system_binary else before.st_nlink == 1)
                    and before.st_size <= limit, 'unsafe_links_or_size')
            data = []
            remaining = limit + 1
            while remaining:
                block = os.read(fd, min(65536, remaining))
                if not block:
                    break
                data.append(block)
                remaining -= len(block)
            raw = b''.join(data)
            after = os.fstat(fd)
            identity = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns, x.st_nlink)
            require(identity(before) == identity(after) and len(raw) == before.st_size,
                    'file_changed_during_read')
            require(len(raw) <= limit, 'file_too_large')
            return raw, stat.S_IMODE(before.st_mode)
        except FileNotFoundError:
            if optional:
                return None
            raise
        finally:
            if fd is not None:
                os.close(fd)
            if parent is not None:
                os.close(parent)

    def directory(self, absolute, mode):
        parent, name = self.parent(absolute, create=True)
        try:
            created = False
            try:
                os.mkdir(name, mode, dir_fd=parent)
                created = True
            except FileExistsError:
                pass
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            try:
                if created:
                    os.fchmod(fd, mode)
                self.check(os.fstat(fd), directory=True)
                require(stat.S_IMODE(os.fstat(fd).st_mode) == mode, 'directory_mode_differs')
            finally:
                os.close(fd)
        finally:
            os.close(parent)

    def directory_info(self, absolute, optional=False, names=False):
        parent = fd = None
        try:
            parent, name = self.parent(absolute)
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            info = os.fstat(fd)
            self.check(info, directory=True)
            value = {'uid': info.st_uid, 'mode': stat.S_IMODE(info.st_mode)}
            if names:
                value['names'] = sorted(os.listdir(fd))
            return value
        except FileNotFoundError:
            if optional:
                return None
            raise
        finally:
            if fd is not None:
                os.close(fd)
            if parent is not None:
                os.close(parent)

    def replace(self, absolute, raw, expected_sha, mode):
        previous = self.read(absolute, optional=True)
        require((digest(previous[0]) if previous else None) == expected_sha, 'file_compare_failed')
        parent, name = self.parent(absolute)
        temporary = '.r51-' + os.urandom(12).hex()
        fd = None
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
            offset = 0
            while offset < len(raw):
                n = os.write(fd, raw[offset:])
                require(n > 0, 'short_write')
                offset += n
            os.fchmod(fd, mode)
            os.fsync(fd)
            latest = self.read(absolute, optional=True)
            require((digest(latest[0]) if latest else None) == expected_sha, 'file_compare_failed')
            if expected_sha is None:
                os.link(temporary, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                os.unlink(temporary, dir_fd=parent)
            else:
                os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
            require(self.read(absolute) == (raw, mode), 'installed_readback_differs')
        finally:
            if fd is not None:
                os.close(fd)
            try:
                os.unlink(temporary, dir_fd=parent)
            except FileNotFoundError:
                pass
            os.close(parent)

    def restore(self, absolute, expected_new, previous):
        current = self.read(absolute, optional=True)
        if current == previous:
            return
        require(current is not None and digest(current[0]) == expected_new, 'restore_compare_failed')
        if previous is not None:
            self.replace(absolute, previous[0], expected_new, previous[1])
        else:
            parent, name = self.parent(absolute)
            try:
                os.unlink(name, dir_fd=parent)
                os.fsync(parent)
            finally:
                os.close(parent)


class Host:
    def run(self, argv, allow_failure=False):
        require(not getattr(self, 'guard_signal_unknown', False), 'guard_signal_unknown_no_further_commands')
        environment = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C', 'HOME': '/root'}
        lock_fd = getattr(self, 'install_lock_fd', None)
        if lock_fd is None:
            r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True, timeout=20, env=environment)
        else:
            self.command_pending = True
            process = None
            deadline = time.monotonic() + 25
            try:
                process = subprocess.Popen([PYTHON, '-I', '-c', COMMAND_GUARD, str(lock_fd),
                    json.dumps(argv)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True, env=environment, pass_fds=(lock_fd,), start_new_session=True)
                output, error = process.communicate(timeout=max(0, deadline - time.monotonic()))
                r = subprocess.CompletedProcess(argv, process.returncode, output, error)
                self.command_pending = process.returncode < 0
                if self.command_pending:
                    self.guard_signal_unknown = True
            except BaseException:
                # Drain/wait before rollback, so a late chage cannot undo expire.
                # A second interruption leaves command_pending true and preserves
                # restrictive files; recovery remains locked until guard exits.
                if process is not None:
                    try:
                        process.communicate(timeout=max(0, deadline - time.monotonic()))
                        self.command_pending = process.returncode < 0
                        if self.command_pending:
                            self.guard_signal_unknown = True
                    except BaseException:
                        pass
                raise
        if not allow_failure:
            require(r.returncode == 0, 'host_command_failed:' + argv[0])
        return r

    def account(self):
        try:
            p = pwd.getpwnam('qfmain')
        except KeyError:
            return None
        return {'uid': p.pw_uid, 'gid': p.pw_gid, 'home': p.pw_dir, 'shell': p.pw_shell,
                'groups': sorted(os.getgrouplist('qfmain', p.pw_gid))}

    def controller(self, unit):
        pid = int(self.run(['/usr/bin/systemctl', 'show', '-p', 'MainPID', '--value', unit]).stdout.strip())
        require(pid > 1, 'missing_sshd_master')
        base = Path('/proc') / str(pid)
        raw = (base / 'cmdline').read_bytes()
        argv = [x.decode() for x in raw.rstrip(b'\0').split(b'\0') if x]
        if len(argv) == 1:
            title = argv[0]
            if title.startswith('sshd: '):
                title = title[len('sshd: '):]
            argv = shlex.split(title.split(' [listener]', 1)[0])
        require(argv and argv[0] == SSHD and '-D' in argv
                and not any(x.startswith('-f') for x in argv[1:]),
                'unsupported_sshd_startup')
        require(os.path.realpath(str(base / 'exe')) == SSHD, 'sshd_executable_changed')
        cgroup = (base / 'cgroup').read_text()
        require(any(line.endswith('/system.slice/' + unit) for line in cgroup.splitlines()),
                'sshd_unit_changed')
        start = (base / 'stat').read_text().rsplit(')', 1)[1].split()[19]
        uid = next(line for line in (base / 'status').read_text().splitlines() if line.startswith('Uid:'))
        require(all(x == '0' for x in uid.split()[1:]), 'sshd_not_root')
        port = 22 if unit == UNITS[0] else 443
        listener_inodes = set()
        for table in (Path('/proc/net/tcp'), Path('/proc/net/tcp6')):
            if table.exists():
                for line in table.read_text().splitlines()[1:]:
                    fields = line.split()
                    if len(fields) > 9 and fields[3] == '0A' and int(fields[1].rsplit(':', 1)[1], 16) == port:
                        listener_inodes.add(fields[9])
        owned = set()
        entries = list((base / 'fd').iterdir())
        require(len(entries) <= 1024, 'sshd_descriptor_bound')
        for entry in entries:
            try:
                match = re.fullmatch(r'socket:\[([0-9]+)\]', os.readlink(str(entry)))
            except FileNotFoundError:
                continue
            if match:
                owned.add(match.group(1))
        listening = sorted(owned & listener_inodes)
        require(listening, 'sshd_listener_not_observed')
        return {'unit': unit, 'pid': pid, 'starttime': start, 'argv': argv,
                'raw_argv_sha256': digest(raw), 'listen_inodes': listening}

    def effective(self, controller, config, mode='-T', evidence=False):
        argv = [mode if x == '-D' else x for x in controller['argv']]
        argv += ['-f', config]
        if mode == '-T':
            argv += ['-C', 'user=qfmain,host=mac-mini,addr=127.0.0.1']
        r = self.run(argv)
        values = dict(line.split(' ', 1) for line in r.stdout.splitlines() if ' ' in line)
        return {'values': values, 'text': r.stdout, 'sha256': digest(r.stdout.encode())} if evidence else values

    def check_policy(self, controller, config):
        self.effective(controller, config, '-t')
        result = self.effective(controller, config, evidence=True)
        values = result['values']
        expected = {'authenticationmethods': 'publickey', 'pubkeyauthentication': 'yes',
                    'passwordauthentication': 'no', 'kbdinteractiveauthentication': 'no',
                    'authorizedkeyscommand': 'none', 'authorizedkeysfile': KEYS,
                    'forcecommand': '/usr/bin/sudo -n ' + ROOT_COMMAND,
                    'disableforwarding': 'yes', 'permittty': 'no', 'permituserrc': 'no',
                    'permituserenvironment': 'no', 'usepam': 'yes', 'trustedusercakeys': 'none'}
        for key, value in expected.items():
            require(values.get(key) == value, 'effective_policy_mismatch:' + key)
        require('ssh-ed25519' in values.get('pubkeyacceptedkeytypes', '').split(','),
                'ed25519_not_accepted')
        return result

    def sudo_readback(self):
        result = self.run(['/usr/bin/sudo', '-n', '-l', '-U', 'qfmain'])
        match = re.search(r'^User qfmain may run the following commands on [^\n]+:\n',
                          result.stdout, re.M)
        require(match is not None, 'sudo_policy_header_not_observed')
        commands = ' '.join(line.strip() for line in result.stdout[match.end():].splitlines() if line.strip())
        require(commands == '(root) NOPASSWD: ' + ROOT_COMMAND, 'sudo_policy_not_exact')
        return {'stdout': result.stdout, 'stderr': result.stderr,
                'sha256': digest(result.stdout.encode())}

    def create_expired_account(self):
        self.run(['/usr/sbin/useradd', '--system', '--user-group', '--no-create-home',
                  '--home-dir', HOME, '--shell', '/bin/sh', '--expiredate', '1970-01-02', 'qfmain'])

    def expire(self):
        self.run(['/usr/bin/chage', '-E', '1970-01-02', 'qfmain'])

    def unexpire(self):
        self.run(['/usr/bin/chage', '-E', '-1', 'qfmain'])

    def is_expired(self):
        text = self.run(['/usr/bin/chage', '-l', 'qfmain']).stdout
        value = next((line.split(':', 1)[1].strip() for line in text.splitlines()
                      if line.startswith('Account expires')), None)
        require(value is not None, 'account_expiry_not_observed')
        if value == 'never':
            return False
        expires = datetime.datetime.strptime(value, '%b %d, %Y').date()
        return expires < datetime.datetime.now(datetime.timezone.utc).date()

    def password_locked(self):
        fields = self.run(['/usr/bin/passwd', '-S', 'qfmain']).stdout.split()
        return len(fields) >= 2 and fields[0] == 'qfmain' and fields[1] in ('LK', 'L')

    def reload(self, before):
        require(self.controller(before['unit']) == before, 'sshd_identity_changed_before_signal')
        self.run(['/usr/bin/systemctl', 'kill', '--kill-who=main', '--signal=HUP', before['unit']])
        # HUP delivery alone is not reload completion. OpenSSH closes/reopens
        # listening sockets across its same-PID exec; observe the new listeners
        # before enabling the initially-expired account. Never resend a signal.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                after = self.controller(before['unit'])
                same = all(after[key] == before[key] for key in ('pid', 'starttime', 'argv', 'unit'))
                if same and set(after['listen_inodes']).isdisjoint(before['listen_inodes']):
                    return after
            except (ValueError, OSError):
                pass
            time.sleep(0.1)
        raise ValueError('sshd_reload_not_observed_account_must_stay_expired')


class Installer:
    def __init__(self, files, host, package):
        self.files, self.host = files, host
        self.package = {}
        for name, expected in PACKAGE_HASHES.items():
            source = Path(package, name)
            require(source.is_absolute(), 'package_path_not_absolute')
            raw, _ = Files(owner_uid=files.owner_uid).read(str(source), limit=2000000)
            require(digest(raw) == expected, 'package_hash_mismatch:' + name)
            self.package[name] = raw

    def combined_config(self, original):
        require(digest(original) == ORIGINAL_CONFIG_SHA, 'original_sshd_config_changed')
        require(BEGIN not in original, 'duplicate_qfmain_block')
        return original + BEGIN + self.package['sshd-qfmain.conf.candidate'] + END

    def record(self, receipt):
        current = self.files.read(RECEIPT, optional=True)
        raw = (json.dumps(receipt, sort_keys=True, indent=2) + '\n').encode()
        self.files.replace(RECEIPT, raw, digest(current[0]) if current else None, 0o600)

    def receipt(self):
        stored = self.files.read(RECEIPT, optional=True)
        if stored is None:
            return None
        value = json.loads(stored[0].decode())
        require(value.get('schema') == 'qf.r51.access-bootstrap.v1'
                and value.get('reader_sha256') == READER_SHA and value.get('main_claim') is False,
                'unrecognized_install_receipt')
        return value

    @contextlib.contextmanager
    def install_lock(self):
        # Finite installer re-entry mutex, not a Main lease or lock service.
        self.files.directory(STATE, 0o700)
        parent, name = self.files.parent(STATE + '/.access-install.lock')
        fd = None
        try:
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                         0o600, dir_fd=parent)
            info = os.fstat(fd)
            self.files.check(info)
            require(stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1,
                    'unsafe_access_install_lock')
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('access_install_busy')
            self.host.install_lock_fd = fd
            yield
        finally:
            self.host.install_lock_fd = None
            if fd is not None:
                os.close(fd)
            os.close(parent)

    def installed(self):
        previous = self.receipt()
        if not previous or previous.get('phase') != 'ACTIVATION_SENT_REQUIRES_MINI_READBACK':
            return None
        require(self.host.account() == previous['account_created']
                and not self.host.is_expired() and self.host.password_locked(),
                'installed_account_changed')
        original, _ = self.files.read(BACKUP)
        require(digest(original) == ORIGINAL_CONFIG_SHA, 'backup_changed')
        expected = [(path, self.package[name], mode) for path, name, mode in SOURCES] + [
                    (CONFIG, self.combined_config(original), previous['preflight']['config_mode'])]
        for path, data, mode in expected:
            require(self.files.read(path) == (data, mode), 'installed_files_changed:' + path)
        for path, mode in ((STATE, 0o700), (HOME, 0o755), (AUDIT_DIR, 0o700), (ENGINEERING, 0o700)):
            require(self.files.directory_info(path)['mode'] == mode, 'installed_directory_changed:' + path)
        return {'status': 'ALREADY_INSTALLED_NO_MUTATION', 'receipt': previous}

    def preflight(self):
        account, previous = self.host.account(), self.receipt()
        if account is not None:
            require(previous and previous.get('phase') == 'RECOVERED_EXPIRED_READY_FOR_RETRY'
                    and previous.get('account_created') == account and self.host.is_expired()
                    and self.host.password_locked(), 'existing_qfmain_requires_receipt_inspection')
        else:
            try:
                grp.getgrnam('qfmain')
            except KeyError:
                pass
            else:
                raise ValueError('existing_qfmain_group')
        original, mode = self.files.read(CONFIG)
        self.combined_config(original)
        sudo, _ = self.files.read('/etc/sudoers')
        require(re.search(br'^#includedir[ \t]+/etc/sudoers\.d[ \t]*$', sudo, re.M) is not None,
                'sudoers_include_not_verified')
        sudo_directory = self.files.directory_info('/etc/sudoers.d')
        home = self.files.directory_info(HOME, optional=True, names=True)
        require(home is None or (home['mode'] == 0o755 and home['names'] == []),
                'home_is_not_an_empty_controlled_directory')
        for path, name, target_mode in SOURCES:
            require(self.files.read(path, optional=True) is None, 'existing_install_target:' + path)
        require(previous is None or previous.get('phase') == 'RECOVERED_EXPIRED_READY_FOR_RETRY',
                'existing_bootstrap_requires_recovery')
        binaries = {path: digest(self.files.read(path, system_binary=True)[0]) for path in SYSTEM_BINARIES}
        controllers = [self.host.controller(unit) for unit in UNITS]
        for controller in controllers:
            values = self.host.effective(controller, str(self.files.path(CONFIG)))
            require(values.get('usepam') == 'yes' and values.get('permituserenvironment') == 'no',
                    'account_activation_preconditions')
            require(not any(values.get(x) for x in ('allowusers', 'denyusers', 'allowgroups', 'denygroups')),
                    'existing_login_scope_requires_review')
        return {'schema': 'qf.r51.access-preflight.v1', 'main_claim': False,
                'config_sha256': digest(original), 'config_mode': mode,
                'sudoers_sha256': digest(sudo), 'controllers': controllers,
                'package_sha256': dict(PACKAGE_HASHES), 'binaries_sha256': binaries,
                'existing_expired_account': account, 'sudo_directory': sudo_directory,
                'existing_home': home}

    def recover(self, expected_receipt_sha):
        with self.install_lock():
            try:
                return self._recover(expected_receipt_sha)
            except BaseException:
                if getattr(self.host, 'guard_signal_unknown', False):
                    receipt = self.receipt()
                    if receipt and not receipt.get('guard_signal_unknown'):
                        receipt['guard_signal_unknown'] = True
                        receipt['phase'] = 'FAILED_GUARD_SIGNAL_UNKNOWN_RESTRICTED_FILES_PRESERVED'
                        self.record(receipt)
                raise

    def _recover(self, expected_receipt_sha):
        raw, _ = self.files.read(RECEIPT)
        require(digest(raw) == expected_receipt_sha, 'recovery_receipt_changed')
        receipt = self.receipt()
        phase = receipt.get('phase', '')
        require(not receipt.get('guard_signal_unknown')
                and not receipt.get('account_enable_completion_unconfirmed')
                and phase != 'ACCOUNT_ENABLE_PENDING'
                and receipt.get('interrupted_from_phase') != 'ACCOUNT_ENABLE_PENDING',
                'guard_or_enable_completion_unknown_requires_independent_orphan_review')
        require(phase.startswith('FAILED_') or phase in RECOVERABLE_PHASES, 'not_a_recoverable_bootstrap')
        known = receipt.get('account_created')
        actual = self.host.account()
        require(actual == known, 'unknown_account_outcome')
        if known is not None:
            self.host.expire()
            require(self.host.is_expired() and self.host.password_locked(), 'account_not_disabled')
        original, _ = self.files.read(BACKUP)
        require(digest(original) == ORIGINAL_CONFIG_SHA, 'backup_changed')
        current = self.files.read(CONFIG)
        if current[0] != original:
            self.files.restore(CONFIG, digest(self.combined_config(original)),
                               (original, receipt['preflight']['config_mode']))
        for path, name, mode in reversed(SOURCES):
            if self.files.read(path, optional=True) is not None:
                self.files.restore(path, digest(self.package[name]), None)
        history = STATE + '/failed-' + digest(raw) + '.json'
        stored_history = self.files.read(history, optional=True)
        if stored_history is None:
            self.files.replace(history, raw, None, 0o600)
        else:
            require(stored_history == (raw, 0o600), 'recovery_history_differs')
        receipt['phase'] = 'RECOVERED_EXPIRED_READY_FOR_RETRY'
        receipt['recovered_from_phase'] = phase
        receipt['signal_results_unknown_after_interruption'] = (
            bool(receipt.get('signal_attempted_units')) or phase == 'ACCOUNT_ENABLE_PENDING')
        receipt['recovered_previous_receipt_sha256'] = digest(raw)
        self.record(receipt)
        # No blind repeated signals. A fresh --preflight/--apply must observe the
        # actual masters again; the account remains expired in the meantime.
        return receipt

    def apply(self, expected_preflight_sha):
        with self.install_lock():
            return self._apply(expected_preflight_sha)

    def _apply(self, expected_preflight_sha):
        existing = self.installed()
        if existing:
            return existing
        snapshot = self.preflight()
        raw_snapshot = json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()
        require(digest(raw_snapshot) == expected_preflight_sha, 'preflight_changed')
        for directory, mode in ((STATE, 0o700), (HOME, 0o755), (AUDIT_DIR, 0o700), (ENGINEERING, 0o700),
                                (str(Path(READER).parent), 0o755), (str(Path(KEYS).parent), 0o755)):
            self.files.directory(directory, mode)
        original, original_mode = self.files.read(CONFIG)
        candidate = self.combined_config(original)
        backup = self.files.read(BACKUP, optional=True)
        if backup is None:
            self.files.replace(BACKUP, original, None, 0o600)
        else:
            require(backup == (original, 0o600), 'backup_changed')
        receipt = {'schema': 'qf.r51.access-bootstrap.v1', 'main_claim': False,
                   'reader_sha256': READER_SHA, 'preflight': snapshot,
                   'root_seed_executed': False, 'preclaim_receipt_created': False,
                   'guard_signal_unknown': False, 'account_enable_completion_unconfirmed': False,
                   'phase': 'PREPARED', 'account_created': snapshot['existing_expired_account'],
                   'signalled_units': [], 'signal_attempted_units': [],
                   'rollback_errors': [], 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        self.record(receipt)
        changes = []
        try:
            staged = STATE + '/sshd-config-candidate'
            staged_sudo = STATE + '/sudoers-candidate'
            for path, raw, mode in ((staged, candidate, 0o600),
                                   (staged_sudo, self.package['sudoers-qfmain.candidate'], 0o440)):
                old = self.files.read(path, optional=True)
                require(old is None or old == (raw, mode), 'staged_candidate_differs')
                if old is None:
                    self.files.replace(path, raw, None, mode)
            self.host.run(['/usr/sbin/visudo', '-cf', str(self.files.path(staged_sudo))])
            receipt['staged_sshd_effective'] = {item['unit']: self.host.check_policy(
                item, str(self.files.path(staged))) for item in snapshot['controllers']}
            receipt['phase'] = 'CANDIDATES_VALIDATED_ACCOUNT_DISABLED'
            self.record(receipt)
            if receipt['account_created'] is None:
                self.host.create_expired_account()
            account = self.host.account()
            require(account and account['uid'] != 0 and account['home'] == HOME
                    and account['shell'] == '/bin/sh' and account['groups'] == [account['gid']],
                    'created_account_mismatch')
            receipt['account_created'] = account
            receipt['phase'] = 'NEW_ACCOUNT_IDENTITY_RECORDED'
            self.record(receipt)
            require(self.host.is_expired() and self.host.password_locked(), 'new_account_not_disabled')
            receipt['phase'] = 'EXPIRED_ACCOUNT_CREATED'
            self.record(receipt)
            baseline = self.host.run(['/usr/bin/sudo', '-n', '-l', '-U', 'qfmain'], allow_failure=True)
            require(baseline.returncode in (0, 1)
                    and baseline.stdout == 'User qfmain is not allowed to run sudo on cloud-hub-01.\n'
                    and baseline.stderr == '',
                    'preexisting_sudo_authority')
            for target, source, mode in SOURCES:
                raw = self.package[source]
                changes.append((target, digest(raw), None))
                self.files.replace(target, raw, None, mode)
            self.host.run(['/usr/sbin/visudo', '-c'])
            receipt['sudo_policy_readback'] = self.host.sudo_readback()
            changes.append((CONFIG, digest(candidate), (original, original_mode)))
            self.files.replace(CONFIG, candidate, digest(original), original_mode)
            receipt['installed_sshd_effective'] = {item['unit']: self.host.check_policy(
                item, str(self.files.path(CONFIG))) for item in snapshot['controllers']}
            receipt['phase'] = 'CONFIG_VALIDATED_ACCOUNT_STILL_EXPIRED'
            self.record(receipt)
            for controller in snapshot['controllers']:
                receipt['phase'] = 'SIGNAL_PENDING:' + controller['unit']
                receipt['signal_attempted_units'].append(controller['unit'])
                self.record(receipt)
                self.host.reload(controller)
                receipt['signalled_units'].append(controller['unit'])
                self.record(receipt)
            receipt['phase'] = 'ACCOUNT_ENABLE_PENDING'
            receipt['account_enable_completion_unconfirmed'] = True
            self.record(receipt)
            self.host.unexpire()
            require(not self.host.is_expired() and self.host.password_locked(), 'account_enable_unverified')
            receipt['account_enable_completion_unconfirmed'] = False
            receipt['phase'] = 'ACTIVATION_SENT_REQUIRES_MINI_READBACK'
            self.record(receipt)
            return receipt
        except BaseException as error:
            receipt['failure'] = type(error).__name__ + ':' + str(error)
            receipt['guard_signal_unknown'] = bool(getattr(self.host, 'guard_signal_unknown', False))
            receipt['interrupted_from_phase'] = receipt['phase']
            receipt['phase'] = 'ROLLBACK_PENDING'
            # Persist rollback intent before touching enabled accounts or files.
            # Another kill must not leave a terminal-success receipt describing
            # partially removed installation bytes. If this record fails, stop.
            self.record(receipt)
            # Only this run's known newly-created identity may be expired.
            known = receipt['account_created']
            command_pending = (getattr(self.host, 'command_pending', False)
                               or receipt['guard_signal_unknown']
                               or receipt['account_enable_completion_unconfirmed'])
            actual = self.host.account()
            no_account = known is None and actual is None and not command_pending
            disabled = no_account
            if known and actual == known and not command_pending:
                try:
                    self.host.expire()
                    disabled = self.host.is_expired() and self.host.password_locked()
                except Exception as expiry_error:
                    receipt['rollback_errors'].append('expire:' + type(expiry_error).__name__)
            for target, expected, previous in reversed(changes) if disabled else []:
                try:
                    current = self.files.read(target, optional=True)
                    if current is not None:
                        self.files.restore(target, expected, previous)
                except Exception as restore_error:
                    receipt['rollback_errors'].append(target + ':' + type(restore_error).__name__)
            # A signal already sent has an unknown loaded-state outcome. Do not
            # blindly repeat it: keep the account expired and require readback.
            receipt['guard_signal_unknown'] = (receipt['guard_signal_unknown']
                or bool(getattr(self.host, 'guard_signal_unknown', False)))
            receipt['phase'] = ('FAILED_GUARD_SIGNAL_UNKNOWN_RESTRICTED_FILES_PRESERVED' if receipt['guard_signal_unknown']
                                else 'FAILED_ENABLE_COMPLETION_UNCONFIRMED_RESTRICTED_FILES_PRESERVED'
                                if receipt['account_enable_completion_unconfirmed']
                                else 'FAILED_HOST_COMMAND_PENDING_RESTRICTED_FILES_PRESERVED' if command_pending
                                else 'FAILED_NO_ACCOUNT_CREATED_FILES_RESTORED' if no_account
                                else 'FAILED_ACCOUNT_OUTCOME_UNKNOWN_RESTRICTED_FILES_PRESERVED' if not disabled
                                else 'FAILED_EXPIRED_REQUIRES_SSH_MASTER_READBACK'
                                if receipt['signal_attempted_units'] else 'FAILED_EXPIRED_FILES_RESTORED')
            self.record(receipt)
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--recover', action='store_true')
    parser.add_argument('--expected-preflight-sha256')
    parser.add_argument('--expected-receipt-sha256')
    args = parser.parse_args(argv)
    require(sys.platform == 'linux' and os.geteuid() == 0 and sys.flags.isolated,
            'linux_root_isolated_python_required')
    install = Installer(Files(), Host(), args.package)
    if args.recover:
        require(re.fullmatch(r'[0-9a-f]{64}', args.expected_receipt_sha256 or '') is not None,
                'expected_receipt_sha256_required')
        print(json.dumps(install.recover(args.expected_receipt_sha256), sort_keys=True))
    elif args.preflight:
        installed = install.installed()
        if installed:
            print(json.dumps(installed, sort_keys=True))
            return
        snapshot = install.preflight()
        raw = json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()
        print(json.dumps({'preflight': snapshot, 'preflight_sha256': digest(raw)}, sort_keys=True))
    else:
        require(re.fullmatch(r'[0-9a-f]{64}', args.expected_preflight_sha256 or '') is not None,
                'expected_preflight_sha256_required')
        print(json.dumps(install.apply(args.expected_preflight_sha256), sort_keys=True))


if __name__ == '__main__':
    main()
