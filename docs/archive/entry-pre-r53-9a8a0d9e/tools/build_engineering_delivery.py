"""Build fixed nonsecret engineering artifacts from an exact committed tree.

No server, signing key, installation or runtime pointer mutation. The Main
release controller separately verifies CI and supplies the compatibility facts.
"""
import argparse
import ast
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
    if _cost_application_template(repo, commit) is not None:
        return _cost_application_component(repo, commit, "core")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    if subprocess.check_output(["git", "cat-file", "-t", commit], cwd=repo).strip() != b"commit":
        raise ValueError("commit_object_required")
    def source(name):
        return subprocess.check_output(["git", "show", commit + ":" + name], cwd=repo)
    manifest = json.loads(source("producer/windows_runtime/release_template.json"))
    base = manifest.get("core_base_source_commit")
    if base is not None:
        if (type(base) is not str or not re.fullmatch(r"[0-9a-f]{40}", base) or base == commit
                or subprocess.run(["git", "merge-base", "--is-ancestor", base, commit],
                                  cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode != 0):
            raise ValueError("core_base_reference")
        # Preserve the exact already-adopted Core bytes/identity. The explicit
        # continuation component separately records the new effective files.
        # Never relabel an old ZIP as if its contents came from the overlay.
        return producer_core(repo, base)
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
    if _portable_template(repo, commit):
        return _portable_auxiliary_component(repo, commit, "feedback_state_v1")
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
    if _portable_template(repo, commit):
        return _portable_auxiliary_component(repo, commit, "history_runtime_v1")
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




CONTINUING_RUNTIME_ARTIFACT = "continuing_runtime_component_v1.zip"
CONTINUING_RUNTIME_BASE = "cfb6321201f53260faa2a65f35f1b4d2e3e3d722"
CONTINUING_RUNTIME_TARGETS = (
    "producer/loop.py", "producer/supply_core.py",
    "producer/input_versions.py",
    "producer/continuing_plan.py", "producer/throughput.py",
    "dashboard/board.py")


def continuing_runtime_component(repo, commit):
    """Finite known-file CAS component; preserves the existing Core contract.

    No installer, state, secret, policy override or caller-selected path. The
    original field writer verifies every old pin before one task-boundary swap.
    """
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo = Path(repo).resolve(strict=True)
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args],
                                       cwd=repo, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("continuing_component_commit_required")
    if _portable_template(repo, commit):
        return _portable_auxiliary_component(repo, commit, "continuing_runtime_v1")
    if git("cat-file", "-t", CONTINUING_RUNTIME_BASE).strip() != b"commit":
        raise ValueError("continuing_component_commit_required")
    files, pins = {}, {}
    for target in CONTINUING_RUNTIME_TARGETS:
        source = "producer/windows_runtime/" + target
        row = git("ls-tree", "--full-tree", "-z", commit, "--", source).split(b"\0")
        if len(row) != 2 or row[1] or b"\t" not in row[0]:
            raise ValueError("continuing_component_regular_blob")
        header, path = row[0].split(b"\t",1); fields=header.split()
        if len(fields)!=3 or fields[0] not in (b"100644",b"100755") or fields[1]!=b"blob" or path!=source.encode():
            raise ValueError("continuing_component_regular_blob")
        raw=git("cat-file","blob",fields[2].decode())
        if not 0 < len(raw) <= 50_000:
            raise ValueError("continuing_component_source_bound")
        files[target]=raw
        old_tree=git("ls-tree","--full-tree","-z",CONTINUING_RUNTIME_BASE,"--",source)
        if old_tree:
            old=git("show",CONTINUING_RUNTIME_BASE+":"+source)
            operation="keep_verified" if old==raw else "replace_cas"
            old_pin={"old_bytes":len(old),"old_sha256":hashlib.sha256(old).hexdigest()}
        else:
            if target not in ("producer/continuing_plan.py","producer/throughput.py"):
                raise ValueError("continuing_component_missing_old")
            operation="create_if_absent"; old_pin={"old_bytes":None,"old_sha256":None}
        pins[target]={"git_relative_path":source,"bytes":len(raw),
                      "sha256":hashlib.sha256(raw).hexdigest(),"operation":operation,
                      "allow_same_bytes":True,**old_pin}
    dependency="producer/windows_runtime/producer/feedback_state.py"
    helper=git("show",commit+":"+dependency)
    unchanged=git("show",CONTINUING_RUNTIME_BASE+":"+dependency)
    if helper!=unchanged:
        raise ValueError("continuing_component_feedback_dependency_changed")
    manifest={"schema_version":1,"component_id":"continuing_runtime_v1",
              "artifact_name":CONTINUING_RUNTIME_ARTIFACT,"source_commit":commit,
              "previous_source_commit":CONTINUING_RUNTIME_BASE,
              "stage":"FIXED_COMPONENT_NOT_FIELD_ADOPTION","files":pins,
              "unchanged_dependencies":{"producer/feedback_state.py":
                  {"bytes":len(helper),"sha256":hashlib.sha256(helper).hexdigest()}},
              "adoption":"ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS",
              "rollback":"CODE_ONLY; preserve plans/jobs/data/keys/charges/outbox and uncertain exits",
              "protected":["214","Host","Guard","native_bot","all_financial_switches"]}
    files["COMPONENT_MANIFEST.json"]=raw_json(manifest)
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED)as archive:
        for name,raw in sorted(files.items()):
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.create_system=3
            info.external_attr=0o100600<<16;info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,raw)
    result=output.getvalue()
    if not 0<len(result)<=50_000:
        raise ValueError("continuing_component_artifact_bound")
    return result


