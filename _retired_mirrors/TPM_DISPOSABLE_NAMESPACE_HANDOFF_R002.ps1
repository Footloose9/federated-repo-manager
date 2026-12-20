# R002 bounded TPM NV counter test using Windows-managed storage-owner auth.
# The owner-auth blob and NV authValue are memory-only and never logged.
# Scope: The_Launchpad, fresh disposable index, no restart, no Root/PB/Android effect.
$ErrorActionPreference = 'Stop'
$Index = [UInt32]0x01500001
$Owner = [UInt32]0x40000001
$PwSession = [UInt32]0x40000009
$StorageOwnerAuthType = [UInt32]13
$TagSessions = [UInt16]0x8002
$TagNoSessions = [UInt16]0x8001
$RcSuccess = [UInt32]0x00000000
$RcHandle = [UInt32]0x0000008B
$Attrs = [UInt32]0x22040014
$DataSize = [UInt16]8
$ReceiptPath = 'C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\TPM_DISPOSABLE_NAMESPACE_HANDOFF_R002_RECEIPT.json'

if (-not ('RootTbsNvEffectR2.Raw' -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
namespace RootTbsNvEffectR2 {
  [StructLayout(LayoutKind.Sequential)] public struct Params2 { public UInt32 version; public UInt32 flags; }
  public static class Raw {
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)] public static extern UInt32 Tbsi_Context_Create(ref Params2 p, out IntPtr h);
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)] public static extern UInt32 Tbsi_Get_OwnerAuth(IntPtr h, UInt32 ownerauthType, IntPtr output, ref UInt32 outputLen);
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)] public static extern UInt32 Tbsip_Submit_Command(IntPtr h, UInt32 locality, UInt32 priority, IntPtr cmd, UInt32 cmdLen, IntPtr resp, ref UInt32 respLen);
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)] public static extern UInt32 Tbsip_Context_Close(IntPtr h);
  }
}
"@
}

function Add-BE16([System.Collections.Generic.List[byte]]$list, [UInt16]$n) {
  $list.Add([byte](($n -shr 8) -band 255)); $list.Add([byte]($n -band 255))
}
function Add-BE32([System.Collections.Generic.List[byte]]$list, [UInt32]$n) {
  $list.Add([byte](($n -shr 24) -band 255)); $list.Add([byte](($n -shr 16) -band 255))
  $list.Add([byte](($n -shr 8) -band 255)); $list.Add([byte]($n -band 255))
}
function Add-Bytes([System.Collections.Generic.List[byte]]$list, [byte[]]$bytes) { foreach ($b in $bytes) { $list.Add($b) } }
function Set-BE32([byte[]]$b, [int]$o, [UInt32]$n) {
  $b[$o] = [byte](($n -shr 24) -band 255); $b[$o+1] = [byte](($n -shr 16) -band 255)
  $b[$o+2] = [byte](($n -shr 8) -band 255); $b[$o+3] = [byte]($n -band 255)
}
function Hex([byte[]]$b) { return ([BitConverter]::ToString($b)).Replace('-','') }
function Read-BE16([byte[]]$b, [int]$o) { return [UInt16](([UInt16]$b[$o] -shl 8) -bor [UInt16]$b[$o+1]) }
function Read-BE32([byte[]]$b, [int]$o) { return [UInt32](([UInt64]$b[$o] * 16777216) + ([UInt64]$b[$o+1] * 65536) + ([UInt64]$b[$o+2] * 256) + $b[$o+3]) }
function Clear-Bytes([byte[]]$bytes) { if ($null -ne $bytes) { for ($i=0; $i -lt $bytes.Length; $i++) { $bytes[$i]=0 } } }
function New-PwAuth([byte[]]$auth) {
  $a = [Collections.Generic.List[byte]]::new(); Add-BE32 $a $PwSession; Add-BE16 $a 0; $a.Add([byte]0); Add-BE16 $a ([UInt16]$auth.Length); Add-Bytes $a $auth; return $a.ToArray()
}
function New-SessionCommand([UInt32]$code, [UInt32[]]$handles, [byte[]]$authArea, [byte[]]$parameters) {
  $c = [Collections.Generic.List[byte]]::new(); Add-BE16 $c $TagSessions; Add-BE32 $c 0; Add-BE32 $c $code
  foreach ($handle in $handles) { Add-BE32 $c $handle }
  Add-BE32 $c ([UInt32]$authArea.Length); Add-Bytes $c $authArea; Add-Bytes $c $parameters
  $out = $c.ToArray(); Set-BE32 $out 2 ([UInt32]$out.Length); return $out
}
function New-NoSessionCommand([UInt32]$code, [UInt32[]]$handles) {
  $c = [Collections.Generic.List[byte]]::new(); Add-BE16 $c $TagNoSessions; Add-BE32 $c 0; Add-BE32 $c $code
  foreach ($handle in $handles) { Add-BE32 $c $handle }
  $out = $c.ToArray(); Set-BE32 $out 2 ([UInt32]$out.Length); return $out
}
function Submit-Tpm([IntPtr]$context, [byte[]]$command) {
  $respCapacity = 4096; $resp = New-Object byte[] $respCapacity
  $cmdPtr = [Runtime.InteropServices.Marshal]::AllocHGlobal($command.Length); $respPtr = [Runtime.InteropServices.Marshal]::AllocHGlobal($respCapacity)
  try {
    [Runtime.InteropServices.Marshal]::Copy($command,0,$cmdPtr,$command.Length); [UInt32]$respLen=$respCapacity
    $submit = [RootTbsNvEffectR2.Raw]::Tbsip_Submit_Command($context,0,200,$cmdPtr,[UInt32]$command.Length,$respPtr,[ref]$respLen)
    if ($submit -ne 0) { throw ('Tbsip_Submit_Command failed: 0x{0:X8}' -f $submit) }
    if ($respLen -lt 10 -or $respLen -gt $respCapacity) { throw 'Invalid TPM response length' }
    [Runtime.InteropServices.Marshal]::Copy($respPtr,$resp,0,[int]$respLen)
  } finally { [Runtime.InteropServices.Marshal]::FreeHGlobal($cmdPtr); [Runtime.InteropServices.Marshal]::FreeHGlobal($respPtr) }
  $bytes = [byte[]]$resp[0..([int]$respLen-1)]
  [pscustomobject]@{ tag=('0x{0:X4}' -f (Read-BE16 $bytes 0)); size=(Read-BE32 $bytes 2); rc=('0x{0:X8}' -f (Read-BE32 $bytes 6)); rc_value=(Read-BE32 $bytes 6); response_hex=(Hex $bytes); response_bytes=$bytes }
}
function Invoke-Command([IntPtr]$context, [string]$name, [byte[]]$command, [bool]$redact) {
  $reply = Submit-Tpm $context $command
  $entry = [ordered]@{ operation=$name; command_length=$command.Length; response_hex=$reply.response_hex; tpm_response_code=$reply.rc; tpm_response_code_value=$reply.rc_value; status=($(if ($reply.rc_value -eq $RcSuccess) { 'PASS' } else { 'TPM_ERROR' })); response_bytes=$reply.response_bytes }
  if (-not $redact) { $entry.command_hex=(Hex $command) } else { $entry.secret_bearing_command_redacted=$true }
  return [pscustomobject]$entry
}
function Read-Counter([byte[]]$response) {
  if ($response.Length -lt 24) { throw 'NV_Read response too short' }
  $parameterSize = Read-BE32 $response 10; if ($parameterSize -lt 10) { throw 'NV_Read parameter size invalid' }
  $dataSize = Read-BE16 $response 14; if ($dataSize -ne 8) { throw ('Unexpected counter data size: ' + $dataSize) }
  $data = [byte[]]$response[16..23]; [UInt64]$value=0; foreach ($b in $data) { $value = ($value -shl 8) -bor [UInt64]$b }
  return [pscustomobject]@{ value=$value; data_hex=(Hex $data); parameter_size=$parameterSize }
}

