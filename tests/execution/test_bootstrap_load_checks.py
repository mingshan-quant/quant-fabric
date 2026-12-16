"""Refusals in the sandboxed bootstrap's load-time checks.

Temporary files, synthetic strategy objects and patched /proc reads only:
no Freqtrade process, venue, keys or orders.
"""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import hashlib, json, tempfile, unittest

import pandas as pd

from executor import freqtrade_bootstrap as B


def refused(case, fn, reason, kind=RuntimeError):
    with case.assertRaises(kind) as caught:
        fn()
    case.assertEqual(str(caught.exception), reason)


class ReadJson(unittest.TestCase):
    def test_bound_duplicates_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'x.json'
            path.write_text('{"a": 1}')
            self.assertEqual(B.read_json(path), {'a': 1})
            for raw, reason in (('{"a": 1, "a": 2}', 'duplicate_key'), ('{"a": NaN}', 'nonfinite'),
                                ('{"a": Infinity}', 'nonfinite'), ('{"a": "' + 'x' * 50_000 + '"}', 'bounded_control_required')):
                with self.subTest(reason=reason, size=len(raw)):
                    path.write_text(raw)
                    refused(self, lambda: B.read_json(path), reason, ValueError)
            path.write_text('[' + ' ' * (50_000 - 2) + ']')
            self.assertEqual(B.read_json(path), [])
            path.write_text('[' + ' ' * (50_001 - 2) + ']')
            refused(self, lambda: B.read_json(path), 'bounded_control_required', ValueError)


