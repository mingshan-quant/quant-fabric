"""Candidate Worker helper: static allowlisted routing facts, never boot DSH."""
import hashlib
import json
import os
from pathlib import Path
import stat

import yaml


MAX_BYTES = 262144
MODELS = {'deepseek-flash', 'deepseek-v4-pro', 'deepseek-v4-flash',
          'deepseek-v4-flash-vision-exp', 'deepseek-chat', 'deepseek-reasoner'}
EFFORTS = {'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'}


class Invalid(Exception):
    pass


def mapping(node):
    if not isinstance(node, yaml.MappingNode):
        raise Invalid('expected_mapping')
    result = {}
    for key, value in node.value:
        if not isinstance(key, yaml.ScalarNode) or key.tag != 'tag:yaml.org,2002:str':
            raise Invalid('nonliteral_key')
        if key.value in result or key.value == '<<':
            raise Invalid('ambiguous_key')
        result[key.value] = value
    return result


def selection(raw):
    # Compose nodes only: custom tags are never constructed or evaluated.
    text = raw.decode('utf-8-sig')
    tokens = yaml.scan(text)
    if any(isinstance(t, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)) for t in tokens):
        raise Invalid('alias_not_supported')
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    if node is None:
        return {'status': 'ABSENT_INHERITANCE_UNRESOLVED'}
    section = mapping(node).get('agent-default-model')
    if section is None:
        return {'status': 'ABSENT_INHERITANCE_UNRESOLVED'}
    fields = mapping(section)
    out = {'status': 'OBSERVED_PERSISTED_DEFAULT_ONLY'}
    for name, allowed in [('provider', {'deepseek-official'}), ('model', MODELS),
                          ('reasoningEffort', EFFORTS)]:
        value = fields.get(name)
        if value is None and name == 'reasoningEffort':
            continue
        if (not isinstance(value, yaml.ScalarNode) or value.tag != 'tag:yaml.org,2002:str'
                or value.value not in allowed):
            # Never echo a credential mistakenly placed in a routing field.
            raise Invalid('unknown_or_nonliteral_' + name)
        out[name] = value.value
    return out


def _regular_read(home, relative, optional=False):
    path = home / relative
    for parent in [path, *path.parents]:
        try:
            s = parent.lstat()
        except FileNotFoundError:
            if optional and parent == path:
                return None, {'role': relative, 'status': 'ABSENT'}
            raise Invalid('missing_path')
        if stat.S_ISLNK(s.st_mode) or (getattr(s, 'st_file_attributes', 0) & 0x400):
            raise Invalid('link_or_reparse_point')
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
        raise Invalid('not_bounded_regular_file')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise Invalid('file_replaced')
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    if (len(raw) > MAX_BYTES or
            (before.st_size, before.st_mtime_ns, before.st_ino) !=
            (after.st_size, after.st_mtime_ns, after.st_ino)):
        raise Invalid('file_changed')
    return raw, {'role': relative, 'status': 'OBSERVED', 'bytes': len(raw),
                 'sha256': hashlib.sha256(raw).hexdigest()}


def routing_attestation(environ=None):
    """No task-provided paths. Probe the Worker process's explicit DSH_HOME only."""
    env = os.environ if environ is None else environ
    out = {'schema': 'qf_dsh_static_routing_attestation_v1',
           'profile': 'headless', 'profile_basis': 'published_worker_invocation_contract',
           'effective_loaded_model': 'UNKNOWN_NOT_BOOTED', 'model_calls': 0,
           'network_calls': 0, 'credential_reads': 0,
           'credential_availability': 'NOT_TESTED_ENV_ABSENCE_IS_NOT_ABSENCE',
           'default_selection': {'status': 'UNKNOWN'}, 'files': [],
           'scope': 'next_fresh_headless_configuration_not_existing_session_or_provider_execution'}
    raw_home = env.get('DSH_HOME', '')
    if not raw_home:
        out['status'] = 'UNRESOLVED_HOME_NO_USER_PROFILE_GUESS'
        return out
    home = Path(raw_home)
    # A Windows UNC path would access a network share, not local static evidence.
    if not home.is_absolute() or raw_home.startswith(('\\\\', '//')):
        out['status'] = 'NONLOCAL_OR_RELATIVE_HOME_REFUSED'
        return out
    out['home_path_sha256'] = hashlib.sha256(str(home).encode()).hexdigest()
    try:
        raw, identity = _regular_read(home, 'profiles/headless/package.json')
        out['files'].append(identity)
        package = json.loads(raw)
        bundles = package.get('dsh', {}).get('profile', {}).get('bundles')
        known = {'@deepseek-ai/dsh-base', '@deepseek-ai/dsh-headless', '@deepseek-ai/dsh-web-app'}
        if not isinstance(bundles, list) or not bundles or any(b not in known for b in bundles):
            raise Invalid('unproved_profile_composition')
        if len(bundles) != len(set(bundles)):
            raise Invalid('duplicate_bundle')
        out['declared_bundles'] = bundles
        for relative in ('profiles/headless/cordis.patch.yml', 'cordis.patch.yml'):
            _, identity = _regular_read(home, relative, optional=True)
            out['files'].append(identity)
        raw, identity = _regular_read(home, 'settings.yaml', optional=True)
        out['files'].append(identity)
        out['default_selection'] = selection(raw) if raw is not None else {
            'status': 'ABSENT_INHERITANCE_UNRESOLVED'}
        # Recheck the small read set; never silently combine changed generations.
        for previous in out['files']:
            _, current = _regular_read(home, previous['role'], optional=True)
            if current != previous:
                raise Invalid('snapshot_changed')
        out['status'] = 'STATIC_FACTS_OBSERVED_NOT_EFFECTIVE_MODEL_ACCEPTANCE'
        out['unresolved'] = ['launcher_dotenv_overrides_not_read', 'installed_bundle_composition', 'profile_and_home_patch_effect',
                             'settings_plugin_activation', 'per_session_selection',
                             'provider_returned_identity']
    except Exception as exc:
        out['status'] = 'UNKNOWN_FAIL_CLOSED'
        out['default_selection'] = {'status': 'UNKNOWN'}
        out['reason'] = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
    return out
