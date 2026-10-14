"""Build the bounded API producer profile from verified live preimages."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).absolute().parent
PRE = HERE / "api-preimage"
OUT = HERE / "api-candidate"
ROOT = Path("/opt/quant-fabric")
MAIN = str(ROOT / "06_services/cloud-hub-api/main.py")
OLD_MAIN = "5c897a45dcb89cbf2a04b8f4010c251088533df3141fda3991e6ec7ee7b0f0d6"
NEW_MAIN = "9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def write(name, raw):
    target = OUT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(raw)


def imports(raw, pins):
    actual = set()
    for node in ast.walk(ast.parse(raw)):
        names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module else
                 [n.name for n in node.names] if isinstance(node, ast.Import) else [])
        for name in names:
            parts = name.split(".")
            for length in range(1, len(parts) + 1):
                prefix = "/".join(parts[:length])
                actual.update(p for p in (prefix + ".py", prefix + "/__init__.py") if p in pins)
    return sorted(actual)


def forward_owner(name):
    raw = (PRE / name).read_bytes()
    value = json.loads(raw)
    assert value["entrypoints"][MAIN] == OLD_MAIN
    assert value["import_modules"]["main"] == {"path": MAIN, "sha256": OLD_MAIN}
    value["entrypoints"][MAIN] = NEW_MAIN
    value["import_modules"]["main"]["sha256"] = NEW_MAIN
    output = encoded(value)
    filename = "owners/" + digest(output) + ".json"
    write(filename, output)
    return {"path": str(ROOT / "11_packages/research_supply/api-finite-effect-20261014" / filename),
            "sha256": digest(output), "local": filename, "preimage_sha256": digest(raw)}


def replace_once(text, before, after):
    assert text.count(before) == 1, before
    return text.replace(before, after, 1)


def forward_owner_argument(text, owner):
    match = re.search(r"--owner-scope (\S+) --owner-scope-sha256 ([0-9a-f]{64})", text)
    assert match and match.group(2) == owner["preimage_sha256"]
    return replace_once(text, match.group(0),
                        "--owner-scope " + owner["path"] + " --owner-scope-sha256 " + owner["sha256"])


def main():
    assert digest((PRE / "main.py").read_bytes()) == OLD_MAIN
    assert digest((OUT / "main.py").read_bytes()) == NEW_MAIN
    profile = json.loads((PRE / "profile.json").read_bytes())
    original = copy.deepcopy(profile)
    members = json.loads((HERE / "runtime277/metadata/d-positive-operational-assembly-v6/INSTALL_PLAN_FINAL_R6.json").read_bytes())["API_new_runtime_members"]
    for item in members:
        raw = (OUT / item["target"]).read_bytes()
        assert len(raw) == item["size_bytes"] and digest(raw) == item["sha256"]
        assert item["target"] not in profile["profiles"]["result"]
        profile["profiles"]["result"][item["target"]] = item["sha256"]
    pins = {n: p for group in profile["profiles"].values() for n, p in group.items()}
    for item in members:
        profile["dependencies"][item["target"]] = imports((OUT / item["target"]).read_bytes(), pins)
    content = json.dumps({"profiles": profile["profiles"], "dependencies": profile["dependencies"]},
                         sort_keys=True, separators=(",", ":")).encode()
    profile_id = digest(content)
    profile["source_directory"] = "11_packages/research_supply/run-source-" + profile_id + "/runtime"
    assert all(1 <= len(group) <= 32 for group in profile["profiles"].values())
    assert profile["profiles"]["control"] == original["profiles"]["control"]
    assert profile["profiles"]["material"] == original["profiles"]["material"]
    old_pins = {n: p for group in original["profiles"].values() for n, p in group.items()}
    assert all(pins[n] == p for n, p in old_pins.items())
    total = 0
    runtime_rows = []
    for name, pin in pins.items():
        raw = ((PRE / "runtime" / name) if name in old_pins else (OUT / name)).read_bytes()
        assert digest(raw) == pin and len(raw) <= 524288
        assert imports(raw, pins) == profile["dependencies"][name]
        total += len(raw)
        write("run/runtime/" + name, raw)
        runtime_rows.append({"path": name, "sha256": pin, "bytes": len(raw)})
    assert total <= 4194304
    profile_raw = encoded(profile)
    write("run/profile.json", profile_raw)
    owner = forward_owner("consumer_owner_scope.json")
    observer_owner = forward_owner("observer_owner_scope.json")
    run_dir = str(ROOT / profile["source_directory"])
    profile_path = str(Path(run_dir).parent / "profile.json")
    run_profile = digest(profile_raw)
    launcher_rows = []
    for name in ("run.sh", "run-tls.sh", "observer.cron", "daemon-next.conf"):
        raw = (PRE / name).read_bytes()
        text = forward_owner_argument(raw.decode(), observer_owner if name == "observer.cron" else owner)
        if name.startswith("run"):
            old_dir = str(ROOT / original["source_directory"])
            text = replace_once(text, old_dir + "/research_run_bootstrap.py", run_dir + "/research_run_bootstrap.py")
            text = replace_once(text, "--profile " + str(Path(old_dir).parent / "profile.json") + " --profile-sha256 " + digest((PRE / "profile.json").read_bytes()),
                                "--profile " + profile_path + " --profile-sha256 " + run_profile)
            if name == "run.sh":
                text = replace_once(text, "--entry " + MAIN + " --entry-sha256 " + OLD_MAIN,
                                    "--entry " + str(ROOT / "06_services/cloud-hub-api/venv/bin/uvicorn") +
                                    " --entry-sha256 27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2 -- main:app --host 127.0.0.1 --port 18081 --no-server-header --log-level info")
        result = text.encode()
        write("launchers/" + name, result)
        launcher_rows.append({"name": name, "before_sha256": digest(raw), "after_sha256": digest(result), "bytes": len(result)})
    receipt = {"schema": "api_producer_run_profile_candidate_v1", "old_main_sha256": OLD_MAIN,
               "new_main_sha256": NEW_MAIN, "profile_id": profile_id, "profile_sha256": run_profile,
               "source_directory": profile["source_directory"], "roles": {k: len(v) for k, v in profile["profiles"].items()},
               "old_84_source_pins_unchanged": True, "runtime_source_bytes": total, "runtime_rows": runtime_rows,
               "owners": {"API_and_daemon_next": owner, "observer": observer_owner}, "launchers": launcher_rows,
               "role_rationale": "Three canonical effect registration/readback/current-view result producers; retained control/material sources and original 32-member role bounds.",
               "bootstrap_helper_code_changed": False, "current_daemon_restart": False,
               "source_only": True, "production_adopted": False, "grant_issued": False}
    write("RUN_CANDIDATE_RECEIPT.json", encoded(receipt))
    print(json.dumps({"status": "PREPARED", "profile_id": profile_id, "roles": receipt["roles"], "bytes": total}))


if __name__ == "__main__":
    main()
