"""Host-checked successor of the proven existing-route interactive launcher.

No approval override, credential copy, background loop, new account or policy edit.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import socket
from pathlib import Path
import sys

H = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260910-045339')

def checked_provider(provider):
    if not isinstance(provider,str) or not provider.strip() or provider.lower() == 'auto':
        raise RuntimeError('EXISTING_EXPLICIT_PROVIDER_UNRESOLVED')
    return provider

def existing_route():
    os.environ['HERMES_HOME'] = '/opt/quant-fabric/09_configs/hermes'
    sys.path.insert(0,str(H.resolve(strict=True)))
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        from hermes_cli.env_loader import load_hermes_dotenv
        from hermes_cli.runtime_provider import resolve_requested_provider
        load_hermes_dotenv(project_env=H.resolve()/'.env')
        provider = resolve_requested_provider()
    return checked_provider(provider)

def command(provider):
    return [str(H/'venv/bin/hermes'),'--profile','default','chat','--cli','--query-file',str(D/'HERMES_CONTINUE.md'),
        '--max-turns','16','--run-budget','600','--provider',checked_provider(provider)]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--probe',action='store_true')
    args=parser.parse_args()
    if socket.gethostname() != 'cloud-hub-01':
        raise RuntimeError('WRONG_HOST')
    provider=existing_route()
    if args.probe:
        print(json.dumps({'provider':provider,'runtime':str(H.resolve()),'approval_override':False,
            'resolver_sha256':hashlib.sha256((H/'hermes_cli/runtime_provider.py').read_bytes()).hexdigest(),
            'credential_values_output':False,'network_call':False}))
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise RuntimeError('REAL_INTERACTIVE_TERMINAL_REQUIRED')
    argv=command(provider)
    print('Remote Hub Hermes review; existing provider selected; human approvals unchanged.',flush=True)
    os.chdir('/opt/quant-fabric')
    os.execv(argv[0],argv)

if __name__=='__main__':main()
