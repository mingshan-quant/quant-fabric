"""One frozen private input publication; no task, grant, result or PnL entrypoint."""
import argparse
import base64
import ctypes
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import ssl
import stat
import sys
import tempfile
import time
import types
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
N = HERE.parent
ROOT = Path("/opt/quant-fabric")
STORE = "11_packages/research_artifacts"
BUNDLE_SHA = "ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131"
BUNDLE_BYTES = 268972
BUNDLE_NAME = "qf_research_artifact_" + BUNDLE_SHA + ".json"
PINS_SHA = "15d57fb7b8679d30cf40869af4a036619ac6824d4b17bf0cc97a5a4530facdb5"
HELPER_SHA = "596996812679528b7ff477b7e841f9541994547eb355c9d664b8f529adeafd70"
CORE_SHA = "0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05"
CASHFLOW_SHA = "9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e"
FREEZE_SHA = "58981dc8e2001312990ca57d3a287a0e811b7c8935c38e2c6447f80f936aee11"
CONTEXT_SHA = "a2909a2be0357bc955584cb7ae70aa4be5133e9f900704fe744e6e4153011a12"


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def pinned(path, sha):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "source_not_direct_file")
    data = path.read_bytes()
    require(digest(data) == sha, "source_identity_changed")
    return data


def load_module(name, path, sha):
    data = pinned(path, sha)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def quality_only(body, pins, core_path, cashflow_path):
    dep = load_module("qf_research_cashflow", cashflow_path, CASHFLOW_SHA)
    previous = sys.modules.get("qf_research_cashflow")
    sys.modules["qf_research_cashflow"] = dep
    try:
        core = load_module("publication_quality_core", core_path, CORE_SHA)
        def forbidden(*args, **kwargs):
            raise AssertionError("ECONOMIC_COMPUTATION_FORBIDDEN")
        for name in ("calculate", "_leg", "verify_report", "main"):
            if hasattr(core, name):
                setattr(core, name, forbidden)
        result = core.validate_bundle(body, pins, deadline_monotonic=time.monotonic() + 30)
        require(result.get("no_economic_results_computed") is True, "quality_exceeded_scope")
        return {"quality_sha256": digest(encoded(result)), "events": result["events"],
                "time_semantics": result["time_semantics"], "file_integrity": result["file_integrity"],
                "data_completeness": result["data_completeness"], "no_economic_results_computed": True,
                "metadata_scope": "BTC/ETH precision UNKNOWN; BNB as-of only; governance review still required"}
    finally:
        if previous is None:
            sys.modules.pop("qf_research_cashflow", None)
        else:
            sys.modules["qf_research_cashflow"] = previous


def make_plan(body, pins):
    require(len(body) == BUNDLE_BYTES and digest(body) == BUNDLE_SHA, "frozen_bundle_changed")
    require(pins.get("bundle_sha256") == BUNDLE_SHA and pins.get("consumer_node") == "local-01", "frozen_pins_changed")
    manifest = {"schema": "qf_private_paired_artifact_v1", "artifact_type": "research_paired_calibration_input",
                "filename": BUNDLE_NAME, "sha256": BUNDLE_SHA, "bytes": BUNDLE_BYTES, "pins": pins}
    manifest_raw = encoded(manifest)
    revision = digest(manifest_raw)
    directory = STORE + "/private/" + revision
    return {"schema": "qf_private_publication_plan_v1", "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "revision": revision, "manifest": manifest, "manifest_bytes": len(manifest_raw),
        "files": [{"path": directory + "/manifest.json", "sha256": revision, "bytes": len(manifest_raw), "mode": "0400"},
                  {"path": directory + "/" + BUNDLE_NAME, "sha256": BUNDLE_SHA, "bytes": BUNDLE_BYTES, "mode": "0400"}],
        "api_path": "/api/research-artifact/private/" + revision + "/" + BUNDLE_NAME,
        "directory": directory, "directory_mode": "0700", "publisher_uid": "existing_guarded_root",
        "staging_parent": "11_packages/.private-artifact-stage", "cas": "ABSENT_OR_EXACT_SAME_IMMUTABLE_REVISION",
        "helper_sha256": HELPER_SHA, "core_sha256": CORE_SHA, "cashflow_sha256": CASHFLOW_SHA,
        "task_registration": False, "dispatch": False, "allocation": False, "real_pnl": False,
        "authenticated_worker_positive": "NOT_RUN_PENDING_BUDGET"}


