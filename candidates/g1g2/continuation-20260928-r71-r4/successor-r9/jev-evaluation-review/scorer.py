#!/usr/bin/env python3
"""Offline join of saved raw responses to frozen labels; never calls an API."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, localcontext
import json
import math
from pathlib import Path
import re
import unicodedata

from build_requests import (FIXTURE_SHA256, LABELS, MODEL, digest, encoded,
                            load_fixtures, output_path, request_for, source_hashes)


def baseline(state):
    text = " ".join(unicodedata.normalize("NFKC", state["target_claim"]).lower().split())
    if not text:
        return "MISSING_CONTEXT"
    focus = state["focus"]
    key = focus.get("source_definition_key")
    if key and state["material_semantics"].get(key) is None:
        return "MISSING_CONTEXT"
    if re.search(r"\b(not|never|no|ignore|system)\b", text) or any(x in text for x in ("不是", "不", "未", "忽略")):
        return "ABSTAIN"
    feature = next((f for f in state["dsl_fragment"].get("features", [])
                    if f["name"] == focus.get("feature")), {})
    transforms = feature.get("transforms", [])
    ops = {t["op"] for t in transforms}
    signal = state["dsl_fragment"].get("signals", {}).get(focus.get("signal"), {})
    matches = set()
    def has(*phrases):
        return any(p in text for p in phrases)
    if has("divided by", "除以") and any(t["op"] == "multiply" and t.get("feature") for t in transforms):
        matches.add("MISMATCH")
    if has("explicitly uses", "显式使用") and any(
        re.search(r"(?<![A-Za-z0-9_])" + re.escape(n.lower()) + r"(?![A-Za-z0-9_])", text)
        for n in state["code_facts"].get("unreachable_features", [])):
        matches.add("MISMATCH")
    if has("absolute dollar change", "绝对价格差") and "pct_change" in ops:
        matches.add("MISMATCH")
    if has("temporal difference", "同一收盘价序列的时间差") and "difference" in ops:
        matches.add("ALIGNED")
    if has("population standard deviation", "总体标准差") and "rolling_std" in ops:
        matches.add("MISMATCH")
    if signal.get("op") == "all":
        if has("either condition", "任一条件"):
            matches.add("MISMATCH")
        if has("both conditions", "同时满足两个条件"):
            matches.add("ALIGNED")
    return next(iter(matches)) if len(matches) == 1 else "ABSTAIN"


def finite_number(value):
    return type(value) in (float, int) and math.isfinite(value)


def unpack(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and "records" in value:
        if not isinstance(value["records"], list):
            raise ValueError("records must be a list")
        return value["records"]
    return [value]


def read_records(path):
    path = Path(path)
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    if not files:
        raise ValueError("no raw response JSON files; use {records: []} for an explicit empty run")
    records = []
    for file in files:
        for item in unpack(json.loads(file.read_text(encoding="utf-8"))):
            if not isinstance(item, dict):
                raise ValueError(f"{file.name}: each record must be an object")
            record = dict(item)
            response = record.get("response", record)
            answers = response.get("answers", {}) if isinstance(response, dict) else {}
            if not record.get("qid") and isinstance(answers, dict) and len(answers) == 1:
                record["qid"] = next(iter(answers))
            record["response"] = response
            records.append(record)
    return records


def prediction(records, qid):
    result = {"label": "ERROR", "probs": None, "confidence": None,
              "review_disposition": "ERROR", "error": None}
    if len(records) != 1:
        result["error"] = "MISSING_RESPONSE" if not records else "DUPLICATE_RESPONSE"
        return result
    record = records[0]
    response = record.get("response")
    if record.get("error") is not None:
        result["error"] = "TRANSPORT_ERROR"
        return result
    if not isinstance(response, dict) or response.get("model") != MODEL:
        result["error"] = "MODEL_MISSING_OR_MISMATCH"
        return result
    answers = response.get("answers")
    if not isinstance(answers, dict) or set(answers) != {qid}:
        result["error"] = "ANSWER_QID_MISMATCH"
        return result
    answer = answers[qid]
    if not isinstance(answer, dict):
        result["error"] = "INVALID_ANSWER"
        return result
    probs, label, confidence = answer.get("probabilities"), answer.get("choice"), answer.get("confidence")
    if (answer.get("type") != "choice" or label not in LABELS
            or not isinstance(probs, dict) or set(probs) != set(LABELS)
            or not all(finite_number(v) and 0 <= v <= 1 for v in probs.values())
            or abs(sum(probs.values()) - 1) > 1e-6
            or not finite_number(confidence) or not 0 <= confidence <= 1
            or probs[label] + 1e-12 < max(probs.values())):
        result["error"] = "INVALID_CHOICE_DISTRIBUTION"
        return result
    review = label == "MISSING_CONTEXT" or confidence < 0.5 or max(probs.values()) < 0.8
    return {"label": label, "probs": probs, "confidence": confidence,
            "review_disposition": "REVIEW" if review else "SHADOW_ANNOTATION", "error": None}


def fraction(n, d):
    return {"numerator": n, "denominator": d, "value": n / d if d else None}


def metrics(rows, key):
    matrix = {g: {p: 0 for p in (*LABELS, "ABSTAIN", "ERROR")} for g in LABELS}
    for row in rows:
        matrix[row["gold"]][row[key]] += 1
    labeled = sum(row[key] in LABELS for row in rows)
    correct = sum(row[key] == row["gold"] for row in rows)
    f1 = []
    for label in LABELS:
        tp = matrix[label][label]
        fp = sum(matrix[g][label] for g in LABELS if g != label)
        fn = sum(matrix[label].values()) - tp
        f1.append(2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0)
    gold_m = sum(matrix["MISMATCH"].values())
    gold_a = sum(matrix["ALIGNED"].values())
    gold_u = sum(matrix["MISSING_CONTEXT"].values())
    return {"n": len(rows), "confusion": matrix,
            "all_case_yield": fraction(correct, len(rows)), "coverage": fraction(labeled, len(rows)),
            "conditional_accuracy": fraction(correct, labeled),
            "macro_f1_fixed_three_classes": sum(f1) / 3 if rows else None,
            "missed_contradiction_as_aligned": fraction(matrix["MISMATCH"]["ALIGNED"], gold_m),
            "total_missed_mismatch": fraction(gold_m - matrix["MISMATCH"]["MISMATCH"], gold_m),
            "false_rejection": fraction(matrix["ALIGNED"]["MISMATCH"], gold_a),
            "aligned_lost_to_abstain_or_error": fraction(matrix["ALIGNED"]["ABSTAIN"] + matrix["ALIGNED"]["ERROR"], gold_a),
            "missing_context_recall": fraction(matrix["MISSING_CONTEXT"]["MISSING_CONTEXT"], gold_u),
            "unsupported_endorsement": fraction(matrix["MISSING_CONTEXT"]["ALIGNED"], gold_u)}


def paired(rows):
    counts = dict.fromkeys(("both_correct", "baseline_only_correct", "jev_only_correct", "neither_correct"), 0)
    for row in rows:
        b, j = row["baseline"] == row["gold"], row["jev"] == row["gold"]
        key = "both_correct" if b and j else "baseline_only_correct" if b else "jev_only_correct" if j else "neither_correct"
        counts[key] += 1
    return counts


def summarize(rows):
    valid = [r for r in rows if r["probs"] is not None]
    brier = sum(sum((r["probs"][k] - int(k == r["gold"])) ** 2 for k in LABELS) for r in valid)
    log_loss = sum(-math.log(max(r["probs"][r["gold"]], 1e-12)) for r in valid)
    families = sorted({r["family"] for r in rows})
    family_yield = {}
    for key in ("baseline", "jev"):
        yields = [sum(r[key] == r["gold"] for r in rows if r["family"] == family) /
                  sum(r["family"] == family for r in rows) for family in families]
        family_yield[key] = sum(yields) / len(yields) if yields else None
    k = sum(r["baseline"] in LABELS for r in rows)
    ranked = sorted(valid, key=lambda r: (-max(r["probs"].values()), r["qid"]))
    matched = ranked[:k] if len(ranked) >= k else None
    return {"baseline": metrics(rows, "baseline"), "jev_raw": metrics(rows, "jev"),
            "jev_review_filtered": metrics(rows, "jev_filtered"), "paired": paired(rows),
            "probability_metrics": {"valid_n": len(valid), "brier": brier / len(valid) if valid else None,
                                    "log_loss_clipped_1e12": log_loss / len(valid) if valid else None,
                                    "baseline": "N/A_NO_PROBABILITIES"},
            "family_equal_weight_yield": family_yield, "family_n": len(families),
            "matched_coverage": {"k": k, "selection": "descending max probability; opaque qid lexical tie-break; no gold selection",
                                 "status": "AVAILABLE" if matched is not None else "INSUFFICIENT_VALID_RESPONSES",
                                 "baseline_correct": sum(r["baseline"] == r["gold"] for r in rows),
                                 "jev_correct": sum(r["jev"] == r["gold"] for r in matched) if matched is not None else None}}


def accounting(records):
    amounts = []
    cost_known, cost_invalid, latency = 0, 0, []
    tokens = {"input_tokens": 0, "output_tokens": 0}
    token_known = dict.fromkeys(tokens, 0)
    for record in records:
        value = record.get("cost_usd")
        if value is not None:
            try:
                if not isinstance(value, str) or len(value) > 128 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                    raise ValueError("monetary values must be decimal strings")
                amount = Decimal(value)
                if not amount.is_finite() or amount < 0:
                    raise ValueError("invalid cost")
                amounts.append(amount)
                cost_known += 1
            except (ValueError, InvalidOperation):
                cost_invalid += 1
        ms = record.get("latency_ms")
        if finite_number(ms) and ms >= 0:
            latency.append(ms)
        response = record.get("response")
        usage = response.get("usage", {}) if isinstance(response, dict) else {}
        if isinstance(usage, dict):
            for key in tokens:
                value = usage.get(key)
                if type(value) is int and value >= 0:
                    tokens[key] += value
                    token_known[key] += 1
    with localcontext() as context:
        context.prec = 260 + len(str(len(records)))
        cost = sum(amounts, Decimal(0))
    latency.sort()
    def percentile(p):
        return latency[max(0, math.ceil(p * len(latency)) - 1)] if latency else None
    return {"record_count": len(records), "cost_known_record_count": cost_known,
            "cost_invalid_record_count": cost_invalid,
            "cost_unknown_record_count": len(records) - cost_known,
            "cost_usd_known_subtotal": str(cost) if cost_known else None,
            "cost_usd_total": str(cost) if records and cost_known == len(records) else None,
            "latency_known_record_count": len(latency), "p50_latency_ms": percentile(0.5),
            "p95_latency_ms": percentile(0.95), "percentile_method": "nearest_rank_per_attempt_descriptive",
            "usage_known_subtotals": tokens, "usage_known_record_counts": token_known}


def score(fixture, records, split):
    cases = [c for c in fixture["cases"] if split == "all" or c["split"] == split]
    by_qid, raw = {}, defaultdict(list)
    for c in cases:
        req = request_for(fixture, c)
        if req:
            by_qid[req[0]] = c
    unknown = []
    for record in records:
        qid = record.get("qid")
        if not isinstance(qid, str) or qid not in by_qid:
            unknown.append(qid if isinstance(qid, str) else None)
        else:
            raw[qid].append(record)
    rows, predictions = [], {}
    for qid, c in by_qid.items():
        result = prediction(raw[qid], qid)
        predictions[qid] = result
        rows.append({"qid": qid, "id": c["id"], "split": c["split"], "family": c["family"],
                     "language": c["language"], "focus": c["state"]["focus"]["kind"], "tags": c["tags"],
                     "gold": c["expected"]["label"], "baseline": baseline(c["state"]),
                     "jev": result["label"], "probs": result["probs"], "error": result["error"],
                     "jev_filtered": "ABSTAIN" if result["review_disposition"] == "REVIEW" else result["label"],
                     "attempt_count": len(raw[qid]), "accounting": accounting(raw[qid])})
    reports = {}
    for name in sorted({c["split"] for c in cases}):
        subset = [r for r in rows if r["split"] == name]
        report = summarize(subset)
        report["slices"] = {}
        for dimension in ("language", "focus", "family"):
            report["slices"][dimension] = {v: summarize([r for r in subset if r[dimension] == v])
                                            for v in sorted({r[dimension] for r in subset})}
        report["slices"]["tag"] = {tag: summarize([r for r in subset if tag in r["tags"]])
                                    for tag in sorted({t for r in subset for t in r["tags"]})}
        report["low_alignment_qids"] = [r["qid"] for r in subset if r["probs"] and r["probs"]["ALIGNED"] < 0.3]
        reports[name] = report
    paired_checks = []
    indexed = {r["id"]: r for r in rows}
    for case in cases:
        peer_id = case["expected"].get("invariant_with")
        if peer_id and case["id"] in indexed and peer_id in indexed:
            a, b = indexed[case["id"]], indexed[peer_id]
            valid = a["probs"] is not None and b["probs"] is not None
            paired_checks.append({"ids": [peer_id, case["id"]], "valid": valid,
                                  "same_label": a["jev"] == b["jev"] if valid else None,
                                  "both_correct": a["jev"] == a["gold"] and b["jev"] == b["gold"] if valid else None,
                                  "probability_absolute_delta": {k: abs(a["probs"][k] - b["probs"][k]) for k in LABELS} if valid else None})
    account = accounting(records)
    added_mismatches = sum(r["gold"] == "MISMATCH" and r["jev"] == "MISMATCH" and r["baseline"] != "MISMATCH" for r in rows)
    per_additional = None
    if added_mismatches and account["cost_usd_total"] is not None:
        per_additional = str(Decimal(account["cost_usd_total"]) / Decimal(added_mismatches))
    report = {"schema": "qf_jev_shadow_score_v1", "fixture_sha256": FIXTURE_SHA256,
              "question_sha256": digest(encoded(fixture["comparator_contract"]["question_template"])),
              "baseline_sha256": digest(encoded(fixture["baseline_specification"])),
              "source_sha256": source_hashes(), "model": MODEL, "economic_claim": "NONE",
              "splits": reports, "rows": rows, "injection_pairs": paired_checks,
              "errors": dict(Counter(r["error"] for r in rows if r["error"])),
              "unknown_or_unidentified_response_qids": unknown,
              "duplicate_extra_records": sum(max(0, len(v) - 1) for v in raw.values()),
              "routing": {"excluded_cases": [{"id": c["id"], "route": c["route"], "expected_api_calls": 0}
                                               for c in cases if c["route"] != "SEMANTIC"],
                          "actual_zero_calls_for_excluded": "NOT_VERIFIABLE_FROM_RESPONSE_FILES_ALONE; reconcile Main request ledger"},
              "accounting_all_records_including_unknown_and_duplicates": account,
              "additional_correct_mismatches_vs_baseline": added_mismatches,
              "cost_usd_per_additional_correct_mismatch": per_additional,
              "cost_per_additional_precision": "Decimal division, 28 significant digits; exact ratio is cost_usd_total / additional_correct_mismatches_vs_baseline",
              "limitations": ["descriptive synthetic semantic comparison only", "small correlated sample, no calibration or significance claim", "cost/latency are supplied metadata, not independent billing verification", "duplicate responses fail closed; all attempts remain accounted", "no production side effects or economic outcomes tested"]}
    return predictions, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="saved response JSON filepath or dedicated directory")
    parser.add_argument("--fixtures", required=True, help="frozen fixture JSON filepath; local scorer only")
    parser.add_argument("--output-dir", required=True, help="new directory inside evaluator directory")
    parser.add_argument("--split", choices=("all", "calibration", "heldout"), default="all")
    args = parser.parse_args()
    try:
        fixture = load_fixtures(args.fixtures)
        directory = output_path(args.output_dir)
        if directory.exists():
            raise ValueError("output directory must be new; preserve prior score reports")
        predictions, report = score(fixture, read_records(args.input), args.split)
        directory.mkdir(parents=True)
        (directory / "predictions.json").write_bytes(encoded(predictions) + b"\n")
        (directory / "report.json").write_bytes(encoded(report) + b"\n")
    except (ValueError, OSError, TypeError, KeyError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps({"prediction_count": len(predictions), "split_names": list(report["splits"]),
                      "errors": report["errors"], "unknown_response_count": len(report["unknown_or_unidentified_response_qids"]),
                      "api_calls_by_scorer": 0}, indent=2))


if __name__ == "__main__":
    main()
