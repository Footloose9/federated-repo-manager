
$n='BlueprintGenesis-M001-SelfDrive-Autonomous'
$t=Get-ScheduledTask -TaskName $n
Write-Output ("state="+$t.State)
Write-Output ("action="+$t.Actions[0].Execute+" "+$t.Actions[0].Arguments.Substring(0,[Math]::Min(140,$t.Actions[0].Arguments.Length)))
Enable-ScheduledTask -TaskName $n | Out-Null
Start-ScheduledTask -TaskName $n
Start-Sleep -Seconds 15
$t=Get-ScheduledTask -TaskName $n
Write-Output ("after="+$t.State)
Get-ScheduledTaskInfo -TaskName $n | Select-Object LastRunTime,LastTaskResult | Format-List
