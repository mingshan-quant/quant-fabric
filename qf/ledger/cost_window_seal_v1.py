"""Protected final source inventory; existing observer/HTTPS chain only.

This authenticates Root custody and complete *retained references*. It does not
claim every market quote/fill was observed and grants no research/trading budget.
Caller holds the original cost writer flock; no network, new lock or service.
"""
from datetime import timedelta
import os
import stat
from producer import cost_quote_window_v2 as Q
from producer import cost_quote_units_v2 as U

SEAL = "seal.json"
RULE = "cost_decision_rule_v1.json"
MAX_SEAL = 65536
MAX_RULE = 8192
KINDS = {"raw", "samples", "events", "conflicts", "latest"}
COVERAGE = "COMPLETE_RETAINED_WINDOW_REFERENCES_NOT_ALL_MARKET_QUOTES_OR_FILLS"
REPRESENTATION = "ROOT_PROTECTED_SEAL_VIA_EXISTING_AUTHENTICATED_STATUS"
KEY = "closed_windows"


def _root_uid():
    return 0  # Private synthetic fixture seam, never supplied by config/API.


def _fingerprint(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns,
            s.st_uid, s.st_nlink, s.st_mode)


def _member(event, raw):
    r = event["reference"]
    return {"cost_sample_key": r["cost_sample_key"], "reference_id": r["reference_id"],
            "selection_sha256": r["selection_sha256"], "economic_sha256": r["economic_sha256"],
            "root_source_sha256": Q.raw_hash(raw)}


def rule(store):
    """Read exact fixed Root Rule bytes, including physical pre-window custody."""
    from executor import cost_quote_runtime_v2 as R
    path = store.base / "control" / RULE
    control = R.checked(path.parent, store.uid, directory=True)
    # Original native control is Root-owned 0555 for child traversal.
    # R.checked already enforces owner/type/no group/world writes; preserve
    # that boundary rather than changing permissions or assuming exact0700.
    R.need(control.st_uid == store.uid == _root_uid(), "rule_control_owner")
    before = R.checked(path, store.uid)
    R.need(stat.S_IMODE(before.st_mode) == 0o600, "rule_mode")
    doc, raw = R.read_json(path, store.uid, MAX_RULE)
    expected = store.config.get("decision_rule_sha256")
    R.need(type(expected) is str and R.HEX.fullmatch(expected)
           and Q.raw_hash(raw) == expected,"rule_pre_frozen_expected_hash")
    after = R.checked(path, store.uid)
    R.need(_fingerprint(before) == _fingerprint(after), "rule_changed")
    w = store.config["window"]["body"]
    R.need(type(doc) is dict and type(doc.get("schema_version")) is int
           and doc["schema_version"] == 1
           and doc.get("kind") == "FROZEN_BENCHMARK_DERIVED_FEE_EQUIVALENT_SENSITIVITY_RULE"
           and doc.get("role") == "RESEARCH_RULE_NOT_RESOURCE_AUTHORIZATION"
           and doc.get("mode") == "TEST_RESEARCH_ONLY" and doc.get("LIVE") is False,
           "rule_kind")
    source = doc.get("source")
    R.need(type(source) is dict and all(source.get(k) == w[k] for k in
           ("window_id", "run_id", "package_sha256", "strategy_class", "pair", "starts_at", "ends_at"))
           and source.get("policy_sha256") == store.policy
           and source.get("complete_frozen_window_inventory_required") is True,
           "rule_window_binding")
    declared = Q.stamp(doc.get("declared_at"))
    start = Q.stamp(w["starts_at"])
    frozen = Q.stamp(w["frozen_at"])
    R.need(frozen <= declared < start, "rule_declaration_time")
    start_ns = R.utc_epoch_ns(start)
    declared_ns = R.utc_epoch_ns(declared)
    R.need(declared_ns <= before.st_mtime_ns < start_ns
           and declared_ns <= before.st_ctime_ns < start_ns, "rule_not_physically_pre_window")
    config_path = store.base/"control"/R.CONFIG
    config_before = R.checked(config_path, store.uid)
    config_raw = R.read_raw(config_path,store.uid,R.MAX_CONFIG)
    config_after = R.checked(config_path,store.uid)
    R.need(_fingerprint(config_before)==_fingerprint(config_after)
           and config_raw==store.config_raw and stat.S_IMODE(config_before.st_mode)==0o600
           and declared_ns <= config_before.st_mtime_ns < start_ns
           and declared_ns <= config_before.st_ctime_ns < start_ns,"rule_control_custody")
    control = {"document":store.config,"ref":"native:control/"+R.CONFIG,
               "bytes":len(config_raw),"sha256":Q.raw_hash(config_raw),
               "mtime_ns":str(config_before.st_mtime_ns),"ctime_ns":str(config_before.st_ctime_ns)}
    return {"document": doc, "ref": "native:control/" + RULE,
            "bytes": len(raw), "sha256": Q.raw_hash(raw),
            "mtime_ns": str(before.st_mtime_ns), "ctime_ns": str(before.st_ctime_ns),"control":control}


