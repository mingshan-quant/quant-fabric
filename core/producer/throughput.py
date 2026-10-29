"""Three bounded throughput presets inside the existing single loop.

No worker, scheduler, authority or parallel execution is created. Unknown
telemetry stays unknown. Higher concurrency requires separate recovery proof.
"""
import math
import os
from pathlib import Path
import time
import supply_core as S

LEVELS = {"低": {"cpu_target_pct": 40, "batch_size": 1},
          "中": {"cpu_target_pct": 70, "batch_size": 2},
          "满": {"cpu_target_pct": 70, "batch_size": 3}}
DEFAULT = "中"


def requested(root):
    value = S.load(Path(root)/"state/throughput_level.json", None)
    if value is None:
        return DEFAULT
    if (type(value) is not dict or set(value) != {"schema_version", "throughput_level"}
            or type(value.get("schema_version")) is not int or value["schema_version"] != 1
            or value.get("throughput_level") not in LEVELS):
        raise ValueError("throughput_level_invalid")
    return value["throughput_level"]


def decide(sample, previous=None, level=DEFAULT):
    if level not in LEVELS:
        raise ValueError("throughput_level_invalid")
    previous = previous or {}
    limits = LEVELS[level]
    cpu, memory, free, total = [sample.get(k) for k in
        ("cpu_pct", "memory_available_fraction", "disk_free_bytes", "disk_total_bytes")]
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (cpu, memory, free, total)):
        return {"ok": False, "reason": "RESOURCE_SOURCE_UNKNOWN", "requested_level": level,
                "effective_level": "低", "safe_concurrency": 1, "batch_size": 1, "safe_samples": 0}
    if not (0 <= cpu <= 100 and 0 <= memory <= 1 and 0 <= free <= total and total > 0):
        raise ValueError("throughput_sample_invalid")
    disk_floor = max(5*1024**3, total*.05)
    pressure = []
    if memory < .25: pressure.append("RAM_HEADROOM_BELOW_25PCT")
    if free < disk_floor: pressure.append("DISK_HEADROOM")
    paging = sample.get("paging_bytes_per_second")
    if type(paging) in (int, float) and math.isfinite(paging) and paging > 32*1024**2:
        pressure.append("PAGING_PRESSURE")
    current, maximum = sample.get("frequency_mhz"), sample.get("frequency_max_mhz")
    if (type(current) in (int, float) and type(maximum) in (int, float)
            and math.isfinite(current) and math.isfinite(maximum) and 0 < current < maximum*.70
            and cpu >= limits["cpu_target_pct"]*.8):
        pressure.append("FREQUENCY_PROXY_REDUCED")
    # Admission never exceeds the requested CPU target. No CPU spike kills an
    # already owned research child; existing memory safety remains in its runner.
    if cpu >= limits["cpu_target_pct"]: pressure.append("CPU_TARGET_BUSY")
    recovering = previous.get("effective_level") == "低" and level != "低"
    cool = memory >= .30 and free >= disk_floor*1.2 and cpu < limits["cpu_target_pct"]-10
    safe = int(previous.get("safe_samples", 0)) + 1 if not pressure and cool else 0
    effective = "低" if pressure or (recovering and safe < 3) else level
    result = dict(sample, ok=not pressure, reason="|".join(pressure) or "RESOURCE_READY",
                  requested_level=level, effective_level=effective, safe_samples=min(safe,3),
                  cpu_target_pct=limits["cpu_target_pct"], batch_size=LEVELS[effective]["batch_size"],
                  safe_concurrency=1, concurrency_note="Single original lock; parallel claim/recovery NOT_ACCEPTED",
                  temperature="UNKNOWN", checked_at=S.now())
    return result


def sample(root):
    import psutil
    started = time.time()
    cpu = psutil.cpu_percent(interval=.5)
    mem, disk = psutil.virtual_memory(), psutil.disk_usage(str(root))
    frequency = psutil.cpu_freq()
    result = {"cpu_pct": cpu, "memory_available_fraction": mem.available/mem.total,
              "disk_free_bytes": disk.free, "disk_total_bytes": disk.total,
              "sample_started_epoch": started, "sample_ended_epoch": time.time(),
              "frequency_mhz": frequency.current if frequency else "UNKNOWN",
              "frequency_max_mhz": frequency.max if frequency and frequency.max > 0 else "UNKNOWN",
              "paging_bytes_per_second": "UNKNOWN", "temperature": "UNKNOWN"}
    return result


def guard(root):
    try:
        prior = S.load(Path(root)/"state/continuation.json", {}).get("guardrails", {})
        return decide(sample(root), prior, requested(root))
    except (OSError, ValueError, ImportError, AttributeError) as exc:
        return {"ok": False, "reason": "RESOURCE_SOURCE_UNKNOWN", "error": type(exc).__name__,
                "requested_level": "UNKNOWN", "effective_level": "低", "batch_size": 1,
                "safe_concurrency": 1, "temperature": "UNKNOWN", "paging_bytes_per_second": "UNKNOWN"}


def child_environment(root, cpu_count=None, concurrency=1):
    level = requested(root)
    observed = S.load(Path(root)/"state/continuation.json", {}).get("guardrails", {})
    if observed.get("requested_level") == level and observed.get("effective_level") == "低":
        level = "低"
    cores = max(1, cpu_count or os.cpu_count() or 1)
    if type(concurrency) is not int or concurrency not in (1, 2, 4):
        raise ValueError("research_concurrency_invalid")
    configured = os.environ.get("QF_TOTAL_RESEARCH_THREADS")
    level_budget = max(1, int(cores*LEVELS[level]["cpu_target_pct"]/100))
    budget = min(int(configured), level_budget) if configured is not None else level_budget
    if not concurrency <= budget <= cores:
        raise ValueError("total_research_thread_budget")
    threads = max(1, budget // concurrency)
    return {k: str(threads) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                    "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS",
                                    "VECLIB_MAXIMUM_THREADS", "ARROW_NUM_THREADS", "POLARS_MAX_THREADS")}