L0_RUNTIME_ARTIFACT = "l0_runtime_component_v1.zip"
L0_RUNTIME_BASE = "3e24563e2249b0027dd6cf2db8460a5cb7230a04"
L0_RUNTIME_FILES = {
    "producer/continuing_plan.py": "producer/windows_runtime/producer/continuing_plan.py",
    "runner/research_item.py": "producer/windows_runtime/runner/research_item.py",
    "producer/continuing_l0.py": "producer/windows_runtime/producer/continuing_l0.py",
    "producer/l0_vectorized_v1.py": "producer/l0_vectorized_v1.py",
    "producer/l0_refinement_v1.py": "producer/l0_refinement_v1.py",
    "producer/l0_run_files_v1.py": "producer/l0_run_files_v1.py",
}


def l0_runtime_component(repo, commit):
    """Six named files, two exact CAS replacements and four new helpers.

    This is custody only. The original writer must stop its own old loop at a
    no-child boundary, verify all old pins, smoke and retain code-only rollback.
    There is no caller-selected path, state rewrite or automatic installation.
    """
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo = Path(repo).resolve(strict=True)
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args],
                                       cwd=repo, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("l0_component_commit_required")
    if _cost_application_template(repo, commit) is not None:
        return _cost_application_component(repo, commit, "paired")
    for identity in (commit, L0_RUNTIME_BASE):
        if git("cat-file", "-t", identity).strip() != b"commit":
            raise ValueError("l0_component_commit_required")
    if subprocess.run(["git", "--no-replace-objects", "merge-base", "--is-ancestor", L0_RUNTIME_BASE, commit],
                      cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode:
        raise ValueError("l0_component_base_not_ancestor")
    def source(identity, path):
        tree = git("ls-tree", "--full-tree", "-z", identity, "--", path).split(b"\0")
        if len(tree) != 2 or tree[1] or b"\t" not in tree[0]:
            raise ValueError("l0_component_regular_blob")
        header, name = tree[0].split(b"\t", 1)
        fields = header.split()
        if len(fields) != 3 or fields[0] not in (b"100644", b"100755") or fields[1] != b"blob" or name != path.encode():
            raise ValueError("l0_component_regular_blob")
        raw = git("cat-file", "blob", fields[2].decode())
        if not 0 < len(raw) <= 50_000:
            raise ValueError("l0_component_source_bound")
        if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest().encode() != fields[2]:
            raise ValueError("l0_component_source_identity")
        return raw
    files, pins = {}, {}
    for target, path in L0_RUNTIME_FILES.items():
        raw = source(commit, path)
        old = source(L0_RUNTIME_BASE, path) if target in {
            "producer/continuing_plan.py", "runner/research_item.py"} else None
        if old is None and git("ls-tree", "--full-tree", "-z", L0_RUNTIME_BASE, "--", path):
            raise ValueError("l0_component_new_path_already_exists")
        files[target] = raw
        pins[target] = {"git_relative_path": path, "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "operation": "create_if_absent" if old is None else "replace_cas",
            "old_bytes": len(old) if old else None,
            "old_sha256": hashlib.sha256(old).hexdigest() if old else None,
            "allow_same_bytes": True}
    dependencies = {}
    for name in ("supply_core.py", "historical_research_v1.py", "throughput.py"):
        path = "producer/windows_runtime/producer/" + name
        raw, old = source(commit, path), source(L0_RUNTIME_BASE, path)
        if raw != old:
            raise ValueError("l0_component_native_dependency_changed:" + name)
        dependencies["producer/" + name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest = {"schema_version": 1, "component_id": "l0_runtime_v1",
        "artifact_name": L0_RUNTIME_ARTIFACT, "source_commit": commit,
        "previous_source_commit": L0_RUNTIME_BASE, "stage": "FIXED_COMPONENT_NOT_FIELD_ADOPTION",
        "files": pins, "unchanged_dependencies": dependencies,
        "adoption": "ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS",
        "calibration": {"wall_seconds": 300, "conservative_cpu_seconds": 400,
            "minimum_memory_headroom_percent": 25, "windows_job_hard_cap": "NOT_YET_MEASURED_OR_ADOPTED"},
        "rollback": "CODE_ONLY; preserve all D results/state/charges/keys/outbox and unknown exits",
        "protected": ["214", "Host", "Guard", "native_bot", "all_financial_switches"]}
    files["COMPONENT_MANIFEST.json"] = raw_json(manifest)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw)
    raw = output.getvalue()
    if not 0 < len(raw) <= 50_000:
        raise ValueError("l0_component_artifact_bound")
    return raw


STATE_RUNTIME_ARTIFACT = "state_runtime_v1.zip"
COST_RUNTIME_ARTIFACT = "cost_runtime_v1.zip"
STATE_RUNTIME_BASE = "71f60fd6518e446e675c2393dd81a8aa553638b7"
COST_RUNTIME_BASE = STATE_RUNTIME_BASE
L0_DOWNSTREAM_RUNTIME_BASE = "d1fcf7eb3272a1682fc969bea0921bdf2114e726"
L0_DOWNSTREAM_RUNTIME_ARTIFACT = "l0_downstream_runtime_v1.zip"
COST_QUOTE_RUNTIME_BASE = "318beb8bd468d455e1685d60920764e6116fc78a"
COST_QUOTE_RUNTIME_ARTIFACT = "cost_quote_runtime_v2.zip"
COST_QUOTE_RUNTIME_FILES = {
    "producer/loop.py": "producer/windows_runtime/producer/loop.py",
    "producer/consume_cost_quote_v2.py": "producer/windows_runtime/producer/consume_cost_quote_v2.py",
    "producer/cost_quote_window_v2.py": "producer/cost_quote_window_v2.py",
    "producer/cost_quote_units_v2.py": "producer/cost_quote_units_v2.py",
}
L0_DOWNSTREAM_RUNTIME_FILES = {
    "producer/continuing_l0.py": "producer/windows_runtime/producer/continuing_l0.py",
    "producer/l0_downstream_selector_v2.py": "producer/l0_downstream_selector_v2.py",
}
STATE_RUNTIME_FILES = {
    "producer/supply_core.py": "producer/windows_runtime/producer/supply_core.py",
    "producer/closed_jobs_v1.py": "producer/closed_jobs_v1.py",
    "producer/l0_refinement_v1.py": "producer/l0_refinement_v1.py",
    "producer/l0_run_files_v1.py": "producer/l0_run_files_v1.py",
    "producer/continuing_l0.py": "producer/windows_runtime/producer/continuing_l0.py",
}
COST_RUNTIME_FILES = {
    "producer/loop.py": "producer/windows_runtime/producer/loop.py",
    "producer/cost_feedback_v1.py": "producer/windows_runtime/producer/cost_feedback_v1.py",
    "producer/consume_cost_observation.py": "producer/windows_runtime/producer/consume_cost_observation.py",
}
_RUNTIME_SHARED_DEPS = {
    "producer/historical_research_v1.py": "producer/windows_runtime/producer/historical_research_v1.py",
    "producer/throughput.py": "producer/windows_runtime/producer/throughput.py",
    "producer/continuing_plan.py": "producer/windows_runtime/producer/continuing_plan.py",
    "producer/input_versions.py": "producer/windows_runtime/producer/input_versions.py",
    "producer/history_runtime.py": "producer/windows_runtime/producer/history_runtime.py",
    "producer/feedback_state.py": "producer/windows_runtime/producer/feedback_state.py",
    "producer/contract_v1.py": "producer/windows_runtime/producer/contract_v1.py",
    "producer/consume_feedback.py": "producer/windows_runtime/producer/consume_feedback.py",
    "producer/refresh_hub_status.py": "producer/windows_runtime/producer/refresh_hub_status.py",
    "producer/pack_new.py": "producer/windows_runtime/producer/pack_new.py",
    "producer/result_delivery.py": "producer/windows_runtime/producer/result_delivery.py",
    "producer/l0_vectorized_v1.py": "producer/l0_vectorized_v1.py",
    "runner/research_item.py": "producer/windows_runtime/runner/research_item.py",
}


def _bounded_runtime_component(repo, commit, *, kind):
    """Private fixed-map builder; no source evaluation or installation path.

    Runtime source hashes are measured from the fixed Git tree, not frozen in
    this builder. Existing scientific/contract files are exact-base dependencies.
    Target file review, CI, cross-component dependency adoption and actual
    layout-aware recovery still belong to the original release controller.
    """
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    dependencies = _RUNTIME_SHARED_DEPS
    if kind == "state_runtime_v1":
        base, artifact, mapping = STATE_RUNTIME_BASE, STATE_RUNTIME_ARTIFACT, STATE_RUNTIME_FILES
        creates = {"producer/closed_jobs_v1.py"}
    elif kind == "cost_runtime_v1":
        base, artifact, mapping = COST_RUNTIME_BASE, COST_RUNTIME_ARTIFACT, COST_RUNTIME_FILES
        creates = {"producer/cost_feedback_v1.py", "producer/consume_cost_observation.py"}
    elif kind == "l0_downstream_runtime_v1":
        base = L0_DOWNSTREAM_RUNTIME_BASE
        artifact, mapping = L0_DOWNSTREAM_RUNTIME_ARTIFACT, L0_DOWNSTREAM_RUNTIME_FILES
        creates = {"producer/l0_downstream_selector_v2.py"}
        dependencies = {**_RUNTIME_SHARED_DEPS,
            **{target:path for target,path in STATE_RUNTIME_FILES.items()
               if target not in mapping},
            "producer/loop.py": COST_RUNTIME_FILES["producer/loop.py"]}
    elif kind == "cost_quote_runtime_v2":
        base, artifact, mapping = COST_QUOTE_RUNTIME_BASE, COST_QUOTE_RUNTIME_ARTIFACT, COST_QUOTE_RUNTIME_FILES
        creates = set(mapping)-{"producer/loop.py"}
        dependencies = {k:v for k,v in _RUNTIME_SHARED_DEPS.items() if k in {
            "producer/feedback_state.py","producer/contract_v1.py","producer/consume_feedback.py",
            "producer/refresh_hub_status.py","producer/pack_new.py","producer/result_delivery.py"}}
        dependencies.update({"producer/supply_core.py": STATE_RUNTIME_FILES["producer/supply_core.py"],
                             **{k:v for k,v in COST_RUNTIME_FILES.items() if k != "producer/loop.py"}})
    else:
        raise ValueError("runtime_component_fixed_kind")
    if type(base) is not str or not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("fixed_base_commit_required")
    repo = Path(repo).resolve(strict=True)
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args],
                                       cwd=repo, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("runtime_component_commit_required")
    if _portable_template(repo, commit):
        return _portable_auxiliary_component(repo, commit, kind)
    if git("cat-file", "-t", base).strip() != b"commit":
        raise ValueError("runtime_component_commit_required")
    if subprocess.run(["git", "--no-replace-objects", "merge-base", "--is-ancestor", base, commit],
                      cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode:
        raise ValueError("runtime_component_base_not_ancestor")
    def source(identity, path):
        tree = git("ls-tree", "--full-tree", "-z", identity, "--", path).split(b"\0")
        if len(tree) != 2 or tree[1] or b"\t" not in tree[0]:
            raise ValueError("runtime_component_regular_blob")
        header, name = tree[0].split(b"\t", 1); fields = header.split()
        if (len(fields) != 3 or fields[0] not in (b"100644", b"100755")
                or fields[1] != b"blob" or name != path.encode()):
            raise ValueError("runtime_component_regular_blob")
        raw = git("cat-file", "blob", fields[2].decode())
        if not 0 < len(raw) <= 50_000:
            raise ValueError("runtime_component_source_bound")
        if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest().encode() != fields[2]:
            raise ValueError("runtime_component_source_identity")
        return raw
    files, pins = {}, {}
    for target, path in mapping.items():
        raw = source(commit, path)
        old = None if target in creates else source(base, path)
        if target in creates and git("ls-tree", "--full-tree", "-z", base, "--", path):
            raise ValueError("runtime_component_new_path_already_exists")
        files[target] = raw
        pins[target] = {"git_relative_path": path, "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "allow_same_bytes": True,
            "operation": "create_if_absent" if old is None else "replace_cas",
            "old_bytes": len(old) if old is not None else None,
            "old_sha256": hashlib.sha256(old).hexdigest() if old is not None else None}
    unchanged = {}
    for target, path in dependencies.items():
        # This optional component must not silently install pending paired-Core
        # changes in the same PR. Its required companions are the deployed base.
        dependency_commit = base if kind == "cost_quote_runtime_v2" else commit
        raw, old = source(dependency_commit, path), source(base, path)
        if raw != old:
            raise ValueError("runtime_component_dependency_changed:" + target)
        unchanged[target] = {"git_relative_path": path, "bytes": len(raw),
                             "sha256": hashlib.sha256(raw).hexdigest()}
    companions = {}
    if kind == "cost_runtime_v1":
        # The separate state component legitimately replaces S. Never label its
        # new bytes unchanged, include them as code, or let the installer infer
        # compatibility from the old base pin instead of this exact current pin.
        path = STATE_RUNTIME_FILES["producer/supply_core.py"]
        raw = source(commit, path)
        companions["producer/supply_core.py"] = {"git_relative_path": path,
            "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest = {"schema_version": 1, "component_id": kind, "artifact_name": artifact,
        "source_commit": commit, "previous_source_commit": base,
        "stage": "FIXED_COMPONENT_NOT_FIELD_ADOPTION", "files": pins,
        "unchanged_dependencies": unchanged, "required_companion_dependencies": companions,
        "adoption": "ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS",
        "default_runtime_effect": "NONE_BUILD_ONLY_NO_AUTOINSTALL",
        "rollback": ("LAYOUT_AWARE_CODE_ONLY; no return to layout-unaware71 after shards; preserve "
                     "all business/feedback/cost records, plans/jobs/data/keys/charges/outbox and unknown exits; "
                     "compatible reader or separately verified bounded reverse migration required"),
        "protected": ["214", "Host", "Guard", "native_bot", "all_financial_switches"]}
    if kind == "cost_quote_runtime_v2":
        manifest["dependency_source_commit"] = base
        manifest["scope"] = "OPTIONAL_RECEPTION_ONLY_NOT_COST_APPLICATION_OR_PAIRED_CORE_ADOPTION"
    body = raw_json(manifest)
    if not 0 < len(body) <= 50_000:
        raise ValueError("runtime_component_manifest_bound")
    files["COMPONENT_MANIFEST.json"] = body
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3; info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw)
    raw = output.getvalue()
    if not 0 < len(raw) <= 50_000:
        raise ValueError("runtime_component_artifact_bound")
    return raw


