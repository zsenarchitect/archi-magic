<#
.SYNOPSIS
  Tells whether a Revit that was just started is ready (issue #685). Read-only.

.DESCRIPTION
  Reads the process list and the main window title one time. It clicks nothing,
  starts nothing and closes nothing. The last line is one of these states:

    State=starting      Revit is loading. Wait, then run this check again.
    State=model open    The title shows a model. Call get_context now.
    State=ask the user  The time limit passed, or Revit does not run.
                        Ask the user to look at the Revit window.

  Exit codes: 0 model open, 1 starting, 2 ask the user.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File revit-start-state.ps1 -RevitPid 1234 -ModelName "Project A"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][int]$RevitPid,
    # Part of the model name that the title must show. Empty: any model.
    [string]$ModelName = '',
    # Seconds after the start of the process before the check says "ask the user".
    [ValidateRange(1, 7200)][int]$LimitSec = 600
)

# The model part of a Revit main window title, or ''. Seen titles:
#   Autodesk Revit 2027 - [Project A - Floor Plan: Level 1]
#   Autodesk Revit 2027 - [Home]
function Get-TitleModel([string]$Title) {
    $m = [regex]::Match($Title, '^\s*Autodesk Revit\b[^\[]*\[(.+)\]\s*$')
    if (-not $m.Success) { return '' }
    $text = $m.Groups[1].Value.Trim()
    if ($text -eq 'Home') { return '' }
    return $text
}

function Get-RevitStartState([string]$Title, [double]$AgeSec, [string]$ModelName, [int]$LimitSec) {
    $model = Get-TitleModel $Title
    if ($model -and (-not $ModelName -or $model.IndexOf($ModelName, [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
        return 'model open'
    }
    if ($AgeSec -ge $LimitSec) { return 'ask the user' }
    return 'starting'
}

# Dot-sourced by the test: only the functions are wanted.
if ($MyInvocation.InvocationName -eq '.') { return }

$p = Get-Process -Id $RevitPid -ErrorAction SilentlyContinue
if ($null -eq $p -or $p.ProcessName -ne 'Revit') {
    Write-Output "No Revit runs with pid $RevitPid."
    Write-Output 'State=ask the user'
    exit 2
}
$age = ((Get-Date) - $p.StartTime).TotalSeconds
$title = [string]$p.MainWindowTitle
$state = Get-RevitStartState $title $age $ModelName $LimitSec
Write-Output ("Seconds since start: {0:0}" -f $age)
Write-Output "Window title: $title"
Write-Output "State=$state"
if ($state -eq 'model open') { exit 0 }
if ($state -eq 'starting') { exit 1 }
exit 2
