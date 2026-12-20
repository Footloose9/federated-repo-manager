$ErrorActionPreference='Stop'
$tpm=Get-WmiObject -Namespace 'root/cimv2/security/microsofttpm' -Class Win32_Tpm
$commands=@(
 [pscustomobject]@{name='NV_DefineSpace';ordinal=298},
 [pscustomobject]@{name='NV_UndefineSpace';ordinal=290},
 [pscustomobject]@{name='NV_Increment';ordinal=311},
 [pscustomobject]@{name='NV_Read';ordinal=334},
 [pscustomobject]@{name='NV_ReadPublic';ordinal=361}
)
$out=@()
foreach($c in $commands){
 $ret=$tpm.IsCommandBlocked([UInt32]$c.ordinal)
 $out += [pscustomobject]@{name=$c.name;ordinal=$c.ordinal;method_return=[UInt32]$ret.ReturnValue;is_command_blocked=[UInt32]$ret.IsCommandBlocked;read_only=$true}
}
[pscustomobject]@{schema='BG_ROOT_TPM_COMMAND_BLOCKING_DIAGNOSTIC_R003';device='The_Launchpad';results=$out} | ConvertTo-Json -Depth 6