class Parameters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root / 'strategies').mkdir()
        self.side = self.root / 'strategies/strategy.json'
        self.param = NS(space='buy', load=True, value=7)
        self.strategy = NS(_ft_params_from_file={}, buy_period=self.param,
                           enumerate_parameters=lambda: [('buy_period', self.param)],
                           minimal_roi={0: 0.1}, stoploss=-0.05, max_open_trades=1, trailing_stop=False)

    def verify(self, mode, version='2026.10'):
        binding = {'params_mode': mode, 'params_sha256': hashlib.sha256(self.side.read_bytes()).hexdigest()
                   if self.side.exists() else None, 'freqtrade_version_required': version}
        return B.verify_loaded_parameters(binding, self.strategy, None, input_root=self.root)

    def test_modes_and_sidecar(self):
        self.assertIsNone(self.verify('DEFAULTS'))
        refused(self, lambda: self.verify('OTHER'), 'unknown_parameter_mode')
        self.side.write_text('{}')
        refused(self, lambda: self.verify('DEFAULTS'), 'unexpected_parameter_sidecar')
        params = {'params': {'buy': {'buy_period': 7}}}
        self.side.write_text(json.dumps(params))
        self.strategy._ft_params_from_file = params['params']
        self.assertIsNone(self.verify('OFFICIAL_SIDECAR'))
        binding = {'params_mode': 'OFFICIAL_SIDECAR', 'params_sha256': 'f' * 64}
        refused(self, lambda: B.verify_loaded_parameters(binding, self.strategy, None, input_root=self.root),
                'loaded_sidecar_hash_mismatch')
        link = self.root / 'real.json'; self.side.rename(link); self.side.symlink_to(link)
        refused(self, lambda: self.verify('OFFICIAL_SIDECAR'), 'loaded_sidecar_hash_mismatch')
        self.side.unlink(); link.rename(self.side)
        self.strategy._ft_params_from_file = {}
        refused(self, lambda: self.verify('OFFICIAL_SIDECAR'), 'loaded_strategy_parameters_mismatch')
        self.strategy._ft_params_from_file = params['params']; self.param.value = 8
        refused(self, lambda: self.verify('OFFICIAL_SIDECAR'), 'loaded_strategy_parameter_value_mismatch')
        refused(self, lambda: self.verify('OFFICIAL_SIDECAR', '2026.11'), 'loaded_strategy_parameter_value_mismatch')
        self.assertIsNone(self.verify('OFFICIAL_SIDECAR', '2026.9'))  # older engines keep metadata-only checks

    VALIDATOR = (b"import json\n"
                 b"class FrozenMetadataError(Exception):\n    pass\n"
                 b"CHECKED = []\n"
                 b"def projection(raw, source, name):\n"
                 b"    value = json.loads(raw)\n"
                 b"    if value.get('fail'):\n        raise FrozenMetadataError(value['fail'])\n"
                 b"    return {'class': name, 'params': value, 'source_bytes': len(source)}\n"
                 b"def check_loaded(strategy, metadata):\n    strategy.checked = metadata\n")

    def frozen(self, raw=b'{"buy_period": 7}', **changes):
        (self.root / 'params.json').write_bytes(raw)
        (self.root / 'qf_source_frozen_params.py').write_bytes(self.VALIDATOR)
        source = self.root / 'S.py'; source.write_bytes(b'class S: pass\n')
        binding = {'params_mode': 'SOURCE_FROZEN_METADATA', 'strategy_class': 'S',
                   'params_sha256': hashlib.sha256(raw).hexdigest(),
                   'source_frozen_validator_sha256': hashlib.sha256(self.VALIDATOR).hexdigest(),
                   'source_frozen_metadata': {'class': 'S', 'params': json.loads(raw), 'source_bytes': 14}}
        binding.update(changes)
        return lambda: B.verify_loaded_parameters(binding, self.strategy, source, input_root=self.root)

    def test_source_frozen_metadata_inputs_are_pinned(self):
        self.assertIsNone(self.frozen()())
        self.assertEqual(self.strategy.checked['params'], {'buy_period': 7})
        refused(self, self.frozen(params_sha256='f' * 64), 'source_frozen_input_hash_mismatch')
        refused(self, self.frozen(source_frozen_validator_sha256='f' * 64), 'source_frozen_input_hash_mismatch')
        refused(self, self.frozen(source_frozen_metadata={'class': 'S'}), 'source_frozen_binding_mismatch')
        refused(self, self.frozen(raw=b'{"fail": "shape"}'), 'source_frozen_shape')
        for name in ('params.json', 'qf_source_frozen_params.py'):
            with self.subTest(link=name):
                call = self.frozen()
                path = self.root / name; real = self.root / ('real-' + name)
                path.rename(real); path.symlink_to(real)
                refused(self, call, 'source_frozen_input_hash_mismatch')
                path.unlink(); path.mkdir()
                refused(self, call, 'source_frozen_input_hash_mismatch')
                path.rmdir(); real.unlink()
        call = self.frozen(); self.side.write_text('{}')
        refused(self, call, 'unexpected_parameter_sidecar')

    def test_parameter_values(self):
        check = lambda values: B.verify_parameter_values(self.strategy, values)
        self.assertIsNone(check({'buy': {'buy_period': 7}}))
        for name, change in (('space', lambda: setattr(self.param, 'space', 'sell')),
                             ('load', lambda: setattr(self.param, 'load', 1)),
                             ('detached', lambda: setattr(self.strategy, 'buy_period', NS(**vars(self.param)))),
                             ('value', lambda: setattr(self.param, 'value', 6))):
            with self.subTest(name):
                self.setUp(); change()
                refused(self, lambda: check({'buy': {'buy_period': 7}}), 'loaded_strategy_parameter_value_mismatch')
        self.setUp()
        refused(self, lambda: check({'buy': {'missing': 7}}), 'loaded_strategy_parameter_value_mismatch')
        special = 'loaded_strategy_special_parameter_mismatch'
        self.assertIsNone(check({'stoploss': {'stoploss': -0.05}, 'max_open_trades': {'max_open_trades': 1}}))
        refused(self, lambda: check({'stoploss': {'stoploss': -0.04}}), special)
        refused(self, lambda: check({'stoploss': {'other': -0.05}}), special)
        refused(self, lambda: check({'stoploss': {'max_open_trades': 1}}), special)  # wrong field, equal value
        self.strategy.stoploss = -1
        refused(self, lambda: check({'stoploss': {'stoploss': float('inf')}}), special)  # only trade count is unlimited
        self.strategy.stoploss = -0.05
        refused(self, lambda: check({'max_open_trades': {'max_open_trades': -1}}), special)
        refused(self, lambda: check({'max_open_trades': {'max_open_trades': 2}}), special)
        self.strategy.max_open_trades = float('inf')
        self.assertIsNone(check({'max_open_trades': {'max_open_trades': -1}}))
        refused(self, lambda: check({'max_open_trades': {'max_open_trades': 3}}), special)
        self.strategy.max_open_trades = -1
        self.assertIsNone(check({'max_open_trades': {'max_open_trades': float('inf')}}))
        self.assertIsNone(check({'trailing': {'trailing_stop': False}}))
        refused(self, lambda: check({'trailing': {'trailing_stop': True}}), special)
        refused(self, lambda: check({'trailing': {'other': False}}), special)
        refused(self, lambda: check({'trailing': {'stoploss': -0.05}}), special)
        self.assertIsNone(check({'roi': {'0': '0.10'}}))
        self.assertIsNone(check({'roi': {'00': 0.1}}))  # minutes compare as integers
        refused(self, lambda: check({'roi': {'0': '0.1000000000000000000001'}}), special)  # and rates as decimals
        for roi in ({'0': 0.2}, {'1': 0.1}, {'x': 0.1}, {'0': 0.1, '5': 0}):
            with self.subTest(roi=roi):
                refused(self, lambda: check({'roi': roi}), special)
        self.strategy.minimal_roi = {'zero': 0.1}
        refused(self, lambda: check({'roi': {'0': 0.1}}), special)


