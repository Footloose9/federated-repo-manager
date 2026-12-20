# R021 authorized read-only TPM2_NV_ReadPublic for candidate 0x01500020.
# No NV contents, definitions, increments, writes, keys, ownership, or Root effects.
$ErrorActionPreference = 'Stop'

if (-not ('RootTbsR021.Raw' -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
namespace RootTbsR021 {
  [StructLayout(LayoutKind.Sequential)]
  public struct Params2 { public UInt32 version; public UInt32 flags; }
  public static class Raw {
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)]
    public static extern UInt32 Tbsi_Context_Create(ref Params2 p, out IntPtr h);
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)]
    public static extern UInt32 Tbsip_Submit_Command(IntPtr h, UInt32 locality, UInt32 priority,
      IntPtr cmd, UInt32 cmdLen, IntPtr resp, ref UInt32 respLen);
    [DllImport("tbs.dll", CallingConvention=CallingConvention.Winapi)]
    public static extern UInt32 Tbsip_Context_Close(IntPtr h);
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
function Read-BE16([byte[]]$b, [int]$o) {
  if ($o -lt 0 -or $o + 2 -gt $b.Length) { throw 'BE16 offset out of bounds' }
  return [UInt16](([UInt16]$b[$o] -shl 8) -bor [UInt16]$b[$o+1])
}
function Read-BE32([byte[]]$b, [int]$o) {
  if ($o -lt 0 -or $o + 4 -gt $b.Length) { throw 'BE32 offset out of bounds' }
  return [UInt32](([UInt64]$b[$o] * 16777216) + ([UInt64]$b[$o+1] * 65536) + ([UInt64]$b[$o+2] * 256) + $b[$o+3])
}
function Hex([byte[]]$b) { return ([BitConverter]::ToString($b)).Replace('-','') }

$handle = [UInt32]0x01500020
$cmd = [Collections.Generic.List[byte]]::new()
Add-BE16 $cmd 0x8001
Add-BE32 $cmd 14
Add-BE32 $cmd 0x00000169
Add-BE32 $cmd $handle
$command = $cmd.ToArray()
$expectedRequest = '80010000000E0000016901500020'
if ((Hex $command) -ne $expectedRequest) { throw 'R021 request allowlist mismatch' }

$p = [RootTbsR021.Params2]::new(); $p.version = 2; $p.flags = 5
$h = [IntPtr]::Zero
$rc = [RootTbsR021.Raw]::Tbsi_Context_Create([ref]$p, [ref]$h)
if ($rc -ne 0) { throw ('Tbsi_Context_Create failed: 0x{0:X8}' -f $rc) }

try {
  $respCapacity = 4096
  $resp = New-Object byte[] $respCapacity
  $cmdPtr = [Runtime.InteropServices.Marshal]::AllocHGlobal($command.Length)
  $respPtr = [Runtime.InteropServices.Marshal]::AllocHGlobal($respCapacity)
  try {
    [Runtime.InteropServices.Marshal]::Copy($command, 0, $cmdPtr, $command.Length)
    [UInt32]$respLen = $respCapacity
    $rc = [RootTbsR021.Raw]::Tbsip_Submit_Command($h, 0, 200, $cmdPtr,
      [UInt32]$command.Length, $respPtr, [ref]$respLen)
    if ($rc -ne 0) { throw ('Tbsip_Submit_Command failed: 0x{0:X8}' -f $rc) }
    if ($respLen -lt 10 -or $respLen -gt $respCapacity) {
      throw ('Invalid response length: {0}' -f $respLen)
    }
    [Runtime.InteropServices.Marshal]::Copy($respPtr, $resp, 0, [int]$respLen)
  }
  finally {
    [Runtime.InteropServices.Marshal]::FreeHGlobal($cmdPtr)
    [Runtime.InteropServices.Marshal]::FreeHGlobal($respPtr)
  }

  $responseBytes = [byte[]]$resp[0..([int]$respLen - 1)]
  $tag = Read-BE16 $responseBytes 0
  $declaredSize = Read-BE32 $responseBytes 2
  $tpmRc = Read-BE32 $responseBytes 6
  if ($tag -ne 0x8001 -or $declaredSize -ne $responseBytes.Length) {
    throw ('Unexpected response header: tag=0x{0:X4}; declared={1}; actual={2}' -f $tag,$declaredSize,$responseBytes.Length)
  }

  $item = [ordered]@{
    schema='BG_ROOT_R021_READONLY_NV_PUBLIC_CANDIDATE_R001'
    observed_at=(Get-Date).ToUniversalTime().ToString('o')
    transport='Windows TBS / TPM2_NV_ReadPublic'
    index='0x01500020'
    request_hex=(Hex $command)
    response_hex=(Hex $responseBytes)
    response_length=$responseBytes.Length
    tpm_response_code=('0x{0:X8}' -f $tpmRc)
    effects=@()
    nv_contents_read=$false
    nv_definition_changed=$false
    counter_incremented=$false
    key_generated=$false
    root_state_changed=$false
  }

  if ($tpmRc -eq 0x0000008B) {
    $item.status='CANDIDATE_INDEX_NOT_PRESENT'
    $item.interpretation='TPM_RC_HANDLE: candidate NV index is not present; no public area exists to inspect.'
  }
  elseif ($tpmRc -eq 0) {
    if ($responseBytes.Length -lt 14) { throw 'Successful response too short for NV public area' }
    $pubSize = Read-BE16 $responseBytes 10
    $pubStart=12; $pubEnd=$pubStart+$pubSize
    if ($pubEnd + 2 -gt $responseBytes.Length) { throw 'Invalid NV public size' }
    $nvIndex=Read-BE32 $responseBytes $pubStart
    $nameAlg=Read-BE16 $responseBytes ($pubStart+4)
    $attrs=Read-BE32 $responseBytes ($pubStart+6)
    $policySize=Read-BE16 $responseBytes ($pubStart+10)
    $dataSizeOffset=$pubStart+12+$policySize
    if ($dataSizeOffset+2 -gt $pubEnd) { throw 'Invalid NV policy size' }
    $dataSize=Read-BE16 $responseBytes $dataSizeOffset
    $nameSize=Read-BE16 $responseBytes $pubEnd
    if ($pubEnd+2+$nameSize -ne $responseBytes.Length) { throw 'Invalid NV name size' }
    $nameBytes=[byte[]]$responseBytes[($pubEnd+2)..($responseBytes.Length-1)]
    $item.status='VALID_NV_PUBLIC_METADATA_READ'
    $item.nv_index=('0x{0:X8}' -f $nvIndex)
    $item.name_algorithm=('0x{0:X4}' -f $nameAlg)
    $item.attributes=('0x{0:X8}' -f $attrs)
    $item.counter_attribute_present=([bool]($attrs -band 0x00040000))
    $item.auth_policy_size=$policySize
    $item.data_size=$dataSize
    $item.name_size=$nameSize
    $item.name_hex=(Hex $nameBytes)
    $item.interpretation='Public metadata only; no NV contents were read.'
  }
  else {
    throw ('Unexpected TPM response code for authorized read-only inspection: 0x{0:X8}' -f $tpmRc)
  }
  $item | ConvertTo-Json -Depth 8
}
finally {
  if ($h -ne [IntPtr]::Zero) { [void][RootTbsR021.Raw]::Tbsip_Context_Close($h) }
}
