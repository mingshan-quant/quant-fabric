"""Fixed stdlib-only environment observer; run by actual qualified venv in
Mac's existing no-network qualification unit. No SDK, credentials or grants."""
import hashlib
import importlib.util
import importlib.metadata
import json
from pathlib import Path
import sys

DISTRIBUTIONS={'httpx':'httpx','openai':'openai','dotenv':'python-dotenv','yaml':'PyYAML'}

def collect():
    dependencies={}
    for module,distribution in DISTRIBUTIONS.items():
        spec=importlib.util.find_spec(module)
        row={'found':spec is not None,'origin':None,'sha256':None,'version':None}
        if spec is not None and spec.origin is not None:
            p=Path(spec.origin).resolve();row.update(origin=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            try:row['version']=importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:pass
        dependencies[module]=row
    executable=Path(sys.executable)
    return {'schema':'quant-fabric/python-environment-observation/1','probe_source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'invocation':str(executable.absolute()),'resolved_binary':str(executable.resolve()),'binary_sha256':hashlib.sha256(executable.resolve().read_bytes()).hexdigest(),'prefix':sys.prefix,'base_prefix':sys.base_prefix,'dependencies':dependencies,'SDK_imported_by_probe':False,'SDK_already_present':any(n in sys.modules for n in ('run_agent','agent','hermes_cli')),'provider_called_by_probe':False}

if __name__=='__main__':
    if len(sys.argv)!=1:raise SystemExit('No arguments permitted')
    print(json.dumps(collect(),sort_keys=True))
