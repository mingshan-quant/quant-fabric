"""Fixed inputs to one code-only migration. No runtime/authority selection."""
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HB = BASE / 'r71-integration'
TARGET = HB / 'versioned-integration-r2'
FINAL = HB / 'allocation-integration-r1'
PYTHON = ROOT / '06_services/cloud-hub-api/venv/bin/python'
SUPPLY = '10_scripts/research_development_supply.py'
OLD = 'ab49e341f311292fc462db246f9c29f348a68a5ef7dfb5920af4e832e5773eae'
R2_NEW = '7326d8cd4af4ea00a41ea7bbae41fcbda77754e3aec2d972a14db0837ace13d5'
BEFORE = {
    '10_scripts/research_development_operational_allocation.py': '8873e7a591f1bbb2bffcc03d8720057966402e1a0cd5dabb9e7a39a8f3fd8436',
    '10_scripts/research_development_supply_contract.py': '1f2a2102b4278cf9caf7bde0364af9d9938872e6f8f745e410db0bc996d9e425',
    '10_scripts/research_development_publication.py': '720969e002292a186a21b8c06399e0cfe740558a297839fa048ea7723ef6c9c0',
    SUPPLY: OLD,
}
ADDITION_NAMES = {'10_scripts/research_material_contract.py', '10_scripts/research_supply_versions.py',
                  '10_scripts/research_development_finite_allocation.py'}
MATERIAL_SHA = '16bd4e5dd776d235503dcc5508d76822c365a7ca6907ef4b8ac2f26600dfdd30'
# Set once from the separately pinned manifest. Pending manifests are local-test
# inputs only and are unconditionally refused by the production entrypoint.
REPLACEMENTS, ADDITIONS = {}, {}
NEW = FINAL_PATCH = FINAL_VERIFICATION = CONSUMER_VERSION = None
RELEASE = None
R2_VERSIONS = 'f2147b5d1a3e2e680f54759a407db90789237afd0b868403ee000702a1571caf'
SNAPSHOT = '193c7d216142634a0cda7be64b95340ad29bd324b49f7c5f5e8cda9b92b27a21'
CUSTODY = '10_versions/research_supply/frozen07'
REGISTRY = '09_configs/research_programs_v1.json'
POLICY_ID = 'economic-loop-c01-governed-successor-07'
POLICY_DIR = '11_packages/research_supply/' + POLICY_ID
POLICY = POLICY_DIR + '/policy.json'
PROBE_ID = 'economic-loop-c01-finite-deploy-probe'
PROBE_DIR = '11_packages/research_supply/' + PROBE_ID
API = '06_services/cloud-hub-api/main.py'
API_SHA = 'a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167'
TRACE_SHA = '9228db87b1f8649ef2ad97156fc35358937bffdd05e4e4001b974ad5d576cfee'
H_PATH = BASE / 'site_window_checked.py'
H_SHA = '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'
G_PATH = HB / 'governance-final-r4/governance_window.py'
G_SHA = '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563'
ATOMIC_SHA = '89748b66023c25c2e391bdbb2ace6240b05ceb78f9f395ddbfec58be2cc96a9b'
REPLAY_SHA = '4ecc5bfbed27f683e01be1dfd9ff0d10046a70f1d9b9a38d515d1a8eabb1e52d'
UNITS = ['crond.service', 'quant-fabric-self-operating-daemon.service',
         'cloud-hub-api.service', 'cloud-hub-api-tls.service']
OUTER_LOCKS = [Path('/run/lock/quant-fabric-research-observer.lock'),
               ROOT / '14_ledgers/.durable_worker_autonomy_orchestrator.lock']
INNER_LOCKS = [ROOT / ('14_ledgers/.' + name + '.lock') for name in
               ('research_development_supply', 'research_program_admission', 'canonical_delivery_registry')]
RECEIPTS = {
    'before.json': 'b6efd76f1f570d982e19b47a646493ed1f33b7611dfdd21498cabcfe4bfa91d4',
    'drained.json': 'd5d7e5bdfe103163bd9cfc9dd4e15f85524df89e26b8e5463e1641e798725b11',
    'execution.json': '4def30ce1b4faf7e0d719ab5ddc7742ae0fbc036be7115c6b0f9ddd93f8f8170',
    'restoration.json': 'f5a0d482a951ebe0071727fc7b1bfacf10870aa38b71b3038376aa7ee3bbd899',
    'runtime.json': 'b334e3336219f416db823ad6cba9bef91d46dccb4bddf3e288a6537de47c1181',
    'stdout.json': '9bc0bea0001a293a6460cc22a941bfdb8d5624ad7c0196414f4a16b70f9dfab1',
    'summary.json': 'a5a200d29daa69e7e1c4170fa49274f29324ac40688beb7cbeabde52da7d4ef2',
    'stderr.txt': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
}
DESCRIPTORS = {
    'consumer.json': '54fc0e6d1ff1e8e4bbce81f5aaba8a82647e1143407b0b5ca0828878e9d20bb3',
    'interface.json': 'f326e895c039d9a03d8a6c8233192ce24e7e2bff67ad125d407d86c930558edd',
    'material.json': '719c6d65c3f5f284f7e9dfde0cfd9bd3667c7d0b65ebd01b6ba9b96c6d91b695',
}