def state_runtime_component(repo, commit):
    """Five fixed state-reader files; custody only, never an installer."""
    return _bounded_runtime_component(repo, commit, kind="state_runtime_v1")


def cost_runtime_component(repo, commit):
    """Fixed loop CAS plus two new receive-only cost helpers; no cost adoption."""
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    repo = Path(repo).resolve(strict=True)
    if subprocess.check_output(["git", "--no-replace-objects", "cat-file", "-t", commit],
                               cwd=repo, stderr=subprocess.PIPE).strip() != b"commit":
        raise ValueError("runtime_component_commit_required")
    if _cost_application_template(repo, commit) is not None:
        return _cost_application_component(repo, commit, "cost")
    return _bounded_runtime_component(repo, commit, kind="cost_runtime_v1")


def l0_downstream_runtime_component(repo, commit):
    """Two fixed files; original science/state/loop remain exact-base pins."""
    return _bounded_runtime_component(repo, commit, kind="l0_downstream_runtime_v1")


def cost_quote_runtime_component(repo, commit):
    """Four fixed paths, exact-base companions; no installer or auto-adoption."""
    return _bounded_runtime_component(repo, commit, kind="cost_quote_runtime_v2")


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



# One reviewed R41 release set through three ALREADY REGISTERED artifacts.
# Old committed templates retain their old builders and exact Core identity.
COST_APPLICATION_RELEASE_KIND = "R41_COST_APPLICATION_PAIRED_FIXED_SET_V1"
COST_APPLICATION_MAPS = {
    "core": {p: "producer/windows_runtime/"+p for p in (
        "producer/loop.py", "producer/supply_core.py", "producer/pack_new.py",
        "runner/research_item.py", "producer/consume_feedback.py",
        "producer/refresh_hub_status.py", "runner/loop_once.cmd",
        "runner/run-loop-hidden.vbs")},
    "cost": {p: "producer/windows_runtime/"+p for p in (
        "producer/cost_application_preparer_v1.py", "producer/cost_application_proposal_v1.py",
        "producer/cost_application_runtime_v1.py", "producer/cost_application_target_v1.py",
        "producer/input_versions.py", "producer/result_delivery.py",
        "producer/cost_feedback_v1.py", "producer/consume_cost_observation.py")},
    "paired": {
        "producer/continuing_plan.py": "producer/windows_runtime/producer/continuing_plan.py",
        "producer/continuing_l0.py": "producer/windows_runtime/producer/continuing_l0.py",
        "producer/pair_context_v1.py": "producer/windows_runtime/producer/pair_context_v1.py",
        "producer/l0_pair_selector_v1.py": "producer/l0_pair_selector_v1.py",
        "producer/l0_run_files_v1.py": "producer/l0_run_files_v1.py",
        "producer/cost_quote_units_v2.py": "producer/cost_quote_units_v2.py"},
}
COST_APPLICATION_ARTIFACTS = {
    "core": "producer_core_v1.zip", "cost": "cost_runtime_v1.zip",
    "paired": "l0_runtime_component_v1.zip"}
