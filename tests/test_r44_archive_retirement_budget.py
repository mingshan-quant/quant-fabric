"""Synthetic boundary fixtures only; actual archive stream receipt is separate."""
from pathlib import Path
import importlib.util,json,unittest
from unittest.mock import patch
R=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('budget_under_review',R/'tools/check_repository_budget.py')
B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
P=json.loads((R/'governance/git-file-policy.json').read_bytes())
class Retirement(unittest.TestCase):
 def setUp(self):
  total=155865829;count=5077;q,rem=divmod(total,count)
  self.rows={f'evidence/item-{i}.json':('100644','blob',f'{i:040x}',q+(i<rem))for i in range(count)}
  self.tag=B.ARCHIVE_RETIREMENT_COMMIT;self.before=dict(self.rows);self.after={}
 def bytes(self,rows):return b''.join((' '.join(map(str,row))+'\t'+name+'\0').encode()for name,row in sorted(rows.items()))
 def git(self,root,*args):
  if args[0]=='rev-parse':return (self.tag+'\n').encode()
  ref=args[4];return self.bytes(self.before if ref=='b'*40 else self.after if ref=='c'*40 else self.rows)
 def eligible(self):
  with patch.object(B,'git',side_effect=self.git):return B.exact_archived_deletions(Path('/synthetic'),'b'*40,'c'*40,self.before)
 def test_exact5077_immutable_archived_deletions_exempt_only_count(self):
  retired=self.eligible();self.assertEqual(len(retired),5077)
  base={n:{'mode':r[0],'bytes':r[3]}for n,r in self.before.items()}
  x=B.evaluate(base,{},list(base),lambda n:self.fail('deleted source read'),P,retired_paths=retired)
  self.assertTrue(x['ok']);self.assertEqual(x['changed_files'],5077);self.assertEqual(x['budgeted_changed_files'],0)
 def test_wrong_archive_ref_rejected(self):
  self.tag='d'*40
  with self.assertRaisesRegex(ValueError,'tag_identity'):self.eligible()
 def test_mutated_blob_same_size_rejected(self):
  n=next(iter(self.before));r=self.before[n];self.before[n]=(r[0],r[1],'f'*40,r[3])
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_mutated_mode_rejected(self):
  n=next(iter(self.before));r=self.before[n];self.before[n]=('120000',*r[1:])
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_partial_withdrawal_rejected(self):
  n=next(iter(self.before));self.after[n]=self.before[n]
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_extra_new_target_under_retired_root_rejected(self):
  self.after['evidence/new.json']=('100644','blob','f'*40,1)
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_nonretired_delete_cannot_be_claimed(self):
  with self.assertRaisesRegex(ValueError,'retirement_delta_scope'):
   B.evaluate({'tools/current.py':{'mode':'100644','bytes':4}}, {}, ['tools/current.py'],lambda n:b'',P,retired_paths={'tools/current.py'})
 def test_current_content_cap_and_secret_checks_survive(self):
  retired=self.eligible();base={n:{'mode':r[0],'bytes':r[3]}for n,r in self.before.items()}
  blob=('-----BEGIN '+'PRIVATE KEY-----').encode();head={'tools/current.py':{'mode':'100644','bytes':len(blob)}}
  x=B.evaluate(base,head,list(base)+list(head),lambda n:blob,P,retired_paths=retired)
  self.assertIn('possible_secret',{r['code']for r in x['issues']});self.assertEqual(x['budgeted_changed_files'],1)
  edits={f'tools/p{i}.py':{'mode':'100644','bytes':5}for i in range(81)}
  x=B.evaluate(base,edits,list(base)+list(edits),lambda n:b'pass\n',P,retired_paths=retired)
  self.assertIn('changed_file_count',{r['code']for r in x['issues']})
 def test_no_deletes_does_not_require_archive_tag(self):
  self.after=dict(self.before);self.tag='bad';self.assertEqual(self.eligible(),set())
if __name__=='__main__':unittest.main(verbosity=2)
