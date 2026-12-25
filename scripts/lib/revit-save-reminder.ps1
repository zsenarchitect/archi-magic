<#
.SYNOPSIS
  Answers the Revit save reminder ("Project Not Saved Recently") with
  Cancel in a TEST Revit that scripts\revit-auto-test.ps1 -Start started.
  Cancel saves nothing and changes no setting. Never use it on the user's own Revit. Issue #590.

.DESCRIPTION
  Dot-source this file. It defines Resolve-SaveReminderPrompt and helpers.
  The caller decides WHICH process ids may be answered (the test Revit that
  -Start started, proved by the state file that -Start writes). This file
  never widens that list.

  The reminder fires about 30 minutes after start, long after -Start has
  exited, so the answer happens in attach mode (-RevitPid -Script) during
  the run watchdog poll, and only when the state file proves that this
  helper started that exact Revit process. With no proof, nothing is
  pressed: the caller reads the journal instead and reports the blocker.

  What it does, in this order (the same safe method as #510):
    1. Looks only at top-level windows of the given process id(s)
       (EnumWindows + GetWindowThreadProcessId, from
       scripts\lib\revit-addin-prompt.ps1). It never touches another
       process or another window. It does not use the foreground window.
       A hidden dialog of class #32770 with the reminder title is first
       shown again without activating it, and then read, as in #510.
    2. Matches only a window titled "Project Not Saved Recently"
       (English Revit; journal id TaskDialog_Project_Not_Saved_Recently).
       Any other title: no click.
    3. Reads the buttons with UI Automation. It presses Cancel only when
       the dialog has exactly the four known buttons, each with its known
       text and AutomationId (seen live on Revit 2026.3):
         CommandLink_1001  Save the project
         CommandLink_1002  Save the project and set reminder intervals
         CommandLink_1003  Do not save and set reminder intervals
         CommandButton_2   Cancel
       Any difference: no click (status Unconfirmed). The press is
       TDM_CLICK_BUTTON with the id of that same Cancel button.
       "Do not save the project" is a button of ANOTHER dialog
       (TaskDialog_Changes_Not_Saved). This file never answers that one.
    4. Checks that the window is destroyed (IsWindow). A window that is
       only hidden is NOT closed.

  It never presses a Save button or a "set reminder intervals" button, never sends a keystroke, never
  uses the foreground window, and never saves or closes a document.

  Returns one object: Status, Title, Hwnd, Pid, ButtonText, Method,
  Message. Status is one of:
    None         no matching dialog window.
    Answered     Cancel pressed, and the window closed.
    NotAnswered  pressed, but the window is still open.
    Unconfirmed  a matching title, but the buttons could not be read, or
                 the buttons differ from the known four: nothing pressed.

  For tests, -Windows, -ReadButtons, -PressButton and -IsOpen replace the
  real window list, the UI Automation read, the press and the close check
  with fakes. No Revit and no desktop are needed then.
  Windows PowerShell 5.1, ASCII only, also under Set-StrictMode -Version 2.
#>

# The window enumeration and the hidden-window rule live in the #510 helper.
if (-not (Get-Command Resolve-AddinSecurityPrompt -ErrorAction SilentlyContinue)) {
    . (Join-Path $PSScriptRoot 'revit-addin-prompt.ps1')
}

function Initialize-SaveReminderNative {
    if ('AmSaveReminderNative' -as [type]) { return }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class AmSaveReminderNative {
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam, uint flags, uint timeout, out IntPtr result);

    // TDM_CLICK_BUTTON (WM_USER + 102 = 0x466). The button id is the AutomationId that UI Automation
    // reported for the Cancel button. The caller passes it only after all four buttons matched.
    public static bool ClickButton(long hwnd, int buttonId) {
        if (buttonId <= 0) { return false; }
        IntPtr res;
        IntPtr r = SendMessageTimeout(new IntPtr(hwnd), 0x466, new IntPtr(buttonId), IntPtr.Zero, 2 /* SMTO_ABORTIFHUNG */, 2000, out res);
        return r != IntPtr.Zero;
    }
}
'@
}

# The title of the dialog that this helper answers. English Revit only.
function Test-SaveReminderTitle([string]$Title) {
    return ($Title -match '^\s*Project Not Saved Recently\s*$')
}

# The buttons of the reminder: AutomationId and text. Revit 2026.3, English.
$script:SaveReminderButtons = @{
    'CommandLink_1001' = 'Save the project'
    'CommandLink_1002' = 'Save the project and set reminder intervals'
    'CommandLink_1003' = 'Do not save and set reminder intervals'
    'CommandButton_2'  = 'Cancel'
}

# The Cancel button, only when the dialog has exactly the four known buttons.
# $null in every other case.
function Select-ReminderCancelButton([object[]]$Buttons) {
    $all = @(@($Buttons) | Where-Object { $null -ne $_ })
    if ($all.Count -ne $script:SaveReminderButtons.Count) { return $null }
    $seen = @{}
    foreach ($b in $all) {
        $id = [string]$b.AutomationId
        if (-not $script:SaveReminderButtons.ContainsKey($id) -or $seen.ContainsKey($id)) { return $null }
        if (([string]$b.Text).Trim() -cne $script:SaveReminderButtons[$id]) { return $null }
        $seen[$id] = $b
    }
    return $seen['CommandButton_2']
}

