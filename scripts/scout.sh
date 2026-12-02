#!/usr/bin/env bash
# scout.sh — dispatch a task to Sharpguy (cheap Haiku market scout) and print only his reply.
# Usage: ./scout.sh "task text"
set -euo pipefail

if [ $# -eq 0 ]; then
  echo 'usage: scout.sh "<task>"' >&2
  exit 1
fi

TASK="$*"
out=$(openclaw agent --agent sharpguy --json -m "$TASK" 2>/dev/null || true)

printf '%s' "$out" | python3 -c '
import json, sys
raw = sys.stdin.read().strip()
try:
    d = json.loads(raw)
except Exception:
    print(raw[:4000] or "scout: no output (agent run failed)")
    sys.exit(0)

def find(o, key):
    if isinstance(o, dict):
        if isinstance(o.get(key), str):
            return o[key]
        for v in o.values():
            r = find(v, key)
            if r:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find(v, key)
            if r:
                return r
    return None

txt = find(d, "finalAssistantVisibleText") or find(d, "finalAssistantRawText")
model = find(d, "winnerModel") or "?"
print(txt.strip() if txt else "scout: no reply text (model=%s)" % model)
'
