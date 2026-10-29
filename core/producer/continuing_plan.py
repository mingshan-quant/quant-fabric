"""Finite development plans for the existing R41 research loop.

The caller owns S's original core-write lock and persists the returned state
with its existing batch intent. This module does not execute, upload, allocate
funds, change the old history plan, or declare economic/holdout qualification.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re

import historical_research_v1 as H
import supply_core as S

VERSION = "R41-continuing-development-v1"
OWNER_SOURCE_SHA256 = "2de0d46096f8b5e8d3a44c90aadcc82ffe7cd3b22884d35cfe60ef0002f3eec0"
PLAN_SIZE = 12
LINEAGE_FIELDS = ("continuing_plan_id", "research_purpose", "mechanism_semantic_sha256")
# This finite search rule is frozen independently of results. It neither reads
# OOS metrics nor extends a range in response to profitability. No grid tuning.
RULE = {
    "version": VERSION, "plan_size": PLAN_SIZE, "timeframe": "1h",
    "range": H.IS_RANGE, "old_oos_excluded": H.OLD_OOS,
    "selection": "THREE_FAMILY_ROUND_ROBIN_FIXED_COORDINATE_ORDER",
    "trend": {"fast": [5, 8, 12, 16, 20, 24, 32], "slow": [24, 36, 48, 72, 96]},
    "mean_reversion": {"fast": [20, 25, 30, 35, 40], "slow": [50, 55, 60, 65, 70]},
    "breakout": {"fast": [12, 20, 32, 48, 72, 96], "slow": [6, 10, 16, 24, 36]},
    "economics": "ORIGINAL_COSTS; DEVELOPMENT_ONLY; NO_NEW_HOLDOUT; NO_FORMAL_PROMOTION",
    "execution": {"single_job": True, "max_items_per_batch": 3, "max_candidates": PLAN_SIZE,
                  "stages_per_candidate": 4, "stage_wall_seconds": 300,
                  "cpu_target_percent": 70, "minimum_memory_headroom_percent": 25},
}
KNOWN_STATUS = {"HISTORY_RETEST", "LOCAL_RESULT_READY", "RESERVED", "STARTING", "RESEARCHING", "RESULT_READY", "PACKAGED", "PACK_ERROR",
                "FAILED", "RECONCILE_REQUIRED", "WAIT_HISTORY_BINDING", "WAIT_HISTORY_BUDGET"}
TERMINAL = {"HISTORY_RETEST", "PACKAGED", "LOCAL_RESULT_READY", "FAILED"}


def _safe(root, relative):
    root = Path(root).resolve()
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise ValueError("continuing_path")
    current = path
    while current != root:
        if current.is_symlink():
            raise ValueError("continuing_symlink")
        current = current.parent
    return path


def _wait(state, reason):
    state["continuing_wait"] = {"reason": reason, "owner": "producer.loop",
        "checked_at": S.now(), "next_check_seconds": 30,
        "release_condition": "Original loop reconciles the named dependency or verified frozen inputs become usable"}


def _authorized(root, state):
    """Reuse the received R41 provenance; absence keeps old callers unchanged.

    The old study's budget/TTL is not a fresh resource allocation. The original
    loop still applies current resource guards; this adds no remote authority.
    """
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1" and (Path(root) / "freeze/native_input_bootstrap.json").exists():
        import native_input_v1 as N
        N.policy(root)
        return True  # Explicit R53 local retest input authority, no signing/adoption authority.
    active = state.get("historical_research", {})
    version = active.get("version", "")
    if type(version) is not str or not H.HEX.fullmatch(version):
        return False
    path = _safe(root, "freeze/history/" + version + ".json")
    if not path.exists():
        return False
    if S.file_hash(path) != active.get("manifest_sha256"):
        raise ValueError("continuing_owner_provenance_changed")
    manifest = S.load(path)
    if manifest.get("version") != version or S.digest(manifest["identity"]) != version:
        raise ValueError("continuing_owner_provenance_identity")
    return manifest["identity"].get("request", {}).get("authority") == {
        "kind": "R41_CONTINUING_OWNER", "source_sha256": OWNER_SOURCE_SHA256}


def _basis(root):
    _, rules, sources = S.catalogue(root)
    if os.environ.get("QF_LOCAL_RESEARCH_ONLY") == "1" and (Path(root) / "freeze/native_input_bootstrap.json").exists():
        import native_input_v1 as N
        import input_versions as I
        parent = N.policy(root)
        context = I.current(root)
        if context is None:
            raise ValueError("native_continuing_input_not_published")
        rules = context["rules"]
        sources = dict(sources, **parent["refs"], native_input_manifest=S.file_hash(context["config_path"].parent / "MANIFEST.json"))
        basis = {"pair": H.PAIRS[0], "timeframe": "1h", "timerange": rules["ranges"]["in_sample"],
                 "data_sha256": context["data_sha256"], "config_sha256": S.file_hash(context["config_path"]),
                 "evaluation_sha256": S.digest(rules), "costs_sha256": S.digest(rules["costs"]),
                 "engine_version": "2026.9", "catalogue_sources": sources,
                 "input_version": context["input_version"], "native_parent_version": parent["manifest"]["version"],
                 "historical_dedup": "UNKNOWN", "first_discovery_countable": False}
        return rules, sources, basis
    config = _safe(root, "config/qfthin_bt.json")
    cfg = S.load(config)
    if (cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures"
            or cfg.get("exchange", {}).get("pair_whitelist") != [H.PAIRS[0]]
            or rules.get("engine", {}).get("version_expected") != "2026.9"
            or rules.get("ranges", {}).get("in_sample") != H.IS_RANGE
            or rules.get("ranges", {}).get("out_of_sample_reserved") != H.OLD_OOS):
        raise ValueError("continuing_original_scope")
    # Same actual configuration/data/evaluator as I.resolve's default branch.
    # Do not make a shadow config whose binding the existing runner cannot read.
    data = S.data_identity(root, rules)
    if set(data) != set(S.DATA_NAMES) or any(not H.HEX.fullmatch(v) for v in data.values()):
        raise ValueError("continuing_actual_data_pin")
    basis = {"pair": H.PAIRS[0], "timeframe": "1h", "timerange": H.IS_RANGE,
             "data_sha256": data, "config_sha256": S.file_hash(config),
             "evaluation_sha256": S.digest(rules), "costs_sha256": S.digest(rules["costs"]),
             "engine_version": "2026.9", "catalogue_sources": sources}
    return rules, sources, basis


def _source_key(root, param, expected=None):
    if type(param) is not str or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
        raise ValueError("continuing_prior_identity")
    source = _safe(root, "strategies/qfthin_" + param.lower() + ".py")
    if not source.is_file() or not 0 < source.stat().st_size <= 50_000:
        raise ValueError("continuing_prior_source_missing_or_bound")
    if expected is not None and S.file_hash(source) != expected:
        raise ValueError("continuing_prior_source_changed")
    semantic = H.mechanism_semantic_hash(source.read_text(encoding="utf-8"))
    return semantic


def _legacy_alias_seen(root, aliases, jobs, contexts):
    """Classify each original row; one paired alias never erases old BTC rows.

    Old unversioned rows with an independently identified old item retain the
    original BTC-default contract. A row that could be a new paired item but
    lacks its ref is unresolved, not permission to guess BTC or forget it.
    """
    if not aliases:
        return set()
    seen, covered = set(), set()
    by_item = {}
    for job in jobs:
        by_item.setdefault(job.get("item"), []).append(job)
    def consume(row, item=None):
        if type(row) is not dict or row.get("param_id") not in aliases:
            return
        param = row["param_id"]
        if item is None:
            item = row.get("item")
        if (type(item) is not str or not item.isdigit()
                or row.get("item", item) != item):
            raise ValueError("continuing_legacy_pair_item_unknown")
        bound = row.get("input_binding", {})
        if type(bound) is not dict:
            raise ValueError("continuing_legacy_pair_binding_unknown")
        ref = {}
        for name in ("pair", "pair_context_id", "pair_context_manifest_sha256", "input_version", "historical_version"):
            if name in row and name in bound and row[name] != bound[name]:
                raise ValueError("continuing_legacy_pair_reference_conflict")
            if name in row or name in bound:
                ref[name] = row.get(name, bound.get(name))
        versioned = (any(k in ref for k in ("pair_context_id", "pair_context_manifest_sha256"))
                     or any(ref.get(k) for k in ("input_version", "historical_version")))
        known_paired = [j for j in by_item.get(item, [])
                        if "pair_context_id" in j or "pair_context_manifest_sha256" in j]
        if known_paired and not versioned:
            raise ValueError("continuing_legacy_pair_reference_missing")
        pair = H.PAIRS[0]
        if versioned:
            import input_versions as I
            request = dict(ref, stage=row.get("stage"), timerange=row.get("timerange"),
                           candidate_hash=row.get("candidate_hash"))
            identity = tuple(request.get(k) for k in ("pair", "pair_context_id", "pair_context_manifest_sha256",
                "input_version", "historical_version", "stage", "timerange", "candidate_hash"))
            if identity not in contexts:
                contexts[identity] = I.resolve(root, request)
            context = contexts[identity]
            pairs = context["config"].get("exchange", {}).get("pair_whitelist")
            if type(pairs) is not list or len(pairs) != 1 or pairs[0] not in H.PAIRS:
                raise ValueError("continuing_legacy_pair_context_unknown")
            pair = pairs[0]
            if ref.get("pair", pair) != pair:
                raise ValueError("continuing_legacy_pair_reference_conflict")
            current = {"data_sha256": context["data_sha256"],
                       "config_sha256": S.file_hash(context["config_path"]),
                       "evaluation_sha256": S.digest(context["rules"])}
            if any(k in bound and bound[k] != value for k, value in current.items()):
                raise ValueError("continuing_legacy_pair_context_binding")
            if any(any(j.get(k) != ref.get(k) for k in ("pair", "pair_context_id", "pair_context_manifest_sha256"))
                   for j in known_paired):
                raise ValueError("continuing_legacy_pair_reference_conflict")
        elif ref.get("pair") not in (None, H.PAIRS[0]) or row.get("stage") not in {"IS", "OOS"}:
            raise ValueError("continuing_legacy_pair_unresolved")
        semantic = _source_key(root, param, bound.get("strategy_sha256", row.get("strategy_sha256")))
        seen.add(H.candidate_identity_key(pair, semantic))
        covered.add((param, row.get("stage"), row.get("timerange")))
    for path in sorted(_safe(root, "items").glob("*/result.json")):
        consume(S.load(_safe(root, str(path.relative_to(root)))), path.parent.name)
    ledger = _safe(root, "records/qfthin_research.jsonl")
    if ledger.exists():
        with ledger.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("classification") == "RESEARCH_ITEM":
                    consume(row)
    expected = {row for row in S.legacy_attempts(root) if row[0] in aliases}
    if covered != expected:
        raise ValueError("continuing_legacy_pair_source_coverage_unknown")
    return seen


def _seen(root, jobs):
    seen = set()
    by_param = {}
    paired_params, contexts = set(), {}
    for job in jobs:
        param = job["param_id"]
        expected = job.get("strategy_sha256")
        semantic = _source_key(root, param, expected)
        pair, index = H.PAIRS[0], param
        if "pair_context_id" in job or "pair_context_manifest_sha256" in job:
            import input_versions as I
            identity = (job.get("pair_context_id"), job.get("pair_context_manifest_sha256"), job.get("pair"),
                        job.get("stage"), job.get("timerange"))
            if identity not in contexts:
                contexts[identity] = I.resolve(root, job)
            context = contexts[identity]
            if (job.get("data_sha256") != context["data_sha256"]
                    or job.get("config_sha256") != S.file_hash(context["config_path"])
                    or job.get("evaluation_sha256") != S.digest(context["rules"])):
                raise ValueError("continuing_prior_pair_context_binding")
            pair, index = context["pair"], (param, context["pair"])
            paired_params.add(param)
        key = H.candidate_identity_key(pair, semantic)
        if index != param and job.get("candidate_identity_key") not in (None, key):
            raise ValueError("continuing_prior_pair_identity_conflict")
        if index in by_param and by_param[index] != key:
            raise ValueError("continuing_prior_identity_conflict")
        by_param[index] = key
        seen.add(key)
        # An arbitrary lineage string never substitutes for the actual source.
        supplied = job.get("mechanism_semantic_sha256")
        if supplied is not None and supplied != semantic:
            raise ValueError("continuing_prior_semantic_binding")
    for param, _, _ in S.legacy_attempts(root):
        if param not in by_param and param not in paired_params:
            seen.add(H.candidate_identity_key(H.PAIRS[0], _source_key(root, param)))
    seen.update(_legacy_alias_seen(root, paired_params, jobs, contexts))
    return seen


def _grid(seen):
    families = {}
    for family in H.FAMILIES:
        rows = []
        for fast in RULE[family]["fast"]:
            for slow in RULE[family]["slow"]:
                if (fast <= slow if family == "breakout" else fast >= slow):
                    continue
                row = H.frozen_row(family)
                row.update(ema_fast=fast, ema_slow=slow)
                source = S.render(row, "FrozenContinuingIdentity")
                semantic = H.mechanism_semantic_hash(source)
                key = H.candidate_identity_key(H.PAIRS[0], semantic)
                if key not in seen:
                    rows.append({"row": row, "family": family, "mechanism_semantic_key": key,
                                 "mechanism_semantic_sha256": semantic})
        families[family] = rows
    selected = []
    while len(selected) < PLAN_SIZE:
        added = False
        for family in H.FAMILIES:
            if families[family]:
                candidate = families[family].pop(0)
                if candidate["mechanism_semantic_key"] not in seen:
                    selected.append(candidate)
                    seen.add(candidate["mechanism_semantic_key"])
                    added = True
                    if len(selected) == PLAN_SIZE:
                        break
        if not added:
            break
    return selected


def _load_plan(root, pointer):
    plan_id = pointer.get("plan_id", "")
    if type(plan_id) is not str or not H.HEX.fullmatch(plan_id):
        raise ValueError("continuing_plan_id")
    path = _safe(root, "freeze/continuing/" + plan_id + ".json")
    if S.file_hash(path) != pointer.get("manifest_sha256"):
        raise ValueError("continuing_manifest_pin")
    plan = S.load(path)
    if plan.get("plan_id") != plan_id or S.digest(plan["identity"]) != plan_id:
        raise ValueError("continuing_manifest_identity")
    return plan, path


def _specs(plan, seen):
    result = []
    for c in plan["identity"]["candidates"]:
        key, row, family = c["mechanism_semantic_key"], c["row"], c["family"]
        if key in seen:
            continue
        param = "R41C" + {"trend": "T", "mean_reversion": "M", "breakout": "B"}[family] + key[:16]
        result.append({"legacy_param_id": param, "family": family,
            "coordinate": [family, str(row["ema_fast"]), str(row["ema_slow"]),
                           str(row["minimal_roi"]), str(row["stoploss"])],
            "timerange": plan["identity"]["basis"]["timerange"], "stage": "IS", "row": deepcopy(row),
            "continuing_plan_id": plan["plan_id"], "research_purpose": "DEVELOPMENT_ONLY",
            "mechanism_semantic_sha256": c["mechanism_semantic_sha256"]})
        if plan["identity"]["basis"].get("input_version"):
            result[-1].update(input_version=plan["identity"]["basis"]["input_version"],
                              historical_dedup="UNKNOWN", first_discovery_countable=False)
    return result


def options(root, state):
    """Return catalogue-shaped specs under the caller's existing core lock.

    The original replenish caller must carry LINEAGE_FIELDS into its immutable
    candidate/job and persist this state in that same batch-intent transaction.
    In particular, continuing_plan_id must exclude these development IS jobs
    from the legacy KEEP -> old OOS successor rule. No OOS result is read here.
    """
    root = Path(root).resolve()
    if not _authorized(root, state):
        return [], {}, {}
    rules, sources, basis = _basis(root)
    rule = dict(RULE)
    if basis.get("input_version"):
        rule.update(version="R53-native-continuing-development-v1", range=basis["timerange"],
                    input_scope="CURRENT_NATIVE_CLOSED_INPUT; RETEST_UNKNOWN; NO_HOLDOUT")
    jobs = state.get("supply", {}).get("jobs", [])
    if type(jobs) is not list or any(type(j) is not dict or j.get("status") not in KNOWN_STATUS for j in jobs):
        raise ValueError("continuing_job_state_unknown")
    if state.get("supply", {}).get("pending_batch"):
        _wait(state, "CONTINUING_PRIOR_BATCH_INTENT")
        return [], rules, sources
    if any(j.get("history_stage_reservation") or j["status"] in
           {"STARTING", "RESEARCHING", "RECONCILE_REQUIRED"} for j in jobs):
        _wait(state, "CONTINUING_PRIOR_EXECUTION_OR_RESERVATION")
        return [], rules, sources
    seen = _seen(root, jobs)
    history_snapshot = None
    if (root / 'freeze/incomplete_history_policy.json').exists():
        import incomplete_history_v1 as Seed
        history_snapshot = Seed.enabled_snapshot(root)
        seen.update(Seed.seen_retests(root, history_snapshot))
    pointer = state.get("continuing_research")
    previous, previous_path, closed = None, None, 0
    if pointer:
        previous, previous_path = _load_plan(root, pointer)
        changed = previous["identity"]["basis"] != basis or previous["identity"]["rule_sha256"] != S.digest(rule)
        if changed and not basis.get("input_version"):
            raise ValueError("continuing_frozen_basis_changed")
        remaining = [] if changed else _specs(previous, seen)
        if remaining:
            state.pop("continuing_wait", None)
            return remaining, rules, dict(sources, continuing_plan_manifest=S.file_hash(previous_path))
        attempts = [j for j in jobs if j.get("continuing_plan_id") == previous["plan_id"]]
        expected = {c["mechanism_semantic_key"] for c in previous["identity"]["candidates"]}
        terminal = {H.candidate_identity_key(H.PAIRS[0], j.get("mechanism_semantic_sha256", ""))
                    for j in attempts if j["status"] in TERMINAL}
        if history_snapshot is not None:
            terminal.update(Seed.terminal_retests(root, history_snapshot, previous['identity']['basis']))
        if not expected <= terminal:
            _wait(state, "CONTINUING_CURRENT_PLAN_NOT_TERMINAL")
            return [], rules, sources
        closed = pointer.get("closed_plan_count", 0) + (pointer.get("state") != "EXHAUSTED")
    selected = _grid(set(seen))
    if not selected:
        if pointer:
            pointer.update(state="EXHAUSTED", closed_plan_count=closed,
                           closure="ALL_PLAN_ATTEMPTS_TERMINAL; FINITE_DECLARED_GRID_EXHAUSTED")
        _wait(state, "CONTINUING_DECLARED_GRID_EXHAUSTED")
        if basis.get("input_version"):
            return [], rules, sources  # Do not invoke L0's separate old historical data basis.
        # Optional forward component is called only at the original terminal
        # boundary. Old installations keep the exact finite-grid wait.
        component = _safe(root, "producer/continuing_l0.py")
        if not component.is_file():
            return [], rules, sources
        try:
            import continuing_l0
        except ModuleNotFoundError as exc:
            if exc.name != "continuing_l0":
                _wait(state, "L0_COMPONENT_DEPENDENCY_MISSING:" + str(exc.name))
        else:
            if Path(continuing_l0.__file__).resolve() != component.resolve():
                raise ValueError("l0_installed_component_origin")
            try:
                return continuing_l0.options(root, state, basis=basis, rules=rules,
                                             sources=sources, seen=seen)
            except ImportError as exc:
                _wait(state, "L0_COMPONENT_DEPENDENCY_MISSING:" + str(exc.name))
        return [], rules, sources
    parent = previous["plan_id"] if previous else state.get("historical_research", {}).get("version")
    identity = {"version": VERSION, "authority": {"kind": "R41_CONTINUING_OWNER", "source_sha256": OWNER_SOURCE_SHA256},
        "parent_plan": parent, "rule_sha256": S.digest(rule), "rule": rule,
        "basis": basis, "candidates": selected, "research_purpose": "DEVELOPMENT_ONLY",
        "formal_qualification": "NOT_EVALUATED", "new_forward_evidence": False}
    plan = {"plan_id": S.digest(identity), "identity": identity, "declared_before_execution": True}
    raw = S.canonical(plan) + b"\n"
    if len(raw) > 50_000:
        raise ValueError("continuing_manifest_bound")
    path = _safe(root, "freeze/continuing/" + plan["plan_id"] + ".json")
    S.exclusive(path, raw)  # Replay of an interrupted freeze must be byte-identical.
    state["continuing_research"] = {"version": VERSION, "plan_id": plan["plan_id"],
        "manifest_sha256": S.digest(raw), "state": "ACTIVE", "closed_plan_count": closed,
        "parent_plan": parent, "last_closed_plan": previous["plan_id"] if previous else None}
    state.pop("continuing_wait", None)
    return _specs(plan, seen), rules, dict(sources, continuing_plan_manifest=S.digest(raw))