def _native(store, snapshot, snapshot_at, at):
    from executor import cost_quote_runtime_v2 as R
    tables = {k: snapshot[k] for k in ("trades", "orders")}
    R.need(all(type(tables[k]) is list and len(tables[k]) <= 256 for k in tables)
           and snapshot.get("snapshot_sha256") == Q.raw_hash(Q.canonical(tables)), "seal_native_snapshot")
    source_at = Q.stamp(snapshot_at)
    R.need(source_at <= at and at - source_at <= timedelta(seconds=15), "seal_native_freshness")
    current = {}
    trades = {t["id"]: t for t in tables["trades"]}
    R.need(len(trades) == len(tables["trades"]), "seal_native_trade_duplicate")
    for order in tables["orders"]:
        key = (order.get("ft_trade_id"), str(order.get("order_id")))
        R.need(key not in current, "seal_native_order_duplicate")
        current[key] = order
    return tables, trades, current


def originals(store, snapshot, snapshot_at, at):
    """Validate every published byte; no temporary or subset is a complete set."""
    from executor import cost_quote_runtime_v2 as R
    store.inventory()  # Original 2/256/32 and total 14MiB caps, including seal.
    policy = R.read_raw(store.window_dir / "policy.json", store.uid, R.MAX_CONFIG)
    R.need(policy == store.config_raw, "seal_policy")
    allowed = KINDS | {"policy.json", SEAL}
    paths = []
    for p in store.window_dir.iterdir():
        R.need(p.name in allowed, "seal_unpublished_or_unknown")
        if p.name in KINDS:
            paths.extend(p.iterdir())
        elif p.name != SEAL:
            paths.append(p)
    R.need(all(not p.name.endswith(".tmp") for p in paths), "seal_unpublished_temporary")
    files = []
    for p in sorted(paths):
        limit = R.MAX_CONFIG if p.name == "policy.json" else R.PARTS[p.parent.name][0]
        raw = R.read_raw(p, store.uid, limit)
        files.append({"ref": str(p.relative_to(store.window_dir)),
                      "bytes": len(raw), "sha256": Q.raw_hash(raw)})
    samples = store.samples()
    by_sample = {v["sample"]["sample_sha256"]: v for v in samples}
    R.need(len(by_sample) == len(samples), "seal_duplicate_sample")
    raw_names = {p.stem for p in (store.window_dir / "raw").iterdir()}
    R.need(raw_names == {v["sample"]["body"]["raw_sha256"] for v in samples}, "seal_orphan_raw")
    tables, trades, current = _native(store, snapshot, snapshot_at, at)
    members, refs, conflicts = [], {}, 0
    actual_units, units_loaded = None, False
    for partition in ("events", "conflicts"):
        for p in sorted((store.window_dir / partition).iterdir()):
            event, raw = R.read_event(p, store.uid)
            ref = event["reference"]
            R.need(event["schema_version"] == 2 and event["kind"] == "ROOT_COST_REFERENCE_SOURCE_V2"
                   and event["window"] == store.config["window"], "seal_event_window")
            Q.classify_reference(None, ref)
            suffix = ref["cost_sample_key"].removeprefix("cost-order-") if partition == "events" else ref["reference_id"].removeprefix("cost-ref-")
            R.need(p.name == suffix + ".json" and all(ref[k] == store.run[k] for k in
                   ("run_id", "package_sha256", "strategy_class"))
                   and (ref["trade_id"], ref["order_id"]) in current
                   and ref["trade_id"] in trades and trades[ref["trade_id"]].get("pair") == ref["pair"]
                   and trades[ref["trade_id"]].get("strategy") == ref["strategy_class"], "seal_event_identity")
            # An immutable first witness cannot hide a current native change.
            # Q's economic identity includes normalized order economics/state,
            # but deliberately excludes trade.is_open (a witness only).
            actual = Q._context(store.config["window"],
                current[(ref["trade_id"],ref["order_id"])],trades[ref["trade_id"]],ref["units"])
            R.need(actual["economic_sha256"] == ref["economic_sha256"]
                   and actual["native_order"] == ref["native_order"],"seal_current_native_economics_changed")
            evidence = ref["evidence"]
            ids = event["selection"]["evidence"]["candidate_sample_sha256s"]
            R.need(set(ids) <= set(by_sample) and ids == sorted(set(ids)), "seal_selection_missing_sample")
            order = dict(ref["native_order"])
            order.update(order_id=ref["order_id"], ft_trade_id=ref["trade_id"], ft_pair=ref["pair"],
                         ft_order_side=ref["side"], order_type=ref["order_type"])
            trade = {"id": ref["trade_id"], "pair": ref["pair"], "strategy": ref["strategy_class"],
                     "is_open": evidence["trade_is_open"]}
            # Later stored quotes may grow the witness inventory. The economic
            # as-of choice must nevertheless remain equal across the FULL set.
            selected = Q.freeze_asof_selection(window=store.config["window"], samples=samples,
                order=order, trade=trade, units=ref["units"])
            R.need(selected["body"] == event["selection"]["body"], "seal_newer_asof_choice")
            chosen = by_sample[evidence["sample_sha256"]]
            rebuilt = Q.bind_fill(window=store.config["window"], sample=chosen["sample"], raw=chosen["raw"],
                selection=event["selection"], order=order, trade=trade, units=ref["units"],
                native_snapshot_sha256=evidence["native_snapshot_sha256"], snapshot_at=evidence["snapshot_at"])
            if "unit_evidence" in evidence:
                R.need(U.validate_summary(evidence["unit_evidence"], store.run, store.config["window"]) == ref["units"],
                       "seal_unit_evidence")
                if not units_loaded:
                    actual_units = U.load_price_only_units(store.base, store.run, store.config["window"])
                    units_loaded = True
                R.need(actual_units is not None and actual_units["provenance"] == evidence["unit_evidence"], "seal_unit_custody")
                rebuilt["evidence"]["unit_evidence"] = evidence["unit_evidence"]
            R.need(rebuilt == ref and Q.stamp(evidence["snapshot_at"]) <= at, "seal_reference_rebuild")
            if partition == "events":
                member = _member(event, raw)
                R.need(member["cost_sample_key"] not in refs, "seal_duplicate_member")
                refs[member["cost_sample_key"]] = ref
                members.append(member)
            else:
                conflicts += 1
    for p in sorted((store.window_dir / "latest").iterdir()):
        witness, _ = R.read_json(p, store.uid, R.MAX_LATEST)
        key = "cost-order-" + p.stem
        R.need(key in refs and type(witness) is dict and set(witness) == set(refs[key]["evidence"]), "seal_latest_identity")
        original = refs[key]["evidence"]
        R.need(Q.stamp(original["snapshot_at"]) <= Q.stamp(witness["snapshot_at"]) <= at
               and type(witness["native_snapshot_sha256"]) is str and R.HEX.fullmatch(witness["native_snapshot_sha256"])
               and witness["sample_sha256"] in by_sample, "seal_latest_witness")
        inv = witness["selection_inventory"]
        R.need(type(inv) is dict and set(inv) == {"candidate_sample_sha256s", "inventory_sha256"}
               and inv["candidate_sample_sha256s"] == sorted(set(inv["candidate_sample_sha256s"]))
               and set(inv["candidate_sample_sha256s"]) <= set(by_sample)
               and inv["inventory_sha256"] == Q.raw_hash(Q.canonical(inv["candidate_sample_sha256s"])), "seal_latest_inventory")
        # A later witness can name another HTTP receipt of the SAME quote;
        # reconstruct it instead of rewriting or overconstraining first custody.
        ref = refs[key]
        order = dict(ref["native_order"])
        order.update(order_id=ref["order_id"],ft_trade_id=ref["trade_id"],ft_pair=ref["pair"],
                     ft_order_side=ref["side"],order_type=ref["order_type"])
        trade = {"id":ref["trade_id"],"pair":ref["pair"],"strategy":ref["strategy_class"],
                 "is_open":witness["trade_is_open"]}
        selected = Q.freeze_asof_selection(window=store.config["window"],
            samples=[by_sample[x] for x in inv["candidate_sample_sha256s"]],
            order=order,trade=trade,units=ref["units"])
        R.need(selected["selection_sha256"] == ref["selection_sha256"],"seal_latest_choice")
        chosen = by_sample[witness["sample_sha256"]]
        rebuilt = Q.bind_fill(window=store.config["window"],sample=chosen["sample"],raw=chosen["raw"],
            selection=selected,order=order,trade=trade,units=ref["units"],
            native_snapshot_sha256=witness["native_snapshot_sha256"],snapshot_at=witness["snapshot_at"])
        if "unit_evidence" in original:
            R.need(witness["unit_evidence"] == original["unit_evidence"], "seal_latest_unit_custody")
            rebuilt["evidence"]["unit_evidence"] = witness["unit_evidence"]
        R.need(rebuilt["evidence"] == witness and Q.classify_reference(ref,rebuilt)["state"] == "SAME_ECONOMIC_SAMPLE", "seal_latest_source")
    members.sort(key=lambda x: x["cost_sample_key"])
    return files, members, conflicts, tables


