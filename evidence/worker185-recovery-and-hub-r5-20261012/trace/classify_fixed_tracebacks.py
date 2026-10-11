"""Render finite public-source traceback candidates. Executes no project code."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
TRANSPORT = HERE.parent.parent
BOUND = TRANSPORT / "bound-r1/caller-static/actual-bound-r1"
WORK = next(p for p in TRANSPORT.parents if p.name == "r10-r2-business-continuation-20261010")
HUB = "/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release185-v7/main-transport"
COMMON_HUB = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker163-candidate/maintenance010_common.py"
EXPECTED_BYTES = 1532
EXPECTED_SHA = "c2dbf473c56e25bc2cfd1c657e7c5958b84d59f70f903e59e9462ce95d7c2921"
SOURCES = {
    "caller": (BOUND / "preflight185_once.py", HUB + "/preflight185_once.py", "23eaafad4c55fca13b9457ef15eedb0e0de23d31b3d2c6f415cc1d91658ed165"),
    "once": (BOUND / "reuse/d_once.py", HUB + "/reuse/d_once.py", "dcc1e81f6500a32ad2b326bc702b2e9f7193639383590693bd233dc3d3482997"),
    "common": (WORK.parent / "factory-governance-sop219-20261009/worker163-candidate/maintenance010_common.py", COMMON_HUB, "4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb"),
}

def render_candidates():
    material = {}
    for key, (local, remote, pin) in SOURCES.items():
        raw = local.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == pin
        material[key] = raw.decode().splitlines(True), ast.parse(raw)

    def frame(key, line, function, call, debug):
        lines, tree = material[key]
        if call is None:
            node = next(n for n in ast.walk(tree) if isinstance(n, ast.Raise) and n.lineno == line)
        else:
            node = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and
                        n.lineno == line and ast.unparse(n.func) == call)
        return traceback.FrameSummary(SOURCES[key][1], line, function,
            line=lines[line - 1], lookup_line=False,
            end_lineno=node.end_lineno if debug else None,
            colno=node.col_offset if debug else None, end_colno=node.end_col_offset if debug else None)

    entry = [("caller", 159, "<module>", "main")]
    invoke = entry + [("caller", 154, "main", "original.invoke")]
    snapshot = invoke + [("once", 227, "invoke", "snapshot"),
                         ("caller", 105, "guarded_snapshot", "snapshot")]
    need = [("once", 45, "need", None)]
    cases = []
    for name, line in (("sampling_changed", 142), ("durable_not_fresh", 131),
                       ("original_pool_refuses", 140), ("published_manifest_drift", 117),
                       ("startup_owner", 120), ("durable_not_converged_idle", 126)):
        cases.append((name, snapshot + [("once", line, "snapshot", "need")] + need, "ValueError: " + name))
    for name, line in (("worker_not_fresh", 95), ("worker169_identity", 96),
                       ("worker_manifest_identity", 99), ("fixed_generation_required", 100),
                       ("canonical_worker_required", 102), ("worker_busy_no_intent", 103)):
        cases.append((name, snapshot + [("once", 119, "snapshot", "fresh"),
                     ("once", line, "fresh", "need")] + need, "ValueError: " + name))
    cases.append(("flock_EAGAIN", entry + [("caller", 153, "main", "fcntl.flock")],
                  "BlockingIOError: [Errno 11] Resource temporarily unavailable"))
    for message in ("unable to open database file", "database is locked", "no such table: commits", "interrupted"):
        cases.append(("ceiling_" + message.replace(" ", "_"), invoke + [("once", 230, "invoke", "common.ceiling"),
                     ("common", 70, "ceiling", "db.execute")], "sqlite3.OperationalError: " + message))
    cases.append(("database_CANTOPEN", invoke + [("once", 228, "invoke", "common.database"),
                 ("common", 62, "database", "sqlite3.connect")], "sqlite3.OperationalError: unable to open database file"))
    cases.append(("task_history_page_budget_exhausted", invoke + [("once", 231, "invoke", "existing_task"),
                 ("once", 209, "existing_task", None)], "ValueError: task_history_page_budget_exhausted"))
    cases.append(("task_history_index_contract", invoke + [("once", 231, "invoke", "existing_task"),
                 ("once", 176, "existing_task", "need")] + need, "ValueError: task_history_index_contract"))
    results = []
    for name, frames, error in cases:
        for debug in (True, False):
            summaries = [frame(*row, debug) for row in frames]
            raw = ("Traceback (most recent call last):\n" +
                   "".join(traceback.StackSummary.from_list(summaries).format()) + error + "\n").encode()
            digest = hashlib.sha256(raw).hexdigest()
            match = len(raw) == EXPECTED_BYTES and digest == EXPECTED_SHA
            results.append({"public_candidate": name, "debug_ranges": debug,
                "bytes": len(raw), "sha256": digest, "exact_match": match})
            if match:
                path = HERE / ("MATCHED_PUBLIC_TRACE_" + sys.version.split()[0] + ".txt")
                if path.exists():
                    assert path.read_bytes() == raw
                else:
                    with path.open("xb") as file:
                        file.write(raw)
    return {"schema": "finite_public_traceback_comparison_v1", "renderer_python": sys.version,
            "renderer_executable": sys.executable, "target_python_major_minor": "3.11 (Main supplied)",
            "target_exact_micro_and_debug_flags_verified": False,
            "project_code_executed": False, "production_or_database_calls": 0,
            "expected_bytes": EXPECTED_BYTES, "expected_sha256": EXPECTED_SHA,
            "exact_matches": [r for r in results if r["exact_match"]], "candidates": results,
            "no_match_does_not_exclude_candidate_on_other_formatter": True}

def classify_fingerprint(info, report):
    """Only exact full-stream public traceback fingerprints yield a fixed label."""
    if (type(info.get("observed_bytes")) is not int or
            not isinstance(info.get("observed_sha256"), str)):
        return {"classification": "UNCLASSIFIED_REDACTED", "retry_authorized": False}
    matches = [row for row in report["candidates"] if
               row["bytes"] == info["observed_bytes"] and row["sha256"] == info["observed_sha256"]]
    labels = {row["public_candidate"] for row in matches}
    if len(labels) != 1:
        return {"classification": "UNCLASSIFIED_REDACTED", "retry_authorized": False}
    code = next(iter(labels))
    if code == "flock_EAGAIN":
        stage = "FLOCK"
    elif code == "database_CANTOPEN":
        stage = "DATABASE_OPEN"
    elif code.startswith("ceiling_"):
        stage = "CANONICAL_CEILING"
    elif code.startswith("task_history_"):
        stage = "EXISTING_TASK"
    else:
        stage = "SNAPSHOT"
    return {"classification": "EXACT_PUBLIC_TRACEBACK_FINGERPRINT_MATCH",
            "fixed_candidate": code, "stage": stage, "pre_intent": True,
            "raw_dynamic_stderr_recovered": False, "retry_authorized": False,
            "source_pins": {key: value[2] for key, value in SOURCES.items()}}

if __name__ == "__main__":
    report = render_candidates()
    report["historical_classification"] = classify_fingerprint(
        {"observed_bytes": EXPECTED_BYTES, "observed_sha256": EXPECTED_SHA}, report)
    index = 1
    while (HERE / f"RESULTS_{index:02d}.json").exists():
        index += 1
    with (HERE / f"RESULTS_{index:02d}.json").open("x") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    print(json.dumps(report, indent=2))
