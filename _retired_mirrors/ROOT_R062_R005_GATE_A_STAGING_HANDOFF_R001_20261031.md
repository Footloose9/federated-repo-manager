# Blueprint Genesis — R062-R005 Gate A Staging Handoff

As of 2026-10-31 America/New_York. This is a handoff, not a claim of MCP, OAuth, Root or Project Brain acceptance.

## Objective

Run one temporary, synthetic-only ChatGPT OAuth staging test against the isolated loopback MCP gateway. The owner explicitly authorized the temporary tunnel, one public PKCE Auth0 client, one staging audience, one owner-visible OAuth flow, one synthetic read-only invocation, bounded refusal tests, independent verification, and cleanup. No production or protected Root/PB effect is authorized.

## Verified and preserved

- Root remains `READ_ONLY / NONE / NOT_ESTABLISHED`.
- PB remains a constituent; native worker admission, claim, lease and execution remain unqualified.
- Existing Root/PB stdio connectors, `fa21`, both pre-existing tunnel processes, Stores and checkpoints were not modified.
- R062-R004 corrective checkpoint: `9356A8AC467F7D7BACDB7FFB7F47D6DC6CB66300796B301631CFE59232CA0253`.
- R062-R004B independent QA: `5249B9670F95D75B62C6C999FF4C6E486071A8F69573EC4889C0C4DE2D25165D`.
- R005A staging gate contract: `4D6D8D3686DF5418C60945142A1A90B4D2D5547F8C3189054D9EF80A455415C2`.
- Earlier local Gate-A checkpoint: `work/ROOT_PROJECT_CHECKPOINT_GLOBAL_R062_R005_GATE_A_STAGING_EXECUTION_R001_20261031.json`, SHA-256 `F5A4B33B89412A3F39BE253CE50007304EA2E508BD996E01C8E9128761134800`.
- Dashboard reconciliation: `work/ROOT_PROJECT_CHECKPOINT_GLOBAL_R062_R005_GATE_A_AUTH0_DASHBOARD_RECONCILIATION_R002_20261031.json`, SHA-256 `4491426567F2128E16F467999C790F630905DD896553835BF8781B32C103A89A`.

## Local qualification already complete

- R005 Auth0-like local gateway tests: 23/23 in two fresh processes, 46/46 total.
- R004 regression tests: 19/19 in two fresh processes, 38/38 total.
- Gateway source SHA-256: `26D27787416F98624535FEBFCA9AE06096EF4DE2B66F4D9690B90A1A8D496DE3`.
- Gateway test SHA-256: `C9C7439D4C8741D7BC7C350EE1A27C44F3868D31F17B782A55576F742696554A`.
- Loopback runner SHA-256: `4D7BF1678E4029D4592972302F74B882B89621D07661100742C48640D58BF2AB`.
- Synthetic gateway is currently running at `http://127.0.0.1:53804/mcp` with configured resource identifier `https://r062-r004-staging.invalid/mcp`.
- Current disposable runner readback: parent PowerShell PID `23020`, child gateway PID `19744`; both were present at handoff capture.

## External staging state

- One temporary OpenAI Secure MCP Tunnel was created in the existing organization/workspace:
  - Name: `BG R062 R005 Gate A Temporary Stage`
  - Tunnel ID: `tunnel_6ae5e1f6da4081919c2bd9d811cb91fe`
  - Workspace: `Foot's World`
  - Description states loopback-only synthetic read-only use.
- The local tunnel-client profile was generated at `C:\Users\iamhu\AppData\Roaming\tunnel-client\bg-r062-r005-stage.yaml`.
- A connection attempt failed closed because `CONTROL_PLANE_API_KEY` is absent from the current execution environment. No tunnel runtime became healthy and no remote MCP request was made.
- The existing two tunnel processes were not restarted, repointed or duplicated.

## Auth0 and ChatGPT status

- Existing Auth0 issuer metadata remains available and unchanged: `https://bg-root-mcp-test-20261030.us.auth0.com/`, PKCE S256 advertised, RSA JWKS available, no DCR endpoint advertised.
- Existing Auth0 public client and synthetic API were inspected only; neither was changed.
- No dedicated staging Auth0 client was created.
- No staging Auth0 API/audience was created.
- No OAuth login, authorization code, access token, password or client secret was read or logged.
- The exact callback from the actual ChatGPT connector configuration has not been independently observed. The documented candidate must not be promoted to verified callback without host readback.
- A secure OpenAI API-key setup flow was opened after owner approval, but no temporary runtime key has been created and no secret value has been exposed.

## Current disposition

`STAGING_PREPARED__BLOCKED_BEFORE_RUNTIME_AUTH`

The first unresolved transition is tunnel-client credential provisioning. Until a temporary runtime credential is securely provisioned and bound to the new tunnel, the ChatGPT OAuth/MCP discovery and invocation test cannot begin. This is not evidence of OAuth failure, ChatGPT incompatibility, Root failure or PB failure.

## Next decision for the reasoning surface

Choose exactly one path:

1. Complete secure temporary runtime-key provisioning without exposing the key, start the new tunnel profile, then verify health and obtain the actual staging resource/callback metadata before creating any Auth0 staging objects; or
2. Stop the disposable runner, remove the local staging profile, delete the temporary OpenAI tunnel and record a clean pre-authentication blocker.

If path 1 is selected, create only the dedicated public PKCE Auth0 client and staging API/audience after the tunnel's actual resource contract and ChatGPT callback are verified. Then run one read-only MCP discovery/invocation and refusal suite, independently verify, and clean up every new external object.

## Hard boundaries

Do not use an existing Root or PB runtime key for the staging tunnel. Do not alter `fa21`, production tunnels, Root/PB Stores, R060/R061, worker admission, claims, leases, execution, signing, paid services or public deployment. Do not claim ChatGPT OAuth, MCP, Root or PB acceptance from the local 42-test result or from tunnel creation alone.
