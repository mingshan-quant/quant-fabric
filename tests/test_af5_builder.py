"""Synthetic Root10 historical17 backups -> exactly newPREPARED Root11."""
import copy,json,sqlite3,sys,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'tests'))
import test_builder_only as T
from test_af5_retained import FACT702 as FACT
F,A,P,B=T.F,T.A,T.P,T.B
class FullBuilder(T.BuilderFixture):
 def setUp(self):
  super().setUp();r=FACT['row']
  with self.c.connect()as c:
   c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(r['digest'],r['run_id'],r['status'],r['prepared_at'],bytes.fromhex(r['record']['sqlite_blob_hex'])))
   current=P.dump_connection(c)
  self.ten=copy.deepcopy(current);self.ten['tables']['runs']=[v for v in self.ten['tables']['runs']if v['run_id']!=self.record['run_id']]
  self.docs['PRE.json']['business']['root']=copy.deepcopy(self.ten);self.docs['POST.json']['business']['root']=copy.deepcopy(self.ten);self.save()
  # Both historical backup phases have Root10, before the new target INSERT.
  for phase in('sqlite','sqlite_post'):
   folder=self.work/phase;meta=json.loads((folder/'0.json').read_bytes());dbpath=folder/'0.sqlite3'
   with self.c.connect()as src,sqlite3.connect(dbpath)as dst:
    src.backup(dst);dst.execute('DELETE FROM runs WHERE run_id=?',(self.record['run_id'],));dst.commit()
    self.assertEqual(P.dump_connection(dst),self.ten)
   meta.update(pin=F.pin(dbpath.read_bytes()),logical_sha256=P.sha(P.canonical(self.ten)));T.document(folder/'0.json',meta)
  self.extra.enter_context(patch.object(A,'_ISOLATED_AF5_ROOT10',F.pin(P.post_bytes(self.ten))))
  self.extra.enter_context(patch.object(B,'_af5_originals',return_value=FACT))
  self.fresh=self.extra.enter_context(patch.object(A,'_isolated_af5_fresh_guard',return_value=FACT))
  self.old10=copy.deepcopy(self.ten)
 def test_full_v2_builder_preserves_exact_10_and_all17_backups(self):
  ref=B.build(self.c,self.record,retain_expired_af5=True)
  self.assertEqual(ref['schema_version'],2);self.assertEqual(len(ref['rows']),10);self.assertEqual(len(ref['databases']),16)
  self.assertEqual(ref['root_summary'],A._isolated_logical_summary(self.ten));self.assertEqual(ref['retained_prepared'],A._isolated_af5_retention(FACT))
  self.assertEqual(next(v for v in ref['rows']if v['run_id']==A._ISOLATED_AF5_RUN),FACT['row'])
  self.assertFalse(any(A._ISOLATED_AF5_RUN in key for key in ref['databases']));self.fresh.assert_called_once()
  with self.c.connect()as c:
   logical=P.dump_connection(c)
  without,_=B._strip_target(P,logical,self.record,required=True);self.assertEqual(without,self.old10)
 def test_default_v1_does_not_ignore_extra_retained_af5(self):
  with self.assertRaisesRegex(P.SourceError,'Root573_bridge'):B.build(self.c,self.record)
 def test_explicit_mode_not_truthy_string(self):
  with self.assertRaisesRegex(P.SourceError,'explicit_mode'):B.build(self.c,self.record,retain_expired_af5='true')
 def test_unknown_additional_old_row_refused(self):
  with self.c.connect()as c:c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',F.row(F.record('e'*64),'PREPARED'))
  with self.assertRaisesRegex(F.ContractError,'old_root_projection'):B.build(self.c,self.record,retain_expired_af5=True)
 def test_retained_af5_row_changed_current_refused(self):
  with self.c.connect()as c:c.execute("UPDATE runs SET status='STOPPED' WHERE run_id=?",(A._ISOLATED_AF5_RUN,))
  with self.assertRaisesRegex(F.ContractError,'old_root_projection'):B.build(self.c,self.record,retain_expired_af5=True)
 def test_historical_root10_backup_tamper_refused(self):
  with sqlite3.connect(self.work/'sqlite_post/0.sqlite3')as c:c.execute("UPDATE account_gate_intents SET state='SETTLED'")
  with self.assertRaisesRegex(P.SourceError,'source_pin'):B.build(self.c,self.record,retain_expired_af5=True)
 def test_fresh_tail_refusal_keeps_no_authority_output(self):
  self.fresh.side_effect=F.ContractError('AF5 tail changed')
  with self.assertRaisesRegex(F.ContractError,'AF5 tail changed'):B.build(self.c,self.record,retain_expired_af5=True)
  self.assertFalse((self.control/A._ISOLATED_NAME).exists())
if __name__=='__main__':unittest.main(verbosity=2)
