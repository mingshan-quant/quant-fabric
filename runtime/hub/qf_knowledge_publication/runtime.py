"""Project publication dependencies belong to the API environment, not Hermes."""
import hashlib
import importlib
import importlib.metadata
import json
import sys

PYTHON = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
PACKAGES = {
    'httplib2': 'httplib2',
    'google-api-python-client': 'googleapiclient.discovery',
    'google-auth': 'google.auth',
    'google-auth-httplib2': 'google_auth_httplib2',
    'requests': 'requests',
}


def snapshot(native_path):
    identity = {'schema': 'publication-runtime/v1', 'python': sys.executable,
                'python_version': sys.version, 'packages': {}, 'native_sha256': None}
    missing = []
    for package, module in PACKAGES.items():
        try:
            identity['packages'][package] = importlib.metadata.version(package)
            importlib.import_module(module)
        except Exception:
            missing.append(package)
    try:
        identity['native_sha256'] = hashlib.sha256(native_path.read_bytes()).hexdigest()
    except OSError:
        missing.append('native_google_skill')
    identity['unavailable'] = sorted(missing)
    identity['fingerprint'] = hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return identity
