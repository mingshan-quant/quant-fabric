"""Verify a new process replays one already-successful identity without writes."""
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

from stage_versioned_loader_candidate import append_exact, read
from prepare_retirement_review import ROOT, OWNED, CONTROL, encode


def main():
    work = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/workflow-integration-20261003-r1/retirement-live-run'
    first = json.loads(read(work / 'result.json'))
    if first['exit_code'] != 0 or first['receiver_enabled'] is not False:
        raise ValueError('initial_success_required_not_retry')
    files = [ROOT / '09_configs/research_settlement_receiver.json',
        ROOT / CONTROL / 'registration-result.json', ROOT / CONTROL / 'completion.json',
        ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json']
    files.extend(sorted(p for p in (ROOT / OWNED).iterdir() if p.is_file()))
    if len(files) > 64 or len(set(files)) != len(files):
        raise ValueError('bounded_unique_ownership')
    before = {str(p.relative_to(ROOT)): hashlib.sha256(read(p)).hexdigest() for p in files}
    command = json.loads(read(work / 'intent.json'))['command']
    append_exact(work / 'replay-intent.json', encode(dict(created_utc=datetime.now(timezone.utc).isoformat(),
        initial_result_sha256=hashlib.sha256(read(work / 'result.json')).hexdigest(),
        scope='ONE_SUCCESSFUL_EVENT_IDEMPOTENT_REPLAY_NOT_AUTOMATIC_RETRY', before=before)))
    with (work / 'replay.stdout.raw').open('xb') as out, (work / 'replay.stderr.raw').open('xb') as err:
        result = subprocess.run(command, stdout=out, stderr=err, timeout=90)
    after = {str(p.relative_to(ROOT)): hashlib.sha256(read(p)).hexdigest() for p in files}
    same_members = sorted(p.name for p in (ROOT / OWNED).iterdir() if p.is_file()) == sorted(p.name for p in files if p.parent == ROOT / OWNED)
    evidence = dict(finished_utc=datetime.now(timezone.utc).isoformat(), exit_code=result.returncode,
        bytes_unchanged=before == after, ownership_members_unchanged=same_members,
        before=before, after=after, economic_result=False, task_dispatch=False,
        stdout_sha256=hashlib.sha256(read(work / 'replay.stdout.raw')).hexdigest(),
        stderr_sha256=hashlib.sha256(read(work / 'replay.stderr.raw')).hexdigest())
    append_exact(work / 'replay-result.json', encode(evidence))
    print(json.dumps(evidence))
    if result.returncode or before != after or not same_members:
        raise ValueError('replay_invariant_failed')


if __name__ == '__main__':
    main()