COST_APPLICATION_CREATES = {
    "producer/cost_application_preparer_v1.py", "producer/cost_application_proposal_v1.py",
    "producer/cost_application_runtime_v1.py", "producer/cost_application_target_v1.py",
    "producer/pair_context_v1.py", "producer/l0_pair_selector_v1.py"}
COST_APPLICATION_UNCHANGED = {
    **{p: "producer/windows_runtime/"+p for p in (
        "producer/feedback_state.py", "producer/history_runtime.py",
        "producer/historical_research_v1.py", "producer/throughput.py",
        "producer/contract_v1.py", "producer/consume_cost_quote_v2.py")},
    **{p:p for p in (
        "producer/closed_jobs_v1.py", "producer/l0_vectorized_v1.py",
        "producer/l0_refinement_v1.py",
        "producer/l0_downstream_selector_v2.py", "producer/cost_quote_window_v2.py")},
}


# R51 changes only the fixed source layout. Legacy mappings remain literal so
# rebuilding an old commit cannot relabel or rewrite its original release.
PORTABLE_COST_APPLICATION_RELEASE_KIND = "R51_PORTABLE_SOURCE_LAYOUT_V1"
PORTABLE_COST_APPLICATION_MAPS = {
    kind: {target: path.replace("producer/windows_runtime/", "core/", 1)
           for target, path in mapping.items()
           if not target.endswith((".cmd", ".vbs"))}
    for kind, mapping in COST_APPLICATION_MAPS.items()
}
# Namespace imports change this dependency's bytes. It therefore travels in
# the paired CAS package; it must never be asserted unchanged on the new node.
PORTABLE_COST_APPLICATION_MAPS["paired"]["producer/l0_downstream_selector_v2.py"] = "producer/l0_downstream_selector_v2.py"
PORTABLE_COST_APPLICATION_UNCHANGED = {
    target: path.replace("producer/windows_runtime/", "core/", 1)
    for target, path in COST_APPLICATION_UNCHANGED.items()
    if target != "producer/l0_downstream_selector_v2.py"
}
PORTABLE_RELEASE_FLAGS = {
    "target_node": "mac-mini",
    "stage": "SOURCE_LAYOUT_READY_NOT_RUNTIME_ACCEPTED",
    "windows_startup_adapters_included": False,
    "windows_whole_upgrade_supported": False,
    "absent_members_policy": "LEAVE_UNMENTIONED_FILES_UNCHANGED",
}
PORTABLE_AUXILIARY_COMPONENTS = {
    "feedback_state_v1": (FEEDBACK_STATE_COMPONENT_ARTIFACT, ("producer/feedback_state.py",)),
    "history_runtime_v1": (HISTORY_RUNTIME_COMPONENT_ARTIFACT, (
        "producer/input_versions.py", "producer/history_runtime.py", "producer/historical_research_v1.py")),
    "continuing_runtime_v1": (CONTINUING_RUNTIME_ARTIFACT, CONTINUING_RUNTIME_TARGETS),
    "state_runtime_v1": (STATE_RUNTIME_ARTIFACT, tuple(STATE_RUNTIME_FILES)),
    "l0_downstream_runtime_v1": (L0_DOWNSTREAM_RUNTIME_ARTIFACT, tuple(L0_DOWNSTREAM_RUNTIME_FILES)),
    "cost_quote_runtime_v2": (COST_QUOTE_RUNTIME_ARTIFACT, tuple(COST_QUOTE_RUNTIME_FILES)),
}
PORTABLE_BOARD_SOURCES = {
    "dashboard/board.py": "core/dashboard/board.py",
    "dashboard/view_contract.py": "core/dashboard/view_contract.py",
    "dashboard/PIPELINE.md": "PIPELINE.md",
}



