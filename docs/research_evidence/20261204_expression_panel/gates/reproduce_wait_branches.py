#!/usr/bin/env python3
"""Offline branch reproductions against frozen original function ASTs.
No network, keys, live state, orders, imports of production modules, or mutations
outside temporary local fixture files. Dependency stubs are explicitly marked.
This confirms source branch behavior, not installed or end-to-end behavior.
"""
import argparse
import ast
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import types

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source-root", type=Path, default=BASE / "original",
                    help="Frozen repository checkout; each exercised source must match SOURCE_MANIFEST.json")
arguments = parser.parse_args()
SOURCE = arguments.source_root.resolve()
ROWS = json.loads((BASE / "SOURCE_MANIFEST.json").read_text())["files"]
PINS = {row["path"]: row for row in ROWS}

def original_function(path, function, namespace):
    raw = (SOURCE / path).read_bytes()
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    assert digest == PINS[path]["blob_sha"], (path, "source blob changed")
    module = ast.parse(raw, filename=path)
    node = next(node for node in module.body
                if isinstance(node, ast.FunctionDef) and node.name == function)
    node = ast.Module(body=[node], type_ignores=[])
    exec(compile(node, path, "exec"), namespace)
    return namespace[function]

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else canonical(value)).hexdigest()

# Stub external module identity/engine checks only. The configuration condition
# and its refusal below execute the unmodified native_signer_profile body.
producer = types.ModuleType("producer")
runtime = types.ModuleType("producer.runtime_context_v1")
runtime.engine_metadata = lambda: None
producer.runtime_context_v1 = runtime
refresh = types.ModuleType("refresh_hub_status")
refresh._native_paper_mount = lambda engine: Path("/paper-trials/native_frozen_rounds")
supply = types.ModuleType("supply_core")
sys.modules.update(producer=producer, **{
    "producer.runtime_context_v1": runtime, "refresh_hub_status": refresh,
    "supply_core": supply})
signer_namespace = dict(os=os, Path=Path, re=re, _need=need,
    LOCAL_IMAGE="fixture-engine-old", LOCAL_IMAGE_11="fixture-engine-11",
    LOCAL_ENGINES={"fixture-engine-11"})
check = original_function("producer/node_runtime_v1.py", "native_signer_profile", signer_namespace)
previous_engine = os.environ.get("QF_NATIVE_ENGINE_IMAGE")
os.environ["QF_NATIVE_ENGINE_IMAGE"] = "fixture-engine-11"
with_shadow = dict(development_paper_shadow=True, development_sample_sha256="a"*64,
                   paper_engine="2026.11")
without_shadow = {k:v for k,v in with_shadow.items() if k != "development_paper_shadow"}
try:
    assert check(SOURCE, forward=with_shadow) is runtime
    refusal = None
    try:
        check(SOURCE, forward=without_shadow)
    except ValueError as error:
        refusal = str(error)
    assert refusal == "native_ft11_forward_paper_policy", refusal
finally:
    if previous_engine is None:
        os.environ.pop("QF_NATIVE_ENGINE_IMAGE", None)
    else:
        os.environ["QF_NATIVE_ENGINE_IMAGE"] = previous_engine

# The provider returns no running shadow; the frozen signing preparation leaves
# no arm. publish_frozen's source consumes this None as WAIT_SHADOW.
class FixtureSupply:
    canonical = staticmethod(canonical)
    digest = staticmethod(digest)
    now = staticmethod(lambda: "2026-12-03T18:23:00Z")
    @staticmethod
    def exclusive(path, raw):
        with Path(path).open("xb") as stream:
            stream.write(raw)
prepare = original_function("core/producer/pack_new.py", "_prepare_shadow_signing", dict(
    datetime=datetime, timezone=timezone, timedelta=timedelta, S=FixtureSupply,
    C=types.SimpleNamespace(canonical_bytes=canonical)))
with tempfile.TemporaryDirectory() as folder:
    now = datetime.now(timezone.utc)
    manifest = dict(generated_at=now.isoformat(), expires_at=(now+timedelta(hours=1)).isoformat())
    frozen, arm = prepare(Path(folder)/"shadow.json", manifest, None, lambda raw, pin: None)
    assert frozen == manifest and arm is None

# Run the real throughput.decide function with two synthetic, fully identified
# observations. These are mathematical fixtures, never field RAM measurements.
levels = {"低":{"cpu_target_pct":40,"batch_size":1},
          "中":{"cpu_target_pct":70,"batch_size":2},
          "满":{"cpu_target_pct":100,"batch_size":3}}
decide = original_function("core/producer/throughput.py", "decide", dict(
    DEFAULT="中", LEVELS=levels, math=math, re=re, S=FixtureSupply))
GIB = 1024**3
MIB = 1024**2
def sample(free):
    return dict(cpu_pct=25, memory_available_fraction=free/(24*GIB),
        disk_free_bytes=100*GIB, disk_total_bytes=200*GIB,
        paging_bytes_per_second=0, cpu_capacity=2, sample_ended_epoch=1796322180,
        resource_sources=dict(system_cpu_pct=25, system_boot_id="12345678-1234-1234-1234-123456789abc",
            os_domain="linux_psutil", cpu=dict(visible_cores=8),
            system_memory_available_bytes=free, system_memory_total_bytes=24*GIB,
            container=dict(state="OBSERVED", cpu_pct=50,
                memory_max_bytes=4*GIB, memory_headroom_bytes=3*GIB)))
child = dict(maximum=2, memory_bytes=4*GIB, nano_cpus=1_000_000_000)
base = dict(state="BOUND", active=0, source_manifest_sha256="b"*64)
initial = decide(sample(18*GIB), level="满", max_history_children=2,
                 child_resources=child, peer_commitments=base)
assert initial["safe_concurrency"] == 2 and initial["history_additional_children"] == 2
active = dict(base, active=1, envelope=initial["history_cohort_budget"])
current = decide(sample(11*GIB), level="满", max_history_children=2,
                 child_resources=child, peer_commitments=active)
assert current["ok"] is True
assert current["safe_concurrency"] == 1 and current["history_additional_children"] == 0
parent_working = GIB
active_child_working = 390*MIB
unused_parent = 4*GIB-parent_working
unused_child = 4*GIB-active_child_working
deduplicated_before_new = 11*GIB-unused_parent-unused_child
output = dict(
    scope="FROZEN_SOURCE_FUNCTION_REPRODUCTION_NOT_FIELD_OR_END_TO_END",
    source_commit="9dccc67eb6a1c9c239f5603a0ecebe6059c5237e",
    shadow=dict(existing_three_field_configuration="ACCEPTED",
        no_shadow_two_field_configuration=refusal,
        no_running_shadow_provider="RETURNS_NONE_ARM; publish_frozen maps to WAIT_SHADOW"),
    resource=dict(synthetic=True, initial_slots=initial["safe_concurrency"],
        active=1, observed_vm_available_GiB=11, parent_limit_GiB=4, child_limit_GiB=4,
        actual_decide_additional=current["history_additional_children"],
        actual_decide_reason=current["reason"],
        source_formula="floor((vm_free-parent_full_limit)/child_full_limit)-active",
        illustrative_unused_commitment_remaining_GiB=deduplicated_before_new/GIB,
        note="390MiB is a synthetic fixture here, not a measured safe limit. The alternative arithmetic only demonstrates counted used RAM; additional system reserve, peak, CPU/I/O and business latency are still required."))
print(json.dumps(output, ensure_ascii=False, indent=2))

