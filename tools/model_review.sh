#!/bin/bash
# Per-call model override for money-path reviews. Does NOT change any global setting.
# Usage:
#   model_review.sh claude "<prompt>"   -> claude -p with the top tier, effort set per call
#   model_review.sh codex  "<prompt>"   -> codex exec resume/exec with high reasoning effort
set -euo pipefail
TOOL="${1:?claude|codex}"; PROMPT="${2:?prompt}"
# precheck: refuse a money-path claude review when user-level settings carry hooks, plugins or MCP servers
if [ "$TOOL" = claude ]; then
  python3 -I -c 'import json,os,sys
p=os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "settings.json")
d=json.load(open(p)) if os.path.exists(p) else {}
sys.exit(1 if any(d.get(k) for k in ("hooks","plugins","enabledPlugins","mcpServers")) else 0)' || { echo "refused: user settings contain hooks/plugins/MCP; review them first" >&2; exit 3; }
fi
case "$TOOL" in
  claude) exec claude -p "$PROMPT" --model claude-opus-5-5 --effort high --tools "Read,Grep,Glob" --strict-mcp-config \
            --no-session-persistence --setting-sources user ;;
  codex)  exec codex exec --skip-git-repo-check --ephemeral -c 'model_reasoning_effort="high"' \
            -c 'sandbox_mode="read-only"' "$PROMPT" < /dev/null ;;
  *) echo "unknown tool: $TOOL" >&2; exit 2 ;;
esac
