"""Bind a filesystem partition to its whole block device, without reading disk data."""
import hashlib
import os
from pathlib import Path
import re
import stat

def need(ok, message):
    if not ok:
        raise ValueError(message)

def devtext(value):
    return str(os.major(value)) + ":" + str(os.minor(value))

def device_number(raw):
    need(re.fullmatch(r"[0-9]+:[0-9]+", raw) is not None, "plain_kernel_major_minor_required")
    major, minor = map(int, raw.split(":"))
    need(major > 0 and minor >= 0, "positive_block_major_required")
    return str(major) + ":" + str(minor)

def mount_rows(raw):
    rows = []
    ids = set()
    for line in raw.splitlines():
        left, right = line.split(" - ", 1)
        fields, post = left.split(), right.split()
        need(len(fields) >= 6 and len(post) >= 3, "complete_mountinfo_required")
        ident = int(fields[0])
        need(ident not in ids, "duplicate_mount_id")
        ids.add(ident)
        need("\\" not in fields[4] and fields[4].startswith("/"), "plain_mountpoint_required")
        rows.append(dict(id=ident, device=fields[2], root=fields[3],
                         path=Path(fields[4]), fstype=post[0], source=post[1]))
    return rows

def covering_mount(rows, path):
    matches = [row for row in rows if path == row["path"] or row["path"] in path.parents]
    need(bool(matches), "filesystem_mount_binding_missing")
    longest = max(len(row["path"].parts) for row in matches)
    matches = [row for row in matches if len(row["path"].parts) == longest]
    need(len(matches) == 1, "ambiguous_covering_mount")
    return matches[0]

def fd_evidence(item, fdinfo, expected_mount, directory=False, block=False, symlink=False):
    ids = [int(line.split(":", 1)[1]) for line in fdinfo.splitlines() if line.startswith("mnt_id:")]
    need(ids == [expected_mount["id"]], "opened_FD_wrong_or_missing_mount_id")
    need(devtext(item.st_dev) == expected_mount["device"], "opened_FD_wrong_mount_device")
    kind = stat.S_ISLNK(item.st_mode) if symlink else stat.S_ISBLK(item.st_mode) if block else (
        stat.S_ISDIR(item.st_mode) if directory else stat.S_ISREG(item.st_mode))
    need(item.st_uid == 0 and kind, "kernel_root_owned_correct_FD_type_required")
    return [item.st_dev, item.st_ino, ids[0]]

