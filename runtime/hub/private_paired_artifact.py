"""Pinned private paired input shared by HTTP and Hub validation.

The controlled publisher owns this declaration, not the caller. This proves
file custody and receiver binding, not data quality or economic acceptance.
"""
import hashlib
import json
import os
import re
import stat

MAX_INPUT = 8 * 1024 * 1024
HASH = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.json")
PRIVATE_PATH = re.compile(r"/api/research-artifact/private/([0-9a-f]{64})/(qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.json)")
PINS = set("bundle_sha256 spec_sha256 schedule_sha256 cost_spec_sha256 research_id semantic_sha256 lineage_sha256 consumer_node".split())


class PrivateArtifactError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise PrivateArtifactError(code)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "manifest_duplicate_key")
        result[key] = value
    return result


def read_regular(directory, name, limit):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if limit is None:
            limit = info.st_size
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                0 < info.st_size <= limit, "private_file_shape")
        raw = handle.read(limit + 1)
        require(len(raw) == info.st_size and len(raw) <= limit, "private_file_size")
        return raw


def read_public(root, filename, limit=None):
    """Flat legacy files retain their size semantics, not link-based aliases."""
    require(isinstance(filename, str) and re.fullmatch(
        r"qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.(?:zip|json)", filename),
        "public_filename")
    directory = None
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        return read_regular(directory, filename, limit)
    except (OSError, ValueError):
        raise PrivateArtifactError("public_artifact_unavailable") from None
    finally:
        if directory is not None:
            os.close(directory)


def read_private(root, revision, filename, consumer_node, expected=None):
    """No glob/latest/fallback; revision pins exact manifest bytes."""
    require(isinstance(revision, str) and HASH.fullmatch(revision), "private_revision")
    require(isinstance(filename, str) and NAME.fullmatch(filename), "private_filename")
    descriptors = []
    try:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        descriptors.append(os.open(root, flags))
        for part in ("private", revision):
            descriptors.append(os.open(part, flags, dir_fd=descriptors[-1]))
        directory = descriptors[-1]
        manifest_raw = read_regular(directory, "manifest.json", 16384)
        require(hashlib.sha256(manifest_raw).hexdigest() == revision, "manifest_hash")
        manifest = json.loads(manifest_raw, object_pairs_hook=unique_object)
        require(type(manifest) is dict and set(manifest) ==
                {"schema", "artifact_type", "filename", "sha256", "bytes", "pins"}, "manifest_schema")
        require(manifest["schema"] == "qf_private_paired_artifact_v1" and
                manifest["artifact_type"] == "research_paired_calibration_input" and
                manifest["filename"] == filename, "manifest_scope")
        pins = manifest["pins"]
        require(type(pins) is dict and set(pins) == PINS, "manifest_pins")
        for key, value in pins.items():
            require(type(value) is str and 0 < len(value) <= 256, "manifest_pin_type")
            if key.endswith("sha256"):
                require(HASH.fullmatch(value), "manifest_pin_hash")
        require(type(manifest["sha256"]) is str and HASH.fullmatch(manifest["sha256"]) and
                pins["bundle_sha256"] == manifest["sha256"], "manifest_bundle_hash")
        require(type(manifest["bytes"]) is int and 0 < manifest["bytes"] <= MAX_INPUT,
                "manifest_byte_limit")
        require(pins["consumer_node"] == consumer_node, "private_receiver")
        if expected is not None:
            require(all(manifest[key] == expected.get(key) for key in ("sha256", "bytes", "pins")),
                    "private_task_binding")
        raw = read_regular(directory, filename, MAX_INPUT)
        require(len(raw) == manifest["bytes"] and hashlib.sha256(raw).hexdigest() == manifest["sha256"],
                "private_artifact_hash_or_size")
        return raw
    except PrivateArtifactError:
        raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        raise PrivateArtifactError("private_artifact_unavailable") from None
    finally:
        for fd in reversed(descriptors):
            os.close(fd)
