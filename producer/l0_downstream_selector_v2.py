"""Candidate downstream-selection hypothesis over the completed old L0 chain.

No scan, dispatch, reservation, state/file write, new authority or qualification.
Main may later call propose() under its original core-write/single-writer lock.
The old RUN/selector and numerical/native mapping sources remain unchanged.
"""
from copy import deepcopy
import hashlib
from pathlib import Path

if __package__ in (None, ""):
    import l0_vectorized_v1 as L
    import l0_refinement_v1 as R
    import l0_run_files_v1 as F
else:
    from producer import l0_vectorized_v1 as L
    from producer import l0_refinement_v1 as R
    from producer import l0_run_files_v1 as F

VERSION = "R41-L0-downstream-selector-v2"
KIND = "L0_DOWNSTREAM_SELECTOR_V2_PROPOSAL"
MAX_MANIFEST = 50_000


def freeze_policy(previous_selector):
    old = R._policy(previous_selector)
    if previous_selector["policy_sha256"] != F.LEGACY_71_IDENTITY["selector_sha256"]:
        raise ValueError("downstream_original_selector_scope_changed")
    policy = {
        "version": VERSION, "parent_scope_sha256": old["parent_scope_sha256"],
        "selector_source_sha256": L._hash(F._file(Path(__file__))),
        "previous_selector_sha256": previous_selector["policy_sha256"],
        "authority": "DERIVED_SELECTION_ONLY_WITHIN_EXISTING_R41_CONTINUING_OWNER",
        "source_run_id": F.LEGACY_71_RUN, "source_header_sha256": F.LEGACY_71_HEADER_SHA256,
        "source": "COMPLETE_ORIGINAL_F_RESULT_ROWS_CHAIN_AND_CONFIRMED_EXIT0_REQUIRED",
        "activation": "ONLY_IF_ORIGINAL_FIVE_PER_FAMILY_SELECTOR_IS_INSUFFICIENT",
        "executable_pair": R.EXECUTABLE_PAIR,
        "deferred_pair_contexts": list(L.PAIRS[1:]), "families": list(L.FAMILIES),
        "batch_max": 15, "family_block": 5, "batch_sizes": [15, 10, 5],
        "allocation": "PARENT_HASH_ROTATED_FAMILY_ROUND_ROBIN_FIVE_ITEM_BLOCKS_CAPPED_BY_ELIGIBLE",
        "rotation_modulus": "AVAILABLE_FAMILIES_WITH_COMPLETE_FIVE_ITEM_BLOCKS",
        "max_blocks_per_family": 3, "single_family": "ALLOWED_ONLY_WITHIN_SAME_FROZEN_NATIVE_SCOPE",
        "exploration": "ONE_PER_FIVE_ITEM_BLOCK_EXCLUDING_CURRENT_EXPLOIT_SET",
        "exploration_fraction": "20%", "exploration_rank": "SHA256_POLICY_AND_NATIVE_PAIR_KEY",
        "exploitation_rank": "DESC_MIN_ENTRY_EXIT_BARS_THEN_NATIVE_PAIR_KEY",
        "eligibility": old["eligibility"], "research_purpose": "DEVELOPMENT_ONLY",
        "old_final_oos": "FORBIDDEN", "qualification": "NOT_GRANTED",
        "batch_size": 2, "safe_concurrency": 1, "stage_wall_seconds": 300,
        "old_history_7200": "SEALED_UNCHANGED_NOT_REUSED",
        "interpretation": "NEW_SELECTION_HYPOTHESIS_NOT_NEW_INDEPENDENT_STRATEGY_OR_BANDIT_WINNER",
    }
    return {"policy": policy, "policy_sha256": L._hash(policy)}


def _policy(value, previous_selector):
    if type(value) is not dict or value != freeze_policy(previous_selector):
        raise ValueError("downstream_policy_changed_after_freeze")
    return value["policy"]


def _basis(basis):
    if (type(basis) is not dict or basis.get("pair") != R.EXECUTABLE_PAIR
            or basis.get("timeframe") != "1h" or basis.get("timerange") != "20250601-20260228"
            or basis.get("engine_version") != "2026.9"
            or any(not R._hex(basis.get(k)) for k in ("config_sha256", "evaluation_sha256", "costs_sha256"))
            or type(basis.get("data_sha256")) is not dict or not basis["data_sha256"]
            or any(not R._hex(v) for v in basis["data_sha256"].values())):
        raise ValueError("downstream_current_BTC_frozen_basis_required")


