import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('pbo', Path(__file__).resolve().parents[1] / 'tools/research_pbo.py')
pbo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pbo)


class CSCVTests(unittest.TestCase):
    def draft_config(self):
        root=Path(__file__).resolve().parents[1]
        config=json.loads((root/'producer/node_research_current.json').read_text())
        draft=config['comparison_sprint'];draft['state']='DRAFT_NOT_FROZEN'
        draft['data'].pop('is_interval_utc',None)
        draft['metric']['return_grid_and_resampling'].update(grid_step_seconds=3600,block_periods=24)
        return config

    def native_case(self, directory):
        from tests.test_backtest_observation import BINDING, records, write_stream
        from copy import deepcopy
        import hashlib
        root=Path(__file__).resolve().parents[1];folder=Path(directory).resolve()
        trace=folder/'observations.jsonl';write_stream(trace,records())
        config=self.draft_config()
        config['comparison_sprint']['metric']['target_volatility']='0.20'
        config['comparison_sprint']['metric']['return_grid_and_resampling'].update(block_periods=1,bootstrap_samples=16)
        settings=folder/'config.json';settings.write_text(json.dumps(config))
        spec=dict(observation=dict(path=str(trace),bytes=trace.stat().st_size,
            sha256=hashlib.sha256(trace.read_bytes()).hexdigest()),binding=deepcopy(BINDING),
            initial_capital_usdt='1000',final_balance_usdt='1009',data_use='IS_ENGINEERING')
        document=folder/'native.json'
        def run():
            document.write_text(json.dumps(spec))
            result=subprocess.run([sys.executable,'-I','-B',str(root/'tools/research_pbo.py'),str(document),
                '--mode','native-backtest','--comparison-config',str(settings)],capture_output=True,text=True)
            return result,json.loads(result.stdout)
        return trace,spec,run

    def native_minute_case(self, directory):
        from copy import deepcopy
        from datetime import timedelta
        from tests.test_backtest_observation import START, END, header, write_stream
        import hashlib
        trace,spec,run=self.native_case(directory)
        grid=dict(start=START.isoformat(),end=END.isoformat(),step_seconds=3600)
        spec['binding']['backtest_valuation_grid']=grid
        first=header();first.update(step_seconds=60,binding=deepcopy(spec['binding']))
        rows=[first]
        for minute in range(181):
            rows.append(dict(kind='POINT',at=(START+timedelta(minutes=minute)).isoformat(),
                phase='INITIAL' if minute==0 else 'FINAL' if minute==180 else 'BEFORE_BAR',
                equity_usdt='1000' if minute<60 else '999' if minute<120 else '1009',gaps=[]))
        write_stream(trace,rows)
        spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
        settings=Path(directory)/'config.json';config=json.loads(settings.read_text())
        config['comparison_sprint']['data']['is_interval_utc']=[grid['start'],grid['end']]
        settings.write_text(json.dumps(config))
        return trace,spec,run,rows

    def test_native_cli_projects_180_minutes_to_four_hour_points_without_mutating_originals(self):
        from copy import deepcopy
        from fractions import Fraction
        from math import sqrt
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run,_=self.native_minute_case(directory)
            settings=Path(directory)/'config.json'
            before,config_before,spec_before=trace.read_bytes(),settings.read_bytes(),deepcopy(spec)
            process,result=run();self.assertEqual(process.returncode,0,process.stderr)
            projection=result['projection']
            self.assertEqual((result['native_grid_step_seconds'],result['grid_step_seconds']),(60,3600))
            self.assertEqual((projection['native_points'],projection['retained_points']),(181,4))
            self.assertEqual((projection['native_missing_points'],projection['native_unknown_points']),(0,0))
            self.assertEqual((result['unknown_points'],result['path_statistics']['observations']),(0,3))
            # Exact retained equities are 1000,999,1009,1009; all idle capital stays in the denominator.
            rates=[Fraction(999,1000)-1,Fraction(1009,999)-1,Fraction(0)]
            mean=sum(rates)/3;variance=sum((r-mean)**2 for r in rates)/2
            self.assertAlmostEqual(result['risk_scale']['observed_annualized_volatility'],sqrt(float(variance)*8760),places=12)
            self.assertEqual(result['risk_scale']['status'],'IS_SCALE_PLAN_ONLY')
            self.assertFalse(result['risk_scale']['applied']);self.assertFalse(result['ranking_allowed'])
            self.assertFalse(result['comparison_config']['applied'])
            self.assertEqual((spec['initial_capital_usdt'],spec['final_balance_usdt']),('1000','1009'))
            self.assertEqual((trace.read_bytes(),settings.read_bytes(),spec),(before,config_before,spec_before))

    def test_native_cli_never_hides_an_unselected_minute_gap_or_unknown(self):
        from copy import deepcopy
        from tests.test_backtest_observation import write_stream
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run,original=self.native_minute_case(directory)
            for kind in ('missing','unknown'):
                with self.subTest(kind=kind):
                    rows=deepcopy(original)
                    # Minute31 is not selected by the hourly projection.
                    if kind=='missing':del rows[32]
                    else:rows[32].update(equity_usdt='UNKNOWN',gaps=['NATIVE_POSITION_OR_MARK_UNKNOWN'])
                    write_stream(trace,rows)
                    spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
                    process,result=run();self.assertEqual(process.returncode,0,process.stderr)
                    self.assertEqual(result['projection']['retained_points'],4)
                    self.assertEqual(result['projection']['native_'+kind+'_points'],1)
                    self.assertEqual(result['unknown_points'],4)
                    self.assertEqual(result['path_statistics']['status'],'UNKNOWN')
                    self.assertEqual((result['risk_scale']['status'],result['risk_scale']['planned_multiplier']),('UNKNOWN','UNKNOWN'))
                    self.assertFalse(result['ranking_allowed'])

    def test_native_cli_explicit_window_mismatch_precedes_financial_body_decoding(self):
        from datetime import timedelta
        from tests.test_backtest_observation import END, START, header
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory)
            row=header()
            trace.write_bytes((json.dumps(row)+'\n').encode()+b'NOT_A_DECODEABLE_FINANCIAL_RECORD\n')
            spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            settings=Path(directory)/'config.json';config=json.loads(settings.read_text())
            config['comparison_sprint']['data']['is_interval_utc']=[START.isoformat(),(END+timedelta(hours=1)).isoformat()]
            settings.write_text(json.dumps(config))
            process,result=run();self.assertEqual(process.returncode,2,process.stderr)
            self.assertEqual(result['error'],'observation_effective_window_mismatch')
            self.assertEqual(result['status'],'UNKNOWN');self.assertFalse(result['ranking_allowed'])

    def test_native_cli_cannot_turn_a_four_hour_source_into_hourly_observations(self):
        from datetime import timedelta
        from tests.test_backtest_observation import START, header, point, write_stream
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory)
            row=header();row.update(end=(START+timedelta(hours=8)).isoformat(),step_seconds=14400)
            write_stream(trace,[row,point(0,'1000',phase='INITIAL'),point(4,'999'),point(8,'1009',phase='FINAL')])
            spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            process,result=run();self.assertEqual(process.returncode,2,process.stderr)
            self.assertEqual(result['error'],'observation_projection_grid_contract')
            self.assertEqual(result['status'],'UNKNOWN');self.assertFalse(result['ranking_allowed'])

    def test_native_cli_consumes_original_equity_with_explicit_terminal_convention(self):
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory);before=trace.read_bytes()
            process,result=run();self.assertEqual(process.returncode,0,process.stderr)
            self.assertFalse(result['ranking_allowed']);self.assertFalse(result['comparison_config']['applied'])
            self.assertEqual(result['risk_scale']['status'],'IS_SCALE_PLAN_ONLY')
            self.assertFalse(result['risk_scale']['applied'])
            self.assertEqual(result['risk_scale']['valuation_convention'],'NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT')
            self.assertEqual(result['unknown_points'],0)
            self.assertEqual(trace.read_bytes(),before)

    def test_native_cli_unknown_equity_and_changed_original_do_not_produce_scale(self):
        from tests.test_backtest_observation import records,write_stream
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory);rows=records();del rows[3];write_stream(trace,rows)
            spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            process,result=run();self.assertEqual(process.returncode,0,process.stderr)
            self.assertEqual(result['risk_scale']['status'],'UNKNOWN')
            self.assertEqual(result['risk_scale']['planned_multiplier'],'UNKNOWN')
            trace.write_bytes(trace.read_bytes().replace(b'"1009"',b'"9009"',1))
            process,result=run();self.assertEqual(process.returncode,2)
            self.assertEqual(result['error'],'native_observation_changed')

    def test_native_cli_sealed_window_rejects_before_financial_records_are_decoded(self):
        from tests.test_backtest_observation import header
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory)
            row=header();row.update(start='2026-10-01T00:00:00Z',end='2026-10-02T00:00:00Z')
            trace.write_bytes((json.dumps(row)+'\n').encode()+b'NOT_A_DECODEABLE_FINANCIAL_RECORD\n')
            spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            process,result=run();self.assertEqual(process.returncode,2)
            self.assertEqual(result['error'],'native_is_window_sealed_or_unbound')
            spec['data_use']='OOS'
            process,result=run();self.assertEqual(process.returncode,2)
            self.assertEqual(result['error'],'native_diagnostic_is_engineering_only')

    def test_native_cli_declared_method_must_match_the_executed_estimator(self):
        with tempfile.TemporaryDirectory()as directory:
            _,_,run=self.native_case(directory)
            path=Path(directory)/'config.json';config=json.loads(path.read_text())
            config['comparison_sprint']['metric']['return_grid_and_resampling']['method']='NOT_THE_IMPLEMENTED_ESTIMATOR'
            path.write_text(json.dumps(config))
            process,result=run();self.assertEqual(process.returncode,2)
            self.assertEqual(result['error'],'native_comparison_method_not_implemented')

    def test_known_stable_and_reversed_rankings(self):
        stable = pbo.cscv([[2, -1]] * 8)
        self.assertEqual(stable['combinations'], 70)
        self.assertEqual(stable['pbo_at_or_below_median'], 0)
        reversed_ = pbo.cscv([[2, -1], [-1, 2]], partitions=2)
        self.assertEqual(reversed_['pbo_below_median'], 1)
        self.assertEqual(reversed_['selected_oos_loss_fraction'], 1)

    def test_zero_trials_and_all_calendar_rows_are_retained(self):
        result = pbo.cscv([[0, 0, 0]] * 8)
        self.assertEqual((result['trials'], result['observations']), (3, 8))
        self.assertEqual(result['pbo_below_median'], 0)
        self.assertEqual(result['median_tie_fraction'], 1)
        self.assertEqual(result['pbo_at_or_below_median'], 1)
        self.assertEqual(result['selection_counts'], [70, 0, 0])

    def test_missing_trial_and_remainder_are_not_silently_dropped(self):
        for rows in ([[1, -1]] * 9, [[1, None]] * 8,
                     [[1, float('nan')]] * 8, [[1, -1]] * 7 + [[1]], [[1]] * 8):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    pbo.cscv(rows)

    def test_column_permutation_and_positive_scale_preserve_untied_pbo(self):
        rows = [[4, -2, 0], [-3, 2, 0], [2, 1, 0], [-1, 3, 0]] * 2
        original = pbo.cscv(rows)
        transformed = pbo.cscv([[x * 100 for x in reversed(row)] for row in rows])
        self.assertEqual(original['pbo_below_median'], transformed['pbo_below_median'])
        self.assertEqual(original['median_tie_fraction'], transformed['median_tie_fraction'])

    def test_same_cli_runs_known_accounting_answers_and_marks_draft_unapplied(self):
        from tests.test_research_evaluation import document, fill, funding, mark
        from copy import deepcopy
        entry, exit_ = fill('entry', 1, 'BUY', '1', '100', '.1'), fill('exit', 5, 'SELL', '1', '100', '.1')
        future = deepcopy(entry)
        future['decision'] = dict(at='2026-01-01T00:00:00Z', inputs=[dict(
            available_at='2026-01-01T00:00:01Z', source_ref='SYNTHETIC/future')])
        cases = [
            ('flat', document([entry, exit_]), 0, '-0.2'),
            ('settlement', document([entry, funding('settled', 3), exit_, funding('flat', 7)]), 0, '-1.20'),
            ('future', document([future, mark(10)]), 2, None),
            ('retry', document([entry, exit_, deepcopy(entry), deepcopy(exit_)]), 0, '-0.2'),
            ('gapped_calendar', document([entry, exit_], valuation_grid=dict(
                start='2026-01-01T00:00:00Z', end='2026-01-01T00:10:00Z', step_seconds=60)), 0, '-0.2'),
        ]
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'events.json'
            settings=Path(name)/'legacy-draft.json';settings.write_text(json.dumps(self.draft_config()))
            for label, data, code, expected in cases:
                with self.subTest(label=label):
                    path.write_text(json.dumps(data), encoding='utf-8')
                    run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                        str(path), '--mode', 'execution-events', '--comparison-config',
                        str(settings)], capture_output=True, text=True)
                    self.assertEqual(run.returncode, code, run.stderr)
                    result = json.loads(run.stdout)
                    self.assertFalse(result['ranking_allowed'])
                    if expected is None:
                        self.assertEqual(result['error'], 'decision_input_from_future')
                        self.assertEqual(result['status'], 'UNKNOWN')
                    else:
                        self.assertEqual(result['net_pnl_usdt'], expected)
                        self.assertFalse(result['comparison_config']['applied'])
                        self.assertEqual(result['comparison_config']['protocol']['state'], 'DRAFT_NOT_FROZEN')
                        self.assertIn('CANDIDATE_SHARPE_LOWER_BOUND_NOT_VERIFIED', result['missing'])
                        if label == 'gapped_calendar':
                            self.assertEqual(len(result['equity_path']), 11)
                            self.assertEqual(result['equity_path'][2]['equity_usdt'], 'UNKNOWN')
                            self.assertEqual(result['equity_path'][5]['return_on_previous_equity'], 'UNKNOWN')
                            self.assertEqual(result['equity_path'][6]['return_on_previous_equity'], '0')

    def test_conflicting_original_fee_keys_are_unknown_not_last_wins_zero(self):
        from tests.test_research_evaluation import document, fill
        root = Path(__file__).resolve().parents[1]
        data = document([fill('entry', 1, 'BUY', '1', '100', '100'),
                         fill('exit', 2, 'SELL', '1', '100', '100')])
        raw = json.dumps(data).replace('"fee_usdt": "100"', '"fee_usdt": "100", "fee_usdt": "0"')
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'original.json'
            path.write_text(raw, encoding='utf-8')
            run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                str(path), '--mode', 'execution-events'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual((result['status'], result['error']), ('UNKNOWN', 'duplicate_json_key'))
        self.assertFalse(result['ranking_allowed'])

    def test_calendar_statistics_use_existing_cli_and_declared_draft_sampling(self):
        from tests.test_research_evaluation import document, fill, event
        from datetime import datetime, timedelta, timezone
        from decimal import Decimal, localcontext
        from math import sqrt
        root = Path(__file__).resolve().parents[1]
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        events = [fill('entry', 0, 'BUY', '1', '100', '1')]
        with localcontext() as context:
            context.prec = 50
            equity = Decimal('1000')
            for i in range(1, 49):
                equity *= Decimal('1.1') if i % 2 else Decimal('.95')
                row = event('MARK', 'mark-'+str(i), 0, symbol='ETHUSDT',
                    price=str(Decimal('101')+equity-Decimal('1000')), source_ref='SYNTHETIC/oracle')
                row['at'] = (start+timedelta(hours=i)).isoformat()
                events.append(row)
        end = (start+timedelta(hours=48)).isoformat()
        data = document(events, valuation_grid=dict(start=start.isoformat(), end=end, step_seconds=3600))
        data['as_of'] = end
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'synthetic.json'
            settings=Path(name)/'legacy-draft.json';settings.write_text(json.dumps(self.draft_config()))
            path.write_text(json.dumps(data), encoding='utf-8')
            run = subprocess.run([sys.executable, '-I', '-B', str(root / 'tools/research_pbo.py'),
                str(path), '--mode', 'execution-events', '--comparison-config',
                str(settings)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout); stats = result['path_statistics']
        self.assertEqual((stats['status'], stats['observations']), ('SUPPLIED_PATH_STATISTICS_ONLY', 48))
        expected = .025 / (.075*sqrt(48/47)) * sqrt(8760)
        self.assertAlmostEqual(stats['point_sharpe'], expected, places=12)
        self.assertAlmostEqual(stats['sharpe_lower_5pct'], expected, places=12)
        self.assertAlmostEqual(stats['max_drawdown_on_grid'], .05, places=12)
        self.assertFalse(result['ranking_allowed'])
        self.assertFalse(result['comparison_config']['applied'])

    def test_frozen_method_keeps_real_values_and_refuses_incomplete_or_runtime_scope(self):
        from copy import deepcopy
        root=Path(__file__).resolve().parents[1]
        current=json.loads((root/'producer/node_research_current.json').read_bytes())
        protocol=pbo.comparison_protocol(json.dumps(current))
        self.assertEqual(protocol['state'],'FROZEN_METHOD_NOT_RANKING')
        self.assertEqual(protocol['metric']['target_volatility'],'0.20')
        self.assertEqual(protocol['metric']['return_grid_and_resampling']['grid_step_seconds'],86400)
        self.assertEqual(protocol['metric']['return_grid_and_resampling']['block_periods'],7)
        self.assertEqual(protocol['data']['is_interval_utc'],['2025-01-01T00:00:00Z','2026-01-01T00:00:00Z'])
        minimum=protocol['budget']['minimum_data_and_compute']
        self.assertEqual((minimum['per_family_recipe_configurations'],minimum['full_evaluation_days_per_recipe'],minimum['minimum_allocated_cpu_seconds_per_family']),(4,365,7200))
        for change in ('window','source','budget','live'):
            bad=deepcopy(current);v=bad['comparison_sprint']
            if change=='window':v['data'].pop('is_interval_utc')
            if change=='source':v['expected_observer_source']={}
            if change=='budget':v['budget']['minimum_data_and_compute']['per_family_recipe_configurations']=0
            if change=='live':v['execution_scope']='LIVE'
            with self.subTest(change=change),self.assertRaises((ValueError,KeyError)):
                pbo.comparison_protocol(json.dumps(bad))

    def test_frozen_native_cli_uses_daily_method_but_never_claims_adoption_or_target_reexecution(self):
        from copy import deepcopy
        from datetime import datetime,timedelta,timezone
        from tests.test_backtest_observation import header,write_stream
        import hashlib
        with tempfile.TemporaryDirectory()as directory:
            trace,spec,run=self.native_case(directory)
            config=json.loads((Path(__file__).resolve().parents[1]/'producer/node_research_current.json').read_text())
            method=config['comparison_sprint'];start=datetime(2025,1,1,tzinfo=timezone.utc)
            end=datetime(2026,1,1,tzinfo=timezone.utc)
            spec['binding']['backtest_observation']=dict(path='/synthetic/frozen/backtest_observation.py',**method['expected_observer_source'])
            spec['binding']['backtest_valuation_grid']=dict(start=start.isoformat(),end=end.isoformat(),step_seconds=86400)
            spec.update(initial_capital_usdt='2500',final_balance_usdt='2525')
            h=header();h.update(start=start.isoformat(),end=end.isoformat(),step_seconds=86400,
                initial_capital_usdt='2500',binding=deepcopy(spec['binding']))
            rows=[h]+[dict(kind='POINT',at=(start+timedelta(days=i)).isoformat(),
                phase='INITIAL' if i==0 else 'FINAL' if i==365 else 'BEFORE_BAR',
                equity_usdt='2500' if i%2==0 else '2525',gaps=[])for i in range(366)]
            write_stream(trace,rows,balance='2525');spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            settings=Path(directory)/'config.json';settings.write_text(json.dumps(config))
            before=trace.read_bytes();process,result=run();self.assertEqual(process.returncode,0,process.stdout+process.stderr)
            self.assertEqual((result['grid_step_seconds'],result['path_statistics']['observations']),(86400,365))
            self.assertEqual(result['path_statistics']['block_periods'],7)
            self.assertEqual(result['normalization_check']['relative_tolerance'],.05)
            self.assertEqual(result['observation'],spec['observation'])
            self.assertFalse(result['normalization_check']['automatic_correction_applied'])
            self.assertFalse(result['comparison_config']['applied']);self.assertFalse(result['ranking_allowed'])
            self.assertEqual(trace.read_bytes(),before)
            spec['binding']['backtest_observation']['sha256']='0'*64
            rows[0]['binding']=deepcopy(spec['binding'])
            write_stream(trace,rows,balance='2525')
            spec['observation'].update(bytes=trace.stat().st_size,sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            process,result=run();self.assertEqual(process.returncode,2)
            self.assertEqual(result['error'],'native_frozen_cutoff_source_or_grid_required')


if __name__ == '__main__':
    unittest.main()
