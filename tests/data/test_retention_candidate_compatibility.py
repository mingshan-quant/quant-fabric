"""Real admitted old rows may be ineligible to retire; no production writes."""
import io
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import test_r41_capacity as F
from executor import rejected_retention_v1 as R
from executor.intake_v1 import unpack,validate_contents
from producer.contract_v1 import ContractError,canonical,identity_hash,sha256,sign


class CandidateCompatibility(unittest.TestCase):
    configure=F.Capacity.configure
    fill=F.Capacity.fill
    rows=F.Capacity.rows
    tearDown=F.Capacity.tearDown

    def setUp(self):
        F.Capacity.setUp(self)
        self.configure()

    def make(self,version,test=True):
        raw=F.Capacity.make(self,version,test)
        if version!='initial'and not version.startswith('bad-')and version!='wrong-engine':return raw
        manifest,files=unpack(raw)
        evidence=json.loads(files['evidence.json'])
        if version=='wrong-engine':evidence['freqtrade_version']='2026.8'
        else:evidence['funding_basis']='SYNTHETIC escaped surrogate: '+chr(0xd800)
        files['evidence.json']=json.dumps(evidence,ensure_ascii=True,separators=(',',':')).encode()
        manifest['files']={name:{'bytes':len(body),'sha256':sha256(body)}for name,body in files.items()}
        manifest.pop('signature');manifest=sign(manifest,self.key)
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED)as archive:
            for name,body in files.items():archive.writestr(name,body)
            archive.writestr('manifest.json',canonical(manifest))
        return out.getvalue()

    def original(self,digest=None):
        with self.store.connect()as c:return c.execute('SELECT * FROM packages WHERE digest=?',(digest or self.digest,)).fetchone()

    def retirement(self):
        with self.store.connect()as c:return json.loads(c.execute('SELECT event FROM payload_retirements').fetchone()[0])

    def fill_bad(self):
        for i in range(31):self.assertEqual(self.store.package(self.make('bad-'+str(i)))['status'],'VERIFIED')

    def test_real_intake_accepts_original_while_retirement_evidence_string_rejects(self):
        manifest,files=unpack(self.raw)
        self.assertEqual(validate_contents(manifest,files)['signature'],'PASS')
        self.assertEqual(self.original()[3],'VERIFIED')
        with self.assertRaisesRegex(ContractError,'illegal_unicode'):R._evidence_data(files['evidence.json'])
        self.assertTrue(self.store.package(self.raw)['duplicate'])

    def test_first_bad_row_protected_later_valid_row_retires_and_receipts_survive(self):
        self.fill();before=self.rows();old=self.original()
        receipt=self.store.package(self.make('incoming'))
        self.assertEqual(receipt['status'],'VERIFIED')
        self.assertEqual(self.original(),old)
        event=self.retirement();self.assertNotEqual(event['digest'],self.digest)
        self.assertEqual(event['protected_candidate_count'],1)
        self.assertEqual(event['protected_candidates'],[{'package_sha256':self.digest,'reason':'illegal_unicode'}])
        self.assertFalse(event['protected_candidates_truncated'])
        self.assertFalse(event['protection_scan_complete'])
        after=self.rows();old_by_digest={row[0]:row for row in before[0]}
        for row in after[0]:
            if row[0]in old_by_digest:
                self.assertEqual(row[:-1],old_by_digest[row[0]][:-1])
        self.assertEqual(after[1][:len(before[1])],before[1])
        duplicate=self.store.package(self.raw)
        self.assertTrue(duplicate['duplicate']);self.assertEqual(duplicate['receipt_id'],'package-'+self.digest)
        # Original compatible Consumer restores the actual later signed payload.
        record=self.consumer.prepare(event['digest']);self.assertEqual(record['package_sha256'],event['digest'])

    def test_all_ineligible_is_only_original_backpressure_no_new_ledger_row(self):
        self.fill_bad();before=self.rows()
        with self.assertRaisesRegex(ContractError,'^intake_capacity_protected_set_full$')as failure:
            self.store.package(self.make('incoming'))
        report=failure.exception.retention_protection
        self.assertEqual(report['protected_candidate_count'],32)
        self.assertEqual(len(report['protected_candidates']),32)
        self.assertTrue(report['protection_scan_complete'])
        self.assertFalse(report['protected_candidates_truncated'])
        self.assertEqual({row['reason']for row in report['protected_candidates']},{'illegal_unicode'})
        self.assertEqual(self.rows(),before)

    def test_legacy_overcap_diagnostics_stay_32_with_explicit_truncation(self):
        self.fill_bad()
        # Synthetic old backlog, inserted directly into this private fixture;
        # no configured32 cap is raised or new admission claimed.
        for i in range(8):
            raw=self.make('bad-legacy-'+str(i));manifest,_=unpack(raw);digest=identity_hash(manifest)
            initial=self.original()
            with self.store.connect()as c:
                c.execute('INSERT INTO packages VALUES(?,?,?,?,?,?,?,?)',
                    (digest,R.PRODUCER,'package-'+digest,*initial[3:6],canonical(manifest),raw))
        before=self.rows()
        with self.assertRaisesRegex(ContractError,'protected_set_full')as failure:self.store.package(self.make('incoming'))
        report=failure.exception.retention_protection
        self.assertEqual(report['protected_candidate_count'],40)
        self.assertEqual(len(report['protected_candidates']),32)
        self.assertTrue(report['protected_candidates_truncated']);self.assertTrue(report['protection_scan_complete'])
        self.assertLess(len(canonical(report)),6000)
        self.assertEqual(self.rows(),before)

    def test_corrupt_candidate_archive_or_manifest_is_protected_not_global_failure(self):
        self.fill()
        with self.store.connect()as c:c.execute('UPDATE packages SET archive=? WHERE digest=?',(b'not-a-zip',self.digest))
        before=self.original()
        self.assertEqual(self.store.package(self.make('incoming'))['status'],'VERIFIED')
        self.assertEqual(self.original(),before)
        self.assertEqual(self.retirement()['protected_candidates'][0]['reason'],'candidate_archive_invalid')

    def test_old_consumer_history_and_selection_keep_original_protection_priority(self):
        self.fill();old=self.original();record=self.consumer.prepare(self.digest)
        with self.consumer.connect()as c:c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?",(self.digest,))
        with self.consumer.connect()as c:before=c.execute('SELECT * FROM runs').fetchall()
        self.assertEqual(self.store.package(self.make('incoming'))['status'],'VERIFIED')
        self.assertEqual(self.original(),old)
        self.assertEqual(self.retirement()['protected_candidates'][0]['reason'],'retention_consumer_directory_reference')
        with self.consumer.connect()as c:self.assertEqual(c.execute('SELECT * FROM runs').fetchall(),before)
        self.assertEqual(record['package_sha256'],self.digest)

    def test_historical_database_reference_alone_protects_missing_run_directory(self):
        self.fill();self.consumer.prepare(self.digest);before=self.original()
        # Preserve all synthetic prepared bytes while independently exercising
        # the history ledger guard when its canonical directory is unavailable.
        kept=self.root/'kept-synthetic-history-original'
        (self.consumer.directory/self.digest).rename(kept)
        with self.consumer.connect()as c:c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?",(self.digest,))
        self.assertEqual(self.store.package(self.make('incoming'))['status'],'VERIFIED')
        self.assertEqual(self.original(),before);self.assertTrue(kept.exists())
        self.assertEqual(self.retirement()['protected_candidates'][0]['reason'],'retention_consumer_reference')

    def test_selected_candidate_is_protected_without_parsing_its_evidence(self):
        self.fill();self.configure(self.digest);before=self.original()
        self.assertEqual(self.store.package(self.make('incoming'))['status'],'VERIFIED')
        self.assertEqual(self.original(),before)
        self.assertEqual(self.retirement()['protected_candidates'][0]['reason'],'selection_or_recovery_reference')

    def test_global_selector_consumer_ledger_or_custody_errors_are_not_swallowed(self):
        self.fill();before=self.rows()
        cases=(('_selection_refs',ContractError('retention_selection_schema_unknown')),
               ('_consumer_absence',ContractError('retention_consumer_unreadable')),
               ('retention_usage',ContractError('retention_ledger_inconsistent')),
               ('_write_recovery',OSError('SYNTHETIC custody I/O error')),
               ('_commit_retirement',ContractError('retention_compare_and_swap')))
        for name,error in cases:
            with self.subTest(name=name),patch.object(R,name,side_effect=error)as operation:
                with self.assertRaises(type(error))as failure:self.store.package(self.make('incoming-'+name))
                self.assertIs(failure.exception,error)
                if name in ('_write_recovery','_commit_retirement'):self.assertEqual(operation.call_count,1)
            self.assertEqual(self.rows(),before)

    def test_global_registered_key_failures_are_not_candidate_skips(self):
        self.fill();before=self.rows();original=self.store.key
        for error in (ContractError('producer_not_registered'),'malformed'):
            count=0
            def key(producer):
                nonlocal count
                count+=1
                if count==1:return original(producer)  # authentic incoming request
                if isinstance(error,Exception):raise error
                return error
            with patch.object(self.store,'key',key):
                expected='producer_not_registered'if isinstance(error,Exception)else'public_key_format'
                with self.assertRaisesRegex(ContractError,'^'+expected+'$'):self.store.package(self.make('incoming-key'))
            self.assertEqual(self.rows(),before)

    def test_invalid_incoming_keeps_original_admission_and_cannot_retire(self):
        self.fill();before=self.rows()
        with patch.object(R,'retire_one_unreferenced',side_effect=AssertionError('must not retire bad incoming')):
            with self.assertRaisesRegex(ContractError,'freqtrade_version_not_accepted'):
                self.store.package(self.make('wrong-engine'))
        self.assertEqual(self.rows(),before)


if __name__=='__main__':unittest.main(verbosity=2)
