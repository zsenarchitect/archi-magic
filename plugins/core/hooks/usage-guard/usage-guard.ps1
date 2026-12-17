<#
.SYNOPSIS
  archi-magic usage guard: command line. The model runs it to record a usage
  reading and to read the guard state. It prints short plain text (or one JSON line).

.DESCRIPTION
  Modes (use exactly one):
    -Record         Save a usage reading. Needs at least one of -FiveHour, -Weekly,
                    -Overage, -PlanStatus.
                      -FiveHour <percent>  -FiveHourResetsAt <ISO 8601 time>
                      -Weekly <percent>    -WeeklyResetsAt <ISO 8601 time>
                      -Overage <percent>   -PlanStatus ok|not_applicable|unavailable
                      -Source <tool name>
                    A percent is a number from 0 to 100. Leave out a reset time that the
                    usage tool does not give. A reset time needs its percent.
                    A reset time is an ISO 8601 text or a Unix time in seconds (9 to 11
                    digits). A time with no Z and no offset is UTC.
                    WEEKLY: the caller passes the highest weekly window (all models, or one
                    model) as -Weekly, with the reset time of that window. The core stores
                    what it is given.
                    Line 1 of the result: usage-guard: OK|WRAPUP|NOT_APPLICABLE|UNAVAILABLE
                    five-hour <p>% weekly <p>%   (n/a for a missing percent)
                    On WRAPUP, more lines follow: resume-at, method, the resume text of the
                    adapter, cron (only for the in-session timer), and the RULES.md path for
                    the wrap-up steps. WRAPUP also marks the wrap-up as announced.
    -Status         Print one JSON line: enabled, action, readings, pausedUntil, resumeDue,
                    overageApprovalValid, resumePlan, stateUnreadable. It writes nothing.
                    A reading with no reset time is not current after 5 hours (five-hour
                    window) or 7 days (weekly window): readings shows null for it.
    -ApproveOverage [-Window fiveHour|weekly]
                    Store a paid-extra-usage approval for one current limit window. Without
                    -Window it takes the one window that is over its limit (fiveHour when none
                    or both are over). One approval covers one window, and a new approval
                    replaces the old one. Run it only after the user said yes in chat. It
                    fails when that window has no current reading with a reset time.
    -Enable | -Disable   Turn the guard on or off in the state file.

  Test and tool parameters: -StateFile <path>, -NowUtc <ISO 8601 time>, -Adapter <name>,
  -AdaptersDir <folder>, -TimeZoneId <Windows time zone id>.
  The adapter default comes from CLAUDE_CODE_ENTRYPOINT (a hint only).

  A state file that exists but cannot be read (not JSON, empty, white space only) is never
  overwritten. -Record, -ApproveOverage, -Enable and -Disable print one error line (the state
  file cannot be read, with its path) and exit 1 without a write. -Status still works and sets
  stateUnreadable to true. A missing state file is normal: the first write creates it.

  Exit code: 0, except 1 for a bad argument, an unreadable state file or a state file write
  failure. Every error is one message line. The script never prints a stack trace.
#>

$script:Prefix = 'usage-guard: '
$script:DefaultNotify = 'Tell the user the reset time and the handoff note path. The user resumes the work.'

function Format-CliMessage([string]$Text) {
    # One line of ASCII text.
    $t = ($Text -replace '\s+', ' ').Trim()
    return ($t -replace '[^\x20-\x7E]', '?')
}
function Stop-Cli([string]$Message, [int]$Code) {
    Write-Output ($script:Prefix + 'error: ' + (Format-CliMessage $Message))
    exit $Code
}
function Get-CliPercent([string]$Name, [string]$Text) {
    # A percent from 0 to 100, or null when the text is empty. A bad value stops the script.
    if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
    $clean = $Text.Trim()
    if ($clean.EndsWith('%')) { $clean = $clean.Substring(0, $clean.Length - 1).Trim() }
    $n = ConvertTo-UsageGuardNumber $clean
    if ($null -eq $n -or $n -lt 0 -or $n -gt 100) { Stop-Cli "$Name must be a number from 0 to 100" 1 }
    return $n
}
function Get-CliTime([string]$Name, [string]$Text) {
    # A UTC time, or null when the text is empty. A bad value stops the script.
    if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
    $t = ConvertTo-UsageGuardTime $Text
    if ($null -eq $t) { Stop-Cli "$Name must be a date and time (for example 2026-12-13T14:30:00Z) or Unix seconds" 1 }
    return $t
}
function Get-CliPercentText($Reading) {
    # "88%" or "n/a".
    if ($null -eq $Reading) { return 'n/a' }
    return (Format-UsageGuardPercentText $Reading)
}

