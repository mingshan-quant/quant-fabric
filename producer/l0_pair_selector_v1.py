"""Candidate-only three-pair selection over the fixed completed71 L0 chain.

No scan, dispatch, write, new authority or economic qualification. The caller
retains original locks, full J.load, resource guards and atomic reservation.
An explicit call after a closed prior plan is a forward selection hypothesis;
it never changes the old RUN.selector, BTC V2, native mapping or final OOS.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
import re

if __package__ in (None, ""):
    import l0_vectorized_v1 as L
    import l0_refinement_v1 as R
    import l0_run_files_v1 as F
    import l0_downstream_selector_v2 as V
else:
    from producer import l0_vectorized_v1 as L
    from producer import l0_refinement_v1 as R
    from producer import l0_run_files_v1 as F
    from producer import l0_downstream_selector_v2 as V

VERSION = "R41-L0-pair-selector-v1"
KIND = "L0_PAIR_SELECTOR_V1_PROPOSAL"
BTC_V2_SHA256 = "34fd4931b4e049f1ae61edf4a8b670a08f506e28561d30b7e2f9ff04af4fa8aa"
MAX_MANIFEST = 50_000
REF_KEYS = {"pair", "pair_context_id", "pair_context_manifest_sha256"}


def freeze_policy(original_selector, btc_v2_policy):
    old = R._policy(original_selector)
    if (original_selector["policy_sha256"] != F.LEGACY_71_IDENTITY["selector_sha256"]
            or L._hash(F._file(Path(V.__file__))) != BTC_V2_SHA256
            or btc_v2_policy != V.freeze_policy(original_selector)):
        raise ValueError("pair_selector_original_scope_or_BTC_V2_changed")
    body = {
        "version": VERSION, "selector_source_sha256": L._hash(F._file(Path(__file__))),
        "parent_scope_sha256": old["parent_scope_sha256"],
        "previous_selector_sha256": original_selector["policy_sha256"],
        "previous_BTC_V2_policy_sha256": btc_v2_policy["policy_sha256"],
        "previous_BTC_V2_source_sha256": BTC_V2_SHA256,
        "source_run_id": F.LEGACY_71_RUN, "source_header_sha256": F.LEGACY_71_HEADER_SHA256,
        "source": "COMPLETE_ORIGINAL_10000_315_CHAIN_CONFIRMED_EXIT0_READ_ONLY",
        "activation": "EXPLICIT_FORWARD_SWITCH_ONLY_AFTER_PRIOR_PLAN_TERMINAL",
        "pairs": list(L.PAIRS), "families": list(L.FAMILIES),
        "input": "ORIGINAL_H_THREE_FILE_IDENTITY_AND_RESOLVED_PAIR_CONTEXT_REQUIRED",
        "BTC_context_ref": "NULL_ORIGINAL_DEFAULT_INPUT_ONLY_NOT_A_NONBTC_FALLBACK",
        "batch_sizes": [15, 10, 5], "cell_block": 5, "maximum_blocks_per_cell": 3,
        "allocation": "PARENT_HASH_ROTATED_AVAILABLE_FAMILY_THEN_PAIR_FIVE_ITEM_BLOCKS",
        "exploration": "ONE_PER_CELL_BLOCK_OUTSIDE_CURRENT_EXPLOIT_SET", "exploration_fraction": "20%",
        "exploration_rank": "SHA256_POLICY_AND_NATIVE_PAIR_KEY",
        "exploitation_rank": "DESC_MIN_ENTRY_EXIT_BARS_THEN_NATIVE_PAIR_KEY",
        "eligibility": old["eligibility"], "old_final_oos": "FORBIDDEN",
        "research_purpose": "DEVELOPMENT_ONLY", "qualification": "NOT_GRANTED",
        "batch_size": 2, "safe_concurrency": 1, "stage_wall_seconds": 300,
        "authority": "DERIVED_SELECTION_WITHIN_EXISTING_R41_CONTINUING_OWNER",
        "old_history_7200": "SEALED_UNCHANGED_NOT_REUSED",
        "interpretation": "NEW_SELECTION_HYPOTHESIS_NOT_NEW_STRATEGY_OR_COST_APPLICATION_OR_BANDIT_WINNER",
    }
    return {"policy": body, "policy_sha256": L._hash(body)}


def _policy(value, original_selector):
    if value != freeze_policy(original_selector, V.freeze_policy(original_selector)):
        raise ValueError("pair_selector_policy_changed_after_freeze")
    return value["policy"]


def _basis(pair, value, history):
    required = {"pair", "timeframe", "timerange", "engine_version", "data_sha256",
                "config_sha256", "evaluation_sha256", "costs_sha256"}
    if (type(value) is not dict or not required <= set(value) or value["pair"] != pair
            or value["timeframe"] != "1h" or value["timerange"] != history.IS_RANGE
            or value["engine_version"] != "2026.9"
            or any(not R._hex(value[k]) for k in ("config_sha256", "evaluation_sha256", "costs_sha256"))
            or type(value["data_sha256"]) is not dict or not value["data_sha256"]
            or any(not R._hex(v) for v in value["data_sha256"].values())):
        raise ValueError("pair_selector_frozen_pair_basis")
    # Only the stable per-pair input/cost identities enter the new proposal.
    return {k: deepcopy(value[k]) for k in sorted(required)}


def _history(root, state, history, supply):
    pointer = state.get("historical_research", {})
    version = pointer.get("version")
    if not R._hex(version) or not R._hex(pointer.get("manifest_sha256")):
        raise ValueError("pair_selector_original_H_manifest_unknown")
    raw = F._file(F._path(root, "freeze/history/" + version + ".json"), 524_288)
    value = F._decode(raw)
    if (L._hash(raw) != pointer["manifest_sha256"] or value.get("version") != version
            or supply.digest(value.get("identity")) != version
            or value["identity"].get("strategy_module_sha256") != supply.file_hash(Path(history.__file__))
            or value["identity"].get("source_module_sha256") != supply.file_hash(
                F._path(root, "producer/history_runtime.py"))):
        raise ValueError("pair_selector_original_H_manifest_binding")
    return value, L._hash(raw)


def _contexts(root, state, frozen_policy, basis_by_pair, refs, *, history, supply, resolver):
    if (type(basis_by_pair) is not dict or set(basis_by_pair) - set(L.PAIRS)
            or type(refs) is not dict or set(refs) - set(L.PAIRS[1:])):
        raise ValueError("pair_selector_pair_map")
    h, hsha = _history(root, state, history, supply)
    header = F.legacy_header(root, F.LEGACY_71_RUN)
    bases, valid_refs, unavailable = {}, {}, {}
    for pair in L.PAIRS:
        if pair not in basis_by_pair:
            unavailable[pair] = "PAIR_BASIS_MISSING"; continue
        try:
            basis = _basis(pair, basis_by_pair[pair], history)
            data = h["identity"]["data"][pair]; history.validate_data_binding(data, pair)
            source = h["contexts"][pair]
            request = h["identity"]["request"]["pairs"][pair]
            futures = pair.replace("/", "_").replace(":", "_") + "-1h-futures.json"
            old = header["inputs"]["data"][pair]
            if request.get(futures) != {"bytes": old["bytes"], "sha256": old["sha256"]}:
                raise ValueError("pair_selector_H_and_L0_futures_source_differ")
            if pair == L.PAIRS[0]:
                # BTC retains the original default full-file input contract.
                if basis["data_sha256"] != {name: pin["sha256"] for name, pin in request.items()}:
                    raise ValueError("pair_selector_BTC_original_input_changed")
            else:
                ref = refs.get(pair)
                if type(ref) is not dict or set(ref) != REF_KEYS or ref.get("pair") != pair:
                    raise ValueError("PAIR_CONTEXT_REF_MISSING_OR_SHAPE")
                if any(not R._hex(ref[k]) for k in REF_KEYS - {"pair"}):
                    raise ValueError("PAIR_CONTEXT_REF_IDENTITY")
                resolved = resolver(root, dict(ref, stage="IS", timerange=history.IS_RANGE))
                manifest = resolved["manifest"]; identity = manifest["identity"]
                if ({k: resolved.get(k) for k in REF_KEYS} != ref
                        or supply.digest(supply.canonical(manifest) + b"\n") != ref["pair_context_manifest_sha256"]
                        or manifest.get("context_id") != ref["pair_context_id"]
                        or manifest.get("context_id") != supply.digest(identity)
                        or identity.get("pair") != pair or identity.get("data_binding") != data
                        or resolved.get("data_sha256") != source["data_sha256"]
                        or identity.get("input_provenance") != {
                            "kind": "HISTORY_SELECTED_INPUTS_V1", "history_manifest_version": h["version"],
                            "manifest_ref": "freeze/history/" + h["version"] + ".json",
                            "manifest_sha256": hsha, "context_relative": source["relative"]}):
                    raise ValueError("PAIR_CONTEXT_ORIGINAL_H_PROVENANCE")
                lineage = identity.get("lineage", {})
                if (lineage.get("parent_scope_sha256") != frozen_policy["policy"]["parent_scope_sha256"]
                        or lineage.get("l0_run_id") != F.LEGACY_71_RUN
                        or lineage.get("selector_version") != VERSION
                        or lineage.get("selector_sha256") != frozen_policy["policy_sha256"]):
                    raise ValueError("PAIR_CONTEXT_FROZEN_SELECTOR_LINEAGE")
                rules = resolved["rules"]
                expected = {"pair": pair, "timeframe": "1h", "timerange": history.IS_RANGE,
                    "engine_version": rules.get("engine", {}).get("version_expected"),
                    "data_sha256": resolved["data_sha256"], "config_sha256": manifest["config_sha256"],
                    "evaluation_sha256": supply.digest(rules), "costs_sha256": supply.digest(rules["costs"])}
                if basis != expected:
                    raise ValueError("PAIR_CONTEXT_PAIR_COST_OR_INPUT_MISMATCH")
                valid_refs[pair] = deepcopy(ref)
            bases[pair] = basis
        except (ValueError, KeyError, TypeError) as exc:
            code = str(exc)
            unavailable[pair] = code if re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", code) else "PAIR_CONTEXT_VALIDATION_ERROR"
    return bases, valid_refs, unavailable


def _binding(binding):
    keys = {"run_id", "run_sha256", "summary_sha256", "execution_sha256",
            "plan_sha256", "inputs_sha256", "selector_sha256"}
    if (type(binding) is not dict or set(binding) != keys or any(not R._hex(v) for v in binding.values())
            or binding["run_id"] != F.LEGACY_71_RUN or binding["run_sha256"] != F.LEGACY_71_HEADER_SHA256
            or any(binding[k] != F.LEGACY_71_IDENTITY[k] for k in ("plan_sha256", "inputs_sha256", "selector_sha256"))):
        raise ValueError("pair_selector_original_source_binding")


def _select(rows, policy, original_selector, *, seen_native_pair_keys, supply, history,
            actual_parent_plan_id, bases, refs, unavailable_by_pair, source_binding):
    frozen = _policy(policy, original_selector); _binding(source_binding)
    if not R._hex(actual_parent_plan_id): raise ValueError("pair_selector_closed_parent_identity")
    seen = set(seen_native_pair_keys)
    if any(not R._hex(key) for key in seen): raise ValueError("pair_selector_full_seen_unknown")
    pools = {(family, pair): {} for family in L.FAMILIES for pair in L.PAIRS}
    count = 0; ids = set(); cache = {}; digest = hashlib.sha256()
    for row in rows:
        count += 1
        if count > 10_000: raise ValueError("pair_selector_original_result_bound")
        if type(row) is not dict or row.get("candidate_id") in ids:
            raise ValueError("pair_selector_result_duplicate")
        native = R.native_identity(row, supply=supply, history=history, cache=cache)
        ids.add(row["candidate_id"]); digest.update(L._raw(row) + b"\n")
        pair, family = row["pair"], row["family"]
        entry, exit_ = row.get("entry_signal_bars"), row.get("exit_signal_bars")
        if (type(entry) is not int or type(exit_) is not int or min(entry, exit_) < 0
                or max(entry, exit_) > (L.IS_END - L.IS_START) // L.HOUR_MS):
            raise ValueError("pair_selector_signal_counts")
        if pair not in bases or native["native_mechanism_pair_key"] in seen or not entry or not exit_:
            continue
        item = {k: row[k] for k in ("candidate_id", "pair", "timeframe", "family", "first", "second")}
        item.update(native, signal_coverage_score=min(entry, exit_))
        pool = pools[family, pair]; key = native["native_mechanism_pair_key"]
        if key in pool and pool[key] != item: raise ValueError("pair_selector_native_conflict")
        pool[key] = item
    if count != 10_000: raise ValueError("pair_selector_complete_result_count")
    eligible = {family: {pair: len(pools[family, pair]) for pair in L.PAIRS} for family in L.FAMILIES}
    blocks = {cell: min(3, len(pool) // 5) for cell, pool in pools.items()}
    target = min(3, sum(blocks.values()))
    common = {"policy_sha256": policy["policy_sha256"], "source_binding": deepcopy(source_binding),
        "derived_verified_rows_sha256": digest.hexdigest(), "eligible_by_family_pair": eligible,
        "unavailable_by_pair": deepcopy(unavailable_by_pair), "qualification": "NOT_GRANTED"}
    if not target: return dict(common, state="WAIT_NO_COMPLETE_FIVE_ITEM_RESOLVED_PAIR_BLOCK", candidates=[])
    families = [f for f in L.FAMILIES if any(blocks[f, p] for p in L.PAIRS)]
    rotation = int(actual_parent_plan_id, 16) % len(families)
    order = families[rotation:] + families[:rotation]
    allocation = {cell: 0 for cell in pools}; offsets = {}
    for f in order:
        pairs = [p for p in L.PAIRS if blocks[f, p]]
        start = (int(actual_parent_plan_id, 16) // len(families) + L.FAMILIES.index(f)) % len(pairs)
        offsets[f] = pairs[start:] + pairs[:start]
    while sum(allocation.values()) < target:
        for f in order:
            for p in offsets[f]:
                if allocation[f, p] < blocks[f, p]:
                    allocation[f, p] += 1
                    offsets[f] = offsets[f][offsets[f].index(p)+1:] + offsets[f][:offsets[f].index(p)+1]
                    break
            if sum(allocation.values()) == target: break
    selected = []
    for family, pair in pools:
        n = allocation[family, pair]
        if not n: continue
        ranked = sorted(pools[family, pair].values(), key=lambda r: (-r["signal_coverage_score"], r["native_mechanism_pair_key"]))
        exploit = ranked[:4*n]; used = {r["native_mechanism_pair_key"] for r in exploit}
        explore = sorted((r for r in ranked if r["native_mechanism_pair_key"] not in used),
            key=lambda r: L._hash([policy["policy_sha256"], r["native_mechanism_pair_key"]]))[:n]
        for row, label in [(r,"EXPLOIT") for r in exploit] + [(r,"EXPLORE") for r in explore]:
            item = deepcopy(row); item["selection"] = label
            prefix = {"trend":"R41L0T", "mean_reversion":"MRR41L0", "breakout":"BOR41L0"}[family]
            item["param_id"] = prefix + row["native_mechanism_pair_key"][:16]
            item["strategy_class"] = "QFThin" + item["param_id"]
            item["source_sha256"] = supply.digest(supply.render(item["frozen_row"], item["param_id"]).encode())
            item.update(stage="IS", timerange=history.IS_RANGE, research_purpose="DEVELOPMENT_ONLY")
            item["pair_context_ref"] = None  # Explicit original BTC default, never an ETH/BNB fallback.
            if pair != L.PAIRS[0]:
                item.update(deepcopy(refs[pair])); item["pair_context_ref"] = deepcopy(refs[pair])
            selected.append(item)
    body = dict(common, schema_version=1, kind=KIND, selection_hypothesis=VERSION,
        parent_plan_id=actual_parent_plan_id, parent_scope_sha256=frozen["parent_scope_sha256"],
        selector_source_sha256=frozen["selector_source_sha256"], l0_run_id=F.LEGACY_71_RUN,
        basis_by_pair=deepcopy(bases), pair_context_refs=deepcopy(refs), candidates=selected,
        candidate_count=target*5, exploration_count=target, exploration_fraction="20%",
        allocation_by_family_pair={f:{p:allocation[f,p]*5 for p in L.PAIRS} for f in L.FAMILIES},
        batch_size=2, safe_concurrency=1, stage_wall_seconds=300, old_history_7200="UNCHANGED_NOT_REUSED",
        admission="ORIGINAL_LOOP_CORE_WRITE_ATOMIC_INTENT_REQUIRED", economic_or_bandit_winner=False)
    if len(L._raw(body)) > MAX_MANIFEST: raise ValueError("pair_selector_finite_manifest_bound")
    return {"state":"PROPOSAL_ONLY_NOT_RESERVED", "proposal_sha256":L._hash(body), "proposal":body}


def propose(root, state, frozen_policy, *, actual_parent_plan_id, seen_native_pair_keys,
            supply, history, basis_by_pair, pair_context_refs):
    """Read existing state/contexts/315 files only, after caller's full J.load.

    Missing or invalid pair inputs cannot become BTC fallback. Their explicit
    WAIT reasons accompany any independently valid pair proposal. A broken
    global history/L0/seen/parent chain rejects this whole call.
    """
    if __package__ in (None, ""):
        import continuing_plan as C
        import input_versions as I
    else:
        from producer.windows_runtime.producer import continuing_plan as C
        from producer.windows_runtime.producer import input_versions as I
    root = Path(root)
    archived = state.get("supply",{}).get("closed_jobs_v1",{})
    if (type(archived) is not dict or archived.get("archived_count",0)
            and not R._hex(state.get("__closed_jobs_control_sha256"))):
        raise ValueError("pair_selector_full_J_logical_view_required")
    R.check_parent_terminal(state, actual_parent_plan_id=state.get("continuing_research",{}).get("plan_id"))
    pointer = state.get("l0_refinement",{}); last = pointer.get("active_proposal")
    if (pointer.get("state") not in {"NATIVE_PLAN_ACTIVE","WAIT_L0_SCOPE_EXHAUSTED"}
            or not R._hex(last) or last != actual_parent_plan_id or pointer.get("last_closed_plan") != last
            or pointer.get("run_id") != F.LEGACY_71_RUN
            or any(not R._hex(pointer.get(k)) for k in ("summary_sha256","execution_sha256"))):
        raise ValueError("pair_selector_closed_prior_plan_required")
    seen = set(seen_native_pair_keys)
    if C._seen(root,state["supply"]["jobs"]) != seen:
        raise ValueError("pair_selector_full_original_seen_required")
    header = F.legacy_header(root,F.LEGACY_71_RUN); _policy(frozen_policy,header["selector"])
    bases, refs, unavailable = _contexts(root,state,frozen_policy,basis_by_pair,pair_context_refs,
        history=history,supply=supply,resolver=I.resolve)
    if L.PAIRS[0] in bases and _basis(L.PAIRS[0],C._basis(root)[2],history) != bases[L.PAIRS[0]]:
        raise ValueError("pair_selector_current_BTC_basis_changed")
    previous = F._decode(F._file(F._path(root,"freeze/l0/plans/"+last+".json"),MAX_MANIFEST))
    body = previous.get("proposal",{})
    allowed = {"L0_INFORMED_BTC_DEVELOPMENT_PROPOSAL":header["selector"]["policy_sha256"],
               V.KIND:V.freeze_policy(header["selector"])["policy_sha256"], KIND:frozen_policy["policy_sha256"]}
    if (previous.get("proposal_sha256") != last or L._hash(body) != last or body.get("kind") not in allowed
            or body.get("policy_sha256") != allowed.get(body.get("kind")) or body.get("l0_run_id") != F.LEGACY_71_RUN
            or body.get("parent_scope_sha256") != frozen_policy["policy"]["parent_scope_sha256"]):
        raise ValueError("pair_selector_prior_manifest_identity")
    old_bases = body.get("basis_by_pair") if body.get("kind") == KIND else {L.PAIRS[0]:body.get("basis")}
    if type(old_bases) is not dict or any(p not in bases or _basis(p,b,history) != bases[p] for p,b in old_bases.items()):
        raise ValueError("pair_selector_prior_basis_unavailable_or_changed")
    expected = set()
    for item in body.get("candidates",[]):
        pair = item.get("pair"); semantic = item.get("native_mechanism_semantic_sha256")
        if pair not in L.PAIRS or not R._hex(semantic): raise ValueError("pair_selector_prior_native_identity")
        key = history.candidate_identity_key(pair,semantic)
        if key != item.get("native_mechanism_pair_key") or key in expected:
            raise ValueError("pair_selector_prior_native_identity")
        expected.add(key)
    terminal = set()
    for job in state["supply"]["jobs"]:
        if job.get("continuing_plan_id") != last or job.get("status") not in {"PACKAGED","FAILED"}: continue
        pair = job.get("pair",L.PAIRS[0]) if any(k in job for k in REF_KEYS-{"pair"}) else L.PAIRS[0]
        if pair not in L.PAIRS: raise ValueError("pair_selector_terminal_pair_identity")
        terminal.add(history.candidate_identity_key(pair,job.get("mechanism_semantic_sha256","")))
    if not expected or not expected <= terminal: raise ValueError("pair_selector_prior_native_work_unresolved")
    binding = {"run_id":F.LEGACY_71_RUN,"run_sha256":F.LEGACY_71_HEADER_SHA256,
        "summary_sha256":pointer["summary_sha256"],"execution_sha256":pointer["execution_sha256"],
        **{k:F.LEGACY_71_IDENTITY[k] for k in ("plan_sha256","inputs_sha256","selector_sha256")}}
    return _select(F.result_rows(root,F.LEGACY_71_RUN,legacy_proof=pointer,supply=supply),frozen_policy,
        header["selector"],seen_native_pair_keys=seen,supply=supply,history=history,
        actual_parent_plan_id=actual_parent_plan_id,bases=bases,refs=refs,unavailable_by_pair=unavailable,source_binding=binding)
