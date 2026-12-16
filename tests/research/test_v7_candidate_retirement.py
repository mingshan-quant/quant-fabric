"""Retired V7 supply with real projection/observer bodies and isolated external IO."""
import ast
import copy
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] if HERE.name == 'research' else HERE.parent
SOURCES = (ROOT / 'runtime/hub', ROOT / 'qf/research/hub')


def selected(filename, names, scope):
    source, = [p for p in (d / filename for d in SOURCES) if p.is_file()]
    tree = ast.parse(source.read_bytes())
    body = [node for node in tree.body if
            isinstance(node, ast.FunctionDef) and node.name in names or
            isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets)]
    exec(compile(ast.Module(body=body, type_ignores=[]), str(source), 'exec'), scope)
    return scope


class RetiredV7Supply(unittest.TestCase):
    def test_old_generation_conditions_keep_projection_and_collection_without_candidates(self):
        now = datetime(2026, 11, 13, tzinfo=timezone.utc)
        for ready in (False, True):
            with self.subTest(exact_window_ready=ready):
                ns = dict(datetime=datetime, timedelta=timedelta, Any=Any, hashlib=hashlib, json=json)
                paths = ('LEDGERS', 'STATE_PATH', 'ROLE_PATH', 'MARKET_PATH', 'MICROSTRUCTURE_STATE_PATH',
                         'MICROSTRUCTURE_LEDGER_PATH', 'CANDIDATE_STATE_PATH')
                ns.update({name: Path('/inert') / name for name in paths})
                ns.update(now_utc=lambda: now, current_root_identity=lambda: dict(version='V9', revision=9, sha256='a'*64),
                    is_supported_root_active=lambda: True, read_json=lambda *args: {}, tail_jsonl=lambda *a, **kw: [],
                    latest_task_state=lambda *a: {}, route_for_data_locality=lambda *a: dict(route_gate='PASS', selected_node='local-01'),
                    evidence_profile=lambda rows, pair: dict(eq_rows_bounded=int(pair.startswith('BNB/'))),
                    compute_role_scores=lambda profiles, at: ({p: 2 if p.startswith('BNB/') else 1 for p in profiles}, {p: {} for p in profiles}),
                    active_research_data_requirements=lambda: {}, durable_coverage_evidence=lambda: {},
                    durable_futures_continuity_evidence=lambda: {}, canonical_research_cutoff=lambda: None,
                    component_covers_research_cutoff=lambda *a: False,
                    task_coverage=lambda *a, **kw: dict(status='READY' if ready else 'MISSING', requested_window_ready=ready,
                                                      has_active_task=False, age_hours=None, requirement_already_attempted=False),
                    atomic_write_json=Mock())
                selected('v7_market_opportunity_engine.py', {'build_state', 'refresh', 'UNIVERSE', 'SOURCE',
                    'MICROSTRUCTURE_REFRESH_SECONDS', 'MICROSTRUCTURE_RETENTION_DAYS'}, ns)
                ns['fetch_market_snapshot'] = Mock(return_value=dict(symbols={p: dict(identity_ok=True,
                    current_market_metrics=dict(mark_price=100, open_interest=20)) for p in ns['UNIVERSE']}))
                ns['refresh_microstructure_history'] = Mock(return_value=dict(all_assets_historical_input_ready=True,
                    asset_state={p: dict(historical_input_ready=True) for p in ns['UNIVERSE']}))
                result = ns['refresh'](write=True, refresh_market=True)
                self.assertEqual(result['mode'], 'ACTIVE')
                self.assertEqual(result['opportunity_candidates'], [])
                self.assertEqual(result['research_supply_candidates'], [])
                self.assertEqual((result['candidate_count'], result['research_supply_candidate_count']), (0, 0))
                self.assertEqual(result['asset_roles']['BTC/USDT:USDT']['role'], 'WARM_CHALLENGER')
                self.assertEqual(result['research_input_state']['btc_ohlcv_1h']['ready'], ready)
                self.assertTrue(result['research_input_state']['futures_microstructure_1h']['ready'])
                ns['fetch_market_snapshot'].assert_called_once_with(now, ns['MICROSTRUCTURE_REFRESH_SECONDS'], write=True)
                ns['refresh_microstructure_history'].assert_called_once_with(now, write=True, force=False)
                self.assertEqual([c.args[0] for c in ns['atomic_write_json'].call_args_list], [ns['STATE_PATH'], ns['ROLE_PATH']])
                self.assertEqual(ns['atomic_write_json'].call_args_list[1].args[1]['asset_roles'], result['asset_roles'])

    def test_cached_supply_is_not_dispatched_and_active_suppression_keeps_current_lane(self):
        cached = [dict(candidate=name) for name in ('v7_asset_data_coverage', 'v7_asset_native_research_gap',
                                                  'parameter_sweep', 'governed_research_program')]
        for mode, expected in (('ACTIVE', {'governed_research_program'}),
                               ('SHADOW', {'parameter_sweep', 'governed_research_program'})):
            with self.subTest(mode=mode):
                order = []
                ns = dict(datetime=datetime, timezone=timezone, os=os, LEDGER='/inert', SELF_QUESTION_SNAPSHOT='snapshot',
                    CAPABILITY_NETWORK='/inert/capabilities', current_hot_asset=lambda: 'BNB/USDT:USDT',
                    MAX_TASKS_PER_CYCLE=3, dry_run=True, record_bridge_event=Mock(), record_failure_pattern=Mock(),
                    reconcile_profit_evidence=lambda: dict(resume_requests=[]), active_hot_lane=lambda: None,
                    read_json_file=lambda path, default: copy.deepcopy(dict(l02_high_value_candidates=cached)) if path == 'snapshot' else dict(mode=mode),
                    candidate_is_already_deduplicated_today=lambda c: False, observer_freqai_activation_state=lambda: {},
                    freqai_hot_allowed=lambda: False, get_bridged_today=lambda: (set(), []), latest_market_context=lambda: {},
                    is_low_value=lambda *a: (False, ''), annotate_task=lambda t: dict(status='PASS'),
                    validate_regime_adx_task=lambda t: (True, []), validate_data_backfill_task=lambda t: (True, []),
                    task_sort_key=lambda t: 1, ingest_tasks=Mock(side_effect=AssertionError('unexpected write')))
                for name in ('bnb_exit_signal_parameter_effectiveness_candidate', 'bnb_buy_signal_entry_quality_candidate',
                    'bnb_entry_regime_adx_mtf_candidate', 'bnb_entry_regime_fee_aware_candidate', 'bnb_historical_backfill_candidate',
                    'bnb_temporal_exit_attribution_candidate', 'bnb_temporal_regime_selector_candidate', 'bnb_strategy_family_radar_candidate',
                    'bnb_strategy_family_dispatch_wait_state', 'bnb_fee_efficiency_research_candidate', 'bnb_signal_exit_research_candidate',
                    'bnb_temporal_fold_diagnostic_candidate', 'bnb_regime_stage_complete', 'bnb_parent_and_candidate_terminal'):
                    ns[name] = Mock(return_value=None)
                ns['refresh_continuity_absorption'] = lambda: order.append('continuity') or {}
                ns['refresh_strategy_backtest_absorption'] = lambda: order.append('strategy') or {}
                ns['refresh_v7_market_state'] = Mock(side_effect=lambda **kw: order.append('market'))
                ns['build_task'] = Mock(side_effect=lambda key, *a, **kw: dict(task_id=key, source_metric=key, params={}))
                selected('observer_candidate_bridge.py', {'HANDLER_MAP', 'refresh_observer_control_inputs', 'main'}, ns)
                program = ModuleType('research_program_controller'); program.observer_candidate = lambda: None
                with patch.dict('sys.modules', {'research_program_controller': program}), \
                     patch.dict(os.environ, {'OBSERVER_BRIDGE_DRY_RUN': '1'}):
                    result = ns['main']()
                self.assertEqual(order, ['continuity', 'strategy', 'market'])
                ns['refresh_v7_market_state'].assert_called_once_with(write=True, refresh_market=True)
                self.assertEqual(result['status'], 'dry_run_planned')
                self.assertEqual({t['source_metric'] for t in result['planned_tasks']}, expected)
                self.assertEqual({c.args[0] for c in ns['build_task'].call_args_list}, expected)
                self.assertIn('v7_asset_data_coverage: unknown_candidate', result['skipped'])
                self.assertIn('v7_asset_native_research_gap: unknown_candidate', result['skipped'])
                ns['ingest_tasks'].assert_not_called()


if __name__ == '__main__':
    unittest.main()
