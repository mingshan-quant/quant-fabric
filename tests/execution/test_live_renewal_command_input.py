"""The renewal receipt command passes on only a well-formed capture document.

live_ctl.renewal_command checks the six identity arguments (a 40-hex source
commit, four lower-case SHA-256 values and a live run id), reads at most
1.5 MB per authorized pair of strict JSON from the stream, and needs a
schema 1 document with exactly four fields whose original hash is the pinned
one.  Its captures must be a non-empty map of authorized USD-M pairs, each a
pair of base64 texts.  Only then does it call the controller, with the
decoded bytes.  A recording stand-in replaces the controller; no store, key,
network or order.
"""
from base64 import b64encode
import io
from pathlib import Path
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor import live_ctl  # noqa: E402
from producer.contract_v1 import AUTHORIZED_USDM_PAIRS, ContractError, canonical  # noqa: E402

SOURCE = 'c' * 40
DIGEST, ORIGINAL, PREVIOUS, RECORD = ('1' * 64, '2' * 64, '3' * 64, '4' * 64)
RUN = 'live-' + '5' * 32
PAIR = 'BTC/USDT:USDT'


class Recorder:
    def __init__(self):
        self.calls = []

    def renewal_receipt(self, *args):
        self.calls.append(args)
        return {'receipt': len(self.calls)}


def text(raw):
    return b64encode(raw).decode()


class RenewalCommandInput(unittest.TestCase):
    def setUp(self):
        self.controller = Recorder()

    def args(self, **change):
        values = dict(source=SOURCE, digest=DIGEST, original=ORIGINAL, previous_digest=PREVIOUS,
                      previous_run=RUN, previous_record=RECORD)
        values.update(change)
        return tuple(values[k] for k in ('source', 'digest', 'original', 'previous_digest',
                                          'previous_run', 'previous_record'))

    def document(self, **change):
        value = dict(schema_version=1, source_pins={'any': 'descriptive'}, original_sha256=ORIGINAL,
                     captures={PAIR: [text(b'markets'), text(b'tickers')]})
        value.update(change)
        return value

    def run_with(self, document=None, raw=None, **args):
        stream = io.BytesIO(raw if raw is not None else canonical(document or self.document()))
        return live_ctl.renewal_command(self.controller, self.args(**args), stream)

    def refused(self, reason, **kwargs):
        with self.assertRaises(ValueError) as caught:
            self.run_with(**kwargs)
        self.assertIs(type(caught.exception), ValueError)
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)
        self.assertEqual(self.controller.calls, [])

    def test_a_good_document_reaches_the_controller_decoded(self):
        self.assertEqual(self.run_with(), {'receipt': 1})
        self.assertEqual(self.controller.calls, [(SOURCE, DIGEST, ORIGINAL, (PREVIOUS, RUN, RECORD),
                                                  {PAIR: (b'markets', b'tickers')})])

    def test_every_authorized_pair_may_be_sent_together(self):
        captures = {pair: [text(pair.encode()), ''] for pair in sorted(AUTHORIZED_USDM_PAIRS)}
        self.run_with(self.document(captures=captures))
        [call] = self.controller.calls
        self.assertEqual(call[4], {pair: (pair.encode(), b'') for pair in AUTHORIZED_USDM_PAIRS})

    def test_identity_arguments(self):
        cases = {
            'short source': dict(source='c' * 39), 'long source': dict(source='c' * 41),
            'upper source': dict(source='C' * 40),
            'upper digest': dict(digest='A' * 64), 'short original': dict(original='2' * 63),
            'previous digest not hex': dict(previous_digest='g' * 64),
            'long previous record': dict(previous_record='4' * 65),
            'dry run id': dict(previous_run='dry-' + '5' * 32), 'short run id': dict(previous_run='live-' + '5' * 31),
            'upper run id': dict(previous_run='live-' + 'A' * 32), 'run id with tail': dict(previous_run=RUN + 'x'),
        }
        for case, change in cases.items():
            with self.subTest(case):
                self.refused('renewal_receipt_identity', **change)

    def test_document_shape_and_original_pin(self):
        cases = {
            'list': [self.document()], 'schema two': self.document(schema_version=2),
            'schema as true': self.document(schema_version=True),
            'other original': self.document(original_sha256='9' * 64),
            'extra field': dict(self.document(), extra=1),
        }
        missing = self.document()
        del missing['source_pins']
        cases['missing pins'] = missing
        for case, document in cases.items():
            with self.subTest(case):
                self.refused('renewal_capture_document', document=document)

    def test_captures_are_a_non_empty_map_of_authorized_pairs(self):
        good = [text(b'a'), text(b'b')]
        cases = {'empty': {}, 'list': [[PAIR, good]], 'spot pair': {'BTC/USDT': good},
                 'unlisted pair': {'ADA/USDT:USDT': good}, 'one unlisted among good': {PAIR: good, 'X/USDT:USDT': good}}
        for case, captures in cases.items():
            with self.subTest(case):
                self.refused('renewal_capture_pairs', document=self.document(captures=captures))

    def test_each_capture_is_two_texts(self):
        cases = {'one part': [text(b'a')], 'three parts': [text(b'a')] * 3, 'map': {'a': text(b'a')},
                 'number part': [text(b'a'), 1], 'true part': [True, text(b'a')]}
        for case, parts in cases.items():
            with self.subTest(case):
                self.refused('renewal_capture_bytes', document=self.document(captures={PAIR: parts}))

    def test_capture_text_is_strict_base64(self):
        import binascii
        for part in ('not base64!', 'YQ', 'YQ==\n'):
            with self.subTest(part=part):
                with self.assertRaises(binascii.Error):
                    self.run_with(self.document(captures={PAIR: [part, text(b'b')]}))
                self.assertEqual(self.controller.calls, [])

    def test_stream_is_read_up_to_its_limit_only(self):
        limit = len(AUTHORIZED_USDM_PAIRS) * 1_500_000
        body = canonical(self.document(source_pins={'pad': ''}))
        pad = limit - len(body)
        at_limit = canonical(self.document(source_pins={'pad': 'x' * pad}))
        self.assertEqual(len(at_limit), limit)
        self.run_with(raw=at_limit)
        self.assertEqual(len(self.controller.calls), 1)
        with self.assertRaises(ContractError) as caught:
            self.run_with(raw=canonical(self.document(source_pins={'pad': 'x' * (pad + 1)})))
        self.assertEqual(str(caught.exception), 'json_bytes_or_limit')
        self.assertEqual(len(self.controller.calls), 1)


if __name__ == '__main__':
    unittest.main()
