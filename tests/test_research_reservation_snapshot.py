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
    def test_added_conflict_is_discovered_and_original_change_rejected(self):
        first=self.add(self.profile)
        span=(utc('20261201'),utc('20261220'))
        original=R.assert_no_overlap(self.root,span)
        second=dict(self.profile,reserved_intervals=['20261210-20261212'])
        self.add(second)
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.assert_no_overlap(self.root,span,initial=original)
        first.unlink()
        with self.assertRaisesRegex(ValueError,'research_reservation_original_changed'):
            R.assert_no_overlap(self.root,span,initial=original)
    def test_unchanged_and_nonconflicting_addition(self):
        self.add(self.profile);span=(utc('20261201'),utc('20261220'))
        original=R.assert_no_overlap(self.root,span)
        self.add(dict(self.profile,reserved_intervals=['20270101-20270110']))
        self.assertEqual(len(R.assert_no_overlap(self.root,span,initial=original)),2)
    def test_manifest_embedded_profile_is_rechecked(self):
        span=(utc('20261201'),utc('20261220'))
        original=R.assert_no_overlap(self.root,span)
        value=dict(self.profile,reserved_intervals=['20261210-20261212'])
        reference={'value':value,'sha256':S.digest(S.canonical(value)+b'\n')}
        identity={'research_configuration':reference}
        version=S.digest(identity)
        path=self.root/'state/native_input_versions'/version/'MANIFEST.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(S.canonical({'version':version,'identity':identity})+b'\n')
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.assert_no_overlap(self.root,span,initial=original)
        path.write_bytes(path.read_bytes()+b' ')
        # Unchanged semantic data still remains a conflict, not a pass.
        with self.assertRaisesRegex(ValueError,'research_reserved_overlap'):
            R.assert_no_overlap(self.root,span,initial=original)

    def test_name_and_bytes_are_pinned(self):
        p=self.add(self.profile);p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'research_reservation_file_changed'):
            R.assert_no_overlap(self.root,(utc('20260801'),utc('20260820')))
if __name__ == '__main__': unittest.main()
