"""Build private input artifacts only; never writes an installed package/run.

The existing sandbox deliberately has no server release on PYTHONPATH. Freeze
the original read-only collector/public quote functions without their server
imports, and the small daily support package under a staged input directory.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path

PIN = {
 'executor/freqtrade_supervisor.py':'8fe3bcf2723f33e9f8aad3659f563916dae7e1a4c277691a08dfeb8267969b33',
 'executor/freqtrade_consumer.py':'b0b4a8af421eccfe44af9f019fa0fd848a92428cb4c1c0653f355337c2a97d61',
 'producer/contract_v1.py':'859b0dece2108637ddfbdeed438a68f32d14291a387953e4fbedc249d46c4103'}
SELECT = {'executor/freqtrade_supervisor.py':('_decimal','collect_native','public_quotes'),
          'executor/freqtrade_consumer.py':('_json',),
          'producer/contract_v1.py':('sha256','utc')}
CONSUMER = 'executor/freqtrade_consumer.py'
CURRENT_CONSUMER_SHA256 = '75802551c9c9241d2425d960da3d13179e0c6089c5047f0ca1f3c7a2560c1b64'
FT10_CONSUMER_SHA256 = 'ba703448e6e774e1f54ee65bc5bc6c0db268b5e53e06e02c281f62f87fb51c63'
FROZEN_CONSUMER = Path('tests/source_fixtures/r41/freqtrade_consumer_f5830a84.py')
FROZEN_CONSUMER_COMMIT = 'f5830a8455138c43fc872052f38e6af210b17ec0'


def _physical_bytes(path):
    if path.resolve()!=path or path.is_symlink()or not path.is_file():
        raise ValueError('physical_source_required')
    return path.read_bytes()


def _function_source(raw,name):
    text=raw.decode()
    nodes={n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
    return ast.get_source_segment(text,nodes[name])


def consumer_source(source):
    """Select the original function only for the fixed complete sources."""
    current=Path(source)/CONSUMER;raw=_physical_bytes(current)
    digest=hashlib.sha256(raw).hexdigest()
    selected=current;selection='current_pinned'
    if digest!=PIN[CONSUMER]:
        if digest not in (CURRENT_CONSUMER_SHA256,FT10_CONSUMER_SHA256):
            raise ValueError('pinned_source_changed:'+CONSUMER)
        selected=Path(source)/FROZEN_CONSUMER
        frozen=_physical_bytes(selected)
        if len(frozen)!=21091 or hashlib.sha256(frozen).hexdigest()!=PIN[CONSUMER]:
            raise ValueError('frozen_consumer_source_changed')
        if _function_source(raw,'_json')!=_function_source(frozen,'_json'):
            raise ValueError('consumer_json_source_changed')
        raw=frozen;selection='frozen_f583_json_compat'
    return raw,dict(current_path=str(current),current_sha256=digest,
        selected_path=str(selected),selected_sha256=PIN[CONSUMER],
        selected_commit=FROZEN_CONSUMER_COMMIT,selection=selection)


def build(source, output):
    source,output = Path(source),Path(output)
    if not source.is_absolute() or not output.is_absolute() or output.exists():
        raise ValueError('absolute_source_and_new_staging_directory_required')
    parts=['"""Exact pinned original read-only functions; no order writer."""\n',
        'from contextlib import closing\nfrom datetime import datetime, timezone\nfrom decimal import Decimal\n',
        'import hashlib\nimport json\nfrom pathlib import Path\nimport re\nimport sqlite3\nimport ssl\nimport stat\nimport urllib.request\n',
        'class ContractError(ValueError): pass\n']
    methods={};consumer_selection={}
    for relative,digest in PIN.items():
        if relative==CONSUMER:
            raw,consumer_selection=consumer_source(source)
        else:
            p=source/relative
            if p.resolve()!=p or p.is_symlink():raise ValueError('physical_source_required')
            raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('pinned_source_changed:'+relative)
        text=raw.decode();nodes={n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
        for name in SELECT[relative]:
            original=ast.get_source_segment(text,nodes[name])
            parts.append(original+'\n\n')
            methods[name]=hashlib.sha256(original.encode()).hexdigest()
    output.mkdir(mode=0o755)
    output.chmod(0o755)
    (output/'executor').mkdir(mode=0o755)
    (output/'executor').chmod(0o755)
    for name in ('__init__.py','daily_probe_ctl.py','daily_native_intents.py','daily_native_bridge.py','account_native_client.py','account_native_ordinary.py'):
        (output/'executor'/name).write_bytes((Path(__file__).resolve().parents[1]/'executor'/name).read_bytes())
    (output/'qf_daily_readonly_support.py').write_text(''.join(parts).rstrip()+'\n')
    for path in output.rglob('*.py'):
        path.chmod(0o444)  # readable by the original low UID despite umask0077
    manifest={str(p.relative_to(output)):hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(output.rglob('*.py'))}
    (output/'BUILD_RECEIPT.json').write_text(json.dumps(dict(source_sha256=PIN,
        exact_function_sha256=methods,daily_support_sha256=manifest,consumer_source=consumer_selection,
        deployment_eligible=False,root_written=False),sort_keys=True,indent=2)+'\n')
    (output/'BUILD_RECEIPT.json').chmod(0o444)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    print(json.dumps(build(a.source,a.output),sort_keys=True))
