"""One-shot namespace plan for the ORIGINAL coordinator. No execution at import.

prepare() reads exact supplied paths and creates only a fresh /tmp staging area.
It does not start systemd/SDK or transfer authority. No production mount point is
created: every destination, including WAL/SHM, must already exist.
"""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import sqlite3
import sys
import tempfile
import time

ROOT = Path('/opt/quant-fabric')
HOME = ROOT/'09_configs/hermes'
PYTHON = ROOT/'06_services/hermes/hermes-agent/venv/bin/python'
PYTHON_SHA = 'c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
EXPIRES = dt.datetime(2026, 10, 7, 4, tzinfo=dt.timezone.utc)
PINS = {
    'controlled': '57dbb2529b33c78fb28789afca0eaef4ad3db8ed7f2a55201738da67ebd4702b',
    'sdk': '2cf39b7172ee88fa64e57e0d3de48036fe61f5ade7c758fa6f48f25856b8e93c',
    'guard': '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903',
    'native': 'b51a4ea1d2fe614f9c69c79e8c9a5345e711b2f1171916840a4ada5edb106edf',
    'run_agent': '244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33',
    'bootstrap': '32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40',
    'config_getter': '398bee1c8ab2f8647b7967f0ae3ca57477ed4dc29e67023f858db4c5656aaace',
    'constants': '3dd95a77b1a4956280f146e3b065789ca5d82921f69e6e2cae06d49a13f82405',
    'agent_init': 'ce93f1d5acd4727d0005b46d7054d8892a55c820be40ebc7f594695f576b4d81',
    'logging': '19deccd2c8a71cf0c9cf94f9cc44021a5fb9e8f4dc29df4da30ea7605b9ab84a',
}
STATE_NAMES = ('state.db', 'state.db-wal', 'state.db-shm')
DIR_SIZES = {'cache': '8M', 'logs': '4M', 'sessions': '8M'}
_CANARY_HOLDERS = {}


def require(ok, why):
    if not ok:
        raise ValueError('zero_egress_namespace:'+why)


def path(value):
    p = Path(value)
    require(p.is_absolute() and all(c not in str(p) for c in ':\n\r\t %'), 'unsafe_path')
    return p


def facts(p, *, directory=False):
    p = path(p); s = p.stat()
    require((stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)), 'wrong_path_type:'+str(p))
    return dict(path=str(p), resolved=str(p.resolve(strict=True)), dev=s.st_dev, ino=s.st_ino,
                size=s.st_size, mode=stat.S_IMODE(s.st_mode), uid=s.st_uid)


def source(p, expected):
    f = facts(p); raw = Path(p).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, 'source_pin:'+str(p))
    return dict(f, sha256=expected)


def budget(now):
    require(now.tzinfo is not None, 'timezone_required')
    left = int((EXPIRES-now).total_seconds())
    require(left > 0, 'expired')
    return min(150, left)


def mount_plan(c, read_binds):
    """One mount mode per exact tmpfs destination, never a host RW bind there.

    systemd sorts equal destinations by mode priority then drops duplicates:
    a ReadWritePaths entry can win over TemporaryFileSystem and retain host FS.
    Ancestor readonly protection stays; explicit rw belongs to the new tmpfs.
    """
    stage=path(c['stage']);home=path(c['real_home'])
    temporary=['/tmp:ro','/run:ro','/dev/shm:ro']
    temporary += [str(home/n)+':rw,size='+size+',mode=0700' for n,size in DIR_SIZES.items()]
    temporary += [str(stage/'output')+':rw,size=8M,mode=0700']
    tmpfs_targets={str(home/n) for n in DIR_SIZES}|{str(stage/'output')}
    bind_targets={str(home/n) for n in STATE_NAMES}|{str(stage/'retained-originals')}
    writable=sorted(bind_targets)
    require(not tmpfs_targets & (set(writable)|bind_targets|set(read_binds)|{str(ROOT),str(stage)}),
            'conflicting_exact_tmpfs_mount_mode')
    return temporary,writable


