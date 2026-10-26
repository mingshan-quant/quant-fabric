"""Only seven fixed recovery originals may bridge a retired root; no network."""
from pathlib import Path
from unittest import TestCase,main,mock
import importlib.util,tempfile,hashlib,subprocess
ROOT=Path(__file__).resolve().parents[1];spec=importlib.util.spec_from_file_location('fixed_seven',ROOT/'tools/source_build/owned_v2/archived_recovery_inputs_v1.py');A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
class FixedRecovery(TestCase):
 def test_exact_seven_fixed_originals_read_without_three_trees(self):
  for n,pin in A.PINS.items():
   if (ROOT/n).exists():self.assertEqual(hashlib.sha256((ROOT/n).read_bytes()).hexdigest(),pin['sha256'])
   else:
    raw=A.read_archived(ROOT,n);self.assertEqual(len(raw),pin['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),pin['sha256'])
 def test_other_path_is_not_an_archive_file_interface(self):
  with self.assertRaisesRegex(ValueError,'PATH_NOT_ALLOWED'):A.read_archived(ROOT,'evidence/unrelated.json')
 def test_present_damaged_source_never_falls_back(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();n=next(iter(A.PINS));p=r/n;p.parent.mkdir(parents=True);p.write_bytes(b'bad')
   with mock.patch.object(A.subprocess,'check_output')as git,self.assertRaisesRegex(ValueError,'PRESENT_SOURCE_NOT_BYPASSED'):A.read_archived(r,n)
   git.assert_not_called()
 def test_parent_symlink_rejected_before_git(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();(r/'evidence').symlink_to(r/'absent',target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):A.read_archived(r,next(iter(A.PINS)))
 def test_wrong_tag_refuses_no_moving_source(self):
  with tempfile.TemporaryDirectory()as t,mock.patch.object(A.subprocess,'check_output',return_value=b'0'*40+b'\n')as git:
   with self.assertRaisesRegex(ValueError,'TAG_MISMATCH'):A.read_archived(Path(t).resolve(),next(iter(A.PINS)))
   self.assertEqual(git.call_count,1);self.assertNotIn('fetch',git.call_args.args[0])
 def test_blob_tamper_refuses_expected_whole_hash(self):
  n=next(iter(A.PINS));p=A.PINS[n]
  outputs=[(A.COMMIT+'\n').encode(),('100644 blob '+'a'*40+'\t'+n+'\0').encode(),str(p['bytes']).encode(),b'x'*p['bytes']]
  with tempfile.TemporaryDirectory()as t,mock.patch.object(A.subprocess,'check_output',side_effect=outputs):
   with self.assertRaisesRegex(ValueError,'WHOLE_HASH'):A.read_archived(Path(t).resolve(),n)
if __name__=='__main__':main(verbosity=2)
