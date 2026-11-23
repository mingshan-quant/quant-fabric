"""Frozen joint research profiles and rendered callbacks on a known price path."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'core/producer'))
import continuing_plan as C


class TwoDayMomentum(unittest.TestCase):
    def test_frozen_profiles_and_confirmed_entry(self):
        dates = pd.date_range('2025-01-01', periods=120, freq='h', tz='UTC')
        frames = {pair: pd.DataFrame({'date': dates, 'close': 100., 'volume': 1.})
                  for pair in ('BTC/USDT:USDT', 'ETH/USDT:USDT')}
        pair = 'BTC/USDT:USDT'
        frames[pair].loc[[23, 47, 71, 95, 119], 'close'] = [110., 100., 120., 130., 100.]
        ids = set()
        methods = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/C.NODE_RESEARCH_PATH
            path.parent.mkdir()
            previous = None
            for arm in ('raw', 'agreement'):
                path.write_bytes((ROOT/'producer/research_profiles'/f'csm_two_day_{arm}.json').read_bytes())
                cfg = C.next_node_research(root, previous)
                frozen = root/C.freeze_node_research(root, cfg)
                method = json.loads(frozen.read_bytes())['comparison_sprint']
                self.assertEqual(method.pop('arm'), f'csm_two_day_{arm}')
                methods.append(method)
                # Changing the decision rule changes the frozen research identity.
                modified = deepcopy(cfg['value'])
                modified['comparison_sprint']['retain_if'] = 'different outcome rule'
                self.assertNotEqual(C.S.digest(C.S.canonical(modified) + b'\n'), cfg['sha256'])
                self.assertIsNone(C.next_node_research(root, cfg))
                previous = cfg
                members = C.research_catalogue(root, dict(research_configuration=cfg['value'],
                    manifest={'identity': {'research_configuration': cfg}}, input_version='fixture'))['identity']['members']
                self.assertEqual(len(members), 1)
                self.assertEqual(members[0]['execution_pairs'], list(frames))
                ids.add(members[0]['mechanism_semantic_sha256'])
                namespace = {}
                sdk = ModuleType('freqtrade.strategy')
                sdk.IStrategy = object
                with patch.dict(sys.modules, {'freqtrade': ModuleType('freqtrade'), 'freqtrade.strategy': sdk}):
                    exec(C.research_strategy(members[0]['row'], 'Probe', cfg['value']), namespace)
                strategy = namespace['QFThinProbe']()
                strategy.dp = SimpleNamespace(get_pair_dataframe=lambda pair, timeframe: frames[pair])
                def signals():
                    f = strategy.populate_indicators(frames[pair].copy(), {'pair': pair})
                    return strategy.populate_entry_trend(f, {})
                output = signals()
                self.assertEqual(output.loc[[71, 95], 'enter_long'].tolist(), [int(arm == 'raw'), 1])
                self.assertEqual(output.loc[119, 'enter_short'], int(arm == 'raw'))
                if arm == 'agreement':
                    frames[pair].loc[96:, 'close'] = 30.
                    self.assertEqual(signals().loc[95, 'enter_long'], 1)
                    frames['ETH/USDT:USDT'].loc[55, 'volume'] = 0.
                    self.assertEqual(signals().loc[95, 'enter_long'], 0)
        self.assertEqual(len(ids), 2)
        self.assertEqual(methods[0], methods[1])
