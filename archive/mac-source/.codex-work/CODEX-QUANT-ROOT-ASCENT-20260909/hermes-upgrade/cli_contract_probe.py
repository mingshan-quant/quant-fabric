"""Parse public CLI contracts with a sentinel; never dispatch a real command."""
import argparse
import ast
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import sys

BASE = Path(__file__).resolve().parent
SOURCE = Path(sys.argv[1]).resolve()
assert SOURCE.name in ('hermes-agent-v0.21.0-20260902T003000+0800',
                       'hermes-agent-v0.21.1-2237be355906-20260909')
assert [name for _, name in socket.if_nameindex()] == ['lo']
assert Path(os.environ['HERMES_HOME']).resolve().is_relative_to(BASE)
sys.path.insert(0, str(SOURCE))
def audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        p = Path(os.fsdecode(args[0])).resolve()
        if p.is_relative_to('/opt/quant-fabric/09_configs') or p.is_relative_to('/root'):
            raise PermissionError('Production configuration forbidden')
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise PermissionError('No network')
sys.addaudithook(audit)
checks = []
parser_file = SOURCE/'hermes_cli/_parser.py'
if parser_file.exists():
    spec = importlib.util.spec_from_file_location('contract_parser', parser_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    parser, subs, chat = module.build_top_level_parser()
    option_names = sorted(chat._option_string_actions)
    invocation = ['chat', '--query-file', '-', '--oneshot', '-Q', '--max-turns', '2', '--run-budget', '60']
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            args = parser.parse_args(invocation)
            checks.append(dict(contract='bounded_chat_parse', accepted=True,
                               max_turns=args.max_turns, run_budget=args.run_budget,
                               query_file=args.query_file, oneshot=args.oneshot_exit))
        except SystemExit:
            checks.append(dict(contract='bounded_chat_parse', accepted=False))
else:
    option_names = []
    checks.append(dict(contract='modular_chat_parser_present', accepted=False))
cron_file = SOURCE/'hermes_cli/subcommands/cron.py'
if cron_file.exists():
    from hermes_cli.subcommands.cron import build_cron_parser
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest='command')
    seen = []
    build_cron_parser(subs, cmd_cron=lambda args: seen.append(args.cron_command))
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            args = parser.parse_args(['cron', 'create', 'every 1h', '--name', 'inspection-only',
                                     '--script', '/isolated/not-created.py', '--no-agent',
                                     '--repeat', '1', '--deliver', 'local', '--paused'])
            args.func(args)
            assert seen == ['create'] and args.paused and args.no_agent and args.repeat == 1
            checks.append(dict(contract='paused_no_agent_cron_create_sentinel', accepted=True))
        except SystemExit:
            checks.append(dict(contract='paused_no_agent_cron_create_sentinel', accepted=False))
    cron = subs.choices['cron']
    sub = next(a for a in cron._actions if isinstance(a, argparse._SubParsersAction))
    create_names = sorted(sub.choices['create']._option_string_actions)
else:
    create_names = []
    checks.append(dict(contract='modular_cron_parser_present', accepted=False))
# Old releases may keep the parser inline; extract option literals without importing main.
inline_flags = set()
for path in (SOURCE/'hermes_cli/main.py', parser_file, cron_file):
    if not path.exists():
        continue
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for value in node.args:
                if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.startswith('--'):
                    if '\n' not in value.value and ' ' not in value.value:
                        inline_flags.add(value.value)
print(json.dumps(dict(source=str(SOURCE), checks=checks, chat_option_names=option_names,
                     cron_create_option_names=create_names, static_option_literals=sorted(inline_flags),
                     handler_dispatched=False, provider_calls=0, production_config_read=False), indent=2))
