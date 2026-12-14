"""Shadow trial ledger for #1315 W7 (first slice): read-only replay of blocks.jsonl rows by UTC finish day.

Pure, offline, standard library only; it writes nothing and changes no judge. Appearances, net-new credits,
independent clusters and failures stay separate metrics. Missing evidence is MISSING or UNKNOWN, never 0,
and the result never claims the full trial census: sources not replayed here are listed as gaps.
"""
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone

SCHEMA = "QF_TRIAL_LEDGER_SHADOW_V1"
ADDITIVE = ("coordinates", "effective_tests", "net_new_effective", "survivors_fdr")
NON_ADDITIVE = ("independent_clusters",)  # runner CLUSTERS: additive_across_blocks=False
FLAT_PARTS = ("unscored_by_family", "scored_negative_by_family", "redundant_by_family")
STAGES = (("terminal", "coordinate_appearances"), ("first_stage", "first_stage_coordinate_appearances"))
OTHER_SOURCES = ("receipts", "ids.txt", "pending_attempt.json", "survivor_handoff", "non_block_channels")


def _nat(value):
    return type(value) is int and value >= 0


def _unique_keys(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("duplicate_key")
    return dict(pairs)


def _reject_constant(name):
    raise ValueError("non_finite_number:" + name)


def _parse(raw):
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("line_not_bytes")
    value = json.loads(bytes(raw).rstrip(b"\n").decode("utf-8"),
                       object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    if not isinstance(value, dict):
        raise ValueError("line_not_object")
    return value


def _sha(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _when(row):
    text = row.get("finished_utc")
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None  # naive is not proven UTC
    try:
        return moment.astimezone(timezone.utc)
    except (OverflowError, ValueError):  # e.g. 0001-01-01T00:00:00+09:00 has no representable UTC instant
        return None


def _date(when):
    return "UNDATED" if when is None else when.date().isoformat()


def _key(row):
    """Stable identity is attempt_start.attempt_id bound to the row's block; anything else stays unproven."""
    start, block = row.get("attempt_start"), row.get("block_id")
    if not isinstance(block, str) or not block:
        return None, "NO_BLOCK_ID"
    attempt = start.get("attempt_id") if isinstance(start, dict) else None
    if not isinstance(attempt, str) or not attempt:
        return None, "NO_ATTEMPT_ID"
    if start.get("block_id") != block:
        return None, "ATTEMPT_BLOCK_MISMATCH"
    return attempt, None


def _merge(acc, summary, coordinates=None):
    """Add one appearance summary; a malformed or self-contradicting one is counted as such and contributes nothing.

    coordinates: a DONE row's counts.coordinates, passed for the terminal stage only. A COMPLETE claim whose
    by_family total differs from it counts as CONTRADICTS_COUNTS, not COMPLETE; None means nothing to check.
    """
    if summary is None:
        acc["coverage"]["MISSING"] += 1
        return
    parts = [summary.get(p) for p in ("by_family",) + FLAT_PARTS] if isinstance(summary, dict) else [None]
    if not (all(isinstance(p, dict) for p in parts)
            and all(isinstance(c, dict) and all(map(_nat, c.values())) for c in parts[0].values())
            and all(_nat(n) for p in parts[1:] for n in p.values())):
        acc["coverage"]["MALFORMED"] += 1
        return
    coverage = summary.get("coverage")
    total = sum(n for c in parts[0].values() for n in c.values())
    if coverage == "COMPLETE" and coordinates is not None and total != coordinates:
        acc["coverage"]["CONTRADICTS_COUNTS"] += 1
        return
    acc["coverage"][coverage if isinstance(coverage, str) and coverage else "UNKNOWN"] += 1
    for family, by_status in parts[0].items():
        acc["by_family"].setdefault(family, Counter()).update(by_status)
    for name, part in zip(FLAT_PARTS, parts[1:]):
        acc[name].update(part)


def _tally(rows):
    by_status, by_generator, by_channel, blocks = Counter(), {}, {}, set()
    failures = dict(error=0, error_interrupted=0, wait_by_reason=Counter())
    sums, unknown, clusters, first_gaps = dict.fromkeys(ADDITIVE, 0), Counter(), [], Counter()
    stages = {name: dict(coverage=Counter(), by_family={}, **{p: Counter() for p in FLAT_PARTS})
              for name, _ in STAGES}
    for row in rows:
        status = row.get("status") if isinstance(row.get("status"), str) and row.get("status") else "UNKNOWN"
        spec = row.get("spec")
        generator = spec.get("generator") if isinstance(spec, dict) else None
        generator = generator if isinstance(generator, str) and generator else "UNKNOWN"
        by_status[status] += 1
        by_generator.setdefault(generator, Counter())[status] += 1
        by_channel.setdefault(generator.split(":", 1)[0], Counter())[status] += 1
        if isinstance(row.get("block_id"), str):
            blocks.add(row["block_id"])
        if status == "ERROR":
            failures["error"] += 1
            failures["error_interrupted"] += "INTERRUPTED" in (row.get("error"), row.get("attempt_outcome"))
        elif status == "WAIT":
            reason = row.get("wait_reason")
            failures["wait_by_reason"][reason if isinstance(reason, str) and reason else "UNKNOWN"] += 1
        counts = row.get("counts")
        for field in ADDITIVE + NON_ADDITIVE:
            value = counts.get(field) if isinstance(counts, dict) else None
            if not _nat(value):
                unknown[field] += 1
            elif field in ADDITIVE:
                sums[field] += value
            else:
                clusters.append(value)
        expected = counts.get("coordinates") if status == "DONE" and isinstance(counts, dict) else None
        for name, field in STAGES:  # only a DONE row's terminal stage is held to its counts.coordinates
            _merge(stages[name], row.get(field), expected if name == "terminal" and _nat(expected) else None)
        confirmed = row.get("confirmed") if status == "DONE" else None
        if row.get("first_stage_coordinate_appearances") is None and confirmed is not False:
            first_gaps["confirmed_without_detail" if confirmed is True else "unknown_whether_run"] += 1
    return dict(rows=len(rows), blocks=len(blocks), by_status=by_status, by_generator=by_generator,
                by_channel=by_channel, failures_and_unfinished=failures, counts_sum=sums,
                counts_unknown_rows=unknown, appearances=stages, first_stage_gaps=first_gaps,
                independent_clusters=dict(additive_across_blocks=False, reported=len(clusters),
                                          max=max(clusters, default=None)))


def replay(lines, day):
    """lines: raw blocks.jsonl lines (bytes), delivered once or repeatedly; day: UTC finish date YYYY-MM-DD."""
    try:
        valid = datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") == day
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("day_must_be_YYYY-MM-DD")
    seen, malformed, delivered = {}, [], 0
    for index, raw in enumerate(lines):
        delivered += 1
        try:
            row = _parse(raw)
        except ValueError as error:
            digest = hashlib.sha256(raw).hexdigest() if isinstance(raw, (bytes, bytearray)) else None
            malformed.append(dict(index=index, sha256=digest, reason=(type(error).__name__ + ":" + str(error))[:200]))
            continue
        seen.setdefault(_sha(row), (index, row, _when(row)))
    by_key, unkeyed = {}, []
    for sha, (index, row, when) in seen.items():
        key, reason = _key(row)
        if key is None:
            unkeyed.append((reason, sha, row, when))
        else:
            by_key.setdefault(key, []).append((sha, index, row, when))
    timeline, shaky, conflicts, undated = {}, set(), [], []
    for key, versions in sorted(by_key.items()):
        if len(versions) > 1:                      # same attempt, different content: excluded, shown as UNKNOWN
            shaky.update(row["block_id"] for _, _, row, _ in versions)
            conflicts.append(dict(attempt_id=key, versions=sorted(v[0] for v in versions),
                                  days=sorted({_date(v[3]) for v in versions})))
            continue
        sha, index, row, when = versions[0]
        if when is None:
            shaky.add(row["block_id"])
            undated.append(dict(attempt_id=key, sha256=sha, reason="FINISHED_UTC_MISSING_OR_INVALID"))
        else:
            timeline.setdefault(row["block_id"], []).append((when, index, key))
    for reason, sha, row, when in unkeyed:
        if isinstance(row.get("block_id"), str):
            shaky.add(row["block_id"])
        if when is None:
            undated.append(dict(attempt_id=None, sha256=sha, reason=reason))
    picked, attempts = [], dict(first=0, retry=0, retry_order_unknown=0)
    for block, items in timeline.items():
        items.sort()
        for position, (when, index, key) in enumerate(items):
            if _date(when) == day:
                picked.append((index, by_key[key][0][2]))
                attempts["retry" if position else "retry_order_unknown" if block in shaky else "first"] += 1
    picked.sort(key=lambda item: item[0])
    loose = [(reason, row) for reason, _, row, when in unkeyed if _date(when) == day]
    dated = [when for _, _, when in seen.values() if when is not None]
    days = sorted({_date(when) for when in dated})
    monotone = all(a <= b for a, b in zip(dated, dated[1:]))
    position = ("NO_DATED_ROWS" if not days else "BEFORE_FIRST" if day < days[0] else
                "AFTER_LAST" if day > days[-1] else "WITHIN")
    return dict(
        schema=SCHEMA, day=day, day_basis="UTC date of finished_utc",
        input=dict(delivered_lines=delivered, unique_rows=len(seen),
                   repeated_deliveries=delivered - len(malformed) - len(seen), malformed=malformed),
        observed=dict(first_day=days[0] if days else None, last_day=days[-1] if days else None,
                      delivery_order_monotone=monotone, day_position=position,
                      day_coverage="UNKNOWN"),  # later rows only bound the input range; no day is proven complete
        attempts=dict(accepted=len(picked), **attempts),
        totals=_tally([row for _, row in picked]),
        unverified=dict(rows=len(loose), reasons=Counter(r for r, _ in loose), ledger=_tally([r for _, r in loose])),
        conflicts=dict(total=len(conflicts), resolution="EXCLUDED_UNKNOWN",
                       on_day_or_undated=[c for c in conflicts if day in c["days"] or "UNDATED" in c["days"]]),
        undated=dict(total=len(undated), rows=undated),
        gaps=dict(claims_complete=False, failures_observed_only=True,
                  delivery_completeness="UNVERIFIED_LOG_PREFIX_NOT_CHECKED",
                  other_sources=dict.fromkeys(OTHER_SOURCES, "UNKNOWN_NOT_REPLAYED")))


# ---- #1315 W7 second slice: one UTC finish day, blocks.jsonl -> per-attempt receipts -> ids.txt ----
# Appended only; nothing above changes. Same contract: pure, offline, standard library, writes nothing.
import re

RECONCILE_SCHEMA = "QF_TRIAL_LEDGER_RECONCILE_SHADOW_V1"
RECEIPT_SCHEMA = "QF_RESEARCH_BLOCK_RUN_V1_RECEIPT"  # commit(): SCHEMA + "_RECEIPT", exact
FACTORY_SCHEMA = "QF_ALPHA_FACTORY_V1"  # alpha_factory output of grammar:* blocks
RESEARCH_SCOPE = dict(scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")  # receipt and factory output
_HEX64 = re.compile(r"[0-9a-f]{64}")
RECEIPT_BOUND = ("block_id", "spec", "status", "wait_reason", "error", "input_fingerprint", "attempt_start",
                 "decision_reason", "uncommitted_receipt_sha256")
SAMPLE = 5
VERDICTS, FAMILY_STATES = ("NOT", "BEATS", "UNKNOWN"), ("SCREENED", "ALL_REDUNDANT", "WAIT_FIELDS")
ROW_STATES = ("COMPLETE", "NO_REBALANCE", "INCOMPLETE")  # alpha_factory forms; anything else is malformed


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _hex_ids(value):
    ok = isinstance(value, list) and all(isinstance(q, str) and _HEX64.fullmatch(q) for q in value)
    return value if ok else None


def _check_receipt(row, rec):
    """Strict binding of one decoded receipt to its row: (bound, issues, unknown, effective_ids, net_new_ids)."""
    bad, unknown = [], []
    if rec.get("schema") != RECEIPT_SCHEMA:
        bad.append("RECEIPT_SCHEMA")
    if any(rec.get(k) != v for k, v in RESEARCH_SCOPE.items()):
        bad.append("RECEIPT_SCOPE")
    if not (isinstance(row.get("status"), str) and row["status"]):
        bad.append("STATUS_MISSING")
    bad += ["RECEIPT_BINDING:" + f for f in RECEIPT_BOUND
            if _canon([f in rec, rec.get(f)]) != _canon([f in row, row.get(f)])]
    start = row.get("attempt_start")  # commit(): attempt_id = sha256(canonical(start - attempt_id + spec))
    if isinstance(start, dict):
        body = dict(start, spec=row.get("spec"))
        aid = body.pop("attempt_id", None)
        if hashlib.sha256(_canon(body).encode()).hexdigest() != aid:
            bad.append("ATTEMPT_ID_NOT_REBUILT")
    if row.get("uncommitted_receipt_sha256") is not None:
        unknown.append("STAGED_RECEIPT_NOT_REPLAYED")
    counts = row["counts"] if isinstance(row.get("counts"), dict) else {}
    if row.get("status") != "DONE":
        bound, success = not bad, ("coordinates", "effective_tests", "net_new_effective", "independent_clusters")
        if ("effective_ids" in rec or "net_new_ids" in rec  # commit() leaves these at 0 unless DONE
                or any(counts.get(f) is not None and not (type(counts[f]) is int and counts[f] == 0) for f in success)):
            bad.append("IDS_ON_UNFINISHED_ATTEMPT")
        fdr = counts.get("survivors_fdr")
        if not (fdr is None or type(fdr) is int and 0 <= fdr <= 1):  # commit(): a 0/1 history indicator
            bad.append("COUNT_INVALID:survivors_fdr")
        return bound, bad, unknown, None, None
    eff, new, out, first = (_hex_ids(rec.get("effective_ids")), _hex_ids(rec.get("net_new_ids")),
                            rec.get("output"), rec.get("first_stage"))
    if eff is None or new is None or not isinstance(out, dict) or not (first is None or isinstance(first, dict)):
        bad.append("RECEIPT_TYPES")
    if type(row.get("confirmed")) is not bool or row["confirmed"] != (first is not None):
        bad.append("RECEIPT_BINDING:confirmed")
    if row.get("error") is not None or row.get("wait_reason") is not None:
        bad.append("DONE_WITH_ERROR_OR_WAIT")  # run_block returns DONE only with both None
    if bad:
        return False, bad, unknown, None, None
    walk = iter(dict.fromkeys(eff))
    if not all(q in walk for q in new):  # ordered, duplicate-free subset, as commit() writes it
        bad.append("NET_NEW_NOT_ORDERED_SUBSET")
    actual = dict(effective_tests=len(eff), net_new_effective=len(new))
    for field in ADDITIVE + NON_ADDITIVE:
        claimed = counts.get(field)
        if claimed is None:
            unknown.append("COUNT_UNKNOWN:" + field)
        elif not _nat(claimed) or field == "survivors_fdr" and claimed > 1:  # bool, negative, float, text, fdr>1
            bad.append("COUNT_INVALID:" + field)
        elif field in actual and claimed != actual[field]:
            bad.append("COUNT_MISMATCH:" + field)
    if "effective_ids" in out and out["effective_ids"] != eff:
        bad.append("OUTPUT_EFFECTIVE_IDS_DIFFER")
    return True, bad, unknown, eff, new


def _grammar_rows(row, rec):
    """grammar:* output in alpha_factory's own form, rebuilt by its formulas: (coordinates, tally, issues, unknown).

    Statuses, effective ids in row order and every output count are recomputed from output rows/families; a DONE
    receipt's effective_ids and counts.coordinates must equal the rebuild. A tally is returned only when nothing
    contradicts. Other generators stay UNKNOWN_UNSUPPORTED and leave the rest of the check alone; a DONE grammar
    output in another form cannot be rebuilt and is UNKNOWN.
    """
    out, spec, done = rec.get("output"), rec.get("spec"), row.get("status") == "DONE"
    generator = spec.get("generator") if isinstance(spec, dict) else None
    if not (isinstance(generator, str) and generator.startswith("grammar:")):
        return dict(coverage="UNKNOWN_UNSUPPORTED", rows=None), None, [], []
    if not (isinstance(out, dict) and out.get("schema") == FACTORY_SCHEMA):
        return dict(coverage="UNKNOWN_FORMAT", rows=None), None, [], ["GRAMMAR_OUTPUT_NOT_REBUILDABLE"] if done else []
    rows, fams, rebs = out.get("rows"), out.get("families"), out.get("rebalances")
    shaped = (isinstance(rows, list) and isinstance(fams, list) and isinstance(rebs, list)
              and all(isinstance(f, dict) and isinstance(f.get("family"), str) and f.get("status") in FAMILY_STATES
                      and f.get("verdict") in VERDICTS
                      and (f["status"] == "SCREENED" or f["verdict"] == "UNKNOWN") and type(f.get("survives_fdr")) is bool for f in fams)
              and all(isinstance(r, dict) and isinstance(r.get("id"), str) and r.get("redundancy") in ("NEW", "REDUNDANT")
                      and isinstance(r.get("family"), str)
                      and r["family"] and r.get("status") in ROW_STATES and isinstance(r.get("expr"), str) and r["expr"]
                      and (r.get("net_usdt") is None if r["status"] == "INCOMPLETE" else type(r.get("net_usdt")) is float)
                      for r in rows)
              and ("wait_fields" not in out or isinstance(out["wait_fields"], (list, dict)) and bool(out["wait_fields"])))
    verdict = {f["family"]: f["verdict"] for f in fams} if shaped else {}
    if not shaped or any(r["redundancy"] == "NEW" and r["status"] == "COMPLETE" and r["family"] not in verdict
                         for r in rows):
        return (dict(coverage="MALFORMED", rows=len(rows) if isinstance(rows, list) else None), None,
                ["COORDINATE_ROWS_MALFORMED"], [])
    effective = [r["id"] for r in rows if r["redundancy"] == "NEW" and r["status"] == "COMPLETE"
                 and verdict[r["family"]] != "UNKNOWN"]
    per, status = max(1, len(rebs)), Counter(r["status"] for r in rows)
    counts = dict(expressions=len(rows) // per, coordinates=len(rows),
                  redundant=sum(r["redundancy"] == "REDUNDANT" for r in rows) // per,
                  complete=status["COMPLETE"], incomplete=status["INCOMPLETE"], no_rebalance=status["NO_REBALANCE"],
                  families=len(fams), screened=sum(f["status"] == "SCREENED" for f in fams),
                  survivors_fdr=sum(f["survives_fdr"] for f in fams), effective_tests=len(effective),
                  **({"wait_fields": len(out["wait_fields"])} if "wait_fields" in out else {}))
    told = row["counts"] if isinstance(row.get("counts"), dict) else {}
    claimed, clusters = told.get("coordinates"), told.get("independent_clusters")
    chosen = set(effective)  # run_alpha: clusters = unique expr among effective rows
    rebuilt = len({r["expr"] for r in rows if r["id"] in chosen})
    bad = [name for name, clash in (
        ("OUTPUT_SCOPE", any(out.get(k) != v for k, v in RESEARCH_SCOPE.items())),
        ("OUTPUT_COUNTS_NOT_REBUILT", _canon(out.get("counts")) != _canon(counts)),
        ("OUTPUT_EFFECTIVE_IDS_NOT_REBUILT", out.get("effective_ids") != effective),
        ("EFFECTIVE_IDS_NOT_REBUILT", done and rec.get("effective_ids") != effective),
        ("COORDINATES_COUNT_MISMATCH", done and _nat(claimed) and claimed != len(rows)),
        ("COUNT_MISMATCH:independent_clusters", done and _nat(clusters) and clusters != rebuilt)) if clash]
    if bad:
        return dict(coverage="CONTRADICTED", rows=len(rows)), None, bad, []
    tally = dict(by_family={}, **{p: Counter() for p in FLAT_PARTS})
    for item in rows:
        family, net = item["family"], item.get("net_usdt")
        tally["by_family"].setdefault(family, Counter())[item["status"]] += 1
        if type(net) not in (int, float):
            tally["unscored_by_family"][family] += 1
        elif net < 0:
            tally["scored_negative_by_family"][family] += 1
        if item["redundancy"] == "REDUNDANT":
            tally["redundant_by_family"][family] += 1
    return dict(coverage="COMPLETE", rows=len(rows)), tally, [], []


def _scan_ids(raw, wanted):
    """ids.txt snapshot: strict LF-terminated 64-lowercase-hex lines, checked without splitting; counts wanted ids."""
    if not isinstance(raw, (bytes, bytearray)):
        return dict(status="MALFORMED", reason="not_bytes"), None
    raw = bytes(raw)
    lines, rest = divmod(len(raw), 65)
    if rest or raw.count(b"\n") != lines or raw[64::65].strip(b"\n") or raw.translate(None, b"0123456789abcdef\n"):
        return dict(status="MALFORMED", reason="not_lf_terminated_64_lowercase_hex_lines", bytes=len(raw)), None
    found = Counter()
    for start in range(0, len(raw), 65):
        q = raw[start:start + 64]
        if q in wanted:
            found[q] += 1
    return dict(status="WELL_FORMED", lines=lines, bytes=len(raw)), found


def reconcile_day(lines, day, receipts, ids_raw):
    """blocks.jsonl -> per-attempt receipts -> ids.txt for one UTC finish day; read-only, never a verdict.

    lines: raw blocks.jsonl lines as for replay (bytes, repeats and other days allowed). receipts:
    {receipt_sha256: raw file bytes} for the day, looked up per row and decoded one at a time. ids_raw: one
    snapshot of ids.txt bytes. Net-new credit is read from receipts only, never from ids.txt presence or order.
    """
    lines = list(lines)
    base = replay(lines, day)  # validates day; malformed, conflicts, undated and unkeyed rows are reported there
    if not isinstance(receipts, dict):
        raise ValueError("receipts_must_be_dict")
    seen = {}
    for index, raw in enumerate(lines):
        try:
            value = _parse(raw)
        except ValueError:
            continue
        seen.setdefault(_sha(value), (index, value))
    groups, shaky = {}, set()
    for sha, (index, value) in seen.items():
        key = _key(value)[0]
        if key is not None:
            groups.setdefault(key, []).append((sha, index, value))
        elif isinstance(value.get("block_id"), str):
            shaky.add(value["block_id"])
    timeline = {}
    for key, versions in groups.items():
        sha, index, value = versions[0]
        when = _when(value)
        if len(versions) > 1 or when is None:  # same rule as replay: excluded across days, never picked
            shaky.update(v[2]["block_id"] for v in versions)
        else:
            timeline.setdefault(value["block_id"], []).append((when, index, key, sha))
    picked = []
    for block, items in timeline.items():
        items.sort()
        for position, (when, index, key, sha) in enumerate(items):
            if _date(when) == day:
                order = "retry" if position else "order_unknown" if block in shaky else "first"
                picked.append((index, order, key, sha))
    picked.sort()
    uses = Counter(d for d in (seen[s][1].get("receipt_sha256") for *_, s in picked) if isinstance(d, str))
    coords = dict(coverage=Counter(), first_stage=Counter(), rows=dict(observed=0, verified=0), by_family={},
                  **{p: Counter() for p in FLAT_PARTS})  # by_family and flat parts: VERIFIED attempts only
    attempts, held, appear, creditors, used, intra, tallies = [], [], Counter(), {}, set(), 0, []
    for index, order, key, sha in picked:
        row = seen[sha][1]
        digest = row.get("receipt_sha256")
        entry = dict(block_id=row["block_id"], attempt_id=key, row_sha256=sha, line_index=index, order=order,
                     status=row.get("status"), finished_utc=row.get("finished_utc"), receipt_sha256=digest)
        bad, unknown, rec, eff, new, bound = [], [], None, None, None, False
        if not (isinstance(digest, str) and _HEX64.fullmatch(digest)):
            bad.append("ROW_RECEIPT_SHA256_INVALID")
        elif digest not in receipts:
            bad.append("RECEIPT_MISSING")
        else:
            used.add(digest)
            raw = receipts[digest]
            if uses[digest] > 1:
                bad.append("RECEIPT_SHARED_BY_ATTEMPTS")
            if not isinstance(raw, (bytes, bytearray)) or hashlib.sha256(raw).hexdigest() != digest:
                bad.append("RECEIPT_SHA256_MISMATCH")
            else:
                try:
                    rec = _parse(raw)
                except ValueError:
                    bad.append("RECEIPT_MALFORMED")
        if rec is not None:
            bound, more, unsure, eff, new = _check_receipt(row, rec)
            bad, unknown = bad + more, unknown + unsure
        tally = None
        if bound:
            entry["coordinates"], tally, more, unsure = _grammar_rows(row, rec)
            bad, unknown = bad + more, unknown + unsure
            entry["first_stage"] = "NOT_RECORDED" if rec.get("first_stage") is None else "UNKNOWN_SUMMARY_ONLY"
        else:
            entry["coordinates"] = dict(coverage="UNKNOWN_RECEIPT_UNVERIFIED", rows=None)
            entry["first_stage"] = "UNKNOWN"
        rec = None  # only this attempt's id lists outlive the loop
        coords["coverage"][entry["coordinates"]["coverage"]] += 1
        coords["first_stage"][entry["first_stage"]] += 1
        if eff is not None:
            unique = dict.fromkeys(eff)
            intra += len(eff) - len(unique)
            appear.update(iter(unique))
            for q in new:
                creditors.setdefault(q, []).append(len(attempts))
            held.append((len(attempts), unique, new, index, _when(row)))
            entry["ids"] = dict(effective=len(eff), effective_unique=len(unique), net_new=len(new))
        entry["issues"], entry["unknown"] = bad, unknown
        attempts.append(entry)
        tallies.append(tally)
    ids_file, found = _scan_ids(ids_raw, {q.encode() for q in appear})
    doubled, where = {q for q, who in creditors.items() if len(who) > 1}, {}
    for _, unique, _, index, when in held:
        for q in unique:
            where.setdefault(q, []).append((index, when))
    for n, unique, new, index, when in held:
        entry = attempts[n]
        twice = sum(q in doubled for q in new)
        if twice:
            entry["issues"].append("NET_NEW_ALSO_CREDITED_BY_ANOTHER_ATTEMPT")
            entry["ids"]["double_credited"] = twice
        # effective in an attempt earlier both in the log and in time: already credited, so not net-new here
        stale = sum(any(i < index and w < when for i, w in where.get(q, ())) for q in new)
        if stale:
            entry["issues"].append("NET_NEW_ALREADY_EFFECTIVE_EARLIER_TODAY")
            entry["ids"]["already_effective_earlier"] = stale
        if found is None:
            entry["unknown"].append("IDS_FILE_UNUSABLE")
            continue
        missing = [q for q in unique if q.encode() not in found]
        repeated = sum(found[q.encode()] > 1 for q in unique)  # one line per id; extra lines are not extra credit
        entry["ids"].update(missing_from_ids_file=len(missing), missing_sample=missing[:SAMPLE],
                            repeated_in_ids_file=repeated,
                            net_new_missing_from_ids_file=sum(q.encode() not in found for q in new))
        if missing:
            entry["issues"].append("EFFECTIVE_IDS_MISSING_FROM_IDS_FILE")
        if repeated:
            entry["issues"].append("EFFECTIVE_IDS_REPEATED_IN_IDS_FILE")
    for entry, tally in zip(attempts, tallies):
        entry["check"] = "CONTRADICTED_OR_MISSING" if entry["issues"] else "UNKNOWN" if entry["unknown"] else "VERIFIED"
        coords["rows"]["observed"] += entry["coordinates"]["rows"] or 0
        if entry["check"] == "VERIFIED" and tally is not None:  # contradicted or unknown rows are observed only
            coords["rows"]["verified"] += entry["coordinates"]["rows"]
            for family, by_status in tally["by_family"].items():
                coords["by_family"].setdefault(family, Counter()).update(by_status)
            for part in FLAT_PARTS:
                coords[part].update(tally[part])
    if found is not None:
        ids_file.update(day_unique_present=len(found), day_unique_missing=len(appear) - len(found),
                        credited_missing=sum(q.encode() not in found for q in creditors),
                        duplicate_lines_of_day_ids=sum(c - 1 for c in found.values()),
                        lines_not_matching_day_receipts=ids_file["lines"] - sum(found.values()))
    checks, extra = Counter(e["check"] for e in attempts), [k for k in receipts if k not in used]
    good = [e["ids"] for e in attempts if e["check"] == "VERIFIED" and "ids" in e]
    return dict(
        schema=RECONCILE_SCHEMA, day=day, chain="blocks.jsonl -> receipts -> ids.txt", attempts=attempts,
        summary=dict(total=len(attempts), verified=checks["VERIFIED"], checks=checks,
                     by_status=Counter(s if isinstance(s, str) and s else "UNKNOWN" for s in (e["status"] for e in attempts)),
                     issues=Counter(i for e in attempts for i in e["issues"]),
                     unknown=Counter(u for e in attempts for u in e["unknown"])),
        ids=dict(appearances=sum(e["ids"]["effective"] for e in attempts if "ids" in e),
                 attempt_appearances=sum(appear.values()), unique=len(appear),
                 in_several_attempts=sum(c > 1 for c in appear.values()), intra_attempt_duplicates=intra,
                 net_new_credits=sum(len(h[2]) for h in held), unique_credited=len(creditors),
                 credited_more_than_once=len(doubled),
                 effective_without_credit_today=sum(q not in creditors for q in appear),
                 credit_owner_of_uncredited="UNKNOWN_EARLIER_DAY_OR_NEVER_CREDITED",
                 verified=dict(attempts=len(good), effective=sum(i["effective"] for i in good),
                               net_new_credits=sum(i["net_new"] for i in good))),
        ids_file=ids_file, coordinates=coords,
        receipts=dict(provided=len(receipts), referenced=len(used), unreferenced=len(extra),
                      unreferenced_sample=sorted(map(str, extra))[:SAMPLE]),
        replay=base,
        gaps=dict(claims_complete=False, day_coverage="UNKNOWN", history_net_new="UNKNOWN_OTHER_DAYS_NOT_RECONCILED",
                  pending_attempt="UNKNOWN_NOT_REPLAYED", other_channels="UNKNOWN_NOT_REPLAYED",
                  staged_receipts="UNKNOWN_NOT_REPLAYED", ids_file_duplicates_outside_day="UNKNOWN_NOT_CHECKED",
                  coordinates_other_outputs="UNKNOWN", first_stage_rows="UNKNOWN_SUMMARY_ONLY"))
