# Tests for scripts/lib/am-run-watched.ps1 (ConvertTo-ArgString, Invoke-CliWatched) and for the
# byte-identical copies in the skills. Stub programs only: no app is started. Windows PowerShell 5.1.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-am-run-watched.ps1
$ErrorActionPreference = 'Stop'
$script:Fail = 0; $script:Checks = 0
function Check([bool]$ok, [string]$what) {
    $script:Checks++
    if ($ok) { Write-Host "  ok   $what" } else { Write-Host "  FAIL $what"; $script:Fail++ }
}
$lib = Join-Path $PSScriptRoot '..\lib\am-run-watched.ps1'
Check (Test-Path -LiteralPath $lib) 'lib file exists'
$bytes = [IO.File]::ReadAllBytes($lib)
Check (-not ($bytes | Where-Object { $_ -gt 127 })) 'lib is ASCII only'
. $lib
Set-StrictMode -Version Latest

Write-Host 'Case: argument quoting'
Check ((ConvertTo-ArgString @('agent', 'run', '--mode=modify')) -eq 'agent run --mode=modify') 'plain arguments stay plain'
Check ((ConvertTo-ArgString @('a b')) -eq '"a b"') 'space: quoted'
Check ((ConvertTo-ArgString @('say "hi"')) -eq '"say \"hi\""') 'inner quotes: escaped'
Check ((ConvertTo-ArgString @('')) -eq '""') 'empty argument: ""'
Check ((ConvertTo-ArgString @('C:\my dir\')) -eq '"C:\my dir\\"') 'trailing backslash doubled inside quotes'
Check ((ConvertTo-ArgString @('C:\dir\file.py')) -eq 'C:\dir\file.py') 'backslashes without space: plain'
Check ((ConvertTo-ArgString @('a\"b c')) -eq '"a\\\"b c"') 'backslash before quote: doubled plus escaped quote'
Check ((ConvertTo-ArgString @()) -eq '') 'no arguments: empty string'
Check ((ConvertTo-ArgString $null) -eq '') 'null: empty string'
Check ((ConvertTo-ArgString @('x', '', 'y z')) -eq 'x "" "y z"') 'mixed list'

$stubDir = Join-Path $env:TEMP ('am-runw-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $stubDir -Force | Out-Null
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
try {
    $fast = Join-Path $stubDir 'fast.cmd'
    Set-Content -LiteralPath $fast -Encoding ASCII -Value @('@echo off', 'echo hello %1', 'echo oops 1>&2', 'exit /b 7')
    $envStub = Join-Path $stubDir 'env.cmd'
    Set-Content -LiteralPath $envStub -Encoding ASCII -Value @('@echo off', 'echo VAR=%AM_RUNW_TEST%', 'echo CWD=%CD%')
    $stdinStub = Join-Path $stubDir 'stdin.ps1'
    Set-Content -LiteralPath $stdinStub -Encoding ASCII -Value '[Console]::Out.Write([Console]::In.ReadToEnd())'
    $slow = Join-Path $stubDir 'slow.cmd'
    Set-Content -LiteralPath $slow -Encoding ASCII -Value @('@echo off', 'ping -n 60 127.0.0.1 >nul')
    $tree = Join-Path $stubDir 'tree.ps1'
    $pidFile = Join-Path $stubDir 'grandchild.pid'
    Set-Content -LiteralPath $tree -Encoding ASCII -Value @(
        '$g = Start-Process -FilePath ping -ArgumentList ''-n'', ''60'', ''127.0.0.1'' -PassThru -WindowStyle Hidden',
        ('Set-Content -LiteralPath ''' + $pidFile + ''' -Value $g.Id'),
        'Start-Sleep -Seconds 60')

    Write-Host 'Case: fast stub with stdout, stderr and exit code'
    $r = Invoke-CliWatched $fast @('world') 20 $null
    Check ($r.ExitCode -eq 7) 'exit code returned'
    Check ($r.Stdout -match 'hello world') 'stdout captured'
    Check ($r.Stderr -match 'oops') 'stderr captured'
    Check ((-not $r.TimedOut) -and (-not $r.StoppedEarly)) 'not timed out, not stopped early'
    Check ($r.ProcId -gt 0) 'ProcId returned'

    Write-Host 'Case: slow stub, timeout ends the stub only'
    $bystander = Start-Process -FilePath $ps -ArgumentList '-NoProfile', '-Command', 'Start-Sleep -Seconds 120' -PassThru -WindowStyle Hidden
    $polls = 0
    $r = Invoke-CliWatched $slow @() 3 { $script:polls++ }
    Check ($r.TimedOut -eq $true) 'timed out'
    Check ($r.ElapsedSec -lt 20) 'returned soon after the timeout'
    Check ($null -eq (Get-Process -Id $r.ProcId -ErrorAction SilentlyContinue)) 'stub process is gone'
    Check ($script:polls -ge 1) 'OnPoll ran'
    Check (-not $bystander.HasExited) 'an unrelated process stays alive'
    Stop-Process -Id $bystander.Id -Force -ErrorAction SilentlyContinue

    Write-Host 'Case: timeout ends the stub and its child'
    $r = Invoke-CliWatched $ps @('-NoProfile', '-File', $tree) 8 $null
    Check ($r.TimedOut -eq $true) 'tree stub timed out'
    $gp = 0
    if (Test-Path -LiteralPath $pidFile) { $gp = [int](Get-Content -LiteralPath $pidFile -Raw).Trim() }
    Check ($gp -gt 0) 'the stub started a child (pid file written)'
    Check (($gp -gt 0) -and ($null -eq (Get-Process -Id $gp -ErrorAction SilentlyContinue))) 'the child of the stub is gone too'

    Write-Host 'Case: OnPoll early stop'
    $r = Invoke-CliWatched $slow @() 30 { $true } -PollMs 200
    Check ($r.StoppedEarly -eq $true) 'StoppedEarly'
    Check ($r.TimedOut -eq $false) 'not timed out'
    Check ($r.ElapsedSec -lt 15) 'returned early'
    Check ($null -ne (Get-Process -Id $r.ProcId -ErrorAction SilentlyContinue)) 'the child was not ended'
    Stop-Process -Id $r.ProcId -Force -ErrorAction SilentlyContinue
    $r = Invoke-CliWatched $slow @() 3 { $false } -PollMs 200
    Check (($r.TimedOut -eq $true) -and ($r.StoppedEarly -eq $false)) 'OnPoll that returns $false does not stop the wait'
    $r = Invoke-CliWatched $slow @() 3 { throw 'boom' } -PollMs 200
    Check ($r.TimedOut -eq $true) 'OnPoll that throws is ignored'

    Write-Host 'Case: StdinText, Environment, WorkingDirectory, ArgumentString'
    $r = Invoke-CliWatched $ps @('-NoProfile', '-File', $stdinStub) 30 $null -StdinText 'line one'
    Check ($r.Stdout -match 'line one') 'StdinText reaches the child'
    $r = Invoke-CliWatched $envStub @() 20 $null -Environment @{ AM_RUNW_TEST = 'seen-by-child' } -WorkingDirectory $stubDir
    Check ($r.Stdout -match 'VAR=seen-by-child') 'Environment reaches the child'
    Check ($r.Stdout -match [regex]::Escape('CWD=' + $stubDir)) 'WorkingDirectory is used'
    Check ($null -eq [Environment]::GetEnvironmentVariable('AM_RUNW_TEST')) 'the parent environment is unchanged'
    $r = Invoke-CliWatched -Exe $fast -ArgumentString 'raw-text' -TimeoutSec 20
    Check ($r.Stdout -match 'hello raw-text') 'ArgumentString is used as given'

    Write-Host 'Case: RedirectOutput off and StdoutFile'
    $r = Invoke-CliWatched -Exe $fast -Arguments @('x') -TimeoutSec 20 -RedirectOutput $false
    Check (($r.ExitCode -eq 7) -and ($r.Stdout -eq '') -and ($r.Stderr -eq '')) 'no redirect: exit code only'
    $log = Join-Path $stubDir 'out.log'
    $r = Invoke-CliWatched -Exe $fast -Arguments @('filed') -TimeoutSec 20 -StdoutFile $log
    Check ((Test-Path -LiteralPath $log) -and ((Get-Content -LiteralPath $log -Raw) -match 'hello filed')) 'StdoutFile holds the stdout'
    $started = 0
    $r = Invoke-CliWatched -Exe $fast -Arguments @('y') -TimeoutSec 20 -OnStart { param($id) $script:started = $id }
    Check ($script:started -eq $r.ProcId) 'OnStart gets the process id'

    Write-Host 'Case: skill copies match the source'
    $root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
    foreach ($c in 'am-adobe-scripting', 'am-autocad-scripting', 'am-sketchup-scripting', 'am-markup-intake') {
        $copy = Join-Path $root "plugins\core\skills\$c\scripts\lib\am-run-watched.ps1"
        Check ((Test-Path -LiteralPath $copy) -and ([Convert]::ToBase64String([IO.File]::ReadAllBytes($copy)) -eq [Convert]::ToBase64String($bytes))) "$c copy is identical"
    }
} finally {
    Remove-Item -LiteralPath $stubDir -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "$($script:Checks) checks, $($script:Fail) failed"
if ($script:Fail -gt 0) { exit 1 }
exit 0
