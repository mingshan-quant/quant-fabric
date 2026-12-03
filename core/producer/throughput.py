"""Three bounded throughput presets inside the existing single loop.

An original journal writer admits independent historical children. Unknown
telemetry never admits a peer. Each child retains its own output and identity.
"""
import json
import math
import os
import re
from pathlib import Path
import sys
import time
import supply_core as S

LEVELS = {"低": {"cpu_target_pct": 40, "batch_size": 1},
          "中": {"cpu_target_pct": 70, "batch_size": 2},
          "满": {"cpu_target_pct": 100, "batch_size": 3}}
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


def history_policy():
    """Read the cold Host's public projection of the actual finite child limits."""
    raw=os.environ.get('QF_RESEARCH_HISTORY_SLOTS','1')
    if raw.isascii() and raw.isdecimal() and str(int(raw))==raw and int(raw)>0:
        # Old/unbound options permit recovery. No peer can be admitted without
        # the frozen child budget, which can differ from the resident's budget.
        return int(raw), None
    from pack_new import _unique_pairs
    value=json.loads(raw,object_pairs_hook=_unique_pairs)
    if (type(value) is not dict or set(value)!={'maximum','memory_bytes','nano_cpus'}
            or any(type(n) is not int or n<=0 for n in value.values())
            or not 6*1024**2<=value['memory_bytes']<2**63 or value['nano_cpus']>=2**63):
        raise ValueError('throughput_child_limit_invalid')
    return value['maximum'],value


def history_limit():
    return history_policy()[0]


