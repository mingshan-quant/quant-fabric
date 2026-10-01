"""Credential-free, fixture-only contracts; never start a gateway or send a message."""
import argparse
import builtins
from concurrent.futures import ThreadPoolExecutor
import importlib
import importlib.metadata as md
import json
import os
from pathlib import Path
import sys
import subprocess
import time
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
CANDIDATE = Path(os.environ.get('HERMES_CANDIDATE', BASE / 'candidate')).resolve()
assert CANDIDATE == BASE / 'candidate' or CANDIDATE == Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909')
started = time.monotonic()
HOME = Path(os.environ['HERMES_HOME']).resolve()
assert HOME.is_relative_to(BASE) and HOME != BASE
assert Path(os.environ['HOME']).resolve().is_relative_to(BASE)
assert Path(sys.prefix).resolve() == CANDIDATE / 'venv'
assert not any(k.endswith(('_API_KEY', '_TOKEN', '_SECRET', '_PASSWORD')) for k in os.environ)
def forbid_production_reads(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        p = Path(os.fsdecode(args[0])).resolve()
        if (p.is_relative_to('/opt/quant-fabric') and not p.is_relative_to(BASE)
                and not p.is_relative_to(CANDIDATE) and not p.is_relative_to(sys.base_prefix)):
            raise PermissionError('Smoke attempted to open a production path')
        if p.is_relative_to('/root/.ssh') or p.is_relative_to('/root/.config'):
            raise PermissionError('Smoke attempted to open operator credentials')
sys.addaudithook(forbid_production_reads)
HOME.mkdir(parents=True, exist_ok=True)
(HOME / 'scripts').mkdir(exist_ok=True)
(HOME / 'workdir').mkdir(exist_ok=True)
checks = []

def passed(name, **data):
    checks.append(dict(name=name, passed=True, **data))
    print('PASS ' + name, flush=True)

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name as canonical
actual = {canonical(d.metadata['Name']): d.version for d in md.distributions()}
expected = json.loads((BASE / 'expected-packages.json').read_text())
assert actual == expected, {'missing_or_changed': {k: [v, actual.get(k)] for k, v in expected.items() if actual.get(k) != v},
                            'unexpected': sorted(set(actual) - set(expected))}
for d in md.distributions():
    for raw in d.requires or []:
        r = Requirement(raw)
        if not r.marker or r.marker.evaluate({'extra': ''}):
            v = actual.get(canonical(r.name))
            assert v and v in r.specifier, (d.metadata['Name'], raw, v)
passed('exact_108_distribution_inventory_and_transitive_requirements', count=len(actual))

for name in ('hermes_cli.subcommands.gateway', 'cron.jobs', 'cron.scheduler', 'hermes_state', 'gateway.run'):
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(CANDIDATE)
passed('candidate_module_paths')
revision = subprocess.run(['git', '-C', str(CANDIDATE), 'rev-parse', 'HEAD'],
                          check=True, text=True, capture_output=True, timeout=10).stdout.strip()
assert revision == '2237be355906fbe6065ce1815711eee52b2d646e'
assert (CANDIDATE / 'venv/bin/hermes').open().readline().strip() == '#!' + str(CANDIDATE / 'venv/bin/python')
passed('candidate_revision_and_entrypoint_coherent', commit=revision)

relay_dist = md.distribution('nemo-relay')
native = [relay_dist.locate_file(f) for f in relay_dist.files if str(f).endswith('.so')]
assert native
import ctypes
for p in native:
    ctypes.CDLL(str(p))
relay = importlib.import_module('nemo_relay')
assert callable(relay.scope.push) and callable(relay.scope.pop)
handle = relay.scope.push('quant-upgrade-fixture', relay.ScopeType.Agent, input={})
relay.scope.pop(handle, output={})
passed('relay_native_shared_library_load', version=relay_dist.version, libraries=[p.name for p in native])

from hermes_cli.subcommands.gateway import build_gateway_parser
parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest='command')
seen = []
sentinel = lambda args: seen.append(args)
build_gateway_parser(commands, cmd_gateway=sentinel, cmd_proxy=sentinel, cmd_gateway_enroll=sentinel)
args = parser.parse_args(['gateway', 'run', '--accept-hooks', '--replace'])
assert args.command == 'gateway' and args.gateway_command == 'run'
assert args.accept_hooks is True and args.replace is True
args.func(args)
assert seen == [args]
passed('production_gateway_argv_parser_with_sentinel_only')

