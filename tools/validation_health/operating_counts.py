"""Offline counts of four operations metrics from pinned, normalized original events."""
import argparse
import hashlib
import json
import math
import re
import statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

PARENT = {"ADOPTED": "PRODUCED", "ROLLED_BACK": "ADOPTED", "CLOSED": "PRODUCED",
          "DECIDED": "EVIDENCE", "TRIGGERED": "RULE", "ELIMINATED": "TRIGGERED"}
METRICS = {"rollback": ("PRODUCED", "ADOPTED", "ROLLED_BACK"),
           "decision_latency": ("EVIDENCE", "DECIDED"),
           "timely_elimination": ("RULE", "TRIGGERED", "ELIMINATED"),
           "unadopted_inventory": ("PRODUCED", "ADOPTED", "CLOSED")}
HEX = re.compile("[a-f0-9]{64}")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def strict(raw):
    def pairs(items):
        obj = dict(items)
        require(len(obj) == len(items), "duplicate_json_key")
        return obj
    def invalid(_):
        raise ValueError("nonfinite_number")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def stamp(value):
    require(isinstance(value, str), "timestamp")
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(t.utcoffset() == timedelta(0), "UTC_required")
    return t


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_pinned(root, name, expected):
    require(isinstance(name, str) and not Path(name).is_absolute(), "relative_file")
    path = (root / name).resolve()
    require(root.resolve() in path.parents, "snapshot_path")
    require(isinstance(expected, str) and HEX.fullmatch(expected), "sha256_required")
    raw = path.read_bytes()
    require(digest(raw) == expected, "source_sha256_mismatch")
    return raw


def report_unknown(reason):
    return {"status": "UNKNOWN", "reason": str(reason)}


def pointer(document, ref):
    require(isinstance(ref, str) and (not ref or ref.startswith("/")), "json_pointer")
    for part in ref.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            require(re.fullmatch("0|[1-9][0-9]*", part), "index_pointer")
            document = document[int(part)]
        else:
            document = document[part]
    return document


def read_stream(root, spec, kind, scope, start, end):
    complete = spec.get("from_origin") is True
    opening = spec.get("opening_state") == "complete_product_version_state" and stamp(spec["opening_at"]) == start
    require(complete != opening and stamp(spec["through"]) >= end, "incomplete_coverage")
    basis = {"from_origin": True} if complete else {"opening_state":spec["opening_state"],"opening_at":spec["opening_at"]}
    predicates = spec["accepted_matches"]
    require(isinstance(predicates, list) and predicates and all(isinstance(p, dict) and p for p in predicates),
            "missing_source_kind_predicates")
    cert = strict(read_pinned(root, spec["coverage_file"], spec["coverage_sha256"]))
    require(cert["scope"] == scope and cert["kind"] == kind and cert["through"] == spec["through"]
            and cert["coverage_basis"] == basis and cert["accepted_matches"] == predicates
            and cert["stream_sha256"] == spec["sha256"] and cert["native_inventory_locator"].strip()
            and cert["native_inventory_sha256"] == digest(read_pinned(root, cert["inventory_file"],
                 cert["native_inventory_sha256"])), "coverage_certificate")
    cache = {}
    raw = read_pinned(root, spec["file"], spec["sha256"])
    rows = {}
    require(len(raw.splitlines()) == cert["exported_rows"], "coverage_row_count")
    for line in raw.splitlines():
        row = strict(line)
        require(row["scope"] == scope and row["kind"] == kind, "event_scope_or_kind")
        for key in ("id", "case", "version", "source_locator"):
            require(isinstance(row[key], str) and row[key].strip(), "event_" + key)
        require(isinstance(row["source_sha256"], str) and HEX.fullmatch(row["source_sha256"]), "source_ref")
        pin = (row["original_file"], row["source_sha256"])
        if pin not in cache:
            cache.clear()
            cache[pin] = strict(read_pinned(root, *pin))
        source = pointer(cache[pin], row["source_locator"])
        fields = {"id", "case", "version", "at"}
        if kind in PARENT:
            fields.add("ref")
        if kind == "RULE":
            fields.add("due_at")
        require(set(row["field_pointers"]) == fields and all(
            pointer(source, row["field_pointers"][f]) == row[f] for f in fields), "original_field_binding")
        require(row["match"] in predicates and all(
            pointer(source, ref) == expected for ref, expected in row["match"].items()), "original_kind_binding")
        at = stamp(row["at"])
        require(at <= stamp(spec["through"]), "event_after_watermark")
        if kind == "RULE":
            require(stamp(row["due_at"]) >= at, "rule_after_due")
        if kind in PARENT:
            require(isinstance(row["ref"], str) and row["ref"], "parent_id")
        if row["id"] in rows:
            require(row == rows[row["id"]], "conflicting_retransmission")
        rows[row["id"]] = row
    return {key: row for key, row in rows.items() if stamp(row["at"]) <= end}


def joined(streams, kinds):
    for kind in kinds:
        if kind not in PARENT:
            continue
        for event in streams[kind].values():
            parent = streams[PARENT[kind]].get(event["ref"])
            require(parent and all(parent[k] == event[k] for k in ("scope", "case", "version"))
                    and stamp(parent["at"]) <= stamp(event["at"]), "orphan_version_or_clock:" + kind)


