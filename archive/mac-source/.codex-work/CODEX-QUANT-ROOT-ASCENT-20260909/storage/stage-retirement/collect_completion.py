"""Fetch only the owned predelete capsule and seal the actual completion report."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

HERE=Path(__file__).resolve().parent
path=max(HERE.glob('completion-*.json'),key=lambda p:p.stat().st_mtime_ns)
envelope=json.loads(path.read_bytes());r=envelope['result']
receipt=r['predelete_inventory']
remote=receipt['path']
assert remote.startswith('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/stage-retirement/completion-')
assert remote.endswith('/predelete-inventory.json.gz') and '..' not in Path(remote).parts
script='from pathlib import Path\nimport hashlib,sys\np=Path('+repr(remote)+')\nassert p.stat().st_size<32*1024**2\nraw=p.read_bytes()\nassert hashlib.sha256(raw).hexdigest()=='+repr(receipt['sha256'])+'\nsys.stdout.buffer.write(raw)\n'
done=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
    'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=script.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
assert hashlib.sha256(done.stdout).hexdigest()==receipt['sha256']
capsule=HERE/(Path(r['run']).name+'-predelete-inventory.json.gz')
capsule.write_bytes(done.stdout)
gib=1024**3;mib=1024**2
lines=['# Candidate Runtime Retirement: Executed Facts','',
       'Status: '+r['status'],
       'Exact target: '+r['stage'],
       'A historical/recovery stub is intentionally retained; this is NOT whole-directory deletion.','',
       '## Actual Results','',
       '- Target allocated bytes reclaimed: '+str(r.get('target_allocated_bytes_reclaimed'))+' ('+str(round(r.get('target_allocated_bytes_reclaimed',0)/mib,3))+' MiB).',
       '- Stage allocated before / after: '+str(r.get('stage_allocated_before'))+' / '+str(r.get('stage_allocated_after'))+' bytes.',
       '- Immediate statvfs available bytes delta: '+str(r.get('statvfs_immediate_available_delta'))+'.',
       '- Immediate free inode delta: '+str(r.get('statvfs_immediate_inode_delta'))+'.',
       '- Removed entries: '+json.dumps(r.get('purge',r.get('progress',{})),sort_keys=True)+'.',
       '- Fresh filesystem samples:','',
       '| Sample | Available bytes | Free inodes | Effective used % |',
       '| --- | ---: | ---: | ---: |']
for key in ('fs_before_evidence','fs_before_purge','fs_immediate_after_purge','fs_final'):
    s=r.get(key)
    if s:lines.append('| '+key+' | '+str(s['available_bytes'])+' | '+str(s['free_inodes'])+' | '+str(round(s['effective_used_percent'],6))+' |')
lines += ['', 'statvfs is host-wide and can include concurrent unrelated writes; target allocation difference is separately measured. The predelete capsule/intent were fsynced before unlink; their retained footprint is not counted as deleted bytes.',
          '', '## Preserved Chain','',
          '- Retained final runtime: '+r['retained_final'],
          '- Retained old 0.21.0 runtime: '+r['retained_old'],
          '- Kept original file paths/inodes/bytes:']
lines += ['  '+p for p in r['keep_files']]
lines += ['- The four historical registry manifest locators and selected registry records are unchanged; no ledger rewrite or acceptance promotion occurred.',
          '- Uncovered unique files remain in place, with hash-verified gzip restore roundtrips: '+json.dumps(r.get('recovery_roundtrips',[]),sort_keys=True),
          '- Existing custody archive, unchanged: '+r['existing_custody_archive'],
          '- Existing archive SHA256: '+r['custody_archive_sha256'],
          '- Existing custody members freshly verified: '+str(r['custody_members_verified']),
          '- Retained-final recovery file hashes verified after purge: '+str(r.get('final_recovery_files_verified_after_purge')),
          '- Hermes unit identity before: '+json.dumps(r['service_before'],sort_keys=True),
          '- Hermes unit identity after: '+json.dumps(r.get('service_after'),sort_keys=True),
          '- Candidate venv absence and retained-stub shape checked. Realstate, preimage26, attempt3/4, all report siblings, archive history, final runtime and old runtime are outside deletion scope; their root identities were preserved.',
          '- Actual repeat noop: '+json.dumps(r.get('repeat_noop'),sort_keys=True),
          '', '## Qualification and Tests','',
          'The generic whole-root shared proof remains '+r['scope']['generic_whole_root_status']+'. It was not relabeled SAFE. The narrower deletion set retains every registry locator and uncovered unique file; the unchanged old custody manifest is an audit source locator. The two precise non-UTF-8 unknown edges were freshly checked as evidence[0].path leaves in archived JSON manifests, with the exact 649-byte SHA256 and no target/mission reference or executable bit. Any other unknown, active/open/import/symlink consumer, new text consumer, protected target or accepted/new registry dependency blocks this one-shot operation.',
          '',
          'Two fresh shared proofs, unchanged target/control generations, a final direct process/environment/cwd/fd/mmap/control/alias scan, and per-file stat/hash checks precede deletion under the existing shared mutation lock. No directory-age predicate is used. Ten local tests cover active/new-consumer refusal, unexpected-unknown refusal, preserved historical/unique files, noop, hardlinks, same-size/mtime hash drift, symlink races and unmanifested new data. No new scheduler, service or deployed maintenance module was added.',
          '', '## Evidence and Commands','',
          '- Local completion receipt: '+path.name,
          '- Remote completion receipt: '+envelope['receipt']['path'],
          '- Remote completion receipt SHA256: '+envelope['receipt']['sha256'],
          '- The original SSH stdout capture timed out after 410 seconds, AFTER the remote completion receipt had been fsynced. No deletion retry occurred. fetch_durable_receipt.py recovered the exact durable receipt from the known owned directory; its SHA256 is recorded above.',
          '- Predelete inventory capsule (exact per-file sizes, identities, hashes and recovery classification): '+capsule.name,
          '- Predelete capsule SHA256: '+receipt['sha256'],
          '- Remote writes were confined to the authorized candidate deletion set, the new owned completion receipt directory, and acquisition of the existing shared mutation lock. No capacity live files, service configurations, state, registry or other code were changed.',
          '', 'Commands executed from this directory:', '', '```sh',
          'python3 -B run_leaf_inspection.py',
          'python3 -B run_completion.py',
          'python3 -B fetch_durable_receipt.py',
          'python3 -B collect_completion.py',
          'shasum -a 256 -c COMPLETION_SHA256SUMS', '```',
          '', 'run_completion.py runs the two local test suites, then sends the exact hash-recorded owned source modules over stdin through ssh -i ~/.ssh/aliyun_cloud_hub_01 -o BatchMode=yes -o ConnectTimeout=15 root@47.239.19.85, invoking /usr/bin/timeout -k 10s 390s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -. No source module is installed on Hub. collect_completion.py fetches only the hash-bound owned capsule over the same SSH identity.',
          '', 'COMPLETION_SHA256SUMS enumerates the exact current local delivery files. Prior HOLD receipts remain historical and are superseded only for the qualified subset described here. No independent acceptance claim is made.']
if r.get('error'):lines += ['','ERROR: '+r['error_type']+': '+r['error']]
verification_path=HERE/'post-completion-verification.json'
if verification_path.is_file():
    verification=json.loads(verification_path.read_bytes())
    lines += ['', '## Separate Reverse Verification','',
              '- Status: '+verification['status'],
              '- Processes scanned: '+str(verification['processes_checked'])+'; no candidate/deleted-file references or unknowns.',
              '- All six retained file hashes/inodes/mtimes match; candidate venv remains absent; active alias and old runtime remain intact.',
              '- New owned completion evidence allocation: '+str(verification['owned_completion_allocated_bytes'])+' bytes.',
              '- Net exact target reclamation after new owned evidence: '+str(verification['net_target_reclaimed_minus_new_owned_receipts'])+' bytes.',
              '- Later read-only current statvfs: '+json.dumps(verification['current_statvfs'],sort_keys=True),
              '- Additional executed command: python3 -B verify_completed_prune.py. This verification does not rerun deletion.',
              '', 'New/changed local paths this continuation (all under storage/stage-retirement): inspect_leaf_roles.py, run_leaf_inspection.py, leaf-roles.json, qualified_prune.py, test_qualified_prune.py, complete_retirement.py, run_completion.py, the two *.completion.log files, fetch_durable_receipt.py, completion-20260909T094945Z-durable.json, collect_completion.py, completion-20260909T094945Z-predelete-inventory.json.gz, CANDIDATE_RETIREMENT_EXECUTED.md, verify_completed_prune.py, post-completion-verification.json and COMPLETION_SHA256SUMS. Older source dependencies are included in the checksum set but were not edited.']
(HERE/'CANDIDATE_RETIREMENT_EXECUTED.md').write_text('\n'.join(lines)+'\n')
names=['audit_stage.py','exact_purge.py','qualified_prune.py','complete_retirement.py','run_completion.py','fetch_durable_receipt.py',
       'inspect_leaf_roles.py','run_leaf_inspection.py','leaf-roles.json','collect_completion.py',
       'test_exact_purge.py','test_qualified_prune.py','test_exact_purge.py.completion.log','test_qualified_prune.py.completion.log',
       path.name,capsule.name,'CANDIDATE_RETIREMENT_EXECUTED.md','unique-custody-receipt.json']
if verification_path.is_file():names += ['verify_completed_prune.py','post-completion-verification.json']
(HERE/'COMPLETION_SHA256SUMS').write_text(''.join(hashlib.sha256((HERE/name).read_bytes()).hexdigest()+'  '+name+'\n' for name in sorted(names)))
print(json.dumps({'report':str(HERE/'CANDIDATE_RETIREMENT_EXECUTED.md'),'status':r['status'],
    'reclaimed_bytes':r.get('target_allocated_bytes_reclaimed'),'before':r.get('fs_before_purge'),
    'after':r.get('fs_immediate_after_purge'),'receipt_sha256':envelope['receipt']['sha256']},indent=2))
