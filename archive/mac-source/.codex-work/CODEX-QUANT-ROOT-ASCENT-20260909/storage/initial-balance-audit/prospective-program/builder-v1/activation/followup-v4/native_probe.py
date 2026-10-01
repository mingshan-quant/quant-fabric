#!/usr/bin/env python3
"""Isolated native source execution with real v7 files and synthetic node state."""
import argparse
import ast
import copy
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace
from typing import Any
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[5]
INPUTS = HERE/'inputs'
PROGRAM = '11_packages/research_programs/carry-cashflow-development-20260909-v7/program.json'
NATIVE = json.loads((HERE/'INPUT_READBACK.json').read_text())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def module(name, root, extra=None, only=None):
    path = INPUTS/'10_scripts'/(name+'.py')
    pin = next(x['sha256'] for x in NATIVE['files'] if x['path'] == str(path.relative_to(INPUTS)))
    raw = path.read_bytes()
    assert sha(raw) == pin
    tree = ast.parse(raw)
    # No top-level native imports, main bodies or audit writes. Function bodies
    # and native constant expressions stay unchanged in this finite fixture.
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign))
             and not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {'ROOT', 'DEFAULT_ROOT'} for t in n.targets))
             and (only is None or isinstance(n, ast.FunctionDef) and n.name in only)]
    result = ModuleType(name)
    result.__dict__.update(globals(), ROOT=root, DEFAULT_ROOT=root,
                           active_worker_nodes=lambda r: ['local-01'])
    result.__dict__.update(extra or {})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), result.__dict__)
    sys.modules[name] = result
    return result


def fixture(root):
    shutil.copytree(INPUTS/'11_packages', root/'11_packages')
    (root/'09_configs').mkdir()
    (root/'14_ledgers').mkdir()
    program = json.loads((root/PROGRAM).read_text())
    (root/'09_configs/research_programs_v1.json').write_text(json.dumps({
        'schema_version': 'governed_research_program_registry_v1',
        'programs': [{'enabled': True, 'path': PROGRAM, 'sha256': sha((root/PROGRAM).read_bytes())}]}))
    connection = sqlite3.connect(root/'14_ledgers/v8_canonical_core.sqlite3')
    connection.execute('CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_json TEXT)')
    connection.commit(); connection.close()
    controller = module('research_program_controller', root)
    identity = module('research_identity_v7', root)
    gate = module('hypothesis_execution_gate', root, {'attach_research_identity': identity.attach_research_identity})
    worker_source = MISSION/'worker-v108/local_worker_client.py'
    expected = json.loads((root/program['trials'][0]['task_payload_path']).read_text())['params']['require_cashflow_worker_identity']
    assert sha(worker_source.read_bytes()) == expected['source_hash']
    gate.WORKER_SOURCE = worker_source
    gate.active_worker_nodes = lambda: ['local-01']
    artifacts = gate.artifact_rows()
    # This baseline has no fee-lineage dependency. No result/evidence data is
    # supplied or read; only its native source-derived artifact row is used.
    gate.load_or_refresh = lambda: ({'artifacts': artifacts}, {'lineages': []})
    task = controller.build_task(program, {'trial': program['trials'][0],
                     'research_semantic_sha256': controller.digest(program['trials'][0]['research_identity'])}, root)
    preemit = gate.annotate_task(task)
    assert preemit['status'] == 'PASS', preemit
    dispatch = module('worker_dispatch_gate', root)
    ingestion = module('safe_task_ingestion', root, {
        'attach_research_identity': identity.attach_research_identity,
        'classify_task_risk': dispatch.classify_task_risk,
        'evaluate_worker_dispatch': dispatch.evaluate_worker_dispatch,
    })
    ingestion.validate_task_semantics(task)
    budget_owner = module('observer_candidate_bridge', root, only={'trusted_program_capacity_budget'})
    budget = budget_owner.trusted_program_capacity_budget(task and [task])
    capacity = module('capacity_guard', root)
    capacity_result = capacity.current_policy(root, **budget)
    assert capacity_result['admission_allowed'], capacity_result
    return task, expected, controller, dispatch, ingestion, preemit, budget


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail
        super().__init__(detail)


