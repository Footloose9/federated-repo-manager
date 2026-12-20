Add-Type -AssemblyName System.Security
$secretPath='C:\Users\iamhu\AppData\Local\ProjectBrain\secrets\openai-admin-key.dpapi'
$hex=(Get-Content -LiteralPath $secretPath -Raw).Trim()
$cipher=New-Object byte[] ($hex.Length/2)
for($i=0;$i -lt $cipher.Length;$i++){$cipher[$i]=[Convert]::ToByte($hex.Substring($i*2,2),16)}
$key=[Text.Encoding]::Unicode.GetString([System.Security.Cryptography.ProtectedData]::Unprotect($cipher,$null,[System.Security.Cryptography.DataProtectionScope]::CurrentUser)).Trim([char]0,[char]13,[char]10,' ')
$prompt=@'
You are performing a bounded, read-only research synthesis for the quarantined Fabrica Ultima / Spartan God Mode census. Do not propose production promotion, deletion, worker termination, or authority changes. Treat all current estate artifacts as evidence, not as authority.

Known evidence at this checkpoint:
- Package census: 947/947 manifests recovered; 925 distinct identities; 10,083 dependency declarations; 796 distinct names; 906 name-version pairs; 2,376 entrypoint occurrences.
- The live cycle probes R019-R002 and R021-R002 are still running in quarantine; their result files are not yet present. They must not be terminated.
- Receiver reconciliation: the quarantine-only corrected God Mode receiver uses the existing Cyclops.set_reader contract; both R019 and R021 detached bootstrap probes passed with shared bus true and activity enabled true, daemon running false.
- Durable replay candidate: warm indexed events 1, cold loaded events 1, content restore true, cold replay added 1, cold entries 1, diagnostics empty; this is a prototype only and is not promoted.
- Durable replay gap: the fresh EventBus is process-local; the existing treasure_monster_ledger.jsonl has 607 parsed cycle records but no content_ref records and no Librarian INDEXED event records.
- No live source was edited; all corrective artifacts and receipts remain quarantine-only.
- Credential routing is explicitly separated: this request uses the Launchpad DPAPI-backed OpenAI API credential stored as openai-admin-key.dpapi, not the Workspace route, not the control-plane key, and not the OpenRouter key.

Produce a concise but rigorous research memo with:
1. The strongest conclusions supported by the evidence.
2. The causal gaps that still prevent a defensible claim of an operational, self-aware God Mode faculty.
3. A prioritized, read-only verification sequence that can run while R019/R021 remain active.
4. Acceptance criteria for durable Librarian consumption, event replay, worker coordination, and legitimate-change recognition.
5. Adversarial failure modes and falsification tests.
6. A clear separation between observed facts, inferences, and unresolved questions.

Do not write code. Do not treat metaphorical “God Mode” as a claim of omniscience; operationalize it as complete, traceable, current census visibility and deterministic reconciliation within the defined estate.
'@
$promptHash=([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($prompt))|ForEach-Object ToString x2) -join ''
$headers=@{Authorization="Bearer $key";"Content-Type"="application/json"}
$body=@{model="gpt-4o-mini";messages=@(@{role="user";content=$prompt});max_tokens=400}|ConvertTo-Json -Depth 10
$result=& {
  try {
    $r=Invoke-RestMethod -Method Post -Uri 'https://api.openai.com/v1/chat/completions' -Headers $headers -Body $body -TimeoutSec 120
    $answer=[string]$r.choices[0].message.content
    $answer=$answer.Trim()
    if([string]::IsNullOrWhiteSpace($answer)){throw 'EMPTY_RESPONSES_OUTPUT'}
    [ordered]@{artifact='SPARTAN_GODMODE_API_GRANT_CENSUS_SYNTHESIS_20261216_R003';credential_source='openai-admin-key.dpapi';route='OpenAI API';model='gpt-4o-mini';status='API_GRANT_SYNTHESIS_PASS';authority_effect='NONE';production_mutation=$false;quarantine_only=$true;prompt_sha256=$promptHash;response_id=$r.id;usage=$r.usage;memo=$answer}
  }catch{
    $resp=$_.Exception.Response;$eb='';if($resp){$sr=New-Object IO.StreamReader($resp.GetResponseStream());$eb=$sr.ReadToEnd()}
    [ordered]@{artifact='SPARTAN_GODMODE_API_GRANT_CENSUS_SYNTHESIS_20261216_R003';credential_source='openai-admin-key.dpapi';route='OpenAI API';model='gpt-4o-mini';status='API_GRANT_SYNTHESIS_FAIL';authority_effect='NONE';production_mutation=$false;quarantine_only=$true;prompt_sha256=$promptHash;error_type=$_.Exception.GetType().Name;http_status=if($resp){[int]$resp.StatusCode}else{$null};error_message=$_.Exception.Message;error_body=$eb;body_length=$body.Length}
  }
}
$outPath='R:\FabricaUltima\quarantine\spartan_godmode_api_grant_census_synthesis_20261216_R003.json'
$result|ConvertTo-Json -Depth 20|Set-Content -LiteralPath $outPath -Encoding UTF8
$meta=[ordered]@{path=$outPath;status=$result.status;credential_source=$result.credential_source;model=$result.model;response_id=$result.response_id;memo_chars=if($result.memo){$result.memo.Length}else{0};prompt_sha256=$promptHash}
$meta|ConvertTo-Json -Compress
