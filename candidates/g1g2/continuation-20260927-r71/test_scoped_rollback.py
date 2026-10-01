"""Restore only publication source in an inert tree, never production state."""
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parent
CHANGED = (
    'observer_candidate_bridge.py',
    'google_oauth_loopback_receiver.py',
    'qf_knowledge_publication/consumer.py',
)


def denied(*args, **kwargs):
    raise AssertionError('external operation forbidden in rollback fixture')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory(prefix='r71-rollback-') as tmp:
    tree = Path(tmp) / 'scripts'
    shutil.copytree(BASE / 'candidate', tree, ignore=shutil.ignore_patterns('__pycache__'))
    before = {p: digest(tree / p) for p in CHANGED}
    for name in CHANGED:
        shutil.copy2(BASE / 'hub-source/10_scripts' / name, tree / name)
        assert digest(tree / name) == digest(BASE / 'hub-source/10_scripts' / name)
        assert digest(tree / name) != before[name]
    (tree / 'qf_knowledge_publication/runtime.py').unlink()
    sys.path.insert(0, str(tree))
    state = Path(tmp).resolve() / 'state'
    state.mkdir()
    with patch.object(socket.socket, 'connect', denied), patch.object(socket, 'getaddrinfo', denied):
        consumer = importlib.import_module('qf_knowledge_publication.consumer')
        api = Mock()
        docs = [{'drive_file_id': '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'}]
        with patch.object(consumer, 'load_projection', return_value=({'revision': 7}, docs)), \
             patch.object(consumer.publisher, 'authenticated_preflight'), \
             patch.object(consumer.publisher, 'publish_projection', return_value={'documents': [{'outcome': 'DEDUP_NOOP'}]}), \
             patch.object(consumer, '_issuance_key', return_value='fixture'), \
             patch.object(consumer, '_credential_age_days', return_value=0), \
             patch.object(consumer, '_send_notice', denied):
            one = consumer.tick(state, now=1000, generation=lambda: [1, 2, 3], api_factory=api, allow_send=False)
            two = consumer.tick(state, now=1100, generation=lambda: [1, 2, 3], api_factory=api, allow_send=False)
            assert one['status'] == two['status'] == 'VERIFIED'
            assert two['published'] is False and two['revision'] == 7
            saved = json.loads((state / 'consumer-state.json').read_text())
            assert saved['readback_verified'] is True
    print(json.dumps({'scope': 'isolated_source_restore_and_prior_consumer_behavior',
                      'restored_hashes': {p: digest(tree / p) for p in CHANGED},
                      'new_module_removed': True, 'prior_consumer_tick_and_replay': 'PASS',
                      'production_changed': False, 'real_network_or_message': False,
                      'restores_current_publication_fix': False}))
