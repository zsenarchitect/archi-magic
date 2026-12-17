#!/usr/bin/env bash
# Antigravity SessionStart hook: injects plugins/core/hooks/session-rules.md as a system message.
# Outputs strict Antigravity SessionStart protojson on stdout:
#   {"injectSteps":[{"systemMessage":{"systemMessage":"..."}}]}
# Fails open: on any error, prints {} and exits 0. Never blocks a session.

fail_open() {
    printf '{}\n'
    exit 0
}

REPO_ROOT=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --repo-root)
            if [ "$#" -lt 2 ]; then
                fail_open
            fi
            REPO_ROOT="$2"
            shift 2
            ;;
        --repo-root=*)
            REPO_ROOT="${1#--repo-root=}"
            shift
            ;;
        -*)
            fail_open
            ;;
        *)
            if [ -z "$REPO_ROOT" ]; then
                REPO_ROOT="$1"
            else
                fail_open
            fi
            shift
            ;;
    esac
done

if [ -z "$REPO_ROOT" ]; then
    SCRIPT_DIR="$(cd "$(dirname "$0")" 2>/dev/null && pwd -P)" || fail_open
    REPO_ROOT="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd -P)" || fail_open
else
    REPO_ROOT="$(cd "$REPO_ROOT" 2>/dev/null && pwd -P)" || fail_open
fi

RULES_FILE="$REPO_ROOT/plugins/core/hooks/session-rules.md"
if [ ! -f "$RULES_FILE" ] || [ ! -r "$RULES_FILE" ]; then
    fail_open
fi

if ! command -v python3 >/dev/null 2>&1; then
    fail_open
fi

OUT="$(python3 - "$REPO_ROOT" "$RULES_FILE" 2>/dev/null <<'PY'
import json
import sys

repo_root = sys.argv[1]
rules_file = sys.argv[2]

with open(rules_file, "r", encoding="utf-8") as fh:
    rules = fh.read()

if not rules.strip():
    sys.exit(1)

rules = rules.replace("{PLUGIN_ROOT}", repo_root)
payload = {"injectSteps": [{"systemMessage": {"systemMessage": rules}}]}
sys.stdout.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=True))
PY
)" || fail_open

if [ -z "$OUT" ]; then
    fail_open
fi

printf '%s\n' "$OUT"
exit 0
