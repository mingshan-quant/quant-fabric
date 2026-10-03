#!/usr/bin/env python3
"""Capture one original held-switch invocation; never retry or sign acceptance."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r2')
PYTHON = ROOT/'06_services/cloud-hub-api/venv/bin/python'
MANIFEST = '0d375862478f4dc9768245045f55fac2c0f6885cf614f3882cfbd8a26aee8a8f'
ACTOR = '9bc4a1e55962da69952699a23f7d375f540fb64484c77d565be82aed9bdf800a'
RESOURCE = '7f98b19d3e9a57ca45e20df734255ea2b043e190fab0ec10a79f9dcee6f98bed'
DEPLOYER = '5efe845d024c327dcd892181691bcf4ddbab2b9fa798115b248f3623ee42437c'


def read(path, pin=None):
    assert path.is_absolute() and path.resolve() == path and path.is_file()
    with path.open('rb') as stream:
        body = stream.read(2097153)
    assert len(body) <= 2097152
    assert pin is None or hashlib.sha256(body).hexdigest() == pin
    return body


def stamp():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    body = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()
    with path.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output
    assert out.is_absolute() and out.is_relative_to(ROOT/'04_reports')
    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=True)
    assert out.resolve() == out
    manifest = json.loads(read(ROOT/REL/'review-v2/manifest.json', MANIFEST))
    read(ROOT/REL/'review-v2/actor-receipt.json', ACTOR)
    resource_body = read(ROOT/REL/'review-v2/engineering-resource-decision.json', RESOURCE)
    resource = json.loads(resource_body)
    read(ROOT/REL/'qualified_deploy.py', DEPLOYER)
    assert manifest['scope'] == 'SOURCE24_INITIAL_TRANSPORT_V2_HELD_CODE_SWITCH'
    assert resource == manifest['engineering_permission']['resource_snapshot']
    assert resource['status'] == 'AUTHORIZED'
    assert resource['limits'] == dict(held_code_switches=1, paid_calls=0, Worker_runs=0, economic_executions=0)
    assert resource['flags']['automatic_retry'] is False
    now = datetime.now(timezone.utc)
    assert datetime.fromisoformat(resource['created_at']) <= now < datetime.fromisoformat(resource['expires_at'])
    for namespace in (REL, REL.with_name('transport-qualified-r1')):
        for name in ('deployment-attempt.json', 'deployment.json'):
            assert not (ROOT/namespace/'accepted'/name).exists(), 'existing_transaction_no_reexecute'
    registry_body = read(ROOT/'09_configs/research_programs_v1.json')
    assert hashlib.sha256(registry_body).hexdigest() == '6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf'
    read(ROOT/'09_configs/research_settlement_receiver.json', '105823b7ef2ca7cb9090bfb691b6be951953fb97b17abf45dfa3f071567aaabd')
    command = [str(PYTHON), '-B', str(ROOT/REL/'qualified_deploy.py'),
               '--manifest-sha256', MANIFEST, '--actor-path', str(REL/'review-v2/actor-receipt.json'),
               '--actor-sha256', ACTOR, '--apply-held']
    # Durable original-operator intent also prevents a retry before the native attempt exists.
    intent = dict(schema='source24-held-switch-operator-intent/1', started_at_utc=stamp(),
                  source_thread_id='019e40ff-ce83-7791-9a83-5768cfa08586',
                  source_turn_id='01a101c7-c8e5-7e81-90d8-039ec3b519c4',
                  resource_id=resource['resource_id'], resource_sha256=RESOURCE,
                  manifest_sha256=MANIFEST, actor_sha256=ACTOR, deployer_sha256=DEPLOYER,
                  automatic_retry=False, command=command, production_effects_delegated_to_signed_entrypoint=True)
    save(out/'operator-intent.json', intent)
    with (out/'registry-before.bin').open('xb') as stream:
        stream.write(registry_body)
        stream.flush()
        os.fsync(stream.fileno())
    with (out/'stdout').open('xb') as stdout, (out/'stderr').open('xb') as stderr:
        result = subprocess.run(command, cwd=ROOT, stdout=stdout, stderr=stderr, check=False)
        stdout.flush()
        stderr.flush()
        os.fsync(stdout.fileno())
        os.fsync(stderr.fileno())
    body = read(out/'stdout')
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        payload = None
    save(out/'process.json', dict(schema='source24-held-switch-operator-result/1',
         finished_at_utc=stamp(), native_exit_code=result.returncode, original_command=command,
         stdout_sha256=hashlib.sha256(body).hexdigest(),
         stderr_sha256=hashlib.sha256(read(out/'stderr')).hexdigest(),
         result=payload, automatic_retry=False, acceptance_signed_by_builder=False,
         paid_calls=0, Worker_runs=0, economic_executions=0))
    print(json.dumps({'native_exit_code':result.returncode, 'output':str(out),
                      'status':payload.get('status') if isinstance(payload,dict) else 'NO_JSON_RESULT',
                      'automatic_retry':False}))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
