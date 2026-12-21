#!/usr/bin/env bash
# Tests scripts/install-provider.sh and providers/antigravity/session-rules-hook.sh
# in a temporary directory. Never touches a real workspace or real $HOME.
# Exit 0 = all checks pass.

set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd -P)"
INSTALLER="$REPO/scripts/install-provider.sh"
HOOK_SH="$REPO/providers/antigravity/session-rules-hook.sh"

BASE="$(mktemp -d "${TMPDIR:-/tmp}/am-prov-sh-XXXXXX")"
BASE="$(cd "$BASE" && pwd -P)"
cleanup() {
    rm -rf "$BASE"
}
trap cleanup EXIT

CHECKS=0
FAIL=0

check() {
    local ok="$1"
    local name="$2"
    CHECKS=$((CHECKS + 1))
    if [ "$ok" -eq 0 ]; then
        printf '  ok   %s\n' "$name"
    else
        printf '  FAIL %s\n' "$name"
        FAIL=$((FAIL + 1))
    fi
}

# Fake pyrevit executable: logs "$PWD|$*" to $LOG.
LOG="$BASE/pyrevit-log.txt"
FAKE_PYREVIT="$BASE/fake-pyrevit"
cat >"$FAKE_PYREVIT" <<EOF
#!/usr/bin/env bash
printf '%s|%s\n' "\$PWD" "\$*" >>"$LOG"
exit 0
EOF
chmod +x "$FAKE_PYREVIT"

