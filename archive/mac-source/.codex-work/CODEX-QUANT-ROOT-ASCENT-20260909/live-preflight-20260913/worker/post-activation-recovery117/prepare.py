"""Mechanical117->116 adaptation of the previously tested recovery protocol."""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import re

H = Path(__file__).resolve().parent
N = H.parents[1]
M = N.parent
PREV = M / "paired-readiness-20260913/worker/post-activation-recovery"
PUB = N / "publication117/publish_worker_v117.py"
GATE = N / "preimage/10_scripts/worker_dispatch_gate.py"
API = N / "hub/candidate/06_services/cloud-hub-api/main.py"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, text):
    with p.open("x", encoding="utf-8") as f:
        f.write(text)


def main():
    helper = (PREV / "post_activation_rollback.py").read_text()
    helper = helper.replace("116->115", "117->116").replace("116: (\"publication116/publish_worker_v116.py\"",
        "117: (\"publication117/publish_worker_v117.py\"")
    helper = helper.replace("e587f5a81f0b5c50fd65a9163fecde42bd1d2ee32dd70d79a6577b0446a193b7", sha(PUB))
    helper = re.sub(r'GATE_SHA256 = "[a-f0-9]+"', 'GATE_SHA256 = "' + sha(GATE) + '"', helper)
    oldtest = (PREV / "test_recovery.py").read_text()
    test = oldtest.replace("116", "__FROM_VERSION__").replace("115", "116").replace("__FROM_VERSION__", "117")
    test = test.replace('OLD = D / "research-operating-20260913/publication116/worker-v116"',
        'OLD = D / "paired-readiness-20260913/publication116/worker-v116"')
    test = test.replace('GATE = C / "routes/candidate/10_scripts/worker_dispatch_gate.py"',
        'GATE = C / "preimage/10_scripts/worker_dispatch_gate.py"')
    test = test.replace('API = C / "routes/candidate/06_services/cloud-hub-api/main.py"',
        'API = C / "hub/candidate/06_services/cloud-hub-api/main.py"')
    test = re.sub(r'API_SHA = "[a-f0-9]+"', 'API_SHA = "' + sha(API) + '"', test)
    monitor = M / "integrated-20260912/monitor-fix/manifest_version_check.py"
    test = re.sub(r'MONITOR_SHA = "[a-f0-9]+"', 'MONITOR_SHA = "' + sha(monitor) + '"', test)
    test = test.replace('CHANGED = {"local_worker_client.py"}', 'CHANGED = {"local_worker_client.py", "qf_paired_worker.py"}')
    test = test.replace('ADDED = {"qf_paired_readiness.py", "qf_paired_readiness_synthetic.json"}', 'ADDED = set()')
    test = test.replace('LEGACY_RECOVERY = D / "research-operating-20260913/recovery116"',
        'LEGACY_RECOVERY = D / "paired-readiness-20260913/worker/post-activation-recovery"')
    test = test.replace('(24, 26)', '(26, 26)').replace('"source_member_counts": [26, 24]', '"source_member_counts": [26, 26]')
    test = test.replace('self.assertNotIn("worker_paired_readiness", legacy.supported_task_types())',
        'self.assertIn("worker_paired_readiness", legacy.supported_task_types())')
    # Retain116 readiness behavior and explicitly verify the117-only cap is gone.
    test = test.replace('"_manifest_identity_hash", "supported_task_types"}',
        '"_manifest_identity_hash", "supported_task_types", "capabilities"}')
    test = test.replace('self.assertIn("worker_paired_readiness", legacy.supported_task_types())',
        'legacy._verified_release_manifest_runtime_capabilities = lambda: []\n        self.assertNotIn("paired_live_preflight_v1", legacy.capabilities())\n        self.assertIn("worker_paired_readiness", legacy.supported_task_types())')
    for name, text in (("post_activation_rollback.py", helper), ("test_recovery.py", test)):
        compile(text, name, "exec")
        save(H / name, text)
    functions = lambda text: {n.name: ast.dump(n) for n in ast.parse(text).body if isinstance(n, ast.FunctionDef)}
    assert functions(helper) == functions((PREV / "post_activation_rollback.py").read_text())
    save(H / "adaptation.patch", "".join(difflib.unified_diff(oldtest.splitlines(True), test.splitlines(True),
        fromfile="previous/test_recovery.py", tofile="117/test_recovery.py")))
    inputs = [PREV / "post_activation_rollback.py", PREV / "test_recovery.py", PREV / "RECOVERY_MANIFEST.json",
              PUB, GATE, API, monitor, N / "publication117/build-receipt.json",
              N / "publication117/live-publication-transport.json"]
    save(H / "source-preimage.json", json.dumps({"input_hashes": {str(p): sha(p) for p in inputs},
        "helper_function_bodies_unchanged": True, "mechanical_pair": [117, 116],
        "test_adaptations": ["version pair and actual publisher/gate/API pins", "26->26 same inventory with2changed members",
                             "116 retains readiness;117-only preflight capability absent after downgrade"],
        "production_actions": False}, indent=2) + "\n")


if __name__ == "__main__":
    main()
