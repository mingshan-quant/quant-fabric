"""Offline tests: no task creation, transport, semantic stats parser or engine."""
import base64
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
WORKER = C / 'worker-publication/targets/v130/stage-v130'
sys.path[:0] = [str(HERE / 'candidate'), str(WORKER)]
import qf_normal_run_source_recovery as H
import qf_native_execution_artifact as NATIVE
import qf_research_cashflow as CASH
DENIED = []


def boundary(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system'}:
        DENIED.append(event)
        raise RuntimeError('external_action_denied')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        p = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1], args[2]
        write = (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if (write and not p.is_relative_to(HERE)) or str(p).startswith('/opt/quant-fabric'):
            DENIED.append(str(p))
            raise RuntimeError('filesystem_scope')


sys.addaudithook(boundary)


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


class SourceRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix='fixture-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.results, self.evidence = self.root / 'results', self.root / 'evidence'
        self.evidence.mkdir()
        self.tid, self.strategy = 'fixture-normal-task', 'FixtureStrategy'
        self.run = self.results / 'quant_fabric_structured' / self.tid
        self.run.mkdir(parents=True)
        self.basename = 'backtest-result-2026-09-20_05-26-30.zip'
        self.export = self.run / self.basename
        self.strategy_bytes = b'class FixtureStrategy: pass\n'
        self.stats = b'{"deliberately malformed semantic source":'
        self.params = {'research_only': True, 'candidate_stage': 'discovery', 'live_forbidden': True,
            'dry_run_forbidden': True, 'require_trade_cashflows': True, 'require_native_execution_contract_v1': True,
            'cashflow_evidence_contract': {'evidence_class': 'development', 'fee': 0.0005},
            'strategy_class': self.strategy, 'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'timerange': '20250601-20260712',
            'strategy_artifact_sha256': H.sha(self.strategy_bytes), 'strategy_contract_sha256': 'a' * 64,
            'execution_contract_sha256': 'b' * 64,
            'research_input_artifact': {'source_mode': 'hub_prepared_offline', 'manifest_sha256': 'c' * 64,
                'bundle_sha256': 'd' * 64, 'research_identity': {'frozen': True}},
            'deterministic_validator_metadata': {'bundle_sha256': 'e' * 64,
                'execution_contract_sha256': 'b' * 64, 'freqtrade_version_expected': '2026.8'}}
        self.task = {'task_id': self.tid, 'task_type': 'freqtrade_min_backtest', 'target_node': 'local-01',
                     'params': self.params, 'require_worker_version': '1.1.23.130', 'required_capabilities': ['fixture-cap']}
        self.audit = {'schema_version': 'freqtrade_offline_metadata_runtime_audit_v1', 'status': 'installed',
            'bundle_sha256': 'e' * 64, 'contract_sha256': 'b' * 64,
            'network_block': 'ccxt_sync_and_async_fetch_for_binanceusdm', 'freqtrade_version': '2026.8',
            'installed_at': '2026-09-20T05:26:22.860754Z'}
        seed = '\x00'.join((str(self.run), 'e' * 64, 'b' * 64))
        self.audit_path = self.results / '.qf_meta' / H.sha(seed.encode())[:24] / 'runtime_audit.json'
        self.audit_path.parent.mkdir(parents=True)
        self.audit_path.write_bytes(raw(self.audit))
        self.meta = {self.strategy: {'run_id': 'f' * 40, 'timeframe': '1h',
                                    'backtest_start_time': H.stamp('2026-09-20T05:26:25Z')}}
        self.export.with_suffix('.meta.json').write_bytes(raw(self.meta))
        self.write_zip()
        self.evpath = self.evidence / 'freqtrade_min_backtest_local-01_20260920T052632Z.json'
        self.body = {'task_id': self.tid, 'task_type': 'freqtrade_min_backtest', 'node_id': 'local-01',
            'result_status': 'partial', 'external_fetch_allowed': False, 'strategy_class': self.strategy,
            'pair': self.params['pair'], 'timeframe': '1h', 'timerange': self.params['timerange'],
            'evidence_file': 'C:\\quant-fabric\\workers\\local-01\\evidence\\' + self.evpath.name,
            'backtest_results_dir': 'C:\\results\\quant_fabric_structured\\' + self.tid,
            'backtest_result_file': 'C:\\results\\quant_fabric_structured\\' + self.tid + '\\' + self.basename,
            'backtest_command': {'command': 'python backtesting --export trades', 'returncode': 0,
                'timeout': False, 'started_at': '2026-09-20T05:26:22.050860Z',
                'finished_at': '2026-09-20T05:26:31.042035Z'},
            'research_input_artifact': dict(self.params['research_input_artifact'], ok=True),
            'deterministic_validator_metadata': {'runtime_audit_valid': True, 'runtime_audit': self.audit},
            'parse_error': 'native_export_parse_failed', 'numeric_test': 0.0005}
        self.request = {'schema_version': H.SCHEMA, 'operation': 'recover', 'original_task': self.task,
            'original_task_sha256': H.digest(self.task),
            'original_claim': {'task_id': self.tid, 'claim_id': 'original-claim', 'worker_generation': 'original-generation',
                'claimed_at': '2026-09-20T05:26:14Z', 'commit_seq': 10, 'commit_sha256': '1' * 64},
            'hub_evidence': {'evidence_id': 'evidence:fixture', 'sha256': '', 'commit_seq': 11,
                             'received_at': '2026-09-20T05:26:37Z'},
            'hub_result': {'result_id': 'result:fixture', 'commit_sha256': '2' * 64, 'commit_seq': 12,
                           'received_at': '2026-09-20T05:26:44Z', 'status': 'partial'}}
        self.bind()

    def write_zip(self):
        with zipfile.ZipFile(self.export, 'w') as z:
            z.writestr(self.export.stem + '.json', self.stats)
            z.writestr(self.export.stem + '_' + self.strategy + '.py', self.strategy_bytes)
            z.writestr(self.export.stem + '_config.json', b'UNREAD_CONFIG_SECRET_SENTINEL')

    def bind(self, *, annotations=True):
        body = raw(self.body)
        self.request['original_evidence_base64'] = base64.b64encode(body).decode()
        self.request['hub_evidence']['sha256'] = H.sha(body)
        local = dict(self.body)
        if annotations:
            local.update(evidence_upload={'status': 'stored'}, evidence_id='local-ack-id')
        self.evpath.write_bytes(raw(local))

    def execute(self, request=None, claim=None):
        request = request or self.request
        claim = claim or {'task_id': H.maintenance_task_id(request), 'claim_id': 'maintenance-claim',
                          'worker_generation': 'maintenance-generation'}
        return H.recover_sources(request, node_id='local-01', maintenance_claim=claim,
                                 results_root=self.results, evidence_root=self.evidence)

    def test_one_step_source_only_even_invalid_stats_without_task_history(self):
        before = {str(p): H.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        with patch.object(CASH, 'load_export_bytes', side_effect=AssertionError('semantic parser forbidden')), \
                patch.object(NATIVE, 'load_export_bytes', side_effect=AssertionError('semantic parser forbidden')):
            receipt, capsule = self.execute()
        source, parts = NATIVE.read_capsule(capsule)
        self.assertEqual(parts['stats.json'], self.stats)
        self.assertEqual(set(parts), {'stats.json', 'export_metadata.json', 'strategy.py', 'runtime_audit.json'})
        self.assertNotIn(b'UNREAD_CONFIG_SECRET_SENTINEL', b''.join(parts.values()))
        self.assertFalse(receipt['semantic_parse_performed'])
        self.assertFalse(receipt['economic_rerun'])
        self.assertFalse(receipt['engine_started'])
        self.assertEqual(receipt['execution_window_seconds'], [1789881982, 1789881992])
        self.assertEqual(before, {str(p): H.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()})
        self.assertNotIn('local_task_record', receipt['source_pins'])

    def test_only_two_ack_annotations_are_ignored_on_both_sides(self):
        self.body.update(evidence_upload={'a': 'old'}, evidence_id='old-id')
        self.bind()
        receipt, capsule = self.execute()
        self.assertNotEqual(receipt['source_pins']['hub_evidence'], receipt['source_pins']['local_evidence'])
        self.assertIsInstance(capsule, bytes)

    def test_any_other_local_addition_deletion_or_change_rejected(self):
        for mutate in (lambda v: v.update(extra=1), lambda v: v.pop('parse_error'),
                       lambda v: v.update(numeric_test=0.001), lambda v: v.update(external_fetch_allowed=0)):
            self.bind()
            value = json.loads(self.evpath.read_bytes()); mutate(value); self.evpath.write_bytes(raw(value))
            with self.subTest(mutation=mutate), self.assertRaisesRegex(ValueError, 'local_evidence_vs_received'):
                self.execute()

    def test_wrong_hub_hash_and_bad_or_oversized_base64_rejected(self):
        for change in ({'original_evidence_base64': '!not-base64!'},
                       {'original_evidence_base64': 'A' * (3 * 1024 * 1024)},
                       {'hub_evidence': dict(self.request['hub_evidence'], sha256='0' * 64)}):
            req = dict(self.request, **change)
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                self.execute(req)

    def test_full_task_params_digest_is_bound(self):
        req = copy.deepcopy(self.request); req['original_task']['params']['numeric'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'original_task_hash'):
            self.execute(req)

    def test_engine_not_completed_never_retrieves_sources(self):
        for patch in ({'returncode': 1}, {'returncode': False}, {'timeout': True},
                      {'preflight_blocked': True}, {'command': 'not_executed input_preflight_blocked'}):
            old = self.body['backtest_command']
            self.body['backtest_command'] = dict(old, **patch); self.bind()
            with self.subTest(patch=patch), self.assertRaisesRegex(ValueError, 'actual_engine_completed_required'):
                self.execute()
            self.body['backtest_command'] = old

    def test_original_command_window_is_not_replaced_by_maintenance_time(self):
        req = copy.deepcopy(self.request)
        req['original_claim']['claimed_at'] = '2026-09-20T05:26:30Z'
        with self.assertRaisesRegex(ValueError, 'original_command_window'):
            self.execute(req)
        req = copy.deepcopy(self.request); req['hub_evidence']['received_at'] = '2026-09-20T05:26:28Z'
        with self.assertRaisesRegex(ValueError, 'original_command_window'):
            self.execute(req)

    def test_wrong_evidence_filename_or_original_run_directory_rejected(self):
        for key, value in [('evidence_file', 'C:\\other\\config.json'),
                           ('backtest_result_file', 'C:\\results\\quant_fabric_structured\\foreign\\' + self.basename),
                           ('backtest_result_file', 'C:\\results\\quant_fabric_structured\\' + self.tid + '\\arbitrary.zip')]:
            old = self.body[key]; self.body[key] = value; self.bind()
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.execute()
            self.body[key] = old

    def test_missing_local_original_fails_without_fabrication(self):
        self.evpath.unlink()
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.evpath.exists())

    def test_symlink_export_rejected(self):
        original = self.export.read_bytes()
        self.export.unlink()
        target = self.root / 'other.zip'; target.write_bytes(original)
        self.export.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'link_forbidden'):
            self.execute()

    def test_native_metadata_and_offline_audit_window_are_bound(self):
        self.meta[self.strategy]['backtest_start_time'] -= 100
        self.export.with_suffix('.meta.json').write_bytes(raw(self.meta))
        with self.assertRaisesRegex(ValueError, 'native_metadata_command_window'):
            self.execute()
        self.meta[self.strategy]['backtest_start_time'] += 100
        self.export.with_suffix('.meta.json').write_bytes(raw(self.meta))
        altered = dict(self.audit, installed_at='2026-09-20T05:27:00Z')
        self.audit_path.write_bytes(raw(altered))
        with self.assertRaisesRegex(ValueError, 'offline_audit_original_window'):
            self.execute()

    def test_wrong_input_or_strategy_binding_rejected(self):
        self.body['research_input_artifact']['bundle_sha256'] = '0' * 64; self.bind()
        with self.assertRaisesRegex(ValueError, 'original_input_evidence'):
            self.execute()
        self.body['research_input_artifact']['bundle_sha256'] = 'd' * 64; self.bind()
        self.strategy_bytes += b'# changed'
        self.write_zip()
        with self.assertRaisesRegex(ValueError, 'embedded_strategy_hash'):
            self.execute()

    def test_distinct_current_claim_and_digest_task_id_required(self):
        for claim in ({'task_id': self.tid, 'claim_id': 'new', 'worker_generation': 'new'},
                      {'task_id': H.maintenance_task_id(self.request), 'claim_id': 'original-claim', 'worker_generation': 'new'},
                      {'task_id': 'arbitrary-retry', 'claim_id': 'new', 'worker_generation': 'new'}):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, 'distinct_maintenance_claim'):
                self.execute(claim=claim)

    def test_optional_inventory_pin_drift_and_match(self):
        inventory_request = dict(self.request, operation='inventory')
        inventory, none = self.execute(inventory_request)
        self.assertIsNone(none)
        recovered = dict(self.request, source_pins=inventory['source_pins'],
                         inventory_reference={'task_id': H.maintenance_task_id(inventory_request),
                                              'claim_id': 'inventory-claim', 'evidence_id': 'evidence:inventory', 'sha256': '9' * 64})
        receipt, capsule = self.execute(recovered)
        self.assertEqual(receipt['original_binding_sha256'], inventory['original_binding_sha256'])
        self.stats = b'changed source still malformed'; self.write_zip()
        with self.assertRaisesRegex(ValueError, 'inventory_pin_drift'):
            self.execute(recovered)

    def test_historical_v1_and_caller_path_fields_refused(self):
        for change in ({'schema_version': 'original_export_recovery_request_v1'}, {'export_path': '/arbitrary'}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'closed_request_schema'):
                self.execute(dict(self.request, **change))

    def test_no_lease_token_params_config_or_raw_source_returned(self):
        receipt, _ = self.execute()
        serialized = raw(receipt)
        for forbidden in (b'lease_token', b'original_params', b'original_evidence_base64', b'UNREAD_CONFIG_SECRET_SENTINEL'):
            self.assertNotIn(forbidden, serialized)
        self.assertFalse(receipt['independent_acceptance'])
        self.assertEqual(receipt['maintenance_claim']['claim_id'], 'maintenance-claim')

    def test_duplicate_json_refused(self):
        with self.assertRaises(ValueError):
            H.object_bytes(b'{"task_id":"a","task_id":"b"}')

    def test_actual_main_custody_projection_and_exact_hub_raw_pin(self):
        n = C / 'resume-governance-r9'
        custody = json.loads((n / 'native-recovery-original-custody.json').read_bytes())
        rows = custody['rows']
        claimed = next(r['body'] for r in rows if r['ledger'].endswith('/tasks.jsonl')
                       and r['body']['status'] == 'claimed')
        evidence = next(r['body'] for r in rows if r['ledger'].endswith('/evidence_index.jsonl')
                        and r['body'].get('evidence_type') == 'freqtrade_min_backtest')
        result = next(r['body'] for r in rows if r['ledger'].endswith('/results.jsonl'))
        actual_raw = (HERE / 'original-hub-raw.json').read_bytes()
        self.assertEqual(H.sha(actual_raw), evidence['content_sha256'])
        projected = H.projection(claimed)
        req = {'schema_version': H.SCHEMA, 'operation': 'recover',
               'original_task': projected, 'original_task_sha256': H.digest(projected),
               'original_claim': {**{k: claimed[k] for k in H.CLAIM_FIELDS},
                   'claimed_at': claimed['claimed_at'], 'commit_seq': claimed['_v8_commit_seq'],
                   'commit_sha256': claimed['_v8_commit_sha256']},
               'hub_evidence': {'evidence_id': evidence['evidence_id'], 'sha256': evidence['content_sha256'],
                   'commit_seq': evidence['_v8_commit_seq'], 'received_at': evidence['timestamp']},
               'hub_result': {'result_id': result['result_id'], 'commit_sha256': result['_v8_commit_sha256'],
                   'commit_seq': result['_v8_commit_seq'], 'received_at': result['timestamp'], 'status': result['status']},
               'original_evidence_base64': base64.b64encode(actual_raw).decode()}
        task, claim, params = H.validate_request(req, 'local-01')
        self.assertEqual(claim['commit_seq'], 4367)
        self.assertEqual(req['hub_evidence']['commit_seq'], 4368)
        self.assertEqual(req['hub_result']['commit_seq'], 4369)
        self.assertNotIn('lease_token', task)