# The first window of the fake or real list that belongs to a test Revit
# process and carries the reminder title, or $null. A window of any other
# process is never returned, whatever its title.
function Select-SaveReminderWindow([object[]]$Windows, [int[]]$TestPids) {
    foreach ($w in @($Windows)) {
        if ($null -eq $w) { continue }
        if (@($TestPids | Where-Object { $_ -gt 0 }) -notcontains [int]$w.Pid) { continue }
        if (Test-SaveReminderTitle ([string]$w.Title)) { return $w }
    }
    return $null
}

# How many save-reminder entries a journal dialog list holds. The journal
# keeps old entries, so a blocker is a NEW entry during one run: compare
# the count before the run with the count after it.
function Get-SaveReminderJournalCount([object[]]$Dialogs) {
    $n = 0
    foreach ($d in @($Dialogs)) {
        if ($null -ne $d -and [string]$d.Id -eq 'TaskDialog_Project_Not_Saved_Recently') { $n++ }
    }
    return $n
}

function Test-SaveReminderAppeared([object[]]$Before, [object[]]$After) {
    return ((Get-SaveReminderJournalCount $After) -gt (Get-SaveReminderJournalCount $Before))
}

# One field of a state object (a hashtable, or a JSON object from the state
# file). Returns $null when the field is absent.
function Get-StartedStateField($State, [string]$Name) {
    if ($null -eq $State) { return $null }
    if ($State -is [hashtable]) {
        if ($State.ContainsKey($Name)) { return $State[$Name] }
        return $null
    }
    $p = $State.PSObject.Properties[$Name]
    if ($p) { return $p.Value }
    return $null
}

# True only when the state file that -Start wrote proves that this helper
# started the Revit process $RevitPid: same pid, the process start time
# matches the recorded one (a reused pid does not), and the reminder was
# not kept by hand (-KeepSaveReminder). No state, no proof, no click.
function Test-StartedRevitState($State, [int]$RevitPid, [datetime]$ProcessStart) {
    if ($null -eq $State -or $RevitPid -le 0) { return $false }
    $pidValue = Get-StartedStateField $State 'revit_pid'
    if ($null -eq $pidValue -or [int]$pidValue -ne $RevitPid) { return $false }
    if ([bool](Get-StartedStateField $State 'keep_save_reminder')) { return $false }
    $startText = [string](Get-StartedStateField $State 'process_start')
    if ($startText) {
        $recorded = [datetime]::MinValue
        if (-not [datetime]::TryParse($startText, [ref]$recorded)) { return $false }
        if ([Math]::Abs(($ProcessStart - $recorded).TotalSeconds) -gt 5) { return $false }
    }
    return $true
}

# Reads the buttons of a dialog with UI Automation. Returns
# @{ Ok; Buttons; Error }. Each button: Text, AutomationId, Element.
function Read-SaveReminderButtons([long]$Hwnd) {
    $r = @{ Ok = $false; Buttons = @(); Error = '' }
    try {
        Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes -ErrorAction Stop
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Hwnd)
        $items = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
        $buttons = New-Object System.Collections.Generic.List[object]
        foreach ($e in $items) {
            $name = [string]$e.Current.Name
            if (-not $name) { continue }
            $cls = [string]$e.Current.ClassName
            $isButton = ($e.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button) -or ($cls -match '^(CCPushButton|CCCommandLink|Button)$')
            if ($isButton) {
                $buttons.Add([pscustomobject]@{ Text = $name; AutomationId = [string]$e.Current.AutomationId; Element = $e })
            }
        }
        $r.Buttons = $buttons.ToArray()
        $r.Ok = $true
    } catch {
        $r.Error = $_.Exception.Message
    }
    return $r
}

# Presses Cancel of the native task dialog (#32770) with TDM_CLICK_BUTTON and
# the number in its AutomationId (CommandButton_2 -> 2). Returns the method
# name, or '' when nothing was pressed.
function Invoke-ReminderCancel([long]$Hwnd, [string]$ClassName, $Button) {
    if ($ClassName -ne '#32770' -or [string]$Button.AutomationId -ne 'CommandButton_2') { return '' }
    Initialize-SaveReminderNative
    if ([AmSaveReminderNative]::ClickButton($Hwnd, 2)) { return 'TDM_CLICK_BUTTON' }
    return ''
}

