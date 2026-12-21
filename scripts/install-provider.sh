#!/usr/bin/env bash
# Connect archi-magic to another AI tool on macOS/Linux:
#   a) Skills: creates one symlink per skill in the tool's skills folder.
#      Existing folders or unrelated symlinks are skipped and never changed.
#   b) Instructions: adds a managed block between <!-- archi-magic:begin --> and
#      <!-- archi-magic:end --> in AGENTS.md (GEMINI.md for gemini).
#   c) Hooks (antigravity only): adds the "archi-magic-session-rules" SessionStart
#      hook in .agents/hooks.json (project) or ~/.gemini/config/hooks.json (user).
#   d) MCP: for antigravity, manages the "pyrevit" entry in mcp_config.json when
#      --pyrevit is passed or pyrevit is on PATH; otherwise notes that pyRevit is
#      Windows-only and points to providers/shared/mcp-servers.json for rhino-mcp.
#      For other tools, calls "pyrevit mcp install/uninstall <client>" when
#      pyrevit is available, or prints a clear skip/snippet message.
#
# --remove undoes only what this script added.
# Compatible with macOS /bin/bash 3.2 and Linux bash.

set -euo pipefail

usage() {
    cat <<'EOF'
Usage: scripts/install-provider.sh --provider <tool> [options]

Options:
  --provider <tool>   Required. One of: codex, cursor, vscode-copilot,
                      opencode, gemini, antigravity, doubao, agents.
                      Use agents for any other tool that reads the open
                      Agent Skills folder .agents/skills.
  --workspace <dir>   Your project folder. Required for --scope project.
  --scope <scope>     project (default) or user.
  --what-if           Print every action and change nothing.
  --remove            Undo what this script added.
  --pyrevit <path>    Path to pyrevit executable (optional on macOS/Linux).
  -h, --help          Show this help text.

Examples:
  scripts/install-provider.sh --provider antigravity --workspace /path/to/project --what-if
  scripts/install-provider.sh --provider antigravity --workspace /path/to/project
  scripts/install-provider.sh --provider antigravity --workspace /path/to/project --remove
EOF
}

say() { printf '%s\n' "$*"; }
plan() { printf '[what-if] %s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

PROVIDER=""
WORKSPACE=""
SCOPE="project"
WHAT_IF=0
REMOVE=0
PYREVIT_ARG=""
PYREVIT_EXPLICIT=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --provider)
            [ "$#" -ge 2 ] || die "--provider needs a value."
            PROVIDER="$2"
            shift 2
            ;;
        --provider=*)
            PROVIDER="${1#--provider=}"
            shift
            ;;
        --workspace)
            [ "$#" -ge 2 ] || die "--workspace needs a value."
            WORKSPACE="$2"
            shift 2
            ;;
        --workspace=*)
            WORKSPACE="${1#--workspace=}"
            shift
            ;;
        --scope)
            [ "$#" -ge 2 ] || die "--scope needs a value."
            SCOPE="$2"
            shift 2
            ;;
        --scope=*)
            SCOPE="${1#--scope=}"
            shift
            ;;
        --pyrevit)
            [ "$#" -ge 2 ] || die "--pyrevit needs a value."
            PYREVIT_ARG="$2"
            PYREVIT_EXPLICIT=1
            shift 2
            ;;
        --pyrevit=*)
            PYREVIT_ARG="${1#--pyrevit=}"
            PYREVIT_EXPLICIT=1
            shift
            ;;
        --what-if)
            WHAT_IF=1
            shift
            ;;
        --remove)
            REMOVE=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "Unknown argument: $1 (use --help for usage)"
            ;;
    esac
done

[ -n "$PROVIDER" ] || die "Missing required option: --provider <tool>."

case "$SCOPE" in
    project|user) ;;
    *) die "Invalid --scope '$SCOPE'. Use 'project' or 'user'." ;;
esac

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
SHARED_FILE="$REPO_ROOT/providers/shared/ARCHI-MAGIC.md"
INDEX_FILE="$REPO_ROOT/providers/shared/skills-index.md"
MCP_SERVERS_FILE="$REPO_ROOT/providers/shared/mcp-servers.json"
HOOK_SCRIPT="$REPO_ROOT/providers/antigravity/session-rules-hook.sh"