# ---- Arguments ----
# The script reads its own arguments (no param block). The PowerShell binder prints
# several lines for a missing value or an unknown name. Here every argument error is one line.
# A name is exact (any case): no short forms. A value option takes the next argument, or
# -Name:value.
$cliSwitches = @('record', 'status', 'approveoverage', 'enable', 'disable')
$cliValues = @('fivehour', 'fivehourresetsat', 'weekly', 'weeklyresetsat', 'overage', 'planstatus', 'source',
    'window', 'statefile', 'nowutc', 'adapter', 'adaptersdir', 'timezoneid')
$cliOpt = @{}
$cliIndex = 0
while ($cliIndex -lt $args.Count) {
    $token = [string]$args[$cliIndex]
    $cliIndex++
    $match = [regex]::Match($token, '^-([A-Za-z]+)(?::(.*))?$')
    if (-not $match.Success) { Stop-Cli ("unexpected argument: " + $token) 1 }
    $name = $match.Groups[1].Value.ToLowerInvariant()
    if ($cliSwitches -contains $name) {
        if ($match.Groups[2].Success) { Stop-Cli ("$token takes no value") 1 }
        $cliOpt[$name] = $true
    }
    elseif ($cliValues -contains $name) {
        if ($match.Groups[2].Success) { $cliOpt[$name] = $match.Groups[2].Value }
        elseif ($cliIndex -lt $args.Count) { $cliOpt[$name] = [string]$args[$cliIndex]; $cliIndex++ }
        else { Stop-Cli ("$token needs a value") 1 }
    }
    else { Stop-Cli ("unknown argument: " + $token) 1 }
}
$Record = [bool]$cliOpt['record']; $Status = [bool]$cliOpt['status']; $ApproveOverage = [bool]$cliOpt['approveoverage']
$Enable = [bool]$cliOpt['enable']; $Disable = [bool]$cliOpt['disable']
$FiveHour = $cliOpt['fivehour']; $FiveHourResetsAt = $cliOpt['fivehourresetsat']
$Weekly = $cliOpt['weekly']; $WeeklyResetsAt = $cliOpt['weeklyresetsat']
$Overage = $cliOpt['overage']; $PlanStatus = $cliOpt['planstatus']; $Source = $cliOpt['source']
$Window = 'fiveHour'; if ($cliOpt.ContainsKey('window')) { $Window = $cliOpt['window'] }
$StateFile = $cliOpt['statefile']; $NowUtc = $cliOpt['nowutc']; $Adapter = $cliOpt['adapter']
$AdaptersDir = $cliOpt['adaptersdir']; $TimeZoneId = $cliOpt['timezoneid']