$nvAuth = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($nvAuth)
$ownerAuth = $null; $p = [RootTbsNvEffectR2.Params2]::new(); $p.version=2; $p.flags=5; $context=[IntPtr]::Zero; $created=$false
$receipt = [ordered]@{
  schema='BG_ROOT_TPM_DISPOSABLE_NAMESPACE_HANDOFF_RECEIPT_R002'; artifact='TPM_DISPOSABLE_NAMESPACE_HANDOFF_R002'; observed_at=(Get-Date).ToUniversalTime().ToString('o'); device='The_Launchpad'; index=('0x{0:X8}' -f $Index); authority_effect='NONE'; phases=@(); protected_effects=@{ root_pb_store=$false; android=$false; issuer=$false; registrar=$false; encrypted_drive=$false }; authorization=@{ api='Tbsi_Get_OwnerAuth'; type='TBS_OWNERAUTH_TYPE_STORAGE_20'; type_value=13; secret_retrieved_in_memory=$false; secret_logged=$false; secret_persisted=$false; secret_transmitted=$false }
}
try {
  $rc=[RootTbsNvEffectR2.Raw]::Tbsi_Context_Create([ref]$p,[ref]$context); if ($rc -ne 0) { throw ('Tbsi_Context_Create failed: 0x{0:X8}' -f $rc) }
  [UInt32]$required=0; $probeAuth=[RootTbsNvEffectR2.Raw]::Tbsi_Get_OwnerAuth($context,$StorageOwnerAuthType,[IntPtr]::Zero,[ref]$required); $receipt.authorization.discovery_result=('0x{0:X8}' -f $probeAuth); $receipt.authorization.required_length=$required
  if ($probeAuth -ne $RcSuccess -or $required -ne 20) { throw ('Storage owner auth handoff unavailable: result 0x{0:X8}, length {1}' -f $probeAuth,$required) }
  $authPtr=[Runtime.InteropServices.Marshal]::AllocHGlobal([int]$required)
  try {
    [UInt32]$actual=$required; $fetch=[RootTbsNvEffectR2.Raw]::Tbsi_Get_OwnerAuth($context,$StorageOwnerAuthType,$authPtr,[ref]$actual)
    if ($fetch -ne $RcSuccess -or $actual -ne 20) { throw ('Storage owner auth fetch refused: result 0x{0:X8}, length {1}' -f $fetch,$actual) }
    $ownerAuth=New-Object byte[] $actual; [Runtime.InteropServices.Marshal]::Copy($authPtr,$ownerAuth,0,[int]$actual); $receipt.authorization.secret_retrieved_in_memory=$true
  } finally { [Runtime.InteropServices.Marshal]::Copy((New-Object byte[] ([int]$required)),0,$authPtr,[int]$required); [Runtime.InteropServices.Marshal]::FreeHGlobal($authPtr) }
  $probe = Invoke-Command $context 'NV_ReadPublic_preflight' (New-NoSessionCommand 0x00000169 @($Index)) $false; $receipt.phases += $probe
  if ($probe.tpm_response_code_value -ne $RcHandle) { throw ('Preflight candidate was not absent: ' + $probe.tpm_response_code) }
  $pub=[Collections.Generic.List[byte]]::new(); Add-BE32 $pub $Index; Add-BE16 $pub 0x000B; Add-BE32 $pub $Attrs; Add-BE16 $pub 0; Add-BE16 $pub $DataSize
  $params=[Collections.Generic.List[byte]]::new(); Add-BE16 $params ([UInt16]$nvAuth.Length); Add-Bytes $params $nvAuth; Add-BE16 $params ([UInt16]$pub.Count); Add-Bytes $params $pub.ToArray()
  $define = Invoke-Command $context 'NV_DefineSpace' (New-SessionCommand 0x0000012A @($Owner,$Index) (New-PwAuth $ownerAuth) $params.ToArray()) $true; $receipt.phases += $define
  if ($define.tpm_response_code_value -ne $RcSuccess) { throw ('NV_DefineSpace refused: ' + $define.tpm_response_code) }; $created=$true
  $public = Invoke-Command $context 'NV_ReadPublic_postdefine' (New-NoSessionCommand 0x00000169 @($Index)) $false; $receipt.phases += $public
  if ($public.tpm_response_code_value -ne $RcSuccess) { throw ('Postdefine NV_ReadPublic failed: ' + $public.tpm_response_code) }
  $increment = Invoke-Command $context 'NV_Increment_once' (New-SessionCommand 0x00000137 @($Index,$Index) (New-PwAuth $nvAuth) @()) $true; $receipt.phases += $increment
  if ($increment.tpm_response_code_value -ne $RcSuccess) { throw ('NV_Increment refused: ' + $increment.tpm_response_code) }
  $readParams=[Collections.Generic.List[byte]]::new(); Add-BE16 $readParams $DataSize; Add-BE16 $readParams 0
  $read = Invoke-Command $context 'NV_Read_postincrement' (New-SessionCommand 0x0000014E @($Index,$Index) (New-PwAuth $nvAuth) $readParams.ToArray()) $true; $receipt.phases += $read
  if ($read.tpm_response_code_value -ne $RcSuccess) { throw ('NV_Read failed: ' + $read.tpm_response_code) }
  $counter = Read-Counter $read.response_bytes; $receipt.counter_after_increment=$counter
  if ($counter.value -ne 1) { throw ('Unexpected counter value: ' + $counter.value) }
  $undef = Invoke-Command $context 'NV_UndefineSpace_cleanup' (New-SessionCommand 0x00000122 @($Owner,$Index) (New-PwAuth $ownerAuth) @()) $true; $receipt.phases += $undef
  if ($undef.tpm_response_code_value -ne $RcSuccess) { throw ('NV_UndefineSpace refused: ' + $undef.tpm_response_code) }; $created=$false
  $after = Invoke-Command $context 'NV_ReadPublic_postcleanup' (New-NoSessionCommand 0x00000169 @($Index)) $false; $receipt.phases += $after
  if ($after.tpm_response_code_value -ne $RcHandle) { throw ('Cleanup verification failed: ' + $after.tpm_response_code) }
  $receipt.status='PASS_DISPOSABLE_COUNTER_DEFINED_INCREMENTED_READ_AND_CLEANED'; $receipt.cleanup_verified=$true
} catch {
  $receipt.status='HOLD_EFFECT_INCOMPLETE'; $receipt.error=($_.Exception.Message); $receipt.cleanup_verified=$false
  if ($created) { $receipt.cleanup_required='NV_UndefineSpace was not confirmed; do not retry automatically' }
} finally {
  Clear-Bytes $ownerAuth; Clear-Bytes $nvAuth
  if ($context -ne [IntPtr]::Zero) { [void][RootTbsNvEffectR2.Raw]::Tbsip_Context_Close($context) }
  $receipt | ConvertTo-Json -Depth 14 | Set-Content -LiteralPath $ReceiptPath -Encoding utf8
}
$receipt | ConvertTo-Json -Depth 14
if ($receipt.status -ne 'PASS_DISPOSABLE_COUNTER_DEFINED_INCREMENTED_READ_AND_CLEANED') { exit 2 }

