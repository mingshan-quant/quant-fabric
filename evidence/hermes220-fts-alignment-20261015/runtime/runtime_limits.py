"""Read back this new v1 unit's kernel limits; never configure global cgroups."""
import ast
import errno
import hashlib
import os
from pathlib import Path
import resource
import stat
import time

UNIT = "qf-hermes220-fts-recovery-r2-commit-r1.service"
CAPS_PIN = "a368a9259ef7f92381fd2722e047bc79f7d5c56c4d04f8b371b86292dfb063fd"
MEMORY = 1073741824
BPS = 16777216
IO_BUDGET = 8589934592
FILE_LIMIT = 51539607552

def small(path, maximum=65536):
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        raw = os.read(fd, maximum + 1)
        if len(raw) > maximum:
            raise ValueError("bounded_metadata_read_exceeded")
        return raw.decode()
    finally:
        os.close(fd)

def kernel_caps(caps_source, db):
    raw = small(caps_source, 16384).encode()
    if hashlib.sha256(raw).hexdigest() != CAPS_PIN:
        raise ValueError("original_v1_binding_source_hash_mismatch")
    tree = ast.parse(raw)
    names = {"need", "mount_bindings", "open_directory", "fd_identity"}
    selected = [node for node in tree.body if getattr(node, "name", None) in names]
    if len(selected) != len(names):
        raise ValueError("original_v1_binding_definition_missing")
    env = dict(os=os, Path=Path, stat=stat)
    exec(compile(ast.Module(body=selected, type_ignores=[]), "<pinned-v1-bindings>", "exec"), env)
    members = {}
    wanted = {"memory", "cpu", "pids", "blkio"}
    cgroups = small("/proc/self/cgroup")
    for row in cgroups.splitlines():
        hierarchy, controllers, path = row.split(":", 2)
        if hierarchy == "0" and not controllers:
            raise ValueError("reviewed_v1_only_not_forged_v2")
        for controller in set(controllers.split(",")) & wanted:
            if controller in members or not path.endswith("/" + UNIT) or ".." in Path(path).parts:
                raise ValueError("dedicated_owned_v1_leaf_required")
            members[controller] = path
    if set(members) != wanted:
        raise ValueError("owned_memory_CPU_pids_blkio_membership_missing")
    topology = small("/proc/self/mountinfo")
    bindings = env["mount_bindings"](topology, members)
    def read_control(key, name, absent=False):
        if small("/proc/self/cgroup") != cgroups or small("/proc/self/mountinfo") != topology:
            raise ValueError("cgroup_membership_or_topology_changed")
        binding = bindings[key]
        directory = env["open_directory"](binding["path"])
        try:
            env["fd_identity"](directory, binding, True)
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
            except FileNotFoundError as exc:
                if absent and exc.errno == errno.ENOENT:
                    return None
                raise
            try:
                env["fd_identity"](fd, binding)
                data = os.read(fd, 65537)
                if len(data) > 65536:
                    raise ValueError("cgroup_control_too_large")
                return data.decode().strip()
            finally:
                os.close(fd)
        finally:
            os.close(directory)
    memory = int(read_control("memory", "memory.limit_in_bytes"))
    quota = int(read_control("cpu", "cpu.cfs_quota_us"))
    period = int(read_control("cpu", "cpu.cfs_period_us"))
    pids = read_control("pids", "pids.max")
    if not (0 < memory <= MEMORY and 0 < quota <= period // 2 and 0 < int(pids) <= 64):
        raise ValueError("actual_finite_memory_CPU_pids_limits_required")
    memsw = read_control("memory", "memory.memsw.limit_in_bytes", absent=True)
    if memsw is None:
        if read_control("memory", "memory.swappiness") != "0":
            raise ValueError("absent_memsw_own_swappiness0_required")
        swap = "MEMORY_ONLY_NOT_SWAP0_NO_SWAP_CAP"
    else:
        if not memory <= int(memsw) <= MEMORY:
            raise ValueError("own_combined_memory_memsw_limit_1GiB_required")
        swap = "COMBINED_MEMORY_SWAP_1GiB_NOT_SWAP0"
    from block_device import accounting_binding, throttle_caps
    block = accounting_binding(db)
    limits = throttle_caps(block, {
        direction: read_control("blkio", "blkio.throttle." + direction + "_bps_device")
        for direction in ("read", "write")
    }, BPS)
    def recheck():
        actual = kernel_caps(caps_source, db)
        if actual["block_device_binding"] != block:
            raise ValueError("DB_whole_device_binding_changed")
        return actual
    meminfo = dict(line.split(":", 1) for line in small("/proc/meminfo", 8192).splitlines())
    available = int(meminfo["MemAvailable"].split()[0]) * 1024
    if available < 1342177280:
        raise ValueError("fresh_MemAvailable1280MiB_required_not_reservation")
    return {"unit": UNIT, "memory": memory, "cpu_quota": quota, "cpu_period": period,
            "pids": int(pids), "swap_meaning": swap, "DB_device": block["filesystem_device"],
            "block_device_binding": block, "accounting_device": block["accounting_device"],
            "blkio_bps": limits, "hard_disk_quota_claim": False,
            "MemAvailable": available,
            "recheck": recheck}

class Budget:
    def __init__(self, seconds=180.0, production=True):
        self.end = time.monotonic() + seconds
        self.reason = None
        self.production = production
        self.io_start = self.io() if production else {}
    def io(self):
        return {key: int(value) for key, value in
                (line.split(": ", 1) for line in small("/proc/self/io", 4096).splitlines())}
    def check(self):
        if time.monotonic() >= self.end:
            self.reason = "recovery_absolute_deadline"
            raise TimeoutError(self.reason)
        if self.production:
            current = self.io()
            for key in ("read_bytes", "write_bytes", "rchar", "wchar"):
                if current[key] - self.io_start[key] > IO_BUDGET:
                    self.reason = "sampled_process_IO_budget:" + key
                    raise TimeoutError(self.reason)
    def progress(self):
        try:
            self.check()
            return 0
        except TimeoutError:
            return 1

def process_limits():
    for name, value in (("RLIMIT_AS", 2147483648), ("RLIMIT_FSIZE", FILE_LIMIT),
                        ("RLIMIT_NOFILE", 512), ("RLIMIT_CORE", 0), ("RLIMIT_CPU", 120)):
        limit = getattr(resource, name)
        old = resource.getrlimit(limit)
        if old[1] != resource.RLIM_INFINITY:
            value = min(value, old[1])
        resource.setrlimit(limit, (value, value))
