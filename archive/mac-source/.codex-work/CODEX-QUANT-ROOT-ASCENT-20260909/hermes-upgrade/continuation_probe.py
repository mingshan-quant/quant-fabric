"""Emit adapter names, safe filesystem paths, identity and process metadata only."""
import json
import os
from pathlib import Path
import re
import subprocess
import time


def run(*args):
    return subprocess.check_output(args, text=True, timeout=15).strip()


identity = dict(hostname=run('hostname'),
                region=run('curl', '-fsS', '--noproxy', '*', '--max-time', '3',
                           'http://100.100.100.200/latest/meta-data/region-id'),
                instance_id=run('curl', '-fsS', '--noproxy', '*', '--max-time', '3',
                                'http://100.100.100.200/latest/meta-data/instance-id'))
assert identity == dict(hostname='cloud-hub-01', region='cn-hongkong',
                        instance_id='i-j6c5p1lit9c8w4oq4wlr')
services = []
for line in run('systemctl', 'list-units', '--all', '--type=service', '--no-legend', '--no-pager').splitlines():
    name = line.split()[0]
    if any(part in name.lower() for part in ('hermes', 'quant', 'research')):
        data = run('systemctl', 'show', name, '-p', 'Id', '-p', 'MainPID', '-p',
                   'ActiveState', '-p', 'NRestarts', '-p', 'ExecMainStartTimestamp')
        services.append(dict(line.split('=', 1) for line in data.splitlines()))
processes = []
for p in Path('/proc').iterdir():
    if not p.name.isdigit():
        continue
    try:
        comm = (p / 'comm').read_text().strip()
        if comm not in ('python', 'python3', 'python3.11', 'uvicorn', 'gunicorn', 'hermes'):
            continue
        stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
        processes.append(dict(pid=int(p.name), comm=comm, ppid=int(stat[1]),
                              start_ticks=int(stat[19]), exe=os.readlink(p/'exe'),
                              cwd=os.readlink(p/'cwd')))
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        pass
home = Path('/opt/quant-fabric/09_configs/hermes')
config = home / 'config.yaml'
import yaml
try:
    node = yaml.compose(config.read_text())
    safe_name = re.compile(r'^[a-zA-Z0-9_-]{1,80}$')
    root_keys = []
    adapters = []
    paths = []
    budgets = {}
    def visit(n, prefix=()):
        if not isinstance(n, yaml.MappingNode):
            return
        for k, v in n.value:
            if not isinstance(k, yaml.ScalarNode) or not safe_name.fullmatch(k.value):
                continue
            key = prefix + (k.value,)
            if not prefix:
                root_keys.append(k.value)
            if k.value in ('platforms', 'adapters') and isinstance(v, yaml.MappingNode):
                adapters.extend('.'.join(key+(ak.value,)) for ak, _ in v.value
                                if isinstance(ak, yaml.ScalarNode) and safe_name.fullmatch(ak.value))
            if k.value in ('sessions_dir', 'db_path', 'state_dir', 'scripts_dir', 'config_path'):
                if isinstance(v, yaml.ScalarNode) and re.fullmatch(r'/opt/quant-fabric/[a-zA-Z0-9_./+-]+', v.value):
                    paths.append(dict(key='.'.join(key), path=v.value))
            if prefix in (('agent',), ('cron',)) and k.value in (
                    'max_turns', 'run_budget_seconds', 'max_tokens', 'max_output_tokens',
                    'script_timeout_seconds', 'session_db_timeout_seconds',
                    'cleanup_timeout_seconds', 'max_concurrent_jobs'):
                if isinstance(v, yaml.ScalarNode) and v.tag in (
                        'tag:yaml.org,2002:int', 'tag:yaml.org,2002:float', 'tag:yaml.org,2002:null'):
                    budgets['.'.join(key)] = yaml.safe_load(v.value)
            visit(v, key)
    visit(node)
    config_meta = dict(config_path=str(config), root_key_names=root_keys,
                       adapter_key_paths=adapters, explicit_filesystem_paths=paths,
                       adapter_section_names=[n for n in root_keys if n in (
                           'telegram', 'discord', 'slack', 'mattermost', 'matrix', 'feishu',
                           'signal', 'whatsapp', 'dingtalk')],
                       numeric_budget_settings=budgets,
                       credentials_and_routes_emitted=False,
                       limitation='Static YAML names only; environment-enabled adapters are not inferred')
except Exception as e:
    config_meta = dict(config_path=str(config), error_type=type(e).__name__)
files = []
for name in ('state.db', 'state.db-wal', 'state.db-shm', 'config.yaml', '.env', 'auth.json'):
    p = home / name
    if p.exists():
        s = p.stat()
        files.append(dict(path=str(p), size=s.st_size, inode=s.st_ino, mode=oct(s.st_mode & 0o777)))
fs = os.statvfs(home)
mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
print(json.dumps(dict(timestamp_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                     identity=identity, services=services, processes=processes, config_metadata=config_meta,
                     file_metadata=files, live_link_target=os.path.realpath('/opt/quant-fabric/06_services/hermes/hermes-agent'),
                     disk_available=fs.f_bavail*fs.f_frsize,
                     mem_available=int(mem['MemAvailable'].split()[0])*1024), indent=2))
