"""The remaining optional CI cannot become a paid automatic release gate."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LocalMergePolicy(unittest.TestCase):
    def test_only_one_manual_light_job_remains(self):
        files = list((ROOT/'.github/workflows').glob('*.yml'))
        self.assertEqual([p.name for p in files], ['entry-contract.yml'])
        text = files[0].read_text()
        events = text.split('on:\n', 1)[1].split('permissions:', 1)[0]
        self.assertEqual(events.strip(), 'workflow_dispatch:')
        jobs = text.split('jobs:\n', 1)[1]
        self.assertEqual(re.findall(r'^  [a-z][a-z0-9-]*:', jobs, re.M), ['  navigation:'])
        self.assertIn('timeout-minutes: 2', jobs)

    def test_manual_ci_reads_pinned_checkout_and_navigation_only(self):
        text = (ROOT/'.github/workflows/entry-contract.yml').read_text()
        self.assertRegex(text, r'actions/checkout@[0-9a-f]{40}')
        self.assertIn('persist-credentials: false', text)
        self.assertIn('contents: read', text)
        self.assertEqual(re.findall(r'^\s+run: (.+)$',text,re.M),
                         ['python3 -I -B tools/validate_current_entry.py'])
        self.assertNotIn('secrets.', text)
        self.assertNotIn('R55_TEST_', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
