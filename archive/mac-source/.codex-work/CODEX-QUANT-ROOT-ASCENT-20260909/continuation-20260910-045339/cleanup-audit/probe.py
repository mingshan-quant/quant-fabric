"""Bounded metadata/dependency reads only; JSON goes to stdout, never to the host."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time
import urllib.request

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
START = time.monotonic()
DEADLINE = START + 45


def run(args, timeout=8):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, '', 'TIME_LIMIT'


def pin(path, max_bytes=64 * 1024 * 1024):
    p = Path(path)
    try:
        s = p.lstat()
    except FileNotFoundError:
        return {'path': str(p), 'exists': False}
    v = {'path': str(p), 'exists': True, 'size_bytes': s.st_size,
         'allocated_bytes': s.st_blocks * 512, 'device': s.st_dev,
         'inode': s.st_ino, 'nlink': s.st_nlink, 'mtime_ns': s.st_mtime_ns,
         'sha256': None}
    if stat.S_ISLNK(s.st_mode):
        v['symlink_target'] = os.readlink(p)
    elif stat.S_ISREG(s.st_mode) and s.st_size <= max_bytes:
        v['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
        end = p.stat()
        v['stable_during_hash'] = (s.st_size, s.st_mtime_ns, s.st_ino) == (
            end.st_size, end.st_mtime_ns, end.st_ino)
    return v


def capacity(root):
    s = os.statvfs(root)
    used = (s.f_blocks - s.f_bfree) * s.f_frsize
    available = s.f_bavail * s.f_frsize
    ratio = 100 * used / (used + available)
    return {'used_bytes': used, 'available_bytes': available,
            'effective_used_percent': ratio, 'free_inodes': s.f_favail,
            'headroom_to_85_bytes': int(.85 * (used + available) - used),
            'headroom_to_90_bytes': int(.90 * (used + available) - used),
            'pressure': 'CRITICAL' if ratio >= 90 else 'WARNING' if ratio >= 85 else 'NORMAL',
            'growth_rate': 'UNKNOWN_SINGLE_OBSERVATION'}


def tree(path):
    root = Path(path)
    if not root.exists():
        return {'path': str(root), 'exists': False}
    if not root.is_dir() or root.is_symlink():
        return pin(root)
    total = logical = entries = hardlinks = 0
    seen = set()
    largest = []
    partial = False
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in ['.'] + dirs + files:
            p = Path(directory) if name == '.' else Path(directory) / name
            try:
                s = p.lstat()
            except OSError:
                partial = True
                continue
            ident = (s.st_dev, s.st_ino)
            if ident in seen:
                continue
            seen.add(ident)
            total += s.st_blocks * 512
            entries += 1
            if stat.S_ISREG(s.st_mode):
                logical += s.st_size
                hardlinks += int(s.st_nlink > 1)
                largest.append((s.st_size, str(p)))
                largest.sort(reverse=True)
                del largest[5:]
            if entries >= 65000 or time.monotonic() >= DEADLINE:
                partial = True
                break
        if partial and (entries >= 65000 or time.monotonic() >= DEADLINE):
            break
    return {'path': str(root), 'exists': True, 'allocated_bytes': total,
            'logical_regular_bytes': logical, 'entries': entries,
            'hardlinked_regular_files': hardlinks, 'partial': partial,
            'size_scope': 'PER_ROOT_UNIQUE_INODES_NOT_EXCLUSIVE_RECLAIMABLE_BYTES',
            'largest_files_metadata': [{'path': p, 'size_bytes': n} for n, p in largest],
            'tree_content_sha256': None, 'hash_scope': 'HOLD_ONLY_NOT_DELETE_AUTHORIZATION'}


def references(targets, roots, limit=4500):
    hits = []
    scanned = total = 0
    partial = False
    for root in roots:
        root = Path(root)
        if not root.exists():
            continue
        paths = [root] if root.is_file() else root.rglob('*')
        for p in paths:
            if p.is_symlink() or not p.is_file() or p.suffix not in (
                    '.py', '.sh', '.service', '.timer', '.plist', '.toml', '.json', '.conf', '.html', '.js', '.css'):
                continue
            if p.name == 'jobs.json' or p.stat().st_size > 256 * 1024:
                continue
            if scanned >= limit or total >= 16 * 1024 * 1024 or time.monotonic() >= DEADLINE:
                partial = True
                break
            b = p.read_bytes()
            scanned += 1
            total += len(b)
            for target in targets:
                if str(target).encode() in b:
                    hits.append({'target': str(target), 'source_path': str(p),
                                 'source_sha256': hashlib.sha256(b).hexdigest(),
                                 'match': 'EXACT_ABSOLUTE_PATH'})
        if partial:
            break
    return {'hits': hits[:100], 'files_scanned': scanned, 'bytes_read': total,
            'partial': partial or len(hits) > 100,
            'coverage': 'SELECTED_CONTROL_SOURCES_EXACT_PATHS_ONLY_NOT_FULL_ALIAS_GRAPH'}


def hub_processes(targets):
    hits = []
    scanned = errors = 0
    until = time.monotonic() + 6
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name) in (os.getpid(), os.getppid()):
            continue
        if scanned >= 512 or time.monotonic() > until:
            break
        scanned += 1
        try:
            fields = {'cmdline': (p / 'cmdline').read_bytes(), 'maps': (p / 'maps').read_bytes()}
            for name in ('cwd', 'exe'):
                fields[name] = os.readlink(p / name).encode()
            fields['fds'] = b'\n'.join(os.readlink(q).encode() for q in (p / 'fd').iterdir())
            for target in targets:
                for field, data in fields.items():
                    if str(target).encode() in data:
                        hits.append({'pid': int(p.name), 'target': str(target), 'edge': field})
        except (OSError, PermissionError):
            errors += 1
    return {'processes_scanned': scanned, 'hits': hits[:100], 'unreadable_or_raced_processes': errors,
            'partial': scanned >= 512 or time.monotonic() > until,
            'environment_scan': 'NOT_READ_SECRET_MINIMIZATION'}


def main():
    hub = sys.argv[1] == 'hub'
    root = Path('/opt/quant-fabric') if hub else Path.cwd()
    mission = root / ('04_reports' if hub else '.codex-work') / MISSION
    out = {'schema': 'continuation_cleanup_readonly_v1', 'host': 'Hub' if hub else 'Mac',
           'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'capacity': capacity(root), 'dry_run': True, 'writes': False}
    if hub:
        identity = {}
        for k in ('instance-id', 'region-id', 'eipv4'):
            with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + k, timeout=3) as f:
                identity[k] = f.read().decode().strip()
        assert identity == {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
        out['identity'] = identity
        targets = [Path(p) for p in ('/tmp/qf-sidecar-dq-root-20260830', '/root/.cache/uv',
            '/var/cache/dnf', '/opt/quant-fabric/08_backups',
            '/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.6-20260828T155000Z',
            '/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800',
            '/opt/quant-fabric/06_services/freqtrade/venv-2026.7-20260801T170712Z',
            '/etc/systemd/system/hermes-dashboard-cloud-hub.service')]
        targets.append(mission / 'hermes-upgrade/candidate')
        out['process_consumers'] = hub_processes(targets)
        out['control_references'] = references(targets, ['/etc/systemd/system', '/etc/cron.d',
            root / '10_scripts', root / '09_configs/hermes/scripts'])
        out['surfaces'] = [tree(p) for p in targets]
        out['active_runtime_alias'] = pin(root / '06_services/hermes/hermes-agent')
        code, stdout, _ = run(['systemctl', 'show', 'hermes-dashboard-cloud-hub.service',
            '--property=LoadState,ActiveState,SubState,UnitFileState,MainPID,Requires,Wants,RequiredBy,WantedBy'])
        out['dashboard_unit'] = {'exit_code': code, 'selected_properties': stdout.strip().splitlines()}
        out['dbcache_current_files'] = [pin(p) for p in Path('/var/cache/dnf').glob('*.solv*')][:30]
        out['retired_stage_venv_absent'] = not (mission / 'hermes-upgrade/candidate/venv').exists()
    else:
        out['platform'] = platform.platform()
        targets = [root / p for p in ('.codex_work', '.codex-work', 'v8_design_review_20260819',
            'v8_implementation_20260820', 'dashboard_prototype', 'dashboard_cockpit_v1',
            'dashboard_cockpit_prototype', '.codex_remote_tmp')]
        out['surfaces'] = [tree(p) for p in targets]
        code, stdout, _ = run(['ps', '-axo', 'pid=,uid=,command='])
        out['process_consumers'] = {'exit_code': code, 'matches': []}
        for line in stdout.splitlines():
            fields = line.strip().split(None, 2)
            if len(fields) < 3 or fields[0] in (str(os.getpid()), str(os.getppid())):
                continue
            found = [str(p) for p in targets if str(p) in fields[2]]
            if found:
                out['process_consumers']['matches'].append({'pid': int(fields[0]), 'uid': int(fields[1]), 'targets': found})
        code, stdout, _ = run(['lsof', '-nP', '-F', 'pn'], timeout=10)
        pid = None
        hits = []
        for line in stdout.splitlines():
            if line.startswith('p'):
                pid = line[1:]
            elif line.startswith('n') and any(str(p) in line[1:] for p in targets):
                hits.append({'pid': pid, 'path': line[1:]})
        out['open_files'] = {'exit_code': code, 'project_target_matches': hits[:40],
                             'coverage': 'UNPRIVILEGED_NOT_ROOT_COMPLETE'}
        automation_dir = Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex'))) / 'automations'
        configs = list(automation_dir.glob('*/automation.toml')) if automation_dir.exists() else []
        out['mac_r2_loop'] = {'automation_directory': str(automation_dir), 'r2_directory_exists': (automation_dir / 'r2').exists(),
            'automation_config_count': len(configs), 'mission_or_r2_matching_configs': []}
        for p in configs[:100]:
            text = p.read_text()
            if p.parent.name == 'r2' or MISSION in text:
                out['mac_r2_loop']['mission_or_r2_matching_configs'].append(pin(p))
        old = json.loads((mission / 'storage/mac-cleanup-manifest.json').read_text())
        out['previous_pyc_refresh'] = {'previous_count': len(old['items']), 'items': []}
        for item in old['items']:
            p = Path(item['path'])
            if not p.is_relative_to(root):
                continue
            current = pin(p, 1024 * 1024)
            current['previous_sha256'] = item['sha256']
            current['matches_previous'] = current.get('sha256') == item['sha256']
            source = item.get('source', {}).get('path')
            current['source'] = pin(source, 1024 * 1024) if source else None
            current['decision'] = 'EXCLUDED_PRIOR_CONSUMER_COVERAGE_GAP_NOT_RESOLVED'
            out['previous_pyc_refresh']['items'].append(current)
        checked = out['previous_pyc_refresh'].pop('items')
        out['previous_pyc_refresh'].update(
            checked_count=len(checked), present_count=sum(x['exists'] for x in checked),
            matching_previous_count=sum(x['matches_previous'] for x in checked),
            allocated_bytes=sum(x.get('allocated_bytes', 0) for x in checked),
            source_present_count=sum(bool(x['source'] and x['source']['exists']) for x in checked),
            drift_or_absent=[x for x in checked if not x['matches_previous']][:10],
            sample_pins=checked[:3],
            decision='EXCLUDED_PRIOR_CONSUMER_COVERAGE_GAP_NOT_RESOLVED')
        out['control_references'] = references(targets[2:], [root / 'ops', root / 'cloud_ops',
            Path.home() / 'Library/LaunchAgents', root / 'dashboard_cockpit_v1', root / 'dashboard_cockpit_prototype'])
    out['instruction_pin'] = pin(mission / 'continuation-20260910-045339/OWNER_CONTINUATION.txt')
    out['elapsed_seconds'] = round(time.monotonic() - START, 3)
    out['qualified_purge_items'] = []
    out['actual_reclaimed_bytes'] = 0
    out['qualification'] = 'NO_DELETE_AUTHORIZATION_FROM_METADATA_OR_ABSENCE_OF_PROCESS_ALONE'
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
