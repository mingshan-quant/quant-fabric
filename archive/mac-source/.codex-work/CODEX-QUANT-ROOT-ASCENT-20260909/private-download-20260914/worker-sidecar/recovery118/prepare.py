"""Mechanical 118->117 overlay; writes only this new local recovery directory."""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import re

H = Path(__file__).resolve().parent
N = H.parents[1]
M = N.parent
PREV = M / "live-preflight-20260913/worker/post-activation-recovery117"
PUB = N / "publication118-final/publish_worker_v118.py"
GATE = N / "source/10_scripts/worker_dispatch_gate.py"
API = N / "hub/candidate/06_services/cloud-hub-api/main.py"
MONITOR = M / "integrated-20260912/monitor-fix/manifest_version_check.py"
ROOT_SHA = "ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d"
TX_SHA = "a6800aa1db0ae1dc3ae0b5f8fe851002312d0c834667c1b0ad93004a7fc801aa"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, text):
    assert path.parent == H
    with path.open("x", encoding="utf-8") as stream:
        stream.write(text)


def main():
    publication = N / "publication118-final/live-publication-transport.json"
    live = json.loads(publication.read_bytes())
    assert live["publication"]["transaction_sha256"] == TX_SHA
    assert live["publication"]["current_root_sha256"] == ROOT_SHA
    old_helper = (PREV / "post_activation_rollback.py").read_text()
    helper = old_helper.replace("117->116", "118->117")
    helper = re.sub(r'PUBLISHERS = \{.*?\n\}',
        'PUBLISHERS = {\n    118: ("publication118-final/publish_worker_v118.py",\n'
        '          "' + sha(PUB) + '"),\n}', helper, count=1, flags=re.S)
    helper = re.sub(r'GATE_SHA256 = "[a-f0-9]+"',
        'GATE_SHA256 = "' + sha(GATE) + '"', helper, count=1)
    functions = lambda text: {n.name: ast.dump(n) for n in ast.parse(text).body
                              if isinstance(n, ast.FunctionDef)}
    assert functions(old_helper) == functions(helper)
    old_test = (PREV / "test_recovery.py").read_text()
    test = old_test.replace("117", "__FROM_VERSION__").replace("116", "117").replace("__FROM_VERSION__", "118")
    test = test.replace('OLD = D / "paired-readiness-20260913/publication117/worker-v117"',
                        'OLD = D / "live-preflight-20260913/publication117/worker-v117"')
    test = test.replace('GATE = C / "preimage/10_scripts/worker_dispatch_gate.py"',
                        'GATE = C / "source/10_scripts/worker_dispatch_gate.py"')
    test = re.sub(r'API_SHA = "[a-f0-9]+"', 'API_SHA = "' + sha(API) + '"', test)
    test = re.sub(r'MONITOR_SHA = "[a-f0-9]+"', 'MONITOR_SHA = "' + sha(MONITOR) + '"', test)
    test = test.replace('CHANGED = {"local_worker_client.py", "qf_paired_worker.py"}',
        'CHANGED = {"local_worker_client.py", "qf_paired_worker.py", "qf_research_artifact_transport.py"}')
    test = test.replace('LEGACY_RECOVERY = D / "paired-readiness-20260913/worker/post-activation-recovery"',
        'LEGACY_RECOVERY = D / "live-preflight-20260913/worker/post-activation-recovery117"')
    test = test.replace('self.assertNotIn("paired_live_preflight_v1", legacy.capabilities())',
                        'self.assertIn("paired_live_preflight_v1", legacy.capabilities())')
    # Use each release's actual capability method with its own version constant.
    needle = '        self.assertEqual(self.active.members["WorkerHost.ps1"], self.old.members["WorkerHost.ps1"])'
    assert needle in test
    test = test.replace(needle, needle + '''
        for release in (self.active, self.old):
            capability = original_functions(release.members[self.pub.CLIENT], {"capabilities"},
                {"VERSION": f"1.1.23.{release.version}",
                 "normalize_worker_version": lambda v: str(v).lstrip("Vv")}, True)["capabilities"]
            probe = type("CapabilityProbe", (), {
                "capabilities": capability,
                "_verified_release_manifest_runtime_capabilities": lambda self: []})()
            self.assertIn("paired_live_preflight_v1", probe.capabilities())''')
    test = test.replace('    adapted = {"publisher", "verify_task"}', '    adapted = set()')
    patches = []
    for name, old, new in (("post_activation_rollback.py", old_helper, helper),
                           ("test_recovery.py", old_test, test)):
        compile(new, name, "exec")
        save(H / name, new)
        patches.extend(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
            fromfile="previous117/" + name, tofile="recovery118/" + name))
    save(H / "adaptation.patch", "".join(patches))
    inputs = [PREV / name for name in ("post_activation_rollback.py", "test_recovery.py", "RECOVERY_MANIFEST.json")]
    inputs += [PUB, GATE, API, MONITOR, N / "publication118-final/build-receipt.json", publication]
    save(H / "source-preimage.json", json.dumps({
        "input_hashes": {str(p): sha(p) for p in inputs},
        "helper_function_bodies_unchanged": True, "mechanical_pair": [118, 117],
        "publication_root_sha256": ROOT_SHA, "publication_transaction_sha256": TX_SHA,
        "pin_scope": "LOCALLY_CAPTURED_OFFICIAL_PUBLICATION_NOT_NEW_REMOTE_READ",
        "test_adaptations": ["published118 pins/current gate/API snapshots",
            "26->26 members, three changed, no added or removed",
            "both118 and restored117 preflight capability true with respective VERSION",
            "all helper functions AST-identical"],
        "production_actions": False}, indent=2) + "\n")
    print(json.dumps({"prepared": True, "helper_sha256": sha(H / "post_activation_rollback.py"),
        "publisher_sha256": sha(PUB), "gate_sha256": sha(GATE), "helper_function_bodies_unchanged": True}))


if __name__ == "__main__":
    main()
