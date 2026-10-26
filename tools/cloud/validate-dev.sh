#!/usr/bin/env bash
set -euo pipefail
cd /workspace/quant-fabric
export QF_REQUIRE_ASGI=1
export OPENBLAS_NUM_THREADS=2
export OMP_NUM_THREADS=2
mkdir -p /workspace/.quant-fabric-cloud/logs/dev
.work/dev-venv/bin/python -I -B -c \
    'import fastapi, numpy; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; assert numpy.__version__ == "2.3.5"'
failed=0
for target in \
    test_research_contract_v1 \
    test_research_api_v1 \
    test_engineering_client_v1 \
    test_r40_status_writer_roundtrip \
    test_r41_result_api \
    test_projection_byte_budget \
    test_readonly_board_delivery \
    test_r41_feedback_gzip_bridge \
    test_r41_cost_http \
    test_r41_l0_vectorized \
    test_r41_l0_downstream_selector_v2
do
    logfile="/workspace/.quant-fabric-cloud/logs/dev/${target}.log"
    if .work/dev-venv/bin/python -I -B "tests/${target}.py" -v >"$logfile" 2>&1; then
        printf '%s PASS\n' "$target"
        tail -n 4 "$logfile"
    else
        failed=1
        printf '%s FAIL\n' "$target"
        cat "$logfile"
    fi
done
exit "$failed"
