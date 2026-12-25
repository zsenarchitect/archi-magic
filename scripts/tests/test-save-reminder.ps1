<#
.SYNOPSIS
  Tests for scripts\lib\revit-save-reminder.ps1 (issue #590): the helper that answers the
  Revit save reminder ("Project Not Saved Recently") with Cancel in a
  TEST Revit that revit-auto-test.ps1 -Start started.

  No Revit and no desktop are needed. A fake window list, a fake button read and a fake
  press stand in for the real windows. The checks prove:
    - only the test Revit process is answered (another pid: nothing pressed),
    - only the reminder title is answered,
    - a button text that does not match is never pressed,
    - only Cancel is pressed, and only when the dialog has exactly the four known buttons,
    - the state file proof (pid + process start time) gates the click in attach mode,
    - a new journal entry during a run is the blocker signal, an old entry is not,
    - revit-auto-test.ps1 wires the poll, the journal line and exit code 5, and attach
      mode still never answers the add-in security dialog.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-save-reminder.ps1
  Exit 0 = all cases pass. Windows PowerShell 5.1 and PowerShell 7. ASCII only.
#>
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Lib = Join-Path $Repo 'scripts\lib\revit-save-reminder.ps1'
$script:Fail = 0
$script:Asserts = 0

function Assert-True([string]$name, $ok, $ctx = $null) {
    $script:Asserts++
    if ([bool]$ok) { Write-Host "PASS $name"; return }
    $script:Fail++
    $d = ''
    if ($ctx -is [string]) { $d = $ctx } elseif ($null -ne $ctx) { $d = ($ctx | ConvertTo-Json -Depth 4) }
    Write-Host "FAIL $name`n$d"
}

function New-FakeWindow([long]$hwnd, [int]$pid2, [string]$title) {
    return [pscustomobject]@{ Hwnd = $hwnd; Pid = $pid2; Title = $title; ClassName = '#32770'; Visible = $true }
}
function New-FakeButton([string]$text, [string]$automationId) {
    return [pscustomobject]@{ Text = $text; AutomationId = $automationId; Element = $null }
}

$libText = [IO.File]::ReadAllText($Lib)
Assert-True 'static: the helper file is ASCII only' ($libText -notmatch '[^\x00-\x7F]')
foreach ($bad in 'SendKeys', 'keybd_event', 'SendInput', 'mouse_event', 'SetForegroundWindow', 'GetForegroundWindow', 'PostMessage', 'AppActivate', 'SetCursorPos', 'Stop-Process') {
    Assert-True "static: the helper does not use $bad" ($libText -notmatch [regex]::Escape($bad))
}

. $Lib

# Title and button text rules.
foreach ($c in @(@('Project Not Saved Recently', $true), @('  Project Not Saved Recently  ', $true),
        @('Project Not Saved', $false), @('Save Project', $false), @('', $false),
        @('Project Not Saved Recently - extra', $false))) {
    Assert-True ("title rule: '{0}' -> {1}" -f $c[0], $c[1]) ((Test-SaveReminderTitle $c[0]) -eq $c[1])
}
$known = @(
    (New-FakeButton 'Save the project' 'CommandLink_1001'),
    (New-FakeButton 'Save the project and set reminder intervals' 'CommandLink_1002'),
    (New-FakeButton 'Do not save and set reminder intervals' 'CommandLink_1003'),
    (New-FakeButton 'Cancel' 'CommandButton_2'))
Assert-True 'button rule: the four known buttons -> Cancel' ((Select-ReminderCancelButton $known).Text -eq 'Cancel')
Assert-True 'button rule: a missing button -> nothing' ($null -eq (Select-ReminderCancelButton $known[1..3]))
Assert-True 'button rule: one more button -> nothing' ($null -eq (Select-ReminderCancelButton ($known + (New-FakeButton 'Help' 'CommandButton_9'))))
Assert-True 'button rule: a doubled button -> nothing' ($null -eq (Select-ReminderCancelButton ($known[1..3] + $known[3])))
Assert-True 'button rule: a changed text -> nothing' ($null -eq (Select-ReminderCancelButton ($known[0..2] + (New-FakeButton 'Save and close' 'CommandButton_2'))))
# The close dialog (TaskDialog_Changes_Not_Saved) has "Do not save the project". It is never answered.
$closeDialog = @((New-FakeButton 'Save the project' 'CommandLink_1001'), (New-FakeButton 'Do not save the project' 'CommandLink_1002'), (New-FakeButton 'Cancel' 'CommandButton_2'))
Assert-True 'button rule: the close dialog -> nothing' ($null -eq (Select-ReminderCancelButton $closeDialog))

# Fake press: records every press, reports the window closed after a press.
$script:Pressed = New-Object System.Collections.Generic.List[object]
$press = {
    param($hwnd, $button)
    $script:Pressed.Add([pscustomobject]@{ Hwnd = $hwnd; Text = $button.Text; AutomationId = $button.AutomationId })
    return 'Fake'
}
$readOk = {
    param($hwnd)
    return @{ Ok = $true; Error = ''; Buttons = $known }
}

# 1. The test Revit process: answered, and only Cancel is pressed.
$script:Pressed.Clear()
$wins = @((New-FakeWindow 11 4242 'Project Not Saved Recently'))
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows $wins -ReadButtons $readOk -PressButton $press
Assert-True 'fake: reminder of the test Revit -> Answered' ($r.Status -eq 'Answered' -and $r.Pid -eq 4242) $r
Assert-True 'fake: exactly one press, Cancel (never Save)' ($script:Pressed.Count -eq 1 -and $script:Pressed[0].AutomationId -eq 'CommandButton_2') $script:Pressed

# 2. The same dialog in another process (the user's own Revit): nothing pressed.
$script:Pressed.Clear()
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows @((New-FakeWindow 12 9999 'Project Not Saved Recently')) -ReadButtons $readOk -PressButton $press
Assert-True 'fake: reminder of another process -> None, nothing pressed' ($r.Status -eq 'None' -and $script:Pressed.Count -eq 0) $r

# 3. Another title in the test Revit: nothing pressed.
$script:Pressed.Clear()
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows @((New-FakeWindow 13 4242 'Some Other Dialog')) -ReadButtons $readOk -PressButton $press
Assert-True 'fake: another title -> None, nothing pressed' ($r.Status -eq 'None' -and $script:Pressed.Count -eq 0) $r

# 4. Button text does not match: nothing pressed.
$script:Pressed.Clear()
$readNoMatch = {
    param($hwnd)
    return @{ Ok = $true; Error = ''; Buttons = @((New-FakeButton 'Save the project' '1001'), (New-FakeButton 'Cancel' '2')) }
}
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows $wins -ReadButtons $readNoMatch -PressButton $press
Assert-True 'fake: no matching button text -> Unconfirmed, nothing pressed' ($r.Status -eq 'Unconfirmed' -and $script:Pressed.Count -eq 0) $r

# 5. The buttons of the close dialog under the reminder title: nothing pressed.
$script:Pressed.Clear()
$readTwo = {
    param($hwnd)
    return @{ Ok = $true; Error = ''; Buttons = $closeDialog }
}
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows $wins -ReadButtons $readTwo -PressButton $press
Assert-True 'fake: buttons of another dialog -> Unconfirmed, nothing pressed' ($r.Status -eq 'Unconfirmed' -and $script:Pressed.Count -eq 0) $r

# 6. The buttons cannot be read: nothing pressed.
$script:Pressed.Clear()
$readFail = { param($hwnd) return @{ Ok = $false; Error = 'fake UIA failure'; Buttons = @() } }
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows $wins -ReadButtons $readFail -PressButton $press
Assert-True 'fake: button read fails -> Unconfirmed, nothing pressed' ($r.Status -eq 'Unconfirmed' -and $script:Pressed.Count -eq 0) $r

# 7. Pressed but the window stays open: NotAnswered, not a silent pass.
$script:Pressed.Clear()
$r = Resolve-SaveReminderPrompt -RevitPid @(4242) -Windows $wins -ReadButtons $readOk -PressButton $press -IsOpen { param($hwnd) return $true }
Assert-True 'fake: window stays open -> NotAnswered' ($r.Status -eq 'NotAnswered' -and $script:Pressed.Count -eq 1) $r

# 8. No pid: no window is looked at.
$r = Resolve-SaveReminderPrompt -RevitPid @(0) -Windows $wins -ReadButtons $readOk -PressButton $press
Assert-True 'fake: pid 0 -> None' ($r.Status -eq 'None') $r

# 9. One poll: an Answered event, and a Warn event only once per window.
$script:Pressed.Clear()
$warned = @{}
$ev = @(Update-SaveReminderPrompt -TestPids @(4242) -Warned $warned -Windows $wins -ReadButtons $readOk -PressButton $press)
Assert-True 'poll: one Answered event' ($ev.Count -eq 1 -and $ev[0].Kind -eq 'Answered' -and $ev[0].Pid -eq 4242) $ev
$ev = @(Update-SaveReminderPrompt -TestPids @(4242) -Warned $warned -Windows $wins -ReadButtons $readNoMatch -PressButton $press)
Assert-True 'poll: one Warn event for an unconfirmed reminder' ($ev.Count -eq 1 -and $ev[0].Kind -eq 'Warn') $ev
$ev = @(Update-SaveReminderPrompt -TestPids @(4242) -Warned $warned -Windows $wins -ReadButtons $readNoMatch -PressButton $press)
Assert-True 'poll: the same Warn is not repeated' ($ev.Count -eq 0) $ev
$ev = @(Update-SaveReminderPrompt -TestPids @(7777) -Warned @{} -Windows $wins -ReadButtons $readOk -PressButton $press)
Assert-True 'poll: another process gives no event' ($ev.Count -eq 0) $ev

# 10. State file proof: pid and process start time must both match.
$start = [datetime]'2026-12-17T10:00:00'
$state = [pscustomobject]@{ revit_pid = 4242; process_start = $start.ToString('o'); keep_save_reminder = $false }
Assert-True 'state: same pid and start time -> proof' (Test-StartedRevitState $state 4242 $start)
Assert-True 'state: another pid -> no proof' (-not (Test-StartedRevitState $state 9999 $start))
Assert-True 'state: a reused pid (later start time) -> no proof' (-not (Test-StartedRevitState $state 4242 $start.AddHours(2)))
$kept = [pscustomobject]@{ revit_pid = 4242; process_start = $start.ToString('o'); keep_save_reminder = $true }
Assert-True 'state: -KeepSaveReminder -> no proof' (-not (Test-StartedRevitState $kept 4242 $start))
Assert-True 'state: no state file -> no proof' (-not (Test-StartedRevitState $null 4242 $start))

# 11. Journal signal: only a NEW reminder entry during the run counts.
$old = @([pscustomobject]@{ Id = 'TaskDialog_Project_Not_Saved_Recently'; Title = 'Project Not Saved Recently' })
$none = @([pscustomobject]@{ Id = 'TaskDialog_Security_Unsigned_File_Loading'; Title = 'Security - Unsigned Add-In' })
Assert-True 'journal: a new reminder entry is the blocker signal' (Test-SaveReminderAppeared $none ($none + $old))
Assert-True 'journal: an old reminder entry alone is not a new blocker' (-not (Test-SaveReminderAppeared $old $old))
Assert-True 'journal: no reminder entry is not a blocker' (-not (Test-SaveReminderAppeared $none $none))

# 12. revit-auto-test.ps1 wiring (static): the state file, the poll, the clear
# line, exit code 5, and attach mode still never answers the add-in dialog.
$src = [IO.File]::ReadAllText((Join-Path $Repo 'scripts\revit-auto-test.ps1'))
Assert-True 'wiring: -Start writes the started-Revit state file' ($src -match 'auto-test-started\.json' -and $src -match 'Write-StartedState')
Assert-True 'wiring: attach mode proves the started Revit before any click' ($src -match 'Test-StartedRevitState')
Assert-True 'wiring: the run watchdog polls the save reminder' ($src -match 'Update-SaveReminderPrompt')
Assert-True 'wiring: the clear blocker line is printed' ($src -match 'Revit shows the save reminder; the test copy is not saved')
Assert-True 'wiring: a reminder that was open before the run also gives exit code 5' ($src -match '\$script:SaveReminderOpen -or \(Test-SaveReminderAppeared')
Assert-True 'wiring: exit code 5 is the save-reminder exit' ($src -match '5 the save\s+reminder')
Assert-True 'wiring: -KeepSaveReminder exists' ($src -match '\[switch\]\$KeepSaveReminder')
$attachAt = $src.IndexOf('# ---- Argument checks (default mode and -Stop)')
Assert-True 'wiring: the Start block ends before the attach-mode code' ($attachAt -gt 0)
if ($attachAt -gt 0) {
    $attach = $src.Substring($attachAt)
    foreach ($name in 'Update-AddinPrompts', 'Resolve-AddinSecurityPrompt', 'New-AddinPromptState') {
        Assert-True "wiring: attach mode and -Stop never call $name" ($attach -notmatch [regex]::Escape($name)) $name
    }
}
$contrib = [IO.File]::ReadAllText((Join-Path $Repo 'CONTRIBUTING.md'))
Assert-True 'wiring: CONTRIBUTING names the 30 minute rule' ($contrib -match 'under 30 minutes')

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
