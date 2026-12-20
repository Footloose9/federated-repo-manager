# R046: one existing Hive task, native scheduler source adoption and rollback.
# Does not enable --auto-execute or alter Root / protected ProjectBrainStore.
$ErrorActionPreference='Stop'
$name='Project Brain Local Hive'
$e='C:\Users\iamhu\OpenClaw\project-brain-local-evidence\PB_NATIVE_HIVE_SCHEDULER_SLOT_BRIDGE_R046_20261030'
$w='C:\Users\iamhu\Documents\ChatGPT\Root Brain\work'
$pre=Join-Path $e 'PRE_LIVE'
$baselinePath=Join-Path $pre 'baseline.json'
$rt='C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json'
$bind='C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\PB_LOCAL_HIVE_CATALOG_BINDING.json'
$hp='C:\Users\iamhu\OpenClaw\project-brain-local-services\hive\state\PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json'
$script=Join-Path $w 'PB_R046_NATIVE_SCHEDULER_SLOT_LIVE_APPLY_R001.py'
$final=Join-Path $e 'R046_LIVE_CUTOVER_AND_RESTART_VERIFIED.json'
$expectedTaskAction='activation-spec-hive-epoch024-r044.json'
function SHA([string]$path){return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash}
function ProcessOwners {
 return @(Get-CimInstance Win32_Process | Where-Object{
  $_.Name -match 'pythonw?\.exe' -and
  $_.CommandLine -match 'activation-spec-hive-epoch024-r044'
 })
}
function WaitStopped([int]$seconds=12){
 for($i=0;$i -lt $seconds;$i++){
  $task=Get-ScheduledTask -TaskName $name
  $pids=@(ProcessOwners)
  if($task.State -eq 'Ready' -and $pids.Count -eq 0){return}
  Start-Sleep -Seconds 1
 }
 throw 'EXACT_HIVE_FAILED_TO_STOP_SINGLETON'
}
function RollbackOriginal {
 Write-Output 'R046_ROLLBACK_START'
 $task=Get-ScheduledTask -TaskName $name
 if($task.State -eq 'Running'){Stop-ScheduledTask -TaskName $name}
 WaitStopped 12
 $runtimeBackup=Join-Path $pre 'runtime.json'
 $bindingBackup=Join-Path $pre 'binding.json'
 if((SHA $runtimeBackup) -ne '5E5DB3D3280FF71609987C935D529E99F95D6F857DF8366A2C16735D22DD64A5'){throw 'ROLLBACK_RUNTIME_BACKUP_CORRUPT'}
 if((SHA $bindingBackup) -ne 'B44854C735D66AD936AD3D57D786F081A4B9E1B0D841D6C9E78A43AF7F3F793B'){throw 'ROLLBACK_BINDING_BACKUP_CORRUPT'}
 Copy-Item -LiteralPath $runtimeBackup -Destination $rt -Force -ErrorAction Stop
 Copy-Item -LiteralPath $bindingBackup -Destination $bind -Force -ErrorAction Stop
 if((SHA $rt) -ne (SHA $runtimeBackup) -or (SHA $bind) -ne (SHA $bindingBackup)){throw 'ROLLBACK_RESTORED_BYTES_MISMATCH'}
 Start-ScheduledTask -TaskName $name
 for($j=0;$j -lt 18;$j++){
  Start-Sleep -Seconds 1
  if((Get-ScheduledTask -TaskName $name).State -eq 'Running' -and @(ProcessOwners).Count -eq 1){break}
 }
 if((Get-ScheduledTask -TaskName $name).State -ne 'Running' -or @(ProcessOwners).Count -ne 1){throw 'ROLLBACK_HIVE_RESTART_NOT_VERIFIED'}
 Write-Output 'R046_ROLLBACK_ORIGINAL_RUNTIME_AND_BINDING_RESTORED_HIVE_RUNNING'
}
$baseline=Get-Content -LiteralPath $baselinePath -Raw|ConvertFrom-Json
if((SHA $baselinePath) -ne '719B9B77045F18EA1B89436D99EF041B57D414ADAD103B245261668F05D3C3D6'){throw 'BASELINE_MANIFEST_CHANGED'}
if(Test-Path -LiteralPath $final){throw 'R046_ALREADY_FINALIZED'}
if((SHA $rt) -ne '5E5DB3D3280FF71609987C935D529E99F95D6F857DF8366A2C16735D22DD64A5'){throw 'LIVE_RUNTIME_CHANGED_PRE_EFFECT'}
if((SHA $bind) -ne 'B44854C735D66AD936AD3D57D786F081A4B9E1B0D841D6C9E78A43AF7F3F793B'){throw 'LIVE_BINDING_CHANGED_PRE_EFFECT'}
if((SHA $baseline.store_path) -ne $baseline.store_sha256){throw 'LIVE_STORE_CHANGED_PRE_EFFECT'}
if((SHA (Join-Path $w 'PB_R046_STAGED_SCHEDULER_CATALOG_E2E_R001\staged-integration-receipt.json')) -ne 'C363341AA3AD58864A584C25B989317090DF5A829F9F0AEA247D18C3EBFE6167'){throw 'SHADOW_STAGE_RECEIPT_CHANGED'}
if((SHA (Join-Path $w 'PB_R046_STAGED_SCHEDULER_CATALOG_E2E_R001\full-typed-hive-shadow-receipt.json')) -ne 'AB63BACFCEA3209CECD29CF3C87A66E691D27ABA9D885DE8B579524549174857'){throw 'SHADOW_LAUNCHER_RECEIPT_CHANGED'}
$task=Get-ScheduledTask -TaskName $name
if($task.State -ne 'Running' -or @($task.Actions).Count -ne 1 -or $task.Actions[0].Arguments -notmatch 'activation-spec-hive-epoch024-r044\.json'){throw 'EXISTING_HIVE_TASK_MISMATCH'}
$pids=@(ProcessOwners)
if($pids.Count -ne 1){throw 'EXISTING_HIVE_PROCESS_CHANGED_PRE_EFFECT'}
$firstCycle=(Get-Content -LiteralPath $hp -Raw|ConvertFrom-Json).cycle_sequence
$stopped=$false
$applied=$false
try {
 Write-Output ('R046_PRE_EFFECT_PID='+$pids[0].ProcessId+' CYCLE='+$firstCycle)
 Stop-ScheduledTask -TaskName $name
 $stopped=$true
 WaitStopped 12
 Write-Output 'R046_SINGLE_HIVE_STOPPED'
 $raw= & 'C:\Python312\python.exe' -B $script
 $exit=$LASTEXITCODE
 Write-Output $raw
 if($exit -ne 0){throw ('R046_NATIVE_APPLY_EXIT_'+$exit)}
 $lastLine=($raw |Select-Object -Last 1)
 $appliedResult=$lastLine|ConvertFrom-Json
 if($appliedResult.status -ne 'CONNECTED_CANONICAL_SCHEDULER_CURRENT_AND_HIVE_CATALOG_COHERENT'){throw 'R046_NATIVE_APPLY_NOT_COHERENT'}
 $applied=$true
 if((Get-ScheduledTask -TaskName $name).State -ne 'Ready'){throw 'HIVE_TASK_STARTED_DURING_SELECTION'}
 Start-ScheduledTask -TaskName $name
 $healthy=$false
 $currentH=$null
 $newHivePid=0
 for($i=0;$i -lt 38;$i++){
  Start-Sleep -Seconds 1
  $task=Get-ScheduledTask -TaskName $name
  $newP=@(ProcessOwners)
  if($task.State -eq 'Running' -and $newP.Count -eq 1 -and (Test-Path -LiteralPath $hp)){
   $currentH=Get-Content -Raw -LiteralPath $hp|ConvertFrom-Json
   if([int]$currentH.cycle_sequence -gt [int]$firstCycle -and
      $currentH.plan_status -eq 'PASS' -and
      [int]$currentH.capsule_count -ge 1 -and
      $currentH.provider_calls_performed -eq $false -and
      $currentH.resource_observation_status -eq 'PASS' -and
      $currentH.resource_admission_status -eq 'PLANNING_ONLY_NO_PROVIDER_EXECUTION'){
     $newHivePid=$newP[0].ProcessId
     $healthy=$true
     break
   }
  }
 }
 if(-not $healthy){throw 'R046_NEW_SCHEDULER_HIVE_HEARTBEAT_NOT_ACCEPTED'}
 if((SHA $baseline.store_path) -ne $baseline.store_sha256){throw 'R046_STORE_CHANGED_POST_HIVE'}
 $auth=Get-Content -Raw -LiteralPath $rt|ConvertFrom-Json
 $selection=Get-Content -Raw -LiteralPath $bind|ConvertFrom-Json
 $catalog=Get-Content -Raw -LiteralPath $selection.catalog_path|ConvertFrom-Json
 $ready=@($catalog.work_records|Where-Object {$_.readiness -eq 'READY' -and $_.authority_state -eq 'ALLOW'})
 if($ready.Count -ne 2){throw ('R046_LIVE_CATALOG_READY_COUNT_MISMATCH:'+ $ready.Count)}
 $originalRuntimeHash='5E5DB3D3280FF71609987C935D529E99F95D6F857DF8366A2C16735D22DD64A5'
 if((SHA $rt) -eq $originalRuntimeHash){throw 'R046_NEW_SCHEDULER_RUNTIME_NOT_SELECTED'}
 if($auth.scheduler_binding.source_version_ref -ne 'PB_CURRENT_SCHEDULER_OBSERVATION:374ed9026dc1ac008ed0aec3b161566bbc5deda41d8210ad3d4e12f0b7e70da7'){throw 'R046_SCHEDULER_REF_MISMATCH'}
 if((SHA $auth.scheduler_binding.path) -ne 'C5E976EFC91C218EF88584CF333B40D5D48618283ECF6503D21B8FFBBB28DB9C'){throw 'R046_RESULTS_HASH_MISMATCH'}
 $receipt=[ordered]@{
  schema='PB_R046_LIVE_SOURCE_SLOT_SCHEDULER_CUTOVER_R001'
  status='PASS_LIVE_CANONICAL_READY_WORK_HIVE_CAPSULE_SOURCE_CONNECTED'
  utc=[DateTime]::UtcNow.ToString('o')
  initial_hive_pid=$pids[0].ProcessId
  post_hive_pid=$newHivePid
  prior_hive_cycle=$firstCycle
  current_hive_cycle=$currentH.cycle_sequence
  hive_plan_status=$currentH.plan_status
  hive_ready_capsules=$currentH.capsule_count
  hive_resource_observation=$currentH.resource_observation_status
  hive_resource_admission=$currentH.resource_admission_status
  hive_provider_calls_performed=$currentH.provider_calls_performed
  current_catalog_ready_work_count=$ready.Count
  current_scheduler_observation_ref=$auth.scheduler_binding.source_version_ref
  current_manifest_sha256=SHA $rt
  current_binding_sha256=SHA $bind
  current_catalog_sha256=SHA $selection.catalog_path
  current_source_observation_sha256=SHA $selection.currentness_observation_path
  current_scheduler_results_sha256=SHA $auth.scheduler_binding.path
  protected_store_sha256=SHA $baseline.store_path
  protected_store_mutated=$false
  authority_granted=$false
  real_task_lease_created=$false
  existing_hive_task_only=$true
  provider_auto_execution_enabled=$false
  old_baseline_sha256=SHA $baselinePath
  rollback_required=$false
 }
 [IO.File]::WriteAllText($final,($receipt|ConvertTo-Json -Depth 12)+[Environment]::NewLine,(New-Object Text.UTF8Encoding($false)))
 Write-Output ('R046_LIVE_CUTOVER_STATUS='+$receipt.status)
 Write-Output ('R046_LIVE_RECEIPT_SHA='+(SHA $final))
 Write-Output ('R046_LIVE_HIVE_PID='+$newHivePid+' CYCLE='+$currentH.cycle_sequence+' CAPSULES='+$currentH.capsule_count+' PROVIDER_CALLS='+$currentH.provider_calls_performed)
 Write-Output ('R046_CURRENT_RUNTIME_SHA='+$receipt.current_manifest_sha256+' BINDING_SHA='+$receipt.current_binding_sha256)
}catch{
 $reason=$_.Exception.Message
 Write-Output ('R046_CUTOVER_ERROR='+$reason)
 if($stopped){
  try{RollbackOriginal}catch{Write-Output ('R046_ROLLBACK_ERROR='+$_.Exception.Message);throw 'R046_ROLLBACK_INCOMPLETE'}
 }
 throw ('R046_CUTOVER_NOT_ADOPTED_ROLLBACK_ATTEMPTED:'+ $reason)
}
