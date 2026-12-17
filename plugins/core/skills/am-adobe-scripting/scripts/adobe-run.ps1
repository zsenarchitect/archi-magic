<#
.SYNOPSIS
  Run read-only probes or ExtendScript (.jsx) files in Adobe Illustrator or Adobe Photoshop on Windows,
  through COM, with a watchdog. Windows PowerShell 5.1. ASCII only.

.DESCRIPTION
  The COM work runs in a child powershell.exe process. The parent waits for -TimeoutSec seconds. If the
  child is still running then (for example a dialog in the Adobe app blocks the COM call), the parent
  ends ONLY the child process. It never ends the Adobe app and never clicks a dialog.

  The parent prints one JSON line (the envelope):
    app, alreadyRunning, running, startedByHelper, mode, ok, timedOut, elapsedSec,
    version, documents, activeDocName (Probe), result or resultText (Jsx), error.
  Exit codes: 0 ok, 1 error, 2 timeout, 3 app is not running and -Start was not given.

  A COM connection starts the app when it is not running. So the helper checks the process first. It
  starts the app only with -Start. Ask the user before you use -Start.

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File adobe-run.ps1 -App Illustrator -Probe
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File adobe-run.ps1 -App Photoshop -Jsx jsx\ps-inventory.jsx
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File adobe-run.ps1 -App Photoshop -Jsx jsx\ps-convert-folder.jsx -Arg "C:\in|C:\out|2000|85"

  -Arg: in a session, pass an array (-Arg 'a','b'). With powershell.exe -File, pass one string and
  separate the values with the pipe character (|), which no file name can contain.
#>
[CmdletBinding()]
param(
    [ValidateSet('Illustrator', 'Photoshop')][string]$App,
    [switch]$Probe,
    [switch]$IncludeDocName,
    [string]$Jsx,
    [string[]]$Arg = @(),
    [int]$TimeoutSec = 120,
    [switch]$Start,
    [switch]$QuitIfStarted,
    # Internal: the child process uses these.
    [switch]$Worker,
    [string]$Mode,
    [string]$PayloadFile,
    [string]$ResultFile
)

Set-StrictMode -Version Latest