import cron.jobs as jobs
import cron.scheduler as scheduler
import cron.scheduler_script as script_runner
original_import = builtins.__import__
def no_agent_import(name, *args, **kwargs):
    assert name != 'run_agent', 'no_agent unexpectedly imported the model agent'
    return original_import(name, *args, **kwargs)

def job(name, source, *, absolute=False, workdir=None):
    p = HOME / 'scripts' / name
    p.write_text(source)
    return jobs.create_job(prompt=None, schedule='every 5m', no_agent=True,
                           script=str(p) if absolute else name, deliver='local', workdir=workdir)

with patch('builtins.__import__', side_effect=no_agent_import), \
     patch.object(scheduler, '_resolve_job_runtime', side_effect=AssertionError('provider resolution forbidden')):
    j = job('ok.sh', '#!/bin/bash\nprintf "fixture-ok\\n"\n')
    ok, doc, output, error = scheduler.run_job(j)
    assert ok and error is None and output.strip() == 'fixture-ok'
    passed('no_agent_basename_stdout_no_provider')
    j = job('absolute.py', 'import os\nprint(os.getcwd())\n', absolute=True, workdir=str(HOME / 'workdir'))
    ok, _, output, error = scheduler.run_job(j)
    assert ok and error is None and output.strip() == str(HOME / 'workdir')
    passed('no_agent_absolute_python_script_workdir')
    j = job('fail.sh', '#!/bin/bash\nprintf "fixture-failure\\n" >&2\nexit 7\n')
    ok, _, _, error = scheduler.run_job(j)
    assert not ok and 'fixture-failure' in error
    passed('nonzero_exit_and_stderr_preserved')
    j = job('silent.sh', '#!/bin/bash\nexit 0\n')
    ok, _, output, error = scheduler.run_job(j)
    assert ok and error is None and output == scheduler.SILENT_MARKER
    passed('empty_stdout_silent_not_actionable')
    j = job('slow.py', 'import time\ntime.sleep(4)\n')
    with patch.object(script_runner, '_get_script_timeout', return_value=1):
        ok, _, _, error = scheduler.run_job(j)
    assert not ok and 'timed out' in error.lower()
    passed('bounded_script_timeout')

j = job('claim.sh', '#!/bin/bash\nprintf "claim\\n"\n')
with ThreadPoolExecutor(max_workers=2) as pool:
    claims = list(pool.map(lambda _: jobs.claim_job_for_fire(j['id']), range(2)))
assert sorted(claims) == [False, True]
passed('concurrent_fire_claim_single_winner')
j = job('disabled.sh', '#!/bin/bash\nexit 0\n')
jobs.pause_job(j['id'])
assert jobs.get_job(j['id'])['enabled'] is False
assert jobs.claim_job_for_fire(j['id']) is False
passed('paused_job_remains_disabled')
common = dict(should_deliver=True, normalized_deliver='telegram', incident_acked=False, success=True)
assert scheduler._classify_delivery_outcome(delivery_error='fixture-error', unresolved_origin=False, **common) == 'failed'
assert scheduler._classify_delivery_outcome(delivery_error=None, unresolved_origin=True, **common) == 'not_configured'
passed('failed_or_unconfigured_delivery_not_reported_delivered')

report = dict(result='ISOLATED_CONTRACTS_PASS_NOT_PRODUCTION_ACCEPTANCE', checks=checks,
              candidate=str(CANDIDATE), elapsed_seconds=round(time.monotonic() - started, 3),
              no_live_config=True, no_provider_call=True, no_gateway_start=True,
              limitations=['No real jobs, adapters, hooks, live DB migration, or economic acceptance tested.'])
report_path = Path(os.environ.get('HERMES_SMOKE_REPORT', BASE / 'runtime-smoke.json')).resolve()
assert report_path.is_relative_to(BASE)
report_path.write_text(json.dumps(report, indent=2) + '\n')
