"""Exact Hub bindings. Existing accepted loader bytes are never duplicated."""
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
R4 = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4')
BASE = R4.parent.parent
PAYLOAD = R4/'transport-initial-r12/transport-qualified-r1'
REVIEW = R4/'transport-initial-r12/transport-qualified-r2'
CAS_PATH = R4/'loader-integration-r1/prewrite_r14.py'
FACTORY_PATH = R4/'loader-integration-r1/installed_sources34.py'
CAS_SHA = 'ca15df1fbaf50418a4221d49e152425b47ddd830b80be5f26d209e18c987deab'
FACTORY_SHA = 'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def'
EXTERNAL_CODE = {
    str(CAS_PATH): CAS_SHA,
    str(FACTORY_PATH): FACTORY_SHA,
    str(R4/'deployment/deploy.py'): '00f05b65fb58a7bedf9b08a882b060c369c9a49ccec3fa35f58385a24bad012e',
    str(R4/'pending-consumer-r8/deployment/common.py'): '0877d9977c39d49300d6a92ad1ac344ba22aa7a8be71a8205a194435a69663a3',
    str(BASE/'rollout-r18/deploy_accepted.py'): '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73',
    str(BASE/'layout-resume-r24/deploy_accepted.py'): '1db585acab20a92ea7434bf071f043ac1003c1256442c71508f25ffe021f3a45',
    str(BASE/'rollout-r18/retained/deploy_accepted.py'): '2565b1c8f6f1b108313e9724cc7db698f2278bbb7e304526dc22589973ef25fa',
    str(BASE/'rollout-r18/retained/legacy_terminal_guard.py'): '63ad6614908e757bf8a644da4deb4e1d5826f824ba380d9c86cf46bc61a654ef',
}
RETAINED_DEPLOY_SHA = 'e197695d68598bc1cf8381fb862043188fb09c482a5897d46d49b7ac2510e784'
PAYLOAD_FILES = (
    'qualified_deploy.py','candidate/pending_decision_adapter.py',
    'candidate/research_development_supply.py','candidate/research_material_projection.py','candidate/research_supply_migration.py',
    'review-v2/assembly-plan.json','review-v2/consumer_migration_scope.json','review-v2/consumer_owner_scope.json',
    'review-v2/consumer_version.json','review-v2/proposal_interface.json','review-v2/material_contract.json',
    'launchers-v2/run.sh','launchers-v2/run-tls.sh','launchers-v2/quant-fabric-research-observer','launchers-v2/consumer-migration.conf',
)


def require(ok, why):
    if not ok:
        raise ValueError('transport_mapping:' + why)


def read(root, relative, pin=None):
    p = Path(relative)
    require(not p.is_absolute() and '..' not in p.parts, 'relative_path')
    path = root/p
    require(path.resolve() == path and path.is_file(), 'physical_missing:' + str(p))
    with path.open('rb') as stream:
        body = stream.read(2097153)
    require(len(body) <= 2097152, 'bounded_read')
    require(pin is None or hashlib.sha256(body).hexdigest() == pin, 'pin:' + str(p))
    return body


def target(root, absolute):
    p = Path(absolute)
    require(p.is_absolute() and '..' not in p.parts, 'absolute_target')
    return root/p.relative_to(ROOT) if p.is_relative_to(ROOT) else p


def target_bytes(path):
    require(path.is_absolute() and path.resolve()==path and path.is_file(),'physical_target')
    with path.open('rb') as stream:
        body=stream.read(2097153)
    require(len(body)<=2097152,'target_read_bound')
    return body


def index(root):
    value = json.loads(read(root, REVIEW/'source-index.json'))
    require(value['schema_version'] == 'source24_actual_hub_mapping_v2'
            and value['payload_namespace'] == str(PAYLOAD)
            and value['review_namespace'] == str(REVIEW)
            and value['existing_code'] == EXTERNAL_CODE, 'exact_mapping')
    rows = value['runtime_owned_files']
    expected={str(PAYLOAD/p) for p in PAYLOAD_FILES}|{str(REVIEW/p) for p in ('qualified_deploy.py','bindings.py','runtime_plan.py')}
    require(len(rows) == 18 and {r['hub_path'] for r in rows} == expected, 'unique_runtime_members')
    return value


def signed_paths(root, manifest):
    """Called after original acceptance; every executable mapping is signed."""
    value = index(root)
    expected = dict(EXTERNAL_CODE)
    expected.update({r['hub_path']: r['sha256'] for r in value['runtime_owned_files']})
    expected[str(REVIEW/'source-index.json')] = hashlib.sha256(read(root, REVIEW/'source-index.json')).hexdigest()
    rows = manifest['files']
    for path, pin in expected.items():
        found = [r for r in rows if r['path'] == path]
        require(len(found) == 1 and found[0]['sha256'] == pin, 'signed_actual_path:' + path)
        read(root, path, pin)
    return [Path(p) for p in expected]
