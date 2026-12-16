"""Private deterministic tests; no systemd/firewall/Root/strategy execution."""
from contextlib import ExitStack, closing, contextmanager, nullcontext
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


class HeartbeatWindow(unittest.TestCase):
    """#1167: check_loaded_process keeps 30 s by default; only the per-cycle observation
    reads with the round limit, and the PID, cgroup and kernel-birth bindings refuse at
    any age."""

    NOW = datetime(2026, 12, 14, 10, 0, 45, tzinfo=timezone.utc)
    RUN = "live-" + "a" * 32
    PID = 424242

    @property
    def ROUND(self):
        return {"max_age_seconds": n.HEARTBEAT_ROUND_MAX_AGE_SECONDS}

    def check(self, age, *, birth=123456, heartbeat_pid=1, **limit):
        with self.worker(age, birth=birth, heartbeat_pid=heartbeat_pid) as (supervisor, record, loaded):
            return supervisor.check_loaded_process(record, loaded, **limit)

    @contextmanager
    def worker(self, age, *, birth=123456, heartbeat_pid=1):
        record = {"run_id": self.RUN, "package_sha256": "b" * 64, "strategy_class": "S",
                  "strategy_sha256": "c" * 64, "params_sha256": "d" * 64, "mode": "LIVE",
                  "freqtrade_version_required": "2026.11"}
        loaded = {key: record[key] for key in
                  ("run_id", "package_sha256", "strategy_class", "strategy_sha256", "params_sha256")}
        loaded.update(freqtrade_version="2026.11", dry_run=False, exchange_credentials_present=True,
                      pid=1, process_start_ticks=123456)
        heartbeat = {"run_id": self.RUN, "pid": heartbeat_pid, "process_start_ticks": 123456,
                     "at": (self.NOW - timedelta(seconds=age)).isoformat().replace("+00:00", "Z")}
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / record["package_sha256"] / "state"
            state.mkdir(parents=True)
            (state / "guardian_heartbeat.json").write_text(json.dumps(heartbeat))
            (state / "loaded_runtime.json").write_text(json.dumps(loaded))
            supervisor = n.NativeSupervisor.__new__(n.NativeSupervisor)
            supervisor.maintenance, supervisor.net_worker = None, None
            supervisor.consumer = types.SimpleNamespace(directory=Path(tmp))
            supervisor.limits = limits(uid=os.getuid(), pids=32, python_entry="SYNTHETIC_PYTHON")
            unit = "/sys/fs/cgroup/pids/system.slice/qf-native-" + self.RUN + ".service/cgroup.procs"
            proc = "/proc/%d/" % self.PID
            text_read, byte_read, readlink = Path.read_text, Path.read_bytes, os.readlink

            def text(path, *args, **kwargs):
                key = str(path)
                if key == unit:
                    return "%d\n" % self.PID
                if key == proc + "status":
                    return ("NSpid:\t%d 1\nUid:\t" % self.PID + " ".join([str(os.getuid())] * 4)
                            + "\nCapEff:\t0\nNoNewPrivs:\t1\n")
                if key == proc + "stat":
                    return "%d (synthetic) " % self.PID + " ".join(["S"] + ["0"] * 18 + [str(birth)])
                return text_read(path, *args, **kwargs)

            def raw(path, *args, **kwargs):
                if str(path) == proc + "cmdline":
                    return b"SYNTHETIC_PYTHON\0-B\0/input/qf_runtime_bootstrap.py\0"
                return byte_read(path, *args, **kwargs)

            def link(path, *args, **kwargs):
                if str(path) == proc + "ns/pid":
                    return "pid:[child]"
                if str(path) == "/proc/1/ns/pid":
                    return "pid:[host]"
                return readlink(path, *args, **kwargs)

            now = self.NOW

            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return now

            with patch.object(n, "datetime", Clock), \
                    patch.object(n, "_read", side_effect=lambda path, *a, **kw: Path(path).read_bytes()), \
                    patch.object(Path, "read_text", text), patch.object(Path, "read_bytes", raw), \
                    patch.object(os, "readlink", link):
                yield supervisor, record, loaded

    def test_limits_are_fixed_at_30_and_90_seconds(self):
        self.assertEqual((n.HEARTBEAT_MAX_AGE_SECONDS, n.HEARTBEAT_ROUND_MAX_AGE_SECONDS), (30, 90))
        self.assertEqual(self.check(30)["pid"], 1)
        self.assertEqual(self.check(90, **self.ROUND)["pid"], 1)
        for age, limit in ((30.001, {}), (58.511, {}), (90.001, self.ROUND), (-1, self.ROUND)):
            with self.subTest(age=age), \
                    self.assertRaisesRegex(n.ContractError, "native_loaded_or_heartbeat_not_fresh_bound"):
                self.check(age, **limit)

    def test_identity_checks_do_not_relax_with_age(self):
        with self.assertRaisesRegex(n.ContractError, "native_actual_bootstrap_process_not_alive"):
            self.check(45, birth=654321, **self.ROUND)
        with self.assertRaisesRegex(n.ContractError, "native_loaded_or_heartbeat_not_fresh_bound"):
            self.check(45, heartbeat_pid=2, **self.ROUND)

    def test_only_the_per_cycle_observation_reads_with_the_round_limit(self):
        tree = ast.parse(Path(n.__file__).read_text())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and getattr(node.func, "attr", None) == "check_loaded_process"]
        widened = [node for node in calls if any(k.arg == "max_age_seconds" for k in node.keywords)]
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(widened), 1)