def combined_claim(root, task, expected, scenario):
    observed = datetime.now(timezone.utc)
    node = {'worker_version': 'V'+expected['version'], 'package_hash': expected['package_hash'],
            'runtime_source_hash': expected['source_hash'], 'manifest_identity_hash': expected['manifest_identity_hash'],
            'runtime_instance_id': 'isolated-fixture-generation', 'canonical_authoritative': True,
            'canonical_runtime_observed_at': observed.isoformat(), 'hostname': 'isolated-fixture-host',
            'startup_owner': 'task_scheduler_worker_host', 'capabilities': list(task['required_capabilities']),
            'supported_task_types': [task['task_type']]}
    desired = {'worker_version': expected['version'], 'package_hash': expected['package_hash'],
               'source_hash': expected['source_hash'], 'capabilities': list(task['required_capabilities'])}
    if scenario == '106':
        node.update(worker_version='V1.1.23.106', package_hash='6'*64, runtime_source_hash='6'*64,
                    capabilities=['freqtrade_structured_backtest'])
    elif scenario == 'offline':
        node['canonical_runtime_observed_at'] = (observed-timedelta(minutes=10)).isoformat()
    elif scenario == 'mutated108_source':
        node['runtime_source_hash'] = 'f'*64
    elif scenario == 'mutated108_package':
        node['package_hash'] = 'f'*64
    elif scenario == 'missing_native_cap':
        node['capabilities'] = ['freqtrade_structured_backtest']
    elif scenario == 'desired_and_runtime_changed_after_registration':
        node.update(package_hash='f'*64, runtime_source_hash='e'*64)
        desired.update(package_hash='f'*64, source_hash='e'*64)
    snapshots = {'latest_node_state': {'workers': {'local-01': node}}, 'manifest': desired,
                 'topology': {'active_worker_nodes': ['local-01']}, 'durable': {}, 'intervention': {}}
    dispatch = module('worker_dispatch_gate', root)
    def evaluate(node_id, **kwargs):
        kwargs.pop('root', None)
        return dispatch.evaluate_worker_dispatch(node_id, root=root, snapshots=snapshots,
                                                  observed_at=observed, **kwargs)
    claim_calls = []
    side_effect_calls = []
    pending = copy.deepcopy(task)
    pending['status'] = 'pending'
    def noop(*args, **kwargs):
        return None
    def claim_boundary(task_id, node_id, generation):
        claim_calls.append({'task_id': task_id, 'node_id': node_id, 'generation': generation})
        return {'task': pending, 'claim_id': 'fixture-only-not-a-live-claim', 'lease_token': '',
                'worker_generation': generation, 'lease_expires_at': 'fixture-only'}
    namespace = dict(globals(), Request=object, TaskClaimRequest=object, Depends=lambda value: None,
        auth_required=None, WORKER_NODE_IDS={'local-01'}, PROJECT_ROOT=root,
        MAINTENANCE_TASK_TYPES={'worker_self_update', 'worker_state_reset'},
        evaluate_worker_dispatch=evaluate, classify_task_risk=dispatch.classify_task_risk,
        latest_node_record=lambda node_id: node, current_worker_manifest=lambda: desired,
        current_worker_manifest_identity_hash=lambda: expected['manifest_identity_hash'],
        worker_governance_record=lambda node_id: {'bound_hostname': 'isolated-fixture-host',
                'governance_mode': 'enabled', 'can_claim_task': True},
        v8_project_pending=noop, reconcile_task_states=lambda: [],
        worker_state_info=lambda node_id: {'state_stale': False},
        recover_stale_current_task_if_needed=noop, archive_orphan_worker_state_reset_tasks=lambda *args: [],
        record_worker_identity_governance_transition=noop,
        latest_task_states=lambda: {pending['task_id']: copy.deepcopy(pending)},
        active_asset_hot_lane=lambda: {}, task_protected_hot=lambda *args: False,
        claim_task_atomically=claim_boundary,
        mark_task_need_worker_upgrade=lambda *args: side_effect_calls.append('mark_upgrade'),
        ensure_worker_upgrade_task=lambda *args: side_effect_calls.append('ensure_upgrade'))
    for item in NATIVE['claim_functions']:
        raw = (HERE/'claim-source'/(item['name']+'.py')).read_bytes()
        assert sha(raw) == item['sha256']
        exec(compile(raw, item['name']+'.py', 'exec'), namespace)
    body = SimpleNamespace(node_id='local-01', worker_generation=node['runtime_instance_id'],
                           runtime_source_hash=node['runtime_source_hash'])
    response = namespace['task_claim'](body, object(), {'scope': 'node_bound', 'node_id': 'local-01'})
    return {'scenario': scenario, 'receiver_status': response['status'], 'claim_boundary_reached': bool(claim_calls),
            'blockers': response.get('dispatch_blockers', []), 'message': response.get('message'),
            'recorded_fixture_side_effects': side_effect_calls,
            'frozen_task_worker_identity_unchanged': pending['params']['require_cashflow_worker_identity'] == expected,
            'real_authentication_or_claim_performed': False}


def main():
    with tempfile.TemporaryDirectory(prefix='probe-', dir=HERE) as temporary:
        root = Path(temporary)
        task, expected, controller, dispatch, ingestion, preemit, budget = fixture(root)
        rows = [combined_claim(root, task, expected, case) for case in [
            '106', 'offline', 'mutated108_source', 'mutated108_package', 'missing_native_cap',
            'legitimate108', 'desired_and_runtime_changed_after_registration']]
        result = {'native_actual_v7_preemit': preemit['status'], 'native_nonworker_semantics': 'PASS',
                  'local_native_capacity': 'PASS', 'capacity_budget': budget, 'combined_claim_cases': rows,
                  'program_sha256': sha((root/PROGRAM).read_bytes()), 'hub_writes': 0,
                  'fixture_scope': 'Native gate and receiver function bodies; synthetic authenticated-node context; durable claim and incidental housekeeping replaced by recording boundaries'}
    print(json.dumps(result, indent=2))
    if sys.argv[1:]:
        raise SystemExit('STDOUT_ONLY_PROBE_NO_REGISTRATION')


if __name__ == '__main__':
    main()
