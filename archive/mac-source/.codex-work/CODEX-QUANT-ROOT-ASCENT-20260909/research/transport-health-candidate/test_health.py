"""Actual pinned request/handler/projection/authority bodies; memory-only sinks."""
import ast
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
from types import SimpleNamespace
from typing import Optional
import unittest
import pydantic
import pydantic.v1
from build import BASE, BASE_SHA, HERE, compose

KEY = 'worker_reported_http_health'
SENTINEL = 'SYNTHETIC_SECRET_NEVER_EXPORT'
PROOFS = {}
FUNCTIONS = {'node_heartbeat', 'heartbeat_identity_authority', 'worker_runtime_identity_authority',
    'same_canonical_runtime', 'merge_worker_observation', 'transport_observation',
    'update_latest_node_state', 'write_latest_node_state_file', 'load_latest_node_state_file',
    'build_latest_node_state_from_ledgers', 'normalize_worker_version', 'parse_iso',
    'task_declared_runtime_pin_blockers'}


def stripped(value):
    if isinstance(value, dict):
        return {k: stripped(v) for k, v in value.items() if k != KEY}
    if isinstance(value, list):
        return [stripped(v) for v in value]
    return value


class MemoryFile:
    def __init__(self):
        self.raw = b'{}'

    def open(self, mode):
        stream = io.BytesIO(self.raw)
        stream.fileno = lambda: 42
        return stream

    def read_text(self, **kwargs):
        return self.raw.decode()


class Harness:
    def __init__(self, candidate=True, api=pydantic):
        source = (HERE / 'candidate_main.py').read_bytes() if candidate else BASE.read_bytes()
        build = json.loads((HERE / 'BUILD.json').read_text())
        expected = build['candidate_sha256'] if candidate else BASE_SHA
        assert hashlib.sha256(source).hexdigest() == expected
        names = FUNCTIONS | ({'sanitize_worker_reported_http_health'} if candidate else set())
        tree = ast.parse(source)
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names
            or isinstance(n, ast.ClassDef) and n.name == 'HeartbeatRequest'
            or isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                t.id == 'CANONICAL_FRESHNESS_FIELDS' for t in n.targets)]
        assert {n.name for n in nodes if isinstance(n, ast.FunctionDef)} == names
        for node in nodes:
            if isinstance(node, ast.FunctionDef):
                node.decorator_list = []
        self.now = datetime.now(timezone.utc)
        self.file = MemoryFile()
        self.rows = []
        self.effects = []
        self.desired = {'worker_version': '1.1.23.106', 'package_hash': 'b' * 64, 'source_hash': 'a' * 64}
        noop = lambda *a, **k: None
        ns = {'datetime': datetime, 'timezone': timezone, 'timedelta': timedelta,
            'json': json, 're': re, 'Optional': Optional, 'BaseModel': api.BaseModel, 'Field': api.Field,
            'Request': object, 'Depends': lambda f: None, 'auth_required': None,
            'require_node_auth': lambda auth, node: auth, 'require_secure_bootstrap_transport': noop,
            'HEARTBEATS_LEDGER': 'memory-heartbeats', 'NODES_LEDGER': 'memory-nodes',
            'LATEST_NODE_STATE': self.file, 'LATEST_NODE_STATE_LOCK': MemoryFile(),
            'fcntl': SimpleNamespace(flock=noop, LOCK_EX=1, LOCK_UN=2),
            'append_jsonl': lambda path, row: self.rows.append(deepcopy(row)),
            'read_jsonl': lambda *a, **k: [],
            'read_jsonl_tail': lambda *a, **k: deepcopy(self.rows),
            'active_worker_nodes': lambda: {'local-01'}, 'retired_worker_nodes': lambda: set(),
            'atomic_write_bytes': lambda path, raw: setattr(path, 'raw', raw),
            'stat_key': lambda path: (1, len(self.file.raw)), 'HEARTBEAT_STALE_SECONDS': 180,
            'now_iso': lambda: self.now.isoformat(),
            'current_worker_manifest': lambda: deepcopy(self.desired),
            'current_worker_manifest_identity_hash': lambda: 'c' * 64,
            'record_registration_rejection': lambda *a: self.effects.append('rejection'),
            'renew_worker_task_lease': lambda body: {'renewed': False, 'reason': 'fixture-no-task'},
            'complete_pending_worker_activation': lambda record: [],
            'worker_at_target_package': lambda *a: (True, 'fixture-target-match'),
            'persisted_worker_upgrade_intervention': lambda *a: {},
            'ensure_worker_upgrade_task': lambda *a: self.effects.append('upgrade'),
            'worker_state_info': lambda *a: {'can_claim_task': True, 'state_stale': False},
            'recover_stale_current_task_if_needed': noop,
            'archive_orphan_worker_state_reset_tasks': noop,
            'worker_auth_response': lambda *a: {}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'hash-bound-isolated-api', 'exec'), ns)
        self.ns = ns

    def body(self, health=..., **changes):
        value = {'node_id': 'local-01', 'worker_version': '1.1.23.106',
            'source_hash': 'a' * 64, 'runtime_source_hash': 'a' * 64, 'package_hash': 'b' * 64,
            'manifest_identity_hash': 'c' * 64, 'runtime_instance_id': 'd' * 32,
            'package_identity_status': 'manifest_and_files_proven', 'runtime_pid': 1,
            'process_started_at': self.now.isoformat(), 'startup_owner': 'fixture-owner',
            'capabilities': ['self_update'], 'supported_task_types': ['worker_self_update'],
            'worker_generation': 'd' * 32}
        if health is not ...:
            value['hub_http_health'] = health
        value.update(changes)
        return self.ns['HeartbeatRequest'](**value)

    def heartbeat(self, health=..., **changes):
        body = self.body(health, **changes)
        result = self.ns['node_heartbeat'](body, object(), {'scope': 'node_bound'})
        return result, self.rows[-1], self.ns['load_latest_node_state_file']()['local-01']


