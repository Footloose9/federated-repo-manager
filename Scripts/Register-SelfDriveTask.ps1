#Requires -Version 5.1
<#
.SYNOPSIS
    Register the Fabrica Ultima autonomous self-drive scheduled task.
.DESCRIPTION
    Version-controlled replacement for the ad-hoc R225 registration helper.
    Defaults to S4U (run whether the owner is logged on or not) with
    restart-on-failure and the existing 15-minute cadence. Use -CheckOnly to
    validate the plan without elevation or side effects. Registration itself
    requires an elevated PowerShell session.
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'BlueprintGenesis-M001-SelfDrive-Autonomous',
    [string]$PythonW = 'C:\Python312\pythonw.exe',
    [string]$RepoRoot = '',
    [string]$RootBrain = 'C:/Users/iamhu/Documents/ChatGPT/Root Brain',
    [ValidateSet('S4U', 'Interactive')]
    [string]$LogonType = 'S4U',
    [switch]$CheckOnly,
    [string]$XmlOut = ''
)

$ErrorActionPreference = 'Stop'

if (-not $RepoRoot) { $RepoRoot = Split-Path -Parent $PSScriptRoot }
if (-not $XmlOut) { $XmlOut = Join-Path $PSScriptRoot 'BlueprintGenesis-M001-SelfDrive-Autonomous.xml' }

$repoFwd = $RepoRoot -replace '\\', '/'
$required = @(
    $PythonW,
    (Join-Path $RepoRoot 'Core\self_drive.py'),
    (Join-Path $RepoRoot 'Core'),
    (Join-Path $RepoRoot 'Knowledge'),
    $RootBrain
)
foreach ($p in $required) {
    if (-not (Test-Path -LiteralPath $p)) {
        throw "Required path missing: $p"
    }
}

$arguments = @(
    '-B -m Core.self_drive',
    "--estate-root `"$repoFwd/Core`"",
    "--estate-root `"$RootBrain`"",
    "--assimilation-root `"$repoFwd/Knowledge`"",
    "--assimilation-root `"$RootBrain`"",
    '--concept-model --skip-if-other-driver',
    "--log-file `"$repoFwd/engine_state/self_drive_scheduler.log`"",
    '--cycles 1 --interval 0',
    '--log-max-bytes 33554432 --log-backups 2',
    "--ledger `"$repoFwd/treasure_monster_ledger.jsonl`"",
    "--trend `"$repoFwd/engine_state/self_drive_trend.jsonl`""
) -join ' '

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing -and $existing.Triggers.Count -gt 0 -and $existing.Triggers[0].StartBoundary) {
    $startBoundary = $existing.Triggers[0].StartBoundary
} else {
    $startBoundary = (Get-Date).AddMinutes(1).ToString('yyyy-MM-ddTHH:mm:ssK')
}
$startAt = ([datetimeoffset]::Parse($startBoundary)).LocalDateTime

$action = New-ScheduledTaskAction -Execute $PythonW -Argument $arguments -WorkingDirectory $RepoRoot
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType $LogonType -RunLevel Limited
# Liveness guard, not a performance ceiling: Core.self_drive's driver scan has no
# internal timeout (G6.5), so Task Scheduler must terminate a wedged run; observed
# cycles take ~2 min, and 45 min gives ~20x headroom while still allowing the
# RestartOnFailure path to run. Restoring this avoids an unbounded hang.
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::FromMinutes(45)) `
    -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$trigger = New-ScheduledTaskTrigger -Once -At $startAt `
    -RepetitionInterval (New-TimeSpan -Minutes 15) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($CheckOnly) {
    [pscustomobject]@{
        Mode             = 'CheckOnly'
        IsElevated       = $isAdmin
        RequiresElevation = (-not $isAdmin)
        TaskName         = $TaskName
        LogonType        = $LogonType
        UserId           = "$env:USERDOMAIN\$env:USERNAME"
        Execute          = $PythonW
        Arguments        = $arguments
        WorkingDirectory = $RepoRoot
        StartBoundary    = $startBoundary
        Interval         = 'PT15M'
        Duration         = 'P3650D'
        MultipleInstances = 'IgnoreNew'
        ExecutionTimeLimit = 'PT45M'
        RestartCount     = 3
        RestartInterval  = 'PT1M'
        XmlOut           = $XmlOut
    } | Format-List | Out-String | Write-Output
    return
}

if (-not $isAdmin) {
    throw 'S4U registration requires an elevated PowerShell session. Re-run from an Administrator PowerShell, or use -CheckOnly for a non-elevated plan check.'
}

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal `
    -Description 'Fabrica Ultima autonomous self-drive chain: one live cycle every 15 minutes, guarded against concurrent live drivers.' `
    -Force | Out-Null

$task = Get-ScheduledTask -TaskName $TaskName
if ($task.Principal.LogonType.ToString() -ne $LogonType) {
    throw "Registered task logon type '$($task.Principal.LogonType)' does not match requested '$LogonType'."
}
Export-ScheduledTask -TaskName $TaskName | Out-File -FilePath $XmlOut -Encoding utf8

[pscustomobject]@{
    Mode             = 'Registered'
    TaskName         = $task.TaskName
    State            = $task.State.ToString()
    LogonType        = $task.Principal.LogonType.ToString()
    UserId           = $task.Principal.UserId
    StartBoundary    = $task.Triggers[0].StartBoundary
    RepetitionInterval = $task.Triggers[0].Repetition.Interval
    MultipleInstances = $task.Settings.MultipleInstances.ToString()
    ExecutionTimeLimit = $task.Settings.ExecutionTimeLimit
    RestartCount     = $task.Settings.RestartCount
    RestartInterval  = $task.Settings.RestartInterval
    XmlOut           = $XmlOut
} | Format-List | Out-String | Write-Output