class Forecast(unittest.TestCase):
    def test_cached_forecast(self):
        row = {'qf_frozen_model_version': 'm-1', '&-return_60m': '0.25', 'do_predict': 1}
        self.assertEqual(B._cached_forecast(row, '&-return_60m'),
                         {'model_version': 'm-1', 'target': '&-return_60m', 'prediction': 0.25, 'do_predict': 1})
        self.assertEqual(B._cached_forecast({**row, 'do_predict': 0}, '&-return_60m')['do_predict'], 0)
        for name, change in (('model', {'qf_frozen_model_version': 'm 1'}), ('model type', {'qf_frozen_model_version': 1}),
                             ('model long', {'qf_frozen_model_version': 'm' * 97}), ('nan', {'&-return_60m': 'nan'}),
                             ('inf', {'&-return_60m': float('inf')}), ('text', {'&-return_60m': 'x'}),
                             ('ready', {'do_predict': 2}), ('ready none', {'do_predict': None})):
            with self.subTest(name):
                self.assertIsNone(B._cached_forecast({**row, **change}, '&-return_60m'))
        self.assertIsNone(B._cached_forecast({'qf_frozen_model_version': 'm', 'do_predict': 1}, '&-return_60m'))
        self.assertIsNotNone(B._cached_forecast({**row, 'qf_frozen_model_version': 'm' * 96}, '&-return_60m'))

    def test_analysis_cursor(self):
        at = datetime(2026, 11, 15, tzinfo=timezone.utc)
        frames = {
            'ETH/USDT:USDT': (pd.DataFrame([{'date': at, 'enter_long': 1, 'enter_short': 0,
                                             'qf_commission_quote_status': 'fee_unknown'}]), at),
            'SOL/USDT:USDT': (pd.DataFrame([{'date': at.replace(tzinfo=None)}]), at),
            'BTC/USDT:USDT': (pd.DataFrame(), at),
            'XRP/USDT:USDT': (pd.DataFrame([{'date': at, 'qf_commission_quote_status': 'bad status!'}]), None),
            'ADA/USDT:USDT': (pd.DataFrame([{'date': at}]), at.replace(tzinfo=None)),
            'DOT/USDT:USDT': (pd.DataFrame([{'date': at, 'qf_commission_quote_status': ''}]), at),
        }
        bot = NS(strategy=NS(timeframe='5m'), dataprovider=NS(get_analyzed_dataframe=lambda pair, tf: frames[pair]))
        out = B.analysis_cursor(bot, list(frames))
        self.assertEqual(out['timeframe'], '5m')
        eth, sol, btc, xrp, ada, dot = (out['pairs'][p] for p in frames)
        self.assertNotIn('commission_signal_suppression', dot)  # an empty status suppresses nothing
        self.assertIsNone(ada['cache_updated_at'])
        self.assertEqual(eth, {'state': 'OBSERVED', 'candle_open_at': '2026-11-15T00:00:00Z',
                               'cache_updated_at': '2026-11-15T00:00:00Z', 'enter_long': 1, 'enter_short': 0,
                               'commission_signal_suppression': 'fee_unknown'})
        self.assertEqual(sol, {'state': 'UNKNOWN', 'error': 'ValueError'})
        self.assertEqual(btc, {'state': 'EMPTY'})
        self.assertEqual((xrp['cache_updated_at'], xrp['enter_long'], xrp['commission_signal_suppression']),
                         (None, None, 'UNKNOWN'))


