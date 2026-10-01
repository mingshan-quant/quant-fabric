"""Model-only candidate transform; no SSH, service management, or provider calls.

Production commit/restore requires the caller to quiesce existing writers. This
tool is NOT an authority broker. Preimages remain local to the controlled host.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import yaml

TARGET = 'deepseek-flash'
OLD = frozenset({'deepseek-v4-pro', 'deepseek-v4-flash', 'deepseek-v4-flash-vision-exp'})
ENV_MODELS = frozenset({'HERMES_MODEL', 'HERMES_INFERENCE_MODEL', 'DEEPSEEK_MODEL'})
FILES = ('config.yaml', '.env', 'cron/jobs.json', 'sessions/sessions.json')


class Refused(ValueError):
    pass


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def deepseek_route(container, inherited=True):
    provider = str(container.get('provider') or '').lower()
    base = str(container.get('base_url') or '')
    if base and base.rstrip('/') not in ('https://api.deepseek.com', 'https://api.deepseek.com/v1'):
        return False
    if provider in ('', 'auto'):
        return inherited
    return provider == 'deepseek' or (provider == 'custom' and bool(base))


def config_edits(cfg):
    edits = []

    def model(container, path, key='model', inherited=True):
        value = container.get(key)
        if value in OLD and deepseek_route(container, inherited):
            edits.append((path + (key,), value, TARGET))

    main = cfg.get('model')
    if isinstance(main, str):
        if main in OLD:
            edits.append((('model',), main, TARGET))
    elif isinstance(main, dict):
        model(main, ('model',), 'default')
        model(main, ('model',))
    else:
        raise Refused('unsupported main model shape')
    for name, slot in (cfg.get('auxiliary') or {}).items():
        if not isinstance(slot, dict):
            continue
        model(slot, ('auxiliary', name))
        for i, fb in enumerate(slot.get('fallback_chain') or []):
            model(fb, ('auxiliary', name, 'fallback_chain', i), inherited=False)
    for key in ('fallback_providers', 'fallback_model'):
        values = cfg.get(key) or []
        if isinstance(values, dict):
            model(values, (key,), inherited=False)
        elif isinstance(values, list):
            for i, fb in enumerate(values):
                model(fb, (key, i), inherited=False)
        else:
            raise Refused('unsupported fallback shape')
    for key in ('delegation', 'cron'):
        slot = cfg.get(key) or {}
        if isinstance(slot, dict):
            model(slot, (key,))
    for platform, props in (cfg.get('platforms') or {}).items():
        for channel, slot in (props.get('channel_overrides') or {}).items():
            model(slot, ('platforms', platform, 'channel_overrides', channel))
    return edits


def document_edits(name, obj, mutable_sessions=()):
    if name == 'config.yaml':
        return config_edits(obj)
    edits = []
    if name == 'cron/jobs.json':
        jobs = obj.get('jobs')
        if not isinstance(jobs, list):
            raise Refused('unsupported jobs shape')
        ids = [j.get('id') for j in jobs]
        if len(set(ids)) != len(ids):
            raise Refused('duplicate cron job identity')
        for i, job in enumerate(jobs):
            # no_agent / enabled / prompt / schedule are deliberately untouched.
            for field in ('model', 'model_snapshot'):
                if job.get(field) in OLD and deepseek_route(job):
                    if job.get('running') or job.get('active_run_id'):
                        raise Refused('cron run in flight')
                    edits.append((('jobs', i, field), job[field], TARGET))
    elif name == 'sessions/sessions.json':
        for key, session in obj.items():
            if not isinstance(session, dict):
                continue
            override = session.get('model_override') or {}
            if override.get('model') in OLD and deepseek_route(override):
                if key not in mutable_sessions:
                    raise Refused('session override requires explicit non-frozen session selection')
                edits.append(((key, 'model_override', 'model'), override['model'], TARGET))
    return edits


def node_at(node, path):
    for key in path:
        if isinstance(node, yaml.MappingNode):
            pairs = [(k.value, v) for k, v in node.value]
            if len({k for k, _ in pairs}) != len(pairs):
                raise Refused('duplicate document key')
            node = dict(pairs)[str(key)]
        elif isinstance(node, yaml.SequenceNode):
            node = node.value[key]
        else:
            raise Refused('unexpected scalar parent')
    return node


def transform(name, raw, mutable_sessions=()):
    text = raw.decode('utf-8')
    changes = []
    spans = []
    if name == '.env':
        seen = set()
        pattern = re.compile(r'^(?:export\s+)?(?P<key>[A-Z_][A-Z0-9_]*)\s*=\s*(?P<v>"[^"\r\n]*"|\'[^\'\r\n]*\'|[^#\r\n]*)(?P<tail>[^\r\n]*)$', re.M)
        for match in pattern.finditer(text):
            key = match['key']
            if key not in ENV_MODELS:
                continue
            if key in seen:
                raise Refused('duplicate routing environment assignment')
            seen.add(key)
            old = match['v'].strip().strip('\"\'')
            if old in OLD:
                spans.append((match.start('v'), match.end('v'), TARGET))
                changes.append({'path': [key], 'before': old, 'after': TARGET})
    else:
        obj = yaml.safe_load(text)
        tree = yaml.compose(text)
        edits = document_edits(name, obj, mutable_sessions)
        expected = copy.deepcopy(obj)
        for path, old, new in edits:
            node = node_at(tree, path)
            if not isinstance(node, yaml.ScalarNode) or node.value != old:
                raise Refused('scalar identity mismatch')
            spans.append((node.start_mark.index, node.end_mark.index, json.dumps(new)))
            cursor = expected
            for key in path[:-1]:
                cursor = cursor[key]
            cursor[path[-1]] = new
            changes.append({'path': list(path), 'before': old, 'after': new})
    for start, end, value in sorted(spans, reverse=True):
        text = text[:start] + value + text[end:]
    if name != '.env' and yaml.safe_load(text) != expected:
        raise Refused('document changed beyond selected model fields')
    return text.encode('utf-8'), changes


def regular(path):
    if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise Refused('target must be a regular file, not a link')
    return path.read_bytes()


def build_plan(home, mutable_sessions=()):
    # Identity-only extraction; credentials remain opaque bytes in their source.
    route = {}
    for line in regular(home / '.env').decode().splitlines():
        match = re.match(r'^(?:export\s+)?(HERMES_INFERENCE_PROVIDER|OPENAI_BASE_URL)=(.*)$', line)
        if match:
            route[match[1]] = match[2].strip().strip('\"\'')
    if route.get('HERMES_INFERENCE_PROVIDER') != 'deepseek' or route.get('OPENAI_BASE_URL', '').rstrip('/') not in ('https://api.deepseek.com', 'https://api.deepseek.com/v1'):
        raise Refused('inherited route is not the inspected official DeepSeek scope')
    plan = {'schema': 'qf_flash_model_only_v1', 'target_model': TARGET, 'files': []}
    prepared = {}
    for name in FILES:
        path = home / name
        if not path.exists():
            if name in ('config.yaml', '.env', 'cron/jobs.json'):
                raise Refused('required configuration missing')
            continue
        raw = regular(path)
        revised, changes = transform(name, raw, mutable_sessions)
        plan['files'].append({'name': name, 'before_sha256': sha(raw), 'after_sha256': sha(revised),
                              'changes': changes})
        prepared[name] = (raw, revised)
    plan['plan_sha256'] = sha(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode())
    return plan, prepared


def atomic(path, raw, mode, uid=None, gid=None):
    fd, tmp = tempfile.mkstemp(prefix='.flash-', dir=path.parent)
    try:
        os.fchmod(fd, mode)
        if uid is not None and os.geteuid() == 0:
            os.fchown(fd, uid, gid)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def commit(home, bundle, expected_plan, mutable_sessions=()):
    plan, prepared = build_plan(home, mutable_sessions)
    if plan['plan_sha256'] != expected_plan:
        raise Refused('plan drift; no write performed')
    if bundle.exists():
        raise Refused('receipt/preimage directory already exists; reconcile, do not replay')
    bundle.mkdir(mode=0o700, parents=False)
    entries = []
    for item in plan['files']:
        name = item['name']
        if not item['changes']:
            continue
        before, after = prepared[name]
        st = (home / name).stat()
        backup = bundle / (str(len(entries)) + '.preimage')
        with open(backup, 'xb') as stream:
            os.chmod(backup, 0o600)
            stream.write(before)
            stream.flush()
            os.fsync(stream.fileno())
        entries.append({**item, 'backup': backup.name, 'mode': stat.S_IMODE(st.st_mode),
                        'uid': st.st_uid, 'gid': st.st_gid})
    journal = {'schema': plan['schema'], 'home': str(home.resolve()), 'plan_sha256': expected_plan,
               'files': entries, 'state': 'PREPARED'}
    atomic(bundle / 'journal.json', json.dumps(journal, indent=2).encode(), 0o600)
    for item in entries:
        path = home / item['name']
        if sha(regular(path)) != item['before_sha256']:
            raise Refused('concurrent writer detected; reconcile PREPARED journal before restart')
        atomic(path, prepared[item['name']][1], item['mode'], item['uid'], item['gid'])
    journal['state'] = 'APPLIED'
    atomic(bundle / 'journal.json', json.dumps(journal, indent=2).encode(), 0o600)
    return journal


def rollback(home, bundle):
    journal = json.loads(regular(bundle / 'journal.json'))
    if journal.get('home') != str(home.resolve()) or journal.get('schema') != 'qf_flash_model_only_v1':
        raise Refused('rollback target identity mismatch')
    restores = []
    for item in journal['files']:
        if item['name'] not in FILES or not re.fullmatch(r'[0-9]+\.preimage', item['backup']):
            raise Refused('invalid rollback path')
        raw = regular(bundle / item['backup'])
        if sha(raw) != item['before_sha256']:
            raise Refused('preimage integrity failure')
        current = sha(regular(home / item['name']))
        if current not in (item['before_sha256'], item['after_sha256']):
            raise Refused('rollback would overwrite a later change')
        restores.append((item, raw))
    for item, raw in restores:
        atomic(home / item['name'], raw, item['mode'], item['uid'], item['gid'])
    return {'state': 'RESTORED', 'plan_sha256': journal['plan_sha256'],
            'restored_sha256': {i['name']: sha(raw) for i, raw in restores}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('plan', 'commit', 'rollback'))
    parser.add_argument('--home', type=Path, required=True)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--expected-plan')
    parser.add_argument('--mutable-session', action='append', default=[])
    parser.add_argument('--writers-quiesced', action='store_true')
    args = parser.parse_args()
    if args.mode == 'plan':
        value = build_plan(args.home, args.mutable_session)[0]
    else:
        if not args.writers_quiesced or not args.bundle:
            raise Refused('integrator must quiesce gateway/cron/session writers before mutation')
        value = (commit(args.home, args.bundle, args.expected_plan, args.mutable_session)
                 if args.mode == 'commit' else rollback(args.home, args.bundle))
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (Refused, OSError, yaml.YAMLError, ValueError, KeyError, TypeError) as exc:
        # Never include document or credential fragments in CLI errors.
        raise SystemExit('FLASH_MIGRATION_REFUSED: ' + type(exc).__name__)
