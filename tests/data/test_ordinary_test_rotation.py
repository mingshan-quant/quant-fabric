"""Ordinary signed TEST lifecycle contracts; synthetic DB, no actual orders."""
import copy, json, os, sqlite3, stat, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from producer.contract_v1 import ContractError, canonical, sha256
from executor import account_native_root as A, freqtrade_native_supervisor as N, native_recovery_v1 as R
from test_r55_ft10_execution import binding


class AtomicPublication(unittest.TestCase):
    def test_requested_mode_survives_private_umask_and_cas(self):
        from executor import native_test_rotation as T
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();public=root/'bootstrap.py';private=root/'selection.json'
            raw=b'# immutable bootstrap fixture\n';previous=os.umask(0o077)
            try:
                T.atomic(public,raw,mode=0o444)
                T.atomic(private,b'{}')
                self.assertEqual(stat.S_IMODE(public.stat().st_mode),0o444)
                self.assertEqual(stat.S_IMODE(private.stat().st_mode),0o600)
                T.atomic(public,raw,before=raw,mode=0o444)
                self.assertEqual(public.read_bytes(),raw)
                self.assertEqual(stat.S_IMODE(public.stat().st_mode),0o444)
                with self.assertRaisesRegex(ContractError,'configuration_CAS_changed'):
                    T.atomic(public,b'changed',before=b'wrong',mode=0o444)
                self.assertEqual(public.read_bytes(),raw)
            finally:os.umask(previous)

    @unittest.skipUnless(sys.platform=='linux' and os.geteuid()==0,
                         'requires isolated Linux root to drop to sandbox UID 65532')
    def test_sandbox_uid_reads_bootstrap_but_not_default_private_publication(self):
        from executor import native_test_rotation as T
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();root.chmod(0o755)
            public=root/'bootstrap.py';private=root/'selection.json';previous=os.umask(0o077)
            try:
                T.atomic(public,b'bootstrap fixture',mode=0o444)
                T.atomic(private,b'private fixture')
            finally:os.umask(previous)
            script=('import os,pathlib,sys\nassert os.geteuid()==os.getegid()==65532\n'
                    'assert pathlib.Path(sys.argv[1]).read_bytes()==b"bootstrap fixture"\n'
                    'try: pathlib.Path(sys.argv[2]).read_bytes()\n'
                    'except PermissionError: pass\nelse: raise AssertionError("private publication readable")\n')
            result=subprocess.run([sys.executable,'-I','-B','-c',script,str(public),str(private)],
                                  user=65532,group=65532,extra_groups=[],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)


class MarketFirewallResume(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        digest = 'a' * 64
        self.limits = NS(hosts_sha256=digest, hosts_path=str(N.CONFIG.with_name(
            'native-market-' + digest + '.hosts')), ipv4_chain='QF_M4_' + 'A' * 14,
            ipv6_chain='QF_M6_' + 'A' * 14, uid=65532, allowed_binance_ips=('8.8.8.8',),
            validate=Mock())
        self.supervisor = N.NativeSupervisor(None, self.limits)
        self.supervisor._network_files = Mock()
        self.supervisor._command = self.kernel
        self.published = {}
        self.writes = []
        self.fail_v6 = False
        for mock in (patch.object(R, '_command', self.kernel),
                     patch.object(R.os, 'readlink', return_value='host-net'),
                     patch.object(N, '_read', side_effect=lambda path: Path(path).read_bytes())):
            mock.start()
            self.addCleanup(mock.stop)

    def kernel(self, argv, *, input_data=None):
        binary = Path(argv[0]).name
        version = '6' if binary.startswith('ip6') else '4'
        chain = getattr(self.limits, 'ipv' + version + '_chain')
        jump = f'-A OUTPUT -m owner --uid-owner 65532 -j {chain}\n'
        if input_data is not None:
            self.writes.append(binary)
            self.assertNotIn(version, self.published)
            self.assertEqual(input_data.decode().splitlines()[-2],
                             f'-I OUTPUT 1 -m owner --uid-owner 65532 -j {chain}')
            if version == '6' and self.fail_v6:
                raise subprocess.TimeoutExpired(argv, 30)
            body = f'-N {chain}\n'
            if version == '4':
                body += f'-A {chain} -d 8.8.8.8/32 -p tcp -m tcp --dport 443 -j ACCEPT\n'
            self.published[version] = (body + f'-A {chain} -j REJECT\n').encode()
        elif argv[-1] == 'OUTPUT':
            return NS(returncode=0, stdout=b'-P OUTPUT ACCEPT\n' +
                      (jump.encode() if version in self.published else b''), stderr=b'')
        elif version not in self.published:
            return NS(returncode=1, stdout=b'', stderr=b'No chain/target/match by that name')
        else:
            return NS(returncode=0, stdout=self.published[version], stderr=b'')
        return NS(returncode=0, stdout=b'', stderr=b'')

    def test_resume_inspects_both_and_only_writes_uncommitted_family(self):
        self.fail_v6 = True
        with self.assertRaises(subprocess.TimeoutExpired):
            R.restore_market_firewall(self.supervisor, self.work)
        self.assertEqual(self.writes, ['iptables-restore', 'ip6tables-restore'])
        intent = (self.work / (self.limits.ipv6_chain + '.intent.json')).read_bytes()
        self.fail_v6 = False
        R.restore_market_firewall(self.supervisor, self.work)
        self.assertEqual(self.writes, ['iptables-restore', 'ip6tables-restore', 'ip6tables-restore'])
        self.assertEqual((self.work / (self.limits.ipv6_chain + '.intent.json')).read_bytes(), intent)
        R.restore_market_firewall(self.supervisor, self.work)
        self.assertEqual(len(self.writes), 3)

    def test_unexpected_existing_family_blocks_other_writes(self):
        self.published['6'] = f'-N {self.limits.ipv6_chain}\n'.encode()
        with self.assertRaisesRegex(ContractError, 'final_reject_required'):
            R.restore_market_firewall(self.supervisor, self.work)
        self.assertEqual(self.writes, [])

    def test_foreign_recipe_refused_before_writing_chain(self):
        (self.work / (self.limits.ipv4_chain + '.intent.json')).write_bytes(b'old')
        with self.assertRaisesRegex(ContractError, 'intent_changed'):
            R.restore_market_firewall(self.supervisor, self.work)
        self.assertEqual(self.writes, [])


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

    def arm_live(self):
        # Use the existing real preparation boundary, including its current
        # LIVE adapter/support/identity contract; no hand-edited TEST binding.
        from test_live_execution import LivePreparation, prepare_legacy_live
        from test_freqtrade_consumer import NOW
        fixture=LivePreparation('test_live_prepares_separate_namespace_without_signed_package_or_history_change')
        fixture.setUp();self.addCleanup(fixture.tearDown)
        digest=fixture.add('2026.10');profile=fixture.make_profile()
        cfg=json.loads(profile.read_bytes());cfg['account_id']='existing-account';profile.write_bytes(canonical(cfg))
        self.record=prepare_legacy_live(fixture.c,digest,now=NOW,profile=profile)
        self.control=self.root/digest/'control';self.control.mkdir(parents=True)
        with self.c.connect()as c:c.execute('UPDATE runs SET digest=?,run_id=?,record=?',
            (digest,self.record['run_id'],canonical(self.record)))

    def start_at_entry(self):
        from executor import freqtrade_supervisor as collector
        self.c._authoritative=lambda record:record
        self.n.plan=Mock(return_value=self.plan);self.n._quota=Mock()
        self.n.limits=NS(uid=0,memory_bytes=1024,release_root=str(ROOT),
            collector_source_sha256=sha256(Path(collector.__file__).read_bytes()))
        base=self.control.parent
        (base/'input').mkdir(exist_ok=True);(base/'state').mkdir(exist_ok=True)
        with patch.object(N,'_host_memory',return_value=(1024*1024,1024*1024)),\
             patch.object(N,'_read',side_effect=lambda p,**kwargs:Path(p).read_bytes()):
            return self.n.start_or_resume(self.record,local_preflight={})

    def test_cold_live_restores_original_policy_after_reservation_before_same_run_start(self):
        self.arm_live();self.n._firewall=Mock(side_effect=ContractError('native_firewall_read_failed'));order=[]
        def restored(supervisor,work):
            with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs').fetchone()[0],'STARTING')
            self.assertTrue((self.control/'native_current_start_attempt.json').exists())
            self.assertEqual(work.parent,self.control/'native_boot_recovery');self.assertTrue(work.name.startswith('live-firewall-'))
            order.append('original_policy')
        self.n._command.side_effect=lambda argv:(order.append('same_run_start')or NS(returncode=0))
        with patch.object(R,'_quiet'),patch.object(R,'restore_firewall',side_effect=restored):
            self.start_at_entry()
        self.assertEqual(order,['original_policy','same_run_start'])
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('pending','UNKNOWN')])
            self.assertEqual(c.execute('SELECT * FROM account').fetchall(),[('existing-account','499.61','500.02',1)])

    def test_test_entry_still_requires_existing_policy_before_slot_or_start(self):
        self.n._firewall=Mock(side_effect=ContractError('native_firewall_read_failed'))
        with patch.object(R,'_quiet')as quiet,patch.object(R,'restore_firewall')as restore:
            with self.assertRaisesRegex(ContractError,'native_firewall_read_failed'):
                self.start_at_entry()
        quiet.assert_not_called();restore.assert_not_called();self.n._command.assert_not_called()
        self.assertFalse((self.control/'native_current_start_attempt.json').exists())

    def arm_failed_live(self):
        self.arm_live();self.n._firewall=Mock()
        with patch.object(R,'_quiet'):self.start_at_entry()
        self.n._command.reset_mock();self.n._firewall.reset_mock()
        self.n._inspect.side_effect=[{'ActiveState':'failed'},{'ActiveState':'active'}]

    def test_failed_live_entry_rejects_missing_policy_before_any_restart_command(self):
        self.arm_failed_live()
        self.n._firewall.side_effect=ContractError('native_firewall_read_failed')
        with patch.object(R,'_quiet'),patch.object(R,'restore_firewall')as restore:
            with self.assertRaisesRegex(ContractError,'native_firewall_read_failed'):
                self.start_at_entry()
        self.n._command.assert_not_called();restore.assert_not_called()

    def test_failed_live_entry_checks_policy_before_reset_and_same_unit_start(self):
        self.arm_failed_live();order=[]
        self.n._firewall.side_effect=lambda:order.append('firewall')
        self.n._command.side_effect=lambda argv:(order.append(argv[1])or NS(returncode=0))
        with patch.object(R,'_quiet'),patch.object(R,'restore_firewall')as restore:
            self.start_at_entry()
        restore.assert_not_called();self.assertEqual(order,['firewall','reset-failed','start'])

    def test_live_existing_policy_needs_no_restore_and_active_child_needs_no_start(self):
        self.arm_live();self.n._firewall=Mock()
        with patch.object(R,'_quiet'),patch.object(R,'restore_firewall')as restore:
            self.n._start_current_test(self.record,self.plan,{})
        restore.assert_not_called();self.assertFalse((self.control/'native_boot_recovery').exists())
        original=(self.control/'native_current_start_attempt.json').read_bytes();self.n._inspect.return_value={'ActiveState':'active'}
        self.n._command.reset_mock();self.n._firewall.reset_mock()
        with patch.object(N,'_read',side_effect=lambda p:Path(p).read_bytes()),patch.object(R,'restore_firewall')as restore:
            self.n._start_current_test(self.record,self.plan,{})
        restore.assert_not_called();self.n._firewall.assert_not_called();self.n._command.assert_not_called()
        self.assertEqual((self.control/'native_current_start_attempt.json').read_bytes(),original)

    def test_live_policy_failure_never_launches_and_unknown_boot_attempt_is_not_repeated(self):
        self.arm_live();self.n._firewall=Mock(side_effect=ContractError('native_firewall_chain_shape'))
        with patch.object(R,'_quiet'),patch.object(R,'restore_firewall',side_effect=ContractError('native_firewall_chain_shape'))as restore:
            with self.assertRaisesRegex(ContractError,'chain_shape'):self.n._start_current_test(self.record,self.plan,{})
            with self.assertRaisesRegex(ContractError,'recovery_unknown_inspect'):self.n._start_current_test(self.record,self.plan,{})
        restore.assert_called_once();self.n._command.assert_not_called()
        with self.c.connect()as c:self.assertEqual(c.execute('SELECT count(*) FROM runs').fetchone()[0],1)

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


