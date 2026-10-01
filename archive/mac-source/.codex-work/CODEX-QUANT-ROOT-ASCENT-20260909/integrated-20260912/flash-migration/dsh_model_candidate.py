"""Pure, byte-preserving DSH settings candidate for a formal Worker consumer.

Does not find Windows homes, execute DSH, publish packages, write active settings,
read credentials, or create tasks. Requires an attested official profile first.
"""
import hashlib
import json

import yaml

from flash_migration import OLD, TARGET, Refused, node_at


def settings_candidate(raw, attestation):
    required = ('producing_node', 'worker_package_sha256', 'dsh_version', 'profile',
                'settings_sha256', 'composition_sha256', 'composition_default_model',
                'composition_default_provider')
    if any(not attestation.get(k) for k in required):
        raise Refused('formal Worker profile attestation required')
    if attestation['producing_node'] != 'local-01' or attestation['profile'] != 'headless':
        raise Refused('wrong consumer scope')
    for field in ('worker_package_sha256', 'settings_sha256', 'composition_sha256'):
        if len(attestation[field]) != 64 or any(c not in '0123456789abcdef' for c in attestation[field]):
            raise Refused('invalid artifact digest')
    if hashlib.sha256(raw).hexdigest() != attestation['settings_sha256']:
        raise Refused('Worker settings changed after attestation')
    if attestation.get('active_frozen_model_calls') != 0:
        raise Refused('frozen model call in flight')
    text = raw.decode('utf-8')
    doc = yaml.safe_load(text) or {}
    if not isinstance(doc, dict):
        raise Refused('unsupported DSH settings root')
    selected = doc.get('agent-default-model')
    if selected is None:
        if attestation['composition_default_model'] != TARGET or attestation['composition_default_provider'] != 'deepseek-official':
            raise Refused('missing settings selector and unproved Flash composition default')
        return raw, {'action': 'KEEP_INHERITED_FLASH', 'requested_model': TARGET}
    if not isinstance(selected, dict) or selected.get('provider') != 'deepseek-official':
        raise Refused('not the existing official DeepSeek provider')
    old = selected.get('model')
    if old == TARGET:
        return raw, {'action': 'KEEP_CURRENT', 'requested_model': TARGET}
    if old not in OLD:
        raise Refused('unrecognized model selection; no broad provider replacement')
    tree = yaml.compose(text)
    node = node_at(tree, ('agent-default-model', 'model'))
    if not isinstance(node, yaml.ScalarNode) or node.value != old:
        raise Refused('model selector is not a plain scalar')
    text = text[:node.start_mark.index] + json.dumps(TARGET) + text[node.end_mark.index:]
    out = text.encode('utf-8')
    after = yaml.safe_load(out)
    doc['agent-default-model']['model'] = TARGET
    if after != doc:
        raise Refused('settings changed beyond model selector')
    return out, {'action': 'CANDIDATE_ONLY', 'before_model': old, 'requested_model': TARGET,
                 'before_sha256': hashlib.sha256(raw).hexdigest(), 'after_sha256': hashlib.sha256(out).hexdigest(),
                 'formal_worker_package_sha256': attestation['worker_package_sha256'],
                 'does_not_change_existing_session_selection': True}
