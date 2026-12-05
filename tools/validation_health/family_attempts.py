"""Read a frozen native coarse blocks.jsonl and its hash-bound receipts. No node writes."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from operating_counts import HEX, digest, read_pinned, report_unknown, require, stamp, strict


def native_hash(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def original_coordinate_rows(receipt):
    out = receipt["output"]
    if out.get("schema") == "QF_ALPHA_FACTORY_V1":
        rows = [(r["family"], r["id"], r) for r in out["rows"]]
    elif out.get("schema") == "QF_RESEARCH_BATCH_V2":
        # A single xs block evaluates multiple kinds. Its failed block cannot be
        # distributed among those kinds when no coordinate records survived.
        rows = [("xs:" + r["kind"], r["question_id"], r)
                for fam in out["families"] for r in fam["rows"]]
    else:
        return None
    require(type(out["counts"]["coordinates"]) is int and len(rows) == out["counts"]["coordinates"],
            "coordinate_count_mismatch")
    for family, qid, row in rows:
        require(isinstance(family, str) and family and isinstance(qid, str) and HEX.fullmatch(qid)
                and isinstance(row["status"], str) and row["status"], "coordinate_fields")
    require(len({q for _, q, _ in rows}) == len(rows), "ambiguous_duplicate_coordinate_in_one_output")
    return rows


def materialize_rows(rows):
    families = defaultdict(Counter)
    for family, qid, row in rows:
        out = families[family]
        out["status/" + row["status"]] += 1
        out["coordinate_occurrences"] += 1
        out["redundant_occurrences"] += row.get("redundancy") == "REDUNDANT"
        net = row.get("net_usdt")
        out["unscored"] += type(net) not in (int, float)
        out["scored_negative"] += type(net) in (int, float) and net < 0
    return families


def terminal_summary(summary, xs):
    coverage = summary["coverage"]
    require(coverage in {"UNKNOWN","PARTIAL","COMPLETE"},"summary_coverage")
    families = defaultdict(Counter)
    for raw_name, statuses in summary["by_family"].items():
        require(isinstance(raw_name,str) and raw_name and isinstance(statuses,dict), "summary_family")
        family = ("xs:" if xs else "") + raw_name
        for status, n in statuses.items():
            require(isinstance(status,str) and status and type(n) is int and n >= 0, "summary_status_count")
            families[family]["status/" + status] += n
            families[family]["coordinate_occurrences"] += n
    for field, key in (("unscored_by_family","unscored"),("scored_negative_by_family","scored_negative"),
                       ("redundant_by_family","redundant_occurrences")):
        for name, n in summary[field].items():
            family = ("xs:" if xs else "") + name
            require(family in families and type(n) is int and 0 <= n <= families[family]["coordinate_occurrences"],
                    "summary_subcount")
            families[family][key] = n
    require(all(c["scored_negative"]+c["unscored"] <= c["coordinate_occurrences"] for c in families.values())
            and (coverage != "UNKNOWN" or not families), "summary_consistency")
    return coverage, families


def get_receipt(state, line):
    bid = line["block_id"]
    digest_expected = line["receipt_sha256"]
    name = bid + ".json"
    if line.get("attempt_outcome") == "INTERRUPTED":
        aid = line["attempt_start"]["attempt_id"]
        require(HEX.fullmatch(aid), "interrupt_attempt_id")
        name = bid + "." + aid + ".interrupted.json"
    # A formerly current ordinary receipt can be overwritten after WAIT/ERROR.
    # An optional immutable archive is accepted only at the exact original hash.
    try:
        raw = read_pinned(state, "receipts/" + name, digest_expected)
    except (OSError, ValueError):
        raw = read_pinned(state, "receipts_by_sha/" + digest_expected + ".json", digest_expected)
    doc = strict(raw)
    require(doc.get("schema") == "QF_RESEARCH_BLOCK_RUN_V1_RECEIPT"
            and all(doc.get(k) == line.get(k) for k in ("block_id", "spec", "status", "input_fingerprint",
                                                       "attempt_start", "error", "wait_reason")),
            "terminal_receipt_binding")
    return doc


def audit(state, expected, start, end):
    require(stamp(start) < stamp(end), "empty_window")
    raw = read_pinned(state, "blocks.jsonl", expected)
    require(not raw or raw.endswith(b"\n"), "partial_terminal")
    prefix, offset, used = hashlib.sha256(), 0, set()
    blocks, stats, questions = defaultdict(Counter), defaultdict(Counter), defaultdict(set)
    failures, per_spec, missing_by_generator = Counter(), defaultdict(Counter), Counter()
    legacy = confirmed_again = compact_used = compact_checked = partial = 0
    observed_ids = Counter()
    first_stage_by_family = defaultdict(Counter)
    first_stage_unknown = 0
    for index, data in enumerate(raw.splitlines(keepends=True), 1):
        row = strict(data)
        spec, bid, status = row["spec"], row["block_id"], row["status"]
        require(bid == native_hash(spec) and status in {"DONE", "WAIT", "ERROR"}
                and isinstance(spec["generator"], str) and HEX.fullmatch(row["receipt_sha256"]),
                "bad_terminal_line_" + str(index))
        t = stamp(row["finished_utc"])
        att = row.get("attempt_start")
        if att is not None:
            key = att["attempt_id"]
            restored = {k: v for k, v in att.items() if k != "attempt_id"}
            restored["spec"] = spec
            require(key == native_hash(restored) and att["block_id"] == bid
                    and att["log_prefix_bytes"] == offset and att["log_prefix_sha256"] == prefix.hexdigest()
                    and key not in used and stamp(att["started_utc"]) <= t, "attempt_prefix_or_identity")
            used.add(key)
        offset += len(data)
        prefix.update(data)
        if not stamp(start) < t <= stamp(end):
            continue
        gen = spec["generator"]
        group = ":".join(gen.split(":")[:2]) if gen.startswith("grammar:") else gen
        b = blocks[group]
        b["terminal_attempts"] += 1
        b[status] += 1
        b["interrupted"] += row.get("attempt_outcome") == "INTERRUPTED"
        per_spec[group][bid] += 1
        legacy += att is None
        results = None
        receipt = {}
        source_gap = "no_coordinate_table"
        try:
            receipt = get_receipt(state, row)
            results = original_coordinate_rows(receipt)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            source_gap = "missing_or_replaced_original" if isinstance(exc, OSError) else str(exc)
        first = row.get("first_stage_coordinate_appearances")
        first_coverage = (row.get("coordinate_appearances") or {}).get("first_stage_coverage")
        confirmed_again += first is not None or receipt.get("first_stage") is not None or first_coverage is not None
        if first is not None:
            try:
                coverage, totals = terminal_summary(first, gen == "xs_grid")
                require(first_coverage == coverage, "first_stage_coverage_mismatch")
                for fam, counts in totals.items():
                    first_stage_by_family[fam].update(counts)
                first_stage_unknown += coverage != "COMPLETE"
            except (AttributeError, KeyError, ValueError, TypeError):
                first_stage_unknown += 1
        elif first_coverage is not None or receipt.get("first_stage") is not None:
            first_stage_unknown += 1
        summary = row.get("coordinate_appearances")
        try:
            values = materialize_rows(results) if results is not None else None
            if summary is not None:
                coverage, compact = terminal_summary(summary, gen == "xs_grid")
                if values is not None:
                    require(dict(values) == dict(compact) and coverage == "COMPLETE", "summary_receipt_disagreement")
                    compact_checked += 1
                elif coverage in {"COMPLETE","PARTIAL"}:
                    values = compact
                    compact_used += 1
                    if coverage == "PARTIAL":
                        partial += 1
                        missing_by_generator[group] += 1
                        failures["partial_terminal_summary"] += 1
            require(values is not None, source_gap)
        except (AttributeError, OSError, KeyError, ValueError, TypeError) as exc:
            failures[str(exc)] += 1
            missing_by_generator[group] += 1
            continue
        for family, counts in values.items():
            stats[family].update(counts)
        for family, qid, _ in results or []:
            questions[family].add(qid)
            observed_ids[family] += 1
    for group, ids in per_spec.items():
        blocks[group]["unique_block_specs"] = len(ids)
        blocks[group]["repeat_block_attempts"] = sum(ids.values()) - len(ids)
        blocks[group]["terminals_without_coordinate_breakdown"] = missing_by_generator[group]
    for family, qids in questions.items():
        stats[family]["distinct_questions_in_observed_rows"] = len(qids)
        stats[family]["occurrences_with_question_ids"] = observed_ids[family]
        stats[family]["repeat_question_occurrences_in_id_bearing_rows"] = observed_ids[family] - len(qids)
    return dict(status="SCOPED_TERMINAL_JOURNAL", scope="one pinned coarse journal and supplied receipt bytes",
                journal_sha256=expected, window=[start, end], terminal_attempts=sum(sum(c[k] for k in
                ("DONE", "WAIT", "ERROR")) for c in blocks.values()), legacy_terminals_without_attempt_id=legacy,
                block_attempts_by_generator=dict(blocks), terminal_coordinate_records_by_family=dict(stats),
                terminals_without_coordinate_breakdown=sum(failures.values()), coverage_gaps=dict(failures),
                confirmed_or_entered_first_stage=confirmed_again,
                first_stage_coordinate_summary_by_family=dict(first_stage_by_family),
                first_stages_missing_full_coordinate_counts=first_stage_unknown,
                terminal_summaries_used_without_rows=compact_used, terminal_summaries_cross_checked=compact_checked,
                partial_terminal_summaries=partial,
                systemwide_all_trials="UNKNOWN", in_flight_not_in_terminal_journal="UNKNOWN")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("state", type=Path, nargs="?")
    p.add_argument("--sha256")
    p.add_argument("--start")
    p.add_argument("--end")
    args = p.parse_args()
    try:
        require(args.state is not None, "original_snapshot_not_supplied")
        result = audit(args.state, args.sha256, args.start, args.end)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        result = report_unknown(exc)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