# Discover expected skills from repo.
EXPECTED_SKILLS=()
for root in "$REPO/skills" "$REPO"/plugins/*/skills; do
    [ -d "$root" ] || continue
    for d in "$root"/*; do
        [ -d "$d" ] || continue
        [ -f "$d/SKILL.md" ] || continue
        EXPECTED_SKILLS+=("$(basename "$d")")
    done
done
SKILL_COUNT="${#EXPECTED_SKILLS[@]}"
if [ "$SKILL_COUNT" -gt 10 ]; then
    check 0 "repo has skill folders ($SKILL_COUNT)"
else
    check 1 "repo has skill folders ($SKILL_COUNT)"
fi

FIRST_SKILL="${EXPECTED_SKILLS[0]}"
SECOND_SKILL="${EXPECTED_SKILLS[1]}"

# ---- Case 1: antigravity existing config merge, what-if, idempotency, remove ----
printf 'Case: antigravity (what-if, merge, idempotency, remove)\n'
WS_AG="$BASE/ws-antigravity"
mkdir -p "$WS_AG/.agents/skills/$FIRST_SKILL"
printf 'mine\n' >"$WS_AG/.agents/skills/$FIRST_SKILL/mine.txt"
EXTERNAL_TARGET="$BASE/external-skill"
mkdir -p "$EXTERNAL_TARGET"
ln -s "$EXTERNAL_TARGET" "$WS_AG/.agents/skills/user-external-skill"

AG_AGENTS="$WS_AG/AGENTS.md"
printf '# Own rules\n\nKeep this line.\n' >"$AG_AGENTS"
ORIG_AGENTS="$(cat "$AG_AGENTS")"

AG_MCP="$WS_AG/.agents/mcp_config.json"
cat >"$AG_MCP" <<'EOF'
{
  "customFlag": true,
  "mcpServers": {
    "rhino-mcp": {
      "command": "node",
      "args": ["router-launcher.mjs"]
    }
  }
}
EOF
ORIG_MCP="$(cat "$AG_MCP")"

AG_HOOKS="$WS_AG/.agents/hooks.json"
cat >"$AG_HOOKS" <<'EOF'
{
  "user-custom-hook": {
    "SessionStart": [
      {
        "type": "command",
        "command": "echo keep",
        "timeout": 5
      }
    ]
  }
}
EOF
ORIG_HOOKS="$(cat "$AG_HOOKS")"

rm -f "$LOG"
OUT_W="$(bash "$INSTALLER" --provider antigravity --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" --what-if 2>&1)"
RC_W=$?
check "$RC_W" "antigravity: --what-if exits 0"
printf '%s' "$OUT_W" | grep -q '\[what-if\]'
check $? "antigravity: --what-if prints plan"
[ ! -e "$WS_AG/.agents/skills/$SECOND_SKILL" ] && [ ! -L "$WS_AG/.agents/skills/$SECOND_SKILL" ]
check $? "antigravity: --what-if creates no symlink"
[ "$(cat "$AG_AGENTS")" = "$ORIG_AGENTS" ]
check $? "antigravity: --what-if leaves AGENTS.md unchanged"
[ "$(cat "$AG_MCP")" = "$ORIG_MCP" ]
check $? "antigravity: --what-if leaves mcp_config.json unchanged"
[ "$(cat "$AG_HOOKS")" = "$ORIG_HOOKS" ]
check $? "antigravity: --what-if leaves hooks.json unchanged"
[ ! -f "$LOG" ]
check $? "antigravity: --what-if does not run pyrevit"

OUT_I1="$(bash "$INSTALLER" --provider antigravity --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" 2>&1)"
RC_I1=$?
check "$RC_I1" "antigravity: install exits 0"
printf '%s' "$OUT_I1" | grep -q 'skip'
check $? "antigravity: reports skipped existing skill folder"
[ -f "$WS_AG/.agents/skills/$FIRST_SKILL/mine.txt" ] && [ ! -L "$WS_AG/.agents/skills/$FIRST_SKILL" ]
check $? "antigravity: preserves existing skill folder"

LINKED=0
for s in "${EXPECTED_SKILLS[@]}"; do
    [ "$s" = "$FIRST_SKILL" ] && continue
    p="$WS_AG/.agents/skills/$s"
    if [ -L "$p" ] && [ -f "$p/SKILL.md" ]; then
        LINKED=$((LINKED + 1))
    fi
done
[ "$LINKED" -eq $((SKILL_COUNT - 1)) ]
check $? "antigravity: symlinks created for all other skills ($LINKED)"
[ ! -f "$WS_AG/GEMINI.md" ]
check $? "antigravity: GEMINI.md not created"
[ ! -f "$LOG" ]
check $? "antigravity: install does not invoke pyrevit CLI"

grep -q '# Own rules' "$AG_AGENTS" && grep -q '<!-- archi-magic:begin -->' "$AG_AGENTS" && grep -q "$REPO/providers/shared/ARCHI-MAGIC.md" "$AG_AGENTS"
check $? "antigravity: AGENTS.md preserves user text and adds managed block"

python3 - "$AG_MCP" "$FAKE_PYREVIT" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    d = json.load(fh)
assert d["customFlag"] is True
assert d["mcpServers"]["rhino-mcp"]["command"] == "node"
pv = d["mcpServers"]["pyrevit"]
assert pv["command"] == sys.argv[2]
assert pv["args"] == ["mcp"]
assert pv["timeoutSeconds"] == 3600
PY
check $? "antigravity: mcp_config.json merges pyrevit and preserves existing servers and keys"

python3 - "$AG_HOOKS" "$REPO" <<'PY'
import json, subprocess, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    d = json.load(fh)
assert "user-custom-hook" in d
ss = d["archi-magic-session-rules"]["SessionStart"]
assert isinstance(ss, list) and len(ss) == 1
entry = ss[0]
assert entry["type"] == "command"
assert entry["timeout"] == 10
assert "session-rules-hook.sh" in entry["command"]
assert sys.argv[2] in entry["command"]
# Verify the hook command actually runs via sh -c and outputs valid Antigravity JSON.
proc = subprocess.run(["sh", "-c", entry["command"]], capture_output=True, text=True, check=True)
parsed = json.loads(proc.stdout)
steps = parsed["injectSteps"]
assert isinstance(steps, list) and len(steps) == 1
msg = steps[0]["systemMessage"]["systemMessage"]
assert "archi-magic rules" in msg
assert sys.argv[2] in msg
assert "{PLUGIN_ROOT}" not in msg
PY
check $? "antigravity: hooks.json merges hook, preserves existing hooks, and executes cleanly via sh -c"

SNAP_AGENTS="$(cat "$AG_AGENTS")"
SNAP_MCP="$(cat "$AG_MCP")"
SNAP_HOOKS="$(cat "$AG_HOOKS")"

OUT_I2="$(bash "$INSTALLER" --provider antigravity --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" 2>&1)"
RC_I2=$?
check "$RC_I2" "antigravity: second install exits 0 (idempotent)"
[ "$(cat "$AG_AGENTS")" = "$SNAP_AGENTS" ]
check $? "antigravity: second install leaves AGENTS.md unchanged"
[ "$(cat "$AG_MCP")" = "$SNAP_MCP" ]
check $? "antigravity: second install leaves mcp_config.json unchanged"
[ "$(cat "$AG_HOOKS")" = "$SNAP_HOOKS" ]
check $? "antigravity: second install leaves hooks.json unchanged"

OUT_RM="$(bash "$INSTALLER" --provider antigravity --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" --remove 2>&1)"
RC_RM=$?
check "$RC_RM" "antigravity: --remove exits 0"
LEFT=0
for s in "${EXPECTED_SKILLS[@]}"; do
    [ "$s" = "$FIRST_SKILL" ] && continue
    if [ -e "$WS_AG/.agents/skills/$s" ] || [ -L "$WS_AG/.agents/skills/$s" ]; then
        LEFT=$((LEFT + 1))
    fi
done
[ "$LEFT" -eq 0 ]
check $? "antigravity: --remove deletes repo skill symlinks"
[ -f "$WS_AG/.agents/skills/$FIRST_SKILL/mine.txt" ]
check $? "antigravity: --remove keeps user skill folder"
[ -L "$WS_AG/.agents/skills/user-external-skill" ]
check $? "antigravity: --remove keeps unrelated external symlink"
! grep -q 'archi-magic:begin' "$AG_AGENTS" && grep -q '# Own rules' "$AG_AGENTS"
check $? "antigravity: --remove removes block and preserves user text in AGENTS.md"

python3 - "$AG_MCP" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    d = json.load(fh)
assert d["customFlag"] is True
assert d["mcpServers"]["rhino-mcp"]["command"] == "node"
assert "pyrevit" not in d["mcpServers"]
PY
check $? "antigravity: --remove deletes only pyrevit from mcp_config.json"

python3 - "$AG_HOOKS" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    d = json.load(fh)
assert "user-custom-hook" in d
assert "archi-magic-session-rules" not in d
PY
check $? "antigravity: --remove deletes only archi-magic-session-rules from hooks.json"

# ---- Case 2: antigravity empty workspace -> files deleted on --remove ----
printf 'Case: antigravity empty workspace\n'
WS_AG_EMPTY="$BASE/ws-ag-empty"
mkdir -p "$WS_AG_EMPTY"
bash "$INSTALLER" --provider antigravity --workspace "$WS_AG_EMPTY" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
check $? "antigravity empty: install exits 0"
[ -f "$WS_AG_EMPTY/AGENTS.md" ] && [ -f "$WS_AG_EMPTY/.agents/mcp_config.json" ] && [ -f "$WS_AG_EMPTY/.agents/hooks.json" ]
check $? "antigravity empty: AGENTS.md, mcp_config.json, hooks.json created"
bash "$INSTALLER" --provider antigravity --workspace "$WS_AG_EMPTY" --remove >/dev/null 2>&1
check $? "antigravity empty: --remove (without --pyrevit) exits 0"
[ ! -f "$WS_AG_EMPTY/AGENTS.md" ] && [ ! -f "$WS_AG_EMPTY/.agents/mcp_config.json" ] && [ ! -f "$WS_AG_EMPTY/.agents/hooks.json" ]
check $? "antigravity empty: generated files deleted when empty"
bash "$INSTALLER" --provider antigravity --workspace "$WS_AG_EMPTY" --remove >/dev/null 2>&1
check $? "antigravity empty: second --remove exits 0"

# ---- Case 3: antigravity without pyrevit (macOS/Linux default) ----
printf 'Case: antigravity without pyrevit\n'
WS_AG_MAC="$BASE/ws-ag-mac"
mkdir -p "$WS_AG_MAC"
OUT_MAC="$(PATH="/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin" bash "$INSTALLER" --provider antigravity --workspace "$WS_AG_MAC" 2>&1)"
RC_MAC=$?
check "$RC_MAC" "antigravity macOS default: install exits 0"
printf '%s' "$OUT_MAC" | grep -q 'Windows-only' && printf '%s' "$OUT_MAC" | grep -q 'mcp-servers.json'
check $? "antigravity macOS default: prints Windows-only note and rhino-mcp pointer"
[ ! -f "$WS_AG_MAC/.agents/mcp_config.json" ]
check $? "antigravity macOS default: does not create mcp_config.json"
[ -f "$WS_AG_MAC/.agents/hooks.json" ]
check $? "antigravity macOS default: still creates hooks.json"

# ---- Case 4: antigravity user scope (isolated fake HOME) ----
printf 'Case: antigravity user scope (isolated HOME)\n'
FAKE_HOME="$BASE/fake-home"
mkdir -p "$FAKE_HOME"
HOME="$FAKE_HOME" bash "$INSTALLER" --provider antigravity --scope user --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
check $? "antigravity user scope: install exits 0"
[ -d "$FAKE_HOME/.gemini/config/skills" ] && [ -f "$FAKE_HOME/.gemini/AGENTS.md" ] && [ -f "$FAKE_HOME/.gemini/config/hooks.json" ] && [ -f "$FAKE_HOME/.gemini/config/mcp_config.json" ]
check $? "antigravity user scope: writes skills, AGENTS.md, hooks.json, mcp_config.json under fake HOME"
HOME="$FAKE_HOME" bash "$INSTALLER" --provider antigravity --scope user --remove >/dev/null 2>&1
check $? "antigravity user scope: --remove exits 0"
[ ! -f "$FAKE_HOME/.gemini/AGENTS.md" ] && [ ! -f "$FAKE_HOME/.gemini/config/hooks.json" ] && [ ! -f "$FAKE_HOME/.gemini/config/mcp_config.json" ]
check $? "antigravity user scope: --remove deletes empty generated files"

# ---- Case 5: session-rules-hook.sh direct tests ----
printf 'Case: session-rules-hook.sh\n'
HOOK_OUT="$(bash "$HOOK_SH" 2>&1)"
check $? "session-rules-hook.sh default exits 0"
python3 - "$HOOK_OUT" "$REPO" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
assert list(d.keys()) == ["injectSteps"]
assert len(d["injectSteps"]) == 1
msg = d["injectSteps"][0]["systemMessage"]["systemMessage"]
assert "archi-magic rules" in msg
assert sys.argv[2] in msg
assert "{PLUGIN_ROOT}" not in msg
PY
check $? "session-rules-hook.sh outputs valid protojson with substituted PLUGIN_ROOT"

HOOK_FAIL_OUT="$(bash "$HOOK_SH" --repo-root "$BASE/does-not-exist" 2>&1)"
HOOK_FAIL_RC=$?
[ "$HOOK_FAIL_RC" -eq 0 ] && [ "$HOOK_FAIL_OUT" = "{}" ]
check $? "session-rules-hook.sh fails open with {} and exit 0"

# ---- Case 6: other providers ----
printf 'Case: cursor, codex, gemini, opencode, vscode-copilot, doubao, agents\n'
WS_CUR="$BASE/ws-cursor"
mkdir -p "$WS_CUR"
rm -f "$LOG"
bash "$INSTALLER" --provider cursor --workspace "$WS_CUR" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
check $? "cursor: install exits 0"
[ -d "$WS_CUR/.cursor/skills" ] && [ -f "$WS_CUR/AGENTS.md" ]
check $? "cursor: creates .cursor/skills and AGENTS.md"
grep -q '|mcp install cursor --project' "$LOG" && grep -q "$WS_CUR" "$LOG"
check $? "cursor: invokes pyrevit mcp install cursor --project in workspace"
rm -f "$LOG"
bash "$INSTALLER" --provider cursor --workspace "$WS_CUR" --pyrevit "$FAKE_PYREVIT" --remove >/dev/null 2>&1
check $? "cursor: --remove exits 0"
grep -q '|mcp uninstall cursor --project' "$LOG"
check $? "cursor: invokes pyrevit mcp uninstall cursor --project"

WS_CX="$BASE/ws-codex"
mkdir -p "$WS_CX"
rm -f "$LOG"
OUT_CX="$(bash "$INSTALLER" --provider codex --workspace "$WS_CX" --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "codex: install exits 0"
printf '%s' "$OUT_CX" | grep -q 'no --project' && [ ! -f "$LOG" ] && [ -d "$WS_CX/.agents/skills" ]
check $? "codex: reports no --project, skips pyrevit, links .agents/skills"

WS_GM="$BASE/ws-gemini"
mkdir -p "$WS_GM"
rm -f "$LOG"
OUT_GM="$(bash "$INSTALLER" --provider gemini --workspace "$WS_GM" --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "gemini: install exits 0"
[ -f "$WS_GM/GEMINI.md" ] && [ ! -f "$WS_GM/.gemini/settings.json" ] && [ ! -f "$LOG" ]
check $? "gemini: writes GEMINI.md, does not touch settings.json or call pyrevit"
printf '%s' "$OUT_GM" | grep -q 'mcpServers'
check $? "gemini: prints settings.json snippet"

WS_OC="$BASE/ws-opencode"
mkdir -p "$WS_OC"
rm -f "$LOG"
bash "$INSTALLER" --provider opencode --workspace "$WS_OC" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
check $? "opencode: install exits 0"
[ -d "$WS_OC/.opencode/skills" ] && [ -f "$WS_OC/AGENTS.md" ] && grep -q '|mcp install opencode --project' "$LOG"
check $? "opencode: creates .opencode/skills, AGENTS.md, calls pyrevit"
bash "$INSTALLER" --provider opencode --workspace "$WS_OC" --pyrevit "$FAKE_PYREVIT" --remove >/dev/null 2>&1
[ ! -f "$WS_OC/AGENTS.md" ]
check $? "opencode: --remove deletes AGENTS.md when only block existed"

WS_VS="$BASE/ws-vscode"
mkdir -p "$WS_VS"
rm -f "$LOG"
bash "$INSTALLER" --provider vscode-copilot --workspace "$WS_VS" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
check $? "vscode-copilot: install exits 0"
[ -d "$WS_VS/.github/skills" ] && grep -q '|mcp install vscode --project' "$LOG"
check $? "vscode-copilot: creates .github/skills and calls mcp install vscode --project"

WS_DB="$BASE/ws-doubao"
mkdir -p "$WS_DB"
printf '# Own rules\n' >"$WS_DB/AGENTS.md"
rm -f "$LOG"
OUT_DB="$(bash "$INSTALLER" --provider doubao --workspace "$WS_DB" --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "doubao: install exits 0"
DB_LINKED=0
for s in "${EXPECTED_SKILLS[@]}"; do
    p="$WS_DB/.agents/skills/$s"
    if [ -L "$p" ] && [ -f "$p/SKILL.md" ]; then
        DB_LINKED=$((DB_LINKED + 1))
    fi
done
[ "$DB_LINKED" -eq "$SKILL_COUNT" ]
check $? "doubao: symlinks in .agents/skills ($DB_LINKED)"
grep -q '# Own rules' "$WS_DB/AGENTS.md" && grep -q '<!-- archi-magic:begin -->' "$WS_DB/AGENTS.md"
check $? "doubao: block added to AGENTS.md, user text kept"
printf '%s' "$OUT_DB" | grep -q 'STDIO' && printf '%s' "$OUT_DB" | grep -q 'pyrevit'
check $? "doubao: connector fields printed"
[ ! -f "$LOG" ]
check $? "doubao: pyrevit not called"
bash "$INSTALLER" --provider doubao --workspace "$WS_DB" --pyrevit "$FAKE_PYREVIT" --remove >/dev/null 2>&1
check $? "doubao: --remove exits 0"
DB_LEFT=0
for s in "${EXPECTED_SKILLS[@]}"; do
    if [ -e "$WS_DB/.agents/skills/$s" ] || [ -L "$WS_DB/.agents/skills/$s" ]; then
        DB_LEFT=$((DB_LEFT + 1))
    fi
done
[ "$DB_LEFT" -eq 0 ] && ! grep -q 'archi-magic:begin' "$WS_DB/AGENTS.md" && grep -q '# Own rules' "$WS_DB/AGENTS.md"
check $? "doubao: --remove deletes symlinks and restores AGENTS.md"

FAKE_HOME_DB="$BASE/fake-home-doubao"
mkdir -p "$FAKE_HOME_DB"
OUT_DB_U="$(HOME="$FAKE_HOME_DB" bash "$INSTALLER" --provider doubao --scope user --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "doubao user scope: install exits 0"
[ -d "$FAKE_HOME_DB/.agents/skills" ] && printf '%s' "$OUT_DB_U" | grep -q 'no instruction file in user scope'
check $? "doubao user scope: links ~/.agents/skills and notes no user instruction file"
HOME="$FAKE_HOME_DB" bash "$INSTALLER" --provider doubao --scope user --remove >/dev/null 2>&1
check $? "doubao user scope: --remove exits 0"

WS_AG="$BASE/ws-agents"
mkdir -p "$WS_AG"
printf '# Own rules\n' >"$WS_AG/AGENTS.md"
rm -f "$LOG"
OUT_AG="$(bash "$INSTALLER" --provider agents --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "agents: install exits 0"
AG_LINKED=0
for s in "${EXPECTED_SKILLS[@]}"; do
    p="$WS_AG/.agents/skills/$s"
    if [ -L "$p" ] && [ -f "$p/SKILL.md" ]; then
        AG_LINKED=$((AG_LINKED + 1))
    fi
done
[ "$AG_LINKED" -eq "$SKILL_COUNT" ]
check $? "agents: symlinks in .agents/skills ($AG_LINKED)"
grep -q '# Own rules' "$WS_AG/AGENTS.md" && grep -q '<!-- archi-magic:begin -->' "$WS_AG/AGENTS.md"
check $? "agents: block added to AGENTS.md, user text kept"
printf '%s' "$OUT_AG" | grep -q 'STDIO' && printf '%s' "$OUT_AG" | grep -q 'pyrevit'
check $? "agents: server fields printed"
[ ! -f "$LOG" ]
check $? "agents: pyrevit not called"
bash "$INSTALLER" --provider agents --workspace "$WS_AG" --pyrevit "$FAKE_PYREVIT" --remove >/dev/null 2>&1
check $? "agents: --remove exits 0"
AG_LEFT=0
for s in "${EXPECTED_SKILLS[@]}"; do
    if [ -e "$WS_AG/.agents/skills/$s" ] || [ -L "$WS_AG/.agents/skills/$s" ]; then
        AG_LEFT=$((AG_LEFT + 1))
    fi
done
[ "$AG_LEFT" -eq 0 ] && ! grep -q 'archi-magic:begin' "$WS_AG/AGENTS.md" && grep -q '# Own rules' "$WS_AG/AGENTS.md"
check $? "agents: --remove deletes symlinks and restores AGENTS.md"

FAKE_HOME_AG="$BASE/fake-home-agents"
mkdir -p "$FAKE_HOME_AG"
OUT_AG_U="$(HOME="$FAKE_HOME_AG" bash "$INSTALLER" --provider agents --scope user --pyrevit "$FAKE_PYREVIT" 2>&1)"
check $? "agents user scope: install exits 0"
[ -d "$FAKE_HOME_AG/.agents/skills" ] && printf '%s' "$OUT_AG_U" | grep -q 'no instruction file in user scope'
check $? "agents user scope: links ~/.agents/skills and notes no user instruction file"
HOME="$FAKE_HOME_AG" bash "$INSTALLER" --provider agents --scope user --remove >/dev/null 2>&1
check $? "agents user scope: --remove exits 0"

# ---- Case 7: error handling and invalid JSON protection ----
printf 'Case: errors and invalid JSON protection\n'
bash "$INSTALLER" --provider cursor >/dev/null 2>&1
[ $? -ne 0 ]
check $? "project scope without --workspace fails"

bash "$INSTALLER" --provider unknown-tool --workspace "$WS_CUR" >/dev/null 2>&1
[ $? -ne 0 ]
check $? "invalid --provider fails"

WS_BAD_MCP="$BASE/ws-bad-mcp"
mkdir -p "$WS_BAD_MCP/.agents"
printf '{ invalid json' >"$WS_BAD_MCP/.agents/mcp_config.json"
bash "$INSTALLER" --provider antigravity --workspace "$WS_BAD_MCP" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
[ $? -ne 0 ]
check $? "invalid existing mcp_config.json fails"
[ "$(cat "$WS_BAD_MCP/.agents/mcp_config.json")" = "{ invalid json" ]
check $? "invalid existing mcp_config.json is not overwritten"

WS_BAD_HOOKS="$BASE/ws-bad-hooks"
mkdir -p "$WS_BAD_HOOKS/.agents"
printf '{ invalid json' >"$WS_BAD_HOOKS/.agents/hooks.json"
bash "$INSTALLER" --provider antigravity --workspace "$WS_BAD_HOOKS" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
[ $? -ne 0 ]
check $? "invalid existing hooks.json fails"
[ "$(cat "$WS_BAD_HOOKS/.agents/hooks.json")" = "{ invalid json" ]
check $? "invalid existing hooks.json is not overwritten"

WS_ARR_MCP="$BASE/ws-arr-mcp"
mkdir -p "$WS_ARR_MCP/.agents"
printf '[1, 2, 3]' >"$WS_ARR_MCP/.agents/mcp_config.json"
bash "$INSTALLER" --provider antigravity --workspace "$WS_ARR_MCP" --pyrevit "$FAKE_PYREVIT" >/dev/null 2>&1
[ $? -ne 0 ]
check $? "non-object root JSON in mcp_config.json fails"
[ "$(cat "$WS_ARR_MCP/.agents/mcp_config.json")" = "[1, 2, 3]" ]
check $? "non-object root JSON in mcp_config.json is not overwritten"

printf '%d checks, %d failed\n' "$CHECKS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