def finalize(store, snapshot, snapshot_at):
    """One original writer transaction; missing/late Rule cannot backfill a seal."""
    from executor import cost_quote_runtime_v2 as R
    at = store.clock()
    at_text = at.isoformat().replace("+00:00", "Z")
    R.need(at.tzinfo is not None and Q.stamp(at_text) >= Q.stamp(store.config["window"]["body"]["ends_at"]) + timedelta(seconds=20),
           "seal_before_window_end")
    R.need(not store.projection, "seal_read_only_projection")
    with store.locked():
        if (store.window_dir / SEAL).exists():
            value, _ = R.read_json(store.window_dir / SEAL, store.uid, MAX_SEAL)
            return {"state": "WINDOW_ALREADY_SEALED_SOURCE_ONLY", "received": 0,
                    "inventory_sha256": value["inventory"]["sha256"]}
        frozen_rule = rule(store)
        files, members, conflicts, _ = originals(store, snapshot, snapshot_at, Q.stamp(at_text))
        body = {"schema_version": 1, "kind": "ORIGINAL_WRITER_CLOSED_COST_REFERENCE_INVENTORY",
                "window_policy_sha256": store.policy, "sealed_at": at_text,
                "coverage": "COMPLETE_CLOSED_WINDOW_NOT_STATUS_SUBSET", "conflict_count": conflicts, "members": members}
        value = {"schema_version": 1, "kind": "PROTECTED_ROOT_CLOSED_COST_WINDOW_V1",
                 "representation": REPRESENTATION, "window": store.config["window"],
                 "coverage": COVERAGE, "inventory": {"body": body, "sha256": Q.raw_hash(Q.canonical(body))},
                 "rule": frozen_rule, "store_inventory": {"file_count": len(files), "manifest_sha256": Q.raw_hash(Q.canonical(files))},
                 "native_snapshot_sha256": snapshot["snapshot_sha256"], "native_source_at": Q.at(snapshot_at),
                 "source_complete": True, "application_readiness": "SOURCE_ONLY_NOT_AUTHORIZATION"}
        value["source_body_sha256"] = Q.raw_hash(Q.canonical(value))
        store.write(store.window_dir / SEAL, R.encoded(value), MAX_SEAL, immutable=True)
        return {"state": "WINDOW_SEALED_SOURCE_ONLY", "received": 0,
                "inventory_sha256": value["inventory"]["sha256"]}


