# Tests for scripts/lib/revit-policy-watch.ps1 with a stub helper. No Revit and no pyRevit.
$script:Fail = 0; $script:Asserts = 0
function Check([bool]$Ok, [string]$Name) {
    $script:Asserts++
    if ($Ok) { Write-Host "PASS $Name" } else { $script:Fail++; Write-Host "FAIL $Name" }
}
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$watch = Join-Path (Join-Path $root 'lib') 'revit-policy-watch.ps1'
. $watch -MarkerFile x -Token x -Helper x

$now = [datetime]::UtcNow
function New-Marker([string]$Token, [int]$Minutes) {
    return (@{ token = $Token; expires_utc = $now.AddMinutes($Minutes).ToString('yyyyMMddHHmmss'); old_policy = 'ask' } | ConvertTo-Json)
}
Check ((Get-WatchStep (New-Marker 'a' 5) 'a' $now) -eq 'wait') 'before the time: wait'
Check ((Get-WatchStep (New-Marker 'a' -1) 'a' $now) -eq 'restore') 'after the time: restore'
Check ((Get-WatchStep (New-Marker 'b' -1) 'a' $now) -eq 'end') 'a marker of a later run: end, no restore'
Check ((Get-WatchStep '{"old_policy":"ask"}' 'a' $now) -eq 'end') 'a marker of an older helper: end, no restore'
Check ((Get-WatchStep '{"tok' 'a' $now) -eq 'wait') 'a half-written marker: wait'

$dir = Join-Path ([IO.Path]::GetTempPath()) ('am-watch-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
try {
    $marker = Join-Path $dir 'marker.json'
    $called = Join-Path $dir 'called.txt'
    $stub = Join-Path $dir 'helper.ps1'
    Set-Content -LiteralPath $stub -Encoding ASCII -Value @(
        'param([switch]$Restore, [string]$PyRevit)'
        "Set-Content -LiteralPath '$called' -Value `"`$Restore `$PyRevit`""
        "Remove-Item -LiteralPath '$marker'"
        'exit 0')
    $exe = (Get-Process -Id $PID).Path
    function Invoke-Watch([string]$Token) {
        & $exe -NoProfile -ExecutionPolicy Bypass -File $watch -MarkerFile $marker -Token $Token -Helper $stub -PyRevit 'p.exe' -PollSec 1 | Out-Null
        return $LASTEXITCODE
    }
    Set-Content -LiteralPath $marker -Value (New-Marker 'a' -1) -Encoding ASCII
    $code = Invoke-Watch 'b'
    Check ($code -eq 0 -and -not (Test-Path -LiteralPath $called) -and (Test-Path -LiteralPath $marker)) 'process: another token changes nothing'
    $code = Invoke-Watch 'a'
    $said = $(if (Test-Path -LiteralPath $called) { (Get-Content -LiteralPath $called -Raw).Trim() } else { '' })
    Check ($code -eq 0 -and $said -eq 'True p.exe' -and -not (Test-Path -LiteralPath $marker)) 'process: an old marker runs -Restore'
    Remove-Item -LiteralPath $called -ErrorAction SilentlyContinue
    $code = Invoke-Watch 'a'
    Check ($code -eq 0 -and -not (Test-Path -LiteralPath $called)) 'process: no marker, nothing to do'
} finally {
    Remove-Item -LiteralPath $dir -Recurse -Force
}

# Wiring in revit-auto-test.ps1: the watch starts before the policy changes.
$src = [IO.File]::ReadAllText((Join-Path $root 'revit-auto-test.ps1'))
$main = $src.Substring($src.IndexOf('# ---- Main: marker, auto, runs'))
$a = $main.IndexOf('Start-PolicyWatch $markerObj'); $b = $main.IndexOf("Set-Policy 'auto'")
Check ($a -gt 0 -and $b -gt $a) 'wiring: the watch starts before the policy is auto'
Check ($main -match 'Write-PolicyMarker \$markerObj \$HoldMinutes') 'wiring: a hold has a time limit'

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0 -or $script:Fail -gt 0) { exit 1 }
exit 0
