<#
.SYNOPSIS
  Connect archi-magic to another AI tool: skills, instructions and the pyRevit MCP server.

.DESCRIPTION
  Does three things for one tool. It needs no admin rights.
    a) Skills: makes one directory junction for each skill in the skills folder of the tool.
       Each junction points at a skill folder of this repository. A folder with the same
       name that already exists is never changed: the script skips it and says so.
    b) Instructions: adds a managed block between the markers
       <!-- archi-magic:begin --> and <!-- archi-magic:end --> to AGENTS.md (GEMINI.md for gemini).
       Antigravity (CLI and IDE) reads AGENTS.md.
       The block holds the absolute path of providers\shared\ARCHI-MAGIC.md.
       Running the script again replaces only the text between the markers.
       Text outside the markers is never changed.
    c) MCP: runs "pyrevit mcp install <client>" (with --project for project scope where the
       client supports it). For antigravity, the script manages the "pyrevit" entry in
       mcp_config.json (.agents\mcp_config.json or ~\.gemini\config\mcp_config.json) directly,
       preserving all other servers and top-level keys. For gemini, doubao and agents, the script
       prints manual setup instructions and edits nothing.
    d) Hooks (antigravity only): adds the "archi-magic-session-rules" SessionStart hook to
       hooks.json (.agents\hooks.json or ~\.gemini\config\hooks.json), preserving all other
       hooks.

  -Remove undoes exactly what the script added: the junctions that point into this repository,
  the managed block, the MCP entry, and (for antigravity) the SessionStart hook.

  Provider notes (what is unconfirmed) are in providers\<tool>\README.md.

.PARAMETER Provider
  codex, cursor, vscode-copilot, opencode, gemini, antigravity, doubao or agents.
  Use agents for any other tool that reads the open Agent Skills folder .agents\skills.

.PARAMETER Workspace
  Your project folder. Required for -Scope project.

.PARAMETER Scope
  project (default) or user. User scope writes into your home folder.

.PARAMETER WhatIf
  Print every action and change nothing.

.PARAMETER Remove
  Undo what the script added.

.PARAMETER PyRevit
  Path of pyrevit.exe. Default: %APPDATA%\pyRevit-Master\bin\pyrevit.exe.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider cursor -Workspace C:\Work\MyProject -WhatIf

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider cursor -Workspace C:\Work\MyProject -Remove
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('codex', 'cursor', 'vscode-copilot', 'opencode', 'gemini', 'antigravity', 'doubao', 'agents')]
    [string]$Provider,
    [string]$Workspace,
    [ValidateSet('project', 'user')]
    [string]$Scope = 'project',
    [switch]$WhatIf,
    [switch]$Remove,
    [string]$PyRevit
)
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$SharedFile = Join-Path $RepoRoot 'providers\shared\ARCHI-MAGIC.md'
$IndexFile = Join-Path $RepoRoot 'providers\shared\skills-index.md'
if (-not $PyRevit) {
    $appData = $env:APPDATA
    if ($appData) { $PyRevit = Join-Path $appData 'pyRevit-Master\bin\pyrevit.exe' }
    else { $PyRevit = 'pyrevit' }
}
$Begin = '<!-- archi-magic:begin -->'
$End = '<!-- archi-magic:end -->'
$NL = "`r`n"
$utf8 = New-Object System.Text.UTF8Encoding $false

function Say([string]$msg) { Write-Host $msg }
function Plan([string]$msg) { Write-Host ('[what-if] ' + $msg) }