class AutomaticTurnover(unittest.TestCase):
    def test_systemd_stop_deadline_is_forwarded_without_extending_other_commands(self):
        from executor import native_test_rotation as T
        with patch.object(T.subprocess,'run',return_value=NS(returncode=0))as run:
            T.command(['/usr/bin/systemctl','stop','qf-native-example.service'],timeout=120)
            self.assertEqual(run.call_args.kwargs['timeout'],120)
            T.command(['/usr/bin/systemctl','show','qf-native-example.service'])
            self.assertEqual(run.call_args.kwargs['timeout'],45)
    def setUp(self):
        from executor import native_test_rotation as T
        from datetime import datetime,timezone
        self.T=T;self.now=datetime(2026,11,4,0,tzinfo=timezone.utc)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.db=self.root/'consumer.sqlite3'
        root,db=self.root,self.db
        class Consumer:
            directory=root
            def connect(self):return sqlite3.connect(db)
        self.c=Consumer();self.cfg=self.root/'native_runtime.json'
        self.before=b'{"selected_package_sha256":"old"}'
        self.after=b'{"selected_package_sha256":"next"}'
        self.cfg.write_bytes(self.before)
        with self.c.connect()as c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY,status TEXT)')
            c.executemany('INSERT INTO runs VALUES(?,?)',[('old','RUNNING'),('next','PREPARED')])
        import base64
        self.event={'phase':'SELECTION_COMMIT_INTENT','old':'old','next':'next',
            'before':base64.b64encode(self.before).decode(),'after':base64.b64encode(self.after).decode()}
    def resume(self):
        with patch.object(N,'CONFIG',self.cfg),patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()),patch.object(self.T,'command',side_effect=AssertionError('no actuator during inspect')):
            self.T.finish_committed_selection(self.c)
    def live_deployment(self):
        release=self.root/'06_services/research-executor-v1/releases/original';release.mkdir(parents=True)
        source=release/'support.py';source.write_bytes(b'# frozen fixture\n')
        (release/'SOURCE_MANIFEST.json').write_bytes(canonical({'source_commit':'d'*40,'files':{'support.py':sha256(source.read_bytes())}}))
        profile=release/'live-profile.json';profile.write_bytes(b'{"marker":"original-profile"}');profile.chmod(0o600)
        cfg=self.root/'09_configs/research_executor_v1';cfg.mkdir(parents=True)
        (cfg/'live_deployment.json').write_bytes(canonical({'schema_version':1,'source_commit':'d'*40,
            'release_root':str(release),'credentials_file':'UNOPENED','credentials_identity':{},'limits':{}}))
        return profile
    def test_live_due_uses_verified_deployment_profile_without_stopping_current_run(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        record['mode']='LIVE';profile=self.live_deployment()
        with patch.object(N,'ROOT',self.root),patch.object(self.T,'_candidate',return_value=None)as candidate:
            self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now))
        self.assertEqual(candidate.call_args.args[1],profile)
        self.assertEqual(candidate.call_args.kwargs['execution_mode'],'LIVE')
        self.assertEqual(self.cfg.read_bytes(),before);command.assert_not_called();feedback.assert_not_called()
    def test_changed_deployment_cannot_fall_back_to_code_relative_live_profile(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        record['mode']='LIVE';profile=self.live_deployment();profile.with_name('support.py').write_bytes(b'changed')
        with patch.object(N,'ROOT',self.root),patch.object(self.T,'_candidate')as candidate,self.assertRaisesRegex(ValueError,'qf_live_release_content_changed'):
            self.T.consider(supervisor,record,observed,now=self.now)
        candidate.assert_not_called();command.assert_not_called();feedback.assert_not_called()
        self.assertEqual(self.cfg.read_bytes(),before)
    @unittest.skipUnless(__import__('os').geteuid()==0,'actual UID drop requires the Root test container')
    def test_parent_private_umask_keeps_strategy_and_gate_readable_without_ledger_access(self):
        import os,subprocess
        from test_live_execution import LivePreparation, prepare_legacy_live
        from test_freqtrade_consumer import NOW
        from executor.freqtrade_supervisor import _atomic
        fixture=LivePreparation('test_live_prepares_separate_namespace_without_signed_package_or_history_change')
        fixture.setUp();self.addCleanup(fixture.tearDown);fixture.root.chmod(0o711)
        digest=fixture.add('2026.10');profile=fixture.make_profile();previous=os.umask(0o077)
        try:
            prepare_legacy_live(fixture.c,digest,now=NOW,profile=profile)
            base=fixture.c.directory/digest;(base/'control').mkdir(mode=0o755)
            _atomic(base/'control/entry_gate.json',{'new_entries_allowed':False})
            N._sandbox_paths(base)
        finally:os.umask(previous)
        def drop():os.setgroups([]);os.setgid(65532);os.setuid(65532)
        code="from pathlib import Path;import sys\np=Path(sys.argv[1]);s=p/'input/strategies';assert list(s.iterdir());(s/'strategy.py').read_bytes();(p/'input/config.json').read_bytes();(p/'control/entry_gate.json').read_bytes()\ntry:Path(sys.argv[2]).read_bytes()\nexcept PermissionError:raise SystemExit(0)\nraise SystemExit(2)"
        result=subprocess.run([sys.executable,'-I','-S','-B','-c',code,str(base),str(fixture.c.db)],preexec_fn=drop,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
    def test_flatness_and_actual_fills_control_the_72h_clock(self):
        from datetime import timedelta
        snapshot={'trades':[],'orders':[],'completed_rounds':0}
        start=self.now-timedelta(hours=72)
        self.assertEqual(self.T.due(snapshot,start,self.now),'NO_FILL_72_HOURS')
        self.assertIsNone(self.T.due(snapshot,start+timedelta(seconds=1),self.now))
        snapshot['orders']=[{'filled':1,'ft_is_open':False,'order_filled_date':(self.now-timedelta(hours=71)).isoformat(),
            'order_date':start.isoformat()}]
        self.assertIsNone(self.T.due(snapshot,start,self.now))
        snapshot['orders'][0]['filled']=0
        self.assertEqual(self.T.due(snapshot,start,self.now),'NO_FILL_72_HOURS')
        snapshot['completed_rounds']=3
        self.assertEqual(self.T.due(snapshot,self.now,self.now),'THREE_CLOSED_TRADES')
        snapshot['trades']=[{'is_open':True}]
        self.assertIsNone(self.T.due(snapshot,start,self.now))
        snapshot['trades']=[];snapshot['orders'][0]['ft_is_open']=True
        self.assertIsNone(self.T.due(snapshot,start,self.now))
    def test_expired_flat_package_can_refresh_before_72h_but_never_forces_open_position(self):
        snapshot={'trades':[],'orders':[],'completed_rounds':0}
        deadline=self.now.isoformat()
        self.assertEqual(self.T.due(snapshot,self.now,self.now,deadline),'EXPIRED_PACKAGE_FLAT')
        snapshot['trades']=[{'is_open':True}]
        self.assertIsNone(self.T.due(snapshot,self.now,self.now,deadline))
        snapshot['trades']=[];snapshot['orders']=[{'ft_is_open':True}]
        self.assertIsNone(self.T.due(snapshot,self.now,self.now,deadline))

    def test_SQL_commit_then_config_crash_finishes_once_without_restop(self):
        self.T.save(self.T.transition_path(self.root),self.event)
        with self.c.connect()as c:c.execute("UPDATE runs SET status='STOPPED' WHERE digest='old'")
        self.resume();self.resume()
        self.assertEqual(self.cfg.read_bytes(),self.after)
        self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'SELECTED')
        with self.c.connect()as c:self.assertEqual(c.execute('SELECT digest,status FROM runs ORDER BY digest').fetchall(),[('next','PREPARED'),('old','STOPPED')])

    def test_signed_retirement_recovery_needs_the_original_in_window_commit(self):
        from contextlib import nullcontext

        path = self.T.transition_path(self.root)
        authority = {'writer_package_sha256': 'old', 'successor_package_sha256': 'next',
                     'successor_admission_sha256': 'a' * 64,
                     'execute_at': '2026-11-04T01:00:00Z', 'expires_at': '2026-11-04T02:00:00Z'}
        event = dict(self.event, reason='SIGNED_RETIREMENT_FLAT', signed_retirement=authority,
                     live_entry_admission_sha256='a' * 64)
        with self.c.connect() as c:
            c.execute("UPDATE runs SET status='STOPPED' WHERE digest='old'")
        self.c.check_live_selection = Mock(return_value='a' * 64)
        with (patch.object(N, 'EXECUTION_ENVIRONMENT', 'LIVE'),
              patch.object(self.T, 'sync_live_selection') as sync,
              patch('executor.live_selection_v1.selection_lock', return_value=nullcontext())):
            for changed in (dict(retirement_committed_at=authority['expires_at']),
                            dict(retirement_committed_at='2026-11-04T01:59:59Z', live_entry_admission_sha256='b' * 64)):
                self.T.save(path, dict(event, **changed))
                with self.assertRaisesRegex(ContractError, 'retirement_cutover_authority_expired'):
                    self.resume()
                self.assertEqual(self.cfg.read_bytes(), self.before)
            sync.assert_not_called()
            self.T.save(path, dict(event, retirement_committed_at='2026-11-04T01:59:59Z'))
            self.resume()
            self.assertEqual(self.cfg.read_bytes(), self.after)
            sync.assert_called_once_with(self.c, 'next')

    def test_live_upgrade_preserves_already_running_legacy_selection(self):
        from contextlib import nullcontext

        self.cfg.write_bytes(self.after)
        path = self.T.transition_path(self.root)
        self.T.save(path, dict(self.event, phase='SELECTED'))
        original = path.read_bytes()
        with self.c.connect() as c:
            c.executemany('UPDATE runs SET status=? WHERE digest=?', [('STOPPED', 'old'), ('RUNNING', 'next')])
        self.c.check_live_selection = Mock(side_effect=AssertionError('legacy writer is already running'))
        with (patch.object(N, 'EXECUTION_ENVIRONMENT', 'LIVE'), patch.object(self.T, 'sync_live_selection') as sync,
              patch('executor.live_selection_v1.selection_lock', return_value=nullcontext())):
            self.resume()
            sync.assert_called_once_with(self.c, 'next')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.cfg.read_bytes(), self.after)
        self.c.check_live_selection.assert_not_called()

    def test_completed_live_selection_preserves_verified_same_run_net_generation(self):
        import base64
        from contextlib import nullcontext

        proof = dict(schema='native_current_LIVE_runtime_v1', run_id='same-live-run', package_sha256='next')
        previous = dict(selected_package_sha256='next', preflight=dict(proof, plan_sha256='old'),
                        limits=dict(uid=65532, release_root='old', cpu_millis=500))
        current = dict(previous, preflight=dict(proof, plan_sha256='new', live_net_worker_sha256='a'*64),
                       limits=dict(previous['limits'], release_root='new'))
        path = self.T.transition_path(self.root)
        event = dict(self.event, phase='SELECTED', after=base64.b64encode(canonical(previous)).decode())
        self.T.save(path, event)
        original = path.read_bytes()
        self.cfg.write_bytes(canonical(current))
        record = dict(package_sha256='next', run_id='same-live-run')
        with self.c.connect() as c:
            c.execute('ALTER TABLE runs ADD record TEXT')
            c.execute("UPDATE runs SET status='STOPPED' WHERE digest='old'")
            c.execute("UPDATE runs SET status='RUNNING',record=? WHERE digest='next'", (json.dumps(record),))
        self.c._authoritative = Mock(return_value=record)
        supervisor = Mock()
        with (patch.object(N, 'EXECUTION_ENVIRONMENT', 'LIVE'),
              patch.object(N, '_configured_supervisor', return_value=supervisor),
              patch.object(self.T, 'sync_live_selection') as sync,
              patch('executor.live_selection_v1.selection_lock', return_value=nullcontext())):
            self.resume()
            supervisor._preflight.assert_called_once_with(record, supervisor.plan.return_value, current['preflight'])
            supervisor._net_worker_artifacts.assert_not_called()
            sync.assert_not_called()
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(self.cfg.read_bytes(), canonical(current))
            self.T.save(path, dict(event, phase='SELECTION_COMMIT_INTENT'))
            with self.assertRaisesRegex(ContractError, 'selection_unknown_changed'):
                self.resume()
            self.T.save(path, event)
            self.cfg.write_bytes(canonical(dict(current, preflight=dict(current['preflight'], run_id='different'))))
            with self.assertRaisesRegex(ContractError, 'selection_unknown_changed'):
                self.resume()
            faster = dict(current, limits=dict(current['limits'], cpu_millis=1000))
            self.cfg.write_bytes(canonical(faster))
            self.resume()
            supervisor._net_worker_artifacts.assert_called_once_with(record, require_cpu_binding=True)
            supervisor._net_worker_artifacts.side_effect = ContractError('missing_cpu_generation')
            with self.assertRaisesRegex(ContractError, 'missing_cpu_generation'):
                self.resume()
            self.cfg.write_bytes(canonical(dict(faster, limits=dict(faster['limits'], uid=65531))))
            with self.assertRaisesRegex(ContractError, 'selection_unknown_changed'):
                self.resume()
            self.assertEqual(path.read_bytes(), original)
            sync.assert_not_called()

    def test_live_upgrade_blocks_unadmitted_legacy_prepare_on_either_side_of_rename(self):
        from contextlib import nullcontext

        path = self.T.transition_path(self.root)
        with self.c.connect() as c:
            c.execute("UPDATE runs SET status='STOPPED' WHERE digest='old'")
        self.c.check_live_selection = Mock(side_effect=ContractError('live_prepared_admission_missing'))
        for actual, phase in ((self.before, 'SELECTION_COMMIT_INTENT'), (self.after, 'SELECTED')):
            with self.subTest(phase=phase):
                self.cfg.write_bytes(actual)
                self.T.save(path, dict(self.event, phase=phase))
                original = path.read_bytes()
                with (patch.object(N, 'EXECUTION_ENVIRONMENT', 'LIVE'), patch.object(self.T, 'sync_live_selection') as sync,
                      patch('executor.live_selection_v1.selection_lock', return_value=nullcontext()),
                      self.assertRaisesRegex(ContractError, 'live_prepared_admission_missing')):
                    self.resume()
                sync.assert_not_called()
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(self.cfg.read_bytes(), actual)
        for call in self.c.check_live_selection.call_args_list:
            self.assertEqual(call.kwargs['predecessor'], 'old')
            self.assertIsNone(call.kwargs['committed_proof_sha256'])

    def test_SQL_rollback_or_stop_unknown_resumes_original_without_resend(self):
        for phase in ('STOP_INTENT','OLD_NEEDS_SAME_RUN_MANAGEMENT','SELECTION_COMMIT_INTENT'):
            with self.subTest(phase=phase):
                self.T.save(self.T.transition_path(self.root),dict(self.event,phase=phase))
                self.resume();self.assertEqual(self.cfg.read_bytes(),self.before)
                self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'WAIT_PACKAGE')
    def test_unknown_newer_config_is_preserved_and_stops_only_rotation(self):
        self.T.save(self.T.transition_path(self.root),self.event);self.cfg.write_bytes(b'newer')
        with self.assertRaisesRegex(ContractError,'selection_unknown_changed'):self.resume()
        self.assertEqual(self.cfg.read_bytes(),b'newer')
    def test_healthy_run_not_due_never_reads_candidates_or_changes_config(self):
        record={'package_sha256':'a'*64,'run_id':'dry-'+'b'*32,'account_execution_role':'ORIGINAL_STRATEGY'}
        base=self.root/record['package_sha256'];(base/'control').mkdir(parents=True);(base/'state').mkdir()
        (base/'state/loaded_runtime.json').write_bytes(canonical({'started_at':self.now.isoformat()}))
        supervisor=NS(consumer=self.c,limits=NS(uid=1000))
        observed={'control':{'reconciliation':'PASS'},'native_snapshot':{'trades':[],'orders':[],'completed_rounds':0}}
        with patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()),patch.object(self.T,'_candidate',side_effect=AssertionError('not due')),patch.object(self.T,'command',side_effect=AssertionError('no stop')):
            self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now))
        self.assertEqual(self.cfg.read_bytes(),self.before)
        self.assertEqual(json.loads((base/'control/native_rotation_clock.json').read_bytes())['started_at'],self.now.isoformat())

    def test_accepted_signed_retirement_pins_the_only_candidate_after_due(self):
        from datetime import timedelta

        old = 'a' * 64
        successor = 'c' * 64
        record = dict(package_sha256=old, run_id='live-' + 'b' * 32, mode='LIVE',
                      account_execution_role='ORIGINAL_STRATEGY', pairs=['ONE','TWO'])
        base = self.root / old
        (base / 'control').mkdir(parents=True)
        self.T.save(base / 'control/native_rotation_clock.json', dict(run_id=record['run_id'],
                         started_at=(self.now - timedelta(days=4)).isoformat()))
        stamp = lambda when: when.isoformat().replace('+00:00', 'Z')
        start = self.now + timedelta(minutes=1)
        planned = dict(execute_at=stamp(start), expires_at=stamp(start + timedelta(hours=1)),
                       successor_package_sha256=successor)
        observed = dict(control=dict(reconciliation='PASS', live_retirement=planned),
                        native_snapshot=dict(trades=[], orders=[], completed_rounds=0))
        supervisor = NS(consumer=self.c, limits=NS(uid=1000, state_bytes=1))
        self.cfg.write_bytes(canonical(dict(selected_package_sha256=old)))
        with (patch.object(N, 'CONFIG', self.cfg), patch.object(N, '_read', side_effect=lambda p: Path(p).read_bytes()),
              patch.object(self.T, '_live_profiles', return_value=(None, None, None)),
              patch.object(self.T, '_next_market_network', return_value=None),
              patch.object(self.T, '_candidate', return_value=None) as candidate):
            self.assertIsNone(self.T.consider(supervisor, record, observed, now=self.now))
            held = dict(observed, control=dict(reconciliation='PASS', live_retirement_hold=True))
            self.assertIsNone(self.T.consider(supervisor, record, held, now=start))
            candidate.assert_not_called()
            self.assertIsNone(self.T.consider(supervisor, record, observed, now=start))
            self.assertEqual(candidate.call_args.kwargs['selected_digest'], successor)
            event = json.loads(self.T.transition_path(self.root).read_bytes())
            self.assertEqual(event['reason'], 'SIGNED_RETIREMENT_FLAT')

    def test_signed_retirement_consider_recovers_both_commit_edges(self):
        from contextlib import ExitStack, nullcontext
        from datetime import datetime, timedelta
        from executor import freqtrade_supervisor as observer

        now = self.now.replace(microsecond=123456)
        signed = {'writer_package_sha256': 'old', 'successor_package_sha256': 'next',
                  'successor_admission_sha256': 'a' * 64,
                  'execute_at': self.T.stamp(now - timedelta(minutes=1)),
                  'expires_at': self.T.stamp(now + timedelta(hours=1))}
        record = dict(package_sha256='old', run_id='old-writer', mode='LIVE', pairs=['ONE','TWO'],
                      account_execution_role='ORIGINAL_STRATEGY', account_gate_scope={k: 'same' for k in
                      ('environment','exchange','account_id','credentials_file','credentials_identity','live_switch_file','source_commit')})
        record['account_gate_scope']['signal_ttl_seconds'] = 10
        following = dict(record, package_sha256='next', run_id='next-writer')
        control = dict(reconciliation='PASS', live_retirement=signed)
        snapshot = dict(trades=[], orders=[], completed_rounds=0)
        observed = dict(control=control, native_snapshot=snapshot)
        (self.root/'single_bot.lock').touch()
        base = self.root/'old/control'
        base.mkdir(parents=True)
        self.T.save(base/'native_rotation_clock.json', dict(run_id=record['run_id'], started_at=self.T.stamp(now)))
        self.c._authoritative = lambda prepared: prepared
        self.c.check_live_selection = Mock(return_value='a'*64)
        with self.c.connect() as c:
            c.execute('CREATE TABLE account_gate_intents (scope TEXT, state TEXT)')
        account = NS(gate=NS(tx=self.c.connect, scope='original-scope'), update=Mock(return_value={}),
                     cfg={'credentials_file':'same','credentials_identity':'same'},
                     reader_factory=Mock(return_value=NS(require_no_conditional_orders=Mock(return_value={}))))
        clock = Mock(wraps=datetime)
        clock.now.return_value = now
        path = self.T.transition_path(self.root)
        next_supervisor = NS(plan=Mock(return_value={}))
        switch = {'run_id':'old-writer','package_sha256':'old'}
        with ExitStack() as stack:
            replacements = ((N,'CONFIG',self.cfg), (N,'EXECUTION_ENVIRONMENT','LIVE'),
                            (N,'_read',lambda path, *a, **kw: Path(path).read_bytes()),
                            (N,'NativeSupervisor',Mock(return_value=next_supervisor)),
                            (self.T,'_live_profiles',Mock(return_value=(None,None,None))),
                            (self.T,'_next_market_network',Mock(return_value=None)),
                            (self.T,'_candidate',Mock(return_value=following)),
                            (self.T,'_prepare_state',Mock()), (self.T,'runtime_configuration',Mock(return_value={})),
                            (self.T,'_live_selection_switch',Mock(return_value=switch)),
                            (self.T,'command',Mock()), (self.T,'sync_live_selection',Mock()),
                            (self.T,'datetime',clock), (self.T,'asdict',vars),
                            (self.T,'replace',lambda value, **kw: NS(**dict(vars(value),**kw))),
                            (observer,'collect_native',Mock(return_value=snapshot)),
                            (observer,'public_quotes',Mock(return_value={})),
                            (observer,'risk_control',Mock(return_value={'reconciliation':'PASS'})))
            for module, name, value in replacements:
                stack.enter_context(patch.object(module, name, value))
            stack.enter_context(patch('executor.live_selection_v1.selection_lock', return_value=nullcontext()))
            stack.enter_context(patch('executor.live_account_v1.LiveAccountRoot', return_value=account))
            stack.enter_context(patch('executor.feedback_v1.retain_result_snapshot'))
            with self.c.connect() as c:
                c.execute("CREATE TRIGGER before_stop BEFORE UPDATE ON runs WHEN NEW.status='STOPPED' "
                          "BEGIN SELECT RAISE(ABORT, 'fixture SQL rollback'); END")
            supervisor = NS(consumer=self.c, limits=NS(uid=1000,state_bytes=1), _inspect=Mock(return_value=None))
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture SQL rollback'):
                self.T.consider(supervisor, record, observed, now=now)
            self.assertEqual(json.loads(path.read_bytes())['retirement_committed_at'], '2026-11-04T00:00:00.123456Z')
            self.T.finish_committed_selection(self.c)
            self.assertEqual(json.loads(path.read_bytes())['phase'], 'WAIT_PACKAGE')
            self.assertEqual(self.cfg.read_bytes(), self.before)
            with self.c.connect() as c:
                c.execute('DROP TRIGGER before_stop')

            original_atomic = self.T.atomic
            def interrupt_config_rename(path, raw, **kw):
                if path == self.cfg:
                    raise OSError('fixture after SQL commit')
                return original_atomic(path, raw, **kw)

            with patch.object(self.T, 'atomic', side_effect=interrupt_config_rename):
                with self.assertRaisesRegex(OSError, 'fixture after SQL commit'):
                    self.T.consider(supervisor, record, observed, now=now)
            sends = self.T.command.call_count
            self.T.finish_committed_selection(self.c)
            self.assertEqual(self.T.command.call_count, sends)
            self.assertEqual(json.loads(path.read_bytes())['phase'], 'SELECTED')
            self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'], 'next')
    def test_latest_active_package_skips_executed_bad_and_expired_candidates(self):
        from test_freqtrade_consumer import IntakeFixture
        from producer.contract_v1 import identity_hash
        import io,zipfile
        intake=IntakeFixture(self.root/'intake.sqlite3');self.c.intake=intake
        ids=[]
        for i in range(4):
            digest,manifest,files=intake.add(params=canonical({'fixture':i}))
            manifest['generated_at']='2026-11-0'+str(i+1)+'T00:00:00Z'
            manifest['expires_at']='2026-11-04T00:00:00Z' if i==1 else '2026-11-06T00:00:00Z'
            updated=identity_hash(manifest);blob=io.BytesIO()
            with zipfile.ZipFile(blob,'w')as z:
                for name,raw in files.items():z.writestr(name,raw)
                z.writestr('manifest.json',canonical(manifest))
            with intake.connect()as c:c.execute('UPDATE packages SET digest=?,manifest=?,archive=? WHERE digest=?',
                (updated,canonical(manifest),blob.getvalue(),digest))
            ids.append(updated)
        with self.c.connect()as c:
            c.execute('ALTER TABLE runs ADD COLUMN record BLOB')
            c.execute('INSERT INTO runs(digest,status) VALUES(?,?)',(ids[3],'STOPPED'))
        def prepare(digest,**kwargs):
            if digest==ids[2]:raise ContractError('inert_signature_invalid')
            return {'package_sha256':digest,'new_entries_allowed':digest!=ids[1]}
        self.c.prepare=Mock(side_effect=prepare);rejected={'not-active-anymore':'old'}
        with patch.object(self.T,'_market_possible')as market:
            result=self.T._candidate(self.c,self.root/'fixed-profile',self.now,rejected)
        self.assertEqual(result['package_sha256'],ids[0])
        self.assertEqual(market.call_count,2)
        self.assertEqual([x.args[0]for x in self.c.prepare.call_args_list],[ids[2],ids[0]])
        self.assertEqual(set(rejected),{ids[2],ids[1]})
    def test_temporarily_untradable_package_is_rechecked_through_prepare(self):
        from datetime import timedelta
        from test_freqtrade_consumer import ConsumerTests, NOW
        fixture = ConsumerTests('test_defaults_no_sidecar_and_no_strategy_import')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        digest, _, _ = fixture.intake.add()
        other, _, _ = fixture.intake.add(params=canonical({'case': 'same-market'}))
        consumer = fixture.consumer
        rejected = {}
        old_market = b'{"symbols":[{"symbol":"BNBUSDT","status":"PENDING_TRADING"}]}'
        live_market = b'{"symbols":[{"symbol":"BNBUSDT","status":"TRADING"}]}'
        with patch.object(self.T.urllib.request, 'urlopen') as request:
            request.return_value.__enter__.return_value.read.return_value = old_market
            self.assertIsNone(self.T._candidate(consumer, None, NOW, rejected))
            self.assertEqual(rejected[digest], {
                'reason': self.T.MARKET_NOT_TRADING, 'retry_at': int(NOW.timestamp()) + 300})
            self.assertEqual(rejected[other], rejected[digest])
            self.assertEqual(request.call_count, 1)
            self.assertFalse((consumer.directory / digest).exists())
            # Keep the second candidate out of the second pass to check one identity.
            with fixture.intake.connect() as c:
                c.execute("UPDATE packages SET status='EXPIRED' WHERE digest=?", (other,))

            # The real supervisor persists this map in the normal iteration receipt.
            rejected = json.loads(canonical(rejected))
            request.return_value.__enter__.return_value.read.return_value = live_market
            self.assertIsNone(self.T._candidate(consumer, None, NOW + timedelta(seconds=299), rejected))
            self.assertEqual(request.call_count, 1)
            later = NOW + timedelta(seconds=300)
            selected = self.T._candidate(consumer, None, later, rejected)
            self.assertIsNotNone(selected)
            self.assertEqual(selected['package_sha256'], digest)
            self.assertTrue((consumer.directory / digest / 'input/config.json').is_file())
            self.assertNotIn(digest, rejected)
            self.assertEqual(request.call_count, 2)

            previous = request.call_count
            rejected[digest] = 'ContractError:signature_invalid'
            self.assertIsNone(self.T._candidate(consumer, None, later, rejected))
            self.assertEqual(request.call_count, previous)

    def test_bad_shared_market_data_cannot_permanently_reject_candidates(self):
        from test_freqtrade_consumer import ConsumerTests, NOW
        fixture = ConsumerTests('test_defaults_no_sidecar_and_no_strategy_import')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        digests = {
            fixture.intake.add(params=canonical({
                'strategy_name': 'DiagnosticStrategy', 'params': {'buy': {'member': n}}}))[0]
            for n in range(2)
        }
        malformed = (b'{"data":[]}', b'not-json', b'{"symbols":[{"symbol":"BNBUSDT"}]}')
        with patch.object(self.T.urllib.request, 'urlopen') as request:
            read = request.return_value.__enter__.return_value.read
            for response in malformed:
                with self.subTest(response=response):
                    read.return_value = response
                    rejected = {}
                    with self.assertRaisesRegex(OSError, 'native_rotation_public_metadata_shape'):
                        self.T._candidate(fixture.consumer, None, NOW, rejected)
                    self.assertEqual(rejected, {})
                    self.assertFalse(any((fixture.consumer.directory / d).exists() for d in digests))
            read.return_value = b'{"symbols":[{"symbol":"BNBUSDT","status":"TRADING"}]}'
            chosen = self.T._candidate(fixture.consumer, None, NOW, {})
            self.assertIn(chosen['package_sha256'], digests)
            self.assertEqual(request.call_count, len(malformed) + 1)

    def test_market_reopen_does_not_replace_live_admission(self):
        from executor.intake_v1 import unpack
        from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
        from test_freqtrade_consumer import NOW
        from test_live_execution import LivePreparation
        from test_live_first_entry_v1 import install_holdout_receipt

        fixture = LivePreparation('test_live_prepares_separate_namespace_without_signed_package_or_history_change')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        digest = fixture.add('2026.10', dynamic=True, evidence={'lookahead': 'PASS', 'recursive': 'PASS'})
        profile = fixture.make_profile()
        profile.write_bytes(canonical(dict(json.loads(profile.read_bytes()),
                                           account_policy=dynamic_policy(), entry_sizing=MINIMUM_ENTRY_SIZING)))
        with fixture.store.connect() as c:
            archive, = c.execute('SELECT archive FROM packages WHERE digest=?', (digest,)).fetchone()
        manifest, files = unpack(archive)
        rejected = {digest: self.T.MARKET_NOT_TRADING}
        with patch.object(self.T.urllib.request, 'urlopen') as request:
            request.return_value.__enter__.return_value.read.return_value = (
                b'{"symbols":[{"symbol":"BNBUSDT","status":"TRADING"}]}')
            self.assertIsNone(self.T._candidate(fixture.c, profile, NOW, rejected, execution_mode='LIVE'))
            self.assertEqual(rejected[digest], self.T.PENDING_LIVE_RECEIPT)
            self.assertFalse((fixture.c.directory / digest).exists())
            self.assertIsNone(self.T._candidate(fixture.c, profile, NOW, rejected, execution_mode='LIVE'))
            self.assertEqual(request.call_count, 1)

            install_holdout_receipt(fixture.c, digest, profile, files, NOW, manifest['expires_at'])
            selected = self.T._candidate(fixture.c, profile, NOW, rejected, execution_mode='LIVE')
            self.assertEqual(selected['package_sha256'], digest)
            self.assertEqual(selected['mode'], 'LIVE')
            self.assertIn('live_entry_admission', selected)
            self.assertEqual(request.call_count, 2)

    def test_equally_ranked_packages_use_utc_time_with_fractional_seconds(self):
        import io
        import zipfile
        from producer.contract_v1 import identity_hash
        from test_freqtrade_consumer import IntakeFixture

        intake = IntakeFixture(self.root / 'intake.sqlite3')
        self.c.intake = intake
        ids = []
        for fraction in ('', '.000001', '.5'):
            digest, manifest, files = intake.add(params=canonical({'fraction': fraction}))
            manifest['generated_at'] = '2026-11-04T00:00:00' + fraction + 'Z'
            updated = identity_hash(manifest)
            blob = io.BytesIO()
            with zipfile.ZipFile(blob, 'w') as z:
                for name, raw in files.items():
                    z.writestr(name, raw)
                z.writestr('manifest.json', canonical(manifest))
            with intake.connect() as c:
                c.execute('UPDATE packages SET digest=?,manifest=?,archive=? WHERE digest=?',
                          (updated, canonical(manifest), blob.getvalue(), digest))
            ids.append(updated)

        for live in (False, True):
            with self.subTest(live=live):
                self.assertEqual(self.T.ranked_packages(self.c, live=live), ids[::-1])

    def test_unknown_prepared_state_is_not_formatted_cleared_or_executed(self):
        record={'package_sha256':'a'*64};base=self.root/record['package_sha256']
        (base/'state').mkdir(parents=True);(base/'state.ext4').write_bytes(b'inert-existing-image')
        database=base/'state/trades.dryrun.sqlite';database.write_bytes(b'original-state')
        supervisor=NS(consumer=self.c,limits=NS(uid=1000),_quota=Mock())
        with patch.object(self.T,'command',side_effect=AssertionError('no formatting')),self.assertRaisesRegex(ContractError,'prepared_state_has_execution'):
            self.T._prepare_state(supervisor,record)
        self.assertEqual(database.read_bytes(),b'original-state');supervisor._quota.assert_not_called()

    def rotation_fixture(self, *, racing_fill=False, feedback_failure=False):
        from contextlib import ExitStack
        from dataclasses import replace,asdict
        from test_native_supervisor import limits
        from executor import freqtrade_supervisor as F,account_native_root as Account
        import os
        record=binding();record['account_gate_scope']['live_enabled']=False;record['pairs']=['ETH/USDT:USDT']
        following=copy.deepcopy(record);following.update(package_sha256='c'*64,run_id='dry-'+'d'*32)
        oldhash=record['package_sha256'];newhash=following['package_sha256']
        with self.c.connect()as c:
            c.execute('DELETE FROM runs');c.executemany('INSERT INTO runs VALUES(?,?)',[(oldhash,'RUNNING'),(newhash,'PREPARED')])
            c.execute('CREATE TABLE held(id TEXT,state TEXT)');c.execute("INSERT INTO held VALUES('original','UNKNOWN')")
            c.execute('CREATE TABLE account(equity TEXT,peak TEXT)');c.execute("INSERT INTO account VALUES('499.61','500.02')")
        base=self.root/oldhash;(base/'control').mkdir(parents=True);(base/'state').mkdir()
        (base/'state/loaded_runtime.json').write_bytes(canonical({'started_at':self.now.isoformat()}))
        (self.root/'single_bot.lock').touch()
        lim=replace(limits(),release_root=str(ROOT));plan={'plan_sha256':'b'*64}
        self.cfg.write_bytes(N._json({'selected_package_sha256':oldhash,'limits':asdict(lim),'preflight':{}}))
        before=self.cfg.read_bytes();self.c._authoritative=lambda value:value
        supervisor=N.NativeSupervisor(self.c,lim);supervisor._inspect=Mock(return_value=None)
        snapshot={'trades':[],'orders':[],'completed_rounds':3}
        final=dict(snapshot,trades=[{'is_open':True}]) if racing_fill else snapshot
        gate={'reconciliation':'PASS','account_gate':{'live_enabled':False},'new_entries_allowed':True}
        observed={'control':gate,'native_snapshot':snapshot};stack=ExitStack();self.addCleanup(stack.close)
        stack.enter_context(patch.object(N,'CONFIG',self.cfg))
        stack.enter_context(patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()))
        stack.enter_context(patch.object(self.T,'_candidate',return_value=following))
        self.c.check_live_selection=Mock(return_value='e'*64)  # Signed admission is tested separately.
        stack.enter_context(patch.object(self.T,'_prepare_state'))
        stack.enter_context(patch.object(self.T,'_policy',return_value={'unchanged_account_state':True}))
        stack.enter_context(patch.object(N.NativeSupervisor,'plan',return_value=plan))
        command=stack.enter_context(patch.object(self.T,'command'))
        stack.enter_context(patch.object(F,'collect_native',side_effect=[snapshot,final]))
        stack.enter_context(patch.object(F,'public_quotes',return_value={}))
        stack.enter_context(patch.object(F,'risk_control',return_value=copy.deepcopy(gate)))
        account=stack.enter_context(patch.object(Account,'NativeAccountRoot'))
        account.return_value.update.return_value={'live_enabled':False,'equity':'499.61','peak_equity':'500.02'}
        from executor import read_delivery_v1 as Feedback
        feedback=stack.enter_context(patch.object(Feedback,'persist_feedback_snapshot',
            side_effect=OSError('inert disk failure')if feedback_failure else None))
        stack.enter_context(patch.dict(os.environ,{'QF_RESEARCH_FEEDBACK_V1':'1'}))
        return supervisor,record,following,observed,before,command,feedback
    def test_full_selection_stops_only_flat_old_writer_then_commits_without_account_reset(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        # Rotation carries the protected observation policy; its acceptance is
        # checked separately by CommissionProvider, never derived from the run.
        commission={'producer_id':'research-01','account_scope':['LIVE','binance','TEST_ONLY'],
            'reader_source_commit':'a'*40,'max_age_seconds':14400,
            'coverage':{'pairs':['ETH/USDT:USDT'],
                'source_refs':[{'path':'synthetic-node.json','bytes':99,'sha256':'b'*64}]}}
        self.cfg.write_text(json.dumps(dict(json.loads(self.cfg.read_bytes()),commission_source=commission)))
        selected=self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(selected[0],following)
        self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'],following['package_sha256'])
        self.assertEqual(json.loads(self.cfg.read_bytes())['commission_source'],commission)
        command.assert_called_once_with(['/usr/bin/systemctl','stop','qf-native-'+record['run_id']+'.service'],timeout=120)
        feedback.assert_called_once()
        self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'SELECTED')
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('STOPPED',))
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(following['package_sha256'],)).fetchone(),('PREPARED',))
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('original','UNKNOWN')])
            self.assertEqual(c.execute('SELECT * FROM account').fetchall(),[('499.61','500.02')])

    def test_expired_flat_package_completes_selection_before_72_hours(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        record['expires_at']=self.now.isoformat()
        observed['native_snapshot']['completed_rounds']=0
        self.assertIsNone(self.T.due(observed['native_snapshot'],self.now,self.now))
        selected=self.T.consider(supervisor,record,observed,now=self.now)
        self.assertIsNotNone(selected)
        self.assertEqual(selected[0],following)
        self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'],following['package_sha256'])
        event=json.loads(self.T.transition_path(self.root).read_bytes())
        self.assertEqual(event['reason'],'EXPIRED_PACKAGE_FLAT')
        self.assertEqual(event['phase'],'SELECTED')
        command.assert_called_once_with(['/usr/bin/systemctl','stop','qf-native-'+record['run_id']+'.service'],timeout=120)
        feedback.assert_called_once()
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('STOPPED',))
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(following['package_sha256'],)).fetchone(),('PREPARED',))
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('original','UNKNOWN')])
            self.assertEqual(c.execute('SELECT * FROM account').fetchall(),[('499.61','500.02')])

    def test_first_multi_coin_package_replaces_flat_single_before_72_hours(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        observed['native_snapshot']['completed_rounds']=0
        following['pairs']=['ETH/USDT:USDT','SOL/USDT:USDT']
        selected=self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(selected[0],following)
        event=json.loads(self.T.transition_path(self.root).read_bytes())
        self.assertEqual(event['reason'],'FIRST_MULTI_COIN_PACKAGE')
        self.assertEqual(event['phase'],'SELECTED')
        command.assert_called_once()

    def live_rotation_fixture(self):
        from contextlib import nullcontext
        from executor import freqtrade_supervisor as F,live_account_v1 as L
        actual_risk=F.risk_control
        values=self.rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        record.update(mode='LIVE',expires_at='2026-11-05T00:00:00Z')
        following.update(mode='LIVE',pairs=['ETH/USDT:USDT','SOL/USDT:USDT'])
        scope=dict(environment='LIVE',exchange='binance',account_id='fixture',
                   credentials_file='UNOPENED',credentials_identity={},live_switch_file='fixture-switch',
                   source_commit='d'*40,signal_ttl_seconds=60)
        for run in (record,following):run['account_gate_scope'].update(scope)
        observed['native_snapshot'].update(completed_rounds=0,snapshot_sha256='a'*64)
        self.live_deployment()
        switch=self.root/'09_configs/research_executor_v1/live_switch.json'
        switch.write_bytes(canonical(dict(schema_version=1,enabled=True,manage_existing=True,phase='ON',
            source_commit=scope['source_commit'],package_sha256=record['package_sha256'],run_id=record['run_id'])))
        with self.c.connect()as c:c.execute('CREATE TABLE account_gate_intents(scope TEXT,state TEXT)')
        algo_source=dict(endpoint='/fapi/v1/openAlgoOrders',body_base64='W10=')
        reader=NS(require_no_conditional_orders=Mock(return_value=algo_source))
        root=NS(gate=NS(scope='fixture',tx=self.c.connect),cfg=scope,reader_factory=Mock(return_value=reader))
        def venue_update(snapshot,control,*args,**kwargs):
            self.assertEqual(control['reconciliation'],'WAIT_LIVE_ACCOUNT_SOURCE')
            control.update(reconciliation='PASS',new_entries_allowed=False)
            return {'live_enabled':True,'equity':'653','peak_equity':'653'}
        root.update=Mock(side_effect=venue_update)
        stack=__import__('contextlib').ExitStack();self.addCleanup(stack.close)
        stack.enter_context(patch.object(N,'ROOT',self.root))
        stack.enter_context(patch('executor.live_selection_v1.selection_lock',return_value=nullcontext()))
        stack.enter_context(patch.object(F,'risk_control',side_effect=actual_risk))
        stack.enter_context(patch.object(L,'LiveAccountRoot',return_value=root))
        sync=stack.enter_context(patch.object(self.T,'sync_live_selection'))
        return values,root,sync

    def test_live_first_multi_reconciles_venue_before_committing_selection(self):
        values,root,sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        self.assertEqual(self.T.consider(supervisor,record,observed,now=self.now)[0],following)
        root.update.assert_called_once();sync.assert_called_once_with(self.c,following['package_sha256'])
        event=json.loads(self.T.transition_path(self.root).read_bytes())
        self.assertEqual(event['phase'],'SELECTED')
        self.assertEqual(event['conditional_orders_source']['endpoint'],'/fapi/v1/openAlgoOrders')
        root.reader_factory.return_value.require_no_conditional_orders.assert_called_once_with()
        self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'],following['package_sha256'])
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('STOPPED',))

    def test_live_cutover_leaves_the_current_writer_running_with_unknown_conditional_orders(self):
        from datetime import timedelta
        from executor import freqtrade_supervisor as F
        from executor.live_venue_v1 import ReadError

        values,root,sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        lookup=root.reader_factory.return_value.require_no_conditional_orders
        record['expires_at']=(self.now-timedelta(seconds=1)).isoformat()
        gate=self.root/record['package_sha256']/'control/entry_gate.json'
        gate.write_bytes(canonical(observed['control']))
        for reason in ('live_venue_conditional_orders_present','live_read_conditional_orders_schema','live_read_http_429'):
            with self.subTest(reason=reason), patch.object(F,'collect_native',return_value=observed['native_snapshot']):
                supervisor._rotation_retry_at=0
                lookup.reset_mock(side_effect=True)
                lookup.side_effect=ReadError(reason)
                with self.assertLogs('executor.native_test_rotation',level='WARNING') as logged:
                    self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now))
                path=self.T.transition_path(self.root)
                waiting=json.loads(path.read_bytes())
                self.assertEqual(waiting, {'old':record['package_sha256'], 'phase':'WAIT_PACKAGE',
                                           'reason':'EXPIRED_PACKAGE_FLAT', 'rejected':{}})
                self.assertIn(reason,logged.output[0])
                self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now+timedelta(seconds=6)))
                lookup.assert_called_once_with()
                self.assertEqual(self.cfg.read_bytes(),before)
                self.assertEqual(gate.read_bytes(),canonical(observed['control']))
        command.assert_not_called();sync.assert_not_called();feedback.assert_not_called();root.update.assert_not_called()

    def test_live_cutover_checks_remaining_admission_budget_after_the_conditional_query(self):
        from datetime import datetime, timedelta

        values,root,sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        observed_at=self.now+timedelta(seconds=25)
        expires_at=self.now+timedelta(seconds=160)
        stamp=self.now

        class FixtureClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)

        def read_conditional():
            nonlocal stamp
            stamp=observed_at
            return {'endpoint':'/fapi/v1/openAlgoOrders','body_base64':'W10='}

        def check_admission(_digest, *, now, predecessor):
            self.assertEqual(predecessor,record['package_sha256'])
            if now>=expires_at:
                raise ContractError('candidate_admission_expired')

        self.c.check_live_selection.side_effect=check_admission
        root.reader_factory.return_value.require_no_conditional_orders.side_effect=read_conditional
        with patch.object(self.T,'datetime',FixtureClock):
            self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now))
        self.c.check_live_selection.assert_called_once_with(following['package_sha256'],
            now=observed_at+timedelta(seconds=150),predecessor=record['package_sha256'])
        self.assertEqual(self.cfg.read_bytes(),before)
        command.assert_not_called();sync.assert_not_called();feedback.assert_not_called();root.update.assert_not_called()

    def test_live_cutover_requires_same_financial_authority_before_stop(self):
        from datetime import timedelta
        from executor.position_policy import dynamic_policy

        values,root,sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        switch=self.root/'09_configs/research_executor_v1/live_switch.json'
        prior=json.loads(switch.read_bytes())
        switch.write_bytes(canonical(dict(prior,source_commit='f'*40)))
        self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now))
        path=self.T.transition_path(self.root)
        waiting=json.loads(path.read_bytes())
        self.assertEqual(waiting['phase'],'WAIT_PACKAGE')
        self.assertIn('live_rotation_source',waiting['wait_detail'])
        self.assertNotIn(following['package_sha256'],waiting['rejected'])
        switch.write_bytes(canonical(prior))
        following['account_gate_scope']['account_policy']=dynamic_policy()
        self.assertIsNone(self.T.consider(supervisor,record,observed,now=self.now+timedelta(seconds=6)))
        self.assertIn('live_account_policy_changed',json.loads(path.read_bytes())['rejected'][following['package_sha256']])
        self.assertEqual(self.cfg.read_bytes(),before)
        command.assert_not_called();root.update.assert_not_called();feedback.assert_not_called();sync.assert_not_called()


    def market_network_fixture(self, supervisor, record, current):
        from dataclasses import replace
        from datetime import datetime, timedelta, timezone
        old_hosts = self.root/'old.hosts'
        old_hosts.write_bytes(b'1.1.1.1 api.binance.com fapi.binance.com\n')
        resolv = self.root/'resolv.conf'
        resolv.write_bytes(b'')
        supervisor.limits=replace(supervisor.limits, hosts_path=str(old_hosts), hosts_sha256=sha256(old_hosts.read_bytes()),
                                  resolv_path=str(resolv), resolv_sha256=sha256(b''), allowed_binance_ips=('1.1.1.1',))
        body=b'8.8.4.4 api.binance.com fapi.binance.com\n'
        digest=sha256(body)
        new_hosts=self.root/('native-market-'+digest+'.hosts')
        new_hosts.write_bytes(body)
        ticket=self.root/('native_next_network-'+record['package_sha256']+'.json')
        # Keep this turnover fixture outside the real JST maintenance window.
        fixture_now=datetime(2026,11,4,12,tzinfo=timezone.utc)

        class FixtureClock(datetime):
            @classmethod
            def now(cls,tz=None):
                return fixture_now.astimezone(tz) if tz else fixture_now.replace(tzinfo=None)

        clock=patch.object(self.T,'datetime',FixtureClock)
        clock.start()
        self.addCleanup(clock.stop)
        observed=fixture_now-timedelta(seconds=1)
        value=dict(run_id=record['run_id'], before_config_sha256=sha256(current), hosts_sha256=digest,
                   observed_at=observed.isoformat().replace('+00:00','Z'),
                   valid_until=(observed+timedelta(minutes=5)).isoformat().replace('+00:00','Z'))
        ticket.write_bytes(canonical(value))
        return ticket, new_hosts, value, observed+timedelta(seconds=2)

    def test_market_network_waits_before_touching_a_signed_candidate(self):
        values, _, sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        ticket, hosts, value, now=self.market_network_fixture(supervisor,record,before)
        variants=(
            dict(value,before_config_sha256='2'*64),
            dict(value,valid_until=value['observed_at']),
            dict(value,hosts_sha256='3'*64),
        )
        with patch.object(N.NativeLimits,'validate'), patch.object(self.T,'_candidate') as candidate:
            for variant in variants:
                with self.subTest(variant=variant):
                    supervisor._rotation_retry_at=0
                    ticket.write_bytes(canonical(variant))
                    self.assertIsNone(self.T.consider(supervisor,record,observed,now=now))
                    candidate.assert_not_called()
                    self.assertFalse(self.T.transition_path(self.root).exists())
                    self.assertEqual(self.cfg.read_bytes(),before)
        command.assert_not_called()
        sync.assert_not_called()
        feedback.assert_not_called()

    def test_market_network_publishes_only_with_the_successors_existing_selection(self):
        values, root, sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        ticket, hosts, value, now=self.market_network_fixture(supervisor,record,before)
        original=supervisor.limits
        with patch.object(N.NativeLimits,'validate'):
            selected,cfg=self.T.consider(supervisor,record,observed,now=now)
        self.assertEqual(selected,following)
        self.assertEqual(cfg['limits']['hosts_path'],str(hosts))
        self.assertEqual(cfg['limits']['allowed_binance_ips'],('8.8.4.4',))
        self.assertNotEqual(cfg['limits']['ipv4_chain'],original.ipv4_chain)
        self.assertEqual(cfg['limits']['uid'],original.uid)
        self.assertEqual(self.cfg.read_bytes(),N._json(cfg))
        import base64
        event=json.loads(self.T.transition_path(self.root).read_bytes())
        self.assertEqual(base64.b64decode(event['before']),before)
        self.assertEqual(base64.b64decode(event['after']),self.cfg.read_bytes())
        command.assert_called_once_with(['/usr/bin/systemctl','stop','qf-native-'+record['run_id']+'.service'],timeout=120)
        sync.assert_called_once_with(self.c,following['package_sha256'])
        self.assertEqual(ticket.read_bytes(),canonical(value))

    def test_market_network_near_expiry_cannot_stop_the_predecessor(self):
        from datetime import timedelta
        values, root, sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        ticket, hosts, value, now=self.market_network_fixture(supervisor,record,before)
        value['valid_until']=(now+timedelta(seconds=100)).isoformat().replace('+00:00','Z')
        ticket.write_bytes(canonical(value))
        with patch.object(N.NativeLimits,'validate'):
            self.assertIsNone(self.T.consider(supervisor,record,observed,now=now))
        self.assertEqual(self.cfg.read_bytes(),before)
        self.assertFalse(self.T.transition_path(self.root).exists())
        command.assert_not_called()
        root.update.assert_not_called()
        feedback.assert_not_called()
        sync.assert_not_called()

    def test_admission_near_expiry_cannot_stop_the_live_predecessor(self):
        from datetime import timedelta

        values, root, sync = self.live_rotation_fixture()
        supervisor, record, following, observed, before, command, feedback = values
        profile = self.root/'06_services/research-executor-v1/releases/original/live-profile.json'
        _, _, _, now = self.market_network_fixture(supervisor, record, before)
        cutoff = now + timedelta(seconds=100)

        def proof(digest, *, now, predecessor):
            self.assertEqual(digest, following['package_sha256'])
            self.assertEqual(predecessor, record['package_sha256'])
            if now >= cutoff:
                raise ContractError('live_first_entry_receipt_binding')
            return 'e' * 64

        self.c.check_live_selection.side_effect = proof
        with (patch.object(N.NativeLimits, 'validate'),
              patch.object(self.T, '_live_profiles', return_value=(profile, None, None))):
            self.assertIsNone(self.T.consider(supervisor, record, observed, now=now))
        checked_at = self.c.check_live_selection.call_args.kwargs['now']
        self.assertGreater(checked_at, cutoff)
        self.assertEqual(self.cfg.read_bytes(), before)
        transition = json.loads(self.T.transition_path(self.root).read_bytes())
        self.assertEqual(transition['phase'], 'CANDIDATE_REJECTED')
        self.assertEqual(transition['rejected'][following['package_sha256']],
                         'ContractError:live_first_entry_receipt_binding')
        command.assert_not_called()
        root.update.assert_not_called()
        feedback.assert_not_called()
        sync.assert_not_called()

    def test_changed_market_network_after_stop_resumes_original_selection(self):
        values, root, sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        ticket, hosts, value, now=self.market_network_fixture(supervisor,record,before)
        command.side_effect=lambda *args,**kwargs:ticket.write_bytes(b'{}')
        with patch.object(N.NativeLimits,'validate'), self.assertRaisesRegex(ContractError,'network_transition_changed_after_stop'):
            self.T.consider(supervisor,record,observed,now=now)
        self.assertEqual(self.cfg.read_bytes(),before)
        root.update.assert_not_called()
        feedback.assert_not_called()
        self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'STOP_INTENT')
        self.resume()
        self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'WAIT_PACKAGE')
        with self.c.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('RUNNING',))
        sync.assert_not_called()

    def test_live_intent_appearing_during_stop_keeps_original_selection(self):
        values,root,sync=self.live_rotation_fixture()
        supervisor,record,following,observed,before,command,feedback=values
        def stop(argv,**kwargs):
            gate=json.loads((self.root/record['package_sha256']/'control/entry_gate.json').read_bytes())
            self.assertFalse(gate['new_entries_allowed'])
            with self.c.connect()as c:c.execute("INSERT INTO account_gate_intents VALUES('fixture','SUBMITTING')")
        command.side_effect=stop
        with self.assertRaisesRegex(ContractError,'live_unsettled_intent_blocks_rotation'):
            self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(self.cfg.read_bytes(),before);sync.assert_not_called();feedback.assert_not_called()
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('RUNNING',))
            self.assertEqual(c.execute('SELECT state FROM account_gate_intents').fetchall(),[('SUBMITTING',)])

    def test_fill_during_stop_preserves_old_selection_for_same_run_management(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture(racing_fill=True)
        with self.assertRaisesRegex(ContractError,'racing_fill_resume_same_run'):
            self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(self.cfg.read_bytes(),before);feedback.assert_not_called()
        self.resume()
        self.assertEqual(json.loads(self.T.transition_path(self.root).read_bytes())['phase'],'WAIT_PACKAGE')
        with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('RUNNING',))
    def test_feedback_write_failure_cannot_publish_next_selection_or_lose_account_state(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture(feedback_failure=True)
        with self.assertRaisesRegex(OSError,'disk failure'):self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(self.cfg.read_bytes(),before)
        self.resume()
        with self.c.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('RUNNING',))
            self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('original','UNKNOWN')])
    def test_flat_unverified_TEST_retires_only_after_kernel_quiet_without_restarting_old_child(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        with self.c.connect()as c:c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?",(record['package_sha256'],))
        with patch.object(R,'_quiet')as quiet:
            self.assertEqual(self.T.consider(supervisor,record,observed,now=self.now)[0],following)
            quiet.assert_called_once_with(supervisor,record)
        self.assertEqual(command.call_args.args[0][1],'stop')
        with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('STOPPED',))
    def test_unverified_TEST_with_unknown_writer_preserves_selection_and_status(self):
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        with self.c.connect()as c:c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?",(record['package_sha256'],))
        with patch.object(R,'_quiet',side_effect=ContractError('native_recovery_child_not_quiet')),self.assertRaisesRegex(ContractError,'not_quiet'):
            self.T.consider(supervisor,record,observed,now=self.now)
        self.assertEqual(self.cfg.read_bytes(),before)
        with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(record['package_sha256'],)).fetchone(),('UNVERIFIED',))
        feedback.assert_not_called()
    def test_STARTING_or_LIVE_unverified_cannot_reach_stop_or_account_update(self):
        from contextlib import nullcontext
        supervisor,record,following,observed,before,command,feedback=self.rotation_fixture()
        self.live_deployment()
        for status,mode in(('STARTING','DRYRUN'),('UNVERIFIED','LIVE')):
            record['mode']=mode
            with self.c.connect()as c:c.execute('UPDATE runs SET status=? WHERE digest=?',(status,record['package_sha256']))
            with patch.object(N,'ROOT',self.root),patch('executor.live_selection_v1.selection_lock',return_value=nullcontext()),patch.object(R,'_quiet')as quiet,self.assertRaisesRegex(ContractError,'old_slot_CAS_changed'):
                self.T.consider(supervisor,record,observed,now=self.now)
            self.assertEqual(self.cfg.read_bytes(),before);command.assert_not_called();feedback.assert_not_called();quiet.assert_not_called()

    def test_new_runtime_binding_does_not_accept_money_or_changed_plan(self):
        from dataclasses import replace
        from test_native_supervisor import limits
        record=binding();record['account_gate_scope']['live_enabled']=False
        plan={'plan_sha256':'b'*64};lim=limits()
        proof=self.T.runtime_configuration(record,plan,lim)
        from executor.freqtrade_consumer import _json
        supervisor=N.NativeSupervisor(self.c,replace(lim,local_preflight_sha256=sha256(_json(proof))))
        supervisor._preflight(record,plan,proof)
        for changed in (dict(record,mode='LIVE'),dict(record,account_gate_scope={'live_enabled':True})):
            with self.assertRaisesRegex(ContractError,'current_TEST_configuration'):supervisor._preflight(changed,plan,proof)
        with self.assertRaisesRegex(ContractError,'current_TEST_configuration'):
            supervisor._preflight(record,{'plan_sha256':'c'*64},proof)


if __name__=='__main__':unittest.main()
