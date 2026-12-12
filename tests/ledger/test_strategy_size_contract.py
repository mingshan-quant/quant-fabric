"""The signed package member contract governs strategy size at Hub intake."""
import hashlib
import io
import json
import unittest
import zipfile

from executor.intake_v1 import unpack, validate_contents
from producer.contract_v1 import ContractError


class StrategySizeContract(unittest.TestCase):
    def files(self, size):
        evidence = dict.fromkeys(('data_interval','data_sha256','fee_basis','funding_basis',
                                  'profit','max_drawdown','walk_forward','double_cost',
                                  'lookahead','recursive','generated_at'), 'SYNTHETIC')
        evidence.update(freqtrade_version='2026.11', trade_count=1, decision='TEST')
        config = dict(pairs=['BTC/USDT:USDT'], timeframe='1h', trading_mode='futures',
                      margin_mode='isolated', leverage_max=1)
        return {'strategy.py': b'#' * size, 'params.json': b'{}',
                'config_fragment.json': json.dumps(config).encode(),
                'evidence.json': json.dumps(evidence).encode()}

    def package(self, files):
        manifest = {'test': True, 'files': {name: {'bytes': len(raw),
                    'sha256': hashlib.sha256(raw).hexdigest()} for name, raw in files.items()}}
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            for name, raw in files.items(): z.writestr(name, raw)
            z.writestr('manifest.json', json.dumps(manifest).encode())
        return out.getvalue()

    def test_member_boundaries_and_integrity(self):
        for size in (50_000, 50_001, 50_828, 1_000_000):
            with self.subTest(size=size):
                manifest, files = unpack(self.package(self.files(size)))
                self.assertEqual(validate_contents(manifest, files)['file_hashes'], 'PASS')
                files['strategy.py'] = files['strategy.py'][:-1]
                with self.assertRaisesRegex(ContractError, 'file_bytes_or_hash'):
                    validate_contents(manifest, files)
        with self.assertRaisesRegex(ContractError, 'zip_entry_boundary'):
            unpack(self.package(self.files(1_000_001)))


if __name__ == '__main__':
    unittest.main()
