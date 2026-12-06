import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from producer import expression_startup_identity_research_v1 as B


class BindingTest(unittest.TestCase):
    def test_real_code_filename_and_packet_binding(self):
        with tempfile.TemporaryDirectory() as name:
            source = Path(name).resolve()/'strategy.py'
            source.write_text('class Strategy:\n def __init__(self):\n  self.startup_candle_count=168\n')
            scope = {}; exec(compile(source.read_bytes(), str(source), 'exec'), scope)
            strategy = scope['Strategy']()
            pairs = tuple(f'COIN{i}/USDT:USDT' for i in range(30))
            strategy.panel_spec = SimpleNamespace(warmup_hours=168, expression='expr', rebalance_hours=168, pairs=pairs)
            packet = json.dumps({'pool':[f'COIN{i}USDT' for i in range(30)],'expression':'expr','period_hours':168}).encode()
            args = dict(strategy=strategy, source_path=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), packet_bytes=packet, packet_sha256=hashlib.sha256(packet).hexdigest())
            self.assertEqual(B.bind_loaded_strategy(**args)['startup_hours'], 168)
            strategy.startup_candle_count = 167
            with self.assertRaisesRegex(ValueError, 'startup_instance_changed'): B.bind_loaded_strategy(**args)
            strategy.startup_candle_count = 168
            with self.assertRaisesRegex(ValueError, 'startup_packet_changed'): B.bind_loaded_strategy(**dict(args, packet_bytes=b'{}'))
            source.write_text(source.read_text()+'# changed\n')
            with self.assertRaisesRegex(ValueError, 'startup_source_changed'): B.bind_loaded_strategy(**args)

if __name__ == '__main__': unittest.main()
