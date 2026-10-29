"""Pure L0 -> next finite BTC development proposal, never a job dispatcher.

Main calls this from the original loop/core-write transaction with the actual
closed parent, current basis and original native seen set. Existing C82 and old
history charges are not mutated. The two other pairs remain L0-only until their
execution contexts are independently adopted. No new Owner envelope or TTL.
"""
from copy import deepcopy
import re

if __package__ in (None, ""):
    import l0_vectorized_v1 as L  # original flat D:/qf_thin/producer loop
else:
    from producer import l0_vectorized_v1 as L

VERSION = "R41-L0-informed-BTC-15-v1"
HEX = re.compile(r"[0-9a-f]{64}\Z")
MAX_STATE = 524_288
EXECUTABLE_PAIR = L.PAIRS[0]


def _hex(value):
    return type(value) is str and HEX.fullmatch(value) is not None


def freeze_selector(parent_scope_sha256):
    if not _hex(parent_scope_sha256):
        raise ValueError("l0_parent_scope_identity")
    policy = {"version": VERSION, "parent_scope_sha256": parent_scope_sha256,
              "candidate_count": 15, "per_family": 5, "exploration_per_family": 1,
              "exploration_fraction": "3/15=20%", "executable_pair": EXECUTABLE_PAIR,
              "unadopted_pair_contexts": list(L.PAIRS[1:]),
              "eligibility": "POSITIVE_ENTRY_AND_EXIT_SIGNAL_BARS; NOT_PROFIT_OR_QUALIFICATION",
              "exploitation_rank": "DESC_MIN_ENTRY_EXIT_BARS_THEN_NATIVE_PAIR_KEY",
              "exploration_rank": "SHA256_POLICY_AND_NATIVE_PAIR_KEY_LEXICOGRAPHIC",
              "research_purpose": "DEVELOPMENT_ONLY", "old_final_oos": "FORBIDDEN",
              "batch_size": 2, "safe_concurrency": 1, "stage_wall_seconds": 300,
              "old_history_budget": "SEALED_UNCHANGED_NOT_REUSED"}
    return {"policy": policy, "policy_sha256": L._hash(policy)}


def _policy(value):
    if type(value) is not dict or set(value) != {"policy", "policy_sha256"}:
        raise ValueError("l0_selector_shape")
    expected = freeze_selector(value["policy"].get("parent_scope_sha256"))
    if value != expected:
        raise ValueError("l0_selector_changed_after_freeze")
    return value["policy"]


def native_identity(candidate, *, supply, history, cache=None):
    """Call the original pinned S.render/H hashes; no operator-ID substitution.

    The command adapter must verify actual runtime source pins before supplying
    these modules. Cache only pair-independent rendered semantics, never results.
    """
    if candidate.get("candidate_id") != L.candidate_identity(candidate):
        raise ValueError("l0_operator_identity")
    cache = {} if cache is None else cache
    coordinate = (candidate["family"], candidate["first"], candidate["second"])
    if coordinate not in cache:
        row = history.frozen_row(candidate["family"])
        row.update(ema_fast=candidate["first"], ema_slow=candidate["second"])
        source = supply.render(row, "FrozenL0Identity")
        cache[coordinate] = (deepcopy(row), history.mechanism_semantic_hash(source), supply.semantic_hash(source))
    row, mechanism, strategy = cache[coordinate]
    key = history.candidate_identity_key(candidate["pair"], mechanism)
    if not all(_hex(value) for value in (mechanism, strategy, key)):
        raise ValueError("l0_native_identity_shape")
    return {"native_mechanism_semantic_sha256": mechanism, "native_mechanism_pair_key": key,
            "native_strategy_semantic_sha256": strategy, "frozen_row": deepcopy(row)}


def check_state_bound(projected_state, *, root=None):
    """Use on the REAL pending/final intent, not an estimated job count."""
    if "__closed_jobs_control_sha256" in projected_state:
        if root is None:
            raise ValueError("closed_jobs_root_required_for_state_bound")
        if __package__ in (None, ""):
            import closed_jobs_v1 as store
        else:
            from producer import closed_jobs_v1 as store
        projected = store.projected(root, projected_state)
        size = projected["bytes"]
    else:
        size = len(L._raw(projected_state)) + 1
    if size > MAX_STATE:
        raise ValueError("STATE_HEADROOM_REQUIRES_COMPATIBLE_CLOSED_RECORD_READER")
    return {"bytes": size, "limit_bytes": MAX_STATE, "remaining_bytes": MAX_STATE-size}


def check_parent_terminal(state, *, actual_parent_plan_id):
    pointer = state.get("continuing_research", {})
    if (not _hex(actual_parent_plan_id) or pointer.get("plan_id") != actual_parent_plan_id
            or pointer.get("state") != "EXHAUSTED"):
        raise ValueError("l0_original_parent_not_exhausted")
    supply = state.get("supply", {})
    if type(supply.get("jobs")) is not list or supply.get("pending_batch"):
        raise ValueError("l0_original_intent_or_history_unknown")
    allowed = {"PACKAGED", "LOCAL_RESULT_READY", "FAILED", "WAIT_HISTORY_BUDGET"}
    for job in supply["jobs"]:
        if (type(job) is not dict or job.get("status") not in allowed
                or job.get("history_stage_reservation")
                or job.get("status") == "WAIT_HISTORY_BUDGET"
                and job.get("history_wait", {}).get("reason") != "HISTORY_BUDGET_EXHAUSTED"):
            raise ValueError("l0_original_work_unresolved_no_recompute")
    if state.get("input_update", {}).get("state") in {"DOWNLOAD_STARTING", "DOWNLOAD_RUNNING", "DOWNLOAD_RECONCILE_REQUIRED"}:
        raise ValueError("l0_original_input_unresolved")
    return True


