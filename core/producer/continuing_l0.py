"""L0 refinement in the original C/core-lock transaction; no second dispatcher.

The FT child calculates bounded D records. This parent alone owns state and
lets the existing replenish intent reserve native jobs after a complete chain.
Unknown exits stop this branch; old history, charges and outbox remain intact.
"""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import supply_core as S
import historical_research_v1 as H
import l0_vectorized_v1 as L
import l0_refinement_v1 as R
import l0_run_files_v1 as F

VERSION = "R41-original-loop-L0-v1"
LIMITS = {"wall_seconds": 300, "cpu_seconds": 400}
RUNNER_SHA256 = '5bb494c3891511ca26bf1ec632f988729245c731f039a7c41ddf19edd6830f73'
DOWNSTREAM_SELECTOR_SHA256 = 'd868d618202e50b8c00670980deb5ee96048a622d2e68ad05a404fbcea71d418'
PAIR_SELECTOR_SHA256 = '847a2d5e0b8db74d7ebc011a04b0853d2bafa0911f3777bd3da68d4e3e24ef38'
DATA = {
    "BTC/USDT:USDT": (725101, "fa4c7658a976515cc5bed023d5d5329942544e0f1a93e47ea3f54065d2e346c5"),
    "ETH/USDT:USDT": (717342, "892cb5401c5d6605ee71a53852d981bec8065472525001a5e34c0a129266bc95"),
    "BNB/USDT:USDT": (594028, "6a0b973b3ce320c560815db1af28fb2fcb25f03b09a91c3e4b17b3952e99eb10"),
}


def _put(root, state):
    if len(S.canonical(state.get("l0_refinement", {}))) > 2048:
        raise ValueError("l0_pointer_bound")
    R.check_state_bound(state,root=root)
    S.save_state(root, state)


def _freeze(root, value, relative):
    path = F._path(root, relative)
    raw = L._raw(value) + b"\n"
    if len(raw) > 50_000:
        raise ValueError("l0_freeze_bound")
    S.exclusive(path, raw)
    return relative


def _inputs(plan):
    value = {"schema_version": 1, "plan_sha256": plan["plan_sha256"],
             "source_kind": "PRODUCTION_HISTORY", "as_of_ms": L.IS_END, "data": {}}
    for pair, (size, digest) in DATA.items():
        value["data"][pair] = {"storage": "FT_USERDATA", "format": "JSON",
            "path": "futures/" + pair.split("/")[0] + "_USDT_USDT-1h-futures.json",
            "bytes": size, "sha256": digest}
    return F.manifest(value, plan)