def exclusive_rename(source, destination):
    """Atomic complete-directory activation which cannot overwrite even an empty target."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        fn = getattr(libc, "renameat2", None)
        require(fn is not None, "atomic_exclusive_rename_unavailable")
        fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        args = (-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    elif sys.platform == "darwin":
        fn = getattr(libc, "renamex_np", None)
        require(fn is not None, "atomic_exclusive_rename_unavailable")
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        args = (os.fsencode(source), os.fsencode(destination), 4)
    else:
        raise ValueError("atomic_exclusive_rename_unsupported_platform")
    fn.restype = ctypes.c_int
    if fn(*args) != 0:
        code = ctypes.get_errno()
        if code in {errno.EEXIST, errno.ENOTEMPTY}:
            raise FileExistsError(code, "revision_already_exists")
        raise OSError(code, "atomic_revision_activation_failed")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def controlled_dir(path, create=False):
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and
            not (info.st_mode & 0o022), "directory_not_controlled")


def write_exclusive(path, body):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    with os.fdopen(fd, "wb") as handle:
        handle.write(body)
        handle.flush()
        os.fsync(handle.fileno())


def verify_revision(helper, store, plan):
    expected = {k: plan["manifest"][k] for k in ("bytes", "sha256", "pins")}
    data = helper.read_private(store, plan["revision"], BUNDLE_NAME, "local-01", expected=expected)
    directory = store / "private" / plan["revision"]
    require({p.name for p in directory.iterdir()} == {"manifest.json", BUNDLE_NAME}, "revision_extra_files")
    require(len(data) == BUNDLE_BYTES and digest(data) == BUNDLE_SHA, "published_revision_mismatch")
    return {"bytes": len(data), "sha256": digest(data), "read_private": "PASS"}


def apply_plan(root, helper, plan, body, *, publish=False, hook=None):
    """No registry or ledger mutation. Existing conflicting content is never repaired in place."""
    require(make_plan(body, plan["manifest"]["pins"]) == plan, "plan_shape_or_pin_mismatch")
    store = root / STORE
    controlled_dir(root)
    controlled_dir(root / "11_packages")
    controlled_dir(store)
    private_root = store / "private"
    stage_root = root / plan["staging_parent"]
    if private_root.exists() or private_root.is_symlink():
        controlled_dir(private_root)
    target = root / plan["directory"]
    public_alias = store / BUNDLE_NAME
    require(not public_alias.exists() and not public_alias.is_symlink(), "same_bundle_public_surface_exists")
    if target.exists() or target.is_symlink():
        result = verify_revision(helper, store, plan)
        return {"status": "ALREADY_EXACT_REVISION", "changed": False, **result}
    if not publish:
        return {"status": "WOULD_PUBLISH", "changed": False, "target_absent": True}
    controlled_dir(private_root, create=True)
    controlled_dir(stage_root, create=True)
    sync_dir(store)
    sync_dir(root / "11_packages")
    stage = Path(tempfile.mkdtemp(prefix=plan["revision"][:16] + "-", dir=stage_root))
    try:
        (stage / "private").mkdir(mode=0o700)
        assembled = stage / "private" / plan["revision"]
        assembled.mkdir(mode=0o700)
        write_exclusive(assembled / BUNDLE_NAME, body)
        if hook: hook("after_artifact", stage, target)
        write_exclusive(assembled / "manifest.json", encoded(plan["manifest"]))
        verify_revision(helper, stage, plan)
        sync_dir(assembled)
        sync_dir(assembled.parent)
        if hook: hook("before_activate", stage, target)
        try:
            exclusive_rename(assembled, target)
        except FileExistsError:
            result = verify_revision(helper, store, plan)
            return {"status": "ALREADY_EXACT_REVISION", "changed": False, **result}
        sync_dir(private_root)
        if hook: hook("after_activate", stage, target)
        result = verify_revision(helper, store, plan)
        return {"status": "PUBLISHED_EXACT_REVISION", "changed": True, **result}
    finally:
        # Only this invocation's off-public temporary directory is removed.
        # A committed revision is outside stage and remains on any later failure.
        shutil.rmtree(stage)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def probe_unauthenticated(plan, origin, ca_file):
    """Prepared for Main only: bounded anonymous TLS GET, no credentials or body output."""
    parsed = urlsplit(origin)
    require(parsed.scheme == "https" and parsed.hostname == "47.239.19.85" and
            not parsed.username and not parsed.password and not parsed.query and not parsed.fragment and
            parsed.path in {"", "/"}, "probe_origin_not_guarded_hub")
    context = ssl.create_default_context(cafile=ca_file)
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
    paths = [("private_missing_auth", plan["api_path"], 401),
             ("public_alias_absent", "/api/research-artifact/" + BUNDLE_NAME, 404)]
    results = []
    for label, path, expected in paths:
        try:
            response = opener.open(Request(origin.rstrip("/") + path, method="GET", headers={
                "User-Agent": "qf-private-publication-negative-probe", "Accept-Encoding": "identity"}), timeout=8)
        except HTTPError as error:
            status = error.code
            error.close()
        else:
            status = response.status
            response.close()
        results.append({"case": label, "status": status, "expected": expected, "pass": status == expected})
        require(status == expected, "unauthenticated_endpoint_boundary_failed:" + label)
    return results


def local_material():
    pinned(N / "private-artifact/successor-r1/manifest.json", FREEZE_SHA)
    body = pinned(N / "paired/prepared" / BUNDLE_NAME, BUNDLE_SHA)
    pins = json.loads(pinned(N / "paired/prepared/task-bound-pins.json", PINS_SHA))
    helper = load_module("private_helper", N / "private-artifact/successor-r1/candidate/10_scripts/private_paired_artifact.py", HELPER_SHA)
    quality = quality_only(body, pins, N / "paired/qf_paired_calibration.py",
                           N / "publication114/worker-v114/qf_research_cashflow.py")
    plan = make_plan(body, pins)
    with tempfile.TemporaryDirectory(prefix="quality-only-", dir=HERE) as folder:
        store = Path(folder)
        target = store / "private" / plan["revision"]
        target.mkdir(parents=True)
        write_exclusive(target / BUNDLE_NAME, body)
        write_exclusive(target / "manifest.json", encoded(plan["manifest"]))
        verify_revision(helper, store, plan)
    return body, plan, quality


def remote(request):
    require(request["action"] in {"dry-run", "publish", "probe-unauthenticated"}, "unknown_action")
    require(digest(encoded(request["plan"])) == request["plan_sha256"], "plan_cas_mismatch")
    require(os.geteuid() == 0 and sys.platform.startswith("linux"), "remote_publisher_identity")
    helper = load_module("private_helper", ROOT / "10_scripts/private_paired_artifact.py", HELPER_SHA)
    plan = request["plan"]
    if request["action"] == "probe-unauthenticated":
        result = {"anonymous_endpoint_tests": probe_unauthenticated(plan, request["origin"], request["ca_file"])}
    else:
        body = base64.b64decode(request["body_base64"], validate=True)
        quality = quality_only(body, plan["manifest"]["pins"], ROOT / "10_scripts/qf_paired_calibration.py",
                               ROOT / "10_scripts/qf_research_cashflow.py")
        result = apply_plan(ROOT, helper, plan, body, publish=request["action"] == "publish")
        result["quality_only"] = quality
    print(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "action": request["action"],
                      "plan_sha256": request["plan_sha256"], "revision": plan["revision"], **result,
                      "registration": False, "dispatch": False, "pnl": False,
                      "authenticated_worker_positive": "NOT_RUN_PENDING_BUDGET"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("dry-run", "publish", "probe-unauthenticated"), default="dry-run")
    parser.add_argument("--remote", action="store_true", help="explicitly invoke existing guarded SSH")
    parser.add_argument("--expected-plan-sha256")
    parser.add_argument("--https-origin")
    parser.add_argument("--ca-file")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    require(args.action == "dry-run" or args.remote, "non_dry_run_requires_explicit_remote")
    body, plan, quality = local_material()
    plan_sha = digest(encoded(plan))
    if args.expected_plan_sha256:
        require(args.expected_plan_sha256 == plan_sha, "expected_plan_changed")
    if args.action != "dry-run":
        require(args.expected_plan_sha256 == plan_sha, "explicit_plan_cas_required")
    result = {"status": "LOCAL_DRY_RUN_NO_REMOTE_CALL", "plan": plan, "plan_sha256": plan_sha,
              "quality_only": quality, "local_read_private": "PASS", "authenticated_worker_positive": "NOT_RUN_PENDING_BUDGET"}
    if args.remote:
        pinned(N / "context.py", CONTEXT_SHA)
        run = runpy.run_path(str(N / "context.py"), run_name="readonly_guard_loader")["run"]
        request = {"action": args.action, "plan": plan, "plan_sha256": plan_sha,
                   "origin": args.https_origin, "ca_file": args.ca_file}
        if args.action != "probe-unauthenticated":
            request["body_base64"] = base64.b64encode(body).decode()
        else:
            require(args.https_origin and args.ca_file, "pinned_tls_origin_and_ca_required")
        script = Path(__file__).read_text()
        code = "ns={'__name__':'guarded_publication','__file__':'<private-publication>'}\n"
        code += "exec(compile(" + repr(script) + ",'private_publication.py','exec'),ns)\n"
        code += "ns['remote'](" + repr(request) + ")\n"
        result = run(code, 100)
    if args.save:
        destination = args.save.resolve()
        require(HERE == destination.parent or HERE in destination.parents, "receipt_outside_owned_directory")
        destination.parent.mkdir(parents=True, exist_ok=True)
        write_exclusive(destination, encoded(result))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # No exception repr or transport body can expose private input/credentials.
        print(json.dumps({"status": "FAILED_CLOSED", "error_type": type(error).__name__,
                          "error_code": str(error) if type(error) is ValueError else "operation_failed",
                          "economic_execution": False}))
        raise SystemExit(1)
