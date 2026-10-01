#!/usr/bin/env bash
# Attach official shallow Git metadata to an already hash-verified source archive.
set -euo pipefail
STAGE=/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade
FINAL=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909
COMMIT=2237be355906fbe6065ce1815711eee52b2d646e
REPO=${1:?source directory required}
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
test "$(realpath "$REPO")" = "$REPO"
case "$REPO" in
  "$STAGE/candidate") ;;
  "$FINAL") test "${2:-}" = --authorize-final-path ;;
  *) printf 'Source directory outside the pinned deployment paths\n'; exit 2 ;;
esac
test ! -e "$REPO/.git" || { printf 'Git metadata already exists; inspect, do not overwrite\n'; exit 2; }
export HOME="$STAGE/build-home" GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
git init -q --initial-branch=codex/hermes-v0.21.1-pinned "$REPO"
git -C "$REPO" remote add origin https://github.com/NousResearch/hermes-agent.git
timeout -k 5 120 git -C "$REPO" -c fetch.parallel=1 fetch --depth=1 --filter=blob:none --no-tags origin "$COMMIT"
test "$(git -C "$REPO" rev-parse FETCH_HEAD)" = "$COMMIT"
git -C "$REPO" update-ref --no-deref HEAD "$COMMIT"
git -C "$REPO" read-tree HEAD
test "$(git -C "$REPO" rev-parse --is-shallow-repository)" = true
test -z "$(GIT_OPTIONAL_LOCKS=0 git -C "$REPO" status --porcelain=v1)"
printf 'EXACT_SHALLOW_REVISION=%s; TRACKED_AND_UNTRACKED_STATUS_CLEAN\n' "$COMMIT"
