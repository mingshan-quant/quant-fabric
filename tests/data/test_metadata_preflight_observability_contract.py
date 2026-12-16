"""Shared marker grammar for metadata-preflight observability retries.

Candidate projection, task admission and the observer all import this module,
so a Worker diagnostic marker must be judged the same way everywhere.  These
tests pin which markers are accepted, how a marker is normalised, the exact
release-pinned retry cohort derived from it, and the capability and stage
lookups.  Pure functions only: nothing is read or written.
"""
import hashlib
import sys
import unittest
from pathlib import Path

for _parent in Path(__file__).resolve().parents:
    for _relative in ('qf/data', 'runtime/hub'):
        if (_parent / _relative / 'metadata_preflight_observability_contract.py').is_file():
            sys.path.insert(0, str(_parent / _relative))
            break
    else:
        continue
    break
import metadata_preflight_observability_contract as M

V88 = 'freqtrade_offline_market_metadata_failure_observability_v1123_88'
V90 = 'freqtrade_offline_market_metadata_failure_stage_observability_v1123_90'
A, B, D = 'a' * 64, '0123456789abcdef' * 4, 'f' * 63 + '0'


def marker(**changes):
    value = {'capability': V88, 'worker_version': 'V1.2.3', 'package_hash': A,
             'source_hash': B, 'manifest_identity_hash': D}
    value.update(changes)
    return value


class Text:
    def __init__(self, value):
        self.value = value

    def __str__(self):
        return self.value


class Constants(unittest.TestCase):
    def test_capabilities_and_schemas(self):
        self.assertEqual(M.METADATA_PREFLIGHT_OBSERVABILITY_V88, V88)
        self.assertEqual(M.METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90, V90)
        self.assertEqual(M.CAPABILITY_PREFERENCE, (V90, V88))
        self.assertEqual(M.FAILURE_OBSERVATION_SCHEMA_BY_CAPABILITY, {
            V88: 'deterministic_validator_metadata_failure_observation_v1',
            V90: 'deterministic_validator_metadata_failure_observation_v2'})
        self.assertEqual(M.STAGE_OBSERVATION_EVIDENCE, 'deterministic_validator_metadata_failure_stage_observation')
        self.assertEqual(M.RETRY_COHORT_SCHEMA, 'metadata_preflight_observability_cohort_v1')

    def test_safe_stages(self):
        self.assertIsInstance(M.SAFE_MATERIALIZATION_STAGES, frozenset)
        self.assertEqual(M.SAFE_MATERIALIZATION_STAGES, {
            'contract_validation', 'bundle_download', 'bundle_hash', 'bundle_parse',
            'bundle_semantic_validation', 'offline_support_files', 'prepared'})


class Sha256(unittest.TestCase):
    def test_accepted(self):
        for value in (A, B, 'ABCDEF0123456789' * 4, 'aBcD' * 16, Text(B), 10 ** 63):
            with self.subTest(value=value):
                self.assertIs(M.is_sha256(value), True)

    def test_refused(self):
        for value in ('a' * 63, 'a' * 65, 'g' * 64, ' ' + 'a' * 63, 'a' * 64 + '\n', 'a' * 63 + '\n',
                      '', None, 0, False, b'a' * 64, ['a' * 64]):
            with self.subTest(value=value):
                self.assertIs(M.is_sha256(value), False)


class MarkerErrors(unittest.TestCase):
    def test_valid_markers(self):
        for value in (marker(), marker(capability=V90), marker(worker_version='V10.20.30.40'),
                      marker(package_hash=A.upper()), marker(extra='ignored'),
                      marker(capability=Text(V90), worker_version=Text('V0.0.0'))):
            with self.subTest(value=value):
                self.assertEqual(M.marker_errors(value), [])

    def test_not_an_object(self):
        for value in (None, [], 'x', [marker()]):
            with self.subTest(value=value):
                self.assertEqual(M.marker_errors(value), ['metadata_preflight_observability_marker_not_object'])

    def test_unknown_capability_stops_further_checks(self):
        for capability in (None, '', 'other', V88 + ' ', V88.upper()):
            with self.subTest(capability=capability):
                self.assertEqual(M.marker_errors(marker(capability=capability, worker_version='x', package_hash='x')),
                                 ['metadata_preflight_observability_capability_invalid'])
        self.assertEqual(M.marker_errors({}), ['metadata_preflight_observability_capability_invalid'])

    def test_worker_version_shape(self):
        for version in ('V1.2', 'v1.2.3', '1.2.3', 'V1.2.3 ', 'V1..2.3', 'V1.2.3.', 'V.1.2.3', 'VV1.2.3',
                        'V1.2.a', '', None, 'V1.2.3\n'):
            with self.subTest(version=version):
                self.assertEqual(M.marker_errors(marker(worker_version=version)),
                                 ['metadata_preflight_observability_worker_version_invalid'])

    def test_each_hash_is_named_in_order(self):
        self.assertEqual(M.marker_errors(marker(worker_version=None, package_hash='x', source_hash=None,
                                                manifest_identity_hash='a' * 65)), [
            'metadata_preflight_observability_worker_version_invalid',
            'metadata_preflight_observability_package_hash_invalid',
            'metadata_preflight_observability_source_hash_invalid',
            'metadata_preflight_observability_manifest_identity_hash_invalid'])
        for key in ('package_hash', 'source_hash', 'manifest_identity_hash'):
            with self.subTest(key=key):
                broken = marker()
                del broken[key]
                self.assertEqual(M.marker_errors(broken), [f'metadata_preflight_observability_{key}_invalid'])


