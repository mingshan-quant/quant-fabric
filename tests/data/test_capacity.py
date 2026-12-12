"""Synthetic keys, original SQLite consumer and crash boundaries; no production IO."""
from datetime import timedelta
from pathlib import Path
import json
import io
import zipfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_not_selected_retention as fixture
from executor import rejected_retention_v1 as R
from executor import research_result_v1 as L
from producer.contract_v1 import canonical, sha256, sign, ContractError, identity_hash
from executor.intake_v1 import unpack
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class Capacity(unittest.TestCase):
    setUp = fixture.NotSelected.setUp
    tearDown = fixture.NotSelected.tearDown
    make = fixture.NotSelected.make
    rows = fixture.NotSelected.rows

    def configure(self, selected='f'*64):
        self.selection = self.root/'native.json'
        self.selection.write_bytes(canonical({'selected_package_sha256': selected}))
        self.selection.chmod(0o600)
        self.writer = self.root/'synthetic_main_writer.py'
        self.writer.write_text('from executor.rejected_retention_v1 import selection_compare_and_swap\n'
                               'def select(policy, **args):\n'
                               '    return selection_compare_and_swap(policy, **args)\n')
        self.writer.chmod(0o600)
        self.inventory = self.root/'selection-writers.json'
        self.inventory.write_bytes(canonical({'schema_version':1,
            'lock_protocol':R.SELECTION_LOCK_PROTOCOL,
            'consumer_db':str(self.consumer.db), 'selection_files':[str(self.selection)],
            'writers':[{'source_path':str(self.writer),
                        'source_sha256':sha256(self.writer.read_bytes()), 'entrypoint':'select'}],
            'review_ref':'SYNTHETIC_MAIN_REVIEW_ALL_WRITERS'}))
        self.inventory.chmod(0o600)
        self.store.enable_turnover(consumer_directory=self.consumer.directory,
            consumer_inventory_sha256='c'*64, selection_files=[self.selection],
            selection_writer_inventory=self.inventory,
            selection_writer_inventory_sha256=sha256(self.inventory.read_bytes()))

    def fill(self):
        for n in range(31): self.store.package(self.make('fill'+str(n)))

    def research_package(self, version):
        if not hasattr(self, 'research_key'):
            self.research_key = Ed25519PrivateKey.generate()
        manifest, files = unpack(self.make(version))
        evidence = json.loads(files['evidence.json'])
        evidence['freqtrade_version'] = '2026.10'
        files['evidence.json'] = json.dumps(evidence, separators=(',', ':')).encode()
        manifest.update(producer_id='research-01',
            files={name: {'bytes': len(raw), 'sha256': sha256(raw)} for name, raw in files.items()})
        manifest = sign(manifest, self.research_key)
        public = self.research_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.store.register('research-01', public, manifest,
            trusted_receipt_sha256='d'*64, receiver='Main')
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, raw in files.items(): z.writestr(name, raw)
            z.writestr('manifest.json', canonical(manifest))
        return output.getvalue()

    def test_registered_research_identity_turns_32_slots_and_preserves_history(self):
        self.configure()
        for n in range(15): self.store.package(self.make('legacy-protected-'+str(n)))
        with self.store.connect() as c:
            # Synthetic already-executed legacy states are never GC candidates.
            c.execute("UPDATE packages SET status='DRYRUN' WHERE producer=?", (R.PRODUCER,))
            old = c.execute('SELECT digest,archive FROM packages').fetchall()
            old_public = c.execute('SELECT pubkey FROM producers WHERE producer=?', (R.PRODUCER,)).fetchone()
        originals = [self.research_package('new-'+str(n)) for n in range(17)]
        for raw in originals[:16]: self.assertEqual(self.store.package(raw)['status'], 'VERIFIED')
        self.store.research_result(canonical(self.result()))
        first = self.store.package(originals[0])
        reply = self.store.package(originals[16])
        self.assertEqual(reply['status'], 'VERIFIED')
        with self.store.connect() as c:
            usage = R.retention_usage(c)
            self.assertEqual((usage['active_packages'], usage['recovery_packages']), (32, 1))
            self.assertEqual(usage['result_documents'], 1)
            self.assertEqual(c.execute('SELECT pubkey FROM producers WHERE producer=?', (R.PRODUCER,)).fetchone(), old_public)
            self.assertEqual(c.execute('SELECT digest,archive FROM packages WHERE producer=?', (R.PRODUCER,)).fetchall(), old)
            restored = R.read_retired_payload(self.store, c, first['manifest_sha256'])
            event = json.loads(c.execute('SELECT event FROM payload_retirements').fetchone()[0])
        self.assertEqual(restored, originals[0])
        self.assertEqual(event['producer_id'], 'research-01')
        self.assertFalse(event['economic_rejection_claimed'])
        duplicate = self.store.package(restored)
        self.assertTrue(duplicate['duplicate'])
        self.assertEqual(duplicate['receipt_id'], first['receipt_id'])

    def test_selected_research_package_is_protected_and_bad_signature_cannot_evict(self):
        first = self.research_package('selected-new')
        receipt = self.store.package(first)
        self.configure(receipt['manifest_sha256'])
        with self.store.connect() as c:c.execute("UPDATE packages SET status='DRYRUN' WHERE producer=?", (R.PRODUCER,))
        incoming = self.research_package('later-new');before = self.rows()
        with patch('executor.intake_v1.MAX_STORED_PACKAGES', 2), self.assertRaisesRegex(ContractError, 'protected_set_full'):
            self.store.package(incoming)
        self.assertEqual(self.rows(), before)
        manifest, files = unpack(incoming);manifest['signature'] = '0'*128
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, raw in files.items():z.writestr(name, raw)
            z.writestr('manifest.json', canonical(manifest))
        with patch('executor.intake_v1.MAX_STORED_PACKAGES', 2), self.assertRaisesRegex(ContractError, 'signature'):
            self.store.package(out.getvalue())
        self.assertEqual(self.rows(), before)

    def test_turnover_after_4096_retirements_has_no_lifetime_cap(self):
        self.configure()
        folder = self.store.directory/R.RECOVERY_DIR;folder.mkdir()
        with self.store.connect() as c:
            for n in range(4097):
                raw = self.make('historical-'+str(n));manifest, _ = unpack(raw);digest = identity_hash(manifest)
                row = (digest, R.PRODUCER, 'package-'+digest, 'VERIFIED', 'awaiting_isolated_dryrun', '{}', canonical(manifest), b'')
                record_hash = sha256(canonical(R._record(row)))
                event = dict(schema_version=2, kind='UNREFERENCED_TEST_PAYLOAD_RETIRED',
                    actor='Intake.bounded_turnover', digest=digest, receipt_id=row[2],
                    archive_sha256=sha256(raw), archive_bytes=len(raw), record_sha256=record_hash,
                    status_preserved='VERIFIED', original_decision='TEST', economic_rejection_claimed=False,
                    physical_bytes_reclaimed_claimed=0, consumer_inventory_sha256='c'*64,
                    retired_at=self.now.isoformat(), delete_not_before=(self.now+timedelta(days=14)).isoformat())
                path=folder/(digest+'.zip');path.write_bytes(raw);path.chmod(0o600)
                c.execute('INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)',row)
                c.execute('INSERT INTO payload_retirements VALUES(?,?,?,?,?,?)',
                    (digest, sha256(raw), len(raw), digest+'.zip', record_hash, canonical(event)))
        with patch('executor.intake_v1.MAX_STORED_PACKAGES', 1):
            self.assertEqual(self.store.package(self.make('after-history'))['status'], 'VERIFIED')
        with self.store.connect() as c:
            usage=R.retention_usage(c)
            self.assertEqual(usage['recovery_packages'],4098)
            self.assertEqual(usage['total_package_identities'],4099)

    def result(self, nonce='result-1', decision='TEST'):
        at = self.now.isoformat().replace('+00:00','Z')
        result = dict(candidate_sha256='1'*64,input_sha256='2'*64,evaluation_sha256='3'*64,
            original_decision=decision,result_file_sha256='4'*64,completed_at=at,
            original_ref=r'D:\qf_thin\results\synthetic.json')
        value = dict(schema_version=1,kind='RESEARCH_RESULT',producer_id=R.PRODUCER,
            result=result,result_sha256=sha256(canonical(result)),sent_at=at,nonce=nonce)
        return sign(value,self.key)

    def test_actual_32_turnover_preserves_receipts_and_original_consumer_restores(self):
        self.configure(); self.fill(); before=self.rows()
        reply=self.store.package(self.make('new'))
        self.assertEqual(reply['status'],'VERIFIED')
        with self.store.connect() as c:
            usage=R.retention_usage(c)
            event=json.loads(c.execute('SELECT event FROM payload_retirements').fetchone()[0])
            original=c.execute('SELECT archive FROM packages WHERE digest=?',(self.digest,)).fetchone()[0]
        self.assertEqual(usage['active_packages'],32); self.assertEqual(usage['recovery_packages'],1)
        self.assertEqual(original,b''); self.assertEqual(event['original_decision'],'TEST')
        self.assertFalse(event['economic_rejection_claimed'])
        # Uses the ORIGINAL Consumer.prepare, not a separate fake restore reader.
        prepared=self.consumer.prepare(self.digest)
        self.assertEqual(prepared['package_sha256'],self.digest)
        self.assertEqual((self.consumer.directory/self.digest/'input/manifest.json').read_bytes(),
                         canonical(self.manifest))
        old_reply=self.store.package(self.raw)
        self.assertTrue(old_reply['duplicate'])
        self.assertEqual(old_reply['receipt_id'],'package-'+self.digest)
        # A new random signed digest may sort before any historical row.
        # Bind by immutable digest, rather than treating row position as identity.
        after = {row[0]: row for row in self.rows()[0]}
        self.assertEqual(len(after), len(before[0]) + 1)
        for historical in before[0]:
            self.assertEqual(after[historical[0]][:-1], historical[:-1])

    def test_selected_historical_run_package_directory_and_keep_are_protected(self):
        self.configure(self.digest)
        with patch('executor.intake_v1.MAX_STORED_PACKAGES',1):
            with self.assertRaisesRegex(ContractError,'protected_set_full'):
                self.store.package(self.make('blocked'))
        self.configure()
        self.consumer.prepare(self.digest)
        with patch('executor.intake_v1.MAX_STORED_PACKAGES',1):
            with self.assertRaisesRegex(ContractError,'protected_set_full'):
                self.store.package(self.make('blocked-again'))
        self.assertEqual(self.rows()[0][0][-1],self.raw)
        self.assertEqual(self.rows()[2],[])

    def test_keep_unknown_state_and_recovery_dependency_not_recycled(self):
        self.configure()
        with self.store.connect() as c:
            c.execute("UPDATE packages SET status='UNKNOWN' WHERE digest=?",(self.digest,))
        with patch('executor.intake_v1.MAX_STORED_PACKAGES',1),self.assertRaisesRegex(ContractError,'protected_set_full'):
            self.store.package(self.make('blocked'))
        self.assertEqual(self.rows()[2],[])

    def test_keep_non_test_and_consumer_directory_are_never_recycled(self):
        self.configure()
        with self.store.connect() as c:c.execute('DELETE FROM packages WHERE digest=?',(self.digest,))
        raw=self.make('economic',test=False);self.store.package(raw)
        with patch('executor.intake_v1.MAX_STORED_PACKAGES',1),self.assertRaisesRegex(ContractError,'protected_set_full'):
            self.store.package(self.make('new'))
        self.assertEqual(self.rows()[2],[])

    def test_original_replacement_dependency_is_protected_without_run(self):
        self.configure()
        with patch.object(R,'ALLOWED_SUPERSEDED',{'e'*64:{'replacement':self.digest}}), \
                patch('executor.intake_v1.MAX_STORED_PACKAGES',1),self.assertRaisesRegex(ContractError,'protected_set_full'):
            self.store.package(self.make('new'))

    def test_archive_reader_supports_forward_real_dryrun_receipt_without_rewriting_history(self):
        self.configure();self.fill();self.store.package(self.make('new'))
        with self.store.connect() as c: before=c.execute('SELECT event FROM payload_retirements').fetchone()[0]
        self.consumer.prepare(self.digest)
        receipt={k:True for k in ('open','close','cancel','reconcile','circuit_breaker')}
        receipt.update(isolation='PASS',market_source='SYNTHETIC_TEST_ONLY')
        self.store.mark_dryrun(self.digest,receipt)
        with self.store.connect() as c:
            self.assertEqual(R.retention_usage(c)['active_packages'],32)
            self.assertEqual(c.execute('SELECT event FROM payload_retirements').fetchone()[0],before)
        self.assertTrue(self.consumer.prepare(self.digest)['resumed'])

    def test_byte_gate_and_disk_gate_do_not_retire_anything(self):
        self.configure();self.fill();before=self.rows();new=self.make('new')
        with self.store.connect() as c:size=R.retention_usage(c)['total_retained_archive_bytes']
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',size),self.assertRaisesRegex(ContractError,'capacity_reached'):
            self.store.package(new)
        self.assertEqual(before,self.rows())
        class Low: f_bavail=1;f_frsize=4096
        with patch('executor.intake_v1.os.statvfs',return_value=Low()),self.assertRaisesRegex(ContractError,'capacity_reached'):
            self.store.package(new)
        self.assertEqual(before,self.rows())

    def test_crash_after_backup_preserves_outbox_identity_and_resumes(self):
        self.configure();self.fill(); before=self.rows()
        new=self.make('new'); original=R._write_recovery
        def crash(*args,**kwargs): original(*args,**kwargs);raise RuntimeError('synthetic after fsync')
        with patch.object(R,'_write_recovery',crash),self.assertRaises(RuntimeError):self.store.package(new)
        self.assertEqual(before,self.rows())
        with self.store.connect() as c: usage=R.retention_usage(c)
        self.assertEqual(usage['uncommitted_or_extra_recovery_bytes'],len(self.raw))
        self.assertEqual(self.store.package(new)['status'],'VERIFIED')
        self.assertTrue(self.store.package(new)['duplicate'])

    def test_selection_changes_before_sql_commit_abort(self):
        self.configure(); self.fill(); before=self.rows(); original=R._write_recovery
        def changed(*args,**kwargs):
            path=original(*args,**kwargs)
            self.selection.write_bytes(canonical({'selected_package_sha256':self.digest}))
            return path
        with patch.object(R,'_write_recovery',changed),self.assertRaisesRegex(ContractError,'selection_changed'):
            self.store.package(self.make('new'))
        self.assertEqual(before,self.rows())

    def test_crash_after_sql_rolls_back_and_same_identity_resumes(self):
        self.configure();self.fill();before=self.rows();original=R._commit_retirement
        def crash(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('synthetic before commit')
        new=self.make('new')
        with patch.object(R,'_commit_retirement',crash),self.assertRaises(RuntimeError):self.store.package(new)
        self.assertEqual(before,self.rows());self.assertEqual(self.store.package(new)['status'],'VERIFIED')

    def test_consumer_lock_is_held_during_retirement(self):
        import sqlite3
        self.configure();self.fill();original=R._write_recovery;checked=[]
        def raced(*args,**kwargs):
            with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None) as c:
                with self.assertRaises(sqlite3.OperationalError):c.execute('BEGIN IMMEDIATE')
                checked.append(True)
            return original(*args,**kwargs)
        with patch.object(R,'_write_recovery',raced):self.store.package(self.make('new'))
        self.assertEqual(checked,[True])

    def test_no_writer_inventory_cannot_enable_and_changed_writer_backpressures(self):
        with self.assertRaisesRegex(ContractError, 'writer_inventory_required'):
            self.store.enable_turnover(consumer_directory=self.consumer.directory,
                consumer_inventory_sha256='c'*64, selection_files=[self.root/'missing'])
        self.configure();self.fill();before=self.rows()
        self.writer.write_text(self.writer.read_text()+'# changed after review\n')
        with self.assertRaisesRegex(ContractError, 'writer_source_changed'):
            self.store.package(self.make('unreviewed-writer'))
        self.assertEqual(before,self.rows())
        self.assertTrue(self.store.package(self.raw)['duplicate'])
        self.assertEqual(before,self.rows())

    def test_selection_cas_is_fixed_scope_preserves_fields_and_rejects_stale_hash(self):
        self.configure()
        self.selection.write_bytes(canonical({'selected_package_sha256':'f'*64,
            'run_id':'existing-run', 'resources':{'cpu_seconds':60}}))
        before=self.selection.read_bytes()
        reply=R.selection_compare_and_swap(self.store.turnover_policy,
            selection_file=self.selection,expected_sha256=sha256(before),
            selected_package_sha256=self.digest)
        self.assertEqual(reply['before_sha256'],sha256(before))
        self.assertEqual(reply['after_sha256'],sha256(self.selection.read_bytes()))
        self.assertEqual(json.loads(self.selection.read_bytes()),{
            'selected_package_sha256':self.digest,'run_id':'existing-run',
            'resources':{'cpu_seconds':60}})
        with self.assertRaisesRegex(ContractError,'cas_conflict'):
            R.selection_compare_and_swap(self.store.turnover_policy,
                selection_file=self.selection,expected_sha256=sha256(before),
                selected_package_sha256='e'*64)
        with self.assertRaisesRegex(ContractError,'cas_scope'):
            R.selection_compare_and_swap(self.store.turnover_policy,
                selection_file=self.root/'other.json',expected_sha256='c'*64,
                selected_package_sha256='e'*64)

    def test_late_selection_writer_is_serialized_not_double_hash_authorized(self):
        # The v1 independent-review counterexample wrote the selected digest at
        # the second _consumer_absence, after the final snapshot comparison.
        # Its legal replacement must wait on the SAME consumer DB transaction.
        import threading
        self.configure();self.fill();old=self.selection.read_bytes()
        original=R._consumer_absence;calls=[];started=threading.Event()
        finished=threading.Event();writer_result=[];threads=[]
        def writer():
            started.set()
            try:
                writer_result.append(R.selection_compare_and_swap(self.store.turnover_policy,
                    selection_file=self.selection, expected_sha256=sha256(old),
                    selected_package_sha256=self.digest))
            except BaseException as exc:writer_result.append(exc)
            finally:finished.set()
        def probe(*args,**kwargs):
            result=original(*args,**kwargs);calls.append(True)
            if len(calls)==2:
                thread=threading.Thread(target=writer);threads.append(thread);thread.start()
                self.assertTrue(started.wait(1));self.assertFalse(finished.wait(.1))
                self.assertEqual(self.selection.read_bytes(),old)
            return result
        with patch.object(R,'_consumer_absence',probe):
            self.assertEqual(self.store.package(self.make('late-writer'))['status'],'VERIFIED')
        for thread in threads:thread.join(5)
        self.assertTrue(finished.is_set());self.assertEqual(len(writer_result),1)
        self.assertIsInstance(writer_result[0],dict)
        # A selection ordered AFTER retirement can still use the adopted
        # original archived-payload consumer; this is not active-slot admission.
        self.assertEqual(self.consumer.prepare(self.digest)['package_sha256'],self.digest)

    def test_selection_cas_failure_before_replace_preserves_original(self):
        self.configure();before=self.selection.read_bytes()
        with patch.object(R.os,'replace',side_effect=RuntimeError('synthetic crash')):
            with self.assertRaisesRegex(RuntimeError,'synthetic crash'):
                R.selection_compare_and_swap(self.store.turnover_policy,
                    selection_file=self.selection, expected_sha256=sha256(before),
                    selected_package_sha256=self.digest)
        self.assertEqual(self.selection.read_bytes(),before)
        self.assertEqual(list(self.root.glob('*.selection-cas-*')),[])

    def test_original_duplicate_precedes_capacity_and_no_retirement(self):
        self.configure(self.digest);self.fill();before=self.rows()
        self.assertTrue(self.store.package(self.raw)['duplicate']);self.assertEqual(before,self.rows())

    def test_light_results_do_not_consume_full_slots_or_relabel_test(self):
        self.fill(); before=self.rows()
        value=self.result(); first=self.store.research_result(canonical(value))
        self.assertEqual(first['original_decision'],'TEST')
        self.assertEqual(first['execution_qualification'],'NOT_GRANTED')
        self.assertEqual(self.rows(),before)
        again=self.store.research_result(canonical(value))
        self.assertTrue(again['duplicate']);self.assertEqual(first['receipt_id'],again['receipt_id'])
        new_transport=self.result('result-2')
        reply=self.store.research_result(canonical(new_transport))
        self.assertEqual(reply['receipt_id'],first['receipt_id']);self.assertTrue(reply['duplicate'])

    def test_light_hash_signature_nonce_staleness_and_size_refuse(self):
        original=self.result();self.store.research_result(canonical(original))
        value=self.result(decision='REJECT')
        with self.assertRaisesRegex(ContractError,'nonce_replay'):
            self.store.research_result(canonical(value))
        value=self.result('fresh');value['result']['candidate_sha256']='5'*64
        with self.assertRaisesRegex(ContractError,'body_hash'):
            self.store.research_result(canonical(value))
        value=self.result('fresh');value['signature']='0'*128
        with self.assertRaises(ContractError):self.store.research_result(canonical(value))
        value=self.result('late');value['sent_at']=(self.now-timedelta(minutes=6)).isoformat().replace('+00:00','Z')
        value['result']['completed_at']=value['sent_at'];value['result_sha256']=sha256(canonical(value['result']))
        value=sign(value,self.key)
        with self.assertRaisesRegex(ContractError,'time_window'):
            self.store.research_result(canonical(value))
        with self.assertRaises(ContractError):self.store.research_result(b'x'*12001)

    def test_light_capacity_is_separate_bounded_and_exact_duplicate_survives(self):
        original=canonical(self.result());reply=self.store.research_result(original)
        with patch.object(L,'MAX_RESULTS',1):
            value=self.result('new','REJECT')
            with self.assertRaisesRegex(ContractError,'capacity_reached'):
                self.store.research_result(canonical(value))
            self.assertEqual(self.store.research_result(original)['receipt_id'],reply['receipt_id'])

    def test_light_and_full_archives_share_original_total_byte_cap_with_slots_available(self):
        value=self.result();raw=canonical(value)
        added=len(raw)+len(canonical(value['result']))
        with self.store.connect() as c:
            before=R.retention_usage(c)
        self.assertEqual(before['active_packages'],1)
        self.assertLess(added,L.MAX_RETAINED_BYTES)
        cap=before['total_retained_archive_bytes']+added-1
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',cap):
            with self.assertRaisesRegex(ContractError,'research_result_capacity_reached'):
                self.store.research_result(raw)
        self.store.research_result(raw)
        with self.store.connect() as c:
            usage=R.retention_usage(c)
        self.assertEqual(usage['total_research_result_bytes'],added)
        self.assertEqual(usage['total_retained_bytes'],before['total_retained_archive_bytes']+added)
        new=self.make('slot-available-but-bytes-full')
        # Archive-only arithmetic would admit this; combined arithmetic rejects.
        cap=usage['total_retained_archive_bytes']+len(new)
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',cap):
            with self.assertRaisesRegex(ContractError,'intake_capacity_reached'):
                self.store.package(new)
            self.assertTrue(self.store.package(self.raw)['duplicate'])
            self.assertTrue(self.store.research_result(raw)['duplicate'])

    def test_result_budget_unknown_schema_or_non_blob_never_counts_as_zero(self):
        with self.store.connect() as c:
            c.execute('DROP TABLE research_result_transports_v1')
        with self.assertRaisesRegex(ContractError,'storage_schema_unknown'):
            self.store.package(self.make('missing-budget-table'))
        L.ensure_tables(self.store.connect)
        with self.store.connect() as c:
            c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',
                      (R.PRODUCER,'a'*64,'bad','not-a-blob',self.now.isoformat()))
        with self.assertRaisesRegex(ContractError,'storage_integrity'):
            self.store.research_result(canonical(self.result()))

    def test_result_original_decision_bool_or_integer_is_rejected(self):
        for bad in (True,False,1,0):
            value=self.result(str(bad));value['result']['original_decision']=bad
            value['result_sha256']=sha256(canonical(value['result']));value=sign(value,self.key)
            with self.assertRaisesRegex(ContractError,'decision_or_reference'):
                self.store.research_result(canonical(value))


if __name__=='__main__':unittest.main(verbosity=2)