def decide(sample, previous=None, level=DEFAULT, *, max_history_children=1, child_resources=None, peer_commitments=None):
    if type(max_history_children) is not int or max_history_children < 1:
        raise ValueError("throughput_child_limit_invalid")
    if level not in LEVELS:
        raise ValueError("throughput_level_invalid")
    previous = previous or {}
    limits = LEVELS[level]
    cpu, memory, free, total = [sample.get(k) for k in
        ("cpu_pct", "memory_available_fraction", "disk_free_bytes", "disk_total_bytes")]
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (cpu, memory, free, total)):
        return dict(sample, ok=False, reason="RESOURCE_SOURCE_UNKNOWN", requested_level=level,
                    effective_level="低", safe_concurrency=1, batch_size=1, safe_samples=0)
    if not (0 <= cpu <= 100 and 0 <= memory <= 1 and 0 <= free <= total and total > 0):
        raise ValueError("throughput_sample_invalid")
    sources = sample.get("resource_sources", {})
    group = sources.get("container", {})
    vm_cpu = sources.get("system_cpu_pct")
    vm_observed = (type(vm_cpu) in (int, float) and math.isfinite(vm_cpu)
                   and 0 <= vm_cpu <= 100 and isinstance(group,dict)
                   and group.get("state") == "OBSERVED")
    # The historical children are siblings of the resident. A busy coordinator
    # cgroup alone does not consume this percentage of the whole VM.
    admission_cpu = vm_cpu if max_history_children > 1 and child_resources and vm_observed else cpu
    disk_floor = max(5*1024**3, total*.05)
    pressure = []
    if memory < .25: pressure.append("RAM_HEADROOM_BELOW_25PCT")
    if free < disk_floor: pressure.append("DISK_HEADROOM")
    paging = sample.get("paging_bytes_per_second")
    if type(paging) in (int, float) and math.isfinite(paging) and paging > 32*1024**2:
        pressure.append("PAGING_PRESSURE")
    current, maximum = sample.get("frequency_mhz"), sample.get("frequency_max_mhz")
    frequency_load = min(limits["cpu_target_pct"], LEVELS["中"]["cpu_target_pct"])
    if (type(current) in (int, float) and type(maximum) in (int, float)
            and math.isfinite(current) and math.isfinite(maximum) and 0 < current < maximum*.70
            and cpu >= frequency_load*.8):
        pressure.append("FREQUENCY_PROXY_REDUCED")
    # Pressure controls the next admission, never terminates an owned child.
    if level != "满" and admission_cpu >= limits["cpu_target_pct"]:
        pressure.append("CPU_TARGET_BUSY")
    recovering = previous.get("effective_level") == "低" and level != "低"
    cool = (memory >= .30 and free >= disk_floor*1.2
            and (level == "满" or admission_cpu < limits["cpu_target_pct"]-10))
    safe = int(previous.get("safe_samples", 0)) + 1 if not pressure and cool else 0
    effective = "低" if pressure or (recovering and safe < 3) else level
    # The parent and finite children have separate cgroups in one Colima VM.
    # Admit a peer only when its full frozen limit fits the observed VM headroom.
    cpus = sources.get("cpu", {}).get("visible_cores")
    quota = (child_resources or {}).get("nano_cpus",0)/1_000_000_000
    vm_free = sources.get("system_memory_available_bytes")
    per_child = (child_resources or {}).get("memory_bytes")
    capacity = 1
    parent_cpu = sample.get("cpu_capacity")
    parent_load = group.get("cpu_pct") if vm_observed else None
    parent_ram = group.get("memory_headroom_bytes") if vm_observed else None
    if child_resources:
        # VM available already includes reclaimable cache. Reserve the parent's
        # unused finite cgroup budget, measured on this sample, before siblings.
        capacity = 0
        if (vm_observed and type(parent_ram) is int and parent_ram >= 0
                and type(parent_load) in (int,float) and 0 <= parent_load <= 100
                and all(type(v) in (int,float) and math.isfinite(v) and v > 0
                        for v in (cpus,parent_cpu,quota,vm_free,per_child))):
            free_cores = cpus*(1-vm_cpu/100) - parent_cpu*(1-parent_load/100)
            capacity = max(0, min(max_history_children, math.floor(free_cores/quota),
                                  int((vm_free-parent_ram)//per_child)))
            if effective == "低" or pressure or not cool:
                capacity = min(1,capacity)
    result = dict(sample, ok=not pressure, reason="|".join(pressure) or "RESOURCE_READY",
                  requested_level=level, effective_level=effective, safe_samples=min(safe,3),
                  cpu_target_pct=limits["cpu_target_pct"], batch_size=LEVELS[effective]["batch_size"],
                  safe_concurrency=capacity, configured_history_children=max_history_children,
                  temperature="UNKNOWN", checked_at=S.now())
    if child_resources:
        result["history_child_nano_cpus"] = child_resources["nano_cpus"]
    if child_resources and peer_commitments is not None:
        # The original journal freezes one logical cohort budget. It is not a
        # kernel reservation and grants no credit for a prior child's usage.
        active = peer_commitments.get("active", 0)
        result.update(history_active_children=active, history_additional_children=0)
        try:
            identity = dict(boot=sources["system_boot_id"], os_domain=sources["os_domain"],
                parent_cpu=parent_cpu, parent_memory=group["memory_max_bytes"],
                vm_cpu=cpus, vm_memory=sources["system_memory_total_bytes"],
                child_cpu=child_resources["nano_cpus"], child_memory=per_child)
            if (identity["os_domain"] != "linux_psutil"
                    or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", str(identity["boot"]))
                    or any(type(identity[k]) not in (int,float) or not math.isfinite(identity[k])
                           or identity[k] <= 0 for k in identity if k not in ("boot","os_domain"))):
                raise ValueError("history_budget_identity_unknown")
            physical = max(0, min(math.floor((cpus-parent_cpu)/quota),
                int((identity["vm_memory"]-identity["parent_memory"])//per_child)))
            if peer_commitments.get("state") != "BOUND":
                raise ValueError("history_budget_unbound")
            if active:
                envelope = peer_commitments["envelope"]
                body = {k:v for k,v in envelope.items() if k != "sha256"}
                if (set(body) != {"schema","identity","slots","created_at","source_manifest_sha256"}
                        or body["schema"] != "HISTORY_COHORT_BUDGET_V1"
                        or envelope["sha256"] != S.digest(S.canonical(body))
                        or body["identity"] != identity
                        or type(body["slots"]) is not int or body["slots"] < active
                        or body["source_manifest_sha256"] != peer_commitments["source_manifest_sha256"]):
                    raise ValueError("history_budget_identity_changed")
                total_budget = min(body["slots"], max_history_children, physical)
                # Without contemporaneous child working-set evidence, reserve
                # complete RAM commitments. This intentionally conservative
                # bound can count charged RAM twice, but cannot mint stale credit.
                ram_additional = max(0, int((vm_free-identity["parent_memory"])//per_child)-active)
                cpu_additional = max(0, math.floor((cpus*(1-vm_cpu/100)
                    - parent_cpu*(1-parent_load/100))/quota))
                additional = min(max(0,total_budget-active), ram_additional, cpu_additional)
                if effective == "低" or pressure or not cool: additional = 0
            else:
                additional = min(capacity, physical, max(0,
                    int((vm_free-identity["parent_memory"])//per_child)))
                body = dict(schema="HISTORY_COHORT_BUDGET_V1",identity=identity,
                    slots=additional,created_at=sample.get("sample_ended_epoch"),
                    source_manifest_sha256=peer_commitments["source_manifest_sha256"])
                envelope = dict(body,sha256=S.digest(S.canonical(body)))
            result.update(safe_concurrency=active+additional, history_additional_children=additional,
                history_cohort_budget=envelope, history_ram_accounting="FULL_COMMITMENTS_NO_OLD_USAGE_CREDIT")
        except (KeyError,TypeError,ValueError,ZeroDivisionError):
            result.update(ok=False,reason="HISTORY_COHORT_BUDGET_UNKNOWN",safe_concurrency=active)
    return result


def _cgroup():
    """Current unified hierarchy, relative to the process's cgroup namespace."""
    if sys.platform != "linux":
        return None
    rows = Path('/proc/self/cgroup').read_text().splitlines()
    paths = [row[3:] for row in rows if row.startswith('0::')]
    if len(paths) != 1 or not paths[0].startswith('/') or '..' in Path(paths[0]).parts:
        raise ValueError('resource_cgroup_v2_unknown')
    return Path('/sys/fs/cgroup') / paths[0].lstrip('/')


def _cpu_budget(cpu_count=None, *, cgroup=None):
    cores = float(cpu_count or os.cpu_count() or 1)
    sources = {"visible_cores": cores}
    if hasattr(os, 'sched_getaffinity'):
        affinity = len(os.sched_getaffinity(0))
        if affinity <= 0:raise ValueError('resource_cpu_affinity_empty')
        cores = min(cores, affinity)
        sources['affinity_cores'] = affinity  # Kernel includes the effective cpuset.
    if cgroup is not None:
        quota, period = (cgroup/'cpu.max').read_text().split()
        if int(period) <= 0:raise ValueError('resource_cpu_period_invalid')
        sources['cpu_max'] = quota+' '+period
        if quota != 'max':
            capacity = int(quota)/int(period)
            if capacity <= 0:raise ValueError('resource_cpu_quota_invalid')
            cores = min(cores, capacity)
    return cores, sources


def _cpu_usage(cgroup):
    stats = dict(row.split() for row in (cgroup/'cpu.stat').read_text().splitlines())
    value = int(stats['usage_usec'])
    if value < 0:raise ValueError('resource_cpu_usage_invalid')
    return value


def sample(root):
    import psutil
    started = time.time()
    group = _cgroup()
    capacity, cpu_sources = _cpu_budget(cgroup=group)
    tick = time.monotonic()
    used_before = _cpu_usage(group) if group is not None else None
    cpu = vm_cpu = psutil.cpu_percent(interval=.5)
    mem, disk = psutil.virtual_memory(), psutil.disk_usage(str(root))
    fraction = mem.available/mem.total
    container = {"state": "NOT_APPLICABLE"}
    if group is not None:
        used_after = _cpu_usage(group)
        elapsed = time.monotonic()-tick
        if elapsed <= 0 or used_after < used_before:raise ValueError('resource_cpu_sample_changed')
        container_cpu = min(100.0, (used_after-used_before)/1_000_000/elapsed/capacity*100)
        cpu = max(vm_cpu, container_cpu)
        maximum = (group/'memory.max').read_text().strip()
        current = int((group/'memory.current').read_text())
        if current < 0:raise ValueError('resource_memory_current_invalid')
        container = dict(state="OBSERVED", path=str(group), cpu_pct=container_cpu,
                         memory_current_bytes=current, memory_max_bytes=maximum)
        if maximum != 'max':
            maximum = int(maximum)
            if maximum <= 0:raise ValueError('resource_memory_limit_invalid')
            stats = dict(row.split() for row in (group/'memory.stat').read_text().splitlines())
            inactive = int(stats['inactive_file'])
            if inactive < 0:raise ValueError('resource_memory_cache_invalid')
            # Charged file cache is not all an active model's working set.
            working = max(0, current-inactive)
            headroom = max(0, maximum-working)
            fraction = min(fraction, headroom/maximum)
            container.update(memory_max_bytes=maximum, memory_inactive_file_bytes=inactive,
                             memory_working_set_estimate_bytes=working, memory_headroom_bytes=headroom)
    try: frequency = psutil.cpu_freq()
    except (OSError, RuntimeError, NotImplementedError, SystemError): frequency = None
    result = {"cpu_pct": cpu, "memory_available_fraction": fraction,
              "disk_free_bytes": disk.free, "disk_total_bytes": disk.total,
              "sample_started_epoch": started, "sample_ended_epoch": time.time(),
              "sampler_pid": os.getpid(), "cpu_capacity": capacity,
              "resource_sources": {"os_domain": sys.platform+"_psutil",
                  "system_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip() if sys.platform == "linux" else "UNKNOWN", "cpu": cpu_sources,
                  "system_cpu_pct": vm_cpu, "system_memory_available_bytes": mem.available,
                  "system_memory_total_bytes": mem.total, "container": container,
                  "macos_host": "OBSERVED" if sys.platform == 'darwin' else "UNKNOWN",
                  "disk_path": str(Path(root).resolve())},
              "frequency_mhz": frequency.current if frequency else "UNKNOWN",
              "frequency_max_mhz": frequency.max if frequency and frequency.max > 0 else "UNKNOWN",
              "paging_bytes_per_second": "UNKNOWN", "temperature": "UNKNOWN"}
    return result


def guard(root):
    try:
        prior = S.load(Path(root)/"state/continuation.json", {}).get("guardrails", {})
        maximum, child = history_policy()
        observed = sample(root)
        peers = None
        if child is not None:
            from producer import freqai_historical_run as history
            if history._host_mode(): peers = history.cohort_commitments(root)
        return decide(observed, prior, requested(root), max_history_children=maximum,
                      child_resources=child, peer_commitments=peers)
    except (OSError, ValueError, ImportError, AttributeError, KeyError) as exc:
        return {"ok": False, "reason": "RESOURCE_SOURCE_UNKNOWN", "error": type(exc).__name__,
                "requested_level": "UNKNOWN", "effective_level": "低", "batch_size": 1,
                "safe_concurrency": 1, "temperature": "UNKNOWN", "paging_bytes_per_second": "UNKNOWN",
                "sample_ended_epoch": time.time(), "sampler_pid": os.getpid(),
                "resource_sources": {"os_domain": sys.platform+"_psutil", "container": "UNKNOWN"},
                "source_error": str(exc)[:160]}


def child_environment(root, cpu_count=None, *, admission=None, history_container=False):
    """Use this launch's decision, never a persisted/stale low-tier projection."""
    level = requested(root)
    cores, _ = _cpu_budget(cpu_count, cgroup=_cgroup())
    if admission is not None:
        if admission.get('ok') is not True:
            raise BlockingIOError('resource_admission_not_ready')
        if (admission.get('requested_level') != level
                or admission.get('effective_level') not in LEVELS):
            raise ValueError('resource_admission_level_changed')
        level = admission['effective_level']
        capacity = admission.get('cpu_capacity')
        if history_container:
            # _cpu_budget above observes this child. Old admissions did not
            # freeze its limit; use its actual cgroup, never the parent quota.
            frozen = admission.get('history_child_nano_cpus')
            if frozen is not None and (type(frozen) is not int or not 0 < frozen < 2**63):
                raise ValueError('resource_admission_child_cpu_unknown')
            capacity = cores if frozen is None else frozen / 1_000_000_000
        if type(capacity) not in (int, float) or not math.isfinite(capacity) or capacity <= 0:
            raise ValueError('resource_admission_cpu_unknown')
        cores = min(cores, capacity)
    target = cores*LEVELS[level]["cpu_target_pct"]/100
    threads = max(1, math.ceil(target) if level == "满" else int(target))
    return {k: str(threads) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                    "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}