# Shared watched-process runner (a checked copy of scripts/lib/am-run-watched.ps1).
. (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')

$script:AppInfo = @{
    Illustrator = @{ ProgId = 'Illustrator.Application'; Process = 'Illustrator' }
    Photoshop   = @{ ProgId = 'Photoshop.Application';   Process = 'Photoshop' }
}

# ---------------------------------------------------------------- pure functions

function ConvertTo-JsxLiteral {
    # A PowerShell string -> a JavaScript string literal in double quotes. The output is ASCII only:
    # every character above 126 and every control character becomes \uXXXX.
    param([AllowNull()]$Text)
    if ($null -eq $Text) { return 'null' }
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('"')
    foreach ($ch in $Text.ToCharArray()) {
        $code = [int]$ch
        if ($ch -eq [char]'\') { [void]$sb.Append('\\') }
        elseif ($ch -eq [char]'"') { [void]$sb.Append('\"') }
        elseif ($code -eq 10) { [void]$sb.Append('\n') }
        elseif ($code -eq 13) { [void]$sb.Append('\r') }
        elseif ($code -eq 9) { [void]$sb.Append('\t') }
        elseif ($code -lt 32 -or $code -gt 126) { [void]$sb.Append(('\u{0:x4}' -f $code)) }
        else { [void]$sb.Append($ch) }
    }
    [void]$sb.Append('"')
    return $sb.ToString()
}

function Expand-AdobeArgs {
    # Split any element on the pipe character. Drop nothing else.
    param([string[]]$Values)
    $out = New-Object System.Collections.Generic.List[string]
    foreach ($v in @($Values)) {
        if ($null -eq $v) { continue }
        foreach ($p in $v.Split('|')) { $out.Add($p) }
    }
    return , $out.ToArray()
}

function ConvertTo-JsxArgsLine {
    # var ARGS = ["a","b"];
    param([string[]]$Values)
    $parts = @()
    foreach ($v in @($Values)) { $parts += (ConvertTo-JsxLiteral $v) }
    return ('var ARGS = [' + ($parts -join ',') + '];')
}

function New-JsxPayload {
    # lib text + ARGS line + the body of the user script, wrapped so an error returns JSON.
    # The script body is a function body: it ends with "return <string>;".
    param([string]$Body, [string[]]$Values, [string]$Lib)
    $argsLine = ConvertTo-JsxArgsLine -Values $Values
    return ($Lib + "`n" + $argsLine + "`n" +
        'var __out = (function () { try {' + "`n" + $Body + "`n" +
        '} catch (e) { return __errJson(e); } })();' + "`n" + '__out;' + "`n")
}

function ConvertFrom-AdobeResult {
    # The text that a script returned -> @{ Ok; Data; Text; Error }.
    # A JSON object with an "error" key is a failure. Text that is not JSON stays as text.
    param([AllowNull()][string]$Text)
    $r = @{ Ok = $true; Data = $null; Text = $Text; Error = $null }
    if ($null -eq $Text -or $Text.Trim().Length -eq 0) { $r.Ok = $false; $r.Error = 'empty result'; return $r }
    $t = $Text.Trim()
    if ($t.StartsWith('{') -or $t.StartsWith('[')) {
        if ($t.Length -gt 1500000) { return $r }  # ConvertFrom-Json stops near 2 MB in 5.1: keep the text
        try { $r.Data = $t | ConvertFrom-Json } catch { $r.Ok = $false; $r.Error = 'result is not valid JSON'; return $r }
        if ($null -ne $r.Data -and $r.Data -isnot [System.Array] -and $r.Data.PSObject.Properties.Name -contains 'error') {
            $r.Ok = $false; $r.Error = [string]$r.Data.error
        }
    }
    return $r
}

function Test-AdobeRunning {
    param([string]$ProcessName)
    return (@(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue).Count -gt 0)
}

function Invoke-Watchdog {
    # Start a process, wait up to TimeoutSec, end ONLY that process tree when the time is over.
    # No output is redirected: the child writes its result to a file.
    param([string]$FilePath, [string]$Arguments, [int]$TimeoutSec)
    $r = Invoke-CliWatched -Exe $FilePath -ArgumentString $Arguments -TimeoutSec $TimeoutSec -RedirectOutput $false
    $code = $null
    if (-not $r.TimedOut) { $code = $r.ExitCode }
    return @{ TimedOut = $r.TimedOut; ExitCode = $code; ElapsedSec = $r.ElapsedSec; ChildId = $r.ProcId }
}

function Write-Utf8File {
    param([string]$Path, [string]$Text)
    [IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding $false))
}

# ---------------------------------------------------------------- worker (child process)

function Invoke-AdobeWorker {
    param([string]$AppName, [string]$WorkMode, [string]$PayloadPath, [string]$ResultPath, [bool]$WithDocName)
    $res = @{ ok = $false; error = $null; text = $null; version = $null; documents = $null; activeDocName = $null; quit = $false }
    try {
        $app = New-Object -ComObject $script:AppInfo[$AppName].ProgId
        $res.version = [string]$app.Version
        $res.documents = [int]$app.Documents.Count
        if ($WorkMode -eq 'Probe') {
            if ($WithDocName -and $res.documents -gt 0) { $res.activeDocName = [string]$app.ActiveDocument.Name }
            $res.ok = $true
        } elseif ($WorkMode -eq 'Quit') {
            if ($res.documents -eq 0) { $app.Quit(); $res.quit = $true; $res.ok = $true }
            else { $res.error = 'a document is open; the app was not closed' }
        } else {
            $payload = [IO.File]::ReadAllText($PayloadPath, [System.Text.Encoding]::UTF8)
            $res.text = [string]$app.DoJavaScript($payload)
            $res.ok = $true
        }
    } catch {
        $res.error = $_.Exception.Message
    }
    Write-Utf8File -Path $ResultPath -Text ($res | ConvertTo-Json -Depth 4 -Compress)
}

# ---------------------------------------------------------------- parent

function Invoke-AdobeRun {
    param(
        [string]$AppName, [string]$WorkMode, [string]$JsxPath, [string[]]$JsxArgs,
        [int]$Timeout, [bool]$AllowStart, [bool]$WithDocName, [bool]$QuitAfter, [string]$SelfPath
    )
    $procName = $script:AppInfo[$AppName].Process
    $was = Test-AdobeRunning -ProcessName $procName
    $res0 = [ordered]@{
        app = $AppName; alreadyRunning = $was; running = $was; startedByHelper = $false; mode = $WorkMode
        ok = $false; timedOut = $false; elapsedSec = 0; version = $null; documents = $null
        activeDocName = $null; error = $null
    }
    if (-not $was -and -not $AllowStart) {
        $res0.error = ($AppName + ' is not running. Ask the user. Use -Start only after the user agrees.')
        $res0.ok = ($WorkMode -eq 'Probe')   # a probe that finds the app closed is a valid answer
        $res0.exitCode = $(if ($WorkMode -eq 'Probe') { 0 } else { 3 })
        return $res0
    }
    $temp = Join-Path ([IO.Path]::GetTempPath()) ('am-adobe-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Force $temp | Out-Null
    try {
        $payloadFile = Join-Path $temp 'payload.jsx'
        $resultFile = Join-Path $temp 'result.json'
        if ($WorkMode -eq 'Jsx') {
            $libPath = Join-Path (Split-Path -Parent $SelfPath) 'jsx\lib-json.jsx'
            $lib = [IO.File]::ReadAllText($libPath, [System.Text.Encoding]::UTF8)
            $body = [IO.File]::ReadAllText($JsxPath, [System.Text.Encoding]::UTF8)
            Write-Utf8File -Path $payloadFile -Text (New-JsxPayload -Body $body -Values $JsxArgs -Lib $lib)
        }
        $wa = '-NoProfile -ExecutionPolicy Bypass -File "' + $SelfPath + '" -Worker -App ' + $AppName +
              ' -Mode ' + $WorkMode + ' -PayloadFile "' + $payloadFile + '" -ResultFile "' + $resultFile + '"'
        if ($WithDocName) { $wa += ' -IncludeDocName' }
        $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $w = Invoke-Watchdog -FilePath $psExe -Arguments $wa -TimeoutSec $Timeout
        $res0.elapsedSec = $w.ElapsedSec
        $res0.running = Test-AdobeRunning -ProcessName $procName
        $res0.startedByHelper = ((-not $was) -and $res0.running)
        if ($w.TimedOut) {
            $res0.timedOut = $true
            $res0.error = 'Timeout after ' + $Timeout + ' s. A dialog in the app probably blocks it. Ask the user to look at the app window. Only the helper child process was ended; the app was left open.'
            $res0.exitCode = 2
            return $res0
        }
        if (-not (Test-Path -LiteralPath $resultFile)) {
            $res0.error = 'The child process wrote no result (exit code ' + $w.ExitCode + ').'
            $res0.exitCode = 1
            return $res0
        }
        $r = [IO.File]::ReadAllText($resultFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        $res0.version = $r.version
        $res0.documents = $r.documents
        $res0.activeDocName = $r.activeDocName
        if (-not $r.ok) { $res0.error = [string]$r.error; $res0.exitCode = 1; return $res0 }
        $res0.ok = $true
        if ($WorkMode -eq 'Jsx') {
            $p = ConvertFrom-AdobeResult -Text ([string]$r.text)
            if ($null -ne $p.Data) { $res0.result = $p.Data } else { $res0.resultText = $p.Text }
            if (-not $p.Ok) { $res0.ok = $false; $res0.error = $p.Error }
        }
        $res0.exitCode = $(if ($res0.ok) { 0 } else { 1 })
        # Quit only an app that this run started, and only when no document is open.
        if ($QuitAfter -and $res0.startedByHelper -and $res0.ok) {
            $qf = Join-Path $temp 'quit.json'
            $qa = '-NoProfile -ExecutionPolicy Bypass -File "' + $SelfPath + '" -Worker -App ' + $AppName +
                  ' -Mode Quit -PayloadFile "' + $payloadFile + '" -ResultFile "' + $qf + '"'
            $q = Invoke-Watchdog -FilePath $psExe -Arguments $qa -TimeoutSec 60
            $res0.quitAttempted = $true
            $res0.quitTimedOut = $q.TimedOut
            if (Test-Path -LiteralPath $qf) {
                $qr = [IO.File]::ReadAllText($qf, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
                $res0.quitDone = [bool]$qr.quit
            }
        }
        return $res0
    } finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- entry point
# Skipped when the file is dot-sourced (the tests do that).
if ($MyInvocation.InvocationName -ne '.') {
    $self = $MyInvocation.MyCommand.Path
    if ($Worker) {
        Invoke-AdobeWorker -AppName $App -WorkMode $Mode -PayloadPath $PayloadFile -ResultPath $ResultFile -WithDocName ([bool]$IncludeDocName)
        exit 0
    }
    if (-not $App) { Write-Output '{"ok":false,"error":"-App Illustrator or -App Photoshop is required"}'; exit 1 }
    if (-not $Probe -and -not $Jsx) { Write-Output '{"ok":false,"error":"give -Probe or -Jsx <file>"}'; exit 1 }
    if ($TimeoutSec -lt 5) { $TimeoutSec = 5 }
    $workMode = 'Probe'
    $jsxFull = $null
    if (-not $Probe) {
        $workMode = 'Jsx'
        if (-not (Test-Path -LiteralPath $Jsx)) { Write-Output '{"ok":false,"error":"jsx file not found"}'; exit 1 }
        $jsxFull = (Resolve-Path -LiteralPath $Jsx).Path
    }
    $expanded = Expand-AdobeArgs -Values $Arg
    $out1 = Invoke-AdobeRun -AppName $App -WorkMode $workMode -JsxPath $jsxFull -JsxArgs $expanded `
        -Timeout $TimeoutSec -AllowStart ([bool]$Start) -WithDocName ([bool]$IncludeDocName) -QuitAfter ([bool]$QuitIfStarted) -SelfPath $self
    $code = [int]$out1.exitCode
    $out1.Remove('exitCode')
    Write-Output ($out1 | ConvertTo-Json -Depth 20 -Compress)
    exit $code
}
