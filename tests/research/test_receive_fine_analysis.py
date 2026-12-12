"""The receiver accepts one independently pinned TEST export, never a queue claim."""
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from tools import receive_fine_analysis as receiver
from producer import freqai_research as research

sha = research.digest


def encode(obj):
    return json.dumps(obj, sort_keys=True).encode()


class ReceiverTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.export = self.root / 'source.tar'
        self.output = self.root / 'output.tar'
        block, terminal, name = 'b'*64, 'e'*64, 'coarse-panel-' + 'c'*64
        (self.root / 'receipts').mkdir()
        self.receipt = self.root / 'receipts' / (block + '.json')
        raw = encode(dict(block_id=block, status='DONE'))
        self.receipt.write_bytes(raw)
        self.row = dict(block_id=block, status='DONE', receipt_sha256=sha(raw))
        self.log = self.root / 'blocks.jsonl'
        self.log.write_bytes(encode(self.row) + b'\n')
        packet = encode(dict(coarse_original_receipt=sha(raw), coarse_original_block=block,
                             path_members={'1h.json': dict(bytes=3, sha256=sha(b'bar'))}))
        book = 'freeze/coarse-books/' + sha(packet) + '/'
        run = 'records/' + name + '/native_history/'
        plan = book + 'plan-' + 'a'*64 + '.json'
        binding = dict(experiment_id=name, execution_config_sha256=sha(b'{}'),
                       coarse_replay=dict(packet_sha256=sha(packet)), data_sha256={'8h.json': sha(b'fee')})
        execution = dict(argv=['backtesting'], binding=binding,
                         plan=dict(path='/qf/runtime/' + plan, sha256=sha(b'plan')))
        invocation = dict(argv=execution['argv'], input_binding=binding, execution_config_sha256=sha(b'{}'))
        req = dict(schema='qf.fine-analysis-request.v1', packet_sha256=sha(packet), trades=30,
                   execution_config_sha256=sha(b'{}'), archive_sha256=sha(b'zip'), experiment_id=name,
                   invocation_binding=research._core_supply().digest(invocation), fee_multiplier=2,
                   terminal_record_id=terminal, selection_scope='DEVELOPMENT_FINE_ONLY',
                   economic_qualification='NOT_GRANTED')
        req['request_id'] = sha(req)
        policy_path, policy = receiver.bridge._request_selection(self.root, req, 30)
        self.policy = str(policy_path.relative_to(self.root.resolve()))
        self.funding = book + 'futures/8h.json'
        self.files = {
            'freeze/fine-analysis-requests/' + terminal + '.json': encode(req),
            self.policy: research._core_supply().canonical(policy) + b'\n',
            'records/qfthin_research.jsonl': b'{}\n', book + 'PACKET.json': packet,
            book + 'RECEIPT.json': raw, plan: b'plan', self.funding: b'fee',
            book + 'futures/1h.json': b'bar', run + 'REQUEST.json': encode(execution),
            run + 'main.execution.json': b'{}', run + 'config.json': b'{}',
            run + 'main.stderr.txt': b'', run + 'main.stdout.txt': b'',
            run + 'user_data/backtest_results/backtest-result-2026-12-12.zip': b'zip',
        }
        self.meta = dict(block=block, receipt=sha(raw), terminal=terminal, experiment=name,
                         request=req['request_id'], selection=sha(policy))
        self.pins = dict(request=req['request_id'], selection=sha(policy))
        self.pack()

    def pack(self, *, commit=True, duplicate=False):
        with tarfile.open(self.export, 'w') as out:
            def put(path, data):
                info = tarfile.TarInfo(path)
                info.size = len(data)
                out.addfile(info, io.BytesIO(data))
            pins = {}
            for key, value in self.files.items():
                put('runtime/' + key, value)
                pins[key] = [len(value), sha(value)]
            if duplicate:
                put('runtime/' + self.funding, b'fee')
            if commit:
                put('source-evidence.json', encode(dict(self.meta, pins=pins)))
        self.pins['sha256'] = sha(self.export.read_bytes())

    def run_once(self, **override):
        receiver.receive(self.export, self.root, self.output, **(self.pins | override))

    def rejected(self, reason, **override):
        with self.assertRaisesRegex(ValueError, reason):
            self.run_once(**override)
        self.assertFalse(self.output.exists())

    def test_preserves_originals_and_never_replaces_output(self):
        self.run_once()
        raw = self.output.read_bytes()
        with tarfile.open(self.output) as out:
            for key, data in self.files.items():
                self.assertEqual(out.extractfile('runtime/' + key).read(), data)
            self.assertEqual(out.extractfile('runtime/freeze/fine-analysis-sources/coarse/blocks.jsonl').read(),
                             self.log.read_bytes())
        with self.assertRaises(FileExistsError):
            self.run_once()
        self.assertEqual(raw, self.output.read_bytes())
        self.output.unlink()
        self.run_once()
        self.assertEqual(raw, self.output.read_bytes())

    def test_external_pins_and_commit(self):
        for key in ('request', 'selection', 'sha256'):
            self.rejected('digest' if key == 'sha256' else key, **{key: '0'*64})
        self.pack(commit=False)
        self.rejected('commit')

    def test_recomputed_index_cannot_replace_execution_data_or_selection(self):
        old = self.files.pop(self.funding)
        self.pack()
        self.rejected('missing_data')
        self.files[self.funding] = b'other'
        self.pack()
        self.rejected('execution_data')
        self.files[self.funding] = old
        self.files[self.policy] += b' '
        self.pack()
        self.rejected('selection')

    def test_duplicate_and_unrelated_paths(self):
        self.pack(duplicate=True)
        self.rejected('members')
        self.files['state/continuation.json'] = b'{}'
        self.pack()
        self.rejected('paths')

    def test_receipt_and_last_block_record(self):
        self.receipt.write_bytes(b'{}')
        self.rejected('RECEIPT_SHA256_MISMATCH')
        self.log.write_bytes(self.log.read_bytes() + encode(dict(self.row, status='FAILED')) + b'\n')
        self.rejected('fine_receive_receipt')
        self.log.write_bytes(encode(self.row))
        self.rejected('block_state_torn_line')


class PitProjectionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / 'objects').mkdir()
        pool = ['COIN%dUSDT' % i for i in range(30)]
        self.packet = dict(pool=pool, data_start_ms=3600000, data_end_ms=7200000)
        self.tasks = {}
        for symbol in pool + ['OTHERUSDT']:
            data = symbol.encode()
            path = self.root / 'objects' / (sha(data) + '.zip')
            if symbol in pool:
                path.write_bytes(data)
            pin = dict(path=str(path), sha256=sha(data), bytes=len(data))
            self.tasks[symbol] = dict(kind='klines', state='ACQUIRED', symbol=symbol, start_ms=0,
                                      end_ms=7200000, originals=dict(archive=pin))
        self.first = self.tasks[pool[0]]
        self.pin = self.first['originals']['archive']
        self.path = Path(self.pin['path'])
        self.manifest = self.root / 'manifest.json'

    def project(self):
        state = dict(schema='QF_PIT_HISTORY_ACQUISITION_V1', tasks=self.tasks)
        raw = json.dumps(state, sort_keys=True, separators=(',', ':')).encode() + b'\n'
        self.manifest.write_bytes(raw)
        result = receiver.project_pit(self.packet, self.root, sha(raw))
        self.assertEqual(self.manifest.read_bytes(), raw)
        return result

    def test_only_consumed_archives_are_relocated_without_rewriting_host(self):
        result = self.project()
        self.assertEqual(result, self.project())
        self.assertEqual(len(result), 31)
        tasks = json.loads(result[receiver.PREFIX + 'pit/manifest.json'])['tasks']
        self.assertEqual(tasks['OTHERUSDT'], self.tasks['OTHERUSDT'])
        for symbol in self.packet['pool']:
            pin = tasks[symbol]['originals']['archive']
            self.assertTrue(pin['path'].startswith('/qf/runtime/freeze/fine-analysis-sources/pit/objects/'))
            self.assertEqual(result[pin['path'][4:]], symbol.encode())
        with self.assertRaisesRegex(ValueError, 'source_digest'):
            receiver.project_pit(self.packet, self.root, '0'*64)

    def test_bytes_missing_hash_and_link(self):
        self.path.write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'source_digest'):
            self.project()
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, 'source_path'):
            self.project()
        other = self.root / 'copy'
        other.write_bytes(self.first['symbol'].encode())
        self.path.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'source_path'):
            self.project()

    def test_external_path_wrong_length_or_duplicate(self):
        self.pin['path'] = str(self.root / 'other.zip')
        with self.assertRaisesRegex(ValueError, 'archive_path'):
            self.project()
        self.pin['path'] = str(self.path)
        self.pin['bytes'] += 1
        with self.assertRaisesRegex(ValueError, 'archive_length'):
            self.project()
        self.pin['bytes'] -= 1
        self.tasks['duplicate'] = self.first
        with self.assertRaisesRegex(ValueError, 'duplicate_archive'):
            self.project()

    def test_required_window_must_be_covered(self):
        self.first['end_ms'] -= 1
        with self.assertRaisesRegex(ValueError, 'archive_coverage'):
            self.project()
        self.first['end_ms'] = self.packet['data_start_ms']
        with self.assertRaisesRegex(ValueError, 'archive_coverage'):
            self.project()

    def test_different_ledger_rejected_before_accessing_pit(self):
        with self.assertRaisesRegex(ValueError, 'coarse_snapshot'):
            receiver.add_sources({receiver.PREFIX+'coarse/blocks.jsonl': b'first\nsecond\n'},
                                 pit=None, pit_sha256=None, template=None, coarse_config=None,
                                 config_sha256=None, funding_index=None, blocks_sha256=sha(b'first\n'))


class FundingPagesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.pages = {}
        self.entries = []
        for raw in (b'first', b'second'):
            name = sha(raw) + '.json'
            (self.root / name).write_bytes(raw)
            self.pages[receiver.PREFIX + 'funding-pages/' + name] = raw
            self.entries.append(dict(sha256=sha(raw), bytes=len(raw), path='/old/host/unused'))
        self.index = {'BTCUSDT': self.entries, 'UNUSED': []}

    def project(self):
        return receiver.project_funding(['BTCUSDT'], encode(self.index), self.root)

    def test_all_pages_of_selected_symbols_only(self):
        self.assertEqual(self.project(), self.pages)

    def test_missing_symbol_empty_or_repeated_page(self):
        for entries in (None, [], self.entries * 2):
            with self.subTest(entries=entries):
                self.index['BTCUSDT'] = entries
                with self.assertRaisesRegex(ValueError, 'funding'):
                    self.project()

    def test_malformed_pins_and_wrong_length(self):
        for change in (dict(sha256='../other'), dict(bytes=True), dict(bytes=4),
                       dict(bytes=8_000_001), dict(bytes=0)):
            with self.subTest(change=change):
                self.index['BTCUSDT'] = [self.entries[0] | change]
                with self.assertRaisesRegex(ValueError, 'funding'):
                    self.project()

    def test_missing_changed_and_linked_objects(self):
        path = self.root / (sha(b'second') + '.json')
        path.write_bytes(b'second'[::-1])
        with self.assertRaisesRegex(ValueError, 'funding'):
            self.project()
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'funding'):
            self.project()
        other = self.root / 'elsewhere'
        other.write_bytes(b'second')
        path.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'funding'):
            self.project()

    def test_duplicate_json_keys_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            receiver.project_funding(['BTCUSDT'], b'{"BTCUSDT":[],"BTCUSDT":[]}', self.root)

    def test_source_mode_uses_packet_index_and_publishes_only_when_complete(self):
        from unittest.mock import patch
        from producer import expression_renderer_research_v1 as renderer

        index = self.root / 'index.json'
        index.write_bytes(encode(self.index))
        config = self.root / 'config.json'
        config.write_bytes(b'{}')
        packet = dict(pool=['BTCUSDT'], exact_funding_index_sha256=sha(index.read_bytes()))
        original = {'book/PACKET.json': encode(packet), receiver.PREFIX + 'coarse/blocks.jsonl': b'log'}
        sources = dict(pit=None, pit_sha256=None, template=config, coarse_config=config,
                       config_sha256=sha(b'{}'), funding_index=index, blocks_sha256=sha(b'log'),
                       funding_pages=self.root)
        out = self.root / 'received.tar'
        with patch.object(receiver, 'join', side_effect=lambda *_: original.copy()), \
                patch.object(receiver, 'project_pit', return_value={}), \
                patch.object(renderer, 'TEMPLATE_SHA256', sha(b'{}')):
            index.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, 'source_digest'):
                receiver.receive(None, None, out, sources=sources)
            self.assertFalse(out.exists())
            index.write_bytes(encode(self.index))
            last = self.root / (sha(b'second') + '.json')
            last.unlink()
            with self.assertRaisesRegex(ValueError, 'funding'):
                receiver.receive(None, None, out, sources=sources)
            self.assertFalse(out.exists())
            last.write_bytes(b'second')
            receiver.receive(None, None, out, sources=sources)
        with tarfile.open(out) as result:
            self.assertEqual(result.extractfile(receiver.PREFIX + 'funding-index.json').read(), index.read_bytes())
            for name, raw in self.pages.items():
                self.assertEqual(result.extractfile(name).read(), raw)
