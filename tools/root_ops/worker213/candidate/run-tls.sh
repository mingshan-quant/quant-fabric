#!/bin/bash
set -euo pipefail

cd /opt/quant-fabric/06_services/cloud-hub-api
set -a
source /opt/quant-fabric/09_configs/cloud-hub-api/.env
if [[ -r /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env ]]; then
    source /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env
fi
set +a
export WORKER_HTTPS_BASE_URL=https://47.239.19.85:18080

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/11_packages/research_supply/run-source-c9b3a1822dff5308250eb03b136a61333b343b452628a73297b0f425eb8c3110/runtime/research_run_bootstrap.py --root /opt/quant-fabric --profile /opt/quant-fabric/11_packages/research_supply/run-source-c9b3a1822dff5308250eb03b136a61333b343b452628a73297b0f425eb8c3110/profile.json --profile-sha256 8cdbfcadeab107494f8a044d48f8fd6892b8c9a3254758d06daca77bffa04790 --owner-scope /opt/quant-fabric/11_packages/research_supply/api-finite-effect-20261014/owners/903ae078ed5dda579dfe251548bd89c7d8037b2f8bdd04a5efba8b6cf5ad20cd.json --owner-scope-sha256 903ae078ed5dda579dfe251548bd89c7d8037b2f8bdd04a5efba8b6cf5ad20cd --entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn --entry-sha256 27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2 -- qf_current_eligible_api_entry_r8_r2:create_app --factory \
  --host 127.0.0.1 \
  --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header \
  --log-level info