class Normalize(unittest.TestCase):
    def test_hashes_are_lowered_and_extras_dropped(self):
        self.assertEqual(M.normalize_marker(marker(package_hash=A.upper(), source_hash=B.upper(),
                                                   manifest_identity_hash=D.upper(), extra=1)), {
            'capability': V88, 'worker_version': 'V1.2.3', 'package_hash': A,
            'source_hash': B, 'manifest_identity_hash': D})

    def test_values_become_text(self):
        normalized = M.normalize_marker(marker(capability=Text(V90), worker_version=Text('V1.2.3'),
                                               package_hash=10 ** 63))
        self.assertEqual(normalized['capability'], V90)
        self.assertEqual(normalized['worker_version'], 'V1.2.3')
        self.assertEqual(normalized['package_hash'], '1' + '0' * 63)
        self.assertTrue(all(type(value) is str for value in normalized.values()))

    def test_invalid_markers_normalise_to_nothing(self):
        for value in (None, marker(capability='x'), marker(source_hash='x'), marker(worker_version='1')):
            with self.subTest(value=value):
                self.assertEqual(M.normalize_marker(value), {})


def cohort(capability=V88, version='V1.2.3', package=A, source=B, manifest=D):
    canonical = ('{"capability":"%s","manifest_identity_hash":"%s","package_hash":"%s",'
                 '"source_hash":"%s","worker_version":"%s"}' % (capability, manifest, package, source, version))
    return 'metadata_preflight_observability_cohort_v1:' + hashlib.sha256(canonical.encode()).hexdigest()


class RetryCohort(unittest.TestCase):
    def test_the_exact_cohort(self):
        self.assertEqual(M.retry_cohort_id(marker()), cohort())
        self.assertEqual(M.retry_cohort_id(marker(capability=V90, worker_version='V2.0.0.1')),
                         cohort(capability=V90, version='V2.0.0.1'))

    def test_case_and_extra_fields_do_not_change_it(self):
        self.assertEqual(M.retry_cohort_id(marker(package_hash=A.upper(), task_id='t1', generation=4,
                                                  started_at='2026-12-16T00:00:00Z')), cohort())

    def test_each_release_field_changes_it(self):
        base = M.retry_cohort_id(marker())
        for change in ({'capability': V90}, {'worker_version': 'V1.2.4'}, {'package_hash': B},
                       {'source_hash': A}, {'manifest_identity_hash': A}):
            with self.subTest(change=change):
                self.assertNotEqual(M.retry_cohort_id(marker(**change)), base)

    def test_no_cohort_for_an_invalid_marker(self):
        for value in (None, {}, marker(package_hash='x')):
            with self.subTest(value=value):
                self.assertEqual(M.retry_cohort_id(value), '')

    def test_errors(self):
        good = cohort()
        self.assertEqual(M.retry_cohort_errors(good, marker()), [])
        self.assertEqual(M.retry_cohort_errors(Text(good), marker()), [])
        for value in ('', None, 0):
            with self.subTest(value=value):
                self.assertEqual(M.retry_cohort_errors(value, marker()),
                                 ['metadata_preflight_observability_retry_cohort_missing'])
        for value in (good.upper(), good + ' ', cohort(capability=V90), good.split(':')[1]):
            with self.subTest(value=value):
                self.assertEqual(M.retry_cohort_errors(value, marker()),
                                 ['metadata_preflight_observability_retry_cohort_mismatch'])
        for value in (good, '', None):
            with self.subTest(value=value, marker='invalid'):
                self.assertEqual(M.retry_cohort_errors(value, marker(worker_version='x')),
                                 ['metadata_preflight_observability_retry_cohort_unavailable'])


class Lookups(unittest.TestCase):
    def test_admitted_capability_prefers_the_stage_release(self):
        self.assertEqual(M.admitted_capability([V88, V90]), V90)
        self.assertEqual(M.admitted_capability((V90, V88, 'x')), V90)
        self.assertEqual(M.admitted_capability({V88, 'other'}), V88)
        self.assertEqual(M.admitted_capability(iter([Text(V88)])), V88)
        self.assertEqual(M.admitted_capability([V90]), V90)
        for value in (None, [], ['other'], [V88.upper()], ''):
            with self.subTest(value=value):
                self.assertEqual(M.admitted_capability(value), '')

    def test_stage_evidence_is_for_the_stage_release_only(self):
        self.assertIs(M.requires_stage_evidence(V90), True)
        for value in (V88, '', 'other', None):
            with self.subTest(value=value):
                self.assertIs(M.requires_stage_evidence(value), False)

    def test_expected_schema(self):
        self.assertEqual(M.expected_failure_observation_schema(V88),
                         'deterministic_validator_metadata_failure_observation_v1')
        self.assertEqual(M.expected_failure_observation_schema(V90),
                         'deterministic_validator_metadata_failure_observation_v2')
        self.assertEqual(M.expected_failure_observation_schema(Text(V90)),
                         'deterministic_validator_metadata_failure_observation_v2')
        for value in ('', None, 'other', 0):
            with self.subTest(value=value):
                self.assertEqual(M.expected_failure_observation_schema(value), '')

    def test_safe_stage(self):
        for stage in sorted(M.SAFE_MATERIALIZATION_STAGES):
            with self.subTest(stage=stage):
                self.assertIs(M.is_safe_materialization_stage(stage), True)
        self.assertIs(M.is_safe_materialization_stage(Text('prepared')), True)
        for value in ('Prepared', 'prepared ', 'download', '', None, 0):
            with self.subTest(value=value):
                self.assertIs(M.is_safe_materialization_stage(value), False)


if __name__ == '__main__':
    unittest.main()
