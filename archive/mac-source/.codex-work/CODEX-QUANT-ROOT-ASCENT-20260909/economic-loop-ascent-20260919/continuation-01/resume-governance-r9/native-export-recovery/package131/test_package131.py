"""Narrow offline V131 splice, inventory and added-member regressions."""
import ast
import json
from pathlib import Path
import unittest
import prepare_v131 as prep
import publish_worker_v131 as pub
from test_frozen131 import PublicationTests

HERE = Path(__file__).resolve().parent


def worker(raw):
    return next(n for n in ast.parse(raw).body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')


def methods(raw):
    return {n.name: n for n in worker(raw).body if isinstance(n, ast.FunctionDef)}


class AdaptationTests(PublicationTests):
    # Run inherited CAS/rollback tests against the exact 29-member stage as well.
    def test_40_exact_inventory_parser_and_capture_pins(self):
        self.assertEqual(set(self.new.members) - set(self.old.members), {prep.ADDED})
        self.assertEqual({n for n in self.old.members if self.old.members[n] != self.new.members[n]}, set(prep.CAPTURE_PINS))
        self.assertEqual(pub.digest(self.new.members[prep.ADDED]), prep.HELPER_SHA)
        self.assertEqual(pub.digest(self.new.members['qf_native_execution_artifact.py']), prep.CAPTURE_PINS['qf_native_execution_artifact.py'])
        self.assertEqual(self.new.members['qf_research_cashflow.py'], self.old.members['qf_research_cashflow.py'])

    def test_41_exact_ast_method_and_no_unrelated_worker_changes(self):
        before = methods(prep.read(prep.CAPTURE/'local_worker_client.py'))
        after = methods(self.new.members[pub.CLIENT])
        supplied = ast.parse(prep.read(HERE/'candidate-custody/worker_recovery_methods.py')).body[0].body[0]
        self.assertEqual(ast.dump(after[prep.METHOD]), ast.dump(supplied))
        self.assertEqual(set(after) - set(before), {prep.METHOD})
        for name in before.keys() - {'_execute_freqtrade_original_export_recovery', 'capabilities'}:
            self.assertEqual(ast.dump(before[name]), ast.dump(after[name]), name)
        original = '_execute_freqtrade_original_export_recovery'
        self.assertEqual([ast.dump(n) for n in before[original].body], [ast.dump(n) for n in after[original].body[1:]])
        self.assertEqual(ast.dump(after[original].body[0]), ast.dump(ast.parse(prep.BRANCH.strip()).body[0]))

    def test_42_manifest_new_capability_preserves_old(self):
        old, new = json.loads(self.old.manifest), json.loads(self.new.manifest)
        for key in ('capabilities', 'runtime_capabilities', 'routing_capabilities'):
            self.assertEqual(new[key], old[key]+[prep.CAPABILITY])
        self.assertEqual(new['worker_version'], 'V1.1.23.131')
        self.assertEqual(new['current_worker_version'], 'V1.1.23.131')
        self.assertIn('freqtrade_original_export_recovery', new['supported_task_types'])
        self.assertFalse(new['independent_package_acceptance'])

    def test_43_new_helper_is_deleted_only_at_pinned_bytes(self):
        self.run_action()
        added = self.source/prep.ADDED
        self.assertEqual(added.read_bytes(), self.new.members[prep.ADDED])
        self.run_action('rollback')
        self.assertFalse(added.exists())
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_44_foreign_new_helper_survives_refused_rollback(self):
        self.run_action()
        (self.source/prep.ADDED).write_bytes(b'foreign-owner')
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'foreign_bytes'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)

    def test_45_splice_rejects_other_methods(self):
        source = prep.read(prep.CAPTURE/'local_worker_client.py')
        with self.assertRaisesRegex(ValueError, 'methods_scope'):
            prep.splice(source, b'class RecoveryMethods:\n    def other(self):\n        pass\n')


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AdaptationTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
