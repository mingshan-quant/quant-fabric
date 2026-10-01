"""Prepare local 116 member overlay only; no publisher, SSH, task or dispatch.

Fixture extraction keeps only the previously reviewed inert fixture constructor.
It never executes a test or calls calculate. The JSON is a frozen package member.
"""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import sys

B = Path(__file__).resolve().parent
M = B.parent.parent
N = M / "research-operating-20260913"
BASE = N / "publication115/worker-v115"
OUT = B / "candidate"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture():
    path = N / "paired/test_paired_calibration.py"
    tree = ast.parse(path.read_text())
    allowed = {"sha", "artifact", "bundle"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in allowed]
    assert {n.name for n in nodes} == allowed
    sys.path.insert(0, str(B / "preimage"))
    import qf_paired_calibration as core
    ns = {"core": core, "hashlib": hashlib, "json": json, "HOUR": 3600000,
          "START": 36000000, "HASH": "1" * 64,
          "PAIRS": ["AAA/USDT:USDT", "BBB/USDT:USDT", "CCC/USDT:USDT"]}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), ns)
    raw = core.canonical_bytes(ns["bundle"]())
    return raw, {"source": str(path), "source_sha256": digest(path.read_bytes()),
                 "functions": sorted(allowed), "method": "AST selected inert constructors only; no calculate"}


if __name__ == "__main__":
    manifest = json.loads((B / "preimage/published_manifest.json").read_bytes())
    members = {item["path"]: item["sha256"] for item in manifest["files"]}
    assert len(members) == 24
    for name, expected in members.items():
        path = BASE / name
        assert path.is_file() and digest(path.read_bytes()) == expected
        if name != "local_worker_client.py":
            if not (OUT / path.name).exists():
                shutil.copyfile(path, OUT / path.name)
            assert digest((OUT / name).read_bytes()) == expected
    # Build products are not archive members. Remove only our byte-identical
    # staging copies, retaining their original frozen baseline and custody map.
    cleanup = []
    for name in ("CAS_RECEIPT.json", "local-worker-client_windows_v1_v115.zip",
                 "local-worker-client_windows_v1_v115_manifest.json"):
        path = OUT / name
        if path.exists():
            assert path.read_bytes() == (BASE / name).read_bytes()
            cleanup.append({"removed_staging_duplicate": str(path), "retained": str(BASE / name),
                            "sha256": digest(path.read_bytes()), "bytes": path.stat().st_size})
    if cleanup:
        with (B / "staging-cleanup.json").open("x") as handle:
            json.dump(cleanup, handle, indent=2); handle.write("\n")
        for item in cleanup:
            Path(item["removed_staging_duplicate"]).unlink()
    for path in (B / "preimage").glob("*.py"):
        if path.name != "local_worker_client.py":
            assert (OUT / path.name).read_bytes() == path.read_bytes()
    client = OUT / "local_worker_client.py"
    old = 'VERSION = "1.1.23.115"'
    text = client.read_text()
    assert text.count(old) == 1 or text.count('VERSION = "1.1.23.116"') == 1
    text = text.replace(old, 'VERSION = "1.1.23.116"')
    client.write_text(text)
    raw, provenance = fixture()
    fp = OUT / "qf_paired_readiness_synthetic.json"
    if fp.exists():
        assert fp.read_bytes() == raw
    else:
        fp.write_bytes(raw)
    old_client = (B / "preimage/local_worker_client.py").read_text()
    patch = ''.join(difflib.unified_diff(old_client.splitlines(True), text.splitlines(True),
                fromfile="worker-v115/local_worker_client.py", tofile="worker-v116/local_worker_client.py"))
    (B / "local_worker_client.patch").write_text(patch)
    sys.path.insert(0, str(OUT))
    import qf_paired_readiness as helper
    receipt = {"kind": "LOCAL_PACKAGE_MEMBER_CANDIDATE_NO_PUBLICATION", "version": "1.1.23.116",
        "base_source_sha256": digest((B / "preimage/local_worker_client.py").read_bytes()),
        "source_sha256": digest(client.read_bytes()), "task_type": helper.TASK_TYPE,
        "required_capability": helper.CAPABILITY,
        "module_sha256": {name: digest((OUT / name).read_bytes()) for name in helper.MODULES},
        "synthetic_fixture_sha256": digest(raw), "synthetic_fixture_provenance": provenance,
        "members": [{"path": p.name, "sha256": digest(p.read_bytes()), "bytes": p.stat().st_size}
                    for p in sorted(OUT.iterdir()) if p.is_file()],
        "main_owned_remaining": "CAS publication116 builder, final manifest/archive identities, risk/intake gate, actual dispatch"}
    (B / "candidate-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({k: v for k, v in receipt.items() if k != "members"}, indent=2))
