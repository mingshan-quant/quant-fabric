"""Exact release delta checks only; Main owns original-export parser tests."""
import ast
import json
from pathlib import Path
import unittest
import prepare_v132 as prep
import publish_worker_v132 as pub

HERE = Path(__file__).resolve().parent


class DeltaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = pub.current_release(HERE/'base-v131', 131)
        cls.new = pub.staged_release(HERE/'stage-v132')

    def test_exact_29_members_and_two_changes(self):
        self.assertEqual(len(self.new.members), 29)
        self.assertEqual(set(self.old.members), set(self.new.members))
        self.assertEqual({n for n in self.old.members if self.old.members[n] != self.new.members[n]},
                         {'local_worker_client.py', 'qf_research_cashflow.py'})

    def test_client_version_only(self):
        self.assertEqual(self.old.members[pub.CLIENT].replace(b'VERSION = "1.1.23.131"', b'VERSION = "1.1.23.132"'),
                         self.new.members[pub.CLIENT])

    def test_exact_candidate_and_unchanged_monetary_functions(self):
        self.assertEqual(pub.digest(self.new.members['qf_research_cashflow.py']), prep.CASHFLOW_SHA)
        prep.validate_delta(self.old.members['qf_research_cashflow.py'], self.new.members['qf_research_cashflow.py'])

    def test_manifest_declaration_no_new_capability_or_authority(self):
        old, new = json.loads(self.old.manifest), json.loads(self.new.manifest)
        for key in ('capabilities', 'runtime_capabilities', 'routing_capabilities', 'supported_task_types', 'required_capabilities'):
            self.assertEqual(old[key], new[key])
        self.assertEqual(new['worker_version'], 'V1.1.23.132')
        self.assertEqual(new['current_worker_version'], 'V1.1.23.132')
        self.assertEqual(new['export_statistic_numeric_bound_patch_v102']['cashflow_source_sha256'], prep.CASHFLOW_SHA)
        self.assertTrue(new['export_statistic_numeric_bound_patch_v102']['monetary_validator_unchanged'])
        self.assertFalse(new['independent_package_acceptance'])

    def test_publisher_exact_member_guard(self):
        raw = (HERE/'publish_worker_v132.py').read_text()
        self.assertIn("set(new.members) == set(current.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'qf_research_cashflow.py'}", raw)


if __name__ == '__main__':
    unittest.main(verbosity=2)