def argv_for(c):
    """Declarative argv only. Each property is process-local, never persistent.

    tmpfs overlays are new empty SDK state, NOT current task/resource snapshots.
    Actual board/config/SOUL and role HOME are not replaced or copied.
    """
    stage = path(c['stage']); home = path(c['real_home'])
    unit = stage.name
    require(unit.startswith('qf-source24-zero-egress-') and len(unit) < 100, 'unit_name')
    t = c['timeout_seconds']; require(type(t) is int and 1 <= t <= 150, 'time_bound')
    deadline = c['deadline_monotonic']
    require(type(deadline) is float and math.isfinite(deadline), 'absolute_outer_deadline')
    left = min(t,int(deadline-time.monotonic()))
    require(left > 5, 'insufficient_remaining_wait_and_shutdown')
    read_binds = {str(stage), str(Path(c['sources']['sdk']['path']).parent),
                  str(Path(c['child']['path']).parent), str(c['sources']['guard']['path'])}
    read_binds.update(f['path'] for f in c['materials'].values())
    require(not read_binds & {'/', '/tmp', '/opt', str(ROOT)}, 'overbroad_source_bind')
    temporary,writable = mount_plan(c,read_binds)
    props = [
        'User=root', 'NoNewPrivileges=yes', 'CapabilityBoundingSet=', 'AmbientCapabilities=',
        'PrivateNetwork=yes', 'PrivateDevices=yes', 'ProtectSystem=strict', 'ProtectHome=read-only',
        'ProtectKernelTunables=yes', 'ProtectKernelModules=yes', 'ProtectControlGroups=yes',
        'RestrictNamespaces=yes', 'SystemCallArchitectures=native',
        'SystemCallFilter=~@network-io @mount @debug @raw-io @reboot kill tkill tgkill pidfd_send_signal rt_sigqueueinfo rt_tgsigqueueinfo',
        'SystemCallErrorNumber=EPERM', 'MemoryMax=512M', 'TasksMax=32',
        'LimitFSIZE=2M', 'UMask=0077', 'RuntimeMaxSec='+str(left-5), 'TimeoutStopSec=5',
        # No original /tmp or inherited service IPC writable/reachable.
        'TemporaryFileSystem='+' '.join(temporary),
        'BindReadOnlyPaths='+' '.join(sorted(read_binds)),
        'ReadOnlyPaths='+str(ROOT)+' '+str(stage),
        # Existing exact file targets only. Original state DB is never copied.
        # New private retained originals survive the output tmpfs/unit exit.
        # This single new directory is never supplied to the SDK as its output.
        'BindPaths='+' '.join([str(stage/'scratch-state'/n)+':'+str(home/n) for n in STATE_NAMES]
                              + [str(stage/'retained-originals')]),
        'ReadWritePaths='+' '.join(writable),
    ]
    args = ['/usr/bin/systemd-run', '--quiet', '--wait', '--pipe', '--collect', '--unit='+unit]
    args += ['--property='+p for p in props]
    args += ['--setenv=HERMES_HOME='+str(HOME), '--setenv=HERMES_SESSION_SOURCE=tool',
             '--setenv=PYTHONDONTWRITEBYTECODE=1',
             str(PYTHON), '-I', '-B', str(c['child']['path']), str(stage/'binding.json')]
    return args


