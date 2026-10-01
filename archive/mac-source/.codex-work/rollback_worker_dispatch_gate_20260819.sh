#!/usr/bin/env bash
set -euo pipefail

target=/opt/quant-fabric/10_scripts/worker_dispatch_gate.py
preimage=/opt/quant-fabric/08_backups/CODEX-V60-ROOT-CLOSURE-20260819T123500Z/worker_dispatch_gate.py.preimage
expected=7d917558e2e48f70af163ba1061a737b7b7fb3b21ba8bba5dd6b6f37041da682

actual=$(sha256sum "$preimage" | awk '{print $1}')
test "$actual" = "$expected"
install -m 0755 "$preimage" "$target"
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m py_compile "$target"
systemctl restart cloud-hub-api.service
sleep 3
systemctl restart quant-fabric-self-operating-daemon.service
sleep 3
curl -ksSf --max-time 5 https://127.0.0.1:18080/health >/dev/null
echo "worker_dispatch_gate rollback restored $expected"