def project(store, run, observation, tables):
    """Actual protected seal is checked against every current retained file."""
    from executor import cost_quote_runtime_v2 as R
    path = store.window_dir / SEAL
    if not path.exists():
        R.need(not path.is_symlink(), "seal_symlink")
        return None
    value, raw = R.read_json(path, store.uid, MAX_SEAL)
    keys = {"schema_version", "kind", "representation", "window", "coverage", "inventory", "rule", "store_inventory",
            "native_snapshot_sha256", "native_source_at", "source_complete", "application_readiness", "source_body_sha256"}
    R.need(type(value) is dict and set(value) == keys and value["schema_version"] == 1
           and value["kind"] == "PROTECTED_ROOT_CLOSED_COST_WINDOW_V1"
           and value["representation"] == REPRESENTATION and value["window"] == store.config["window"]
           and value["coverage"] == COVERAGE and value["source_complete"] is True
           and value["application_readiness"] == "SOURCE_ONLY_NOT_AUTHORIZATION"
           and value["source_body_sha256"] == Q.raw_hash(Q.canonical({k: v for k, v in value.items() if k != "source_body_sha256"})),
           "seal_shape_or_hash")
    sealed = Q.stamp(value["inventory"]["body"]["sealed_at"])
    R.need(sealed >= Q.stamp(store.config["window"]["body"]["ends_at"]) + timedelta(seconds=20), "seal_time")
    # Current native snapshot is freshly verified by original projection;
    # sealed source does not get its business timestamps refreshed by this GET.
    snapshot = {**tables, "snapshot_sha256": observation["snapshot_sha256"]}
    current_at = Q.stamp(observation["source_at"])
    R.need(type(value["native_snapshot_sha256"]) is str and R.HEX.fullmatch(value["native_snapshot_sha256"])
           and Q.stamp(value["native_source_at"]) <= sealed <= current_at,"seal_native_source_time")
    files, members, conflicts, _ = originals(store, snapshot, observation["source_at"], current_at)
    expected = {"schema_version": 1, "kind": "ORIGINAL_WRITER_CLOSED_COST_REFERENCE_INVENTORY",
                "window_policy_sha256": store.policy, "sealed_at": value["inventory"]["body"]["sealed_at"],
                "coverage": "COMPLETE_CLOSED_WINDOW_NOT_STATUS_SUBSET", "conflict_count": conflicts, "members": members}
    R.need(value["store_inventory"] == {"file_count": len(files), "manifest_sha256": Q.raw_hash(Q.canonical(files))} and value["inventory"] == {"body": expected, "sha256": Q.raw_hash(Q.canonical(expected))}
           and value["rule"] == rule(store), "seal_source_or_member_changed")
    out = {k: value[k] for k in ("schema_version", "kind", "representation", "window", "coverage", "inventory", "rule",
                                "source_complete", "application_readiness")}
    out["seal_source"] = {"ref": "native:cost_quote_v2/" + store.policy + "/" + SEAL,
                          "bytes": len(raw), "sha256": Q.raw_hash(raw)}
    return out