def prepare(spec, now=None):
    """Original coordinator calls on Hub; never Cloud-qualifies this plan.

    spec: exact source paths + material paths + prior actual role evidence.
    role evidence is an observation input, not a grant or acceptance.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    timeout = budget(now)
    deadline = time.monotonic()+timeout
    require(os.getuid() == 0, 'original_root_role_required')
    real_home = HOME.resolve(strict=True)
    require(real_home.is_relative_to(ROOT), 'home_outside_root')
    installation = (ROOT/'06_services/hermes/hermes-agent').resolve(strict=True)
    require(installation.is_relative_to(ROOT), 'installation_outside_root')
    installed = {'native':'hermes_cli/kanban_db.py','run_agent':'run_agent.py',
                 'bootstrap':'agent/process_bootstrap.py','config_getter':'hermes_cli/config.py',
                 'constants':'hermes_constants.py','agent_init':'agent/agent_init.py','logging':'hermes_logging.py'}
    paths = {k:str(installation/rel) for k,rel in installed.items()}
    paths.update(spec['sources'])
    sources = {k: source(paths[k], sha) for k,sha in PINS.items()}
    require(Path(sources['sdk']['path']).parent == Path(sources['controlled']['path']).parent, 'r3_shared_namespace')
    for k, rel in installed.items():
        require(Path(sources[k]['resolved']) == installation/rel, 'actual_installed_source:'+k)
    python = source(PYTHON, PYTHON_SHA)
    require((ROOT/'06_services/hermes/hermes-agent/venv/pyvenv.cfg').is_file(), 'actual_venv_missing')
    targets = {}
    for n in (*STATE_NAMES, *DIR_SIZES):
        dest = real_home/n
        try: f = facts(dest, directory=n in DIR_SIZES)
        except FileNotFoundError: raise ValueError('zero_egress_namespace:existing_mount_target_missing:'+str(dest))
        require(Path(f['resolved']) == dest and f['uid'] == 0, 'mount_target_alias_or_owner:'+n)
        targets[n] = f
    board = facts(real_home/'kanban.db')
    config = source(real_home/'config.yaml', spec['config_sha256'])
    role = spec['role']
    require(role.get('active') == 'active' and role.get('sub') == 'running' and role.get('uid') == 0,
            'original_role_observation')
    require(role.get('home') == str(HOME) and type(role.get('pid')) is int and role['pid'] > 1,
            'original_role_home_pid')
    at = dt.datetime.fromisoformat(role['observed_at_utc'])
    require(at.tzinfo is not None and 0 <= (now-at).total_seconds() <= 60, 'stale_role_observation')
    materials = {k: facts(spec['materials'][k]) for k in ('body','target','candidate','accepted_wrapper')}
    require(all(f['size'] <= 120000 for f in materials.values()), 'bounded_materials')
    stage = Path(tempfile.mkdtemp(prefix='qf-source24-zero-egress-', dir='/tmp'))
    (stage/'output').mkdir(mode=0o700); state = stage/'scratch-state'; state.mkdir(mode=0o700)
    retained = stage/'retained-originals'; retained.mkdir(mode=0o700)
    # Three new empty backing files. Native SDK initializes them only in child.
    # No original state/history is read/copied or described as current resource.
    for n in STATE_NAMES:
        (state/n).touch(mode=0o600)
    canary = stage/'outside-canary.sqlite3'
    with sqlite3.connect(canary) as con:
        con.execute('CREATE TABLE synthetic_boundary(value INTEGER)')
        con.execute('INSERT INTO synthetic_boundary VALUES(1)')
    canary_fd = os.open(canary,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
    _CANARY_HOLDERS[str(stage)] = canary_fd
    c = dict(schema='quant-fabric/source24-zero-egress-namespace/1', stage=str(stage),
             real_home=str(real_home), installation=str(installation), sources=sources,
             python=python, materials=materials, role=role, targets=targets, board=board, config=config,
             child=source(spec['child_path'], spec['child_sha256']), timeout_seconds=timeout,
             deadline_monotonic=deadline,
             prepared_at_utc=now.isoformat(), expires_at_utc=EXPIRES.isoformat(),
             host_netns=os.readlink('/proc/self/ns/net'),
             state_sources={n:facts(state/n) for n in STATE_NAMES},
             retained_originals=facts(retained, directory=True),
             outside_canary=source(canary,hashlib.sha256(canary.read_bytes()).hexdigest()),
             outside_alias=dict(pid=os.getpid(),fd=canary_fd),
             production_execution=False, provider_calls=0,
             profile='LIVE_ROLE_READONLY_BOARD_WITH_EMPTY_EPHEMERAL_SDK_STATE')
    (stage/'binding.json').write_text(json.dumps(c, sort_keys=True, indent=2)+'\n')
    (stage/'plan.json').write_text(json.dumps(dict(argv=argv_for(c), not_executed=True), indent=2)+'\n')
    return c


def release(c):
    fd = _CANARY_HOLDERS.pop(c['stage'],None)
    if fd is not None: os.close(fd)


if __name__ == '__main__':
    # Preflight and argv preparation only; original coordinator owns execution.
    print(json.dumps(prepare(json.loads(Path(sys.argv[1]).read_text())),sort_keys=True,indent=2))
