"""Original frozen profiles must be rechecked before publishing a new input."""
from datetime import datetime, timezone
from pathlib import Path
import json, sys, tempfile, unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'core/producer'))
import continuing_plan as C
import supply_core as S
import research_reservation_snapshot as R

def utc(value): return datetime.strptime(value, '%Y%m%d').replace(tzinfo=timezone.utc)

class Reservations(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.folder=self.root/'freeze/research_configs';self.folder.mkdir(parents=True)
        self.profile=C.research_configuration(json.loads((ROOT/'tests/fixtures/auto-tail/research-config.json').read_bytes()))
    def add(self,profile):
        raw=S.canonical(profile)+b'\n';p=self.folder/(S.digest(raw)+'.json');p.write_bytes(raw);return p
    def test_historic_private_holdout_is_provenance_not_global_exclusion(self):
        first=self.add(self.profile);span=(utc('20261201'),utc('20261220'))
        original=R.assert_no_overlap(self.root,span)
        self.add(dict(self.profile,reserved_intervals=['20261210-20261212']))
        self.assertEqual(len(R.assert_no_overlap(self.root,span,initial=original)),2)
        first.unlink()
        with self.assertRaisesRegex(ValueError,'research_reservation_original_changed'):
            R.assert_no_overlap(self.root,span,initial=original)
    def test_current_global_seal_blocks_input_and_new_seal_is_rechecked(self):
        self.add(self.profile);span=(utc('20261201'),utc('20261220'))
        original=R.assert_no_overlap(self.root,span)
        path=self.root/C.NODE_RESEARCH_PATH;path.parent.mkdir(parents=True)
        entry={'value':self.profile,'sha256':S.digest(S.canonical(self.profile)+b'\n')}
        S.atomic(path,{'schema':'fixed_development_queue_v1','profiles':[entry],
                       'sealed_interval_utc':['2026-12-10T00:00:00Z','2026-12-12T00:00:00Z']})
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.assert_no_overlap(self.root,span,initial=original)
    def test_manifest_private_profile_is_pinned_without_global_exclusion(self):
        span=(utc('20261201'),utc('20261220'));original=R.assert_no_overlap(self.root,span)
        value=dict(self.profile,reserved_intervals=['20261210-20261212'])
        reference={'value':value,'sha256':S.digest(S.canonical(value)+b'\n')};identity={'research_configuration':reference};version=S.digest(identity)
        path=self.root/'state/native_input_versions'/version/'MANIFEST.json';path.parent.mkdir(parents=True)
        rules=S.canonical({'ranges':{'out_of_sample_reserved':'20260301-20260731'}})+b'\n'
        (path.parent/'rules.json').write_bytes(rules)
        path.write_bytes(S.canonical({'version':version,'identity':identity,'rules_file_sha256':S.digest(rules)})+b'\n')
        observed=R.assert_no_overlap(self.root,span,initial=original);self.assertIn(str(path.relative_to(self.root)),observed)
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'research_reservation_original_changed'):
            R.assert_no_overlap(self.root,span,initial=observed)
    def add_noncanonical_manifest(self, profile, *, embedded=None):
        raw = json.dumps(profile, indent=2).encode() + b'\n'
        profile_pin = S.digest(raw)
        frozen = self.folder / (profile_pin + '.json')
        frozen.write_bytes(raw)
        value = profile if embedded is None else embedded
        identity = {'research_configuration': {'value': value, 'sha256': profile_pin}}
        version = S.digest(identity)
        path = self.root / 'state/native_input_versions' / version / 'MANIFEST.json'
        path.parent.mkdir(parents=True)
        rules = S.canonical({'ranges': {'out_of_sample_reserved': '20260301-20260731'}})
        (path.parent / 'rules.json').write_bytes(rules)
        path.write_bytes(S.canonical({'version': version, 'identity': identity,
                                      'rules_file_sha256': S.digest(rules)}))
        return path, frozen

    def legacy_profile(self):
        return C.research_configuration(json.loads((ROOT/'producer/node_research_v1.json').read_bytes()))

    def test_legacy_manifest_accepts_its_original_profile_bytes(self):
        profile = self.legacy_profile()
        manifest, frozen = self.add_noncanonical_manifest(profile)
        entries = R.assert_no_overlap(self.root, (utc('20261201'), utc('20261220')))
        entry = entries[str(manifest.relative_to(self.root))]
        self.assertEqual(entry['reserved'], profile['reserved_intervals'])
        self.assertEqual(entry['sha256'], S.file_hash(manifest))
        frozen.write_bytes(frozen.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'research_reservation_file_changed'):
            R.assert_no_overlap(self.root, (utc('20261201'), utc('20261220')))
        frozen.unlink()
        with self.assertRaisesRegex(ValueError, 'research_reservation_profile_identity'):
            R.assert_no_overlap(self.root, (utc('20261201'), utc('20261220')))

    def test_legacy_manifest_rejects_profile_value_different_from_frozen_file(self):
        profile = self.legacy_profile()
        self.add_noncanonical_manifest(profile, embedded=dict(profile, fee_per_side=0.001))
        with self.assertRaisesRegex(ValueError, 'research_reservation_profile_identity'):
            R.assert_no_overlap(self.root, (utc('20261201'), utc('20261220')))

    def test_fixed_closed_window_still_requires_canonical_profile_hash(self):
        self.add_noncanonical_manifest(self.profile)
        with self.assertRaisesRegex(ValueError, 'research_reservation_profile_identity'):
            R.assert_no_overlap(self.root, (utc('20261201'), utc('20261220')))

    def test_original_rules_private_reservation_is_not_global(self):
        rules=self.root/'freeze/rules.json';rules.write_bytes(S.canonical({'ranges':{'out_of_sample_reserved':'20261210-20261212'}})+b'\n')
        self.assertEqual(len(R.assert_no_overlap(self.root,(utc('20261201'),utc('20261220')))),1)
    def test_version_rules_hash_is_required_without_global_exclusion(self):
        identity={'scope':'legacy'};version=S.digest(identity)
        path=self.root/'data/input_versions'/version/'MANIFEST.json';path.parent.mkdir(parents=True)
        rules=S.canonical({'ranges':{'out_of_sample_reserved':'20261210-20261212'}})+b'\n'
        (path.parent/'rules.json').write_bytes(rules)
        path.write_bytes(S.canonical({'version':version,'identity':identity,'rules_file_sha256':S.digest(rules)})+b'\n')
        self.assertEqual(len(R.assert_no_overlap(self.root,(utc('20261201'),utc('20261220')))),2)
        (path.parent/'rules.json').write_bytes(rules+b' ')
        with self.assertRaisesRegex(ValueError,'research_reservation_rules_identity'):
            R.assert_no_overlap(self.root,(utc('20261201'),utc('20261220')))
    def test_frozen_comparison_seal_blocks_even_private_reuse(self):
        profile={'comparison_sprint':{'state':'FROZEN_METHOD_NOT_RANKING',
          'data':{'sealed_interval_utc':['2026-12-10T00:00:00Z','2026-12-12T00:00:00Z']}}}
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.check_profile_seals(profile,(utc('20261201'),utc('20261220')))
        R.check_profile_seals(profile,(utc('20261101'),utc('20261120')))
    def test_candidate_own_old_oos_is_not_implicitly_released_by_date(self):
        profile={'reserved_intervals':['20250105-20250107']}
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.check_profile_seals(profile,(utc('20250101'),utc('20250110')))
        R.check_profile_seals(profile,(utc('20250201'),utc('20250210')))
    def test_name_and_bytes_are_pinned(self):
        p=self.add(self.profile);p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'research_reservation_file_changed'):
            R.assert_no_overlap(self.root,(utc('20260801'),utc('20260820')))
if __name__ == '__main__': unittest.main()
