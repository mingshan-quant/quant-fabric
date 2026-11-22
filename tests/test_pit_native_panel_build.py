"""13-peer actual _build/prepare path; Host OS/SDK launch remain explicit boundaries."""
import gzip
import json
from pathlib import Path
import unittest

import test_native_history_host_contract as fixtures
from producer import freqai_historical_run as N


class WiderPanelBuild(unittest.TestCase):
    def test_thirteen_peer_inputs_reach_the_original_host_request_and_config(self):
        fixture = fixtures.HostContract()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        pairs = [f'P{i:02d}/USDT:USDT' for i in range(13)]
        plan = fixture.plan
        identity = plan['recipe_identity']
        identity.update(strategy='QFHistoricalPanel',timeframe='1h',pairs=pairs,
                        lookback_hours=168,rebalance_hours=24)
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
        self.assertEqual(config['exchange']['pair_whitelist'],pairs)
        self.assertEqual(config['max_open_trades'],13)
        self.assertEqual(len(request['binding']['data_sha256']),39)
        # These empty fixtures establish request construction, never a backtest,
        # dataset qualification, trade fill or economic PASS.


if __name__ == '__main__':
    unittest.main()
