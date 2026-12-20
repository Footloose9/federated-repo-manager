# Root M001 / Hyperfabric public-integrity security-component inventory R001

Date: 2026-11-22
Classification: OWNER_LOCAL_PRIVATE_CANDIDATE / SOURCE-QUALIFIED METADATA / NOT NATIVE ROOT ACCEPTANCE

This inventory is a nonsecret continuity pointer. It contains no PEM, passphrase, token, decrypted bytes, Android private state, or Root private-key material. Native Brain discovery for the active Main worker returned `WORKER_NOT_FOUND`; therefore this file is not a Brain-native claim or protected Store mutation.

## Public GitHub domain

- Repository: `Footloose9/hyperfabric-evolution`, repository ID `1465175108`.
- Dedicated App: `hf-public-integrity-footloose9`, App ID `5872933`.
- Installation: `184625793`; GitHub browser readback shows `Only select repositories` with exactly `Footloose9/hyperfabric-evolution` selected.
- App permissions: Contents read, Pull requests read, Checks read/write, implicit Metadata read; no other repository permissions observed. OAuth and Device Flow disabled; webhooks disabled.
- Current protected `main`: `5124852b521b5a877e275194b36f2151f407f52c`.
- Existing protection remains unchanged: strict `unit-tests`, Actions App ID `15368`, admin enforcement enabled.
- Existing separate read-only MCP bridge is preserved and must not be repointed: App ID `5869424`, installation `184537197`, `C:\Users\iamhu\AppData\Local\GitHubMcpBridge\secrets\github-app.pem`, read-only toolsets.

## GitHub App key custody

- Recovered exact prior Main instruction from session history: owner saves the GitHub-downloaded PEM to `C:\Users\iamhu\AppData\Local\HyperfabricPublicIntegrity\secrets\hf-public-integrity.pem`.
- File exists and was inspected by metadata only. ACL is explicit current Windows user + SYSTEM, inheritance disabled. PEM contents were not opened, hashed, parsed, copied, logged, or transmitted.
- GitHub key-pair count is one from authenticated UI readback. Matching the local PEM to GitHub's public fingerprint is not established because no qualified non-model-visible key operation was available in this recovery.

## Windows security components

- Fresh TPM read: present, ready, owned/enabled; Microsoft Platform Crypto Provider is installed.
- Current-user certificate inventory contains one non-exportable certificate using Microsoft Platform Crypto Provider: thumbprint `D97D297D80D3AF1D162EB83C98DB9E6471FD15B4`, key container `44271773-893a-4b35-9f70-e7e6d365a7dc`, provider container under `...PCPKSP...`. Its role is not identified and it is not linked to App 5872933; do not treat it as Root, Witness, or GitHub signer identity.
- Existing DPAPI objects observed: Project Brain and Root tunnel control-plane credentials under `%LOCALAPPDATA%`; their paths/ACLs do not identify them as GitHub PEM custody. Same-user CurrentUser DPAPI is not independent signer custody.
- Disposable compatibility tests passed without production material: synthetic RSA-2048 sign/verify plus native `CryptProtectData`/`CryptUnprotectData` CurrentUser roundtrip (DPAPI source `%LOCALAPPDATA%\HyperfabricPublicIntegrity\candidate\disposable_dpapi_rsa_test.py`, SHA-256 `98D6B032FF26EFCDB6D2E283DD9D7EE8FD3583FB12FEA510B81D956FD0CFDD9C`); and an authorized synthetic persisted RSA-2048 key through the exact `Microsoft Platform Crypto Provider`, signing-only usage, export policy `0`, successful sign/verify, altered-digest rejection, private-export rejection, deletion and post-delete absence (TPM/KSP source `%LOCALAPPDATA%\HyperfabricPublicIntegrity\candidate\disposable_tpm_ksp_test.py`, SHA-256 `B82122D91195A8B4542AD8F443382CAB81A1EE42B2D16B15E2F6596DE4686836`). Production PEM, Root/Witness keys and Android state were untouched. The KSP test does not prove TPM hardware binding, external PEM import, PEM-to-GitHub match, independent custody, reboot/rollback recovery, or signer authorization.

## Existing Root / Founder security boundary

