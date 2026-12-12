"""Private deterministic tests; no systemd/firewall/Root/strategy execution."""
from contextlib import closing, nullcontext
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import ast
import hashlib
import importlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
n = importlib.import_module("executor.freqtrade_native_supervisor")


def limits(**changes):
    return replace(n.NativeLimits(memory_bytes=768*1024**2, cpu_millis=500, pids=64,
        state_bytes=128*1024**2, uid=65532,
        python_entry="/opt/quant-fabric/06_services/freqtrade/venv-2026.9/bin/python",
        host_python_entry="/opt/quant-fabric/06_services/python/cpython/bin/python3.11",
        release_root="/opt/quant-fabric/06_services/research-executor/releases/fixed",
        readonly_runtime_mounts=(("/opt/quant-fabric/06_services/freqtrade/venv-2026.9",
                                  "/opt/quant-fabric/06_services/freqtrade/venv-2026.9"),),
        hosts_path="/opt/quant-fabric/09_configs/research_executor_v1/hosts",
        hosts_sha256="a"*64, resolv_path="/opt/quant-fabric/09_configs/research_executor_v1/resolv.conf",
        resolv_sha256="b"*64, ca_path="/opt/quant-fabric/06_services/freqtrade/venv-2026.9/cacert.pem",
        allowed_binance_ips=("1.2.3.4",), ipv4_chain="QF_NATIVE_4", ipv6_chain="QF_NATIVE_6",
        local_preflight_sha256="c"*64, collector_source_sha256="d"*64), **changes)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.record = {"package_sha256": "1"*64, "run_id": "dry-"+"2"*32, "mode": "DRYRUN",
                       "strategy_class": "Fixed", "strategy_sha256": "3"*64, "params_sha256": "4"*64,
                       "pairs": ["BTC/USDT:USDT"]}
        self.base = self.root/self.record["package_sha256"]
        for name in ("input", "state", "control"): (self.base/name).mkdir(parents=True)
        class FakeConsumer:
            directory = self.root
            def _authoritative(inner, r): return r
            def connect(inner):
                class Closing(sqlite3.Connection):
                    def __exit__(conn, *args):
                        try: return super().__exit__(*args)
                        finally: conn.close()
                return sqlite3.connect(self.root/"consumer.sqlite3", factory=Closing)
            bind_order = Mock()
        self.consumer = FakeConsumer()
        with self.consumer.connect() as c:
            c.execute("CREATE TABLE runs (digest TEXT, run_id TEXT, status TEXT)")
            c.execute("INSERT INTO runs VALUES (?,?,?)", (self.record["package_sha256"], self.record["run_id"], "PREPARED"))
        self.supervisor = n.NativeSupervisor(self.consumer, limits(), runner=Mock())

    def tearDown(self): self.tmp.cleanup()

    def plan(self):
        real_stat = Path.stat
        state = self.base/"state"
        def fake_stat(path, *args, **kwargs):
            row = real_stat(path, *args, **kwargs)
            if path == state:
                values = list(row); values[4] = 65532
                return os.stat_result(values)
            return row
        with patch.object(n, "_physical", side_effect=lambda p, **_: Path(p)), \
             patch.object(self.supervisor, "_network_files"), patch.object(Path, "stat", fake_stat):
            return self.supervisor.plan(self.record)


class LiveEntryWake(Fixture):
    def setUp(self):
        super().setUp()
        self.record.update(mode="LIVE", run_id="live-" + "2"*32,
                           account_execution_role="ORIGINAL_STRATEGY",
                           account_gate_scope={"source_commit": "a"*40, "signal_ttl_seconds": 60})
        self.state = self.base / "state"
        self.db = self.state / "entry_attempts.sqlite3"
        self.slot = datetime.now(timezone.utc).replace(microsecond=0)
        self.intent = dict(run_id=self.record["run_id"], package_sha256=self.record["package_sha256"],
                           execution_version="a"*40, intent_id="intent", client_order_id="original-id",
                           signal_at=self.slot.isoformat().replace("+00:00", "Z"))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE account_native_requests(client_id TEXT, body TEXT, phase TEXT)")

    def add_request(self, body, phase="REQUESTED"):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO account_native_requests VALUES(?,?,?)",
                      (body["client_order_id"], json.dumps(body), phase))

    def publish(self, body):
        from executor.account_native_client import atomic
        atomic(self.state / "account_request.json", {"schema_version": 1, "intent": body})

    def read_slot(self, *, previous=None, answered=None, offset=1):
        return n._committed_live_entry_slot(self.state, self.record, os.getuid(), previous, answered,
                                           self.slot + timedelta(seconds=offset))

    def test_only_fresh_committed_original_head_can_wake(self):
        self.publish(self.intent)
        self.assertIsNone(self.read_slot())  # File visible before commit.
        self.add_request(self.intent)
        self.assertEqual(self.read_slot(), self.slot)
        for arguments in ({"previous": self.slot}, {"answered": self.intent["intent_id"]},
                          {"offset": 60}, {"offset": -1}):
            with self.subTest(arguments=arguments):
                self.assertIsNone(self.read_slot(**arguments))
        later = dict(self.intent, client_order_id="later-id", intent_id="later")
        self.add_request(later)
        self.publish(later)
        self.assertIsNone(self.read_slot())  # A later request cannot move ahead of the original queue.
        self.publish(dict(self.intent, execution_version="b"*40))
        self.assertIsNone(self.read_slot())
        self.publish(self.intent)
        self.add_request(dict(later, client_order_id="pending-order"), phase="UNKNOWN")
        self.assertIsNone(self.read_slot())  # An ambiguous outstanding order keeps normal cadence.
        (self.state / "account_request.json").write_bytes(b"["*3000 + b"]"*3000)
        self.assertIsNone(self.read_slot())  # A bounded but deeply nested hint is also ignored.

    @unittest.skipUnless(sys.platform == "linux", "Linux file event")
    def test_atomic_request_ends_wait_after_the_original_commit(self):
        started = threading.Event()
        read_before_commit = threading.Event()
        stop = threading.Event()
        real_select = n.select.select
        real_hint = n._committed_live_entry_slot

        def select_and_mark(*args):
            started.set()
            return real_select(*args)

        def inspect_and_mark(state, *args):
            slot = real_hint(state, *args)
            if slot is None and (state / n._ENTRY_REQUEST).exists():
                read_before_commit.set()
            return slot

        def publish_then_commit():
            if started.wait(2):
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("INSERT INTO account_native_requests VALUES(?,?,?)",
                              (self.intent["client_order_id"], json.dumps(self.intent), "REQUESTED"))
                    self.publish(self.intent)
                    read_before_commit.wait(2)

        publisher = threading.Thread(target=publish_then_commit)
        publisher.start()
        try:
            began = time.monotonic()
            with (patch.object(n.select, "select", side_effect=select_and_mark),
                  patch.object(n, "_committed_live_entry_slot", side_effect=inspect_and_mark)):
                got = n._wait_for_live_entry(stop, self.state, self.record, os.getuid(), None, None)
            self.assertEqual(got, self.slot)
            self.assertTrue(read_before_commit.is_set())
            self.assertLess(time.monotonic() - began, 4)
        finally:
            publisher.join(5)

    @unittest.skipUnless(sys.platform == "linux", "Linux file event")
    def test_commit_after_first_recheck_still_wakes_original_head(self):
        self._finish_after_first_recheck(commit=True)

    @unittest.skipUnless(sys.platform == "linux", "Linux file event")
    def test_rollback_after_first_recheck_never_wakes(self):
        self._finish_after_first_recheck(commit=False)

    def _finish_after_first_recheck(self, *, commit):
        real_select = n.select.select
        real_hint = n._committed_live_entry_slot
        observed = []
        stop = threading.Event()
        with closing(sqlite3.connect(self.db)) as writer:
            def publish_once(*args):
                if not observed:
                    writer.execute("INSERT INTO account_native_requests VALUES(?,?,?)",
                                   (self.intent["client_order_id"], json.dumps(self.intent), "REQUESTED"))
                    self.publish(self.intent)
                return real_select(*args)

            def observe(state, *args):
                slot = real_hint(state, *args)
                if (state / n._ENTRY_REQUEST).exists():
                    observed.append(slot)
                    # Both the rename and the first retry saw an open transaction.
                    # Finish it here, independent of thread scheduling.
                    if len(observed) == 2:
                        if commit:
                            writer.commit()
                        else:
                            writer.rollback()
                return slot

            with (patch.object(n.select, "select", side_effect=publish_once),
                  patch.object(n, "_committed_live_entry_slot", side_effect=observe)):
                got = n._wait_for_live_entry(stop, self.state, self.record, os.getuid(), None, None)
        self.assertEqual(observed[:2], [None, None])
        self.assertEqual(got, self.slot if commit else None)
        if not commit:
            self.assertFalse(any(observed))

    def test_missing_watch_leaves_original_wait(self):
        stop = Mock()
        with patch.object(n.ctypes, "CDLL", side_effect=OSError):
            self.assertIsNone(n._wait_for_live_entry(stop, self.state, self.record, os.getuid(), None, None))
        delay, = stop.wait.call_args.args
        self.assertLessEqual(delay, 5)
        self.assertGreater(delay, 4)

    @unittest.skipUnless(sys.platform == "linux", "Linux file event")
    def test_unexpected_hint_error_returns_to_normal_deadline(self):
        stop = Mock()
        stop.is_set.return_value = False
        with patch.object(n, "_committed_live_entry_slot", side_effect=RuntimeError):
            self.assertIsNone(n._wait_for_live_entry(stop, self.state, self.record, os.getuid(), None, None))
        delay, = stop.wait.call_args.args
        self.assertLessEqual(delay, 5)
        self.assertGreater(delay, 4)

    def test_serve_watches_only_the_current_eligible_live_control(self):
        (self.state / "loaded_runtime.json").write_text(json.dumps({"started_at": self.intent["signal_at"]}))
        good = dict(run_id=self.record["run_id"], package_sha256=self.record["package_sha256"],
                    reconciliation="PASS", new_entries_allowed=True,
                    account_gate={"last_intent_id": "already-seen"})
        for control, eligible in (
            (good, True),
            (dict(good, new_entries_allowed=False), False),
            (dict(good, reconciliation="UNKNOWN_OR_FAILED"), False),
            (dict(good, run_id="live-other-run"), False),
        ):
            with self.subTest(control=control):
                stop = Mock()
                stop.is_set.side_effect = [False, True]
                with (patch.object(n, "_read", side_effect=lambda p, **_: Path(p).read_bytes()),
                      patch.object(self.supervisor, "_inspect", return_value={"ActiveState": "active"}),
                      patch.object(self.supervisor, "plan", return_value={}),
                      patch.object(self.supervisor, "_verify_unit"),
                      patch.object(self.supervisor, "observe_once",
                                   return_value={"native_snapshot": {}, "control": control}),
                      patch.object(n, "_wait_for_live_entry", return_value=None) as watch):
                    self.supervisor.serve(self.record, stop, local_preflight={})
                if eligible:
                    watch.assert_called_once_with(stop, self.state, self.record,
                                                  self.supervisor.limits.uid, None, "already-seen")
                else:
                    watch.assert_not_called()
                    stop.wait.assert_called_once_with(5)