def _cost_application_layout(release_kind):
    if release_kind == COST_APPLICATION_RELEASE_KIND:
        return COST_APPLICATION_MAPS, COST_APPLICATION_UNCHANGED, {
            "ADOPTION.md": "producer/windows_runtime/README.md",
            "STARTUP_ADOPTION.json": "producer/windows_runtime/STARTUP_ADOPTION.json"}
    if release_kind == PORTABLE_COST_APPLICATION_RELEASE_KIND:
        return PORTABLE_COST_APPLICATION_MAPS, PORTABLE_COST_APPLICATION_UNCHANGED, {
            "ADOPTION.md": "core/README.md"}
    raise ValueError("cost_application_fixed_release_kind")


def _portable_template(repo, commit):
    value = _cost_application_template(repo, commit)
    return value if value and value["core_release_kind"] == PORTABLE_COST_APPLICATION_RELEASE_KIND else None


def _portable_auxiliary_component(repo, commit, kind):
    """Existing named artifacts, new-layout source custody only.

    No historical Windows CAS claim is inferred for these auxiliary bundles.
    The full Mini source manifest supplies their exact dependency closure.
    """
    if kind not in PORTABLE_AUXILIARY_COMPONENTS:
        raise ValueError("portable_component_fixed_kind")
    # Validate the whole release's declared source hashes and transitive pins.
    _cost_application_component(repo, commit, "core")
    template = _portable_template(repo, commit)
    maps, dependencies, _ = _cost_application_layout(template["core_release_kind"])
    closure = {target: path for mapping in maps.values() for target, path in mapping.items()}
    closure.update(dependencies)
    closure.update(PORTABLE_BOARD_SOURCES)
    artifact, targets = PORTABLE_AUXILIARY_COMPONENTS[kind]
    bodies, pins = {}, {}
    for target, path in closure.items():
        raw = _cost_application_blob(repo, commit, path)
        pins[target] = {"git_relative_path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        if target in targets:
            bodies[target] = raw
    if set(bodies) != set(targets):
        raise ValueError("portable_component_source_closure")
    manifest = {
        "schema_version": 2, "release_kind": PORTABLE_COST_APPLICATION_RELEASE_KIND,
        "component_id": kind, "artifact_name": artifact, "source_commit": commit,
        "files": {target: pins[target] for target in targets},
        "required_dependency_files": {target: row for target, row in pins.items() if target not in targets},
        "installation": "NOT_PERFORMED", "field_adoption_authorized": False,
        "runtime_acceptance": "ARM64_L0_AND_FEEDBACK_RECOVERY_PENDING", **PORTABLE_RELEASE_FLAGS,
    }
    bodies["COMPONENT_MANIFEST.json"] = raw_json(manifest)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for target, raw in sorted(bodies.items()):
            info = zipfile.ZipInfo(target, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3; info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw, compresslevel=9)
    raw = output.getvalue()
    if not 0 < len(raw) <= 50_000:
        raise ValueError("portable_component_artifact_bound")
    return raw


def _cost_application_blob(repo, commit, path, *, optional=False):
    if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("fixed_commit_required")
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args],
                                       cwd=repo, stderr=subprocess.PIPE)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("cost_application_commit_object_required")
    tree = git("ls-tree", "--full-tree", "-z", commit, "--", path)
    if not tree and optional:
        return None
    rows = tree.split(b"\0")
    if len(rows) != 2 or rows[-1] or b"\t" not in rows[0]:
        raise ValueError("cost_application_regular_blob")
    header, name = rows[0].split(b"\t", 1); fields = header.split()
    if (len(fields) != 3 or fields[0] not in (b"100644", b"100755")
            or fields[1] != b"blob" or name != path.encode()):
        raise ValueError("cost_application_regular_blob")
    raw = git("cat-file", "blob", fields[2].decode())
    if not 0 < len(raw) <= 50_000:
        raise ValueError("cost_application_source_bound")
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest().encode() != fields[2]:
        raise ValueError("cost_application_blob_identity")
    return raw


