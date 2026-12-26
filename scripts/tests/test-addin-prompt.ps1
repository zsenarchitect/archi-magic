<#
.SYNOPSIS
  Tests for scripts\lib\revit-addin-prompt.ps1 (Resolve-AddinSecurityPrompt): the helper that answers
  the Revit add-in security dialog with "Do Not Load" in a TEST Revit that revit-auto-test.ps1 -Start
  started.

  No Revit is needed. A child PowerShell process shows a REAL native task dialog (TaskDialogIndirect)
  with the title "Security - Unsigned Add-In" and the three custom buttons 1001 Always Load,
  1002 Load Once, 1003 Do Not Load. The child exits with the id of the button that was pressed.
  The helper must find the dialog by process id and make the child exit with 1003.

  A. Static and unit checks (always run, no window): the helper never presses 1001 or 1002, sends no
     keystroke, uses no foreground window, writes no registry or certificate store; title rule; text
     parser; works under Set-StrictMode -Version 2.
  B. GUI checks (need an interactive desktop, skipped otherwise):
       - Unsigned title -> Answered by TDM_CLICK_BUTTON, child exits 1003 (plain buttons, and the
         command-link look that Revit uses).
       - Signed title -> Answered, child exits 1003.
       - Text names pyRevit -> status PyRevit, nothing pressed, dialog stays open.
       - Other title -> status None, nothing pressed.
       - Dialog of another process id -> status None, nothing pressed.
     The test only ever passes the process id of its own child to the helper. It never touches a
     window of another process.
  The no-window checks (A) also cover the rules for which processes may be answered (renamed copies of cmd.exe
  play Revit.exe), `revit-auto-test.ps1 -Start -WhatIf`, and the text of the script: attach mode (-RevitPid)
  and -Stop never call the helper (attach mode may answer only the save reminder, #590).
  C runs Update-AddinPromptState (what -Start calls on every poll) against
  a real child dialog.

  In CI (GITHUB_ACTIONS=true) the GUI checks are skipped unless ARCHI_MAGIC_GUI_TESTS=1.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-addin-prompt.ps1
  Exit 0 = all cases pass (or were skipped for lack of a desktop).
#>
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Lib = Join-Path $Repo 'scripts\lib\revit-addin-prompt.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ('am-addin-prompt-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0
$script:Asserts = 0
$script:Children = New-Object System.Collections.Generic.List[object]

function Assert-True([string]$name, $ok, $ctx = $null) {
    $script:Asserts++
    if ([bool]$ok) { Write-Host "PASS $name"; return }
    $script:Fail++
    $d = ''
    if ($ctx -is [string]) { $d = $ctx } elseif ($null -ne $ctx) { $d = ($ctx | ConvertTo-Json -Depth 4) }
    Write-Host "FAIL $name`n$d"
}

# Library text without comments: no block comment, no PowerShell comment line, no C# // comment.
function Get-CodeText([string]$text) {
    $t = [regex]::Replace($text, '(?s)<#.*?#>', '')
    $lines = @()
    foreach ($l in ($t -split "`r?`n")) {
        if ($l -match '^\s*#') { continue }
        $lines += ($l -replace '\s//.*$', '')
    }
    return ($lines -join "`n")
}

New-Item -ItemType Directory -Force -Path $Root | Out-Null
try {
    # ======================================================== A. static and unit checks
    $libText = [IO.File]::ReadAllText($Lib)
    $code = Get-CodeText $libText
    Assert-True 'A: the helper file is ASCII only' ($libText -notmatch '[^\x00-\x7F]')
    Assert-True 'A: the helper never names button 1001 (Always Load) or 1002 (Load Once)' ($code -notmatch '\b100[12]\b')
    Assert-True 'A: the only button id in code is 1003, and TDM_CLICK_BUTTON is 0x466' (($code -match '\b1003\b') -and ($code -match '0x466'))
    Assert-True 'A: ClickDoNotLoad takes only the window handle (no button id argument)' ($code -match 'ClickDoNotLoad\(long hwnd\)')
    foreach ($bad in 'SendKeys', 'keybd_event', 'SendInput', 'mouse_event', 'SetForegroundWindow', 'GetForegroundWindow', 'PostMessage', 'AppActivate', 'SetCursorPos') {
        Assert-True "A: the helper does not use $bad" ($code -notmatch [regex]::Escape($bad))
    }
    foreach ($bad in 'Registry', 'CodeSigning', 'TrustedPublisher', 'X509Store', 'Set-ItemProperty', 'New-ItemProperty', 'Remove-Item', 'Out-File', 'Set-Content', 'Add-Content', 'Stop-Process') {
        Assert-True "A: the helper does not use $bad (no registry, certificate or file write)" ($code -notmatch [regex]::Escape($bad))
    }
    Assert-True 'A: the helper sends window messages only with SendMessageTimeout and only to the one dialog' (([regex]::Matches($code, 'SendMessage\w*')).Count -ge 1 -and (@([regex]::Matches($code, 'SendMessage\w*') | ForEach-Object { $_.Value } | Sort-Object -Unique) -join ',') -eq 'SendMessageTimeout')

    . $Lib
    $titleCases = @(
        @('Security - Unsigned Add-In', $true), @('Security - Signed Add-In', $true), @('  Security - Unsigned Add-In  ', $true),
        @('Security - Unsigned Add-Ins', $false), @('Security', $false), @('Autodesk Revit 2026', $false), @('', $false),
        @('Project1 - Security - Unsigned Add-In', $false), @('Security - Unsigned Add-In - extra', $false), @('Security - Trusted Add-In', $false)
    )
    foreach ($c in $titleCases) {
        Assert-True ("A: title rule: '{0}' -> {1}" -f $c[0], $c[1]) ((Test-AddinSecurityTitle $c[0]) -eq $c[1])
    }
    $f = Get-AddinPromptFacts "The publisher of this add-in could not be verified.`nName: Example Add-In`nAssembly: D:\Example\Roaming\Example.dll`nDo you want to load it?"
    Assert-True 'A: facts: name from a "Name:" line, path from the assembly' ($f.Name -eq 'Example Add-In' -and $f.Path -eq 'D:\Example\Roaming\Example.dll') $f
    $f = Get-AddinPromptFacts 'Add-in file: C:\ProgramData\Autodesk\Revit\Addins\2026\Example.addin'
    Assert-True 'A: facts: name from the path when there is no name line' ($f.Name -eq 'Example.addin' -and $f.Path -like '*Example.addin') $f
    $f = Get-AddinPromptFacts 'Nothing useful here.'
    Assert-True 'A: facts: unknown name when the text has none' ($f.Name -eq '(unknown)' -and $f.Path -eq '') $f
    $r = Resolve-AddinSecurityPrompt -RevitPid 0
    Assert-True 'A: pid 0 -> status None, no window is looked at' ($r.Status -eq 'None' -and $r.Hwnd -eq 0) $r
    $r = Resolve-AddinSecurityPrompt -RevitPid $PID
    Assert-True 'A: a process with no matching window (this test) -> status None' ($r.Status -eq 'None') $r

    # ---- A2. Which processes may be answered (Get-TestRevitPids). Renamed copies of cmd.exe play Revit.exe.
    $fakeDir = Join-Path $Root 'Revit 2099'
    New-Item -ItemType Directory -Force -Path $fakeDir | Out-Null
    $fakeRevit = Join-Path $fakeDir 'Revit.exe'
    Copy-Item -LiteralPath (Join-Path $env:SystemRoot 'System32\cmd.exe') -Destination $fakeRevit
    function Start-FakeRevitProcess([string]$CopyName) {
        # "cmd /k rem <name>": stays alive (reads its redirected stdin) and its command line holds the name.
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $fakeRevit
        $psi.Arguments = '/k rem ' + $CopyName
        $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true; $psi.RedirectStandardInput = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        $script:Children.Add($p)
        return $p
    }
    $pBefore = Start-FakeRevitProcess 'test-A.rte'      # was running before the start, same file name: never answered
    $pStarted = Start-FakeRevitProcess 'launcher.rte'   # the process that -Start started
    $pNewA = Start-FakeRevitProcess 'test-A.rte'        # new, opened the test copy: answered
    $pNewB = Start-FakeRevitProcess 'test-B.rte'        # new, opened another file: not answered
    Start-Sleep -Milliseconds 800
    $ids = @(Get-TestRevitPids -StartedPid $pStarted.Id -Before @($pBefore.Id) -CopyName 'test-A.rte' -Extra 0)
    Assert-True 'A2: the process that -Start started is in the list' ($ids -contains $pStarted.Id) $ids
    Assert-True 'A2: a NEW Revit.exe whose command line holds the test copy name is in the list' ($ids -contains $pNewA.Id) $ids
    Assert-True 'A2: a Revit.exe that ran BEFORE the start is not in the list (even with the same file name)' (-not ($ids -contains $pBefore.Id)) $ids
    Assert-True 'A2: a new Revit.exe that opened another file is not in the list' (-not ($ids -contains $pNewB.Id)) $ids
    $realRevits = @(Get-Process -Name Revit -ErrorAction SilentlyContinue | Where-Object { $_.Path -ne $fakeRevit } | ForEach-Object { $_.Id })
    $leak = @($ids | Where-Object { $realRevits -contains $_ })
    Assert-True 'A2: no other Revit process of this computer is in the list' ($leak.Count -eq 0) $leak
    Assert-True 'A2: the list has exactly 2 pids (started + the new Revit with the copy name)' ($ids.Count -eq 2) $ids
    $ids = @(Get-TestRevitPids -StartedPid $pStarted.Id -Before @($pBefore.Id) -CopyName 'test-A.rte' -Extra $pNewB.Id)
    Assert-True 'A2: the pid that the agent host lists does not count when its command line shows another file' (-not ($ids -contains $pNewB.Id)) $ids
    # -NoDocument has no copy name: the new pid that the agent host lists counts (a Revit that ran before never does).
    $ids = @(Get-TestRevitPids -StartedPid $pStarted.Id -Before @($pBefore.Id) -CopyName '' -Extra $pNewB.Id)
    Assert-True 'A2: no copy name (-NoDocument): the new pid that the agent host lists is in the list' ($ids -contains $pNewB.Id) $ids
    $ids = @(Get-TestRevitPids -StartedPid $pStarted.Id -Before @($pBefore.Id) -CopyName '' -Extra $pBefore.Id)
    Assert-True 'A2: no copy name: a pid that ran before the start is never in the list' (-not ($ids -contains $pBefore.Id)) $ids
    $ids = @(Get-TestRevitPids -StartedPid 0 -Before @() -CopyName '' -Extra 0)
    Assert-True 'A2: nothing started, no copy name -> empty list (no Revit is answered)' ($ids.Count -eq 0) $ids
    $st = New-AddinPromptState -StartedPid 123 -PidsBefore @(5, 6) -CopyName 'x.rte'
    Assert-True 'A2: New-AddinPromptState keeps the pids and starts empty' ($st.StartedPid -eq 123 -and $st.PidsBefore.Count -eq 2 -and $st.Skipped.Count -eq 0 -and $st.CopyName -eq 'x.rte') $st
    foreach ($c in $script:Children) { try { if (-not $c.HasExited) { $c.Kill(); [void]$c.WaitForExit(5000) } } catch { } }
    $script:Children.Clear()

    # ---- A3. revit-auto-test.ps1: -Start -WhatIf, and attach mode in the text of the script
    $AutoTest = Join-Path $Repo 'scripts\revit-auto-test.ps1'
    $sd = Join-Path $Root 'whatif'
    New-Item -ItemType Directory -Force -Path $sd | Out-Null
    $stub = Join-Path $sd 'Stub.cmd'
    $stubLines = @('@echo off', 'if "%1"=="agent" goto agent', 'if "%1"=="revits" goto revits', 'echo unexpected stub call %*', 'exit /b 9',
        ':agent', 'echo [] ', 'exit /b 0', ':revits', ('echo ' + $fakeRevit), 'exit /b 0')
    [IO.File]::WriteAllText($stub, (($stubLines -join "`r`n") + "`r`n"), [Text.Encoding]::ASCII)
    $tpl = Join-Path $sd 'Default.rte'
    [IO.File]::WriteAllText($tpl, 'template')
    function Invoke-AutoTest([string[]]$Arguments) {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = 'powershell.exe'
        $psi.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $AutoTest + '" ' + ($Arguments -join ' ')
        $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; $psi.CreateNoWindow = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        $so = $p.StandardOutput.ReadToEndAsync(); $se = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit(120000)) { try { $p.Kill() } catch { } }
        [void]$p.WaitForExit(5000)
        return [pscustomobject]@{ Code = $p.ExitCode; Out = ($so.Result + $se.Result) }
    }
    $startArgs = @('-Start', '-RevitYear', '2099', '-Template', ('"' + $tpl + '"'), '-TestDir', ('"' + (Join-Path $sd 'testdir') + '"'), '-PyRevit', ('"' + $stub + '"'), '-WhatIf')
    $r = Invoke-AutoTest $startArgs
    Assert-True 'A3: -Start -WhatIf: exit 0, the plan says Do Not Load in the test Revit only' ($r.Code -eq 0 -and $r.Out -match 'answered with Do Not Load in the test Revit only') $r.Out
    Assert-True 'A3: -Start -WhatIf: nothing was started or created' ((@(Get-Process -Name Revit -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $fakeRevit }).Count -eq 0) -and -not (Test-Path -LiteralPath (Join-Path $sd 'testdir'))) $r.Out
    $r = Invoke-AutoTest ($startArgs + '-KeepAddinPrompts')
    Assert-True 'A3: -Start -WhatIf -KeepAddinPrompts: the plan says the dialog is not answered' ($r.Code -eq 0 -and $r.Out -match 'not answered \(-KeepAddinPrompts\)') $r.Out
    $r = Invoke-AutoTest ($startArgs + '-Minimized')
    Assert-True 'A3: -Start -WhatIf -Minimized: both plan lines show (window minimized, dialog answered); both features work together' ($r.Code -eq 0 -and $r.Out -match 'Window\s+: minimized \(not hidden\)' -and $r.Out -match 'answered with Do Not Load in the test Revit only') $r.Out
    $r = Invoke-AutoTest (@('-Start', '-RevitYear', '2099', '-NoDocument', '-TestDir', ('"' + (Join-Path $sd 'testdir') + '"'), '-PyRevit', ('"' + $stub + '"'), '-WhatIf'))
    Assert-True 'A3: -Start -NoDocument -WhatIf: exit 0, the plan has no template and no copy, the dialog is still answered' ($r.Code -eq 0 -and $r.Out -match 'Template : none' -and $r.Out -notmatch 'Copy to' -and $r.Out -match 'answered with Do Not Load in the test Revit only') $r.Out
    Assert-True 'A3: -Start -NoDocument -WhatIf: no test folder was created' (-not (Test-Path -LiteralPath (Join-Path $sd 'testdir'))) $r.Out
    $r = Invoke-AutoTest (@('-Start', '-RevitYear', '2099', '-NoDocument', '-Template', ('"' + $tpl + '"'), '-PyRevit', ('"' + $stub + '"'), '-WhatIf'))
    Assert-True 'A3: -NoDocument with -Template stops (exit 1)' ($r.Code -eq 1 -and $r.Out -match 'cannot be used together') $r.Out
    $r = Invoke-AutoTest (@('-Stop', '-RevitPid', '1', '-NoDocument', '-PyRevit', ('"' + $stub + '"')))
    Assert-True 'A3: -NoDocument without -Start stops (exit 1)' ($r.Code -eq 1 -and $r.Out -match 'only for -Start') $r.Out
    $src = [IO.File]::ReadAllText($AutoTest)
    # Only the policy watch process (powershell.exe) may be hidden. Revit never.
    $hidden = @($src -split '\r?\n' | Where-Object { $_ -match 'Hidden\b' -and $_ -match 'Start-Process|\$style' -and $_ -notmatch 'Start-Process -FilePath ''powershell\.exe''' })
    Assert-True 'A3: static: -Start sets the window style (Minimized, never Hidden) and the prompt state in the same start block' ($src -match '\$style = ''Minimized''' -and $src -match '-WindowStyle \$style' -and $hidden.Count -eq 0 -and $src -match 'New-AddinPromptState -StartedPid \$proc\.Id') $null
    # Issue #590: attach mode may answer the save reminder (state-file proof only), but the journal
    # reader still does not skip the security dialog: attach mode never answers that dialog.
    Assert-True 'A3: static: the journal reader of attach mode does not skip the security dialog' (($src -match 'Write-JournalDialogs \$year \$revitStart \$told') -and ($src -notmatch 'Write-JournalDialogs \$year \$revitStart \$told \$true')) $null
    $attachAt = $src.IndexOf('# ---- Argument checks (default mode and -Stop)')
    Assert-True 'A3: static: the Start block ends before the attach-mode code' ($attachAt -gt 0) $attachAt
    if ($attachAt -gt 0) {
        $attach = $src.Substring($attachAt)
        $startPart = $src.Substring(0, $attachAt)
        foreach ($name in 'Update-AddinPrompts', 'Wait-WithPrompts', 'Update-AddinPromptState', 'Resolve-AddinSecurityPrompt', 'New-AddinPromptState') {
            Assert-True "A3: static: attach mode and -Stop never call $name" ($attach -notmatch [regex]::Escape($name)) $name
        }
        Assert-True 'A3: static: both -Start wait loops poll the dialog (Wait-WithPrompts) and -Start has no plain 5 s / 15 s sleep left' (([regex]::Matches($startPart, 'Wait-WithPrompts \d+')).Count -ge 2 -and $startPart -notmatch 'Start-Sleep -Seconds (5|15)\b') $null
        Assert-True 'A3: static: the switch -KeepAddinPrompts exists and the poll returns at once when it is set' ($src -match '\[switch\]\$KeepAddinPrompts' -and $src -match 'if \(\$KeepAddinPrompts -or') $null
    }

    # ======================================================== B. GUI checks with a real native task dialog
    $gui = $true
    if (-not [Environment]::UserInteractive) { $gui = $false }
    if ($env:GITHUB_ACTIONS -eq 'true' -and $env:ARCHI_MAGIC_GUI_TESTS -ne '1') { $gui = $false }
    if (-not $gui) {
        Write-Host 'SKIP B: no interactive desktop (or CI without ARCHI_MAGIC_GUI_TESTS=1). The GUI checks did not run.'
    } else {
        # The child: a real task dialog. It exits with the id of the pressed button.
        $child = Join-Path $Root 'fake-dialog.ps1'
        $childText = @'
$ErrorActionPreference = 'Stop'
# TaskDialogIndirect needs comctl32 version 6. powershell.exe has no such manifest, so make an activation context.
$manifest = Join-Path ([IO.Path]::GetTempPath()) ('am-fake-comctl6-' + [guid]::NewGuid().ToString('N').Substring(0, 8) + '.manifest')
[IO.File]::WriteAllText($manifest, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0"><dependency><dependentAssembly><assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/></dependentAssembly></dependency></assembly>')
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AmFakeTaskDialog {
    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    struct CONFIG {
        public uint cbSize; public IntPtr hwndParent; public IntPtr hInstance; public uint dwFlags; public uint dwCommonButtons;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszWindowTitle;
        public IntPtr hMainIcon;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszMainInstruction;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszContent;
        public uint cButtons; public IntPtr pButtons;
        public int nDefaultButton;
        public uint cRadioButtons; public IntPtr pRadioButtons; public int nDefaultRadioButton;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszVerificationText;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszExpandedInformation;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszExpandedControlText;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszCollapsedControlText;
        public IntPtr hFooterIcon;
        [MarshalAs(UnmanagedType.LPWStr)] public string pszFooter;
        public IntPtr pfCallback; public IntPtr lpCallbackData; public uint cxWidth;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct ACTCTX {
        public int cbSize; public uint dwFlags; public string lpSource; public ushort wProcessorArchitecture; public ushort wLangId;
        public string lpAssemblyDirectory; public string lpResourceName; public string lpApplicationName; public IntPtr hModule;
    }
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr CreateActCtx(ref ACTCTX a);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool ActivateActCtx(IntPtr h, out IntPtr cookie);
    [DllImport("comctl32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void TaskDialogIndirect(ref CONFIG cfg, out int button, out int radio, out bool verification);
    public static int Show(string manifest, string title, string instruction, string content, string[] texts, int[] ids, bool links, IntPtr owner) {
        ACTCTX a = new ACTCTX();
        a.cbSize = Marshal.SizeOf(typeof(ACTCTX)); a.lpSource = manifest;
        IntPtr h = CreateActCtx(ref a);
        IntPtr cookie;
        if (h == new IntPtr(-1) || !ActivateActCtx(h, out cookie)) { throw new Exception("activation context failed: " + Marshal.GetLastWin32Error()); }
        IntPtr buttons = Marshal.AllocHGlobal(texts.Length * 12);
        for (int i = 0; i < texts.Length; i++) {
            Marshal.WriteInt32(buttons, i * 12, ids[i]);
            Marshal.WriteIntPtr(buttons, i * 12 + 4, Marshal.StringToHGlobalUni(texts[i]));
        }
        CONFIG c = new CONFIG();
        c.cbSize = (uint)Marshal.SizeOf(typeof(CONFIG));
        c.dwFlags = links ? 0x10u : 0u;
        c.hwndParent = owner;
        c.pszWindowTitle = title; c.pszMainInstruction = instruction; c.pszContent = content;
        c.cButtons = (uint)texts.Length; c.pButtons = buttons; c.nDefaultButton = 1003;
        int b; int r; bool v;
        TaskDialogIndirect(ref c, out b, out r, out v);
        return b;
    }
}
"@
$title = $env:AM_FAKE_TITLE
$content = $env:AM_FAKE_CONTENT
$links = ($env:AM_FAKE_LINKS -eq '1')
# AM_FAKE_OWNER=min: the dialog is owned by a MINIMIZED top-level window, like the Revit dialog while the test Revit is minimized.
$owner = [IntPtr]::Zero
if ($env:AM_FAKE_OWNER -eq 'min') {
    Add-Type -AssemblyName System.Windows.Forms
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Fake main window'
    $form.WindowState = [System.Windows.Forms.FormWindowState]::Minimized
    $form.Show()
    $owner = $form.Handle
}
$texts = [string[]]@('Always Load', 'Load Once', 'Do Not Load')
if ($links) { $texts = [string[]]@("Always Load`nLoad this add-in every time Revit starts.", "Load Once`nLoad this add-in only this time.", "Do Not Load`nDo not load this add-in.") }
$id = [AmFakeTaskDialog]::Show($manifest, $title, 'The publisher of this add-in could not be verified. What do you want to do?', $content, $texts, [int[]]@(1001, 1002, 1003), $links, $owner)
Remove-Item -LiteralPath $manifest -Force -ErrorAction SilentlyContinue
exit $id
'@
        [IO.File]::WriteAllText($child, $childText, (New-Object Text.UTF8Encoding $false))
        Initialize-AddinPromptNative
        $bodyPlain = "Name: Example Add-In`nAssembly: C:\Example\Vendor A\Example.dll"
        $bodyPyRevit = "Name: pyRevit Loader`nAssembly: C:\Example\pyRevit\PyRevitLoader.dll"

        # Starts the child and waits until its dialog window with the given title is visible. Returns the process.
        function Start-FakeDialog([string]$Title, [string]$Content, [bool]$Links = $false, [bool]$MinimizedOwner = $false) {
            [Environment]::SetEnvironmentVariable('AM_FAKE_TITLE', $Title, 'Process')
            [Environment]::SetEnvironmentVariable('AM_FAKE_CONTENT', $Content, 'Process')
            [Environment]::SetEnvironmentVariable('AM_FAKE_LINKS', $(if ($Links) { '1' } else { '0' }), 'Process')
            [Environment]::SetEnvironmentVariable('AM_FAKE_OWNER', $(if ($MinimizedOwner) { 'min' } else { '' }), 'Process')
            # CreateNoWindow, not "-WindowStyle Hidden": a hidden start would also hide the dialog window.
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = 'powershell.exe'
            $psi.Arguments = '-NoProfile -STA -ExecutionPolicy Bypass -File "' + $child + '"'
            $psi.UseShellExecute = $false
            $psi.CreateNoWindow = $true
            $p = [System.Diagnostics.Process]::Start($psi)
            $script:Children.Add($p)
            $up = $false
            $deadline = (Get-Date).AddSeconds(30)
            while ((Get-Date) -lt $deadline -and -not $up) {
                if ($p.HasExited) { break }
                $w = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq $Title })
                if ($w.Count -gt 0) { $up = $true; Start-Sleep -Milliseconds 400 } else { Start-Sleep -Milliseconds 200 }
            }
            return [pscustomobject]@{ Process = $p; Up = $up }
        }
        function Stop-Fake($p) {
            try { if (-not $p.HasExited) { $p.Kill(); [void]$p.WaitForExit(5000) } } catch { }
        }

        # B1. Unsigned title, plain buttons -> Answered by TDM_CLICK_BUTTON, the child exits 1003.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain
        $p = $fd.Process
        Assert-True 'B1: the fake dialog is up (child still running)' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B1: status Answered, method TDM_CLICK_BUTTON, the add-in name is read from the text' ($r.Status -eq 'Answered' -and $r.Method -eq 'TDM_CLICK_BUTTON' -and $r.AddinName -eq 'Example Add-In') $r
            $closed = $p.WaitForExit(15000)
            Assert-True 'B1: the child exited with button 1003 (Do Not Load), not 1001 or 1002' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
        }
        Stop-Fake $p

        # B2. Same, with command links like the real Revit dialog (button text has a second line).
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain $true
        $p = $fd.Process
        Assert-True 'B2: the fake dialog with command links is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B2: command-link dialog -> status Answered' ($r.Status -eq 'Answered') $r
            $closed = $p.WaitForExit(15000)
            Assert-True 'B2: the child exited with button 1003' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
        }
        Stop-Fake $p

        # B3. Signed title -> Answered.
        $fd = Start-FakeDialog 'Security - Signed Add-In' $bodyPlain
        $p = $fd.Process
        Assert-True 'B3: the fake "Signed" dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B3: "Security - Signed Add-In" -> status Answered' ($r.Status -eq 'Answered') $r
            $closed = $p.WaitForExit(15000)
            Assert-True 'B3: the child exited with button 1003' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
        }
        Stop-Fake $p

        # B4. The text names pyRevit -> nothing pressed, the dialog stays open.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPyRevit
        $p = $fd.Process
        Assert-True 'B4: the fake pyRevit dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B4: pyRevit text -> status PyRevit, no method, message tells the user what to do' ($r.Status -eq 'PyRevit' -and $r.Method -eq '' -and $r.Message -match 'Always Load for pyRevit') $r
            Start-Sleep -Milliseconds 800
            Assert-True 'B4: nothing was pressed: the dialog is still open' (-not $p.HasExited) "child exited with $($p.ExitCode)"
        }
        Stop-Fake $p

        # B5. Another title -> status None, nothing pressed.
        $fd = Start-FakeDialog 'Some Other Dialog' $bodyPlain
        $p = $fd.Process
        Assert-True 'B5: the fake dialog with another title is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B5: another title -> status None' ($r.Status -eq 'None') $r
            Start-Sleep -Milliseconds 800
            Assert-True 'B5: nothing was pressed: the dialog is still open' (-not $p.HasExited) "child exited with $($p.ExitCode)"
        }
        Stop-Fake $p

        # B6. The right dialog, but the helper is given another process id -> status None, nothing pressed.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain
        $p = $fd.Process
        Assert-True 'B6: the fake dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $r = Resolve-AddinSecurityPrompt -RevitPid $PID
            Assert-True 'B6: a dialog of another process id is not touched (status None)' ($r.Status -eq 'None') $r
            Start-Sleep -Milliseconds 800
            Assert-True 'B6: the dialog is still open' (-not $p.HasExited) "child exited with $($p.ExitCode)"
        }
        Stop-Fake $p

        # B7. The dialog is owned by a MINIMIZED main window (the test Revit started with -Minimized). The helper finds
        # the dialog by process id, not by the foreground window, so it is answered in the same way.
        Add-Type -Namespace AmTest -Name WinState -MemberDefinition '[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsIconic(System.IntPtr h); [System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int cmd);'
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain $true $true
        $p = $fd.Process
        Assert-True 'B7: the fake dialog with a minimized owner window is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $p.Refresh()
            Assert-True 'B7: the owner window of the dialog is minimized' ([AmTest.WinState]::IsIconic($p.MainWindowHandle)) "MainWindowHandle=$($p.MainWindowHandle)"
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B7: minimized owner -> status Answered' ($r.Status -eq 'Answered' -and $r.Method -eq 'TDM_CLICK_BUTTON') $r
            $closed = $p.WaitForExit(15000)
            Assert-True 'B7: the child exited with button 1003 (Do Not Load)' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
        }
        Stop-Fake $p


        # B8. The dialog is HIDDEN (Windows hides the pop-up windows of a minimized owner window). The window still
        # exists, and Revit still waits on it. The helper must find it, answer it with 1003, and not take a hidden
        # window for a closed one.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain $true
        $p = $fd.Process
        Assert-True 'B8: the fake dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $dw = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Security - Unsigned Add-In' })
            [void][AmTest.WinState]::ShowWindow([IntPtr]$dw[0].Hwnd, 0)   # SW_HIDE
            Start-Sleep -Milliseconds 300
            $vis = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Security - Unsigned Add-In' }).Count
            $all = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id), $true) | Where-Object { $_.Title -eq 'Security - Unsigned Add-In' })
            Assert-True 'B8: the dialog is hidden now: the visible-only list is empty, the list with hidden windows still holds it' ($vis -eq 0 -and $all.Count -eq 1 -and -not $all[0].Visible) "visible=$vis all=$($all.Count)"
            Assert-True 'B8: a hidden window is not "closed" (IsOpen is true while the window exists)' ([AmAddinPromptNative]::IsOpen($all[0].Hwnd)) $null
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B8: hidden dialog -> status Answered by TDM_CLICK_BUTTON (it is shown again without activation, read, then pressed)' ($r.Status -eq 'Answered' -and $r.Method -eq 'TDM_CLICK_BUTTON') $r
            $closed = $p.WaitForExit(15000)
            Assert-True 'B8: the child exited with button 1003 (Do Not Load), the window is destroyed, not only hidden' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
        }
        Stop-Fake $p

        # B9. A hidden dialog that names pyRevit is never pressed: PyRevit, or Unconfirmed when UI Automation cannot read it. Never Answered.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPyRevit
        $p = $fd.Process
        Assert-True 'B9: the fake pyRevit dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $dw = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Security - Unsigned Add-In' })
            [void][AmTest.WinState]::ShowWindow([IntPtr]$dw[0].Hwnd, 0)   # SW_HIDE
            Start-Sleep -Milliseconds 300
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B9: hidden pyRevit dialog -> status PyRevit (it is shown again and read), nothing pressed; never Answered' ($r.Status -eq 'PyRevit' -and $r.Method -eq '') $r
            $vis9 = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Security - Unsigned Add-In' }).Count
            Assert-True 'B9: the pyRevit dialog is visible again, so the user can see it' ($vis9 -eq 1) "visible=$vis9"
            Start-Sleep -Milliseconds 800
            Assert-True 'B9: nothing was pressed: the dialog still exists' (-not $p.HasExited) "child exited with $($p.ExitCode)"
        }
        Stop-Fake $p

        # B10. A hidden dialog with another title is not touched (the hidden-window rule is only for the two security titles).
        $fd = Start-FakeDialog 'Some Other Dialog' $bodyPlain
        $p = $fd.Process
        Assert-True 'B10: the fake dialog with another title is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $dw = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Some Other Dialog' })
            [void][AmTest.WinState]::ShowWindow([IntPtr]$dw[0].Hwnd, 0)
            Start-Sleep -Milliseconds 300
            $r = Resolve-AddinSecurityPrompt -RevitPid $p.Id
            Assert-True 'B10: hidden dialog with another title -> status None' ($r.Status -eq 'None') $r
            Start-Sleep -Milliseconds 500
            Assert-True 'B10: nothing was pressed' (-not $p.HasExited) "child exited with $($p.ExitCode)"
            $vis10 = @([AmAddinPromptNative]::TopLevel([uint32[]]@([uint32]$p.Id)) | Where-Object { $_.Title -eq 'Some Other Dialog' }).Count
            Assert-True 'B10: the window was not shown again (it stays hidden)' ($vis10 -eq 0) "visible=$vis10"
        }
        Stop-Fake $p

        # ======================================================== C. Update-AddinPromptState: what -Start calls on every poll
        # The state names the process that -Start started. Only that process is answered.
        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPlain $true
        $p = $fd.Process
        Assert-True 'C1: the fake dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $stOther = New-AddinPromptState -StartedPid $PID -PidsBefore @() -CopyName 'test-none.rte'
            $ev = @(Update-AddinPromptState $stOther)
            Start-Sleep -Milliseconds 600
            Assert-True 'C1: a state for ANOTHER started process answers nothing (the dialog of this child is left alone)' ($ev.Count -eq 0 -and -not $p.HasExited) $ev
            $stNone = New-AddinPromptState -StartedPid 0 -PidsBefore @($p.Id) -CopyName ''
            $ev = @(Update-AddinPromptState $stNone)
            Assert-True 'C1: a state with no started process answers nothing' ($ev.Count -eq 0 -and -not $p.HasExited) $ev
            $st = New-AddinPromptState -StartedPid $p.Id -PidsBefore @() -CopyName 'test-x.rte'
            $ev = @(Update-AddinPromptState $st)
            Assert-True 'C1: the started process: one Answered event with the add-in name' ($ev.Count -eq 1 -and $ev[0].Kind -eq 'Answered' -and $ev[0].AddinName -eq 'Example Add-In' -and $ev[0].Method -eq 'TDM_CLICK_BUTTON') $ev
            Assert-True 'C1: the add-in name is kept in the state (for the SkippedAddins summary)' ($st.Skipped.Count -eq 1 -and $st.Skipped[0] -eq 'Example Add-In') $st.Skipped
            $closed = $p.WaitForExit(15000)
            Assert-True 'C1: the child exited with button 1003 (Do Not Load)' ($closed -and $p.ExitCode -eq 1003) "exit code $($p.ExitCode)"
            $ev = @(Update-AddinPromptState $st)
            Assert-True 'C1: the next poll finds no dialog and returns no event' ($ev.Count -eq 0) $ev
        }
        Stop-Fake $p

        $fd = Start-FakeDialog 'Security - Unsigned Add-In' $bodyPyRevit $true
        $p = $fd.Process
        Assert-True 'C2: the fake pyRevit dialog is up' $fd.Up "the dialog window did not appear (child exited: $($p.HasExited))"
        if ($fd.Up) {
            $st = New-AddinPromptState -StartedPid $p.Id -PidsBefore @() -CopyName 'test-x.rte'
            $ev = @(Update-AddinPromptState $st)
            Start-Sleep -Milliseconds 600
            Assert-True 'C2: a pyRevit dialog gives a PyRevit event, nothing is skipped, nothing pressed' ($ev.Count -eq 1 -and $ev[0].Kind -eq 'PyRevit' -and $st.Skipped.Count -eq 0 -and -not $p.HasExited) $ev
        }
        Stop-Fake $p
    }
} finally {
    foreach ($c in $script:Children) { try { if (-not $c.HasExited) { $c.Kill() } } catch { } }
    Remove-Item Env:\AM_FAKE_TITLE, Env:\AM_FAKE_CONTENT, Env:\AM_FAKE_LINKS -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Root
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