- Fresh Original Root M001 read: `LOCAL_GENESIS_RECORDED_BOUNDED`; cryptographic currentness `NOT_ESTABLISHED`; authority/effect `NONE`.
- Existing R033/R040 Founder work is separate Original M001 Ed25519 attestation QA. R033 explicitly states the Founder passphrase is not verified in DPAPI and its owner approval path fails closed before prompting until a native registrar exists. It must not be repurposed for GitHub RSA authentication.
- Existing Root tunnel/Project Brain DPAPI credentials are not the GitHub App key and cannot be silently reused as GitHub signer custody.

## Mobile Witness

- Fresh ADB readback found one authorized Android device. Package `org.blueprintgenesis.witness.r178direct`, versionCode `32`, versionName `0.44.16-r267-export-effect-guard`.
- Package presence is not fresh hardware attestation, signed challenge custody, monotonic high-water, or GitHub operation authorization. No Android private state or keys were read.

## Frozen verifier and acceptance state

- Existing public verifier source SHA-256: `2257c306ad98bb54942299a85357b67043fadc129eb4775d6a001a7bdfec6e98`.
- Reused local regression suite: 30 tests passed.
- Fresh owner-local worker receipt `candidate/github_app_worker_status_r001.json` recorded `LIVE_READ_PROBE_PASSED`, JWT verification, installation-token verification, repository identity verification, 8 Check Runs read, and read-only permissions. Receipt SHA-256: `3BA86E275DB0A9AC7D347D52FEADE5868902183DD821774A635F2D77CDDC1360`.
- No production Check Run publication, branch-protection change, TPM mutation, phone-key access, or Root/PB protected effect has occurred.

## Current gates

1. **VERIFIED FOR APP AUTHENTICATION:** the local PEM unlocked in the masked owner-local UI and produced a JWT accepted for App `5872933`; installation-token and repository identity checks passed. This proves the current PEM is usable for the registered App, not independent hardware custody.
2. **NOT ESTABLISHED:** existing TPM/KSP can safely import or wrap this externally generated RSA key with the required production custody and caller isolation.
3. **VERIFIED FOR THIS OWNER-LOCAL UI:** the existing masked passphrase interface was used successfully; no passphrase entered chat or logs. A second independent restart cycle is not recorded.
4. **READ-ONLY INTEGRATED:** bounded repository, commit, pull-request, pull-request commit/file, and Check Runs operations are implemented and unit-tested. **BLOCKED for production signing/check publication:** constrained policy-bound signer, caller isolation, exact effect authorization, and required negative/recovery tests remain outstanding.
5. **VERIFIED FOR DISPOSABLE TEST ONLY:** Human Principal authorized `authorize disposable TPM/KSP test`; the synthetic key was created, exercised, deleted, and independently verified absent. No production PEM or Root/Witness key was used. The initial cleanup probe used an invalid silent flag and failed closed; corrected cleanup succeeded before the final rerun.
6. Required-check enforcement remains disabled pending positive/negative/stale/missing/recovery tests and explicit owner review.

## Source references

- `%LOCALAPPDATA%\HyperfabricPublicIntegrity\integrity_tpm_witness_reuse_audit_20261122_r001.md` (fresh recovery addendum; latest SHA recorded in registration plan).
- `%LOCALAPPDATA%\HyperfabricPublicIntegrity\registration-plan.json`.
- `%LOCALAPPDATA%\HyperfabricPublicIntegrity\candidate\github_app_worker_checkpoint_r001_20261122.md` (owner-local operational checkpoint; latest SHA-256 `3B171B6079FB1027AE0DB6ECA195CE1660373C800662E7D2F3A28B8D44D7B58D`).
- `C:\Users\iamhu\AppData\Local\GitHubMcpBridge\staging\GITHUB_MCP_BRIDGE_R004_COMPLETION_RESULT.md` (old read-only App only).
- `C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R033_DIRECT_FOUNDER_SINGLE_APPROVAL_SOURCE_20261121_J6Q4\READ_FIRST_R033.md`.
- `C:\Users\iamhu\Documents\ChatGPT\Root Brain\work\ROOT_M001_R040_FOUNDER_BOOTSTRAP_LIFECYCLE_SOURCE_20261121_T6Q9\READ_FIRST_R040.md`.