# Looks for the save reminder of the given test Revit process(es) and answers
# it with Cancel. See the header for the fake parameters.
function Resolve-SaveReminderPrompt {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][int[]]$RevitPid,
        [object[]]$Windows,
        [scriptblock]$ReadButtons,
        [scriptblock]$PressButton,
        [scriptblock]$IsOpen
    )
    $res = [pscustomobject]@{
        Status = 'None'; Title = ''; Hwnd = [long]0; Pid = [int]0; ButtonText = ''; Method = ''; Message = ''
    }
    $pids = @($RevitPid | Where-Object { $_ -gt 0 })
    if ($pids.Count -eq 0) { return $res }
    $fake = $PSBoundParameters.ContainsKey('Windows')
    if (-not $fake) {
        Initialize-AddinPromptNative
        $uintPids = [uint32[]]@($pids | ForEach-Object { [uint32]$_ })
        # includeHidden: only the reminder title passes the filter below, so no other hidden window is looked at.
        $Windows = @([AmAddinPromptNative]::TopLevel($uintPids, $true))
    }
    $w = Select-SaveReminderWindow @($Windows) $pids
    if ($null -eq $w) { return $res }
    $res.Title = [string]$w.Title; $res.Hwnd = [long]$w.Hwnd; $res.Pid = [int]$w.Pid

    if (-not $fake -and -not $w.Visible -and $w.ClassName -eq '#32770') {
        [AmAddinPromptNative]::ShowNoActivate($w.Hwnd)
        Start-Sleep -Milliseconds 300
    }
    if ($ReadButtons) { $dlg = & $ReadButtons $w.Hwnd } else { $dlg = Read-SaveReminderButtons $w.Hwnd }
    if (-not $dlg.Ok) {
        $res.Status = 'Unconfirmed'
        $res.Message = "A '$($res.Title)' window of pid $($res.Pid) was found, but it was not answered (UI Automation failed: $($dlg.Error))."
        return $res
    }
    $button = Select-ReminderCancelButton @($dlg.Buttons)
    if ($null -eq $button) {
        $res.Status = 'Unconfirmed'
        $seen = (@($dlg.Buttons) | ForEach-Object { ([string]$_.Text -split "`r?`n")[0].Trim() }) -join '; '
        $res.Message = "A '$($res.Title)' window of pid $($res.Pid) was found, but it was not answered (the buttons differ from the known four: $seen)."
        return $res
    }
    $res.ButtonText = ([string]$button.Text -split "`r?`n")[0].Trim()
    if ($PressButton) { $method = [string](& $PressButton $w.Hwnd $button) }
    else { $method = Invoke-ReminderCancel $w.Hwnd ([string]$w.ClassName) $button }
    if (-not $method) {
        $res.Status = 'Unconfirmed'
        $res.Message = "A '$($res.Title)' window of pid $($res.Pid) was found, but the matched button could not be pressed. Nothing else was pressed."
        return $res
    }
    $res.Method = $method
    $open = $true
    for ($i = 0; $i -lt 20; $i++) {
        if ($IsOpen) { $open = [bool](& $IsOpen $w.Hwnd) }
        elseif ($fake) { $open = $false }
        else { $open = [AmAddinPromptNative]::IsOpen($w.Hwnd) }
        if (-not $open) { break }
        if (-not $fake) { Start-Sleep -Milliseconds 150 }
    }
    if ($open) {
        $res.Status = 'NotAnswered'
        $res.Message = "Cancel was pressed ($method), but the window is still open."
        return $res
    }
    $res.Status = 'Answered'
    $res.Message = "Save reminder answered with Cancel, nothing saved ($method) in the test Revit (pid $($res.Pid))."
    return $res
}

# One poll for one test Revit. Returns the events (write
# @(Update-SaveReminderPrompt ...); the caller prints them):
#   Kind Answered : the reminder was answered (Method, Pid).
#   Kind Warn     : a reminder could not be answered (printed once per window).
# $Warned is a hashtable the caller keeps between polls.
function Update-SaveReminderPrompt {
    param(
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][int[]]$TestPids,
        [hashtable]$Warned = @{},
        [object[]]$Windows,
        [scriptblock]$ReadButtons,
        [scriptblock]$PressButton,
        [scriptblock]$IsOpen
    )
    $events = New-Object System.Collections.Generic.List[object]
    try {
        $args2 = @{ RevitPid = $TestPids }
        foreach ($k in 'Windows', 'ReadButtons', 'PressButton', 'IsOpen') {
            if ($PSBoundParameters.ContainsKey($k)) { $args2[$k] = $PSBoundParameters[$k] }
        }
        $r = Resolve-SaveReminderPrompt @args2
        if ($r.Status -eq 'Answered') {
            $events.Add([pscustomobject]@{ Kind = 'Answered'; Method = $r.Method; Pid = $r.Pid; Message = $r.Message })
        } elseif ($r.Status -ne 'None') {
            $key = [string]$r.Hwnd
            if (-not $Warned.ContainsKey($key)) {
                $Warned[$key] = $true
                $events.Add([pscustomobject]@{ Kind = 'Warn'; Method = ''; Pid = $r.Pid; Message = $r.Message })
            }
        }
    } catch {
        if (-not $Warned.ContainsKey('error')) {
            $Warned['error'] = $true
            $events.Add([pscustomobject]@{ Kind = 'Warn'; Method = ''; Pid = 0; Message = "The save reminder check failed: $($_.Exception.Message). Nothing was pressed." })
        }
    }
    return $events.ToArray()
}
