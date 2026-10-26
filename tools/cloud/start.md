# Quant Fabric cloud development

Use the existing checkout at `/workspace/quant-fabric`. Each cloud task is already
isolated; do not create a Git worktree unless the user explicitly requests one.
Read the checkout's AGENTS.md, ROLES_SCOREBOARD.md and docs/ENGINEERING_CORE.md.
Keep existing user changes and do not automatically pull/reset/clean the checkout.

## Runtime initialization

The snapshot retains dependencies and files, not running processes. This selected
workflow is offline development and deterministic tests, including real in-memory
ASGI requests, temporary SQLite databases and synthetic Ed25519 signatures. It
needs no daemon, listener, production ledger, external API key or trading key.
Do not start the cloned deploy/systemd units or Hub/worker/trading/cron services.
Production deployment and Windows on-site operation require separate authorization
and their documented canonical paths, runtime evidence and credentials.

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
the CI's numpy==2.3.5. It uses ignored `.work/` environments and an external cache,
preserves existing environments and checks their Python versions. It does not
install all Hermes/Freqtrade production dependencies. Keep inherited proxies, CA
trust, TLS checks and artifact verification enabled. Required download hosts are
already covered by the package-manager network preset; no new secrets are needed
for this offline workflow. GitHub read access uses existing platform auth.

## Relevant validation

Select affected named tests from `.github/workflows/`; never run repository-wide
test discovery or bulk-import business modules. The full onboarding baseline below
was executed on this checkout. All commands use the repository root as cwd and
leave tracked files unchanged. Do not rerun unrelated suites after relevant checks
pass. There is no separate application build for this workflow; the native12 and
worker214 tests reconstruct and verify the source/compiler artifacts in temporary
directories.

```sh
set -e
cd /workspace/quant-fabric
.work/source-venv/bin/python -I -B tools/validate_current_entry.py
for name in test_entry_contract test_repository_budget test_native12_source_contract test_native12_author_stop test_worker214_source_contract; do
    .work/source-venv/bin/python -I -B -S "tests/$name.py" -v || exit "$?"
done
export QF_REQUIRE_ASGI=1
export OPENBLAS_NUM_THREADS=2
export OMP_NUM_THREADS=2
for name in test_research_contract_v1 test_research_api_v1 test_engineering_client_v1 test_r40_status_writer_roundtrip test_r41_result_api test_projection_byte_budget test_readonly_board_delivery test_r41_feedback_gzip_bridge test_r41_cost_http test_r41_l0_vectorized test_r41_l0_downstream_selector_v2; do
    .work/dev-venv/bin/python -I -B "tests/$name.py" -v || exit "$?"
done
git status --short --untracked-files=all
```

QF_REQUIRE_ASGI=1 makes required HTTP tests fail instead of silently skipping
missing FastAPI/crypto. Expected baseline: 201 passing unittest cases, two skipped
optional historical projection comparisons (no fixed QF_PROJECTION_BASELINE file),
26 separately passing native12 author STOP controls, and 106 local links checked.
Never use the current candidate as its own historical baseline. Investigate any
new failure or dependency-related skip before claiming readiness. This baseline
does not demonstrate production deployment, actual research yield, live trading,
or restoration in a fresh task. Logs are retained under
`/workspace/.quant-fabric-cloud/logs/`; `.work/` is intentionally Git-ignored.
