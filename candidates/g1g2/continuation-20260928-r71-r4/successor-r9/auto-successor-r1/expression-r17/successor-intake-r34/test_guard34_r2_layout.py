"""Revision-path-only fixture adaptation; synthetic, never production acceptance."""
import hashlib
from pathlib import Path
import types
import unittest

HERE = Path(__file__).resolve().parent
old_guard = (HERE / 'bounded_receiver_resource34.py').read_bytes()
new_guard = (HERE / 'bounded_receiver_resource34_r2.py').read_bytes()
assert hashlib.sha256(old_guard).hexdigest() == '8cbb0685c997fddaaa88030b60ff34203c1054d9d1b4069b4d4bbef8c0c0762a'
old_revision = 'resource-revisions/receiver-source-r34/revision.json'
new_revision = 'resource-revisions/receiver-source-r34-r2/revision.json'
assert new_guard.replace(new_revision.encode(), old_revision.encode()) == old_guard
source = (HERE / 'test_bounded_resource34.py').read_bytes()
assert hashlib.sha256(source).hexdigest() == 'a8025490fcace8e358ac200d063a2016207fa5679615e536acbaeb60fedde1a4'
source = source.replace(b'bounded_receiver_resource34.py', b'bounded_receiver_resource34_r2.py')
source = source.replace(old_revision.encode(), new_revision.encode())
scope = types.ModuleType('r2_revision_fixture')
scope.__file__ = str(HERE / 'test_bounded_resource34.py')
exec(compile(source, scope.__file__, 'exec'), scope.__dict__)
names = (
    'test_fixed_counts_economic_parallel_retry_and_owner',
    'test_qualification_namespace_no_event_and_wrong_wrapper_fail',
    'test_ordered_three_calls_existing_intent_never_retry',
    'test_valid_acyclic_snapshot_and_receiving',
    'test_immutable_upper_survives_active_config_change_only_count_55_changes',
    'test_original_custody_not_backfilled_and_event_must_match',
    'test_full_argv_rejects_every_edited_token_extra_permissions_and_duplicates',
)
suite = unittest.TestSuite(scope.GuardTests(name) for name in names)
print('R2_REVISION_PATH_ONLY_SYNTHETIC_NOT_AUTHORITY', hashlib.sha256(new_guard).hexdigest(), flush=True)
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
