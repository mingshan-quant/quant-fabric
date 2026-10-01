"""Generate bounded, local test/provenance/diff evidence inside this directory."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil

HERE = Path(__file__).resolve().parent
R2 = HERE.parent / "versioned-integration-r2"
SNAPSHOT = HERE.parent / "hub-versioned-source/snapshot"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
manifest = json.loads((SNAPSHOT / "snapshot.json").read_bytes())
assert len(manifest["sources"]) == 53
for row in manifest["sources"]:
    assert sha((SNAPSHOT / row["path"]).read_bytes()) == row["sha256"], row["path"]
protected = {str(p): sha(p.read_bytes()) for p in
    [SNAPSHOT / "snapshot.json", *[SNAPSHOT / r["path"] for r in manifest["sources"]],
     *sorted((R2 / "10_scripts").glob("*.py"))]}
tests = []
for name in ("test_allocation.py", "test_identity.py", "test_prepare_native_intake.py"):
    run = subprocess.run([sys.executable, "-B", str(HERE / name)], cwd=HERE,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=120)
    (HERE / (name + ".log")).write_text(run.stdout + run.stderr)
    tests.append({"test": name, "exit_code": run.returncode,
                  "output_sha256": sha((run.stdout + run.stderr).encode())})
assert all(sha(Path(p).read_bytes()) == h for p, h in protected.items()), "protected_source_changed"
rows, patches, patch_checks = [], {}, []
final = {p.name: p for p in (HERE / "10_scripts").glob("*.py")}
final["research_material_contract.py"] = R2 / "10_scripts/research_material_contract.py"
for basis, root in (("r2", R2), ("actual53", SNAPSHOT)):
    parts = []
    for name, target in sorted(final.items()):
        baseline = root / "10_scripts" / name
        if basis == "r2" and not baseline.exists() and name == "research_development_publication.py":
            baseline = SNAPSHOT / "10_scripts" / name
        old = baseline.read_bytes() if baseline.exists() else b""
        new = target.read_bytes()
        ast.parse(new, filename=str(target))
        if old == new:
            continue
        diff = "".join(difflib.unified_diff(old.decode().splitlines(True),
            new.decode().splitlines(True), fromfile="a/10_scripts/" + name if old else "/dev/null",
            tofile="b/10_scripts/" + name))
        parts.append(diff)
        rows.append(dict(basis=basis, path="10_scripts/" + name,
            original_sha256=sha(old) if old else None, candidate_sha256=sha(new),
            original_source=str(baseline.relative_to(HERE.parent)) if old else None,
            candidate_source=str(target.relative_to(HERE.parent)),
            added=sum(l.startswith("+") and not l.startswith("+++") for l in diff.splitlines()),
            removed=sum(l.startswith("-") and not l.startswith("---") for l in diff.splitlines())))
    text = "".join(parts)
    path = HERE / ("production-from-" + basis + ".patch")
    path.write_text(text)
    patches[path.name] = sha(text.encode())
    with tempfile.TemporaryDirectory(prefix="patch-check-", dir=HERE) as temp:
        temp = Path(temp)
        (temp / "10_scripts").mkdir()
        for name in final:
            baseline = root / "10_scripts" / name
            if basis == "r2" and not baseline.exists() and name == "research_development_publication.py":
                baseline = SNAPSHOT / "10_scripts" / name
            if baseline.exists():
                shutil.copyfile(baseline, temp / "10_scripts" / name)
        subprocess.run(["git", "init", "-q", str(temp)], check=True, capture_output=True)
        check = subprocess.run(["git", "apply", "--check", str(path)], cwd=temp,
                               capture_output=True, text=True)
        if check.returncode == 0:
            subprocess.run(["git", "apply", str(path)], cwd=temp, check=True, capture_output=True)
            assert all((temp / "10_scripts" / name).read_bytes() == src.read_bytes()
                       for name, src in final.items()), "patch_readback_mismatch"
        patch_checks.append({"basis": basis, "exit_code": check.returncode,
                             "stderr": check.stderr, "exact_readback": check.returncode == 0})
frozen = HERE / "frozen-ae5e76d9-from-r2.patch"
assert sha(frozen.read_bytes()) == "98f38be356fcaf5f6024f928c49a326d0a7040449d595c2175620229d8dc4714"
with tempfile.TemporaryDirectory(prefix="predecessor-delta-", dir=HERE) as temp:
    temp = Path(temp)
    (temp / "10_scripts").mkdir()
    for name in final:
        baseline = R2 / "10_scripts" / name
        if not baseline.exists() and name == "research_development_publication.py":
            baseline = SNAPSHOT / "10_scripts" / name
        if baseline.exists():
            shutil.copyfile(baseline, temp / "10_scripts" / name)
    subprocess.run(["git", "init", "-q", str(temp)], check=True, capture_output=True)
    subprocess.run(["git", "apply", str(frozen)], cwd=temp, check=True, capture_output=True)
    assert sha((temp / "10_scripts/research_development_finite_allocation.py").read_bytes()) == "ae5e76d9efce6291b17c043ff9ae1de1ff84912c22c8089c379d8097f912fdda"
    parts, changed = [], []
    for name, target in sorted(final.items()):
        old = (temp / "10_scripts" / name).read_bytes()
        new = target.read_bytes()
        if old != new:
            changed.append(name)
            parts.append("".join(difflib.unified_diff(old.decode().splitlines(True),
                new.decode().splitlines(True), fromfile="a/10_scripts/" + name,
                tofile="b/10_scripts/" + name)))
    assert set(changed) == {"research_development_finite_allocation.py", "research_development_supply.py"}
    path = HERE / "production-from-ae5e76d9.patch"
    path.write_text("".join(parts))
    patches[path.name] = sha(path.read_bytes())
    subprocess.run(["git", "apply", "--check", str(path)], cwd=temp, check=True, capture_output=True)
    subprocess.run(["git", "apply", str(path)], cwd=temp, check=True, capture_output=True)
    assert all((temp / "10_scripts" / name).read_bytes() == src.read_bytes() for name, src in final.items())
    patch_checks.append(dict(basis="ae5e76d9", exit_code=0, exact_readback=True, changed=changed))
result = dict(status="LOCAL_CANDIDATE_TESTS_ONLY_NOT_ACCEPTANCE",
    interpreter=sys.version, executable=sys.executable, actual53_verified_files=53,
    actual53_snapshot_sha256=sha((SNAPSHOT / "snapshot.json").read_bytes()),
    tests=tests, changes=rows, patches=patches, patch_checks=patch_checks,
    protected_sources_unchanged=True,
    network_api_model_dispatch_calls=0, actual_grants_created=0, signatures_created=0,
    old07_original_root_replay_rerun=False,
    limits=["Positive authority/material/old07 custody are named test doubles.",
            "Fresh-process source tests use real pinned descriptors and mocked acceptance only.",
            "No valid Hermes decision/signature or live Hub qualification is claimed."])
(HERE / "verification.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
print(json.dumps({"tests": tests, "patches": patches, "patch_checks": patch_checks}, indent=2))
sys.exit(0 if all(row["exit_code"] == 0 for row in tests + patch_checks) else 1)