class KernelReader:
    def __init__(self):
        self.topology = self.small("/proc/self/mountinfo", 65536)
        self.rows = mount_rows(self.topology)
        matches = [row for row in self.rows if row["path"] == Path("/sys")]
        need(len(matches) == 1 and matches[0]["fstype"] == "sysfs" and matches[0]["root"] == "/",
             "single_real_sysfs_root_mount_required")
        self.sysfs = matches[0]
        self.fingerprints = {}
    def small(self, path, bound):
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            raw = os.read(fd, bound + 1)
            need(len(raw) <= bound, "bounded_kernel_metadata_required")
            return raw.decode()
        finally:
            os.close(fd)
    def directory(self, path):
        need(path.is_absolute() and ".." not in path.parts, "plain_absolute_kernel_path_required")
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in path.parts[1:]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            return fd
        except BaseException:
            os.close(fd)
            raise
    def evidence(self, fd, path, directory=False, block=False, symlink=False):
        mount = covering_mount(self.rows, path)
        if not block:
            need(mount == self.sysfs, "shadowed_or_non_sysfs_metadata_refused")
        evidence = fd_evidence(os.fstat(fd), self.small("/proc/self/fdinfo/" + str(fd), 4096),
                               mount, directory, block, symlink)
        old = self.fingerprints.setdefault("fd:" + str(path), evidence)
        need(old == evidence, "kernel_metadata_inode_changed")
        return evidence
    def control(self, directory, name, absent=False):
        parent = self.directory(directory)
        try:
            self.evidence(parent, directory, directory=True)
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            except FileNotFoundError as exc:
                if absent and exc.errno == 2:
                    self.fingerprints[str(directory / name)] = "ABSENT"
                    return None
                raise
            try:
                self.evidence(fd, directory / name)
                raw = os.read(fd, 129)
                need(len(raw) <= 128, "small_sysfs_attribute_required")
                return raw.decode().strip()
            finally:
                os.close(fd)
        finally:
            os.close(parent)
    def target(self, device):
        directory = Path("/sys/dev/block")
        parent = self.directory(directory)
        try:
            self.evidence(parent, directory, directory=True)
            before = os.stat(device, dir_fd=parent, follow_symlinks=False)
            need(stat.S_ISLNK(before.st_mode) and before.st_uid == 0 and
                 devtext(before.st_dev) == self.sysfs["device"], "kernel_device_symlink_required")
            need(hasattr(os, "O_PATH"), "Linux_metadata_only_O_PATH_required")
            link_fd = os.open(device, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
            try:
                self.evidence(link_fd, directory / device, symlink=True)
            finally:
                os.close(link_fd)
            target = os.readlink(device, dir_fd=parent)
            after = os.stat(device, dir_fd=parent, follow_symlinks=False)
            need((before.st_dev, before.st_ino, before.st_mtime_ns) ==
                 (after.st_dev, after.st_ino, after.st_mtime_ns), "kernel_device_symlink_changed")
            resolved = Path(os.path.normpath(str(directory / target)))
            need(Path("/sys/devices") in resolved.parents, "device_symlink_outside_sysfs_devices")
            old = self.fingerprints.setdefault("link:" + str(directory / device),
                                               [before.st_dev, before.st_ino, target])
            need(old == [before.st_dev, before.st_ino, target], "device_symlink_identity_changed")
            return resolved
        finally:
            os.close(parent)
    def no_slaves(self, disk):
        path = disk / "slaves"
        fd = self.directory(path)
        try:
            self.evidence(fd, path, directory=True)
            with os.scandir(fd) as entries:
                need(next(entries, None) is None, "stacked_DM_MD_slave_mapping_not_reviewed")
        finally:
            os.close(fd)
    def block_node(self, path, expected):
        need(path.parent == Path("/dev") and re.fullmatch(r"[A-Za-z0-9_.-]+", path.name),
             "direct_plain_dev_block_node_required")
        need(hasattr(os, "O_PATH"), "Linux_metadata_only_O_PATH_required")
        parent = self.directory(path.parent)
        try:
            fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
            try:
                self.evidence(fd, path, block=True)
                item = os.fstat(fd)
                need(devtext(item.st_rdev) == expected, "block_node_rdev_mismatch")
                after = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                need((after.st_dev, after.st_ino, after.st_rdev, after.st_mode) ==
                     (item.st_dev, item.st_ino, item.st_rdev, item.st_mode),
                     "block_node_identity_changed")
            finally:
                os.close(fd)
        finally:
            os.close(parent)
    def finish(self):
        need(self.small("/proc/self/mountinfo", 65536) == self.topology, "mount_topology_changed")
        return {"sysfs_mount_id": self.sysfs["id"], "sysfs_device": self.sysfs["device"],
                "mountinfo_sha256": hashlib.sha256(self.topology.encode()).hexdigest(),
                "metadata_FD_identities": dict(self.fingerprints)}

def resolve_accounting(filesystem_device, mount, reader):
    filesystem_device = device_number(filesystem_device)
    need(mount["device"] == filesystem_device and mount["fstype"] == "ext4" and mount["root"] == "/",
         "reviewed_local_ext4_filesystem_device_required")
    leaf = reader.target(filesystem_device)
    need(device_number(reader.control(leaf, "dev")) == filesystem_device, "sysfs_leaf_dev_mismatch")
    partition = reader.control(leaf, "partition", absent=True)
    if partition is None:
        disk = leaf
        mode = "WHOLE_DEVICE_FILESYSTEM"
    else:
        need(re.fullmatch(r"[1-9][0-9]*", partition) is not None, "positive_partition_number_required")
        disk = leaf.parent
        need(disk.parent.name == "block", "direct_partition_whole_parent_required")
        need(reader.control(disk, "partition", absent=True) is None, "parent_is_still_partition")
        mode = "PARTITION_TO_WHOLE_DEVICE"
    whole = device_number(reader.control(disk, "dev"))
    need((partition is None) == (whole == filesystem_device), "partition_parent_device_mismatch")
    need(reader.target(whole) == disk, "whole_device_symlink_not_same_parent")
    reader.no_slaves(disk)
    source = Path(mount["source"])
    need(source == Path("/dev") / leaf.name, "rootfs_source_not_bound_to_sysfs_leaf")
    whole_node = Path("/dev") / disk.name
    reader.block_node(source, filesystem_device)
    reader.block_node(whole_node, whole)
    need(reader.target(filesystem_device) == leaf and reader.target(whole) == disk,
         "device_symlink_retargeted")
    need(device_number(reader.control(leaf, "dev")) == filesystem_device and
         device_number(reader.control(disk, "dev")) == whole, "device_numbers_changed")
    need(reader.control(leaf, "partition", absent=True) == partition,
         "partition_attribute_changed")
    if partition is not None:
        need(reader.control(disk, "partition", absent=True) is None, "parent_partition_attribute_changed")
    evidence = reader.finish()
    return {"filesystem_device": filesystem_device, "accounting_device": whole,
            "filesystem_block_node": str(source), "accounting_block_node": str(whole_node),
            "partition_number": partition, "mapping": mode, "leaf_sysfs": str(leaf),
            "whole_sysfs": str(disk), "kernel_metadata": evidence,
            "throttle_behavior_proven": False}

def accounting_binding(db):
    before = Path(db).lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "plain_DB_metadata_required")
    reader = KernelReader()
    mount = covering_mount(reader.rows, Path(db))
    result = resolve_accounting(devtext(before.st_dev), mount, reader)
    after = Path(db).lstat()
    need((before.st_dev, before.st_ino) == (after.st_dev, after.st_ino), "DB_device_inode_changed")
    result["DB_identity"] = [before.st_dev, before.st_ino]
    return result

def throttle_caps(binding, raw, maximum):
    need(set(raw) == {"read", "write"}, "both_own_throttle_controls_required")
    result = {}
    for direction, text in raw.items():
        parsed = {}
        for line in text.splitlines():
            fields = line.split()
            need(len(fields) == 2, "complete_blkio_throttle_row_required")
            device = device_number(fields[0])
            need(device not in parsed, "duplicate_blkio_device_row")
            need(re.fullmatch(r"[0-9]+", fields[1]) is not None, "integer_blkio_rate_required")
            parsed[device] = int(fields[1])
        whole = binding["accounting_device"]
        need(whole in parsed and 0 < parsed[whole] <= maximum,
             "actual_own_whole_device_blkio_" + direction + "_cap_required")
        result[direction] = parsed[whole]
    return result
