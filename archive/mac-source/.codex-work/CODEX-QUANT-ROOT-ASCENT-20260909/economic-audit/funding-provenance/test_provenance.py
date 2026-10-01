import base64
import copy
from decimal import Decimal
import io
import json
from pathlib import Path
import unittest
import zipfile

import compare as c

HERE = Path(__file__).resolve().parent


def replace_csv(entry, mutate):
    entry = copy.deepcopy(entry)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(entry['zip_base64']))) as z:
        name = z.namelist()[0]
        body = mutate(z.read(name).decode()).encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, body)
    raw = buffer.getvalue()
    entry.update(zip_base64=base64.b64encode(raw).decode(), bytes=len(raw), sha256=c.sha(raw))
    entry['csv'].update(sha256=c.sha(body), bytes=len(body))
    return entry


class ProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fetch = json.loads((HERE / 'fetch-receipt.json').read_text())
        cls.lineage = json.loads((HERE / 'source-lineage.json').read_text())
        cls.previous = json.loads((HERE.parent / 'zero-signal/inputs.json').read_text())

    def test_all_rates_match_four_independently_bound_surfaces(self):
        result = c.compare(self.fetch, self.lineage, self.previous)
        self.assertEqual((result['scoped_rows'], result['explicit_zeros'], result['mismatch_count']), (324, 187, 0))
        self.assertFalse(result['candidate_required'])
        self.assertEqual((result['research_rows'], result['research_explicit_zeros']), (273, 142))

    def test_zeros_are_explicit_csv_records_not_missing_rows(self):
        result = c.compare(self.fetch, self.lineage, self.previous)
        zeros = [r for r in result['comparisons'] if r['official_explicit_zero']]
        self.assertEqual(len(zeros), 187)
        self.assertTrue(all(Decimal(r['raw_rate_literal']) == 0 and r['csv_line'] >= 2 for r in zeros))

    def test_corrupt_zip_digest_rejected(self):
        entry = copy.deepcopy(self.fetch['archives'][0])
        entry['sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            c.parse_archive(entry)

    def test_wrong_header_or_interval_rejected(self):
        for mutate in (lambda text: text.replace('last_funding_rate', 'ambiguous_value'),
                       lambda text: text.replace(',8,', ',1,', 1)):
            with self.subTest(mutate=mutate):
                entry = replace_csv(self.fetch['archives'][0], mutate)
                with self.assertRaises(AssertionError):
                    c.parse_archive(entry)

    def test_missing_or_duplicate_records_rejected(self):
        for mutate in (lambda text: '\n'.join(text.splitlines()[:-1]) + '\n',
                       lambda text: text + text.splitlines()[-1] + '\n'):
            fetch = copy.deepcopy(self.fetch)
            fetch['archives'][0] = replace_csv(fetch['archives'][0], mutate)
            with self.assertRaises(AssertionError):
                c.compare(fetch, self.lineage, self.previous)

    def test_original_publisher_tolerance_and_duplicate_policy(self):
        helpers = c.publisher_helpers(self.lineage)
        component = next(v for v in self.lineage['manifest']['components'] if v['component'] == 'funding')
        with self.assertRaisesRegex(ValueError, 'tolerance_exceeded'):
            helpers['align_rows']([[c.START + 1001, 0, 0, 0, 0, 0]], component, c.START, c.END)
        rows = [[t, 0, 0, 0, 0, 0] for t in range(c.START, c.END, c.STEP)]
        rows[1][0] = rows[0][0]
        self.assertFalse(helpers['validate_rows'](rows, component, c.START, c.END)['passed'])

    def test_changed_retained_value_is_detected_without_economic_replay(self):
        lineage = copy.deepcopy(self.lineage)
        lineage['series']['retained']['rows'][10][1] = 0.123
        result = c.compare(self.fetch, lineage, self.previous)
        self.assertEqual(result['mismatch_count'], 1)
        self.assertTrue(result['candidate_required'])
        self.assertFalse(result['strategy_run'])

    def test_wrong_archive_route_or_month_rejected(self):
        for key, value in [('url', 'https://fapi.binance.com/fapi/v1/fundingRate'), ('month', '2026-07')]:
            entry = copy.deepcopy(self.fetch['archives'][0])
            entry[key] = value
            with self.assertRaises(AssertionError):
                c.parse_archive(entry)


if __name__ == '__main__':
    unittest.main(verbosity=2)
