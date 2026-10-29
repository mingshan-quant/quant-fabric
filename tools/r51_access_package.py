"""Stage fixed R51 custody-reader and bounded Main-CAS access candidates.

Never install, seed an operating ledger, create preclaim facts, claim Main,
or reload a service. Installation separately rechecks the actual Hub facts.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat


READER_SHA256 = '0c586c1e479cb17d20e001b61d5d985b1a1a97142b46ad41b1886ab9ac9a87b0'
CAS_SHA256 = '18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38'
SOURCE_DIRECTORY = Path(__file__).resolve().parent
PUBLIC_KEY = (b'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH+Sc5pAjg99chhYdzckU19VEuna35URFgZENxJS5r9p '
              b'quant-fabric:R51:mac-mini:engineering\n')
INSTALLED_READER = '/usr/local/libexec/quant-fabric/r51/custody-reader-' + READER_SHA256 + '.py'
INSTALLED_KEYS = '/etc/ssh/qf-r51/qfmain_authorized_keys'
ROOT_COMMAND = '/usr/libexec/platform-python3.6 -I ' + INSTALLED_READER + ' --serve'
FORCED_COMMAND = '/usr/bin/sudo -n ' + ROOT_COMMAND


def dispatcher(cas_sha):
    require(re.fullmatch(r'[0-9a-f]{64}', cas_sha or '') is not None, 'cas_hash_shape')
    cas_path = '/usr/local/libexec/quant-fabric/r51/main-cas-' + cas_sha + '.py'
    source = '''"""Fixed R51 dispatcher. No shell, free path or root seed endpoint."""
import hashlib,json,os,re,stat,sys
from pathlib import Path

PYTHON='/usr/libexec/platform-python3.6'
READER=%r
READER_SHA=%r
CAS=%r
CAS_SHA=%r

def checked_source(path,expected):
    parts=Path(path).parts
    fds=[]
    try:
        current=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);fds.append(current)
        for part in parts[1:-1]:
            current=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=current);fds.append(current)
            info=os.fstat(current)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise ValueError('unsafe_installed_ancestor')
        fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=current);fds.append(fd)
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=0 or before.st_mode&0o022 or before.st_nlink!=1 or not 0<before.st_size<=1000000:
            raise ValueError('unsafe_installed_source')
        raw=b''
        while len(raw)<=1000000:
            chunk=os.read(fd,min(65536,1000001-len(raw)))
            if not chunk:break
            raw+=chunk
        after=os.fstat(fd)
        identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        if identity(before)!=identity(after) or len(raw)!=before.st_size or hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError('installed_source_changed')
    finally:
        for fd in reversed(fds):os.close(fd)

def main():
    try:
        if sys.argv[1:]!=['--serve'] or os.geteuid()!=0 or os.environ.get('SUDO_USER')!='qfmain':
            raise ValueError('caller_not_allowed')
        own=Path(__file__).absolute()
        for path in (own,*own.parents):
            info=path.lstat()
            if stat.S_ISLNK(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise ValueError('unsafe_dispatcher_source')
        command=os.environ.get('SSH_ORIGINAL_COMMAND','')
        task=r'[a-z0-9][a-z0-9-]{7,63}'
        engineering=(command=='engineering ledger-read' or
                     re.fullmatch(r'engineering ledger-(?:status|claim) '+task,command) is not None)
        target,expected=(CAS,CAS_SHA) if engineering else (READER,READER_SHA)
        # Every other request reaches only the fixed reader's denial+audit path.
        # Its own parser accepts exactly read/stat plus the seven fixed IDs.
        checked_source(target,expected)
        environment={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','SUDO_USER':'qfmain',
                     'SSH_ORIGINAL_COMMAND':command}
        os.execve(PYTHON,[PYTHON,'-I',target,'--serve'],environment)
    except (ValueError,OSError) as error:
        reason=str(error) if isinstance(error,ValueError) else 'local_io_failure'
        sys.stderr.write(json.dumps({'error':reason})+'\\n')
        return 2

if __name__=='__main__':
    raise SystemExit(main())
''' % (INSTALLED_READER, READER_SHA256, cas_path, cas_sha)
    return source.encode(), cas_path


def require(condition, code):
    if not condition:
        raise ValueError(code)


def artifacts(reader, public_key, cas=None, expected_cas_sha=None):
    require(hashlib.sha256(reader).hexdigest() == READER_SHA256, 'reader_hash_mismatch')
    require(public_key == PUBLIC_KEY, 'engineering_public_key_mismatch')
    extra = {}
    root_command, forced_command = ROOT_COMMAND, FORCED_COMMAND
    if cas is not None:
        require(digest(cas) == expected_cas_sha, 'reviewed_cas_hash_mismatch')
        dispatch, cas_path = dispatcher(expected_cas_sha)
        dispatch_path = '/usr/local/libexec/quant-fabric/r51/dispatcher-' + digest(dispatch) + '.py'
        root_command = '/usr/libexec/platform-python3.6 -I ' + dispatch_path + ' --serve'
        forced_command = '/usr/bin/sudo -n ' + root_command
        extra = {'r51_access_dispatcher.py': dispatch, 'r51_main_cas.py': cas}
    sshd = ('# Candidate only: actual Include/Match priority must be verified.\n'
            'Match User qfmain\n'
            '    AuthenticationMethods publickey\n'
            '    PubkeyAuthentication yes\n'
            '    PubkeyAcceptedKeyTypes ssh-ed25519\n'
            '    PasswordAuthentication no\n'
            '    KbdInteractiveAuthentication no\n'
            '    AuthorizedKeysCommand none\n'
            '    AuthorizedKeysFile ' + INSTALLED_KEYS + '\n'
            '    ForceCommand ' + forced_command + '\n'
            '    DisableForwarding yes\n'
            '    X11Forwarding no\n'
            '    PermitTTY no\n'
            '    PermitUserRC no\n'
            'Match all\n').encode()
    sudoers = ('# Fixed dispatcher only; no shell, installer, free-path write, seed or service operation.\n'
               'Defaults:qfmain env_reset,!setenv\n'
               'Defaults:qfmain env_keep += "SSH_ORIGINAL_COMMAND"\n'
               'qfmain ALL=(root) NOPASSWD: ' + root_command + '\n').encode()
    keys = ('restrict,command="' + forced_command + '" ').encode() + PUBLIC_KEY
    files = {'r51_custody_reader.py': reader, 'sshd-qfmain.conf.candidate': sshd,
             'sudoers-qfmain.candidate': sudoers, 'qfmain_authorized_keys.candidate': keys}
    files.update(extra)
    plan = {
        'schema': 'qf.r51.access-candidate.v1',
        'status': 'STAGED_CANDIDATE_NOT_INSTALLED',
        'account': 'qfmain',
        'account_creation': 'NEW_EXPIRED_LOCKED_QFMAIN_ONLY_OR_OWN_RECOVERED_ACCOUNT',
        'installed_reader': INSTALLED_READER,
        'installed_keys': INSTALLED_KEYS,
        'installed_audit_log': '/var/log/quant-fabric-r51/custody-access.jsonl',
        'sshd_config_and_include_destination': '/etc/ssh/sshd_config_APPEND_UNIQUE_MATCH_NO_INCLUDE',
        'sshd_process_and_reload_target': ['sshd.service:22', 'quant-fabric-sshd-443.service:443'],
        'sshd_reload': 'ONE_HUP_PER_MASTER_22_THEN_443_OBSERVE_REEXEC_BEFORE_UNEXPIRING_ACCOUNT',
        'runtime_preflight': 'RECHECK_CONFIG_HASH_ACCOUNT_PAM_INCLUDE_BINARIES_MASTER_ARGV_STARTTIME_LISTENERS',
        'sudoers_include_destination': '/etc/sudoers.d/qf-r51-qfmain',
        'required_installed_modes': {'reader': '0600/root', 'keys': '0644/root',
                                     'sudoers': '0440/root', 'sshd': '0644/root',
                                     'audit_directory': '0700/root', 'audit_file': '0600/root'},
        'commands': ['read <one of the seven fixed object IDs>',
                     'stat <one of the seven fixed object IDs>'],
        'root_command': root_command,
        'main_claim': False,
        'business_deployment': False,
        'producer_key_rotation': False,
        'existing_emergency_keys_modified': False,
        'files': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                  for name, data in files.items()},
    }
    if cas is not None:
        plan.update({'installed_dispatcher': dispatch_path, 'installed_cas': cas_path,
                     'engineering_directory': '/var/lib/quant-fabric-r51-engineering',
                     'engineering_commands': ['engineering ledger-read',
                         'engineering ledger-status TASK', 'engineering ledger-claim TASK'],
                     'root_seed': 'NOT_EXECUTED_NOT_IN_SSH_ALLOWLIST',
                     'main_preconditions': 'NOT_CREATED_BY_INSTALLER'})
    files['INSTALL_PLAN.json'] = (json.dumps(plan, sort_keys=True, indent=2) + '\n').encode()
    return files


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stage(directory, files):
    """Create a local package; existing unrelated files are never overwritten."""
    directory = Path(directory)
    # The caller must choose a controlled, non-linked parent; no implicit mkdir -p.
    parent = directory.parent
    for path in (parent, *parent.parents):
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode), 'unsafe_stage_parent')
        require(info.st_uid in (0, os.geteuid()), 'stage_parent_owner')
        require(not info.st_mode & 0o022 or (info.st_uid == 0 and info.st_mode & stat.S_ISVTX),
                'stage_parent_writable')
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = directory.lstat()
    require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
            and info.st_uid == os.geteuid() and not info.st_mode & 0o077, 'unsafe_stage_directory')
    for name, data in files.items():
        require(name == Path(name).name and name not in ('.', '..'), 'stage_name')
        path = directory / name
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
                    'unsafe_existing_stage_file')
            require(path.read_bytes() == data, 'existing_stage_content_differs')
        else:
            with os.fdopen(fd, 'wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
    return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in files}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reader', type=Path, default=SOURCE_DIRECTORY / 'r51_custody_reader.py')
    parser.add_argument('--public-key', type=Path,
                        help='Optional exact existing public key; default is the pinned public bytes.')
    parser.add_argument('--stage', required=True, type=Path)
    parser.add_argument('--cas', type=Path, default=SOURCE_DIRECTORY / 'r51_main_cas.py')
    parser.add_argument('--expected-cas-sha256', default=CAS_SHA256)
    args = parser.parse_args(argv)
    require(args.expected_cas_sha256 == CAS_SHA256, 'fixed_reviewed_cas_hash_required')
    files = artifacts(args.reader.read_bytes(),
                      args.public_key.read_bytes() if args.public_key else PUBLIC_KEY,
                      args.cas.read_bytes(), args.expected_cas_sha256)
    hashes = stage(args.stage, files)
    print(json.dumps({'status': 'STAGED_CANDIDATE_NOT_INSTALLED', 'files': hashes}, sort_keys=True))


if __name__ == '__main__':
    main()
