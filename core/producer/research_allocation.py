"""Rank the next research page from one frozen, comparable outcome snapshot.

This is an optional input adapter for generate_research_candidates.py, not a
worker, experiment ledger or economic-qualification gate. A pool contains
schema=research_allocation_pool/v1, as_of (timezone-aware), criterion_id,
work_unit (the same completed opportunity/block definition for every arm), seed,
policy (cost_thompson, raw_thompson, equal_cpu or pilot), arms and observations. Each arm
has arm_id, cpu_seconds_per_unit, cost_evidence_ref and source_refs (provenance
only), plus the existing generator's inline spec, universe and optional cursor.

Observations have unit_id, arm_id, criterion_id, state, and evidence_ref. Only
COMPLETE rows with a boolean survived, positive opportunity_count, and a known
completed_at no later than as_of update Beta(1 + success, 1 + failure). PENDING,
MISSING, INFRA_FAILED and NO_OPPORTUNITY are retained as excluded observations.
The input is a frozen projection of original evidence; no observation is written
back. unit_id de-duplicates a whole frozen work unit, not copies of one result or
source labels. Its declared comparability/independence still needs real evidence.
Costs must cover that same complete criterion, including unsuccessful work.
The explicit pilot policy can select an unmeasured arm without inventing a cost;
pilot_budget freezes positive max_candidates and max_scanned page bounds. A
measured caller can freeze the same bounds with page_budget. A pilot is
a cold-start page proposal, not a measured CPU share or permission to launch work.

cost_thompson ranks sampled survival probability / CPU seconds per work unit;
raw_thompson and equal_cpu are explicit comparators. This optimizes a research
proxy, not account profit. It supplies no universal exploration percentage and
never treats source and mechanism labels as independent observations. Standard
library Beta sampling is the same Beta-Bernoulli primitive used by MABWiser's
ThompsonSampling; project-specific evidence and generator adaptation stay here.
"""

from collections import Counter
from itertools import chain
from datetime import datetime, timezone
import hashlib
import json
import math
import random

from research_generator import generate_page


