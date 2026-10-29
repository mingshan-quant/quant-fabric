"""Malformed retained feedback must hold qualification without breaking supply."""
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str((Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
import supply_core as S

class RetainedStateGuard(unittest.TestCase):
    def test_unknown_retained_shapes_hold_without_mutation(self):
        values=[['old'], {'pending_result':['old']}, {'pending_result':'old'},
                {'pending_result':{'event':['old']}}, {'successor_followups':['old']},
                {'successor_followups':{'x':'old'}}, {'result_events':['old']},
                {'result_events':{'x':'old'}}]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for value in values:
                with self.subTest(value=value):
                    p=root/'state/feedback_consumed.json';S.atomic(p,value)
                    raw=p.read_bytes()
                    self.assertTrue(S.unresolved_feedback(root))
                    self.assertEqual(p.read_bytes(),raw)

if __name__=='__main__':unittest.main(verbosity=2)