def _pools(rows, seen, *, supply, history):
    """Exhaust the caller's verified generator before returning any proposal."""
    if any(not R._hex(key) for key in seen):
        raise ValueError("downstream_seen_identity_unknown")
    pools = {family: {} for family in L.FAMILIES}
    deferred = {pair: 0 for pair in L.PAIRS[1:]}
    count = 0; cache = {}; row_hash = hashlib.sha256(); operator_ids = set()
    for row in rows:
        count += 1
        if count > 10_000:
            raise ValueError("downstream_original_ten_thousand_bound")
        if type(row) is not dict or row.get("candidate_id") in operator_ids:
            raise ValueError("downstream_result_identity_or_duplicate")
        native = R.native_identity(row, supply=supply, history=history, cache=cache)
        operator_ids.add(row["candidate_id"])
        row_hash.update(L._raw(row) + b"\n")
        pair, family = row["pair"], row["family"]
        entry, exit_ = row.get("entry_signal_bars"), row.get("exit_signal_bars")
        if (type(entry) is not int or type(exit_) is not int or min(entry, exit_) < 0
                or max(entry, exit_) > (L.IS_END - L.IS_START) // L.HOUR_MS):
            raise ValueError("downstream_signal_counts")
        if pair != R.EXECUTABLE_PAIR:
            deferred[pair] += 1
            continue
        key = native["native_mechanism_pair_key"]
        if key in seen or not entry or not exit_:
            continue
        item = {k: row[k] for k in ("candidate_id", "pair", "timeframe", "family", "first", "second")}
        item.update(native, entry_signal_bars=entry, exit_signal_bars=exit_,
                    signal_coverage_score=min(entry, exit_))
        old = pools[family].get(key)
        if old is not None and old != item:
            raise ValueError("downstream_native_semantic_conflict")
        pools[family][key] = item
    if count != 10_000:
        raise ValueError("downstream_original_complete_result_count")
    return pools, deferred, row_hash.hexdigest()


def _select(rows, frozen_policy, previous_selector, *, seen_native_pair_keys,
            supply, history, actual_parent_plan_id, basis, source_binding):
    """Pure selection; production callers use propose() for original-file proof."""
    policy = _policy(frozen_policy, previous_selector); _basis(basis)
    if not R._hex(actual_parent_plan_id):
        raise ValueError("downstream_closed_parent_identity")
    expected_source = {"run_id", "run_sha256", "summary_sha256", "execution_sha256",
                       "plan_sha256", "inputs_sha256", "selector_sha256"}
    if (type(source_binding) is not dict or set(source_binding) != expected_source
            or any(not R._hex(v) for v in source_binding.values())
            or source_binding["run_id"] != F.LEGACY_71_RUN
            or source_binding["run_sha256"] != F.LEGACY_71_HEADER_SHA256
            or any(source_binding[k] != F.LEGACY_71_IDENTITY[k]
                   for k in ("plan_sha256", "inputs_sha256", "selector_sha256"))):
        raise ValueError("downstream_exact_original_source_binding")
    pools, deferred, rows_hash = _pools(rows, set(seen_native_pair_keys), supply=supply, history=history)
    eligible = {family: len(pool) for family, pool in pools.items()}
    if all(n >= previous_selector["policy"]["per_family"] for n in eligible.values()):
        raise ValueError("downstream_original_selector_not_exhausted")
    blocks = {family: min(3, n // 5) for family, n in eligible.items()}
    target = min(3, sum(blocks.values()))
    if not target:
        return {"state": "WAIT_NO_COMPLETE_FIVE_ITEM_NATIVE_BLOCK", "candidates": [],
                "eligible_by_family": eligible, "deferred_pair_results": deferred,
                "policy_sha256": frozen_policy["policy_sha256"], "source_binding": deepcopy(source_binding),
                "derived_verified_rows_sha256": rows_hash, "qualification": "NOT_GRANTED"}
    available = [family for family in L.FAMILIES if blocks[family]]
    rotation = int(actual_parent_plan_id, 16) % len(available)
    order = available[rotation:] + available[:rotation]
    allocation = {family: 0 for family in L.FAMILIES}
    while sum(allocation.values()) < target:
        for family in order:
            if allocation[family] < blocks[family]:
                allocation[family] += 1
                if sum(allocation.values()) == target:
                    break
    selected = []
    for family in order:
        n = allocation[family]
        if not n: continue
        ranked = sorted(pools[family].values(),
                        key=lambda row: (-row["signal_coverage_score"], row["native_mechanism_pair_key"]))
        exploit = ranked[:4 * n]; used = {row["native_mechanism_pair_key"] for row in exploit}
        explore = sorted((row for row in ranked if row["native_mechanism_pair_key"] not in used),
                         key=lambda row: L._hash([frozen_policy["policy_sha256"], row["native_mechanism_pair_key"]]))[:n]
        for row, label in [(row, "EXPLOIT") for row in exploit] + [(row, "EXPLORE") for row in explore]:
            item = deepcopy(row); item["selection"] = label
            prefix = {"trend": "R41L0T", "mean_reversion": "MRR41L0", "breakout": "BOR41L0"}[family]
            item["param_id"] = prefix + row["native_mechanism_pair_key"][:16]
            item["strategy_class"] = "QFThin" + item["param_id"]
            item["source_sha256"] = supply.digest(supply.render(item["frozen_row"], item["param_id"]).encode())
            item.update(stage="IS", timerange="20250601-20260228", research_purpose="DEVELOPMENT_ONLY")
            selected.append(item)
    body = {"schema_version": 1, "kind": KIND, "selection_hypothesis": VERSION,
            "parent_plan_id": actual_parent_plan_id, "parent_scope_sha256": policy["parent_scope_sha256"],
            "policy_sha256": frozen_policy["policy_sha256"], "previous_selector_sha256": previous_selector["policy_sha256"],
            "selector_source_sha256": policy["selector_source_sha256"],
            "l0_run_id": F.LEGACY_71_RUN, "source_binding": deepcopy(source_binding),
            "derived_verified_rows_sha256": rows_hash, "basis": deepcopy(basis), "candidates": selected,
            "candidate_count": target * 5, "exploration_count": target, "exploration_fraction": "20%",
            "family_allocation": {k: n * 5 for k, n in allocation.items()}, "rotation": rotation,
            "eligible_by_family": eligible, "deferred_pair_results": deferred,
            "batch_size": 2, "safe_concurrency": 1, "stage_wall_seconds": 300,
            "qualification": "NOT_GRANTED", "authority": "EXISTING_R41_CONTINUING_OWNER",
            "admission": "ORIGINAL_LOOP_CORE_WRITE_ATOMIC_INTENT_REQUIRED",
            "old_history_7200": "UNCHANGED_NOT_REUSED", "economic_or_bandit_winner": False}
    if len(L._raw(body)) > MAX_MANIFEST:
        raise ValueError("downstream_finite_manifest_bound")
    return {"state": "PROPOSAL_ONLY_NOT_RESERVED", "proposal_sha256": L._hash(body), "proposal": body}


def propose(root, state, frozen_policy, *, seen_native_pair_keys, supply, history,
            actual_parent_plan_id, basis):
    """Read-only completed71 input; Main retains all publication/reservation.

    Original core-write ownership, full J.load logical state, and original C._seen
    are required. UNKNOWN execution, missing chain or unresolved work is rejected.
    """
    if __package__ in (None, ""):
        import continuing_plan as C
    else:
        from core.producer import continuing_plan as C
    root = Path(root)
    original_parent = state.get("continuing_research", {}).get("plan_id")
    R.check_parent_terminal(state, actual_parent_plan_id=original_parent)
    pointer = state.get("l0_refinement", {})
    if pointer.get("state") != "WAIT_L0_SCOPE_EXHAUSTED" or pointer.get("run_id") != F.LEGACY_71_RUN:
        raise ValueError("downstream_original_selector_wait_required")
    if any(not R._hex(pointer.get(k)) for k in ("summary_sha256", "execution_sha256")):
        raise ValueError("downstream_original_completed_proof_required")
    last = pointer.get("active_proposal")
    if last:
        if last != actual_parent_plan_id or pointer.get("last_closed_plan") != last:
            raise ValueError("downstream_last_closed_parent_required")
        raw = F._file(F._path(root, "freeze/l0/plans/" + last + ".json"), MAX_MANIFEST)
        previous = F._decode(raw)
        body = previous.get("proposal", {})
        if (previous.get("proposal_sha256") != last or L._hash(body) != last
                or body.get("kind") not in {"L0_INFORMED_BTC_DEVELOPMENT_PROPOSAL", KIND}
                or body.get("basis") != basis or body.get("l0_run_id") != F.LEGACY_71_RUN
                or body.get("parent_scope_sha256") != frozen_policy.get("policy", {}).get("parent_scope_sha256")
                or body.get("policy_sha256") not in {F.LEGACY_71_IDENTITY["selector_sha256"],
                                                     frozen_policy.get("policy_sha256")}):
            raise ValueError("downstream_closed_parent_manifest")
        expected = {row["native_mechanism_pair_key"] for row in body["candidates"]}
        terminal = {history.candidate_identity_key(R.EXECUTABLE_PAIR, job.get("mechanism_semantic_sha256", ""))
                    for job in state["supply"]["jobs"] if job.get("continuing_plan_id") == last
                    and job.get("status") in {"PACKAGED", "LOCAL_RESULT_READY", "FAILED"}}
        if not expected or not expected <= terminal:
            raise ValueError("downstream_closed_parent_native_work_unresolved")
    elif actual_parent_plan_id != original_parent:
        raise ValueError("downstream_original_parent_identity")
    seen = set(seen_native_pair_keys)
    if C._seen(root, state["supply"]["jobs"]) != seen:
        raise ValueError("downstream_full_original_seen_required")
    header = F.legacy_header(root, F.LEGACY_71_RUN)
    previous_selector = header["selector"]
    _policy(frozen_policy, previous_selector)
    binding = {"run_id": header["run_id"], "run_sha256": F.LEGACY_71_HEADER_SHA256,
               "summary_sha256": pointer["summary_sha256"], "execution_sha256": pointer["execution_sha256"],
               **{k: F.LEGACY_71_IDENTITY[k] for k in ("plan_sha256", "inputs_sha256", "selector_sha256")}}
    return _select(F.result_rows(root, F.LEGACY_71_RUN, legacy_proof=pointer, supply=supply),
                   frozen_policy, previous_selector, seen_native_pair_keys=seen, supply=supply, history=history,
                   actual_parent_plan_id=actual_parent_plan_id, basis=basis, source_binding=binding)
