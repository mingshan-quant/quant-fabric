"""Projection equality is exact while permitting harmless JSON formatting."""
import unittest
from unittest.mock import patch
from producer import expression_input_research_v1 as Expression
from qf.research.fine import fine_analysis_bridge as Bridge
from producer.expression_input_research_v1 import _same_json
import input_versions as Inputs

class InputProjectionSemantics(unittest.TestCase):
 def test_numeric_json_reencoding_and_changed_cells(self):
  self.assertTrue(_same_json([[1,1.0,2.5]],[[1.0,1,2.5]]))
  self.assertFalse(_same_json([[1.0]],[[True]]))
  self.assertFalse(_same_json([[2.5]],[[2.500000000000001]]))
  self.assertFalse(_same_json([[float('nan')]],[[float('nan')]]))
  self.assertFalse(_same_json({'a':1},{'b':1}))

 def test_other_valid_template_cannot_replace_the_published_strategy(self):
  render = {'identity':{'request_id':'same-terminal'}, 'source_sha256':'new-strategy'}
  context = {'manifest':{'identity':{'expression_analysis_originals':{'strategy_sha256':'old-strategy'}}},
             'config':{}}
  with (patch.object(Expression.Renderer, 'render_from_original', return_value=render),
        patch.object(Bridge, 'request_for_terminal', return_value={'request_id':'same-terminal'}),
        patch.object(Inputs, 'resolve', return_value=context)):
   with self.assertRaisesRegex(ValueError, 'expression_input_published_strategy_changed'):
    Expression.bind_original(root='/unused', coarse_state='/unused', experiment_id='same-terminal',
                             packet_bytes=b'{}', template_bytes=b'new-template',
                             input_version='old-version', funding_index_path='/unused')


