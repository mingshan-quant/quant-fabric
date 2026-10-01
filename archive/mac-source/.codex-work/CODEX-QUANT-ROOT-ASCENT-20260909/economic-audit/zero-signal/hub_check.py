"""Small read-only source/loader check; run via run_hub.py, never on Worker."""
import inspect
import subprocess


def check(snapshot, computation):
    import io
    from unittest.mock import patch
    from freqtrade.configuration import TimeRange
    from freqtrade.data.dataprovider import DataProvider
    import freqtrade.data.dataprovider as dp_module
    from freqtrade.data.history.datahandlers.jsondatahandler import JsonDataHandler
    from freqtrade.enums import CandleType, RunMode
    from freqtrade.exchange import Exchange
    from freqtrade.exchange.binance import Binance
    from freqtrade.data.converter.converter import clean_ohlcv_dataframe

    native_modules = [dp_module, inspect.getmodule(JsonDataHandler),
                      inspect.getmodule(JsonDataHandler.ohlcv_load),
                      inspect.getmodule(clean_ohlcv_dataframe), inspect.getmodule(Exchange),
                      inspect.getmodule(Binance)]
    import freqtrade
    checkout = Path(freqtrade.__file__).resolve().parent.parent
    commit = subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip()
    assert commit == '9f10e357a93c1dcf10c2a2b367659214d89c073e'
    native_pins = {}
    for mod in native_modules:
        path = Path(mod.__file__).resolve()
        rel = str(path.relative_to(checkout))
        raw = path.read_bytes()
        committed = subprocess.check_output(['git', '-C', str(checkout), 'show', commit + ':' + rel])
        assert raw == committed, ('tracked_source_drift', rel)
        native_pins[str(path)] = hashlib.sha256(raw).hexdigest()
    assert Exchange._ft_has_default['funding_fee_timeframe'] == '1h'
    assert 'funding_fee_timeframe' not in Binance._ft_has
    assert 'funding_fee_timeframe' not in Binance._ft_has_futures

    class MemoryJson(JsonDataHandler):
        def _ohlcv_load(self, pair, timeframe, timerange, candle_type):
            assert pair == 'BNB/USDT:USDT' and timeframe == '1h'
            key = 'funding' if candle_type == CandleType.FUNDING_RATE else 'ohlcv'
            # Same native JSON normalization, dtype and date conversion, without disk extraction.
            data = pd.read_json(io.StringIO(json.dumps(snapshot['rows'][key])), orient='values')
            data = self._normalize_columns(data, pair, candle_type)
            from freqtrade.data.history.datahandlers.jsondatahandler import get_candle_dtypes
            data = data.astype(dtype=get_candle_dtypes(candle_type))
            data['date'] = pd.to_datetime(data['date'], unit='ms', utc=True).dt.as_unit('ms')
            return data

    handler = MemoryJson(Path('/__audit_in_memory_only__'))
    loads = []

    def memory_load(**kwargs):
        kwargs.pop('datadir')
        kwargs.pop('data_format')
        loads.append({'timeframe': kwargs['timeframe'], 'candle_type': str(kwargs['candle_type']),
                      'start_ms': kwargs['timerange'].startts * 1000,
                      'end_ms': kwargs['timerange'].stopts * 1000})
        return handler.ohlcv_load(**kwargs)

    config = {'runmode': RunMode.BACKTEST, 'timerange': '20260401-20260701',
              'startup_candle_count': 240, 'timeframe': '1h', 'dataformat_ohlcv': 'json',
              'datadir': Path('/__audit_in_memory_only__'), 'candle_type_def': CandleType.FUTURES}
    exchange = SimpleNamespace(get_option=lambda name: Exchange._ft_has_default[name])
    with patch.object(dp_module, 'load_pair_history', memory_load):
        provider = DataProvider(config, exchange)
        funding = provider.get_pair_dataframe('BNB/USDT:USDT', '1h', candle_type='funding_rate')
        prices = provider.get_pair_dataframe('BNB/USDT:USDT', '1h', candle_type='futures')
        result = indicators(snapshot['executed_strategy_source'], prices, funding)
    window = result[result.date >= pd.Timestamp(START, unit='ms', tz='UTC')]
    assert len(funding) == 303 and len(prices) == 2424 and len(window) == 2184
    assert int(window.carry_rate.notna().sum()) == 2184
    assert int(window.enter_short.eq(1).sum() + window.enter_long.eq(1).sum()) == 0

    source_checks = {}
    for component in snapshot['manifest']['components']:
        rel = component['source']['source_path']
        # Public market inputs only; the parent directory's name is not permission to read outcomes.
        assert rel.startswith('15_strategy_lab/oos_semivariance_20260819/data/binanceusdm/futures/BNB_USDT_USDT-1h-')
        path = Path('/opt/quant-fabric') / rel
        assert path.stat().st_size < 500_000
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == component['source']['source_sha256']
        data = pd.read_feather(path, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
        dates = pd.to_datetime(data.date, utc=True)
        data = data[(dates >= pd.Timestamp(SOURCE_START, unit='ms', tz='UTC')) &
                    (dates < pd.Timestamp(END, unit='ms', tz='UTC'))]
        assert len(data) <= 2592
        converted = [[int(pd.Timestamp(r.date).value // 1_000_000), *[float(getattr(r, c)) for c in ('open', 'high', 'low', 'close', 'volume')]] for r in data.itertuples()]
        expected = snapshot['rows'][component['component']]
        assert converted == expected, ('source_mapping_diff', rel)
        source_checks[rel] = {'sha256': digest, 'file_bytes': path.stat().st_size,
                              'window_rows': len(data), 'all_six_columns_exact': True,
                              'timestamp_snap_needed_in_window': False,
                              'zero_open_rows': sum(r[1] == 0 for r in converted)}
    return {'commit': commit, 'pandas': pd.__version__, 'source_pins': native_pins,
            'loader_scope': 'Actual Hub 2026.8 native DataProvider/handler with in-memory bound JSON; no engine or Worker-memory claim',
            'loader_calls': loads, 'funding_after_native_startup_trim': len(funding),
            'price_after_native_startup_trim': len(prices), 'research_valid_funding_hours': 2184,
            'entry_signals': 0, 'research_rows': 2184, 'source_mapping': source_checks,
            'recompute': computation}
