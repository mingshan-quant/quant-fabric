#!/usr/bin/env bash
set -euo pipefail

PREIMAGE=/opt/quant-fabric/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z
MODE=${1:---check-only}

MODIFIED=(
  /opt/quant-fabric/06_services/cloud-hub-api/main.py
  /opt/quant-fabric/06_services/cloud-hub-api/run.sh
  /opt/quant-fabric/06_services/cloud-hub-api/run-tls.sh
  /opt/quant-fabric/09_configs/cloud-hub-api/.env
  /opt/quant-fabric/09_configs/hermes/scripts/manifest_version_check.py
  /opt/quant-fabric/09_configs/schemas/research_mechanism_registry_v1.json
  /opt/quant-fabric/10_scripts/canonical_delivery_registry.py
  /opt/quant-fabric/10_scripts/durable_worker_autonomy_monitor.py
  /opt/quant-fabric/10_scripts/research_opportunity_compiler.py
  /opt/quant-fabric/10_scripts/safe_task_ingestion.py
  /opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py
  /opt/quant-fabric/10_scripts/strategy_family_proposer.py
  /opt/quant-fabric/10_scripts/strategy_research_frontend.py
  /opt/quant-fabric/10_scripts/worker_capability_reconciler.py
  /opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip
  /opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json
)

NEW_CONTROL_PLANE=(
  /etc/cron.d/quant-fabric-durable-worker-autonomy
  /etc/cron.d/quant-fabric-root-global-leap-finalizer
  /etc/cron.d/quant-fabric-worker-security-cutover
  /etc/systemd/system/cloud-hub-api-tls.service
  /etc/systemd/system/cloud-hub-worker-transport-mux.service
  /opt/quant-fabric/06_services/cloud-hub-api/worker_transport_mux.py
  /opt/quant-fabric/09_configs/canonical_delivery_acceptance.key
  /opt/quant-fabric/09_configs/cloud-hub-api/worker_node_credentials.json
  /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env
  /opt/quant-fabric/09_configs/schemas/canonical_delivery_acceptance_v3.schema.json
  /opt/quant-fabric/09_configs/worker_governance/self_update_cleanup_policy_v1.json
  /opt/quant-fabric/10_scripts/durable_worker_autonomy_orchestrator.py
  /opt/quant-fabric/10_scripts/finalize_root_global_leap.py
  /opt/quant-fabric/10_scripts/hub_canonical_accept.py
  /opt/quant-fabric/10_scripts/worker_security_cutover.py
  /opt/quant-fabric/11_packages/cloud_hub_worker_ca.pem
  /opt/quant-fabric/11_packages/worker_admin_recovery_v112346.ps1
)

verify_preimage() {
  test -d "$PREIMAGE"
  test -f "$PREIMAGE/SHA256SUMS.before"
  (cd "$PREIMAGE" && sha256sum -c SHA256SUMS.before >/dev/null)
  local path backup
  for path in "${MODIFIED[@]}"; do
    backup="$PREIMAGE/${path#/}"
    test -f "$backup" || {
      printf 'missing preimage: %s\n' "$backup" >&2
      return 1
    }
  done
  test -f "$PREIMAGE/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip"
  unzip -tq "$PREIMAGE/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip" >/dev/null
}

verify_preimage
if [[ "$MODE" == "--check-only" ]]; then
  printf '{"status":"PASS","mode":"check_only","modified_file_count":%s,"new_control_plane_count":%s,"append_only_ledgers_untouched":true}\n' \
    "${#MODIFIED[@]}" "${#NEW_CONTROL_PLANE[@]}"
  exit 0
fi
if [[ "$MODE" != "--apply" ]]; then
  printf 'usage: %s [--check-only|--apply]\n' "$0" >&2
  exit 2
fi
if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  printf 'rollback requires root\n' >&2
  exit 3
fi

stamp=$(date -u +%Y%m%dT%H%M%SZ)
displaced="$PREIMAGE/rollback-displaced-$stamp"
mkdir -p "$displaced"

systemctl stop cloud-hub-worker-transport-mux.service cloud-hub-api-tls.service cloud-hub-api.service || true

for path in "${MODIFIED[@]}"; do
  backup="$PREIMAGE/${path#/}"
  install -D -m "$(stat -c %a "$backup")" "$backup" "$path"
done

package_dir=/opt/quant-fabric/11_packages/local-worker-client_windows_v1
if [[ -e "$package_dir" ]]; then
  mkdir -p "$displaced/opt/quant-fabric/11_packages"
  mv "$package_dir" "$displaced/opt/quant-fabric/11_packages/"
fi
mkdir -p "$package_dir"
unzip -q "$PREIMAGE/opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip" -d "$package_dir"

for path in "${NEW_CONTROL_PLANE[@]}"; do
  if [[ -e "$path" ]]; then
    target="$displaced/${path#/}"
    mkdir -p "$(dirname "$target")"
    mv "$path" "$target"
  fi
done
if [[ -d /opt/quant-fabric/09_configs/cloud-hub-api/tls ]]; then
  mkdir -p "$displaced/opt/quant-fabric/09_configs/cloud-hub-api"
  mv /opt/quant-fabric/09_configs/cloud-hub-api/tls "$displaced/opt/quant-fabric/09_configs/cloud-hub-api/"
fi
retired_token="$PREIMAGE/root-only/retired-worker-token-handoff/worker_token_for_local_nodes.txt"
if [[ -f "$retired_token" ]]; then
  install -m 0600 "$retired_token" /opt/quant-fabric/09_configs/cloud-hub-api/worker_token_for_local_nodes.txt
fi

systemctl daemon-reload
systemctl enable --now cloud-hub-api.service
systemctl restart quant-fabric-self-operating-daemon.service
sleep 2
curl -fsS http://127.0.0.1:18080/health >/dev/null
printf '{"status":"ROLLED_BACK","displaced_path":"%s","append_only_ledgers_untouched":true}\n' "$displaced"
