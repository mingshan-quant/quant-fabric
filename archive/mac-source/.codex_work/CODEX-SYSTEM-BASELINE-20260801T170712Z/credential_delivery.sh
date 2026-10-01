#!/usr/bin/env bash
set -euo pipefail

echo "RETIRED_FAIL_CLOSED: shared-token credential delivery is not an active recovery path." >&2
echo "Use /opt/quant-fabric/04_reports/worker_admin_recovery_request_v112346_20260730.json and the canonical node-bound credential cutover." >&2
exit 64
