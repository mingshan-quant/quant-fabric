"""Bounded exact-consumer and source inventory helpers; no production writes."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time

ROOT = Path('/opt/quant-fabric/06_services/hermes')
EXPECTED = {
    'hermes-agent-v0.21.0-20260902T003000+0800': '29112bef099274229cadff79cdff7bf7b99c4b77',
    'hermes-agent-v0.21.1-2237be355906-20260909': '2237be355906fbe6065ce1815711eee52b2d646e',
}
FLOOR = 6 * 1024**3
HEADROOM = 256 * 1024**2


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def available(path):
    fs = os.statvfs(path)
    return fs.f_bavail * fs.f_frsize


def git(source, *args):
    return subprocess.check_output(['git', '-C', str(source), *args], text=True,
        env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_PAGER='cat'),
        stderr=subprocess.DEVNULL, timeout=30).strip()


def consumers(scope, name):
    target = str(ROOT / name)
    needle = target.encode()
    out = {'at': time.time(), 'target': target, 'process_hits': [], 'static_hits': [],
           'symlink_hits': [], 'errors': [], 'history': [], 'static_files': {},
           'pids': 0, 'maps_bytes': 0, 'static_bytes': 0}
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        out['pids'] += 1
        if out['pids'] > 800:
            out['errors'].append('PID_CAP'); break
        try:
            for field in ('cwd', 'exe', 'root'):
                try:
                    if target in os.readlink(proc / field):
                        out['process_hits'].append({'pid': int(proc.name), 'field': field})
                except FileNotFoundError:
                    pass
            if needle in (proc / 'cmdline').read_bytes():
                out['process_hits'].append({'pid': int(proc.name), 'field': 'cmdline'})
            for fd in (proc / 'fd').iterdir():
                try:
                    if target in os.readlink(fd):
                        out['process_hits'].append({'pid': int(proc.name), 'field': 'fd'})
                except FileNotFoundError:
                    pass
            with (proc / 'maps').open('rb') as stream:
                raw = stream.read(1000001)
            out['maps_bytes'] += len(raw)
            if len(raw) > 1000000 or out['maps_bytes'] > 24000000:
                out['errors'].append('MAPS_CAP'); break
            if needle in raw:
                out['process_hits'].append({'pid': int(proc.name), 'field': 'maps'})
        except (FileNotFoundError, ProcessLookupError):
            pass
        except PermissionError:
            out['errors'].append('PROC_PERMISSION')
    for text in scope['static_paths']:
        path = Path(text)
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size > 600000 or out['static_bytes'] + size > 16000000:
            out['errors'].append('STATIC_CAP'); continue
        raw = path.read_bytes()
        out['static_bytes'] += len(raw)
        out['static_files'][text] = hashlib.sha256(raw).hexdigest()
        if needle in raw or name.encode() in raw:
            out['static_hits'].append(text)
    for base in ('/usr/local/bin', '/root/.local/bin', str(ROOT), '/etc/systemd/system'):
        for path in Path(base).iterdir() if Path(base).is_dir() else ():
            if path.is_symlink() and (target in os.readlink(path) or path.resolve().is_relative_to(target)):
                out['symlink_hits'].append(str(path))
    for text in scope['history_paths']:
        path = Path(text)
        if not path.is_file():
            out['errors'].append('HISTORY_MISSING'); continue
        assert path.stat().st_size <= 600000
        raw = path.read_bytes()
        lines = [{'line': n, 'sha256': hashlib.sha256(line).hexdigest()}
                 for n, line in enumerate(raw.splitlines(), 1) if name.encode() in line]
        if lines:
            out['history'].append({'path': text, 'sha256': hashlib.sha256(raw).hexdigest(), 'lines': lines})
    out['clear'] = not any(out[key] for key in ('process_hits', 'static_hits', 'symlink_hits', 'errors'))
    return out


def inventory(source, content=False, guard=lambda: None):
    """One chosen tree only; no link following. Archive bounds include metadata."""
    rows, seen = [], {}
    sizes = {'entries': 0, 'regular': 0, 'directories': 0, 'symlinks': 0,
             'hardlinks_inside': 0, 'external_link_inodes': 0, 'unique_file_bytes': 0,
             'source_allocated_bytes': 0, 'tar_upper_bytes': 10240,
             'extraction_upper_bytes': 0}
    cache = {}
    for root, dirs, files in os.walk(source, followlinks=False):
        dirs.sort()
        for path in [Path(root)] + [Path(root) / n for n in sorted(files)] + [Path(root) / n for n in sorted(dirs) if (Path(root) / n).is_symlink()]:
            guard()
            st = path.lstat()
            rel = str(path.relative_to(source))
            attrs = {key: hashlib.sha256(os.getxattr(path, key, follow_symlinks=False)).hexdigest()
                     for key in os.listxattr(path, follow_symlinks=False)}
            attr_bytes = sum(len(key.encode()) + len(os.getxattr(path, key, follow_symlinks=False)) for key in attrs)
            item = {'path': rel, 'mode': stat.S_IMODE(st.st_mode), 'uid': st.st_uid,
                    'gid': st.st_gid, 'mtime_ns': st.st_mtime_ns, 'xattrs': attrs}
            sizes['entries'] += 1
            # Conservative PAX header/padding, long names and encoded ACL/xattrs.
            sizes['tar_upper_bytes'] += 8192 + 4 * attr_bytes + 4 * len(str(path).encode())
            key = (st.st_dev, st.st_ino)
            if stat.S_ISREG(st.st_mode):
                item.update(kind='file', bytes=st.st_size)
                sizes['regular'] += 1
                if key in seen:
                    item['hardlink_to'] = seen[key]['path']
                    seen[key]['count'] += 1
                    sizes['hardlinks_inside'] += 1
                else:
                    seen[key] = {'path': rel, 'count': 1, 'nlink': st.st_nlink}
                    sizes['unique_file_bytes'] += st.st_size
                    sizes['source_allocated_bytes'] += st.st_blocks * 512
                    sizes['tar_upper_bytes'] += (st.st_size + 511) // 512 * 512
                    sizes['extraction_upper_bytes'] += (st.st_size + 4095) // 4096 * 4096
                if content:
                    if key not in cache:
                        cache[key] = digest(path)
                    item['sha256'] = cache[key]
            elif stat.S_ISDIR(st.st_mode):
                item['kind'] = 'directory'
                sizes['directories'] += 1
                sizes['source_allocated_bytes'] += st.st_blocks * 512
                sizes['extraction_upper_bytes'] += max(4096, st.st_blocks * 512)
            elif stat.S_ISLNK(st.st_mode):
                item.update(kind='symlink', target=os.readlink(path))
                sizes['symlinks'] += 1
                sizes['source_allocated_bytes'] += st.st_blocks * 512
                sizes['extraction_upper_bytes'] += 4096
            else:
                raise AssertionError('UNSUPPORTED_SOURCE_TYPE')
            rows.append(item)
    sizes['external_link_inodes'] = sum(v['nlink'] > v['count'] for v in seen.values())
    sizes['gzip_upper_bytes'] = sizes['tar_upper_bytes'] + sizes['tar_upper_bytes'] // 1000 + 1024**2
    rows.sort(key=lambda r: r['path'])
    return {'counters': sizes, 'rows': rows,
            'aggregate_sha256': hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}


def admission(source, inv, base):
    assert source.name in EXPECTED and not source.is_symlink()
    assert git(source, 'rev-parse', 'HEAD') == EXPECTED[source.name]
    assert git(source, 'status', '--porcelain=v1', '--untracked-files=no') == ''
    assert git(source, 'ls-files', '--others', '--exclude-standard') == ''
    assert git(source, 'rev-parse', '--git-common-dir') == '.git'
    assert not (source / '.git/objects/info/alternates').exists()
    assert (ROOT / 'hermes-agent').resolve() != source
    fs = os.statvfs(base)
    assert fs.f_frsize == 4096
    free = available(base)
    c = inv['counters']
    worst = c['gzip_upper_bytes'] + c['extraction_upper_bytes'] + HEADROOM
    return {'free_bytes': free, 'worst_additional_bytes': worst, 'free_after_worst': free - worst,
            'floor_bytes': FLOOR, 'headroom_bytes': HEADROOM, 'eligible': free - worst > FLOOR,
            'free_inodes': fs.f_favail, 'source_head': EXPECTED[source.name],
            'python_realpath': str((source / 'venv/bin/python').resolve())}
