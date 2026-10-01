"""Compare old/new compiler on a single read-only captured input snapshot."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, "/opt/quant-fabric/10_scripts")
base = Path("/opt/quant-fabric/10_scripts/research_opportunity_compiler.py")
candidate = Path(os.environ["QF_TEST_SOURCE"]) / base.name


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


old, new = load("baseline_compiler", base), load("candidate_compiler", candidate)
json_cache, tail_cache, gate_cache = {}, {}, {}
read_json, read_tail, gate = old.read_json, old.read_jsonl_tail, old.worker_capability_gate
historical = old.historical_economic_observations()


def frozen_json(path):
    key = str(path)
    if key not in json_cache:
        json_cache[key] = read_json(path)
    return json_cache[key]


def frozen_tail(path, *args, **kwargs):
    key = (str(path), repr(args), repr(sorted(kwargs.items())))
    if key not in tail_cache:
        tail_cache[key] = read_tail(path, *args, **kwargs)
    return tail_cache[key]


def frozen_gate(alpha):
    key = old.stable_hash(alpha)
    if key not in gate_cache:
        gate_cache[key] = gate(alpha)
    return gate_cache[key]


for module in (old, new):
    module.read_json = frozen_json
    module.read_jsonl_tail = frozen_tail
    module.worker_capability_gate = frozen_gate
    module.historical_economic_observations = lambda: historical
    module.now_iso = lambda: "2026-09-09T00:00:00Z"

# Warm snapshot acquisition equally; measure only repeated compiler work.
old.build_state()
measurements = {}
outputs = {}
for name, module in (("before", old), ("after", new)):
    calls = [0]
    original = module.microstructure_event_counts

    def counted(*args, **kwargs):
        calls[0] += 1
        return original(*args, **kwargs)

    module.microstructure_event_counts = counted
    started = time.perf_counter()
    cpu_started = time.process_time()
    outputs[name] = module.build_state()
    measurements[name] = {
        "wall_seconds": time.perf_counter() - started,
        "cpu_seconds": time.process_time() - cpu_started,
        "event_count_evaluations": calls[0],
        "state_fingerprint": outputs[name]["state_fingerprint"],
    }

equal = outputs["before"] == outputs["after"]
report = {
    "builder_test_not_independent_acceptance": True,
    "complete_projection_equal": equal,
    "measurement_scope": "same frozen inputs; parser and gate IO excluded from both timings",
    "measurements": measurements,
    "status": outputs["after"]["status"],
    "card_count": len(outputs["after"]["cards"]),
    "selected_count": len(outputs["after"]["selected_opportunity_ids"]),
}
print(json.dumps(report, indent=2))
if not equal:
    print("different_top_level_keys", [k for k in outputs["before"]
                                      if outputs["before"][k] != outputs["after"].get(k)])
    raise SystemExit(1)
