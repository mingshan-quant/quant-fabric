"""13-peer actual _build/prepare path; Host OS/SDK launch remain explicit boundaries."""
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_native_history_host_contract as fixtures
from qf.research import freqai_historical_run as N
from producer import research_funding_clock as funding


class WiderPanelBuild(unittest.TestCase):
    def test_thirteen_peer_inputs_reach_the_original_host_request_and_config(self):
        fixture = fixtures.HostContract()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        pairs = [f'P{i:02d}/USDT:USDT' for i in range(13)]
        plan = fixture.plan
        identity = plan['recipe_identity']
        identity.update(strategy='QFHistoricalPanel',timeframe='1h',pairs=pairs,
                        lookback_hours=168,rebalance_hours=24,volatility_stake_cap=True)
        for key in ('pair','fast','slow'):
            identity.pop(key)
        plan['data_files'] = {}
        for pair in pairs:
            for suffix in ('1h-futures','1h-mark','1h-funding_rate'):
                name = pair.replace('/','_').replace(':','_')+'-'+suffix+'.json.gz'
                path = fixture.data/'futures'/name
                path.write_bytes(gzip.compress(b'[]',mtime=0))
                plan['data_files'][name] = fixture.pin(path,path=False)
        identity['data_sha256'] = {k:v['sha256'] for k,v in plan['data_files'].items()}
        plan['source_files'].pop('producer/historical_trend_strategy.py')
        plan['source_files']['producer/historical_panel_strategy.py'] = fixture.pin(
            fixture.root/'producer/historical_panel_strategy.py',path=False)
        fixture.write(fixture.plan_path,plan)
        fixture.spec['inputs']['plan'] = fixture.pin(fixture.plan_path)
        fixture.register()
        pointer = N.prepare(fixture.root,fixture.name,fixture.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        config = json.loads((Path(pointer['request']['path']).parent/'config.json').read_bytes())
        self.assertEqual(config['qf_panel_history']['pairs'],pairs)
        self.assertIs(config['qf_panel_history']['volatility_stake_cap'], True)
        self.assertEqual(config['exchange']['pair_whitelist'],pairs)
        self.assertEqual(config['max_open_trades'],13)
        self.assertEqual(len(request['binding']['data_sha256']),39)
        # These empty fixtures establish request construction, never a backtest,
        # dataset qualification, trade fill or economic PASS.


class PriorYearPanel(unittest.TestCase):
    def make_plan(self, *, missing_peer_hour=False, funding_ends_at_cutoff=False,
                  missing_settlement=False, wrong_projection=False, window=None,
                  missing_cutoff=False, cutoff_delay_ms=0, variable=False, omit_variable_event=False):
        fixture = fixtures.HostContract()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        start, end = window or (datetime(2024, 1, 1, tzinfo=timezone.utc),
                                datetime(2025, 1, 1, tzinfo=timezone.utc))
        hour = 3_600_000
        start_ms, end_ms = (int(t.timestamp()) * 1000 for t in (start, end))
        pairs = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
        plan = fixture.plan
        identity = plan['recipe_identity']
        identity.update(strategy='QFHistoricalPanel', timeframe='1h', pairs=pairs,
                        lookback_hours=720, rebalance_hours=168,
                        timerange=f'{start:%Y%m%d}-{end:%Y%m%d}',
                        funding_interval_hours=dict.fromkeys(pairs, 8))
        for key in ('pair', 'fast', 'slow'):
            identity.pop(key)
        grid = dict(start=start.isoformat(), end=end.isoformat(), step_seconds=86400)
        plan.update(backtest_valuation_grid=grid, warmup_bars=721, data_files={})
        plan['source_files'].pop('producer/historical_trend_strategy.py')
        for source in ('producer/historical_panel_strategy.py', 'producer/research_funding_clock.py'):
            plan['source_files'][source] = fixture.pin(fixture.root/source, path=False)
        fixture.stack.enter_context(patch.object(funding, '__file__',
            str(fixture.root/'producer/research_funding_clock.py')))
        streams = {}
        funding_start = start_ms - 24 * hour
        funding_end = end_ms + (0 if funding_ends_at_cutoff else 8 * hour if cutoff_delay_ms else 1)
        for pair in pairs:
            coin = pair.split('/')[0]
            prefix = coin + '_USDT_USDT-'
            times = list(range(funding_start, end_ms, 8 * hour))
            if not funding_ends_at_cutoff and not (missing_cutoff and coin == 'ETH'):
                times.append(end_ms + (cutoff_delay_ms if coin == 'ETH' else 0))
            if missing_settlement:
                times.pop(len(times) // 2)
            archives = []
            if variable and coin == 'ETH':
                identity['funding_interval_hours'][pair] = 'ARCHIVE_EXACT'
                transitional = times[4] - 2 * hour + 7
                times.insert(4, transitional)
                per_month = {}
                for t in times:
                    token = datetime.fromtimestamp(t / 1000, timezone.utc).strftime('%Y-%m')
                    per_month.setdefault(token, []).append(t)
                for token, exact_times in per_month.items():
                    name = f'{coin}USDT-fundingRate-{token}'
                    relative = f'public-funding/{coin}USDT/{name}.zip'
                    archive_path = fixture.data / relative
                    archive_path.parent.mkdir(parents=True, exist_ok=True)
                    body = 'calc_time,funding_interval_hours,last_funding_rate\n'
                    body += ''.join(f'{t},8,0.001\n' for t in exact_times)
                    with ZipFile(archive_path, 'w') as archive:
                        archive.writestr(name + '.csv', body)
                    archives.append(dict(fixture.pin(archive_path, path=False), path=relative))
                if omit_variable_event:
                    times.remove(transitional)
            for suffix, warmup in (('1h-futures', 721), ('1h-mark', 24)):
                rows = [[t, 100, 100, 100, 100, int(t < end_ms)]
                        for t in range(start_ms - warmup * hour, end_ms + 1, hour)]
                if missing_peer_hour and coin == 'ETH' and suffix == '1h-futures':
                    rows.pop(10)
                name = prefix + suffix + '.json.gz'
                path = fixture.data/'futures'/name
                path.write_bytes(gzip.compress(json.dumps(rows).encode(), mtime=0))
                plan['data_files'][name] = fixture.pin(path, path=False)
            name = prefix + '1h-funding_rate.json'
            path = fixture.data/'futures'/(name + '.gz')
            projected = [[t // hour * hour, .001] for t in times]
            if wrong_projection and coin == 'ETH':
                projected[200][1] = .002
            path.write_bytes(gzip.compress(json.dumps(projected).encode(), mtime=0))
            plan['data_files'][path.name] = fixture.pin(path, path=False)
            pages = []
            cursor = funding_start
            for partition in (times[:1000], times[999:] if len(times) >= 1000 else []):
                if not partition:
                    continue
                relative = f'public-funding/{coin}USDT/{cursor}.json'
                page = fixture.data/relative
                fixture.write(page, [dict(symbol=coin+'USDT', fundingTime=t, rateType='Regular',
                                          fundingRate='0.001', markPrice='100') for t in partition])
                pages.append(dict(fixture.pin(page, path=False), path=relative, rows=len(partition)))
                cursor = partition[-1]
            streams[name] = dict(pages=pages,
                rows=len(times), event_count=len(times), verified_original_events=True,
                event_identity=funding.EVENT_IDENTITY, start_ms=funding_start, end_ms=funding_end,
                rate_types=['Regular'], raw_replay_required=False)
            if archives:
                streams[name]['official_settlement_archives'] = archives
        original = fixture.data/'MANIFEST.json'
        fixture.write(original, dict(download_receipt=dict(funding_completion=streams)))
        plan['raw_funding_manifest'] = fixture.pin(original)
        identity['raw_funding_manifest_sha256'] = plan['raw_funding_manifest']['sha256']
        identity['data_sha256'] = {k:v['sha256'] for k,v in plan['data_files'].items()}
        fixture.write(fixture.plan_path, plan)
        fixture.spec['inputs']['plan'] = fixture.pin(fixture.plan_path)
        return fixture, end_ms

    def test_frozen_subannual_panel_reaches_native_preparation(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        fixture, cutoff = self.make_plan(window=(start, end))
        fixture.spec.update(as_of=end.isoformat(), ready_at=end.isoformat())
        fixture.register()
        pointer = N.prepare(fixture.root, fixture.name, fixture.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        contract = request['binding']['research_funding_clock']['contract']
        self.assertEqual([rows[-1][0] for rows in funding.load_events(contract).values()],
                         [cutoff, cutoff])
        self.assertEqual(request['argv'][request['argv'].index('--timerange')+1],
                         '20260201-20260228')

    def test_exact_variable_funding_survives_native_prepare_and_rejects_an_omission(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 3, tzinfo=timezone.utc)
        for omit in (False, True):
            with self.subTest(omit=omit):
                fixture, _ = self.make_plan(window=(start, end), variable=True, omit_variable_event=omit)
                fixture.spec.update(as_of=end.isoformat(), ready_at=end.isoformat())
                fixture.register()
                if omit:
                    with self.assertRaisesRegex(ValueError, 'historical_panel_funding_archive_mismatch'):
                        N.prepare(fixture.root, fixture.name, fixture.spec)
                else:
                    pointer = N.prepare(fixture.root, fixture.name, fixture.spec)
                    request = json.loads(Path(pointer['request']['path']).read_bytes())
                    events = funding.load_events(request['binding']['research_funding_clock']['contract'])
                    self.assertEqual(len(events['ETH/USDT:USDT']), len(events['BTC/USDT:USDT']) + 1)
                    self.assertEqual([t for t, _, _ in events['ETH/USDT:USDT'] if t % 1000],
                                     [int(start.timestamp()) * 1000 + 6 * 3_600_000 + 7])

    def test_funded_panel_rejects_a_missing_cutoff_with_a_consistent_manifest(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        fixture, _ = self.make_plan(window=(start, end), missing_cutoff=True)
        fixture.spec.update(as_of=end.isoformat(), ready_at=end.isoformat())
        fixture.register()
        with self.assertRaisesRegex(ValueError, 'historical_panel_funding_coverage'):
            N.prepare(fixture.root, fixture.name, fixture.spec)
        self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_immature_short_panel_without_raw_funding_is_rejected_before_preparation(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        fixture, _ = self.make_plan(window=(start, end))
        del fixture.plan['raw_funding_manifest']
        del fixture.plan['recipe_identity']['raw_funding_manifest_sha256']
        del fixture.plan['source_files']['producer/research_funding_clock.py']
        fixture.write(fixture.plan_path, fixture.plan)
        fixture.spec.update(as_of=start.isoformat(), ready_at=start.isoformat())
        fixture.spec['inputs']['plan'] = fixture.pin(fixture.plan_path)
        fixture.register()
        with self.assertRaisesRegex(ValueError, 'historical_frozen_recipe'):
            N.prepare(fixture.root, fixture.name, fixture.spec)
        self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_panel_sdk_exit_charges_exact_but_not_late_cutoff(self):
        from types import SimpleNamespace
        from freqtrade.enums import TradingMode
        from freqtrade.exchange import Exchange
        from freqtrade.optimize.backtesting import Backtesting
        from freqtrade.persistence import LocalTrade

        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        fixture, cutoff = self.make_plan(window=(start, end), cutoff_delay_ms=3)
        as_of = end + timedelta(hours=8)
        fixture.spec.update(as_of=as_of.isoformat(), ready_at=as_of.isoformat())
        fixture.register()
        pointer = N.prepare(fixture.root, fixture.name, fixture.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        contract = request['binding']['research_funding_clock']['contract']
        self.assertEqual([rows[-1][0] for rows in funding.load_events(contract).values()],
                         [cutoff, cutoff + 3])
        with patch.object(Backtesting, '_load_bt_data_detail'):
            adapter = funding.install(contract)
            try:
                engine = Backtesting.__new__(Backtesting)
                engine.config = {'datadir': str(fixture.data)}
                engine.pairlists = SimpleNamespace(whitelist=list(contract['pairs']))
                engine.exchange = Exchange.__new__(Exchange)
                engine.exchange._exchange_ws = None
                engine.trading_mode = TradingMode.FUTURES
                engine._load_bt_data_detail()
                for pair, close_profit in zip(contract['pairs'], (-.2, 0.)):
                    trade = LocalTrade(pair=pair, amount=2., is_short=False,
                                       open_date=end-timedelta(hours=1), open_rate=100.,
                                       stake_amount=200., fee_open=0., fee_close=0.,
                                       exchange='binance', trading_mode=TradingMode.FUTURES)
                    engine._run_funding_fees(trade, end, force=True)
                    self.assertAlmostEqual(trade.calc_profit(100.), close_profit)
                    engine._run_funding_fees(trade, end+timedelta(milliseconds=3), force=True)
                    self.assertAlmostEqual(trade.calc_profit(100.), -.2)
            finally:
                adapter['restore']()

    def test_extended_funding_proof_cannot_read_past_as_of_or_into_reserved_data(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        for defect, reason in (('as_of', 'historical_window_not_mature'),
                               ('reserved', 'historical_panel_reserved_window')):
            with self.subTest(defect=defect):
                fixture, _ = self.make_plan(window=(start, end), cutoff_delay_ms=3)
                as_of = end if defect == 'as_of' else end + timedelta(hours=8)
                fixture.spec.update(as_of=as_of.isoformat(), ready_at=as_of.isoformat())
                fixture.register()
                interval = (end+timedelta(milliseconds=1), end+timedelta(hours=1))
                reserved = {'proof-tail': interval} if defect == 'reserved' else {}
                with patch('continuing_plan.research_reserved_windows', return_value=reserved):
                    with patch.object(funding, 'make_binding') as bind:
                        with self.assertRaisesRegex(ValueError, reason):
                            N.prepare(fixture.root, fixture.name, fixture.spec)
                        bind.assert_not_called()
                self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_frozen_subannual_panel_keeps_maturity_funding_and_reserved_checks(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        end = datetime(2026, 2, 28, tzinfo=timezone.utc)
        for defect, cause in (
            ('maturity', 'historical_window_not_mature'),
            ('missing_settlement', 'historical_panel_funding_coverage'),
            ('reserved', 'historical_panel_reserved_window'),
        ):
            with self.subTest(defect=defect):
                fixture, _ = self.make_plan(window=(start, end),
                                            missing_settlement=defect == 'missing_settlement')
                as_of = end - timedelta(seconds=1) if defect == 'maturity' else end
                fixture.spec.update(as_of=as_of.isoformat(), ready_at=as_of.isoformat())
                fixture.register()
                blocked = (start - timedelta(hours=721), start - timedelta(hours=720))
                reserved = {'warmup-fixture': blocked} if defect == 'reserved' else {}
                with patch('continuing_plan.research_reserved_windows', return_value=reserved):
                    with self.assertRaisesRegex(ValueError, cause):
                        N.prepare(fixture.root, fixture.name, fixture.spec)
                self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_earlier_civil_year_binds_every_peer_and_exact_cutoff_settlement(self):
        fixture, cutoff = self.make_plan()
        fixture.register()
        pointer = N.prepare(fixture.root, fixture.name, fixture.spec)
        request = json.loads(Path(pointer['request']['path']).read_bytes())
        contract = request['binding']['research_funding_clock']['contract']
        self.assertEqual(set(contract['pairs']), {'BTC/USDT:USDT', 'ETH/USDT:USDT'})
        self.assertEqual([rows[-1][0] for rows in funding.load_events(contract).values()], [cutoff, cutoff])
        self.assertEqual(request['argv'][request['argv'].index('--timerange')+1], '20240101-20250101')

    def test_earlier_panel_rejects_missing_inputs_even_if_they_are_all_pinned(self):
        for defect, error in (('missing_peer_hour', 'historical_trend_candle_coverage'),
                              ('funding_ends_at_cutoff', 'historical_panel_funding_window'),
                              ('missing_settlement', 'historical_panel_funding_coverage'),
                              ('wrong_projection', 'historical_panel_funding_projection')):
            with self.subTest(defect=defect):
                fixture, _ = self.make_plan(**{defect: True})
                fixture.register()
                with self.assertRaisesRegex(ValueError, error):
                    N.prepare(fixture.root, fixture.name, fixture.spec)
                self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_2025_exact_panel_rejects_a_2024_raw_funding_stream(self):
        fixture, _ = self.make_plan()
        fixture.plan['recipe_identity']['timerange'] = '20250101-20260101'
        fixture.write(fixture.plan_path, fixture.plan)
        fixture.spec['inputs']['plan'] = fixture.pin(fixture.plan_path)
        fixture.register()
        with self.assertRaisesRegex(ValueError, 'historical_panel_funding_window'):
            N.prepare(fixture.root, fixture.name, fixture.spec)
        self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())

    def test_reserved_panel_preheat_rejects_the_request_before_preparation(self):
        fixture, _ = self.make_plan()
        fixture.register()
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        blocked = (start - timedelta(hours=700), start - timedelta(hours=699))
        with patch('continuing_plan.research_reserved_windows', return_value={'preheat-fixture': blocked}):
            with self.assertRaisesRegex(ValueError, 'historical_panel_reserved_window'):
                N.prepare(fixture.root, fixture.name, fixture.spec)
        self.assertFalse((fixture.root/'records'/fixture.name/'native_history').exists())


if __name__ == '__main__':
    unittest.main()