def _runtime(python):
    """One bounded metadata probe of the already installed FT interpreter."""
    if os.name != "nt" and (sys.platform != "linux" or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"):
        raise ValueError("l0_linux_arm64_runtime_not_verified")
    import psutil
    code = ("import json,sys,psutil,freqtrade,platform;"
            "print(json.dumps({'version':freqtrade.__version__,'executable':sys.executable,"
            "'base_executable':sys._base_executable,'actual_executable':psutil.Process().exe(),'machine':platform.machine(),'system':platform.system()}))")
    probe = subprocess.run([python, "-c", code], capture_output=True, timeout=8,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if probe.returncode != 0 or len(probe.stdout) > 4096:
        raise ValueError("l0_ft_metadata_probe_failed")
    value = json.loads(probe.stdout)
    if (os.name != "nt" and (value.get("system") != "Linux" or value.get("machine") not in {"aarch64", "arm64"})):
        raise ValueError("l0_linux_arm64_runtime_not_verified")
    if (value.get("version") != "2026.9"
            or not os.path.samefile(value["executable"], F.FT_LAUNCHER)
            or not os.path.samefile(value["base_executable"], value["actual_executable"])):
        raise ValueError("l0_ft_metadata_identity")
    return {"owner_executable": psutil.Process().exe(),
            "launcher_executable": value["actual_executable"], "base_executable": value["actual_executable"]}


def _runner(root):
    path = F._path(root, "runner/research_item.py")
    if RUNNER_SHA256 is None or L._hash(F._file(path)) != RUNNER_SHA256:
        raise ValueError("l0_runner_source_pin")
    spec = importlib.util.spec_from_file_location("qf_l0_original_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = str(root)
    module.HISTORICAL_JOB = None
    return module


def _settled_blocks(directory):
    header = F._json(directory / "RUN.json")
    if type(header) is not dict:
        raise ValueError("l0_wait_run_identity")
    expected = F.experiment(header["plan"], header["inputs"], header["selector"])
    if header.get("run_id") != directory.name or {k: header[k] for k in ("run_id", "identity")} != expected:
        raise ValueError("l0_wait_run_identity")
    intents, results = list(directory.glob("block-*.intent.json")), list(directory.glob("block-*.result.json"))
    count = len(intents)
    if ({p.name for p in intents} != {"block-%05d.intent.json" % i for i in range(count)}
            or {p.name for p in results} != {"block-%05d.result.json" % i for i in range(count)}):
        raise ValueError("l0_unknown_or_gapped_blocks_no_recompute")
    import itertools
    chain, index, processed = L._hash(header), 0, 0
    for pair in L.PAIRS:
        stream = (row for row in L.candidates(header["plan"]) if row["pair"] == pair)
        while True:
            chunk = list(itertools.islice(stream, F.BLOCK_SIZE))
            if not chunk or index == count:
                break
            a = F._json(directory / ("block-%05d.intent.json" % index))
            b = F._json(directory / ("block-%05d.result.json" % index))
            target = {"run_id": directory.name, "block_index": index, "previous_sha256": chain,
                      "candidate_ids": [row["candidate_id"] for row in chunk]}
            if (type(b) is not dict or a != target or b.get("intent_sha256") != L._hash(a)
                    or b.get("result_sha256") != L._hash(b.get("result"))
                    or type(b.get("result")) is not dict
                    or [row["candidate_id"] for row in b["result"]["results"]] != target["candidate_ids"]):
                raise ValueError("l0_committed_block_binding")
            chain = b["result_sha256"]
            processed += len(chunk)
            index += 1
        if index == count:
            break
    if index != count:
        raise ValueError("l0_wait_block_count")
    return processed


def _log(path):
    path = Path(path)
    stat = path.lstat()
    if path.is_symlink() or not path.is_file() or stat.st_nlink != 1 or not 0 <= stat.st_size <= 65_536:
        raise ValueError("l0_attempt_log_bound")
    raw = path.read_bytes()
    if len(raw) != stat.st_size or path.stat().st_mtime_ns != stat.st_mtime_ns:
        raise ValueError("l0_attempt_log_changed")
    return raw


def _wait_status(path, run_id):
    try:
        value = json.loads(_log(path).decode("utf-8").splitlines()[-1])
    except (IndexError, ValueError):
        raise ValueError("l0_explicit_wait_missing")
    if (type(value) is not dict or value.get("state") != "WAIT_RESOURCE"
            or value.get("run_id") != run_id or type(value.get("processed")) is not int):
        raise ValueError("l0_explicit_wait_missing")
    return value


def _archive_safe_wait(root, path, receipt):
    """Only an explicit settled WAIT may resume remaining blocks, never unknown work."""
    result = receipt.get("result", {})
    if (receipt.get("status") != "EXITED" or result.get("exit_code") != 0
            or result.get("timed_out") or result.get("resource_stop")
            or not receipt.get("pid") or not receipt.get("born")
            or S.process_alive(receipt["pid"], receipt["born"]) is not False):
        raise ValueError("l0_prior_exit_unknown_or_failed_no_recompute")
    last = _wait_status(path.parent / "l0.stdout.txt", path.parent.name)
    if last["processed"] != _settled_blocks(path.parent):
        raise ValueError("l0_wait_processed_prefix_changed")
    raw = F._file(path)
    archive = path.parent / "attempts" / L._hash(raw)
    for name in ("l0.execution.json", "l0.stdout.txt", "l0.stderr.txt"):
        source = path.parent / name
        data = _log(source)
        S.exclusive(archive / name, data)
    if F._file(path) != raw:
        raise ValueError("l0_wait_receipt_changed")
    return L._hash(raw)


def _calibrate(root, state, plan, inputs, selector):
    exp = F.experiment(plan, inputs, selector)
    run_id = exp["run_id"]
    pointer = state.setdefault("l0_refinement", {})
    prior = pointer.get("run_id")
    if prior not in (None, run_id):
        # A storage-reader release changes adapter source hashes, not the old
        # completed scientific request. No new run directory/receipt/Popen.
        return F.completed_legacy(root, prior, plan=plan, inputs=inputs, selector=selector,
            proof=pointer, supply=S)
    if prior is None and F._path(root,"items/l0/"+F.LEGACY_71_RUN+"/RUN.json").exists():
        F.legacy_header(root,F.LEGACY_71_RUN,plan=plan,inputs=inputs,selector=selector)
        raise ValueError("l0_orphan_legacy_science_no_recompute")
    directory = F._path(root, "items/l0/" + run_id)
    directory.mkdir(parents=True, exist_ok=True)
    runner = _runner(root)
    runner.INPUT_BINDING = {"kind": VERSION, "run_id": run_id}
    prefix = "freeze/l0/" + run_id + "/"
    files = [_freeze(root, obj, prefix + name) for obj, name in
             ((plan, "plan.json"), (inputs, "inputs.json"), (selector, "selector.json"))]
    args = [str(F._path(root, "producer/l0_run_files_v1.py")), "--root", str(root),
            "--plan", files[0], "--inputs", files[1], "--selector", files[2], "--delegated"]
    binding = S.digest({"argv": args, "python": runner.PY,
                        "input_binding": runner.INPUT_BINDING, "auxiliary_limits": LIMITS})
    path = directory / "l0.execution.json"
    old = S.load(path, {})
    summary_path = directory / "SUMMARY.json"
    if summary_path.exists():
        # A scientific summary is not a process-exit receipt. Preserve an
        # unknown/live invocation rather than scheduling beside its old child.
        if (old.get("binding") != binding or old.get("status") != "EXITED"
                or old.get("result", {}).get("exit_code") != 0
                or old["result"].get("resource_stop") or old["result"].get("timed_out")
                or not old.get("pid") or not old.get("born")
                or S.process_alive(old["pid"], old["born"]) is not False):
            raise ValueError("l0_complete_summary_without_confirmed_exit")
        for _ in F.result_rows(root, run_id,legacy_proof=pointer,supply=S):
            pass
        pointer.update(run_id=run_id, state="COMPLETE", summary_sha256=S.file_hash(summary_path),
                       execution_sha256=S.file_hash(path))
        _put(root, state)
        return run_id
    if old:
        if old.get("binding") != binding:
            raise ValueError("l0_invocation_changed")
        saved = _archive_safe_wait(root, path, old)
        pointer.update(state="RESUME_SETTLED_WAIT", resume_receipt_sha256=saved)
        _put(root, state)  # Durable transition before replacing the receipt pointer.
        if S.file_hash(path) != saved:
            raise ValueError("l0_wait_receipt_changed")
        path.unlink()
    elif pointer.get("attempt") or pointer.get("execution_receipt"):
        # A lost STARTING/RUNNING receipt is uncertain work, not first launch.
        saved = pointer.get("resume_receipt_sha256")
        if pointer.get("state") != "RESUME_SETTLED_WAIT" or not R._hex(saved):
            raise ValueError("l0_missing_prior_receipt_no_recompute")
        archived = directory / "attempts" / saved / "l0.execution.json"
        prior = F._json(archived)
        if (S.file_hash(archived) != saved or prior.get("binding") != binding
                or prior.get("status") != "EXITED" or prior.get("result", {}).get("exit_code") != 0
                or prior["result"].get("timed_out") or prior["result"].get("resource_stop")
                or not prior.get("pid") or not prior.get("born")
                or S.process_alive(prior["pid"], prior["born"]) is not False):
            raise ValueError("l0_resume_archive_identity")
        status = _wait_status(archived.parent/"l0.stdout.txt", run_id)
        if status["processed"] != _settled_blocks(directory):
            raise ValueError("l0_wait_processed_prefix_changed")
    import psutil
    pointer.update(run_id=run_id, state="CHILD_STARTING", parent_pid=os.getpid(),
        parent_born=psutil.Process().create_time(), runtime_identity=_runtime(runner.PY),
        execution_receipt={"relative": "items/l0/" + run_id + "/l0.execution.json",
                           "binding": binding, "sha256": None},
        attempt=int(pointer.get("attempt", 0)) + 1)
    pointer.pop("resume_receipt_sha256", None)
    _put(root, state)  # Before any Popen; original owner holds both original locks.
    def running(receipt_path, receipt):
        if receipt_path != path or receipt.get("binding") != binding:
            raise ValueError("l0_spawn_receipt_wrong_binding")
        pointer["execution_receipt"]["sha256"] = S.file_hash(path)
        _put(root, state)
    result = runner.run_freqtrade(args, "l0", str(directory),
        auxiliary_limits=LIMITS, on_running=running)
    pointer["execution_sha256"] = S.file_hash(path)
    if result.get("exit_code") != 0 or result.get("resource_stop") or result.get("timed_out"):
        pointer.update(state="RECONCILE_REQUIRED", reason="l0_failed_or_unknown_no_recompute")
        _put(root, state)
        raise ValueError("l0_failed_or_unknown_no_recompute")
    if not summary_path.exists():
        # Valid WAIT can resume only via the explicitly checked archive above.
        pointer.update(state="WAIT_RESOURCE", reason="l0_no_complete_summary")
        _put(root, state)
        return None
    for _ in F.result_rows(root, run_id,legacy_proof=pointer,supply=S):
        pass
    pointer.update(state="COMPLETE", summary_sha256=S.file_hash(summary_path))
    _put(root, state)
    return run_id


def _specs(proposal, seen):
    body = proposal["proposal"]
    values = []
    for item in body["candidates"]:
        pair = item.get("pair", H.PAIRS[0])
        explicit = any(k in item for k in ("pair_context_id", "pair_context_manifest_sha256"))
        if pair not in H.PAIRS or (pair != H.PAIRS[0] and not explicit):
            raise ValueError("l0_pair_context_not_frozen")
        if explicit and (pair not in H.PAIRS[1:] or any(type(item.get(k)) is not str
                or not H.HEX.fullmatch(item[k]) for k in ("pair_context_id", "pair_context_manifest_sha256", "source_sha256"))
                or item["native_mechanism_pair_key"] != H.candidate_identity_key(pair, item["native_mechanism_semantic_sha256"])):
            raise ValueError("l0_pair_context_identity")
        if item["native_mechanism_pair_key"] in seen:
            continue
        row = deepcopy(item["frozen_row"])
        values.append({"legacy_param_id": item["param_id"], "reuse_param_id": item["param_id"],
            "family": item["family"], "row": row, "stage": "IS", "timerange": H.IS_RANGE,
            "coordinate": [item["family"], str(row["ema_fast"]), str(row["ema_slow"]),
                           str(row["minimal_roi"]), str(row["stoploss"])],
            "continuing_plan_id": proposal["proposal_sha256"], "research_purpose": "DEVELOPMENT_ONLY",
            "mechanism_semantic_sha256": item["native_mechanism_semantic_sha256"]})
        if explicit:
            values[-1].update({k:item[k] for k in
                ("pair", "pair_context_id", "pair_context_manifest_sha256", "source_sha256")})
        elif body.get("kind") not in (None, "L0_INFORMED_BTC_DEVELOPMENT_PROPOSAL"):
            values[-1]["source_sha256"] = item["source_sha256"]
    return values


def _terminal_pair_key(job):
    pair = H.PAIRS[0]
    if any(k in job for k in ("pair_context_id", "pair_context_manifest_sha256")):
        pair = job.get("pair")
        if pair not in H.PAIRS[1:]:
            raise ValueError("l0_terminal_pair_identity")
    return H.candidate_identity_key(pair, job.get("mechanism_semantic_sha256", ""))


def _downstream_module(root):
    """Only the fixed installed helper, never a repo/cwd fallback or hot swap."""
    path = F._path(root, "producer/l0_downstream_selector_v2.py")
    if not path.is_file():
        return None
    raw = F._file(path)
    if L._hash(raw) != DOWNSTREAM_SELECTOR_SHA256:
        raise ValueError("l0_downstream_selector_source_pin")
    name = "l0_downstream_selector_v2"
    if name in sys.modules:
        module = sys.modules[name]
        origin = getattr(getattr(module, "__spec__", None), "origin", None)
        if (not getattr(module, "__file__", None) or not origin
                or Path(module.__file__).resolve() != path.resolve()
                or Path(origin).resolve() != path.resolve()):
            raise ValueError("l0_downstream_selector_installed_origin")
        return module
    # Do not ask sys.path to find or execute a same-named module. Compile the
    # exact pinned bytes above rather than re-opening a loader/bytecode path.
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("l0_downstream_selector_installed_origin")
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    sys.modules[name] = module
    return module


def _downstream(root, state, original_selector, *, parent, basis, seen):
    """Optional fixed BTC-only hypothesis in the original C/S transaction."""
    module = _downstream_module(root)
    if module is None:
        return None, None
    policy = module.freeze_policy(original_selector)
    rel = "freeze/l0/selectors/v2/" + policy["policy_sha256"] + ".json"
    _freeze(root, policy, rel)  # Freeze the new hypothesis before V2 selection.
    result = module.propose(root, state, policy, seen_native_pair_keys=seen,
        supply=S, history=H, actual_parent_plan_id=parent, basis=basis)
    return result, rel


def _downstream_sources(root, pointer, proposal, original_selector, sources):
    """An active V2 plan reuses its frozen policy, never silently changes it."""
    if proposal.get("kind") != "L0_DOWNSTREAM_SELECTOR_V2_PROPOSAL":
        return sources
    module = _downstream_module(root)
    if module is None:
        raise ValueError("l0_active_downstream_selector_missing")
    policy = module.freeze_policy(original_selector)
    rel = "freeze/l0/selectors/v2/" + policy["policy_sha256"] + ".json"
    path = F._path(root, rel)
    # Existing active_proposal already anchors this body's policy hash. Do not
    # duplicate policy/hash objects in the original 2KiB control pointer.
    if (proposal.get("policy_sha256") != policy["policy_sha256"]
            or F._file(path) != L._raw(policy) + b"\n"):
        raise ValueError("l0_active_downstream_policy_identity")
    return dict(sources, l0_downstream_policy_manifest=S.file_hash(path))


def _pair_selector_module(root):
    """Load one fixed installed extension; its V2 import is pinned beforehand."""
    path = F._path(root, "producer/l0_pair_selector_v1.py")
    if not path.is_file():
        return None
    raw = F._file(path)
    if L._hash(raw) != PAIR_SELECTOR_SHA256:
        raise ValueError("l0_pair_selector_source_pin")
    if _downstream_module(root) is None:
        raise ValueError("l0_pair_selector_BTC_V2_missing")
    name = "l0_pair_selector_v1"
    if name in sys.modules:
        module = sys.modules[name]
        origin = getattr(getattr(module, "__spec__", None), "origin", None)
        if (not getattr(module, "__file__", None) or not origin
                or Path(module.__file__).resolve() != path.resolve()
                or Path(origin).resolve() != path.resolve()):
            raise ValueError("l0_pair_selector_installed_origin")
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("l0_pair_selector_installed_origin")
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    sys.modules[name] = module
    return module


def _pair_policy(root, original_selector):
    module = _pair_selector_module(root)
    if module is None:
        return None, None, None
    v2 = _downstream_module(root)
    policy = module.freeze_policy(original_selector, v2.freeze_policy(original_selector))
    relative = "freeze/l0/selectors/pairs-v1/" + policy["policy_sha256"] + ".json"
    _freeze(root, policy, relative)
    return module, policy, relative


def _pair_sources(root, proposal, original_selector, sources):
    if proposal.get("kind") != "L0_PAIR_SELECTOR_V1_PROPOSAL":
        return _downstream_sources(root, None, proposal, original_selector, sources)
    module = _pair_selector_module(root)
    if module is None:
        raise ValueError("l0_active_pair_policy_identity")
    v2 = _downstream_module(root)
    policy = module.freeze_policy(original_selector, v2.freeze_policy(original_selector))
    relative = "freeze/l0/selectors/pairs-v1/" + policy["policy_sha256"] + ".json"
    if (proposal.get("policy_sha256") != policy["policy_sha256"]
            or F._file(F._path(root, relative)) != L._raw(policy) + b"\n"):
        raise ValueError("l0_active_pair_policy_identity")
    return dict(sources, l0_pair_policy_manifest=S.file_hash(F._path(root, relative)))


def _pair_next(root, state, original_selector, *, parent, basis, seen):
    """Forward switch at a closed plan, under the original Core transaction."""
    if not F._path(root, "producer/l0_pair_selector_v1.py").is_file():
        return None, None
    import input_versions as I
    import continuing_plan as C
    if not C._authorized(root, state):
        raise ValueError("l0_pair_original_authority")
    module, policy, relative = _pair_policy(root, original_selector)
    if module is None:
        return None, None
    lineage = {"parent_scope_sha256": S.digest(C.RULE), "parent_plan_id": parent,
        "l0_run_id": state["l0_refinement"]["run_id"], "selector_version": module.VERSION,
        "selector_sha256": policy["policy_sha256"]}
    bases, refs, waiting = {H.PAIRS[0]: basis}, {}, {}
    for pair in H.PAIRS[1:]:
        try:
            context = I.freeze_pair_context_locked(root, state, pair, lineage)
            refs[pair] = {k: context[k] for k in
                ("pair", "pair_context_id", "pair_context_manifest_sha256")}
            rules = context["rules"]
            bases[pair] = {"pair": pair, "timeframe": "1h", "timerange": H.IS_RANGE,
                "engine_version": rules["engine"]["version_expected"],
                "data_sha256": context["data_sha256"],
                "config_sha256": context["manifest"]["config_sha256"],
                "evaluation_sha256": S.digest(rules), "costs_sha256": S.digest(rules["costs"])}
        except (ValueError, FileNotFoundError) as exc:
            # A missing/invalid pair stays unavailable, never borrows BTC inputs.
            reason = str(exc)
            waiting[pair] = reason if len(reason) <= 160 else type(exc).__name__
    if waiting:
        state["pair_context_wait"] = waiting
    else:
        state.pop("pair_context_wait", None)
    result = module.propose(root, state, policy, actual_parent_plan_id=parent,
        seen_native_pair_keys=seen, supply=S, history=H,
        basis_by_pair=bases, pair_context_refs=refs)
    return result, relative


def options(root, state, *, basis, rules, sources, seen):
    """Called only after original C grid is exhausted, under its existing lock."""
    parent = state.get("continuing_research", {}).get("plan_id")
    R.check_parent_terminal(state, actual_parent_plan_id=parent)
    F.load_native(root)  # Actual unchanged S/H/T, not caller-provided replacements.
    import continuing_plan as C
    plan = L.freeze_plan(limit=10_000, mode="PRODUCTION_HISTORY")
    selector = R.freeze_selector(S.digest(C.RULE))
    run_id = _calibrate(root, state, plan, _inputs(plan), selector)
    if run_id is None:
        return [], rules, sources
    pointer = state["l0_refinement"]
    last = pointer.get("active_proposal")
    if last:
        previous = F._json(F._path(root, "freeze/l0/plans/" + last + ".json"))
        if previous.get("proposal_sha256") != last or L._hash(previous.get("proposal")) != last:
            raise ValueError("l0_active_proposal_identity")
        paired = previous["proposal"].get("kind") == "L0_PAIR_SELECTOR_V1_PROPOSAL"
        previous_basis = previous["proposal"].get("basis")
        if paired:
            previous_basis = previous["proposal"].get("basis_by_pair", {}).get(H.PAIRS[0])
            if previous_basis is not None:
                module = _pair_selector_module(root)
                if module is None or module._basis(H.PAIRS[0], basis, H) != previous_basis:
                    raise ValueError("l0_active_BTC_basis_changed")
        if (not paired and previous_basis != basis) or previous["proposal"].get("l0_run_id") != run_id:
            raise ValueError("l0_active_basis_changed")
        if paired:
            # Completion does not erase the old policy's provenance requirement.
            # Verify before any next-plan helper could create a policy file.
            _pair_sources(root, previous["proposal"], selector, sources)
        remaining = _specs(previous, seen)
        if remaining:
            projected_sources = dict(sources, l0_plan_manifest=S.file_hash(
                F._path(root, "freeze/l0/plans/" + last + ".json")))
            return remaining, rules, _pair_sources(root, previous["proposal"], selector, projected_sources)
        expected = {row["native_mechanism_pair_key"] for row in previous["proposal"]["candidates"]}
        terminal = {_terminal_pair_key(job)
            for job in state["supply"]["jobs"] if job.get("continuing_plan_id") == last
            and job.get("status") in {"PACKAGED", "LOCAL_RESULT_READY", "FAILED"}}
        if not expected <= terminal:
            raise ValueError("l0_current_plan_not_terminal")
        if pointer.get("last_closed_plan") != last:
            pointer.update(closed_plan_count=int(pointer.get("closed_plan_count", 0)) + 1,
                           last_closed_plan=last)
        parent = last
    pair_policy = None
    proposed = None
    if last:
        proposed, pair_policy = _pair_next(root, state, selector,
            parent=parent, basis=basis, seen=seen)
    if proposed is None:
        proposed = R.select_next(F.result_rows(root, run_id,legacy_proof=pointer,supply=S), selector, seen_native_pair_keys=seen,
            supply=S, history=H, actual_parent_plan_id=parent, basis=basis,
            l0_run_id=run_id, source_kind="PRODUCTION_HISTORY")
    downstream_policy = None
    if proposed.get("state") == "INSUFFICIENT_UNTRIED_BTC_L0_SIGNALS":
        # This is a new, explicit selection hypothesis; never alter the old
        # RUN.selector or scientific identity to make old results appear new.
        pointer.update(state="WAIT_L0_SCOPE_EXHAUSTED", reason=proposed["state"])
        next_proposal, downstream_policy = _downstream(root, state, selector,
            parent=parent, basis=basis, seen=seen)
        if next_proposal is not None:
            proposed = next_proposal
    if proposed.get("state") != "PROPOSAL_ONLY_NOT_RESERVED":
        pointer.update(state="WAIT_L0_SCOPE_EXHAUSTED", reason=proposed["state"])
        _put(root, state)
        return [], rules, sources
    rel = "freeze/l0/plans/" + proposed["proposal_sha256"] + ".json"
    _freeze(root, proposed, rel)
    pointer.update(active_proposal=proposed["proposal_sha256"], state="NATIVE_PLAN_ACTIVE")
    state.pop("continuing_wait", None)
    _put(root, state)
    updated_sources = dict(sources, l0_plan_manifest=S.file_hash(F._path(root, rel)))
    if downstream_policy is not None:
        updated_sources["l0_downstream_policy_manifest"] = S.file_hash(F._path(root, downstream_policy))
    if pair_policy is not None:
        updated_sources["l0_pair_policy_manifest"] = S.file_hash(F._path(root, pair_policy))
    return _specs(proposed, seen), rules, updated_sources