try {
    $ErrorActionPreference = 'Stop'
    . (Join-Path $PSScriptRoot 'usage-guard-core.ps1')

    $modeCount = 0
    foreach ($flag in @([bool]$Record, [bool]$Status, [bool]$ApproveOverage, [bool]$Enable, [bool]$Disable)) { if ($flag) { $modeCount++ } }
    if ($modeCount -ne 1) { Stop-Cli 'use exactly one of -Record, -Status, -ApproveOverage, -Enable, -Disable' 1 }

    $now = [datetime]::UtcNow
    if (-not [string]::IsNullOrWhiteSpace($NowUtc)) { $now = Get-CliTime '-NowUtc' $NowUtc }
    $nowText = Format-UsageGuardTime $now

    $zone = $null
    if (-not [string]::IsNullOrWhiteSpace($TimeZoneId)) {
        try { $zone = [TimeZoneInfo]::FindSystemTimeZoneById($TimeZoneId.Trim()) } catch { Stop-Cli "unknown time zone: $TimeZoneId" 1 }
    }

    $statePath = Get-UsageGuardStatePath $StateFile
    $writes = $Record -or $ApproveOverage -or $Enable -or $Disable
    if ($writes -and -not $statePath) { Stop-Cli 'no state file path (LOCALAPPDATA is not set)' 1 }
    $rulesPath = Join-Path $PSScriptRoot 'RULES.md'

    # Adapter: only -Record and -Status use it. A name given with -Adapter must load.
    # Without -Adapter, a load failure gives an empty adapter (resume method notify).
    $adapterObj = @{}
    if ($Record -or $Status) {
        if (-not $AdaptersDir) { $AdaptersDir = Join-Path $PSScriptRoot 'adapters' }
        $given = -not [string]::IsNullOrWhiteSpace($Adapter)
        $adapterName = $Adapter
        if (-not $given) { $adapterName = Select-UsageGuardAdapterName $env:CLAUDE_CODE_ENTRYPOINT $AdaptersDir }
        try { $adapterObj = Import-UsageGuardAdapter $adapterName $AdaptersDir }
        catch {
            if ($given) { Stop-Cli "cannot load adapter '$adapterName'" 1 }
            $adapterObj = @{}
        }
    }

    function Stop-CliUnreadable {
        Stop-Cli "the state file cannot be read ($statePath). Fix it or delete it, then try again." 1
    }
    function Read-CliStateForWrite {
        # The state for a mode that writes. An unreadable file stops the script: no write.
        $s = Read-UsageGuardState $statePath
        if ($s.Unreadable) { Stop-CliUnreadable }
        return $s
    }
    function Save-CliState($State) {
        $wrote = $false
        try { $wrote = Save-UsageGuardState $statePath $State }
        catch { Stop-Cli ('cannot write the state file: ' + $_.Exception.Message) 1 }
        if (-not $wrote) { Stop-CliUnreadable }
    }

    # ---- -Record ----
    if ($Record) {
        $pctFive = Get-CliPercent '-FiveHour' $FiveHour
        $pctWeekly = Get-CliPercent '-Weekly' $Weekly
        $pctOverage = Get-CliPercent '-Overage' $Overage
        $fiveHourResets = Get-CliTime '-FiveHourResetsAt' $FiveHourResetsAt
        $weeklyResets = Get-CliTime '-WeeklyResetsAt' $WeeklyResetsAt
        $planName = $null
        if (-not [string]::IsNullOrWhiteSpace($PlanStatus)) {
            $planName = $PlanStatus.Trim().ToLowerInvariant()
            if (@('ok', 'not_applicable', 'unavailable') -notcontains $planName) { Stop-Cli '-PlanStatus must be ok, not_applicable or unavailable' 1 }
        }
        if ($null -ne $fiveHourResets -and $null -eq $pctFive) { Stop-Cli '-FiveHourResetsAt needs -FiveHour' 1 }
        if ($null -ne $weeklyResets -and $null -eq $pctWeekly) { Stop-Cli '-WeeklyResetsAt needs -Weekly' 1 }
        if ($null -eq $pctFive -and $null -eq $pctWeekly -and $null -eq $pctOverage -and $null -eq $planName) {
            Stop-Cli '-Record needs at least one of -FiveHour, -Weekly, -Overage, -PlanStatus' 1
        }

        $reading = @{}
        if ($null -ne $pctFive) { $reading['FiveHour'] = $pctFive }
        if ($null -ne $fiveHourResets) { $reading['FiveHourResetsAt'] = $fiveHourResets }
        if ($null -ne $pctWeekly) { $reading['Weekly'] = $pctWeekly }
        if ($null -ne $weeklyResets) { $reading['WeeklyResetsAt'] = $weeklyResets }
        if ($null -ne $pctOverage) { $reading['Overage'] = $pctOverage }
        if ($null -ne $planName) { $reading['PlanStatus'] = $planName }
        if (-not [string]::IsNullOrWhiteSpace($Source)) { $reading['Source'] = $Source.Trim() }

        $new = Update-UsageGuardState (Read-CliStateForWrite) $reading $now
        $paused = ($null -ne (ConvertTo-UsageGuardTime $new.pausedUntil)) -or ($new.resumeUnknown -eq $true)
        $word = 'OK'
        if ($planName -eq 'not_applicable') { $word = 'NOT_APPLICABLE' }
        elseif ($planName -eq 'unavailable') { $word = 'UNAVAILABLE' }
        elseif ($paused) { $word = 'WRAPUP' }
        if ($word -eq 'WRAPUP') { $new.wrapupAnnouncedAt = $nowText }
        Save-CliState $new

        $five = 'n/a'; $week = 'n/a'
        if ($word -eq 'OK' -or $word -eq 'WRAPUP') {
            $five = Get-CliPercentText (Get-EffectiveReading $new.readings.fiveHour $now 'fiveHour')
            $week = Get-CliPercentText (Get-EffectiveReading $new.readings.weekly $now 'weekly')
        }
        Write-Output ($script:Prefix + "$word five-hour $five weekly $week")
        if ($word -eq 'WRAPUP') {
            $plan = Get-ResumePlan $new $now $adapterObj $zone
            $resumeAt = 'unknown'
            if ($plan.FireAtLocalIso) { $resumeAt = $plan.FireAtLocalIso }
            $text = ''
            if ($plan.Method -eq 'in-session-timer') { $text = [string](Get-UsageGuardProp $adapterObj 'ResumeInSession') }
            elseif ($plan.Method -eq 'scheduled-task') { $text = [string](Get-UsageGuardProp $adapterObj 'ResumeScheduled') }
            else { $text = [string](Get-UsageGuardProp $adapterObj 'ResumeNotify') }
            if ([string]::IsNullOrWhiteSpace($text)) { $text = $script:DefaultNotify }
            Write-Output "resume-at $resumeAt"
            Write-Output "method $($plan.Method)"
            Write-Output (Format-CliMessage $text)
            if ($plan.Method -eq 'in-session-timer') { Write-Output "cron $($plan.Cron)" }
            Write-Output ("Follow the wrap-up steps in " + $rulesPath)
        }
        exit 0
    }

    # ---- -Status ----
    if ($Status) {
        $state = Read-UsageGuardState $statePath
        $cfg = Get-UsageGuardConfig $state
        $decision = Get-UsageGuardDecision $state $now $adapterObj 'UserPromptSubmit' ''
        $plan = Get-ResumePlan $state $now $adapterObj $zone
        $planText = ''
        if ($plan.Method -eq 'in-session-timer') { $planText = [string](Get-UsageGuardProp $adapterObj 'ResumeInSession') }
        elseif ($plan.Method -eq 'scheduled-task') { $planText = [string](Get-UsageGuardProp $adapterObj 'ResumeScheduled') }
        $result = [ordered]@{
            enabled              = [bool]$cfg['Enabled']
            action               = $decision.Action
            readings             = [ordered]@{
                fiveHour = (Get-EffectiveReading $state.readings.fiveHour $now 'fiveHour')
                weekly   = (Get-EffectiveReading $state.readings.weekly $now 'weekly')
            }
            pausedUntil          = $state.pausedUntil
            resumeDue            = [bool](Test-UsageResumeDue $state $now)
            overageApprovalValid = [bool](Test-OverageApprovalValid $state $now)
            resumePlan           = [ordered]@{
                method         = $plan.Method
                fireAtUtc      = (Format-UsageGuardTime $plan.FireAtUtc)
                fireAtLocalIso = $plan.FireAtLocalIso
                cron           = $plan.Cron
            }
            stateUnreadable      = [bool]$state.Unreadable
        }
        Write-Output (Format-CliMessage ($result | ConvertTo-Json -Compress -Depth 6))
        exit 0
    }

    # ---- -ApproveOverage ----
    if ($ApproveOverage) {
        $win = $Window.Trim()
        $state = Read-CliStateForWrite
        if (-not $cliOpt.ContainsKey('window')) {
            # No window named: approve the one window that is over its limit.
            $overNow = @(Get-UsageOverWindows $state $now)
            if ($overNow.Count -eq 1) { $win = [string]$overNow[0] }
        }
        if ($win -ieq 'fiveHour') { $win = 'fiveHour' }
        elseif ($win -ieq 'weekly') { $win = 'weekly' }
        else { Stop-Cli '-Window must be fiveHour or weekly' 1 }
        $reading = Get-EffectiveReading (Get-UsageGuardProp $state.readings $win) $now $win
        if ($null -eq $reading) { Stop-Cli "no current reading for the $win window. Record usage first." 1 }
        $resets = ConvertTo-UsageGuardTime (Get-UsageGuardProp $reading 'resetsAt')
        if ($null -eq $resets) { Stop-Cli "the $win reading has no reset time. Record it again with its reset time." 1 }
        $resetsText = Format-UsageGuardTime $resets
        $state.overageApproval = [pscustomobject][ordered]@{ window = $win; windowResetsAt = $resetsText; approvedAt = $nowText }
        $lastCheck = $state.lastCheck
        $new = Update-UsageGuardState $state @{} $now
        $new.lastCheck = $lastCheck
        Save-CliState $new
        Write-Output "overage approved for window $resetsText"
        exit 0
    }

    # ---- -Enable / -Disable ----
    $state = ConvertTo-UsageGuardState (Read-CliStateForWrite)
    $state.enabled = [bool]$Enable
    Save-CliState $state
    if ($Enable) { Write-Output ($script:Prefix + 'enabled') } else { Write-Output ($script:Prefix + 'disabled') }
    exit 0
}
catch {
    Write-Output ($script:Prefix + 'error: ' + (Format-CliMessage $_.Exception.Message))
    exit 0
}