PENDING_STATES = {"PENDING", "MISSING", "INFRA_FAILED", "NO_OPPORTUNITY"}
POLICIES = {"cost_thompson", "raw_thompson", "equal_cpu", "pilot"}


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _time(value):
    stamp = datetime.fromisoformat(_text(value, "timestamp").replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timestamps must carry a timezone")
    return stamp.astimezone(timezone.utc)


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def rank_pool(pool, *, prior_page=None):
    """Return a reproducible ranking and exclusions without changing input/state."""
    if not isinstance(pool, dict) or pool.get("schema") != "research_allocation_pool/v1":
        raise ValueError("unsupported allocation pool schema")
    cutoff = _time(pool["as_of"])
    criterion = _text(pool["criterion_id"], "criterion_id")
    work_unit = _text(pool["work_unit"], "work_unit")
    policy = pool["policy"]
    if policy not in POLICIES:
        raise ValueError("unknown allocation policy")
    budget_key = "pilot_budget" if policy == "pilot" else "page_budget"
    if policy == "pilot" or budget_key in pool:
        for key in ("max_candidates", "max_scanned"):
            bound = pool[budget_key][key]
            if isinstance(bound, bool) or not isinstance(bound, int) or bound < 1:
                raise ValueError("allocation page bounds must be positive integers")
    seed = pool["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("allocation seed must be an integer")
    arms = {}
    for arm in pool["arms"]:
        arm_id = _text(arm["arm_id"], "arm_id")
        if arm_id in arms:
            raise ValueError("allocation arm_id must be unique")
        refs = arm.get("source_refs", [])
        if not isinstance(refs, list):
            raise ValueError("source_refs must be a list")
        for ref in refs:
            _text(ref, "source_ref")
        arms[arm_id] = arm
    if not arms:
        raise ValueError("allocation pool must have at least one arm")
    counts = {arm_id: Counter() for arm_id in arms}
    excluded = {arm_id: Counter() for arm_id in arms}
    seen = {}
    duplicates = 0
    # External evidence keeps its original as_of. Only receipts from earlier
    # pages of this exact source may use the separate native decision clock.
    native = prior_page["observations"] if prior_page is not None else ()
    native_cutoff = _time(prior_page["scope"]["decided_as_of"]) if native else cutoff
    samples = chain(((row, native_cutoff) for row in native),
                    ((row, cutoff) for row in pool.get("observations", [])))
    for row, sample_cutoff in samples:
        unit_id = _text(row["unit_id"], "unit_id")
        encoded = _canonical(row)
        if unit_id in seen:
            if seen[unit_id] != encoded:
                raise ValueError("one work unit has conflicting or cross-arm observations")
            duplicates += 1
            continue
        seen[unit_id] = encoded
        arm_id = row["arm_id"]
        if arm_id not in arms:
            raise ValueError("observation references an unknown arm")
        if row["criterion_id"] != criterion:
            raise ValueError("observations must share the frozen criterion_id")
        state = row["state"]
        if state in PENDING_STATES:
            excluded[arm_id][state] += 1
            continue
        if state != "COMPLETE":
            raise ValueError("unknown observation state")
        if row.get("completed_at") is None:
            excluded[arm_id]["MISSING_COMPLETION_TIME"] += 1
            continue
        if _time(row["completed_at"]) > sample_cutoff:
            excluded[arm_id]["NOT_MATURE_AT_CUTOFF"] += 1
            continue
        opportunities = row.get("opportunity_count")
        if opportunities is None:
            excluded[arm_id]["MISSING_OPPORTUNITY_COUNT"] += 1
            continue
        opportunities = _number(opportunities, "opportunity_count")
        if opportunities < 0 or not opportunities.is_integer():
            raise ValueError("opportunity_count must be a nonnegative integer")
        if opportunities == 0:
            excluded[arm_id]["NO_OPPORTUNITY"] += 1
            continue
        if not row.get("evidence_ref"):
            excluded[arm_id]["MISSING_RESULT_EVIDENCE"] += 1
            continue
        _text(row["evidence_ref"], "evidence_ref")
        if type(row.get("survived")) is not bool:
            raise ValueError("COMPLETE observations require boolean survived")
        counts[arm_id]["success" if row["survived"] else "failure"] += 1
    rng = random.Random(seed)
    rankings, blocked = [], []
    for arm_id in sorted(arms):
        arm = arms[arm_id]
        cost = arm.get("cpu_seconds_per_unit")
        cost_unknown = cost is None or not arm.get("cost_evidence_ref")
        successes, failures = counts[arm_id]["success"], counts[arm_id]["failure"]
        if cost_unknown:
            cost = None
        else:
            _text(arm["cost_evidence_ref"], "cost_evidence_ref")
            cost = _number(cost, "cpu_seconds_per_unit")
            if cost <= 0:
                raise ValueError("cpu_seconds_per_unit must be positive")
        if policy == "pilot":
            if successes + failures and not cost_unknown:
                blocked.append({"arm_id": arm_id, "reason": "PILOT_ARM_ALREADY_MEASURED"})
                continue
            probability, score = None, rng.random()
        else:
            if cost_unknown:
                blocked.append({"arm_id": arm_id, "reason": "COMPLETE_UNIT_CPU_COST_UNKNOWN"})
                continue
            probability = rng.betavariate(1 + successes, 1 + failures)
            if policy == "equal_cpu":
                # Exponential race with rate 1/cost: equal expected CPU shares
                # for complete units, not an observed allocation percentage.
                score = math.log(max(rng.random(), 1e-300)) * cost
            else:
                score = probability / cost if policy == "cost_thompson" else probability
        rankings.append({"arm_id": arm_id, "score": score,
                         "sampled_survival_probability": probability,
                         "cpu_seconds_per_unit": cost, "cpu_cost_status": "UNKNOWN" if cost_unknown else "DECLARED_MEASURED",
                         "successes": successes, "failures": failures,
                         "mature_observations": successes + failures,
                         "excluded_observations": dict(sorted(excluded[arm_id].items())),
                         "source_refs": sorted(set(arm.get("source_refs", [])))})
    rankings.sort(key=lambda row: (-row["score"], row["arm_id"]))
    result = {"schema": "research_allocation_decision/v1",
            "status": "RANKED" if rankings else "WAIT_EVIDENCE",
            "pool_sha256": hashlib.sha256(_canonical(pool if prior_page is None else [pool, prior_page]).encode()).hexdigest(),
            "as_of": pool["as_of"], "criterion_id": criterion, "work_unit": work_unit,
            "policy": policy, "seed": seed, "rankings": rankings, "blocked_arms": blocked,
            "duplicate_observations_ignored": duplicates,
            "metric": "sampled_qualification_probability_per_complete_unit_cpu"
                      if policy == "cost_thompson" else policy,
            "source_posterior": "NOT_ESTIMATED_SOURCE_LABELS_ARE_PROVENANCE"}
    if policy == "pilot":
        result["pilot_budget"] = dict(pool["pilot_budget"])
        result["metric"] = "bounded_pilot_page_choice_cpu_share_unknown"
    elif "page_budget" in pool:
        result["page_budget"] = dict(pool["page_budget"])
    return result


def _allocation_order(receipt, previous):
    ranked = receipt["rankings"]
    if previous is None:
        return ranked, []
    prior = previous.get("allocation", {})
    if (prior.get("schema") != receipt["schema"] or
            prior.get("criterion_id") != receipt["criterion_id"] or
            prior.get("work_unit") != receipt["work_unit"]):
        raise ValueError("previous allocation manifest must share the frozen criterion and work unit")
    by_id = {row["arm_id"]: row for row in ranked}
    debt = []
    for row in prior.get("unattempted_arms", []):
        arm_id = row["arm_id"]
        if arm_id in by_id and arm_id not in debt:
            debt.append(arm_id)
    return [by_id[arm_id] for arm_id in debt] + [row for row in ranked if row["arm_id"] not in debt], debt


def allocate_page(pool, history_rows, *, limit, scan_limit, previous=None, prior_page=None):
    receipt = rank_pool(pool, prior_page=prior_page)
    order, debt = _allocation_order(receipt, previous)
    receipt["attempt_order"] = [row["arm_id"] for row in order]
    receipt["carried_unattempted_arms"] = debt
    page_budget = receipt.get("pilot_budget", receipt.get("page_budget"))
    if page_budget is not None:
        limit = min(limit, page_budget["max_candidates"])
        bound = page_budget["max_scanned"]
        scan_limit = min(scan_limit, bound) if scan_limit is not None else bound
    # The CLI scan limit bounds this whole call, including fallback pages.
    scan_limit = max(limit, limit * 10) if scan_limit is None else scan_limit
    remaining_scan = scan_limit
    receipt["scan_budget"] = {"limit": scan_limit, "scanned": 0, "remaining": remaining_scan}
    receipt["unattempted_arms"] = []
    by_id = {arm["arm_id"]: arm for arm in pool["arms"]}
    receipt["skipped_pages"] = []
    diagnostic_page = None
    for index, rank in enumerate(order):
        if remaining_scan <= 0:
            receipt["unattempted_arms"] = [{"arm_id": row["arm_id"], "reason": "SCAN_BUDGET_EXHAUSTED"}
                                           for row in order[index:]]
            break
        arm = by_id[rank["arm_id"]]
        cursor = arm.get("cursor")
        if isinstance(cursor, dict) and "next_cursor" in cursor:
            cursor = cursor["next_cursor"]
            if cursor is None:
                receipt["skipped_pages"].append({"arm_id": arm["arm_id"], "reason": "SPACE_EXHAUSTED"})
                continue
        try:
            page = generate_page(arm["spec"], arm["universe"],
                                 history_rows(),
                                 cursor=cursor, limit=limit, scan_limit=remaining_scan)
        except (OSError, ValueError, TypeError, KeyError) as error:
            receipt["skipped_pages"].append({"arm_id": arm["arm_id"],
                                             "reason": "ARM_INPUT_ERROR", "detail": str(error)})
            continue
        # Generator's historical name "proposed" counts all raw coordinates
        # scanned this page, including invalid and reused combinations.
        scanned = page["counts"]["proposed"]
        remaining_scan -= scanned
        receipt["scan_budget"]["scanned"] += scanned
        receipt["scan_budget"]["remaining"] = remaining_scan
        if not any(row["status"] == "PROPOSED" for row in page["candidates"]):
            reason = "DATA_PENDING" if page["candidates"] else "NO_NEW_PROPOSALS"
            skipped = {"arm_id": arm["arm_id"], "reason": reason,
                       "next_cursor": page["next_cursor"]}
            receipt["skipped_pages"].append(skipped)
            if diagnostic_page is None:
                diagnostic_page = (arm["arm_id"], page)
            continue
        receipt["selected_arm_id"] = arm["arm_id"]
        receipt["selected_page_limits"] = {"candidates": limit, "scan": remaining_scan + scanned}
        # Preserve only prior scan debt not yet tried; successful ranking does
        # not force an equal-share round robin across all arms.
        receipt["unattempted_arms"] = [{"arm_id": row["arm_id"], "reason": "PRIOR_SCAN_DEBT"}
                                       for row in order[index + 1:] if row["arm_id"] in debt]
        page["allocation"] = receipt
        return page
    if diagnostic_page is not None:
        # Keep a normal generator manifest so bounded scans can advance even
        # when all scanned proposals were already in the original ledger.
        arm_id, page = diagnostic_page
        receipt.update(selected_arm_id=None, diagnostic_arm_id=arm_id, status="NO_CONSUMABLE_PAGE")
        page["allocation"] = receipt
        return page
    reasons = receipt["blocked_arms"] + receipt["skipped_pages"]
    raise ValueError("allocation has no consumable page: " + json.dumps(reasons, ensure_ascii=False))
