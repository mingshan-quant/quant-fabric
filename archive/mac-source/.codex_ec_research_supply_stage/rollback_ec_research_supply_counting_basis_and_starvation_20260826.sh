#!/bin/bash
set -euo pipefail

# Restore the exact active-path pre-image only when the live files still match
# this delivery.  Refuse to overwrite a later operator or independent-review
# change, and retain the new detector as a rollback artifact rather than
# deleting it.
ROOT=/opt/quant-fabric
SCRIPTS="$ROOT/10_scripts"
BACKUP="$ROOT/08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826"
PREIMAGE="$BACKUP/preimage"
RETIRED="$BACKUP/rollback-retired"
LOCK=/run/lock/quant-fabric-research-observer.lock

declare -A EXPECTED=(
  ["$SCRIPTS/v81_information_gain_controller.py"]=190f621398086341778b2964a4cdfc3593a04ff2d25a6e699c60c87e31264699
  ["$SCRIPTS/autonomy_sleep_wake.py"]=d4d73f248562286da8d4c3c70b38b63665937a710c41e0eaf573cabcdad1dafe
  ["$SCRIPTS/owner_attention_gate.py"]=940a13848ec490821575c983ebdf23df6827db2126a7a2d12f178f974f32279c
  ["$SCRIPTS/worker_sleep_sentinel.sh"]=dd5c682569f119a75ddf31a6a2a434340572fb77cf93fe2dfd94a3687fea4b28
  ["$SCRIPTS/research_supply_starvation_detector.py"]=cb643c07963b1f15f5e7d42819e3a51f021461ffbd794ee1e978b92601ecc724
)

if [[ "${1:-}" == "--verify-only" ]]; then
  for path in "${!EXPECTED[@]}"; do
    actual=$(sha256sum "$path" | awk '{print $1}')
    printf '%s expected=%s actual=%s\n' "$path" "${EXPECTED[$path]}" "$actual"
    [[ "$actual" == "${EXPECTED[$path]}" ]] || exit 42
  done
  exit 0
fi

exec 9>"$LOCK"
flock -w 30 9
for path in "${!EXPECTED[@]}"; do
  actual=$(sha256sum "$path" | awk '{print $1}')
  [[ "$actual" == "${EXPECTED[$path]}" ]] || {
    printf 'rollback_refused_live_hash_mismatch path=%s expected=%s actual=%s\n' "$path" "${EXPECTED[$path]}" "$actual" >&2
    exit 42
  }
done

mkdir -p "$RETIRED"
mv "$SCRIPTS/research_supply_starvation_detector.py" "$RETIRED/research_supply_starvation_detector.py"
install -m 0644 "$PREIMAGE/v81_information_gain_controller.py" "$SCRIPTS/.v81_information_gain_controller.py.rollback"
mv -f "$SCRIPTS/.v81_information_gain_controller.py.rollback" "$SCRIPTS/v81_information_gain_controller.py"
install -m 0644 "$PREIMAGE/autonomy_sleep_wake.py" "$SCRIPTS/.autonomy_sleep_wake.py.rollback"
mv -f "$SCRIPTS/.autonomy_sleep_wake.py.rollback" "$SCRIPTS/autonomy_sleep_wake.py"
install -m 0644 "$PREIMAGE/owner_attention_gate.py" "$SCRIPTS/.owner_attention_gate.py.rollback"
mv -f "$SCRIPTS/.owner_attention_gate.py.rollback" "$SCRIPTS/owner_attention_gate.py"
install -m 0755 "$PREIMAGE/worker_sleep_sentinel.control-plane.sh" "$SCRIPTS/.worker_sleep_sentinel.sh.rollback"
mv -f "$SCRIPTS/.worker_sleep_sentinel.sh.rollback" "$SCRIPTS/worker_sleep_sentinel.sh"

PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"$PY" -m py_compile \
  "$SCRIPTS/v81_information_gain_controller.py" \
  "$SCRIPTS/autonomy_sleep_wake.py" \
  "$SCRIPTS/owner_attention_gate.py"
bash -n "$SCRIPTS/worker_sleep_sentinel.sh"
sha256sum \
  "$SCRIPTS/v81_information_gain_controller.py" \
  "$SCRIPTS/autonomy_sleep_wake.py" \
  "$SCRIPTS/owner_attention_gate.py" \
  "$SCRIPTS/worker_sleep_sentinel.sh" \
  "$RETIRED/research_supply_starvation_detector.py"
