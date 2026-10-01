"""Two-file parentless custody repair using qualified fence primitives."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import types

ROOT = Path('/opt/quant-fabric')
BEFORE = {
    'research_development_publication.py': 'e13526dd08ad389c1b28bd3b1d64de16c69f1d65b10d4473caab56974d6cd0be',
    'research_development_materializer.py': 'eff83ac85f8b48022edd8627e982febedbf83958a47d6bafd9fadcd37c6f82d7',
}
AFTER = {
    'research_development_publication.py': '720969e002292a186a21b8c06399e0cfe740558a297839fa048ea7723ef6c9c0',
    'research_development_materializer.py': '1d50805ecce7f9fb5b41927cea9ee859ee0a9b178b034bcec7d88d7782053ab0',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_module(path, expected, name):
    path = Path(path)
    require(path.resolve(strict=True) == path, 'physical_helper_required')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, 'helper_hash:' + name)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--site-helper', required=True)
    p.add_argument('--primitives', required=True)
    p.add_argument('--fence-helper', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--outer-lock-fd', nargs=2, action='append')
    args = p.parse_args()
    require(socket.gethostname() == 'cloud-hub-01', 'wrong_host')
    H = load_module(args.site_helper, '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd', 'site')
    D = load_module(args.primitives, 'a44355da1b4e573d9d09beadff3b195288e1bd2b9692b7c1438215b7ca26cb96', 'primitives')
    G = load_module(args.fence_helper, '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563', 'fence')
    here = Path(__file__).resolve().parent
    out = Path(args.output)
    require(out.parent.resolve(strict=True) == here and not out.exists(), 'new_receipt_directory_required')
    shadow = json.loads((here / 'candidate.stdout.json').read_bytes())
    require(shadow['expectation_met'] and shadow['status'] == 'qualified', 'actual_shadow_not_qualified')
    require(hashlib.sha256((here / 'probe_r7.py').read_bytes()).hexdigest() ==
            '5af0e2c2e71d2487e68f926ec462c8a6260a6ede1055410ec3a7dd8ed574289e', 'probe_identity')
    require(shadow['sources'] == AFTER, 'shadow_candidate_identity')
    history_sha = hashlib.sha256((here / 'actual-history.json').read_bytes()).hexdigest()
    require(shadow['history_snapshot_sha256'] == history_sha, 'history_snapshot_changed')
    old, new = {}, {}
    for name in BEFORE:
        old[name] = D.read(ROOT / '10_scripts' / name, BEFORE[name])
        new[name] = D.read(here / 'candidate' / name, AFTER[name])[0]
        compile(new[name], name, 'exec')
        D.no_extended_metadata(ROOT / '10_scripts' / name)
    before = H.services()
    require(all(x['ActiveState'] == 'active' and int(x['MainPID']) > 1 for x in before.values()), 'baseline_services')
    require(not H.active_tasks(), 'active_work_not_drained')
    trace = json.loads((H.SITE / 'consumer-source-trace.json').read_bytes())
    require(not trace['parse_errors'], 'consumer_trace_parse_error')
    consumers = set(trace['records']) | {'research_program_controller', 'research_development_supply',
        'research_development_publication', 'research_development_materializer'}
    pids = {int(x['MainPID']) for x in before.values()}
    for row in H.consumers(consumers):
        if row['pid'] in pids:
            continue
        group = (Path('/proc') / str(row['pid']) / 'cgroup').read_text()
        require(any('/' + unit in group for unit in H.UNITS), 'other_consumer_requires_drain')
        pids.add(row['pid'])
    for unit in ('cloud-hub-api.service', 'cloud-hub-api-tls.service'):
        env = (Path('/proc') / before[unit]['MainPID'] / 'environ').read_bytes().split(b'\0')
        require(b'CLOUD_HUB_READ_LEGACY_TASKS=1' not in env, 'legacy_task_domain')
    if not args.apply:
        print(json.dumps({'status': 'PRECHECK_ONLY', 'services': before, 'active_tasks': []}))
        return 0
    out.mkdir(mode=0o700)
    H.save(out / 'before.json', {'services': before, 'pins': BEFORE,
        'candidate_pins': AFTER, 'consumers': sorted(consumers), 'pids': sorted(pids)})
    with G.main_owned_locks(H.LOCKS, args.outer_lock_fd or []) as check:
        try:
            stopped_at = time.time_ns()
            H.systemctl('stop', *H.UNITS, timeout=90)
            def drained():
                check()
                state = H.services()
                require(all(x['ActiveState'] == 'inactive' and x['MainPID'] == '0' for x in state.values()), 'service_not_drained')
                require(not H.consumers(consumers) and not H.active_tasks(), 'consumer_or_task_not_drained')
                require(all(not (Path('/proc') / str(pid)).exists() for pid in pids), 'old_pid_survived')
                return state
            H.save(out / 'drain.json', {'services': drained(), 'main_owned_outer_locks': [str(x) for x in H.LOCKS]})
            locks = [ROOT / '14_ledgers/.research_development_supply.lock', ROOT / '14_ledgers/.research_program_admission.lock']
            with G.existing_locks(locks) as check_inner:
                for name, (raw, meta) in old.items():
                    D.matches(ROOT / '10_scripts' / name, meta)
                    D.write_new(out / ('preimage-' + name), raw, meta)
                H.save(out / 'preimages.json', {n: {'sha256': BEFORE[n], 'metadata': m} for n, (_, m) in old.items()})
                def probe(label, expectation):
                    with G.canonical_read_anchor(ROOT):
                        command = ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                            '--tmpfs', '/tmp', '--tmpfs', str(here / 'scratch'), '--unshare-net',
                            H.PYTHON, '-I', '-B', str(here / 'probe_r7.py'), '--expect', expectation,
                            '--output', str(here / 'scratch/probe'), '--history', str(here / 'actual-history.json'),
                            '--history-sha256', history_sha]
                        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                    D.write_new(out / (label + '.stdout.json'), result.stdout.encode())
                    D.write_new(out / (label + '.stderr.txt'), result.stderr.encode())
                    require(result.returncode == 0, 'probe_failed:' + label)
                    value = json.loads(result.stdout)
                    require(value['expectation_met'], 'probe_expectation:' + label)
                    require(value['protected_hashes'] == shadow['protected_hashes'], 'allocation_or_request_changed_during_fence')
                    if expectation == 'qualified':
                        require(value['source_reference'] == shadow['source_reference'] and
                                value['actual_proposal_preflight'] == shadow['actual_proposal_preflight'] and
                                value['non_economic_fixture'] == shadow['non_economic_fixture'], 'paid_proposal_changed_during_fence')
                    return value
                probe('baseline', 'old_stopiteration')
                current = {n: m for n, (_, m) in old.items()}
                for label, source, pins, expectation in [('candidate', new, AFTER, 'qualified'),
                    ('restored', {n: raw for n, (raw, _) in old.items()}, BEFORE, 'old_stopiteration'),
                    ('final', new, AFTER, 'qualified')]:
                    drained()
                    check_inner()
                    transitions = {}
                    for name, raw in source.items():
                        meta = dict(old[name][1], mtime_ns=time.time_ns())
                        stage = out / (label + '-' + name)
                        after = D.write_new(stage, raw, meta)
                        H.save(out / (label + '-' + name + '.switch-intent.json'),
                               {'target': str(ROOT / '10_scripts' / name), 'stage': str(stage),
                                'before': current[name], 'after': after})
                        D.switch(ROOT, out, name, current[name], after, stage)
                        current[name] = after
                        transitions[name] = after
                        require(after['sha256'] == pins[name], 'post_switch_hash')
                    H.save(out / (label + '-switch.json'), transitions)
                    probe(label, expectation)
                H.save(out / 'qualification.json', {'status': 'BUILDER_BEHAVIOR_QUALIFIED_NOT_ACCEPTED',
                    'before': BEFORE, 'after': AFTER, 'actual_rollback_tested': True, 'economic_execution': False})
            H.systemctl('start', *reversed(H.UNITS), timeout=90)
            after_services = H.services()
            require(all(x['ActiveState'] == 'active' and int(x['MainPID']) > 1 and int(x['MainPID']) not in pids for x in after_services.values()), 'new_consumer_start_failed')
            H.save(out / 'resumed.json', {'services': after_services,
                'interruption_seconds': (time.time_ns() - stopped_at) / 1e9,
                'outer_fence_release': 'MAIN_ONLY_AFTER_SCOPED_DISPOSITION'})
        except BaseException as error:
            H.save(out / 'failure.json', {'error': repr(error), 'automatic_release': False,
                'responsible': 'Main must reconcile before releasing inherited outer locks'})
            raise
    print(json.dumps({'status': 'QUALIFIED_CODE_DEPLOYED_PENDING_SCOPED_ACCEPTANCE', 'output': str(out)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