# Per tool: skills folder (project, user), instruction file name, user-scope instruction file,
# the client name of "pyrevit mcp", and whether that client has --project.
$home1 = $env:USERPROFILE
if (-not $home1) { $home1 = $env:HOME }
$cfg = @{
    'codex'          = @{ SkillsProject = '.agents\skills'; SkillsUser = (Join-Path $home1 '.agents\skills');
                          InstrName = 'AGENTS.md'; InstrUser = (Join-Path $home1 '.codex\AGENTS.md');
                          Client = 'codex'; HasProject = $false }
    'cursor'         = @{ SkillsProject = '.cursor\skills'; SkillsUser = (Join-Path $home1 '.cursor\skills');
                          InstrName = 'AGENTS.md'; InstrUser = $null;
                          Client = 'cursor'; HasProject = $true }
    'vscode-copilot' = @{ SkillsProject = '.github\skills'; SkillsUser = (Join-Path $home1 '.copilot\skills');
                          InstrName = 'AGENTS.md'; InstrUser = $null;
                          Client = 'vscode'; HasProject = $true }
    'opencode'       = @{ SkillsProject = '.opencode\skills'; SkillsUser = (Join-Path $home1 '.config\opencode\skills');
                          InstrName = 'AGENTS.md'; InstrUser = (Join-Path $home1 '.config\opencode\AGENTS.md');
                          Client = 'opencode'; HasProject = $true }
    'gemini'         = @{ SkillsProject = '.gemini\skills'; SkillsUser = (Join-Path $home1 '.gemini\skills');
                          InstrName = 'GEMINI.md'; InstrUser = (Join-Path $home1 '.gemini\GEMINI.md');
                          Client = $null; HasProject = $false }
    'antigravity'    = @{ SkillsProject = '.agents\skills'; SkillsUser = (Join-Path $home1 '.gemini\config\skills');
                          InstrName = 'AGENTS.md'; InstrUser = (Join-Path $home1 '.gemini\AGENTS.md');
                          Client = $null; HasProject = $false }
    'doubao'         = @{ SkillsProject = '.agents\skills'; SkillsUser = (Join-Path $home1 '.agents\skills');
                          InstrName = 'AGENTS.md'; InstrUser = $null;
                          Client = $null; HasProject = $false }
    'agents'         = @{ SkillsProject = '.agents\skills'; SkillsUser = (Join-Path $home1 '.agents\skills');
                          InstrName = 'AGENTS.md'; InstrUser = $null;
                          Client = $null; HasProject = $false }
}
$c = $cfg[$Provider]

if ($Scope -eq 'project') {
    if (-not $Workspace) { throw 'Scope project needs -Workspace <your project folder>.' }
    if (-not (Test-Path -LiteralPath $Workspace -PathType Container)) { throw "Workspace folder not found: $Workspace" }
    $Workspace = (Resolve-Path -LiteralPath $Workspace).ProviderPath
    $skillsDir = Join-Path $Workspace $c.SkillsProject
    $instrFile = Join-Path $Workspace $c.InstrName
} else {
    $skillsDir = $c.SkillsUser
    $instrFile = $c.InstrUser
}

# ---- skills ----
function Get-SkillFolders {
    $list = New-Object System.Collections.Generic.List[object]
    $roots = @((Join-Path $RepoRoot 'skills'))
    $plug = Join-Path $RepoRoot 'plugins'
    if (Test-Path -LiteralPath $plug) {
        foreach ($p in Get-ChildItem -LiteralPath $plug -Directory) { $roots += (Join-Path $p.FullName 'skills') }
    }
    foreach ($r in $roots) {
        if (-not (Test-Path -LiteralPath $r)) { continue }
        foreach ($d in Get-ChildItem -LiteralPath $r -Directory) {
            if (Test-Path -LiteralPath (Join-Path $d.FullName 'SKILL.md')) { $list.Add($d) }
        }
    }
    return $list
}

