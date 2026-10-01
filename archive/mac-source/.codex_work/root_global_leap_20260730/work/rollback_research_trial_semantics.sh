#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"
TARGET="$ROOT/10_scripts/research_opportunity_compiler.py"
PREIMAGE="$ROOT/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z/increments/research_trial_semantics_20260730T210000Z/research_opportunity_compiler.py"
PREIMAGE_SHA=507b4f79323f97788d8f20e1b24ee44acd7ae994f07f1bfafaa9d67542e726a1
FINALIZER_TARGET="$ROOT/10_scripts/finalize_root_global_leap.py"
FINALIZER_PREIMAGE="$ROOT/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z/increments/research_trial_semantics_20260730T210000Z/finalize_root_global_leap.py"
FINALIZER_PREIMAGE_SHA=e9a9070d499c4a2e04fb9b8e5d348f8df66e07662831976ad78828adf5964245

actual_preimage_sha="$(sha256sum "$PREIMAGE" | awk '{print $1}')"
if [[ "$actual_preimage_sha" != "$PREIMAGE_SHA" ]]; then
  printf '{"status":"ABORTED","reason":"preimage_hash_mismatch","expected":"%s","actual":"%s"}\n' \
    "$PREIMAGE_SHA" "$actual_preimage_sha"
  exit 2
fi
actual_finalizer_preimage_sha="$(sha256sum "$FINALIZER_PREIMAGE" | awk '{print $1}')"
if [[ "$actual_finalizer_preimage_sha" != "$FINALIZER_PREIMAGE_SHA" ]]; then
  printf '{"status":"ABORTED","reason":"finalizer_preimage_hash_mismatch","expected":"%s","actual":"%s"}\n' \
    "$FINALIZER_PREIMAGE_SHA" "$actual_finalizer_preimage_sha"
  exit 2
fi

if [[ "${1:-}" == "--check-only" ]]; then
  "$PYTHON" -m py_compile "$PREIMAGE" "$FINALIZER_PREIMAGE"
  printf '{"status":"PASS","mode":"check_only","compiler_preimage_sha256":"%s","finalizer_preimage_sha256":"%s"}\n' \
    "$PREIMAGE_SHA" "$FINALIZER_PREIMAGE_SHA"
  exit 0
fi

if [[ "${1:-}" != "--apply" || "${CODEX_ROLLBACK_APPROVED:-}" != "YES" ]]; then
  printf '{"status":"ABORTED","reason":"explicit_approval_required","usage":"CODEX_ROLLBACK_APPROVED=YES %s --apply"}\n' "$0"
  exit 3
fi

temporary="${TARGET}.rollback.$$"
finalizer_temporary="${FINALIZER_TARGET}.rollback.$$"
install -m 0755 "$PREIMAGE" "$temporary"
install -m 0755 "$FINALIZER_PREIMAGE" "$finalizer_temporary"
"$PYTHON" -m py_compile "$temporary" "$finalizer_temporary"
mv -f "$temporary" "$TARGET"
mv -f "$finalizer_temporary" "$FINALIZER_TARGET"
"$PYTHON" "$TARGET" --dry-run >/dev/null
printf '{"status":"ROLLED_BACK","compiler_sha256":"%s","finalizer_sha256":"%s"}\n' \
  "$(sha256sum "$TARGET" | awk '{print $1}')" \
  "$(sha256sum "$FINALIZER_TARGET" | awk '{print $1}')"