class NativeMapping(unittest.TestCase):
    def setUp(self):
        self.files = {'/proc/self/uid_map': '65532 0 1\n', '/proc/self/gid_map': '65532 0 1\n',
                      '/proc/sys/kernel/overflowuid': '65534\n', '/proc/sys/kernel/overflowgid': '65534\n',
                      '/proc/self/mountinfo': '1 2 0:1 / /input ro,nosuid - x y ro\n2 2 0:1 / /control ro - x y ro\n'}
        self.uid = 65532

    def owner(self):
        files = self.files

        class FakePath:
            def __init__(self, path): self.path = path
            def read_bytes(self): return files[self.path].encode()
        with patch.object(B, 'Path', FakePath), patch.object(B.os, 'getuid', lambda: self.uid), \
                patch.object(B.os, 'getgid', lambda: 65532):
            return B.native_control_owner()

    def test_mapping(self):
        self.assertEqual(self.owner(), 65534)
        self.uid = 0
        refused(self, self.owner, 'native_mapping_worker_uid')
        for name, path, text, reason in (
                ('uid map', '/proc/self/uid_map', '0 0 4294967295\n', 'native_mapping_unexpected'),
                ('gid map', '/proc/self/gid_map', '65532 0 1\n65533 1 1\n', 'native_mapping_unexpected'),
                ('map bound', '/proc/self/uid_map', 'x' * 4097, 'native_mapping_bound'),
                ('overflow uid', '/proc/sys/kernel/overflowuid', '65533\n', 'native_mapping_overflow_changed'),
                ('overflow gid', '/proc/sys/kernel/overflowgid', '65533\n', 'native_mapping_overflow_changed'),
                ('mount record', '/proc/self/mountinfo', '1 2 0:1 / /input\n', 'native_mount_record'),
                ('overflow both', '/proc/sys/kernel/overflowuid', '65533\n', None),
                ('control rw', '/proc/self/mountinfo', '1 2 0:1 / /input ro - x\n2 2 0:1 / /control rw - x\n',
                 'native_mapping_readonly_mounts_required'),
                ('control both', '/proc/self/mountinfo', '1 2 0:1 / /input ro - x\n2 2 0:1 / /control ro,rw - x\n',
                 'native_mapping_readonly_mounts_required'),
                ('input missing', '/proc/self/mountinfo', '2 2 0:1 / /control ro - x\n',
                 'native_mapping_readonly_mounts_required')):
            with self.subTest(name):
                self.setUp(); self.files[path] = text
                if reason is None:
                    self.files['/proc/sys/kernel/overflowgid'] = text
                refused(self, self.owner, reason or 'native_mapping_overflow_changed')
        self.setUp(); self.files['/proc/self/uid_map'] = '65532 0 1' + ' ' * 4086 + '\n'
        self.assertEqual(len(self.files['/proc/self/uid_map']), 4096)
        self.assertEqual(self.owner(), 65534)
        self.files['/proc/self/uid_map'] = '65532 0 1' + ' ' * 4087 + '\n'
        refused(self, self.owner, 'native_mapping_bound')
        self.setUp(); self.files['/proc/self/mountinfo'] = '1 2 0:1 / /input ro - x\n2 2 0:1 / /control ro - x\n' + 'x' * 65537
        refused(self, self.owner, 'native_mapping_bound')


if __name__ == '__main__':
    unittest.main()
