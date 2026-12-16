#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -IB
"""Fixed Hub entry for minimum development-sample registration and receipts."""
from contextlib import contextmanager
import hashlib
from importlib.machinery import PathFinder
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path("/opt/quant-fabric")
CONFIG = Path("09_configs/research_executor_v1/live_development_publisher.json")
RELEASES = Path("06_services/research-executor-v1/releases")
MANIFEST = "SOURCE_MANIFEST.json"
PROFILE = "live-profile.json"
MODULES = ("executor", "producer", "tools")
HEX40 = re.compile("[0-9a-f]{40}")
HEX64 = re.compile("[0-9a-f]{64}")


def need(condition, error):
    if not condition:
        raise ValueError(error)


def _read(path, limit, *, owner):
    def identity(attributes):
        return (attributes.st_dev, attributes.st_ino, attributes.st_mode, attributes.st_uid,
                attributes.st_nlink, attributes.st_size, attributes.st_mtime_ns, attributes.st_ctime_ns)

    for directory in path.parents:
        attributes = directory.lstat()
        need(stat.S_ISDIR(attributes.st_mode) and attributes.st_uid in (0, owner)
             and not attributes.st_mode & 0o022, "publisher_parent")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        attributes = os.fstat(stream.fileno())
        need(stat.S_ISREG(attributes.st_mode) and attributes.st_uid == owner
             and attributes.st_nlink == 1 and not attributes.st_mode & 0o022
             and 0 < attributes.st_size <= limit, "publisher_file")
        raw = stream.read(limit + 1)
        need(len(raw) == attributes.st_size
             and identity(attributes) == identity(os.fstat(stream.fileno())) == identity(path.lstat()),
             "publisher_file_changed")
    return raw


def _json(raw):
    def unique(items):
        result = {}
        for name, value in items:
            need(name not in result, "publisher_json_duplicate")
            result[name] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def _sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def _raise_walk_error(error):
    raise error


def checked_release(root=ROOT, *, owner=0):
    pointer = _json(_read(root / CONFIG, 4096, owner=owner))
    need(type(pointer) is dict and set(pointer) == {"release", "manifest_sha256"}
         and isinstance(pointer["release"], str)
         and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", pointer["release"])
         and isinstance(pointer["manifest_sha256"], str) and HEX64.fullmatch(pointer["manifest_sha256"]),
         "publisher_pointer")
    release = root / RELEASES / pointer["release"]
    raw = _read(release / MANIFEST, 50000, owner=owner)
    need(_sha256(raw) == pointer["manifest_sha256"], "publisher_manifest_pin")
    manifest = _json(raw)
    need(type(manifest) is dict and manifest.get("runtime_financial_profile_separate") is True,
         "publisher_manifest")
    members = manifest.get("files")
    components = manifest.get("component_sources")
    financial = manifest.get("source_commit")
    execution = manifest.get("execution_source_commit")
    required = {PROFILE, "executor/__init__.py", "executor/live_ctl.py", "executor/freqtrade_consumer.py",
                "executor/live_first_entry_v1.py", "executor/engineering_source_v1.py",
                "producer/__init__.py", "tools/build_input_support.py"}
    need(type(members) is dict and required <= members.keys()
         and type(components) is dict and set(components) == members.keys() - {PROFILE}
         and isinstance(financial, str) and HEX40.fullmatch(financial)
         and isinstance(execution, str) and HEX40.fullmatch(execution)
         and all(value == execution for value in components.values()), "publisher_sources")
    allowed_dirs = {Path(name).parent for name in members}
    allowed_dirs |= {parent for directory in allowed_dirs for parent in directory.parents}
    for name, expected in members.items():
        path = Path(name)
        need(path.parts and path.as_posix() == name and ".." not in path.parts
             and (name == PROFILE or path.parts[0] in MODULES)
             and isinstance(expected, str) and HEX64.fullmatch(expected), "publisher_member")
        need(_sha256(_read(release / path, 1_048_576, owner=owner)) == expected, "publisher_member_pin")
    for directory, folders, files in os.walk(release, onerror=_raise_walk_error):
        directory = Path(directory)
        need(all((directory / name).relative_to(release) in allowed_dirs
                 and not (directory / name).is_symlink() for name in folders)
             and all((directory / name).relative_to(release).as_posix() in members.keys() | {MANIFEST}
                     for name in files), "publisher_unlisted_file")
    profile = _json(_read(release / PROFILE, 16384, owner=owner))
    need(type(profile) is dict and profile.get("source_commit") == financial, "publisher_financial_profile")
    return release, pointer["manifest_sha256"], financial, execution


@contextmanager
def _controller(root, selected):
    release, _, financial, _ = selected
    need(all(name not in sys.modules for name in MODULES), "publisher_preloaded_module")
    sys.path.insert(0, str(release))
    try:
        for name in MODULES:
            spec = PathFinder.find_spec(name)
            paths = () if spec is None else (spec.submodule_search_locations or ())
            need(tuple(paths) == (str(release / name),), "publisher_import_path")
        from executor import live_ctl
        need(Path(live_ctl.__file__) == release / "executor/live_ctl.py", "publisher_import_path")

        class DevelopmentController(live_ctl.Controller):
            def deployment(self):
                # This second read occurs under Controller's existing selection lock.
                need(checked_release(root) == selected, "publisher_selection_changed")
                return {"release_root": str(release), "source_commit": financial}

        yield DevelopmentController(root=root), live_ctl.DEVELOPMENT
    finally:
        sys.path.remove(str(release))


def run(arguments, *, root=ROOT):
    need(arguments, "publisher_arguments")
    action, *pins = arguments
    need((action, len(pins)) in (("check", 0), ("register", 1), ("receipt", 2))
         and all(HEX64.fullmatch(pin) for pin in pins), "publisher_arguments")
    selected = checked_release(root)
    _, manifest_pin, financial, execution = selected
    if action == "check":
        return {"state": "PUBLISHER_VERIFIED", "manifest_sha256": manifest_pin,
                "financial_source": financial, "publisher_source": execution}
    with _controller(root, selected) as (controller, kind):
        if action == "register":
            return controller.register_holdout(execution, pins[0], kind=kind)
        return controller.holdout_receipt(execution, *pins, kind=kind)


def main():
    try:
        need(os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
             "publisher_root_isolation")
        result = run(sys.argv[1:])
    except Exception as error:
        detail = str(error)
        code = detail if isinstance(error, ValueError) and re.fullmatch("[a-z0-9_]+", detail) else type(error).__name__
        print(json.dumps({"state": "UNKNOWN_OR_BLOCKED", "error": code}))
        raise SystemExit(1) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