@unittest.skipUnless(os.geteuid() == 0, "Root-owned maintenance fixture")
class LiveMaintenancePlan(Fixture):
    def test_same_engine_retirement_overlays_only_the_reviewed_worker_files(self):
        from executor.account_native_client import OFFICIAL_FT11_ENGINE
        from executor import freqtrade_bootstrap as guest

        rootfs = Path(OFFICIAL_FT11_ENGINE['rootfs'])
        targets = [('usr/local','/usr/local'),('usr/lib','/usr/lib'),('usr/lib','/lib'),
                   ('usr/lib/x86_64-linux-gnu','/lib64'),('freqtrade','/freqtrade'),('usr/share','/usr/share')]
        mounts = [[str(rootfs/src),dst] for src,dst in targets]
        mounts.append([str(rootfs.parent/'official-site'),'/qf-official-site'])
        profile = {'schema_version':1, 'engine':OFFICIAL_FT11_ENGINE, 'readonly_runtime_mounts':mounts}
        wire_member = 'executor/live_orders_v1.py'
        old_wire = b'old immutable order journal code'
        self.record.update(mode='LIVE', run_id='live-'+'2'*32, freqtrade_version_required='2026.11',
                           account_execution_role='ORIGINAL_STRATEGY', execution_profile=profile,
                           execution_profile_sha256=n.sha256(n.canonical(profile)),
                           account_gate_scope={'source_commit':'a'*40,'environment':'LIVE','live_enabled':True},
                           daily_support_sha256={wire_member:n.sha256(old_wire)})
        inputs, control = self.base/'input', self.base/'control'
        initial = inputs/'qf_daily_support'/wire_member
        initial.parent.mkdir(parents=True)
        initial.write_bytes(old_wire)
        original = n._json(self.record)
        (inputs/'binding.json').write_bytes(original)
        switch_path = control/'owner_live_switch.json'
        switch = {'schema_version':1,'enabled':True,'source_commit':'a'*40,'run_id':self.record['run_id'],
                  'package_sha256':self.record['package_sha256']}
        switch_path.write_bytes(n._json(switch))

        release = self.root/'fixed-release'
        (release/'executor').mkdir(parents=True)
        boot = release/'executor/freqtrade_bootstrap.py'
        boot.write_bytes((HERE.parents[1]/'executor/freqtrade_bootstrap.py').read_bytes())
        new_wire = release/wire_member
        new_wire.write_bytes((HERE.parents[1]/wire_member).read_bytes())
        files = {'executor/freqtrade_bootstrap.py':n.sha256(boot.read_bytes()),wire_member:n.sha256(new_wire.read_bytes())}
        (release/'SOURCE_MANIFEST.json').write_bytes(n._json({'files':files}))
        proof = n._json({'schema':n.LIVE_RETIREMENT_RUNTIME_SCHEMA,'profile':profile,
                         'profile_sha256':self.record['execution_profile_sha256'],
                         'original_binding_sha256':n.sha256(original),'bootstrap_sha256':files['executor/freqtrade_bootstrap.py'],
                         'wire_sha256':files[wire_member]})
        pin = n.sha256(proof)
        generation = control/('live-maintenance-'+pin)
        generation.mkdir()
        identity_path = generation/'runtime.json'
        identity_path.write_bytes(proof)
        fixed = limits(release_root=str(release),execution_profile=profile,
                       readonly_runtime_mounts=mounts,python_entry=OFFICIAL_FT11_ENGINE['python_entry'])
        self.supervisor = n.NativeSupervisor(self.consumer,fixed,maintenance=pin,
                                             maintenance_schema=n.LIVE_RETIREMENT_RUNTIME_SCHEMA)
        with patch.object(n.NativeLimits,'validate'), patch('executor.native_prepare_profile.require_runtime_adapter'):
            launch = self.plan()
            mount = launch['bwrap_argv']
            self.assertEqual(launch['run_id'],self.record['run_id'])
            index = mount.index(str(new_wire))
            self.assertEqual(mount[index-1:index+2], ['--ro-bind',str(new_wire),'/input/qf_daily_support/'+wire_member])
            self.assertNotIn('/control/owner_live_switch.json',mount)
            self.assertEqual(initial.read_bytes(),old_wire)
            initial.write_bytes(b'changed original worker support')
            with self.assertRaisesRegex(ValueError,'native_live_retirement_original_wire'):
                self.plan()
            initial.write_bytes(old_wire)
        with patch.object(guest,'__file__',str(boot)), \
             patch.object(guest,'native_control_owner',return_value=os.getuid()), \
             patch.object(guest.os,'statvfs',return_value=types.SimpleNamespace(f_flag=os.ST_RDONLY)):
            with self.assertRaisesRegex(RuntimeError,'native_live_retirement_runtime_binding'):
                guest.live_maintenance_binding(self.record,inputs,control,identity_path)
            initial.write_bytes(new_wire.read_bytes())  # materialize the bind mount in the fixture
            for enabled in (True,False):
                switch_path.write_bytes(n._json(dict(switch,enabled=enabled)))
                observed=guest.live_maintenance_binding(self.record,inputs,control,identity_path)
                self.assertEqual(observed['identity_sha256'],pin)
        self.assertEqual((inputs/'binding.json').read_bytes(),original)

    def test_overlay_pins_new_engine_without_rewriting_original_binding(self):
        from executor.account_native_client import OFFICIAL_FT11_ENGINE

        self.record.update(mode='LIVE', run_id='live-'+'2'*32, freqtrade_version_required='2026.10',
                           account_execution_role='ORIGINAL_STRATEGY',
                           account_gate_scope={'source_commit':'a'*40,'environment':'LIVE','live_enabled':True})
        binding = self.base/'input/binding.json'
        original = n._json(self.record)
        binding.write_bytes(original)
        (self.base/'input/qf_runtime_bootstrap.py').write_bytes(b'original retained')
        worker_switch = self.base/'control/owner_live_switch.json'
        requested = {'schema_version':1,'phase':'ON','enabled':True,'manage_existing':True,
                     'source_commit':'a'*40,'run_id':self.record['run_id'],
                     'package_sha256':self.record['package_sha256']}
        worker_switch.write_bytes(n._json(requested))
        release = self.root/'fixed-release'
        (release/'executor').mkdir(parents=True)
        boot = release/'executor/freqtrade_bootstrap.py'
        boot.write_bytes((HERE.parents[1]/'executor/freqtrade_bootstrap.py').read_bytes())
        (release/'SOURCE_MANIFEST.json').write_bytes(n._json(
            {'files':{'executor/freqtrade_bootstrap.py':n.sha256(boot.read_bytes())}}))
        rootfs = Path(OFFICIAL_FT11_ENGINE['rootfs'])
        targets = [('usr/local','/usr/local'),('usr/lib','/usr/lib'),('usr/lib','/lib'),
                   ('usr/lib/x86_64-linux-gnu','/lib64'),('freqtrade','/freqtrade'),('usr/share','/usr/share')]
        mounts = [[str(rootfs/src),dst] for src,dst in targets]
        mounts.append([str(rootfs.parent/'official-site'),'/qf-official-site'])
        profile = {'schema_version':1, 'engine':OFFICIAL_FT11_ENGINE, 'readonly_runtime_mounts':mounts}
        switch = n._json({'schema_version':1,'enabled':False,'manage_existing':True,
                          'source_commit':'a'*40,'run_id':self.record['run_id'],
                          'package_sha256':self.record['package_sha256']})
        proof = n._json({'schema':n.LIVE_MAINTENANCE_SCHEMA, 'profile':profile,
                         'profile_sha256':n.sha256(n.canonical(profile)),
                         'original_binding_sha256':n.sha256(original), 'entry_switch_sha256':n.sha256(switch),
                         'bootstrap_sha256':n.sha256(boot.read_bytes())})
        pin = n.sha256(proof)
        generation = self.base/'control'/('live-maintenance-'+pin)
        generation.mkdir()
        (generation/'runtime.json').write_bytes(proof)
        (generation/'owner_live_switch.json').write_bytes(switch)
        fixed = limits(release_root=str(release), execution_profile=profile,
                       readonly_runtime_mounts=mounts, python_entry=OFFICIAL_FT11_ENGINE['python_entry'])
        self.supervisor = n.NativeSupervisor(self.consumer, fixed, maintenance=pin)
        with patch.object(n.NativeLimits,'validate'), patch('executor.native_prepare_profile.require_runtime_adapter'):
            launch = self.plan()
            self.assertEqual(launch['run_id'], self.record['run_id'])
            self.assertEqual(launch['live_maintenance_sha256'], pin)
            mount = launch['bwrap_argv']
            for source,target in ((generation/'runtime.json','/qf-live-maintenance.json'),
                                  (generation/'owner_live_switch.json','/control/owner_live_switch.json'),
                                  (boot,'/input/qf_runtime_bootstrap.py')):
                index = mount.index(str(source))
                self.assertEqual(mount[index-1:index+2], ['--ro-bind',str(source),target])
            prior = {'schema':'native_current_LIVE_runtime_v1','run_id':self.record['run_id'],
                     'plan_sha256':'a'*64}
            previous = n._json({'selected_package_sha256':self.record['package_sha256'],
                                'preflight':prior})
            (generation/'previous_runtime.json').write_bytes(previous)
            original_start = n._json({'schema_version':1,'reason':'CURRENT_TEST_PACKAGE',
                'run_id':self.record['run_id'],'package_sha256':self.record['package_sha256'],
                'plan_sha256':prior['plan_sha256'],'preflight_sha256':n.sha256(n._json(prior))})
            original_start_path = self.base/'control/native_current_start_attempt.json'
            original_start_path.write_bytes(original_start)
            configuration = {'schema':n.LIVE_MAINTENANCE_SCHEMA,'live':True,
                             'run_id':self.record['run_id'],'package_sha256':self.record['package_sha256'],
                             'uid':fixed.uid,'plan_sha256':launch['plan_sha256'],'generation_sha256':pin,
                             'previous_config_sha256':n.sha256(previous),
                             'previous_start_attempt_sha256':n.sha256(original_start)}
            self.supervisor.limits = replace(fixed,local_preflight_sha256=n.sha256(n._json(configuration)))
            self.supervisor._preflight(self.record,launch,configuration)
            cfg = {'selected_package_sha256':self.record['package_sha256'],'preflight':configuration}
            self.assertEqual(n._maintenance_previous_runtime(self.consumer,cfg,pin), previous)
            original_start_path.write_bytes(original_start+b'\n')
            with self.assertRaisesRegex(ValueError, 'native_live_maintenance_previous_start_identity'):
                n._maintenance_previous_runtime(self.consumer,cfg,pin)
            original_start_path.write_bytes(original_start)
            with self.assertRaisesRegex(ValueError,'native_live_maintenance_preflight'):
                self.supervisor._preflight(self.record,launch,dict(configuration,generation_sha256='f'*64))
            (generation/'owner_live_switch.json').write_bytes(n._json({'enabled':True}))
            with self.assertRaisesRegex(ValueError,'native_live_maintenance_artifact_pin'):
                self.plan()
        from executor import freqtrade_bootstrap as guest
        with patch.object(guest, '__file__', str(boot)), \
             patch.object(guest, 'native_control_owner', return_value=os.getuid()), \
             patch.object(guest.os, 'statvfs', return_value=types.SimpleNamespace(f_flag=os.ST_RDONLY)):
            (generation/'owner_live_switch.json').write_bytes(switch)
            observed = guest.live_maintenance_binding(self.record, binding.parent, generation,
                                                      generation/'runtime.json')
            self.assertEqual(observed['identity_sha256'], pin)
        (generation/'owner_live_switch.json').write_bytes(n._json({'enabled':True}))
        self.assertEqual(binding.read_bytes(), original)
        self.supervisor._maintenance_owner(self.record, requested)
        self.supervisor._maintenance_owner(self.record, dict(requested, phase='OFF_MANAGING', enabled=False))
        for wrong in (dict(requested, manage_existing=False), dict(requested, phase='STARTING'),
                      dict(requested, phase='OFF_MANAGING'), dict(requested, run_id='live-'+'3'*32),
                      dict(requested, source_commit='b'*40)):
            with self.assertRaisesRegex(ValueError, 'native_live_maintenance_owner_switch'):
                self.supervisor._maintenance_owner(self.record, wrong)
        self.assertEqual(worker_switch.read_bytes(), n._json(requested))


