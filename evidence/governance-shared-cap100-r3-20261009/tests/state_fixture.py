"""Synthetic private state and fake HTTP requests only; no SDK/business sessions."""
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import task_authority as a
from task_ledger import Ledger
import shared_peak_send as g
import native_governance_shared as entry

def put(directory, name, v, raw=False):
    b = v if raw else (json.dumps(v, allow_nan=False) + '\n').encode()
    p = directory / name
    p.write_bytes(b)
    p.chmod(384)
    return {'file': name, 'sha256': hashlib.sha256(b).hexdigest()}

def attempt_reserve(path, r, stage, q):
    try:
        Ledger(Path(path), r).reserve_session(stage, '1' * 64, 'synthetic-process')
        q.put('RESERVED')
    except ValueError:
        q.put('HELD')

class Fixture(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.d = Path(self.temp.name)
        self.d.chmod(448)
        self.owner = b'SYNTHETIC_SOURCE_NOT_OWNER_ACCEPTANCE\n'
        self.patches = [patch.object(a, 'OWNER_SHA', hashlib.sha256(self.owner).hexdigest()), patch.object(a, 'OWNER_BYTES', len(self.owner)), patch.object(a, 'STATE', self.d), patch.object(g, 'STATE', self.d)]
        for p in self.patches:
            p.start()
        now = datetime.now(timezone.utc)
        owner = put(self.d, 'owner.fixture', self.owner, True)
        account = put(self.d, 'account.fixture', {'is_available': True, 'balance_infos': [{'currency': 'CNY', 'total_balance': '85.88'}]})
        proof = put(self.d, 'qualification.fixture', {'synthetic': True, 'acceptance': False})
        self.v = {'schema': 'qf_complete_task_budget_registration_v1', 'complete_task_id': a.COMPLETE_TASK, 'receiver_task_id': a.RECEIVER, 'owner': owner, 'account': account, 'account_observed_utc': (now - timedelta(seconds=30)).isoformat(), 'resource_ceiling_micro_cny': 100000000, 'deadline_utc': (now + timedelta(hours=1)).isoformat(), 'recorded_utc': now.isoformat(), 'opening_risks': [], 'historical_unknown_refs': [proof], 'all_task_cost_channels_bound': True, 'coverage_evidence': proof, 'governance_source_qualification': proof, 'resource_binding': proof}
        self.save()
        self.r = a.registration(self.d)
        self.l = Ledger(self.d, self.r)
        self.l.initialize()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def save(self):
        put(self.d, 'task-budget-registration.json', self.v)

    def reserve(self, stage='governance'):
        return self.l.reserve_session(stage, '1' * 64, 'synthetic-test')

    def guard(self):
        request = b'SYNTHETIC tool-free receiving decision only'
        put(self.d, 'HERMES_GOVERNANCE_REQUEST.md', request, True)
        b = {'schema': 'main_governance_qualification_shared_cap100_v1', 'authorization_scope': 'CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY', 'receiver_task_id': a.RECEIVER, 'currency': 'CNY', 'provider': 'deepseek', 'model': 'deepseek-flash', 'main_verdict': 'VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE', 'automatic_retry': False, 'auto_recovery': 0, 'concurrency': 1, 'request_sha256': hashlib.sha256(request).hexdigest(), 'registration_sha256': self.r['raw_sha256'], 'runtime': self.v['governance_source_qualification'], 'resource_binding': self.v['resource_binding'], 'final_wire_sha256': None}
        raw = (json.dumps(b) + '\n').encode()
        put(self.d, 'qualification-cap100.json', raw, True)
        guard = g.BudgetGuard(self.d, request, raw)
        guard.policy_check = lambda: True
        return guard

    def wire_request(self, guard, **changes):
        import httpx
        body = {'model': 'deepseek-flash', 'messages': [{'role': 'system', 'content': 'synthetic system'}, {'role': 'user', 'content': guard.expected_user}], 'max_tokens': 8192, 'tools': [], 'stream': False}
        body.update(changes)
        return httpx.Request('POST', 'https://api.deepseek.com/chat/completions', content=json.dumps(body).encode(), extensions={'timeout': {'connect': 30, 'read': 420, 'write': 420, 'pool': 30}})
