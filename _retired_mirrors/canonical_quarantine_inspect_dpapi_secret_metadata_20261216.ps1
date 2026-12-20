Add-Type -AssemblyName System.Security
$dir='C:\Users\iamhu\AppData\Local\ProjectBrain\secrets'
$scope=[System.Security.Cryptography.DataProtectionScope]::CurrentUser
function Decrypt([string]$p){
  $hex=(Get-Content -LiteralPath $p -Raw).Trim()
  $b=New-Object byte[] ($hex.Length/2)
  for($i=0;$i -lt $b.Length;$i++){ $b[$i]=[Convert]::ToByte($hex.Substring($i*2,2),16) }
  [Text.Encoding]::UTF8.GetString([System.Security.Cryptography.ProtectedData]::Unprotect($b,$null,$scope))
}
function Meta($v,[string]$path){
  $r=@()
  if($null -eq $v){return @([ordered]@{path=$path;type='null'})}
  if($v -is [System.Management.Automation.PSCustomObject]){
    $r+=,[ordered]@{path=$path;type='object';keys=@($v.psobject.Properties.Name)}
    foreach($p in $v.psobject.Properties){$r+=Meta $p.Value ($path+'.'+$p.Name)}
    return $r
  }
  if($v -is [System.Collections.IEnumerable] -and $v -isnot [string]){
    $arr=@($v);$r+=,[ordered]@{path=$path;type='array';size=$arr.Count}
    for($i=0;$i -lt $arr.Count;$i++){$r+=Meta $arr[$i] ($path+'['+$i+']')}
    return $r
  }
  if($v -is [string]){return @([ordered]@{path=$path;type='string';length=$v.Length})}
  if($v -is [bool]){return @([ordered]@{path=$path;type='bool';value=[bool]$v})}
  return @([ordered]@{path=$path;type=$v.GetType().Name;value=$v})
}
$out=@()
foreach($n in @('control-plane-api-key.dpapi','openai-admin-key.dpapi','openrouter-api-key.dpapi')){
 try{$s=Decrypt (Join-Path $dir $n);$j=$s|ConvertFrom-Json;$out+=[ordered]@{file=$n;format='json';metadata=@(Meta $j '$')}}
 catch{$out+=[ordered]@{file=$n;error_type=$_.Exception.GetType().Name}}
}
$out|ConvertTo-Json -Depth 20 -Compress