class LiveMaintenanceStart(Fixture):
    def setUp(self):
        super().setUp()
        self.record.update(mode='LIVE', run_id='live-'+'2'*32,
                           account_gate_scope={'source_commit':'a'*40,'live_switch_file':'/fixture-only'})
        with self.consumer.connect() as connection:
            connection.execute('UPDATE runs SET run_id=? WHERE digest=?',
                               (self.record['run_id'],self.record['package_sha256']))
        self.pin='b'*64
        generation=self.base/'control'/('live-maintenance-'+self.pin)
        generation.mkdir()
        self.attempt=generation/'start.json'
        unit='qf-native-'+self.record['run_id']+'.service'
        self.launch_plan={'unit':unit, 'argv':['/fixture-systemd-run',unit], 'plan_sha256':'c'*64}
        self.proof={'schema':n.LIVE_MAINTENANCE_SCHEMA,'live':True,'run_id':self.record['run_id'],
                    'package_sha256':self.record['package_sha256'],'plan_sha256':self.launch_plan['plan_sha256'],
                    'uid':65532,'generation_sha256':self.pin,'previous_config_sha256':'d'*64,
                    'previous_start_attempt_sha256':'e'*64}
        fixed=limits(local_preflight_sha256=n.sha256(n._json(self.proof)))
        self.supervisor=n.NativeSupervisor(self.consumer,fixed,maintenance=self.pin)
        configured={'selected_package_sha256':self.record['package_sha256'],
                    'preflight':self.proof,'limits':asdict(fixed)}
        switch={'schema_version':1,'enabled':True,'manage_existing':True,'phase':'ON',
                'source_commit':'a'*40,'run_id':self.record['run_id'],
                'package_sha256':self.record['package_sha256']}
        read=n._read
        self.enterContext(patch.object(n,'_read',side_effect=lambda path:read(path,owner=os.getuid())))
        self.enterContext(patch.object(n,'_configuration',return_value=configured))
        self.enterContext(patch.object(n,'_maintenance_previous_runtime'))
        self.enterContext(patch('executor.account_native_client.read_fixed',return_value=switch))
        self.enterContext(patch.object(self.supervisor,'plan',return_value=self.launch_plan))
        self.inspect=self.enterContext(patch.object(self.supervisor,'_inspect',return_value=None))
        self.quiet=self.enterContext(patch('executor.native_recovery_v1._quiet'))
        self.slot=self.enterContext(patch('executor.account_native_root.ordinary_slot'))
        self.firewall=self.enterContext(patch.object(self.supervisor,'_firewall'))
        self.command=self.enterContext(patch.object(self.supervisor,'_command'))
        self.wait=self.enterContext(patch.object(self.supervisor,'_wait_for_verified_unit',return_value={'verified':True}))
        self.configured=configured

    def test_retirement_resume_preserves_predecessor_and_recovers_own_boundary(self):
        import base64
        from executor.native_test_rotation import finish_committed_selection, transition_path

        digest = self.record['package_sha256']
        previous = '9' * 64
        old_config = b'original committed runtime'
        with self.consumer.connect() as c:
            c.execute('ALTER TABLE runs ADD COLUMN record TEXT')
            c.execute('UPDATE runs SET status=?,record=? WHERE digest=?',
                      ('RUNNING', json.dumps(self.record), digest))
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (previous, 'old', 'STOPPED', '{}'))
        self.proof['schema'] = n.LIVE_RETIREMENT_RUNTIME_SCHEMA
        self.supervisor.maintenance_schema = n.LIVE_RETIREMENT_RUNTIME_SCHEMA
        config = self.root/'native_live_runtime.json'
        config.write_bytes(n._json(self.configured))
        path = transition_path(self.consumer.directory)
        current = base64.b64encode(config.read_bytes()).decode()
        predecessor = {'phase':'SELECTED', 'old':previous, 'next':digest,
                       'after':base64.b64encode(old_config).decode(), 'reason':'SIGNED_RETIREMENT_FLAT'}
        with patch.object(n, 'CONFIG', config), \
             patch.object(n, 'ROOT', self.root), \
             patch.object(n, '_configured_supervisor', return_value=self.supervisor), \
             patch.object(n, '_maintenance_previous_runtime', return_value=old_config), \
             patch('executor.live_selection_v1.selection_lock', return_value=nullcontext()):
            path.write_bytes(n._json(predecessor))
            finish_committed_selection(self.consumer, retiring_digest=digest)
            self.assertEqual(json.loads(path.read_bytes()), predecessor)
            self.assertEqual(n._load_maintenance_record(self.consumer, self.configured), self.record)
            stop = {'phase':'STOP_INTENT', 'old':digest, 'next':'8'*64,
                    'before':current, 'reason':'SIGNED_RETIREMENT_FLAT'}
            path.write_bytes(n._json(stop))
            finish_committed_selection(self.consumer, retiring_digest=digest)
            resumed = json.loads(path.read_bytes())
            self.assertTrue(resumed['stop_intent_recovered_to_same_run'])
            self.assertEqual(resumed['phase'], 'WAIT_PACKAGE')
            self.assertEqual(n._load_maintenance_record(self.consumer, self.configured), self.record)
            path.write_bytes(n._json(dict(resumed, before=predecessor['after'])))
            with self.assertRaisesRegex(ValueError, 'native_live_maintenance_rotation_not_settled'):
                n._load_maintenance_record(self.consumer, self.configured)

    def start(self, plan=None):
        return self.supervisor._start_live_maintenance(self.record,
                    self.launch_plan if plan is None else plan,self.proof)

    def reserve(self, **changes):
        value=self.supervisor._maintenance_start_identity(self.record,self.launch_plan)
        value.update(reserved_at='2026-11-06T09:00:00Z',**changes)
        n._atomic(self.attempt,value)
        return self.attempt.read_bytes()

    def assert_no_launch(self):
        for operation in (self.quiet,self.slot,self.firewall,self.command):
            operation.assert_not_called()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux boot identity')
    def test_retirement_resumes_only_a_previously_observed_generation(self):
        self.proof['schema'] = n.LIVE_RETIREMENT_RUNTIME_SCHEMA
        self.supervisor.maintenance_schema = n.LIVE_RETIREMENT_RUNTIME_SCHEMA
        self.supervisor.limits = replace(self.supervisor.limits,
                                         local_preflight_sha256=n.sha256(n._json(self.proof)))
        self.configured['limits'] = asdict(self.supervisor.limits)
        self.quiet.return_value = {'unit':None}
        self.reserve()
        with self.assertRaisesRegex(ValueError, 'native_live_maintenance_start_unknown'):
            self.start()
        self.assert_no_launch()
        self.supervisor._retain_retirement_observation(self.record, self.launch_plan,
                                                       {'process_start_ticks':8912})
        self.command.return_value = types.SimpleNamespace(returncode=0)
        self.assertEqual(self.start(), {'verified':True})
        self.command.assert_called_once_with(self.launch_plan['argv'])
        with self.assertRaisesRegex(ValueError, 'native_live_retirement_resume_inspect_only'):
            self.start()
        self.command.assert_called_once()
        self.inspect.return_value = {'ActiveState':'active'}
        self.assertEqual(self.start(), {'verified':True})
        self.command.assert_called_once()

    def test_unreserved_missing_unit_reserves_before_single_send(self):
        def inspect_slot(consumer, record, connection):
            self.assertTrue(connection.in_transaction)
            self.assertEqual(connection.execute('SELECT status FROM runs WHERE digest=?',
                             (record['package_sha256'],)).fetchone(),('PREPARED',))
        self.slot.side_effect=inspect_slot
        def send(argv):
            self.assertEqual(argv,self.launch_plan['argv'])
            self.assertTrue(self.supervisor._maintenance_reservation(self.record,self.launch_plan))
            return types.SimpleNamespace(returncode=0)
        self.command.side_effect=send
        self.assertEqual(self.start(),{'verified':True})
        self.quiet.assert_called_once_with(self.supervisor,self.record)
        self.slot.assert_called_once()
        self.firewall.assert_called_once_with()
        self.command.assert_called_once_with(self.launch_plan['argv'])
        self.wait.assert_called_once_with(self.launch_plan)

    def test_reserved_missing_unit_inspects_without_replay(self):
        receipt=self.reserve()
        with self.assertRaisesRegex(n.ContractError,'native_live_maintenance_start_unknown'):
            self.start()
        self.assertEqual(self.attempt.read_bytes(),receipt)
        self.assert_no_launch()
        self.wait.assert_not_called()

    def test_active_exact_reservation_only_verifies_original_unit(self):
        receipt=self.reserve()
        self.inspect.return_value={'ActiveState':'active'}
        self.assertEqual(self.start(),{'verified':True})
        self.assertEqual(self.attempt.read_bytes(),receipt)
        self.assert_no_launch()
        self.wait.assert_called_once_with(self.launch_plan)

    def test_active_missing_or_wrong_reservation_never_attaches(self):
        self.inspect.return_value={'ActiveState':'active'}
        with self.assertRaises((FileNotFoundError,n.ContractError)):
            self.start()
        receipt=self.reserve(generation_sha256='f'*64)
        with self.assertRaisesRegex(n.ContractError,'native_live_maintenance_reservation_identity'):
            self.start()
        self.assertEqual(self.attempt.read_bytes(),receipt)
        self.assert_no_launch()
        self.wait.assert_not_called()

    def test_inactive_same_name_never_starts_or_attaches(self):
        self.inspect.return_value={'ActiveState':'failed'}
        receipt=self.reserve()
        with self.assertRaisesRegex(n.ContractError,'native_live_maintenance_previous_unit_inspect'):
            self.start()
        self.assertEqual(self.attempt.read_bytes(),receipt)
        self.assert_no_launch()
        self.wait.assert_not_called()

    def test_caller_plan_has_to_match_recomputed_plan_under_lock(self):
        # Keep the claimed hash to exercise a stale or substituted argv, not a hash-only test.
        supplied=dict(self.launch_plan,argv=['/stale-fixture-systemd-run',self.launch_plan['unit']])
        with self.assertRaises(n.ContractError):
            self.start(supplied)
        self.assertFalse(self.attempt.exists())
        self.inspect.assert_not_called()
        self.assert_no_launch()
        self.wait.assert_not_called()

    def test_load_allows_only_the_existing_flat_package_wait_or_completed_selection(self):
        with self.consumer.connect() as c:
            c.execute('ALTER TABLE runs ADD COLUMN record TEXT')
            c.execute("UPDATE runs SET status='RUNNING', record=?",(json.dumps(self.record),))
            c.execute("INSERT INTO runs VALUES(?,?,?,?)",('e'*64,'live-'+'3'*32,'STOPPED','{}'))
        rotation=self.root/'native_test_rotation.json'
        waiting=dict(old=self.record['package_sha256'],phase='WAIT_PACKAGE',reason='EXPIRED_PACKAGE_FLAT',rejected=[])
        with patch.object(n,'EXECUTION_ENVIRONMENT','LIVE'), \
             patch('executor.live_selection_v1.selection_lock',return_value=nullcontext()):
            for row in (waiting,dict(old='e'*64,next=self.record['package_sha256'],phase='SELECTED',after='')):
                n._maintenance_previous_runtime.return_value=b''
                rotation.write_bytes(n._json(row))
                self.assertEqual(n._load_maintenance_record(self.consumer,self.configured),self.record)
            for row in (dict(waiting,reason='NOT_FLAT'),dict(waiting,published=True),dict(waiting,phase='STOP_INTENT')):
                rotation.write_bytes(n._json(row))
                with self.assertRaisesRegex(n.ContractError,'native_live_maintenance_rotation_not_settled'):
                    n._load_maintenance_record(self.consumer,self.configured)