def groups(rows, key):
    out = defaultdict(list)
    for event in rows.values():
        out[key(event)].append(event)
    return out


def rate(n, d):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None,
            "rate_status": "KNOWN" if d else "UNDEFINED_EMPTY_COHORT"}


def calculate(metric, s, start, end, horizon):
    def cohort(at):
        return start < at <= end
    def unit(e):
        return e["case"], e["version"]
    if metric == "rollback":
        roll = groups(s["ROLLED_BACK"], lambda e: e["ref"])
        mature = censored = backwards = 0
        for event in s["ADOPTED"].values():
            t = stamp(event["at"])
            if not cohort(t):
                continue
            if t + horizon > end:
                censored += 1
                continue
            mature += 1
            backwards += any(stamp(r["at"]) <= t + horizon for r in roll[event["id"]])
        return dict(rate(backwards, mature), immature_adoptions=censored, horizon_seconds=horizon.total_seconds())
    if metric == "decision_latency":
        decisions = groups(s["DECIDED"], unit)
        durations, ages = [], []
        for case, rows in groups(s["EVIDENCE"], unit).items():
            t = min(stamp(e["at"]) for e in rows)
            if not cohort(t):
                continue
            if decisions[case]:
                durations.append((min(stamp(d["at"]) for d in decisions[case]) - t).total_seconds())
            else:
                ages.append((end - t).total_seconds())
        ordered = sorted(durations)
        return dict(completed=len(ordered), pending=len(ages),
                    p50_seconds=statistics.median(ordered) if ordered else None,
                    p90_nearest_rank_seconds=ordered[math.ceil(.9 * len(ordered))-1] if ordered else None,
                    pending_oldest_seconds=max(ages, default=None))
    if metric == "timely_elimination":
        triggers = groups(s["TRIGGERED"], lambda e: e["ref"])
        kills = groups(s["ELIMINATED"], lambda e: e["ref"])
        on_time = late = pending = triggered_after_due = not_triggered = 0
        for rule in s["RULE"].values():
            due = stamp(rule["due_at"])
            if not cohort(due):
                continue
            hits = triggers[rule["id"]]
            if not hits:
                not_triggered += 1
                continue
            if min(stamp(e["at"]) for e in hits) > due:
                triggered_after_due += 1
                continue
            times = [stamp(k["at"]) for e in hits for k in kills[e["id"]]]
            if not times:
                pending += 1
            elif min(times) <= due:
                on_time += 1
            else:
                late += 1
        return dict(rate(on_time, on_time + late + pending), late=late, overdue_open=pending,
                    untriggered=not_triggered, first_trigger_after_due=triggered_after_due)
    produced = {unit(e): e["id"] for e in s["PRODUCED"].values()}
    require(len(produced) == len(s["PRODUCED"]), "duplicate_product_version")
    missing = set(produced.values()) - {e["ref"] for e in s["ADOPTED"].values()}
    closed = missing & {e["ref"] for e in s["CLOSED"].values()}
    return dict(produced_versions=len(produced), ever_adopted=len(produced)-len(missing),
                never_adopted=len(missing), closed_without_adoption=len(closed), pending=len(missing - closed))


def audit(path, expected):
    raw = read_pinned(path.parent, path.name, expected)
    config = strict(raw)
    require(config["schema"] == "qf_offline_operating_counts_v1", "contract_schema")
    scope = config["scope"]
    require(isinstance(scope, str) and scope.strip(), "scope")
    start, end = stamp(config["start_exclusive"]), stamp(config["as_of"])
    require(start < end, "empty_window")
    hours = config["followup_hours"]
    require(type(hours) is int and 0 < hours <= 24 * 3650, "followup_hours")
    streams, gaps = {}, {}
    for kind in sorted({k for kinds in METRICS.values() for k in kinds}):
        try:
            streams[kind] = read_stream(path.parent, config["streams"][kind], kind, scope, start, end)
        except (IndexError, AttributeError, KeyError, TypeError, ValueError, OSError) as exc:
            gaps[kind] = str(exc)
    results = {}
    for metric, kinds in METRICS.items():
        missing = {k: gaps[k] for k in kinds if k in gaps}
        if missing:
            results[metric] = {"status": "UNKNOWN", "source_gaps": missing}
            continue
        try:
            if metric != "unadopted_inventory":
                require(all(config["streams"][k].get("from_origin") is True for k in kinds),
                        "product_opening_does_not_cover_this_cohort")
            joined(streams, kinds)
            results[metric] = {"status": "CONDITIONAL_ON_EXPORT_COVERAGE", **calculate(metric, streams, start, end, timedelta(hours=hours))}
        except (KeyError, TypeError, ValueError) as exc:
            results[metric] = report_unknown(exc)
    return dict(manifest_sha256=expected, scope=scope, start_exclusive=config["start_exclusive"],
                as_of=config["as_of"], coverage_basis="conditional on source custodian mapping and full native inventory", metrics=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, nargs="?")
    parser.add_argument("--sha256")
    args = parser.parse_args()
    try:
        require(args.manifest is not None, "original_snapshot_not_supplied")
        report = audit(args.manifest, args.sha256)
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        report = {"metrics": {m: report_unknown(exc) for m in METRICS}}
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
