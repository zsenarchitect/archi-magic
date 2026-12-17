# Run from a trusted Archi Magic checkout on Windows.
[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $env:APPDATA 'pyRevit-Master\bin\pyrevit.exe'

$setup = Join-Path $PSScriptRoot '..\plugins\revit\skills\am-pyrevit7-setup\scripts\pyrevit7-setup.ps1'
function Invoke-CheckedCommand($Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program $Arguments failed ($LASTEXITCODE)." }
}
function Get-PyrevitRegistration {
    $json = Invoke-CheckedCommand codex @('mcp','list','--json')
    $entries = ($json -join "`n") | ConvertFrom-Json
    foreach ($item in $entries) {
        if ($item.name -ne 'pyrevit') { continue }
        if (!$item.enabled -or $item.transport.command -ne $exe -or
            ($item.transport.args -join ' ') -ne 'mcp') {
            throw 'Existing Codex pyrevit entry differs or is disabled. Review with codex mcp get pyrevit. Nothing was replaced.'
        }
        return $true
    }
    return $false
}
$registered = Get-PyrevitRegistration
if (!$CheckOnly) {
    Write-Host 'Model data, filenames and view images can reach your AI provider.'
    Write-Host 'pyRevit can keep plain-text logs in your roaming profile for 14 days.'
    Write-Host 'This updates per-user Revit attachments, enables the agent with approval prompts and registers Codex.'
    if ((Read-Host 'Type YES to continue if your project allows this') -cne 'YES') { return }
    if (Get-Process Revit -ErrorAction SilentlyContinue) { throw 'Save and close Revit, then rerun this command.' }
    Invoke-CheckedCommand powershell.exe @('-NoProfile','-ExecutionPolicy','Bypass','-File',$setup,'-Install','-Repoint')
}
if (!(Test-Path $exe) -or (Get-Item $exe).VersionInfo.FileMajorPart -ne 7) { throw 'Expected a pyRevit 7 CLI.' }
Invoke-CheckedCommand $exe @('mcp','--help') | Out-Null
if (!$CheckOnly) {
    Invoke-CheckedCommand $exe @('configs','agent','policy','ask')
    Invoke-CheckedCommand $exe @('configs','agent','enable')
    if (!$registered) { Invoke-CheckedCommand codex @('mcp','add','pyrevit','--',$exe,'mcp') }
}
Invoke-CheckedCommand $exe @('attached')
if (!(Get-PyrevitRegistration)) { throw 'Codex registration missing.' }
if ((Invoke-CheckedCommand $exe @('configs','agent') | Out-String) -notmatch 'host is Enabled') { throw 'Agent disabled.' }
if ((Invoke-CheckedCommand $exe @('configs','agent','policy') | Out-String) -notmatch 'policy: ask') { throw 'Check agent approval policy.' }
Write-Host 'Codex registration and agent settings verified. Open a Revit model and start a new Codex session to check the connection.'