def _cost_application_template(repo, commit):
    portable = _cost_application_blob(repo, commit, "core/release_template.json", optional=True)
    legacy = _cost_application_blob(repo, commit, "producer/windows_runtime/release_template.json", optional=True)
    if portable is not None and legacy is not None:
        raise ValueError("cost_application_ambiguous_source_layout")
    raw = portable if portable is not None else legacy
    if raw is None:
        return None
    value = json.loads(raw)
    kind = value.get("core_release_kind")
    if kind is None and portable is None:
        return None
    expected = PORTABLE_COST_APPLICATION_RELEASE_KIND if portable is not None else COST_APPLICATION_RELEASE_KIND
    if kind != expected:
        raise ValueError("cost_application_fixed_release_kind")
    if "core_base_source_commit" in value:
        raise ValueError("cost_application_must_not_fallback_to_old_core")
    return value


def _cost_application_hardpins(closure):
    # Exact finite loader graph; literal inspection never executes source.
    def literal(path, name):
        found = [n.value for n in ast.parse(closure[path]).body
                 if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        if len(found) != 1:
            raise ValueError("cost_application_hardpin_definition:"+path+":"+name)
        return ast.literal_eval(found[0])
    def sha(path):return hashlib.sha256(closure[path]).hexdigest()
    cl = "producer/continuing_l0.py"
    expected = {"RUNNER_SHA256":"runner/research_item.py",
                "DOWNSTREAM_SELECTOR_SHA256":"producer/l0_downstream_selector_v2.py",
                "PAIR_SELECTOR_SHA256":"producer/l0_pair_selector_v1.py"}
    for name,path in expected.items():
        if literal(cl,name) != sha(path):
            raise ValueError("cost_application_hardpin_mismatch:"+cl+":"+name)
    if literal("producer/l0_pair_selector_v1.py","BTC_V2_SHA256") != sha("producer/l0_downstream_selector_v2.py"):
        raise ValueError("cost_application_hardpin_mismatch:pair_selector")
    wanted = {n:sha("producer/"+n) for n in ("supply_core.py","historical_research_v1.py","throughput.py")}
    if literal("producer/l0_run_files_v1.py","PINS") != wanted:
        raise ValueError("cost_application_hardpin_mismatch:l0_run_files")


def _cost_application_component(repo, commit, kind):
    if kind not in COST_APPLICATION_MAPS:
        raise ValueError("cost_application_fixed_component")
    template = _cost_application_template(repo, commit)
    if template is None or template.get("schema_version") != 2:
        raise ValueError("cost_application_explicit_template_required")
    maps, dependencies, extras = _cost_application_layout(template["core_release_kind"])
    expected = {t:p for mapping in maps.values() for t,p in mapping.items()}
    rows = template.get("files")
    if type(rows) is not dict or set(rows) != set(expected):
        raise ValueError("cost_application_exact_file_set")
    deps = template.get("unchanged_dependencies")
    if type(deps) is not dict or set(deps) != set(dependencies):
        raise ValueError("cost_application_exact_dependency_set")
    source, pins = {}, {}
    for target, path in expected.items():
        row = rows[target]
        required = {"git_relative_path", "bytes", "sha256", "operation",
                    "old_bytes", "old_sha256", "allow_same_bytes"}
        if type(row) is not dict or set(row) != required or row["git_relative_path"] != path or row["allow_same_bytes"] is not True:
            raise ValueError("cost_application_fixed_file_policy")
        raw = _cost_application_blob(repo, commit, path)
        if (type(row["bytes"]) is not int or len(raw) != row["bytes"]
                or hashlib.sha256(raw).hexdigest() != row["sha256"]):
            raise ValueError("cost_application_source_pin")
        op = row["operation"]
        if op == "create_if_absent":
            if target not in COST_APPLICATION_CREATES or row["old_bytes"] is not None or row["old_sha256"] is not None:
                raise ValueError("cost_application_create_policy")
        elif op in ("replace_cas", "keep_verified"):
            if (type(row["old_bytes"]) is not int or row["old_bytes"] <= 0
                    or type(row["old_sha256"]) is not str
                    or not re.fullmatch(r"[0-9a-f]{64}", row["old_sha256"])):
                raise ValueError("cost_application_unknown_old_preimage")
            if op == "keep_verified" and (row["old_bytes"] != len(raw) or row["old_sha256"] != row["sha256"]):
                raise ValueError("cost_application_keep_policy")
        else:
            raise ValueError("cost_application_fixed_operation")
        source[target], pins[target] = raw, dict(row)
    unchanged, dependency_source = {}, {}
    for target, path in dependencies.items():
        raw = _cost_application_blob(repo, commit, path)
        value = {"git_relative_path":path, "bytes":len(raw), "sha256":hashlib.sha256(raw).hexdigest()}
        if deps[target] != value:
            raise ValueError("cost_application_unchanged_dependency_pin:"+target)
        unchanged[target] = value
        dependency_source[target] = raw
    _cost_application_hardpins({**source, **dependency_source})
    # The original CL loader must accept exactly this Core runner, never a
    # historical runner pin paired with a new delivery ZIP.
    runner = hashlib.sha256(source["runner/research_item.py"]).hexdigest()
    match = re.search(rb'^RUNNER_SHA256 = "([0-9a-f]{64})"$',
                      source["producer/continuing_l0.py"], re.MULTILINE)
    if match is None or match[1].decode() != runner:
        raise ValueError("cost_application_runner_companion_pin")
    manifest = {
        "schema_version":2, "release_kind":template["core_release_kind"],
        "source_commit":commit, "artifact_name":COST_APPLICATION_ARTIFACTS[kind],
        "component_id":kind, "stage":"FULL_CAPABILITY_SOURCE_READY_NOT_FIELD_ADOPTED",
        "files":{t:pins[t] for t in maps[kind]},
        "required_companion_dependencies":{
            t:{"git_relative_path":expected[t],"bytes":pins[t]["bytes"],"sha256":pins[t]["sha256"],
               "artifact_name":COST_APPLICATION_ARTIFACTS[owner],"source_commit":commit}
            for owner,mapping in maps.items() if owner != kind for t in mapping},
        "unchanged_dependencies":unchanged,
        "old_pins_are_CAS_preconditions_not_field_attestation":True,
        "adoption":"ORIGINAL_SINGLE_WRITER_NO_CHILD_VERIFY_ALL_THREE_BEFORE_ANY_SWAP",
        "default_runtime_effect":"NONE_BUILD_ONLY_NO_AUTOINSTALL",
        "paired_behavior":"EXPLICIT_REVIEWED_PAIRED_ROUTE; source readiness is not observed research success",
        "rollback":"CODE_ONLY_COMPATIBLE_READER_SET; preserve journals/jobs/state/data/keys/charges/outbox; no uncertain-exit replay",
        "protected":["214","Host","Guard","native_bot","all_financial_switches"],
    }
    if template["core_release_kind"] == PORTABLE_COST_APPLICATION_RELEASE_KIND:
        manifest.update(PORTABLE_RELEASE_FLAGS)
        manifest["runtime_acceptance"] = "SOURCE_LAYOUT_ONLY_ARM64_L0_AND_FEEDBACK_RECOVERY_PENDING"
    files = {t:source[t] for t in maps[kind]}
    files["CORE_MANIFEST.json" if kind == "core" else "COMPONENT_MANIFEST.json"] = raw_json(manifest)
    if kind == "core":
        for target,path in extras.items():
            files[target] = _cost_application_blob(repo, commit, path)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for target, body in sorted(files.items()):
            info = zipfile.ZipInfo(target, date_time=(1980,1,1,0,0,0))
            info.create_system = 3; info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body, compresslevel=9)
    raw = output.getvalue()
    if not 0 < len(raw) <= 50_000:
        raise ValueError("cost_application_artifact_bound")
    return raw