if ! command -v python3 >/dev/null 2>&1; then
    die "python3 is required to manage instructions and JSON config files."
fi

SKILLS_PROJECT=""
SKILLS_USER=""
INSTR_NAME=""
INSTR_USER=""
CLIENT_NAME=""
HAS_PROJECT=0

case "$PROVIDER" in
    codex)
        SKILLS_PROJECT=".agents/skills"
        SKILLS_USER="$HOME/.agents/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER="$HOME/.codex/AGENTS.md"
        CLIENT_NAME="codex"
        HAS_PROJECT=0
        ;;
    cursor)
        SKILLS_PROJECT=".cursor/skills"
        SKILLS_USER="$HOME/.cursor/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER=""
        CLIENT_NAME="cursor"
        HAS_PROJECT=1
        ;;
    vscode-copilot)
        SKILLS_PROJECT=".github/skills"
        SKILLS_USER="$HOME/.copilot/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER=""
        CLIENT_NAME="vscode"
        HAS_PROJECT=1
        ;;
    opencode)
        SKILLS_PROJECT=".opencode/skills"
        SKILLS_USER="$HOME/.config/opencode/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER="$HOME/.config/opencode/AGENTS.md"
        CLIENT_NAME="opencode"
        HAS_PROJECT=1
        ;;
    gemini)
        SKILLS_PROJECT=".gemini/skills"
        SKILLS_USER="$HOME/.gemini/skills"
        INSTR_NAME="GEMINI.md"
        INSTR_USER="$HOME/.gemini/GEMINI.md"
        CLIENT_NAME=""
        HAS_PROJECT=0
        ;;
    antigravity)
        SKILLS_PROJECT=".agents/skills"
        SKILLS_USER="$HOME/.gemini/config/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER="$HOME/.gemini/AGENTS.md"
        CLIENT_NAME=""
        HAS_PROJECT=0
        ;;
    doubao | agents)
        SKILLS_PROJECT=".agents/skills"
        SKILLS_USER="$HOME/.agents/skills"
        INSTR_NAME="AGENTS.md"
        INSTR_USER=""
        CLIENT_NAME=""
        HAS_PROJECT=0
        ;;
    *)
        die "Invalid --provider '$PROVIDER'. Use: codex, cursor, vscode-copilot, opencode, gemini, antigravity, doubao, agents."
        ;;
esac

if [ "$SCOPE" = "project" ]; then
    [ -n "$WORKSPACE" ] || die "Scope project needs --workspace <your project folder>."
    [ -d "$WORKSPACE" ] || die "Workspace folder not found: $WORKSPACE"
    WORKSPACE="$(cd "$WORKSPACE" && pwd -P)"
    SKILLS_DIR="$WORKSPACE/$SKILLS_PROJECT"
    INSTR_FILE="$WORKSPACE/$INSTR_NAME"
    AG_HOOKS_FILE="$WORKSPACE/.agents/hooks.json"
    AG_MCP_FILE="$WORKSPACE/.agents/mcp_config.json"
else
    SKILLS_DIR="$SKILLS_USER"
    INSTR_FILE="$INSTR_USER"
    AG_HOOKS_FILE="$HOME/.gemini/config/hooks.json"
    AG_MCP_FILE="$HOME/.gemini/config/mcp_config.json"
fi

PYREVIT_CMD=""
if [ "$PYREVIT_EXPLICIT" -eq 1 ]; then
    PYREVIT_CMD="$PYREVIT_ARG"
elif command -v pyrevit >/dev/null 2>&1; then
    PYREVIT_CMD="$(command -v pyrevit)"
fi

