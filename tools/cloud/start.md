# Quant Fabric cloud development

Use the existing isolated checkout at `/workspace/quant-fabric`. If further
isolation is needed, choose it within the current task and write-domain boundaries.
Read the checkout's AGENTS.md first; it is the only rule source. Then read
docs/ENGINEERING_CORE.md for code locations.
Keep existing user changes and do not automatically pull/reset/clean the checkout.

## Runtime initialization

The snapshot retains dependencies and files, not running processes. This selected
workflow is offline development and deterministic tests, including real in-memory
ASGI requests, temporary SQLite databases and synthetic Ed25519 signatures. It
needs no daemon, listener, production ledger, external API key or trading key.
Do not start the cloned deploy/systemd units or Hub/worker/trading/cron services.
Main handles production adoption through the authorization and release rules in
AGENTS.md. This cloud development workflow grants no Mini or Hub write access.
A cloud slice works only on the exclusive candidate Main assigns and hands it back
to Main; it does not act as Main and does not write shared entry files directly.

Run commands from `/workspace/quant-fabric`. Set these variables for uv operations
because the default home cache is read-only in this environment:

```sh
export UV_CACHE_DIR=/workspace/.quant-fabric-cloud/uv-cache
export UV_PYTHON_INSTALL_DIR=/workspace/.quant-fabric-cloud/python
export UV_SYSTEM_CERTS=true
```

Use `.work/dev-venv/bin/python` (Python 3.12.14) for interface/numerical development
and `.work/source-venv/bin/python` (Python 3.11.15) for compiler/source-identity
checks. Explicit interpreter paths work across separate shell calls. Interactive
shells may run `source .work/dev-venv/bin/activate`. Use `uv pip install --python
.work/dev-venv/bin/python` for package installation; pip is not seeded in the venv.
Do not change tracked dependency declarations, lockfiles or source during setup.

Initial readiness checks:

```sh
set -e
cd /workspace/quant-fabric
.work/source-venv/bin/python -I -B -S -c 'import sys; assert sys.version_info[:3] == (3, 11, 15)'
.work/dev-venv/bin/python -I -B -c 'import sys, fastapi, numpy; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; assert sys.version_info[:3] == (3, 12, 14); assert numpy.__version__ == "2.3.5"; k=Ed25519PrivateKey.generate(); k.public_key().verify(k.sign(b"startup-check"), b"startup-check")'
uv pip check --python .work/dev-venv/bin/python
```

If a required interpreter or package is absent, execute the saved install_script
from `/workspace/quant-fabric` (a copy is retained at
`/workspace/.quant-fabric-cloud/install.sh`). It installs exact Python versions,
the 13 ASGI/crypto pins extracted from deploy/requirements-api-snapshot.txt, and
the pinned numpy==2.3.5. It uses ignored `.work/` environments and an external cache,
preserves existing environments and checks their Python versions. It does not
install all Hermes/Freqtrade production dependencies. Keep inherited proxies, CA
trust, TLS checks and artifact verification enabled. Required download hosts are
already covered by the package-manager network preset; no new secrets are needed
for this offline workflow. GitHub read access uses existing platform auth.

## Relevant validation

Run affected named suites from the repository root. Use the source interpreter for
`tests/tools/test_entry_docs.py` and `tests/tools/test_repository_budget.py`, and the dev interpreter for
ASGI and numerical tests. For example, to check a research API change:

```sh
QF_REQUIRE_ASGI=1 OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 \
    .work/dev-venv/bin/python -I -B tests/runtime/test_research_api_v1.py -v
```

For entry navigation, run `.work/source-venv/bin/python -I -B tools/repository_checks/validate_current_entry.py`.
For a PR delta, run `.work/source-venv/bin/python -I -B tools/repository_checks/check_repository_budget.py --base BASE_SHA --head HEAD_SHA`
with the full, distinct commit SHAs. Responsibility byte changes are observations,
not an acceptance gate. Existing content, path and file checks still apply; the
result proves neither semantic approval nor automatic CI adoption.
If the task calls for the full eight-suite dev baseline, run [validate-dev.sh](validate-dev.sh).
Avoid repository-wide discovery and bulk imports. Use `git status --short --untracked-files=all`
to check the working tree after validation. There is no separate application build.

QF_REQUIRE_ASGI=1 makes required HTTP tests fail instead of silently skipping
missing FastAPI/crypto. Record the selected suites, actual pass/failure/skip counts and source commit.
Never use the current candidate as its own historical baseline. Investigate any
new failure or dependency-related skip before claiming readiness. This baseline
does not demonstrate production deployment, actual research yield, live trading,
or restoration in a fresh task. Logs are retained under
`/workspace/.quant-fabric-cloud/logs/`; `.work/` is intentionally Git-ignored.
