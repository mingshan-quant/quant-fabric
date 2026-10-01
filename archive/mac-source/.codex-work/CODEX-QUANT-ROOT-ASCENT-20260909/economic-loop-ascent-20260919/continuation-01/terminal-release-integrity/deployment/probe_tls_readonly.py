"""Execute only the health reader in memory, with existing public trust; no staging."""
import importlib.util
import json
from pathlib import Path

D = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_read_only_context', D.parent.parent/'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
p0 = json.loads((D/'preflight-p0.json').read_bytes())
plan = {'api_version': p0['http_health']['version'], 'tls': {
    'server_name': 'cloud-hub-01',
    'ca': {'path': '09_configs/cloud-hub-api/tls/worker-ca.pem', 'sha256': p0['tls']['worker-ca.pem']['sha256']},
    'certificate': {'path': '09_configs/cloud-hub-api/tls/server.pem', 'sha256': p0['tls']['server.pem']['sha256']}}}
source = (D/'native_transaction.py').read_text()
code = "namespace={'__name__':'_health_reader_only'}\nexec(compile("+repr(source)+",'<in-memory-read-only-health>','exec'),namespace)\n"
code += 'import json,datetime\nfrom pathlib import Path\n'
code += "print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'health':namespace['health'](Path('/opt/quant-fabric'),"+repr(plan)+")}))\n"
result = context.run(code, 30)
path = context.save('terminal-release-integrity/deployment/tls-health-readonly.json', result)
print(json.dumps({'path': str(path), **result}, indent=2))
