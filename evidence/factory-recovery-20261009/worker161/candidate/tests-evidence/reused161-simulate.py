def simulate(kind):
    with tempfile.TemporaryDirectory(prefix="r2-template-") as directory:
        root = Path(directory).resolve()
        base, packages = root / "candidate", root / "packages"
        base.mkdir(); packages.mkdir(); (base / "review").mkdir()
        statepath = root / "ledger.json"
        package_lock, cycle_lock = root / "worker-publication.lock", root / "cycle.lock"
        current_zip = packages / "local-worker-client_windows_v1.zip"
        current_manifest = packages / "local-worker-client_windows_v1_manifest.json"
        new_zip = base / "local-worker-client_windows_v1.1.23.161.zip"
        new_manifest = base / "local-worker-client_windows_v1.1.23.161_manifest.json"
        named = packages / new_zip.name
        receipt = base / "publication.json"
        current_zip.write_bytes(blobs["160_zip"]); current_manifest.write_bytes(blobs["160_manifest"])
        new_zip.write_bytes(blobs["161_zip"]); new_manifest.write_bytes(blobs["161_manifest"])
        state = {"timestamp": datetime.now(timezone.utc).isoformat(), "worker_version": "1.1.23.160", "current_task": None,
            "runtime_source_hash": pub.OLD_SOURCE, "startup_owner": "task_scheduler_worker_host", "runtime_instance_id": "synthetic-generation-A"}
        if kind == "old157_baseline": state["worker_version"] = "1.1.23.157"
        if kind == "initial_busy": state["current_task"] = "synthetic-task"
        if kind == "initial_stale": state["timestamp"] = (datetime.now(timezone.utc) - timedelta(seconds=130)).isoformat()
        if kind == "initial_future": state["timestamp"] = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        if kind == "missing_generation": state["runtime_instance_id"] = ""
        if kind == "wrong_preimage": current_zip.write_bytes(b"DIFFERENT_INITIAL_CANONICAL")
        def write_state(): statepath.write_text(json.dumps({"workers": {"local-01": state}}))
        write_state()
        review = {"verdict": "QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE", "package_sha256": pub.NEW_ZIP,
            "manifest_sha256": pub.NEW_MANIFEST, "source_hash": pub.NEW_SOURCE, "publisher_sha256": sha(template_raw),
            "native_qualification_only": True, "formal_research_activation_authorized": False,
            "blocking_findings": [], "source_scope_qualified": kind != "unqualified_review"}
        reviewpath = base / "review/results.json"; reviewpath.write_text(json.dumps(review))
        argv = [str(TEMPLATE), "--review-sha256", sha(reviewpath.read_bytes())]
        real_copy, real_replace, real_link, real_flock = shutil.copyfileobj, os.replace, os.link, fcntl.flock
        copies, operations, injections, checkpoints, lock_attempts = [], [], [], [], []
        injected = set()
        def copyfile(reader, writer, *args, **kwargs):
            real_copy(reader, writer, *args, **kwargs)
            copies.append({"source": str(reader.name), "target": str(writer.name)})
            if len(copies) == 1 and kind in {"late_busy_generation", "late_stale", "generation_only", "late_owner", "late_source"}:
                if kind == "late_busy_generation": state.update(current_task="new-synthetic-claim", runtime_instance_id="synthetic-generation-B")
                if kind == "late_stale": state["timestamp"] = (datetime.now(timezone.utc) - timedelta(seconds=180)).isoformat()
                if kind == "generation_only": state["runtime_instance_id"] = "synthetic-generation-B"
                if kind == "late_owner": state["startup_owner"] = "other-synthetic-owner"
                if kind == "late_source": state["runtime_source_hash"] = "e" * 64
                write_state(); injections.append("state_changed_during_stage")
            if len(copies) == 1 and kind == "failure_before_checkpoint" and "backup" not in injected:
                injected.add("backup"); raise OSError("SYNTHETIC_BACKUP_FAILURE")
            if len(copies) == 3 and kind == "candidate_stage_drift": writer.write(b"SYNTHETIC_STAGED_DRIFT")
            if len(copies) == 4 and kind in {"canonical_drift_during_stage", "manifest_drift_during_stage"}:
                (current_zip if kind.startswith("canonical") else current_manifest).write_bytes(b"SYNTHETIC_FOREIGN_STAGE_DRIFT")
                injections.append("canonical_drift_before_poststage_pin_check")
        def link(source, destination, *args, **kwargs):
            if kind == "named_race":
                Path(destination).write_bytes(b"SYNTHETIC_OTHER_NAMED_PACKAGE")
                injections.append("named_competitor_at_atomic_link")
            real_link(source, destination, *args, **kwargs)
            operations.append({"operation": "link", "destination": str(destination)})
        def replace(source, destination):
            destination = Path(destination)
            if destination == current_zip and kind == "canonical_race":
                destination.write_bytes(b"SYNTHETIC_NONCOOPERATING_WRITE_AFTER_FINAL_GUARD")
                injections.append("literal_R1_after_guard_mutation_bypasses_both_locks_out_of_requested_scope")
            if destination == current_manifest and kind == "failure_mid_publication" and "manifest" not in injected:
                injected.add("manifest"); raise OSError("SYNTHETIC_MANIFEST_REPLACE_FAILURE")
            if destination == receipt:
                value = json.loads(Path(source).read_bytes())
                checkpoints.append({"attempted_phase": value["phase"]})
                if kind == "named_receipt_failure" and value["phase"] == "NAMED_STAGED" and "named_receipt" not in injected:
                    injected.add("named_receipt"); raise OSError("SYNTHETIC_NAMED_RECEIPT_FAILURE")
                if kind == "final_receipt_failure" and value["phase"] == "PUBLISHED_PENDING_NATIVE_ACTIVATION" and "final_receipt" not in injected:
                    injected.add("final_receipt"); raise OSError("SYNTHETIC_FINAL_RECEIPT_FAILURE")
            real_replace(source, destination)
            operations.append({"operation": "replace", "destination": str(destination)})
        def flock(fd, flags):
            lock_attempts.append(flags)
            return real_flock(fd, flags)
        held = None
        if kind in {"package_lock_busy", "cycle_lock_busy"}:
            held = (package_lock if kind == "package_lock_busy" else cycle_lock).open("a")
            real_flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        printed = io.StringIO()
        error, rerun_error, replay_error, replay_printed = None, None, None, None
        def exception(exc): return {"type": type(exc).__name__, "message": str(exc)}
        with mock.patch.object(pub, "BASE", base), mock.patch.object(pub, "PACKAGES", packages), mock.patch.object(pub, "STATE", statepath), mock.patch.object(pub, "CONTROL_LOCK", cycle_lock), \
            mock.patch.object(pub.shutil, "copyfileobj", side_effect=copyfile), mock.patch.object(pub.os, "replace", side_effect=replace), \
            mock.patch.object(pub.os, "link", side_effect=link), mock.patch.object(pub.fcntl, "flock", side_effect=flock), mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(printed):
            try: pub.main()
            except Exception as exc: error = exception(exc)
            first_receipt = json.loads(receipt.read_bytes()) if receipt.exists() else None
            first_hashes = {"zip": sha(current_zip.read_bytes()), "manifest": sha(current_manifest.read_bytes()), "named": sha(named.read_bytes()) if named.exists() else None}
            if kind in {"failure_mid_publication", "failure_before_checkpoint", "named_receipt_failure", "final_receipt_failure"}:
                try: pub.main()
                except Exception as exc: rerun_error = exception(exc)
            if kind in {"published_named_missing", "published_named_foreign", "published_named_hardlink", "published_named_valid"}:
                if kind == "published_named_missing": named.unlink()
                if kind == "published_named_foreign": named.write_bytes(b"SYNTHETIC_FOREIGN_NAMED_AFTER_PUBLISHED")
                if kind == "published_named_hardlink": real_link(named, packages / "foreign-link")
                replay_buffer = io.StringIO()
                with contextlib.redirect_stdout(replay_buffer):
                    try: pub.main()
                    except Exception as exc: replay_error = exception(exc)
                replay_printed = replay_buffer.getvalue()
        if held is not None: held.close()
        final_receipt = json.loads(receipt.read_bytes()) if receipt.exists() else None
        artifacts = {str(path.relative_to(root)): {"sha256": sha(path.read_bytes()), "bytes": path.stat().st_size, "links": path.stat().st_nlink}
            for path in root.rglob("*") if path.is_file()}
        retained = None
        if kind in {"named_receipt_failure", "failure_mid_publication", "final_receipt_failure"}:
            retained = ROOT / "recovery-fixtures" / kind
            retained = None
        output = {"error": error, "rerun_error": rerun_error, "replay_error": replay_error, "replay_printed": replay_printed,
            "first_receipt": first_receipt, "first_hashes": first_hashes, "final_receipt": final_receipt,
            "operations": operations, "copies": copies, "injections": injections, "checkpoints": checkpoints,
            "lock_attempts": lock_attempts, "latest_state": state, "artifacts": artifacts,
            "retained_recovery_fixture": str(retained.relative_to(ROOT)) if retained else None, "stdout": printed.getvalue(),
            "zip_is161": sha(current_zip.read_bytes()) == pub.NEW_ZIP, "manifest_is161": sha(current_manifest.read_bytes()) == pub.NEW_MANIFEST}
        case = {"case": kind, "origin": "original14" if kind in OLD_CASES else "R2_delta", "output": output,
            "review_gate": "SYNTHETIC_POSITIVE_CONTROL_NOT_ACTUAL_SOURCE_QUALIFICATION"}
        if kind == "canonical_race":
            case["applicability"] = "OUT_OF_REQUESTED_COOPERATIVE_TWO_LOCK_SCOPE: original callback writes inside replace after the final check; not a new whole-host threat requirement"
        CASES.append(case)
        return output