class StderrBoundary(unittest.TestCase):
    @unittest.skipUnless(os.geteuid()==0,'actual UID drop requires the Root test container')
    def test_sandbox_mounts_are_traversable_after_drop_but_private_ledger_is_not_readable(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory()as directory:
            root=Path(directory);root.chmod(0o700);base=root/'package';base.mkdir(mode=0o700)
            control=base/'control';control.mkdir(mode=0o700);(control/'gate.json').write_text('{}')
            state=base/'state';state.mkdir(mode=0o700);os.chown(state,65532,65532)
            ledger=root/'private.sqlite';ledger.write_bytes(b'private fixture');ledger.chmod(0o600)
            def drop():os.setgroups([]);os.setgid(65532);os.setuid(65532)
            code="from pathlib import Path;import sys\nPath(sys.argv[1],'control/gate.json').read_bytes()\nPath(sys.argv[1],'state/uid-write').write_bytes(b'ok')\ntry:Path(sys.argv[2]).read_bytes()\nexcept PermissionError:raise SystemExit(0)\nraise SystemExit(2)"
            argv=[sys.executable,'-I','-S','-B','-c',code,str(base),str(ledger)]
            self.assertNotEqual(subprocess.run(argv,preexec_fn=drop,capture_output=True).returncode,0)
            n._sandbox_paths(base)
            self.assertEqual(subprocess.run(argv,preexec_fn=drop,capture_output=True).returncode,0)
            self.assertEqual(root.stat().st_mode&0o777,0o711)
            self.assertEqual((base.stat().st_mode&0o777,control.stat().st_mode&0o777,ledger.stat().st_mode&0o777),(0o711,0o711,0o600))

    def test_normal_file_stays_in_state(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(n.os, "dup2") as duplicate:
            n._sandbox_stderr(Path(directory), os.getuid())
            self.assertEqual((Path(directory)/"native_stderr.log").stat().st_mode & 0o777, 0o600)
            self.assertEqual(duplicate.call_args.args[1], 2)

    def test_symlink_fifo_and_hardlink_are_rejected_before_dup(self):
        for kind in ("symlink", "fifo", "hardlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory, patch.object(n.os, "dup2") as duplicate:
                base = Path(directory); target = base/"native_stderr.log"
                original = base/"original"; original.write_bytes(b"preserve")
                if kind == "symlink": target.symlink_to(original)
                elif kind == "fifo": os.mkfifo(target, 0o600)
                else: os.link(original, target)
                with self.assertRaises((OSError, n.ContractError)):
                    n._sandbox_stderr(base, os.getuid())
                duplicate.assert_not_called()
                self.assertEqual(original.read_bytes(), b"preserve")


class Plans(Fixture):
    def test_plan_has_hard_limits_and_only_one_writable_bind(self):
        plan = self.plan(); args = plan["argv"]; bw = plan["bwrap_argv"]
        self.assertIn("--property=MemoryLimit=805306368", args)
        self.assertIn("--property=MemoryMax=805306368", args)
        self.assertIn("--property=MemorySwapMax=0", args)
        self.assertIn("--property=CPUQuota=50%", args)
        self.assertIn("--property=TasksMax=64", args)
        self.assertIn("--property=Type=simple", args)
        self.assertIn("--property=CapabilityBoundingSet=CAP_SETUID CAP_SETGID CAP_NET_ADMIN", args)
        self.assertFalse(any("RestrictSUIDSGID=" in arg for arg in args))
        self.assertIn("--property=NoNewPrivileges=yes", args)
        self.assertFalse(any("--property=IPAddress" in arg for arg in args))
        self.assertIn("--property=RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK", args)
        self.assertIn("--property=StandardError=journal", args)
        self.assertFalse(any("ProtectKernelTunables=" in arg for arg in args))
        self.assertEqual(bw.count("--bind"), 1)
        self.assertEqual(bw[bw.index("--bind")+2], "/state")
        self.assertIn("--unshare-user", bw); self.assertIn("--unshare-pid", bw)
        self.assertNotIn("--unshare-user-try", bw)
        self.assertNotIn("--clearenv", bw)
        self.assertIn("-i", args)
        self.assertIn("/etc/qf-public-ca.pem", bw)
        self.assertEqual(n.ENVIRONMENT["SSL_CERT_FILE"], "/etc/qf-public-ca.pem")
        self.assertNotIn("--die-with-parent", bw)
        self.assertEqual(args[-1], "--launch-fixed")

    def test_plan_hash_has_no_preflight_self_reference(self):
        a = self.plan()["plan_sha256"]
        self.supervisor.limits = replace(self.supervisor.limits, local_preflight_sha256="f"*64)
        self.assertEqual(a, self.plan()["plan_sha256"])

    def test_root_and_metadata_ip_rejected(self):
        for address in ("127.0.0.1", "169.254.169.254", "10.0.0.1", "::1"):
            with self.subTest(address=address), patch.object(n, "_physical"), self.assertRaises(Exception):
                limits(allowed_binance_ips=(address,)).validate()

    def test_broad_runtime_or_secret_mount_rejected(self):
        for source in ("/", "/opt/quant-fabric", "/root", "/opt/quant-fabric/09_configs"):
            with self.subTest(source=source), patch.object(n, "_physical"), self.assertRaises(n.ContractError):
                limits(readonly_runtime_mounts=((source, source),)).validate()

    def test_only_two_exact_public_lib_directories_are_allowed(self):
        with patch.object(n, "_physical"):
            limits(readonly_runtime_mounts=(("/usr/lib64", "/lib64"),
                                            ("/usr/lib64", "/usr/lib64"))).validate()
            for broad in ("/usr", "/usr/lib", "/lib", "/etc"):
                with self.subTest(broad=broad), self.assertRaises(n.ContractError):
                    limits(readonly_runtime_mounts=((broad, broad),)).validate()

    def test_memory_limit_cannot_silently_expand(self):
        with patch.object(n, "_physical"), self.assertRaises(n.ContractError):
            limits(memory_bytes=1280*1024**2+1).validate()

    def test_timeout_is_not_a_network_denial(self):
        plan = self.plan(); now = datetime.now(timezone.utc)
        proof = dict(schema="native_freqtrade_preflight_v1", run_id=self.record["run_id"],
            plan_sha256=plan["plan_sha256"], uid=65532, network_mode=plan["network_mode"],
            observed_at=now.isoformat().replace("+00:00", "Z"),
            valid_until=(now+timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
            proofs={k: "e"*64 for k in n.PROOFS}, network_negatives={k:"DENIED" for k in n.NEGATIVES},
            binance_public_https="TLS_VERIFIED_PUBLIC_DATA")
        self.supervisor.limits = replace(self.supervisor.limits, local_preflight_sha256=n.sha256(n._json(proof)))
        self.supervisor._preflight(self.record, plan, proof)
        proof["network_negatives"]["metadata"] = "TIMEOUT"
        self.supervisor.limits = replace(self.supervisor.limits, local_preflight_sha256=n.sha256(n._json(proof)))
        with self.assertRaises(n.ContractError): self.supervisor._preflight(self.record, plan, proof)


class Network(Fixture):
    def run_rules(self, *, prepend=False, broad=False, ipv6_allow=False):
        def command(argv):
            chain = argv[-1]; v6 = argv[0].endswith("ip6tables")
            name = "QF_NATIVE_6" if v6 else "QF_NATIVE_4"
            if chain == "OUTPUT":
                text = "-P OUTPUT ACCEPT\n"+("-A OUTPUT -j ACCEPT\n" if prepend else "")
                text += f"-A OUTPUT -m owner --uid-owner 65532 -j {name}\n"
            else:
                text = f"-N {name}\n"
                if not v6 or ipv6_allow:
                    text += f"-A {name} -d 1.2.3.4/32 -p tcp -m tcp --dport {80 if broad else 443} -j ACCEPT\n"
                text += f"-A {name} -j REJECT\n"
            return subprocess.CompletedProcess(argv, 0, text.encode(), b"")
        with patch.object(self.supervisor, "_command", side_effect=command): self.supervisor._firewall()

    def test_exact_first_jump_and_https_only_pass(self): self.run_rules()
    def test_earlier_accept_rejected(self):
        with self.assertRaises(n.ContractError): self.run_rules(prepend=True)
    def test_extra_port_rejected(self):
        with self.assertRaises(n.ContractError): self.run_rules(broad=True)
    def test_ipv6_must_remain_closed(self):
        with self.assertRaises(n.ContractError): self.run_rules(ipv6_allow=True)


class Kernel(Fixture):
    def kernel(self, *, cap=805306368, memsw=805306368, quota=50000):
        expected = "/system.slice/qf-native-"+self.record["run_id"]+".service"
        def text(path):
            path = str(path)
            if path.endswith("/cgroup"):
                return "1:cpuset:/\n2:memory:"+expected+"\n3:cpu,cpuacct:"+expected+"\n4:pids:"+expected
            if path == "/proc/meminfo": return "SwapTotal: 2097152 kB\n"
            return str({"memory.limit_in_bytes":cap, "memory.memsw.limit_in_bytes":memsw,
                        "cpu.cfs_quota_us":quota, "cpu.cfs_period_us":100000, "pids.max":64}[Path(path).name])
        with patch.object(Path, "read_text", text), patch.object(Path, "is_file", return_value=True):
            self.supervisor._cgroup(100, expected)

    def test_actual_legacy_caps_pass(self): self.kernel()
    def test_accepted_property_with_infinite_actual_memory_fails(self):
        with self.assertRaises(n.ContractError): self.kernel(cap=2**63-4096)
    def test_swap_infinity_fails_even_if_property_zero(self):
        with self.assertRaises(n.ContractError): self.kernel(memsw=2**63-4096)
    def test_actual_cpu_quota_must_be_bounded(self):
        with self.assertRaises(n.ContractError): self.kernel(quota=-1)


class Receipts(Fixture):
    class Stop:
        def __init__(self, iterations=6): self.count, self.iterations = 0, iterations
        def is_set(self): return self.count >= self.iterations
        def wait(self, seconds): self.count += 1

    def bootstrap_start(self, *, release_root=None, local_preflight=None):
        from executor import freqtrade_supervisor as reviewed
        self.record['freqtrade_version_required']='2026.10'
        self.supervisor.limits=limits(collector_source_sha256=n.sha256(Path(reviewed.__file__).read_bytes()))
        if release_root is not None:
            self.supervisor.limits=replace(self.supervisor.limits, release_root=str(release_root))
        original_read=n._read
        with patch.object(self.supervisor,'plan',return_value={}), \
             patch.object(self.supervisor,'_preflight'),patch.object(self.supervisor,'_firewall'), \
             patch.object(self.supervisor,'_quota'),patch.object(n,'_host_memory',return_value=(2**40,2**40)), \
             patch.object(n,'_read',side_effect=lambda p,**kw:original_read(p,owner=os.getuid(),**kw)), \
             patch.object(n.os,'fchown'),patch.object(self.supervisor,'_start_current_test',return_value='checked') as start:
            try:return self.supervisor.start_or_resume(self.record,local_preflight=local_preflight or {})
            finally:self.bootstrap_launches=start.call_count

    def test_existing_umask_restricted_bootstrap_recovers_only_mode_after_integrity_check(self):
        raw=(HERE.parents[1]/'executor/freqtrade_bootstrap.py').read_bytes()
        target=self.base/'input/qf_runtime_bootstrap.py';previous=os.umask(0o077)
        try:
            fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o444)
            with os.fdopen(fd,'wb') as stream:stream.write(raw)
        finally:os.umask(previous)
        before=target.stat();self.assertEqual(before.st_mode&0o777,0o400)
        attempt=self.base/'control/native_current_start_attempt.json';attempt.write_bytes(b'original identity')
        self.assertEqual(self.bootstrap_start(),'checked')
        self.assertEqual(target.stat().st_mode&0o777,0o444)
        self.assertEqual((target.stat().st_dev,target.stat().st_ino),(before.st_dev,before.st_ino))
        self.assertEqual(target.read_bytes(),raw)
        self.assertEqual(attempt.read_bytes(),b'original identity')
        self.assertEqual(self.bootstrap_launches,1)

    def test_changed_or_symlink_bootstrap_is_rejected_without_permission_repair(self):
        target=self.base/'input/qf_runtime_bootstrap.py';other=self.root/'unknown'
        other.write_bytes(b'unknown bootstrap');other.chmod(0o400)
        for symlink in (False,True):
            with self.subTest(symlink=symlink):
                if symlink:target.symlink_to(other)
                else:target.write_bytes(other.read_bytes());target.chmod(0o400)
                with self.assertRaisesRegex(n.ContractError,'native_trusted_bootstrap_changed'):
                    self.bootstrap_start()
                self.assertEqual(target.stat().st_mode&0o777,0o400)
                self.assertEqual(target.read_bytes(),b'unknown bootstrap')
                self.assertEqual(self.bootstrap_launches,0)
                target.unlink()

    def test_mixed_release_recovers_the_original_live_bootstrap(self):
        from executor import freqtrade_supervisor as reviewed
        selected = self.root/'old-release'
        installed = selected/'executor'
        installed.mkdir(parents=True)
        old_bootstrap = b'# original prepared bootstrap\n'
        (installed/'freqtrade_bootstrap.py').write_bytes(old_bootstrap)
        collector = Path(reviewed.__file__).read_bytes()
        (installed/'freqtrade_supervisor.py').write_bytes(collector)
        manifest = selected/'SOURCE_MANIFEST.json'
        manifest.write_text(json.dumps({'files': {
            'executor/freqtrade_bootstrap.py': n.sha256(old_bootstrap),
            'executor/freqtrade_supervisor.py': n.sha256(collector),
        }}))
        self.record.update(mode='LIVE', run_id='live-'+'2'*32)
        proof = {'schema': 'native_current_LIVE_runtime_v1'}
        target = self.base/'input/qf_runtime_bootstrap.py'
        target.write_bytes(old_bootstrap)
        attempt = self.base/'control/native_current_start_attempt.json'
        attempt.write_bytes(b'original start identity')
        baseline = target.stat()
        self.assertEqual(self.bootstrap_start(release_root=selected, local_preflight=proof), 'checked')
        self.assertEqual(self.bootstrap_launches, 1)
        self.assertEqual(target.stat().st_ino, baseline.st_ino)
        self.assertEqual(target.read_bytes(), old_bootstrap)
        self.assertEqual(attempt.read_bytes(), b'original start identity')

        target.chmod(0o600)
        target.write_bytes(Path(reviewed.__file__).with_name('freqtrade_bootstrap.py').read_bytes())
        with self.assertRaisesRegex(n.ContractError, 'native_trusted_bootstrap_changed'):
            self.bootstrap_start(release_root=selected, local_preflight=proof)
        self.assertEqual(self.bootstrap_launches, 0)

        target.write_bytes(old_bootstrap)
        manifest.write_text(json.dumps({'files': {'executor/freqtrade_bootstrap.py': 'f'*64}}))
        with self.assertRaisesRegex(n.ContractError, 'native_selected_bootstrap_manifest_mismatch'):
            self.bootstrap_start(release_root=selected, local_preflight=proof)
        self.assertEqual(self.bootstrap_launches, 0)
        self.assertEqual(attempt.read_bytes(), b'original start identity')

    @unittest.skipUnless(os.geteuid() == 0, 'protected Hub file ownership')
    def test_net_worker_generation_is_bound_to_the_unchanged_original_binding(self):
        release = self.root/'net-release'
        (release/'executor').mkdir(parents=True)
        overlay_files = n.LIVE_NET_WORKER_OVERLAY_FILES
        files = {name:(name+'\n').encode() for name in (*overlay_files,'executor/freqtrade_bootstrap.py')}
        for name in ('executor/account_native_ordinary.py','executor/freqtrade_bootstrap.py'):
            files[name] = Path(n.__file__).with_name(Path(name).name).read_bytes()
        self.assertGreater(len(files['executor/account_native_ordinary.py']),100_000)
        for name, raw in files.items():
            (release/name).write_bytes(raw)
        pins = {name:n.sha256(raw) for name,raw in files.items()}
        (release/'SOURCE_MANIFEST.json').write_bytes(n._json({'files':pins}))
        owner = dict(self.record,mode='LIVE',run_id='live-'+'a'*32,freqtrade_version_required='2026.11',
            account_execution_role='ORIGINAL_STRATEGY',daily_support_sha256={name:'a'*64 for name in overlay_files})
        binding_path = self.base/'input/binding.json'
        binding_raw = n._json(owner)
        binding_path.write_bytes(binding_raw)
        identity = n._json(dict(schema='native_live_net_worker_v1',run_id=owner['run_id'],
            package_sha256=owner['package_sha256'],binding_sha256=n.sha256(binding_raw),
            bootstrap_sha256=pins['executor/freqtrade_bootstrap.py'],
            support_sha256={name:pins[name] for name in overlay_files}))
        self.supervisor.net_worker = n.sha256(identity)
        self.supervisor.limits = replace(self.supervisor.limits,release_root=str(release))
        directory = self.supervisor._net_worker_directory(owner)
        directory.mkdir()
        (directory/'runtime.json').write_bytes(identity)
        self.assertEqual(self.supervisor._net_worker_artifacts(owner),
            (directory/'runtime.json',release/'executor/freqtrade_bootstrap.py'))
        self.assertEqual(binding_path.read_bytes(),binding_raw)
        ordinary = release/'executor/account_native_ordinary.py'
        other_name = next(name for name in overlay_files if name != 'executor/account_native_ordinary.py')
        other = release/other_name
        ordinary.write_bytes(b'x'*200001)
        with self.assertRaisesRegex(n.ContractError,'native_read_changed_or_large'):
            self.supervisor._net_worker_artifacts(owner)
        ordinary.write_bytes(files['executor/account_native_ordinary.py'])
        other.write_bytes(b'x'*100001)
        with self.assertRaisesRegex(n.ContractError,'native_read_changed_or_large'):
            self.supervisor._net_worker_artifacts(owner)
        other.write_bytes(files[other_name])
        ordinary.unlink();ordinary.symlink_to(other)
        with self.assertRaisesRegex(n.ContractError,'native_read_physical_required'):
            self.supervisor._net_worker_artifacts(owner)
        ordinary.unlink();ordinary.write_bytes(files['executor/account_native_ordinary.py'])
        from executor.native_test_rotation import runtime_configuration

        self.assertEqual(runtime_configuration(owner,{
            'plan_sha256':'b'*64,'live_net_worker_sha256':self.supervisor.net_worker},
            self.supervisor.limits)['live_net_worker_sha256'],self.supervisor.net_worker)
        with self.assertRaisesRegex(n.ContractError,'native_live_net_worker_cpu_binding'):
            self.supervisor._net_worker_artifacts(owner, require_cpu_binding=True)
        capacity = n._json(dict(json.loads(identity), schema='native_live_net_worker_v2', cpu_millis=1000))
        self.supervisor.net_worker = n.sha256(capacity)
        newer = self.supervisor._net_worker_directory(owner)
        newer.mkdir()
        (newer/'runtime.json').write_bytes(capacity)
        with self.assertRaisesRegex(n.ContractError,'native_live_net_worker_prepared_binding'):
            self.supervisor._net_worker_artifacts(owner)
        self.supervisor.limits = replace(self.supervisor.limits,cpu_millis=1000)
        self.assertEqual(self.supervisor._net_worker_artifacts(owner, require_cpu_binding=True),
            (newer/'runtime.json',release/'executor/freqtrade_bootstrap.py'))
        self.assertEqual((directory/'runtime.json').read_bytes(),identity)
        self.assertEqual(binding_path.read_bytes(),binding_raw)
        (release/overlay_files[0]).write_bytes(b'not the reviewed file')
        with self.assertRaisesRegex(n.ContractError,'native_live_net_worker_release_pin'):
            self.supervisor._net_worker_artifacts(owner)
        (release/overlay_files[0]).write_bytes(files[overlay_files[0]])
        binding_path.write_bytes(binding_raw+b'\n')
        with self.assertRaisesRegex(n.ContractError,'native_live_net_worker_prepared_binding'):
            self.supervisor._net_worker_artifacts(owner)
        binding_path.write_bytes(binding_raw)
        ordinary.write_bytes(b'o'*200000);other.write_bytes(b'p'*100000)
        boundary_pins=dict(pins)
        boundary_pins['executor/account_native_ordinary.py']=n.sha256(ordinary.read_bytes())
        boundary_pins[other_name]=n.sha256(other.read_bytes())
        (release/'SOURCE_MANIFEST.json').write_bytes(n._json({'files':boundary_pins}))
        boundary_identity=dict(json.loads(identity))
        boundary_identity['support_sha256']={name:boundary_pins[name] for name in overlay_files}
        boundary_raw=n._json(boundary_identity)
        self.supervisor.net_worker=n.sha256(boundary_raw)
        boundary_dir=self.supervisor._net_worker_directory(owner);boundary_dir.mkdir()
        (boundary_dir/'runtime.json').write_bytes(boundary_raw)
        self.assertEqual(self.supervisor._net_worker_artifacts(owner),
            (boundary_dir/'runtime.json',release/'executor/freqtrade_bootstrap.py'))

    def test_symlink_fifo_and_large_receipt_rejected(self):
        regular = self.root/"regular"; regular.write_text("{}")
        link = self.root/"link"; link.symlink_to(regular)
        fifo = self.root/"fifo"; os.mkfifo(fifo)
        large = self.root/"large"; large.write_bytes(b"x"*50001)
        for item in (link, fifo, large):
            with self.subTest(item=item), self.assertRaises(Exception): n._read(item, owner=os.getuid())

    def test_missing_live_unit_does_not_report_running_or_open_gate(self):
        with patch.object(self.supervisor, "_inspect", return_value=None), \
             patch.object(self.supervisor, "plan", return_value={}), \
             patch.object(self.supervisor, "_verify_unit", side_effect=n.ContractError("native_unit_not_running")):
            value = self.supervisor.observe_once(self.record)
        self.assertIsNone(value["native_snapshot"])
        self.assertFalse(value["control"]["new_entries_allowed"])
        self.assertEqual(value["stage_promotion"], "NOT_PERFORMED")
        self.assertEqual(value["control"]["reason"], "native_unit_not_running")
        with self.consumer.connect() as conn:
            self.assertEqual(conn.execute("SELECT status FROM runs").fetchone()[0], "UNVERIFIED")

    def test_signed_retirement_controls_ordinary_and_retirement_live_generations(self):
        self.record.update(mode='LIVE', run_id='live-'+'2'*32,
                           account_execution_role='ORIGINAL_STRATEGY',
                           account_gate_scope={'source_commit':'b'*40},
                           account_gate_config_sha256='c'*64, daily_support_sha256={})
        (self.base/'state/loaded_runtime.json').write_bytes(n._json({
            'account_gate_source_commit':'b'*40, 'account_gate_config_sha256':'c'*64,
            'daily_support_sha256': {}, 'process_start_ticks':100,
            'account_execution_role':'ORIGINAL_STRATEGY', 'live_rule_input_reader_v1':True}))
        gate = self.base/'control/entry_gate.json'
        read = n._read
        retirement = {'retirement_sha256':'d'*64}

        def publish_retirement(_consumer, _record, control, *, now):
            return dict(control, new_entries_allowed=False, live_retirement=retirement)

        with patch.object(self.supervisor, '_inspect'), patch.object(self.supervisor, 'plan'), \
             patch.object(self.supervisor, '_verify_unit'), patch.object(self.supervisor, 'check_loaded_process'), \
             patch.object(self.supervisor, '_maintenance_reservation', return_value='reserved-at'), \
             patch.object(self.supervisor, '_retain_retirement_observation') as retain, \
             patch.object(n, '_read', side_effect=lambda path, **_:read(path, owner=os.getuid())), \
             patch.object(n, '_host_memory', return_value=(1<<40, 1<<39)), \
             patch('executor.feedback_v1.retain_result_snapshot'), \
             patch('executor.live_account_v1.LiveAccountRoot') as adapter, \
             patch('executor.live_retirement_v1.retirement_control', side_effect=publish_retirement) as signed:
            adapter.return_value.incident = None
            adapter.return_value.update.return_value = {'day_halt':False, 'drawdown_halt':False}
            for generation, schema, active in (
                    (None, n.LIVE_MAINTENANCE_SCHEMA, True),
                    ('a'*64, n.LIVE_RETIREMENT_RUNTIME_SCHEMA, True),
                    ('f'*64, n.LIVE_MAINTENANCE_SCHEMA, False)):
                with self.subTest(generation=generation, schema=schema):
                    signed.reset_mock()
                    retain.reset_mock()
                    self.supervisor.maintenance = generation
                    self.supervisor.maintenance_schema = schema
                    result = self.supervisor.observe_once(
                        self.record, quote_source=lambda _: {}, collector=lambda *_: {'events':[]},
                        controller=lambda *_: {'new_entries_allowed':True, 'reconciliation':'PASS'})
                    self.assertEqual(result['control']['reconciliation'], 'PASS')
                    self.assertEqual(json.loads(gate.read_bytes()).get('live_retirement'),
                                     retirement if active else None)
                    self.assertFalse(result['control']['new_entries_allowed'])
                    self.assertEqual(signed.call_count, int(active))
                    self.assertEqual(retain.call_count, int(schema == n.LIVE_RETIREMENT_RUNTIME_SCHEMA))
                    adapter.return_value.published_rule_control.assert_not_called()

            self.supervisor.maintenance = None
            signed.side_effect = lambda _, __, control, **kwargs:control
            adapter.return_value.published_rule_control.side_effect = lambda control:dict(
                control, live_rule_revision_sha256='1'*64)
            arguments = dict(quote_source=lambda _: {}, collector=lambda *_:{'events':[]},
                             controller=lambda *_:{'new_entries_allowed':True, 'reconciliation':'PASS'})
            self.supervisor.observe_once(self.record, **arguments)
            self.assertEqual(json.loads(gate.read_bytes())['live_rule_revision_sha256'], '1'*64)
            from executor.daily_probe_ctl import Blocked
            for error in (n.ContractError('live_rule_published_file_changed'), Blocked('account_protected_file')):
                with self.subTest(error=error):
                    adapter.return_value.published_rule_control.side_effect = error
                    self.supervisor.observe_once(self.record, **arguments)
                    current = json.loads(gate.read_bytes())
                    self.assertNotIn('live_rule_revision_sha256', current)
                    self.assertEqual(current['live_rule_publication_error'], 'live_rule_publication_unavailable')
                    self.assertEqual(current['reconciliation'], 'PASS')

            from datetime import timedelta
            from executor.daily_probe_ctl import stamp, utc

            now = datetime.now(timezone.utc)
            deadline = stamp(now+timedelta(minutes=1))
            self.record['expires_at'] = stamp(now-timedelta(seconds=1))
            loaded = self.base/'state/loaded_runtime.json'
            loaded.write_bytes(n._json(dict(json.loads(loaded.read_bytes()),
                live_rule_native_validation_v1=True,live_target_native_permit_v1=True)))
            activation = dict(schema_version=1,run_id=self.record['run_id'],
                              package_sha256=self.record['package_sha256'],source_commit='b'*40)
            gate.with_name('live_rule_net_activation.json').write_bytes(n._json(activation))
            adapter.return_value.project_rule_net_order.side_effect = lambda _,control,__:control
            adapter.return_value.stage_rule_net_pricing.return_value = None
            observed = []
            def observe_scope(_,control,*args,**kwargs):
                observed.append(dict(control))
                control.update(reconciliation='PASS',new_entries_allowed=control['live_candidate_entry_eligible'])
                return dict(day_halt=False,drawdown_halt=False)
            adapter.return_value.update.side_effect = observe_scope
            arguments['controller'] = lambda *_:dict(run_id=self.record['run_id'],
                package_sha256=self.record['package_sha256'],observed_at=stamp(now),
                valid_until=stamp(now+timedelta(seconds=4)),live_candidate_entry_eligible=False)
            for active in (True,False):
                publication = {'live_rule_entry_until':deadline} if active else {}
                adapter.return_value.published_rule_control.side_effect = lambda control:dict(
                    control,live_rule_revision_sha256='1'*64,**publication)
                current = self.supervisor.observe_once(self.record,**arguments)['control']
                self.assertEqual(observed[-1]['live_candidate_entry_eligible'],active)
                self.assertEqual(current['new_entries_allowed'],active)
                expected = 15 if active else 4
                self.assertEqual(utc(current['valid_until']),now+timedelta(seconds=expected))

    def test_live_account_failure_reports_only_the_fixed_read_source_after_closing(self):
        import io
        from urllib.error import HTTPError
        from executor import live_venue_v1
        from executor.live_account_v1 import LiveAccountRoot

        self.record.update(mode="LIVE", run_id="live-" + "2" * 32,
                           account_gate_scope={"source_commit": "b" * 40},
                           account_gate_config_sha256="c" * 64, daily_support_sha256={})
        (self.base / "state/loaded_runtime.json").write_bytes(n._json({
            "account_gate_source_commit": "b" * 40, "account_gate_config_sha256": "c" * 64,
            "daily_support_sha256": {}}))
        gate = self.base / "control/entry_gate.json"
        opener = Mock()
        with patch.object(live_venue_v1, "load_protected", return_value={"key": "fixture-key", "secret": "fixture-secret"}):
            reader = live_venue_v1.BinanceReads("/unused", opener=opener, clock=lambda: 10)

        def too_many(request, timeout):
            raise HTTPError(request.full_url, 429, "fixture-private-msg", {},
                            io.BytesIO(b'{"code":-1003,"msg":"fixture-private-msg"}'))

        opener.open.side_effect = too_many
        read = lambda: reader.read("/fapi/v3/account")

        at_log = []
        def closed_before_logging(_message, *detail):
            at_log.append((json.loads(gate.read_bytes()), detail))

        logger = n.logging.getLogger(n.__name__)
        original_read = n._read
        with patch.object(self.supervisor, "_inspect"), patch.object(self.supervisor, "plan"), \
             patch.object(self.supervisor, "_verify_unit"), patch.object(self.supervisor, "check_loaded_process"), \
             patch.object(n, "_read", side_effect=lambda path, **_: original_read(path, owner=os.getuid())), \
             patch.object(n, "_host_memory", return_value=(1 << 40, 1 << 39)), \
             patch("executor.live_account_v1.LiveAccountRoot", spec=LiveAccountRoot) as adapter, \
             patch.object(logger, "warning", side_effect=closed_before_logging) as logged:
            def observe():
                return self.supervisor.observe_once(
                    self.record, quote_source=lambda _: {}, collector=lambda *_: {"events": []},
                    controller=lambda *_: {"new_entries_allowed": True, "reconciliation": "PASS"})

            adapter.return_value.update.side_effect = lambda *_a, **_k: read()
            for _ in range(2):
                result = observe()
                self.assertIsNone(result["native_snapshot"])
                self.assertFalse(result["control"]["new_entries_allowed"])
            self.assertEqual(logged.call_count, 1)
            adapter.return_value.update.side_effect = ValueError("non-venue")
            self.assertEqual(observe()["control"]["reason"], "native_original_account_scope_valueerror")
            self.assertEqual(logged.call_count, 1)
            adapter.return_value.update.side_effect = lambda *_a, **_k: read()
            self.assertFalse(observe()["control"]["new_entries_allowed"])
            self.assertEqual(logged.call_count, 2)

        self.assertEqual(len(at_log), 2)
        for saved, detail in at_log:
            self.assertFalse(saved["new_entries_allowed"])
            self.assertEqual(saved["reason"], "native_original_account_scope_readerror")
            self.assertEqual(saved["reconciliation"], "UNKNOWN_OR_FAILED")
            self.assertEqual(detail, ("live_read_http_429", "/fapi/v3/account", -1003))

        untrusted = live_venue_v1.ReadError("live_read_fixture_secret", venue_code="fixture-private")
        untrusted.endpoint = "/fapi/v3/account?signature=fixture-secret"
        self.assertEqual(untrusted.diagnostic(), ("unknown", "-", "-"))

    def test_live_symbol_timestamp_failure_reobserves_only_after_publishing_closed_gate(self):
        from executor.live_account_v1 import LiveAccountRoot
        from executor.live_venue_v1 import ReadError

        self.record.update(mode="LIVE", run_id="live-"+"2"*32, account_execution_role="ORIGINAL_STRATEGY",
                           account_gate_scope={"source_commit": "b"*40},
                           account_gate_config_sha256="c"*64, daily_support_sha256={})
        (self.base/"state/loaded_runtime.json").write_bytes(n._json({
            "account_gate_source_commit": "b"*40, "account_gate_config_sha256": "c"*64,
            "daily_support_sha256": {}, "account_execution_role": "ORIGINAL_STRATEGY"}))
        gate = self.base/"control/entry_gate.json"
        original_read = n._read
        stop = self.Stop(2)
        observed = []

        def fail_scope(*args, **kwargs):
            observed.append(stop.count)
            if len(observed) > 1:
                self.assertFalse(json.loads(gate.read_bytes())["new_entries_allowed"])
            error = ReadError("live_read_http_400", venue_code=-1021)
            error.endpoint = "/fapi/v1/symbolConfig"
            raise error

        observe = self.supervisor.observe_once
        with patch.object(self.supervisor,"_inspect",return_value={"ActiveState":"active"}), \
             patch.object(self.supervisor,"plan"), patch.object(self.supervisor,"_verify_unit"), \
             patch.object(self.supervisor,"check_loaded_process"), \
             patch.object(self.supervisor,"start_or_resume") as start, \
             patch.object(n,"_read",side_effect=lambda path, **_:original_read(path,owner=os.getuid())), \
             patch.object(n,"_host_memory",return_value=(1<<40,1<<39)), \
             patch("executor.live_account_v1.LiveAccountRoot",spec=LiveAccountRoot) as adapter, \
             patch.object(self.supervisor,"observe_once",side_effect=lambda record:observe(
                 record,quote_source=lambda _: {},collector=lambda *_: {"events":[]},
                 controller=lambda *_: {"new_entries_allowed":True,"reconciliation":"PASS"})):
            adapter.return_value.update.side_effect = fail_scope
            self.supervisor.serve(self.record,stop,local_preflight={})
        start.assert_not_called()
        self.assertEqual(observed,[0,0,1])
        self.assertFalse(json.loads(gate.read_bytes())["new_entries_allowed"])

    def test_attempt_identity_is_stable_and_changes_only_with_deployment_or_proof(self):
        lim=limits();proof={'observed_at':'actual-old'}
        old=n._start_identity(lim,proof)
        self.assertEqual(n._start_identity(lim,dict(proof)),old)
        self.assertNotEqual(n._start_identity(replace(lim,memory_bytes=1280*1024**2),proof),old)
        self.assertNotEqual(n._start_identity(lim,{'observed_at':'actual-fresh'}),old)

    def test_only_two_start_attempts_then_keep_observing(self):
        for mode in ('LIVE', 'DRYRUN'):
            with self.subTest(mode=mode):
                writes, attempts, stop, provider = [], [], self.Stop(), Mock()
                def fail_start(*args, **kwargs):
                    attempts.append(1)
                    if mode == 'LIVE':
                        self.assertEqual(writes[-1][1]['reason'], 'live_same_run_restart_intent')
                        self.assertEqual(writes[-1][1]['start_failures'], len(attempts))
                    raise n.ContractError('native_start_failed' if len(attempts) == 1 else 'native_unit_not_running')
                with patch.object(self.supervisor, "_inspect", return_value=None), \
                     patch.object(self.supervisor, "start_or_resume", side_effect=fail_start) as start, \
                     patch.object(self.supervisor, "observe_once") as observe, \
                     patch('executor.live_account_v1.CommissionProvider', return_value=provider), \
                     patch.object(n.time, 'time', side_effect=lambda: 1000+400*stop.count), \
                     patch.object(n, "_atomic", side_effect=lambda path, value: writes.append((path.name, value))):
                    self.supervisor.serve(dict(self.record, mode=mode), stop, local_preflight={},
                        commission_source={'fixture': True})
                self.assertEqual(start.call_count, 2)
                self.assertGreaterEqual(observe.call_count, 4)
                self.assertEqual(provider.tick.call_count, 6)
                faults = [v for name,v in writes if name == "native_supervisor_fault.json"]
                self.assertTrue(faults[-1]["start_branch_paused"])
                self.assertEqual(faults[-1]["start_failures"], 2)
        self.assertFalse(any(any(x in str(call) for x in ("kill", "restart", " stop "))
                             for call in self.supervisor.runner.call_args_list))

    def test_live_budget_reloads_only_for_same_run_and_start_identity(self):
        record = dict(self.record, mode='LIVE')
        fault = self.base/'control/native_supervisor_fault.json'
        identity = n._start_identity(self.supervisor.limits, {})
        for change, expected in (({}, 0), ({'run_id': 'live-'+'9'*32}, 1),
                                 ({'start_identity_sha256': 'f'*64}, 1)):
            with self.subTest(change=change):
                old = dict(run_id=record['run_id'], start_identity_sha256=identity,
                    start_failures=2, retry_not_before=10**12)
                n._atomic(fault, dict(old, **change))
                with patch.object(n, '_read', side_effect=lambda path, **_: Path(path).read_bytes()), \
                     patch.object(self.supervisor, '_inspect', return_value=None), \
                     patch.object(self.supervisor, 'start_or_resume') as start, \
                     patch.object(self.supervisor, 'observe_once', return_value={'native_snapshot': None}) as observe:
                    self.supervisor.serve(record, self.Stop(1), local_preflight={})
                self.assertEqual(start.call_count, expected)
                observe.assert_called_once_with(record)
                state = json.loads(fault.read_bytes())
                self.assertEqual(state['start_failures'], 2 if expected == 0 else 1)
                self.assertEqual(state['start_branch_paused'], expected == 0)

    def test_paused_unused_predecessor_moves_to_new_budget_without_resetting_old_fault(self):
        from executor import native_test_rotation as rotation
        record=dict(self.record,mode='LIVE');proof={}
        fault=self.base/'control/native_supervisor_fault.json'
        n._atomic(fault,dict(run_id=record['run_id'],start_failures=8,start_branch_paused=True,
            start_identity_sha256=n._start_identity(self.supervisor.limits,proof)))
        original=fault.read_bytes();following=dict(record,package_sha256='b'*64,run_id='live-new')
        control=self.consumer.directory/following['package_sha256']/'control';control.mkdir(parents=True)
        cfg={'limits':asdict(self.supervisor.limits),'preflight':{'new':'actual-new-proof'}}
        with patch.object(n,'_read',side_effect=lambda path,**_:Path(path).read_bytes()), \
             patch.object(self.supervisor,'_inspect',return_value=None), \
             patch.object(self.supervisor,'observe_once',return_value={'native_snapshot':None}), \
             patch.object(rotation,'consider_uninitialized_failure',return_value=(following,cfg)) as select, \
             patch.object(self.supervisor,'start_or_resume') as start:
            self.supervisor.serve(record,self.Stop(2),local_preflight=proof)
        select.assert_called_once_with(self.supervisor,record,proof)
        start.assert_called_once_with(following,local_preflight=cfg['preflight'])
        self.assertEqual(fault.read_bytes(),original)
        self.assertEqual(json.loads((control/'native_supervisor_fault.json').read_bytes())['start_failures'],1)

    def test_unknown_selection_boundary_never_resurrects_retired_predecessor(self):
        from executor import native_test_rotation as rotation
        record=dict(self.record,mode='LIVE');proof={}
        fault=self.base/'control/native_supervisor_fault.json'
        n._atomic(fault,dict(run_id=record['run_id'],start_failures=8,start_branch_paused=True,
            start_identity_sha256=n._start_identity(self.supervisor.limits,proof)))
        original=fault.read_bytes()
        def interrupted(*args):
            with self.consumer.connect()as c:
                c.execute("UPDATE runs SET status='STOPPED' WHERE digest=?",(record['package_sha256'],))
            raise OSError('unknown after original selection SQL commit')
        with patch.object(n,'_read',side_effect=lambda path,**_:Path(path).read_bytes()), \
             patch.object(self.supervisor,'_inspect',return_value=None), \
             patch.object(self.supervisor,'observe_once'), \
             patch.object(rotation,'consider_uninitialized_failure',side_effect=interrupted), \
             patch.object(rotation,'finish_committed_selection',side_effect=OSError('inspect original boundary')):
            with self.assertRaisesRegex(OSError,'inspect original boundary'):
                self.supervisor.serve(record,self.Stop(1),local_preflight=proof)
        self.assertEqual(fault.read_bytes(),original)
        with self.consumer.connect()as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',
                (record['package_sha256'],)).fetchone()[0],'STOPPED')

    def test_live_transient_retry_keeps_original_backoff(self):
        stop = self.Stop(3)
        with patch.object(self.supervisor, '_inspect', return_value=None), \
             patch.object(self.supervisor, 'start_or_resume', side_effect=n.ContractError('native_start_failed')) as start, \
             patch.object(self.supervisor, 'observe_once') as observe, \
             patch.object(n.time, 'time', return_value=1000), patch.object(n, '_atomic') as write:
            self.supervisor.serve(dict(self.record, mode='LIVE'), stop, local_preflight={})
        start.assert_called_once()
        self.assertEqual(observe.call_count, 2)
        intents = [c.args[1] for c in write.call_args_list if c.args[1].get('reason') == 'live_same_run_restart_intent']
        self.assertEqual(intents[0]['retry_not_before'], 1010)

    def test_live_rotation_preserves_writer_until_restart_budget_recovers(self):
        record = dict(self.record, mode='LIVE')
        preflight = {'schema': 'native_current_LIVE_runtime_v1'}
        fault = self.base / 'control/native_supervisor_fault.json'
        identity = n._start_identity(self.supervisor.limits, preflight)
        for failures, age_seconds, expected_rotations in ((2, 10, 0), (2, 305, 1), (1, 10, 1)):
            with self.subTest(failures=failures, age_seconds=age_seconds):
                n._atomic(fault, dict(run_id=record['run_id'], start_identity_sha256=identity,
                                      start_failures=failures))
                started = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
                (self.base / 'state/loaded_runtime.json').write_text(json.dumps({
                    'started_at': started.isoformat().replace('+00:00', 'Z')}))
                result = {'native_snapshot': {}, 'control': {'reconciliation': 'PASS'}}
                with (patch.object(n, '_read', side_effect=lambda path, **_: Path(path).read_bytes()),
                      patch.object(self.supervisor, '_inspect', return_value={'ActiveState': 'active'}),
                      patch.object(self.supervisor, 'plan', return_value={}),
                      patch.object(self.supervisor, '_verify_unit'),
                      patch.object(self.supervisor, 'observe_once', return_value=result) as observe,
                      patch.object(self.supervisor, 'start_or_resume') as start,
                      patch('executor.native_test_rotation.consider', return_value=None) as rotate):
                    self.supervisor.serve(record, self.Stop(1), local_preflight=preflight)
                self.assertEqual(rotate.call_count, expected_rotations)
                observe.assert_called_once()
                start.assert_not_called()
                expected_count = 0 if age_seconds >= 300 else failures
                self.assertEqual(json.loads(fault.read_bytes())['start_failures'], expected_count)

    def test_active_live_child_health_reset_survives_parent_restart(self):
        record = dict(self.record, mode='LIVE')
        fault = self.base/'control/native_supervisor_fault.json'
        n._atomic(fault, dict(run_id=record['run_id'], start_identity_sha256=n._start_identity(self.supervisor.limits, {}),
            start_failures=2, retry_not_before=10**12, start_branch_paused=True))
        (self.base/'state/loaded_runtime.json').write_text(json.dumps({
            'started_at': (datetime.now(timezone.utc)-timedelta(seconds=600)).isoformat().replace('+00:00', 'Z')}))
        with patch.object(n, '_read', side_effect=lambda path, **_: Path(path).read_bytes()), \
             patch.object(self.supervisor, '_inspect', return_value={'ActiveState': 'active'}), \
             patch.object(self.supervisor, 'plan', return_value={}), patch.object(self.supervisor, '_verify_unit') as verify, \
             patch.object(self.supervisor, 'start_or_resume') as start, \
             patch.object(self.supervisor, 'observe_once', return_value={
                 'native_snapshot': {}, 'control': {'reconciliation': 'PASS'}}), \
             patch.object(n, '_atomic', wraps=n._atomic) as write:
            self.supervisor.serve(record, self.Stop(2), local_preflight={})
        start.assert_not_called(); self.assertEqual(verify.call_count, 2)
        self.assertEqual(sum(c.args[0] == fault for c in write.call_args_list), 1)
        self.assertEqual(json.loads(fault.read_bytes())['start_failures'], 0)
        restarted = n.NativeSupervisor(self.consumer, self.supervisor.limits, runner=Mock())
        with patch.object(n, '_read', side_effect=lambda path, **_: Path(path).read_bytes()), \
             patch.object(restarted, '_inspect', return_value=None), \
             patch.object(restarted, 'start_or_resume') as start, \
             patch.object(restarted, 'observe_once', return_value={'native_snapshot': None}):
            restarted.serve(record, self.Stop(1), local_preflight={})
        start.assert_called_once()
        self.assertEqual(json.loads(fault.read_bytes())['start_failures'], 1)

    def test_bootstrap_verifies_real_support_before_project_imports(self):
        source = (HERE.parents[1]/'executor/freqtrade_bootstrap.py').read_text()
        tree = ast.parse(source)
        def ordered(parsed):
            if any(isinstance(n, ast.ImportFrom) and (n.module or '').startswith('executor') for n in parsed.body):
                return False
            main = next(n for n in parsed.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
            calls = {ast.unparse(n.func): n.lineno for n in ast.walk(main) if isinstance(n, ast.Call)}
            bridge = next(n.lineno for n in ast.walk(main) if isinstance(n, ast.ImportFrom)
                and n.module == 'executor.daily_native_bridge')
            return calls['native_support'] < calls['sys.path.insert'] < bridge < calls['install_hooks']
        self.assertTrue(ordered(tree))
        self.assertFalse(ordered(ast.parse('from executor.position_policy import is_dynamic\n'+source)))
        support = self.root/'support'; support.mkdir()
        names = ('executor/__init__.py', 'executor/daily_probe_ctl.py', 'executor/daily_native_intents.py',
                 'executor/daily_native_bridge.py', 'qf_daily_readonly_support.py')
        manifest = {}
        for name in names:
            path = support/name; path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'# trusted synthetic support\n'); path.chmod(0o444)
            manifest[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'native_support')
        def sandbox_path(path):
            if path == '/input/qf_daily_support':
                return support
            return self.root / Path(path).name

        namespace = dict(Path=sandbox_path, hashlib=hashlib, native_control_owner=os.getuid,
                         json=json,LIVE_NET_WORKER_OVERLAY_FILES=n.LIVE_NET_WORKER_OVERLAY_FILES)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), '<real native_support>', 'exec'), namespace)
        binding = {'daily_support_sha256': manifest}
        self.assertEqual(namespace['native_support'](binding), (support, os.getuid()))
        path.chmod(0o600); path.write_bytes(b'# source changed\n')
        with self.assertRaisesRegex(RuntimeError, 'daily_support_source_changed'):
            namespace['native_support'](binding)

    def test_inactive_mask_keeps_observation_and_fee_supply_without_start(self):
        class Stop:
            count = 0
            def is_set(inner): return inner.count >= 3
            def wait(inner, seconds): inner.count += 1
        for mode in ('LIVE', 'DRYRUN'):
            for error in (None, n.ContractError('native_ledger_unavailable')):
                with self.subTest(mode=mode, observation_error=error):
                    provider = Mock()
                    with patch.object(self.supervisor, '_inspect', return_value={
                            'LoadState': 'masked', 'ActiveState': 'inactive', 'MainPID': '0'}), \
                         patch.object(self.supervisor, 'start_or_resume') as start, \
                         patch.object(self.supervisor, 'observe_once', side_effect=error,
                            return_value={'native_snapshot': None}) as observe, \
                         patch('executor.live_account_v1.CommissionProvider', return_value=provider), \
                         patch.object(n, '_atomic') as write:
                        self.supervisor.serve(dict(self.record, mode=mode), Stop(),
                            local_preflight={}, commission_source={'fixture': True})
                    start.assert_not_called()
                    self.assertEqual(observe.call_count, 3)
                    self.assertEqual(provider.tick.call_count, 3)
                    faults = [call.args[1] for call in write.call_args_list
                              if call.args[0].name == 'native_supervisor_fault.json']
                    self.assertTrue(all(f['start_failures'] == 0 for f in faults))

    def test_unmasked_missing_and_masked_active_units_keep_existing_paths(self):
        class Stop:
            count = 0
            def is_set(inner): return inner.count >= 1
            def wait(inner, seconds): inner.count += 1
        for row, expected_start, expected_verify in (
                (None, 1, 0),
                ({'LoadState': 'loaded', 'ActiveState': 'inactive'}, 1, 0),
                ({'LoadState': 'masked', 'ActiveState': 'active'}, 0, 1)):
            with self.subTest(row=row), \
                 patch.object(self.supervisor, '_inspect', return_value=row), \
                 patch.object(self.supervisor, 'start_or_resume') as start, \
                 patch.object(self.supervisor, 'plan', return_value={}), \
                 patch.object(self.supervisor, '_verify_unit') as verify, \
                 patch.object(self.supervisor, 'observe_once', return_value={'native_snapshot': None}), \
                 patch.object(n, '_atomic'):
                self.supervisor.serve(dict(self.record, mode='LIVE'), Stop(), local_preflight={})
            self.assertEqual(start.call_count, expected_start)
            self.assertEqual(verify.call_count, expected_verify)

    def test_known_unbounded_collector_is_explicitly_not_adoptable(self):
        self.assertEqual(n.UNBOUNDED_COLLECTOR_V2, "8aca66ae403a1d891f750a3e66f1731871f5d93b63b17beda26edbdd8d3506e3")


