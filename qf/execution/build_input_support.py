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

SELECT = {'executor/freqtrade_supervisor.py':('_decimal','collect_native','public_quotes'),
          'executor/freqtrade_consumer.py':('_json',),
          'producer/contract_v1.py':('sha256','utc')}
CONSUMER = 'executor/freqtrade_consumer.py'


def _physical_bytes(path):
    if path.resolve()!=path or path.is_symlink()or not path.is_file():
        raise ValueError('physical_source_required')
    return path.read_bytes()


def _function_source(raw,name):
    text=raw.decode()
    nodes={n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
    return ast.get_source_segment(text,nodes[name])


def consumer_source(source):
    """Use the fixed release itself; never load a historical compatibility tree."""
    current=Path(source)/CONSUMER;raw=_physical_bytes(current)
    digest=hashlib.sha256(raw).hexdigest()
    return raw,dict(current_path=str(current),current_sha256=digest,
        selected_path=str(current),selected_sha256=digest,selection='current_frozen_release')


def build(source, output, *, live=False, dynamic=False, current_commission=False):
    source,output = Path(source),Path(output)
    if not source.is_absolute() or not output.is_absolute() or output.exists():
        raise ValueError('absolute_source_and_new_staging_directory_required')
    parts=['"""Exact pinned original read-only functions; no order writer."""\n',
        'from contextlib import closing\nfrom datetime import datetime, timezone\nfrom decimal import Decimal\n',
        'import hashlib\nimport json\nfrom pathlib import Path\nimport re\nimport sqlite3\nimport ssl\nimport stat\nimport urllib.request\n',
        'class ContractError(ValueError): pass\n']
    methods={};consumer_selection={}
    for relative in SELECT:
        raw=_physical_bytes(source/relative)
        if relative==CONSUMER:
            consumer_selection={'selected_path':relative,'selected_sha256':hashlib.sha256(raw).hexdigest(),
                                'selection':'current_frozen_release'}
        text=raw.decode();nodes={n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
        for name in SELECT[relative]:
            original=ast.get_source_segment(text,nodes[name])
            parts.append(original+'\n\n')
            methods[name]=hashlib.sha256(original.encode()).hexdigest()
    names=['__init__.py','daily_probe_ctl.py','daily_native_intents.py','daily_native_bridge.py',
           'account_native_client.py','account_native_ordinary.py','execution_environment.py']
    if live:names+=['live_credentials_v1.py','live_orders_v1.py']
    # WorkerPermit imports the shared source even for historical policy reads.
    names+=['position_policy.py']
    if current_commission:names+=['current_commission.py']
    artifacts={name:_physical_bytes(source/'executor'/name)for name in names}
    output.mkdir(mode=0o755);output.chmod(0o755)
    (output/'executor').mkdir(mode=0o755);(output/'executor').chmod(0o755)
    for name in names:
        (output/'executor'/name).write_bytes(artifacts[name])
    (output/'qf_daily_readonly_support.py').write_text(''.join(parts).rstrip()+'\n')
    for path in output.rglob('*.py'):
        path.chmod(0o444)  # readable by the original low UID despite umask0077
    manifest={str(p.relative_to(output)):hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(output.rglob('*.py'))}
    (output/'BUILD_RECEIPT.json').write_text(json.dumps(dict(source_sha256={rel:hashlib.sha256(_physical_bytes(source/rel)).hexdigest()for rel in SELECT},
        exact_function_sha256=methods,daily_support_sha256=manifest,consumer_source=consumer_selection,
        deployment_eligible=False,root_written=False),sort_keys=True,indent=2)+'\n')
    (output/'BUILD_RECEIPT.json').chmod(0o444)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--current-commission',action='store_true');a=p.parse_args()
    print(json.dumps(build(a.source,a.output,current_commission=a.current_commission),sort_keys=True))