def select_next(rows, frozen_policy, *, seen_native_pair_keys, supply, history,
                actual_parent_plan_id, basis, l0_run_id, source_kind):
    """Return <=50KiB proposal only. Parent/atomic admission remains Main-owned.

    Caller supplies the final original closed parent at handoff, not a guessed
    future child-plan ID frozen while C82 is still progressing.
    """
    policy = _policy(frozen_policy)
    if source_kind != "PRODUCTION_HISTORY":
        raise ValueError("l0_diagnostic_source_cannot_propose_execution")
    if not _hex(actual_parent_plan_id) or not _hex(l0_run_id):
        raise ValueError("l0_proposal_parent_or_run")
    if (basis.get("pair") != EXECUTABLE_PAIR or basis.get("timeframe") != "1h"
            or basis.get("timerange") != "20250601-20260228"
            or basis.get("engine_version") != "2026.9"
            or any(not _hex(basis.get(k)) for k in ("config_sha256", "evaluation_sha256", "costs_sha256"))
            or type(basis.get("data_sha256")) is not dict or not basis["data_sha256"]
            or any(not _hex(v) for v in basis["data_sha256"].values())):
        raise ValueError("l0_current_BTC_basis_required")
    seen = set(seen_native_pair_keys)
    if any(not _hex(key) for key in seen):
        raise ValueError("l0_prior_native_identity_unknown")
    families = {family: {} for family in L.FAMILIES}; deferred = {pair: 0 for pair in L.PAIRS[1:]}
    count = 0; cache = {}
    for row in rows:
        count += 1
        if count > L.MAX_CANDIDATES:
            raise ValueError("l0_result_scan_bound_no_truncation")
        native = native_identity(row, supply=supply, history=history, cache=cache)
        pair, family = row["pair"], row["family"]
        if pair != EXECUTABLE_PAIR:
            deferred[pair] += 1
            continue
        entry, exit_ = row.get("entry_signal_bars"), row.get("exit_signal_bars")
        if type(entry) is not int or type(exit_) is not int or min(entry, exit_) < 0:
            raise ValueError("l0_result_signal_counts")
        key = native["native_mechanism_pair_key"]
        if key in seen or not entry or not exit_:
            continue
        item = {k: row[k] for k in ("candidate_id", "pair", "timeframe", "family", "first", "second")}
        item.update(native, entry_signal_bars=entry, exit_signal_bars=exit_, signal_coverage_score=min(entry, exit_))
        previous = families[family].get(key)
        if previous and previous != item:
            raise ValueError("l0_same_native_identity_conflicting_results")
        families[family][key] = item
    selected = []
    for family in L.FAMILIES:
        pool = list(families[family].values())
        if len(pool) < policy["per_family"]:
            return {"state": "INSUFFICIENT_UNTRIED_BTC_L0_SIGNALS", "family": family,
                    "eligible": len(pool), "needed": policy["per_family"], "deferred_pair_results": deferred,
                    "policy_sha256": frozen_policy["policy_sha256"], "candidates": []}
        pool.sort(key=lambda r: (-r["signal_coverage_score"], r["native_mechanism_pair_key"]))
        exploit = pool[:4]; used = {r["native_mechanism_pair_key"] for r in exploit}
        explore = min((r for r in pool if r["native_mechanism_pair_key"] not in used),
                      key=lambda r: L._hash([frozen_policy["policy_sha256"], r["native_mechanism_pair_key"]]))
        for row in exploit + [explore]:
            item = deepcopy(row); item["selection"] = "EXPLORE" if row is explore else "EXPLOIT"
            prefix = {"trend": "R41L0T", "mean_reversion": "MRR41L0", "breakout": "BOR41L0"}[family]
            item["param_id"] = prefix + row["native_mechanism_pair_key"][:16]
            item["strategy_class"] = "QFThin" + item["param_id"]
            item["source_sha256"] = supply.digest(supply.render(item["frozen_row"], item["param_id"]).encode())
            item.update(stage="IS", timerange="20250601-20260228", research_purpose="DEVELOPMENT_ONLY")
            selected.append(item)
    body = {"schema_version": 1, "kind": "L0_INFORMED_BTC_DEVELOPMENT_PROPOSAL",
            "parent_plan_id": actual_parent_plan_id, "parent_scope_sha256": policy["parent_scope_sha256"],
            "policy_sha256": frozen_policy["policy_sha256"], "l0_run_id": l0_run_id,
            "basis": deepcopy(basis), "candidates": selected, "candidate_count": 15,
            "exploration_count": 3, "exploration_fraction": "20%",
            "batch_size": 2, "safe_concurrency": 1, "stage_wall_seconds": 300,
            "qualification": "NOT_GRANTED", "authority": "EXISTING_R41_CONTINUING_OWNER",
            "admission": "ORIGINAL_LOOP_CORE_WRITE_ATOMIC_INTENT_REQUIRED",
            "old_history_7200": "UNCHANGED_NOT_REUSED", "deferred_pair_results": deferred}
    raw = L._raw(body)
    if len(raw) > 50_000:
        raise ValueError("l0_finite_proposal_bound")
    return {"state": "PROPOSAL_ONLY_NOT_RESERVED", "proposal_sha256": L._hash(raw), "proposal": body}
