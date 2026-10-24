"""Build fixed nonsecret engineering artifacts from an exact committed tree.

No server, signing key, installation or runtime pointer mutation. The Main
release controller separately verifies CI and supplies the compatibility facts.
"""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile
import hashlib
from pathlib import PurePosixPath

CLIENT_FILES = ("producer/__init__.py", "producer/contract_v1.py",
    "producer/pairing_client_v1.py", "producer/engineering_inventory_v1.py",
    "producer/engineering_client_v1.py", "producer/market_compatibility_v1.py",
    "producer/ENGINEERING_HANDOFF.md", "producer/engineering_inventory_spec.example.json")

FEEDBACK_STATE_COMPONENT_ARTIFACT = "feedback_state_component_v1.zip"
HISTORY_RUNTIME_COMPONENT_ARTIFACT = "history_runtime_component_v1.zip"


def raw_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def producer_core(repo, commit):
    """Fixed runtime paths and explicitly reviewed helpers; no state or key."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    if subprocess.check_output(["git", "cat-file", "-t", commit], cwd=repo).strip() != b"commit":
        raise ValueError("commit_object_required")
    def source(name):
        return subprocess.check_output(["git", "show", commit + ":" + name], cwd=repo)
    manifest = json.loads(source("producer/windows_runtime/release_template.json"))
    expected = {"producer/loop.py", "producer/consume_feedback.py", "producer/pack_new.py",
                "producer/refresh_hub_status.py", "producer/supply_core.py", "runner/research_item.py",
                "runner/loop_once.cmd", "runner/run-loop-hidden.vbs"}
    rows = manifest.get("runtime_files", [])
    names = {r.get("deployment_relative_path") for r in rows}
    # Preserve old releases; R41 adds only this named result transport helper.
    optional = {"producer/input_versions.py", "producer/result_delivery.py"}
    if not expected <= names <= expected | optional or len(rows) != len(names):
        raise ValueError("core_exact_paths")
    manifest["source_commit"] = commit
    manifest["stage"] = "FIXED_RELEASE_NOT_FIELD_ADOPTION"
    files = {}
    for row in manifest["runtime_files"]:
        name = row["deployment_relative_path"]
        operation = row.get("operation")
        if (type(row.get("new_bytes")) is not int or row["new_bytes"] <= 0
                or type(row.get("new_sha256")) is not str
                or not re.fullmatch(r"[0-9a-f]{64}", row["new_sha256"])):
            raise ValueError("core_source_hash")
        if operation == "create_if_absent":
            if (name not in {"producer/supply_core.py", "producer/input_versions.py", "producer/result_delivery.py"}
                    or row.get("old_bytes") is not None or row.get("old_sha256") is not None):
                raise ValueError("core_cas_operation")
        elif operation in ("replace_cas", "keep_verified"):
            if (type(row.get("old_bytes")) is not int or row["old_bytes"] <= 0
                    or type(row.get("old_sha256")) is not str
                    or not re.fullmatch(r"[0-9a-f]{64}", row["old_sha256"])
                    or (operation == "keep_verified" and
                        (row["old_bytes"] != row["new_bytes"] or row["old_sha256"] != row["new_sha256"]))):
                raise ValueError("core_cas_operation")
        else:
            raise ValueError("core_cas_operation")
        if (PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
                or name in files or row["git_relative_path"] != "producer/windows_runtime/" + name):
            raise ValueError("core_fixed_path")
        raw = source(row["git_relative_path"])
        if len(raw) != row["new_bytes"] or hashlib.sha256(raw).hexdigest() != row["new_sha256"]:
            raise ValueError("core_source_hash")
        files[name] = raw
    files["CORE_MANIFEST.json"] = raw_json(manifest)
    files["STARTUP_ADOPTION.json"] = source("producer/windows_runtime/STARTUP_ADOPTION.json")
    files["ADOPTION.md"] = source("producer/windows_runtime/README.md")
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, raw, compresslevel=9)
    if not 0 < len(blob.getvalue()) <= 50_000:
        raise ValueError("core_artifact_byte_limit")
    return blob.getvalue()


def feedback_state_component(repo, commit):
    """One fixed helper from a real commit; not an installer or module loader.

    The separate component keeps the existing Core paths/cap unchanged. Source
    bytes are never imported or executed, and Git replacement refs cannot
    silently substitute a different tree for the reviewed commit.
    """
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo = Path(repo).resolve(strict=True)
    def git(*arguments, data=None):
        return subprocess.check_output(["git", "--no-replace-objects", *arguments],
                                       cwd=repo, input=data, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("feedback_component_commit_object_required")
    source = "producer/windows_runtime/producer/feedback_state.py"
    target = "producer/feedback_state.py"
    tree = git("ls-tree", "--full-tree", "-z", commit, "--", source)
    rows = tree.split(b"\0")
    if len(rows) != 2 or rows[-1] != b"" or b"\t" not in rows[0]:
        raise ValueError("feedback_component_regular_blob_required")
    identity, name = rows[0].split(b"\t", 1)
    fields = identity.split()
    if (len(fields) != 3 or fields[0] not in (b"100644", b"100755")
            or fields[1] != b"blob" or not re.fullmatch(rb"[0-9a-f]{40}", fields[2])
            or name != source.encode("ascii")):
        raise ValueError("feedback_component_regular_blob_required")
    blob_id = fields[2].decode("ascii")
    size = git("cat-file", "-s", blob_id).strip()
    if not re.fullmatch(rb"[0-9]{1,6}", size) or not 0 < int(size) <= 50_000:
        raise ValueError("feedback_component_source_byte_limit")
    raw = git("cat-file", "blob", blob_id)
    if (len(raw) != int(size)
            or git("hash-object", "--stdin", data=raw).strip() != fields[2]):
        raise ValueError("feedback_component_source_identity")
    manifest = {"schema_version": 1, "component_id": "feedback_state_v1",
        "artifact_name": FEEDBACK_STATE_COMPONENT_ARTIFACT,
        "source_commit": commit, "stage": "FIXED_COMPONENT_NOT_FIELD_ADOPTION",
        "files": {target: {"git_relative_path": source, "bytes": len(raw),
                           "sha256": hashlib.sha256(raw).hexdigest()}}}
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted({target: raw, "COMPONENT_MANIFEST.json": raw_json(manifest)}.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body)
    result = output.getvalue()
    if not 0 < len(result) <= 50_000:
        raise ValueError("feedback_component_artifact_byte_limit")
    return result


def history_runtime_component(repo, commit):
    """Custody of exactly three historical-runtime files, never installation.

    Main's existing fixed maintenance path separately applies the declared
    CAS at a no-child task boundary. No caller supplies paths or old pins.
    """
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo = Path(repo).resolve(strict=True)
    def git(*arguments, data=None):
        return subprocess.check_output(["git", "--no-replace-objects", *arguments],
                                       cwd=repo, input=data, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("history_component_commit_object_required")
    targets = ("producer/input_versions.py", "producer/history_runtime.py",
               "producer/historical_research_v1.py")
    files, pins = {}, {}
    for target in targets:
        source = "producer/windows_runtime/" + target
        tree = git("ls-tree", "--full-tree", "-z", commit, "--", source)
        rows = tree.split(b"\0")
        if len(rows) != 2 or rows[-1] != b"" or b"\t" not in rows[0]:
            raise ValueError("history_component_regular_blob_required")
        identity, name = rows[0].split(b"\t", 1)
        fields = identity.split()
        if (len(fields) != 3 or fields[0] not in (b"100644", b"100755")
                or fields[1] != b"blob" or not re.fullmatch(rb"[0-9a-f]{40}", fields[2])
                or name != source.encode("ascii")):
            raise ValueError("history_component_regular_blob_required")
        blob_id = fields[2].decode("ascii")
        size = git("cat-file", "-s", blob_id).strip()
        if not re.fullmatch(rb"[0-9]{1,6}", size) or not 0 < int(size) <= 50_000:
            raise ValueError("history_component_source_byte_limit")
        raw = git("cat-file", "blob", blob_id)
        if (len(raw) != int(size)
                or git("hash-object", "--stdin", data=raw).strip() != fields[2]):
            raise ValueError("history_component_source_identity")
        files[target] = raw
        old_input = target == "producer/input_versions.py"
        pins[target] = {"git_relative_path": source, "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "operation": "replace_cas" if old_input else "create_if_absent",
            "old_bytes": 31527 if old_input else None,
            "old_sha256": "461d0ca75271c5551515269cf79202a5069872459510d3f17dcf100917580bc9" if old_input else None,
            "allow_same_bytes": True}
    manifest = {"schema_version": 1, "component_id": "history_runtime_v1",
        "artifact_name": HISTORY_RUNTIME_COMPONENT_ARTIFACT,
        "source_commit": commit, "stage": "FIXED_COMPONENT_NOT_FIELD_ADOPTION",
        "files": pins}
    files["COMPONENT_MANIFEST.json"] = raw_json(manifest)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body)
    result = output.getvalue()
    if not 0 < len(result) <= 50_000:
        raise ValueError("history_component_artifact_byte_limit")
    return result


def build(repo, out, commit, compatibility_raw):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo, out = Path(repo).resolve(), Path(out).absolute()
    if out.exists() or out.parent.resolve(strict=True) != out.parent:
        raise ValueError("create_only_real_parent")
    def source(name):
        raw = subprocess.check_output(["git", "show", commit + ":" + name], cwd=repo)
        if len(raw) > 50_000:
            raise ValueError("artifact_byte_limit")
        return raw
    files = {n: source(n) for n in CLIENT_FILES}
    manifest = {"schema_version": 1, "source_commit": commit,
        "files": {n: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()}
                  for n, v in files.items()}, "stage": "PUBLISHED_CLIENT_NOT_B_ADOPTION"}
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for n, raw in sorted({**files, "CLIENT_MANIFEST.json": raw_json(manifest)}.items()):
            info = zipfile.ZipInfo(n, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, raw)
    policy = json.loads(source("producer/source_file_policy.template.json"))
    policy["source_commit"] = commit
    compat = json.loads(compatibility_raw)
    if compat.get("schema_version") != 1 or compat.get("no_order_sent") is not True:
        raise ValueError("compatibility_facts_required")
    compat["source_commit"] = commit
    assets = {"engineering_client_v1.zip": blob.getvalue(),
              "source_file_policy.json": raw_json(policy),
              "execution_compatibility_v1.json": raw_json(compat),
              "CLIENT_MANIFEST.json": raw_json(manifest)}
    if any(not 0 < len(raw) <= 50_000 for raw in assets.values()):
        raise ValueError("artifact_byte_limit")
    out.mkdir(mode=0o700)
    for n, raw in assets.items():
        with (out / n).open("xb") as f:
            f.write(raw)
    return {n: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()}
            for n, v in assets.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True); p.add_argument("--out", required=True)
    p.add_argument("--source-commit", required=True); p.add_argument("--compatibility", required=True)
    a = p.parse_args()
    print(json.dumps(build(a.repo, a.out, a.source_commit, Path(a.compatibility).read_bytes())))
