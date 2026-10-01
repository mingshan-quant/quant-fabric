"""Hash this local recovery handoff and the reused read-only evidence."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE.parent


def entry(path, base):
    raw = path.read_bytes()
    return {"path": str(path.relative_to(base)), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


if __name__ == '__main__':
    refs = ["worker-publication/delivery-v122.json",
            "worker-publication/test-evidence/20260919T203343.906862Z/receipt.json",
            "worker-publication/targets/v122/publish_worker_v122.py",
            "native-tests-f7f7bf0bede36f56.json", "supply-materializer/delivery-manifest.json",
            "supply-materializer/test-results.json", "operations-deployment.json", "supply-install.json",
            "supply-policy-path-correction.json", "base-source-reconciliation.json", "worker122-publish-r2.json",
            "supply-frozen-r2/research_development_supply.py", "supply-frozen-r2/research_development_supply_contract.py",
            "supply-frozen-r2/research_program_controller.py", "source/10_scripts/development_economic_interpretation.py",
            "source/10_scripts/deterministic_hypothesis_dsl.py", "supply-tests/test_contract.py"]
    facts = json.loads((HERE / 'fresh-preimages.json').read_bytes())
    result = {"schema_version": "continuation_recovery_handoff_v1", "generated_at": datetime.now(timezone.utc).isoformat(),
              "status": "BUILDER_READY_FOR_MAIN_INTEGRATION", "independent_acceptance": False,
              "production_writes": 0, "real_rollback": False, "dispatch": False, "model_calls": 0,
              "economic_evidence_delta": 0, "fresh_readonly_cutoff": facts['at'],
              "tests": json.loads((HERE / 'tests.json').read_bytes()),
              "files": [entry(p, HERE) for p in sorted(HERE.iterdir()) if p.is_file() and p.name not in ('manifest.json',)],
              "reused_evidence": [entry(C / name, C) for name in refs],
              "extra_import_dependencies": [entry(C.parent / 'research-input/snapshot/10_scripts' / n, C.parent)
                    for n in ('research_program_recovery.py', 'strategy_compatibility.py')],
              "gaps": ["Real Windows post-activation rollback unexecuted; Hub pointer/ZIP restore is not proof",
                       "Post-activation code downgrade requires current-consumer compatibility at recovery time"],
              "next_consumer": "Main CONTINUATION-01 finalfreeze then independent Hermes acceptance"}
    raw = (json.dumps(result, indent=2, sort_keys=True) + '\n').encode()
    (HERE / 'manifest.json').write_bytes(raw)
    print(json.dumps({'path':str(HERE / 'manifest.json'), 'sha256':hashlib.sha256(raw).hexdigest(), 'tests':result['tests']['tests']}))
