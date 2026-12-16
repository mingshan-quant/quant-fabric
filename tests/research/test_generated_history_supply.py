from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

# Producer modules import moved Core modules by bare name (flat on the node).
REPO = Path(__file__).resolve().parents[1]
CORE_PATHS = [str(REPO / "core" / "producer"), str(REPO / "core" / "runner")]
sys.path[:0] = CORE_PATHS
from producer import generated_history_supply as supply
from producer import freqai_historical_run as history, freqai_research as research


@contextmanager
def offline_network(interfaces=("lo",), addresses=("127.0.0.1",)):
    """Give the real offline check a deterministic interface list and resolver."""
    import socket
    check = research._joint_once_loopback

    def verify():
        network = SimpleNamespace(iterdir=lambda: [Path(name) for name in interfaces])
        records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 8080)) for ip in addresses]
        with patch.object(research, "Path", return_value=network) as path, \
                patch.object(socket, "getaddrinfo", return_value=records) as resolve:
            check()
            path.assert_called_once_with("/sys/class/net")
            resolve.assert_called_once_with("qf-public-egress", 8080, type=socket.SOCK_STREAM)

    with patch.object(research, "_joint_once_loopback", side_effect=verify) as checked:
        yield
        checked.assert_called()


class OfflineNetworkFixture(unittest.TestCase):
    def test_extra_interface_or_nonlocal_alias_is_rejected(self):
        original = research._joint_once_loopback
        for facts in ({"interfaces": ("lo", "eth0")}, {"addresses": ("127.0.0.1", "192.0.2.1")}):
            with self.subTest(facts=facts), offline_network(**facts):
                with self.assertRaisesRegex(ValueError, "joint_once_loopback_only"):
                    research._joint_once_loopback()
            self.assertIs(research._joint_once_loopback, original)


class FinePublicationControl(unittest.TestCase):
    def test_sender_transfers_optional_fee_evidence_to_original_receiver(self):
        from qf.runtime.mini import native_history_host
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();guest=root/'guest';guest.mkdir();(guest/'state').mkdir();(guest/'freeze').mkdir()
            book=root/'book';book.mkdir();(book/'futures').mkdir()
            binding=b'{"binding":"synthetic"}';host=b'{"host":"synthetic"}';packet=b'{}'
            receipt=json.dumps({'attempt_start':{'fee_binding_sha256':sha256(binding).hexdigest(),
                                'fee_host_state_sha256':sha256(host).hexdigest()}}).encode()
            for name,data in (('PACKET.json',packet),('RECEIPT.json',receipt),('FEE_BINDING.json',binding),('FEE_HOST_STATE.json',host)):
                (book/name).write_bytes(data)
            packet_pin,receipt_pin=sha256(packet).hexdigest(),sha256(receipt).hexdigest()
            monitor=object.__new__(native_history_host.Monitor);monitor.parent={'Id':'a'*64}
            def call(args,*,input,timeout):
                reply=supply.receive_coarse_panel(guest,BytesIO(input),args[-2],args[-1])
                return SimpleNamespace(returncode=0,stdout=json.dumps(reply).encode())
            monitor.call=call
            with patch.dict(os.environ,QF_LOCAL_RESEARCH_ONLY='1'),patch.object(history,'_host_mode',return_value=True), \
                 patch.object(history,'coarse_panel_inputs',return_value={'data_files':{}}):
                result=monitor.publish_coarse_panel(book,{'files':0,'fee_evidence_files':2,
                    'packet_sha256':packet_pin,'receipt_sha256':receipt_pin})
            self.assertEqual(result['state'],'FINE_COARSE_BOOK_DELIVERED')
            stored=guest/'freeze/coarse-books'/packet_pin
            self.assertEqual((stored/'FEE_BINDING.json').read_bytes(),binding)
            self.assertEqual((stored/'FEE_HOST_STATE.json').read_bytes(),host)

    def test_fee_evidence_delivery_requires_both_receipt_pins(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();(root/'state').mkdir();(root/'freeze').mkdir()
            binding=b'{"binding":"synthetic"}';host=b'{"host":"synthetic"}'
            packet=b'{}';receipt=json.dumps({'attempt_start':{'fee_binding_sha256':sha256(binding).hexdigest(),
                      'fee_host_state_sha256':sha256(host).hexdigest()}}).encode()
            def payload(files):
                stream=BytesIO()
                with tarfile.open(fileobj=stream,mode='w:') as archive:
                    for name,data in files.items():
                        member=tarfile.TarInfo(name);member.size=len(data);archive.addfile(member,BytesIO(data))
                return BytesIO(stream.getvalue())
            base={'PACKET.json':packet,'RECEIPT.json':receipt,'FEE_BINDING.json':binding,'FEE_HOST_STATE.json':host}
            with patch.dict(os.environ,QF_LOCAL_RESEARCH_ONLY='1'),patch.object(history,'_host_mode',return_value=True), \
                 patch.object(history,'coarse_panel_inputs',return_value={'data_files':{}}):
                missing=dict(base);del missing['FEE_HOST_STATE.json']
                corrupt=dict(base);corrupt['FEE_BINDING.json']=binding+b' '
                for files in (missing,corrupt):
                    with self.assertRaisesRegex(ValueError,'coarse_panel_fee_evidence_changed'):
                        supply.receive_coarse_panel(root,payload(files),sha256(packet).hexdigest(),sha256(receipt).hexdigest())
                result=supply.receive_coarse_panel(root,payload(base),sha256(packet).hexdigest(),sha256(receipt).hexdigest())
                self.assertEqual(result['state'],'FINE_COARSE_BOOK_DELIVERED')
    def test_development_delivery_requires_explicit_resident_scope(self):
        scope = "DEVELOPMENT_FINE_ONLY"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / 'state').mkdir()
            (root / 'freeze').mkdir()
            originals = {'PACKET.json': json.dumps({'selection_scope': scope}).encode(),
                         'RECEIPT.json': b'{"receipt":1}'}
            payload = BytesIO()
            with tarfile.open(fileobj=payload, mode='w:') as archive:
                for name, data in originals.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(data)
                    archive.addfile(member, BytesIO(data))
            packet, receipt = (sha256(data).hexdigest() for data in originals.values())
            with patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY='1'), patch.object(
                    history, '_host_mode', return_value=True), patch.object(
                    history, 'coarse_panel_inputs', return_value={'data_files': {}}):
                with self.assertRaisesRegex(ValueError, 'coarse_panel_delivery_selection_scope'):
                    supply.receive_coarse_panel(root, BytesIO(payload.getvalue()), packet, receipt)
                self.assertFalse((root / supply.REQUEST).exists())
                delivered = supply.receive_coarse_panel(
                    root, BytesIO(payload.getvalue()), packet, receipt, selection_scope=scope)
                self.assertEqual(delivered['selection_scope'], scope)
                self.assertTrue((root / supply.REQUEST).is_file())

    def test_contention_and_pause_keep_the_same_book_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            state = root / 'state'
            state.mkdir()
            (root / 'freeze').mkdir()
            originals = {'PACKET.json': b'{}', 'RECEIPT.json': b'{"receipt":1}'}
            payload = BytesIO()
            with tarfile.open(fileobj=payload, mode='w:') as archive:
                for name, data in originals.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(data)
                    archive.addfile(member, BytesIO(data))
            packet, receipt = (sha256(data).hexdigest() for data in originals.values())

            def receive():
                return supply.receive_coarse_panel(root, BytesIO(payload.getvalue()), packet, receipt)

            with patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY='1'), patch.object(
                    history, '_host_mode', return_value=True), patch.object(
                    history, 'coarse_panel_inputs', return_value={'data_files': {}}):
                for name in ('.core-research.lock', '.core-snapshot-gate.lock'):
                    with supply.core.lock(state / name):
                        self.assertEqual(receive(), dict(state='WAIT_FINE_PUBLICATION_CONTROL', packet_sha256=packet,
                                                         retry_cause='LOCK_BUSY'))
                control = state / 'research_control.json'
                control.write_text('{"schema_version":1,"pause_new":true,"pause_upload":false}')
                self.assertEqual(receive(), dict(state='WAIT_FINE_PUBLICATION_CONTROL', packet_sha256=packet))
                self.assertFalse((root / supply.REQUEST).exists())
                self.assertFalse((root / 'freeze/coarse-books' / packet).exists())
                control.write_text('{"schema_version":1,"pause_new":false,"pause_upload":false}')
                delivered = receive()
                self.assertEqual(delivered, dict(state='FINE_COARSE_BOOK_DELIVERED',
                    packet_sha256=packet, receipt_sha256=receipt, members=2))
                self.assertEqual(receive(), delivered)
                self.assertEqual(list((root / 'freeze/coarse-books').iterdir()),
                                 [root / 'freeze/coarse-books' / packet])

    def test_development_reuses_only_complete_terminal_execution_alias(self):
        scope = "DEVELOPMENT_FINE_ONLY"
        payload_name = "futures/BTC_USDT_USDT-1h-futures.json"
        originals = {
            "PACKET.json": json.dumps({"selection_scope": scope}).encode(),
            "RECEIPT.json": b'{"receipt":1}',
            payload_name: b"[]",
        }
        packet, receipt = (sha256(originals[name]).hexdigest() for name in ("PACKET.json", "RECEIPT.json"))
        data = {payload_name.removeprefix("futures/"): {"sha256": sha256(b"[]").hexdigest(), "bytes": 2}}
        names = {"coarse-panel-single", "coarse-panel-double"}
        terminal = {
            name: {"latest": {"record_id": name + "-record", "result": {"state": state}}}
            for name, state in (("coarse-panel-single", "FAILED"), ("coarse-panel-double", "DECIDED"))
        }

        def payload(files):
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode="w:") as archive:
                for name, raw in files.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(raw)
                    archive.addfile(member, BytesIO(raw))
            stream.seek(0)
            return stream

        for scenario in ("terminal", "empty_terminal", "running", "unregistered", "invalid_bytes", "available"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                for name in ("state", "freeze", "records"):
                    (root / name).mkdir()
                journal = root / "records/qfthin_research.jsonl"
                journal.write_bytes(b"original journal")
                pointer = root / supply.REQUEST
                current = b'{"coarse_panel":{"existing":"active"}}'
                if scenario != "empty_terminal":
                    pointer.write_bytes(current)
                files = originals
                if scenario == "invalid_bytes":
                    files = dict(files, **{payload_name: b"{}"})
                rows = dict(terminal)
                if scenario in ("running", "available"):
                    rows["coarse-panel-double"] = {"latest": {"result": {"state": "RUNNING"}}}
                with patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="1"), patch.object(
                        history, "_host_mode", return_value=True), patch.object(
                        history, "coarse_panel_inputs", return_value={"data_files": data}), patch.object(
                        supply, "_coarse_panel_settled", return_value=scenario == "available"), patch.object(
                        supply, "_coarse_panel_recipes", return_value=dict.fromkeys(names)), patch.object(
                        research, "_offline_records", return_value=(rows, {})) as read_records:
                    if scenario == "unregistered":
                        read_records.side_effect = ValueError("offline_experiment_not_registered")
                    if scenario == "invalid_bytes":
                        with self.assertRaisesRegex(ValueError, "coarse_panel_delivery_data_pin"):
                            supply.receive_coarse_panel(root, payload(files), packet, receipt, selection_scope=scope)
                        read_records.assert_not_called()
                    else:
                        result = supply.receive_coarse_panel(root, payload(files), packet, receipt, selection_scope=scope)
                        read_records.assert_called_once_with(root, names, selection_only=True)
                        if scenario in ("terminal", "empty_terminal"):
                            self.assertEqual(result["reused_terminal_records"], {
                                name: entry["latest"]["record_id"] for name, entry in terminal.items()})
                            self.assertEqual(
                                supply.receive_coarse_panel(root, payload(files), packet, receipt, selection_scope=scope),
                                result,
                            )
                        elif scenario in ("running", "unregistered"):
                            self.assertEqual(result["state"], "WAIT_EXISTING_FINE_CAMPAIGN")
                        else:
                            self.assertEqual(result["state"], "FINE_COARSE_BOOK_DELIVERED")
                            self.assertNotIn("reused_terminal_records", result)
                stored = root / "freeze/coarse-books" / packet
                if scenario in ("terminal", "empty_terminal", "available"):
                    for name, raw in originals.items():
                        self.assertEqual((stored / name).read_bytes(), raw)
                else:
                    self.assertFalse(stored.exists())
                if scenario == "empty_terminal":
                    self.assertFalse(pointer.exists())
                elif scenario == "available":
                    self.assertEqual(json.loads(pointer.read_bytes())["coarse_panel"]["packet"]["sha256"], packet)
                else:
                    self.assertEqual(pointer.read_bytes(), current)
                self.assertEqual(journal.read_bytes(), b"original journal")


class ArchiveEvaluatorBinding(unittest.TestCase):
    def test_new_archive_rebinds_every_evaluator_leaf(self):
        names = ("core/producer/supply_core.py", "producer/freqai_historical_run.py",
                 "producer/freqai_research.py", "producer/research_funding_clock.py")
        original = {name: dict(bytes=3, sha256="a" * 64) for name in names}
        files = {name.removeprefix("core/"): dict(git_path=name, bytes=4, sha256="b" * 64)
                 for name in names}
        template = {"source_files": original}
        with patch.object(Path, "is_file", return_value=True), patch.object(
                supply.node_runtime_v1, "_local_source_contract", return_value={"files": files}):
            supply._bind_archive_evaluator_sources(template)
        self.assertEqual(template["source_files"], {name: dict(bytes=4, sha256="b" * 64) for name in names})
        self.assertTrue(all(pin["sha256"] == "a" * 64 for pin in original.values()))

    def test_unbound_evaluator_leaf_rejects_without_partial_rebind(self):
        original = {"producer/freqai_historical_run.py": dict(bytes=3, sha256="a" * 64)}
        template = {"source_files": original}
        files = {"producer/freqai_historical_run.py": dict(
            git_path="producer/unrelated.py", bytes=4, sha256="b" * 64)}
        with patch.object(Path, "is_file", return_value=True), patch.object(
                supply.node_runtime_v1, "_local_source_contract", return_value={"files": files}):
            with self.assertRaisesRegex(ValueError, "coarse_archive_evaluator_source"):
                supply._bind_archive_evaluator_sources(template)
        self.assertIs(template["source_files"], original)