class PreparedReadOnly(unittest.TestCase):
    def test_prepared_input_changes_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            digest = "b" * 64
            prepared = root / digest / "input"
            (prepared / "strategies").mkdir(parents=True)
            (root / "consumer.sqlite3").touch()
            strategy = b"# synthetic strategy\n"
            config = b"{}"
            (prepared / "strategies/strategy.py").write_bytes(strategy)
            (prepared / "config.json").write_bytes(config)
            record = {
                "package_sha256": digest,
                "params_mode": "DEFAULTS",
                "mode": "DRYRUN",
                "freqtrade_version_required": "2026.9",
                "strategy_sha256": hashlib.sha256(strategy).hexdigest(),
                "config_sha256": hashlib.sha256(config).hexdigest(),
            }
            consumer = n._PreparedReadOnly()
            consumer.directory = root
            self.assertEqual(consumer.db, root / "consumer.sqlite3")
            consumer._check_prepared(record)
            (prepared / "config.json").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "prepared_input_changed"):
                consumer._check_prepared(record)

    def test_ledger_path_lookup_does_not_create_the_database(self):
        with tempfile.TemporaryDirectory() as directory:
            consumer = n._PreparedReadOnly()
            consumer.directory = Path(directory) / "missing"
            self.assertEqual(consumer.db, consumer.directory / "consumer.sqlite3")
            self.assertFalse(consumer.db.exists())


class ProcessBirth(unittest.TestCase):
    def host_stat(self, tick):
        return "7 (python) " + " ".join(["S"] + ["0"] * 18 + [str(tick)])

    def test_reused_inner_pid_does_not_adopt_previous_process_receipt(self):
        old = {"pid": 2, "process_start_ticks": 100}
        self.assertFalse(n._same_birth(old, old, self.host_stat(101)))
        self.assertFalse(n._same_birth(old, {"pid": 2, "process_start_ticks": 101}, self.host_stat(101)))
        self.assertTrue(n._same_birth(old, old, self.host_stat(100)))

    def test_missing_malformed_or_boolean_birth_cannot_pass(self):
        for row in ({}, {"process_start_ticks": True}, {"process_start_ticks": "100"}):
            self.assertFalse(n._same_birth(row, row, self.host_stat(100)))
        self.assertFalse(n._same_birth({"process_start_ticks": 100}, {"process_start_ticks": 100}, "invalid"))


if __name__ == "__main__": unittest.main(verbosity=2)
