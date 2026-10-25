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


def build(source, output):
    source,output = Path(source),Path(output)
    if not source.is_absolute() or not output.is_absolute() or output.exists():
        raise ValueError('absolute_source_and_new_staging_directory_required')
    parts=['"""Exact pinned original read-only functions; no order writer."""\n',
        'from contextlib import closing\nfrom datetime import datetime, timezone\nfrom decimal import Decimal\n',
        'import hashlib\nimport json\nfrom pathlib import Path\nimport re\nimport sqlite3\nimport ssl\nimport stat\nimport urllib.request\n',
        'class ContractError(ValueError): pass\n']
    methods={}
    for relative,digest in PIN.items():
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
        exact_function_sha256=methods,daily_support_sha256=manifest,
        deployment_eligible=False,root_written=False),sort_keys=True,indent=2)+'\n')
    (output/'BUILD_RECEIPT.json').chmod(0o444)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    print(json.dumps(build(a.source,a.output),sort_keys=True))
