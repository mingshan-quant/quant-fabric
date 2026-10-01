#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
TARGET="$ROOT/10_scripts/v8_canonical_kernel.py"
PREIMAGE="$ROOT/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/preimage_v81_root/v8_canonical_kernel.py"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"
EXPECTED_CURRENT=6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d
EXPECTED_PREIMAGE=3f0b358dd0dad7eabcd7f836de7eaeaae073067f957af512a581fccf149e13b7
MODE="${1:---apply}"

current_sha="$(sha256sum "$TARGET" | awk '{print $1}')"
preimage_sha="$(sha256sum "$PREIMAGE" | awk '{print $1}')"
test "$current_sha" = "$EXPECTED_CURRENT"
test "$preimage_sha" = "$EXPECTED_PREIMAGE"
"$PYTHON" -m py_compile "$PREIMAGE"

if test "$MODE" = "--check"; then
  printf '%s\n' "KERNEL_ROLLBACK_CHECK=PASS" "CURRENT_SHA256=$current_sha" "PREIMAGE_SHA256=$preimage_sha"
  exit 0
fi
test "$MODE" = "--apply"

temporary="$TARGET.rollback.$$"
cp "$PREIMAGE" "$temporary"
chmod --reference="$TARGET" "$temporary"
mv -f "$temporary" "$TARGET"
"$PYTHON" -m py_compile "$TARGET"
test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$EXPECTED_PREIMAGE"
printf '%s\n' "KERNEL_ROLLBACK=PASS" "RESTORED_SHA256=$EXPECTED_PREIMAGE"
