"""Consume the actual Actor signature through the retained canonical registry."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

from prepare import EXPECTED, ROOT, HERE, helpers, freeze

SIG = ROOT / '15_hub_acceptance/655ddf1f29a66e368c18a103afe5798cc688f8937af9f5007aa4601d2f3e8986.db5e164586fa45de9bb6bf0139846cdd.json'
SIG_SHA = 'f25aed90d40a1338a1f0a3e7d362932ad79ceb70a3fecb4ac5e7f2204a76bdfb'
MANIFEST_SHA = '88564e9a3af6425e125b06c7517dc7390c34ba3419732dc2fc4fd003e3aa91bb'

def main():
    if sys.platform != 'linux' or HERE != EXPECTED:
        raise ValueError('actual_root_only')
    P, U = helpers()
    U.require(U.sha(U.raw(SIG)) == SIG_SHA, 'actual_actor_signature')
    manifest = HERE / 'runtime-review/manifest.json'
    U.require(U.sha(U.raw(manifest)) == MANIFEST_SHA, 'same_reviewed_manifest')
    sig = json.loads(U.raw(SIG))
    U.require(sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
              and sig['manifest_path'] == str(manifest)
              and sig['manifest_sha256'] == MANIFEST_SHA
              and sig['decision'] == 'ACCEPTED_WITH_NOTES', 'actor_scope')
    path = ROOT / '10_scripts/canonical_delivery_registry.py'
    U.require(hashlib.sha256(path.read_bytes()).hexdigest() ==
              'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff', 'registry_pin')
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location('_r35_actual_registry', path)
    registry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(registry)
    state = registry.refresh()
    rows = [r for r in state['deliveries'] if
            r.get('delivery_identity') == sig['delivery_identity'] and
            r.get('manifest_sha256') == MANIFEST_SHA]
    U.require(len(rows) == 1 and rows[0].get('canonical_accepted') is True
              and rows[0].get('acceptance_evidence_sha256') == SIG_SHA,
              'actual_unique_registry_consumption')
    event_path = HERE / 'runtime-accepted/registry-event.json'
    freeze(U, event_path, rows[0])
    actor_path = HERE / 'runtime-accepted/actor-receipt.json'
    freeze(U, actor_path, dict(schema_version='research_supply_migration_acceptance_v1',
                             signature=U.ref(SIG), registry_readback=U.ref(event_path)))
    P.accepted(U, actor_path, U.sha(U.raw(actor_path)), manifest)
    print(json.dumps(dict(actor_receipt=U.ref(actor_path),
                          registry_event_id=rows[0]['event_id'], runtime_scope_accepted=True,
                          production_deployed=True, economic_acceptance=False)))

if __name__ == '__main__':
    main()
