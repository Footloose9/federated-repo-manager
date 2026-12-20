# The ONLY elevated action is switching the existing Project Brain Local Hive task
# to the verified Epoch-024 immutable package. Do NOT start another instance here.
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'ELEVATION_REQUIRED_WINDOWS_UAC'
}
$name = 'Project Brain Local Hive'
$base = 'C:\Users\iamhu\OpenClaw\project-brain-local-evidence\PB_NATIVE_HIVE_LIVE_CUTOVER_R001_20261030'
$spec = Join-Path $base 'activation-spec-hive-epoch024-r001.json'
$launcher = 'C:\Users\iamhu\OpenClaw\project-brain-local-services\typed-launchers\epoch-022\pb_typed_service_launcher.py'
$oldSpec = 'C:\Users\iamhu\OpenClaw\project-brain-local-evidence\PB-CATALOG-CURRENTNESS-COHERENCE-R001\activation-spec-hive-epoch023.json'
$deployment = 'C:\Users\iamhu\OpenClaw\project-brain-local-services\immutable-runtime\hive\2b774d7a2da3d36f'
$oldBackup = Join-Path $base 'PRE_SCHEDULED_TASK.xml'
$manifest = 'C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json'
$binding = 'C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\PB_LOCAL_HIVE_CATALOG_BINDING.json'
if ((Get-FileHash -LiteralPath $spec -Algorithm SHA256).Hash -ne '2FF27D2C1D802AE4E37AFDB0007EDE6B63C22F96565C021482C5E94F54560BEB') { throw 'NEW_SPEC_HASH_CHANGED' }
if ((Get-FileHash -LiteralPath (Join-Path $deployment 'PB_IMMUTABLE_SERVICE_DEPLOYMENT.json') -Algorithm SHA256).Hash -ne 'A93801370847871DE1F6FD1A9C077EDE33CFA382438980F5A7C06B9E9E3587DB') { throw 'NEW_IMMUTABLE_PACKAGE_CHANGED' }
if ((Get-FileHash -LiteralPath $oldBackup -Algorithm SHA256).Hash -ne 'BEBAC49409304044CAB5343CA732DABA3B9848689A4A569B1CA7BA52A41F381E') { throw 'PREVIOUS_TASK_ROLLBACK_MISSING' }
if ((Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash -ne '5E5DB3D3280FF71609987C935D529E99F95D6F857DF8366A2C16735D22DD64A5') { throw 'PB_RUNTIME_CHANGED_ABORT' }
if ((Get-FileHash -LiteralPath $binding -Algorithm SHA256).Hash -ne 'B44854C735D66AD936AD3D57D786F081A4B9E1B0D841D6C9E78A43AF7F3F793B') { throw 'PB_CATALOG_CHANGED_ABORT' }
$task = Get-ScheduledTask -TaskName $name
if ($task.State -ne 'Ready') { throw 'MUST_STOP_ORIGINAL_TASK_BEFORE_PROMOTION' }
if (@($task.Actions).Count -ne 1) { throw 'EXISTING_TASK_ACTION_CARDINALITY' }
$previousAction = @($task.Actions)[0]
if ($previousAction.Arguments -notlike ('*'+$oldSpec+'*')) { throw 'TASK_ACTION_CHANGED_SINCE_BACKUP' }
$active = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'pythonw?\.exe' -and $_.CommandLine -match 'activation-spec-hive-epoch024-r001' })
if ($active.Count -ne 1) { throw 'VERIFIED_REPLACEMENT_HIVE_MUST_BE_RUNNING_ONCE' }
$oldLive = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'pythonw?\.exe' -and $_.CommandLine -match 'activation-spec-hive-epoch023' })
if ($oldLive.Count -ne 0) { throw 'OLD_HIVE_IS_STILL_RUNNING' }
$hb = 'C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\state\PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json'
$heartbeat = Get-Content -Raw -LiteralPath $hb | ConvertFrom-Json
if ($heartbeat.plan_status -ne 'PASS' -or [int]$heartbeat.capsule_count -ne 0) { throw 'HEARTBEAT_NOT_NONEXECUTING_PASS' }
if (((Get-Item -LiteralPath $hb).LastWriteTimeUtc -lt [DateTime]::UtcNow.AddMinutes(-2))) { throw 'HEARTBEAT_NOT_RECENT' }
$args = '-B "' + $launcher + '" "' + $spec + '"'
if ($previousAction.WorkingDirectory) {
    $next = New-ScheduledTaskAction -Execute $previousAction.Execute -Argument $args -WorkingDirectory $previousAction.WorkingDirectory
} else {
    $next = New-ScheduledTaskAction -Execute $previousAction.Execute -Argument $args
}
try {
    Set-ScheduledTask -TaskName $name -Action $next -ErrorAction Stop | Out-Null
    $observed = Get-ScheduledTask -TaskName $name
    if (@($observed.Actions).Count -ne 1 -or $observed.Actions[0].Arguments -ne $args) { throw 'ELEVATED_TASK_ACTION_READBACK_MISMATCH' }
    if ($observed.State -ne 'Ready') { throw 'TASK_MUST_REMAIN_READY_UNTIL_CUTOVER' }
    $receipt = [ordered]@{
        schema = 'PB_HIVE_PERSISTENT_TASK_PROMOTION_ADMIN_R001'
        status = 'SCHEDULED_TASK_ACTION_PROMOTED_REPLACEMENT_HIVE_CURRENTLY_RUNNING'
        observed_at_utc = [DateTime]::UtcNow.ToString('o')
        task_name = $name
        manual_running_hive_pid = [int]$active[0].ProcessId
        new_spec_sha256 = (Get-FileHash -LiteralPath $spec -Algorithm SHA256).Hash
        prior_task_xml_sha256 = (Get-FileHash -LiteralPath $oldBackup -Algorithm SHA256).Hash
        previous_spec = $oldSpec
        current_spec = $spec
        new_task_not_started = $true
        root_authority_effect = 'NONE'
        provider_auto_execute = $false
    }
    $out=Join-Path $base 'TASK_ADMIN_PROMOTION_RECEIPT.json'
    if (Test-Path -LiteralPath $out) { throw 'RECEIPT_EXISTS_RECONCILE' }
    [IO.File]::WriteAllText($out, ($receipt|ConvertTo-Json -Depth 8),[Text.Encoding]::UTF8)
    Write-Output ('STATUS='+$receipt.status)
    Write-Output ('RECEIPT_SHA256='+(Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash)
} catch {
    try {
        Set-ScheduledTask -TaskName $name -Action $previousAction -ErrorAction Stop | Out-Null
    } catch {
        Write-Output ('ROLLBACK_FAILED='+$_.Exception.Message)
    }
    throw
}