if __name__ == '__main__':
    paths = [Path(__file__), Path(H.__file__), Path(NATIVE.__file__), Path(CASH.__file__),
             WORKER / 'qf_native_execution_contract.py', WORKER / 'qf_original_export_recovery.py',
             C / 'resume-governance-r9/knowledge-publication/publish_r9_knowledge.py',
             C / 'resume-governance-r9/native-recovery-original-custody.json',
             C / 'resume-governance-r9/first-economic-raw.json', HERE / 'original-hub-raw.json']
    pins = {str(p): H.sha(p.read_bytes()) for p in paths}
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SourceRecoveryTests))
    record = {'scope': 'LOCAL_SYNTHETIC_SOURCE_RECOVERY_HELPER_NOT_PRODUCTION_OR_ACCEPTANCE',
        'passed': result.wasSuccessful(), 'tests': result.testsRun, 'failures': len(result.failures),
        'errors': len(result.errors), 'skipped': len(result.skipped), 'optimize': sys.flags.optimize,
        'source_hashes': pins, 'source_drift': [str(p) for p in paths if H.sha(p.read_bytes()) != pins[str(p)]],
        'denied_boundary_attempts': DENIED, 'production_writes': 0, 'tasks_created_or_dispatched': 0,
        'model_calls': 0, 'engine_calls': 0, 'network_calls': 0, 'strict_stats_parse_calls': 0,
        'log': output.getvalue()}
    path = HERE / 'test-runs' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-O' + str(sys.flags.optimize) + '.json')
    path.parent.mkdir(exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw(record))
    print(output.getvalue())
    print(json.dumps({'receipt': str(path), 'sha256': H.sha(path.read_bytes())}))
    raise SystemExit(not result.wasSuccessful() or bool(record['source_drift']) or bool(DENIED))
