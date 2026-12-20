# Root Brain owner-local diagnostic only.
# Read-only: no TPM NV provisioning/increment, key creation, signing, Store write, or Root adoption.
$ErrorActionPreference = 'Continue'
$result = [ordered]@{
  schema = 'BG_ROOT_ELEVATED_READONLY_TPM_DEVICE_INVENTORY_R002'
  observed_at = (Get-Date).ToUniversalTime().ToString('o')
  elevated = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  device_information = $null
  endorsement_metadata = $null
  nv_inventory = [ordered]@{ status = 'NOT_EXPOSED_BY_BUILTIN_READONLY_PROBE' }
  forbidden_effects = @('create_key','sign','write_tpm_nv','increment_tpm_nv','mutate_root_store','registrar_adoption','delegation','admission')
}

try { $result.device_information = (& tpmtool.exe getdeviceinformation 2>&1 | Out-String).Trim() } catch { $result.device_information = 'UNAVAILABLE: ' + $_.Exception.Message }
try {
  $e = Get-TpmEndorsementKeyInfo -HashAlgorithm SHA256 -ErrorAction Stop
  $result.endorsement_metadata = $e | Select-Object IsPresent,PublicKeyHash,Certificate
} catch { $result.endorsement_metadata = [ordered]@{ status='UNAVAILABLE'; error=$_.Exception.Message } }

$result | ConvertTo-Json -Depth 8