class CoarseAttemptResources(unittest.TestCase):
    """Real immutable files and lifecycle; the SDK arithmetic is a fixture."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / 'state').mkdir()
        self.name = 'cb1_' + 'a' * 64
        self.base = self.root / 'records' / self.name
        self.trials = ['rg1_' + value * 64 for value in ('b', 'c')]
        self.plan = dict(cursor=dict(scope='d' * 64, scanned=2),
                         members={trial: {} for trial in self.trials}, rejected=[], minimum_trades=2)
        ready = supply._coarse_seal(self.root, self.base / 'READY.json', self.plan)
        self.origin = research.append_trial(self.root, self.name, dict(kind=supply.COARSE_KIND,
            state='READY', ready=ready, scope='d' * 64, scanned=2, members=self.trials))
        self.journal = self.root / 'records/qfthin_research.jsonl'
        for target, name, replacement in (
            (history, '_build', lambda root, trial, spec, **kw: dict(
                request={'trial': trial}, cache=None, cache_port=0)),
            (supply, '_configured_member', lambda request: (request['trial'], {}, 'one-group')),
        ):
            mocked = patch.object(target, name, side_effect=replacement)
            mocked.start()
            self.addCleanup(mocked.stop)
        server = patch.object(supply.public_market_proxy_v1, 'Server')
        server.start()
        self.addCleanup(server.stop)

    @staticmethod
    def evaluation(requests, *, emit, **kwargs):
        # A little actual process CPU lets recovery prove it retains the first
        # attempt instead of replacing it with summary-only timing.
        began = time.process_time()
        while time.process_time() - began < .01:
            pass
        for request in requests:
            trial = request['trial']
            emit(trial, dict(candidate=trial, state='REJECT', trades=[], costs={'net_usdt': '0'}))

    def run_block(self, evaluator=None):
        with patch.object(supply, '_evaluate_block', side_effect=evaluator or self.evaluation):
            return supply._coarse_result(self.root, self.origin, self.base, self.plan)

    def result(self):
        return next(row['result'] for row in supply._coarse_scan(self.root)
                    if row['result']['state'] == 'RESULT')

    def test_closed_attempt_is_pinned_and_repeated_result_does_not_charge_again(self):
        final = self.run_block()
        usage = self.result()['resource_usage']
        self.assertEqual((usage['closed_attempts'], usage['unclosed_attempts']), (1, 0))
        self.assertEqual(usage['coverage'], 'RECORDED_ATTEMPTS_CLOSED')
        self.assertEqual(usage['scope'], 'CURRENT_PROCESS_ALL_THREADS_COARSE_ATTEMPT')
        self.assertTrue(usage['includes_concurrent_preparation'])
        self.assertEqual(usage['work_unit_cost_status'], 'UNKNOWN')
        self.assertIsNone(usage['work_unit_cpu_seconds'])
        self.assertFalse(usage['ranking_eligible'])
        self.assertGreater(usage['observed_process_cpu_seconds'], .009)
        start = supply._read(self.root, usage['attempts'][0]['start'])
        end = supply._read(self.root, usage['attempts'][0]['end'])
        self.assertEqual(start['registration_record_id'], self.origin['record_id'])
        self.assertEqual(end['start'], usage['attempts'][0]['start'])
        self.assertEqual(end['outcome'], 'COMPLETE')
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(self.run_block(lambda *a, **kw: self.fail('already decided')), final)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)

    def test_result_append_recovery_retains_cost_and_immutable_member_evidence(self):
        original = research.append_trial

        def lost_append(root, name, value, **kwargs):
            if value['state'] == 'RESULT':
                raise OSError('RESULT append interrupted')
            return original(root, name, value, **kwargs)

        with patch.object(research, 'append_trial', side_effect=lost_append):
            with self.assertRaisesRegex(OSError, 'RESULT append interrupted'):
                self.run_block()
        members = {p: p.read_bytes() for p in (self.base / 'members').iterdir()}
        summary = (self.base / 'RESULT.json').read_bytes()
        first = self.base / 'resource_attempts/000001.end.json'
        self.assertTrue(first.is_file())
        first_bytes = first.read_bytes()
        first_cpu = json.loads(first_bytes)['process_cpu_seconds']
        self.run_block(lambda *a, **kw: self.fail('durable members must not rerun'))
        usage = self.result()['resource_usage']
        self.assertEqual((usage['closed_attempts'], usage['unclosed_attempts']), (2, 0))
        self.assertGreaterEqual(usage['observed_process_cpu_seconds'], first_cpu)
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertEqual((self.base / 'RESULT.json').read_bytes(), summary)
        self.assertEqual({p: p.read_bytes() for p in members}, members)

    def test_dead_process_leaves_an_open_attempt_and_resumes_only_missing_members(self):
        script = '''
import json, os, sys
from pathlib import Path
from unittest.mock import patch
from producer import generated_history_supply as s
from producer import freqai_historical_run as h
root=Path(sys.argv[1]); origin=json.loads(sys.argv[2]); base,plan=s._coarse_plan(root,origin)
def evaluate(requests, *, emit, **kwargs):
    trial=requests[0]['trial']
    emit(trial,dict(candidate=trial,state='REJECT',trades=[],costs={'net_usdt':'0'}))
    os._exit(23)
with patch.object(h,'_build',side_effect=lambda root,trial,spec,**kw:dict(request={'trial':trial},cache=None,cache_port=0)), patch.object(s,'_configured_member',side_effect=lambda r:(r['trial'],{},'one-group')), patch.object(s.public_market_proxy_v1,'Server'), patch.object(s,'_evaluate_block',side_effect=evaluate):
    s._coarse_result(root,origin,base,plan)
'''
        child = subprocess.run([sys.executable, '-B', '-c', script, str(self.root), json.dumps(self.origin)],
                               capture_output=True, text=True, timeout=30,
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO), *CORE_PATHS])))
        self.assertEqual(child.returncode, 23, child.stderr)
        first_member = (self.base / 'members' / (self.trials[0] + '.json')).read_bytes()
        seen = []

        def resume(requests, **kwargs):
            seen.extend(request['trial'] for request in requests)
            self.evaluation(requests, **kwargs)

        self.run_block(resume)
        usage = self.result()['resource_usage']
        self.assertEqual(seen, self.trials[1:])
        self.assertEqual((usage['closed_attempts'], usage['unclosed_attempts']), (1, 1))
        self.assertEqual(usage['coverage'], 'GAPS')
        self.assertIn('UNFINISHED_ATTEMPT', usage['gaps'])
        self.assertIsNone(usage['attempts'][0]['end'])
        self.assertIsNone(usage['work_unit_cpu_seconds'])
        self.assertEqual((self.base / 'members' / (self.trials[0] + '.json')).read_bytes(), first_member)

    def test_legacy_running_members_do_not_become_complete_cost_on_summary_recovery(self):
        research.append_trial(self.root, self.name, dict(kind=supply.COARSE_KIND, state='RUNNING',
            registration_record_id=self.origin['record_id']), correction_of=self.origin['record_id'])
        for trial in self.trials:
            value = dict(candidate=trial, state='REJECT', trades=[], costs={'net_usdt': '0'})
            supply._coarse_seal(self.root, self.base / 'members' / (trial + '.json'), dict(
                registration_record_id=self.origin['record_id'], value=value, sha256=supply.core.digest(value)))
        self.run_block(lambda *a, **kw: self.fail('legacy members must not rerun'))
        usage = self.result()['resource_usage']
        self.assertEqual(usage['coverage'], 'GAPS')
        self.assertIn('PRIOR_WORK_UNOBSERVED', usage['gaps'])
        self.assertEqual(usage['work_unit_cost_status'], 'UNKNOWN')

    def test_fixed_failure_keeps_the_attempt_endpoint(self):
        def evaluate(*args, **kwargs):
            raise supply._CoarseFrozenFailure('fixed-input')
        final = self.run_block(evaluate)
        self.assertEqual(final['result']['state'], 'FAILED')
        usage = final['result']['resource_usage']
        end = supply._read(self.root, usage['attempts'][0]['end'])
        self.assertEqual(end['outcome'], 'FIXED_FAILURE')

    def test_uncertain_exception_records_resources_without_ending_the_trial(self):
        with self.assertRaisesRegex(InterruptedError, 'uncertain I/O'):
            self.run_block(lambda *a, **kw: (_ for _ in ()).throw(InterruptedError('uncertain I/O')))
        self.assertEqual(supply._coarse_latest(self.root, self.origin)['result']['state'], 'RUNNING')
        end = json.loads((self.base / 'resource_attempts/000001.end.json').read_bytes())
        self.assertEqual(end['outcome'], 'INTERRUPTED')
        self.run_block()
        self.assertEqual(self.result()['resource_usage']['closed_attempts'], 2)

    def test_resource_endpoint_write_failure_preserves_original_recovery(self):
        seal = supply._coarse_seal

        def no_endpoint(root, path, value):
            if str(path).endswith('.end.json'):
                raise OSError('resource endpoint unavailable')
            return seal(root, path, value)

        with patch.object(supply, '_coarse_seal', side_effect=no_endpoint):
            with self.assertRaisesRegex(OSError, 'resource endpoint unavailable'):
                self.run_block()
        self.assertEqual(supply._coarse_latest(self.root, self.origin)['result']['state'], 'RUNNING')
        self.run_block(lambda *a, **kw: self.fail('completed members must not rerun'))
        self.assertEqual(self.result()['resource_usage']['coverage'], 'GAPS')

    def test_resource_directory_cannot_redirect_writes_outside_the_original_root(self):
        with tempfile.TemporaryDirectory() as outside:
            (self.base / 'resource_attempts').symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'continuing_path|continuing_symlink'):
                self.run_block(lambda *a, **kw: self.fail('unsafe resource path'))
            self.assertEqual(list(Path(outside).iterdir()), [])
        self.assertEqual(supply._coarse_latest(self.root, self.origin)['result']['state'], 'RUNNING')


class NativeGeneratedSupply(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "state").mkdir()
        data = self.root / "market"
        (data / "futures").mkdir(parents=True)
        pins = {}
        for suffix in ("1h-futures", "1h-mark", "1h-funding_rate"):
            market = data/"futures"/f"BTC_USDT_USDT-{suffix}.json.gz"
            market.write_bytes(suffix.encode())
            pins[market.name] = dict(bytes=market.stat().st_size, sha256=sha256(market.read_bytes()).hexdigest())
        source_root = Path(history.__file__).resolve().parents[1]
        names = set(history.SOURCES) - {"producer/freqai_historical_strategy.py",
            "producer/freqai_multi_target_strategy.py", "producer/freqai/QFMultiTargetRegressor.py"} | {
            "producer/historical_return_strategy.py", "producer/research_funding_clock.py"}
        sources = {name: dict(bytes=(source_root/name).stat().st_size,
                              sha256=sha256((source_root/name).read_bytes()).hexdigest()) for name in names}
        funding_path = "public-funding/BTCUSDT/1790812800000.json"
        funding_page = self.pin(data/funding_path, [dict(symbol="BTCUSDT", fundingTime=1790812800000,
                                                       fundingRate="0.0001", markPrice="65000")])
        funding = self.pin(data/"MANIFEST.json", {"download_receipt":{"funding_completion":{
            "BTC_USDT_USDT-1h-funding_rate.json": dict(verified_original_events=True, rows=1,
                pages=[dict(funding_page, path=funding_path, rows=1)])}}})
        cache = self.root/"public"
        metadata = self.pin(cache/"exchangeInfo.json", {"symbols":[]})
        plan_id = "2"*64
        ledger = self.pin(cache/"ledger.json", dict(schema_version=1, plan_id=plan_id,
            max_new_bytes=2_000_000_000, charged_new_bytes=metadata["bytes"],
            cache={k:metadata[k] for k in ("sha256","bytes")}))
        freeze = self.pin(cache/"FREEZE.json", dict(plan_id=plan_id, metadata_sha256=metadata["sha256"],
                                                   endpoint=supply.public_market_proxy_v1.ENDPOINT))
        identity = dict(strategy=history.RETURN_STRATEGY, pair="BTC/USDT:USDT", timeframe="1h",
                        timerange="20261001-20261015", fee_per_side=.0015, capital=2500, stake_amount=100,
                        public_metadata_sha256=metadata["sha256"], data_sha256={name: pin["sha256"] for name,pin in pins.items()},
                        raw_funding_manifest_sha256=funding["sha256"])
        template = self.pin(self.root / "template.json", dict(
            schema="QF_NATIVE_RULE_HISTORY_V1", recipe_identity=identity,
            source_files=sources, raw_funding_manifest=funding,
            datadir=str(data), data_files=pins, warmup_bars=8, base_config={},
            public_cache_dir=str(cache), public_freeze=freeze["path"],
            public_ledger_sha256=ledger["sha256"], public_freeze_sha256=freeze["sha256"]))
        spec = supply.generator.example_spec()
        spec["decision_delay"] = "1h"
        spec["split"]["windows"][0]["role"] = "development"
        spec["families"][0]["parameter_grid"]["lookback"] = ["6h"]
        spec["data_snapshot"]["sha256"] = history._generated_digest(identity["data_sha256"])
        spec["evaluator"]["sha256"] = history._generated_digest(dict(
            sources=sources, capital=2500, stake_amount=100, public_metadata_sha256=metadata["sha256"],
            raw_funding_manifest=funding["sha256"],
            fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST"))
        universe = dict(schema="pit_universe/v1", source_kind="historical_events",
                        coverage="complete", events=[dict(symbol="BTCUSDT",
                        exchange="binance_usdm", market="perpetual", quote="USDT",
                        effective_at="2026-09-01T00:00:00Z", known_at="2026-09-01T00:00:00Z",
                        eligible=True)])
        self.request = dict(campaign=self.pin(self.root/"campaign.json", spec),
                            universe=self.pin(self.root/"universe.json", universe),
                            templates={"BTCUSDT": template})
        self.pin(self.root/supply.REQUEST, self.request)
        guard = patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="1", QF_NATIVE_TEST_OFFLINE_ONCE="1")
        guard.start()
        self.addCleanup(guard.stop)
        coverage = patch.object(history, "_trend_history_coverage", return_value=None)
        coverage.start()
        self.addCleanup(coverage.stop)
        cfg = patch.object(supply.node_runtime_v1, "local_backtest_config", return_value={})
        cfg.start()
        self.addCleanup(cfg.stop)

    def pin(self, path, content):
        raw = supply.core.canonical(content) + b"\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())

    def test_external_near_high_reaches_existing_native_ready_and_bound_settings(self):
        campaign = supply._read(self.root, self.request['campaign'])
        campaign['families'] = [dict(family_id='distance_to_week_high_continuation',
            source_ref='https://wp.ffu.vse.cz/pdfs/wps/2023/01/03.pdf',
            expression=dict(op='gte', args=[dict(op='safe_div', args=[
                dict(op='field', name='close'),
                dict(op='rolling_max', duration='6h', args=[dict(op='field', name='high')])]),
                dict(op='const', type='ratio', value=.95)]), parameter_grid={}, baseline='flat')]
        self.request['campaign'] = self.pin(self.root / 'near-high-campaign.json', campaign)
        self.pin(self.root / supply.REQUEST, self.request)
        # This fixture checks source/plan registration, not a host network namespace.
        with patch.object(research, '_joint_once_loopback'):
            origin = supply.refill(self.root)
        self.assertEqual(origin['result']['state'], 'READY')
        spec = origin['result']['spec']
        self.assertEqual(spec['hypothesis'], 'distance_to_week_high_continuation')
        plan = supply._read(self.root, spec['inputs']['plan'])
        candidate = supply._read(self.root, plan['generated_candidate'])
        self.assertEqual(candidate['expression']['args'][0]['args'][1]['args'][0]['name'], 'high')
        settings, costs = history._generated_return(plan, origin['experiment_id'])
        self.assertEqual(settings, dict(lookback_hours=6, hold_hours=6, threshold=.95,
                         signal_kind='near_high_ratio', end='2026-10-15T00:00:00Z'))
        self.assertEqual(costs['commission_bps'], '14')
        self.assertEqual(costs['slippage_bps'], '1')

    def test_external_volume_shape_reaches_original_ready_and_cost_binding(self):
        campaign = supply._read(self.root, self.request['campaign'])
        campaign['families'] = [dict(family_id='abnormal_volume_attention_adaptation',
            source_ref='https://sites.duke.edu/sgervais/research/gervais-kaniel-mingelgrin-2001/',
            expression=dict(op='gt', args=[dict(op='safe_div', args=[
                dict(op='field', name='volume'),
                dict(op='rolling_mean', duration='6h', args=[dict(op='field', name='volume')])]),
                dict(op='const', type='ratio', value=2)]), parameter_grid={}, baseline='flat')]
        self.request['campaign'] = self.pin(self.root / 'volume-campaign.json', campaign)
        self.pin(self.root / supply.REQUEST, self.request)
        # This uses the actual generator and original immutable registration
        # path; synthetic data pins do not claim market or host execution.
        with patch.object(research, '_joint_once_loopback'):
            origin = supply.refill(self.root)
        self.assertEqual(origin['result']['state'], 'READY')
        spec = origin['result']['spec']
        self.assertEqual(spec['hypothesis'], 'abnormal_volume_attention_adaptation')
        plan = supply._read(self.root, spec['inputs']['plan'])
        candidate = supply._read(self.root, plan['generated_candidate'])
        self.assertEqual(candidate['source_ref'], campaign['families'][0]['source_ref'])
        self.assertEqual(candidate['expression']['args'][0]['args'][0]['name'], 'volume')
        settings, costs = history._generated_return(plan, origin['experiment_id'])
        self.assertEqual(settings, dict(lookback_hours=6, hold_hours=6, threshold=2,
                         signal_kind='volume_mean_ratio', end='2026-10-15T00:00:00Z'))
        self.assertEqual(costs['commission_bps'], '14')
        self.assertEqual(costs['slippage_bps'], '1')
        self.assertEqual(costs['funding'], 'actual_signed')
        # A different frozen threshold cannot borrow this trial or its plan.
        changed = json.loads(json.dumps(candidate))
        changed['expression']['args'][1]['value'] = 3
        bad = dict(plan, generated_candidate=self.pin(self.root / 'changed-volume.json', changed))
        with self.assertRaisesRegex(ValueError, 'historical_return_trial_binding'):
            history._generated_return(bad, origin['experiment_id'])

    def test_native_candidate_original_retains_merged_source_attribution(self):
        from copy import deepcopy
        campaign = supply._read(self.root, self.request['campaign'])
        first = campaign['families'][0]
        first.update(family_id='a_external_source', source_ref='https://example.test/primary-a')
        other = deepcopy(first)
        other.update(family_id='z_independent_source', source_ref='https://example.test/primary-z')
        campaign['families'] = [other, first]
        self.request['campaign'] = self.pin(self.root / 'merged-source-campaign.json', campaign)
        self.pin(self.root / supply.REQUEST, self.request)
        with patch.object(research, '_joint_once_loopback'):
            origin = supply.refill(self.root)
        self.assertEqual(origin['result']['state'], 'READY')
        plan = supply._read(self.root, origin['result']['spec']['inputs']['plan'])
        original = supply._read(self.root, plan['generated_candidate'])
        self.assertEqual(original['family_id'], first['family_id'])
        self.assertEqual(original['source_ref'], first['source_ref'])
        self.assertEqual(original['family_provenance'], [
            {'family_id': entry['family_id'], 'source_ref': entry['source_ref']} for entry in (first, other)])
        settings, _ = history._generated_return(plan, origin['experiment_id'])
        self.assertEqual(settings, dict(lookback_hours=6, hold_hours=6, threshold=0,
                                       end='2026-10-15T00:00:00Z'))

    def test_freezing_full_window_preserves_membership_for_the_native_reader(self):
        with patch.object(research, '_joint_once_loopback'):
            origin = supply.refill(self.root)
        plan = supply._read(self.root, origin['result']['spec']['inputs']['plan'])
        candidate = supply._read(self.root, plan['generated_candidate'])
        self.assertTrue(candidate['dependency_membership_intervals'])
        settings, _ = history._generated_return(plan, origin['experiment_id'])
        self.assertNotIn('entry_windows_ms', settings)

    def test_native_reader_rejects_missing_membership_even_with_fresh_file_pin(self):
        universe = supply._read(self.root, self.request['universe'])
        cutoff = "2026-10-10T08:30:00Z"
        universe['events'].append(dict(universe['events'][0], eligible=False,
                                      known_at="2026-10-09T00:00:00Z", effective_at=cutoff))
        self.request['universe'] = self.pin(self.root/'cutoff-universe.json', universe)
        self.pin(self.root/supply.REQUEST, self.request)
        with patch.object(research, '_joint_once_loopback'):
            origin = supply.refill(self.root)
        plan = supply._read(self.root, origin['result']['spec']['inputs']['plan'])
        trial = origin['experiment_id']
        settings, _ = history._generated_return(plan, trial)
        self.assertEqual(settings['entry_windows_ms'][0][1], supply._screen_milliseconds(cutoff))
        candidate = supply._read(self.root, plan['generated_candidate'])
        candidate.pop('dependency_membership_intervals')
        plan['generated_candidate'] = self.pin(self.root/'omitted-membership.json', candidate)
        plan['recipe_identity']['return_settings'].pop('entry_windows_ms')
        with self.assertRaisesRegex(ValueError, 'historical_return_entry_membership_missing'):
            history._generated_return(plan, trial)

    def automatic_fixture(self, *, survivors=1, starts=("01", "02")):
        """One declaration; data profiles are frozen inputs, not successor jobs."""
        from copy import deepcopy
        campaign = supply._read(self.root, self.request["campaign"])
        campaign["selection"].update(minimum_trades=2, maximum_survivors=survivors)
        campaign["families"][0]["parameter_grid"]["threshold"] = [.01, .02]
        campaign["families"][0]["expression"]["args"][1]["value"] = {"param": "threshold"}
        common = self.pin(self.root / "automatic-campaign.json", campaign)
        profiles = []
        for index, day in enumerate(starts):
            profile = {key: deepcopy(campaign[key]) for key in ("data_snapshot", "evaluator", "split", "source_cutoff")}
            profile["split"]["windows"][0]["start"] = f"2026-10-{day}T00:00:00Z"
            plan = supply._read(self.root, self.request["templates"]["BTCUSDT"])
            plan["recipe_identity"]["timerange"] = f"202610{day}-20261015"
            profile.update(universe=self.request["universe"], templates={"BTCUSDT": self.pin(
                self.root / f"automatic-template-{index}.json", plan)})
            profiles.append(profile)
        pin = self.pin(self.root / "automatic-space.json", dict(schema=supply.AUTOMATIC_SPACE,
            campaign=common, profiles=profiles,
            profile_limits=[survivors // len(profiles) + int(i < survivors % len(profiles)) for i in range(len(profiles))],
            coarse={"block_size": 2}, selection_order=supply.STREAM_SELECTION))
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        return pin

    def asset_profile(self, base_profile, metal):
        from copy import deepcopy
        symbol, pair = metal + "USDT", metal + "/USDT:USDT"
        data = self.root / ("market-" + metal)
        profile = deepcopy(base_profile)
        plan = supply._read(self.root, next(iter(base_profile["templates"].values())))
        identity = plan["recipe_identity"]
        files = {}
        for suffix in ("1h-futures", "1h-mark", "1h-funding_rate"):
            name = f"{metal}_USDT_USDT-{suffix}.json.gz"
            target = data / "futures" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(suffix.encode())  # Frozen fixture bytes; market reading is patched in setUp.
            files[name] = dict(bytes=target.stat().st_size, sha256=sha256(target.read_bytes()).hexdigest())
        page_path = f"public-funding/{symbol}/1790812800000.json"
        page = self.pin(data / page_path, [dict(symbol=symbol, fundingTime=1790812800000,
            fundingRate="0.0001", markPrice="100")])
        funding = self.pin(data / "MANIFEST.json", {"download_receipt": {"funding_completion": {
            f"{metal}_USDT_USDT-1h-funding_rate.json": dict(verified_original_events=True, rows=1,
                pages=[dict(page, path=page_path, rows=1)])}}})
        identity.update(pair=pair, data_sha256={name: item["sha256"] for name, item in files.items()},
                        raw_funding_manifest_sha256=funding["sha256"])
        plan.update(datadir=str(data), data_files=files, raw_funding_manifest=funding)
        profile["data_snapshot"]["sha256"] = history._generated_digest(identity["data_sha256"])
        profile["evaluator"]["sha256"] = history._generated_digest(dict(sources=plan["source_files"],
            capital=2500, stake_amount=100, public_metadata_sha256=identity["public_metadata_sha256"],
            raw_funding_manifest=funding["sha256"],
            fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST"))
        universe = supply._read(self.root, self.request["universe"])
        universe["events"][0]["symbol"] = symbol
        profile.update(universe=self.pin(self.root / (metal + "-universe.json"), universe),
            templates={symbol: self.pin(self.root / (metal + "-template.json"), plan)})
        return profile

    def complete_automatic_block(self, root, origin, base, ready, *, verdict="ADVANCE", **kwargs):
        """Deterministic evaluator fixture; real READY/result/decision writes."""
        self.assertIsNone(kwargs.get("reserved_interval"))
        binding = dict(kind=supply.COARSE_KIND, registration_record_id=origin["record_id"])
        running = research.append_trial(root, origin["experiment_id"], dict(binding, state="RUNNING"),
                                        correction_of=origin["record_id"])
        members = []
        for index, trial in enumerate(ready["members"]):
            net = index + 1 if verdict == "ADVANCE" else -(index + 1)
            value = dict(candidate=trial, state=verdict, costs={"net_usdt": str(net)}, trades=[{}, {}])
            pin = supply._coarse_seal(root, base / "members" / (trial + ".json"), dict(
                registration_record_id=origin["record_id"], value=value, sha256=supply.core.digest(value)))
            members.append(dict(trial=trial, state=verdict, trades=2, costs=value["costs"],
                                path=pin["path"], sha256=pin["sha256"]))
        output = supply._coarse_seal(root, base / "RESULT.json", dict(members=members, rejected=ready["rejected"],
            advance=[item["trial"] for item in members if item["state"] == "ADVANCE"], ranking_eligible=False))
        result = research.append_trial(root, origin["experiment_id"], dict(binding, state="RESULT", output=output),
                                       correction_of=running["record_id"])
        return research.append_trial(root, origin["experiment_id"], dict(binding, state="DECIDED", result=result["record_id"]),
                                     correction_of=result["record_id"])

    def allocated_fixture(self):
        space = self.automatic_fixture(starts=("01",))
        request = supply._automatic_request(self.root, space, 0)
        del request["automatic_space"], request["range_index"]
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        page = supply.generator.generate_page(campaign, universe, [], limit=1, scan_limit=1)
        self.assertEqual(len(supply.generator.generate_page(campaign, universe, [], limit=2)["candidates"]), 2)
        decision = dict(schema="research_allocation_decision/v1", policy="pilot",
            criterion_id="fixture", work_unit="one_page", selected_arm_id="B",
            rankings=[{"arm_id": "B"}], carried_unattempted_arms=["B"], unattempted_arms=[],
            selected_page_limits=dict(candidates=1, scan=1),
            pilot_budget=dict(max_candidates=1, max_scanned=1), scan_budget=dict(limit=1, scanned=1, remaining=0))
        page["allocation"] = decision
        previous = dict(schema=page["schema"], allocation=dict(decision, selected_arm_id=None,
                        unattempted_arms=[{"arm_id": "B"}]))
        request["allocation"] = dict(page=self.pin(self.root/"pilot.json", page),
            previous=self.pin(self.root/"pilot-prior.json", previous), arm_previous=None)
        self.pin(self.root/supply.REQUEST, request)
        return request, page

    def test_allocated_pilot_ready_preserves_one_coordinate_even_after_state_loss(self):
        from producer import runtime_context_v1
        request, page = self.allocated_fixture()
        def finish(*args):
            return self.complete_automatic_block(*args, verdict="REJECT")

        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=finish):
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            chain = list(supply._coarse_scan(self.root))
            self.assertEqual([row["result"]["state"] for row in chain], ["READY", "RUNNING", "RESULT", "DECIDED"])
            self.assertEqual(chain[0]["result"]["members"], [page["candidates"][0]["trial_id"]])
            _, ready = supply._coarse_plan(self.root, chain[0])
            self.assertEqual(ready["cursor"]["cursor"], page["next_cursor"])
            self.assertEqual(ready["cursor"]["allocation_page"], request["allocation"]["page"])
            self.assertEqual(ready["cursor"]["scanned"], 1)
            (self.root/supply.SCAN_STATE).unlink()
            supply.refill(self.root)
            supply.refill(self.root)
            self.assertEqual(list(supply._coarse_scan(self.root)), chain)

    def test_allocated_next_page_starts_from_same_arms_original_cursor(self):
        from producer import runtime_context_v1
        request, first = self.allocated_fixture()
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        second = supply.generator.generate_page(campaign, universe, [], cursor=first["next_cursor"], limit=1, scan_limit=1)
        second["allocation"] = dict(first["allocation"], carried_unattempted_arms=[])
        first_pin = request["allocation"]["page"]
        following = dict(request, allocation=dict(page=self.pin(self.root/"second.json", second),
                         previous=first_pin, arm_previous=first_pin))
        request["successor_request"] = self.pin(self.root/"second-request.json", following)
        self.pin(self.root/supply.REQUEST, request)

        def finish(*args):
            return self.complete_automatic_block(*args, verdict="REJECT")

        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=finish):
            for _ in range(4):
                self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual(json.loads((self.root/supply.REQUEST).read_bytes()), following)
            accepted = [row for row in supply._coarse_scan(self.root) if row["result"]["state"] == "READY"]
            self.assertEqual([row["result"]["scanned"] for row in accepted], [1, 2])
            self.assertEqual([row["result"]["members"] for row in accepted],
                [[first["candidates"][0]["trial_id"]], [second["candidates"][0]["trial_id"]]])

    def test_native_allocation_source_publishes_two_pages_and_stops_at_shared_budget(self):
        import loop
        from producer import runtime_context_v1
        space = self.automatic_fixture(starts=("01",))
        original = supply._automatic_request(self.root, space, 0)
        del original["automatic_space"], original["range_index"]
        campaign = supply._read(self.root, original["campaign"])
        universe = supply._read(self.root, original["universe"])
        expected = supply.generator.generate_page(campaign, universe, [], limit=2)["candidates"]
        self.assertEqual(len(expected), 2)
        arm = self.pin(self.root/"arm.json", original)
        source = self.pin(self.root/"source.json", dict(schema="native_pilot_pool/v1",
            as_of=campaign["source_cutoff"], criterion_id="fixture", work_unit="one_page",
            seed=0, pilot_budget=dict(max_candidates=1,max_scanned=1), arms={"B":arm}, total_scan_budget=2))
        self.pin(self.root/supply.REQUEST, {"allocation_source":source})

        def finish(*args):
            return self.complete_automatic_block(*args, verdict="REJECT")

        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=finish):
            for _ in range(6):
                self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            chain = list(supply._coarse_scan(self.root))
            self.assertEqual([row["result"]["state"] for row in chain],
                             ["READY", "RUNNING", "RESULT", "DECIDED"] * 2)
            self.assertEqual([chain[0]["result"]["members"], chain[4]["result"]["members"]],
                             [[candidate["trial_id"]] for candidate in expected])
            request = json.loads((self.root/supply.REQUEST).read_bytes())
            self.assertEqual(supply._read(self.root, request["allocation_progress"])["scanned"], 2)
            self.assertEqual(supply._read(self.root, request["allocation"]["page"])["allocation"]["scan_budget"]["scanned"], 1)
            self.assertIsNone(loop._native_registered_evaluation(self.root))
            self.assertIsNone(loop._native_registered_evaluation(self.root))
            self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "FROZEN_ALLOCATION_BUDGET_USED")
            self.assertEqual(list(supply._coarse_scan(self.root)), chain)

    def test_frozen_missing_data_scans_each_coordinate_once_after_publish_interruption(self):
        from producer import runtime_context_v1
        space = self.automatic_fixture(starts=("01",))
        arm = supply._automatic_request(self.root, space, 0)
        del arm["automatic_space"], arm["range_index"]
        campaign = supply._read(self.root, arm["campaign"])
        universe = supply._read(self.root, arm["universe"])
        arm["universe"] = self.pin(self.root / "partial-universe.json", dict(universe, coverage="incomplete"))
        source = self.pin(self.root / "pending-pool.json", dict(schema="native_pilot_pool/v1",
            as_of=campaign["source_cutoff"], criterion_id="fixture", work_unit="one_page",
            seed=0, pilot_budget=dict(max_candidates=1, max_scanned=1), total_scan_budget=5,
            arms={"B": self.pin(self.root / "pending-arm.json", arm)}))
        pointer = self.root / supply.REQUEST
        self.pin(pointer, {"allocation_source": source})
        page_dir = self.root / "freeze/generated_spaces" / source["sha256"] / "allocation"
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}):
            with patch.object(supply, "_activate_request", side_effect=OSError("pointer interrupted")):
                with self.assertRaisesRegex(OSError, "pointer interrupted"):
                    supply.refill(self.root)
            self.assertEqual(json.loads(pointer.read_bytes()), {"allocation_source": source})
            sealed = {path.name: path.read_bytes() for path in page_dir.glob("*.json")}
            self.assertEqual(len(sealed), 2)
            for scan in (1, 2):
                self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
                progress = supply._read(self.root, json.loads(pointer.read_bytes())["allocation_progress"])
                self.assertEqual(progress["scanned"], scan)
                cursor = supply._allocation_cursor(supply._read(self.root, progress["arm_pages"]["B"]), "B")
                self.assertEqual(cursor["next_index"] if cursor else None, 1 if scan == 1 else None)
            self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
            self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "FROZEN_ALLOCATION_EXHAUSTED")
            self.assertEqual(list(supply._coarse_scan(self.root)), [])
            self.assertEqual({name: (page_dir / name).read_bytes() for name in sealed}, sealed)

    def test_allocated_page_replays_selected_limits_past_trailing_duplicates(self):
        request, _ = self.allocated_fixture()
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        first, second = supply.generator.generate_page(campaign, universe, [], limit=2)["candidates"]
        history = [{"trial_id": second["trial_id"], "status": "RESULT"}]
        pool = dict(schema="research_allocation_pool/v1", as_of=campaign["source_cutoff"],
            criterion_id="fixture", work_unit="one_page", policy="pilot", seed=0, observations=[],
            pilot_budget=dict(max_candidates=2, max_scanned=2),
            arms=[dict(arm_id="B", spec=campaign, universe=universe, cpu_seconds_per_unit=None)])
        page = supply.allocation_rules.allocate_page(pool, lambda: iter(history), limit=2, scan_limit=2)
        self.assertEqual([row["trial_id"] for row in page["candidates"]], [first["trial_id"]])
        self.assertEqual(page["counts"]["duplicate_reused"], 1)
        binding = dict(page=self.pin(self.root / "trailing-duplicate.json", page), previous=None, arm_previous=None)
        checked, _ = supply._allocated_coarse_page(self.root, binding, campaign, universe, history, block_size=2)
        self.assertEqual(checked, page)

    def test_allocated_pilot_refuses_changed_proposal_budget_or_previous_before_ready(self):
        from copy import deepcopy
        from producer import runtime_context_v1
        request, page = self.allocated_fixture()
        budget, proposal = deepcopy(page), deepcopy(page)
        budget["allocation"]["scan_budget"]["limit"] = 2
        proposal["candidates"][0]["trial_id"] = "rg1_" + "b"*64
        reasons = ("coarse_allocation_budget", "coarse_allocation_page_changed", "coarse_allocation_previous")
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}):
            for num, (value, reason) in enumerate(zip((budget, proposal, page), reasons)):
                changed = deepcopy(request)
                changed["allocation"]["page"] = self.pin(self.root/f"invalid-{num}.json", value)
                if num == 2:
                    changed["allocation"]["previous"] = None
                self.pin(self.root/supply.REQUEST, changed)
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                    supply.refill(self.root)
                self.assertEqual(list(supply._coarse_scan(self.root)), [])

    def test_automatic_ranges_register_next_before_empty_and_stream_one_global_U(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture()
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            first = supply.core.load(self.root / supply.REQUEST)
            self.assertEqual(first["range_index"], 0)
            self.assertNotIn("successor_request", first)
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            rows = list(supply._coarse_scan(self.root))
            origins = [row for row in rows if row["result"].get("kind") == supply.COARSE_KIND
                       and row["result"]["state"] == "READY"]
            self.assertEqual([row["result"]["range_index"] for row in origins], [0, 1])
            self.assertEqual(supply._coarse_latest(self.root, origins[1])["result"]["state"], "READY")
            fines = [row for row in rows if row["result"].get("kind") == research.OFFLINE_BATCH_KIND]
            self.assertEqual(len(fines), 1)  # Next range has not run yet; downstream already has work.
            plan = supply._read(self.root, fines[0]["result"]["spec"]["inputs"]["plan"])
            self.assertEqual(plan["coarse_allocation"]["space_sha256"], pin["sha256"])
            self.assertFalse(plan["counts_as_new_hypothesis"])
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertIsNone(supply.refill(self.root))
        rows = list(supply._coarse_scan(self.root))
        fines = [row for row in rows if row["result"].get("kind") == research.OFFLINE_BATCH_KIND]
        self.assertEqual(len(fines), 1)
        candidates = [trial for row in origins for trial in row["result"]["members"]]
        self.assertEqual(len(candidates), len(set(candidates)))
        self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "AUTOMATIC_DECLARATION_COMPLETE")

    def test_automatic_next_ready_recovers_before_pointer_CAS_without_duplicate_IDs(self):
        from producer import runtime_context_v1
        self.automatic_fixture()
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            supply.refill(self.root)
            activate = supply._activate_request
            with patch.object(supply, "_activate_request", side_effect=OSError("after_next_READY_before_CAS")):
                with self.assertRaisesRegex(OSError, "after_next_READY"):
                    supply.refill(self.root)
            before = list(supply._coarse_scan(self.root))
            origins = [row for row in before if row["result"].get("kind") == supply.COARSE_KIND
                       and row["result"]["state"] == "READY"]
            self.assertEqual(len(origins), 2)
            self.assertEqual(supply.core.load(self.root / supply.REQUEST)["range_index"], 0)
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual(supply.core.load(self.root / supply.REQUEST)["range_index"], 1)
            self.assertEqual(list(supply._coarse_scan(self.root)), before)
            supply.refill(self.root)
            supply.refill(self.root)
            self.assertIsNone(supply.refill(self.root))
        after_origins = [row for row in supply._coarse_scan(self.root) if row["result"].get("kind") == supply.COARSE_KIND
                         and row["result"]["state"] == "READY"]
        self.assertEqual(after_origins, origins)

    def test_new_automatic_space_rejects_equivalent_profiles_before_activation(self):
        self.automatic_fixture(starts=("01", "01"))
        before = (self.root / supply.REQUEST).read_bytes()
        with patch.object(research, "_joint_once_loopback"):
            with self.assertRaisesRegex(ValueError, "coarse_duplicate_scientific_profiles:0:1"):
                supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
        self.assertEqual(list(supply._coarse_scan(self.root)), [])
        self.assertFalse((self.root / supply.SCAN_STATE).exists())

    def test_automatic_future_profile_and_reserved_warmup_do_not_publish_ready(self):
        from producer import runtime_context_v1
        self.automatic_fixture(starts=("01", "02"))
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}):
            supply.refill(self.root)
            request = supply.core.load(self.root / supply.REQUEST)
            before = (self.root / supply.REQUEST).read_bytes()
            with patch.object(supply.paths, "_profile_queue", return_value=[{
                    "value": {"reserved_intervals": ["20261001-20261002"]}}]):
                self.assertEqual(supply._automatic_next(self.root, request,
                    supply.core.file_hash(self.root / supply.REQUEST), "a" * 64), supply.COARSE_WAIT)
            self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
            self.assertEqual(list(supply._coarse_scan(self.root)), [])
            space = supply._read(self.root, request["automatic_space"])
            space["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
            future_pin = self.pin(self.root / "future-space.json", space)
            future_request = supply._automatic_request(self.root, future_pin, 0)
            self.pin(self.root / supply.REQUEST, future_request)
            self.assertEqual(supply._automatic_next(self.root, future_request,
                supply.core.file_hash(self.root / supply.REQUEST), "b" * 64), supply.COARSE_WAIT)
            self.assertEqual(list(supply._coarse_scan(self.root)), [])
            self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "WAIT_COARSE_SUCCESSOR_INPUT")

    def test_automatic_bootstrap_preserves_pause_backup_gate_and_unknown_timing(self):
        import fcntl
        self.automatic_fixture()
        before = (self.root / supply.REQUEST).read_bytes()
        with patch.object(research, "_joint_once_loopback"):
            self.pin(self.root / "state/research_control.json", dict(schema_version=1, pause_new=True, pause_upload=False))
            self.assertIsNone(supply.refill(self.root))
            self.pin(self.root / "state/research_control.json", dict(schema_version=1, pause_new=False, pause_upload=False))
            with (self.root / "state/.core-snapshot-gate.lock").open("wb") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                self.assertIsNone(supply.refill(self.root))
            self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
            supply.refill(self.root)
        self.assertFalse((self.root / supply.SCAN_STATE).exists())

    def test_automatic_declared_space_accepts_gold_silver_PIT_without_current_metadata_guess(self):
        pin = self.automatic_fixture(starts=("01",))
        space = supply._read(self.root, pin)
        universe = supply._read(self.root, self.request["universe"])
        universe["events"] = [dict(universe["events"][0], symbol=symbol) for symbol in ("XAUUSDT", "XAGUSDT")]
        space["profiles"][0]["universe"] = self.pin(self.root / "metals-universe.json", universe)
        pin = self.pin(self.root / "metals-space.json", space)
        request = supply._automatic_request(self.root, pin, 0)
        page = supply.generator.generate_page(supply._read(self.root, request["campaign"]), universe, [], limit=10)
        self.assertEqual({row["symbol"] for row in page["candidates"]}, {"XAUUSDT", "XAGUSDT"})
        # No matching native templates were declared: these are not executable READY.
        origin = supply._coarse_next(self.root, request, "c"*64, "d"*64, {},
                                    supply._read(self.root, request["campaign"]), universe)
        _, ready = supply._coarse_plan(self.root, origin)
        self.assertEqual(ready["members"], {})
        self.assertEqual({item["reason"] for item in ready["rejected"]}, {"NO_TEMPLATE_IN_FROZEN_SCOPE"})

    def test_automatic_native_gold_silver_profiles_bind_their_own_inputs_and_register(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(starts=("01",))
        space = supply._read(self.root, pin)
        base_profile = space["profiles"][0]
        for metal in ("XAU", "XAG"):
            space["profiles"].append(self.asset_profile(base_profile, metal))
            space["profile_limits"].append(0)
        pin = self.pin(self.root / "three-asset-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            for _ in range(5):
                self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertIsNone(supply.refill(self.root))
        pairs = set()
        members = []
        for row in supply._coarse_scan(self.root):
            if row["result"].get("kind") != supply.COARSE_KIND or row["result"]["state"] != "READY":
                continue
            _, ready = supply._coarse_plan(self.root, row)
            self.assertEqual(ready["rejected"], [])
            for trial, spec in ready["members"].items():
                plan = supply._read(self.root, spec["inputs"]["plan"])
                history._generated_return(plan, trial)  # Actual scientific/data/evaluator binding reader.
                pairs.add(plan["recipe_identity"]["pair"])
                members.append(trial)
        self.assertEqual(pairs, {"BTC/USDT:USDT", "XAU/USDT:USDT", "XAG/USDT:USDT"})
        self.assertEqual(len(members), 6)
        self.assertEqual(len(set(members)), 6)

    def closed_automatic_block(self):
        pin = self.automatic_fixture(starts=("01",))
        request = supply._automatic_request(self.root, pin, 0)
        request_pin = self.pin(self.root / supply.REQUEST, request)
        scope = supply._request_scope(request, request_pin["sha256"])
        origin = supply._coarse_next(self.root, request, scope, request_pin["sha256"], {},
            supply._read(self.root, request["campaign"]), supply._read(self.root, request["universe"]))
        base, ready = supply._coarse_plan(self.root, origin)
        self.complete_automatic_block(self.root, origin, base, ready)
        return request

    def test_automatic_U_skips_existing_highest_recipe_and_fills_with_next_new_one(self):
        request = self.closed_automatic_block()
        counts = {"DECIDED": 0, "FAILED": 0}
        winners = sorted(supply._coarse_survivors(self.root, request["automatic_space"]["sha256"], counts,
                                                automatic=True), key=lambda item: item[:2])
        _, trial, origin, decided, member = winners[0]
        old_args = supply._coarse_fine_plan(self.root, trial, origin, decided, member)
        self.assertEqual(supply._coarse_register_fine(self.root, *old_args), "REGISTERED")
        outcome = supply._automatic_handoff(self.root, request)
        self.assertEqual(outcome, {"registered": 1, "allocated": 1, "maximum_survivors": 1})
        fine_rows = [row for row in supply._coarse_scan(self.root)
                     if row["result"].get("kind") == research.OFFLINE_BATCH_KIND]
        self.assertEqual([row["experiment_id"] for row in fine_rows], [winners[0][1], winners[1][1]])
        self.assertEqual(supply._automatic_handoff(self.root, request)["registered"], 0)

    def test_automatic_U_recovers_ready_append_before_return_without_reallocation(self):
        request = self.closed_automatic_block()
        register = supply._coarse_register_fine

        def interrupted(*args, **kwargs):
            register(*args, **kwargs)
            raise OSError("fine_READY_durable_before_return")

        with patch.object(supply, "_coarse_register_fine", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "fine_READY"):
                supply._automatic_handoff(self.root, request)
        before = list(supply._coarse_scan(self.root))
        self.assertEqual(supply._automatic_handoff(self.root, request),
                         {"registered": 0, "allocated": 1, "maximum_survivors": 1})
        self.assertEqual(list(supply._coarse_scan(self.root)), before)

    def test_automatic_allocation_recovery_checks_original_ready_digest(self):
        request = self.closed_automatic_block()
        supply._automatic_handoff(self.root, request)
        journal = self.root / "records/qfthin_research.jsonl"
        lines = journal.read_bytes().splitlines(keepends=True)
        for index, raw in enumerate(lines):
            row = json.loads(raw)
            if row["result"].get("kind") == research.OFFLINE_BATCH_KIND:
                row["experiment_id"] = "rg1_" + "f" * 64
                lines[index] = supply.core.canonical(row) + b"\n"
                break
        journal.write_bytes(b"".join(lines))
        with self.assertRaisesRegex(ValueError, "coarse_automatic_allocation_digest"):
            supply._automatic_handoff(self.root, request)

    def test_automatic_allocation_digest_precedes_kind_state_and_path_filters(self):
        request = self.closed_automatic_block()
        supply._automatic_handoff(self.root, request)
        journal = self.root / "records/qfthin_research.jsonl"
        original = journal.read_bytes().splitlines(keepends=True)
        for changed in ("path", "kind", "state"):
            with self.subTest(changed=changed):
                lines = list(original)
                for index, raw in enumerate(lines):
                    row = json.loads(raw)
                    if row["result"].get("kind") != research.OFFLINE_BATCH_KIND:
                        continue
                    row["experiment_id"] = "rg1_" + "f" * 64
                    if changed == "path":
                        row["result"]["spec"]["inputs"]["plan"]["path"] = str(self.root / "unrelated/PLAN.json")
                    else:
                        row["result"][changed] = "CHANGED"
                    lines[index] = supply.core.canonical(row) + b"\n"
                    break
                journal.write_bytes(b"".join(lines))
                with self.assertRaisesRegex(ValueError, "coarse_automatic_allocation_digest"):
                    supply._automatic_handoff(self.root, request)

    def test_automatic_allocation_keeps_legacy_research_item_rows_readable(self):
        request = self.closed_automatic_block()
        journal = self.root / "records/qfthin_research.jsonl"
        legacy = {"classification": "RESEARCH_ITEM", "attempt_id": "original-legacy-attempt",
                  "result": {"verdict": "FAILED"}}
        journal.write_bytes(supply.core.canonical(legacy) + b"\n" + journal.read_bytes())
        self.assertEqual(supply._automatic_handoff(self.root, request),
                         {"registered": 1, "allocated": 1, "maximum_survivors": 1})
        self.assertEqual(supply._automatic_handoff(self.root, request)["registered"], 0)
        self.assertEqual(next(supply._coarse_scan(self.root)), legacy)

    def test_automatic_pending_keeps_original_loaded_source_guard(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture()
        with patch.dict(os.environ):
            os.environ.pop("QF_NODE_SOURCE_MANIFEST_SHA256", None)
            request = supply._automatic_request(self.root, pin, 0)
            request_pin = self.pin(self.root / supply.REQUEST, request)
            scope = supply._request_scope(request, request_pin["sha256"])
            origin = supply._coarse_next(self.root, request, scope, request_pin["sha256"], {},
                supply._read(self.root, request["campaign"]), supply._read(self.root, request["universe"]))
        with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result") as evaluate:
            self.assertEqual(supply._coarse_locked(self.root, request, request_pin["sha256"]), supply.COARSE_WAIT)
            evaluate.assert_not_called()
        self.assertEqual(supply._coarse_latest(self.root, origin)["result"]["state"], "READY")

    def test_automatic_budget_completion_does_not_claim_space_exhaustion(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(starts=("01",))
        space = supply._read(self.root, pin)
        campaign = supply._read(self.root, space["campaign"])
        campaign["compute_budget"] = {"max_scanned_candidates": 1, "max_emitted_candidates": 1}
        space["campaign"] = self.pin(self.root / "limited-campaign.json", campaign)
        pin = self.pin(self.root / "limited-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            supply.refill(self.root)
            supply.refill(self.root)
            supply.refill(self.root)
        current = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertTrue(current["budget_exhausted"])
        self.assertFalse(current["space_exhausted"])
        self.assertEqual(current["unscanned_coordinates"], 1)
        note = supply.core.state_locked(self.root)["nr_evaluation"]
        self.assertFalse(note["last_range_space_exhausted"])
        self.assertEqual(note["completion_policy"], "FROZEN_PROFILE_BUDGETS")

    def test_automatic_legacy_core_digest_is_nonallocation_only(self):
        request = self.closed_automatic_block()
        journal = self.root / "records/qfthin_research.jsonl"
        original = journal.read_bytes()
        for classification in ("FREQAI_EXPERIMENT", "FREQAI_EXPERIMENT_CORRECTION"):
            body = dict(classification=classification, experiment_id="legacy-paper",
                        result={"classification": "FORWARD_PREREGISTRATION", "promotion": {"minimum": 10}})
            if classification.endswith("CORRECTION"):
                body["correction_of"] = "a" * 64
            row = dict(body, record_id=supply.core.digest(body))
            self.assertFalse(research._offline_record_digest_valid(row))
            journal.write_bytes(supply.core.canonical(row) + b"\n" + original)
            self.assertEqual(supply._automatic_handoff(self.root, request)["allocated"], 1)
        for kind in (research.OFFLINE_BATCH_KIND, supply.COARSE_KIND):
            body = dict(classification="FREQAI_EXPERIMENT", experiment_id="bad-allocation",
                        result=dict(kind=kind, state="READY"))
            row = dict(body, record_id=supply.core.digest(body))
            journal.write_bytes(supply.core.canonical(row) + b"\n" + original)
            with self.assertRaisesRegex(ValueError, "coarse_automatic_allocation_digest"):
                supply._automatic_handoff(self.root, request)

    def test_automatic_each_profile_keeps_its_frozen_fine_capacity(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(survivors=20, starts=("01", "02", "03", "04"))
        space = supply._read(self.root, pin)
        campaign = supply._read(self.root, space["campaign"])
        campaign["families"][0]["parameter_grid"]["threshold"] = [i / 1000 for i in range(1, 41)]
        space["campaign"] = self.pin(self.root / "many-campaign.json", campaign)
        space["coarse"]["block_size"] = 32
        space["profiles"] = [space["profiles"][0]] + [
            self.asset_profile(profile, asset) for profile, asset in zip(space["profiles"][1:], ("ETH", "XAU", "XAG"))]
        pin = self.pin(self.root / "many-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            for _ in range(16):
                if supply.refill(self.root) is None:
                    break
        admitted = {}
        for row in supply._coarse_scan(self.root):
            if row["result"].get("kind") != research.OFFLINE_BATCH_KIND:
                continue
            plan = supply._read(self.root, row["result"]["spec"]["inputs"]["plan"])
            symbol = plan["coarse_allocation"]["symbol"]
            admitted[symbol] = admitted.get(symbol, 0) + 1
        self.assertEqual(admitted, {"BTCUSDT": 5, "ETHUSDT": 5, "XAUUSDT": 5, "XAGUSDT": 5})
        with patch.object(research, "_joint_once_loopback"):
            self.assertEqual(supply._automatic_handoff(self.root, supply.core.load(self.root / supply.REQUEST))["registered"], 0)

    def test_automatic_frozen_unready_profile_keeps_denominator_and_moves_on(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(survivors=3, starts=("01", "02", "03"))
        space = supply._read(self.root, pin)
        plan = supply._read(self.root, space["profiles"][1]["templates"]["BTCUSDT"])
        plan["warmup_bars"] = 7  # Actual reader requires 6-hour lookback + 2 bars.
        space["profiles"][1]["templates"]["BTCUSDT"] = self.pin(self.root / "short-warmup.json", plan)
        pin = self.pin(self.root / "warmup-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            for _ in range(10):
                supply.refill(self.root)
        origins = [row for row in supply._coarse_scan(self.root)
                   if row["result"].get("kind") == supply.COARSE_KIND and row["result"]["state"] == "READY"]
        self.assertEqual({row["result"]["range_index"] for row in origins}, {0, 1, 2})
        rejected = [supply._coarse_plan(self.root, row)[1]["rejected"] for row in origins
                    if row["result"]["range_index"] == 1]
        self.assertEqual(len(rejected[0]), 2)
        self.assertTrue(all(item["trial"].startswith("rg1_") for item in rejected[0]))
        self.assertTrue(all(item["economic_result"] == "NOT_EVALUATED" for item in rejected[0]))
        terminal = supply.core.load(self.root / supply.SCAN_STATE)["terminal"]
        self.assertEqual([item["rejected_candidates"] for item in terminal["range_summaries"]], [0, 2, 0])

    def test_automatic_damaged_pin_is_not_counted_as_frozen_rejection(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(starts=("01",))
        template = supply._read(self.root, pin)["profiles"][0]["templates"]["BTCUSDT"]
        Path(template["path"]).write_text("{}\n")
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}):
            supply.refill(self.root)
            with self.assertRaises(ValueError):
                supply.refill(self.root)
        self.assertFalse((self.root / supply.SCAN_STATE).exists())
        self.assertEqual(list(supply._coarse_scan(self.root)), [])

    def test_automatic_profile_limits_are_explicit_and_do_not_round_above_U(self):
        pin = self.automatic_fixture(survivors=3, starts=("01", "02"))
        space = supply._read(self.root, pin)
        self.assertEqual(space["profile_limits"], [2, 1])
        for limits in ([2, 2], [3], [True, 0], [-1, 1], [1.5, 1]):
            with self.subTest(limits=limits):
                changed = self.pin(self.root / "invalid-limits.json", dict(space, profile_limits=limits))
                with self.assertRaisesRegex(ValueError, "coarse_automatic_profile_limits"):
                    supply._automatic_space(self.root, changed)

    def test_automatic_v1_requires_explicit_declaration_migration(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(starts=("01",))
        space = supply._read(self.root, pin)
        space.update(schema="native_generated_space/v1", selection_order="FIRST_SETTLED_BLOCK_NET_RANK")
        del space["profile_limits"]
        old = self.pin(self.root / "v1-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": old})
        pointer = (self.root / supply.REQUEST).read_bytes()
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}):
            with self.assertRaisesRegex(ValueError, "coarse_automatic_space"):
                supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)
        self.assertEqual(list(supply._coarse_scan(self.root)), [])

    def test_automatic_terminal_persists_all_ranges_after_observation_overwrite(self):
        from producer import runtime_context_v1
        pin = self.automatic_fixture(starts=("01", "02"))
        space = supply._read(self.root, pin)
        campaign = supply._read(self.root, space["campaign"])
        campaign["compute_budget"] = {"max_scanned_candidates": 1, "max_emitted_candidates": 1}
        space["campaign"] = self.pin(self.root / "terminal-budget.json", campaign)
        pin = self.pin(self.root / "terminal-space.json", space)
        self.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            for _ in range(8):
                supply.refill(self.root)
        supply.core.observe(self.root, nr_evaluation={"state": "NO_READY_EVALUATION"})
        terminal = supply.core.load(self.root / supply.SCAN_STATE)["terminal"]
        self.assertEqual(terminal["state"], "AUTOMATIC_DECLARATION_COMPLETE")
        self.assertEqual(terminal["unscanned_coordinates"], 2)
        self.assertEqual(len(terminal["range_summaries"]), 2)
        self.assertTrue(all(item["budget_exhausted"] for item in terminal["range_summaries"]))

    def test_automatic_terminal_survives_crash_before_observation_and_restart(self):
        from producer import runtime_context_v1
        self.automatic_fixture(starts=("01", "02"))
        observe = supply.core.observe_changed
        def crash(root, **values):
            if values.get("nr_evaluation", {}).get("state") == "AUTOMATIC_DECLARATION_COMPLETE":
                raise RuntimeError("crash_after_terminal_commit")
            return observe(root, **values)
        with patch.object(research, "_joint_once_loopback"), patch.object(
                runtime_context_v1, "execution_guard", return_value={"ok": True}), patch.object(
                supply, "_coarse_result", side_effect=self.complete_automatic_block):
            with patch.object(supply.core, "observe_changed", side_effect=crash):
                with self.assertRaisesRegex(RuntimeError, "crash_after_terminal_commit"):
                    for _ in range(8):
                        supply.refill(self.root)
            state = supply.core.load(self.root / supply.SCAN_STATE)
            self.assertTrue(state["fine_handoff_complete"])
            self.assertEqual(state["terminal"]["ranges"], 2)
            before = (self.root / "records/qfthin_research.jsonl").read_bytes()
            self.assertIsNone(supply.refill(self.root))
            self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)

    def test_coarse_unready_candidate_does_not_advance_or_reserve_the_page(self):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        with patch.object(supply, "_prepare", return_value=None):
            value = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
        self.assertEqual(value, supply.COARSE_WAIT)
        self.assertFalse((self.root/supply.SCAN_STATE).exists())
        self.assertEqual(list(supply._coarse_scan(self.root)), [])
        self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "WAIT_GENERATED_INPUT")

    @offline_network()
    def test_reserved_window_in_later_profile_blocks_generated_development(self):
        busy = "20261006-20261009"
        profiles = [
            {"value": {"reserved_intervals": ["20261016-20261020"]}},
            {"value": {"reserved_intervals": [busy]}},
        ]
        campaign = supply._read(self.root, self.request["campaign"])
        universe = supply._read(self.root, self.request["universe"])
        current = dict(self.request, coarse={"block_size": 2})
        next_campaign = self.pin(self.root / "following-campaign.json", dict(campaign, campaign_id="different"))
        following = self.pin(self.root / "following.json", dict(current, campaign=next_campaign))
        pointer = (self.root / supply.REQUEST).read_bytes()
        with patch.object(supply.paths, "_profile_queue", return_value=profiles), patch.object(
                supply.generator, "generate_page", wraps=supply.generator.generate_page) as generate:
            self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
            self.assertEqual(supply._coarse_next(
                self.root, current, "a" * 64, "b" * 64, {}, campaign, universe), supply.COARSE_WAIT)
            self.assertEqual(supply._coarse_advance_scope(
                self.root, dict(current, successor_request=following), "b" * 64, "a" * 64), supply.COARSE_WAIT)
            self.assertEqual(supply._coarse_fine_handoff(
                self.root, "a" * 64, {"stop": "FROZEN_CAMPAIGN_SCANNED"}, campaign), supply.COARSE_WAIT)
            generate.assert_not_called()
        evaluation = supply.core.state_locked(self.root)["nr_evaluation"]
        self.assertEqual((evaluation["state"], evaluation["reserved_interval"]),
                         ("WAIT_GENERATED_RESERVED_WINDOW", busy))
        self.assertFalse((self.root / supply.SCAN_STATE).exists())
        self.assertEqual(list(supply._coarse_scan(self.root)), [])
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)
        with patch.object(supply.paths, "_profile_queue", return_value=profiles[:1]):
            origin = supply._coarse_next(self.root, current, "a" * 64, "b" * 64, {}, campaign, universe)
        self.assertEqual(origin["result"]["state"], "READY")

    @offline_network()
    def test_reserved_input_guard_counts_mark_prehistory_and_terminal_open(self):
        campaign = supply._read(self.root, self.request["campaign"])
        universe = supply._read(self.root, self.request["universe"])
        request = dict(self.request, coarse={"block_size": 2})
        for interval in ("20260930-20261001", "20261015-20261016"):
            with self.subTest(interval=interval), patch.object(
                    supply.paths, "_profile_queue", return_value=[{"value": {"reserved_intervals": [interval]}}]
            ), patch.object(history, "_trend_history_coverage") as coverage, patch.object(
                    supply.research_funding_clock, "make_binding") as funding:
                self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
                self.assertEqual(supply._coarse_next(
                    self.root, request, "a"*64, "b"*64, {}, campaign, universe), supply.COARSE_WAIT)
                self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["reserved_interval"], interval)
                self.assertFalse((self.root / supply.SCAN_STATE).exists())
                self.assertEqual(list(supply._coarse_scan(self.root)), [])
                coverage.assert_not_called()
                funding.assert_not_called()
        with patch.object(supply.paths, "_profile_queue", return_value=[{
                "value": {"reserved_intervals": ["20260929-20260930", "20261016-20261017"]}}]):
            row = supply.refill(self.root)
        self.assertEqual(row["result"]["state"], "READY")

    @offline_network()
    def test_sprint_seal_blocks_the_terminal_price_before_market_reads(self):
        interval = ["2026-10-15T00:00:00Z", "2026-10-21T19:43:00Z"]
        profile = {"value": {"reserved_intervals": ["20260301-20260731"],
                             "comparison_sprint": {
                                 "state": "FROZEN_METHOD_NOT_RANKING",
                                 "data": {"sealed_interval_utc": interval},
                             }}}
        with patch.object(supply.paths, "_profile_queue", return_value=[profile]), patch.object(
                history, "_trend_history_coverage") as coverage, patch.object(
                supply.research_funding_clock, "make_binding") as funding:
            self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
            self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["reserved_interval"],
                             "/".join(interval))
            self.assertFalse((self.root / supply.SCAN_STATE).exists())
            self.assertEqual(list(supply._coarse_scan(self.root)), [])
            coverage.assert_not_called()
            funding.assert_not_called()
        profile["value"]["comparison_sprint"].pop("data")
        with patch.object(supply.paths, "_profile_queue", return_value=[profile]):
            self.assertEqual(supply.refill(self.root)["result"]["state"], "READY")

    @offline_network()
    def test_declared_sprint_seal_rejects_a_malformed_interval(self):
        profile = {"value": {"reserved_intervals": [], "comparison_sprint": {
            "state": "FROZEN_METHOD_NOT_RANKING",
            "data": {"sealed_interval_utc": ["2026-10-15T00:00:00", "2026-10-21T19:43:00Z"]},
        }}}
        with patch.object(supply.paths, "_profile_queue", return_value=[profile]):
            with self.assertRaisesRegex(ValueError, "research_sprint_sealed_interval"):
                supply.refill(self.root)
        self.assertFalse((self.root / supply.SCAN_STATE).exists())
        self.assertEqual(list(supply._coarse_scan(self.root)), [])

    @offline_network()
    def test_registered_generated_plan_cannot_bypass_a_later_installed_sprint_seal(self):
        origin = supply.refill(self.root)
        self.assertEqual(origin["result"]["state"], "READY")
        profile = {"value": {"reserved_intervals": ["20260301-20260731"],
                             "comparison_sprint": {
                                 "state": "FROZEN_METHOD_NOT_RANKING",
                                 "data": {"sealed_interval_utc": [
                                     "2026-10-07T19:43:00Z", "2026-10-08T19:43:00Z"]},
                             }}}
        with patch.object(supply.paths, "_profile_queue", return_value=[profile]), patch.object(
                history, "pinned_sources") as sources:
            with self.assertRaisesRegex(ValueError, "historical_generated_reserved_window"):
                history._build(self.root, origin["experiment_id"], origin["result"]["spec"], write=False)
            sources.assert_not_called()
            sources.side_effect = RuntimeError("original source binding reached")
            with self.assertRaisesRegex(RuntimeError, "original source binding reached"):
                history._build(self.root, origin["experiment_id"], origin["result"]["spec"],
                               write=False, admit=False)
            with patch.object(history, "host_wait_reason", return_value=None), patch.object(
                    history, "_running", return_value=({}, {})), patch.object(
                    history, "_source_manifest", return_value={}):
                with self.assertRaisesRegex(RuntimeError, "original source binding reached"):
                    history._build(self.root, origin["experiment_id"], origin["result"]["spec"],
                                   host=True, write=False)

    def test_coarse_short_lookbacks_share_the_same_frozen_warmup(self):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        campaign["families"][0]["parameter_grid"]["lookback"] = ["2h", "4h"]
        with patch.object(history, "_trend_history_coverage") as coverage:
            origin = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
            self.assertEqual([c.kwargs["required_warmup"] for c in coverage.call_args_list], [8])
        _, block = supply._coarse_plan(self.root, origin)
        lookbacks = set()
        for trial, spec in block["members"].items():
            plan = supply._read(self.root, spec["inputs"]["plan"])
            settings, _ = history._generated_return(plan, trial)
            lookbacks.add(settings["lookback_hours"])
            self.assertEqual(plan["warmup_bars"], 8)
            for invalid in (settings["lookback_hours"] + 1, 1_000_000, 8.0):
                with self.assertRaisesRegex(ValueError, "historical_return_clock_binding"):
                    history._generated_return(dict(plan, warmup_bars=invalid), trial)
        self.assertEqual(lookbacks, {2, 4})
        self.assertEqual(block["rejected"], [])

    def test_coverage_reuse_still_hashes_changed_bytes_with_same_path_size_and_mtime(self):
        campaign = supply._read(self.root, self.request["campaign"])
        universe = supply._read(self.root, self.request["universe"])
        candidate, = supply.generator.generate_page(campaign, universe, [])["candidates"]
        template = self.request["templates"]["BTCUSDT"]
        covered = set()
        supply._prepare(self.root, candidate, template, campaign["source_cutoff"], "a"*64,
                        reserved={}, scope="b"*64, covered_inputs=covered)
        path = self.root / "market/futures/BTC_USDT_USDT-1h-futures.json.gz"
        original = path.read_bytes()
        stat = path.stat()
        path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(path.stat().st_size, stat.st_size)
        self.assertEqual(path.stat().st_mtime_ns, stat.st_mtime_ns)
        with self.assertRaisesRegex(ValueError, "historical_input_changed"):
            supply._prepare(self.root, candidate, template, campaign["source_cutoff"], "a"*64,
                            reserved={}, scope="b"*64, covered_inputs=covered)

    def test_coverage_reuse_binds_template_and_cutoff_and_keeps_member_warmup_checks(self):
        campaign = supply._read(self.root, self.request["campaign"])
        universe = supply._read(self.root, self.request["universe"])
        candidate, = supply.generator.generate_page(campaign, universe, [])["candidates"]
        template = self.request["templates"]["BTCUSDT"]
        covered = set()
        args = (self.root, candidate, template, campaign["source_cutoff"], "a"*64)
        with patch.object(history, "_trend_history_coverage") as coverage:
            first = supply._prepare(*args, reserved={}, scope="b"*64, covered_inputs=covered)
            self.assertEqual(supply._prepare(*args, reserved={}, scope="b"*64, covered_inputs=covered), first)
            coverage.assert_called_once()
            coverage.side_effect = ValueError("different frozen coverage")
            with self.assertRaisesRegex(ValueError, "different frozen coverage"):
                supply._prepare(self.root, candidate, template, "2026-10-14T00:00:00Z", "a"*64,
                                reserved={}, scope="b"*64, covered_inputs=covered)
            plan = supply._read(self.root, template)
            plan["warmup_bars"] = 9
            changed = self.pin(self.root / "longer-warmup-template.json", plan)
            with self.assertRaisesRegex(ValueError, "different frozen coverage"):
                supply._prepare(self.root, candidate, changed, campaign["source_cutoff"], "a"*64,
                                reserved={}, scope="b"*64, covered_inputs=covered)
            plan["warmup_bars"] = 7
            too_short = self.pin(self.root / "shorter-warmup-template.json", plan)
            before = coverage.call_count
            self.assertIsNone(supply._prepare(self.root, candidate, too_short, campaign["source_cutoff"], "a"*64,
                                             reserved={}, scope="b"*64, covered_inputs=covered))
            self.assertEqual(coverage.call_count, before)
            self.assertEqual(len(covered), 1)  # Failed or unready coverage never enters the set.

    def test_coverage_reuse_is_discarded_before_the_next_coarse_page(self):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        campaign["families"][0]["expression"]["args"][1]["value"] = {"param": "threshold"}
        campaign["families"][0]["parameter_grid"]["threshold"] = [.01, .02, .03, .04]
        with patch.object(history, "_trend_history_coverage") as coverage:
            first = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
            _, block = supply._coarse_plan(self.root, first)
            self.assertEqual(coverage.call_count, 1)
            second = supply._coarse_next(self.root, request, "a"*64, "b"*64,
                                        block["cursor"], campaign, universe)
            self.assertEqual(coverage.call_count, 2)
        self.assertEqual(len(first["result"]["members"]), 2)
        self.assertEqual(len(second["result"]["members"]), 2)
        self.assertFalse(set(first["result"]["members"]) & set(second["result"]["members"]))

    def test_coarse_page_retains_supported_member_beside_unsupported_expression(self):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        original, = campaign["families"]
        expression = original["expression"]
        campaign["families"].append(dict(original, family_id="reverse_observation",
            expression=dict(expression, args=list(reversed(expression["args"])))))
        valid, unsupported = supply.generator.generate_page(campaign, universe, [])["candidates"]
        self.assertEqual((valid["status"], unsupported["status"]), ("PROPOSED", "PROPOSED"))

        origin = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
        _, block = supply._coarse_plan(self.root, origin)
        self.assertEqual(list(block["members"]), [valid["trial_id"]])
        self.assertEqual(block["rejected"], [
            dict(trial=unsupported["trial_id"], reason="UNSUPPORTED_FROZEN_RECIPE")])
        self.assertEqual(block["cursor"]["stop"], "FROZEN_CAMPAIGN_SCANNED")
        before = list(supply._coarse_scan(self.root))
        self.assertIsNone(supply._coarse_next(
            self.root, request, "a"*64, "b"*64, block["cursor"], campaign, universe))
        self.assertEqual(list(supply._coarse_scan(self.root)), before)

    def _coarse_campaign_with_label_gap(self, hours):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        campaign["data_snapshot"]["available_end"] = "2026-10-15T09:00:00Z"
        campaign["holding_rules"] = [
            dict(campaign["holding_rules"][0], duration=f"{hold}h", label_window=f"{hold}h")
            for hold in hours
        ]
        request["campaign"] = self.pin(self.root/"campaign.json", campaign)
        return request, campaign, supply._read(self.root, request["universe"])

    def test_coarse_frozen_label_gap_keeps_independent_member_and_original_pins(self):
        request, campaign, universe = self._coarse_campaign_with_label_gap([12, 6])
        pending, ready = supply.generator.generate_page(campaign, universe, [])["candidates"]
        self.assertEqual((pending["status"], ready["status"]), ("DATA_PENDING", "PROPOSED"))
        origin = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
        _, plan = supply._coarse_plan(self.root, origin)
        self.assertEqual(list(plan["members"]), [ready["trial_id"]])
        self.assertEqual(plan["rejected"], [dict(trial=pending["trial_id"],
            reason="FROZEN_DATA_GAP", reasons=["FINITE_LABEL_END_NOT_COVERED"])])
        self.assertEqual(plan["cursor"]["stop"], "FROZEN_CAMPAIGN_SCANNED")
        rows = supply._coarse_rows(supply._coarse_scan(self.root), {})
        self.assertEqual([row["trial_id"] for row in rows if "trial_id" in row], [ready["trial_id"]])

    def test_coarse_frozen_gap_page_settles_without_economic_result(self):
        request, campaign, universe = self._coarse_campaign_with_label_gap([12])
        origin = supply._coarse_next(self.root, request, "a"*64, "b"*64, {}, campaign, universe)
        base, plan = supply._coarse_plan(self.root, origin)
        with patch.object(supply, "_evaluate_block", side_effect=AssertionError("no eligible members")):
            decision = supply._coarse_result(self.root, origin, base, plan)
        self.assertEqual(decision["result"]["state"], "DECIDED")
        result, = [row["result"] for row in supply._coarse_scan(self.root)
                   if row["result"]["state"] == "RESULT"]
        summary = supply._read(self.root, result["output"])
        self.assertEqual((summary["members"], summary["advance"], summary["rejected"]),
                         ([], [], plan["rejected"]))
        self.assertFalse(summary["ranking_eligible"])

    def test_coarse_member_is_readable_after_publication_before_cleanup(self):
        path = self.root / "records/cb1_fixture/members/result.json"
        value = {"result": "original"}
        raw = supply.core.canonical(value) + b"\n"
        publish = supply.core._rename_noreplace

        def interrupted(source, target):
            publish(source, target)
            self.assertFalse(Path(source).exists())
            self.assertEqual(history._regular(target, 1024), raw)
            raise InterruptedError("after publication")

        with patch.object(supply.core, "_rename_noreplace", side_effect=interrupted):
            with self.assertRaisesRegex(InterruptedError, "after publication"):
                supply._coarse_seal(self.root, path, value)

        self.assertEqual(supply._read(self.root, supply._coarse_seal(self.root, path, value)), value)
        with self.assertRaisesRegex(ValueError, "exclusive_output_conflict"):
            supply._coarse_seal(self.root, path, {"result": "replacement"})
        self.assertEqual(history._regular(path, 1024), raw)
        competing = path.with_name("competing.json")
        competing.write_bytes(b"competing publication")
        with self.assertRaises(FileExistsError):
            publish(competing, path)
        self.assertEqual(competing.read_bytes(), b"competing publication")
        self.assertEqual(history._regular(path, 1024), raw)
        alias = path.with_name("alias.json")
        os.link(path, alias)
        with self.assertRaisesRegex(ValueError, "exclusive_output_conflict"):
            supply._coarse_seal(self.root, path, value)

    def test_coarse_manifest_change_waits_without_touching_the_pending_origin(self):
        trial = "cb1_" + "e"*64
        row = research.append_trial(self.root, trial, dict(kind=supply.COARSE_KIND, state="READY",
                        scope="c"*64, members=["rg1_"+"d"*64]))
        before = (self.root/"records/qfthin_research.jsonl").read_bytes()
        request = dict(self.request, coarse={"block_size": 2})
        self.assertEqual(supply._coarse_locked(self.root, request, "a"*64), supply.COARSE_WAIT)
        self.assertEqual((self.root/"records/qfthin_research.jsonl").read_bytes(), before)
        self.assertEqual(list(supply._coarse_scan(self.root)), [row])
        self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"]["state"], "WAIT_COARSE_ORIGINAL_SCOPE")

    def _coarse_pending_before_seal(self):
        campaign = supply._read(self.root, self.request["campaign"])
        campaign["families"][0]["parameter_grid"]["lookback"] = ["2h", "4h"]
        request = dict(self.request, coarse={"block_size": 2},
                       campaign=self.pin(self.root / "campaign.json", campaign))
        request_sha = self.pin(self.root / supply.REQUEST, request)["sha256"]
        scope = supply.core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
        origin = supply._coarse_next(self.root, request, scope, request_sha, {}, campaign,
                                    supply._read(self.root, request["universe"]))
        base, plan = supply._coarse_plan(self.root, origin)
        self.assertEqual(len(plan["members"]), 2)
        profile = {"value": {"reserved_intervals": [], "comparison_sprint": {
            "state": "FROZEN_METHOD_NOT_RANKING",
            "data": {"sealed_interval_utc": ["2026-10-07T19:43:00Z", "2026-10-08T19:43:00Z"]},
        }}}
        return request, request_sha, origin, base, plan, profile

    def test_reserved_pending_ready_ends_without_starting_or_reading_market(self):
        self._check_reserved_pending_ready_replay(lambda _: None)

    def test_reserved_pending_replay_after_an_overlapping_reservation_is_added(self):
        self._check_reserved_pending_ready_replay(
            lambda value: value["reserved_intervals"].append("20261001-20261009"))

    def test_reserved_pending_replay_after_the_reservation_is_removed(self):
        self._check_reserved_pending_ready_replay(
            lambda value: value.pop("comparison_sprint"))

    def _check_reserved_pending_ready_replay(self, change_reservation):
        from producer import runtime_context_v1
        request, request_sha, origin, base, plan, profile = self._coarse_pending_before_seal()
        with (patch.object(supply.paths, "_profile_queue", return_value=[profile]),
              patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}),
              patch.object(history, "_build") as build):
            with patch.object(research, "append_trial", side_effect=OSError("before FAILED append")):
                with self.assertRaisesRegex(OSError, "before FAILED append"):
                    supply._coarse_locked(self.root, request, request_sha)
            first_failure = (base / supply.COARSE_RESERVED_FAILURE).read_bytes()
            self.assertEqual(supply._coarse_latest(self.root, origin), origin)
            change_reservation(profile["value"])
            with patch.object(supply, "_coarse_fine_handoff", return_value=supply.COARSE_WAIT):
                self.assertEqual(supply._coarse_locked(self.root, request, request_sha), supply.COARSE_WAIT)
                settled = list(supply._coarse_scan(self.root))
                self.assertEqual(supply._coarse_locked(self.root, request, request_sha), supply.COARSE_WAIT)
            build.assert_not_called()
        self.assertEqual((base / supply.COARSE_RESERVED_FAILURE).read_bytes(), first_failure)
        self.assertEqual(list(supply._coarse_scan(self.root)), settled)
        self.assertEqual([r["result"]["state"] for r in settled], ["READY", "FAILED"])
        latest = supply._coarse_latest(self.root, origin)
        self.assertEqual(latest["result"]["failure_kind"], "RESERVED_WINDOW")
        failure = supply._read(self.root, latest["result"]["failure"])
        self.assertEqual(failure["reserved_interval"], "2026-10-07T19:43:00Z/2026-10-08T19:43:00Z")
        self.assertEqual(failure["completed"], [])
        self.assertEqual(failure["unobserved"], sorted(plan["members"]))
        self.assertFalse((base / "RESULT.json").exists())

    def test_reserved_partial_pending_preserves_member_and_releases_new_scope(self):
        from producer import runtime_context_v1
        request, _, origin, base, plan, profile = self._coarse_pending_before_seal()
        binding = dict(kind=supply.COARSE_KIND, registration_record_id=origin["record_id"])
        research.append_trial(self.root, origin["experiment_id"], dict(binding, state="RUNNING"),
                              correction_of=origin["record_id"])
        trial = next(iter(plan["members"]))
        value = dict(candidate=trial, state="REJECT", trades=[], costs={})
        path = base / "members" / (trial + ".json")
        supply._coarse_seal(self.root, path, dict(binding, value=value, sha256=supply.core.digest(value)))
        original = path.read_bytes()
        campaign = supply._read(self.root, request["campaign"])
        campaign["campaign_id"] = "next-legal-window"
        campaign["split"]["windows"][0].update(start="2026-10-10T00:00:00Z", end="2026-10-15T00:00:00Z")
        request["campaign"] = self.pin(self.root / "next-campaign.json", campaign)
        template = supply._read(self.root, request["templates"]["BTCUSDT"])
        template["recipe_identity"]["timerange"] = "20261010-20261015"
        request["templates"] = {"BTCUSDT": self.pin(self.root / "next-template.json", template)}
        next_sha = self.pin(self.root / supply.REQUEST, request)["sha256"]
        reserved = {}

        def stop_at_legal_member(root, name, spec, **kwargs):
            self.assertNotIn(name, plan["members"])
            next_plan = supply._read(self.root, spec["inputs"]["plan"])
            self.assertIsNone(supply.paths.research_reserved_overlap(
                reserved, [history.generated_input_span(next_plan)]))
            raise RuntimeError("legal successor reached before market read")

        with (patch.object(supply.paths, "_profile_queue", return_value=[profile]),
              patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}),
              patch.object(history, "_build", side_effect=stop_at_legal_member) as build):
            reserved.update(supply.paths.research_reserved_windows(self.root))
            with self.assertRaisesRegex(RuntimeError, "legal successor reached before market read"):
                supply._coarse_locked(self.root, request, next_sha)
            build.assert_called_once()
        self.assertEqual(path.read_bytes(), original)
        latest = supply._coarse_latest(self.root, origin)
        self.assertEqual(latest["result"]["state"], "FAILED")
        failure = supply._read(self.root, latest["result"]["failure"])
        self.assertEqual([m["trial"] for m in failure["completed"]], [trial])
        self.assertEqual(failure["unobserved"], sorted(set(plan["members"]) - {trial}))
        pending = {}
        list(supply._coarse_rows(supply._coarse_scan(self.root), pending))
        self.assertNotIn(origin["experiment_id"], pending)
        new, = pending.values()
        self.assertNotEqual(new["result"]["scope"], origin["result"]["scope"])

    def test_opt_in_screen_receipt_resumes_without_rebuilding_native_inputs(self):
        request = dict(self.request, coarse={"block_size": 2, "screen_rejections": True})
        campaign = supply._read(self.root, request["campaign"])
        universe = supply._read(self.root, request["universe"])
        origin = supply._coarse_next(self.root, request, "a" * 64, "b" * 64, {}, campaign, universe)
        base, plan = supply._coarse_plan(self.root, origin)
        self.assertEqual(plan["screen_evaluator_sha256"], supply._screen_evaluator_sha256())
        self.assertTrue(plan["members"])
        file_hash = supply.core.file_hash

        def changed_funding_reader(path):
            if path == supply.research_funding_clock.__file__:
                return "0" * 64
            return file_hash(path)

        with patch.object(supply.core, "file_hash", side_effect=changed_funding_reader):
            with self.assertRaisesRegex(ValueError, "coarse_screen_evaluator_changed"):
                supply._coarse_result(self.root, origin, base, plan)
        self.assertEqual(supply._coarse_latest(self.root, origin)["result"]["state"], "READY")
        self.assertFalse((base / "resource_attempts").exists())
        for trial, spec in plan["members"].items():
            path = base / "screened" / (trial + ".json")
            verdict = dict(state="INSUFFICIENT", net_usdt="0", trades=0, clocks_sha256="1" * 64)
            document = dict(schema="coarse_screen_receipt/v1", registration_record_id=origin["record_id"],
                            trial=trial, plan_sha256=supply.core.digest(spec),
                            evaluator_sha256=plan["screen_evaluator_sha256"], verdict=verdict)
            supply._coarse_seal(self.root, path, document)
        original = path.read_bytes()
        path.write_bytes(original.replace(b'"evaluator_sha256":"', b'"evaluator_sha256":"0', 1))
        with patch.object(history, "_build") as prepare:
            with self.assertRaisesRegex(ValueError, "coarse_screen_receipt_changed"):
                supply._coarse_result(self.root, origin, base, plan)
            self.assertFalse((base / "RESULT.json").exists())
            path.write_bytes(original)
            with patch.object(supply.core, "file_hash", side_effect=changed_funding_reader):
                terminal = supply._coarse_result(self.root, origin, base, plan)
            prepare.assert_not_called()
        self.assertEqual(terminal["result"]["state"], "DECIDED")
        result = json.loads((base / "RESULT.json").read_bytes())
        self.assertEqual(result["members"], [])
        self.assertEqual(result["advance"], [])
        self.assertEqual({row["trial"] for row in result["screened"]}, set(plan["members"]))

    def test_coarse_prefix_reader_does_not_hold_the_original_append_lock(self):
        original = research.append_trial(self.root, "probe1", {"test": 1})
        prefix = supply._coarse_scan(self.root)
        self.assertEqual(next(prefix), original)
        final = research.append_trial(self.root, "probe2", {"test": 2})
        self.assertEqual(list(prefix), [])
        self.assertEqual(list(supply._coarse_scan(self.root)), [original, final])

    def _closed_coarse_scope(self, survivors=1):
        request = dict(self.request, coarse={"block_size": 2})
        campaign = supply._read(self.root, request["campaign"])
        settings = campaign["families"][0]["parameter_grid"]
        settings.update(threshold=[.01,.02,.03,.04])
        campaign["families"][0]["expression"]["args"][1]["value"] = {"param":"threshold"}
        campaign["selection"].update(minimum_trades=2, maximum_survivors=survivors)
        request["campaign"] = self.pin(self.root/"campaign.json", campaign)
        universe = supply._read(self.root, request["universe"])
        request_sha = "e"*64
        scope = supply.core.digest([request_sha, os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
        candidates = []
        for profits in [("1","-2"),("4","3")]:
            current = supply.core.load(self.root/supply.SCAN_STATE,{})
            origin = supply._coarse_next(self.root, request, scope, request_sha, current, campaign, universe)
            base, plan = supply._coarse_plan(self.root, origin)
            name = origin["experiment_id"]
            binding = dict(kind=supply.COARSE_KIND,registration_record_id=origin["record_id"])
            running = research.append_trial(self.root,name,dict(binding,state="RUNNING"),
                                            correction_of=origin["record_id"])
            members = []
            for trial, net in zip(plan["members"], profits, strict=True):
                state = "ADVANCE" if not net.startswith("-") else "REJECT"
                value = dict(candidate=trial,state=state,costs={"net_usdt":net},trades=[{},{}])
                member = supply._coarse_seal(self.root,base/"members"/(trial+".json"),
                    dict(registration_record_id=origin["record_id"], value=value,sha256=supply.core.digest(value)))
                members.append(dict(trial=trial,state=state,costs=value["costs"],trades=2,
                                    path=member["path"],sha256=member["sha256"]))
            summary = dict(members=members,rejected=[],ranking_eligible=False,
                           advance=[m["trial"] for m in members if m["state"]=="ADVANCE"])
            output = supply._coarse_seal(self.root,base/"RESULT.json",summary)
            result = research.append_trial(self.root,name,dict(binding,state="RESULT",output=output),
                                           correction_of=running["record_id"])
            decision = research.append_trial(self.root,name,dict(binding,state="DECIDED",result=result["record_id"]),
                                             correction_of=result["record_id"])
            candidates.extend((member,decision) for member in members)
        return request, request_sha, sorted(candidates, key=lambda item: int(item[0]["costs"]["net_usdt"]),
                                            reverse=True)[:survivors]

    def test_terminal_coarse_rank_registers_one_original_fine_repeat_and_recovers(self):
        from producer import runtime_context_v1
        request, request_sha, [(winner, decision)] = self._closed_coarse_scope()
        atomic = supply.core.atomic
        def fail_marker(path,value):
            if path == self.root/supply.SCAN_STATE:
                raise OSError("after_READY_before_scan_marker")
            return atomic(path,value)

        with (patch.object(runtime_context_v1,"execution_guard",return_value={"ok":True}),
              patch.object(supply.core,"atomic",side_effect=fail_marker)):
            with self.assertRaisesRegex(OSError,"after_READY"):
                supply._coarse_locked(self.root,request,request_sha)
        rows = list(supply._coarse_scan(self.root))
        registered, = [r for r in rows if r["result"].get("kind")==research.OFFLINE_BATCH_KIND]
        self.assertEqual(registered["experiment_id"],winner["trial"])
        spec = registered["result"]["spec"]
        plan = supply._read(self.root,spec["inputs"]["plan"])
        self.assertFalse(plan["counts_as_new_hypothesis"])
        parent = Path(spec["inputs"]["plan"]["path"]).parent
        self.assertEqual(json.loads((parent/"FINE_SOURCE.json").read_bytes())["block_decision"],
                         decision["record_id"])
        picked = research.next_registered_evaluation(self.root)
        self.assertEqual(picked["registration_record_id"],registered["record_id"])

        with patch.object(runtime_context_v1,"execution_guard",return_value={"ok":True}):
            self.assertEqual(supply._coarse_locked(self.root,request,request_sha),supply.SCAN_ADVANCED)
            self.assertIsNone(supply._coarse_locked(self.root,request,request_sha))
        self.assertEqual(list(supply._coarse_scan(self.root)),rows)
        note = supply.core.state_locked(self.root)["nr_evaluation"]
        self.assertEqual((note["selected"],note["registered"],note["ranking_eligible"]),(1,0,False))
        self.assertEqual(note["settled_blocks"], {"DECIDED": 2, "FAILED": 0})

    def test_changed_coarse_member_cannot_publish_a_fine_READY(self):
        from producer import runtime_context_v1
        request, request_sha, winners = self._closed_coarse_scope(survivors=2)
        body = Path(winners[1][0]["path"])
        original = body.read_bytes()
        body.write_bytes(original.replace(b'"net_usdt":"3"',b'"net_usdt":"5"',1))
        self.assertNotEqual(body.read_bytes(), original)
        before = list(supply._coarse_scan(self.root))
        with patch.object(runtime_context_v1,"execution_guard",return_value={"ok":True}):
            with self.assertRaisesRegex(ValueError,"historical_input_changed"):
                supply._coarse_locked(self.root,request,request_sha)
        self.assertEqual(list(supply._coarse_scan(self.root)),before)
        self.assertNotIn("fine_handoff_complete",supply.core.load(self.root/supply.SCAN_STATE,{}))

    @offline_network()
    def test_terminal_scope_switches_to_its_frozen_successor_once(self):
        from producer import runtime_context_v1
        campaign = supply._read(self.root, self.request["campaign"])
        campaign["campaign_id"] = "distinct-scope"
        following = dict(self.request, coarse={"block_size": 2},
            campaign=self.pin(self.root/"next-campaign.json", campaign))
        pin = self.pin(self.root/"next-request.json", following)
        current = dict(self.request, coarse={"block_size": 2}, successor_request=pin)
        pointer = self.root/supply.REQUEST
        original = self.pin(pointer, current)
        scope = supply.core.digest([original["sha256"], os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")])
        self.pin(self.root/supply.SCAN_STATE,
                 dict(scope=scope, stop="FROZEN_CAMPAIGN_SCANNED", fine_handoff_complete=True))
        with patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}):
            with patch.object(research, "next_registered_evaluation", return_value={"state":"READY"}):
                self.assertIsNone(supply.refill(self.root))
                self.assertEqual(supply.core.file_hash(pointer), original["sha256"])
            self.pin(self.root/"state/research_control.json",dict(schema_version=1,pause_new=True,pause_upload=False))
            self.assertIsNone(supply.refill(self.root))
            self.assertEqual(supply.core.file_hash(pointer), original["sha256"])
            self.pin(self.root/"state/research_control.json",dict(schema_version=1,pause_new=False,pause_upload=False))
            raw = Path(pin["path"]).read_bytes()
            Path(pin["path"]).write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError,"historical_input_changed"):
                supply.refill(self.root)
            self.assertEqual(supply.core.file_hash(pointer), original["sha256"])
            original_pin = supply._pin
            def changed_after_check(candidate, *, limit):
                if candidate == pin:
                    return Path(pin["path"])
                return original_pin(candidate, limit=limit)
            with patch.object(supply, "_pin", side_effect=changed_after_check):
                with self.assertRaisesRegex(ValueError,"historical_input_changed"):
                    supply.refill(self.root)
            self.assertEqual(supply.core.file_hash(pointer), original["sha256"])
            Path(pin["path"]).write_bytes(raw)
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual(supply.core.load(pointer), following)
        ref = supply.core.state_locked(self.root)["nr_evaluation"]
        self.assertEqual(ref,dict(state="COARSE_SUCCESSOR_ACTIVATED",previous_scope=scope,
                                  request_sha256=supply.core.file_hash(pointer)))
        self.assertNotIn("successor_request",supply.core.load(pointer))
        self.assertEqual(list(supply._coarse_scan(self.root)),[])

    def test_native_cursor_keeps_exact_membership_beyond_the_state_file_bound(self):
        scope = "c" * 64
        identities = ["rg1_" + sha256(str(i).encode()).hexdigest() for i in range(30_000)]

        def cursor(count):
            return dict(schema=supply.GENERATOR_CURSOR, fingerprint="d" * 64, next_index=count,
                        scanned_total=count, emitted_total=count, seen_trial_ids=identities[:count])

        prior = cursor(7000)  # A still readable cursor from the older resident.
        self.assertLess(len(supply.core.canonical(prior)), supply.core.MAX_STATE)
        self.assertGreater(len(supply.core.canonical(cursor(7500))), supply.core.MAX_STATE)
        for end in (7500, 8192, 16_384, 24_576, 30_000):
            start = prior["emitted_total"]
            page = dict(next_cursor=cursor(end),
                        candidates=[dict(trial_id=key) for key in identities[start:end]])
            previous_chunks = prior.get("membership_chunks", [])
            sealed = supply._store_cursor(self.root, scope, prior, page)
            self.assertEqual(sealed["membership_chunks"][:len(previous_chunks)], previous_chunks)
            self.assertLess(len(supply.core.canonical(sealed)), supply.core.MAX_STATE)
            supply.core.atomic(self.root / supply.SCAN_STATE, sealed)
            prior = supply.core.load(self.root / supply.SCAN_STATE)
            recovered = supply._restore_cursor(self.root, scope, prior)
            self.assertEqual(recovered, cursor(end))

    def test_membership_corruption_never_resumes_with_partial_dedup(self):
        scope = "c" * 64
        keys = ["rg1_" + sha256(str(i).encode()).hexdigest() for i in range(4)]
        next_cursor = dict(schema=supply.GENERATOR_CURSOR, fingerprint="d" * 64, next_index=4,
                           scanned_total=4, emitted_total=4, seen_trial_ids=keys)
        page = dict(next_cursor=next_cursor, candidates=[dict(trial_id=key) for key in keys])
        with patch.object(supply, "MEMBERS_PER_CHUNK", 4):
            sealed = supply._store_cursor(self.root, scope, None, page)
            path = supply._membership_path(self.root, scope, sealed["membership_chunks"][0])
            path.write_bytes(b"\x00" * path.stat().st_size)
            with self.assertRaisesRegex(ValueError, "generated_history_membership_changed"):
                supply._restore_cursor(self.root, scope, sealed)

    def test_refill_recovers_a_sealed_chunk_when_cursor_publication_is_interrupted(self):
        spec = json.loads((self.root / "campaign.json").read_bytes())
        family = spec["families"][0]
        family["expression"]["args"][1]["value"] = {"param": "threshold"}
        family["parameter_grid"]["threshold"] = [.001, .002, .003]
        request = dict(self.request, campaign=self.pin(self.root / "campaign.json", spec), templates={})
        self.pin(self.root / supply.REQUEST, request)
        state_path = self.root / supply.SCAN_STATE
        with (patch.object(research, "_joint_once_loopback"),
              patch.object(supply, "MEMBERS_PER_CHUNK", 2)):
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            before = state_path.read_bytes()
            with patch.object(supply.core, "atomic", side_effect=OSError("interrupted cursor")):
                with self.assertRaisesRegex(OSError, "interrupted cursor"):
                    supply.refill(self.root)
            self.assertEqual(state_path.read_bytes(), before)
            block, = list((self.root / "state/native_generated_members").glob("*/*.bin"))
            contents = block.read_bytes()
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual(block.read_bytes(), contents)
            self.assertEqual(supply.core.load(state_path)["emitted"], 2)
            checkpoint = state_path.read_bytes()
            block.unlink()
            with self.assertRaises(FileNotFoundError):
                supply.refill(self.root)
            self.assertEqual(state_path.read_bytes(), checkpoint)
            self.assertFalse((self.root / "records/qfthin_research.jsonl").exists())

    def test_native_ready_is_durable_and_not_repeated(self):
        with patch.object(research, "_joint_once_loopback"):
            row = supply.refill(self.root)
            selected = research.next_registered_evaluation(self.root)
            self.assertEqual(selected["registration_record_id"], row["record_id"])
            journal = self.root / "records/qfthin_research.jsonl"
            before = journal.read_bytes()
            self.assertIsNone(supply.refill(self.root))
            (self.root/supply.SCAN_STATE).unlink()
            self.assertIsNone(supply.refill(self.root))
            self.assertEqual(journal.read_bytes(), before)

    def test_recovery_reuses_frozen_candidate_after_failed_ready_append(self):
        with patch.object(research, "_joint_once_loopback"):
            with patch.object(research, "append_trial", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    supply.refill(self.root)
            frozen, = list(self.root.glob("records/*/generated/*/plan.json"))
            raw = frozen.read_bytes()
            row = supply.refill(self.root)
            self.assertEqual(frozen.read_bytes(), raw)
            self.assertEqual(row["result"]["state"], "READY")

    def test_recovery_reuses_candidate_and_plan_sealed_before_provenance_fields(self):
        with patch.object(research, "_joint_once_loopback"):
            with patch.object(research, "append_trial", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    supply.refill(self.root)

            candidate, = self.root.glob("records/*/generated/*/candidate.json")
            plan, = self.root.glob("records/*/generated/*/plan.json")
            legacy_candidate = supply.core.load(candidate)
            for field in ("family_id", "source_ref", "family_provenance"):
                legacy_candidate.pop(field, None)
            legacy_plan = supply.core.load(plan)
            legacy_plan["generated_candidate"] = self.pin(candidate, legacy_candidate)
            expected_plan_pin = self.pin(plan, legacy_plan)
            original = (candidate.read_bytes(), plan.read_bytes())

            row = supply.refill(self.root)

        self.assertEqual(row["result"]["state"], "READY")
        self.assertEqual(row["result"]["spec"]["inputs"]["plan"], expected_plan_pin)
        self.assertEqual((candidate.read_bytes(), plan.read_bytes()), original)

    def test_mutated_frozen_bars_never_enter_ready(self):
        (self.root/"market/futures/BTC_USDT_USDT-1h-futures.json.gz").write_bytes(b"changed")
        with patch.object(research, "_joint_once_loopback"):
            self.assertIsNone(supply.refill(self.root))
            recorded = supply.core.load(self.root/supply.SCAN_STATE, {})
            self.assertEqual(recorded["last_rejected"]["reason"], "historical_input_changed")
            self.assertIsNone(supply.refill(self.root))
        self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())
        self.assertEqual(supply.core.load(self.root/supply.SCAN_STATE, {}), recorded)

    def test_temporarily_missing_input_is_retried_under_the_same_request(self):
        bar = self.root/"market/futures/BTC_USDT_USDT-1h-futures.json.gz"
        funding = next((self.root/"market/public-funding/BTCUSDT").glob("*.json"))
        with patch.object(research, "_joint_once_loopback"):
            for path in (bar, funding):
                held = path.read_bytes()
                path.unlink()
                with patch.object(history, "pinned_sources", wraps=history.pinned_sources) as sources:
                    with self.assertRaises(FileNotFoundError):
                        supply.refill(self.root)
                    sources.assert_not_called()
                self.assertFalse((self.root/supply.SCAN_STATE).exists())
                path.write_bytes(held)
            self.assertEqual(supply.refill(self.root)["result"]["state"], "READY")

    def test_pause_seen_at_either_publication_boundary_keeps_the_candidate(self):
        real_control = supply.core.control
        with patch.object(research, "_joint_once_loopback"):
            for pause_read in (2, 3):
                with self.subTest(pause_read=pause_read):
                    count = 0

                    def control(root):
                        nonlocal count
                        count += 1
                        return dict(real_control(root), pause_new=count == pause_read)

                    with patch.object(supply.core, "control", side_effect=control):
                        self.assertIsNone(supply.refill(self.root))
                    self.assertFalse((self.root/supply.SCAN_STATE).exists())
                    self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())
            self.assertEqual(supply.refill(self.root)["result"]["state"], "READY")

    def test_bad_rule_recipe_is_not_registered(self):
        path = self.root/"template.json"
        value = json.loads(path.read_bytes())
        value["prediction_cache"] = {}
        self.request["templates"]["BTCUSDT"] = self.pin(path, value)
        self.pin(self.root/supply.REQUEST, self.request)
        with patch.object(research, "_joint_once_loopback"):
            self.assertIsNone(supply.refill(self.root))
        scan = supply.core.load(self.root/supply.SCAN_STATE, {})
        self.assertEqual(scan["last_rejected"]["reason"], "generated_history_template_recipe")
        self.assertEqual(scan["rejected_count"], 1)
        self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())

    def test_failed_original_trial_stops_automatic_supply(self):
        from producer import runtime_context_v1

        with patch.object(research, "_joint_once_loopback"):
            row = supply.refill(self.root)
            trial = row["experiment_id"]
            with patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}), \
                    patch.object(research, "_offline_evaluate", side_effect=ValueError("isolated_child_failure")):
                attempt = research.run_registered_batch(self.root, [trial])
            self.assertEqual(attempt["experiments"][0]["state"], "FAILED")
            self.assertIsNone(supply.refill(self.root))
            scan = supply.core.load(self.root/supply.SCAN_STATE, {})
            self.assertEqual(scan["stop"], "GENERATED_TRIAL_FAILED")
            self.assertEqual(scan["failed_trial"], trial)
            self.assertIsNone(scan["last_trial"])

    def test_journal_recovers_failed_trial_when_cursor_write_never_happened(self):
        from producer import runtime_context_v1

        real_atomic = supply.core.atomic

        def skip_cursor(path, value):
            if path == self.root/supply.SCAN_STATE:
                raise OSError("interrupted_after_ready")
            return real_atomic(path, value)

        with patch.object(research, "_joint_once_loopback"):
            with patch.object(supply.core, "atomic", side_effect=skip_cursor):
                with self.assertRaisesRegex(OSError, "interrupted_after_ready"):
                    supply.refill(self.root)
            self.assertFalse((self.root/supply.SCAN_STATE).exists())
            trial = research.next_registered_evaluation(self.root)["experiment_id"]
            with patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}), \
                    patch.object(research, "_offline_evaluate", side_effect=ValueError("child_failed")):
                outcome = research.run_registered_batch(self.root, [trial])
            self.assertEqual(outcome["experiments"][0]["state"], "FAILED")
            self.assertIsNone(supply.refill(self.root))
            cached = supply.core.load(self.root/supply.SCAN_STATE, {})
            self.assertEqual((cached["stop"], cached["failed_trial"]), ("GENERATED_TRIAL_FAILED", trial))
            (self.root/supply.SCAN_STATE).unlink()
            self.assertIsNone(supply.refill(self.root))
            self.assertEqual(supply.core.load(self.root/supply.SCAN_STATE, {}), cached)

    def test_resident_reports_missing_input_and_consumes_it_once_back(self):
        import loop
        bar = self.root/"market/futures/BTC_USDT_USDT-1h-futures.json.gz"
        held = bar.read_bytes()
        bar.unlink()
        with patch.object(research, "_joint_once_loopback"), patch.object(
                research, "register_nr_feedback_diagnostic", return_value=None):
            self.assertIsNone(loop._native_registered_evaluation(self.root))
            self.assertEqual(supply.core.state_locked(self.root)["nr_evaluation"],
                             {"state":"WAIT_GENERATED_INPUT","file":bar.name})
            bar.write_bytes(held)
            with patch.object(loop, "guardrails", return_value={"ok":False}):
                self.assertIsNone(loop._native_registered_evaluation(self.root))
            self.assertEqual(research.next_registered_evaluation(self.root)["state"], "READY")

    def test_backup_snapshot_gate_prevents_preflight_and_registration(self):
        import fcntl

        gate = self.root/"state/.core-snapshot-gate.lock"
        with gate.open("wb") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with patch.object(research, "_joint_once_loopback"), patch.object(
                    supply, "_prepare", wraps=supply._prepare) as prepare:
                self.assertIsNone(supply.refill(self.root))
                prepare.assert_not_called()
                self.assertFalse((self.root/supply.SCAN_STATE).exists())

    def test_resident_reaches_supported_later_page_before_waiting(self):
        import loop
        from producer import runtime_context_v1

        campaign_path = self.root/"campaign.json"
        spec = json.loads(campaign_path.read_bytes())
        spec["families"][0]["parameter_grid"]["lookback"] = ["12h", "6h"]
        self.request["campaign"] = self.pin(campaign_path, spec)
        self.pin(self.root/supply.REQUEST, self.request)
        waits = []
        self_test = self

        class StopAfterFirstWait:
            def is_set(self):
                return bool(waits)

            def wait(self, seconds):
                # The first legitimate wait is resource admission after the supported page.
                ready = research.next_registered_evaluation(self_test.root)
                self_test.assertIsNotNone(ready)
                waits.append(seconds)

        with patch.object(research, "_joint_once_loopback"), patch.object(
                research, "register_nr_feedback_diagnostic", return_value=None), patch.object(
                runtime_context_v1, "native_mode", return_value=True), patch.object(
                runtime_context_v1, "bootstrap_native"), patch.object(
                runtime_context_v1, "native_policy"), patch.object(
                loop, "_native_before_registered", return_value=(None,None)) as before, patch.object(
                loop, "_native_after_registered", return_value="WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED") as after, patch.object(
                loop, "guardrails", return_value={"ok":False}):
            loop.native_resident(self.root, research_only=True, stop=StopAfterFirstWait())
        self.assertEqual(waits, [30])
        self.assertEqual(before.call_count, 2)
        self.assertEqual(after.call_count, 2)
        final = supply.core.load(self.root/supply.SCAN_STATE, {})
        self.assertEqual((final["scanned"],final["unmatched_count"],final["stop"]), (2,1,"SOURCE_SPACE_SCANNED"))

    def test_native_iteration_preserves_reader_priority_and_real_waits(self):
        import loop
        from producer import runtime_context_v1

        with patch.object(runtime_context_v1, "native_policy"), patch.object(
                loop, "_native_before_registered", return_value=("WAIT_RECOVERY",None)), patch.object(
                supply, "refill", wraps=supply.refill) as scan:
            self.assertEqual(loop.native_iteration(self.root), "WAIT_RECOVERY")
            scan.assert_not_called()
        with patch.object(runtime_context_v1, "native_policy"), patch.object(
                loop, "_native_before_registered", return_value=(None,None)), patch.object(
                loop, "_native_registered_evaluation", return_value=supply.SCAN_ADVANCED), patch.object(
                loop, "_native_after_registered", return_value="WAIT_RESULT_DELIVERY_POLICY"):
            self.assertEqual(loop.native_iteration(self.root), "WAIT_RESULT_DELIVERY_POLICY")

    def test_paused_or_signing_loop_cannot_offer_a_candidate(self):
        with patch.object(research, "_joint_once_loopback"):
            with patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="0"):
                self.assertIsNone(supply.refill(self.root))
            self.pin(self.root/"state/research_control.json",
                     dict(schema_version=1, pause_new=True, pause_upload=False))
            self.assertIsNone(supply.refill(self.root))
            self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())