function Get-JunctionTarget([string]$path) {
    $item = Get-Item -LiteralPath $path -Force
    if (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $null }
    $t = $item.Target
    if ($t -is [array]) { $t = $t[0] }
    return $t
}
function Same-Path([string]$a, [string]$b) {
    if (-not $a -or -not $b) { return $false }
    $x = $a.TrimEnd('\').Replace('\\?\', '')
    $y = $b.TrimEnd('\').Replace('\\?\', '')
    return ($x -ieq $y)
}

function Install-Skills {
    Say "Skills folder: $skillsDir"
    $made = 0; $skipped = 0; $kept = 0
    if (-not (Test-Path -LiteralPath $skillsDir)) {
        if ($WhatIf) { Plan "create folder $skillsDir" } else { New-Item -ItemType Directory -Path $skillsDir -Force | Out-Null }
    }
    foreach ($s in Get-SkillFolders) {
        $link = Join-Path $skillsDir $s.Name
        if (Test-Path -LiteralPath $link) {
            $t = Get-JunctionTarget $link
            if ($t -and (Same-Path $t $s.FullName)) { $kept++; continue }
            Say "  skip $($s.Name): a folder with this name already exists (not changed)"
            $skipped++; continue
        }
        if ($WhatIf) { Plan "junction $link -> $($s.FullName)" }
        else { New-Item -ItemType Junction -Path $link -Value $s.FullName | Out-Null }
        $made++
    }
    Say "  junctions made: $made, already linked: $kept, skipped: $skipped"
}

function Remove-Skills {
    Say "Skills folder: $skillsDir"
    $gone = 0
    if (-not (Test-Path -LiteralPath $skillsDir)) { Say '  nothing to remove'; return }
    foreach ($s in Get-SkillFolders) {
        $link = Join-Path $skillsDir $s.Name
        if (-not (Test-Path -LiteralPath $link)) { continue }
        $t = Get-JunctionTarget $link
        if ($t -and (Same-Path $t $s.FullName)) {
            if ($WhatIf) { Plan "remove junction $link" }
            else { [IO.Directory]::Delete($link) }   # non-recursive: removes the junction only
            $gone++
        }
    }
    Say "  junctions removed: $gone"
}

# ---- instructions block ----
function New-Block {
    $lines = @(
        $Begin,
        '## archi-magic',
        '',
        'This project uses archi-magic skills for Revit and Rhino work.',
        "At the start of each session, read this file first: $SharedFile",
        "The list of skills is in: $IndexFile",
        $End
    )
    return ($lines -join $NL)
}

function Install-Instructions {
    if (-not $instrFile) {
        Say "Instructions: $Provider has no instruction file in user scope. Add the text of providers\$Provider\README.md by hand."
        return
    }
    Say "Instructions file: $instrFile"
    $block = New-Block
    $exists = Test-Path -LiteralPath $instrFile
    $text = ''
    if ($exists) { $text = [IO.File]::ReadAllText($instrFile, $utf8) }
    $pattern = [regex]::Escape($Begin) + '[\s\S]*?' + [regex]::Escape($End)
    if ([regex]::IsMatch($text, $pattern)) {
        $new = [regex]::Replace($text, $pattern, { param($m) $block }, 1)
        if ($new -ceq $text) { Say '  managed block already current'; return }
        if ($WhatIf) { Plan "update managed block in $instrFile"; return }
        [IO.File]::WriteAllText($instrFile, $new, $utf8)
        Say '  managed block updated'
        return
    }
    if ($text.Length -eq 0) { $new = $block + $NL }
    else {
        $sep = ''
        if (-not $text.EndsWith("`n")) { $sep = $NL }
        $new = $text + $sep + $NL + $block + $NL
    }
    if ($WhatIf) { Plan "add managed block to $instrFile"; return }
    $dir = Split-Path -Parent $instrFile
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    [IO.File]::WriteAllText($instrFile, $new, $utf8)
    Say '  managed block added'
}

function Remove-Instructions {
    if (-not $instrFile) { Say '  no instruction file for this scope'; return }
    Say "Instructions file: $instrFile"
    if (-not (Test-Path -LiteralPath $instrFile)) { Say '  nothing to remove'; return }
    $text = [IO.File]::ReadAllText($instrFile, $utf8)
    # The block, the newline after it, and the one blank-line break that the installer put before it.
    $pattern = '(\r?\n)?' + [regex]::Escape($Begin) + '[\s\S]*?' + [regex]::Escape($End) + '(\r?\n)?'
    $m = [regex]::Match($text, $pattern)
    if (-not $m.Success) { Say '  no managed block found'; return }
    $new = $text.Remove($m.Index, $m.Length)
    if ($new.Trim().Length -eq 0) {
        if ($WhatIf) { Plan "delete $instrFile (only the managed block was in it)" }
        else { Remove-Item -LiteralPath $instrFile -Force }
        Say '  managed block removed (file deleted, it held nothing else)'
        return
    }
    if ($WhatIf) { Plan "remove managed block from $instrFile"; return }
    [IO.File]::WriteAllText($instrFile, $new, $utf8)
    Say '  managed block removed'
}

# ---- JSON helpers (Windows PowerShell 5.1 compatible) ----
function Read-JsonObject([string]$path) {
    $raw = [IO.File]::ReadAllText($path, $utf8)
    if ([string]::IsNullOrWhiteSpace($raw)) {
        throw "Invalid JSON in ${path}: file is empty."
    }
    try {
        $obj = $raw | ConvertFrom-Json
    } catch {
        throw "Invalid JSON in ${path}: $($_.Exception.Message)"
    }
    if ($null -eq $obj -or -not ($obj -is [System.Management.Automation.PSCustomObject])) {
        throw "Invalid JSON in ${path}: root must be a JSON object."
    }
    return $obj
}

function Write-JsonObject([string]$path, [object]$obj) {
    $dir = Split-Path -Parent $path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    $json = (ConvertTo-Json -InputObject $obj -Depth 20) + $NL
    [IO.File]::WriteAllText($path, $json, $utf8)
}

function Get-OwnProperty([object]$obj, [string]$name) {
    foreach ($p in $obj.PSObject.Properties) {
        if ($p.Name -ceq $name) { return $p }
    }
    return $null
}

function Remove-OwnProperty([object]$obj, [string]$name) {
    $p = Get-OwnProperty $obj $name
    if ($null -ne $p) {
        $obj.PSObject.Properties.Remove($p.Name)
        return $true
    }
    return $false
}

function Get-AntigravityConfigPath([string]$fileName) {
    if ($Scope -eq 'project') {
        return (Join-Path (Join-Path $Workspace '.agents') $fileName)
    }
    return (Join-Path (Join-Path $home1 '.gemini\config') $fileName)
}

# ---- Antigravity MCP ----
function Test-AntigravityMcpEntryCurrent([object]$entry, [string]$exe) {
    if ($null -eq $entry -or -not ($entry -is [System.Management.Automation.PSCustomObject])) { return $false }
    if (@($entry.PSObject.Properties).Count -ne 3) { return $false }
    $pCmd = Get-OwnProperty $entry 'command'
    $pArgs = Get-OwnProperty $entry 'args'
    $pTo = Get-OwnProperty $entry 'timeoutSeconds'
    if ($null -eq $pCmd -or $null -eq $pArgs -or $null -eq $pTo) { return $false }
    if (-not ($pCmd.Value -is [string]) -or ($pCmd.Value -cne $exe)) { return $false }
    if (-not ($pArgs.Value -is [array])) { return $false }
    $argArr = @($pArgs.Value)
    if ($argArr.Count -ne 1 -or -not ($argArr[0] -is [string]) -or ($argArr[0] -cne 'mcp')) { return $false }
    if (-not (($pTo.Value -is [int] -or $pTo.Value -is [long]) -and ($pTo.Value -eq 3600))) { return $false }
    return $true
}

function Install-AntigravityMcp {
    $mcpFile = Get-AntigravityConfigPath 'mcp_config.json'
    Say "MCP config file: $mcpFile"
    $exists = Test-Path -LiteralPath $mcpFile
    if ($exists) {
        $obj = Read-JsonObject $mcpFile
    } else {
        $obj = New-Object PSObject
    }

    $pServers = Get-OwnProperty $obj 'mcpServers'
    if ($null -eq $pServers) {
        $servers = New-Object PSObject
        Add-Member -InputObject $obj -MemberType NoteProperty -Name 'mcpServers' -Value $servers -Force
    } else {
        if ($null -eq $pServers.Value -or -not ($pServers.Value -is [System.Management.Automation.PSCustomObject])) {
            throw "Invalid JSON in ${mcpFile}: 'mcpServers' must be a JSON object."
        }
        $servers = $pServers.Value
    }

    $existing = Get-OwnProperty $servers 'pyrevit'
    if ($null -ne $existing -and (Test-AntigravityMcpEntryCurrent $existing.Value $PyRevit)) {
        Say '  pyrevit MCP entry already current'
        return
    }

    if ($WhatIf) {
        if ($exists) { Plan "update pyrevit MCP entry in $mcpFile" }
        else { Plan "create $mcpFile with pyrevit MCP entry" }
        return
    }

    $entry = [pscustomobject]@{
        command        = $PyRevit
        args           = @('mcp')
        timeoutSeconds = 3600
    }
    Add-Member -InputObject $servers -MemberType NoteProperty -Name 'pyrevit' -Value $entry -Force
    Write-JsonObject $mcpFile $obj
    if ($null -ne $existing) { Say '  pyrevit MCP entry updated' }
    else { Say '  pyrevit MCP entry added' }
    if (-not (Test-Path -LiteralPath $PyRevit)) {
        Say "  note: pyrevit.exe not found at $PyRevit yet; install pyRevit 7 (skill am-pyrevit7-setup) or pass -PyRevit <exe>."
    }
}

function Remove-AntigravityMcp {
    $mcpFile = Get-AntigravityConfigPath 'mcp_config.json'
    Say "MCP config file: $mcpFile"
    if (-not (Test-Path -LiteralPath $mcpFile)) {
        Say '  nothing to remove'
        return
    }
    $obj = Read-JsonObject $mcpFile
    $pServers = Get-OwnProperty $obj 'mcpServers'
    if ($null -eq $pServers) {
        Say '  no pyrevit MCP entry found'
        return
    }
    if ($null -eq $pServers.Value -or -not ($pServers.Value -is [System.Management.Automation.PSCustomObject])) {
        throw "Invalid JSON in ${mcpFile}: 'mcpServers' must be a JSON object."
    }
    $servers = $pServers.Value
    $existing = Get-OwnProperty $servers 'pyrevit'
    if ($null -eq $existing) {
        Say '  no pyrevit MCP entry found'
        return
    }

    $null = Remove-OwnProperty $servers 'pyrevit'
    $serversEmpty = (@($servers.PSObject.Properties).Count -eq 0)
    $onlyServersTopKey = (@($obj.PSObject.Properties).Count -eq 1)

    if ($serversEmpty -and $onlyServersTopKey) {
        if ($WhatIf) { Plan "delete $mcpFile (only the pyrevit MCP entry was in it)"; return }
        Remove-Item -LiteralPath $mcpFile -Force
        Say '  pyrevit MCP entry removed (file deleted, it held nothing else)'
        return
    }
    if ($WhatIf) { Plan "remove pyrevit MCP entry from $mcpFile"; return }
    Write-JsonObject $mcpFile $obj
    Say '  pyrevit MCP entry removed'
}

# ---- Antigravity SessionStart hook ----
function Get-AntigravityHookCommand {
    $hookScript = Join-Path $RepoRoot 'providers\antigravity\session-rules-hook.ps1'
    return ('powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $hookScript + '" -RepoRoot "' + $RepoRoot + '"')
}

function Test-AntigravityHookCurrent([object]$group, [string]$expectedCmd) {
    if ($null -eq $group -or -not ($group -is [System.Management.Automation.PSCustomObject])) { return $false }
    if (@($group.PSObject.Properties).Count -ne 1) { return $false }
    $pSs = Get-OwnProperty $group 'SessionStart'
    if ($null -eq $pSs -or -not ($pSs.Value -is [array])) { return $false }
    $arr = @($pSs.Value)
    if ($arr.Count -ne 1) { return $false }
    $h = $arr[0]
    if ($null -eq $h -or -not ($h -is [System.Management.Automation.PSCustomObject])) { return $false }
    if (@($h.PSObject.Properties).Count -ne 3) { return $false }
    $pType = Get-OwnProperty $h 'type'
    $pCmd = Get-OwnProperty $h 'command'
    $pTo = Get-OwnProperty $h 'timeout'
    if ($null -eq $pType -or $null -eq $pCmd -or $null -eq $pTo) { return $false }
    if (-not ($pType.Value -is [string]) -or ($pType.Value -cne 'command')) { return $false }
    if (-not ($pCmd.Value -is [string]) -or ($pCmd.Value -cne $expectedCmd)) { return $false }
    if (-not (($pTo.Value -is [int] -or $pTo.Value -is [long]) -and ($pTo.Value -eq 10))) { return $false }
    return $true
}

function Install-AntigravityHooks {
    $hooksFile = Get-AntigravityConfigPath 'hooks.json'
    Say "Hooks file: $hooksFile"
    $hookScript = Join-Path $RepoRoot 'providers\antigravity\session-rules-hook.ps1'
    if (-not (Test-Path -LiteralPath $hookScript -PathType Leaf)) {
        throw "Hook script not found: $hookScript"
    }
    $exists = Test-Path -LiteralPath $hooksFile
    if ($exists) {
        $obj = Read-JsonObject $hooksFile
    } else {
        $obj = New-Object PSObject
    }

    $hookCmd = Get-AntigravityHookCommand
    $existing = Get-OwnProperty $obj 'archi-magic-session-rules'
    if ($null -ne $existing -and (Test-AntigravityHookCurrent $existing.Value $hookCmd)) {
        Say '  SessionStart hook already current'
        return
    }

    if ($WhatIf) {
        if ($exists) { Plan "update archi-magic-session-rules hook in $hooksFile" }
        else { Plan "create $hooksFile with archi-magic-session-rules hook" }
        return
    }

    $hookEntry = [pscustomobject]@{
        type    = 'command'
        command = $hookCmd
        timeout = 10
    }
    $hookGroup = [pscustomobject]@{
        SessionStart = @($hookEntry)
    }
    Add-Member -InputObject $obj -MemberType NoteProperty -Name 'archi-magic-session-rules' -Value $hookGroup -Force
    Write-JsonObject $hooksFile $obj
    if ($null -ne $existing) { Say '  SessionStart hook updated' }
    else { Say '  SessionStart hook added' }
}

function Remove-AntigravityHooks {
    $hooksFile = Get-AntigravityConfigPath 'hooks.json'
    Say "Hooks file: $hooksFile"
    if (-not (Test-Path -LiteralPath $hooksFile)) {
        Say '  nothing to remove'
        return
    }
    $obj = Read-JsonObject $hooksFile
    $existing = Get-OwnProperty $obj 'archi-magic-session-rules'
    if ($null -eq $existing) {
        Say '  no archi-magic-session-rules hook found'
        return
    }

    $null = Remove-OwnProperty $obj 'archi-magic-session-rules'
    if (@($obj.PSObject.Properties).Count -eq 0) {
        if ($WhatIf) { Plan "delete $hooksFile (only archi-magic-session-rules was in it)"; return }
        Remove-Item -LiteralPath $hooksFile -Force
        Say '  SessionStart hook removed (file deleted, it held nothing else)'
        return
    }
    if ($WhatIf) { Plan "remove archi-magic-session-rules hook from $hooksFile"; return }
    Write-JsonObject $hooksFile $obj
    Say '  SessionStart hook removed'
}

# ---- MCP ----
function Invoke-PyRevitMcp([string]$verb) {
    if ($Provider -eq 'antigravity') {
        if ($verb -eq 'install') { Install-AntigravityMcp } else { Remove-AntigravityMcp }
        return
    }
    $clientName = $c.Client
    if (-not $clientName) {
        if ($Provider -eq 'doubao') {
            if ($verb -eq 'install') {
                Say 'MCP: "pyrevit mcp install" has no doubao client. Add a custom connector in the Doubao app by hand.'
                Say '     Steps and fields: providers\doubao\README.md, section "MCP (pyRevit)".'
                Say '     Server name: pyrevit   Transport: STDIO   Arguments: mcp   Environment: none'
                Say ('     Command: ' + $PyRevit)
                Say '     The connector works only in local-computer mode. This script edits no config file.'
            } else {
                Say 'MCP: the doubao connector was added by hand. Remove the pyrevit connector in the app (Plugins, Manage) by hand.'
            }
            return
        }
        if ($Provider -eq 'agents') {
            if ($verb -eq 'install') {
                Say 'MCP: each tool has its own place for MCP servers. Add this server in your tool by hand:'
                Say '     Server name: pyrevit   Transport: STDIO   Arguments: mcp   Environment: none'
                Say ('     Command: ' + $PyRevit)
                Say '     All servers: providers\shared\mcp-servers.json. This script edits no config file.'
            } else {
                Say 'MCP: the pyrevit server was added by hand. Remove it in your tool by hand.'
            }
            return
        }
        $exe = $PyRevit.Replace('\', '\\')
        if ($verb -eq 'install') {
            Say 'MCP: gemini has no "pyrevit mcp install" client. Add this to settings.json by hand'
            Say '     (project: .gemini\settings.json, user: ~\.gemini\settings.json). The script does not edit that file.'
            Say ('  { "mcpServers": { "pyrevit": { "command": "' + $exe + '", "args": ["mcp"], "timeout": 600000, "trust": false } } }')
        } else {
            Say 'MCP: gemini entry was added by hand. Remove the "pyrevit" key from settings.json by hand.'
        }
        return
    }
    $mcpArgs = @('mcp', $verb, $clientName)
    if ($Scope -eq 'project') {
        if (-not $c.HasProject) {
            Say "MCP: $clientName has no --project mode in pyrevit mcp. Skipped. Use -Scope user to register it for your user."
            return
        }
        $mcpArgs += '--project'
    }
    $shown = ($mcpArgs -join ' ')
    if ($WhatIf) { Plan "run: $PyRevit $shown (folder: $(if ($Scope -eq 'project') { $Workspace } else { 'current' }))"; return }
    if (-not (Test-Path -LiteralPath $PyRevit)) {
        Say "MCP: pyrevit.exe not found at $PyRevit. Skipped. Install pyRevit 7 (skill am-pyrevit7-setup) or pass -PyRevit <exe>."
        return
    }
    Say "MCP: pyrevit $shown"
    if ($Scope -eq 'project') { Push-Location -LiteralPath $Workspace }
    try {
        & $PyRevit @mcpArgs | ForEach-Object { Say ('  ' + $_) }
        if ($LASTEXITCODE -ne 0) { Say "  warning: pyrevit exit code $LASTEXITCODE" }
    } finally {
        if ($Scope -eq 'project') { Pop-Location }
    }
}

# ---- run ----
Say "Provider: $Provider   Scope: $Scope   Remove: $($Remove.IsPresent)   WhatIf: $($WhatIf.IsPresent)"
if ($Remove) {
    Remove-Skills
    Remove-Instructions
    if ($Provider -eq 'antigravity') { Remove-AntigravityHooks }
    Invoke-PyRevitMcp 'uninstall'
} else {
    if (-not (Test-Path -LiteralPath $SharedFile)) { throw "Shared file not found: $SharedFile" }
    Install-Skills
    Install-Instructions
    if ($Provider -eq 'antigravity') { Install-AntigravityHooks }
    Invoke-PyRevitMcp 'install'
}
Say 'Done.'