def degraded():
    return {'status': 'degraded', 'consecutive_failures': 2, 'api_timeout_sec': 15,
        'last_failure_at': '2026-09-09T16:04:02.551782+00:00',
        'last_failure_path': '/api/task/claim', 'last_failure_type': 'TimeoutError',
        'last_failure': SENTINEL + ' https://user:password@host/?token=secret'}


class Tests(unittest.TestCase):
    def test_pinned_minimal_ast_surface_and_reproducible_build(self):
        before, after = compose()
        self.assertEqual(after, (HERE / 'candidate_main.py').read_text())
        def parts(source):
            return {getattr(n, 'name', ast.dump(n, include_attributes=False)): ast.dump(n, include_attributes=False)
                    for n in ast.parse(source).body}
        old, new = parts(before), parts(after)
        for name in FUNCTIONS - {'node_heartbeat', 'transport_observation'}:
            self.assertEqual(old[name], new[name], name)
        for name in ('task_claim', 'claim_task_atomically', 'worker_update_retry_delay',
                     'worker_claim_gate', 'worker_identity_status'):
            self.assertEqual(old[name], new[name], name)
        mutable = {'HeartbeatRequest', 'node_heartbeat', 'transport_observation',
                   'sanitize_worker_reported_http_health'}
        for node in ast.parse(before).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name not in mutable:
                self.assertEqual(old[node.name], new[node.name], node.name)
        PROOFS['all_other_native_classes_and_functions_ast_identical'] = True

    def test_actual_request_v1_v2_accept_invalid_without_export_or_repr(self):
        for api in (pydantic, pydantic.v1):
            h = Harness(api=api)
            for health in (None, [], SENTINEL, 1, True, float('nan'), {SENTINEL: SENTINEL}, degraded()):
                body = h.body(health)
                dumped = body.model_dump() if hasattr(body, 'model_dump') else body.dict()
                self.assertNotIn('hub_http_health', dumped)
                self.assertNotIn(SENTINEL, repr(body))
                self.assertEqual(h.heartbeat(health)[0]['status'], 'ack')
        PROOFS['pydantic_versions'] = [pydantic.__version__, pydantic.v1.VERSION]

    def test_actual_handler_record_snapshot_and_rebuild_retain_diagnostic(self):
        h = Harness()
        response, record, node = h.heartbeat(degraded())
        expected = record[KEY]
        self.assertEqual(expected['provenance'], 'SELF_REPORTED')
        self.assertEqual(expected['validation_status'], 'VALID')
        self.assertEqual(expected['last_failure_path'], '/api/task/claim')
        self.assertEqual(node[KEY], expected)
        self.assertEqual(node['latest_transport_observation'][KEY], expected)
        self.assertEqual(h.ns['build_latest_node_state_from_ledgers']()['local-01'][KEY], expected)
        self.assertNotIn(SENTINEL, h.file.raw.decode())
        self.assertNotIn('last_failure"', json.dumps(record))
        self.assertEqual(response['status'], 'ack')
        PROOFS['consumer_sample'] = expected

    def test_missing_and_null_legacy_clear_old_diagnostic_without_gate_effect(self):
        for health in (..., None):
            h = Harness()
            h.heartbeat(degraded())
            _, record, node = h.heartbeat(health)
            self.assertEqual(node[KEY]['validation_status'], 'NOT_PROVIDED')
            self.assertEqual(node[KEY]['reported_status'], 'unknown')
            self.assertNotIn('last_failure_path', node[KEY])

    def test_unknown_status_and_authority_overclaims_visible_not_authoritative(self):
        for extra in ({'status': 'HubVerified'}, {'authority': True}, {'provenance': 'HUB_VERIFIED'},
                      {'canonical_authoritative': True}, {'validation_status': 'VALID'},
                      {SENTINEL: {'error': SENTINEL}}, {'status': ['ok']}, {}):
            health = dict(degraded(), **extra)
            if not extra:
                health = {}
            h = Harness()
            result, record, node = h.heartbeat(health)
            self.assertEqual(result['status'], 'ack')
            self.assertEqual(node[KEY]['validation_status'], 'INVALID')
            self.assertEqual(node[KEY]['reported_status'], 'unknown')
            self.assertNotIn(SENTINEL, json.dumps(node))

    def test_numeric_strict_bounded_no_nan_bool_or_coercion(self):
        h = Harness()
        for key in ('consecutive_failures', 'api_timeout_sec'):
            for value in (float('nan'), float('inf'), -1, True, '3', 3.0, {}, [], 10 ** 100):
                result = h.heartbeat(dict(degraded(), **{key: value}))[1][KEY]
                self.assertEqual(result['validation_status'], 'INVALID')
                self.assertIn(key, result['invalid_fields'])
                self.assertNotIn(key, result)
        for count in (1, 1000000):
            self.assertEqual(h.heartbeat(dict(degraded(), consecutive_failures=count))[1][KEY]['validation_status'], 'VALID')
        for timeout in (1, 3600):
            self.assertEqual(h.heartbeat(dict(degraded(), api_timeout_sec=timeout))[1][KEY]['validation_status'], 'VALID')
        self.assertEqual(h.heartbeat(dict(degraded(), api_timeout_sec=3601))[1][KEY]['validation_status'], 'INVALID')

    def test_paths_exact_no_url_query_fragment_encoding_or_secret(self):
        h = Harness()
        for path in ('https://host/api/task/claim', '/api/task/claim?token=' + SENTINEL,
                     '/api/task/claim#' + SENTINEL, '/api/task/%63laim', '/api/task/claim/',
                     '/api/evidence/upload', SENTINEL, {}, ['x'], '/api/task/claim\n'):
            result = h.heartbeat(dict(degraded(), last_failure_path=path))[1][KEY]
            self.assertEqual(result['validation_status'], 'INVALID')
            self.assertNotIn('last_failure_path', result)
        for path in ('/api/node/register', '/api/node/heartbeat', '/api/task/claim', '/api/task/result'):
            self.assertEqual(h.heartbeat(dict(degraded(), last_failure_path=path))[1][KEY]['last_failure_path'], path)
        self.assertEqual(h.heartbeat(dict(degraded(), last_failure_path='/api/node/heartbeat:tls_fallback'))[1][KEY]['last_failure_path'], '/api/node/heartbeat')

    def test_iso_times_bounded_aware_and_normalized_not_freshness_authority(self):
        h = Harness()
        for stamp in ('not-a-time', '2026-09-09T16:00:00', '2026-02-30T00:00:00Z',
                      '2026-09-09T16:00:00.1234567Z', '2026-09-09T16:00:00+99:99',
                      SENTINEL, 'x' * 10000, {}, 3):
            value = h.heartbeat(dict(degraded(), last_failure_at=stamp))[1][KEY]
            self.assertEqual(value['validation_status'], 'INVALID')
            self.assertNotIn('last_failure_at', value)
        _, _, node = h.heartbeat(dict(degraded(), last_failure_at='2099-09-10T00:00:00+08:00'))
        self.assertEqual(node[KEY]['last_failure_at'], '2099-09-09T16:00:00+00:00')
        self.assertEqual(node['canonical_runtime_observed_at'], h.now.isoformat())

    def test_enum_unknown_and_raw_errors_size_nested_and_credentials_stripped(self):
        h = Harness()
        for value in (SENTINEL, 'TimeoutError:' + SENTINEL, {}, ['TimeoutError'], 'CustomWorkerException'):
            health = dict(degraded(), last_failure_type=value)
            result = h.heartbeat(health)[1][KEY]
            self.assertEqual(result['validation_status'], 'INVALID')
            self.assertNotIn('last_failure_type', result)
        for value, expected in ((SENTINEL, 'VALID'), ('x' * 500, 'VALID'), ('x' * 501, 'INVALID'),
                                ({'credential': SENTINEL}, 'INVALID'), (None, 'INVALID')):
            _, record, _ = h.heartbeat(dict(degraded(), last_failure=value))
            self.assertEqual(record[KEY]['validation_status'], expected)
            self.assertNotIn(SENTINEL, json.dumps(record))
        for health in ('x' * 1000000, ['x'] * 100000, {str(i): SENTINEL for i in range(17)},
                       dict(degraded(), last_failure_path='x' * 1000000)):
            result = h.heartbeat(health)[1][KEY]
            self.assertEqual(result['validation_status'], 'INVALID')
            self.assertLess(len(json.dumps(result)), 1024)

    def test_native_initial_unknown_and_recovery_ok_keep_historical_failure(self):
        h = Harness()
        initial = {'status': 'unknown', 'last_success_at': '', 'last_failure_at': '',
            'last_failure_path': '', 'last_failure_type': '', 'last_failure': '',
            'consecutive_failures': 0, 'api_timeout_sec': 15}
        self.assertEqual(h.heartbeat(initial)[1][KEY]['validation_status'], 'VALID')
        health = dict(degraded(), status='ok', consecutive_failures=0,
            last_success_at='2026-09-09T16:05:00Z', last_success_path='/api/node/heartbeat')
        value = h.heartbeat(health)[1][KEY]
        self.assertEqual(value['reported_status'], 'ok')
        self.assertEqual(value['last_failure_path'], '/api/task/claim')
        self.assertEqual(value['provenance'], 'SELF_REPORTED')
        self.assertEqual(h.heartbeat(dict(health, consecutive_failures=2))[1][KEY]['validation_status'], 'INVALID')

    def test_actual_v106_recorders_expose_claim_failure_after_heartbeat_success(self):
        source = HERE.parent.parent / 'independent-cashflow-check/worker107/snapshot/v106_local_worker_client.py'
        raw = source.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), '47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268')
        names = {'_record_hub_http_success', '_record_hub_http_failure'}
        nodes = [n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual({n.name for n in nodes}, names)
        ns = {'now_iso': lambda: '2026-09-09T16:04:02.551782+00:00'}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'pinned-v106-recorders', 'exec'), ns)
        worker = SimpleNamespace(_hub_http_health={'status': 'unknown', 'consecutive_failures': 0})
        ns['_record_hub_http_failure'](worker, '/api/task/claim', TimeoutError(SENTINEL))
        ns['_record_hub_http_success'](worker, '/api/node/heartbeat')
        _, record, node = Harness().heartbeat(worker._hub_http_health)
        self.assertEqual(node[KEY]['validation_status'], 'VALID')
        self.assertEqual(node[KEY]['reported_status'], 'ok')
        self.assertEqual(node[KEY]['last_failure_path'], '/api/task/claim')
        self.assertEqual(node[KEY]['last_failure_type'], 'TimeoutError')
        self.assertEqual(node[KEY]['consecutive_failures'], 0)
        self.assertNotIn(SENTINEL, json.dumps(record))
        PROOFS['actual_v106_claim_failure_retained_after_heartbeat_success'] = True

    def test_same_runtime_nonauthoritative_projection_retains_and_conflict_isolates(self):
        h = Harness()
        _, record, current = h.heartbeat(degraded())
        new = deepcopy(record)
        new[KEY] = h.ns['sanitize_worker_reported_http_health'](None)
        merged = h.ns['merge_worker_observation'](current, new,
            identity_authoritative=False, authority_reason='fixture-capabilities-unproven')
        self.assertEqual(merged[KEY], new[KEY])
        new['runtime_instance_id'] = 'e' * 32
        conflict = h.ns['merge_worker_observation'](current, new,
            identity_authoritative=False, authority_reason='fixture-conflict')
        self.assertEqual(conflict[KEY], current[KEY])
        self.assertEqual(conflict['latest_transport_observation'][KEY], new[KEY])
        self.assertTrue(conflict['identity_conflict'])

    def test_native_authority_handler_outputs_and_effects_match_preimage(self):
        for changes in ({}, {'runtime_source_hash': 'bad'}, {'capabilities': []},
                        {'runtime_instance_id': ''}, {'supported_task_types': []}):
            for health in (..., None, degraded(), {'status': 'HubVerified'}, [SENTINEL]):
                old, new = Harness(False), Harness(True)
                new.now = old.now
                a = old.heartbeat(health, **changes)
                b = new.heartbeat(health, **changes)
                self.assertEqual(stripped(a[0]), stripped(b[0]))
                self.assertEqual(stripped(a[1]), stripped(b[1]))
                self.assertEqual(stripped(a[2]), stripped(b[2]))
                self.assertEqual(old.effects, new.effects)
        PROOFS['authority_ack_lease_activation_and_task_effects_match_preimage'] = True

    def test_actual_claim_pin_helper_unchanged_for_good_bad_and_overclaim_health(self):
        for health in (..., degraded(), {'status': 'HubVerified', 'canonical_authoritative': True}):
            old, new = Harness(False), Harness(True)
            new.now = old.now
            old.heartbeat(health)
            new.heartbeat(health)
            for version in ('1.1.23.106', '1.1.23.108'):
                task = {'params': {'require_cashflow_worker_identity': {
                    'version': version, 'package_hash': 'b' * 64,
                    'source_hash': 'a' * 64, 'manifest_identity_hash': 'c' * 64}}}
                for generation in ('d' * 32, 'e' * 32):
                    a = old.ns['task_declared_runtime_pin_blockers'](task, 'local-01', generation)
                    b = new.ns['task_declared_runtime_pin_blockers'](task, 'local-01', generation)
                    self.assertEqual(a, b)
                    if version.endswith('108'):
                        self.assertIn('task_declared_runtime_version_mismatch', b)
        PROOFS['actual_claim_pin_helper_same_decisions'] = True


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    build = json.loads((HERE / 'BUILD.json').read_text())
    print(json.dumps({'observed_at': datetime.now(timezone.utc).isoformat(), 'passed': result.wasSuccessful(),
        'tests_run': result.testsRun, 'preimage_sha256': BASE_SHA,
        'candidate_sha256': build['candidate_sha256'], 'patch_sha256': build['patch_sha256'],
        'test_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'proofs': PROOFS, 'network_calls': 0, 'filesystem_write_calls': 0,
        'live_claim_or_deployment': False, 'native_bodies': sorted(FUNCTIONS),
        'test_log': stream.getvalue()}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
