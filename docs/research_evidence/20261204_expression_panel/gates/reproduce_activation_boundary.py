#!/usr/bin/env python3
"""Offline frozen-source probe. Fake vendor only; no credentials, network or live paths.

This exercises real WireJournal and real protected marker reads. Environment
selection and venue order-id syntax are explicit fixture stubs; it is not a
worker/Root end-to-end test or proof of full PR correctness.
"""
import argparse
import ast
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
from types import ModuleType

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root', type=Path, default=BASE / 'newhead')
parser.add_argument('--manifest', type=Path, default=BASE / 'NEWHEAD_MANIFEST.json',
                    help='Explicit frozen source manifest; never rewrite pins to pass a probe')
args = parser.parse_args()
root = args.source_root.resolve()
manifest = json.loads(args.manifest.read_text())
pins = {f['path']: f['blob_sha'] for f in manifest['files']}

def source(path):
    raw = (root / path).read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    assert actual == pins[path], (path, actual, pins[path])
    return ast.parse(raw, filename=str(root / path))

def selected(path, names, namespace):
    tree = source(path)
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, 'exec'), namespace)

client = ModuleType('executor.account_native_client')
client.__dict__.update(dict(Path=Path, os=os, stat=stat, json=json,
                           MAX_MESSAGE_BYTES=16384, Blocked=ValueError))
selected('executor/account_native_client.py',
         ['need', 'read_fixed_bytes', 'read_fixed', '_protected_document', 'net_activation_enabled'],
         client.__dict__)
sys.modules['executor'] = ModuleType('executor')
sys.modules[client.__name__] = client
daily = ModuleType('executor.daily_probe_ctl')
daily.utc = lambda value: datetime.fromisoformat(value.replace('Z', '+00:00'))
sys.modules[daily.__name__] = daily
env = ModuleType('executor.execution_environment')
env.entry_deadline = lambda binding: datetime.max.replace(tzinfo=timezone.utc)
sys.modules[env.__name__] = env
ns = dict(contextmanager=contextmanager, ContextVar=ContextVar, datetime=datetime,
          timezone=timezone, Decimal=Decimal, InvalidOperation=InvalidOperation,
          hashlib=hashlib, json=json, re=re, Path=Path, sqlite3=sqlite3,
          environment=lambda binding: binding['mode'],
          order_id_valid=lambda value, mode: bool(re.fullmatch(r'[0-9]+', value)))
selected('executor/live_orders_v1.py',
         ['WireError', 'WireNotFound', 'WireRejected', 'encoded', 'amount',
          'target_trade_identity', 'WireJournal'], ns)

BIND = dict(mode='LIVE', run_id='live-' + 'a' * 32, package_sha256='b' * 64,
            account_gate_scope=dict(source_commit='c' * 40))
SEED = dict(kind='ENTRY', pair='ETH/USDT:USDT', signal_at='2026-12-03T18:00:00Z')

def write(path, value):
    path.write_text(json.dumps(value))
    path.chmod(0o600)

def scenario(which):
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        database = folder / 'worker.sqlite3'
        database.touch()
        control = folder / 'entry_gate.json'
        marker = folder / 'live_rule_net_activation.json'
        activation = dict(schema_version=1, run_id=BIND['run_id'], package_sha256=BIND['package_sha256'],
                          source_commit=BIND['account_gate_scope']['source_commit'])
        write(control, {})
        write(folder / 'owner_live_switch.json', dict(enabled=True, run_id=BIND['run_id'],
              source_commit=BIND['account_gate_scope']['source_commit']))

        class FakeVendor:
            options = {}
            calls = 0
            marker_seen_at_create = False
            def milliseconds(self): return 1796320800000
            def create_order(self, symbol, kind, side, quantity, price, params):
                self.calls += 1
                self.marker_seen_at_create = marker.exists()
                return dict(id='1', clientOrderId=params['newClientOrderId'], symbol=symbol,
                            side=side, amount=quantity)

        api = FakeVendor()
        journal = ns['WireJournal'](database, BIND, api, control_path=control)
        if which == 'marker_before_last_read':
            write(marker, activation)
        if which == 'marker_after_last_read':
            actual_read = journal.entry_allowed
            def inject_after_read():
                result = actual_read()
                assert result is True
                write(marker, activation)
                return result
            journal.entry_allowed = inject_after_read
        rejected = None
        with journal.operation('qf-offline-fixture', SEED):
            try:
                journal.create_once(SEED['pair'], 'limit', 'buy', .01, 2000)
                journal.create_once(SEED['pair'], 'limit', 'buy', .01, 2000)
            except ns['WireRejected'] as error:
                rejected = str(error)
        with sqlite3.connect(database) as connection:
            state, = connection.execute('SELECT state FROM live_wire_v1').fetchone()
        return dict(vendor_calls=api.calls, marker_seen_at_create=api.marker_seen_at_create,
                    state=state, rejected=rejected,
                    state_matches_root_unresolved_wire_set=state in ('PREPARED','SUBMITTING','UNKNOWN','RETURNED'))

out = {which: scenario(which) for which in
       ('marker_before_last_read', 'ordinary_replay', 'marker_after_last_read')}
assert out['marker_before_last_read']['vendor_calls'] == 0
assert out['ordinary_replay']['vendor_calls'] == 1
assert out['marker_after_last_read']['vendor_calls'] == 1
assert out['marker_after_last_read']['marker_seen_at_create'] is True
print(json.dumps(dict(scope='FROZEN_SOURCE_FAKE_VENDOR_NOT_FIELD_OR_END_TO_END',
                     source_commit=manifest['commit'], results=out), indent=2))