class HeartbeatRulePin(unittest.TestCase):
    """#1167: one real observe_once on LIVE SIGNED_NET_TARGET_V1 after a PASS gate.

    A heartbeat older than 30 s still turns the run UNVERIFIED exactly as before; while
    the same worker holds and the heartbeat is no older than 90 s, only the rule pin and
    its exit-only scope stay in that gate. Harness adapted from Main's independent
    reproduction (aj1214-1923/head1/carry2.py).
    """

    NOW = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
    PKG = "b" * 64

    def iso(self, seconds_ago):
        return (self.NOW - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")

    def tick(self, age, how="prior", elapsed=2, birth=82, prior_generation=None, mode="LIVE",
             exit_only=None, expires_in=3600, sampled_age=None, extra_rules=(), read_advance=0, prior_age=None,
             prior_update=None):
        LA = importlib.import_module("executor.live_account_v1")
        client = importlib.import_module("executor.account_native_client")
        retirement = importlib.import_module("executor.live_retirement_v1")
        feedback = importlib.import_module("executor.feedback_v1")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        lim = limits()
        revision_body = dict(revision=1, writer_run_id="fixture", writer_package_sha256=self.PKG,
                             rules=[dict(package_sha256="a" * 64, source_at=self.iso(3600),
                                         expires_at=self.iso(-expires_in)), *extra_rules])
        revision_raw = json.dumps(revision_body, sort_keys=True).encode()
        self.REV = hashlib.sha256(revision_raw).hexdigest()
        path = root / self.PKG
        for sub in ("control", "state"):
            (path / sub).mkdir(parents=True)
        rec = dict(run_id="fixture", package_sha256=self.PKG, strategy_class="synthetic", params_sha256="none",
                   strategy_sha256="none", mode=mode, freqtrade_version_required="2026.11",
                   account_gate_scope=dict(source_commit="s"), account_execution_role="ORIGINAL_STRATEGY",
                   daily_support_sha256="d", account_gate_config_sha256="g", pairs=[])
        loaded = dict(rec, account_gate_source_commit="s", dry_run=mode == "DRYRUN",
                      exchange_credentials_present=mode == "LIVE",
                      pid=2, process_start_ticks=82, freqtrade_version="2026.11", live_rule_input_reader_v1=True,
                      live_rule_native_validation_v1=True, live_target_native_permit_v1=True)
        heart = dict(run_id="fixture", at=self.iso(age), process_start_ticks=82, pid=2)
        real_path = Path

        class FakePath:
            def __init__(self, s):
                self.s = s

            def read_text(self):
                if self.s == "/sys/fs/cgroup/pids/system.slice/qf-native-fixture.service/cgroup.procs":
                    return "7"
                if self.s == "/proc/7/status":
                    return "NSpid: 7 2\nUid: 65532 65532 65532 65532\nCapEff: 0\nNoNewPrivs: 1"
                if self.s == "/proc/7/stat":
                    return ProcessBirth().host_stat(birth)
                raise AssertionError(self.s)

            def read_bytes(self):
                assert self.s == "/proc/7/cmdline"
                return lim.python_entry.encode() + b"\0-B\0/input/qf_runtime_bootstrap.py\0"

        order = dict(client_order_id="test01", revision_sha256=self.REV, run_id="fixture",
                     writer_package_sha256=self.PKG, position_quantity="1", pair="TEST/USDT", reduce_only=True,
                     signal_at=self.iso(elapsed), valid_until=self.iso(elapsed - 15))
        prior = dict(observed_at=self.iso(elapsed if prior_age is None else prior_age), valid_until=self.iso(elapsed - 15),
                     live_rule_revision_sha256=self.REV, live_rule_execution="SIGNED_NET_TARGET_V1",
                     reconciliation="PASS", live_target_order=order, new_entries_allowed=True,
                     live_rule_entry_until=self.iso(-300), run_id="fixture", package_sha256=self.PKG)
        if exit_only:
            prior["live_rule_exit_only_packages"] = exit_only
        prior.update(prior_update or {})
        prior.update(prior_generation or {})
        if how == "absent":
            prior.pop("live_target_order")
        gate = path / "control" / "entry_gate.json"
        gate.write_text(json.dumps(prior))

        read_heartbeat = []

        def read(p, owner=None, **kwargs):
            if p.name == "guardian_heartbeat.json":
                read_heartbeat.append(True)  # the clock reaches self.NOW only once the file is read
            if p == gate:
                return gate.read_bytes()
            if p == path / "control" / "rule-revisions" / (self.REV + ".json"):
                return revision_raw
            assert p.parent == path / "state"
            return json.dumps({"guardian_heartbeat.json": heart, "loaded_runtime.json": loaded}[p.name])

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("CREATE TABLE runs(run_id,status,digest);"
                         "CREATE TABLE live_rule_publications(scope,run_id,revision,revision_sha256);"
                         "CREATE TABLE live_rule_net_order_offers(scope,client_id,order_sha256,body,source);")
        db.execute("insert into runs values (?,?,?)", ("fixture", "RUNNING", self.PKG))
        db.execute("insert into live_rule_publications values (?,?,?,?)", ("t", "fixture", 1, self.REV))
        db.execute("insert into live_rule_net_order_offers values (?,?,?,?,?)",
                   ("t", "test01", LA.digest(order), LA.encoded(order), json.dumps({"entry": None})))
        db.commit()
        consumer = types.SimpleNamespace(directory=root, _authoritative=lambda r: r, connect=lambda: db)
        supervisor = n.NativeSupervisor(consumer, lim)
        x = LA.LiveAccountRoot.__new__(LA.LiveAccountRoot)
        x.record, x.consumer, x.clock, x.gate = rec, consumer, (lambda: self.NOW), types.SimpleNamespace(scope="t")
        x.reconciled, x.venue_source_sha256, x.incident = True, "v", None
        x.venue = dict(quantities={"TEST/USDT": "1"}, open_orders=[])
        x.update = lambda *a, **kw: dict(day_halt=False, drawdown_halt=False)
        x.published_rule_control = lambda c: dict(c, live_rule_revision_sha256=self.REV,
                                                  live_rule_entry_until=self.iso(-300))
        x.retain_entry_evidence = lambda *a, **kw: None
        project = Mock(wraps=x.project_rule_net_order)
        x.project_rule_net_order = project

        def stage(s, c, l, **kw):
            if not c.get("live_target_order"):
                return None
            return type(x).stage_rule_net_pricing(x, s, c, l, **kw)

        x.stage_rule_net_pricing = Mock(side_effect=stage)
        verify = Mock(wraps=supervisor.check_loaded_process)
        if sampled_age is not None:
            # The identity check passed, then the one age sample reads this (clock step).
            verify = Mock(side_effect=lambda *a, **kw: dict(heart, at=self.iso(sampled_age)))
        writes = []

        def save(p, v, **kwargs):
            assert p == gate
            writes.append(json.loads(json.dumps(v)))
            real_path(p).write_text(json.dumps(v))

        before_read = self.NOW - timedelta(seconds=read_advance)

        class Tick:
            @staticmethod
            def now(tz=None):
                return self_now if read_heartbeat else before_read

        self_now = self.NOW

        with ExitStack() as stack:
            for obj, key, value in [
                    (n, "_read", read), (n, "_atomic", save), (n, "Path", FakePath), (n, "datetime", Tick),
                    (n.os, "readlink", lambda p: p), (n, "_host_memory", lambda: (2 ** 40, 2 ** 39)),
                    (supervisor, "_inspect", lambda *_: None), (supervisor, "plan", lambda *_: None),
                    (supervisor, "_verify_unit", lambda *_: None), (supervisor, "check_loaded_process", verify),
                    (LA, "LiveAccountRoot", lambda *a, **kw: x), (retirement, "retirement_control", lambda a, b, c, **kw: c),
                    (client, "net_activation_enabled", lambda *a: True), (feedback, "retain_result_snapshot", lambda *a: None)]:
                stack.enter_context(patch.object(obj, key, value))
            result = supervisor.observe_once(
                rec, collector=lambda *a: dict(events=[], snapshot_sha256="t"), quote_source=lambda *a: {},
                controller=lambda *a: dict(snapshot_sha256="t", live_venue=dict(source_sha256="v"),
                                           reconciliation="PASS", new_entries_allowed=True,
                                           observed_at=self.iso(0), valid_until=self.iso(-15)))
        control = result["control"]
        self.assertEqual(control, writes[-1])
        return dict(status=db.execute("select status from runs").fetchone()[0], control=control,
                    kept=control.get("live_target_order") == order,
                    checks=[c.kwargs.get("max_age_seconds", 30) for c in verify.call_args_list],
                    staged=x.stage_rule_net_pricing.call_count, record=rec)

    WITHDRAWN = ("live_target_order", "live_target_entry", "live_rule_entry_until")

    def assert_unverified(self, r, reason="native_loaded_or_heartbeat_not_fresh_bound"):
        control = r["control"]
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertEqual((control["reconciliation"], control["new_entries_allowed"], control["reason"]),
                         ("UNKNOWN_OR_FAILED", False, reason))
        for key in self.WITHDRAWN:
            self.assertNotIn(key, control)

    def test_slow_round_stays_unverified_but_keeps_the_rule_pin(self):
        client = importlib.import_module("executor.account_native_client")
        for age in (30.000001, 31, 44.798, 58.511, 90):
            with self.subTest(age=age):
                r = self.tick(age)
                self.assert_unverified(r)
                self.assertEqual(r["control"]["live_rule_revision_sha256"], self.REV)
                self.assertNotIn("live_rule_exit_only_packages", r["control"])
                self.assertEqual(r["staged"], 0)
                # The worker's own control check accepts this gate, so it can read the rules.
                self.assertIsNone(client.check_entry_control(r["record"], r["control"], now=self.NOW))

    def assert_pin_withdrawn(self, r, reason="native_loaded_or_heartbeat_not_fresh_bound"):
        self.assert_unverified(r, reason)
        self.assertNotIn("live_rule_revision_sha256", r["control"])
        self.assertNotIn("live_rule_exit_only_packages", r["control"])

    def test_stalled_or_replaced_worker_withdraws_the_pin_as_before(self):
        for age, birth, reason in ((90.001, 82, "native_loaded_or_heartbeat_not_fresh_bound"),
                                   (600, 82, "native_loaded_or_heartbeat_not_fresh_bound"),
                                   (45, 83, "native_actual_bootstrap_process_not_alive")):
            with self.subTest(age=age, birth=birth):
                self.assert_pin_withdrawn(self.tick(age, birth=birth), reason)

    def test_age_is_measured_after_the_heartbeat_file_is_read(self):
        # Codex round 7: the check starts at 29.999 s and reads the same file at 30.001 s.
        r = self.tick(30.001, read_advance=0.002)
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertNotEqual(r["control"]["reconciliation"], "PASS")
        # And the reverse: a heartbeat published just before the file is read is fresh, not future.
        r = self.tick(0, read_advance=0.001)
        self.assertEqual((r["status"], r["control"]["reconciliation"]), ("RUNNING", "PASS"))
        for age in (-1, -0.001, 90.001):
            with self.subTest(age=age):
                self.assert_pin_withdrawn(self.tick(age))

    def test_a_gap_in_the_gate_chain_withdraws_the_pin(self):
        # Codex round 6: the last gate is 240 s old, so its exit scope may predate an expiry.
        for prior_age in (21, 240):
            with self.subTest(prior_age=prior_age):
                self.assert_pin_withdrawn(self.tick(45, prior_age=prior_age))
        self.assertEqual(self.tick(45, prior_age=20)["control"]["live_rule_revision_sha256"], self.REV)

    def test_scope_time_bounds_back_to_back_slow_rounds(self):
        # Codex round 7: chained slow rounds must not outlive the Root's last scope computation.
        r = self.tick(45)
        self.assertEqual(r["control"]["live_rule_scope_observed_at"], self.iso(2))  # the PASS gate's time
        unverified = {"reconciliation": "UNKNOWN_OR_FAILED"}
        for age, kept in ((104, True), (105, True), (105.001, False), (300, False)):
            with self.subTest(scope_age=age):
                r = self.tick(45, prior_update=dict(unverified, live_rule_scope_observed_at=self.iso(age)))
                if kept:
                    self.assertEqual(r["control"]["live_rule_revision_sha256"], self.REV)
                    self.assertEqual(r["control"]["live_rule_scope_observed_at"], self.iso(age))
                    # Codex round 9: the gate keeps its own 15 s life; a scope that could not cover
                    # it within 120 s of its computation is withdrawn instead.
                    self.assertEqual(r["control"]["valid_until"], self.iso(-15))
                else:
                    self.assert_pin_withdrawn(r)
                    self.assertNotIn("live_rule_scope_observed_at", r["control"])
        self.assert_pin_withdrawn(self.tick(45, prior_update=unverified))  # no recorded scope time

    def test_prior_gate_of_another_generation_never_lends_its_pin(self):
        for change in ({"run_id": "live-" + "9" * 32}, {"package_sha256": "9" * 64}, {"run_id": None}):
            with self.subTest(change=change):
                self.assert_pin_withdrawn(self.tick(45, prior_generation=change))

    def test_only_live_gates_without_exit_scope_or_nearby_expiry_keep_the_pin(self):
        for options in ({"mode": "DRYRUN"}, {"exit_only": ["e" * 64]},
                        {"extra_rules": (dict(package_sha256="3" * 64, source_at="2026-12-13T08:00:00Z",
                                              expires_at="2026-12-14T09:59:30Z"),)},
                        {"expires_in": 30}, {"expires_in": 60}, {"expires_in": -1}, {"expires_in": -120}):
            with self.subTest(options=options):
                self.assert_pin_withdrawn(self.tick(45, **options))
        for expires_in in (61, -121, -3600):
            with self.subTest(expires_in=expires_in):
                self.assertEqual(self.tick(45, expires_in=expires_in)["control"]["live_rule_revision_sha256"], self.REV)

    EXPIRED = (dict(package_sha256="1" * 64, source_at="2026-12-13T08:00:00Z", expires_at="2026-12-14T08:00:00Z"),
               dict(package_sha256="2" * 64, source_at="2026-12-13T09:00:00Z", expires_at="2026-12-14T09:00:00Z"))

    def test_hub_like_nonempty_exit_scope_is_kept_while_still_valid(self):
        # Main 21:00 JST read: 16 rules, 7 already expired and exit-only, none expiring near now.
        scope = ["1" * 64, "2" * 64]
        r = self.tick(45, exit_only=scope, extra_rules=self.EXPIRED)
        self.assert_unverified(r)
        self.assertEqual(r["control"]["live_rule_revision_sha256"], self.REV)
        self.assertEqual(r["control"]["live_rule_exit_only_packages"], scope)
        r = self.tick(45, exit_only=["1" * 64], extra_rules=self.EXPIRED)  # a carried exit already lapsed
        self.assertEqual(r["control"]["live_rule_exit_only_packages"], ["1" * 64])

    def test_exit_scope_the_worker_would_refuse_is_never_kept(self):
        for scope in (["2" * 64, "1" * 64], ["1" * 64, "1" * 64], ["a" * 64], ["9" * 64], "1" * 64):
            with self.subTest(scope=scope):
                self.assert_pin_withdrawn(self.tick(45, exit_only=scope, extra_rules=self.EXPIRED))

    def test_fresh_heartbeat_keeps_the_original_pass_path(self):
        r = self.tick(30)
        self.assertEqual(r["status"], "RUNNING")
        self.assertEqual(r["control"]["reconciliation"], "PASS")
        self.assertTrue(r["kept"])
        self.assertEqual(r["staged"], 1)

    def test_late_root_writes_recheck_after_their_slow_steps(self):
        source = Path(importlib.import_module("executor.live_account_v1").__file__).read_text()
        prepare = source[source.index("    def prepare_rule_net_targets"):source.index("    def _rule_limit_quote")]
        insert = prepare.index("connection.execute('INSERT INTO live_rule_net_targets VALUES")
        reconcile = prepare.index("self._reconcile_rule_decision(", insert)
        self.assertLess(reconcile, prepare.index("self._endorsed_target_deadline(", reconcile))
        stage = source[source.index("    def stage_rule_net_pricing"):source.index("    def verify_rule_net_pricing")]
        retained = stage.index("self._retain_rule_limit_originals(originals)")
        clock = stage.index("if self.clock() >= deadline:", retained)
        endorsed = stage.index("self.require_decision_endorsed(loaded, plan, connection, deadline=deadline)", clock)
        self.assertLess(endorsed, stage.index("INSERT INTO live_rule_pricing_requests", endorsed))
        supervisor = Path(n.__file__).read_text()
        publish = supervisor.index("_atomic(base/'control'/'live_rule_pricing.json'")
        self.assertIn("account_adapter.require_decision_endorsed(loaded, pricing)", supervisor[publish - 300:publish])
        self.assertIn("before_replace=still_current", supervisor[publish:publish + 200])
        self.assertIn("before_replace=", supervisor[publish:publish + 200])
        verify = source[source.index("    def verify_rule_net_pricing"):source.index("    def retain_rule_net_order")]
        self.assertLess(verify.index("self.require_decision_endorsed(loaded, request, connection, priced=(disposition, pin))"),
                        verify.index("INSERT OR IGNORE INTO live_rule_pricing_results"))
        retain = source[source.index("    def retain_rule_net_order"):]
        self.assertLess(retain.index("self.require_decision_endorsed(timed_loaded, plan, connection, deadline=utc(offer['valid_until']),\n"
                                     "                                               priced=('READY', endorsed_quantity or quantity_pin))"),
                        retain.index("INSERT INTO live_rule_net_order_offers VALUES"))
        # #1331: a first publication goes through the attempt ledger with the current generation's lot.
        first = supervisor[supervisor.index("if projected.get('live_target_order') == proposal['order']:"):
                           supervisor.index("_atomic(gate,projected,before_replace=first_publication)")]
        self.assertIn("first_publication = account_adapter.first_net_order_publication(", first)
        self.assertIn("result.get('endorsed_quantity_sha256', result['quantity_sha256'])", first)
        ledger = source[source.index("    def first_net_order_publication"):source.index("    def _net_offer_undelivered")]
        self.assertLess(ledger.index("INSERT INTO live_rule_net_order_publish_attempts"),
                        ledger.index("self.require_decision_endorsed("))
        self.assertLess(ledger.index("self.require_decision_endorsed("),
                        ledger.index("INSERT INTO live_rule_net_order_publish_refusals"))


class RootEndorsedTargetDeadline(unittest.TestCase):
    """#1167 / Codex round 6: a new net target commits only if the latest same-generation
    heartbeat still endorses the decision; its validity follows that heartbeat."""

    NOW = datetime(2026, 12, 14, 10, 0, 55, tzinfo=timezone.utc)

    def iso(self, seconds_ago):
        return (self.NOW - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")

    def deadline(self, *, heartbeat_age=0.5, now_shift=0, **latest_changes):
        LA = importlib.import_module("executor.live_account_v1")
        client = importlib.import_module("executor.account_native_client")
        status = {"state": "SIGNALS_EVALUATED", "boundary": "2026-12-14T10:00:00Z", "decision_sha256": "d" * 64,
                  "native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "v" * 64}}
        latest = dict(status, native_validation=dict(status["native_validation"]))
        for key, value in latest_changes.items():
            if key == "validation":
                latest["native_validation"]["validation_sha256"] = value
            elif key == "validation_state":
                latest["native_validation"]["state"] = value
            else:
                latest[key] = value
        ticks = latest.pop("ticks", 82)
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp).resolve()
            client.atomic(state / "guardian_heartbeat.json",
                          {"run_id": "fixture", "process_start_ticks": ticks, "at": self.iso(heartbeat_age),
                           "live_rule_inputs": {"revision_sha256": "c" * 64, "decision": latest}})
            root = LA.LiveAccountRoot.__new__(LA.LiveAccountRoot)
            root.uid, root.clock = os.getuid(), lambda: self.NOW + timedelta(seconds=now_shift)
            control = {"valid_until": self.iso(-10)}
            decision = {"valid_until": "2026-12-14T10:01:00Z"}
            source = {"observed_at": self.iso(1)}
            loaded = {"run_id": "fixture", "process_start_ticks": 82}
            return root._endorsed_target_deadline(state, loaded, "c" * 64, control, decision, status, source)

    def test_a_renewed_endorsing_heartbeat_extends_validity(self):
        # The first heartbeat (+35.1) alone would end validity at +55.1; the renewed one does not.
        self.assertEqual(self.deadline(), self.NOW + timedelta(seconds=5))

    def test_a_heartbeat_that_no_longer_endorses_the_decision_rolls_back(self):
        for change in ({"state": "SIGNALS_UNAVAILABLE"}, {"decision_sha256": "e" * 64},
                       {"boundary": "2026-12-14T11:00:00Z"}, {"validation": "w" * 64}, {"ticks": 83},
                       {"validation_state": "NATIVE_VALIDATION_UNAVAILABLE"}):  # Codex round 10: same digest
            with self.subTest(change=change), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_decision_changed"):
                self.deadline(**change)

    def test_past_the_recomputed_deadline_rolls_back(self):
        for shift, age in ((5, 0.5), (0, 21)):
            with self.subTest(shift=shift, age=age), \
                    self.assertRaisesRegex(n.ContractError, "live_net_original_account_basis_changed"):
                self.deadline(now_shift=shift, heartbeat_age=age)


class RootPricingEndorsement(unittest.TestCase):
    """#1167 / Codex rounds 7-8: an ordinary decision's request, result, offer or publication
    needs the latest same-generation heartbeat to still endorse it at that point."""

    NOW = datetime(2026, 12, 14, 10, 0, 56, tzinfo=timezone.utc)

    def require(self, plan_changes=None, *, heartbeat_age=1, now_shift=0, netted=False, amounts=None,
                envelopes=None, archived_pairs=None, receipt_pairs=None, deadline_in=None, during_compare=None,
                priced=None, **latest_changes):
        LA = importlib.import_module("executor.live_account_v1")
        client = importlib.import_module("executor.account_native_client")
        nt = importlib.import_module("executor.live_net_targets")
        revision = {"revision": 1, "rules": [], "validation_weights": {"method": nt.NET_VALIDATION_ENVELOPE if netted else "x"}}
        raw = json.dumps(revision, sort_keys=True).encode()
        pin = hashlib.sha256(raw).hexdigest()
        latest = {"state": "SIGNALS_EVALUATED", "boundary": "2026-12-14T10:00:00Z", "decision_sha256": "d" * 64,
                  "native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "v" * 64}}
        ticks = latest_changes.pop("ticks", 82)
        latest.update(latest_changes)
        plan = {"run_id": "fixture", "revision_sha256": pin, "decision_sha256": "d" * 64,
                "boundary": "2026-12-14T10:00:00Z", "validation_basis_sha256": "v" * 64,
                "targets_sha256": "t" * 64, "valid_until": "2026-12-14T10:01:00Z"}
        plan.update(plan_changes or {})
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for sub in ("state", "control/rule-revisions"):
                (base / sub).mkdir(parents=True)
            at = (self.NOW - timedelta(seconds=heartbeat_age)).isoformat().replace("+00:00", "Z")
            client.atomic(base / "state" / "guardian_heartbeat.json",
                          {"run_id": "fixture", "process_start_ticks": ticks, "at": at,
                           "live_rule_inputs": {"revision_sha256": pin, "decision": latest}})
            client.atomic(base / "state" / "live_rule_decision.json", {"decision_sha256": "d" * 64})
            (base / "control" / "rule-revisions" / (pin + ".json")).write_bytes(raw)
            db = sqlite3.connect(base / "gate.sqlite")
            db.execute("CREATE TABLE live_rule_net_targets(scope,run_id,boundary,revision,targets_sha256,body)")
            db.execute("INSERT INTO live_rule_net_targets VALUES ('t','fixture','b',1,?,?)",
                       ("t" * 64, json.dumps({"validation_envelopes": envelopes or {"ETH": "0.010"}})))
            db.execute("CREATE TABLE live_rule_validation_inputs(scope,run_id,validation_sha256,body)")
            db.execute("INSERT INTO live_rule_validation_inputs VALUES ('t','fixture',?,?)",
                       ("v" * 64, json.dumps({"pairs": archived_pairs or {"ETH": {"amount": "0.010"}}})))
            db.commit()
            root = LA.LiveAccountRoot.__new__(LA.LiveAccountRoot)
            root.base, root.uid, root.owner = base, os.getuid(), os.getuid()
            root.clock = lambda: self.NOW + timedelta(seconds=now_shift)
            root.gate = types.SimpleNamespace(scope="t")
            root.consumer = types.SimpleNamespace(connect=lambda: sqlite3.connect(base / "gate.sqlite"))
            receipt = json.dumps({"pairs": receipt_pairs or {"ETH": {"amount": "0.010"}}}).encode()

            def validation(*a):
                if during_compare is not None:  # the worker writes a new heartbeat during the slow read
                    client.atomic(base / "state" / "guardian_heartbeat.json",
                                  {"run_id": "fixture", "process_start_ticks": 82, "at": at,
                                   "live_rule_inputs": {"revision_sha256": pin, "decision": dict(latest, **during_compare)}})
                return "w" * 64, receipt, amounts if amounts is not None else {"ETH": "0.010"}

            root._native_rule_validation = validation
            try:
                deadline = None if deadline_in is None else self.NOW + timedelta(seconds=deadline_in)
                extra = {} if priced is None else {"priced": priced}
                return root.require_decision_endorsed({"run_id": "fixture", "process_start_ticks": 82}, plan,
                                                      deadline=deadline, **extra)
            finally:
                db.close()

    def test_endorsing_heartbeat_allows_the_write(self):
        self.assertIsNone(self.require())

    def test_invalidated_or_stale_decision_refuses_the_write(self):
        for options in ({"state": "SIGNALS_UNAVAILABLE"}, {"state": "INPUTS_UNAVAILABLE"},
                        {"decision_sha256": "e" * 64}, {"boundary": "2026-12-14T11:00:00Z"}, {"ticks": 83},
                        {"heartbeat_age": 20.001}, {"heartbeat_age": -0.001}, {"now_shift": 4}):
            with self.subTest(options=options), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_decision_changed"):
                self.require(**options)

    def test_a_renewed_validation_receipt_must_validate_the_stored_target_the_same_way(self):
        renewed = {"native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "w" * 64}}
        self.assertIsNone(self.require(**renewed))                     # same amounts, new receipt digest
        self.assertIsNone(self.require(netted=True, **renewed))        # netted: archived pairs equal
        for options in ({"amounts": {"ETH": "0.020"}},                  # Codex round 8: 0.010 -> 0.020
                        {"netted": True, "receipt_pairs": {"ETH": {"amount": "0.020"}}}):
            with self.subTest(options=options), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_validation_changed"):
                self.require(**options, **renewed)

    def test_the_heartbeat_is_reread_after_the_slow_comparison(self):
        renewed = {"native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "w" * 64}}
        # Codex round 9: the worker withdraws, or renews again, while the receipt is compared.
        for change in ({"state": "SIGNALS_UNAVAILABLE"},
                       {"native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "x" * 64}}):
            with self.subTest(change=change), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_decision_changed"):
                self.require(during_compare=change, **renewed)
        self.assertIsNone(self.require(during_compare={}, **renewed))  # same renewed receipt still endorsed

    def test_validation_state_and_the_writes_own_deadline_are_checked(self):
        # Codex round 9: same digest but UNAVAILABLE; a quote or offer that expires before the decision.
        for options in ({"native_validation": {"state": "NATIVE_VALIDATION_UNAVAILABLE", "validation_sha256": "v" * 64}},
                        {"deadline_in": 0}, {"deadline_in": -1}):
            with self.subTest(options=options), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_decision_changed"):
                self.require(**options)
        self.assertIsNone(self.require(deadline_in=0.001))

    def test_independent_timed_exit_keeps_its_own_rules(self):
        self.assertIsNone(self.require(plan_changes={"timed_exit": {"pair": "ETH"}}, state="SIGNALS_UNAVAILABLE"))


class RootQuantityEndorsement(unittest.TestCase):
    """#1331 / Codex #1167 rounds 10-11: the Worker re-prices the published request every round,
    so a result, offer or first publication needs its latest receipt for that exact lot."""

    NOW = RootPricingEndorsement.NOW
    require = RootPricingEndorsement.require
    LOT = {"state": "READY", "quantity_sha256": "q" * 64}

    def test_the_same_lot_still_reported_allows_the_write(self):
        self.assertIsNone(self.require(native_target_pricing=self.LOT, priced=("READY", "q" * 64)))
        held = {"state": "ABOVE_MAXIMUM", "quantity_sha256": "m" * 64}  # a refusal is stored as reported
        self.assertIsNone(self.require(native_target_pricing=held, priced=("ABOVE_MAXIMUM", "m" * 64)))
        self.assertIsNone(self.require(native_target_pricing=held))      # no lot named: decision rules only

    def test_a_repriced_or_missing_lot_refuses_the_write(self):
        for receipt in ({"state": "ABOVE_MAXIMUM", "quantity_sha256": "q" * 64},   # Codex round 11 example 2
                        {"state": "READY", "quantity_sha256": "r" * 64},
                        {"state": "NATIVE_TARGET_PRICING_UNAVAILABLE"}, None):
            changes = {} if receipt is None else {"native_target_pricing": receipt}
            with self.subTest(receipt=receipt), \
                    self.assertRaisesRegex(n.ContractError, "live_net_worker_quantity_changed"):
                self.require(priced=("READY", "q" * 64), **changes)

    def test_the_lot_is_read_from_the_last_heartbeat_after_slow_reads(self):
        renewed = {"native_validation": {"state": "NATIVE_VALIDATION_RETAINED", "validation_sha256": "w" * 64}}
        with self.assertRaisesRegex(n.ContractError, "live_net_worker_quantity_changed"):
            self.require(native_target_pricing=self.LOT, priced=("READY", "q" * 64),
                         during_compare={"native_target_pricing": {"state": "ABOVE_MAXIMUM", "quantity_sha256": "e" * 64}},
                         **renewed)


class NetOfferDeliveryEvidence(unittest.TestCase):
    """#1331 / Codex r1: an expired offer is priced again only with positive evidence that no copy
    of its client ID can have left Root: created by this Root process, every publication attempt
    refused before its file replace, and no account intent or fill. Anything else is reconciled."""

    NOW = RootPricingEndorsement.NOW

    def root(self, tmp, *, tables=("attempts", "refusals", "intents", "fills"), receipt="READY"):
        LA = importlib.import_module("executor.live_account_v1")
        client = importlib.import_module("executor.account_native_client")
        base = Path(tmp).resolve()
        path = base / "gate.sqlite"
        db = sqlite3.connect(path)
        create = dict(zip(("attempts", "refusals"), LA._NET_ORDER_PUBLICATION_TABLES))
        for name in ("attempts", "refusals"):
            if name in tables:
                db.execute(create[name])
        if "intents" in tables:
            db.execute("CREATE TABLE account_gate_intents (scope, client_order_id, state)")
        if "fills" in tables:
            db.execute("CREATE TABLE live_rule_entry_fills (scope, run_id, client_id)")
        db.commit()
        db.close()

        @contextmanager
        def tx():
            c = sqlite3.connect(path, isolation_level=None)
            try:
                c.execute("BEGIN IMMEDIATE")
                yield c
                c.commit()
            finally:
                c.close()

        (base / "state").mkdir()
        latest = {"state": "SIGNALS_EVALUATED", "boundary": "2026-12-14T10:00:00Z", "decision_sha256": "d" * 64,
                  "native_target_pricing": {"state": receipt, "quantity_sha256": "q" * 64}}
        client.atomic(base / "state" / "guardian_heartbeat.json",
                      {"run_id": "fixture", "process_start_ticks": 82, "at": "2026-12-14T10:00:55Z",
                       "live_rule_inputs": {"revision_sha256": "r" * 64, "decision": latest}})
        root = LA.LiveAccountRoot.__new__(LA.LiveAccountRoot)
        root.base, root.uid, root.owner = base, os.getuid(), os.getuid()
        root.gate = types.SimpleNamespace(scope="t", tx=tx)
        root.clock = lambda: self.NOW
        return root, path, LA

    PLAN = {"run_id": "fixture", "revision_sha256": "r" * 64, "decision_sha256": "d" * 64,
            "boundary": "2026-12-14T10:00:00Z", "valid_until": "2026-12-14T10:01:00Z"}
    ORDER = {"client_order_id": "qf-client", "amount": "1", "valid_until": "2026-12-14T10:00:59Z"}
    LOADED = {"run_id": "fixture", "process_start_ticks": 82}

    def source(self, LA, publisher=None):
        return json.dumps({"pricing_sha256": "p" * 64, "quantity_sha256": "q" * 64,
                           "delivery_ledger": LA._NET_OFFER_PUBLISHER if publisher is None else publisher})

    def undelivered(self, root, path, source):
        with closing(sqlite3.connect(path)) as c:
            return root._net_offer_undelivered(c, "qf-client", source)

    def publish(self, root, gate, plan=None):
        atomic = importlib.import_module("executor.freqtrade_supervisor")._atomic
        atomic(gate, {"live_target_order": self.ORDER},
               before_replace=root.first_net_order_publication(self.LOADED, plan or self.PLAN, self.ORDER, "q" * 64))

    def rows(self, path):
        with closing(sqlite3.connect(path)) as c:
            return (c.execute("SELECT attempt,scope,client_id,order_sha256 FROM live_rule_net_order_publish_attempts").fetchall(),
                    c.execute("SELECT attempt,scope,client_id,reason FROM live_rule_net_order_publish_refusals").fetchall())

    def test_only_this_process_offers_without_any_trace_are_undelivered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, path, LA = self.root(tmp)
            self.assertIs(self.undelivered(root, path, self.source(LA)), True)
            for publisher in (True, "0" * 32):   # an earlier flag, or another Root process / version (F-2)
                with self.subTest(publisher=publisher):
                    self.assertIs(self.undelivered(root, path, self.source(LA, publisher)), False)
            legacy = json.dumps({"pricing_sha256": "p" * 64, "quantity_sha256": "q" * 64})
            self.assertIs(self.undelivered(root, path, legacy), False)
        for missing in ("attempts", "refusals", "intents"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                root, path, LA = self.root(tmp, tables={"attempts", "refusals", "intents", "fills"} - {missing})
                self.assertIs(self.undelivered(root, path, self.source(LA)), False)

    def test_any_unrefused_attempt_intent_or_fill_keeps_the_client_id_held(self):
        for table, row in (("live_rule_net_order_publish_attempts (scope,client_id,order_sha256,recorded_at)",
                            ("t", "qf-client", "o" * 64, "2026-12-14T10:00:30Z")),
                           ("account_gate_intents", ("t", "qf-client", "EXPIRED")),
                           ("live_rule_entry_fills", ("t", "fixture", "qf-client"))):
            with self.subTest(table=table), tempfile.TemporaryDirectory() as tmp:
                root, path, LA = self.root(tmp)
                with closing(sqlite3.connect(path)) as c:
                    c.execute("INSERT INTO %s VALUES (%s)" % (table, ",".join("?" * len(row))), row)
                    c.commit()
                self.assertIs(self.undelivered(root, path, self.source(LA)), False)
                with closing(sqlite3.connect(path)) as c:
                    c.execute("UPDATE %s SET scope='other'" % table.split(" ")[0])
                    c.commit()
                self.assertIs(self.undelivered(root, path, self.source(LA)), True)   # another scope's row

    def test_a_refusal_before_the_replace_is_recorded_per_attempt(self):
        """F-1: a publication refused before its file replace leaves the gate untouched and the
        offer undelivered; a later attempt that reaches the replace makes it possibly delivered."""
        with tempfile.TemporaryDirectory() as tmp:
            root, path, LA = self.root(tmp, tables=("intents",), receipt="ABOVE_MAXIMUM")
            gate = Path(tmp) / "entry_gate.json"
            with self.assertRaisesRegex(n.ContractError, "live_net_worker_quantity_changed"):
                self.publish(root, gate)
            self.assertFalse(gate.exists())
            attempts, refusals = self.rows(path)
            self.assertEqual([row[1:] for row in attempts],
                             [("t", "qf-client", importlib.import_module("executor.account_gate_v1").digest(self.ORDER))])
            self.assertEqual(refusals, [(attempts[0][0], "t", "qf-client", "live_net_worker_quantity_changed")])
            self.assertIs(self.undelivered(root, path, self.source(LA)), True)
            with self.assertRaisesRegex(n.ContractError, "live_net_worker_quantity_changed"):
                self.publish(root, gate)                                    # a second refused attempt
            self.assertIs(self.undelivered(root, path, self.source(LA)), True)
            heartbeat = json.loads((root.base / "state" / "guardian_heartbeat.json").read_text())
            heartbeat["live_rule_inputs"]["decision"]["native_target_pricing"]["state"] = "READY"
            importlib.import_module("executor.account_native_client").atomic(
                root.base / "state" / "guardian_heartbeat.json", heartbeat)
            self.publish(root, gate)
            self.assertEqual(json.loads(gate.read_text()), {"live_target_order": self.ORDER})
            attempts, refusals = self.rows(path)
            self.assertEqual((len(attempts), len(refusals)), (3, 2))
            self.assertIs(self.undelivered(root, path, self.source(LA)), False)

    def test_a_slow_attempt_commit_past_the_deadline_is_refused_before_the_replace(self):
        """Codex #1331 r2 F-4: writing the attempt can take seconds and cross the order deadline.
        An ordinary decision and an independent timed exit (which skips the heartbeat endorsement)
        both keep the gate untouched, refuse that attempt and stay safely retryable."""
        timed = dict(self.PLAN, timed_exit={"kind": "fixture"})
        for plan, reason in ((self.PLAN, "live_net_worker_decision_changed"),
                             (timed, "live_net_offer_expired_before_publication")):
            with self.subTest(timed="timed_exit" in plan), tempfile.TemporaryDirectory() as tmp:
                root, path, LA = self.root(tmp, tables=("intents",))
                moment = [self.NOW]
                root.clock = lambda: moment[0]
                tx = root.gate.tx

                @contextmanager
                def slow_tx():
                    with tx() as c:
                        yield c
                    moment[0] += timedelta(seconds=3.75)     # BEGIN IMMEDIATE wait and FULL sync

                root.gate = types.SimpleNamespace(scope="t", tx=slow_tx)
                gate = Path(tmp) / "entry_gate.json"
                with self.assertRaisesRegex(n.ContractError, "^" + reason + "$"):
                    self.publish(root, gate, plan)
                self.assertFalse(gate.exists())
                attempts, refusals = self.rows(path)
                self.assertEqual([(row[0], row[3]) for row in refusals], [(attempts[0][0], reason)])
                self.assertEqual(len(attempts), 1)
                self.assertIs(self.undelivered(root, path, self.source(LA)), True)
        with tempfile.TemporaryDirectory() as tmp:                    # a timed exit still in time publishes
            root, path, LA = self.root(tmp, tables=("intents",))
            gate = Path(tmp) / "entry_gate.json"
            self.publish(root, gate, timed)
            self.assertTrue(gate.exists())
            self.assertIs(self.undelivered(root, path, self.source(LA)), False)

    def test_an_attempt_whose_replace_fails_stays_possibly_delivered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, path, LA = self.root(tmp, tables=("intents",))
            with patch("os.replace", side_effect=OSError("replace failed")), self.assertRaises(OSError):
                self.publish(root, Path(tmp) / "entry_gate.json")
            attempts, refusals = self.rows(path)
            self.assertEqual((len(attempts), refusals), (1, []))
            self.assertIs(self.undelivered(root, path, self.source(LA)), False)


class AtomicBeforeReplace(unittest.TestCase):
    def test_a_failed_last_check_leaves_nothing_visible(self):
        from executor.freqtrade_supervisor import _atomic
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "live_rule_pricing.json"
            with self.assertRaisesRegex(n.ContractError, "live_net_pricing_expired"):
                _atomic(path, {"request": 1}, before_replace=lambda: n._need(False, "live_net_pricing_expired"))
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), [])
            _atomic(path, {"request": 2}, before_replace=lambda: None)
            self.assertEqual(json.loads(path.read_bytes()), {"request": 2})


class WorkerReadsRetainedPin(unittest.TestCase):
    """#1167: the worker reads rule inputs from the slow-round UNVERIFIED gate, not without the pin."""

    def read(self, control):
        bootstrap = importlib.import_module("executor.freqtrade_bootstrap")
        client = importlib.import_module("executor.account_native_client")
        revision = {"revision": 7, "rules": []}
        sources = [{"package_sha256": "a" * 64}]
        account = types.SimpleNamespace(guard=types.SimpleNamespace(control="/control/entry_gate.json"), owner=0,
                                        iter_live_rule_payloads=lambda connection: (revision, [(sources[0], None)]))
        ordinary = types.SimpleNamespace(account=account, tx=lambda: nullcontext("connection"))
        with patch.object(client, "read_fixed", return_value=dict(control, live_rule_revision_sha256=client.h(revision))
                          if control.get("live_rule_revision_sha256") else control):
            return bootstrap.observe_live_rule_inputs(ordinary)

    def test_retained_pin_gives_verified_inputs_and_missing_pin_gives_none(self):
        gate = {"reconciliation": "UNKNOWN_OR_FAILED", "new_entries_allowed": False,
                "reason": "native_loaded_or_heartbeat_not_fresh_bound"}
        receipt = self.read(dict(gate, live_rule_revision_sha256="c" * 64))
        self.assertEqual((receipt["state"], receipt["revision"], receipt["eligible_count"]), ("VERIFIED_INPUTS", 7, 1))
        self.assertIsNone(self.read(gate))


if __name__ == "__main__": unittest.main(verbosity=2)
