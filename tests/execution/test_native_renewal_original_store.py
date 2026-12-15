"""Renewal training-original store: the installed source pins, the per-export bundle directory, and the exact
export and fit-metadata bytes that original_training_sha256 hashes. Files live in a temporary directory and the fit
verifier is a stand-in; nothing here trains, renews, or reaches a venue or order."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from executor import native_renewal_custody as R
from producer.contract_v1 import ContractError, canonical, sha256

OBSERVER, TRAINER = 'a' * 64, 'b' * 64
PAIR, OTHER = 'ETH/USDT:USDT', 'BTC/USDT:USDT'


class Store(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()
        os.chmod(self.directory, 0o755)
        self.owner = os.geteuid()
        self.root = self.directory / 'native_fit_originals'
        self.root.mkdir(mode=0o755)
        os.chmod(self.root, 0o755)
        self.pins = {'schema_version': 1, 'observer_source_sha256': OBSERVER, 'trainer_source_sha256': TRAINER}
        self.write(self.root / 'source_pins.json', json.dumps(self.pins).encode())
        self.exports = {PAIR: self.bundle('c', PAIR), OTHER: self.bundle('d', OTHER)}
        self.fits = []
        self.fit_error = None

        def verified_fit(raw, export, *, observer_source_sha256):
            self.fits.append((raw, export['pair'], observer_source_sha256))
            if self.fit_error is not None:
                raise self.fit_error
        p = patch.object(R, 'verified_fit', verified_fit)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def write(path, raw, mode=0o644):
        path.write_bytes(raw)
        os.chmod(path, mode)

    def bundle(self, letter, pair):
        export = {'export_sha256': letter * 64, 'pair': pair,
                  'sources': {'freqai/QFMultiTargetRegressor.py': TRAINER}}
        folder = self.root / export['export_sha256']
        folder.mkdir(mode=0o755)
        os.chmod(folder, 0o755)
        self.write(folder / 'export.json', json.dumps(export).encode())
        self.write(folder / 'metadata.json', ('{"fit":"%s"}' % pair).encode())
        return export

    def expected(self, exports=None):
        exports = self.exports if exports is None else exports
        originals = {}
        for pair, export in exports.items():
            folder = self.root / export['export_sha256']
            originals[pair] = {'export_sha256': sha256((folder / 'export.json').read_bytes()),
                               'metadata_sha256': sha256((folder / 'metadata.json').read_bytes())}
        return sha256(canonical({'source_pins': self.pins, 'originals': originals}))

    def digest(self, exports=None, **kw):
        return R.original_training_sha256(self.directory, self.owner, self.exports if exports is None else exports,
                                          **kw)

    def refused(self, reason, exports=None, **kw):
        with self.assertRaises(ContractError) as caught:
            self.digest(exports, **kw)
        self.assertEqual(str(caught.exception), reason)


class OriginalTrainingSha256(Store):
    def test_exact_store_bytes_are_hashed_with_the_installed_pins(self):
        self.assertEqual(self.digest(), self.expected())
        self.assertEqual(sorted(self.fits), sorted([(b'{"fit":"%s"}' % p.encode(), p, OBSERVER) for p in self.exports]))

    def test_the_export_original_bytes_are_hashed_not_a_re_encoding(self):
        before = self.digest()
        path = self.root / self.exports[PAIR]['export_sha256'] / 'export.json'
        raw = path.read_bytes()
        self.write(path, raw + b'\n')
        after = self.digest()
        self.assertEqual(after, self.expected())
        self.assertNotEqual(after, before)

    def test_order_of_exports_does_not_matter(self):
        self.assertEqual(list(self.exports), [PAIR, OTHER])
        self.assertEqual(self.digest(), self.expected())
        self.assertEqual(self.digest(dict(reversed(list(self.exports.items())))), self.expected())
        self.assertEqual([pair for _, pair, _ in self.fits], [OTHER, PAIR, OTHER, PAIR])

    def test_digest_covers_each_pair_and_the_metadata_bytes(self):
        whole = self.digest()
        self.assertNotEqual(self.digest({PAIR: self.exports[PAIR]}), whole)
        self.write(self.root / ('c' * 64) / 'metadata.json', b'{"fit":"changed"}')
        self.assertNotEqual(self.digest(), whole)

    def test_matching_observer_pin_is_accepted_and_other_is_refused(self):
        self.assertEqual(self.digest(observer_pin=OBSERVER), self.expected())
        self.refused('live_renewal_training_source_pins', observer_pin='e' * 64)

    def test_no_exports_is_refused(self):
        self.refused('live_renewal_original_custody', exports={})

    def test_source_pins_must_be_the_exact_policy(self):
        bad = ({'schema_version': 2}, {'schema_version': True}, {'schema_version': '1'},
               {'observer_source_sha256': 'A' * 64}, {'trainer_source_sha256': 'b' * 63},
               {'observer_source_sha256': 7}, {'extra': 1})
        for change in bad:
            self.write(self.root / 'source_pins.json', json.dumps(dict(self.pins, **change)).encode())
            self.refused('live_renewal_training_source_pins')
        for key in sorted(R._POLICY):
            pins = dict(self.pins)
            del pins[key]
            self.write(self.root / 'source_pins.json', json.dumps(pins).encode())
            self.refused('live_renewal_training_source_pins')
        self.write(self.root / 'source_pins.json', b'[1]')
        self.refused('live_renewal_training_source_pins')
        text = json.dumps(self.pins)
        self.write(self.root / 'source_pins.json', ('{"schema_version": 2, ' + text[1:]).encode())
        with self.assertRaises(ContractError):
            self.digest()

    def test_unprotected_source_pins_are_refused(self):
        os.chmod(self.root / 'source_pins.json', 0o664)
        self.refused('native_profile_protected_source')

    def test_store_directory_must_be_a_protected_physical_directory(self):
        os.chmod(self.root, 0o775)
        self.refused('live_renewal_original_custody')
        os.chmod(self.root, 0o757)
        self.refused('live_renewal_original_custody')
        os.chmod(self.root, 0o755)
        with self.assertRaises(ContractError) as caught:
            R.original_training_sha256(self.directory, self.owner + 1, self.exports)
        self.assertEqual(str(caught.exception), 'live_renewal_original_custody')

    def test_symlinked_store_is_refused(self):
        real = self.directory / 'real'
        self.root.rename(real)
        self.root.symlink_to(real)
        self.refused('live_renewal_original_custody')

    def test_store_parent_reached_through_a_link_is_refused(self):
        link = self.directory.parent / (self.directory.name + '-link')
        link.symlink_to(self.directory)
        self.addCleanup(link.unlink)
        with self.assertRaises(ContractError) as caught:
            R.original_training_sha256(link, self.owner, self.exports)
        self.assertEqual(str(caught.exception), 'live_renewal_original_custody')

    def test_missing_store_or_bundle_is_reported_missing(self):
        self.refused('live_renewal_training_original_missing',
                     exports={PAIR: dict(self.exports[PAIR], export_sha256='f' * 64)})
        (self.root / ('c' * 64) / 'metadata.json').unlink()
        self.refused('live_renewal_training_original_missing')

    def test_bundle_must_be_a_protected_directory(self):
        os.chmod(self.root / ('c' * 64), 0o775)
        self.refused('live_renewal_original_custody')

    def test_bundle_that_is_a_file_is_refused(self):
        folder = self.root / ('c' * 64)
        for name in ('export.json', 'metadata.json'):
            (folder / name).unlink()
        folder.rmdir()
        self.write(folder, b'{}')
        self.refused('live_renewal_original_custody')

    def test_bundle_name_must_be_a_hex_export_digest(self):
        for pin in ('C' * 64, 'c' * 63, '../' + 'c' * 61):
            self.refused('live_renewal_training_source_pins',
                         exports={PAIR: dict(self.exports[PAIR], export_sha256=pin)})

    def test_export_must_come_from_the_pinned_trainer(self):
        export = dict(self.exports[PAIR], sources={'freqai/QFMultiTargetRegressor.py': 'e' * 64})
        self.refused('live_renewal_training_source_pins', exports={PAIR: export})

    def test_stored_export_must_equal_the_requested_export(self):
        self.refused('live_renewal_export_original_changed', exports={PAIR: dict(self.exports[PAIR], extra=1)})
        self.assertEqual(self.fits, [])

    def test_fit_verifier_refusal_is_kept_and_other_failures_are_changed_originals(self):
        self.fit_error = ContractError('fixture_fit')
        self.refused('fixture_fit')
        for error in (ValueError('x'), KeyError('x'), TypeError('x'), OSError('x'), AttributeError('x'),
                      IndexError('x'), RecursionError('x')):
            self.fit_error = error
            self.refused('live_renewal_training_original_changed')

    def test_oversized_metadata_or_malformed_export_is_refused(self):
        folder = self.root / ('c' * 64)
        kept = (folder / 'metadata.json').read_bytes()
        self.write(folder / 'metadata.json', b'x' * 1_000_001)
        self.refused('native_profile_protected_source')
        self.write(folder / 'metadata.json', kept)
        self.write(folder / 'export.json', b'x' * 64_001)
        self.refused('native_profile_protected_source')
        self.write(self.root / ('c' * 64) / 'export.json', b'not json')
        self.refused('live_renewal_training_original_changed')

    def test_other_failures_are_not_hidden(self):
        self.fit_error = RuntimeError('fixture')
        with self.assertRaises(RuntimeError):
            self.digest()


if __name__ == '__main__':
    unittest.main()
