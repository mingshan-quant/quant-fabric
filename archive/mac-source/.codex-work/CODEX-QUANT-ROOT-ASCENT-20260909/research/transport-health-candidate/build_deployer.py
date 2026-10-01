"""Emit a local apply_patch bundle derived from the exact prior deployer."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / 'deploy_api_pin_guard.py'
PRIOR_SHA = '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
BASE = '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
CANDIDATE = 'f91c7403442b8e071b1723b77cde010ee6dbd94d276f917d37710c179ed07e53'
PROOF = '440acd99ea35810fa7e19e785b0f212f434c3d723b5e5061255a21e7588d8d2c'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compose():
    original = PRIOR.read_bytes()
    assert sha(original) == PRIOR_SHA
    assert sha((HERE / 'candidate_main.py').read_bytes()) == CANDIDATE
    assert sha((HERE / 'TEST_RECEIPT.json').read_bytes()) == PROOF
    source = original.decode()
    tree = ast.parse(source)
    ready = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'ready_health')
    lines = source.splitlines(True)
    lines[ready.lineno - 1:ready.end_lineno] = [(HERE / 'deployer_budget.py').read_text()]
    source = ''.join(lines)
    edits = [
        ('"""Task-pin guard transition using the tested source-bound API deployer."""',
         '"""Main-owned HTTP diagnostic transition; exact 269d API rollback, no task writer."""'),
        ('import urllib.request\n', 'import urllib.request\nfrom urllib.error import HTTPError\n'),
        ("D = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research'",
         "D = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/transport-health-candidate'"),
        ("BASE = 'ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780'",
         "BASE = '" + BASE + "'\nCANDIDATE = '" + CANDIDATE + "'\nPROOF = '" + PROOF + "'"),
        ('    args = parser.parse_args()\n',
         "    args = parser.parse_args()\n    require(args.candidate_sha256 == CANDIDATE and args.proof_sha256 == PROOF, 'frozen_delivery_CAS')\n"),
        ('    before, smoke = services(), health()\n', '    before, smoke = services(), ready_health()\n'),
        ("        digest = record(operation / 'RECEIPT.json', receipt)\n",
         "        require(sha((ROOT / '00_root_seed/current_root_package.json').read_bytes()) == POINTER, 'root_pointer_changed')\n"
         "        receipt['root_pointer_unchanged'] = True\n"
         "        digest = record(operation / 'RECEIPT.json', receipt)\n"),
        ("                require(sha(LIVE.read_bytes()) == BASE and metadata(LIVE) == info, 'restore_identity')\n",
         "                require(sha(LIVE.read_bytes()) == BASE and metadata(LIVE) == info, 'restore_identity')\n"
         "                require(sha((ROOT / '00_root_seed/current_root_package.json').read_bytes()) == POINTER, 'root_pointer_changed')\n"
         "                receipt['root_pointer_unchanged'] = True\n"),
    ]
    for before, after in edits:
        assert source.count(before) == 1, 'ambiguous_deployer_anchor'
        source = source.replace(before, after, 1)
    ast.parse(source)
    assert 'ee31e46' not in source
    return original.decode(), source


if __name__ == '__main__':
    original, source = compose()
    patch = ''.join(difflib.unified_diff(original.splitlines(True), source.splitlines(True),
        fromfile='a/deploy_api_pin_guard.py', tofile='b/deploy_http_health.py'))
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'status': 'LOCAL_STAGED_ONLY',
        'prior_deployer_sha256': PRIOR_SHA, 'deployer_sha256': sha(source.encode()),
        'deployer_patch_sha256': sha(patch.encode()), 'restore_api_sha256': BASE,
        'candidate_api_sha256': CANDIDATE, 'api_behavior_proof_sha256': PROOF,
        'health_phase_wall_budget_seconds': 30, 'live_calls': 0}
    print('*** Begin Patch')
    for name, raw in (('deploy_http_health.py', source), ('deployer.patch', patch),
                      ('DEPLOYER_BUILD.json', json.dumps(receipt, indent=2) + '\n')):
        print('*** Add File: ' + str(HERE / name))
        print('\n'.join('+' + line for line in raw.splitlines()))
    print('*** End Patch')