def cost_application_install_view(artifacts, observed):
    """Pure preimage validator, NOT a field reader, installer or authorization.

    Main supplies already authenticated fixed ZIP bytes and a complete protected
    field view under the ORIGINAL no-child writer boundary. This performs no I/O.
    """
    if type(artifacts) is not dict or set(artifacts) != set(COST_APPLICATION_ARTIFACTS.values()):
        raise ValueError("cost_application_all_three_artifacts_required")
    files, manifests, commit, layout_kind = {}, {}, None, None
    for kind,name in COST_APPLICATION_ARTIFACTS.items():
        raw = artifacts[name]
        if type(raw) is not bytes or not 0 < len(raw) <= 50_000:
            raise ValueError("cost_application_artifact_bound")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            meta = "CORE_MANIFEST.json" if kind == "core" else "COMPONENT_MANIFEST.json"
            if meta not in z.namelist():
                raise ValueError("cost_application_zip_members")
            if any(not 0 < i.file_size <= 50_000 or i.flag_bits & 1
                   or i.create_system != 3 or i.external_attr >> 16 != 0o100600
                   for i in z.infolist()):
                raise ValueError("cost_application_zip_member_bound_or_mode")
            m = json.loads(z.read(meta))
            maps, dependencies, extras = _cost_application_layout(m.get("release_kind"))
            if layout_kind is not None and m.get("release_kind") != layout_kind:
                raise ValueError("cost_application_mixed_layout")
            layout_kind = m.get("release_kind")
            if layout_kind == PORTABLE_COST_APPLICATION_RELEASE_KIND and any(
                    type(m.get(key)) is not type(expected) or m.get(key) != expected
                    for key, expected in PORTABLE_RELEASE_FLAGS.items()):
                raise ValueError("cost_application_portable_scope")
            extra = set(extras) if kind == "core" else set()
            expected = set(maps[kind]) | {meta} | extra
            if len(z.infolist()) != len(expected) or set(z.namelist()) != expected:
                raise ValueError("cost_application_zip_members")
            if (m.get("schema_version") != 2
                    or m.get("artifact_name") != name or set(m.get("files",{})) != set(maps[kind])):
                raise ValueError("cost_application_manifest_identity")
            if type(m.get("source_commit")) is not str or not re.fullmatch(r"[0-9a-f]{40}",m["source_commit"]):
                raise ValueError("cost_application_fixed_commit_required")
            if commit is None:commit = m["source_commit"]
            if m["source_commit"] != commit:
                raise ValueError("cost_application_mixed_commit")
            for target,row in m["files"].items():
                if (set(row) != {"git_relative_path","bytes","sha256","operation","old_bytes","old_sha256","allow_same_bytes"}
                        or row["git_relative_path"] != maps[kind][target]
                        or type(row["bytes"]) is not int or not 0 < row["bytes"] <= 50_000
                        or row["allow_same_bytes"] is not True):
                    raise ValueError("cost_application_fixed_file_policy")
                if row["operation"] == "create_if_absent":
                    if target not in COST_APPLICATION_CREATES or row["old_bytes"] is not None or row["old_sha256"] is not None:
                        raise ValueError("cost_application_create_policy")
                elif row["operation"] in ("replace_cas","keep_verified"):
                    if (type(row["old_bytes"]) is not int or row["old_bytes"] <= 0
                            or type(row["old_sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}",row["old_sha256"])):
                        raise ValueError("cost_application_unknown_old_preimage")
                    if row["operation"] == "keep_verified" and (row["old_bytes"],row["old_sha256"]) != (row["bytes"],row["sha256"]):
                        raise ValueError("cost_application_keep_policy")
                else:
                    raise ValueError("cost_application_fixed_operation")
                body = z.read(target)
                if len(body) != row["bytes"] or hashlib.sha256(body).hexdigest() != row["sha256"]:
                    raise ValueError("cost_application_payload_pin")
                files[target] = (body,row)
            manifests[kind] = m
    maps, dependencies, _ = _cost_application_layout(layout_kind)
    unchanged = manifests["core"]["unchanged_dependencies"]
    if set(unchanged) != set(dependencies):
        raise ValueError("cost_application_exact_dependency_set")
    for kind,m in manifests.items():
        wanted = {t for k,mapping in maps.items() if k != kind for t in mapping}
        if m["unchanged_dependencies"] != unchanged or set(m["required_companion_dependencies"]) != wanted:
            raise ValueError("cost_application_dependency_identity")
        for target,row in m["required_companion_dependencies"].items():
            owner=next(k for k,mp in maps.items()if target in mp)
            if row != {"git_relative_path":maps[owner][target],"bytes":files[target][1]["bytes"],
                       "sha256":files[target][1]["sha256"],"artifact_name":COST_APPLICATION_ARTIFACTS[owner],
                       "source_commit":commit}:
                raise ValueError("cost_application_required_companion_pin")
    if type(observed) is not dict or set(observed) != set(files)|set(unchanged):
        raise ValueError("cost_application_complete_field_view_required")
    def matches(raw,row):return type(raw)is bytes and len(raw)==row["bytes"] and hashlib.sha256(raw).hexdigest()==row["sha256"]
    for target,row in unchanged.items():
        if not matches(observed[target],row):
            raise ValueError("cost_application_field_dependency_changed:"+target)
    _cost_application_hardpins({**{t:v[0] for t,v in files.items()}, **{t:observed[t] for t in unchanged}})
    actions={}
    for target,(new,row) in files.items():
        old=observed[target]
        if old==new:actions[target]="KEEP_IDENTICAL";continue
        if row["operation"]=="create_if_absent" and old is None:actions[target]="CREATE";continue
        if row["operation"]=="replace_cas" and matches(old,{"bytes":row["old_bytes"],"sha256":row["old_sha256"]}):
            actions[target]="REPLACE_CAS";continue
        raise ValueError("cost_application_unknown_field_preimage:"+target)
    result = {"validation_only":True,"field_adoption_authorized":False,"source_commit":commit,"actions":actions}
    if layout_kind == PORTABLE_COST_APPLICATION_RELEASE_KIND:
        result.update(target_node="mac-mini", windows_whole_upgrade_supported=False,
                      absent_members_policy="LEAVE_UNMENTIONED_FILES_UNCHANGED")
    return result

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True); p.add_argument("--out", required=True)
    p.add_argument("--source-commit", required=True); p.add_argument("--compatibility", required=True)
    a = p.parse_args()
    print(json.dumps(build(a.repo, a.out, a.source_commit, Path(a.compatibility).read_bytes())))
