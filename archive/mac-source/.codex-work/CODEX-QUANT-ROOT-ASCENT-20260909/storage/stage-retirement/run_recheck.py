#!/usr/bin/env python3
"""Fresh bounded read-only stage audit; all local output stays in owned storage."""
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
request = json.loads((HERE/'unique-custody-receipt.json').read_text())
source = (HERE/'audit_stage.py').read_text()
extra = r'''
import io, tarfile, contextlib, sys
capture = io.StringIO()
with contextlib.redirect_stdout(capture):
    main()
result = json.loads(capture.getvalue())
archive = Path(CUSTODY['archive'])
assert archive.stat().st_size == CUSTODY['archive_bytes']
assert hashlib.sha256(archive.read_bytes()).hexdigest() == CUSTODY['archive_sha256']
manifest = Path(CUSTODY['manifest_path'])
assert hashlib.sha256(manifest.read_bytes()).hexdigest() == CUSTODY['manifest_sha256']
with tarfile.open(str(archive), 'r:gz') as tar:
    members = tar.getmembers()
    assert len(members) == len(CUSTODY['restored_files'])
    expected = {r['relative']:r['sha256'] for r in CUSTODY['restored_files']}
    for m in members:
        assert m.isfile() and m.name in expected and m.size < 8*1024**2
        assert hashlib.sha256(tar.extractfile(m).read()).hexdigest() == expected[m.name]
result['custody_archive_verified'] = True
result['custody_missing_rows'] = [r['relative'] for r in result['rows']
    if r['custody'] == 'PRESERVE_UNIQUE_FILE' and expected.get(r['relative']) != r['stage_sha256']]
sys.path.insert(0, str(ROOT/'10_scripts'))
import pre_mutation_consumer_proof as proof
shared = proof.prove_before_mutate(STAGE, 'retire_exact_redundant_candidate',
    classification='DUPLICATE_REGENERABLE', declared_role='released_first_isolated_Hermes_candidate')
for p in shared['consumers']['processes']:
    p.pop('cmdline', None)
result['shared_pre_mutation_proof'] = shared
result['shared_proof_source_sha256'] = hashlib.sha256(Path(proof.__file__).read_bytes()).hexdigest()
refs = []
for p in sorted(REPORT.iterdir()):
    if not p.is_file() or p.is_symlink() or p.suffix not in ('.py','.sh') or p.stat().st_size > 1024**2:
        continue
    raw = p.read_bytes()
    lines = [i+1 for i,line in enumerate(raw.decode('utf-8','replace').splitlines())
             if ('candidate' in line and 'candidate_' not in line) or str(STAGE) in line]
    if lines:
        refs.append({'path':str(p),'lines':lines,'sha256':hashlib.sha256(raw).hexdigest()})
result['report_script_candidate_mentions'] = refs
unit = subprocess.run(['systemctl','show','hermes-gateway-cloud-hub.service',
    '--property=ActiveState,SubState,MainPID,NRestarts,WorkingDirectory,FragmentPath'],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
assert unit.returncode == 0
result['hermes_unit'] = dict(line.split('=',1) for line in unit.stdout.splitlines() if '=' in line)
result['fresh_decision'] = 'ELIGIBLE_FOR_EXACT_PURGE' if (shared['safe'] and result['trees_unchanged']
    and not result['custody_missing_rows'] and all(x['custody']=='PRESERVE_UNIQUE_FILE' for x in result['exceptions'])
    and all(not any(result[k][v] for v in ('process_hits','active_control_refs','aliases','unknowns'))
            for k in ('consumer_before','consumer_after'))) else 'HOLD'
result['remote_writes'] = False
print(json.dumps(result, sort_keys=True))
'''
payload = '__name__ = "readonly_stage_audit"\nCUSTODY = '+repr(request)+'\n'+source+'\n'+extra
command = ['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
           'root@47.239.19.85','/usr/bin/timeout -k 5s 240s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
done = subprocess.run(command, input=payload, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=255)
if done.returncode:
    print(done.stderr[-4000:])
    raise SystemExit(done.returncode)
result = json.loads(done.stdout)
(HERE/'fresh-recheck.json').write_text(json.dumps(result, sort_keys=True)+'\n')
print(json.dumps({k:v for k,v in result.items() if k not in ('rows','shared_pre_mutation_proof')}, indent=2))
print(json.dumps({'shared_status':result['shared_pre_mutation_proof']['status'],
    'shared_reasons':result['shared_pre_mutation_proof']['reasons'],
    'shared_unknowns':result['shared_pre_mutation_proof']['unknowns'],
    'shared_consumers':result['shared_pre_mutation_proof']['consumers']}, indent=2))
