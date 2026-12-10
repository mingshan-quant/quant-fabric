#!/bin/bash
# Per-call model override for money-path reviews. Does NOT change any global setting.
# Usage:
#   model_review.sh claude "<prompt>"   -> claude -p with the top tier, effort set per call
#   model_review.sh codex  "<prompt>"   -> codex exec resume/exec with high reasoning effort
set -euo pipefail
TOOL="${1:?claude|codex}"; PROMPT="${2:?prompt}"
case "$TOOL" in
  claude) exec claude -p "$PROMPT" --model claude-opus-5-5 --effort high --tools "Read,Grep,Glob" \
            --no-session-persistence --setting-sources user ;;
  codex)  exec codex exec --skip-git-repo-check --ephemeral -c 'model_reasoning_effort="high"' \
            -c 'sandbox_mode="read-only"' "$PROMPT" < /dev/null ;;
  *) echo "unknown tool: $TOOL" >&2; exit 2 ;;
esac