class AnalysisFundingProjection(unittest.TestCase):
    """Exercise the binder with verified events and both frozen file shapes."""

    def setUp(self):
        import hashlib
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from producer import research_funding_clock as Funding

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.name = 'BTC_USDT_USDT-1h-funding_rate.json'
        self.events = [(3600006, 0.0001, 50.), (7200001, -0.0002, 60.)]
        self.original = [[t, r, r, r, r, 0.] for t, r, _ in self.events]
        self.hourly = [[3600000, 0.0001], [7200000, -0.0002]]
        self.source = dict(matched_existing=True, rate_types=['Regular'], archive_parent={'pages': [1]})
        self.identity = dict(analysis_only=True, analysis_publication_contract='MULTIPARENT_FUNDING_V1',
                             expression_analysis_originals={'strategy_sha256': 'strategy'}, files={self.name: {}})
        self.manifest = dict(identity=self.identity, download_receipt={'funding_completion': {self.name: self.source}})
        self.record = dict(source_name=self.name, start_ms=3600000, end_ms=10800000,
                           time_resolution_contract='EXACT_MS_V1')
        self.pair = 'BTC/USDT:USDT'
        cfg = self.root/'records/sample/native_history/config.json'
        cfg.parent.mkdir(parents=True)
        cfg.write_bytes(b'{"fee":0.002}')
        self.request = dict(request_id='req', packet_sha256='book', terminal_record_id='terminal',
                            execution_config_sha256=hashlib.sha256(cfg.read_bytes()).hexdigest())
        self.raw = self.root/'freeze/coarse-books/book/futures'/self.name
        self.published = self.root/'futures'/self.name
        for path in (self.raw, self.published):
            path.parent.mkdir(parents=True)
        self.index = self.root/'index.json'
        self.page = self.root/'page.json'
        self.write_index()
        rendered = dict(identity=dict(request_id='req', spec={'pairs': [self.pair]}),
                        source_sha256='strategy', source='test')
        context = dict(manifest=self.manifest, config=dict(datadir=str(self.root), fee=0.001))
        for obj, name, value in [
            (Expression.Renderer, 'render_from_original', rendered),
            (Bridge, 'request_for_terminal', self.request), (Inputs, 'resolve', context),
            (Funding, 'make_binding', {'pairs': {self.pair: self.record}}),
            (Funding, 'load_events', {self.pair: self.events}),
        ]:
            self.enterContext(patch.object(obj, name, return_value=value))

    def write_index(self):
        import json
        self.page.write_text(json.dumps([dict(fundingTime=t, fundingRate=r, markPrice=m)
                                         for t, r, m in self.events]))
        self.index.write_text(json.dumps({'BTCUSDT': [self.pin(self.page)]}))
        self.identity['funding_archive_index_sha256'] = self.pin(self.index)['sha256']
        self.source['archive_parent']['index'] = self.pin(self.index)

    @staticmethod
    def pin(path):
        import hashlib
        data = path.read_bytes()
        return dict(path=str(path), bytes=len(data), sha256=hashlib.sha256(data).hexdigest())

    def bind(self):
        import json
        self.raw.write_text(json.dumps(self.original))
        self.published.write_text(json.dumps(self.hourly))
        self.identity['files'][self.name] = self.pin(self.published)
        packet = dict(path_members={self.name: self.pin(self.raw)}, source_fee_per_side=0.001,
                      exact_funding_index_sha256=self.pin(self.index)['sha256'])
        return Expression.bind_original(root=self.root, coarse_state=None, experiment_id='sample',
                                        packet_bytes=json.dumps(packet).encode(), template_bytes=b'',
                                        input_version='v', funding_index_path=self.index)

    def test_both_views_proved_by_same_events(self):
        proof = self.bind()
        self.assertEqual(proof['qualification'], 'NOT_GRANTED')
        self.assertEqual(proof['data_projection'], {'byte_equal': 0, 'semantic_equal': 1})

    def test_mutations_even_with_new_file_digests(self):
        for table in (self.original, self.hourly):
            for column in range(len(table[0])):
                old = table[0][column]
                for wrong in (old + 1, True, False):
                    with self.subTest(width=len(table[0]), column=column, wrong=wrong):
                        table[0][column] = wrong
                        with self.assertRaisesRegex(ValueError, 'expression_input_projection_changed'):
                            self.bind()
                        table[0][column] = old
            for altered in (table[::-1], table[:-1], table + [table[-1]], [table[0][:-1], table[1]]):
                with self.subTest(width=len(table[0])), self.assertRaises(ValueError):
                    with patch.object(self, 'original' if table is self.original else 'hourly', altered):
                        self.bind()

    def test_no_scope_expansion(self):
        for obj, key, bad in [
            (self.identity, 'analysis_only', 1), (self.identity, 'analysis_publication_contract', 'legacy'),
            (self.source, 'matched_existing', False), (self.source, 'archive_parent', None),
            (self.source, 'rate_types', ['Special']), (self.record, 'source_name', 'other'),
            (self.record, 'time_resolution_contract', None),
        ]:
            with self.subTest(key=key), patch.dict(obj, {key: bad}), self.assertRaises(ValueError):
                self.bind()

    def test_clock_collision_even_if_rates_cancel(self):
        self.events[1] = (3600010, -0.0001, 60.)
        self.original[1] = [3600010] + [-0.0001]*4 + [0]
        self.write_index()
        for rows in ([[3600000, 0]], [[3600000, 0.0001], [3600000, -0.0001]]):
            self.hourly = rows
            with self.assertRaisesRegex(ValueError, 'expression_input_projection_changed'):
                self.bind()

    def test_parent_digest_and_integer_timestamps_are_required(self):
        for obj, key in ((self.identity, 'funding_archive_index_sha256'),
                         (self.source['archive_parent']['index'], 'sha256')):
            with patch.dict(obj, {key: 'a'*64}), self.assertRaises(ValueError):
                self.bind()
        for table in (self.original, self.hourly):
            stamp = table[0][0]
            table[0][0] = float(stamp)
            with self.assertRaises(ValueError):
                self.bind()
            table[0][0] = stamp

    def test_archive_corruption_is_never_accepted(self):
        self.page.write_bytes(b'[]')
        with self.assertRaisesRegex(ValueError, 'expression_input_funding_page_changed'):
            self.bind()
        self.page.unlink()
        with self.assertRaises(FileNotFoundError):
            self.bind()

    def test_original_sdk_preimage_still_authoritative(self):
        import json
        path = self.root/'sdk.json'
        path.write_text(json.dumps(self.original))
        self.source['original_sdk_projection'] = dict(self.pin(path), path='sdk.json')
        self.assertEqual(self.bind()['data_projection']['byte_equal'], 1)
        path.write_bytes(b'[]')
        with self.assertRaisesRegex(ValueError, 'expression_input_projection_changed'):
            self.bind()
