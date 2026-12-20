# Root Brain owner-local diagnostic only.
# Read-only: no key creation, signing, TPM NV writes, Store writes, registrar calls, or delegation.
$ErrorActionPreference = 'Continue'
$result = [ordered]@{
  schema = 'BG_ROOT_ELEVATED_READONLY_TPM_PROVIDER_INVENTORY_R001'
  observed_at = (Get-Date).ToUniversalTime().ToString('o')
  elevated = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  tpm = $null
  tpm_cim = $null
  providers = @()
  forbidden_effects = @('create_key','sign','write_tpm_nv','mutate_root_store','registrar_adoption','delegation','admission')
}

try { $result.tpm = Get-Tpm -ErrorAction Stop | Select-Object TpmPresent,TpmReady,ManufacturerIdTxt,ManufacturerVersion,ManagedAuthLevel,OwnerAuth,AutoProvisioning } catch { $result.tpm = [ordered]@{ status='UNAVAILABLE'; error=$_.Exception.Message } }
try {
  $c = Get-CimInstance -Namespace root/cimv2/security/microsofttpm -Class Win32_Tpm -ErrorAction Stop
  if ($null -eq $c) { $result.tpm_cim = [ordered]@{ status='NONE' } }
  else { $result.tpm_cim = $c | Select-Object ManufacturerId,ManufacturerVersion,IsEnabled_InitialValue,IsActivated_InitialValue,IsOwned_InitialValue }
} catch { $result.tpm_cim = [ordered]@{ status='UNAVAILABLE'; error=$_.Exception.Message } }

try {
  $raw = (& certutil.exe -csplist 2>&1 | Out-String)
  $result.providers = @($raw -split "`r?`n" | Where-Object { $_ -match 'Provider Name:' } | ForEach-Object { $_.Trim() })
} catch { $result.providers = @([string]$_.Exception.Message) }

$result | ConvertTo-Json -Depth 8
