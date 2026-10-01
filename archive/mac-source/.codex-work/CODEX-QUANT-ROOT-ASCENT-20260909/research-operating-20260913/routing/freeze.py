"""Build one local-only integration patch/manifest; no publication side effects."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

B = Path(__file__).resolve().parent
BASE = 'e55994cd25bed0bbfd25f32d6cbdd67f2fe83a474e9d217763ca7324921ca9db'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
old = (B / 'preimage/deepseek_harness_canary.py').read_bytes()
new = (B / 'deepseek_harness_canary.py').read_bytes()
assert sha(old) == BASE
readback = json.loads((B / 'package-readback.json').read_bytes())
assert readback['helper_sha256'] == BASE
tests = json.loads((B / 'test-results.json').read_bytes())
assert tests['helper_sha256'] == sha(new)
assert tests['tests_run'] >= 80 and not tests['failures'] and not tests['errors']
before, after = ast.parse(old), ast.parse(new)
fn = lambda tree: {n.name: ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
f1, f2 = fn(before), fn(after)
unchanged = [k for k in f1 if k != 'effective_routing_attestation']
assert all(f1[k] == f2[k] for k in unchanged)
patch = ''.join(difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                                   fromfile='a/deepseek_harness_canary.py', tofile='b/deepseek_harness_canary.py'))
(B / 'helper.patch').write_text(patch)
proof = []
with tempfile.TemporaryDirectory(dir=B / 'test-runtime') as td:
    target = Path(td) / 'deepseek_harness_canary.py'
    target.write_bytes(old)
    for name, args, expected in [('apply', [], new), ('reverse_restore', ['-R'], old)]:
        p = subprocess.run(['patch', '--batch', '-p1', *args, '-i', str(B / 'helper.patch')],
                           cwd=td, text=True, capture_output=True, timeout=15)
        assert p.returncode == 0, p.stderr
        assert target.read_bytes() == expected
        compile(target.read_bytes(), str(target), 'exec')
        proof.append({'operation': name, 'exit_code': p.returncode, 'stdout': p.stdout,
                      'sha256': sha(target.read_bytes()), 'byte_match': True})
(B / 'restore-proof.json').write_text(json.dumps({'scope': 'LOCAL_STAGING_ONLY', 'patch': proof,
    'preimage_behavior': 'exact old wrapper replay in test_identity: missing adjacent Node rejected before subprocess',
    'unchanged_old_functions': unchanged}, indent=2) + '\n')
files = ['deepseek_harness_canary.py', 'preimage/deepseek_harness_canary.py',
         'helper.patch', 'test_identity.py', 'test-results.json',
         'test-results-pre-fixture-import-correction.json', 'source-readback.json',
         'package-readback.json', 'restore-proof.json', 'INTEGRATION.md', 'freeze.py']
manifest = {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'increment': 'BOUNDED_SYSTEM_DSH_IDENTITY_STAGED_CORRECTION',
    'generated_at': datetime.now(timezone.utc).isoformat(),
    'status': 'STAGED_LOCAL_FOR_MAIN_INTEGRATION', 'base_helper_sha256': BASE,
    'candidate_helper_sha256': sha(new), 'production_changed': False,
    'windows_dispatches': 0, 'model_calls': 0, 'independent_acceptance': False,
    'changed_production_candidate_members': ['deepseek_harness_canary.py'],
    'unchanged_prior_functions': unchanged,
    'files': [{'path': n, 'bytes': (B / n).stat().st_size, 'sha256': sha((B / n).read_bytes())} for n in files],
    'excluded_from_package': ['test-runtime', 'tests', 'preimage', 'reports', 'patch'],
    'next_owner': 'Main Builder single combined Worker release and formal read-only attestation'}
(B / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'manifest_sha256': sha((B / 'manifest.json').read_bytes()),
                  'helper_sha256': sha(new), 'tests': tests['tests_run'], 'production_changed': False}))
