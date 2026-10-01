"""Main-only release of its attended fence after actual scoped acceptance."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HUB = BASE / 'r71-integration'
TARGET = HUB / 'observed-history-r5b'
CONTROL = HUB / 'governance-site-r4/main-owner-history-r5b-20260928'
MANIFEST_SHA = 'b13ef3b667ecfc78ea4390667ac831dcb5274810184739ebae287fb6bd76d054'
PINS = {
    'research_program_controller.py': '5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b',
    'research_development_supply.py': '2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert not (CONTROL / 'resolution.json').exists() and not (CONTROL / 'release.json').exists()
    owner = json.loads((CONTROL / 'owner.json').read_bytes())
    assert owner['pid'] == 2397875
    assert owner['window']['sha256'] == 'c8b729f4e4c570d1107de52c84932354c346346ce5bc603313b4ed33806e0f4b'
    for lock in owner['locks']:
        st = (Path('/proc') / str(owner['pid']) / 'fd' / str(lock['fd'])).stat()
        assert (st.st_dev, st.st_ino) == (lock['dev'], lock['ino'])
    manifest = TARGET / 'frozen-manifest.json'
    assert sha(manifest) == MANIFEST_SHA
    rows = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
    matches = [row for row in rows if row.get('manifest_sha256') == MANIFEST_SHA]
    assert len(matches) == 1
    row = matches[0]
    assert row['canonical_accepted'] is True and row['canonical_revalidation_required'] is False
    assert row['canonical_decision'] in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
    signature_path = Path(row['acceptance_evidence_path'])
    assert signature_path.parent == ROOT / '15_hub_acceptance'
    assert sha(signature_path) == row['acceptance_evidence_sha256']
    signature = json.loads(signature_path.read_bytes())
    assert signature['manifest_sha256'] == MANIFEST_SHA
    assert signature['reviewed_by'] == 'cloud-hub-01 / Hermes'
    assert signature['decision'] == row['canonical_decision']
    for name, expected in PINS.items():
        assert sha(ROOT / '10_scripts' / name) == expected
    qualified = json.loads((TARGET / 'window-01/qualification.json').read_bytes())
    assert qualified['after'] == PINS and qualified['actual_rollback_tested'] is True
    helper = BASE / 'site_window_checked.py'
    assert sha(helper) == '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
    spec = importlib.util.spec_from_file_location('original_site', helper)
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    services = site.services()
    assert all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1 for v in services.values())
    active = site.active_tasks()
    assert not active
    result = {'utc': datetime.now(timezone.utc).isoformat(), 'owner': owner,
              'state': 'QUALIFIED_FINAL', 'actual_production_pins': PINS,
              'services': services, 'active_tasks': active, 'registry_readback': row,
              'signature_path': str(signature_path), 'signature_sha256': sha(signature_path),
              'actual_rollback_receipt': str(TARGET / 'window-01/qualification.json'),
              'economic_acceptance': False, 'builder_self_acceptance': False,
              'action': 'release only Main deployment fence; original scheduler resumes'}
    evidence = TARGET / 'main-final-resolution.json'
    save(evidence, result)
    save(CONTROL / 'resolution.json', {'owner': owner,
         'action': 'RELEASE_AFTER_MAIN_RESOLUTION', 'state': 'QUALIFIED_FINAL',
         'evidence': {'path': str(evidence), 'sha256': sha(evidence)}})
    os.kill(owner['pid'], signal.SIGUSR1)
    print(json.dumps({'resolution': str(evidence), 'sha256': sha(evidence),
                      'signal_sent_to_parent': owner['pid'], 'release_must_be_read_back': True}))


if __name__ == '__main__':
    main()
