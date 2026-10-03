"""Capture one genuinely qualified retirement invocation; never mint authority."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

from stage_versioned_loader_candidate import append_exact, read
from prepare_retirement_review import BASE, ROOT, ENTRY, ENTRY_PIN, encode


def main():
    work = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/workflow-integration-20261003-r1/retirement-live-run'
    work.mkdir(exist_ok=True)
    if (work / 'intent.json').exists():
        raise ValueError('existing_invocation_no_automatic_retry')
    if hashlib.sha256(read(ROOT / ENTRY)).hexdigest() != ENTRY_PIN:
        raise ValueError('entry_identity')
    q = BASE / 'loader-retirement-r1/qualification/current-20261003-r1'
    sig = '15_hub_acceptance/b295b44967723eae2b736de7c6a637547de9d59d2572849ded8b9355623bae1d.a4807587e1344159888ef34d5e0d0acb.json'
    argv = [str(ROOT / '06_services/cloud-hub-api/venv/bin/python'), '-B', str(ROOT / ENTRY),
        '--qualified-manifest', str(BASE / 'closure-r14/qualification/manifest.json'),
        '--qualified-signature', '15_hub_acceptance/8bc32883fa5ec9e03338d5d58cda1389291a4a372f334798e6515378ef0621cb.253ad12b41224134977579a4102e71ce.json',
        '--qualified-event-id', '138770fa49f7069198b1ca21ef66c89c80981658807749dd4178c59267960fb5',
        '--loader-binding-path', str(BASE / 'loader-integration-r1/loader-binding-manifest.json'),
        '--loader-binding-sha256', 'f38a2de010c07d506658d55e2a2faa19dfb80d31bfb36dd94a0017ee7343eac5',
        '--retirement-manifest', str(q / 'manifest.json'), '--retirement-signature', sig,
        '--retirement-event-id', 'ffc0c2e5b1edbd3a1fc6f01434aff19e34b6bba9336cffd4a558a1fbd8970aee']
    before = read(ROOT / '09_configs/research_settlement_receiver.json')
    append_exact(work / 'intent.json', encode(dict(created_utc=datetime.now(timezone.utc).isoformat(),
        command=argv, automatic_retry=False, economic_allocation=False, transport_release=False,
        config_before_sha256=hashlib.sha256(before).hexdigest())))
    timeout = False
    with (work / 'stdout.raw').open('xb') as out, (work / 'stderr.raw').open('xb') as err:
        try:
            result = subprocess.run(argv, stdout=out, stderr=err, timeout=90)
            exit_code = result.returncode
        except subprocess.TimeoutExpired:
            timeout = True
            exit_code = None
    after = read(ROOT / '09_configs/research_settlement_receiver.json')
    outputs = {name: dict(bytes=(work / name).stat().st_size,
        sha256=hashlib.sha256(read(work / name)).hexdigest()) for name in ('stdout.raw', 'stderr.raw')}
    result = dict(finished_utc=datetime.now(timezone.utc).isoformat(), exit_code=exit_code,
        timeout=timeout, outputs=outputs, config_after_sha256=hashlib.sha256(after).hexdigest(),
        receiver_enabled=json.loads(after)['enabled'], task_dispatch=False, economic_result=False)
    append_exact(work / 'result.json', encode(result))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
