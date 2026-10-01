"""Read-only route inventory. Never emit credential bodies or prompts."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import yaml

ROOT = Path('/opt/quant-fabric')
H = ROOT / '06_services/hermes/hermes-agent'
SAFE = {'model', 'default', 'provider', 'base_url', 'api_mode', 'compression_model',
        'compression_provider', 'reasoning_effort', 'thinking', 'enabled', 'timeout',
        'max_tokens', 'model_snapshot', 'provider_snapshot', 'model_override',
        'provider_override', 'session_id', 'id', 'no_agent', 'paused', 'status'}


def scalar(k, v):
    if isinstance(v, (bool, int, float)) or v is None:
        return v
    if not isinstance(v, str):
        return '<non-scalar>'
    if k == 'base_url':
        u = urlsplit(v)
        return f'{u.scheme}://{u.hostname or ""}{u.path}' if v else ''
    return v if re.fullmatch(r'[A-Za-z0-9_./:\- ]{0,180}', v) else '<redacted-shape>'


def project(obj, prefix=''):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = prefix + '/' + str(k)
            if any(s in str(k).lower() for s in ('secret', 'token', 'password', 'key')):
                if k != 'max_tokens':
                    continue
            if isinstance(v, (dict, list)):
                out.update(project(v, p))
            elif k in SAFE:
                out[p] = scalar(k, v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(project(v, prefix + '/' + str(i)))
    return out


def main():
    pid = subprocess.check_output(['systemctl', 'show', 'hermes-gateway-cloud-hub.service',
                                   '-p', 'MainPID', '--value'], text=True).strip()
    # Only names and explicit routing/path values leave this process.
    env = dict(x.split('=', 1) for x in Path('/proc/' + pid + '/environ').read_text().split('\0') if '=' in x)
    safe_env = {k: scalar('base_url' if 'BASE_URL' in k else k.lower(), v) for k, v in env.items()
                if k in {'HERMES_HOME', 'HERMES_MODEL', 'HERMES_PROVIDER', 'LLM_MODEL',
                         'OPENAI_BASE_URL', 'OPENAI_MODEL', 'DEEPSEEK_MODEL', 'HERMES_INFERENCE_MODEL'}}
    home = Path(env.get('HERMES_HOME', '/root/.hermes'))
    result = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'hostname': subprocess.check_output(['hostname'], text=True).strip(),
              'runtime': str(H.resolve()), 'pid': int(pid), 'home': str(home.resolve()),
              'routing_environment': safe_env,
              'sensitive_environment_names_present': sorted(k for k in env if any(s in k for s in ('API_KEY', 'TOKEN', 'SECRET', 'PASSWORD'))),
              'files': {}, 'sources': {}}
    files = [home / 'config.yaml', home / 'cron/jobs.json', home / 'sessions/sessions.json']
    for p in files:
        if not p.is_file():
            result['files'][str(p)] = {'exists': False}
            continue
        raw = p.read_bytes()
        value = yaml.safe_load(raw) if p.suffix == '.yaml' else json.loads(raw)
        result['files'][str(p)] = {'exists': True, 'realpath': str(p.resolve()),
                                 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                                 'routes': project(value)}
        if p.name == 'config.yaml':
            result['fallback_slot_shapes'] = {k: {'type': type(value.get(k)).__name__,
                'entries': len(value.get(k) or [])} for k in ('fallback_providers', 'fallback_model')}
    ep = home / '.env'
    names, values = [], {}
    if ep.is_file():
        for line in ep.read_text().splitlines():
            match = re.match(r'^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=(.*)$', line)
            if not match:
                continue
            name = match[1]
            names.append(name)
            if name in {'HERMES_MODEL', 'HERMES_INFERENCE_PROVIDER', 'HERMES_INFERENCE_MODEL', 'OPENAI_BASE_URL', 'DEEPSEEK_MODEL'}:
                values[name] = scalar('base_url' if 'BASE_URL' in name else name.lower(), match[2].strip().strip('\"\''))
    result['dotenv_routing'] = {'path': str(ep), 'names': sorted(set(names)), 'selected_values': values}
    result['profile_paths'] = [str(p) for p in sorted((home / 'profiles').glob('*/config.yaml'))]
    for rel in ['agent/auxiliary_client.py', 'hermes_cli/config.py', 'hermes_cli/runtime_provider.py',
                'hermes_cli/fallback_config.py', 'cron/jobs.py', 'cron/scheduler.py',
                'gateway/run.py', 'gateway/session.py', 'gateway/run_agent_cache.py',
                'gateway/run_config_loaders.py', 'hermes_cli/model_switch.py']:
        p = H / rel
        if p.is_file():
            raw = p.read_bytes()
            result['sources'][rel] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    # Bounded discovery of relevant formal Worker evidence; no raw stdout or prompts.
    result['harness_evidence'] = []
    for p in sorted((ROOT / '03_evidence/inbox').glob('2026-09-12*deepseek*harness*.json'))[-15:]:
        data = json.loads(p.read_bytes())
        result['harness_evidence'].append({'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
                                        'routes': project(data)})
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
