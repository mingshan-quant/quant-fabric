"""Ordinary signed TEST lifecycle contracts; synthetic DB, no actual orders."""
import copy, json, sqlite3, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from producer.contract_v1 import ContractError, canonical, sha256
from executor import account_native_root as A, freqtrade_native_supervisor as N, native_recovery_v1 as R
from test_r55_ft10_execution import binding


class OrdinaryRotation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.db=self.root/'consumer.sqlite3'
        self.record=binding();self.record['account_gate_scope'].update(
            exchange='binance',account_id='existing-account',legacy_run_ids=[])
        record=self.record;db=self.db;root=self.root
        class Consumer:
            directory=root
            def connect(self):return sqlite3.connect(db)
        self.c=Consumer()
        with self.c.connect() as c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,record BLOB)')
            c.execute('INSERT INTO runs VALUES(?,?,?,?)',
                (record['package_sha256'],record['run_id'],'PREPARED',canonical(record)))
            c.execute('CREATE TABLE held(id TEXT,value TEXT)')
            c.execute("INSERT INTO held VALUES('pending','UNKNOWN')")
            c.execute('CREATE TABLE account(id TEXT,equity TEXT,peak TEXT,halt INTEGER)')
            c.execute("INSERT INTO account VALUES('existing-account','499.61','500.02',1)")
        self.control=self.root/record['package_sha256']/'control';self.control.mkdir(parents=True)
        self.n=N.NativeSupervisor(self.c,NS(uid=65532))
        self.n._inspect=Mock(return_value=None);self.n._preflight=Mock()
        self.n._verify_unit=Mock(return_value={'unit':'fixed-existing'})
        self.n._command=Mock(return_value=NS(returncode=0))
        self.plan={'unit':'fixed-existing','plan_sha256':'b'*64,'argv':['FIXED_TEST_ONLY']}

    def other(self, status, *, same=True, scoped=True):
        r=copy.deepcopy(self.record);r.update(package_sha256='c'*64,run_id='dry-'+'d'*32)
        if not scoped:r.pop('account_gate_scope')
        elif not same:r['account_gate_scope']['account_id']='foreign-account'
        with self.c.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?)',(r['package_sha256'],r['run_id'],status,canonical(r)))
        return r

    def test_same_account_unknown_writer_blocks_before_attempt_or_send(self):
        self.other('UNVERIFIED')
        with patch.object(R,'_quiet'),self.assertRaisesRegex(ContractError,'single_bot_slot_occupied'):
            self.n._start_current_test(self.record,self.plan,{})
        self.n._command.assert_not_called()
        self.assertFalse((self.control/'native_current_start_attempt.json').exists())

    def test_new_package_preserves_account_held_rows_and_old_foreign_history(self):
        foreign=self.other('UNVERIFIED',same=False)
        with patch.object(R,'_quiet') as quiet:
            self.n._start_current_test(self.record,self.plan,{})
        quiet.assert_called_once();self.n._command.assert_called_once_with(self.plan['argv'])
        with self.c.connect() as c:
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('pending','UNKNOWN')])
            self.assertEqual(c.execute('SELECT * FROM account').fetchall(),[('existing-account','499.61','500.02',1)])
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.record['package_sha256'],)).fetchone(),('STARTING',))
            self.assertEqual(c.execute('SELECT record FROM runs WHERE digest=?',(foreign['package_sha256'],)).fetchone()[0],canonical(foreign))
        original=(self.control/'native_current_start_attempt.json').read_bytes()
        self.n._inspect.return_value={'ActiveState':'active'}
        with patch.object(N,'_read',side_effect=lambda p:Path(p).read_bytes()):
            self.n._start_current_test(self.record,self.plan,{})
        self.assertEqual(self.n._command.call_count,1)
        self.assertEqual((self.control/'native_current_start_attempt.json').read_bytes(),original)

    def test_unknown_transport_cannot_send_again_or_clear_financial_rows(self):
        self.n._command.return_value=NS(returncode=1)
        with patch.object(R,'_quiet'):
            for _ in range(2):
                with self.assertRaisesRegex(ContractError,'start_unknown_inspect_only'):
                    self.n._start_current_test(self.record,self.plan,{})
        self.assertEqual(self.n._command.call_count,1)
        with self.c.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM runs').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('pending','UNKNOWN')])

    def test_unassigned_executed_history_is_not_silently_ignored(self):
        self.other('STOPPED',scoped=False)
        with self.c.connect() as c,self.assertRaisesRegex(ContractError,'unassigned_executed_run'):
            A.ordinary_slot(self.c,self.record,c)

    def test_legacy_foreign_assignment_requires_original_bytes(self):
        r={'run_id':'dry-'+'9'*32,'mode':'DRYRUN'};raw=canonical(r)
        with patch.dict(A._LEGACY_FOREIGN_RECORDS,{r['run_id']:sha256(raw)}):
            self.assertEqual(A.retained_scope(r,raw),A.encoded(['TEST','binance','qfthin-binance-test']))
            with self.assertRaisesRegex(ContractError,'ownership_record_changed'):
                A.retained_scope(r,raw+b' ')

    def test_dedicated_uid_cannot_write_from_another_account_cgroup(self):
        proc=self.root/'proc';proc.mkdir();expected='/system.slice/selected.service'
        for pid,group in ((11,expected),(12,'/system.slice/another.service')):
            p=proc/str(pid);p.mkdir();(p/'status').write_text('Uid:\t65532\t65532\t65532\t65532\n')
            (p/'cgroup').write_text('0::'+group+'\n')
        with self.assertRaisesRegex(ContractError,'extra_uid_writer'):
            N._single_uid_writer(65532,expected,proc)
        (proc/'12/cgroup').write_text('0::'+expected+'\n')
        self.assertEqual(N._single_uid_writer(65532,expected,proc),{11,12})
        (proc/'12/status').write_text('Uid:\t65532\t0\t0\t0\n')
        with self.assertRaisesRegex(ContractError,'extra_uid_writer'):
            N._single_uid_writer(65532,expected,proc)

    def test_recovery_uses_ordinary_slot_and_keeps_same_run(self):
        with self.c.connect() as c:c.execute("UPDATE runs SET status='UNVERIFIED'")
        self.n._firewall=Mock();self.n._command.return_value=NS(returncode=0,stdout=b'',stderr=b'')
        work=self.root/'recovery';work.mkdir()
        with (patch.object(A,'_isolated_reference',side_effect=AssertionError('NO_OLD_UPGRADE')),
              patch.object(R,'state_snapshot',return_value={'held':'same'}),patch.object(R,'_quiet')):
            R._start_reserved(self.n,self.record,self.plan,{},work,{'held':'same'})
        self.n._command.assert_called_once()
        with self.c.connect() as c:
            self.assertEqual(c.execute('SELECT run_id,status FROM runs').fetchall(),[(self.record['run_id'],'STARTING')])
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('pending','UNKNOWN')])


if __name__=='__main__':unittest.main()