# ---- skills ----
install_skills() {
    say "Skills folder: $SKILLS_DIR"
    local made=0 skipped=0 kept=0
    if [ ! -d "$SKILLS_DIR" ]; then
        if [ "$WHAT_IF" -eq 1 ]; then
            plan "create folder $SKILLS_DIR"
        else
            mkdir -p "$SKILLS_DIR"
        fi
    fi

    local root d name link target norm_dir
    for root in "$REPO_ROOT/skills" "$REPO_ROOT"/plugins/*/skills; do
        [ -d "$root" ] || continue
        for d in "$root"/*; do
            [ -d "$d" ] || continue
            [ -f "$d/SKILL.md" ] || continue
            norm_dir="${d%/}"
            name="$(basename "$norm_dir")"
            link="$SKILLS_DIR/$name"
            if [ -L "$link" ]; then
                target="$(readlink "$link")"
                target="${target%/}"
                if [ "$target" = "$norm_dir" ]; then
                    kept=$((kept + 1))
                    continue
                fi
                say "  skip $name: a symlink with this name already exists (not changed)"
                skipped=$((skipped + 1))
                continue
            elif [ -e "$link" ]; then
                say "  skip $name: a folder with this name already exists (not changed)"
                skipped=$((skipped + 1))
                continue
            fi
            if [ "$WHAT_IF" -eq 1 ]; then
                plan "symlink $link -> $norm_dir"
            else
                ln -s "$norm_dir" "$link"
            fi
            made=$((made + 1))
        done
    done
    say "  symlinks made: $made, already linked: $kept, skipped: $skipped"
}

remove_skills() {
    say "Skills folder: $SKILLS_DIR"
    local gone=0
    if [ ! -d "$SKILLS_DIR" ]; then
        say "  nothing to remove"
        return
    fi
    local entry target repo_prefix
    repo_prefix="${REPO_ROOT%/}/"
    for entry in "$SKILLS_DIR"/*; do
        [ -L "$entry" ] || continue
        target="$(readlink "$entry")"
        case "$target" in
            "$repo_prefix"*)
                if [ "$WHAT_IF" -eq 1 ]; then
                    plan "remove symlink $entry"
                else
                    rm -- "$entry"
                fi
                gone=$((gone + 1))
                ;;
        esac
    done
    say "  symlinks removed: $gone"
}

# ---- instructions block ----
manage_instructions() {
    local mode="$1"
    if [ -z "$INSTR_FILE" ]; then
        if [ "$mode" = "install" ]; then
            say "Instructions: $PROVIDER has no instruction file in user scope. Add the text of providers/$PROVIDER/README.md by hand."
        else
            say "  no instruction file for this scope"
        fi
        return
    fi
    say "Instructions file: $INSTR_FILE"
    python3 - "$mode" "$INSTR_FILE" "$SHARED_FILE" "$INDEX_FILE" "$WHAT_IF" <<'PY'
import os
import re
import sys

mode, instr_file, shared_file, index_file, what_if_s = sys.argv[1:6]
what_if = (what_if_s == "1")

begin = "<!-- archi-magic:begin -->"
end = "<!-- archi-magic:end -->"
block = "\n".join([
    begin,
    "## archi-magic",
    "",
    "This project uses archi-magic skills for Revit and Rhino work.",
    f"At the start of each session, read this file first: {shared_file}",
    f"The list of skills is in: {index_file}",
    end,
])

if mode == "install":
    exists = os.path.exists(instr_file)
    text = ""
    if exists:
        with open(instr_file, "r", encoding="utf-8") as fh:
            text = fh.read()
    pattern = re.escape(begin) + r"[\s\S]*?" + re.escape(end)
    if re.search(pattern, text):
        new_text = re.sub(pattern, lambda _m: block, text, count=1)
        if new_text == text:
            print("  managed block already current")
            sys.exit(0)
        if what_if:
            print(f"[what-if] update managed block in {instr_file}")
            sys.exit(0)
        with open(instr_file, "w", encoding="utf-8", newline="") as fh:
            fh.write(new_text)
        print("  managed block updated")
        sys.exit(0)

    if len(text) == 0:
        new_text = block + "\n"
    else:
        sep = "" if text.endswith("\n") else "\n"
        new_text = text + sep + "\n" + block + "\n"

    if what_if:
        print(f"[what-if] add managed block to {instr_file}")
        sys.exit(0)
    parent = os.path.dirname(instr_file)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(instr_file, "w", encoding="utf-8", newline="") as fh:
        fh.write(new_text)
    print("  managed block added")
    sys.exit(0)

# remove
if not os.path.exists(instr_file):
    print("  nothing to remove")
    sys.exit(0)
with open(instr_file, "r", encoding="utf-8") as fh:
    text = fh.read()
pattern = r"(\r?\n)?" + re.escape(begin) + r"[\s\S]*?" + re.escape(end) + r"(\r?\n)?"
m = re.search(pattern, text)
if not m:
    print("  no managed block found")
    sys.exit(0)
new_text = text[:m.start()] + text[m.end():]
if new_text.strip() == "":
    if what_if:
        print(f"[what-if] delete {instr_file} (only the managed block was in it)")
    else:
        os.remove(instr_file)
    print("  managed block removed (file deleted, it held nothing else)")
    sys.exit(0)
if what_if:
    print(f"[what-if] remove managed block from {instr_file}")
    sys.exit(0)
with open(instr_file, "w", encoding="utf-8", newline="") as fh:
    fh.write(new_text)
print("  managed block removed")
PY
}

# ---- Antigravity hooks.json ----
manage_antigravity_hooks() {
    local mode="$1"
    say "Hooks file: $AG_HOOKS_FILE"
    if [ "$mode" = "install" ] && [ ! -f "$HOOK_SCRIPT" ]; then
        die "Hook script not found: $HOOK_SCRIPT"
    fi
    python3 - "$mode" "$AG_HOOKS_FILE" "$HOOK_SCRIPT" "$REPO_ROOT" "$WHAT_IF" <<'PY'
import json
import os
import shlex
import sys

mode, hooks_file, hook_script, repo_root, what_if_s = sys.argv[1:6]
what_if = (what_if_s == "1")
key = "archi-magic-session-rules"

def load_json_obj(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        sys.stderr.write(f"Error: Invalid JSON in {path}: {exc}\n")
        sys.exit(1)
    if not isinstance(data, dict):
        sys.stderr.write(f"Error: Invalid JSON in {path}: root must be a JSON object.\n")
        sys.exit(1)
    return data

def write_json_obj(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")

if mode == "install":
    exists = os.path.exists(hooks_file)
    data = load_json_obj(hooks_file) if exists else {}
    hook_cmd = f"bash {shlex.quote(hook_script)} --repo-root {shlex.quote(repo_root)}"
    expected = {
        "SessionStart": [
            {
                "type": "command",
                "command": hook_cmd,
                "timeout": 10,
            }
        ]
    }
    if key in data and data[key] == expected:
        print("  SessionStart hook already current")
        sys.exit(0)
    if what_if:
        if exists:
            print(f"[what-if] update {key} hook in {hooks_file}")
        else:
            print(f"[what-if] create {hooks_file} with {key} hook")
        sys.exit(0)
    existed = key in data
    data[key] = expected
    write_json_obj(hooks_file, data)
    print("  SessionStart hook updated" if existed else "  SessionStart hook added")
    sys.exit(0)

# remove
if not os.path.exists(hooks_file):
    print("  nothing to remove")
    sys.exit(0)
data = load_json_obj(hooks_file)
if key not in data:
    print(f"  no {key} hook found")
    sys.exit(0)
del data[key]
if len(data) == 0:
    if what_if:
        print(f"[what-if] delete {hooks_file} (only {key} was in it)")
        sys.exit(0)
    os.remove(hooks_file)
    print("  SessionStart hook removed (file deleted, it held nothing else)")
    sys.exit(0)
if what_if:
    print(f"[what-if] remove {key} hook from {hooks_file}")
    sys.exit(0)
write_json_obj(hooks_file, data)
print("  SessionStart hook removed")
PY
}

# ---- Antigravity mcp_config.json ----
manage_antigravity_mcp() {
    local mode="$1"
    if [ "$mode" = "install" ] && [ -z "$PYREVIT_CMD" ]; then
        say "MCP: pyRevit is Windows-only (no pyrevit found on PATH and no --pyrevit given)."
        say "     Skipped pyrevit in $AG_MCP_FILE. For Rhino on macOS, see $MCP_SERVERS_FILE for rhino-mcp."
        return
    fi
    say "MCP config file: $AG_MCP_FILE"
    python3 - "$mode" "$AG_MCP_FILE" "$PYREVIT_CMD" "$WHAT_IF" <<'PY'
import json
import os
import sys

mode, mcp_file, pyrevit_cmd, what_if_s = sys.argv[1:5]
what_if = (what_if_s == "1")

def load_json_obj(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        sys.stderr.write(f"Error: Invalid JSON in {path}: {exc}\n")
        sys.exit(1)
    if not isinstance(data, dict):
        sys.stderr.write(f"Error: Invalid JSON in {path}: root must be a JSON object.\n")
        sys.exit(1)
    return data

def write_json_obj(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")

if mode == "install":
    exists = os.path.exists(mcp_file)
    data = load_json_obj(mcp_file) if exists else {}
    if "mcpServers" not in data:
        servers = {}
        data["mcpServers"] = servers
    else:
        servers = data["mcpServers"]
        if not isinstance(servers, dict):
            sys.stderr.write(f"Error: Invalid JSON in {mcp_file}: 'mcpServers' must be a JSON object.\n")
            sys.exit(1)

    expected = {
        "command": pyrevit_cmd,
        "args": ["mcp"],
        "timeoutSeconds": 3600,
    }
    if "pyrevit" in servers and servers["pyrevit"] == expected:
        print("  pyrevit MCP entry already current")
        sys.exit(0)
    if what_if:
        if exists:
            print(f"[what-if] update pyrevit MCP entry in {mcp_file}")
        else:
            print(f"[what-if] create {mcp_file} with pyrevit MCP entry")
        sys.exit(0)
    existed = "pyrevit" in servers
    servers["pyrevit"] = expected
    write_json_obj(mcp_file, data)
    print("  pyrevit MCP entry updated" if existed else "  pyrevit MCP entry added")
    sys.exit(0)

# remove
if not os.path.exists(mcp_file):
    print("  nothing to remove")
    sys.exit(0)
data = load_json_obj(mcp_file)
if "mcpServers" not in data:
    print("  no pyrevit MCP entry found")
    sys.exit(0)
servers = data["mcpServers"]
if not isinstance(servers, dict):
    sys.stderr.write(f"Error: Invalid JSON in {mcp_file}: 'mcpServers' must be a JSON object.\n")
    sys.exit(1)
if "pyrevit" not in servers:
    print("  no pyrevit MCP entry found")
    sys.exit(0)
del servers["pyrevit"]
if len(servers) == 0 and len(data) == 1:
    if what_if:
        print(f"[what-if] delete {mcp_file} (only the pyrevit MCP entry was in it)")
        sys.exit(0)
    os.remove(mcp_file)
    print("  pyrevit MCP entry removed (file deleted, it held nothing else)")
    sys.exit(0)
if what_if:
    print(f"[what-if] remove pyrevit MCP entry from {mcp_file}")
    sys.exit(0)
write_json_obj(mcp_file, data)
print("  pyrevit MCP entry removed")
PY
}

# ---- MCP ----
invoke_pyrevit_mcp() {
    local verb="$1"
    if [ "$PROVIDER" = "antigravity" ]; then
        if [ "$verb" = "install" ]; then
            manage_antigravity_mcp install
        else
            manage_antigravity_mcp remove
        fi
        return
    fi

    if [ -z "$CLIENT_NAME" ]; then
        local exe="${PYREVIT_CMD:-pyrevit}"
        if [ "$PROVIDER" = "doubao" ]; then
            if [ "$verb" = "install" ]; then
                say 'MCP: "pyrevit mcp install" has no doubao client. Add a custom connector in the Doubao app by hand.'
                say '     Steps and fields: providers/doubao/README.md, section "MCP (pyRevit)".'
                say '     Server name: pyrevit   Transport: STDIO   Arguments: mcp   Environment: none'
                say "     Command: $exe"
                say '     The connector works only in local-computer mode. This script edits no config file.'
                say "     For Rhino on macOS, see $MCP_SERVERS_FILE for rhino-mcp."
            else
                say 'MCP: the doubao connector was added by hand. Remove the pyrevit connector in the app (Plugins, Manage) by hand.'
            fi
            return
        fi
        if [ "$PROVIDER" = "agents" ]; then
            if [ "$verb" = "install" ]; then
                say 'MCP: each tool has its own place for MCP servers. Add this server in your tool by hand:'
                say '     Server name: pyrevit   Transport: STDIO   Arguments: mcp   Environment: none'
                say "     Command: $exe (pyRevit runs only on Windows)"
                say "     All servers: $MCP_SERVERS_FILE. This script edits no config file."
            else
                say 'MCP: the pyrevit server was added by hand. Remove it in your tool by hand.'
            fi
            return
        fi
        if [ "$verb" = "install" ]; then
            say 'MCP: gemini has no "pyrevit mcp install" client. Add this to settings.json by hand'
            say '     (project: .gemini/settings.json, user: ~/.gemini/settings.json). The script does not edit that file.'
            printf '  { "mcpServers": { "pyrevit": { "command": "%s", "args": ["mcp"], "timeout": 600000, "trust": false } } }\n' "$exe"
            say "     For Rhino on macOS, see $MCP_SERVERS_FILE for rhino-mcp."
        else
            say 'MCP: gemini entry was added by hand. Remove the "pyrevit" key from settings.json by hand.'
        fi
        return
    fi

    if [ "$SCOPE" = "project" ] && [ "$HAS_PROJECT" -eq 0 ]; then
        say "MCP: $CLIENT_NAME has no --project mode in pyrevit mcp. Skipped. Use --scope user to register it for your user."
        return
    fi

    local mcp_args=("mcp" "$verb" "$CLIENT_NAME")
    if [ "$SCOPE" = "project" ]; then
        mcp_args+=("--project")
    fi

    if [ "$WHAT_IF" -eq 1 ]; then
        local where="current"
        if [ "$SCOPE" = "project" ]; then where="$WORKSPACE"; fi
        plan "run: ${PYREVIT_CMD:-pyrevit} ${mcp_args[*]} (folder: $where)"
        return
    fi

    if [ -z "$PYREVIT_CMD" ]; then
        say "MCP: pyrevit not found (pyRevit is Windows-only). Skipped. Pass --pyrevit <path> if installed, or see $MCP_SERVERS_FILE for rhino-mcp."
        return
    fi

    if [ "$PYREVIT_EXPLICIT" -eq 1 ] && [ ! -e "$PYREVIT_CMD" ]; then
        say "MCP: pyrevit not found at $PYREVIT_CMD. Skipped. Install pyRevit 7 (skill am-pyrevit7-setup) or pass --pyrevit <path>."
        return
    fi

    say "MCP: pyrevit ${mcp_args[*]}"
    local rc=0
    if [ "$SCOPE" = "project" ]; then
        (
            cd "$WORKSPACE"
            "$PYREVIT_CMD" "${mcp_args[@]}"
        ) || rc=$?
    else
        "$PYREVIT_CMD" "${mcp_args[@]}" || rc=$?
    fi
    if [ "$rc" -ne 0 ]; then
        say "  warning: pyrevit exit code $rc"
    fi
}

# ---- run ----
say "Provider: $PROVIDER   Scope: $SCOPE   Remove: $REMOVE   WhatIf: $WHAT_IF"
if [ "$REMOVE" -eq 1 ]; then
    remove_skills
    manage_instructions remove
    if [ "$PROVIDER" = "antigravity" ]; then
        manage_antigravity_hooks remove
    fi
    invoke_pyrevit_mcp uninstall
else
    [ -f "$SHARED_FILE" ] || die "Shared file not found: $SHARED_FILE"
    install_skills
    manage_instructions install
    if [ "$PROVIDER" = "antigravity" ]; then
        manage_antigravity_hooks install
    fi
    invoke_pyrevit_mcp install
fi
say "Done."
