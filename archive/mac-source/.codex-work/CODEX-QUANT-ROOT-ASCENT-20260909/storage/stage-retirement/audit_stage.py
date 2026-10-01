#!/usr/bin/env python3
"""Read-only exact staged/final code-runtime custody scan. Never reads live DBs."""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import time
import urllib.request

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade'
STAGE = REPORT / 'candidate'
FINAL = ROOT / '06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909'
OLD = ROOT / '06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800'
COMMIT = '2237be355906fbe6065ce1815711eee52b2d646e'
MAX_ENTRIES, MAX_HASH, MAX_SECONDS = 150000, 2500 * 1024**2, 210
started = time.monotonic()
hashed = 0
inode_hashes = {}


def deadline(signum=None, frame=None):
    if signum is not None or time.monotonic() - started > MAX_SECONDS:
        raise RuntimeError('bounded_audit_deadline')


def identity():
    result = {'host': socket.gethostname()}
    for key in ('region-id', 'instance-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as r:
            result[key] = r.read(256).decode().strip()
    assert result == {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                      'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
    return result


def meta(path):
    s = path.lstat()
    return {'dev': s.st_dev, 'ino': s.st_ino, 'size': s.st_size, 'blocks': s.st_blocks,
            'nlink': s.st_nlink, 'mode': s.st_mode, 'mtime_ns': s.st_mtime_ns, 'ctime_ns': s.st_ctime_ns}


def inventory(base):
    assert base.resolve() == base and base.is_dir()
    out = {'.': meta(base)}
    for directory, dirs, files in os.walk(str(base), followlinks=False):
        dirs.sort()
        for name in dirs + sorted(files):
            deadline()
            path = Path(directory) / name
            item = meta(path)
            if stat.S_ISLNK(item['mode']):
                item['link'] = os.readlink(str(path))
            out[str(path.relative_to(base))] = item
            if len(out) > MAX_ENTRIES:
                raise RuntimeError('entry_budget')
    return out


def file_hash(path, before):
    global hashed
    key = (before['dev'], before['ino'], before['size'], before['mtime_ns'], before['ctime_ns'])
    if key in inode_hashes:
        return inode_hashes[key]
    if before['size'] > 256 * 1024**2 or hashed + before['size'] > MAX_HASH:
        raise RuntimeError('code_runtime_hash_budget')
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
            hashed += len(chunk)
            deadline()
    if meta(path) != before:
        raise RuntimeError('file_changed_while_hashing')
    value = h.hexdigest()
    inode_hashes[key] = value
    return value


def normalized_link(value, root):
    return value.replace(str(root), '<RUNTIME_ROOT>')


def consumers():
    hits, unknowns = [], []
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            comm = (proc / 'comm').read_text().strip()
            cmd = (proc / 'cmdline').read_bytes()
            env = (proc / 'environ').read_bytes()
            for label, content in (('argv', cmd), ('environment', env)):
                if str(STAGE).encode() in content:
                    hits.append({'pid': proc.name, 'comm': comm, 'surface': label})
            for field in ('cwd', 'exe'):
                try:
                    link = os.readlink(str(proc / field))
                    if link == str(STAGE) or link.startswith(str(STAGE) + '/'):
                        hits.append({'pid': proc.name, 'comm': comm, 'surface': field})
                except FileNotFoundError:
                    pass
            for fd in (proc / 'fd').iterdir():
                try:
                    link = os.readlink(str(fd))
                    if link == str(STAGE) or link.startswith(str(STAGE) + '/'):
                        hits.append({'pid': proc.name, 'comm': comm, 'surface': 'fd'})
                except FileNotFoundError:
                    pass
            if str(STAGE) in (proc / 'maps').read_text():
                hits.append({'pid': proc.name, 'comm': comm, 'surface': 'mmap'})
        except FileNotFoundError:
            pass
        except OSError as exc:
            unknowns.append({'pid': proc.name, 'reason': type(exc).__name__})
    control_files = []
    for base in (Path('/etc/systemd/system'), Path('/etc/cron.d'), Path('/var/spool/cron')):
        if base.exists():
            control_files.extend(p for p in base.rglob('*') if p.is_file() and not p.is_symlink())
    jobs_path = ROOT / '09_configs/hermes/cron/jobs.json'
    jobs = json.loads(jobs_path.read_text())['jobs']
    for job in jobs:
        if job.get('enabled') and job.get('script'):
            p = Path(job['script'])
            control_files.append(p if p.is_absolute() else ROOT / '09_configs/hermes/scripts' / p)
    refs = []
    for p in control_files:
        try:
            if p.stat().st_size > 2 * 1024**2:
                unknowns.append({'control': str(p), 'reason': 'text_limit'})
                continue
            raw = p.read_bytes()
            text = raw.decode('utf-8', 'replace')
            for name, value in re.findall(r'(?m)^\s*(?:export\s+)?([A-Z_]+)=["\x27]?(/opt/quant-fabric/[^\n"\x27 ]+)', text):
                text = text.replace('${' + name + '}', value).replace('$' + name, value)
            if str(STAGE) in text:
                refs.append({'path': str(p), 'sha256': hashlib.sha256(raw).hexdigest()})
        except OSError as exc:
            unknowns.append({'control': str(p), 'reason': type(exc).__name__})
    aliases, visited = [], 0
    for base in (ROOT / '06_services', ROOT / '09_configs', ROOT / '10_scripts', Path('/usr/local/bin')):
        for directory, dirs, files in os.walk(str(base), followlinks=False):
            for name in dirs + files:
                visited += 1
                deadline()
                if visited > 300000:
                    unknowns.append({'surface': 'aliases', 'reason': 'entry_limit'})
                    return {'process_hits': hits, 'active_control_refs': refs, 'aliases': aliases, 'unknowns': unknowns}
                path = Path(directory) / name
                if path.is_symlink():
                    resolved = str(path.resolve())
                    if resolved == str(STAGE) or resolved.startswith(str(STAGE) + '/'):
                        aliases.append(str(path))
    return {'process_hits': hits, 'active_control_refs': refs, 'aliases': aliases,
            'unknowns': unknowns, 'alias_entries': visited, 'enabled_jobs': sum(bool(j.get('enabled')) for j in jobs)}


def main():
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(MAX_SECONDS)
    ident = identity()
    before_consumers = consumers()
    a, b = inventory(STAGE), inventory(FINAL)
    rows, exceptions, cross_inode, inode_rows, own_counts = [], [], 0, {}, {}
    for rel, item in a.items():
        key = (item['dev'], item['ino'])
        own_counts[key] = own_counts.get(key, 0) + 1
        inode_rows[key] = item
    for rel, item in sorted(a.items()):
        other = b.get(rel)
        row = {'relative': rel, 'stage': item, 'final': other}
        if stat.S_ISDIR(item['mode']):
            row['custody'] = 'DIRECTORY_METADATA'
        elif stat.S_ISLNK(item['mode']):
            same = other and stat.S_ISLNK(other['mode']) and normalized_link(item['link'], STAGE) == normalized_link(other['link'], FINAL)
            row['custody'] = 'EQUIVALENT_LINK' if same else 'PRESERVE_UNIQUE_LINK'
        elif stat.S_ISREG(item['mode']):
            if rel in ('.env', 'auth.json', 'state.db', 'state.db-wal', 'state.db-shm'):
                row['custody'] = 'PROTECTED_UNEXPECTED_FILE_HOLD'
            else:
                row['stage_sha256'] = file_hash(STAGE / rel, item)
                if other and stat.S_ISREG(other['mode']) and other['size'] == item['size']:
                    row['final_sha256'] = file_hash(FINAL / rel, other)
                same = row.get('final_sha256') == row['stage_sha256']
                row['custody'] = 'IDENTICAL_RETAINED_FINAL' if same else 'PRESERVE_UNIQUE_FILE'
                if same and other['dev'] == item['dev'] and other['ino'] == item['ino']:
                    cross_inode += 1
        else:
            row['custody'] = 'SPECIAL_OBJECT_HOLD'
        if row['custody'] not in ('IDENTICAL_RETAINED_FINAL', 'EQUIVALENT_LINK', 'DIRECTORY_METADATA'):
            exceptions.append({'relative': rel, 'custody': row['custody'], 'size': item['size']})
        rows.append(row)
    after_consumers = consumers()
    unchanged = a == inventory(STAGE) and b == inventory(FINAL)
    exclusive = sum(x['blocks'] * 512 for k, x in inode_rows.items()
                    if stat.S_ISDIR(x['mode']) or x['nlink'] == own_counts[k])
    allocated = sum(x['blocks'] * 512 for x in inode_rows.values())
    checks = {}
    for name in ('final-build.exit', 'final-runtime-smoke.json', 'real-state-rehearsal.json', 'real-native-migrate.json', 'real-native-restore.json'):
        path = REPORT / name
        checks[name] = {'exists': path.is_file()}
        if path.is_file() and path.stat().st_size < 2 * 1024**2:
            checks[name]['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    git_heads = {}
    for label, tree in (('stage', STAGE), ('final', FINAL)):
        p = subprocess.run(['git', '-C', str(tree), 'rev-parse', 'HEAD'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=5)
        git_heads[label] = p.stdout.strip() if p.returncode == 0 else None
    fs = os.statvfs(ROOT)
    output = {'schema': 'exact-stage-custody-v1', 'identity': ident, 'generated_unix': time.time(),
              'stage': str(STAGE), 'retained_final': str(FINAL), 'retained_old': str(OLD),
              'active_link': str((ROOT / '06_services/hermes/hermes-agent').resolve()),
              'git_heads': git_heads, 'expected_commit': COMMIT, 'trees_unchanged': unchanged,
              'rows': rows, 'exceptions': exceptions, 'identical_files': sum(r['custody'] == 'IDENTICAL_RETAINED_FINAL' for r in rows),
              'cross_tree_hardlinked_files': cross_inode, 'stage_allocated_bytes': allocated,
              'exclusive_reclaimable_block_ceiling': exclusive, 'external_hardlink_bytes_not_reclaimable': allocated - exclusive,
              'unique_regular_bytes_to_preserve': sum(x['size'] for x in exceptions if x['custody'] == 'PRESERVE_UNIQUE_FILE'),
              'consumer_before': before_consumers, 'consumer_after': after_consumers,
              'readiness_receipt_hashes': checks, 'hashed_bytes': hashed,
              'elapsed_seconds': time.monotonic() - started,
              'available_bytes': fs.f_bavail * fs.f_frsize, 'free_inodes': fs.f_favail,
              'decision': 'MAIN_REVIEW_REQUIRED_UNIQUE_CUSTODY_FIRST_NO_DELETE',
              'protected_exclusions': ['report parent', 'realstate and DB preimages', 'old accepted 0.21.0', 'final runtime', 'package cache', 'source archive']}
    print(json.dumps(output, sort_keys=True))


if __name__ == '__main__':
    main()
