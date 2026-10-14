"""Configure only this recovery unit's memsw using pinned original FD primitives."""
import ast
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import sys

UNIT = 'qf-hermes220-fts-recovery-r2-commit-r1.service'
BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep')
STAGE = BASE / 'fts-recovery-r2/fingerprint-r2'
HELPER = BASE / 'repair-r4/cgroup_v1.py'
HELPER_SHA = 'a368a9259ef7f92381fd2722e047bc79f7d5c56c4d04f8b371b86292dfb063fd'

def membership(text):
    result = {}
    for row in text.splitlines():
        hierarchy, controllers, value = row.split(':', 2)
        if hierarchy == '0' and not controllers:
            raise ValueError('only_original_v1_scheme')
        for key in set(controllers.split(',')) & {'memory', 'cpu', 'pids'}:
            if key in result or not value.startswith('/') or '..' in Path(value).parts or not value.endswith('/' + UNIT):
                raise ValueError('exact_own_recovery_unit_required')
            result[key] = value
    if set(result) != {'memory', 'cpu', 'pids'}:
        raise ValueError('own_three_controllers_required')
    return result

def configure():
    fd = os.open(HELPER, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        item = os.fstat(fd)
        if not stat.S_ISREG(item.st_mode) or item.st_uid != 0 or item.st_mode & 0o022 or item.st_size > 16384:
            raise ValueError('pinned_original_helper_file_required')
        raw = os.read(fd, 16385)
    finally:
        os.close(fd)
    if hashlib.sha256(raw).hexdigest() != HELPER_SHA:
        raise ValueError('pinned_original_helper_hash_required')
    names = {'MEMORY_MAX', 'PIDS_MAX', 'MemswNodeAbsent', 'need', 'mount_bindings',
             'fd_identity', 'open_directory', 'caps_v1'}
    nodes = []
    for node in ast.parse(raw).body:
        name = getattr(node, 'name', None)
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], 'id', None)
        if name in names:
            nodes.append(node)
    if len(nodes) != len(names):
        raise ValueError('original_controller_definitions_missing')
    env = {'__name__': 'own_recovery_caps', 'os': os, 'Path': Path, 'stat': stat, 'errno': errno}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(HELPER), 'exec'), env)
    before = Path('/proc/self/cgroup').read_text()
    members = membership(before)
    topology = Path('/proc/self/mountinfo').read_text()
    bindings = env['mount_bindings'](topology, members)
    paths = {key: value['path'] for key, value in bindings.items()}
    parents, ids, control_ids = {}, {}, {}

    def unchanged():
        if Path('/proc/self/cgroup').read_text() != before or Path('/proc/self/mountinfo').read_text() != topology:
            raise ValueError('own_membership_or_mount_changed')

    def control(path, flags):
        unchanged()
        key = next((key for key, value in paths.items() if path.parent == value), None)
        allowed = {'memory.limit_in_bytes', 'memory.memsw.limit_in_bytes', 'memory.swappiness',
                   'cpu.cfs_quota_us', 'cpu.cfs_period_us', 'pids.max'}
        if key is None or path.name not in allowed:
            raise ValueError('only_own_control_nodes')
        current = env['open_directory'](path.parent)
        try:
            if env['fd_identity'](current, bindings[key], True) != ids[key]:
                raise ValueError('own_leaf_replaced')
        finally:
            os.close(current)
        if env['fd_identity'](parents[key], bindings[key], True) != ids[key]:
            raise ValueError('own_leaf_FD_changed')
        try:
            node = os.open(path.name, flags | os.O_NOFOLLOW, dir_fd=parents[key])
        except FileNotFoundError as error:
            if error.errno == errno.ENOENT and key == 'memory' and path.name == 'memory.memsw.limit_in_bytes' and flags == os.O_RDONLY:
                unchanged()
                raise env['MemswNodeAbsent'](str(path)) from error
            raise
        try:
            identity = env['fd_identity'](node, bindings[key])
            if path in control_ids and control_ids[path] != identity:
                raise ValueError('own_control_replaced')
            control_ids[path] = identity
            unchanged()
            return node
        except BaseException:
            os.close(node)
            raise

    def reader(path):
        node = control(path, os.O_RDONLY)
        try:
            value = os.read(node, 4097)
            if len(value) > 4096:
                raise ValueError('bounded_own_control_read')
            unchanged()
            return value.decode().strip()
        finally:
            os.close(node)

    def set_memsw(directory, value):
        if directory != paths['memory'] or value != 1073741824:
            raise ValueError('only_own_1GiB_memsw')
        node = control(directory / 'memory.memsw.limit_in_bytes', os.O_WRONLY)
        try:
            unchanged()
            data = (str(value) + '\n').encode()
            if os.write(node, data) != len(data):
                raise ValueError('own_limit_write_incomplete')
            unchanged()
        finally:
            os.close(node)

    try:
        for key, binding in bindings.items():
            parents[key] = env['open_directory'](binding['path'])
            ids[key] = env['fd_identity'](parents[key], binding, True)
        result = env['caps_v1'](paths, reader, set_memsw)
        if int(reader(paths['pids'] / 'pids.max')) > 64:
            raise ValueError('recovery_pids64_required')
        unchanged()
        return result
    finally:
        for node in parents.values():
            os.close(node)

def main():
    if sys.platform != 'linux' or os.geteuid() != 0 or sys.argv[1:] or Path(__file__).resolve().parent != STAGE:
        raise ValueError('exact_Main_owned_recovery_setup_only')
    signal.alarm(10)
    result = configure()
    print(json.dumps({'phase': 'OWN_UNIT_MEMSW_SETUP', 'caps': result,
                      'global_controls_changed': False, 'DB_opened': False}), flush=True)
    signal.alarm(0)
    environment = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C',
                   'HOME': str(STAGE / 'synthetic-home'), 'TMPDIR': str(STAGE / 'temporary'),
                   'PYTHONDONTWRITEBYTECODE': '1'}
    os.execve(sys.executable, [sys.executable, '-I', '-S', '-B', str(STAGE / 'recover_fts.py'), 'recover'], environment)

if __name__ == '__main__':
    main()
