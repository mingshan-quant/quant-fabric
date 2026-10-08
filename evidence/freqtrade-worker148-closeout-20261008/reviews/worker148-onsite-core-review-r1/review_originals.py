import ast
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import sys
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
TASK = 'qf-ft-upgrade-capacity-20261007-core-maintenance-004'
ZIP_SHA = '3a48bcbebd517c421d2bb607ac75642b6e247b53886625554e0646f15db410a9'
JSON_SHA = '35bc7854cb3d57636da002d9a9b0925c9fbbe936dfafaf52d34e7a2e0e631ba7'
RECEPTION_SHA = '698709381dc85f36b31d7e9c003524c69dd7f5cad5639bdd94f2271dca9555d4'
TERMINAL_SHA = 'd2e46bae7ccf180f9715e882682245b0b992cf5550a0dd15552c2285f420b1be'
PACKAGE_SHA = '23741af48bbd89d1a5204703762345a20ab0b569dbe01217c0aee7b1f0cb5e0a'
SOURCE_SHA = '254d95d0ae0e7ee9f15b488125dd59043744394b642d5b1fb9be36889774433f'
CLAIM = 'c64ffe4f00184892980985a3c637a2e8'
GENERATION = '12fc51d3e06b45baa014dd1cc12f82e8'
GROUPS = [(rows, repeat) for rows in (96, 384, 1536) for repeat in range(2)]
EQUAL_KEYS = ('native_trade_list', 'native_result_dataframe', 'native_counters', 'native_final_balance', 'diagnostics', 'funding_calls')
OBS = {}
sys.dont_write_bytecode = True
sha = lambda raw: hashlib.sha256(raw).hexdigest()
canonical = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def document(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            assert key not in out
            out[key] = value
        return out
    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite_json')))
    canonical(value)
    return value


def original(name, expected, size=None):
    raw = (BASE / name).read_bytes()
    assert sha(raw) == expected and (size is None or len(raw) == size)
    return raw


ZIP_RAW = original(TASK + '-' + ZIP_SHA + '.zip', ZIP_SHA, 5861812)
SUMMARY_RAW = original(TASK + '-' + JSON_SHA + '.json', JSON_SHA, 7033)
RECEPTION_RAW = original('core-maintenance-004-reception-20261008T035744Z.json', RECEPTION_SHA)
TERMINAL_RAW = original('core-maintenance-004-terminal-safe.json', TERMINAL_SHA, 4259)
SUMMARY, RECEPTION, TERMINAL = map(document, (SUMMARY_RAW, RECEPTION_RAW, TERMINAL_RAW))
with zipfile.ZipFile(BASE / (TASK + '-' + ZIP_SHA + '.zip')) as archive:
    names = archive.namelist()
    assert len(names) == 29 == len(set(names)) == len({n.casefold() for n in names})
    for name in names:
        assert not name.startswith('/') and '\\' not in name and ':' not in name
        assert all(p not in ('', '.', '..') for p in name.split('/'))
    assert archive.testzip() is None
    FILES = {name: archive.read(name) for name in names}
with zipfile.ZipFile(BASE / 'local-worker-client_windows_v1.1.23.148.zip') as archive:
    PACKAGE_FILES = {name: archive.read(name) for name in archive.namelist()}
assert sha((BASE / 'local-worker-client_windows_v1.1.23.148.zip').read_bytes()) == PACKAGE_SHA
PACKAGE_MANIFEST = document((BASE / 'local-worker-client_windows_v1.1.23.148_manifest.json').read_bytes())
assert sha((BASE / 'local-worker-client_windows_v1.1.23.148_manifest.json').read_bytes()) == '2eb785aaf971089b97bb3f26677fcc8b9a81f84fd8deb38e4d545ec88fbc51b8'
assert sha(PACKAGE_FILES['local_worker_client.py']) == SOURCE_SHA
assert sha(PACKAGE_FILES['qf_freqtrade_core_maintenance.py']) == '340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98'
# Import only the immutable packaged DTO/validation functions; never launch a process.
sys.path.insert(0, str(BASE / 'local-worker-client_windows_v1.1.23.148.zip'))
import qf_freqtrade_core_maintenance as typed


def cost_checks(run):
    trades, results, diagnostics = (run[k] for k in ('native_trade_list', 'native_result_dataframe', 'diagnostics'))
    assert len(trades) == len(results) == len(diagnostics) > 0
    seen, max_delta, null_fee_close = set(), Decimal(0), 0
    for trade, result, diag in zip(trades, results, diagnostics):
        assert trade['trade_id'] == diag['trade_id'] and trade['trade_id'] not in seen
        seen.add(trade['trade_id'])
        assert trade['is_open'] is False and type(trade['is_short']) is bool
        assert trade['fee_open'] == trade['fee_close'] == .001 and trade['leverage'] == 1
        assert len(trade['orders']) == 2
        entry_side = 'sell' if trade['is_short'] else 'buy'
        entries = [o for o in trade['orders'] if o['ft_order_side'] == entry_side and o['status'] == 'closed']
        exits = [o for o in trade['orders'] if o['ft_order_side'] != entry_side and o['status'] == 'closed']
        assert len(entries) == len(exits) == 1
        entry, exit_order = entries[0], exits[0]
        quantity, exit_quantity = Decimal(str(entry['filled'])), Decimal(str(exit_order['filled']))
        assert quantity > 0 and abs(quantity - exit_quantity) <= Decimal('0.00000001')
        opening, closing = quantity * Decimal(str(entry['safe_price'])), exit_quantity * Decimal(str(exit_order['safe_price']))
        gross = opening - closing if trade['is_short'] else closing - opening
        open_fee, close_fee = opening * Decimal('.001'), closing * Decimal('.001')
        funding = Decimal(str(trade['funding_fees']))
        native = Decimal(str(trade['close_profit_abs']))
        expected = gross - open_fee - close_fee + funding
        delta = native - expected
        assert Decimal(diag['filled_entry_base']) == quantity and Decimal(diag['filled_exit_base']) == exit_quantity
        assert Decimal(diag['price_pnl']) == gross
        assert Decimal(diag['derived_price_notional_open_fee']) == open_fee
        assert Decimal(diag['derived_price_notional_close_fee']) == close_fee
        assert Decimal(diag['native_funding_added_once']) == funding
        assert Decimal(diag['native_profit_abs']) == native and Decimal(diag['expected_synthetic_net']) == expected
        assert Decimal(diag['delta']) == delta and abs(delta) <= Decimal('0.00000001') and diag['consistent'] is True
        assert diag['scope'] == 'SYNTHETIC_FILLED_ORDER_DIAGNOSTIC_NOT_QUALIFIED_CASHFLOW'
        assert diag['native_fee_open_cost'] == trade['fee_open_cost'] and diag['native_fee_close_cost'] == trade['fee_close_cost']
        assert Decimal(str(result['profit_abs'])) == native
        max_delta = max(max_delta, abs(delta))
        null_fee_close += trade['fee_close_cost'] is None
    balance_delta = Decimal(str(run['native_final_balance'])) - (Decimal(10000) + sum(Decimal(str(t['close_profit_abs'])) for t in trades))
    assert abs(balance_delta) <= Decimal('0.000001')
    return len(trades), max_delta, null_fee_close, abs(balance_delta)


class OriginalReview(unittest.TestCase):
    def test_inventory_bindings_and_original_return(self):
        inventory = document(FILES['inventory.json'])
        rows = inventory['files']
        self.assertEqual(len(rows), 28)
        self.assertEqual({r['path'] for r in rows}, set(FILES) - {'inventory.json'})
        for row in rows:
            self.assertEqual(row['sha256'], sha(FILES[row['path']]))
            self.assertEqual(row['size_bytes'], len(FILES[row['path']]))
        capsule, intent, outcome = (document(FILES['outer/' + n]) for n in ('capsule.json', 'intent.json', 'call-outcome.json'))
        binding = capsule['binding']
        self.assertEqual(binding, intent['binding']); self.assertEqual(binding, SUMMARY['binding']); self.assertEqual(binding, TERMINAL['details']['binding'])
        self.assertEqual(binding['task_id'], TASK); self.assertEqual(binding['claim_id'], CLAIM); self.assertEqual(binding['worker_generation'], GENERATION)
        self.assertEqual(binding['package_hash'], PACKAGE_SHA); self.assertEqual(binding['source_hash'], SOURCE_SHA)
        self.assertEqual(binding['manifest_identity'], sha(json.dumps(PACKAGE_MANIFEST, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()))
        self.assertEqual(intent['outer_sha256'], sha(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_core_outer.py']))
        self.assertEqual(outcome['capsule_sha256'], sha(FILES['outer/capsule.json']))
        self.assertEqual(intent['capsule_sha256'], outcome['capsule_sha256'])
        self.assertEqual(outcome['kind'], 'RETURN'); self.assertIsNone(outcome['exception_type'])
        self.assertEqual(outcome['final_return'], document(FILES['core/receipt.json']))
        self.assertEqual(len([n for n in FILES if n.startswith('core/')]), 23)
        self.assertLess(sum(map(len, FILES.values())), 24 * 1024 * 1024)
        OBS['custody'] = {'ZIP_sha256': ZIP_SHA, 'ZIP_bytes': len(ZIP_RAW), 'members': 29, 'core_originals': 23, 'all28_inventory_rows_exact': True, 'original_RETURN_equals_parent_receipt': True, 'package_source_manifest_claim_generation_binding_exact': True}

    def test_six_groups_two_versions_and_all36_comparison_cells(self):
        core = document(FILES['core/receipt.json'])
        self.assertEqual(core['status'], 'COMPLETE_SYNTHETIC_CORE_ENGINEERING')
        self.assertEqual([(r['rows'], r['repeat']) for r in core['comparisons']], GROUPS)
        self.assertEqual([s['version'] for s in core['slots']], ['2026.8', '2026.9'])
        source = ast.parse(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_backtesting_compare.py'])
        recipe = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'recipe')
        constants = {target.id: ast.literal_eval(node.value) for node in source.body if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name) and target.id in ('TIERS', 'REPEATS')}
        namespace = {'datetime': datetime, 'timedelta': timedelta, 'timezone': timezone, **constants, 'need': lambda ok, reason: None if ok else (_ for _ in ()).throw(AssertionError(reason))}
        exec(compile(ast.Module(body=[recipe], type_ignores=[]), '<pure-packaged-fixed-recipe-only>', 'exec'), namespace)
        exports, metrics, total_cost_trades, max_delta, null_close, balance_max = {}, [], 0, Decimal(0), 0, Decimal(0)
        profiles = document(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_backtesting_profiles.json'])
        helper_tree = ast.parse(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_engineering_compare.py'])
        dependencies = ast.literal_eval(next(n.value for n in helper_tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'DEPENDENCIES' for t in n.targets)))
        outer_cap = document(FILES['outer/capsule.json'])
        for version, slot, runtime in zip(('2026.8', '2026.9'), core['slots'], outer_cap['runtime_records']):
            report_raw = FILES['core/' + version + '/result.json']; report = document(report_raw)
            self.assertEqual(slot['result_sha256'], sha(report_raw)); self.assertEqual(report['runtime'], runtime)
            child_cap = document(FILES['core/' + version + '/capsule.json'])
            self.assertEqual(child_cap['runtime'], runtime)
            self.assertEqual(child_cap['module_sha256'], sha(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_backtesting_compare.py']))
            self.assertEqual(report['status'], core['status']); self.assertIs(report['complete'], True)
            self.assertIs(report['economic_evidence'], False); self.assertIs(report['production_execution'], False)
            self.assertEqual(report['recipe_id'], 'synthetic-core-futures-hourly-v1'); self.assertEqual(report['cache'], 'none')
            self.assertEqual([(r['rows'], r['repeat']) for r in report['runs']], GROUPS)
            self.assertEqual(report['audit_events'], [])
            self.assertEqual(set(report['loaded_dependencies']), set(dependencies[version]))
            for name, expected in dependencies[version].items():
                observed = report['loaded_dependencies'][name]
                self.assertEqual(observed['version'], expected)
                PureWindowsPath(observed['origin']).relative_to(PureWindowsPath(runtime['sys_prefix']))
            self.assertEqual(report['platform_metadata']['profile'], 'CPYTHON_NATIVE_WINDOWS_METADATA_NO_SHELL_V1')
            self.assertIs(report['platform_metadata']['nested_process_permitted'], False)
            self.assertIs(report['platform_metadata']['hostname_value_recorded'], False)
            self.assertEqual(report['platform_metadata']['platform_source_sha256'], '4a3cc68ba7354f8d5cc28c55315a7d77b77dcdbbaa3a092572a636b5fb5b6938')
            self.assertTrue(all(r['event'] == 'socket.gethostname' for r in report['system_probes']))
            self.assertTrue(all(r['event'] == 'socket.gethostname' for r in report['boundary_observations']))
            self.assertIs(report['child_scratch']['tempfile_cache_rebound'], True)
            self.assertIs(report['offline_import_network_capability']['socket_creation_permitted'], False)
            self.assertIs(slot['exit_confirmed'], True); self.assertEqual(slot['exit_code'], 0)
            peak = report['peak_memory']['bytes']; self.assertLess(peak, 1024 ** 3)
            times = []
            for row, (size, repeat) in zip(report['runs'], GROUPS):
                raw = FILES['core/' + version + '/' + row['path']]
                self.assertEqual(row['path'], 'exports/rows-' + str(size) + '-repeat-' + str(repeat) + '.json')
                self.assertEqual(row['sha256'], sha(raw)); self.assertEqual(row['size_bytes'], len(raw))
                run = document(raw); self.assertEqual((run['rows'], run['repeat']), (size, repeat))
                self.assertEqual(run['input_sha256'], sha(canonical(namespace['recipe'](size))))
                self.assertEqual(run['strategy_sha256'], profiles['strategy_sha256'])
                self.assertEqual(sha(FILES['core/' + version + '/strategy/qf_freqtrade_engineering_strategy.py']), profiles['strategy_sha256'])
                self.assertIs(run['complete_engine_path'], True); self.assertIs(run['database_use'], False)
                self.assertIs(run['economic_evidence'], False); self.assertEqual(run['cache'], 'none')
                for key in EQUAL_KEYS: self.assertIn(key, run)
                count, delta, nulls, balance = cost_checks(run)
                total_cost_trades += count; max_delta = max(max_delta, delta); null_close += nulls; balance_max = max(balance_max, balance)
                self.assertEqual(row['trades'], count)
                for key in ('engine_seconds', 'setup_seconds', 'indicator_seconds', 'export_diagnostic_seconds'):
                    self.assertTrue(type(run[key]) in (int, float) and math.isfinite(run[key]) and run[key] >= 0)
                self.assertGreater(run['engine_seconds'], 0); times.append(run['engine_seconds'])
                exports[(version, size, repeat)] = run
            metrics.append({'version': version, 'engine_seconds_six_runs': times, 'engine_seconds_sum': sum(times), 'imports_seconds': report['imports_seconds'], 'child_core_wall_seconds': report['child_core_wall_seconds'], 'child_core_cpu_seconds': report['child_core_cpu_seconds'], 'peak_bytes': peak, 'sampling': report['sampling_scope'], 'os_page_cache': report['os_page_cache']})
        table, strict_cells = [], 0
        for row, (size, repeat) in zip(core['comparisons'], GROUPS):
            left, right = exports[('2026.8', size, repeat)], exports[('2026.9', size, repeat)]
            self.assertEqual(set(row['exact_native_equal']), set(EQUAL_KEYS))
            for key in EQUAL_KEYS:
                self.assertIs(row['exact_native_equal'][key], True)
                self.assertEqual(left[key], right[key])
                strict_cells += canonical(left[key]) == canonical(right[key])
            table.append({'rows': size, 'repeat': repeat, 'trades_each_version': len(left['native_trade_list']), 'all_six_equal': True, 'input_sha256': left['input_sha256']})
        repeat_equal = all(exports[(v, rows, 0)][k] == exports[(v, rows, 1)][k] for v in ('2026.8', '2026.9') for rows in (96, 384, 1536) for k in EQUAL_KEYS)
        OBS['comparison'] = {'versions': ['2026.8', '2026.9'], 'exports': 12, 'groups': table, 'comparison_fields': list(EQUAL_KEYS), 'recomputed_equal_cells': 36, 'strict_canonical_JSON_equal_cells': strict_cells, 'within_version_repeats_all_six_equal': repeat_equal}
        OBS['synthetic_cost'] = {'trades_checked_across12_exports': total_cost_trades, 'filled_order_bases_price_PNL_two_001_fees_and_single_signed_funding_recomputed': True, 'max_abs_profit_delta': str(max_delta), 'max_abs_wallet_profit_sum_delta': str(balance_max), 'native_fee_close_cost_nulls_preserved': null_close, 'scope': 'SYNTHETIC_FILLED_ORDER_DIAGNOSTIC_NOT_QUALIFIED_CASHFLOW; not real fee ledger or financial evidence'}
        OBS['resource_observations'] = {'children': metrics, 'parent_wall_seconds': core['wall_seconds'], 'limits_satisfied': core['wall_seconds'] < 120 and all(r['peak_bytes'] < 1024 ** 3 for r in metrics), 'statistical_capacity_or_economic_speedup_claim': False, 'peak_scope': 'whole child cumulative including imports; serial repeats, OS page cache UNKNOWN'}

    def test_source_probe_tree_proof_and_scope(self):
        report, terminal = SUMMARY, TERMINAL['details']
        self.assertEqual(terminal['process_result'], report['process_result'])
        receipt = typed._validated_tree_receipt(report['process_result'])
        self.assertEqual(receipt['active_processes'], 0); self.assertEqual(receipt['platform'], 'windows_job')
        for key in ('containment_established', 'root_exit_confirmed', 'termination_succeeded', 'close_succeeded', 'tree_exit_confirmed'):
            self.assertIs(receipt[key], True)
        self.assertIsNone(receipt['query_error']); self.assertIsNone(receipt['termination_error']); self.assertIsNone(receipt['close_error'])
        self.assertGreaterEqual(receipt['query_count'], 1)
        probe = report['preparation_diagnostic']['old_source_probe']
        self.assertEqual(probe['status'], 'VALIDATED_THIS_PREPARATION'); self.assertLessEqual(probe['elapsed_seconds'], 15)
        loaded = probe['loaded']; profiles = document(PACKAGE_FILES['freqtrade-core-r2/runtime/worker/qf_freqtrade_backtesting_profiles.json'])
        self.assertEqual(loaded['status'], 'LOADED'); self.assertEqual(loaded['version'], '2026.8')
        self.assertEqual(loaded['load_method'], 'ISOLATED_SPEC_PINNED_INIT_BYTES')
        self.assertEqual(loaded['source_pins'], profiles['2026.8']['pins']); self.assertEqual(len(loaded['source_pins']), 12)
        request = {'schema': 'qf_old_source_probe_input_v1', 'task_id': TASK, 'claim_id': CLAIM, 'worker_generation': GENERATION, 'package_hash': PACKAGE_SHA, 'source_hash': SOURCE_SHA, 'manifest_identity': report['binding']['manifest_identity'], 'project': str(typed.OLD_PROJECT), 'prefix': str(typed.OLD_REPO / '.venv'), 'python': str(typed.OLD_REPO / '.venv/Scripts/python.exe'), 'pins': profiles['2026.8']['pins']}
        self.assertEqual(probe['input_sha256'], sha(canonical(request))); self.assertEqual(probe['input_sha256'], loaded['input_sha256'])
        self.assertEqual(probe['probe_source_sha256'], sha(typed.OLD_LOAD_PROBE.encode()))
        self.assertEqual(probe['stdout_sha256'], sha(canonical(loaded) + b'\r\n'))
        self.assertEqual(probe['stderr_sha256'], sha(b''))
        self.assertEqual(PureWindowsPath(loaded['module_file']), PureWindowsPath(loaded['source_root']) / 'freqtrade/__init__.py')
        old_runtime = document(FILES['outer/capsule.json'])['runtime_records'][0]
        for key in ('python', 'source_root'): self.assertEqual(loaded[key], old_runtime[key])
        self.assertEqual(loaded['prefix'], old_runtime['sys_prefix'])
        typed._validated_tree_receipt({'returncode': 0, 'timeout': False, 'tree_exit_confirmed': True, 'tree_exit_receipt': probe['tree_exit_receipt']})
        for obj in (report, terminal):
            self.assertIs(obj['runtime_qualified'], False); self.assertIs(obj['economic_evidence'], False)
            self.assertIs(obj['financial_gate_passed'], False); self.assertEqual(obj['financial_status'], 'HELD')
            self.assertEqual(obj['daily_capacity'], 'NOT_MEASURED_DO_NOT_EXTRAPOLATE')
        OBS['source_and_owned_tree'] = {'main_and_old_probe_owned_Windows_Job_ActiveProcesses_zero': True, 'query_before_close_receipts_strictly_valid': True, 'old_load_actual_identity_and12_pins_and_input_context_recomputed': True, 'old_probe_stdout_hash_matches_exact_canonical_loaded_JSON_with_Windows_CRLF': True, 'old_source_root': loaded['source_root'], 'fixed148_package_provider_source_bound': True, 'dependencies_versions_and_origins_within_corresponding_venv_checked': True, 'all_engine_core_module_origins_enforced_by_pinned_code_not_separate_exported_raw_origin_fields': True, 'not_whole_OS_sandbox': True}

    def test_final_two_ACKs_canonical_fence_and_frozen_preACK_semantics(self):
        term, details = TERMINAL, TERMINAL['details']
        self.assertEqual(term['status'], 'success'); self.assertEqual(term['_v8_commit_seq'], 6304)
        self.assertEqual(term['producer_attestation_status'], 'VERIFIED')
        self.assertEqual(term['task_id'], TASK)
        final = next(r for r in RECEPTION['lineage']['tasks.jsonl'] if r.get('status') == 'completed')
        self.assertEqual(final['claim_id'], CLAIM); self.assertEqual(final['worker_generation'], GENERATION)
        self.assertEqual(final['result_id'], term['result_id']); self.assertEqual(final['_v8_commit_sha256'], term['_v8_commit_sha256'])
        self.assertEqual(final['result_fence_status'], 'lease_fence_match'); self.assertEqual(final['producer_attestation_status'], 'VERIFIED')
        for ack, expected, size in ((details['archive_upload'], ZIP_SHA, len(ZIP_RAW)), (details['evidence_upload'], JSON_SHA, len(SUMMARY_RAW))):
            self.assertEqual(ack['status'], 'stored'); self.assertEqual(ack['content_sha256'], expected); self.assertEqual(ack['size_bytes'], size)
            self.assertEqual(ack['producer_attestation_status'], 'VERIFIED'); self.assertTrue(ack['file_id']); self.assertTrue(ack['evidence_id'])
        self.assertEqual(SUMMARY['archive_upload'], details['archive_upload'])
        self.assertTrue(typed.maintenance_settlement_matches(SUMMARY, details['archive_upload'], details['evidence_upload'], summary_sha256=JSON_SHA, summary_size_bytes=len(SUMMARY_RAW)))
        self.assertEqual(details['phase'], 'HELD_ORIGINAL_TRANSFER')
        self.assertEqual(details['qualification_gaps'], ['ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED'])
        self.assertIs(details['original_transfer_confirmed'], True); self.assertIs(details['status_ok'], True)
        inventory_result = document(FILES['inventory.json'])['result']
        self.assertIs(inventory_result['local_result_persisted'], False); self.assertIsNone(inventory_result['original_transfer_confirmed'])
        self.assertIs(inventory_result['status_ok'], False)
        self.assertIs(SUMMARY['local_result_persisted'], True)
        OBS['settlement'] = {'canonical': 6304, 'result_id': term['result_id'], 'reported_VERIFIED_and_matching_lease_fence_projection': True, 'both_original_ACKs_actual_stored_hash_size_ids_and_VERIFIED_match': True, 'strict_pinned_settlement_predicate_with_actual_raw_and_both_ACKs': True, 'phase_gap_frozen_preACK_snapshot_not_blocking_this_bounded_engineering_grade': True, 'inventory_pre_persistence_snapshot_not_a_self_fsync_receipt': True, 'terminal_safe_projection_not_full_details': True, 'details_hash_and_v8_payload_hash_not_independently_recomputed_from_projection': True, 'Hermes_or_Root_signature_not_generated_or_reverified': True}

    def test_negative_controls_no_false_success_or_cost_equal_claim(self):
        details = TERMINAL['details']
        for change in ({'phase': 'UNKNOWN_EXECUTION'}, {'failure_reason': None}, {'local_result_persisted': False}):
            self.assertFalse(typed.maintenance_settlement_matches({**SUMMARY, **change}, details['archive_upload'], details['evidence_upload'], summary_sha256=JSON_SHA, summary_size_bytes=7033))
        for change in ({'status': 'queued'}, {'content_sha256': '0' * 64}, {'size_bytes': True}):
            self.assertFalse(typed.maintenance_settlement_matches(SUMMARY, details['archive_upload'], {**details['evidence_upload'], **change}, summary_sha256=JSON_SHA, summary_size_bytes=7033))
        bad = deepcopy(SUMMARY['process_result']); bad['tree_exit_receipt']['active_processes'] = 1
        with self.assertRaises(ValueError): typed._validated_tree_receipt(bad)
        run = document(FILES['core/2026.8/exports/rows-96-repeat-0.json'])
        bad_run = deepcopy(run); bad_run['diagnostics'][0]['expected_synthetic_net'] = '100'
        with self.assertRaises(AssertionError): cost_checks(bad_run)
        self.assertEqual(SUMMARY['phase'], 'HELD_ORIGINAL_TRANSFER')
        OBS['negative_controls'] = {'three_revocations_and_three_ACK_mutations_live_tree_and_cost_tamper_rejected': True, 'actual_originals_unchanged': True}


def main():
    with (HERE / 'tests.log').open('w') as stream:
        tested = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(OriginalReview))
    original(TASK + '-' + ZIP_SHA + '.zip', ZIP_SHA, 5861812)
    original(TASK + '-' + JSON_SHA + '.json', JSON_SHA, 7033)
    original('core-maintenance-004-reception-20261008T035744Z.json', RECEPTION_SHA)
    original('core-maintenance-004-terminal-safe.json', TERMINAL_SHA, 4259)
    ok = tested.wasSuccessful()
    result = {'schema': 'qf_worker148_onsite_core_originals_independent_review_v1', 'verdict': 'QUALIFIED_BOUNDED_148_ONSITE_SYNTHETIC_COMPARISON_AND_TWO_ORIGINAL_ACKS' if ok else 'HELD_INDEPENDENT_CHECK_FAILURE', 'original_pins': {'ZIP': ZIP_SHA, 'raw_JSON': JSON_SHA, 'reception': RECEPTION_SHA, 'terminal_safe_projection': TERMINAL_SHA}, 'offline_checks': {'run': tested.testsRun, 'successful': ok}, 'observations': OBS, 'blocking_findings': [] if ok else ['UNCLASSIFIED_OFFLINE_CHECK_FAILURE'], 'originals_stable_before_after': True, 'runtime_qualified': False, 'financial_status': 'HELD', 'formal_acceptance_or_research_version_switch_or_cost_admission': False, 'new_engine_or_task_or_network_or_production_action': False, 'original001_002_003_004_replayed_or_rewritten': False, 'Hermes_identity_signed': False, 'scope': 'this verified fixed synthetic engineering execution and original transport only; not general Freqtrade/economic/capacity qualification'}
    (HERE / 'results.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('verdict', 'offline_checks', 'blocking_findings')}, indent=2))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
