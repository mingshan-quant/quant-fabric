"""Exercise the actual host and backup together. Only the Docker command boundary is synthetic."""
import ast
import errno
import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import stat
import subprocess
import sys
import unittest
from unittest.mock import patch

# Stage A projects these two existing fixtures into tests/ while this
# regression stays under tests/research/. Support independent collection.
projected_tests = Path(__file__).resolve().parents[1]
if (projected_tests / "test_macos_backup_v1.py").is_file():
    sys.path.insert(0, str(projected_tests))
import test_macos_backup_v1 as T
import test_native_history_host_monitor as H

B = T.B


class CaptureBoundary(unittest.TestCase):
    def setUp(self):
        self.case = T.Backups()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.root = self.case.root
        self.host = self.root / "host"
        # Support the deployed pre-default test helper as well as the repository's helper.
        # This stand-in exists only while creating the synthetic Docker descriptor.
        with patch.object(B, "RESEARCH_CONTAINER_NANO_CPUS", 2_000_000_000, create=True):
            data = self.case.paired()
        self.source, self.plist, config, self.engine = data[0], data[4], data[5], data[7]
        budget = dict(memory_bytes=2684354560, nano_cpus=2_000_000_000)
        config["guest_env"]["QF_RESEARCH_RESOURCES"] = T.json.dumps(budget)
        self.engine.value["Config"]["Env"].append("QF_RESEARCH_RESOURCES=" + T.json.dumps(budget))
        self.engine.value["HostConfig"].update(Memory=budget["memory_bytes"], NanoCpus=budget["nano_cpus"])
        self.directory = self.root / "backups"
        self.current = self.directory / "LATEST_VERIFIED.json"
        self.run_state = self.directory / "RUN_STATE.json"
        self.state = self.host / "runtime-state/HOST_STATE.json"
        self.stage = self.root / "isolated"
        self.stage.mkdir()
        self.archive = self.stage / "archive.tar.gz"
        self.module = self.host / "native_history_host.py"
        raw = Path(H.H.__file__).read_bytes()
        self.module.write_bytes(raw)
        config["guest_env"]["QF_NATIVE_HISTORY_HOST"] = "1"
        config["native_history"] = dict(module=dict(filename=self.module.name, bytes=len(raw), sha256=B.sha(raw)))
        (self.host / "RESIDENT_FIXED.json").write_bytes(B.wire(config))
        service = plistlib.loads(self.plist.read_bytes())
        service["ProgramArguments"][-1] = B.sha(B.wire(config))
        self.plist.write_bytes(plistlib.dumps(service))
        self.history = H.HostCustody()
        with patch.object(H.H, "__file__", str(self.module)):
            self.history.setup_monitor()
        self.history.state.update(container_id=self.engine.value["Id"])
        self.history.monitor.persist = lambda state: self.state.write_bytes(B.wire(state))
        self.events = []
        self.on_capture = self.on_restore = lambda: None

    def initialize(self):
        old = B.once(self.plist, self.directory, self.engine)
        self.assertEqual(old["state"], "VERIFIED")
        return self.current.read_bytes()

    def step(self):
        self.history.tick()
        child = self.history.engine.created
        if child and child["State"]["Running"]:
            self.engine.shared[H.CID] = [dict(Name="data-vol", Destination="/qf/runtime/records/job/native_history", RW=True)]
        else:
            self.engine.shared.pop(H.CID, None)
        return self.history.state["native_history"]["phase"]

    def finish_job(self):
        self.history.engine.created["State"].update(Status="exited", Running=False)
        self.assertEqual(self.step(), "EXITED_PUBLISHED")

    def runner(self, argv, **kwargs):
        def answer(value=None):
            return subprocess.CompletedProcess(argv, 0, B.wire(value) if value is not None else b"", b"")
        if (argv[3:7] == ["inspect", "--type", "container", "--format"] and argv[-1] == H.CID
                and "com.quant-fabric.native-history.request" in argv[-2]):
            child = self.history.engine.created
            status = child["State"]["Status"] if child else "running"
            status = getattr(self, "actual_status", status)
            if status == "missing":
                return subprocess.CompletedProcess(argv, 1, b"", b"unknown")
            fields = [H.CID, status, status == "running", False, False,
                      "QF_NATIVE_HISTORY_HOST_V1", "b"*64, getattr(self, "bound_request", "f"*64)]
            if ".Created" in argv[-2]:
                state = child["State"]
                fields[2:5] = [state["Running"], state["Restarting"], state["Dead"]]
                fields.extend([child["Name"], child["Created"],
                    child["Config"]["Labels"]["com.quant-fabric.native-history.source"],
                    state["Pid"], state["StartedAt"], state["FinishedAt"], state["Paused"], state["OOMKilled"],
                    child["RestartCount"], child["HostConfig"]["RestartPolicy"]["Name"],
                    child["HostConfig"]["AutoRemove"], state["Error"] != "", state["ExitCode"]])
            elif ".State.Error" in argv[-2]:
                state = child["State"]
                fields.extend([state["Pid"], state["StartedAt"], state["Paused"], state["OOMKilled"],
                               child["RestartCount"], state["Error"], child["HostConfig"]["RestartPolicy"]["Name"],
                               child["HostConfig"]["AutoRemove"], state["ExitCode"], state["FinishedAt"]])
            return answer(fields)
        if argv[3:7] == ["volume", "inspect", "--format", "{{.Name}}"]:
            name = argv[-1]
            if name in self.engine.volumes:
                return subprocess.CompletedProcess(argv, 0, (name + "\n").encode(), b"")
            return subprocess.CompletedProcess(argv, 1, b"", ("No such volume: " + name).encode())
        if (argv[3:6] == ["inspect", "--type", "container"] and argv[-1].startswith("qf-backup-")
                and argv[-1] not in self.engine.created_init):
            return subprocess.CompletedProcess(argv, 1, b"", ("No such container: " + argv[-1]).encode())
        if "qf.backup.purpose=capture" in argv and "proof=capture_guest_archive" in argv[-1]:
            self.events.append("capture")
            with patch.object(B, "core_modules", return_value=(T.S, T.F)):
                value = B.capture_guest_archive(self.source, self.archive)
            self.on_capture()
            return answer(value)
        if "qf.backup.purpose=restore" in argv and "proof=restore_guest_archive" in argv[-1]:
            self.events.append("restore")
            self.on_restore()
            with patch.object(B, "core_modules", return_value=(T.S, T.F)):
                return answer(B.restore_guest_archive(self.archive, B.guest_archive_pin(self.archive),
                                                      self.stage / "restored"))
        if "qf.backup.purpose=transfer" in argv:
            self.events.append("transfer")
            line = next(s.strip() for s in argv[-1].splitlines() if s.strip().startswith("guest_archive_range(Path("))
            pin, offset = map(ast.literal_eval, ast.parse(line).body[0].value.args[1:3])
            B.guest_archive_range(self.archive, pin, offset, kwargs["stdout"])
            return answer()
        return self.engine(argv, **kwargs)

    def attempt(self):
        return B.once(self.plist, self.directory, self.runner, guest_stage=True)

    def check_single_start(self):
        self.assertEqual((self.history.count("create"), self.history.count("start")), (1, 1))
        self.assertEqual(self.history.engine.created["Id"], H.CID)

    def test_backup_first_preserves_cid_releases_before_restore(self):
        old = self.initialize()
        phases = []
        def before_early_check():
            phases.extend((self.step(), self.step()))
        def restore():
            phases.append(self.step())
            self.finish_job()
        self.on_capture, self.on_restore = before_early_check, restore
        result = self.attempt()
        self.assertEqual((result["state"], result.get("reason")), ("VERIFIED", None))
        self.assertEqual(phases, ["CREATED", "CREATED", "START_REQUESTED"])
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.assertEqual(result["guest_restore"]["state"], "RESTORE_VERIFIED")
        self.assertNotEqual(self.current.read_bytes(), old)
        self.assertNotIn("_history_release", result["instance"])
        self.check_single_start()

    def test_history_first_preserves_checkpoint_through_start_and_retries(self):
        old = self.initialize()
        checkpoint = self.run_state.read_bytes()
        original = self.history.monitor.call
        replies = []
        def starting(args, **kwargs):
            if args[0] == "start":
                replies.append(self.attempt()["state"])
            return original(args, **kwargs)
        self.history.monitor.call = starting
        self.assertEqual(self.step(), "START_REQUESTED")
        self.assertEqual(replies, ["WAIT_BUSY"])
        self.assertEqual(self.attempt()["state"], "WAIT_BUSY")
        self.assertEqual(self.events, [])
        self.assertEqual((old, checkpoint), (self.current.read_bytes(), self.run_state.read_bytes()))
        self.finish_job()
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.check_single_start()

    def test_no_replay_after_ambiguous_history_start(self):
        self.history.engine.start_timeout = True
        self.assertEqual(self.step(), "START_INTENT")
        self.history.engine.start_timeout = False
        self.assertEqual(self.step(), "START_INTENT")
        self.check_single_start()
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertFalse(self.run_state.exists())

    def test_backup_interrupt_releases_original_history_without_second_capture(self):
        old = self.initialize()
        at_cut = []
        def interrupt():
            at_cut.append(self.step())
            raise KeyboardInterrupt
        self.on_capture = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.attempt()
        self.assertEqual(at_cut, ["CREATED"])
        self.assertEqual(B.decode(self.run_state.read_bytes())["state"], "INTENT")
        self.assertEqual(self.current.read_bytes(), old)
        self.assertEqual(self.step(), "START_REQUESTED")
        self.finish_job()
        with self.assertRaisesRegex(B.Refusal, "PRIOR_UNKNOWN_INSPECT_ONLY"):
            self.attempt()
        self.assertEqual(self.events, ["capture"])
        self.check_single_start()

    def test_same_volume_outsider_never_exempt(self):
        old = self.initialize()
        def untrusted():
            self.engine.shared["e"*64] = [dict(Name="data-vol", Destination="/qf/runtime/records/job/native_history", RW=True)]
        self.on_capture = untrusted
        result = self.attempt()
        self.assertEqual((result["state"], result.get("reason")), ("FAILED", "OTHER_DATA_WRITER"))
        self.assertEqual(self.events, ["capture"])
        self.assertEqual(self.current.read_bytes(), old)

    def test_readonly_observer_still_allowed(self):
        def readonly():
            self.engine.shared["d"*64] = [dict(Name="data-vol", Destination="/read", RW=False)]
        self.on_capture = readonly
        self.assertEqual(self.attempt()["state"], "VERIFIED")

    def test_mount_unknown_still_refused(self):
        old = self.initialize()
        self.on_capture = lambda: self.engine.shared.update({"e"*64:[dict(Name="data-vol")]})
        result = self.attempt()
        self.assertEqual(result.get("reason"), "DATA_WRITER_MOUNTS_CHANGED")
        self.assertEqual(self.current.read_bytes(), old)

    def replace(self):
        old = self.host.with_name("replaced")
        self.host.rename(old)
        shutil.copytree(old, self.host)

    def test_identical_replacement_does_not_steal_held_gate(self):
        old = self.initialize()
        self.on_capture = self.replace
        result = self.attempt()
        self.assertEqual(result.get("reason"), "HISTORY_START_GATE_CHANGED")
        self.assertEqual(self.current.read_bytes(), old)
        self.assertEqual(self.events, ["capture"])

    def test_changed_history_release_blocks_start(self):
        self.replace()
        self.step()
        self.assertEqual(self.history.count("start"), 0)
        self.assertEqual(self.history.state["native_history"]["reason"], "history_start_gate_changed")

    def test_unavailable_gate_fails_closed_then_retries_once(self):
        real = fcntl.flock
        def unavailable(fd, mode):
            if isinstance(fd, int) and stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError(errno.ENOTSUP, "no locking")
            return real(fd, mode)
        with patch.object(fcntl, "flock", unavailable):
            with self.assertRaises(OSError):
                self.attempt()
            self.step()
            self.assertEqual(self.history.count("start"), 0)
        self.assertEqual(self.events, [])
        self.assertEqual(self.step(), "START_REQUESTED")
        self.check_single_start()

    def test_mismatched_module_does_not_enter_capture(self):
        self.module.write_bytes(self.module.read_bytes() + b"\n")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_PAIR"):
            self.attempt()
        self.assertEqual(self.events, [])

    def test_inside_both_real_snapshot_fences_and_after_release(self):
        original = B.file_snapshot
        events = []
        runtime = self.source / "runtime"
        def capture(*args, **kwargs):
            for name in (".core-snapshot-gate.lock", ".core-snapshot.lock"):
                with (runtime / "state" / name).open("rb") as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            events.append(self.step())
            return original(*args, **kwargs)
        def gap():
            with B.snapshot_boundary(runtime, timeout=0):
                pass
            events.append(self.step())
        self.on_capture = gap
        with patch.object(B, "file_snapshot", side_effect=capture):
            result = self.attempt()
        self.assertEqual((result["state"], result.get("reason")), ("VERIFIED", None))
        self.assertEqual(events, ["CREATED", "CREATED"])
        self.assertEqual(self.step(), "START_REQUESTED")
        self.check_single_start()

    def test_started_secondary_slot_keeps_previous_index(self):
        old = self.initialize()
        state = B.decode(self.state.read_bytes())
        state["native_history_2"] = dict(phase="START_REQUESTED", container_id=H.CID,
                                          running_record_id="b"*64, request_sha256="f"*64)
        self.state.write_bytes(B.wire(state))
        self.assertEqual(self.attempt()["state"], "WAIT_BUSY")
        self.assertEqual(self.current.read_bytes(), old)
        self.assertEqual(self.events, [])

    def test_invalid_started_slot_is_not_accepted_as_known_history(self):
        state = B.decode(self.state.read_bytes())
        state["native_history"] = dict(phase="START_REQUESTED", container_id="?")
        self.state.write_bytes(B.wire(state))
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertFalse(self.run_state.exists())

    def test_unknown_close_outcome_after_start_does_not_replay(self):
        original = self.history.monitor.call
        def uncertain(args, **kwargs):
            result = original(args, **kwargs)
            if args[0] == "start":
                raise subprocess.TimeoutExpired(args, 20)
            return result
        self.history.monitor.call = uncertain
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.step(), "START_INTENT")
        self.finish_job()
        self.check_single_start()
        self.assertEqual(self.attempt()["state"], "VERIFIED")

    def test_program_pin_checked_only_for_new_capture(self):
        self.module.write_bytes(self.module.read_bytes() + b"\n")
        self.assertEqual(B.selector(self.plist)["cid"], self.engine.value["Id"])
        self.assertEqual(self.initialize(), self.current.read_bytes())

    def test_repeat_backup_never_starts_a_second_chain(self):
        replies = []
        def duplicate():
            try:
                self.attempt()
            except B.Refusal as exc:
                replies.append(exc.code)
        self.on_capture = duplicate
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(replies, ["BACKUP_LOCK_BUSY"])
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def test_changed_gate_after_intent_does_not_call_docker(self):
        save = self.history.monitor.persist
        changed = []
        def replace_after_intent(state):
            save(state)
            if state["native_history"]["phase"] == "START_INTENT" and not changed:
                self.replace()
                changed.append(True)
        self.history.monitor.persist = replace_after_intent
        self.step()
        self.step()
        self.assertTrue(changed)
        self.assertEqual(self.history.state["native_history"]["phase"], "START_INTENT")
        self.assertEqual(self.history.count("start"), 0)

    def test_monitor_reentry_uses_existing_created_container(self):
        def restart():
            self.assertEqual(self.step(), "CREATED")
            old = self.history.monitor
            with patch.object(H.H, "__file__", str(self.module)):
                self.history.monitor = H.H.Monitor(parent=old.parent, contract=old.contract, image=old.image,
                                                     call=old.call, inspect=old.inspect, state=old.state, persist=old.persist)
            self.assertEqual(self.step(), "CREATED")
        self.on_capture = restart
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.step(), "START_REQUESTED")
        self.finish_job()
        self.check_single_start()

    def test_observation_only_after_failed_read_stays_empty(self):
        self.history.monitor._reader = lambda *args: (_ for _ in ()).throw(ValueError("inert"))
        self.history.tick()
        self.assertEqual(set(self.history.state["native_history"]), {"observation", "reason"})
        self.history.monitor._reader = lambda *args: None
        self.history.tick()
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.history.count("start"), 0)

    def test_observation_with_missing_phase_and_request_cannot_be_discarded(self):
        state = B.decode(self.state.read_bytes())
        state["native_history"] = dict(observation="INSPECT_ORIGINAL_NO_RESTART", reason="inert",
                                        request_sha256="f"*64)
        self.state.write_bytes(B.wire(state))
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()

    def stale_request(self, phase="START_REQUESTED"):
        state = B.decode(self.state.read_bytes())
        state["native_history"] = dict(phase=phase, container_id=H.CID, running_record_id="b"*64,
                                       request_sha256="f"*64)
        self.state.write_bytes(B.wire(state))

    def test_stopped_resident_with_proved_exited_child_can_capture(self):
        T.stopped_fixture(self.plist, self.engine.value)
        self.stale_request()
        self.actual_status = "exited"
        before = self.state.read_bytes()
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.state.read_bytes(), before)

    def test_unverified_child_state_does_not_erase_ambiguous_start(self):
        self.stale_request("START_INTENT")
        for status in ("created", "missing", "paused", "restarting"):
            self.actual_status = status
            with self.subTest(status=status), self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                self.attempt()
        self.assertFalse(self.run_state.exists())
        self.assertEqual(self.history.count("start"), 0)

    def test_stale_ledger_requires_exact_cid_receipt(self):
        self.stale_request()
        self.actual_status = "exited"
        self.bound_request = "d"*64
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertFalse(self.run_state.exists())

    def test_prior_unknown_docker_start_stays_single_then_terminal_unlocks(self):
        self.history.engine.start_timeout = True
        self.assertEqual(self.step(), "START_INTENT")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.history.engine.created["State"].update(Status="running", Running=True)
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.attempt()["state"], "WAIT_BUSY")
        self.history.engine.created["State"].update(Status="exited", Running=False)
        self.engine.shared.clear()
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.finish_job()
        self.check_single_start()

    def test_held_through_transfer_waits_then_continues_same_archive(self):
        old = self.initialize()
        self.on_restore = self.step
        clock = [0.0]
        with patch.object(B.time, "monotonic", lambda: clock[0]), patch.object(
                B.time, "sleep", lambda n: clock.__setitem__(0, clock[0]+n)):
            first = self.attempt()
        self.assertEqual(first["state"], "TRANSFER_PENDING")
        self.assertEqual(first["received_bytes"], first["total_bytes"])
        checkpoint = self.run_state.read_bytes()
        self.assertEqual(self.attempt()["state"], "WAIT_BUSY")
        self.assertEqual(self.run_state.read_bytes(), checkpoint)
        self.assertEqual(self.current.read_bytes(), old)
        self.finish_job()
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.check_single_start()

    def test_arrival_in_publication_gap_waits_until_promotion(self):
        original = B.promote
        steps = []
        def promote(*args, **kwargs):
            steps.append(self.step())
            return original(*args, **kwargs)
        with patch.object(B, "promote", side_effect=promote):
            self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(steps, ["CREATED"])
        self.assertEqual(self.step(), "START_REQUESTED")
        self.check_single_start()

    def test_copied_release_without_running_monitor_cannot_capture(self):
        other = self.root / "new-release"
        shutil.copytree(self.host, other)
        service = plistlib.loads(self.plist.read_bytes())
        service["ProgramArguments"][3] = str(other / "resident_host.py")
        self.plist.write_bytes(plistlib.dumps(service))
        with self.assertRaisesRegex(B.Refusal, "HISTORY_MONITOR_NOT_BOUND"):
            self.attempt()
        self.assertFalse(self.run_state.exists())

    def restart(self):
        engine = self.history.engine
        self.history.state = B.decode(self.state.read_bytes())
        with patch.object(H.H, "__file__", str(self.module)):
            self.history.monitor = H.H.Monitor(parent=engine.parent, contract=engine.contract,
                image=H.IMAGE, call=engine.call, inspect=engine.inspect, state=self.history.state,
                persist=lambda s:self.state.write_bytes(B.wire(s)))

    def test_restart_during_restore_requires_live_rebound_monitor_to_publish(self):
        old = self.initialize()
        self.on_restore = lambda: setattr(self.history, "monitor", None)
        first = self.attempt()
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_MONITOR_NOT_BOUND"))
        saved = self.run_state.read_bytes()
        with self.assertRaisesRegex(B.Refusal, "HISTORY_MONITOR_NOT_BOUND"):
            self.attempt()
        self.assertEqual(self.run_state.read_bytes(), saved)
        self.assertEqual(self.current.read_bytes(), old)
        self.restart()
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.assertEqual(self.history.count("start"), 0)

    def test_late_uncertain_request_preserves_bytes_until_exact_exit(self):
        old = self.initialize()
        self.history.engine.start_timeout = True
        self.on_restore = self.step
        first = self.attempt()
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_START_UNCONFIRMED"))
        checkpoint = self.run_state.read_bytes()
        self.assertEqual(self.history.state["native_history"]["phase"], "START_INTENT")
        self.history.engine.start_timeout = False
        self.restart()
        self.assertEqual(self.step(), "START_INTENT")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertEqual(self.run_state.read_bytes(), checkpoint)
        self.assertEqual(self.current.read_bytes(), old)
        self.history.engine.created["State"].update(Running=True, Status="running")
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.attempt()["state"], "WAIT_BUSY")
        self.finish_job()
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.check_single_start()

    def test_unpaired_replacement_during_promotion_check_cannot_publish(self):
        old = self.initialize()
        original = B.Docker.current
        late = []
        def current(client, *args, **kwargs):
            value = original(client, *args, **kwargs)
            if "transfer" in self.events:
                late.append(True)
                if len(late) == 2:
                    self.module.write_bytes(self.module.read_bytes() + b"\n")
            return value
        with patch.object(B.Docker, "current", current):
            result = self.attempt()
        self.assertEqual(len(late), 2)
        self.assertEqual((result["state"], result.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_START_PAIR"))
        self.assertEqual(self.current.read_bytes(), old)
        checkpoint = self.run_state.read_bytes()
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_PAIR"):
            self.attempt()
        self.assertEqual(self.run_state.read_bytes(), checkpoint)
        self.module.write_bytes(Path(H.H.__file__).read_bytes())
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", result["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def test_sibling_release_cannot_start_inside_either_exclusive_region(self):
        sibling = self.root / "v_old"
        sibling.mkdir()
        other = sibling / self.module.name
        other.write_bytes(self.module.read_bytes())
        engine = self.history.engine
        external = dict(state="ATTACH_EXISTING", generation=1)
        with patch.object(H.H, "__file__", str(other)):
            monitor = H.H.Monitor(parent=engine.parent, contract=engine.contract, image=H.IMAGE,
                call=engine.call, inspect=engine.inspect, state=external, persist=lambda s: None)
        records = []
        def attempt():
            monitor.next_read = 0
            monitor.tick()
            records.append(external["native_history"]["phase"])
        self.on_capture = attempt
        original = B.promote
        def promote(*args, **kwargs):
            attempt()
            return original(*args, **kwargs)
        with patch.object(B, "promote", side_effect=promote):
            self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(records, ["CREATED", "CREATED"])
        self.assertEqual(self.history.count("start"), 0)
        attempt()
        self.check_single_start()

    def test_late_release_switch_preserves_original_chain_until_loader_rebinds(self):
        old = self.initialize()
        original = B.Docker.current
        switched = []
        def current(client, *args, **kwargs):
            value = original(client, *args, **kwargs)
            if "transfer" in self.events:
                switched.append(True)
                if len(switched) == 2:
                    self.replace()
            return value
        with patch.object(B.Docker, "current", current):
            result = self.attempt()
        self.assertEqual(len(switched), 2)
        self.assertEqual((result["state"], result.get("blocked_by")),
                         ("TRANSFER_PENDING", "HISTORY_START_GATE_CHANGED"))
        saved = self.run_state.read_bytes()
        with self.assertRaisesRegex(B.Refusal, "HISTORY_MONITOR_NOT_BOUND"):
            self.attempt()
        self.assertEqual(self.run_state.read_bytes(), saved)
        self.assertEqual(self.current.read_bytes(), old)
        self.restart()
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", result["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def fail_start(self, fault=None):
        # No CLI error, including the former exact match, should release an ambiguous attempt.
        engine = self.history.engine
        original = self.history.monitor.call
        def call(args, **kwargs):
            if args[0] != "start":
                result = original(args, **kwargs)
                if args[0] == "create":
                    engine.created["RestartCount"] = 0
                    engine.created["State"].update(Pid=0, Paused=False, OOMKilled=False,
                        Error="prior refusal" if fault == "stale" else "",
                        StartedAt="0001-01-01T00:00:00Z", FinishedAt="0001-01-01T00:00:00Z")
                return result
            engine.calls.append(args.copy())
            message = "invalid mount config for type volume: subpath does not exist"
            state = engine.created["State"]
            state.update(Error=message, ExitCode=128)
            if fault == "timeout":
                raise subprocess.TimeoutExpired(args, 20)
            if fault == "pid":
                state["Pid"] = 23
            if fault == "history":
                state["StartedAt"] = "2026-12-10T08:00:00Z"
            if fault == "running":
                state["Running"] = True
            if fault == "descriptor":
                engine.created["HostConfig"]["AutoRemove"] = True
            if fault == "wrong_cmd":
                args = ["start", "1"*64]
            cid = H.CID if fault != "wrong_cid" else "2"*64
            text = "different failure" if fault == "mismatch" else message
            stderr = ("Error response from daemon: " + text +
                      "\nError: failed to start containers: " + cid + "\n").encode()
            if fault == "removing":
                state.update(Status="removing", ExitCode=127, Dead=True)
                engine.created["HostConfig"]["OomKillDisable"] = None
                stderr = stderr.replace(b"\nError: failed", b"\nfailed")
            if fault == "network":
                stderr = b"error during connect: broken pipe\n"
            return subprocess.CompletedProcess(args, 1, b"stdout" if fault == "stdout" else b"", stderr)
        self.history.monitor.call = call

    def test_exact_start_refusal_no_exit_fabrication_or_relaunch(self):
        self.fail_start()
        self.assertEqual(self.step(), "START_INTENT")
        self.assertNotIn(b"invalid mount", self.state.read_bytes())
        self.restart()
        self.assertEqual(self.step(), "START_INTENT")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertEqual(self.history.engine.request["phase"], "REQUESTED")
        self.assertIsNone(self.history.engine.request["host_exit"])
        self.check_single_start()

    def test_rejection_requires_immutable_receipt_and_live_same_identity(self):
        self.fail_start()
        self.step()
        item = B.decode(self.state.read_bytes())
        msg = self.history.engine.created["State"]["Error"]
        old = ("Error response from daemon: "+msg+"\nError: failed to start containers: "+H.CID+"\n").encode()
        token = B.sha(B.wire([H.CID, "f"*64, "b"*64, 128, B.sha(old)]))
        item["native_history"].update(phase="START_REJECTED", start_refusal_sha256=token)
        self.state.write_bytes(B.wire(item))
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        initial = self.state.read_bytes()
        item = B.decode(initial)
        item["native_history"].pop("start_refusal_sha256")
        self.state.write_bytes(B.wire(item))
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.state.write_bytes(initial)
        child = self.history.engine.created
        for bad in ("changed-error", "running", "exited", "restart", "policy", "prior-exit"):
            status = child["State"].copy()
            with self.subTest(bad=bad):
                if bad == "changed-error":
                    child["State"]["Error"] = "different"
                if bad in ("running", "exited"):
                    child["State"].update(Status=bad, Running=bad=="running")
                if bad == "restart":
                    child["RestartCount"] = 1
                if bad == "policy":
                    child["HostConfig"]["RestartPolicy"]["Name"] = "always"
                if bad == "prior-exit":
                    child["State"]["FinishedAt"] = "2026-12-10T08:00:00Z"
                with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                    self.attempt()
                child["State"] = status
                child["RestartCount"] = 0
                child["HostConfig"]["RestartPolicy"]["Name"] = "no"
        self.assertFalse(self.run_state.exists())
        self.assertEqual(self.history.count("start"), 1)

    def test_created_error_without_completed_daemon_proof_stays_ambiguous(self):
        for fault in ("timeout", "pid", "history", "stale", "running", "descriptor", "wrong_cmd",
                      "wrong_cid", "mismatch", "network", "stdout"):
            case = type(self)()
            case.setUp()
            try:
                with self.subTest(fault=fault):
                    case.fail_start(fault)
                    self.assertEqual(case.step(), "START_INTENT")
                    self.assertEqual(case.step(), "START_INTENT")
                    with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                        case.attempt()
                    self.assertFalse(case.run_state.exists())
                    case.check_single_start()
            finally:
                case.doCleanups()

    def test_rejected_start_never_exempts_foreign_writable_mount(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        self.engine.shared["9"*64] = [dict(Name="data-vol", Destination="/not-owned", RW=True)]
        with self.assertRaisesRegex(B.Refusal, "OTHER_DATA_WRITER"):
            self.attempt()
        self.assertEqual(self.events, [])

    def test_short_live_witness_race_does_not_trigger_any_child(self):
        real = fcntl.flock
        calls = []
        def race(fd, mode):
            if mode == fcntl.LOCK_SH | fcntl.LOCK_NB and not calls:
                calls.append(True)
                raise BlockingIOError()
            return real(fd, mode)
        with patch.object(fcntl, "flock", race):
            self.restart()
        self.assertTrue(calls)
        self.assertEqual(self.history.count("start"), 0)

    def pending(self):
        self.history.engine.start_timeout = True
        with patch.object(H.H.time, "time_ns", return_value=1_700_000_000_000_000_000):
            self.assertEqual(self.step(), "START_INTENT")
        self.history.engine.start_timeout = False

    def destroy(self, fault=None):
        # Synthetic lifecycle only. No deletion command is available to either process.
        self.history.engine.created = None
        self.actual_status = "missing"
        self.probes = []
        self.fault = fault
        original, backup = self.history.monitor.call, self.runner
        name = "qf-native-history-"+"b"*24
        def probe(args, origin):
            def answer(data=b"", rc=0, error=b""):
                return subprocess.CompletedProcess(args, rc, data, error)
            fault = self.fault
            if args == ["info", "--format", "{{.ID}}"]:
                self.probes.append((origin, "daemon"))
                swapped = fault == "daemon" or fault == "change" and self.probes.count((origin, "daemon")) > 1
                return answer(b"other-fake-daemon\n" if swapped else b"local-fake-daemon\n")
            if args[:4] == ["ps", "-a", "--no-trunc", "--filter"] and args[4].startswith(("id=", "name=")):
                self.assertEqual(args[5:], ["--format", "{{.ID}}"])
                self.assertIn(args[4], ["id="+H.CID, "name=^/"+name+"$"])
                item = args[4].split("=")[0]
                self.probes.append((origin, item))
                if fault == item:
                    return answer(((H.CID if item == "id" else "d"*64)+"\n").encode())
                if fault == "ps-error":
                    return answer(rc=1)
                if fault == "warning":
                    return answer(error=b"unrecognized")
                return answer()
            if args[0] == "events":
                self.assertEqual(origin, "monitor")
                self.assertEqual(args[:4], ["events", "--since", "1700000000", "--until"])
                self.assertEqual(args[5:], ["--filter", "type=container", "--filter", "event=destroy",
                    "--filter", "container="+H.CID, "--format", "{{json .}}"])
                self.probes.append((origin, "event"))
                attrs = H.H.child_labels(self.history.engine.request)
                attrs.update(name=name, unrelated_synthetic="not-for-publication")
                event = dict(Type="container", Action="destroy", scope="local",
                    Actor=dict(ID=H.CID, Attributes=attrs), time=1700000001, timeNano=1700000001000000001)
                if fault in ("source", "request", "running"):
                    attrs["com.quant-fabric.native-history."+fault] = "9"*64
                if fault == "schema":
                    attrs["com.quant-fabric.native-history"] = "other"
                if fault == "bad-name":
                    attrs["name"] += "-reused"
                if fault == "cid":
                    event["Actor"]["ID"] = "d"*64
                if fault == "action":
                    event["Action"] = "die"
                if fault == "type":
                    event["Type"] = "image"
                if fault == "scope":
                    event["scope"] = "swarm"
                if fault == "pre":
                    event.update(time=1699999999, timeNano=1699999999000000001)
                if fault == "future":
                    event.update(time=int(args[4])+1, timeNano=(int(args[4])+1)*10**9)
                if fault == "time":
                    event.update(timeNano="1700000001000000001")
                data = B.wire(event)
                if fault == "missing":
                    data = b""
                if fault == "duplicate":
                    data += data
                if fault == "duplicate-key":
                    data = b'{"Action":"die",'+data[1:]
                if fault == "events-timeout":
                    raise subprocess.TimeoutExpired(args, 2)
                return answer(data, int(fault == "events-error"))
        def controller(args, **kwargs):
            return probe(args, "monitor") or original(args, **kwargs)
        def runner(argv, **kwargs):
            return probe(argv[3:], "backup") or backup(argv, **kwargs)
        self.history.monitor.call = controller
        self.runner = runner
        return self.step()

    def test_retired_ambiguous_child_never_retried_or_converted_to_exit(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        self.assertNotIn(b"not-for-publication", self.state.read_bytes())
        self.restart()
        self.assertEqual(self.step(), "START_RETIRED")
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.history.engine.request["phase"], "REQUESTED")
        self.assertIsNone(self.history.engine.request["host_exit"])
        self.assertEqual(self.probes.count(("monitor", "event")), 1)
        self.assertGreaterEqual(self.probes.count(("backup", "id")), 4)
        self.assertGreaterEqual(self.probes.count(("backup", "name")), 4)
        self.assertEqual((self.history.count("create"), self.history.count("start")), (1, 1))
        replacement = self.history.engine.request
        replacement["request"]["sha256"] = "3"*64
        replacement["running_record_id"] = "4"*64
        self.assertEqual(self.step(), "START_RETIRED")
        self.assertEqual(self.history.state["native_history"]["reason"], "history_previous_custody_unresolved")
        self.assertEqual((self.history.count("create"), self.history.count("start")), (1, 1))

    def test_early_uncertainty_resolved_only_by_exact_original_destroy(self):
        self.pending()
        self.assertEqual(self.destroy("missing"), "START_INTENT")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertFalse(self.run_state.exists())
        self.fault = None
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.probes.count(("monitor", "event")), 1)
        self.history.monitor.next_retirement.clear()
        self.assertEqual(self.step(), "START_RETIRED")
        self.assertEqual(self.probes.count(("monitor", "event")), 2)
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertIsNone(self.history.engine.request["host_exit"])
        self.assertEqual((self.history.count("create"), self.history.count("start")), (1, 1))

    def test_late_unknown_retains_one_verified_archive_until_positive_destroy(self):
        old = self.initialize()
        self.on_restore = self.pending
        first = self.attempt()
        self.assertEqual((first["state"], first["blocked_by"]), ("TRANSFER_PENDING", "HISTORY_START_UNCONFIRMED"))
        saved = self.run_state.read_bytes()
        self.restart()
        self.assertEqual(self.destroy(), "START_RETIRED")
        self.assertEqual(self.run_state.read_bytes(), saved)
        self.assertEqual(self.current.read_bytes(), old)
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.assertIsNone(self.history.engine.request["host_exit"])

    def test_retirement_replay_ambiguous_adversarial_events_and_probes(self):
        for fault in ("missing", "duplicate", "duplicate-key", "source", "request", "running", "schema",
                      "bad-name", "cid", "action", "type", "scope", "pre", "future", "time", "change",
                      "id", "name", "ps-error", "warning", "events-error", "events-timeout"):
            case = type(self)()
            case.setUp()
            try:
                with self.subTest(fault=fault):
                    case.pending()
                    self.assertEqual(case.destroy(fault), "START_INTENT")
                    with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                        case.attempt()
                    self.assertEqual(case.history.count("start"), 1)
                    self.assertFalse(case.run_state.exists())
                    self.assertIsNone(case.history.engine.request["host_exit"])
            finally:
                case.doCleanups()

    def test_retirement_rechecked_after_persistence(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        saved = self.state.read_bytes()
        for fault in ("daemon", "id", "name", "ps-error", "warning"):
            self.fault = fault
            with self.subTest(fault=fault), self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                self.attempt()
        self.fault = None
        for key in ("container_id", "request_sha256", "running_record_id", "start_source", "start_intent_ns",
                    "name", "retirement", "daemon", "destroyed_ns", "observed_until", "sha256"):
            state = B.decode(saved)
            slot = state["native_history"]
            target = slot if key in slot else slot["retirement"]
            target[key] = "9"*64
            self.state.write_bytes(B.wire(state))
            with self.subTest(key=key), self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                self.attempt()
        self.assertFalse(self.run_state.exists())
        self.assertEqual(self.history.count("start"), 1)

    def test_retirement_promotion_rechecks_original_name_and_retains_checkpoint(self):
        old = self.initialize()
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        original = B.Docker.current
        def current(client, *args, **kwargs):
            value = original(client, *args, **kwargs)
            if self.probes.count(("backup", "name")) >= 3:
                self.fault = "name"
            return value
        with patch.object(B.Docker, "current", current):
            first = self.attempt()
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_START_UNCONFIRMED"))
        self.assertEqual(self.current.read_bytes(), old)
        self.fault = None
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def test_bare_exited_after_timeout_requires_real_timestamps_or_running_witness(self):
        self.pending()
        child = self.history.engine.created
        child["Created"] = "2026-11-19T01:59:59.999999999Z"
        child["State"].update(Status="exited", Running=False, StartedAt="0001-01-01T00:00:00Z")
        self.assertEqual(self.step(), "START_INTENT")
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertIsNone(self.history.engine.request["host_exit"])
        for stale in ("2020-01-01T00:00:00Z", "2026-11-19T04:00:00Z", "2999-01-01T00:00:00Z"):
            child["State"].update(StartedAt=stale)
            self.assertEqual(self.step(), "START_INTENT")
            self.assertIsNone(self.history.engine.request["host_exit"])
        child["State"].update(StartedAt="2026-11-19T02:00:00Z")
        self.finish_job()
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.check_single_start()

    def test_negative_shape_oom_drift_removing_dead_127_is_still_unknown(self):
        self.history.engine.contract["HostConfig"]["OomKillDisable"] = False
        self.fail_start("removing")
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.history.state["native_history"]["reason"], "history_full_container_descriptor_changed")
        self.assertIsNone(self.history.engine.request["host_exit"])
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.check_single_start()

    def test_legacy_start_without_issued_time_never_infers_retirement(self):
        self.pending()
        slot = self.history.state["native_history"]
        slot.pop("start_intent_ns", None)
        self.state.write_bytes(B.wire(self.history.state))
        self.restart()
        self.assertEqual(self.destroy(), "START_INTENT")
        self.assertNotIn(("monitor", "event"), self.probes)
        with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
            self.attempt()
        self.assertFalse(self.run_state.exists())
        self.assertIsNone(self.history.engine.request["host_exit"])

    def test_late_instance_race_defers_promotion_without_losing_archive(self):
        old = self.initialize()
        selector, read = B.selector, B.read_file
        seen = []
        def selected(*args, **kwargs):
            value = selector(*args, **kwargs)
            if "transfer" in self.events and kwargs.get("capture_gate"):
                seen.append("selected")
            return value
        def racing(path, *args, **kwargs):
            raw = read(path, *args, **kwargs)
            if path == self.state and seen == ["selected"] * 3:
                seen.append("race")
                return B.wire(dict(B.decode(raw), container_id="0"*64))
            return raw
        with patch.object(B, "selector", selected), patch.object(B, "read_file", racing):
            first = self.attempt()
        self.assertIn("race", seen)
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_GATE_INSTANCE"))
        self.assertEqual(self.current.read_bytes(), old)
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def real_exit_fixture(self, legacy=True):
        self.pending()
        slot = self.history.state["native_history"]
        if legacy:
            for key in ("start_intent_ns", "start_source"):
                slot.pop(key, None)
        slot["observation"] = "INSPECT_ORIGINAL_NO_RESTART"
        self.state.write_bytes(B.wire(self.history.state))
        self.restart()
        item = self.history.engine.created
        item["Created"] = "2026-11-19T01:59:59.999999999Z"
        item["State"].update(Status="exited", Running=False, StartedAt="2026-11-19T02:00:00Z")

    def test_legacy_intent_real_exit_is_published_without_forging_witness(self):
        self.real_exit_fixture()
        self.assertEqual(self.step(), "EXITED_PUBLISHED")
        self.assertNotIn("start_intent_ns", self.history.state["native_history"])
        self.assertNotIn("start_source", self.history.state["native_history"])
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.check_single_start()

    def test_retired_probe_timeout_is_not_a_manual_hold(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        inner, slow = self.runner, []
        self.on_capture = lambda: slow.append(True)
        def runner(argv, **kwargs):
            if slow and argv[3:] == ["info", "--format", "{{.ID}}"]:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return inner(argv, **kwargs)
        self.runner = runner
        first = self.attempt()
        self.assertNotEqual(first["state"], "INSPECT_REQUIRED")
        self.assertNotEqual(first["state"], "VERIFIED")
        self.assertFalse(self.current.exists())
        self.runner = inner
        self.on_capture = lambda: None
        self.stage = self.root / "second-isolated"
        self.stage.mkdir()
        self.archive = self.stage / "archive.tar.gz"
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.history.count("start"), 1)

    def retained_failure(self, fault=None):
        self.fail_start(fault)
        backup = self.runner
        self.history_reads = []
        def bound(argv, **kwargs):
            if argv[3:] == ["info", "--format", "{{.ID}}"]:
                self.history_reads.append("info")
                return subprocess.CompletedProcess(argv, 0, b"local-fake-daemon\n", b"")
            if argv[3:7] == ["inspect", "--type", "container", "--format"] and ".Created" in argv[-2]:
                self.history_reads.append("inspect")
            return backup(argv, **kwargs)
        self.runner = bound
        previous = self.history.monitor.call
        def command(args, **kwargs):
            result = previous(args, **kwargs)
            if args[0] == "create":
                self.history.engine.created["Created"] = "2026-11-19T01:59:59.999999999Z"
            return result
        self.history.monitor.call = command
        self.assertEqual(self.step(), "START_INTENT")

    def test_retained_created_never_becomes_idle_or_blocks_every_backup(self):
        self.retained_failure()
        self.restart()
        self.assertEqual(self.step(), "START_INTENT")
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.assertEqual(self.history.state["native_history"]["phase"], "START_INTENT")
        self.assertIsNone(self.history.engine.request["host_exit"])
        self.check_single_start()

    def test_legacy_exit_demands_original_cid_and_ordered_real_engine_timestamps(self):
        self.real_exit_fixture()
        item = self.history.engine.created
        state = item["State"]
        failures = [
            (item, "Created", None), (item, "Created", "0001-01-01T00:00:00Z"),
            (item, "Created", "2026-11-19T02:00:00.000000001Z"),
            (state, "StartedAt", "2026-11-19T01:59:59.999999998Z"),
            (state, "StartedAt", "2026-11-19T02:00:00.1234567890Z"),
            (state, "FinishedAt", "2026-11-19T01:59:59.999999999Z"),
            (state, "FinishedAt", "bad"), (state, "ExitCode", True), (item, "Id", "8"*64),
        ]
        for row, key, value in failures:
            original = row[key]
            with self.subTest(key=key, value=value):
                row[key] = value
                self.assertEqual(self.step(), "START_INTENT")
                self.assertIsNone(self.history.engine.request["host_exit"])
                self.assertNotIn("start_intent_ns", self.history.state["native_history"])
                row[key] = original
        self.assertEqual(self.step(), "EXITED_PUBLISHED")
        self.check_single_start()

    def test_engine_order_ignores_a_skewed_host_clock(self):
        self.real_exit_fixture(legacy=False)
        self.history.state["native_history"]["start_intent_ns"] = 4102444800000000000
        self.assertEqual(self.step(), "EXITED_PUBLISHED")
        self.assertEqual(self.history.count("start"), 1)

    def test_docker_timeout_during_actual_capture_cannot_reclassify_as_read_only(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        original = self.runner
        def fail(argv, **kwargs):
            if "qf.backup.purpose=capture" in argv:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return original(argv, **kwargs)
        self.runner = fail
        result = self.attempt()
        self.assertEqual((result["state"], result["reason"]), ("INSPECT_REQUIRED", "DOCKER_RESULT_UNKNOWN"))
        self.assertFalse(self.current.exists())

    def test_retained_created_requires_bound_return_and_never_uses_wall_clock_as_proof(self):
        for fault in ("timeout", "pid", "history", "stale", "running", "descriptor", "wrong_cmd", "stdout", "removing"):
            case = type(self)()
            case.setUp()
            try:
                with self.subTest(fault=fault):
                    case.retained_failure(fault)
                    with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                        case.attempt()
                    self.assertFalse(case.run_state.exists())
                    self.assertFalse(case.events)
                    self.assertIsNone(case.history.engine.request["host_exit"])
                    case.check_single_start()
            finally:
                case.doCleanups()

    def test_returned_start_accepts_matching_never_started_intervals(self):
        for error, code in (("", 0), ("", 128), ("refused", 126), ("refused", 127)):
            with self.subTest(error=bool(error), code=code):
                case = type(self)()
                case.setUp()
                try:
                    case.retained_failure()
                    case.history.engine.created["State"].update(Error=error, ExitCode=code)
                    case.restart()
                    self.assertEqual(case.step(), "START_INTENT")
                    self.assertEqual(case.attempt()["state"], "VERIFIED")
                    self.assertEqual(case.events, ["capture", "restore", "transfer"])
                    self.assertGreaterEqual(case.history_reads.count("inspect"), 4)
                    self.assertEqual(case.history.state["native_history"]["phase"], "START_INTENT")
                    self.assertIsNone(case.history.engine.request["host_exit"])
                    case.check_single_start()
                finally:
                    case.doCleanups()

    def test_empty_error_is_only_provisional_until_interval_recheck(self):
        for change in (
            dict(Status="running", Running=True, Pid=31, StartedAt="2026-12-10T08:00:00Z"),
            dict(StartedAt="2026-12-10T08:00:00Z", FinishedAt="2026-12-10T08:00:01Z"),
            dict(Error="delayed refusal", ExitCode=127),
            dict(Error="delayed refusal"),
            dict(ExitCode=126),
        ):
            with self.subTest(change=change):
                case = type(self)()
                case.setUp()
                try:
                    old = case.initialize()
                    case.retained_failure()
                    state = case.history.engine.created["State"]
                    state.update(Error="", ExitCode=0)
                    case.on_capture = lambda: state.update(change)
                    result = case.attempt()
                    self.assertEqual((result["state"], result["reason"]), ("FAILED", "HISTORY_START_UNCONFIRMED"))
                    self.assertEqual(case.current.read_bytes(), old)
                    self.assertEqual(case.events, ["capture"])
                    self.assertIsNone(case.history.engine.request["host_exit"])
                    case.check_single_start()
                finally:
                    case.doCleanups()

    def test_retained_created_rejects_invalid_engine_codes(self):
        self.retained_failure()
        for code in (-1, 256, False, None, "127"):
            with self.subTest(code=code):
                self.history.engine.created["State"].update(Error="", ExitCode=code)
                with self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                    self.attempt()
                self.assertFalse(self.events)
        self.check_single_start()

    def test_retained_created_requires_both_matching_quiet_observations(self):
        old = self.initialize()
        self.retained_failure()
        self.on_capture = lambda: self.history.engine.created["State"].update(
            Status="running", Running=True, Pid=19, StartedAt="2026-11-19T02:00:00Z")
        result = self.attempt()
        self.assertEqual((result["state"], result["reason"]), ("FAILED", "HISTORY_START_UNCONFIRMED"))
        self.assertEqual(self.current.read_bytes(), old)
        self.assertEqual(self.events, ["capture"])
        self.assertEqual(self.history_reads.count("inspect"), 2)
        self.check_single_start()

    def test_retained_created_rejects_missing_or_changed_start_receipt(self):
        self.retained_failure()
        saved = self.state.read_bytes()
        for key in ("returned_start_sha256", "start_intent_ns", "start_source", "running_record_id"):
            for mode in ("alter", "omit"):
                obj = B.decode(saved)
                slot = obj["native_history"]
                if mode == "alter":
                    slot[key] = "9"*64
                else:
                    slot.pop(key, None)
                self.state.write_bytes(B.wire(obj))
                with self.subTest(key=key, mode=mode), self.assertRaisesRegex(B.Refusal, "HISTORY_START_UNCONFIRMED"):
                    self.attempt()
                self.assertFalse(self.run_state.exists())
        self.check_single_start()

    def test_retained_created_rejects_engine_change_in_the_last_promotion_gap(self):
        old = self.initialize()
        self.retained_failure()
        inner = self.runner
        def swap(argv, **kwargs):
            if argv[3:] == ["info", "--format", "{{.ID}}"] and self.history_reads.count("inspect") >= 3:
                return subprocess.CompletedProcess(argv, 0, b"different-daemon\n", b"")
            return inner(argv, **kwargs)
        self.runner = swap
        first = self.attempt()
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_START_UNCONFIRMED"))
        self.assertEqual(self.current.read_bytes(), old)
        self.runner = inner
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
        self.assertIsNone(self.history.engine.request["host_exit"])
        self.check_single_start()

    def test_observation_only_change_does_not_invalidate_the_identical_slot(self):
        self.pending()
        self.assertEqual(self.destroy(), "START_RETIRED")
        def read_failed():
            saved = B.decode(self.state.read_bytes())
            saved["native_history"].update(observation="INSPECT_ORIGINAL_NO_RESTART", reason="Docker_inspect_unknown")
            self.state.write_bytes(B.wire(saved))
        self.on_capture = read_failed
        self.assertEqual(self.attempt()["state"], "VERIFIED")
        self.assertEqual(self.events, ["capture", "restore", "transfer"])

    def test_retained_created_never_exempts_external_writer(self):
        self.retained_failure()
        self.engine.shared["9"*64] = [dict(Name="data-vol", Destination="/not-owned", RW=True)]
        with self.assertRaisesRegex(B.Refusal, "OTHER_DATA_WRITER"):
            self.attempt()
        self.assertFalse(self.events)
        self.check_single_start()

    def test_late_atomic_ledger_replacement_preserves_archive(self):
        old = self.initialize()
        read = B.read_file
        def once(path, *args, **kwargs):
            if path == self.state and "transfer" in self.events:
                raise B.Refusal("FILE_CHANGED")
            return read(path, *args, **kwargs)
        with patch.object(B, "read_file", once):
            first = self.attempt()
        self.assertEqual((first["state"], first.get("blocked_by")), ("TRANSFER_PENDING", "HISTORY_START_GATE_CHANGED"))
        self.assertEqual(self.current.read_bytes(), old)
        final = self.attempt()
        self.assertEqual((final["state"], final["run_id"]), ("VERIFIED", first["run_id"]))
        self.assertEqual(self.events, ["capture", "restore", "transfer"])
