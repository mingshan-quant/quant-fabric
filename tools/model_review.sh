#!/bin/bash
# Per-call model override for money-path reviews. Does NOT change any global setting.
# Usage:
#   model_review.sh claude "<prompt>"   -> claude -p, Opus 5.5 at the top effort (max), set per call
#   model_review.sh codex  "<prompt>"   -> codex exec, GPT-6.3 Astra at the top effort (ultra), read-only
# Constitution 23: money path, review and architecture use the highest tier (#1161, docs/MODEL_TIERS.md).
set -euo pipefail
TOOL="${1:?claude|codex}"; PROMPT="${2:?prompt}"
# precheck: refuse a money-path claude review when user-level settings carry hooks, plugins or MCP servers
if [ "$TOOL" = claude ]; then
  python3 -I -c 'import json,os,sys
p=os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "settings.json")
d=json.load(open(p)) if os.path.exists(p) else {}
sys.exit(1 if any(k in d for k in ("hooks","plugins","enabledPlugins","mcpServers")) else 0)' || { echo "refused: user settings contain hooks/plugins/MCP; review them first" >&2; exit 3; }
fi
# --setting-sources user keeps a reviewed checkout's own settings and CLAUDE.md out, so the
# rules come from this script's checkout instead; a PR under review cannot rewrite them.
RULES=""
if [ "$TOOL" = claude ]; then
  ROOT="$(cd "$(dirname "$0")/.." && pwd)"
  # AGENTS.md carries the entry and the constitution; without the rules section it is not the rules.
  grep -qx '## 宪法' "$ROOT/AGENTS.md" 2>/dev/null \
    || { echo "refused: $ROOT/AGENTS.md has no constitution; review rules not loaded" >&2; exit 4; }
  RULES="$(mktemp)"; trap 'rm -f "$RULES"' EXIT
  cat "$ROOT/AGENTS.md" > "$RULES"
fi
case "$TOOL" in
  claude) claude -p "$PROMPT" --model claude-opus-5-5 --effort max --tools "Read,Grep,Glob" --strict-mcp-config \
            --no-session-persistence --setting-sources user --append-system-prompt-file "$RULES" ;;
  codex)  exec codex exec --skip-git-repo-check --ephemeral -m gpt-6.3-astra -c 'model_reasoning_effort="ultra"' \
            -c 'sandbox_mode="read-only"' "$PROMPT" < /dev/null ;;
  *) echo "unknown tool: $TOOL" >&2; exit 2 ;;
esac
