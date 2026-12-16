"""Recover a recorded selection without creating a current BY handoff."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from producer import expression_renderer_research_v1 as renderer
from qf.research.fine import fine_analysis_bridge as bridge

# This module is collected before the older top-level research tests. Use
# the runner's own import name and restore the caller's path on return.
with patch.object(sys, 'path', [str(Path(__file__).resolve().parents[2] / 'tools'), *sys.path]):
    import run_research_block as blocks


def line(row):
    return json.dumps(row, sort_keys=True).encode() + b'\n'


class HistoricalSelection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.block = 'a' * 64
        self.question = 'b' * 64
        self.selected = dict(id=self.question, expr='close', quantile=0.2,
                             rebalance=168, status='COMPLETE')
        spec = dict(generator='test', min_n=4, pool=['a', 'b', 'c', 'd'],
                    window=['first', 'last'], funding_mark_source=blocks.EXACT_FUNDING_MARKS)
        self.receipt = dict(block_id=self.block, status='DONE', spec=spec,
                            effective_ids=[self.question], output=dict(rows=[self.selected]))
        self.file = self.root / 'receipts' / (self.block + '.json')
        self.file.parent.mkdir()
        self.file.write_bytes(line(self.receipt))
        pin = hashlib.sha256(self.file.read_bytes()).hexdigest()
        best = dict(question_id=self.question, expr='close', quantile=0.2, rebalance=168)
        row = dict(block_id=self.block, status='DONE', spec=spec, p=0.00001, best=best,
                   receipt_sha256=pin, finished_utc='2026-01-01T00:00:00Z')
        self.log = self.root / 'blocks.jsonl'
        self.log.write_bytes(line(row))
        self.listings = self.root / 'survivors.jsonl'
        entry, prefix, stamp = blocks.first_by_listings(line(row))[self.block]
        self.entry = dict(entry, listed_prefix=prefix, listed_utc=stamp)
        self.listings.write_bytes(line(self.entry))
        self.packet = dict(question_id=self.question, coarse_original_receipt=pin,
                           coarse_original_block=self.block)

    def run_selection(self, **extra):
        raw = line(self.packet)
        request = dict(packet_sha256=hashlib.sha256(raw).hexdigest(), **extra)
        with (patch.object(bridge, 'request_for_terminal', return_value=request),
              patch.object(renderer, 'render', side_effect=lambda **kw: kw['selected'])):
            return renderer.render_from_original(root=self.root, coarse_state=self.root,
                    experiment_id='original', packet_bytes=raw, template_bytes=b'template')

    @patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='1')
    def test_original_listing_only_no_handoff_or_write(self):
        before = self.log.read_bytes()
        self.assertEqual(self.run_selection(), self.selected)
        self.assertEqual(self.log.read_bytes(), before)
        self.assertFalse((self.root / 'handoff.json').exists())

    @patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='1')
    def test_missing_duplicate_wrong_prefix_and_wrong_question(self):
        for values in ([], [self.entry, self.entry], [dict(self.entry, question_id='other')],
                       [dict(self.entry, listed_prefix={'bytes': 1, 'sha256': 'f'*64})],
                       [dict(self.entry, quantile=0.3)]):
            with self.subTest(rows=len(values)):
                self.listings.write_bytes(b''.join(map(line, values)))
                with self.assertRaises(ValueError):
                    self.run_selection()
        self.listings.unlink()
        with self.assertRaises(ValueError):
            self.run_selection()

    @patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='1')
    def test_receipt_and_symlink(self):
        self.file.write_bytes(line(self.receipt) + b' ')
        with self.assertRaisesRegex(ValueError, 'RECEIPT_SHA256_MISMATCH'):
            self.run_selection()
        self.file.write_bytes(line(self.receipt))
        other = self.root / 'other'
        self.listings.rename(other)
        self.listings.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'expression_history_source'):
            self.run_selection()

    def test_development_and_resident_keep_original_route(self):
        for resident, offline, flags in [('1', '1', {'selection_scope': 'DEVELOPMENT_FINE_ONLY'}),
                                         ('1', '0', {}), ('0', '1', {})]:
            with (patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT=resident, QF_NATIVE_TEST_OFFLINE_ONCE=offline),
                  patch.object(blocks, 'fine_book_source', side_effect=ValueError('existing route')) as read):
                with self.assertRaisesRegex(ValueError, 'existing route'):
                    self.run_selection(**flags)
                self.assertEqual(read.call_args.kwargs['development_receipt'], self.packet['coarse_original_receipt'])

    @patch.dict(os.environ, QF_NATIVE_TEST_RESIDENT='1', QF_NATIVE_TEST_OFFLINE_ONCE='1')
    def test_unlisted_legacy_uses_original_development_verifier_only_if_absent(self):
        verified = (dict(block_id=self.block, spec=self.receipt['spec']),
                    self.file.read_bytes(), None, self.selected)
        self.listings.write_bytes(line(dict(self.entry, block_id='c'*64)))
        with patch.object(blocks, 'fine_book_source', return_value=verified) as read:
            self.assertEqual(self.run_selection(), self.selected)
            read.assert_called_once_with(self.root, self.question,
                                         development_receipt=self.packet['coarse_original_receipt'])
            read.reset_mock()
            for bad in (line(self.entry)*2, line(dict(self.entry, question_id='other')),
                        line(dict(self.entry, quantile=0.3))):
                self.listings.write_bytes(bad)
                with self.assertRaises(ValueError):
                    self.run_selection()
            read.assert_not_called()
