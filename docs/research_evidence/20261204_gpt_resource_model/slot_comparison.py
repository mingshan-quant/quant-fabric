"""Reproduce the slot comparison using pinned quant-fabric admission code and published deficit endpoints."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument("source_dir", type=Path, help="Directory containing the frozen throughput.py and supply_core.py")
src = parser.parse_args().source_dir.resolve()
for name, expected in {"throughput.py": "7f56251d4e7518a6351c7013c013ad0411e32a09", "supply_core.py": "d87ee454301d3442884fbf81ba74bc685cf1b452"}.items():
    data = (src / name).read_bytes()
    assert hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == expected
sys.path.insert(0, str(src))
from throughput import decide

MIB = 2**20
GIB = 2**30
PARENT = 2560
group = {"state": "OBSERVED", "cpu_pct": 50, "memory_headroom_bytes": PARENT * MIB,
         "memory_max_bytes": PARENT * MIB}
rows = []
for deficit in (326, 563):
    # Only endpoints and the full-parent reservation are known. Other inputs hold gates open.
    available = PARENT + 4096 - deficit
    sources = dict(cpu={"visible_cores": 14}, container=group, system_cpu_pct=10,
                   system_memory_total_bytes=int(15.58 * GIB),
                   system_memory_available_bytes=available * MIB, os_domain="linux_psutil",
                   system_boot_id="00000000-0000-0000-0000-000000000001")
    sample = dict(resource_sources=sources, cpu_pct=10, cpu_capacity=2,
                  disk_total_bytes=100*GIB, disk_free_bytes=50*GIB,
                  memory_available_fraction=0.50, sample_ended_epoch=1)
    for cpu, mem in ((2,4096), (2,8192), (3,8192), (4,8192), (2,3328), (2,2816)):
        decision = decide(sample, level="满", max_history_children=2,
                          child_resources={"memory_bytes": mem*MIB, "nano_cpus": cpu*10**9},
                          peer_commitments={"state":"BOUND", "active":0, "source_manifest_sha256":"a"*64})
        slots = decision["history_additional_children"]
        assert decision["ok"] and slots == min(2, (available - PARENT) // mem)
        rows.append(dict(observed_deficit_mib=deficit, child_cpu=cpu, child_mib=mem,
                         free_after_full_parent_mib=available-PARENT, one_slot_spare_mib=available-PARENT-mem,
                         two_slot_spare_mib=available-PARENT-2*mem, synthetic_admitted=slots))
print(json.dumps(dict(main="d19c4d11eff2c6fad82e022cd6084dc01be18142", snapshot_source="https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7404243821",
                      scope="16:02 JST endpoints only. CPU, disk, no active child and other healthy fixture values are controls. No live actions or PnL.",
                      rows=rows), indent=2))
