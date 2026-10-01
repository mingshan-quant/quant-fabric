#!/usr/bin/env bash
set -euo pipefail

mode="${1:---check-only}"
root="/opt/quant-fabric"
target="$root/10_scripts/durable_worker_autonomy_monitor.py"
backup="$root/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z/increments/canonical_current_identity_20260801T141302Z/durable_worker_autonomy_monitor.py.before"
lock="$root/14_ledgers/.durable_worker_autonomy_monitor.lock"
python="$root/06_services/cloud-hub-api/venv/bin/python"
before_sha="c39080d9406a45e827d81e2788b09533b814466d2cf990ade533bbd338a034a2"
after_sha="880ec27b509ac585a64fecde750e39bd830d7d84898f4ffdc256304419c8bde5"

actual_backup="$(sha256sum "$backup" | awk '{print $1}')"
[[ "$actual_backup" == "$before_sha" ]] || {
  echo "backup SHA mismatch: $actual_backup" >&2
  exit 1
}
"$python" -m py_compile "$backup"

if [[ "$mode" == "--check-only" ]]; then
  actual_target="$(sha256sum "$target" | awk '{print $1}')"
  printf '{"status":"PASS","mode":"check-only","backup_sha256":"%s","target_sha256":"%s"}\n' "$actual_backup" "$actual_target"
  exit 0
fi

[[ "$mode" == "--restore" ]] || {
  echo "usage: $0 [--check-only|--restore]" >&2
  exit 2
}

actual_target="$(sha256sum "$target" | awk '{print $1}')"
[[ "$actual_target" == "$after_sha" ]] || {
  echo "target drifted; refusing rollback: $actual_target" >&2
  exit 1
}

flock -x "$lock" install -m 0755 "$backup" "$target"
"$python" -m py_compile "$target"
restored_sha="$(sha256sum "$target" | awk '{print $1}')"
[[ "$restored_sha" == "$before_sha" ]] || {
  echo "restore SHA mismatch: $restored_sha" >&2
  exit 1
}
printf '{"status":"PASS","mode":"restore","restored_sha256":"%s"}\n' "$restored_sha"
