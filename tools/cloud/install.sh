#!/usr/bin/env bash
set -euo pipefail

cd /workspace/quant-fabric
export UV_CACHE_DIR=/workspace/.quant-fabric-cloud/uv-cache
export UV_PYTHON_INSTALL_DIR=/workspace/.quant-fabric-cloud/python
export UV_SYSTEM_CERTS=true
export UV_NO_PROGRESS=1
export UV_CONCURRENT_DOWNLOADS=4
export UV_CONCURRENT_INSTALLS=2
export UV_CONCURRENT_BUILDS=2
mkdir -p /workspace/.quant-fabric-cloud

# Preserve the checkout and its lockfiles; do not start production services.
uv python install --no-bin 3.11.15 3.12.14
if [[ ! -e .work/source-venv ]]; then
    uv venv --python 3.11.15 --managed-python .work/source-venv
fi
if [[ ! -e .work/dev-venv ]]; then
    uv venv --python 3.12.14 --managed-python .work/dev-venv
fi
.work/source-venv/bin/python -I -B -S -c \
    'import sys; assert sys.version_info[:3] == (3, 11, 15), "source-venv Python mismatch"'
.work/dev-venv/bin/python -I -B -S -c \
    'import sys; assert sys.version_info[:3] == (3, 12, 14), "dev-venv Python mismatch"'

# Match the isolated ASGI job, adding its pinned crypto dependencies and the
# same numerical fixture dependency used by the repository's numerical CI.
.work/dev-venv/bin/python -I -B - <<'PY'
from pathlib import Path

names = {
    'annotated-doc', 'annotated-types', 'anyio', 'fastapi', 'idna',
    'pydantic', 'pydantic_core', 'starlette', 'typing-inspection',
    'typing_extensions', 'cryptography', 'cffi', 'pycparser',
}
lines = Path('deploy/requirements-api-snapshot.txt').read_text().splitlines()
pins = {line.split('==')[0]: line for line in lines if '==' in line}
if not names <= pins.keys():
    raise SystemExit('API snapshot missing required exact dependency pins')
Path('/workspace/.quant-fabric-cloud/dev-requirements.txt').write_text(
    '\n'.join(pins[name] for name in sorted(names)) + '\nnumpy==2.3.5\n'
)
PY
uv pip install --python .work/dev-venv/bin/python --no-deps --only-binary :all: \
    -r /workspace/.quant-fabric-cloud/dev-requirements.txt
uv pip check --python .work/dev-venv/bin/python
.work/source-venv/bin/python -I -B -S -c \
    'import sys; assert sys.version_info[:3] == (3, 11, 15); print(sys.version)'
.work/dev-venv/bin/python -I -B - <<'PY'
import fastapi
import numpy
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

assert numpy.__version__ == '2.3.5'
key = Ed25519PrivateKey.generate()
key.public_key().verify(key.sign(b'cloud-setup-check'), b'cloud-setup-check')
print(f'FastAPI {fastapi.__version__}; numpy {numpy.__version__}; Ed25519 verified')
PY
